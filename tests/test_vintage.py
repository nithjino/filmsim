"""Plates and hand-coated papers, film exposed through its base, and the experimental stocks."""

from __future__ import annotations

import copy
import json
import sys

import numpy as np
import pytest

from conftest import REPO, builtin
from filmsim.presets.library import Library, new_entry
from filmsim.presets.session import resolve_session
from filmsim.render.interface import CancelToken, LinearImage
from filmsim.render.physical import PhysicalRenderer
from filmsim.schema.models import Stock
from filmsim.settings import spectral_grid
from filmsim.sim.emulsion import light_above
from filmsim.sim.pipeline import prepare, reference_curve
from filmsim.sim.positive import Plate

sys.path.insert(0, str(REPO / "tools"))
import make_experimental_stocks as ex  # noqa: E402
import make_vintage_stocks as mv  # noqa: E402
from preset_groups import labels  # noqa: E402

PLATES = [("daguerreotype-plate", "daguerreotype-mercury"), ("tintype-plate", "collodion-iron")]


def render(stock, dev, out="scan-neutral", rgb=((0.18, 0.18, 0.18),), size=48, **body):
    """Mean display colour of each even patch."""
    lib = Library()
    d = copy.deepcopy(lib.get("session-example").data)
    d["id"], d["output"] = "t", out
    d["film"] |= {"stock": stock, "development": dev}
    d |= body
    lib.add(new_entry(d))
    rs = resolve_session(lib, "t").resolved
    got = []
    for c in rgb:
        im = LinearImage(np.broadcast_to(np.float32(c), (size, size, 3)).copy(), np.zeros((size, size), bool))
        r = PhysicalRenderer().render(rs, im, None, 1.0, CancelToken())
        got.append(r.data.mean((0, 1)))
        note = r.note
    return np.array(got), note


@pytest.fixture(scope="module")
def experiments():
    return ex.presets()


def test_presets_are_what_the_tools_make(experiments):
    for path, p in mv.presets().items():
        assert builtin(f"{path}.json") == p | labels(p["id"]), path
    for p in experiments:
        assert builtin(f"stocks/{p['id']}.json") == p | labels(p["id"]), p["id"]


def test_every_new_preset_resolves_without_errors(experiments):
    lib = Library()
    for pid in [*(k.split("/")[1] for k in mv.presets()), *(p["id"] for p in experiments)]:
        assert not [i for i in lib.resolve(pid).issues if i.severity == "error"], pid


# ---------------------------------------------------------------- plates


def test_a_plate_shows_the_share_covered_by_silver():
    look = Plate((0.9, 0.8, 0.7), (0.1, 0.1, 0.1))
    d = np.repeat(np.float32([[0.0], [np.log10(2)], [6.0]]), 3, axis=1)
    assert np.allclose(look(d), [[0.1, 0.1, 0.1], [0.5, 0.45, 0.4], [0.9, 0.8, 0.7]], atol=1e-4)


@pytest.mark.parametrize(("stock", "dev"), PLATES)
def test_plates_are_positives_that_see_only_blue(stock, dev):
    st, dv = builtin(f"stocks/{stock}.json"), builtin(f"development/{dev}.json")
    y = mv.grey_look(st, dv, np.arange(-6.0, 6.1, 1.0))
    assert (np.diff(y) >= 0).all() and y[0] < 0.03
    assert mv.grey_look(st, dv)[0] == pytest.approx(mv.GREY, rel=0.02)  # at its rated speed
    seen, note = render(stock, dev, rgb=[(0.18, 0.18, 0.18), (0.02, 0.02, 0.4), (0.4, 0.02, 0.02)])
    grey, blue, red = seen.mean(axis=1)
    assert blue > grey > red and "reflected light" in note


def test_a_plate_can_be_scanned_as_a_negative_on_glass():
    out = {"overrides": {"stock": {}, "development": {}, "output": {"scan": {"invert": "always"}}}}
    _, note = render(*PLATES[1], **out)
    assert "reflected light" not in note


def test_mid_grey_is_held_when_a_plate_is_developed_longer():
    more = {"overrides": {"stock": {}, "development": {"contrast_scale": 1.4}, "output": {}}}
    a, b = render(*PLATES[1])[0], render(*PLATES[1], **more)[0]
    assert np.allclose(a, b, atol=0.02)


# ---------------------------------------------------------------- papers


@pytest.mark.parametrize(("out", "channel"), [("print-cyanotype", 2), ("print-salt", 0)])
def test_hand_coated_papers_have_white_paper_and_one_colour(out, channel):
    greys = [(v, v, v) for v in (0.005, 0.18, 0.9)]
    seen, _ = render("tri-x-400-style", "d76-standard", out, greys)
    dark, mid, light = seen
    assert (light > mid).all() and (mid > dark).all()
    assert light.min() > 0.7
    assert dark.argmax() == mid.argmax() == channel
    assert dark.mean() < 0.45


# ---------------------------------------------------------------- through the base


def test_light_through_the_base_meets_the_layers_the_other_way_round():
    st = Library().resolve("gold-200-style").model
    back = Library().resolve("experimental-redscale-gold").model
    g = spectral_grid()
    a, b = light_above(st, g), light_above(back, g)
    top, bottom = next(iter(a)), list(a)[-1]
    assert (a[top] == 1).all() and (b[bottom] == 1).all()
    blue = (g.wavelengths > 420) & (g.wavelengths < 470)
    assert b[top][blue].max() < 0.35  # behind the filter, the other layers and the masks


def test_redscale_shows_against_a_normal_scan():
    normal = render("gold-200-style", "c41-standard")[0][0]
    red = render("experimental-redscale-gold", "c41-standard")[0][0]
    assert np.ptp(normal) < 0.03
    assert red[0] > red[1] > red[2] + 0.1
    st = Library().resolve("gold-200-style").model
    assert not st.optics.through_base  # off by default


# ---------------------------------------------------------------- experiments


@pytest.mark.parametrize("stock", ["experimental-tri-x-colour", "experimental-swapped-dyes", "experimental-ortho-colour",
                                   "experimental-portra-no-antihalation"])
def test_experiments_keep_greys_grey(stock):
    seen, _ = render(stock, "c41-standard", rgb=[(0.18, 0.18, 0.18)])
    assert np.ptp(seen) < 0.05 and 0.38 < seen.mean() < 0.56


def test_swapped_dyes_and_ortho_change_what_red_looks_like():
    red = [(0.4, 0.04, 0.04)]
    assert render("portra-400-style", "c41-standard", rgb=red)[0][0].argmax() == 0
    assert render("experimental-swapped-dyes", "c41-standard", rgb=red)[0][0].argmax() != 0
    ortho = render("experimental-ortho-colour", "c41-standard", rgb=red)[0][0]
    assert ortho[0] < 0.35


def test_lomochrome_purple_shifts_colours_as_described():
    """Foliage to purple, blue to green, yellow to pink; red and grey stay."""
    rgb = [(0.18, 0.18, 0.18), (0.07, 0.12, 0.035), (0.2, 0.35, 0.65), (0.6, 0.45, 0.04), (0.4, 0.03, 0.03), (0.4, 0.7, 1.3)]
    grey, leaf, sky, yellow, red, bright_sky = render("lomochrome-purple-style", "c41-standard", rgb=rgb)[0]
    assert np.ptp(grey) < 0.01
    assert leaf[0] > leaf[2] > 1.4 * leaf[1]  # pinkish purple
    assert sky[1] > sky[2] > sky[0] + 0.2 and sky[1] - sky[2] < 0.25 * (sky[1] - sky[0])  # turquoise, not green
    assert np.ptp(bright_sky) < 0.2 and bright_sky.min() > 0.78  # pale with a stop more light
    assert min(yellow[0], yellow[2]) > 1.3 * yellow[1] and yellow[0] > yellow[2]
    assert red.argmax() == 0 and red[0] > 2 * max(red[1], red[2])
    # in a print, a leaf in the sun: a darker one sinks into the paper's teal black
    printed = render("lomochrome-purple-style", "c41-standard", out="print-ra4-neutral", rgb=[rgb[0], (0.14, 0.24, 0.07)])[0]
    assert np.ptp(printed[0]) < 0.03 and printed[1][2] > printed[1][1] and printed[1][0] > printed[1][1]


def test_lomochrome_purple_follows_the_colour_chart():
    """Lomography's scan is not ours, so its grey patches first set a tone curve for each channel.  The preset is more saturated than the chart on purpose."""
    patches = json.loads((REPO / "tools/film_data/lomochrome-purple-chart.json").read_text(encoding="utf-8"))["patches"].values()
    chart, film = (np.array([p[k] for p in patches]) / 255 for k in ("chart", "film"))
    linear = np.where(chart <= 0.04045, chart / 12.92, ((chart + 0.055) / 1.055) ** 2.4)
    got = np.array(render("lomochrome-purple-style", "c41-standard", rgb=[tuple(c) for c in linear * 2.0])[0])
    seen = np.stack([np.interp(got[:, c], got[:17:-1, c], film[:17:-1, c]) for c in range(3)], axis=1)
    assert np.sqrt(((seen - film)[:18] ** 2).mean()) < 0.11


def test_lomochrome_purple_has_a_greenish_base_without_an_orange_mask():
    from filmsim.sim.pipeline import layers_density, mean_density, prepare

    def base(stock):
        fm = prepare(Library().resolve(stock).model, Library().resolve("c41-standard").model)
        return layers_density(fm, mean_density(fm, np.array([-9.0]))[1])[0]

    r, g, b = base("lomochrome-purple-style")
    assert g < min(r, b)
    r, g, b = base("superia-xtra-400-style")
    assert b > g > r


def test_tri_x_grain_is_coarser_than_portras():
    from filmsim.sim.calibrate import calibrate

    dev = Library().resolve("c41-standard").model
    a, b = (calibrate(Library().resolve(p).model, dev).rms_granularity for p in ("portra-400-style", "experimental-tri-x-colour"))
    assert b > 1.05 * a


def test_curve_of_the_plates_is_a_negative():
    for s, d in PLATES:
        fm = prepare(Stock.model_validate(builtin(f"stocks/{s}.json")), Library().resolve(d).model)
        assert (reference_curve(fm).gamma > 0).all()


def test_the_stock_panel_shows_the_plate_and_redscale_settings(qtbot):
    from filmsim.gui.document import Document
    from filmsim.gui.panels.stock import BaseEditor

    lib = Library()
    d = copy.deepcopy(lib.get("session-example").data)
    d["film"] |= {"stock": "tintype-plate", "development": "collodion-iron"}
    lib.add(new_entry(d | {"id": "t"}))
    doc = Document(lib, "t")
    ed = BaseEditor(doc, "stock")
    qtbot.addWidget(ed)
    ed.show()
    ed.refresh()
    assert ed.profile.mode() == "plate" and ed.plate.isVisible() and not ed.matrix.isVisible()
    assert doc.lookup("stock", ("optics", "through_base")) is not None


def test_masked_kodachrome_has_a_mask_and_stays_as_fast():
    from filmsim.sim.pipeline import layers_density, mean_density, prepare

    lib = Library()
    own, masked = (lib.resolve(s).model for s in ("kodachrome-64-style", "experimental-masked-kodachrome"))
    k14, c41 = (lib.resolve(d).model for d in ("k14-standard", "c41-cross-process"))
    fm = prepare(masked, c41)
    r, g, b = layers_density(fm, mean_density(fm, np.array([-9.0]))[1])[0]
    assert b > g > r + 0.1  # orange
    mid = np.array([np.log10(8.0 / 64)])
    assert np.allclose(np.ravel(mean_density(prepare(own, k14), mid)[1]), np.ravel(mean_density(prepare(masked, k14), mid)[1]), rtol=0.02)
    seen, _ = render("experimental-masked-kodachrome", "c41-cross-process", rgb=[(0.18, 0.18, 0.18), (0.4, 0.04, 0.04)])
    assert np.ptp(seen[0]) < 0.03 and seen[1].argmax() == 0


# ---------------------------------------------------------------- slides that were never made

GREYS = [(0.18 * 2.0**k,) * 3 for k in (-3, -1, 0, 1, 3)]
RED, GREEN, SKY, LEAF = (0.4, 0.04, 0.04), (0.04, 0.25, 0.05), (0.2, 0.35, 0.65), (0.07, 0.12, 0.035)


@pytest.mark.parametrize(("bw", "colour", "dev", "own"), [("experimental-ektachrome-bw", "ektachrome-e100-style", "e6-standard", "e6-standard"),
                                                         ("experimental-kodachrome-bw", "kodachrome-64-style", "k14-bw", "k14-standard")])
def test_bw_slides_are_grey_with_the_tones_of_the_colour_film(bw, colour, dev, own):
    seen, note = render(bw, dev, rgb=[*GREYS, RED, GREEN, SKY])
    assert np.ptp(seen, axis=1).max() < 1e-3 and "no scan profile" not in note
    assert (np.diff(seen[:5, 1]) > 0.02).all()
    like = render(colour, own, rgb=GREYS)[0].mean(axis=1)
    assert np.abs(seen[:5, 1] - like).max() < 0.05


def test_bw_kodachrome_is_silver_and_sees_more_red_than_bw_ektachrome():
    k, e = (Library().resolve(f"experimental-{n}-bw").model for n in ("kodachrome", "ektachrome"))
    assert {lay.dye.forms for lay in k.layers if lay.role == "emulsion"} == {"silver"}
    assert {lay.dye.forms for lay in e.layers if lay.role == "emulsion"} == {"custom"}
    (kr, kg), (er, eg) = (render(f"experimental-{n}-bw", d, rgb=[RED, GREEN])[0][:, 1] for n, d in (("kodachrome", "k14-bw"), ("ektachrome", "e6-standard")))
    assert kr > 2 * kg and 0.8 < er / eg < 1.25


def test_a_black_layer_mutes_colours_on_the_light_box():
    seen, note = render("experimental-ektachrome-black-layer", "e6-standard", rgb=[GREYS[2], RED])
    plain = render("ektachrome-e100-style", "e6-standard", rgb=[GREYS[2], RED])[0]
    assert "no scan profile" not in note
    assert np.ptp(seen[0]) < 0.06 and abs(seen[0].mean() - plain[0].mean()) < 0.06
    assert seen[1].argmax() == 0 and np.ptp(seen[1]) < 0.85 * np.ptp(plain[1])


def test_the_light_box_reads_a_black_layer_as_grey():
    from filmsim.sim.pipeline import layers_density
    from filmsim.sim.positive import view

    lib = Library()
    stock = lib.resolve("experimental-ektachrome-black-layer").model
    # the light between the clouds of one layer isn't that between the clouds of three
    stock = stock.model_copy(update={"optics": stock.optics.model_copy(update={"light_path": False})})
    fm = prepare(stock, lib.resolve("e6-standard").model)
    clear = reference_curve(fm).d_clear
    only_black = [np.full(1, 1.0 if m.dye == "custom" else 0.0) for m in fm.layers]
    r = view(fm, clear)[0]((layers_density(fm, only_black) - clear).astype(np.float32))[0]
    assert np.ptp(r) < 0.01 and r.mean() == pytest.approx(0.1, abs=0.02)


def test_two_colour_slide_has_reds_and_blue_greens_only():
    grey, red, green, sky, yellow = render("experimental-two-colour-slide", "e6-standard", rgb=[GREYS[2], RED, GREEN, SKY, (0.5, 0.4, 0.03)])[0]
    assert np.ptp(grey) < 0.08 and np.ptp(yellow) < 0.12
    assert red[0] > 2.5 * max(red[1:])
    assert min(green[1:]) > green[0] and min(sky[1:]) > sky[0] + 0.1


def test_split_tone_has_cold_shadows_and_warm_highlights():
    seen = render("experimental-split-tone-slide", "e6-standard", rgb=GREYS)[0]
    assert (np.diff(seen[:, 1]) > 0).all()
    assert seen[0][2] > seen[0][0] and seen[3][0] > seen[3][2] + 0.05


def test_blue_aerochrome_turns_leaves_blue():
    grey, leaf, red = render("experimental-aerochrome-blue", "e6-standard", rgb=[GREYS[2], LEAF, RED])[0]
    assert np.ptp(grey) < 0.08
    assert leaf[2] > 2 * leaf[1] > leaf[0]
    assert red[1] < 0.1


def test_giant_grain_changes_the_grain_only():
    from filmsim.sim.calibrate import calibrate

    lib = Library()
    dev = lib.resolve("c41-standard").model
    a, b = (calibrate(lib.resolve(p).model, dev) for p in ("portra-400-style", "experimental-portra-giant-grain"))
    assert 3 < b.rms_granularity / a.rms_granularity < 5
    x, y = (render(p, "c41-standard", rgb=[*GREYS, RED])[0] for p in ("portra-400-style", "experimental-portra-giant-grain"))
    assert np.abs(x - y).max() < 0.03


def test_strong_couplers_give_purer_colours_and_the_same_grey():
    x, y = (render(p, "c41-standard", rgb=[GREYS[2], RED, GREEN])[0] for p in ("ektar-100-style", "experimental-ektar-strong-couplers"))
    assert np.abs(x[0] - y[0]).max() < 0.02
    assert (np.ptp(y[1:], axis=1) > np.ptp(x[1:], axis=1) + 0.05).all()


# ---------------------------------------------------------------- Autochrome

AUTOCHROME = ("autochrome-style", "bw-reversal")


@pytest.fixture(scope="module")
def mosaic():
    return Library().resolve("autochrome-style").model.screen


def test_autochrome_greys_are_neutral_and_colours_are_muted():
    (grey, red, green, blue), note = render(*AUTOCHROME, rgb=((0.18,) * 3, (0.4, 0.04, 0.04), (0.04, 0.25, 0.05), (0.03, 0.05, 0.35)), size=300,
                                            film=autochrome_film(120))
    assert "screen of 15 µm grains" in note and np.ptp(grey) < 0.02 and 0.40 < grey.mean() < 0.47
    for seen, c in ((red, 0), (green, 1), (blue, 2)):
        assert np.argmax(seen) == c and 0.1 < seen[c] - np.delete(seen, c).max() < 0.4


def autochrome_film(width_mm):
    d = copy.deepcopy(Library().get("session-example").data)["film"]
    return d | {"stock": AUTOCHROME[0], "development": AUTOCHROME[1], "format": {"label": "test", "width_mm": width_mm, "height_mm": width_mm}}


def test_grains_of_every_colour_get_the_same_grey(mosaic):
    from filmsim.schema.models import Development
    from filmsim.sim import screen
    from filmsim.sim.pipeline import prepare

    lib = Library()
    stock, dev = lib.resolve(AUTOCHROME[0]).model, lib.resolve(AUTOCHROME[1]).model
    assert isinstance(dev, Development)
    got = [prepare(b, dev).layers[0].pops[0].neutral_weight for b in screen.behind(stock)]
    assert np.ptp(got) < 0.001 * np.mean(got)
    np.testing.assert_allclose(prepare(stock, dev).layers[0].pops[0].neutral_weight, np.mean(got), rtol=1e-3)
    np.testing.assert_allclose(screen.shares(mosaic) @ screen.colours(mosaic), 1.0, atol=1e-9)  # the clear plate is white


def test_the_mosaic_is_the_same_at_every_scale_and_place(mosaic):
    from filmsim.sim import screen

    fine = screen.cover(mosaic, 200, 200, 2.0, (4000, 3000), 5)
    coarse = screen.cover(mosaic, 20, 20, 20.0, (400, 300), 5)
    assert np.abs(fine.reshape(20, 10, 20, 10, 3).mean(axis=(1, 3)) - coarse).mean() < 0.03
    part = screen.cover(mosaic, 50, 60, 2.0, (4100, 3070), 5)
    assert (np.abs(part - fine[70:120, 100:160]) > 1e-6).mean() < 0.01  # a sample on the edge of a grain may fall either way
    assert np.abs(screen.cover(mosaic, 200, 200, 2.0, (4000, 3000), 6) - fine).mean() > 0.1


def test_the_mosaic_has_the_shares_it_asks_for(mosaic):
    from filmsim.sim import screen

    got = screen.cover(mosaic, 200, 200, 100.0, (0, 0), 1).mean(axis=(0, 1))
    assert got.sum() == pytest.approx(screen.open_share(mosaic), abs=0.005) and 0.85 < got.sum() < 0.93
    np.testing.assert_allclose(got / got.sum(), screen.shares(mosaic), atol=0.005)
    # up close, a point is inside one grain or in the black between them
    close = screen.cover(mosaic, 200, 200, 0.2, (0, 0), 1)
    assert (close.max(axis=2) > 0.99).mean() + (close.sum(axis=2) < 0.01).mean() > 0.9


def test_autochrome_prints_through_a_scan():
    (a, b), _ = render(*AUTOCHROME, out="print-ra4-neutral", rgb=((0.05,) * 3, (0.5,) * 3), size=64, film=autochrome_film(120))
    assert b.mean() > a.mean() + 0.2  # not a negative


def test_a_colour_screen_needs_silver_and_different_colours():
    from filmsim.presets.validate import _Ctx, check_stock

    lib = Library()
    good = lib.resolve(AUTOCHROME[0]).data

    def errors(change):
        d = copy.deepcopy(good)
        change(d)
        ctx = _Ctx(d, None)
        check_stock(ctx, d, lib)
        return [i.message for i in ctx.issues if i.severity == "error"]

    assert errors(lambda d: None) == []
    assert "silver" in errors(lambda d: d["layers"][-1]["dye"].update(forms="cyan"))[0]
    assert "duplicate" in errors(lambda d: d["screen"]["elements"][0].update(id="green"))[0]
    assert "at least one" in errors(lambda d: d["screen"].update(elements=[]))[0]


def test_only_a_colour_screen_shows_its_settings(qtbot):
    from filmsim.gui.document import Document
    from filmsim.gui.panels.stock import BaseEditor

    for stock, dev, shown in ((*AUTOCHROME, True), ("tintype-plate", "collodion-iron", False)):
        lib = Library()
        d = copy.deepcopy(lib.get("session-example").data)
        d["film"] |= {"stock": stock, "development": dev}
        lib.add(new_entry(d | {"id": "t"}))
        ed = BaseEditor(Document(lib, "t"), "stock")
        qtbot.addWidget(ed)
        ed.show()
        ed.refresh()
        assert ed.screen.isVisible() == shown
