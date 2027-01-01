"""Enlarger and paper: prints from negatives, contrast filters, and the papers made from datasheets."""

from __future__ import annotations

import sys

import numpy as np
import pytest

from conftest import REPO
from filmsim.presets.library import Library
from filmsim.schema.models import CC, Enlarger, Viewing
from filmsim.sim import printing
from filmsim.sim.pipeline import prepare
from filmsim.sim.printing import Printer, reflection_density

sys.path.insert(0, str(REPO / "tools"))
import make_paper_stocks as mp  # noqa: E402
from preset_groups import labels  # noqa: E402

STOP = np.log10(2.0)


@pytest.fixture(scope="module")
def lib():
    return Library()


def model(lib, pid):
    res = lib.resolve(pid)
    assert not res.issues
    return res.model


def printer(lib, film="portra-400-style", dev="c41-standard", paper="endura-premier-style", paper_dev="ra4-standard", push=0.0, flare=0.0,
            change=None, **enlarger):
    d = model(lib, dev)
    normal = prepare(model(lib, film), d)
    fm = normal if change is None else prepare(model(lib, film), d.model_copy(update=change))
    p = Printer(prepare(model(lib, paper), model(lib, paper_dev)), Enlarger(**enlarger), Viewing(flare=flare))
    p.set_up(fm, normal, push)
    return p, fm, np.log10(8.0 / fm.stock.box_iso)


def bw(lib, **kw):
    return printer(lib, "tri-x-400-style", "d76-standard", "multigrade-iv-rc-style", "bw-paper-standard", **kw)


# ---------------------------------------------------------------- the papers


def test_colour_paper_matches_its_datasheet(lib):
    st = lib.resolve("endura-premier-style").data
    assert np.abs(mp.colour_errors(mp.cs.load("endura-premier"), st)).max() < 0.07


@pytest.mark.parametrize("name", ["multigrade-iv-rc", "vc-select"])
def test_vc_paper_matches_every_filter(lib, name):
    err = mp.vc_errors(mp.cs.load(name), lib.resolve(mp.NAMES[name]).data)
    assert set(err) == {"00", "0", "1", "2", "3", "4", "5"}
    for f, e in err.items():
        assert np.abs(e).max() < (0.2 if f == "5" else 0.1), f  # filter 5 climbs 1.8 in 0.4 log H


def test_vc_selects_axis_gives_the_sheets_iso_ranges():
    # the chart's exposures have no numbers: 0.2 a large tick is what fits these
    data = mp.cs.load("vc-select")
    for f, (x, d) in mp.vc_curves(data).items():
        least, most = (float(np.interp(v, d + 1e-7 * np.arange(len(d)), x)) for v in (0.04, 0.9 * d[-1]))
        assert 100 * (most - least) == pytest.approx(data["iso_range"][f], abs=8)


def test_crystal_archive_borrows_only_the_tones(lib):
    st = lib.resolve("crystal-archive-style").data
    data = mp.load("crystal-archive")
    assert np.abs(mp.colour_errors(data, st)).max() < 0.07  # Endura's curves, made of its own dyes
    assert "tone" not in mp.cs.load("crystal-archive")["charts"]
    own, endura = (mp.paper_dyes(d) for d in (data, mp.cs.load("endura-premier")))
    assert max(np.abs(own[c] - endura[c]).max() for c in "RGB") > 0.1


def test_paper_presets_are_what_the_tool_makes(lib):
    import json

    for name, pid in mp.NAMES.items():
        fit = json.loads((mp.DATA / f"{name}.fit.json").read_text(encoding="utf-8"))
        made = mp.colour_paper(name, mp.load(name), fit) if name in mp.COLOUR else mp.vc_paper(mp.load(name), fit, name)
        assert made | labels(pid) == lib.resolve(pid).data | {"inherits": None}


# ---------------------------------------------------------------- colour prints


@pytest.mark.parametrize("film", ["portra-400-style", "pro-400h-style", "gold-200-style", "generic-colour-neg-400"])
def test_a_metered_grey_prints_neutral_and_positive(lib, film):
    p, fm, mid = printer(lib, film)
    rgb = p.wedge(fm, mid + STOP * np.arange(-4, 5))
    assert rgb[4] == pytest.approx([0.18] * 3, abs=0.002)
    assert (np.diff(rgb @ printing.LUMA) > 0).all()  # more light in the scene, lighter print
    assert (rgb @ printing.LUMA)[0] < 0.02 and (rgb @ printing.LUMA)[-1] > 0.9
    assert min(p.cc) == 0 and p.cc[0] == 0 and 5 < p.cc[1] < 100 and 5 < p.cc[2] < 100  # magenta and yellow, as in a darkroom


def test_filters_shift_the_print_to_their_complement(lib):
    base, fm, mid = printer(lib)
    for field, channel in (("c", 0), ("m", 1), ("y", 2)):
        p, _, _ = printer(lib, filtration_cc=CC(**{field: 20}))
        change = np.log(p.wedge(fm, [mid])[0] / base.wedge(fm, [mid])[0])
        assert np.argmax(change) == channel, field
    # taking out one filter is adding the other two
    p, _, _ = printer(lib, balance="manual", filtration_cc=CC(c=-20))
    q, _, _ = printer(lib, balance="manual", filtration_cc=CC(m=20, y=20))
    assert np.allclose(p.wedge(fm, [mid]), q.wedge(fm, [mid]), atol=1e-4)


def test_print_exposure_and_flare(lib):
    base, fm, mid = printer(lib)
    more, _, _ = printer(lib, exposure_stops=0.5)
    assert (more.wedge(fm, [mid]) < base.wedge(fm, [mid])).all()
    fl, _, _ = printer(lib, flare=0.02)
    assert fl.wedge(fm, [mid - 3])[0].min() > 0.018  # the black is lifted
    assert base.wedge(fm, [mid - 3])[0].max() < 0.01


def test_exposure_follows_the_negative_but_the_filters_do_not(lib):
    # a push keeps its brightness; a layer developed differently gives a cast
    p, fm, mid = printer(lib, change={"time_scale": 1.3}, push=1.0)
    grey = p.wedge(fm, [mid - STOP])[0]
    assert float(grey @ printing.LUMA) == pytest.approx(0.18, abs=0.003)
    from filmsim.schema.models import LayerOverride

    p, fm, mid = printer(lib, change={"layer_overrides": {"red": LayerOverride(contrast_scale=1.3)}})
    grey = p.wedge(fm, [mid])[0]
    assert float(grey @ printing.LUMA) == pytest.approx(0.18, abs=0.003) and np.ptp(np.log2(grey)) > 0.3


@pytest.mark.parametrize("paper", ["endura-premier-style", "crystal-archive-style"])
def test_a_slide_prints_straight_onto_reversal_paper(lib, paper):
    p, fm, mid = printer(lib, "provia-100f-style", "e6-standard", paper, "ra4-reversal")
    assert not p.notes
    rgb = p.wedge(fm, mid + STOP * np.array([-4.0, -1.0, 0.0, 1.0, 4.0]))
    assert rgb[2] == pytest.approx([0.18] * 3, abs=0.002)
    y = rgb @ printing.LUMA
    assert (np.diff(y) > 0).all() and y[0] < 0.02 and y[-1] == pytest.approx(1.0, abs=0.05)  # fully exposed paper is the white
    soft, _, _ = printer(lib, "portra-400-style", "c41-standard", paper)
    neg = soft.wedge(prepare(model(lib, "portra-400-style"), model(lib, "c41-standard")), np.log10(8 / 400) + STOP * np.array([-1.0, 1.0])) @ printing.LUMA
    assert y[3] / y[1] > neg[1] / neg[0]  # known for its contrast


# ---------------------------------------------------------------- B&W prints


def test_contrast_filters_order_the_contrast(lib):
    slopes = []
    for f in ("00", "0", "1", "2", "3", "4", "5"):
        p, fm, mid = bw(lib, contrast_filter=f)
        rgb = p.wedge(fm, mid + STOP * np.array([-1.0, 0.0, 1.0]))
        assert np.ptp(rgb, axis=1).max() < 1e-4  # silver is neutral
        d = reflection_density(rgb)
        assert d[1] == pytest.approx(-np.log10(0.18), abs=0.005)
        slopes.append(d[0] - d[2])
    assert (np.diff(slopes) > 0).all() and slopes[-1] > 2 * slopes[0]


def test_condenser_prints_silver_harder_but_not_dye(lib):
    def contrast(make, diffusion):
        p, fm, mid = make(lib, diffusion=diffusion)
        d = reflection_density(p.wedge(fm, mid + STOP * np.array([-0.5, 0.5])))
        return d[0] - d[1]

    assert 1.15 < contrast(bw, 0.0) / contrast(bw, 1.0) < 1.35  # Kodak calls it 20% for T-Max 100
    assert contrast(printer, 0.0) == pytest.approx(contrast(printer, 1.0), rel=1e-3)


# ---------------------------------------------------------------- pictures


def test_kernel_matches_the_plain_sum(lib):
    fm = prepare(model(lib, "portra-400-style"), model(lib, "c41-standard"))
    s = printing._Stack.of(fm)
    rng = np.random.default_rng(1)
    q = [rng.uniform(0, 1.5, 7).astype(np.float32) for _ in range(3)]
    w = rng.uniform(0, 1, (2, len(s.fixed)))
    left = [np.maximum(1 - a * i, 0) for a, i in zip(q, [1 / x.max_density for x in s.spectra], strict=True)]
    d = s.fixed + sum(np.outer(a, e) + np.outer(b, m) for a, b, e, m in zip(q, left, [x.dye for x in s.spectra], [x.mask for x in s.spectra], strict=True))
    assert np.allclose(s.light(q, w), 10.0**-d @ w.T, rtol=2e-3)


@pytest.mark.parametrize(("session", "output"), [("session-example", "print-ra4-neutral"), ("session-bw-example", "print-bw-multigrade")])
@pytest.mark.parametrize("grain", ["analytic_preview", "monte_carlo"])
def test_print_of_an_even_patch(lib, session, output, grain):
    from filmsim.io.raw import LinearImage
    from filmsim.presets.session import resolve_session
    from filmsim.render.interface import CancelToken
    from filmsim.render.physical import select_renderer
    from filmsim.schema.models import FilmFormat

    rs = resolve_session(lib, session).resolved
    rs.output = model(lib, output)
    rs.paper_stock = model(lib, rs.output.print.paper_stock)
    rs.paper_development = model(lib, rs.output.print.paper_development)
    rs.session.render.grain = grain
    rs.session.film.format = FilmFormat(label="tiny", width_mm=0.6, height_mm=0.4)
    renderer = select_renderer(rs, lib.curve_roots)
    flat = LinearImage(np.full((40, 60, 3), 0.18, np.float32), np.zeros((40, 60), bool))
    out = renderer.render(rs, flat, None, 1.0, CancelToken())
    assert "print on" in out.note
    assert np.median(out.data.reshape(-1, 3), axis=0) == pytest.approx([0.4613] * 3, abs=0.08)
    again = renderer.render(rs, flat, None, 1.0, CancelToken())
    assert np.array_equal(out.data, again.data)


def test_a_paper_negative_is_simulated_and_printed_from_a_scan(lib):
    from filmsim.io.raw import LinearImage
    from filmsim.presets.session import resolve_session
    from filmsim.render.interface import CancelToken
    from filmsim.render.physical import select_renderer

    rs = resolve_session(lib, "session-bw-example").resolved
    rs.stock, rs.development = model(lib, "paper-negative-multigrade"), model(lib, "bw-paper-standard")
    rs.output = model(lib, "scan-neutral")
    img = np.full((40, 60, 3), 0.18, np.float32)
    img[:, 20:40] = (0.36, 0.05, 0.02)  # red, which the paper hardly sees
    img[:, 40:] = 0.36

    def render():
        out = select_renderer(rs, lib.curve_roots).render(rs, LinearImage(img, np.zeros((40, 60), bool)), None, 1.0, CancelToken())
        return [float(np.median(out.data[:, s])) for s in (slice(2, 18), slice(22, 38), slice(42, 58))], out.note

    (grey, red, light), _ = render()
    assert red < 0.5 * grey < grey < light
    assert grey == pytest.approx(0.4613, abs=0.08)
    rs.output = model(lib, "print-bw-multigrade")
    rs.output.print.source = "film"  # not possible
    rs.paper_stock, rs.paper_development = model(lib, "multigrade-iv-rc-style"), model(lib, "bw-paper-standard")
    (grey, red, light), note = render()
    assert red < grey < light and "printed from a scan" in note


def test_the_filters_are_searched_for_once_per_film_and_paper(monkeypatch):
    from filmsim.presets.library import Library
    from filmsim.sim import printing
    from filmsim.sim.pipeline import prepare

    lib = Library()
    film, slow = (prepare(lib.resolve(f).model, lib.resolve("c41-standard").model) for f in ("portra-400-style", "ektar-100-style"))
    out = lib.resolve("print-ra4-neutral").model.print
    paper = prepare(lib.resolve(out.paper_stock).model, lib.resolve(out.paper_development).model)
    printing._PACKS.clear()
    calls, real = [], printing.Printer._neutral_pack
    monkeypatch.setattr(printing.Printer, "_neutral_pack", lambda *a: calls.append(1) or real(*a))

    def cc(film, **k):
        p = printing.Printer(paper, out.enlarger.model_copy(update=k), out.viewing)
        p.set_up(film, film)
        return p.cc.tolist()

    first = cc(film)
    assert cc(film) == cc(film, exposure_stops=1.0) == first and len(calls) == 1
    assert cc(slow) != first and len(calls) == 2
    assert cc(film, illuminant="D50") != first and len(calls) == 3
