"""Phase 2 simulation engine: colorimetry, grain statistics, development, MC vs analytic, scan."""

from __future__ import annotations

import math

import numpy as np
import pytest

from filmsim.presets.library import Library
from filmsim.settings import spectral_grid
from filmsim.sim import colour, pipeline, upsample
from filmsim.sim.calibrate import calibrate, mc_granularity
from filmsim.sim.grain import develop_probability, develop_probability_v


@pytest.fixture(scope="module")
def lib():
    return Library()


def _bw(lib, **dev_update):
    st = lib.resolve("generic-bw-pan-400").model
    dv = lib.resolve("bw-standard").model
    if dev_update:
        developer = dev_update.pop("developer", None)
        if developer:
            dev_update["developer"] = dv.developer.model_copy(update=developer)
        dv = dv.model_copy(update=dev_update)
    return st, dv


# ---------------------------------------------------------------- colour


def test_upsampling_round_trips_rgb_and_grey_is_flat():
    g = spectral_grid()
    xyz_w = colour.cmf(g) @ colour.illuminant(g) * g.step_nm
    m = colour.rgb_to_xyz_matrix(xyz_w)
    for rgb, tol in [((1, 1, 1), 1e-6), ((0.18, 0.18, 0.18), 1e-6), ((4, 4, 4), 1e-6), ((0.2, 0.5, 0.3), 1e-4),
                     ((1, 0, 0), 5e-3), ((0, 1, 0), 5e-3), ((0, 0, 1), 5e-3)]:
        s = upsample.spectrum(np.array(rgb, float), g)
        back = np.linalg.solve(m, colour.cmf(g) @ s * g.step_nm)
        assert np.allclose(back, rgb, atol=tol), rgb  # tail clamping costs saturated colours < 0.005
    r = upsample.basis(g) @ np.ones(3)
    assert np.allclose(r, 1.0, atol=1e-3)


def test_upsampling_tails_do_not_run_away():
    g = spectral_grid()
    wl = g.wavelengths
    for rgb in [(1, 0, 0), (0, 1, 0), (0, 0, 1), (0.9, 0.1, 0.05), (2.0, 0.3, 0.1)]:
        rgb = np.array(rgb, float)
        r = upsample.reflectance(rgb, g)
        red_tail, blue_tail = r[wl > upsample.TAIL_RED_NM], r[wl < upsample.TAIL_BLUE_NM]
        for tail in (red_tail, blue_tail):
            assert np.ptp(tail) == 0  # flat
            assert 0.0 <= tail[0] <= rgb.max() + 1e-12  # clamped
    # pure red no longer peaks at the end of the grid
    r = upsample.reflectance(np.array([1.0, 0.0, 0.0]), g)
    assert r[-1] <= 1.0 and r[-1] < r[wl <= upsample.TAIL_RED_NM].max()


def test_tail_only_sensitivity_sees_clamped_tail(lib):
    """A 780 nm-only layer gets no more from pure red than from white."""
    from filmsim.sim.emulsion import exposure_weights

    g = spectral_grid()
    sens = np.zeros(g.count)
    sens[-1] = 1.0
    w, t_blue, t_red = exposure_weights(sens, g)
    assert np.allclose(w, 0) and t_blue == 0 and t_red > 0
    fm_like = np.array([[[1.0, 0.0, 0.0], [1.0, 1.0, 1.0], [0.0, 1.0, 0.0]]], np.float32)
    tl = upsample.tails(g)
    red, white, green = upsample.clamp_tail(fm_like, tl.b_red)[0]
    assert red == pytest.approx(white, abs=1e-3) and green == 0.0


def test_illuminant_photons_per_lux_second_is_plausible():
    # 555 nm monochromatic is 4.09e3 photons/µm²/lux·s; broadband daylight carries more photons per lux
    n = colour.illuminant_photons().sum()
    assert 8e3 < n < 3e4


# ---------------------------------------------------------------- grain statistics


def test_develop_probability_is_poisson_tail_for_integer_k():
    for k in (1, 2, 4, 7):
        for lam in (0.1, 1.0, 3.5, 10.0, 40.0):
            sf = 1.0 - sum(math.exp(-lam) * lam**i / math.factorial(i) for i in range(k))
            assert develop_probability(float(k), lam) == pytest.approx(sf, abs=1e-9)
    assert develop_probability(0.0, 0.0) == 1.0
    assert develop_probability(4.0, 0.0) == 0.0
    p = develop_probability_v(3.5, np.linspace(0.0, 30.0, 50))
    assert np.all(np.diff(p) >= 0)


@pytest.mark.parametrize("log_h", [-3.2, -2.4, -1.6, -0.8])
def test_monte_carlo_mean_density_matches_analytic(lib, log_h):
    st, dv = _bw(lib)
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    d_analytic, _ = pipeline.mean_density(fm, np.array([log_h]))
    px, n = 6.0, 160
    phis = [[np.full((n, n), 10**log_h * p.neutral_weight, np.float32) for p in m.pops] for m in fm.layers]
    t, _ = pipeline.transmittance(fm, phis, px, (0, 0), 7, "monte_carlo")
    assert -math.log10(float(t.mean())) == pytest.approx(float(d_analytic[0]), abs=0.01)


def test_analytic_granularity_matches_monte_carlo(lib):
    st, dv = _bw(lib)
    cal = calibrate(st, dv, lib.curve_roots)
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    sigma_mc, mean_mc = mc_granularity(fm, cal.log_h_granularity, seed=3, n_ap=32)
    assert mean_mc == pytest.approx(cal.d_min + 1.0, abs=0.01)
    assert sigma_mc == pytest.approx(cal.rms_granularity, rel=0.12)


def test_builtin_bw_stock_calibrates_near_box_speed(lib):
    st, dv = _bw(lib)
    cal = calibrate(st, dv, lib.curve_roots)
    assert 0.75 * st.box_iso < cal.iso < 1.33 * st.box_iso
    assert 0.45 < cal.avg_gradient < 0.85
    # max_density is the developed layer's D-max (solvent developer: finer, less covering silver), plus base
    expected = st.layers[0].dye.max_density * (1 - 0.4 * dv.developer.solvent_action) + st.base.base_density
    assert 0.9 * expected < cal.d_max <= expected + 0.005  # approaches it within the wedge


# ---------------------------------------------------------------- determinism


def test_monte_carlo_grain_is_fixed_on_the_film(lib):
    """Same seed → same grains at the same film position, whatever the ROI."""
    st, dv = _bw(lib)
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    px, n = 5.0, 64
    phis = [[np.full((n, n), 10**-2.0 * p.neutral_weight, np.float32) for p in m.pops] for m in fm.layers]
    full, _ = pipeline.transmittance(fm, phis, px, (0, 0), 11, "monte_carlo")
    again, _ = pipeline.transmittance(fm, phis, px, (0, 0), 11, "monte_carlo")
    assert np.array_equal(full, again)
    sub = [[p[:32, :32] for p in layer] for layer in phis]
    crop, _ = pipeline.transmittance(fm, sub, px, (20, 24), 11, "monte_carlo")
    assert np.allclose(crop[2:30, 2:30], full[26:54, 22:50], atol=1e-6)
    other, _ = pipeline.transmittance(fm, phis, px, (0, 0), 12, "monte_carlo")
    assert not np.array_equal(full, other)


def test_analytic_noise_is_seeded(lib):
    st, dv = _bw(lib)
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    phis = [[np.full((40, 40), 30.0, np.float32) for _ in m.pops] for m in fm.layers]
    a, _ = pipeline.transmittance(fm, phis, 20.0, (0, 0), 5)
    b, _ = pipeline.transmittance(fm, phis, 20.0, (0, 0), 5)
    c, _ = pipeline.transmittance(fm, phis, 20.0, (0, 0), 6)
    assert np.array_equal(a, b) and not np.array_equal(a, c)


# ---------------------------------------------------------------- development


def test_longer_development_is_faster_and_more_contrasty(lib):
    base = calibrate(*_bw(lib), lib.curve_roots)
    push = calibrate(*_bw(lib, time_scale=1.4), lib.curve_roots)
    assert push.iso > base.iso
    assert push.d_min > base.d_min  # more fog
    assert np.all(push.density >= base.density - 1e-9)
    # contrast over a fixed window around metered mid-grey
    g_base = pipeline.reference_curve(pipeline.prepare(*_bw(lib), lib.curve_roots)).gamma
    g_push = pipeline.reference_curve(pipeline.prepare(*_bw(lib, time_scale=1.4), lib.curve_roots)).gamma
    assert g_push > g_base


def test_reversal_processing_gives_a_positive(lib):
    cal = calibrate(*_bw(lib, reversal=True), lib.curve_roots)
    d = cal.density
    assert d[0] > d[-1] + 1.5  # dense where unexposed, clear where exposed


def test_exhaustion_gives_border_effect(lib):
    st, dv = _bw(lib, developer={"exhaustion": 0.6, "exhaustion_spread_um": 60})
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    w = 120
    h_img = np.where(np.arange(w) < w // 2, 10**-2.5, 10**-0.8)[None, :].repeat(4, 0)
    phis = [[(h_img * p.neutral_weight).astype(np.float32) for p in m.pops] for m in fm.layers]
    cover = pipeline.covering(fm, phis, 10.0)[0][0]
    dense = cover[w // 2 :]
    # the dense side next to the thin side is less inhibited than deep inside the dense area
    assert dense[0] > dense[-1] * 1.05


def test_yellow_filter_cuts_blue_exposure(lib):
    st = lib.resolve("generic-colour-neg-400").model
    no_filter = lib.resolve("impossible-no-yellow-filter").model
    dv = lib.resolve("c41-standard").model
    green = pipeline.prepare(st, dv, lib.curve_roots).layers[1].pops[0].weights
    green_nf = pipeline.prepare(no_filter, dv, lib.curve_roots).layers[1].pops[0].weights
    assert green_nf[2] > green[2] * 1.5  # blue channel weight
    assert pipeline.prepare(no_filter, dv, lib.curve_roots).layers[1].pops[0].neutral_weight > \
        pipeline.prepare(st, dv, lib.curve_roots).layers[1].pops[0].neutral_weight  # more exposure from grey


# ---------------------------------------------------------------- target fitting


def test_target_response_fits_populations(lib):
    from filmsim.sim.fit import fit_layer, layer_curve

    st, _ = _bw(lib)
    layer = st.layers[0]
    grid = spectral_grid()
    above = np.ones(grid.count)
    xs = np.linspace(-3.5, 0.5, 9)
    true = layer_curve(layer, layer.grain.populations, above, grid, lib.curve_roots, xs)
    # start from deliberately wrong populations
    wrong = [p.model_copy(update={"mean_diameter_um": p.mean_diameter_um * 1.8, "per_um2": p.per_um2 * 0.5})
             for p in layer.grain.populations]
    data = layer.model_dump(by_alias=True)
    data["grain"]["populations"] = [p.model_dump(by_alias=True) for p in wrong]
    data["response"] = {"mode": "target", "points": [[float(x), float(d)] for x, d in zip(xs, true, strict=True)]}
    target = type(layer).model_validate(data)
    pops, rms = fit_layer(target, above, grid, lib.curve_roots)
    assert rms < 0.05


@pytest.mark.parametrize(("film", "dev"), [("aerochrome-style", "e6-standard"), ("vision3-500t-style", "ecn2-standard")])  # lens filter; tungsten light
def test_the_dashed_curve_is_what_the_layer_does_in_the_film(film, dev):
    from filmsim.render.estimate import estimate_curve
    from filmsim.schema.models import Stock

    lib = Library()
    data = lib.resolve(film).data | {"couplers": {"dir": []}}
    d = lib.resolve(dev).model
    d = d.model_copy(update={"match_published": False, "developer": d.developer.model_copy(update={"exhaustion": 0.0})})
    log_h = np.linspace(-4, 2, 61)
    amounts = pipeline.mean_density(pipeline.prepare(Stock.model_validate(data), d, lib.curve_roots), log_h)[1]
    layers = [lay for lay in data["layers"] if lay["role"] == "emulsion"]
    for lay, got in zip(layers, amounts, strict=True):
        assert np.abs(estimate_curve(lay, 1.0, log_h, d.reversal, data, lib.curve_roots)[1] - got).max() < 0.01


def test_a_target_curve_from_before_2027_gives_the_same_film():
    """Its exposures are in daylight, whatever the film is balanced for."""
    from filmsim.schema.models import Stock
    from filmsim.sim.emulsion import light_above
    from filmsim.sim.fit import layer_curve

    lib, grid, log_h = Library(), spectral_grid(), np.linspace(-4, 2, 61)
    st, dev = lib.resolve("vision3-500t-style").model, lib.resolve("ecn2-standard").model
    data, above = st.model_dump(mode="json", by_alias=True), light_above(st, grid, lib.curve_roots)
    xs = np.linspace(-4.5, 1.5, 7)
    for lay, out in zip(st.layers, data["layers"], strict=True):
        if lay.role == "emulsion":
            ys = layer_curve(lay, lay.grain.populations, above[lay.id], grid, lib.curve_roots, xs)
            out["response"] = {"mode": "target", "points": [[float(x), float(y)] for x, y in zip(xs, ys, strict=True)]}
    before, after = (np.array(pipeline.mean_density(pipeline.prepare(s, dev, lib.curve_roots), log_h)[1]) for s in (st, Stock.model_validate(data)))
    assert np.abs(after - before).max() < 0.03


# ---------------------------------------------------------------- renderer


def test_physical_renderer_on_test_chart(lib):
    from filmsim.io.raw import synthetic_test_image
    from filmsim.presets.session import resolve_session
    from filmsim.render.interface import CancelToken
    from filmsim.render.physical import select_renderer

    rs = resolve_session(lib, "session-bw-example").resolved
    assert rs is not None
    renderer = select_renderer(rs, lib.curve_roots)
    img = synthetic_test_image(360, 540)
    out = renderer.render(rs, img, None, 0.5, CancelToken())
    assert "SIMULATION" in out.note
    assert out.data.shape == (180, 270, 3) and np.isfinite(out.data).all()
    # the step wedge at the top gets brighter left → right (an inverted negative)
    row = out.data[8:24].mean(axis=(0, 2))
    steps = [row[int((i + 0.5) * 270 / 12)] for i in range(12)]
    assert all(b > a for a, b in zip(steps[2:9], steps[3:10], strict=True))
    # B&W: neutral
    assert np.abs(out.data[..., 0] - out.data[..., 1]).max() < 1e-6


def test_the_test_chart_has_a_colorchecker():
    from filmsim.io.raw import CHART_H, CHART_W, COLORCHECKER, chart_source, linear_to_srgb

    img = chart_source().develop()
    assert img.data.shape == (CHART_H, CHART_W, 3)
    cell = CHART_W // 9  # the card is 6 of 9 wide and starts a sixth down
    for r, row in enumerate(COLORCHECKER):
        for c, rgb in enumerate(row):
            y, x = CHART_H // 6 + int((r + 0.5) * cell), int((c + 0.5) * cell)
            patch = img.data[y - 140 : y + 140, x - 140 : x + 140]
            assert np.abs(linear_to_srgb(patch) * 255 - rgb).max() < 0.1
            assert not img.clipped[y, x]


def test_metered_mid_grey_scans_to_mid_grey(lib):
    from filmsim.presets.session import resolve_session
    from filmsim.render.interface import CancelToken, LinearImage
    from filmsim.render.physical import PhysicalRenderer

    rs = resolve_session(lib, "session-bw-example").resolved
    flat = np.full((60, 90, 3), 0.18, np.float32)
    out = PhysicalRenderer(lib.curve_roots).render(rs, LinearImage(flat, np.zeros((60, 90), bool)), None, 1.0, CancelToken())
    srgb_mid = 1.055 * 0.18 ** (1 / 2.4) - 0.055
    assert float(out.data.mean()) == pytest.approx(srgb_mid, abs=0.03)


def test_prints_and_paper_as_film_are_simulated_but_nothing_is_not(lib):
    from filmsim.presets.session import resolve_session
    from filmsim.render.physical import select_renderer

    rs = resolve_session(lib, "session-example").resolved
    select_renderer(rs, lib.curve_roots)
    rs.stock = lib.resolve("generic-colour-reversal-100").model
    rs.development = lib.resolve("e6-standard").model
    select_renderer(rs, lib.curve_roots)
    rs.stock = lib.resolve("generic-colour-neg-400").model
    rs.output = lib.resolve("print-ra4-neutral").model
    rs.paper_stock = lib.resolve("endura-premier-style").model
    rs.paper_development = lib.resolve("ra4-standard").model
    select_renderer(rs, lib.curve_roots)
    rs.stock = rs.paper_stock
    select_renderer(rs, lib.curve_roots)
    rs.stock = rs.stock.model_copy(update={"layers": []})
    with pytest.raises(ValueError, match="emulsion"):
        select_renderer(rs, lib.curve_roots)


def test_denoise_reduces_noise():
    from filmsim.sim.denoise import denoise, noise_sigma

    rng = np.random.default_rng(0)
    img = np.clip(0.2 + rng.normal(0, 0.02, (120, 120, 3)), 0, None).astype(np.float32)
    out = denoise(img, 1.0)
    assert noise_sigma(np.sqrt(out.mean(-1))) < 0.6 * noise_sigma(np.sqrt(img.mean(-1)))
    assert float(out.mean()) == pytest.approx(float(img.mean()), rel=0.02)
    assert denoise(img, 0.0) is img


def test_daylight_white_balance_multipliers():
    from filmsim.io.raw import _daylight_wb

    class Raw:
        daylight_whitebalance = [2.0, 1.0, 1.5, 1.0]

    class Broken:
        daylight_whitebalance = [0.0, 0.0, 0.0, 0.0]

    assert _daylight_wb(Raw()) == [2.0, 1.0, 1.5, 1.0]
    assert _daylight_wb(Broken()) == [1.0, 1.0, 1.0, 1.0]


# ---------------------------------------------------------------- CLI


def test_cli_render_and_calibrate(tmp_path, capsys):
    from filmsim.cli import main

    out = tmp_path / "bw.png"
    assert main(["render", "session-bw-example", "-o", str(out), "--scale", "0.1"]) == 0
    assert out.is_file() and out.stat().st_size > 1000
    assert main(["calibrate", "generic-bw-pan-400", "--json"]) == 0
    assert '"iso"' in capsys.readouterr().out


# ---------------------------------------------------------------- limits


@pytest.mark.parametrize("band", [
    {"peak_nm": 545, "fwhm_nm": 1, "gain": 1},  # narrower than the spectral grid step
    {"peak_nm": 1200, "fwhm_nm": 40, "gain": 1},
    {"peak_nm": 850, "fwhm_nm": 40, "gain": 1},  # outside the 380–780 nm grid
    {"peak_nm": 350, "fwhm_nm": 40, "gain": 1},
    {"peak_nm": 545, "fwhm_nm": 500, "gain": 1},  # wider than the grid span
    {"peak_nm": 545, "fwhm_nm": 40, "gain": 50},
])
def test_spectral_band_limits(band):
    from pydantic import ValidationError

    from filmsim.schema.models import Band

    with pytest.raises(ValidationError):
        Band.model_validate(band)
    Band.model_validate({"peak_nm": 780, "fwhm_nm": 5, "gain": 1})  # edges are allowed
    Band.model_validate({"peak_nm": 380, "fwhm_nm": 400, "gain": 1})


@pytest.mark.parametrize("cut", [300, 379, 781, 900])
def test_filter_edge_cut_within_grid(cut):
    from pydantic import ValidationError

    from filmsim.schema.models import EdgeCurve

    with pytest.raises(ValidationError):
        EdgeCurve.model_validate({"cut_nm": cut})


# ---------------------------------------------------------------- resolution


def test_half_size_decode_renders_like_full_size(lib):
    """A half-size decode (scale 0.5) gives the same output size and film µm/px."""
    from filmsim.presets.session import resolve_session
    from filmsim.render.interface import CancelToken, LinearImage
    from filmsim.render.physical import PhysicalRenderer, film_pixel_um

    rs = resolve_session(lib, "session-bw-example").resolved
    full = LinearImage(np.full((80, 120, 3), 0.18, np.float32), np.zeros((80, 120), bool))
    half = LinearImage(np.full((40, 60, 3), 0.18, np.float32), np.zeros((40, 60), bool), is_raw=True, scale=0.5)
    assert half.full_hw == full.full_hw == (80, 120)
    assert half.resize_factor(0.5) == 1.0 and full.resize_factor(0.5) == 0.5
    assert film_pixel_um(rs, half.full_hw) == film_pixel_um(rs, full.full_hw)
    r = PhysicalRenderer(lib.curve_roots)
    a = r.render(rs, full, None, 0.5, CancelToken())
    b = r.render(rs, half, None, 0.5, CancelToken())
    assert a.data.shape == b.data.shape == (40, 60, 3)
    assert abs(float(a.data.mean()) - float(b.data.mean())) < 0.01


def test_needs_full_size():
    from filmsim.io.raw import needs_full_size

    assert not needs_full_size(0.125) and not needs_full_size(0.5)
    assert needs_full_size(0.51) and needs_full_size(1.0)


def test_grain_scale_text():
    from filmsim.gui.widgets.film_format import grain_scale_text
    from filmsim.schema.models import FilmFormat

    t = grain_scale_text(FilmFormat(), (3024, 4032), 0.125, 1.14)
    assert "8.9 µm of film per pixel" in t and "71 µm in the preview" in t
    assert "0.13 px" in t
    assert "34 × 26 cm" in t and "9.5× enlargement" in t
    assert "1.33:1" in t  # 4:3 phone image on a 3:2 frame
    assert "Open an image" in grain_scale_text(FilmFormat(), None, 0.125, None)


# ---------------------------------------------------------------- clumping


def test_clump_model_limits_and_inverse():
    from filmsim.schema.models import Clumping
    from filmsim.sim.clump import ClumpModel

    cm = ClumpModel.from_schema(Clumping(radius_um=4, grains_per_clump=500, fraction=0.3), 60.0)
    lam = np.linspace(0.0, 8.0, 50)
    eff = cm.lam_eff(lam)
    assert np.all(np.diff(eff) > 0) and np.all(eff <= lam + 1e-12)  # clumped grains overlap more
    assert eff[1] == pytest.approx(lam[1], rel=0.02)  # sparse grains: no difference
    for target in (0.5, 2.0, 5.0):
        assert float(cm.lam_eff(cm.lam_for_eff(target))) == pytest.approx(target, rel=1e-9)
    assert ClumpModel.from_schema(Clumping(fraction=0.0), 60.0) is None
    full = ClumpModel.from_schema(Clumping(radius_um=4, grains_per_clump=5000, fraction=1.0), 60.0)
    assert math.isinf(full.lam_for_eff(full.m * 1.01))  # every grain clumped: D-max capped by the gaps


def _clumped_bw(lib, **cl):
    from filmsim.schema.models import Clumping

    st, dv = _bw(lib)
    lay = st.layers[0]
    lay = lay.model_copy(update={"grain": lay.grain.model_copy(update={"clumping": Clumping(**cl)})})
    return st.model_copy(update={"layers": [lay, *st.layers[1:]]}), dv


def test_builtin_bw_stock_is_clumped(lib):
    st, _ = _bw(lib)
    assert st.layers[0].grain.clumping is not None


def test_clumped_analytic_pixel_noise_matches_monte_carlo(lib):
    """Explicit clumps + per-pixel grain statistics vs every grain, at a scan-like pixel."""
    st, dv = _clumped_bw(lib, radius_um=4, grains_per_clump=500, fraction=0.3)
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    n, px = 200, 8.0
    phis = [[np.full((n, n), 10**-1.9 * p.neutral_weight, np.float32) for p in m.pops] for m in fm.layers]
    t_mc, _ = pipeline.transmittance(fm, phis, px, (0, 0), 11, "monte_carlo")
    t_an, _ = pipeline.transmittance(fm, phis, px, (0, 0), 11, "analytic_preview")
    assert float(t_an.mean()) == pytest.approx(float(t_mc.mean()), rel=0.02)
    assert float(t_an.std()) == pytest.approx(float(t_mc.std()), rel=0.05)


def test_clumps_are_fixed_on_the_film(lib):
    """Same clumps in overlapping windows, and in Monte Carlo and the analytic preview."""
    from filmsim.sim import mc

    st, dv = _clumped_bw(lib, radius_um=6, grains_per_clump=800, fraction=0.5)
    m = pipeline.prepare(st, dv, lib.curve_roots).layers[0]
    lam = np.full((60, 60), 1.5)
    a, _ = mc.render_clumps(m, lam, 4.0, (0.0, 0.0), 5, 0)
    b, _ = mc.render_clumps(m, lam[:40, :40], 4.0, (80.0, 80.0), 5, 0)  # window shifted by 20 px
    assert np.allclose(a[20:60, 20:60], b)
    assert float(a.std()) > 0.02  # clump texture is there
    # coarser pixels see the same clumps averaged by area: 2×2 blocks of 4 µm = one 8 µm pixel
    c, _ = mc.render_clumps(m, lam[:30, :30], 8.0, (0.0, 0.0), 5, 0)
    assert np.allclose(a.reshape(30, 2, 30, 2).mean(axis=(1, 3)), c, atol=0.02)


def test_analytic_noise_is_never_blurred(lib):
    """Neighbouring pixels share only the grains that lie across their edge, as in Monte Carlo; further away nothing."""
    st, dv = _bw(lib)
    lay = st.layers[0].model_copy(update={"grain": st.layers[0].grain.model_copy(update={"clumping": None})})
    st = st.model_copy(update={"layers": [lay]})
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    n = 200
    phis = [[np.full((n, n), 10**-1.9 * p.neutral_weight, np.float32) for p in m.pops] for m in fm.layers]

    def shared(mode, px, apart):
        t, _ = pipeline.transmittance(fm, phis, px, (0, 0), 3, mode)
        z = t.astype(np.float64) - t.mean()
        return float((z[:, apart:] * z[:, :-apart]).mean() / z.var())

    assert 0.05 < shared("analytic_preview", 1.0, 1) < shared("monte_carlo", 1.0, 1) + 0.03
    assert abs(shared("analytic_preview", 1.0, 2)) < 0.03
    assert abs(shared("analytic_preview", 9.0, 1)) < 0.03


def test_explicit_clumps_only_when_visible():
    from filmsim.sim.clump import explicit_needed

    assert explicit_needed(4.0, 8.9)  # 135 at full size
    assert not explicit_needed(4.0, 71.0)  # the default preview
    assert not explicit_needed(1.25, 4.6)  # the B&W stocks, at full size


@pytest.mark.parametrize("ev", [-2, 1])
def test_small_clumps_need_no_placing(lib, monkeypatch, ev):
    from filmsim.sim import pipeline

    fm = pipeline.prepare(lib.resolve("tri-x-400-style").model, lib.resolve("d76-standard").model, lib.curve_roots)
    assert fm.layers[0].clump.radius == 1.25
    phis = [[np.full((384, 384), 8 / fm.stock.box_iso * 2.0**ev * p.neutral_weight, np.float32) for p in m.pops] for m in fm.layers]
    found = []
    for placed in (True, False):
        monkeypatch.setattr(pipeline, "explicit_needed", lambda r, px, placed=placed: placed)
        d = -np.log10(pipeline.transmittance(fm, phis, 4.66, (0, 0), 1)[0]).astype(float)
        x = (d - d.mean()) / d.std()
        found.append((d.mean(), d.std() * 10, (x**3).mean() / 10, (x[:, 1:] * x[:, :-1]).mean()))
    assert found[0] == pytest.approx(found[1], abs=0.01)


def test_calibration_reports_clumps(lib):
    st, dv = _bw(lib)
    cal = calibrate(st, dv, lib.curve_roots)
    (c,) = cal.clumps
    assert c["diameter_um"] == pytest.approx(2.5) and 0.0 < c["share_of_variance"] < 1.0


def test_denoise_is_off_by_default():
    from filmsim.schema.models import Noise

    assert Noise().denoise_strength == 0.0


# ---------------------------------------------------------------- semi-transparent grains


def _tau_bw(lib, tau):
    st, dv = _bw(lib)
    lay = st.layers[0]
    lay = lay.model_copy(update={"dye": lay.dye.model_copy(update={"grain_transmittance": tau})})
    return st.model_copy(update={"layers": [lay, *st.layers[1:]]}), dv


def test_semi_transparent_grains_keep_the_curve_and_spread_silver(lib):
    st0, dv = _tau_bw(lib, 0.0)
    st1, _ = _tau_bw(lib, 0.6)
    fm0 = pipeline.prepare(st0, dv, lib.curve_roots)
    fm1 = pipeline.prepare(st1, dv, lib.curve_roots)
    assert fm1.layers[0].covering == pytest.approx(fm0.layers[0].covering / 0.4, rel=0.02)
    d0, _ = pipeline.mean_density(fm0, np.array([-4.0, -2.0, 0.5]))
    d1, _ = pipeline.mean_density(fm1, np.array([-4.0, -2.0, 0.5]))
    assert np.allclose(d0[:2], d1[:2], atol=0.02)  # same thin-area densities
    c0 = calibrate(st0, dv, lib.curve_roots)
    c1 = calibrate(st1, dv, lib.curve_roots)
    assert c1.d_max == pytest.approx(c0.d_max, abs=0.02)
    assert c1.rms_granularity < c0.rms_granularity  # less overlap noise


def test_semi_transparent_grains_match_monte_carlo(lib):
    st, dv = _tau_bw(lib, 0.6)
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    for log_h in (-2.4, -1.2):
        d_an, _ = pipeline.mean_density(fm, np.array([log_h]))
        n, px = 160, 6.0
        phis = [[np.full((n, n), 10**log_h * p.neutral_weight, np.float32) for p in m.pops] for m in fm.layers]
        t, _ = pipeline.transmittance(fm, phis, px, (0, 0), 7, "monte_carlo")
        assert -math.log10(float(t.mean())) == pytest.approx(float(d_an[0]), abs=0.015)
    cal = calibrate(st, dv, lib.curve_roots)
    sigma_mc, _ = mc_granularity(fm, cal.log_h_granularity, seed=3, n_ap=32)
    assert sigma_mc == pytest.approx(cal.rms_granularity, rel=0.08)


# ---------------------------------------------------------------- tabular grains


def _pops_bw(lib, update):
    st, dv = _bw(lib)
    lay = st.layers[0]
    pops = [p.model_copy(update=update(p)) for p in lay.grain.populations]
    g = lay.grain.model_copy(update={"populations": pops, "clumping": None})
    return st.model_copy(update={"layers": [lay.model_copy(update={"grain": g})]}), dv


def test_tabular_thinner_and_more_numerous_keeps_curve_and_lowers_grain(lib):
    """AR × a and n × a: same speed per grain and same density share, noise ÷ a."""
    base, dv = _pops_bw(lib, lambda p: {})
    a = 4.0
    thin, _ = _pops_bw(lib, lambda p: {"aspect_ratio": p.aspect_ratio * a, "per_um2": p.per_um2 * a}
                       if p.id == "fast" else {})
    c0 = calibrate(base, dv, lib.curve_roots)
    c1 = calibrate(thin, dv, lib.curve_roots)
    assert np.allclose(c0.density, c1.density, atol=1e-6)
    assert c1.iso == pytest.approx(c0.iso, rel=1e-6)
    assert c1.rms_granularity < 0.8 * c0.rms_granularity


def test_silver_follows_volume_and_speed_follows_area(lib):
    from filmsim.sim.grain import PopulationModel

    w = np.ones(3)
    cubic = PopulationModel("c", 1.0, 1.0, 0.0, 0.01, 4, 0.0, w)
    tab = PopulationModel("t", 1.0, 1.0, 0.0, 0.01, 4, 0.0, w, thickness=0.1)
    assert np.allclose(cubic.area, tab.area)  # same light-catching area: same speed
    assert tab.mean_silver == pytest.approx(cubic.mean_silver * 0.1)
    assert np.allclose(cubic.p_develop(np.array([500.0])), tab.p_develop(np.array([500.0])))
    wide = PopulationModel("w", 1.0, 1.0, 0.5, 0.01, 4, 0.0, w, thickness=0.1)
    assert np.allclose(wide.silver / wide.area, 0.1)  # one thickness for the whole population


def test_builtin_bw_stock_granularity_is_realistic(lib):
    st, dv = _bw(lib)
    cal = calibrate(st, dv, lib.curve_roots)
    assert 15.0 < cal.rms_granularity * 1000 < 26.0  # ISO 400 films: about 17–20


def test_tabular_layer_without_aspect_ratio_warns(lib):
    from filmsim.presets.validate import _Ctx, check_stock

    def issues(data):
        ctx = _Ctx(data, "t")
        check_stock(ctx, data, lib)
        return [i for i in ctx.issues if "aspect_ratio" in i.message]

    st, _ = _bw(lib)
    data = st.model_dump(mode="json", by_alias=True)
    data["layers"][0]["grain"]["aspect_ratio"] = None
    assert issues(data) == []  # every population has its own
    data["layers"][0]["grain"]["populations"][0]["aspect_ratio"] = None
    (i,) = issues(data)
    assert not i.is_error  # falls back to 8


def test_builtin_bw_stock_curve_is_straight(lib):
    """No sag above mid-grey: local gradient within ±0.1 of 0.65 from −1.5 to +6 stops."""
    st, dv = _bw(lib)
    fm = pipeline.prepare(st, dv, lib.curve_roots)
    ref = pipeline.reference_curve(fm)
    g = np.gradient(ref.density, ref.log_h)
    stops = np.arange(-1.5, 6.01, 0.25)
    local = np.interp(ref.log_h_mid + stops * math.log10(2), ref.log_h, g)
    assert np.all(np.abs(local - 0.65) < 0.1), local.round(2)


def test_monte_carlo_on_the_cpu_can_be_cancelled_at_once():
    """Large pixels: one tile alone takes many seconds, up to a minute."""
    import threading
    import time

    from filmsim.io.raw import chart_source
    from filmsim.presets.library import Library
    from filmsim.presets.session import resolve_session
    from filmsim.render.interface import Cancelled, CancelToken, Rect
    from filmsim.render.physical import PhysicalRenderer
    from filmsim.sim.white_balance import WhiteBalance

    lib = Library()
    rs = resolve_session(lib, "session-example").resolved
    rs.session.render.grain = "monte_carlo"
    img = chart_source().develop(WhiteBalance.of(rs.session.input), rs.session.input.highlights.reconstruction)
    small = Rect(0, 0, 8, 8)  # compiles it first
    rs.session.film.format.width_mm = 0.1
    PhysicalRenderer(lib.curve_roots).render(rs, img, small, 1.0, CancelToken())
    rs.session.film.format.width_mm = 36.0
    token, pressed = CancelToken(), []
    timer = threading.Timer(2.0, lambda: (pressed.append(time.monotonic()), token.cancel()))
    timer.start()
    with pytest.raises(Cancelled):
        PhysicalRenderer(lib.curve_roots).render(rs, img, None, 0.125, token)
    assert pressed and time.monotonic() - pressed[0] < 3.0
