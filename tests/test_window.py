"""The main window around the panels: thumbnails, layout, problems, preset search, shortcuts."""

from __future__ import annotations

import copy
import json
import shutil
import sys

import numpy as np
import pytest
import tifffile
from PIL import Image
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QAccessible, QAction, QDropEvent, QImage
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QFileDialog,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QSlider,
    QTabBar,
    QWidget,
)

from filmsim import batch, settings
from filmsim.gui.main_window import TAB_DEV, TAB_INPUT, TAB_STOCK, MainWindow
from filmsim.gui.widgets import image_strip
from filmsim.gui.widgets.form import FieldEditor, field_label
from filmsim.gui.widgets.preset_browser import COUNT, PID, SPEED
from filmsim.io.raw import RASTER_EXTS, RAW_EXTS
from filmsim.presets import sidecar
from filmsim.presets.library import Library, load_file, new_entry
from filmsim.presets.paths import Ident
from test_gui import ev, no_dialogs, set_spin, win  # noqa: F401 - fixtures


@pytest.fixture
def raws(tmp_path, monkeypatch):
    """Files named like RAWs.  They hold TIFFs, so the preview can't show them."""
    d = tmp_path / "raws"
    d.mkdir()
    for n in ("c.raf", "a.raf", "b.raf"):
        tifffile.imwrite(d / n, np.full((40, 60, 3), 9000, np.uint16), photometric="rgb")
    (d / "export.jpg").write_bytes(b"")

    def picture(path):
        img = QImage(30, 20, QImage.Format.Format_RGB888)
        img.fill(Qt.GlobalColor.red)
        return img

    monkeypatch.setattr(image_strip, "thumbnail", picture)
    return d


@pytest.fixture
def w(win):  # noqa: F811
    yield win
    win.autosave.stop()
    win.renderer.timer.stop()
    win.renderer.wait()
    win.strip.stop()
    win.renderer.stop()
    win.renderer.finish()


def names(w):
    return [p.name for p in w.strip.images()]


def opened(w):
    e = w.doc.session_entry
    return e.image.name if e.image is not None else None


def test_a_folder_shows_its_raw_files_and_opens_none(w, raws, qtbot):
    assert w.open_folder(raws)
    assert names(w) == ["a.raf", "b.raf", "c.raf"] and opened(w) is None
    assert not list(raws.glob("*.rdv"))  # a batch would leave such an image alone

    def red():
        c = w.strip.list.item(0).icon().pixmap(150, 100).toImage().pixelColor(15, 10)
        return c.red() > 200 and c.green() < 50

    qtbot.waitUntil(red, timeout=5000)
    qtbot.waitUntil(lambda: w.docks["images"].windowTitle() == "Images", timeout=5000)


def test_the_strip_says_how_far_the_thumbnails_are(w, raws, monkeypatch, qtbot):
    def damaged(path):
        raise RuntimeError("not a picture")

    monkeypatch.setattr(image_strip, "thumbnail", damaged)
    told = []
    w.strip.reading.connect(told.append)
    w.open_folder(raws)
    qtbot.waitUntil(lambda: bool(told) and told[-1] == "", timeout=5000)
    assert told[0] == "Reading thumbnails, 0 of 3" and w.docks["images"].toggleViewAction().text() == "Images"


def test_click_and_step_through_the_images(w, raws):
    w.open_folder(raws)
    lw = w.strip.list
    lw.setCurrentItem(lw.item(1))
    lw.itemActivated.emit(lw.item(1))
    assert opened(w) == "b.raf" and (raws / "b.raf.rdv").exists()
    w.step_image(1)
    assert opened(w) == "c.raf" and lw.currentRow() == 2
    w.step_image(1)  # the end
    assert opened(w) == "c.raf"
    w.step_image(-1)
    w.step_image(-1)
    assert opened(w) == "a.raf"
    w.close_image()
    assert opened(w) is None and names(w) == ["a.raf", "b.raf", "c.raf"] and not lw.selectedItems()


def test_ctrl_click_selects_without_opening(w, raws):
    w.open_folder(raws)
    lw = w.strip.list
    lw.item(0).setSelected(True)
    lw.item(1).setSelected(True)
    assert opened(w) is None
    w.strip.batch_requested.emit(w.strip.images()[:2])
    assert [p.name for p in w.batch.images()] == ["a.raf", "b.raf"]
    assert w.mode == "shoot" and w.batch.isVisible() and not w.preview.isVisible()


def test_opening_an_image_brings_its_folder(w, raws, tmp_path):
    w.open_image(str(raws / "b.raf"))
    assert names(w) == ["a.raf", "b.raf", "c.raf"] and w.strip.list.currentRow() == 1
    other = tmp_path / "x.tif"
    shutil.copy(raws / "a.raf", other)
    w.open_image(str(other))
    assert names(w) == ["x.tif"]


def test_the_status_bar_says_which_image_is_open(w, raws, tmp_path):
    text = w.position_label.text
    assert text() == ""
    w.open_folder(raws)
    assert text() == ""  # none is open yet
    w.open_image(str(raws / "b.raf"))
    assert text() == "raws/b.raf (2/3)" and w.position_label.toolTip() == str(raws / "b.raf")
    w.step_image(1)
    assert text() == "raws/c.raf (3/3)"
    w.step_image(1)  # the end
    assert text() == "raws/c.raf (3/3)"
    w.close_image()
    assert text() == "" and w.position_label.toolTip() == ""
    folder = tmp_path / ("long" * 25)
    folder.mkdir()
    shutil.copy(raws / "a.raf", folder / "a.raf")
    w.open_image(str(folder / "a.raf"))
    assert text().endswith("a.raf (1/1)") and "…" in text()


def drop(w, *paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    w.dropEvent(QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


def test_drop_a_folder_an_image_or_several(w, raws, tmp_path):
    drop(w, raws)
    assert len(names(w)) == 3 and opened(w) is None
    drop(w, raws / "c.raf")
    assert opened(w) == "c.raf"
    drop(w, raws / "b.raf", raws / "a.raf")
    assert names(w) == ["b.raf", "a.raf"] and opened(w) == "b.raf"
    (tmp_path / "x.txt").write_text("x")
    drop(w, tmp_path / "x.txt")
    assert opened(w) == "b.raf" and "No images" in w.statusBar().currentMessage()


def test_thumbnail_of_a_broken_file_is_none(tmp_path):
    for n in ("x.raf", "x.jpg"):
        (tmp_path / n).write_bytes(b"not a picture")
        assert image_strip.thumbnail(tmp_path / n) is None


def test_thumbnail_from_a_raws_jpeg_is_upright(tmp_path, monkeypatch):
    import io
    from contextlib import nullcontext
    from types import SimpleNamespace

    def raw(jpeg):
        thumb = SimpleNamespace(format=image_strip.rawpy.ThumbFormat.JPEG, data=jpeg)
        return nullcontext(SimpleNamespace(extract_thumb=lambda: thumb, sizes=SimpleNamespace(flip=6)))  # the JPEG says it too: not turned twice

    exif, buf, px = Image.Exif(), io.BytesIO(), np.zeros((400, 600, 3), np.uint8)
    exif[274] = 6  # turn it clockwise
    px[:, :300, 0] = 255  # red on the left, which becomes the top
    Image.fromarray(px).save(buf, "JPEG", exif=exif)
    monkeypatch.setattr(image_strip.rawpy, "imread", lambda _: raw(buf.getvalue()))
    img = image_strip.thumbnail(tmp_path / "x.raf")
    assert (img.width(), img.height()) == (100, 150)
    assert img.pixelColor(50, 20).red() > 240 and img.pixelColor(50, 130).red() < 15
    monkeypatch.setattr(image_strip.rawpy, "imread", lambda _: raw(b"not a picture"))
    assert image_strip.thumbnail(tmp_path / "x.raf") is None


def field(w, key):
    """The Input tab's editor for ``key``; there must be exactly one in the window."""
    ev(w, TAB_INPUT)
    (ed,) = [e for e in w.inspector.findChildren(FieldEditor) if e.path[0] == "input" and e.path[-1] == key]
    return ed


def test_exposure_and_contrast_are_once_on_the_input_tab(w):
    exposure, contrast = field(w, "exposure_offset_ev"), field(w, "contrast")
    assert exposure.isVisible() and w.input_panel.isAncestorOf(exposure) and w.input_panel.isAncestorOf(contrast)
    ev(w, TAB_DEV)
    assert not exposure.isVisible() and not contrast.isVisible()


def test_no_name_or_notes_fields_but_notes_on_hover(w):
    for i in range(w.inspector.count()):
        ev(w, i)
    assert not [e.path for e in w.inspector.findChildren(FieldEditor) if e.path in (("name",), ("notes",))]  # the developer's name is a setting
    lw = w.browser.lists["stock"]
    tips = {lw.item(i).data(Qt.ItemDataRole.UserRole): lw.item(i).toolTip() for i in range(lw.count())}
    assert "Daylight on tungsten film" in tips["cinestill-800t-style"]


def test_problems_are_a_notice_and_a_window(w):
    assert w.problems.notice.text() == "No problems" and not w.problems.isVisible()
    w.problems.notice.click()
    assert w.problems.isVisible() and not w.problems.isModal()
    w.doc.target("stock").set(("layers", Ident("red"), "response"), {"mode": "target", "points": [[-2, 0.2], [-1, 1.0], [-1.5, 2.0]]})
    assert "1 error" in w.problems.notice.text()
    w.problems.close()


def test_layout_is_remembered_and_can_be_reset(w, qtbot):
    w.docks["images"].hide()
    w.close()
    assert settings.window()["state"]
    again = MainWindow()
    again._skip_close_check = True
    qtbot.addWidget(again)
    again.show()
    assert again.docks["images"].isHidden() and not again.docks["presets"].isHidden()
    again.reset_layout()
    assert not again.docks["images"].isHidden()
    again.close()


def test_each_mode_shows_its_own_panels_and_keeps_them(w, qtbot):
    def shown():
        return {name for name, d in w.docks.items() if not d.isHidden()}

    edits = w.doc.edit_mode
    w.mode_acts["stock"].trigger()
    assert shown() == {"inspector", "images"} and w.stock_panel.isVisible() and w.inspector.tabBar().isHidden()
    w.docks["images"].hide()
    w.mode_acts["shoot"].trigger()
    assert shown() == set() and w.batch.isVisible() and not w.act_export.isEnabled()
    w.mode_acts["photo"].trigger()
    assert shown() == {"presets", "histogram", "inspector", "images"} and w.input_panel.isVisible()
    w.mode_acts["stock"].trigger()
    assert shown() == {"inspector"} and w.doc.edit_mode == edits
    w.close()
    again = MainWindow()
    again._skip_close_check = True
    qtbot.addWidget(again)
    again.show()
    assert again.mode == "photo" and not again.docks["images"].isHidden()
    again.set_mode("stock")
    assert again.docks["images"].isHidden()
    again.close()


def test_the_window_keeps_its_width_when_the_mode_changes(w):
    w.resize(1280, 800)
    for mode in ("stock", "photo", "shoot", "stock", "photo"):
        w.set_mode(mode)
        assert w.width() == 1280, mode


def test_a_problem_brings_the_mode_with_its_field(w):
    w.set_mode("shoot")
    w.doc.target("stock").set(("layers", Ident("red"), "response"), {"mode": "target", "points": [[-2, 0.2], [-1, 1.0], [-1.5, 2.0]]})
    w.jump_to(next(i for i in w.doc.sres.issues if i.is_error))
    assert w.mode == "stock" and w.stock_panel.isVisible()
    w.set_mode("shoot")
    w.find_preset()
    assert w.mode == "photo"


def test_opening_an_image_leaves_shoot_and_a_drop_there_fills_the_list(w, raws):
    w.set_mode("shoot")
    drop(w, raws)
    assert w.mode == "shoot" and len(w.batch.images()) == 3 and opened(w) is None
    row = w.batch.list.topLevelItem(1)
    w.batch.list.itemDoubleClicked.emit(row, 0)
    assert w.mode == "photo" and opened(w) == row.text(0)


def test_a_bad_saved_layout_does_no_harm(qtbot):
    settings.save_window({"geometry": "???", "state": 5})
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    assert w.docks["inspector"].isVisible()
    w._skip_close_check = True
    w.close()


def rows(lw):
    return [lw.item(i).data(Qt.ItemDataRole.UserRole) or lw.item(i).text() for i in range(lw.count())]


def test_search_filters_every_tab(w):
    b = w.browser
    everything = rows(b.lists["stock"])
    b.search.setText("PORTRA kodak")
    assert rows(b.lists["stock"]) == ["Kodak", "portra-160-style", "portra-400-style", "portra-800-style"]
    b.search.setText("endura")  # only papers and what prints on them
    assert b.current_tab() != "stock" and "endura-premier-style" in rows(b.lists["paper"])
    b.search.setText("microphen")  # a developer
    assert "fomapan-200-style" in rows(b.lists["stock"])
    b.search.setText("zzz")
    assert rows(b.lists["stock"]) == ["No matches"]
    b.select("stock", "gold-200-style")  # hidden by the search
    assert not b.search.text() and b.current_entry().id == "gold-200-style" and rows(b.lists["stock"]) == everything


def test_groups_close_and_open(w, qtbot):
    b, lw = w.browser, w.browser.lists["stock"]
    w.show()
    w.use_preset("stock", "gold-200-style")
    head = lambda name: next(it for it in map(lw.item, range(lw.count())) if it.text() == name and it.data(PID) is None)  # noqa: E731
    everything = rows(lw)
    lw.scrollToItem(head("Kodak"))
    spot = lw.visualItemRect(head("Kodak")).center()
    qtbot.mouseClick(lw.viewport(), Qt.MouseButton.LeftButton, pos=spot)
    qtbot.waitUntil(lambda: "gold-200-style" not in rows(lw), timeout=2000)
    assert "Kodak" in rows(lw) and len(rows(lw)) > 20 and head("Kodak").data(SPEED) == "In use"
    assert b.name_label.text() == w.library.get("gold-200-style").name  # still the one in use
    b.search.setText("gold")
    assert "gold-200-style" in rows(lw)  # a search looks everywhere
    b.search.clear()
    w._save_layout()
    b.closed = set()
    w._restore_layout()
    assert "gold-200-style" not in rows(lw)
    lw.setCurrentItem(head("Kodak"))
    qtbot.keyClick(lw, Qt.Key.Key_Right)
    assert rows(lw) == everything
    b._fold_all("stock", True)
    assert all(lw.item(i).data(PID) is None for i in range(lw.count()))
    b.select("stock", "gold-200-style")
    assert b.current_entry().id == "gold-200-style" and "portra-400-style" in rows(lw) and "velvia-100-style" not in rows(lw)


def test_films_can_be_chosen_by_process(w):
    b, lw = w.browser, w.browser.lists["stock"]
    b.tags._fill()
    found = [a.data() or a.text() for a in b.tags.menu.actions()]
    assert found[1:7] == ["Process", "C-41", "E-6", "ECN-2", "K-14", "Instant"]
    b.tags.set_tag("E-6", True)
    assert "velvia-100-style" in rows(lw) and "portra-400-style" not in rows(lw)
    b.tags.clear()
    brews = next(a.menu() for a in b.tags.menu.actions() if a.menu())
    assert brews.title() == "Developer" and "Microphen" in [a.data() for a in brews.actions()] and "B&W" not in [a.data() for a in brews.actions()]
    next(a for a in brews.actions() if a.data() == "Microphen").trigger()
    found = {pid for _, pid in ((lw.item(i).text(), lw.item(i).data(PID)) for i in range(lw.count())) if pid}
    assert "fomapan-200-style" in found and "gold-200-style" not in found
    assert next(a.text() for a in brews.actions() if a.data() == "Microphen") == f"Microphen  ({len(found)})"
    assert sum(lw.item(i).data(COUNT) or 0 for i in range(lw.count())) == len(found)  # the numbers beside the headings
    b.tags.clear()
    b.select("stock", "gold-200-style")
    marks = next(a.menu() for a in b.menu(lw.currentItem()).actions() if a.menu())
    assert "E-6" not in [a.data() for a in marks.actions()]  # no tag to give a film


def test_a_photo_does_not_need_a_wider_window(w, tmp_path, qtbot):
    w.show()
    widths = []
    for name in ("a", "a long name " * 15):
        p = tmp_path / f"{name}.tif"
        tifffile.imwrite(p, np.full((400, 600, 3), 9000, np.uint16), photometric="rgb")
        w.open_image(str(p))
        qtbot.waitUntil(lambda: w.renderer.idle, timeout=30000)
        widths.append(w.minimumSizeHint().width())
    assert widths[1] <= widths[0] + 100  # the whole name takes far more; the rest depends on the font and on what is going on


def test_every_control_has_a_name_for_a_screen_reader(w):
    kinds = QAbstractButton, QComboBox, QAbstractSpinBox, QSlider, QLineEdit, QAbstractItemView, QProgressBar
    inside = QAbstractSpinBox, QComboBox, QTabBar, QAbstractItemView, QLineEdit  # parts of another control
    nameless = [f"{type(x.parent()).__name__} > {type(x).__name__} {x.toolTip()}" for x in w.findChildren(QWidget)
                if isinstance(x, kinds) and not isinstance(x, QHeaderView) and not isinstance(x.parent(), inside) and not isinstance(x.parent().parent(), QComboBox)
                and not x.isHidden() and not (x.accessibleName() if isinstance(x, QComboBox) else  # Qt gives its value otherwise
                                              QAccessible.queryAccessibleInterface(x).text(QAccessible.Text.Name))]
    assert not nameless
    said = {x.buddy() for x in w.findChildren(QLabel)}  # on macOS and Linux, Qt gives the value of a list as its name, and the label only as its buddy
    assert not [x.accessibleName() for x in w.findChildren(QComboBox) if x not in said and not x.accessibleDescription() and not x.toolTip()]


def test_right_click_menu(w):
    b = w.browser
    texts = lambda m: {a.text(): a.isEnabled() for a in m.actions() if a.text()}  # noqa: E731
    lw = b.lists["stock"]
    assert list(texts(b.menu(lw.item(0)))) == ["Close all groups", "Open all groups", "New", "Import…"]  # a heading
    b.select("stock", "gold-200-style")
    m = b.menu(lw.currentItem())
    t = texts(m)
    assert t["Duplicate"] and t["Derive"] and not t["Rename"] and not t["Delete"]
    next(a for a in m.actions() if a.text() == "Use").trigger()
    assert w.doc.sres.parts["stock"].id == "gold-200-style"


def test_view_shortcuts_drive_the_preview(w):
    acts = {a.text(): a for a in w.findChildren(QAction)}
    acts["Before/after"].trigger()
    acts["Show Clipping Pixels"].trigger()
    assert w.preview.canvas.split and w.preview.canvas.show_clipped and acts["Before/after"].isChecked()
    keys = [a.shortcut().toString() for a in acts.values() if not a.shortcut().isEmpty()]
    assert len(keys) == len(set(keys))


def test_labels_leave_out_the_unit():
    assert field_label("exposure_offset_ev", "EV") == "Exposure offset"
    assert field_label("thickness_um", "µm") == "Thickness"
    assert field_label("fog_probability") == "Fog probability"
    assert field_label("r") == "Red"


def test_inherited_values_do_not_look_disabled(w):
    ev(w, TAB_DEV)
    fe = w.dev_panel.form.editors["contrast_scale"]
    assert fe.name.font().italic() and not fe.editor.styleSheet() and fe.editor.isEnabled()
    ev(w, TAB_INPUT)


def test_lists_are_only_filled_again_when_something_in_them_changed(w, monkeypatch):
    filled, real = [], w.browser.refresh
    monkeypatch.setattr(w.browser, "refresh", lambda: filled.append(1) or real())
    film = w.doc.sres.session.data["film"]["stock"]
    w.on_changed()
    assert not filled
    w.doc.edit(w.library.get(film), "name", lambda d: d.update(name="Another name"))
    lw = w.browser.lists["stock"]
    assert filled and any(lw.item(i).text() == "Another name ●" for i in range(lw.count()))
    w.doc.undo_stack.undo()
    assert not any("Another name" in lw.item(i).text() for i in range(lw.count()))
    other = next(i for i in ("portra-400-style", "tri-x-400-style") if i != film)
    w.use_preset("stock", other)
    assert w.browser._used["stock"] == other


def test_dirty_follows_the_data():
    e = Library().get("gold-200-style")
    assert not e.dirty and not e.dirty
    old = e.data["box_iso"]
    e.data["box_iso"] = old + 1
    assert e.dirty
    e.data["box_iso"] = old
    assert not e.dirty
    e.data["layers"][0]["thickness_um"] += 1  # deep inside, same object
    assert e.dirty
    e.mark_saved()
    assert not e.dirty


def test_sidecar_suffix_can_be_dropped(w, raws):
    w.open_image(str(raws / "a.raf"))
    w.open_image(str(raws / "b.raf"))
    drop(w, sidecar.sidecar_path(raws / "a.raf"))
    assert opened(w) == "a.raf"


def test_space_steps_through_the_images(w, raws, qtbot):
    w.open_folder(raws)
    w.activateWindow()
    qtbot.keyClick(w, Qt.Key.Key_Space)
    assert opened(w) == "a.raf"
    qtbot.keyClick(w, Qt.Key.Key_Space)
    assert opened(w) == "b.raf"
    qtbot.keyClick(w, Qt.Key.Key_Space, Qt.KeyboardModifier.ShiftModifier)
    assert opened(w) == "a.raf"


def test_space_after_typing_a_number_keeps_it_with_its_image(w, raws, qtbot):
    w.open_image(str(raws / "a.raf"))
    spin = field(w, "exposure_offset_ev").editor.spin
    spin.setFocus()
    spin.selectAll()
    qtbot.keyClicks(spin, "1.5")  # not confirmed with Enter
    qtbot.keyClick(spin, Qt.Key.Key_Space)
    assert opened(w) == "b.raf" and spin.value() == 0
    qtbot.keyClick(spin, Qt.Key.Key_Space, Qt.KeyboardModifier.ShiftModifier)
    assert opened(w) == "a.raf" and spin.value() == 1.5


def test_space_is_typed_in_text(w, raws, qtbot):
    w.open_image(str(raws / "a.raf"))
    w.browser.search.setFocus()
    qtbot.keyClicks(w.browser.search, "gold 200")
    assert w.browser.search.text() == "gold 200" and opened(w) == "a.raf"


def test_variation_rows(w):
    film = lambda: w.doc.sres.resolved.session.film  # noqa: E731
    ev(w, TAB_DEV)
    row = w.dev_panel.variation
    assert not row.on.isChecked() and not row.seed.isEnabled()
    row.on.click()
    row.seed.setValue(77)
    assert film().development_variation.on and film().development_variation.seed == 77 and not film().stock_variation.on
    assert "instead of 3:15" in row.info.text()
    row.new_btn.click()
    assert film().development_variation.seed != 77
    ev(w, TAB_STOCK)
    w.stock_panel.variation.on.click()
    w.use_preset("stock", "gold-200-style")  # another film: the choice and its seed stay
    assert film().stock_variation.on
    w.doc.undo_stack.undo()
    w.doc.undo_stack.undo()
    assert not film().stock_variation.on and not w.stock_panel.variation.on.isChecked()


def test_variation_is_kept_with_the_image(w, raws):
    w.open_image(str(raws / "a.raf"))
    w.stock_panel.variation._set("on", True, False)
    w.stock_panel.variation._set("seed", 99, False)
    w.open_image(str(raws / "b.raf"))
    assert not w.doc.sres.resolved.session.film.stock_variation.on
    w.open_image(str(raws / "a.raf"))
    v = w.doc.sres.resolved.session.film.stock_variation
    assert v.on and v.seed == 99


def test_open_dialogs_start_in_the_last_folder(w, raws, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda _p, _t, d, *_: asked.append(d) or ("", "")))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", staticmethod(lambda _p, _t, d, *_: asked.append(d) or ([], "")))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda _p, _t, d, *_: asked.append(d) or ""))

    def ask():
        asked.clear()
        w.ask_image()
        w.ask_folder()
        w.batch._ask_images()
        w.batch._ask_folder()
        return set(asked)

    assert ask() == {""}
    w.open_folder(raws)
    assert ask() == {str(raws)}
    other = tmp_path / "other"
    other.mkdir()
    shutil.copy(raws / "a.raf", other / "x.tif")
    w.open_image(str(other / "x.tif"))
    w.close_image()
    assert ask() == {str(other)}
    settings.save_window({})  # other settings leave it alone
    assert settings.last_folder() == str(other)
    shutil.rmtree(other)  # e.g. a drive that isn't connected
    assert ask() == {""}


def test_only_adjusted_images_are_marked(w, raws, qtbot):
    a, b, c = (raws / f"{n}.raf" for n in "abc")
    w.open_folder(raws)
    settled = lambda *want: qtbot.waitUntil(lambda: [w.strip.state_of(p) for p in (a, b, c)] == list(want), timeout=5000)  # noqa: E731
    settled("unopened", "unopened", "unopened")
    w.open_image(str(a))
    settled("opened", "unopened", "unopened")
    set_spin(field(w, "exposure_offset_ev"), 1.0)
    w.save_sidecar()
    settled("adjusted", "unopened", "unopened")
    dot = lambda i: w.strip.list.item(i).icon().pixmap(150, 100).toImage()  # noqa: E731
    assert dot(0) != dot(1) and "Adjusted" in w.strip.list.item(0).toolTip()
    w.doc.undo_stack.undo()
    w.doc.set_session_value(("render", "preview_scale"), 0.25)  # not part of the picture
    w.save_sidecar()
    settled("opened", "unopened", "unopened")
    set_spin(field(w, "exposure_offset_ev"), 1.0)
    w.open_image(str(b))
    w.open_folder(raws)  # read again from the files
    settled("adjusted", "opened", "unopened")
    w.doc.apply_session("session-bw-example")  # another preset is a new start
    w.save_sidecar()
    settled("adjusted", "opened", "unopened")
    sidecar.sidecar_path(c).write_text("{ broken", encoding="utf-8")
    w.strip.refresh_marks()
    settled("adjusted", "opened", "unreadable")


def test_a_changed_preset_marks_nothing_and_a_batch_starts_afresh(tmp_path):
    lib = Library()
    p = lib.get("session-example")
    img = tmp_path / "a.tif"
    img.write_bytes(b"x")
    batch.apply_preset(lib, [img], "session-example")
    p.data["input"]["exposure_offset_ev"] = 2.0
    assert sidecar.state(img)[0] == "opened"
    e = load_file(sidecar.sidecar_path(img))
    e.data["input"]["tone"]["contrast"] = 1.5
    lib.save(e)
    assert sidecar.state(img)[0] == "adjusted"
    batch.apply_preset(lib, [img], "session-example", overwrite=True)
    assert sidecar.state(img)[0] == "opened"


def test_older_sidecars_are_compared_with_their_preset(w, raws, qtbot):
    for n, ev_ in (("a", 0.0), ("b", 1.0)):
        image = raws / f"{n}.raf"
        d = sidecar.freeze(sidecar.blank(image, "session-example"), w.library)
        d["input"]["exposure_offset_ev"] = ev_
        del d["start"], d["film"]["stock_variation"]  # newer than the file
        sidecar.sidecar_path(image).write_text(json.dumps(d), encoding="utf-8")
    w.open_folder(raws)
    qtbot.waitUntil(lambda: [w.strip.state_of(p) for p in w.strip.images()] == ["opened", "adjusted", "unopened"], timeout=5000)


def test_new_and_renamed_presets_are_named_as_typed(w, monkeypatch):
    from filmsim.gui.widgets import preset_browser

    typed = iter(["my-film", "my-other-film", "my-derived-film"])
    monkeypatch.setattr(preset_browser, "ask_id", lambda *_: next(typed))
    w.browser.select("stock", "gold-200-style")
    assert w.browser.duplicate().name == "my-film"
    w.browser.rename()
    assert w.library.get("my-film") is None and w.library.get("my-other-film").name == "my-other-film"
    w.browser.select("stock", "my-other-film")
    assert w.browser.derive().name == "my-derived-film"


def test_an_imported_preset_cannot_leave_the_preset_folder(w, tmp_path, monkeypatch, no_dialogs):  # noqa: F811
    f, root = tmp_path / "in.json", w.library.user_root.path
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *_: (str(f), "")))
    for pid in ("good-film", "../../config"):
        f.write_text(json.dumps({"schema_version": 1, "type": "stock", "id": pid, "name": pid, "inherits": "gold-200-style"}), encoding="utf-8")
        w.browser.import_()
    assert w.library.get("good-film").path == root / "stocks" / "good-film.json"
    assert w.library.get("../../config") is None and "can't be a preset id" in no_dialogs[-1]
    assert not (root / "stocks" / "../../config.json").exists()


def test_deleting_a_preset_names_those_that_need_it(w, monkeypatch):
    from filmsim.gui.widgets import preset_browser

    typed, asked = iter(["my-film", "my-variant"]), []
    monkeypatch.setattr(preset_browser, "ask_id", lambda *_: next(typed))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a: asked.append(a[2]) or QMessageBox.StandardButton.Yes))
    w.browser.select("stock", "gold-200-style")
    w.browser.duplicate()
    w.browser.derive()
    for pid in ("my-film", "my-variant"):
        w.browser.select("stock", pid)
        path = w.library.get(pid).path
        w.browser.delete()
        assert w.library.get(pid) is None and not path.exists()
    assert "stop working: my-variant" in asked[0] and "stop working: untitled-session" in asked[1]


def test_renaming_brings_back_a_hidden_built_in_or_changes_nothing(w, monkeypatch, no_dialogs):  # noqa: F811
    from filmsim.gui.widgets import preset_browser

    lib, pid = w.library, "gold-200-style"
    mine = lib.user_root.path / "stocks" / f"{pid}.json"
    mine.parent.mkdir(parents=True, exist_ok=True)
    mine.write_text(json.dumps({**lib.get(pid).data, "notes": "mine"}), encoding="utf-8")
    lib._add_loaded(load_file(mine, lib.user_root))
    monkeypatch.setattr(preset_browser, "ask_id", lambda *_: "my-gold")
    w.browser.refresh()
    w.browser.select("stock", pid)
    with monkeypatch.context() as m:
        m.setattr(lib, "save", lambda *_: (_ for _ in ()).throw(PermissionError("read-only folder")))
        w.browser.rename()
    assert "read-only folder" in no_dialogs[-1] and lib.get("my-gold") is None and lib.get(pid).data["id"] == pid and mine.exists()
    w.browser.rename()
    assert lib.get(pid).builtin and lib.get("my-gold").data["notes"] == "mine" and lib.get("my-gold").shadows is None
    assert not mine.exists() and mine.with_name("my-gold.json").exists()


def test_copy_settings_except_exposure_and_tone(w, raws, qtbot, monkeypatch):
    a, b, c = (raws / f"{n}.raf" for n in "abc")
    read = lambda p: json.loads(sidecar.sidecar_path(p).read_text(encoding="utf-8"))  # noqa: E731
    w.open_image(str(b))
    set_spin(field(w, "exposure_offset_ev"), 2.0)
    w.open_image(str(a))
    set_spin(field(w, "exposure_offset_ev"), -1.0)
    w.use_preset("stock", "gold-200-style")
    w.stock_panel.variation._set("on", True, False)
    w.doc.set_session_value(("render", "seed"), 4321)
    lw = w.strip.list
    entry = lambda i: next(x for x in w.strip.menu(lw.item(i)).actions() if x.text().startswith("Copy settings"))  # noqa: E731
    assert not entry(0).isEnabled()  # onto itself
    lw.selectAll()
    act = entry(1)
    assert act.isEnabled() and act.text() == "Copy settings of a.raf to 2 images"
    asked = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *x: asked.append(x[2]) or QMessageBox.StandardButton.No))
    before = read(b)
    act.trigger()
    assert asked[0].startswith("2 images will get the film, development and output of a.raf") and "1 adjusted" in asked[0] and read(b) == before and not sidecar.sidecar_path(c).exists()
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *_: QMessageBox.StandardButton.Yes))
    act.trigger()
    src = read(a)
    for p, ev_ in ((b, 2.0), (c, 0.0)):
        d = read(p)
        assert d["input"]["exposure_offset_ev"] == ev_ and d["input"]["path"] == d["name"] == p.name and d["id"] != src["id"]
        assert all(d[k] == src[k] for k in src if k not in ("id", "name", "input"))
        assert d["film"]["stock"] == d["presets"]["stock"]["id"] == "gold-200-style" and d["film"]["stock_variation"]["on"] and d["render"]["seed"] == 4321
    assert src["input"]["exposure_offset_ev"] == -1 and opened(w) == "a.raf"
    qtbot.waitUntil(lambda: w.strip.state_of(c) == "adjusted", timeout=5000)
    w.open_image(str(b))
    s = w.doc.sres.resolved.session
    assert s.film.stock == "gold-200-style" and s.input.exposure_offset_ev == 2 and not w.doc.dirty_entries()


def test_copy_settings_keeps_files_it_cannot_read(w, raws):
    sidecar.sidecar_path(raws / "b.raf").write_text("{ broken", encoding="utf-8")
    w.open_image(str(raws / "a.raf"))
    rep = batch.copy_settings(w.library, w.doc.session_entry.data, [raws / "b.raf", raws / "gone.raf", raws / "c.raf"])
    assert [i.status for i in rep.items] == ["failed", "failed", "done"]
    assert sidecar.sidecar_path(raws / "b.raf").read_text(encoding="utf-8") == "{ broken"


def test_copy_settings_keeps_inherited_input_settings(w, raws):
    look = copy.deepcopy(w.library.get("session-example").data)
    look.update({"id": "bright"})
    look["input"]["exposure_offset_ev"] = 1.5
    w.library.add(new_entry(look))
    b = raws / "b.raf"
    sidecar.sidecar_path(b).write_text(json.dumps(sidecar.blank(b, "bright")), encoding="utf-8")
    w.open_image(str(raws / "a.raf"))
    assert batch.copy_settings(w.library, w.doc.session_entry.data, [b]).summary() == "1 done"
    assert json.loads(sidecar.sidecar_path(b).read_text(encoding="utf-8"))["input"]["exposure_offset_ev"] == 1.5


def test_a_click_selects_and_a_double_click_opens(w, raws, qtbot):
    w.open_image(str(raws / "a.raf"))
    lw = w.strip.list
    tip = lambda i: lw.item(i).toolTip()  # noqa: E731
    assert "Open now" in tip(0) and "Open now" not in tip(1)
    at = lambda i: lw.visualItemRect(lw.item(i)).center()  # noqa: E731
    left = Qt.MouseButton.LeftButton
    qtbot.mouseClick(lw.viewport(), left, pos=at(1))
    assert opened(w) == "a.raf" and [i.text() for i in lw.selectedItems()] == ["b.raf"]
    assert not sidecar.sidecar_path(raws / "b.raf").exists() and "Open now" in tip(0)
    qtbot.mouseDClick(lw.viewport(), left, pos=at(1))
    assert opened(w) == "b.raf" and "Open now" in tip(1) and "Open now" not in tip(0)
    qtbot.mouseClick(lw.viewport(), left, pos=at(2))
    qtbot.keyClick(lw, Qt.Key.Key_Return)
    assert opened(w) == "c.raf"
    w.close_image()
    assert not any("Open now" in tip(i) for i in range(3))


def test_exposure_slider_reaches_ten_stops(w):
    ed = field(w, "exposure_offset_ev").editor
    for pos, stops in ((ed.STEPS, 10), (ed.STEPS // 2, 0), (0, -10)):
        ed.slider.setValue(pos)
        assert ed.value() == stops and w.doc.target("session").get(("input", "exposure_offset_ev")) == stops


def test_pictures_and_curves_are_described_for_a_screen_reader(w, qtbot):
    from filmsim.gui.widgets import curve_editor, histogram, preview

    rgb = np.full((90, 120, 3), 0.2, np.float32)
    rgb[:30, 80:], rgb[30:60, 40:80] = 0.9, 0.0
    assert preview.in_words(rgb) == "120 by 90 pixels, brightest at the top right, darkest at the centre"
    levels = np.zeros((3, 256), np.int64)
    levels[:, 0], levels[:, 255] = 30, 10
    assert histogram.in_words(levels) == ("From dark to bright, the quarters hold 75, 0, 0 and 25% of the picture. "
                                          "On average red is at 25, green at 25 and blue at 25%")
    assert curve_editor.in_words([400, 500, 600, 700], [0, 1, 0.6, np.nan], " nm") == "Highest 1 at 500 nm, at least half of that from 500 to 600 nm"
    w.show()
    qtbot.waitUntil(lambda: w.renderer.idle and w.preview.canvas.after is not None, timeout=60000)
    w.set_mode("stock")
    for i in range(w.stock_panel.tabs.count()):
        w.stock_panel.tabs.setCurrentIndex(i)
    drawn = [x for x in w.findChildren(QWidget) if type(x).__name__ in ("PreviewCanvas", "Histogram", "Plot", "LayerStackWidget")]
    assert len(drawn) > 4 and all(x.accessibleName() for x in drawn)
    assert all(x.accessibleDescription() for x in drawn if x.isVisible())


def test_file_dialogs_show_every_photo_that_can_be_opened():
    """Cameras write their endings in capitals, and the dialogs on Linux tell them apart."""
    patterns = image_strip.IMAGE_FILTER[len("Images ("):].split(")")[0].split()
    for ext in RAW_EXTS | RASTER_EXTS:
        assert f"*{ext}" in patterns
        assert sys.platform != "linux" or f"*{ext.upper()}" in patterns
