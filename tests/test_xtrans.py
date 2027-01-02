"""filmsim's own X-Trans demosaic against LibRaw's, which it has to equal in quality.

The RAWs are made here, from pictures whose true colours are known.  With ``FILMSIM_TEST_RAWS`` set to a folder of
RAFs, real ones are compared as well.

LibRaw's tiles (``TILE`` apart) overwrite each other's margins, so along their edges its pictures differ from this one
and, with several threads, from one decode to the next.  Away from there the two are the same, but for rounding.
"""

from __future__ import annotations

import importlib.util
import os
import platform
import struct
import sys
from pathlib import Path

import numpy as np
import pytest
import rawpy
import tifffile

from filmsim import parallel, settings
from filmsim.io import raw as raw_io
from filmsim.io import xtrans
from filmsim.io.raf import xtrans_pattern
from filmsim.settings import Performance

CFA = np.array([[1, 1, 0, 1, 1, 2], [1, 1, 2, 1, 1, 0], [2, 0, 1, 0, 2, 1], [1, 1, 2, 1, 1, 0], [1, 1, 0, 1, 1, 2], [0, 2, 1, 2, 0, 1]])
CAMERA = np.array([[1.1809, -0.5358, -0.1141], [-0.4248, 1.2164, 0.2343], [-0.0514, 0.1097, 0.5848]])  # XYZ → a Fujifilm camera's RGB
BLACK, WHITE = 1020, 16383
STEP = 496  # LibRaw's tiles
WB = [2.0, 1.0, 1.5, 1.0]
KINDS = ("plain", "camera")
REAL = sorted(p for p in Path(os.environ["FILMSIM_TEST_RAWS"]).iterdir() if p.suffix.lower() == ".raf") if os.environ.get("FILMSIM_TEST_RAWS") else []


def scene(name: str, h: int, w: int) -> np.ndarray:
    """Camera RGB, 0..1, before the white balance."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    rng = np.random.default_rng(3)
    if name == "zone plate":  # ever finer rings: false colours show first here
        v = 0.5 + 0.45 * np.cos((x**2 + y**2) * np.pi / (2.2 * max(h, w)))
        rgb = np.stack([v, v, v], -1)
    elif name == "colour edges":  # slanted, saturated
        n = ((x * 0.96 + y * 0.28) // 23 + (y * 0.94 - x * 0.34) // 31).astype(int)
        rgb = rng.uniform(0.02, 0.9, (97, 3)).astype(np.float32)[n % 97]
    elif name == "noise":  # a dark, grainy picture
        v = 0.02 + 0.3 * (x / w) ** 2
        rgb = v[..., None] * np.array([0.8, 1.0, 0.6], np.float32) + rng.normal(0, 1, (h, w, 3)).astype(np.float32) * 0.02 * np.sqrt(v)[..., None]
    else:  # clipped: a bright spot over a gradient
        v = 2.5 * np.exp(-((x - w / 2) ** 2 + (y - h / 2) ** 2) / (0.06 * w * h)) + 0.1 * y / h
        rgb = v[..., None] * np.array([0.9, 1.0, 0.8], np.float32)
    return np.clip(rgb / np.array(WB[:3], np.float32) * (1.0 if name != "clipped" else 2.0), 0, 1)


SCENES = ("zone plate", "colour edges", "noise", "clipped")


def write_dng(path: Path, rgb: np.ndarray, flip: int = 1) -> Path:
    h, w, _ = rgb.shape
    cfa = np.tile(CFA, (h // 6 + 1, w // 6 + 1))[:h, :w]
    sensor = np.rint(np.take_along_axis(rgb, cfa[..., None], 2)[..., 0] * (WHITE - BLACK) + BLACK).astype(np.uint16)
    matrix = [v for c in CAMERA.ravel() for v in (int(round(c * 10000)), 10000)]
    tifffile.imwrite(path, sensor, photometric=32803, metadata=None, extratags=[
        (274, "H", 1, flip, True), (33421, "H", 2, (6, 6), True), (33422, "B", 36, bytes(CFA.astype(np.uint8).ravel()), True),
        (50706, "B", 4, bytes((1, 4, 0, 0)), True), (50708, "s", 0, "filmsim test", True), (50714, "H", 1, BLACK, True), (50717, "I", 1, WHITE, True),
        (50721, "2i", 9, matrix, True), (50728, "2I", 3, (1, 2, 1, 1, 2, 3), True), (50778, "H", 1, 21, True)])  # fmt: skip
    return path


ONE_TILE = 517, 513  # LibRaw takes no less than 512, and starts a second tile above 518
LARGE = 700, 1100


@pytest.fixture(scope="module")
def dngs(tmp_path_factory):
    d = tmp_path_factory.mktemp("xtrans")
    return {(n, size): write_dng(d / f"{n} {size}.dng", scene(n, *size)) for n in SCENES for size in (ONE_TILE, LARGE)}


def use(own: bool, threads: int = 0) -> None:
    settings.save_preferences(Performance(threads=threads, own_demosaic=own))


def decode(path: Path, own: bool, kind: str = "camera", half: bool = False) -> np.ndarray:
    use(own)
    colour = rawpy.ColorSpace.sRGB if kind == "plain" else rawpy.ColorSpace.raw
    more = {} if kind == "plain" else {"highlight_mode": rawpy.HighlightMode.Ignore}
    with rawpy.imread(str(path)) as raw:
        assert raw_io._is_xtrans(raw)
        return raw_io._decode(raw, half, path, user_wb=WB, output_color=colour, **more)


def both(path: Path, kind: str = "camera", half: bool = False) -> tuple[np.ndarray, np.ndarray]:
    ours = decode(path, True, kind, half)
    return ours, decode(path, False, kind, half)


def away_from_tiles(h: int, w: int, reach: int = 24) -> np.ndarray:
    """Pixels of a full-size decode that LibRaw's tile edges have no influence on."""

    def far(n):
        d = (np.arange(n) - 3 - 8) % STEP
        return (np.minimum(d, STEP - 1 - d) >= reach) | (np.arange(n) < STEP - reach)

    return far(h)[:, None] & far(w)[None]


def psnr(a, b) -> float:
    return float(10 * np.log10(65535.0**2 / np.mean((a.astype(float) - b) ** 2)))


# ---------------------------------------------------------------- the same picture as LibRaw's


def different(a, b, where=...) -> float:
    return float((a != b).any(-1)[where].mean())


ROUNDS = 2 if sys.platform == "darwin" and platform.machine() == "x86_64" else 1  # the last rawpy for these has LibRaw 0.21, with other digits in its colour constants
LIMIT = {n: ROUNDS * (0.004 if n == "clipped" else 0.0005) for n in SCENES}  # share of pixels; on a smooth slope the last digit decides more often


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("name", SCENES)
def test_the_same_pixels_as_libraw(dngs, name, kind):
    """All of them, where LibRaw has a single tile."""
    ours, libraw = both(dngs[name, ONE_TILE], kind)
    assert ours.shape == libraw.shape == (*ONE_TILE, 3) and ours.dtype == libraw.dtype
    assert different(ours, libraw) < LIMIT[name]


@pytest.mark.parametrize("name", SCENES)
def test_as_close_to_the_truth_as_libraw(dngs, name):
    """Everywhere, tile edges included."""
    truth = scene(name, *LARGE) * np.array(WB[:3]) / max(WB) * 65535
    ours, libraw = both(dngs[name, LARGE])
    assert different(ours, libraw, away_from_tiles(*LARGE)) < LIMIT[name]
    ours, libraw, truth = (p[8:-8, 8:-8] for p in (ours, libraw, truth))
    assert psnr(ours, truth) > psnr(libraw, truth) - 0.01
    # false colour: errors of red and blue against green
    wrong = [np.sqrt(np.mean(((p - p[..., 1:2]) - (truth - truth[..., 1:2])) ** 2)) for p in (ours, libraw)]
    assert wrong[0] < wrong[1] * 1.002
    assert (np.abs((ours - libraw).mean((0, 1))) < 1.5).all()  # of 65535


@pytest.mark.parametrize("kind", KINDS)
def test_the_same_half_size(dngs, kind):
    ours, libraw = both(dngs["noise", ONE_TILE], kind, half=True)
    assert ours.shape == libraw.shape == (259, 257, 3)
    assert different(ours, libraw) < 4 * LIMIT["noise"]


@pytest.mark.parametrize("flip", [3, 6, 8])
@pytest.mark.parametrize("half", [False, True])
def test_the_same_when_turned(tmp_path, flip, half):
    p = write_dng(tmp_path / "a.dng", scene("colour edges", *ONE_TILE), flip)
    ours, libraw = both(p, "plain", half)
    assert ours.shape == libraw.shape and (ours.shape[0] < ours.shape[1]) == (flip != 3)
    assert different(ours, libraw) < 4 * LIMIT["colour edges"]


@pytest.mark.parametrize("path", REAL, ids=lambda p: p.stem)
def test_real_raws(path):
    ours, libraw = both(path)
    h, w, _ = ours.shape
    if h > w:  # the tiles lie along the sensor: only the unturned are easy to compare
        ours, libraw = np.rot90(ours), np.rot90(libraw)
        h, w = w, h
        far = np.ones((h, w), bool)
        limit = 0.03
    else:
        far, limit = away_from_tiles(h, w), 0.002
    differ = (ours != libraw).any(-1)
    assert differ.any()  # or LibRaw took over
    assert differ[far].mean() < limit and differ.mean() < 0.03
    assert (np.abs((ours - libraw).mean((0, 1))) < 0.5).all() and psnr(ours, libraw) > 60


# ---------------------------------------------------------------- the same picture every time


def test_repeats_exactly_however_it_is_shared_out(dngs, monkeypatch):
    first = decode(dngs["noise", LARGE], True)
    assert np.array_equal(first, decode(dngs["noise", LARGE], True))
    with rawpy.imread(str(dngs["noise", LARGE])) as raw:
        settings.save_preferences(Performance(threads=1, own_demosaic=True))
        one = raw_io._decode(raw, False, user_wb=WB, output_color=rawpy.ColorSpace.raw, highlight_mode=rawpy.HighlightMode.Ignore)
    assert np.array_equal(first, one)


@pytest.mark.parametrize("tile", [128, 170, 512])
def test_the_tiles_leave_no_trace(tile):
    rgb = scene("noise", 420, 610)
    cfa = np.tile(CFA, (71, 102))[:420, :610]
    mosaic = (np.take_along_axis(rgb, cfa[..., None], 2)[..., 0] * 65535).astype(np.uint16)
    keep = mosaic.copy()
    a, b = (xtrans.demosaic(mosaic, CFA, np.eye(3), t) for t in (xtrans.TILE, tile))
    assert np.array_equal(a, b) and np.array_equal(mosaic, keep)


@pytest.mark.parametrize("dy,dx", [(1, 0), (0, 1), (2, 5), (4, 3)])
def test_the_pattern_may_start_anywhere(dy, dx):
    """The same picture, cut out elsewhere, away from its edges."""
    rgb = scene("colour edges", 300, 300)
    cfa = np.tile(CFA, (50, 50))
    mosaic = (np.take_along_axis(rgb, cfa[..., None], 2)[..., 0] * 65535).astype(np.uint16)
    whole = xtrans.demosaic(mosaic, CFA, np.eye(3))
    part = xtrans.demosaic(np.ascontiguousarray(mosaic[dy:, dx:]), np.roll(CFA, (-dy, -dx), (0, 1)), np.eye(3))
    assert np.array_equal(part[24:-24, 24:-24], whole[dy:, dx:][24:-24, 24:-24])


def test_shared_out_even_with_numbas_simplest_scheduler(monkeypatch):
    """That one is what a Mac may have, and it can't take numba's own parallel loops from two threads."""
    monkeypatch.setattr(parallel, "MAX_WORKERS", 4)
    monkeypatch.setattr(parallel, "_numba_allows_threads", lambda: False)
    pools, real = [], parallel._pool
    monkeypatch.setattr(parallel, "_pool", lambda n: pools.append(n) or real(n))
    xtrans.demosaic(np.full((400, 600), 1000, np.uint16), CFA, np.eye(3))
    assert set(pools) == {4}


# ---------------------------------------------------------------- which one is used


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_on_by_default_on_macos_only(monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    spec = importlib.util.spec_from_file_location("filmsim._settings_copy", settings.__file__)
    copy = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, copy)
    spec.loader.exec_module(copy)
    assert copy.performance().own_demosaic is (platform == "darwin")


def test_the_preference_decides(dngs, monkeypatch):
    used, real = [], xtrans.decode
    monkeypatch.setattr(xtrans, "decode", lambda *a: used.append(1) or real(*a))
    for own in (False, True):
        use(own)
        im = raw_io.load_image(dngs["clipped", ONE_TILE])
        assert im.data.shape == (259, 257, 3) and len(used) == own


def test_the_pattern_comes_from_the_raf_where_libraw_tells_nonsense(dngs, tmp_path):
    """As for the crop of an X100VI."""
    raf = tmp_path / "a.raf"
    raf.write_bytes(b"FUJIFILMCCD-RAW ".ljust(92, b"\0") + struct.pack(">I", 96) + struct.pack(">IHHI", 2, 0x100, 4, 0)
                    + struct.pack(">HH", 0x131, 36) + bytes(CFA.astype(np.uint8).ravel()[::-1]))
    assert np.array_equal(xtrans_pattern(raf, 24, 876), CFA) and np.array_equal(xtrans_pattern(raf, 1, 2), np.roll(CFA, (-1, -2), (0, 1)))
    raf.with_name("short.raf").write_bytes(raf.read_bytes()[:-1])
    assert xtrans_pattern(raf.with_name("short.raf"), 0, 0) is None and xtrans_pattern(dngs["noise", ONE_TILE], 0, 0) is None

    class Nonsense:
        raw_colors_visible = np.zeros((6, 6), np.uint8)

        def __init__(self, raw):
            self.raw = raw

        def __getattr__(self, name):
            return getattr(self.raw, name)

    with rawpy.imread(str(dngs["noise", ONE_TILE])) as raw:
        good = xtrans.decode(raw, WB, True, False, 0)
        assert xtrans.decode(Nonsense(raw), WB, True, False, 0) is None
        assert np.array_equal(xtrans.decode(Nonsense(raw), WB, True, False, 0, raf), good)


def test_libraw_takes_over_for_what_is_not_known(dngs, monkeypatch):
    monkeypatch.setattr(xtrans, "decode", lambda *a: None)
    ours, libraw = both(dngs["clipped", ONE_TILE])
    assert ours.shape == libraw.shape and (ours != libraw).any(-1).mean() < 0.01
    with pytest.raises(ValueError, match="pattern"):
        xtrans.demosaic(np.zeros((60, 60), np.uint16), np.tile([[0, 1], [1, 2]], (3, 3)), np.eye(3))


@pytest.mark.parametrize("half", [True, False])
def test_a_file_is_opened_once_for_its_metadata_and_first_decode(dngs, monkeypatch, half):
    path, opened, real = dngs["noise", ONE_TILE], [], rawpy.imread
    monkeypatch.setattr(rawpy, "imread", lambda *a: opened.append(a) or real(*a))
    s = raw_io.open_source(path, half)
    plain = s.plain()
    assert len(opened) == 1
    camera = s.unfiltered()  # needs the file again
    assert len(opened) == 2
    other = raw_io.open_source(path, half)
    assert np.array_equal(other.unfiltered(), camera) and np.array_equal(other.plain(), plain)


def test_a_camera_that_only_its_dng_describes(dngs):
    """Such as a phone's.  Both decodes have to show the same colours, or a white balance would change more than the light."""
    use(True)
    s = raw_io.open_source(dngs["colour edges", ONE_TILE])
    with rawpy.imread(str(s.path)) as raw:
        assert not raw.rgb_xyz_matrix.any()  # LibRaw doesn't know it
    plain, filtered = s.plain(), raw_io._apply_filter(s.unfiltered(), np.ones(3), float(s.daylight.min()), s.to_srgb)
    assert np.abs(plain - filtered)[16:-16, 16:-16].mean() < 0.005
    assert raw_io.load_image(s.path, "as_shot", highlights="blend").data.shape == (259, 257, 3)
    warm = s.gains(raw_io.WhiteBalance("temperature", temperature_k=3200))
    assert warm[0] < 1 < warm[2]
