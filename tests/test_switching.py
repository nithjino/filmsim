"""Nothing of one image may end up in another's sidecar."""

from __future__ import annotations

import pytest

from filmsim.gui import render_controller as rc
from filmsim.io.raw import chart_source
from filmsim.presets import jsonio, sidecar
from test_gui import no_dialogs, win  # noqa: F401 - fixtures
from test_window import raws, w  # noqa: F401 - fixtures


def saved_input(image):
    return jsonio.loads(sidecar.sidecar_path(image).read_text(encoding="utf-8"))["input"]


@pytest.fixture
def two(w, raws, qtbot, monkeypatch):  # noqa: F811
    """a.raf is open and shown, with a lens and a filter; then b.raf is opened and not rendered yet."""
    def fake(path, half):
        s = chart_source(40, 60)
        s.is_raw = True
        develop = s.develop

        def with_lens(*a, **k):
            img = develop(*a, **k)
            img.focal_length_mm, img.sensor_width_mm, img.wb_gains = 35.0, 23.5, (2.0, 1.0, 0.5)
            return img

        s.develop = with_lens
        return s

    monkeypatch.setattr(rc, "open_source", fake)
    for n in ("b.raf", "a.raf"):
        w.open_image(str(raws / n))
    qtbot.waitUntil(lambda: w.input_panel.lens.focal == 35.0, timeout=20000)
    w.open_image(str(raws / "b.raf"))
    return w, raws / "b.raf"


def test_lens_buttons_wait_for_the_new_image(two):
    w, b = two  # noqa: F811
    before = saved_input(b)
    w.input_panel.lens._use()
    w.save_sidecar()
    assert saved_input(b) == before
    assert w.input_panel.lens.form.editors["focal_length_mm"].suggested is None


def test_white_balance_does_not_start_from_the_last_image(two):
    w, b = two  # noqa: F811
    wb = w.input_panel.wb
    wb._as_temperature()
    wb._mode_chosen(wb.mode.editor.findData("custom"))
    w.save_sidecar()
    found = saved_input(b)
    assert found["white_balance"] == "custom" and found["custom_wb"] == [1.0, 1.0, 1.0]


def test_a_click_on_the_last_picture_picks_nothing(two, qtbot):
    w, _ = two  # noqa: F811
    asked = []
    w.renderer.pool.start = asked.append
    w.renderer.pick("neutral", 0.5, 0.5)
    assert not asked
    del w.renderer.pool.start
    qtbot.waitUntil(lambda: not w.renderer._busy, timeout=20000)
    with qtbot.waitSignal(w.renderer.picked, timeout=20000):
        w.renderer.pick("neutral", 0.5, 0.5)


def test_the_last_image_leaves_the_screen_at_once(two):
    w, _ = two  # noqa: F811
    c, r = w.preview.canvas, w.renderer
    late = r.gen - 1  # a.raf's render
    assert c.after is None and c.message == "Opening b.raf" and w.histogram.levels is None
    n = r.renders
    r._done(late, object(), "a.raf")
    assert r.renders == n and c.after is None
