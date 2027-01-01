"""The Photo mode: the start page, the films' small pictures and the folded settings."""

from __future__ import annotations

import copy

import numpy as np
import pytest
import tifffile

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent

from filmsim.gui.main_window import TAB_DEV
from filmsim.gui.render_controller import UNREADABLE
from filmsim.gui.widgets.preset_browser import PID
from filmsim.presets.issues import Issue
from test_gui import ev, field, no_dialogs, set_spin, win  # noqa: F401 - fixtures


@pytest.fixture
def photo(tmp_path):
    p = tmp_path / "photos" / "a.tif"
    p.parent.mkdir()
    ramp = np.linspace(1000, 30000, 60)[None, :, None] * np.array([1.0, 0.7, 0.4])
    tifffile.imwrite(p, np.broadcast_to(ramp, (40, 60, 3)).astype(np.uint16), photometric="rgb")
    return p


def test_the_start_page_goes_when_there_is_something_to_see(win, photo, qtbot):  # noqa: F811
    win.show()
    assert win.centre.currentWidget() is win.start and not win.act_export.isEnabled() and not win.main_export.isEnabled()
    qtbot.waitUntil(lambda: win.renderer.idle, timeout=30000)
    assert win.histogram.levels is None  # nothing of the chart behind it
    win.set_mode("stock")
    assert win.centre.currentWidget() is win.preview  # a film can be made without a photo
    win.set_mode("photo")
    assert win.centre.currentWidget() is win.start
    win.start.chart_btn.click()
    assert win.centre.currentWidget() is win.preview and win.act_export.isEnabled() and win.histogram.levels is not None
    win.open_image(str(photo))
    win.close_image()
    assert win.centre.currentWidget() is win.start


def test_each_film_in_view_gets_a_picture_of_the_photo(win, photo, qtbot):  # noqa: F811
    b, made = win.browser, win.film_pictures
    win.show()
    qtbot.waitUntil(lambda: win.renderer.idle, timeout=30000)
    assert b.films_in_view() == []  # no photo
    win.open_image(str(photo))

    def ready():
        films = b.films_in_view()
        return bool(films) and win.renderer.idle and made.token is None and all(p in b.pictures for p in films)

    qtbot.waitUntil(ready, timeout=60000)
    films = b.films_in_view()
    assert len({b.pictures[p].size().toTuple() for p in films if b.pictures[p] is not None}) == 1
    before = {p: b.pictures[p] for p in films}
    other = next(p for p in films if p not in b.in_use())
    win.use_preset("stock", other)
    qtbot.waitUntil(lambda: win.renderer._film == win.library.get(other).name and ready(), timeout=60000)
    assert all(b.pictures[p] is before[p] for p in films)  # the same pictures: another film changes none
    assert len(made._kept) == len({*films, *b.films_in_view()})  # one more may have come into view
    set_spin(field(win, "session", ("input", "exposure_offset_ev")), -3.0)
    qtbot.waitUntil(lambda: ready() and all(b.pictures[p] is not before[p] for p in films), timeout=60000)
    a, c = (x[films[-1]].pixelColor(40, 20).lightness() for x in (before, b.pictures))
    assert c < a
    b.pictures_btn.click()
    assert b.films_in_view() == []


@pytest.mark.parametrize("film", ["velvia-100-style", "polaroid-600-style"])  # the second has a film format of its own
def test_the_small_picture_is_what_choosing_the_film_gives(win, film):  # noqa: F811
    doc = win.doc
    set_spin(field(win, "session", ("input", "exposure_offset_ev")), 1.0)
    doc.target("stock").set(("box_iso",), 320)  # an edit to the film in use, which goes with it
    data = copy.deepcopy(doc.session_entry.data)
    there = doc.with_film(film)
    assert doc.session_entry.data == data
    win.use_preset("stock", film)
    now = doc.sres.resolved
    assert there.stock == now.stock and there.session.film == now.session.film and there.session.input == now.session.input
    assert there.development == now.development
    assert now.development.id == win.library.get(film).data["developers"][0]


def test_a_film_brings_its_own_development_unless_another_was_chosen(win):  # noqa: F811
    doc = win.doc
    dev = lambda: doc.sres.session.data["film"]["development"]  # noqa: E731
    told = []
    doc.message.connect(told.append)
    win.use_preset("stock", "portra-400-style")
    assert dev() == "c41-standard" and not told  # it was that already
    doc.target("development").set(("time_scale",), 1.2)
    win.use_preset("stock", "velvia-100-style")
    assert dev() == "e6-standard" and not doc.effective_overrides("development")
    assert told[-1] == "Loaded velvia-100-style with e6-standard, edits to the previous development were dropped; can be undone"
    doc.undo_stack.undo()  # one step
    assert dev() == "c41-standard" and doc.effective_overrides("development") == {"time_scale": 1.2}
    doc.undo_stack.redo()
    win.use_preset("stock", "tri-x-400-style")
    win.use_preset("development", "tmax-standard")
    win.use_preset("stock", "t-max-100-style")
    assert dev() == "tmax-standard"  # this film can have it too
    win.use_preset("stock", "portra-400-style")
    win.use_preset("development", "c41-push-1")
    win.use_preset("stock", "velvia-100-style")
    assert dev() == "c41-push-1"  # chosen by hand
    win.use_preset("stock", "passthrough")
    assert dev() == "c41-push-1"  # has none
    win.use_preset("stock", "velvia-100-style")
    assert dev() == "e6-standard"


def test_a_film_with_anothers_development_is_offered_its_own(win):  # noqa: F811
    win.show()
    btn, dev = win.input_panel.own_btn, lambda: win.doc.sres.session.data["film"]["development"]
    win.use_preset("stock", "velvia-100-style")
    assert btn.isHidden()
    win.use_preset("development", "c41-standard")
    assert not btn.isHidden() and btn.text() == f"Use {win.library.get('e6-standard').name} instead"
    btn.click()
    assert dev() == "e6-standard" and btn.isHidden()


def test_an_unreadable_photo_is_tried_again_when_the_window_is_back(win, photo, qtbot):  # noqa: F811
    win.show()
    good = photo.read_bytes()
    photo.write_bytes(b"nothing")
    win.open_image(str(photo))
    qtbot.waitUntil(lambda: win.preview.canvas.message.startswith(UNREADABLE), timeout=30000)
    photo.write_bytes(good)
    win.isActiveWindow = lambda: True
    win.changeEvent(QEvent(QEvent.Type.ActivationChange))
    qtbot.waitUntil(lambda: win.preview.canvas.after is not None and win.renderer.idle, timeout=30000)
    assert not win.preview.canvas.message


def test_folds_say_that_something_in_them_is_in_use_and_open_for_a_problem(win, qtbot):  # noqa: F811
    win.show()
    white = next(f for f in win.input_panel.folds if f.title == "White balance")
    ed = field(win, "session", ("input", "wb_red_ev"))
    assert not ed.isVisible() and white.note.text() == ""
    set_spin(ed, 0.5)
    assert white.note.text() == "In use"
    ev(win, TAB_DEV)
    win.jump_to(Issue("error", "x", "input", idpath=("input", "wb_red_ev"), target="session"))
    qtbot.waitUntil(ed.isVisible, timeout=5000)
    white.head.click()
    assert not ed.isVisible()


def test_enter_uses_the_selected_film(win, qtbot):  # noqa: F811
    from PySide6.QtCore import Qt

    win.show()
    win.browser.select("stock", "gold-200-style")
    lw = win.browser.lists["stock"]
    qtbot.keyClick(lw, Qt.Key.Key_Return)
    assert win.doc.sres.session.data["film"]["stock"] == "gold-200-style" == lw.currentItem().data(PID)
