"""The other ways to turn RGB into a spectrum: smits, jakob_hanika and camera_ssf."""

from __future__ import annotations

import copy

import numpy as np
import pytest

from filmsim import spectral
from filmsim.presets import sidecar
from filmsim.presets.library import Library, new_entry
from filmsim.presets.session import resolve_session
from filmsim.render.interface import CancelToken, LinearImage
from filmsim.render.physical import PhysicalRenderer
from filmsim.settings import spectral_grid
from filmsim.sim import colour, upsample
from filmsim.sim.pipeline import exposure, prepare, returning_exposure

COLOURS = np.array([(1, 1, 1), (1, 0, 0), (0, 1, 0), (0, 0, 1), (0.6, 0.5, 0.02), (0.02, 0.4, 0.45), (0.45, 0.3, 0.22), (0.3, 0.3, 0.1), (0, 0, 0)])
WL = np.arange(390.0, 731.0, 10.0)
SSF = np.array([np.exp(-(((WL - p) / w) ** 2)) for p, w in ((600, 40), (535, 45), (460, 35))])


def matrix() -> np.ndarray:
    """Camera RGB → sRGB as LibRaw would have it: exact for the smooth spectra of the primaries."""
    g = spectral_grid()
    seen = np.array([np.interp(g.wavelengths, WL, s, left=0, right=0) for s in SSF]) * colour.illuminant(g)
    m = seen / seen.sum(axis=1, keepdims=True) @ upsample.basis(g)
    return np.linalg.inv(m / m.sum(axis=1, keepdims=True))


def write_ssf(path, header="wavelength,red,green,blue\n", order=(0, 1, 2)):
    path.write_text(header + "".join(f"{w}," + ",".join(f"{SSF[i][k]:.6f}" for i in order) + "\n" for k, w in enumerate(WL)), encoding="utf-8")
    return path


@pytest.mark.parametrize("method", ["smits", "jakob_hanika"])
def test_colours_round_trip_with_spectra_that_real_surfaces_can_have(method):
    up, note = upsample.choose(method)
    a = upsample._observer(spectral_grid())
    seen = np.stack([up.exposure(COLOURS, x) for x in a], axis=-1)
    assert np.allclose(seen, COLOURS, atol=1e-5) and note
    assert up.spectra.min() >= 0
    assert up.spectra.max() <= (1.0 if method == "smits" else 2.0) + 1e-9
    assert np.allclose(up.spectra[:, -1, -1], 1.0, atol=1e-6)  # white is flat
    wl = spectral_grid().wavelengths
    assert np.ptp(up.spectra[..., wl >= upsample.TAIL_RED_NM], axis=-1).max() < 1e-9


def test_colours_between_the_table_entries_are_right_for_a_film_layer():
    """Against a finer look at the same colours: halving the steps must not matter."""
    up, _ = upsample.choose("jakob_hanika")
    coarse = upsample.Faces(up.nodes[::2], up.spectra[:, ::2, ::2])
    wl = spectral_grid().wavelengths
    rgb = np.random.default_rng(0).random((2000, 3)) ** 3
    for peak in (450, 550, 640):
        ph = np.exp(-(((wl - peak) / 20) ** 2))
        assert np.abs(up.exposure(rgb, ph / ph.sum()) - coarse.exposure(rgb, ph / ph.sum())).max() < 2e-3


def test_the_camera_sees_its_own_colours_again():
    g = spectral_grid()
    ssf = np.array([np.interp(g.wavelengths, WL, s, left=0, right=0) for s in SSF])
    m = matrix()
    up = upsample.camera_faces(ssf * np.array([[3.0], [1.0], [0.2]]), m, g)  # in any scale
    seen = ssf * colour.illuminant(g)
    rgb = COLOURS[[0, 4, 5, 6, 7]]  # no spectrum of a surface gives this camera the primaries
    cam = np.stack([up.exposure(rgb, x) for x in seen / seen.sum(axis=1, keepdims=True)], axis=-1)
    assert np.allclose(cam, rgb @ np.linalg.inv(m).T, atol=2e-3)
    assert up.spectra.min() >= 0 and np.allclose(up.spectra[:, -1, -1], 1.0, atol=1e-6)  # none absorbs more than all light


@pytest.mark.parametrize("method", ["smits", "jakob_hanika", "camera_ssf"])
def test_exposure_is_the_same_for_greys_and_proportional_to_the_light(method):
    g = spectral_grid()
    ssf = np.array([np.interp(g.wavelengths, WL, s, left=0, right=0) for s in SSF])
    up, _ = upsample.choose(method, ssf, matrix())
    lib = Library()
    fm = prepare(lib.resolve("cinestill-800t-style").model, lib.resolve("c41-standard").model)
    lin = np.float32([[(0.18, 0.18, 0.18), (0.4, 0.05, 0.05)], [(0.09, 0.09, 0.09), (0.8, 0.1, 0.1)]])
    plain, other = exposure(fm, lin, 1.0), exposure(fm, lin, 1.0, up)
    back, back_other = returning_exposure(fm, lin, 1.0, plain), returning_exposure(fm, lin, 1.0, other, up)
    differs = False
    for a, b in ((plain, other), ([[x[0] for x in y] for y in back], [[x[0] for x in y] for y in back_other])):
        for la, lb in zip(a, b, strict=True):
            for x, y in zip(la, lb, strict=True):
                assert np.allclose(x[:, 0], y[:, 0], rtol=1e-3)
                assert y[1, 1] == pytest.approx(2 * y[0, 1], rel=1e-4)
                differs |= abs(y[0, 1] / x[0, 1] - 1) > 0.01
    assert differs


def test_camera_files_are_read_with_and_without_a_header(tmp_path):
    a = spectral.read_camera_csv(write_ssf(tmp_path / "a.csv"))[1]
    b = spectral.read_camera_csv(write_ssf(tmp_path / "b.csv", ""))[1]
    c = spectral.read_camera_csv(write_ssf(tmp_path / "c.csv", "nm,B,G,R\n", (2, 1, 0)))[1]
    assert np.allclose(a, SSF, atol=1e-6) and np.array_equal(a, b) and np.array_equal(a, c)
    for text in ("", "wavelength,r,g\n400,1,2\n", "400,1,1,0\n410,1,1,0\n", "a,b\nc,d\n"):
        (tmp_path / "bad.csv").write_text(text, encoding="utf-8")
        with pytest.raises(spectral.CurveFileError):
            spectral.read_camera_csv(tmp_path / "bad.csv")


def session(lib, **inp):
    d = copy.deepcopy(lib.get("session-example").data)
    d["id"] = "t"
    d["input"] = {**d["input"], **inp}
    return d


def picture(lib, d, m):
    lib = lib.view([new_entry(d)])
    im = LinearImage(np.broadcast_to(np.float32((0.4, 0.05, 0.05)), (32, 32, 3)).copy(), np.zeros((32, 32), bool), camera_to_srgb=m)
    return PhysicalRenderer(lib.curve_roots).render(resolve_session(lib, "t").resolved, im, None, 1.0, CancelToken())


def test_an_image_keeps_the_cameras_curves(tmp_path):
    lib, f = Library(), write_ssf(tmp_path / "cam.csv")
    d = session(lib, spectral_upsampling="camera_ssf", camera_spectral_sensitivity=str(f))
    from_file = picture(lib, d, matrix())
    assert "camera's sensitivities" in from_file.note
    kept = sidecar.freeze(copy.deepcopy(d), lib)
    assert kept["input"]["camera_ssf_curves"]["file"] == str(f)
    f.unlink()
    assert np.array_equal(picture(lib, kept, matrix()).data, from_file.data)
    kept["input"]["camera_spectral_sensitivity"] = None
    sidecar.sync(kept, lib)
    assert kept["input"]["camera_ssf_curves"] is None


def test_without_a_file_or_a_raw_it_says_that_smooth_is_used(tmp_path):
    lib = Library()
    smooth = picture(lib, session(lib, spectral_upsampling="smooth"), None)
    d = session(lib, spectral_upsampling="camera_ssf", camera_spectral_sensitivity="nowhere.csv")
    out = picture(lib, d, matrix())
    assert "using smooth" in out.note and np.array_equal(out.data, smooth.data)
    issues = resolve_session(lib.view([new_entry(d)]), "t").issues
    assert any("Camera SSF" in i.message and not i.is_error for i in issues)
    d = session(lib, spectral_upsampling="camera_ssf", camera_spectral_sensitivity=str(write_ssf(tmp_path / "c.csv")))
    assert "not a RAW" in picture(lib, d, None).note
