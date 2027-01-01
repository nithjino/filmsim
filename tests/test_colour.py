"""Phase 3: colour negative (dye clouds, masking and DIR couplers, halation, per-channel scan)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from conftest import glowing
from filmsim import spectral
from filmsim.presets.library import Library
from filmsim.presets.search_paths import default_roots
from filmsim.presets.session import resolve_session
from filmsim.render.interface import CancelToken, LinearImage
from filmsim.render.physical import PhysicalRenderer
from filmsim.schema.models import Clumping, MaskManual, MatrixProfile
from filmsim.settings import spectral_grid
from filmsim.sim import pipeline
from filmsim.sim.calibrate import calibrate, channel_granularity
from filmsim.sim.dye import (
    DyeSpectra,
    channel_transmittance,
    cloud_aperture,
    cloud_kernels,
    convolve,
)
from filmsim.sim.emulsion import light_above, neutral_phi, white_exposure

STOCK = "generic-colour-neg-400"


@pytest.fixture(scope="module")
def lib():
    return Library(default_roots())


def _dev(lib, **upd):
    return lib.resolve("c41-standard").model.model_copy(update=upd)


def _film(lib, stock=None, **dev):
    return pipeline.prepare(stock or lib.resolve(STOCK).model, _dev(lib, **dev), lib.curve_roots)


def _edit(st, lid, **dye):
    layers = [lay.model_copy(update={"dye": lay.dye.model_copy(update=dye)}) if lay.id == lid else lay for lay in st.layers]
    return st.model_copy(update={"layers": layers})


def _render(lib, rgb, stock=None, scan=None, size=(24, 36), scale=1.0):
    rs = resolve_session(lib, "session-example").resolved
    if stock is not None:
        rs.stock = stock
    if scan:
        rs.output = rs.output.model_copy(update={"scan": rs.output.scan.model_copy(update=scan)})
    data = np.broadcast_to(np.asarray(rgb, np.float32), (*size, 3)).copy()
    img = LinearImage(data, np.zeros(size, bool), "t", "none", False)
    return PhysicalRenderer(lib.curve_roots).render(rs, img, None, scale, CancelToken())


def test_builtin_stock_calibrates(lib):
    cal = calibrate(lib.resolve(STOCK).model, _dev(lib), lib.curve_roots)
    assert cal.iso == pytest.approx(400, rel=0.05)
    r, g, b = (cal.channels[c] for c in "RGB")
    assert r.d_min < 0.15 < g.d_min < b.d_min  # orange mask
    for c in (r, g, b):
        local = np.diff(np.interp(np.arange(-2.4, 0.0, 0.3), c.log_h, c.density)) / 0.3
        assert np.ptp(local) < 0.12  # straight
        assert 0.005 < c.rms_granularity < 0.012


def test_daylight_greys_scan_neutral_at_every_exposure(lib):
    for v in (0.045, 0.09, 0.18, 0.36, 0.72):
        m = _render(lib, (v, v, v)).data.mean(axis=(0, 1))
        assert np.ptp(m) < 0.03
    mid = _render(lib, (0.18, 0.18, 0.18)).data.mean()
    assert mid == pytest.approx(0.46, abs=0.03)  # sRGB of 18% grey


def test_colours_keep_their_hue(lib):
    for c in range(3):
        rgb = [0.05] * 3
        rgb[c] = 0.35
        assert int(np.argmax(_render(lib, rgb).data.mean(axis=(0, 1)))) == c


def test_uninverted_negative_is_orange(lib):
    fm = _film(lib)
    d = pipeline.mean_density(fm, np.array([-5.0]))[0][0]
    t = 10.0 ** -(d - d.min())
    assert t[0] > t[1] > t[2]
    # auto mask removal cancels it; a manual base of (1, 1, 1) leaves the film as it is
    assert np.ptp(_render(lib, (0.0, 0.0, 0.0), scan={"invert": "never"}).data.mean(axis=(0, 1))) < 0.03
    raw = _render(lib, (0.0, 0.0, 0.0), scan={"invert": "never", "mask_removal": MaskManual(base_rgb=(1, 1, 1))})
    r, g, b = raw.data.mean(axis=(0, 1))
    assert r > g + 0.05 > b + 0.05


def test_masking_coupler_cancels_unwanted_absorption(lib):
    """Forming magenta dye must not change the blue channel much; without the mask it does."""
    st = lib.resolve(STOCK).model
    names = [lay.id for lay in st.layers if lay.role == "emulsion"]

    def blue_shift(stock):
        fm = _film(lib, stock)
        per = [np.array([0.0, 1.5 if n == "green" else 0.0]) for n in names]
        d = pipeline.layers_density(fm, per)
        return d[1, 2] - d[0, 2]

    assert abs(blue_shift(st)) < 0.05
    assert blue_shift(_edit(st, "green", masking_coupler=None)) > 0.15


def test_dir_couplers_raise_colour_contrast(lib):
    """Interimage effect: a red object gets more cyan dye than a grey of the same red exposure."""
    def red_gain(scale):
        fm = _film(lib, dir_scale=scale)
        h = white_exposure(400)

        def cyan(rgb):
            ph = pipeline.exposure(fm, np.full((1, 1, 3), rgb, np.float32), h)
            cv = pipeline.covering(fm, ph, 1.0, uniform=True)
            i = fm.index("red")
            return float(fm.layers[i].coverage(ph[i], cv[i])[0][0, 0])

        return cyan([0.5, 0.05, 0.05]) / cyan([0.5, 0.5, 0.5])

    gains = [red_gain(s) for s in (0.0, 1.0, 3.0)]
    assert gains[1] > 1.02 * gains[0] and gains[2] > 1.02 * gains[1]


@pytest.mark.parametrize("px", [2.0, 6.0])
def test_dye_clouds_monte_carlo_matches_analytic(lib, px):
    """Per layer: mean dye amount and pixel noise, for pixels smaller and larger than a cloud."""
    fm = _film(lib)
    n = 192
    h = 10.0**-1.7
    phis = [[np.full((n, n), h * p.neutral_weight, np.float32) for p in m.pops] for m in fm.layers]
    covers = pipeline.covering(fm, phis, px, uniform=True)
    i = fm.index("green")
    m = fm.layers[i]
    q, _ = pipeline.mc.render_layer(m, phis[i], covers[i], px, (0.0, 0.0), 3, i)
    lam, lam2 = m.coverage(phis[i], covers[i])
    assert q.mean() == pytest.approx(float(lam.mean()) / math.log(10), rel=0.01)
    var = float(sum(v.mean() for v in m.amount_variance(lam, lam2, px * px)))
    assert q.std() == pytest.approx(math.sqrt(var), rel=0.06)
    a = pipeline.analytic_dye(m, phis[i], covers[i], px, (0, 0), 3, i)
    assert a.mean() == pytest.approx(q.mean(), rel=0.01) and a.std() == pytest.approx(q.std(), rel=0.06)

    def lag(f, dy, dx):
        f = f - f.mean()
        return float((f[dy:, dx:] * f[: n - dy, : n - dx]).mean() / f.var())

    for d in ((0, 1), (1, 1), (0, 2), (0, 3), (0, 5)):  # neighbours share clouds, alike in both modes
        assert lag(a, *d) == pytest.approx(lag(q, *d), abs=0.05)
    assert (lag(a, 0, 1) > 0.5) if px < 3 else (0.05 < lag(a, 0, 1) < 0.4)


@pytest.mark.parametrize("px", [2.0, 6.0])
def test_couplers_that_run_out(lib, px):
    """Grain falls towards the dense parts of a negative, alike in both modes and without a shift in tone."""
    fm = _film(lib, lib.resolve("portra-400-style").model)
    i = fm.index("green")
    m, n = fm.layers[i], 160
    assert all(p.dye_limit > 0 for p in m.pops)
    net, sds = [], []
    for log_h in (-2.4, -0.5):
        phis = [[np.full((n, n), 10.0**log_h * p.neutral_weight, np.float32) for p in x.pops] for x in fm.layers]
        cv = pipeline.covering(fm, phis, px, uniform=True)[i]
        lam, lam2 = m.coverage(phis[i], cv)
        sd = math.sqrt(sum(float(v.mean()) for v in m.amount_variance(lam, lam2, px * px)))
        for q in (pipeline.mc.render_layer(m, phis[i], cv, px, (0.0, 0.0), 3, i)[0], pipeline.analytic_dye(m, phis[i], cv, px, (0, 0), 3, i)):
            assert q.min() >= 0
            assert q.mean() == pytest.approx(float(lam.mean()) / math.log(10), rel=0.02)
            assert q.std() == pytest.approx(sd, rel=0.08)
        net.append(float(lam.mean()) / math.log(10))
        sds.append(sd)
    assert net[1] > 3 * net[0] and sds[1] < sds[0]


def test_dye_clouds_soften_edges_like_monte_carlo(lib):
    fm = _film(lib)
    i, px, n = fm.index("green"), 1.5, 256
    m = fm.layers[i]
    # a 3:1 edge: Monte Carlo interpolates exposure between pixel centres, which shifts very contrasty edges
    lit = np.full((n, n), 0.01, np.float32)
    lit[:, n // 2 :] = 0.03
    ph = [lit * np.float32(p.neutral_weight) for p in m.pops]
    cv = np.full((n, n), m.covering, np.float32)
    q, _ = pipeline.mc.render_layer(m, ph, cv, px, (0.0, 0.0), 3, i)
    a = pipeline.analytic_dye(m, ph, cv, px, (0, 0), 3, i)
    pa, pq = a.mean(axis=0), q.mean(axis=0)
    c = slice(n // 2 - 8, n // 2 + 8)
    assert np.allclose(pa[c], pq[c], atol=0.08 * (pq.max() - pq.min()))
    reach = math.ceil(m.cloud / px) + 1  # hard-edged clouds: nothing lands further away
    far = pipeline.analytic_dye(m, ph, cv, px, (0, 0), 3, i)[:, : n // 2 - reach - 6]
    assert far.mean() == pytest.approx(pa[:40].mean(), rel=0.05)


def test_analytic_dye_grain_is_fixed_on_the_film(lib):
    fm = _film(lib)
    m = fm.layers[0]
    ph = [np.full((60, 60), 0.02 * p.neutral_weight, np.float32) for p in m.pops]
    cv = np.full((60, 60), m.covering, np.float32)
    full = pipeline.analytic_dye(m, ph, cv, 4.0, (0, 0), 3, 0)
    part = pipeline.analytic_dye(m, [p[:30, :30] for p in ph], cv[:30, :30], 4.0, (20, 10), 3, 0)
    assert np.allclose(full[10:40, 20:50], part, atol=1e-5)


def test_cloud_kernels_direct_and_fft_agree():
    img = np.random.default_rng(0).random((90, 100)).astype(np.float32)
    k = cloud_kernels(9.0, 2.0)[0]  # reach 10 px: FFT
    r = k.shape[0] // 2
    want = [[(img[y : y + 2 * r + 1, x : x + 2 * r + 1] * k).sum() for x in (0, 7)] for y in (0, 5)]
    assert np.allclose(convolve(img, k)[np.ix_([0, 5], [0, 7])], want, atol=1e-5)
    assert cloud_kernels(1.0, 100.0) is None


def test_clumped_dye_layer_matches_monte_carlo(lib):
    st = lib.resolve(STOCK).model
    st = st.model_copy(update={"layers": [
        lay.model_copy(update={"grain": lay.grain.model_copy(update={"clumping": Clumping(radius_um=8, grains_per_clump=800, fraction=0.3)})})
        if lay.id == "green" else lay for lay in st.layers]})
    fm = _film(lib, st)
    i, px, n = fm.index("green"), 8.0, 128
    phis = [[np.full((n, n), 0.02 * p.neutral_weight, np.float32) for p in m.pops] for m in fm.layers]
    cv = pipeline.covering(fm, phis, px, uniform=True)[i]
    q, _ = pipeline.mc.render_layer(fm.layers[i], phis[i], cv, px, (0.0, 0.0), 3, i)
    a = pipeline.analytic_dye(fm.layers[i], phis[i], cv, px, (0, 0), 3, i)
    assert a.mean() == pytest.approx(q.mean(), rel=0.02)
    assert a.std() == pytest.approx(q.std(), rel=0.1)
    assert np.corrcoef(a.ravel(), q.ravel())[0, 1] > 0.3  # the same clumps in both modes


def test_channel_granularity_matches_monte_carlo(lib):
    fm = _film(lib)
    from filmsim.sim.calibrate import mc_granularity

    sd, _ = mc_granularity(fm, -1.2, n_ap=20)
    assert sd == pytest.approx(channel_granularity(fm, -1.2), rel=0.15)  # 400 apertures: ±3.5% sampling


def test_cloud_aperture_limits():
    assert cloud_aperture(1.0, 1000.0) == pytest.approx(1.0, abs=0.01)
    assert cloud_aperture(10.0, 0.5) == pytest.approx(0.25 / (math.pi * 100), rel=0.05)


def test_dye_spectrum_and_cloud_radius_change_the_render(lib):
    st = lib.resolve(STOCK).model
    base = _render(lib, (0.3, 0.1, 0.1), size=(64, 64)).data
    red = next(lay for lay in st.layers if lay.id == "red")
    shifted = red.dye.spectral_density.model_copy(update={"bands": [red.dye.spectral_density.bands[0].model_copy(update={"peak_nm": 560})]})
    assert not np.allclose(base, _render(lib, (0.3, 0.1, 0.1), _edit(st, "red", spectral_density=shifted), size=(64, 64)).data, atol=0.02)
    big = st
    for lid in ("blue", "green", "red"):
        big = _edit(big, lid, cloud_radius_um=60.0)
    # 1000 µm pixels at this size: use the pixel statistics directly instead
    v = [m.amount_variance(np.array([1.0]), np.array([0.01]), 25.0)[0][0] for m in (_film(lib).layers[0], _film(lib, big).layers[0])]
    assert v[1] < 0.05 * v[0]


def test_colour_halation_favours_the_bottom_layer(lib):
    st = glowing(lib, "generic-colour-neg-400")
    fm = _film(lib, st)
    rho = {m.id: m.pops[0].halation_ratio for m in fm.layers}
    assert rho["red"] == pytest.approx(1.0, abs=0.02)
    assert rho["red"] > rho["green"] > 10 * rho["blue"]
    # a bright spot on black: the glow around it is red
    lin = np.zeros((120, 120, 3), np.float32)
    lin[56:64, 56:64] = 1.0
    img = LinearImage(lin, np.zeros((120, 120), bool), "t", "none", False)
    from filmsim.sim.optics import spread

    px = 40.0
    ph = pipeline.exposure(fm, img.data, 1.0)
    out = spread(ph, st, px, None, pipeline.returning_exposure(fm, img.data, 1.0, ph))
    glow = [o[0][60, 70] / neutral_phi(m, np.array([1.0]))[0][0] for m, o in zip(fm.layers, out, strict=True)]
    assert glow[2] > glow[1] > glow[0] >= 0
    # a uniform grey keeps its exposure
    lin[:] = 0.18
    ph = pipeline.exposure(fm, lin, 1.0)
    out = spread(ph, st, px, None, pipeline.returning_exposure(fm, lin, 1.0, ph))
    for a, b in zip(ph, out, strict=True):
        assert np.allclose(a[0], b[0], rtol=2e-3)


def test_yellow_filter_removal_changes_colours(lib):
    a = _render(lib, (0.05, 0.08, 0.40)).data.mean(axis=(0, 1))
    b = _render(lib, (0.05, 0.08, 0.40), lib.resolve("impossible-no-yellow-filter").model).data.mean(axis=(0, 1))
    assert (a[2] - a[0]) > 1.2 * (b[2] - b[0])  # blue light also exposes green and red: less saturated


# ---------------------------------------------------------------- development seen through the scanner


def _scan_greys(development="c41-standard", hold=False, session="session-example", **changes):
    """Mean scan (R, G, B) of black, mid-grey and light patches under a changed development."""
    from filmsim.presets.library import Library
    from filmsim.presets.session import resolve_session
    from filmsim.render.interface import CancelToken, LinearImage
    from filmsim.render.physical import select_renderer
    from filmsim.schema.models import Development

    lib = Library()
    rs = resolve_session(lib, session).resolved
    rs.output.scan.hold_mid_grey = hold
    dev = lib.resolve(development).model.model_dump()
    rs.development = Development.model_validate({**dev, **changes})
    lin = np.repeat(np.array([0.004, 0.18, 0.4], np.float32), 40)[None, :, None] * np.ones((40, 1, 3), np.float32)
    out = select_renderer(rs, lib.curve_roots).render(rs, LinearImage(lin, np.zeros(lin.shape[:2], bool)), None, 1.0, CancelToken()).data
    return np.array([out[:, 40 * i + 5 : 40 * i + 35].mean(axis=(0, 1)) for i in range(3)])


@pytest.mark.parametrize("key, value, patch", [("time_scale", 1.5, 1), ("contrast_scale", 1.3, 1), ("fog_scale", 10.0, 0)])
def test_development_controls_show_in_the_scan(key, value, patch):
    """The scanner must not cancel them, overall or for one layer."""
    base = _scan_greys()
    assert np.ptp(base[1]) < 0.01  # normal development: neutral
    overall = (_scan_greys(**{key: value}) - base)[patch]
    assert overall.min() > 0.03
    for c, layer in enumerate(("red", "green", "blue")):
        d = (_scan_greys(layer_overrides={layer: {key: value}}) - base)[patch]
        others = np.delete(np.abs(d), c)
        assert d[c] > 0.03 and others.max() < 0.25 * d[c], (layer, d)


def test_push_development_makes_up_for_part_of_the_underexposure():
    base = _scan_greys()[1].mean()
    under = _scan_greys(push_pull_stops=1.0)[1].mean()
    pushed = _scan_greys("c41-push-1")[1].mean()
    assert 0.25 < (pushed - under) / (base - under) < 1  # it used to be 0: the scanner cancelled it


@pytest.mark.parametrize("session, dev", [("session-example", "c41-standard"), ("session-bw-example", "bw-standard")])
def test_hold_mid_grey(session, dev):
    luma = np.array([0.2126, 0.7152, 0.0722])

    def grey(**kw):
        return _scan_greys(dev, session=session, **kw)

    def light(v):  # display → linear luminance
        return float((((v + 0.055) / 1.055) ** 2.4) @ luma)

    base = grey()
    assert np.array_equal(grey(hold=True), base)  # normal development: no difference
    for kw in ({"contrast_scale": 1.3}, {"time_scale": 1.5}, {"time_scale": 0.7}, {"push_pull_stops": 1.0},
               {"push_pull_stops": 2.0, "time_scale": 1.6}, {"fog_scale": 10.0}):
        free, held = grey(**kw), grey(hold=True, **kw)
        assert light(held[1]) == pytest.approx(0.18, rel=0.03), kw
        assert abs(light(free[1]) - 0.18) > 1.5 * abs(light(held[1]) - 0.18), kw
    steep = grey(hold=True, contrast_scale=1.3)  # still more contrast around it
    assert steep[2].mean() > base[2].mean() + 0.02 and steep[0].mean() < base[0].mean()


def test_hold_mid_grey_keeps_the_cast_of_one_layer():
    v = _scan_greys(hold=True, layer_overrides={"red": {"time_scale": 1.5}})[1]
    assert v[0] > v[1] + 0.05 and v[0] > v[2] + 0.05


# ---------------------------------------------------------------- accurate light path, scan profile


def _accurate(st, **update):
    data = st.model_dump(by_alias=True, mode="json") | {"scan_profile": {"mode": "dyes"}} | update
    data["optics"]["light_path"] = True
    return type(st).model_validate(data)


def test_layers_absorb_what_they_record(lib):
    old = lib.resolve(STOCK).model.model_copy(update={"optics": lib.resolve(STOCK).model.optics.model_copy(update={"light_path": False})})
    grid = spectral_grid()
    a, b = light_above(old, grid), light_above(_accurate(old), grid)
    assert np.array_equal(a["blue"], b["blue"])  # nothing lies above the top layer
    ratio = b["red"] / np.maximum(a["red"], 1e-12)
    wl = grid.wavelengths
    green = next(lay for lay in old.layers if lay.id == "green")
    peak = int(np.argmax(np.where((wl > 520) & (wl < 580), spectral.sensitivity(green.sensitivity.model_dump(by_alias=True), grid), 0)))
    assert ratio[peak] < 0.75 and ratio[wl == 660] > 0.97  # green light is used up on the way, red isn't
    fa, fb = _film(lib, old), _film(lib, _accurate(old))
    assert fa.layers[0].pops[0].neutral_weight == pytest.approx(fb.layers[0].pops[0].neutral_weight)
    assert fb.layers[2].pops[0].neutral_weight < fa.layers[2].pops[0].neutral_weight


def test_halation_follows_the_layers_absorption(lib):
    st = _accurate(glowing(lib, "generic-colour-neg-400"))

    def ratios(**absorb):
        layers = [lay.model_copy(update={"absorptance": absorb[lay.id]}) if lay.id in absorb else lay for lay in st.layers]
        return {m.id: m.pops[0].halation_ratio for m in _film(lib, st.model_copy(update={"layers": layers})).layers}

    thin, thick = ratios(green=0.2), ratios(green=0.9)
    assert thick["green"] < 0.6 * thin["green"]  # less green light comes back …
    assert thick["red"] == pytest.approx(thin["red"], rel=0.12)  # … and as much red: a redder glow
    assert ratios()["blue"] < 0.05


def test_light_between_dye_clouds(lib):
    st = lib.resolve(STOCK).model
    amounts = [np.ones(1)] * 3

    def density(stock):
        return pipeline.layers_density(_film(lib, stock), amounts)[0]

    def sized(stock, r):
        for lid in ("blue", "green", "red"):
            stock = _edit(stock, lid, cloud_radius_um=r)
        return stock

    acc = _accurate(st)
    off = acc.model_copy(update={"optics": acc.optics.model_copy(update={"light_path": False})})
    assert np.allclose(density(sized(acc, 3.5)), density(sized(off, 3.5)), atol=0.02)  # many faint clouds: no gaps
    assert (density(sized(acc, 0.5)) < 0.92 * density(sized(off, 0.5))).all()  # few dense ones: light gets between
    # against discs dropped at random, each adding density d where it lies
    rng = np.random.default_rng(3)
    d, q, x = 0.5, 1.5, 0.5 * math.log(10)
    n = rng.poisson(q / d, 400000)
    assert q * (1 - math.exp(-x)) / x == pytest.approx(-math.log10((10.0 ** (-d * n)).mean()), abs=0.01)
    spectra = DyeSpectra(np.ones(spectral_grid().count), np.zeros(spectral_grid().count), 3.0)
    t = channel_transmittance([np.full(1, q)], [spectra], np.zeros(spectral_grid().count), [lambda a: np.full_like(a, d)])
    assert -np.log10(t[0]) == pytest.approx(q * (1 - math.exp(-x)) / x, abs=1e-3)


def test_dye_profile_separates_the_layers_and_keeps_greys(lib):
    st = _accurate(lib.resolve(STOCK).model)
    st = _edit(st, "green", masking_coupler=None)  # magenta's blue absorption now shows in the blue channel
    fm = _film(lib, st)
    m, note = pipeline.scan_profile(fm)
    assert note == "" and np.allclose(m.sum(axis=1), 1.0)
    ref = pipeline.reference_curve(fm)
    _, per = pipeline.mean_density(fm, np.array([ref.log_h_mid, ref.log_h_mid + 0.3]))
    # only the green layer sees more light: only the green channel should answer
    d = pipeline.layers_density(fm, [p if lay.id == "green" else np.full(2, p[0]) for lay, p in zip(fm.layers, per, strict=True)])
    raw = (d[1] - d[0]) / ref.gamma
    assert raw[2] > 0.1 * raw[1]
    fixed = m @ raw
    assert abs(fixed[0]) < 0.05 * fixed[1] and abs(fixed[2]) < 0.05 * fixed[1]
    for v in (0.045, 0.18, 0.72):  # greys are the same with and without it
        on, off = (_render(lib, (v, v, v), st, scan={"film_profile": f}).data.mean(axis=(0, 1)) for f in (True, False))
        assert np.allclose(on, off, atol=0.012)
    assert pipeline.scan_profile(_film(lib, st.model_copy(update={"scan_profile": None})))[0] is None
    own = MatrixProfile(r=(1.2, -0.1, -0.1))
    assert np.allclose(pipeline.scan_profile(_film(lib, st.model_copy(update={"scan_profile": own})))[0], [[1.2, -0.1, -0.1], [0, 1, 0], [0, 0, 1]])


@pytest.mark.parametrize("reach", [9, 40, 90])
def test_convolution_in_tiles_is_exact(reach):
    rng = np.random.default_rng(reach)
    img = rng.random((700 + 2 * reach, 611 + 2 * reach)).astype(np.float32)
    kernel = rng.random((2 * reach + 1, 2 * reach + 1))
    kernel /= kernel.sum()
    whole = np.fft.irfft2(np.fft.rfft2(img) * np.fft.rfft2(kernel, s=img.shape), s=img.shape)[2 * reach :, 2 * reach :]
    assert np.allclose(convolve(img, kernel), whole, atol=1e-5)


@pytest.mark.parametrize("sigma", [0.3, 5.0, 40.0, 49.0, 130.0])
def test_blur_is_a_gaussian(sigma):
    from filmsim.render.imageops import gaussian_blur

    img = np.random.default_rng(2).random((300, 420)).astype(np.float32)
    img[:, 200:] += 3.0  # an edge, and noise
    r = max(1, int(3 * sigma + 0.5))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    want = np.pad(img.astype(float), r, mode="edge")
    want = np.apply_along_axis(np.convolve, 0, want, k, "valid")
    want = np.apply_along_axis(np.convolve, 1, want, k, "valid")
    assert np.abs(gaussian_blur(img, sigma) - want).max() < (1e-4 if sigma <= 48 else 6e-3)


def test_couplers_can_run_out(lib):
    st = lib.resolve(STOCK).model
    assert all(e.runs_out_at is None for e in st.couplers.dir)

    def film(at, strength=0.6):
        edges = [e.model_copy(update={"runs_out_at": at, "strength": strength}) for e in st.couplers.dir if e.from_ == e.to]
        return _film(lib, st.model_copy(update={"couplers": st.couplers.model_copy(update={"dir": edges})}))

    x = np.linspace(-3.0, 3.0, 61)
    never, late, early = (pipeline.mean_density(film(at), x)[1][1] for at in (None, 10.0, 0.2))
    # hardly used up even at full development: as good as proportional (at 10 times less strength)
    weak = pipeline.mean_density(film(None, 0.06), x)[1][1]
    assert np.allclose(late, weak, rtol=0.01)
    # full development gives the layer's max_density whatever the couplers do
    assert early[-1] == pytest.approx(never[-1], rel=0.03)
    # used up early: the highlights keep more of their contrast
    top = (x > 0.0) & (x < 1.0)
    assert np.diff(np.log(early[top])).mean() > np.diff(np.log(never[top])).mean()
