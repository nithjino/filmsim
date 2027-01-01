"""Passthrough (no film, no developer), and the groups of the preset lists."""

from __future__ import annotations

import numpy as np
import pytest

from filmsim.io.raw import linear_to_srgb
from filmsim.presets import sidecar
from filmsim.presets.groups import MINE, OTHER, group_of, grouped, is_paper
from filmsim.presets.library import Library, PresetEntry
from filmsim.presets.session import resolve_session
from filmsim.render.interface import CancelToken, LinearImage, Rect
from filmsim.render.physical import _untouched, select_renderer
from filmsim.schema.models import Input, Scan


@pytest.fixture(scope="module")
def lib():
    return Library()


def picture():
    rng = np.random.default_rng(1)
    return LinearImage(rng.random((40, 60, 3), np.float32), np.zeros((40, 60), bool))


def render(lib, output, image, dev="passthrough-development", ev=0.0, roi=None, **scan):
    ses = resolve_session(lib, "session-example").resolved
    ses.stock, ses.development, ses.output = (lib.resolve(p).model for p in ("passthrough", dev, output))
    if scan:
        ses.output.scan = ses.output.scan.model_copy(update=scan)
    if ses.output.print is not None:
        ses.paper_stock, ses.paper_development = (lib.resolve(p).model for p in (ses.output.print.paper_stock, ses.output.print.paper_development))
    ses.session.input.exposure_offset_ev = ev
    return select_renderer(ses).render(ses, image, roi, 1.0, CancelToken())


def test_a_scan_is_the_picture_itself(lib):
    img = picture()
    out = render(lib, "scan-neutral", img, ev=-1.0)
    assert np.array_equal(out.data, linear_to_srgb(img.data * 0.5))
    assert "NO SIMULATION" in out.note
    pushed = render(lib, "scan-neutral", img, dev="c41-push-1", ev=-1.0)  # no developer either
    assert np.array_equal(out.data, pushed.data)
    assert render(lib, "scan-neutral", img, blur_px=2.0).data.std() < out.data.std()  # the scan's own settings still work


def test_the_label_says_whether_the_picture_was_adjusted(lib):
    assert "as it came in" in render(lib, "scan-neutral", picture()).note
    for out in (render(lib, "scan-neutral", picture(), ev=1.0), render(lib, "scan-neutral", picture(), blur_px=2.0)):
        assert "your adjustments only" in out.note and "as it came in" not in out.note
    same = {"wb_temperature_k": 5200.0, "custom_wb": (2.0, 1.0, 1.0), "lens": {"k1": 0.1}}  # not in use in these modes
    for changes, untouched in ((same, True), ({"white_balance": "temperature", "wb_temperature_k": 5200.0}, False), ({"wb_red_ev": 0.5}, False),
                               ({"tone": {"brightness": 2.0}}, False), ({"lens": {"correction": "manual", "k1": 0.1}}, False),
                               ({"highlights": {"reconstruction": "inpaint"}}, False), ({"noise": {"denoise_strength": 0.5}}, False)):
        assert _untouched(Input(**changes), Scan()) is untouched, changes


@pytest.mark.parametrize("output", ["print-ra4-neutral", "print-bw-multigrade", "print-cyanotype", "print-salt"])
def test_a_print_is_a_positive_with_mid_grey_in_place(lib, output):
    steps = 0.18 * 2.0 ** np.arange(-3, 3)
    ramp = np.repeat(np.repeat(steps, 12)[None, :, None], 40, 0).repeat(3, 2).astype(np.float32)
    out = render(lib, output, LinearImage(ramp, np.zeros(ramp.shape[:2], bool)))
    got = out.data.reshape(40, 6, 12, 3).mean(axis=(0, 2))
    assert (np.diff(got.mean(axis=1)) > 0).all()
    grey = got[3] @ [0.2126, 0.7152, 0.0722]
    assert "no film" in out.note
    if output != "print-cyanotype":  # nor is any grey neutral there
        assert grey == pytest.approx(float(linear_to_srgb(np.float32([0.18]))[0]), abs=0.02)
    if output == "print-ra4-neutral":
        assert np.ptp(got[3]) < 0.01


def test_colours_keep_their_order_on_colour_paper(lib):
    colours = np.float32([[0.5, 0.05, 0.05], [0.05, 0.4, 0.05], [0.05, 0.05, 0.5]])
    img = np.repeat(np.repeat(colours[:, None], 20, 1), 20, 0).reshape(60, 20, 3)
    out = render(lib, "print-ra4-neutral", LinearImage(img, np.zeros((60, 20), bool))).data.reshape(3, 20, 20, 3).mean(axis=(1, 2))
    assert out.argmax(axis=1).tolist() == [0, 1, 2]


def test_colours_without_blue_do_not_flood_the_paper(lib):
    from filmsim.sim.passthrough import PerfectNegative

    f = PerfectNegative(lib.resolve("passthrough").model)
    grey, black = (f.amounts(np.full((1, 3), v), True)[2][0] for v in (0.18, 0.0))
    assert black == 0 and 0.55 < grey < 0.8  # as in real colour negatives
    leaf = np.repeat(np.repeat(np.float32([[0.17, 0.26, 0.0]])[None], 30, 0), 30, 1)
    r, g, b = render(lib, "print-ra4-neutral", LinearImage(leaf, np.zeros((30, 30), bool))).data.mean(axis=(0, 1))
    assert g > 0.7 * r and g > b  # not red


def test_a_region_equals_the_same_part_of_the_whole(lib):
    img = picture()
    whole = render(lib, "print-ra4-neutral", img).data
    part = render(lib, "print-ra4-neutral", img, roi=Rect(10, 5, 30, 20)).data
    assert np.abs(part - whole[5:25, 10:40])[4:-4, 4:-4].max() < 2e-3


def film_print(lib, film, dev, output, source, image, stops=0.0):
    ses = resolve_session(lib, "session-example").resolved
    ses.stock, ses.development, ses.output = (lib.resolve(p).model for p in (film, dev, output))
    if ses.output.mode == "print":
        pr = ses.output.print
        pr.source = source
        ses.paper_stock, ses.paper_development = lib.resolve(pr.paper_stock).model, lib.resolve(pr.paper_development).model
    ses.development.push_pull_stops = stops
    return select_renderer(ses).render(ses, image, None, 1.0, CancelToken())


def wedge():
    steps = 0.18 * 2.0 ** np.arange(-2, 3)
    ramp = np.repeat(np.repeat(steps, 16)[None, :, None], 60, 0).repeat(3, 2).astype(np.float32)
    return LinearImage(ramp, np.zeros(ramp.shape[:2], bool))


def tones(out):
    return out.data.reshape(60, 5, 16, 3).mean(axis=(0, 2, 3))


@pytest.mark.parametrize("output", ["print-ra4-neutral", "print-bw-multigrade", "print-cyanotype", "print-salt"])
@pytest.mark.parametrize("film,dev", [("velvia-50-style", "e6-standard"), ("kodachrome-64-style", "k14-standard"),
                                      ("portra-400-style", "c41-standard"), ("tri-x-400-style", "d76-standard"),
                                      ("tintype-plate", "collodion-iron")])
def test_any_film_prints_as_a_positive(lib, film, dev, output):
    for source in ("auto", "scan"):
        out = film_print(lib, film, dev, output, source, wedge())
        assert (np.diff(tones(out)) > 0).all(), (source, tones(out))
        assert "gives a negative print" not in out.note


def test_auto_goes_through_a_scan_only_for_slides(lib):
    img = wedge()
    neg = {s: film_print(lib, "portra-400-style", "c41-standard", "print-ra4-neutral", s, img) for s in ("auto", "film", "scan")}
    assert np.array_equal(neg["auto"].data, neg["film"].data) and not np.array_equal(neg["scan"].data, neg["film"].data)
    pos = {s: film_print(lib, "velvia-50-style", "e6-standard", "print-ra4-neutral", s, img) for s in ("auto", "film", "scan")}
    assert np.array_equal(pos["auto"].data, pos["scan"].data) and "from a scan" in pos["auto"].note
    assert (np.diff(tones(pos["film"])) < 0).all() and "gives a negative print" in pos["film"].note


def test_a_print_from_a_scan_is_the_scan_printed_through_passthrough(lib):
    from filmsim.io.raw import srgb_to_linear

    img = wedge()
    scanned = film_print(lib, "provia-100f-style", "e6-standard", "scan-neutral", "", img)
    want = render(lib, "print-ra4-neutral", LinearImage(srgb_to_linear(scanned.data), img.clipped))
    got = film_print(lib, "provia-100f-style", "e6-standard", "print-ra4-neutral", "scan", img)
    assert np.abs(got.data - want.data).max() < 1e-5


def test_validation(lib):
    assert not lib.resolve("passthrough").issues
    e = PresetEntry("x", "stock", {**lib.get("passthrough").data, "id": "x", "kind": "paper"})
    assert any(i.is_error for i in lib.view([e]).resolve("x").issues)


# ---------------------------------------------------------------- groups


def test_every_builtin_has_a_group(lib):
    for t in ("stock", "development", "output", "session"):
        for e in lib.by_type(t):
            assert group_of(lib, e) not in (MINE, OTHER), e.id
    assert is_paper(lib, "salt-paper") and not is_paper(lib, "tintype-plate")
    order = [g for g, _ in grouped(lib, lib.by_type("stock"))]
    assert order[:3] == ["No simulation", "Generic", "Experimental"] and order[-1] == "Vintage"


def test_sidecars_from_before_the_group_field_still_match(lib):
    now = sidecar.snapshot(lib, "velvia-50-style")
    old = {k: v for k, v in now.items() if k != "group"}
    old["scan_profile"] = {"mode": "dyes"}  # without the later field ``neutral``
    assert "neutral" in now["scan_profile"]
    assert sidecar.same_look(old, now)
    assert not sidecar.same_look(old | {"box_iso": 51}, now)
