"""Input stage (lens, highlights, tone, before view), light spread in the film, output colour spaces."""

from __future__ import annotations

import io
import struct

import numpy as np
import pytest

from conftest import glowing
from filmsim.io.colourspace import SPACES, decode, encode, from_srgb, icc_profile
from filmsim.io.export import save_image
from filmsim.io.raf import lens_distortion
from filmsim.io.raw import linear_to_srgb, load_image, synthetic_test_image
from filmsim.presets.library import Library
from filmsim.presets.session import resolve_session
from filmsim.render.interface import CancelToken, LinearImage
from filmsim.render.physical import select_renderer
from filmsim.schema.models import FilterLayer, Lens, Optics, SampledMTF, Tone
from filmsim.sim import lens, optics
from filmsim.sim.highlights import reconstruct
from filmsim.sim.pipeline import prepare
from filmsim.sim.tone import apply_tone


@pytest.fixture
def lib():
    return Library()


def _render(lib, image, sid="session-bw-example", **parts):
    rs = resolve_session(lib, sid).resolved
    for key, fn in parts.items():
        fn(getattr(rs, key))
    r = select_renderer(rs, lib.curve_roots)
    return r.render(rs, image, None, 1.0, CancelToken())


def _img(h=60, w=90):
    x = np.geomspace(0.01, 0.9, w, dtype=np.float32)
    d = np.broadcast_to(x[None, :, None], (h, w, 3)) * np.array([1.0, 0.8, 0.6], np.float32)
    return LinearImage(d.astype(np.float32), np.zeros((h, w), bool))


# ---------------------------------------------------------------- tone, lens


def test_tone_pivots_and_keeps_hue():
    grey, white = np.full((1, 1, 3), 0.18, np.float32), np.ones((1, 1, 3), np.float32)
    assert np.allclose(apply_tone(grey, Tone(contrast=1.7)), 0.18, rtol=1e-4)
    assert np.allclose(apply_tone(white, Tone(gamma=1.7)), 1.0, rtol=1e-4)
    assert apply_tone(grey, Tone(gamma=1.7)).mean() > 0.18
    # contrast pivots on mid-grey after the exposure offset
    assert np.allclose(apply_tone(grey / 4, Tone(contrast=2.0), 2.0), 0.18 / 4, rtol=1e-4)
    c = np.array([[[0.4, 0.2, 0.1]]], np.float32)
    out = apply_tone(c, Tone(contrast=1.5, gamma=0.8))
    assert np.allclose(out / out[..., :1], c / c[..., :1], rtol=1e-4)


def test_highlights_and_shadows():
    stops = np.linspace(-10, 6, 321, dtype=np.float32)
    ramp = np.repeat(0.18 * 2.0 ** stops[None, :, None], 3, -1).astype(np.float32)
    up, down = stops > 0.01, stops < -0.01

    def moved(ev=0.0, **kw):
        out = apply_tone(ramp / 2.0**ev, Tone(**kw), ev)
        assert out.dtype == np.float32
        return np.log2(out[0, :, 0] * 2.0**ev / 0.18) - stops

    # each acts on its own side of mid-grey only; plus is harder, as on the camera
    for name, own, other, sign in (("highlights", up, down, 1), ("shadows", down, up, -1)):
        for n in (-2.0, -0.5, 0.5, 4.0):
            d = moved(**{name: n})
            assert (d[own] * sign * n > 0).all() and np.abs(d[other]).max() < 1e-4
            assert np.allclose(moved(ev=1.5, **{name: n}), d, atol=1e-4)  # after the exposure offset
    # tones keep their order and the slope has no jump at mid-grey
    for h in (-2, 4):
        for s in (-2, 4):
            slope = np.gradient(moved(highlights=h, shadows=s) + stops, stops)
            assert slope.min() > 0.65 and slope.max() < 1.65 and np.abs(np.diff(slope)).max() < 0.1
    # white moves by about half a stop at -2 and one stop at +4
    white = np.ones((1, 1, 3), np.float32)
    assert np.allclose(np.log2(apply_tone(white, Tone(highlights=-2))), -0.53, atol=0.02)
    assert np.allclose(np.log2(apply_tone(white, Tone(highlights=4))), 1.06, atol=0.03)
    c = np.array([[[0.8, 0.4, 0.2], [0.04, 0.02, 0.01]]], np.float32)
    out = apply_tone(c, Tone(highlights=3, shadows=-2))
    assert np.allclose(out / out[..., :1], c / c[..., :1], rtol=1e-4)  # colours stay
    assert np.array_equal(apply_tone(np.zeros((2, 2, 3), np.float32), Tone(shadows=-2)), np.zeros((2, 2, 3)))


def test_brightness_saturation_and_hue():
    rng = np.random.default_rng(3)
    c = rng.random((50, 40, 3), np.float32)
    y = lambda a: a @ np.array([0.2126, 0.7152, 0.0722])  # noqa: E731
    assert apply_tone(c, Tone()) is c
    assert np.allclose(apply_tone(c, Tone(brightness=1.5)), 1.5 * c)
    # brightness acts after contrast, the exposure offset before it
    grey = np.full((1, 1, 3), 0.18, np.float32)
    assert np.allclose(apply_tone(grey, Tone(contrast=2.0, brightness=2.0)), 0.36, rtol=1e-4)
    # greys and luminance stay; no negative light, however strong the setting
    for t in (Tone(saturation=0), Tone(saturation=0.5), Tone(saturation=4), Tone(hue=90), Tone(hue=-180, saturation=2)):
        out = apply_tone(c, t)
        assert np.allclose(y(out), y(c), rtol=1e-3) and out.min() >= 0 and out.dtype == np.float32
        assert np.allclose(apply_tone(grey * 7, t), grey * 7, rtol=1e-5)
        assert np.allclose(apply_tone(c * 5, t), out * 5, rtol=1e-3, atol=1e-3)  # at any light level
    assert np.ptp(apply_tone(c, Tone(saturation=0)), axis=-1).max() < 1e-4
    spread = [np.ptp(apply_tone(c, Tone(saturation=v)), axis=-1).mean() for v in (0.5, 1.0, 1.5)]
    assert spread[0] < spread[1] < spread[2]
    # neighbouring colours stay neighbours, also where sRGB limits them (no speckle)
    ramp = np.stack([np.linspace(0.05, 0.9, 4000), np.full(4000, 0.2), np.linspace(0.6, 0.02, 4000)], -1)[None].astype(np.float32)
    for t in (Tone(saturation=4), Tone(hue=120, saturation=3)):
        assert np.abs(np.diff(apply_tone(ramp, t), axis=1)).max() < 0.02
    # hue: red moves towards yellow (green rises), and a full turn in two halves returns
    muted = 0.4 + 0.1 * c
    red = np.array([[[0.5, 0.2, 0.2]]], np.float32)
    turned = apply_tone(red, Tone(hue=40))[0, 0]
    assert turned[1] > turned[2] and turned[1] > 0.2
    assert np.allclose(apply_tone(apply_tone(muted, Tone(hue=180)), Tone(hue=-180)), muted, atol=2e-3)
    black = np.zeros((2, 2, 3), np.float32)
    assert np.array_equal(apply_tone(black, Tone(saturation=2, hue=30)), black)


def test_colour_controls_reach_the_film(lib):
    def sat(v):
        def fn(s):
            s.input.tone = Tone(saturation=v)
        return np.ptp(_render(lib, _img(), "session-example", session=fn).data, axis=-1).mean()

    assert sat(0.0) < sat(1.0) < sat(1.8)


def test_lens_manual_direction_and_fill():
    h, w = 200, 300
    img = np.ones((h, w, 3), np.float32)
    clip = np.zeros((h, w), bool)
    for k1 in (-0.1, 0.1):
        out, _, _ = lens.correct(img, clip, Lens(correction="manual", k1=k1), None)
        assert np.allclose(out, 1.0, atol=1e-5), k1  # no empty edges
    out, _, _ = lens.correct(img, clip, Lens(correction="manual", k1=0.1, fill_frame=False), None)
    assert out[0, 0].max() == 0 and np.allclose(out[100, 150], 1)
    # barrel (k1 < 0): a point moves outwards
    dot = np.zeros((201, 301, 3), np.float32)
    dot[100, 270] = 1
    out, _, _ = lens.correct(dot, np.zeros((201, 301), bool), Lens(correction="manual", k1=-0.1, fill_frame=False), None)
    assert out[100].sum(-1).argmax() > 270


def test_lens_focal_length_uses_the_opencv_convention():
    """Undistorted (x, y) in focal lengths maps to (x, y)·(1 + k1 r² + k2 r⁴), centred on the image."""
    h, w, f, sw, k1, k2 = 200, 300, 25.0, 23.5, -0.12, 0.05
    ln = Lens(correction="manual", focal_length_mm=f, sensor_width_mm=sw, k1=k1, k2=k2)
    fpx = f / sw * w  # focal length in pixels, OpenCV's fx
    fn, note = lens.factor_fn(ln, None, (h, w))
    assert note == ""
    for x, y in ((40.0, 10.0), (140.0, -90.0)):
        r2 = (x * x + y * y) / fpx**2
        u = (x * x + y * y) / (np.hypot(h, w) / 2) ** 2
        assert fn(u) == pytest.approx(1 + k1 * r2 + k2 * r2 * r2, rel=1e-9)
    # portrait and landscape agree, and a longer lens needs less correction for the same k
    assert lens.factor_fn(ln, None, (w, h))[0](1.0) == pytest.approx(fn(1.0))
    longer = ln.model_copy(update={"focal_length_mm": 50.0})
    assert abs(lens.factor_fn(longer, None, (h, w))[0](1.0) - 1) < 0.3 * abs(fn(1.0) - 1)
    # blank: relative to the corner, whatever the sensor
    blank = ln.model_copy(update={"focal_length_mm": None, "sensor_width_mm": 36.0})
    assert lens.factor_fn(blank, None, (h, w))[0](1.0) == pytest.approx(1 + k1 + k2)
    assert "check k1" in lens.factor_fn(ln.model_copy(update={"k1": 5.0}), None, (h, w))[1]


def test_lens_off_and_missing_profile_leave_the_image_alone():
    im = _img()
    assert lens.correct(im.data, im.clipped, Lens(k1=0.1), None)[0] is im.data
    out, _, note = lens.correct(im.data, im.clipped, Lens(correction="embedded"), None)
    assert out is im.data and "no embedded lens profile" in note


def _fake_raf(path, values):
    e = struct.Struct("<HHII")
    ifd0 = struct.pack("<H", 1) + e.pack(0xF000, 13, 1, 100) + bytes(4)
    raw_ifd = struct.pack("<H", 1) + e.pack(0xF00B, 10, len(values), 200) + bytes(4)
    body = bytearray(200 + 8 * len(values))
    body[:8] = b"II*\0" + struct.pack("<I", 8)
    body[8 : 8 + len(ifd0)] = ifd0
    body[100 : 100 + len(raw_ifd)] = raw_ifd
    body[200:] = b"".join(struct.pack("<ii", round(v * 10000), 10000) for v in values)
    head = bytearray(b"FUJIFILMCCD-RAW ".ljust(160, b"\0"))
    head[100:104] = struct.pack(">I", 160)
    path.write_bytes(bytes(head) + bytes(body))


def test_raf_profile_is_read_and_fitted(tmp_path):
    r = [0.3535, 0.5, 0.6127, 0.7071, 0.7908, 0.8662, 0.9352, 1.0, 1.0606]
    d = [-1.8, -3.33, -4.69, -5.89, -6.96, -7.91, -8.75, -9.5, -10.26]
    _fake_raf(tmp_path / "a.raf", [515.0, *r, *d])
    prof = lens_distortion(tmp_path / "a.raf")
    assert prof is not None and np.allclose(prof[0], r, atol=1e-4)
    fn, note = lens.factor_fn(Lens(correction="embedded"), prof)
    assert note == "" and np.allclose(fn(np.array(r) ** 2), 1 + np.array(d) / 100, atol=5e-4) and fn(0.0) == 1.0
    (tmp_path / "b.raf").write_bytes((tmp_path / "a.raf").read_bytes()[:200])
    assert lens_distortion(tmp_path / "b.raf") is None
    assert lens_distortion(tmp_path / "missing.raf") is None


# ---------------------------------------------------------------- highlights


def test_highlights_recover_a_clipped_channel():
    y, x = np.mgrid[0:80, 0:80].astype(np.float32)
    lum = 0.4 + 1.4 * np.exp(-((x - 40) ** 2 + (y - 40) ** 2) / 300)
    true = lum[..., None] * np.array([0.5, 1.0, 0.7], np.float32)
    levels = np.array([2.0, 1.0, 2.0])  # only green clips
    seen = np.minimum(true, levels).astype(np.float32)
    out = reconstruct(seen, levels, "inpaint")
    assert np.abs(seen - true).max() > 0.7
    assert np.abs(out - true).max() < 0.05
    ok = true.max(-1) < 0.97
    assert np.array_equal(out[ok], seen[ok])


def test_highlights_extend_only_brightens_solid_areas():
    y, x = np.mgrid[0:80, 0:80].astype(np.float32)
    lum = 0.3 + 2.0 * np.exp(-((x - 40) ** 2 + (y - 40) ** 2) / 300)
    seen = np.repeat(np.minimum(lum, 1.0)[..., None], 3, axis=-1)
    flat, ext = (reconstruct(seen, (1, 1, 1), m) for m in ("inpaint", "extend"))
    assert np.allclose(flat[40, 40], 1.0, atol=0.03)
    assert ext[40, 40].min() > 1.4 and ext.max() <= 4.0 * 1.05
    assert np.array_equal(ext[lum < 0.95], seen[lum < 0.95])
    assert reconstruct(seen, (1, 1, 1), "none") is seen


# ---------------------------------------------------------------- before view


@pytest.mark.parametrize("sid", ["session-bw-example", "session-example"])
def test_before_has_only_the_exposure_offset(lib, sid):
    im = _img()
    im.reference = im.data * np.array([0.5, 1.0, 1.5], np.float32)  # as when data has a custom WB

    def edit(s):
        s.input.exposure_offset_ev = 1.0
        s.input.tone = Tone(contrast=1.5, gamma=1.3)
        s.input.lens = Lens(correction="manual", k1=0.1)
        s.input.noise.denoise_strength = 1.0

    out = _render(lib, im, sid, session=edit)
    assert np.allclose(out.before, linear_to_srgb(im.reference * 2.0), atol=1e-6)


def test_loader_keeps_a_plain_reference(tmp_path):
    from PIL import Image

    p = tmp_path / "a.png"
    Image.fromarray(np.full((20, 20, 3), 120, np.uint8)).save(p)
    assert load_image(p).reference is None
    im = load_image(p, "custom", (2.0, 1.0, 1.0))
    assert np.array_equal(im.reference, load_image(p).data) and im.data[0, 0, 0] == 2 * im.reference[0, 0, 0]


# ---------------------------------------------------------------- light spread


def test_j0_matches_its_integral():
    t = (np.arange(4000) + 0.5) / 4000 * np.pi
    x = np.array([0.0, 0.5, 2.0, 2.99, 3.01, 7.0, 40.0])
    assert np.allclose(optics.j0(x), np.cos(x[:, None] * np.sin(t)[None, :]).mean(axis=1), atol=1e-6)


def test_halation_ring_and_uniform_exposure(lib):
    st = glowing(lib, "generic-bw-pan-400").model_copy(update={"optics": Optics(halation=True)})
    px = 5.0
    a = np.ones((400, 400), np.float32)
    assert np.allclose(optics.spread([[a * 3]], st, px)[0][0], 3.0, rtol=1e-4)
    a[199:201, 199:201] = 1e4
    row = optics.spread([[a]], st, px)[0][0][200, 200:] - 1.0  # without the background
    ring = 2 * 125 * np.tan(np.arcsin(1 / 1.5))  # critical angle
    at = lambda um: row[round(um / px)]  # noqa: E731
    assert at(ring * 1.1) > 3 * at(ring * 0.8) > 0
    assert at(ring * 1.1) > 2 * at(ring * 2.2)


def test_antihalation_order(lib):
    st = lib.resolve("generic-bw-pan-400").model

    def h(kind, s):
        base = st.base.model_copy(update={"antihalation": st.base.antihalation.model_copy(update={"type": kind, "strength": s})})
        return optics.halation_strength(st.model_copy(update={"base": base}))

    assert h("none", 0.9) == h("dyed_base", 0.0) > h("dyed_base", 0.5) > h("dyed_base", 0.9) > h("dyed_base", 1.0) == 0
    assert h("remjet", 0.0) < 0.1 * h("none", 0.0)


def test_mtf_depth_and_sampled(lib):
    st = lib.resolve("generic-colour-neg-400").model
    f = np.array([0.0, 0.02, 0.05])
    ems = [lay for lay in st.layers if lay.role == "emulsion"]
    m = [optics.mtf(st, lay.model_copy(update={"mtf": st.layers[0].mtf}), f) for lay in (ems[0], ems[-1])]
    assert m[0][0] == m[1][0] == 1 and (m[1][1:] < m[0][1:]).all()  # deeper is softer
    lay = ems[0].model_copy(update={"mtf": SampledMTF(points=[(10, 0.9), (50, 0.5)])})
    assert np.allclose(optics.mtf(st, lay, np.array([0.0, 0.01, 0.05, 0.1])), [1.0, 0.9, 0.5, 0.125])


def test_switches_change_the_render_and_default_off(lib):
    im = _img()
    im.data[20:40, 40:50] = 5.0
    st = lib.resolve("generic-bw-pan-400").model
    assert not st.optics.halation and not st.optics.mtf

    def fmt(s):  # 11 µm per pixel
        s.film.format.width_mm, s.film.format.height_mm = 1.0, 0.7

    base = _render(lib, im, session=fmt).data
    for o in (Optics(halation=True), Optics(mtf=True)):
        out = _render(lib, im, session=fmt, stock=lambda s, o=o: setattr(s, "optics", o))
        assert np.abs(out.data - base).max() > 0.01, o


def test_retained_filter_adds_base_density(lib):
    st, dv = lib.resolve("generic-bw-pan-400").model, lib.resolve("bw-standard").model
    d = {}
    for gone in (True, False):
        flt = FilterLayer.model_validate({"id": "f", "role": "filter", "removed_in_processing": gone,
                                          "transmittance": {"model": "neutral", "value": 0.1}})
        d[gone] = prepare(st.model_copy(update={"layers": [*st.layers, flt]}), dv).base_density
    assert d[True] == pytest.approx(st.base.base_density) and d[False] == pytest.approx(d[True] + 1.0)


# ---------------------------------------------------------------- output colour space


@pytest.mark.parametrize("name", list(SPACES))
def test_colour_space_round_trip_through_its_profile(name):
    from PIL import Image, ImageCms

    v = np.linspace(0, 1, 101)
    assert np.allclose(decode(encode(v, name), name), v, atol=1e-6)
    grey = np.full((1, 1, 3), 0.5, np.float32)
    enc = from_srgb(grey, name)
    assert np.ptp(enc) < 2e-3  # neutral stays neutral
    rgb = np.random.default_rng(1).uniform(0.2, 0.9, (32, 32, 3)).astype(np.float32)
    im = Image.fromarray((from_srgb(rgb, name) * 255 + 0.5).astype(np.uint8))
    prof = ImageCms.ImageCmsProfile(io.BytesIO(icc_profile(name)))
    back = np.asarray(ImageCms.profileToProfile(im, prof, ImageCms.createProfile("sRGB"), renderingIntent=1)) / 255
    assert np.median(np.abs(back - rgb)) < 1 / 255 and np.abs(back - rgb).max() < 5 / 255


def test_export_embeds_the_profile(tmp_path):
    import tifffile
    from PIL import Image

    rgb = synthetic_test_image(24, 36).data
    for ext in ("png", "jpg"):
        with Image.open(save_image(tmp_path / f"a.{ext}", rgb, colourspace="Adobe RGB")) as im:
            assert im.info["icc_profile"] == icc_profile("Adobe RGB")
    with tifffile.TiffFile(save_image(tmp_path / "a.tif", rgb, colourspace="Rec.2020")) as t:
        assert t.pages[0].tags["InterColorProfile"].value == icc_profile("Rec.2020")


# ---------------------------------------------------------------- RAW decode helpers, clipping


def test_half_size_average_and_clip_mask_orientation():
    from filmsim.io.raw import _average_2x2, _clip_mask

    a = np.arange(5 * 6 * 3, dtype=np.uint16).reshape(5, 6, 3)
    out = _average_2x2(a)
    assert out.shape == (3, 3, 3) and np.allclose(out[0, 0], a[:2, :2].mean(axis=(0, 1)))
    assert np.allclose(out[2, 0], a[4, :2].mean(axis=0))
    m = np.zeros((4, 6), bool)
    m[0, 5] = True  # top right
    assert _clip_mask(m, 0, 2, 3)[0, 2]
    assert _clip_mask(m, 3, 2, 3)[1, 0]  # 180°
    assert _clip_mask(m, 5, 3, 2)[0, 0]  # 90° counter-clockwise
    assert _clip_mask(m, 6, 3, 2)[2, 1]  # 90° clockwise
    assert _clip_mask(m, 6, 6, 4)[5, 3]  # full size
    assert _clip_mask(m[:3, :5], 0, 2, 3).shape == (2, 3)


def test_clipping_follows_the_exposure_offset(lib):
    from filmsim.render.clipping import too_bright, too_dark

    im = _img()
    im.data[:, 0] = 0.0
    share = {}
    for e in (-12.0, 0.0, 3.0, 12.0):
        out = _render(lib, im, session=lambda s, e=e: setattr(s.input, "exposure_offset_ev", e))
        share[e] = [f(x).mean() for x in (out.before, out.data) for f in (too_bright, too_dark)]
    before_bright, before_dark, after_bright, after_dark = zip(*share.values(), strict=True)
    assert before_bright[1] == 0 and before_bright[1] < before_bright[2] < before_bright[3]
    assert before_dark[0] > before_dark[1] > 0
    assert after_bright[3] > after_bright[1] and after_dark[0] > after_dark[1]
