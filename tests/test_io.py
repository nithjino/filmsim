from __future__ import annotations

import struct
import zlib

import numpy as np
import pytest
import tifffile
from PIL import Image, ImageCms, ImageOps

from filmsim.io.colourspace import read_profile
from filmsim.io.export import save_image
from filmsim.io.raw import ImageLoadError, linear_to_srgb, load_image, srgb_to_linear


def _ramp(h=40, w=60):
    x = np.linspace(0, 1, w, dtype=np.float32)
    return np.stack([np.tile(x, (h, 1))] * 3, axis=-1)


def test_tiff16_is_linearised_and_clip_flagged(tmp_path):
    arr = (_ramp() * 65535).astype(np.uint16)
    p = tmp_path / "a.tif"
    tifffile.imwrite(p, arr, photometric="rgb")
    img = load_image(p)
    assert img.data.shape == (40, 60, 3) and img.data.dtype == np.float32
    assert img.data[0, 30, 0] == pytest.approx(float(srgb_to_linear(np.float32(30 / 59))), abs=1e-3)
    assert img.clipped[:, -1].all() and not img.clipped[:, 0].any()


def test_png8_and_custom_wb(tmp_path):
    p = tmp_path / "a.png"
    Image.fromarray((_ramp() * 255).astype(np.uint8)).save(p)
    a = load_image(p)
    b = load_image(p, "custom", (2.0, 1.0, 0.5))
    assert np.allclose(b.data[..., 0], a.data[..., 0] * 2.0)


def test_float_tiff_is_scene_linear(tmp_path):
    p = tmp_path / "f.tif"
    tifffile.imwrite(p, _ramp() * 4.0, photometric="rgb")
    img = load_image(p)
    assert img.data.max() == pytest.approx(4.0)


def test_missing_and_unsupported(tmp_path):
    with pytest.raises(ImageLoadError):
        load_image(tmp_path / "nope.arw")
    (tmp_path / "x.xyz").write_text("x")
    with pytest.raises(ImageLoadError):
        load_image(tmp_path / "x.xyz")


@pytest.mark.parametrize("name", ["x.tif", "x.png", "x.jpg", "x.raf"])
def test_a_damaged_file_says_so(tmp_path, name):
    (tmp_path / name).write_bytes(b"nothing")
    with pytest.raises(ImageLoadError):
        load_image(tmp_path / name)


def test_save_image_formats(tmp_path):
    import numpy as np
    import pytest
    import tifffile
    from PIL import Image

    from filmsim.io.export import ExportError, save_image

    rgb = np.linspace(0, 1, 40 * 30 * 3, dtype=np.float32).reshape(30, 40, 3)
    rgb[0, 0] = np.nan  # must not crash the writer
    for name, fmt in (("a.png", "PNG"), ("a.jpg", "JPEG"), ("a.JPEG", "JPEG")):
        save_image(tmp_path / name, rgb)
        with Image.open(tmp_path / name) as im:
            assert im.format == fmt and im.size == (40, 30) and im.mode == "RGB"
    save_image(tmp_path / "a.tif", rgb)
    t = tifffile.imread(tmp_path / "a.tif")
    assert t.dtype == np.uint16 and t.shape == (30, 40, 3)
    with pytest.raises(ExportError):
        save_image(tmp_path / "a.webp", rgb)


def _mean(p):
    return linear_to_srgb(load_image(p).data).mean(axis=(0, 1))


def test_a_turned_jpeg_opens_upright(tmp_path):
    exif = Image.Exif()
    exif[274] = 6  # turn it clockwise
    a = np.zeros((40, 60, 3), np.uint8)
    a[:, :30] = 255  # left, which becomes the top
    Image.fromarray(a).save(tmp_path / "a.jpg", exif=exif)
    tifffile.imwrite(tmp_path / "a.tif", a, photometric="rgb", extratags=[(274, "H", 1, 6, True)])
    for n in ("a.jpg", "a.tif"):
        d = load_image(tmp_path / n).data
        assert d.shape == (60, 40, 3) and d[:25].min() > 0.9 and d[35:].max() < 0.1


@pytest.mark.parametrize("orientation", range(1, 9))
def test_every_orientation(tmp_path, orientation):
    exif = Image.Exif()
    exif[274] = orientation
    a = np.zeros((40, 60, 3), np.uint8)
    a[:20, :20], a[20:, :20] = 255, 100
    Image.fromarray(a).save(tmp_path / "a.png", exif=exif)
    want = np.asarray(ImageOps.exif_transpose(Image.open(tmp_path / "a.png")))
    assert np.array_equal(np.round(linear_to_srgb(load_image(tmp_path / "a.png").data) * 255), want)


def test_16_bit_pngs(tmp_path):
    Image.fromarray(np.full((40, 60), 20000, np.uint16)).save(tmp_path / "grey.png")
    assert load_image(tmp_path / "grey.png").note == "" and _mean(tmp_path / "grey.png") == pytest.approx([20000 / 65535] * 3, abs=1e-3)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + r.tobytes() for r in np.full((4, 8, 3), 20000, ">u2"))
    (tmp_path / "colour.png").write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 4, 16, 2, 0, 0, 0))
                                          + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    assert load_image(tmp_path / "colour.png").note == ""
    assert _mean(tmp_path / "colour.png") == pytest.approx([20000 / 65535] * 3, abs=2e-5)


@pytest.mark.parametrize("how", ["planes", "pages", "transparent grey"])
def test_tiff_layouts(tmp_path, how):
    p, want = tmp_path / "a.tif", [0.2, 0.4, 0.6]
    a = np.broadcast_to(np.uint16(np.multiply(want, 65535)), (40, 60, 3))
    if how == "planes":
        tifffile.imwrite(p, np.moveaxis(a, -1, 0), photometric="rgb", planarconfig="separate")
    elif how == "pages":
        tifffile.imwrite(p, np.stack([a, a // 2]), photometric="rgb")
    else:
        tifffile.imwrite(p, a[..., :2], photometric="minisblack", extrasamples=["unassalpha"])
        want = [0.2] * 3
    assert load_image(p).data.shape == (40, 60, 3) and _mean(p) == pytest.approx(want, abs=1e-3)


@pytest.mark.parametrize("space", ["sRGB", "Display P3", "Adobe RGB", "Rec.2020", "ProPhoto RGB"])
@pytest.mark.parametrize("ext", ["png", "jpg", "tif"])
def test_an_embedded_colour_profile(tmp_path, ext, space):
    want = [0.8, 0.3, 0.2]
    p = save_image(tmp_path / f"a.{ext}", np.broadcast_to(np.float32(want), (40, 60, 3)), colourspace=space)
    assert load_image(p).note == "" and _mean(p) == pytest.approx(want, abs=2e-4 if ext == "tif" else 0.01)


def test_profiles_as_other_programs_write_them():
    """Pillow's own sRGB has a tone curve given by a formula."""
    curves, m = read_profile(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    v = np.linspace(0, 1, 50)
    assert np.abs(m - np.eye(3)).max() < 2e-3
    assert all(np.abs(c(v) - srgb_to_linear(v)).max() < 1e-4 for c in curves)
    assert read_profile(b"no profile") is None


def test_16_bits_with_a_profile_that_has_a_table(tmp_path, monkeypatch):
    rgb = np.random.default_rng(1).uniform(0.1, 0.6, (40, 60, 3)).astype(np.float32)
    p = save_image(tmp_path / "a.tif", rgb, colourspace="Display P3")
    monkeypatch.setattr("filmsim.io.raw.read_profile", lambda icc: None)  # as if it were one
    im = load_image(p)
    assert im.note == "" and np.abs(linear_to_srgb(im.data) - rgb).max() < 0.01


@pytest.mark.parametrize("bits", [8, 16])
@pytest.mark.parametrize("kind", ["cielab", "icclab"])
def test_lab_tiffs(tmp_path, kind, bits):
    lab = np.array([54.29, 80.81, 69.89])  # sRGB's red, seen from D50
    full = 100 * (1 if bits == 8 or kind == "cielab" else 65535 / 65280)
    stored = np.round([lab[0] / full * (2**bits - 1), *(lab[1:] + (0 if kind == "cielab" else 128)) * (1 if bits == 8 else 256)])
    a = np.broadcast_to(stored.astype(np.int64).astype(f"u{bits // 8}"), (40, 60, 3))
    tifffile.imwrite(tmp_path / "a.tif", a, photometric=kind, byteorder=">")
    im = load_image(tmp_path / "a.tif")
    assert im.note == "" and im.data.mean(axis=(0, 1)) == pytest.approx([1, 0, 0], abs=0.01 if bits == 8 else 0.001)


@pytest.mark.parametrize("how", ["cmyk", "palette", "white is zero", "two colours", "32 bits"])
def test_unusual_tiffs(tmp_path, how):
    p, want = tmp_path / "a.tif", [0.2, 0.4, 0.6]
    if how == "cmyk":
        tifffile.imwrite(p, np.broadcast_to(np.uint8([204, 153, 102, 0]), (40, 60, 4)), photometric="separated")
    elif how == "palette":
        colours = np.zeros((3, 256), np.uint16)
        colours[:, 7] = np.multiply(want, 65535)
        tifffile.imwrite(p, np.full((40, 60), 7, np.uint8), photometric="palette", colormap=colours)
    elif how == "32 bits":
        tifffile.imwrite(p, np.broadcast_to(np.uint32(np.multiply(want, 2**32 - 1)), (40, 60, 3)), photometric="rgb")
    else:
        want = [0.2] * 3 if how == "white is zero" else [1.0] * 3
        a = np.full((40, 60), 204, np.uint8) if how == "white is zero" else np.zeros((40, 64), bool)
        tifffile.imwrite(p, a, photometric="miniswhite")
    assert _mean(p) == pytest.approx(want, abs=3e-3)
