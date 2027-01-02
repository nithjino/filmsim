"""GUI smoke tests (pytest-qt), brief §5.6 and the §5.7 acceptance flows."""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from filmsim.gui import main_window as mw_mod
from filmsim.gui.main_window import (
    TAB_DEV,
    TAB_INPUT,
    TAB_OUTPUT,
    TAB_RENDER,
    TAB_STOCK,
    MainWindow,
)
from filmsim.gui.panels.common import RefCombo
from filmsim.gui.panels.output import PAGE_PAPER
from filmsim.gui.widgets import preset_browser as pb_mod
from filmsim.gui.widgets.form import FieldEditor
from filmsim.gui.widgets.preset_browser import ask_id as _real_ask_id
from filmsim.presets import paths
from filmsim.presets.issues import Issue
from filmsim.presets.library import Library, PresetEntry, load_file
from filmsim.presets.paths import Ident
from filmsim.schema.models import Lens
from filmsim.settings import spectral_grid
from filmsim.sim.lens import factor_fn


@pytest.fixture
def no_dialogs(monkeypatch):
    msgs: list[str] = []
    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: msgs.append(a[2] if len(a) > 2 else "") or QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    return msgs


@pytest.fixture
def ids(monkeypatch):
    """Queue answers for the preset-id prompt."""
    queue: list[str] = []
    fake = lambda *a, **k: queue.pop(0)  # noqa: E731
    monkeypatch.setattr(pb_mod, "ask_id", fake)
    monkeypatch.setattr(mw_mod, "ask_id", fake)
    return queue


@pytest.fixture
def win(qtbot, no_dialogs):
    w = MainWindow()
    w._skip_close_check = True
    qtbot.addWidget(w)
    w.show()
    return w


def field(win, kind, path) -> FieldEditor:
    w = win.doc.lookup(kind, path)
    assert isinstance(w, FieldEditor), (kind, path, w)
    assert w.path == path
    return w


def set_spin(fe: FieldEditor, v: float) -> None:
    fe.editor.spin.setValue(v)


def overrides(win, kind):
    return win.doc.session_entry.data["overrides"][kind]


def ev(win, i):
    win.inspector.setCurrentIndex(i)


# ---------------------------------------------------------------- panels


def test_open_every_panel_and_render(win, qtbot):
    for i in range(win.inspector.count()):
        ev(win, i)
        assert win.panels[i].isVisible()
    for i in range(win.stock_panel.tabs.count()):
        win.stock_panel.tabs.setCurrentIndex(i)
    qtbot.waitUntil(lambda: win.renderer.renders >= 1, timeout=15000)
    c = win.preview.canvas
    assert c.after is not None and "SIMULATION" in c.note
    win.preview.split_btn.setChecked(True)
    win.preview.clip_btn.setChecked(True)
    c.set_zoom(1.0)
    assert c.scale() == 1.0
    c.grab()  # paints without error


def test_edit_a_field_in_each_panel_with_undo_redo(win):
    before = copy.deepcopy(win.doc.session_entry.data)
    ev(win, TAB_INPUT)
    set_spin(field(win, "session", ("input", "exposure_offset_ev")), 1.5)
    ev(win, TAB_STOCK)
    win.stock_panel.select_layer("red")
    set_spin(field(win, "stock", ("layers", Ident("red"), "thickness_um")), 6.5)
    ev(win, TAB_DEV)
    set_spin(field(win, "development", ("contrast_scale",)), 1.2)
    ev(win, TAB_OUTPUT)
    set_spin(field(win, "output", ("scan", "blur_px")), 1.0)
    ev(win, TAB_RENDER)
    fe = field(win, "session", ("render", "seed"))
    fe.editor.spin.setValue(99)

    s = win.doc.session_entry.data
    assert s["input"]["exposure_offset_ev"] == 1.5
    assert overrides(win, "stock") == {"layers": [{"id": "red", "thickness_um": 6.5}]}
    assert overrides(win, "development") == {"contrast_scale": 1.2}
    assert overrides(win, "output") == {"scan": {"blur_px": 1.0}}
    assert s["render"]["seed"] == 99
    after = copy.deepcopy(s)
    # resolved values reflect the overrides
    assert win.doc.sres.parts["stock"].data["layers"][3]["thickness_um"] == 6.5

    stack = win.doc.undo_stack
    assert stack.count() == 5
    while stack.canUndo():
        stack.undo()
    assert win.doc.session_entry.data == before
    while stack.canRedo():
        stack.redo()
    assert win.doc.session_entry.data == after


def test_inherited_dim_local_reset_and_provenance(win):
    ev(win, TAB_STOCK)
    win.stock_panel.select_layer("green")
    path = ("layers", Ident("green"), "thickness_um")
    fe = field(win, "stock", path)
    assert fe.reset_btn.isHidden() and "from Generic colour negative 400" in fe.toolTip()
    assert fe.name.font().italic()  # inherited → dimmed
    set_spin(fe, 7.0)
    fe = field(win, "stock", path)
    assert not fe.reset_btn.isHidden() and "from the edits to this image or session" in fe.toolTip()
    assert not fe.name.font().italic()
    fe.reset_btn.click()
    assert overrides(win, "stock") == {}
    assert win.doc.sres.parts["stock"].data["layers"][2]["thickness_um"] == 5.0


def test_reorder_layers_updates_effective_sensitivity_plot(win):
    ev(win, TAB_STOCK)
    sp = win.stock_panel
    sp.tabs.setCurrentIndex(1)
    i450 = int(np.argmin(abs(spectral_grid().wavelengths - 450)))
    assert sp.overview.data["green effective"][i450] < 0.05
    sp._move("yellow_filter", 2)  # below green: green now sees blue
    assert [lay["id"] for lay in win.doc.sres.parts["stock"].data["layers"]] == ["blue", "green", "yellow_filter", "red"]
    assert overrides(win, "stock") == {"layer_order": ["blue", "green", "yellow_filter", "red"]}
    assert sp.overview.data["green effective"][i450] > 0.3
    assert any("blue light will also expose" in i.message for i in win.doc.sres.issues)
    win.doc.undo_stack.undo()
    assert sp.overview.data["green effective"][i450] < 0.05
    # the log view, as on a datasheet: the same data, drawn as log10
    sp.overview.log_scale.setChecked(True)
    x, y = sp.overview.curves["green effective"].getData()
    top = int(np.nanargmax(y))
    assert y[top] == pytest.approx(np.log10(sp.overview.data["green effective"].max()))
    sp.overview.log_scale.setChecked(False)
    assert np.allclose(sp.overview.curves["green effective"].getData()[1], sp.overview.data["green effective"])


def test_remove_yellow_filter_warns_but_does_not_block(win):
    ev(win, TAB_STOCK)
    win.stock_panel.select_layer("yellow_filter")
    win.stock_panel._delete()
    assert overrides(win, "stock") == {"layers": [{"id": "yellow_filter", "remove": True}]}
    warns = [i for i in win.validation.issues if not i.is_error]
    assert len(warns) == 2 and not [i for i in win.validation.issues if i.is_error]
    win.renderer._start()  # not blocked by warnings
    assert win.renderer.gen >= 1


def test_derive_edit_save_reload(win, ids, tmp_path):
    lib = win.library
    win.browser.select("stock", "generic-colour-neg-400")
    ids.append("my-derived-400")
    e = win.browser.derive()
    assert e is not None and e.path.exists()
    assert win.doc.sres.session.data["film"]["stock"] == "my-derived-400"
    win.mode_combo.setCurrentIndex(1)  # edit the preset itself
    ev(win, TAB_STOCK)
    win.stock_panel.select_layer("red")
    set_spin(field(win, "stock", ("layers", Ident("red"), "thickness_um")), 6.0)
    win.stock_panel.select_layer("yellow_filter")
    win.stock_panel._delete()
    assert e.dirty
    ids.append("my-session")  # the untitled session is saved under a name
    assert win.save()
    saved = json.loads(e.path.read_text(encoding="utf-8"))
    assert saved == {
        "schema_version": 1, "type": "stock", "id": "my-derived-400", "name": saved["name"], "notes": "",
        "inherits": "generic-colour-neg-400",
        "layers": [{"id": "red", "thickness_um": 6.0}, {"id": "yellow_filter", "remove": True}],
    }  # a child saves only its local fields
    fresh = Library(lib.roots)
    assert fresh.resolve("my-derived-400").model == lib.resolve("my-derived-400").model


def test_errors_block_saving_and_jump(win, ids):
    win.browser.select("stock", "generic-colour-neg-400")
    ids.append("broken-stock")
    e = win.browser.derive()
    win.mode_combo.setCurrentIndex(1)
    ev(win, TAB_STOCK)
    t = win.doc.target("stock")
    t.set(("layers", Ident("red"), "response"), {"mode": "target", "points": [[-2, 0.2], [-1, 1.0], [-1.5, 2.0]]})
    errs = [i for i in win.doc.sres.issues if i.is_error]
    assert errs and errs[0].idpath == ("layers", Ident("red"), "response", "points")
    assert not win.save()
    kind, path, w = win.last_jump
    assert kind == "stock" and win.stock_panel.current_layer() == "red"
    assert w is not None and getattr(w, "path", None) == ("layers", Ident("red"), "response", "points")
    assert e.dirty  # not written
    # clicking an issue in the validation panel jumps too
    win.jump_to(errs[0])
    assert win.inspector.currentIndex() == TAB_STOCK


def test_build_stock_from_scratch(win, ids):
    win.browser.tabs.setCurrentIndex(0)
    ids.append("scratch-stock")
    win.browser.new()
    assert win.doc.sres.session.data["film"]["stock"] == "scratch-stock"
    win.mode_combo.setCurrentIndex(1)
    ev(win, TAB_STOCK)
    sp = win.stock_panel
    t = lambda: win.doc.target("stock")  # noqa: E731
    sp.select_layer("emulsion")
    sp._add("filter")
    sp._add("interlayer")
    sp._add("emulsion")
    order = sp.stack.ids()
    assert order == ["emulsion", "filter", "interlayer", "emulsion_2"]
    sp._move("emulsion_2", 0)
    sp.select_layer("interlayer")
    sp._delete()
    assert sp.stack.ids() == ["emulsion_2", "emulsion", "filter"]
    sp.select_layer("emulsion_2")
    lp = ("layers", Ident("emulsion_2"))
    # spectral sensitivity: bands then sampled
    ed = win.doc.lookup("stock", (*lp, "sensitivity", "sensitised"))
    ed._add_band()
    assert len(t().get((*lp, "sensitivity", "sensitised", "bands"))) == 2
    ed.model_combo.setCurrentText("sampled")
    vals = t().get((*lp, "sensitivity", "sensitised", "values"))
    assert len(vals) == spectral_grid().count
    # grain populations
    sp.layer_editor.pops._add()
    assert len(t().get((*lp, "grain", "populations"))) == 2
    pop_field = sp.layer_editor.pops.table.cellWidget(0, 1)
    pop_field.setValue(1.1)
    assert t().get((*lp, "grain", "populations", Ident("main"), "mean_diameter_um")) == 1.1
    # response target
    sp.layer_editor.response.switch.combo.setCurrentText("target")
    assert t().get((*lp, "response", "mode")) == "target" and len(t().get((*lp, "response", "points"))) >= 2
    # dye with masking coupler
    dye_forms = field(win, "stock", (*lp, "dye", "forms"))
    dye_forms.editor.setCurrentIndex(dye_forms.editor.findData("cyan"))
    dye = [w for w in sp.layer_editor.body.findChildren(object) if type(w).__name__ == "DyeEditor"][0]
    dye.mask_cb.setChecked(True)
    assert isinstance(t().get((*lp, "dye", "masking_coupler")), dict)
    # MTF sampled
    sp.layer_editor.mtf_switch.combo.setCurrentText("sampled")
    assert t().get((*lp, "mtf", "mode")) == "sampled"
    # couplers
    from filmsim.presets import stock_ops

    t().apply("coupler", lambda loc, par, res: stock_ops.set_coupler(loc, par, "emulsion_2", "emulsion", 0.2, 8))
    sp.couplers.refresh()
    assert sp.couplers.table.item(0, 1).text().startswith("0.2")
    from filmsim.gui.widgets.coupler_matrix import CouplerDialog

    assert CouplerDialog(sp, "a", "b", 0.2, 8, True).runs_out.value() == 0  # shown as "never"
    assert CouplerDialog(sp, "a", "b", 0.2, 8, True, 0.3).runs_out.value() == pytest.approx(0.3)
    assert not [i for i in win.doc.sres.issues if i.is_error], [i.format() for i in win.doc.sres.issues]
    entry = win.library.get("scratch-stock")
    data_before = copy.deepcopy(entry.data)
    ids.append("scratch-session")
    assert win.save()
    reloaded = load_file(entry.path)
    assert reloaded.data == data_before
    assert Library(win.library.roots).resolve("scratch-stock").model == win.library.resolve("scratch-stock").model
    # every edit was undoable
    n = win.doc.undo_stack.count()
    assert n >= 12


def test_save_overrides_as_new_preset(win, ids):
    ev(win, TAB_DEV)
    set_spin(field(win, "development", ("contrast_scale",)), 1.3)
    ids.append("c41-contrasty")
    win.save_overrides_as_preset()
    s = win.doc.session_entry.data
    assert s["film"]["development"] == "c41-contrasty" and s["overrides"]["development"] == {}
    child = win.library.get("c41-contrasty")
    assert child.inherits == "c41-standard" and child.data["contrast_scale"] == 1.3 and child.path.exists()
    assert win.doc.sres.parts["development"].data["contrast_scale"] == 1.3


def test_output_print_mode_and_paper_stack(win):
    ev(win, TAB_OUTPUT)
    win.output_panel.print_rb.setChecked(True)
    out = win.doc.sres.parts["output"].data
    assert out["mode"] == "print" and out["scan"] is None and out["print"]["paper_stock"] == "endura-premier-style"
    assert not [i for i in win.doc.sres.issues if i.is_error]
    win.show_paper_stock()
    sp = win.output_panel.paper_panel
    assert sp.isVisible() and sp.stack.ids() == ["red", "green", "blue"]
    win.output_panel.scan_rb.setChecked(True)
    assert win.doc.sres.parts["output"].data["mode"] == "scan"
    assert not sp.isVisible() and win.output_panel.scan_box.isVisible()


def test_preset_edit_of_builtin_saves_under_new_id(win, ids):
    win.mode_combo.setCurrentIndex(1)
    ev(win, TAB_DEV)
    set_spin(field(win, "development", ("fog_scale",)), 2.0)
    builtin = win.library.get("c41-standard")
    assert builtin.builtin and builtin.dirty
    ids.extend(["c41-foggy", "my-session-2"])
    assert win.save()
    assert not builtin.dirty and builtin.data["fog_scale"] == 1.0
    assert win.library.get("c41-foggy").data["fog_scale"] == 2.0
    assert win.doc.sres.session.data["film"]["development"] == "c41-foggy"


def test_paths_helpers_roundtrip():
    d: dict = {}
    paths.set_(d, ("layers", Ident("red"), "grain", "populations", Ident("fast"), "per_um2"), 3.0)
    assert d == {"layers": [{"id": "red", "grain": {"populations": [{"id": "fast", "per_um2": 3.0}]}}]}
    paths.delete(d, ("layers", Ident("red"), "grain", "populations", Ident("fast"), "per_um2"))
    assert d == {}


def test_open_tiff_shows_preview(win, qtbot, tmp_path):
    import tifffile

    arr = (np.random.default_rng(0).random((200, 300, 3)) * 65535).astype(np.uint16)
    p = tmp_path / "frame.tif"
    tifffile.imwrite(p, arr, photometric="rgb")
    win.doc.set_session_value(("input", "path"), str(p), "Open image", merge=False)
    start = win.renderer.renders
    qtbot.waitUntil(lambda: win.renderer.renders > start and "frame.tif" in win.preview_label.toolTip(), timeout=15000)
    c = win.preview.canvas
    assert (c.after.width(), c.after.height()) == (150, 100)  # 300×200 TIFF at the default preview_scale 0.5
    # a missing file shows a message, and no picture that could pass for it
    win.doc.set_session_value(("input", "path"), str(tmp_path / "missing.arw"), "Open image", merge=False)
    start = win.renderer.renders
    qtbot.waitUntil(lambda: win.renderer.renders > start, timeout=15000)
    assert "not found" in win.preview.canvas.message and win.preview.canvas.after is None
    win.doc.set_session_value(("input", "path"), str(p), "Open image", merge=False)
    qtbot.waitUntil(lambda: "frame.tif" in win.preview_label.toolTip(), timeout=15000)
    assert not win.preview.canvas.message


def test_precise_spinbox_keeps_small_values(qtbot):
    from filmsim.gui.widgets.form import PreciseSpinBox

    w = PreciseSpinBox()
    qtbot.addWidget(w)
    w.setRange(0, 1)
    w.setValue(5.52e-05)
    assert w.value() == pytest.approx(5.52e-05)
    assert w.text() == "0.0000552"
    w.lineEdit().setText("1e-5")
    w.interpretText()
    assert w.value() == pytest.approx(1e-5)


def test_population_table_shows_tiny_quantum_efficiency(win):
    """A QE like 5.52e-05 must not be rounded to 0 by the table."""
    from filmsim.gui.widgets.form import PreciseSpinBox
    from filmsim.gui.widgets.population_table import COLUMNS, PopulationTable

    win.doc.set_session("session-bw-example")
    win.stock_panel.select_layer("emulsion")
    (tbl,) = win.stock_panel.layer_editor.body.findChildren(PopulationTable)
    spin: PreciseSpinBox = tbl.table.cellWidget(2, 1 + COLUMNS.index("quantum_efficiency"))
    assert spin.value() == pytest.approx(0.000262)
    spin.setValue(5.52e-05)
    pops = win.doc.sres.parts["stock"].data["layers"][0]["grain"]["populations"]
    assert pops[2]["quantum_efficiency"] == pytest.approx(5.52e-05)
    (tbl,) = win.stock_panel.layer_editor.body.findChildren(PopulationTable)
    assert tbl.table.cellWidget(2, 1 + COLUMNS.index("quantum_efficiency")).value() == pytest.approx(5.52e-05)


def test_band_table_clamps_peak_and_fwhm(win, qtbot):
    """Typing out-of-range band values clamps them to the schema limits."""
    from PySide6.QtCore import Qt

    from filmsim.gui.widgets.spectral_editor import SpectralCurveEditor

    win.stock_panel.select_layer("green")
    eds = [e for e in win.stock_panel.findChildren(SpectralCurveEditor) if e.band_table.rowCount() > 0]
    assert eds
    ed = eds[0]

    def type_into(col: int, text: str) -> float:
        w = ed.band_table.cellWidget(0, col)
        w.lineEdit().selectAll()
        qtbot.keyClicks(w, text)
        qtbot.keyClick(w, Qt.Key.Key_Return)
        return ed._read_bands()[0][("peak_nm", "fwhm_nm", "gain")[col]]

    assert type_into(0, "1200") == 780
    assert type_into(0, "250") == 380
    assert type_into(1, "1") == 5
    assert type_into(1, "900") == 400
    assert type_into(2, "50") == 10
    assert type_into(0, "612") == 612


def test_preview_scale_above_half_requests_full_size_decode(win):
    from filmsim.gui.render_controller import RenderController

    rc: RenderController = win.renderer
    for scale, half in ((0.125, True), (0.5, True), (0.75, False), (1.0, False)):
        win.doc.set_session_value(("render", "preview_scale"), scale, "scale", merge=False)
        assert rc._image_key(win.doc.sres.resolved)[-1] is half, scale


@pytest.mark.parametrize("name", ["out.jpg", "out.png"])
def test_export_full_size(win, qtbot, tmp_path, name):
    """Export renders the current settings at the source's full size, not the preview size."""
    import tifffile
    from PIL import Image

    arr = (np.random.default_rng(1).random((200, 300, 3)) * 65535).astype(np.uint16)
    src = tmp_path / "frame.tif"
    tifffile.imwrite(src, arr, photometric="rgb")
    win.doc.set_session_value(("input", "path"), str(src), "Open image", merge=False)
    out = tmp_path / name
    told, bar = [], []
    win.renderer.export_progress.connect(lambda share, text: (told.append((share, text)), bar.append((win.export_window.bar.value(), win.export_window.doing.text()))))
    with qtbot.waitSignal(win.renderer.exported, timeout=60000) as sig:
        win.export_image(str(out))
    path, msg = sig.args
    assert path == str(out) and "300×200" in msg
    assert told[0][1] == "Opening the image" and told[-1][1].startswith("Saving")
    assert bar[-1][0] == round(1000 * told[-1][0]) > 0 and "Saving" in bar[-1][1]
    with Image.open(out) as im:
        assert im.size == (300, 200)
        assert im.format == ("JPEG" if name.endswith(".jpg") else "PNG")
    assert win.act_export.isEnabled()


def test_export_at_twice_the_size(win, qtbot, tmp_path):
    import tifffile
    from PIL import Image

    src, out = tmp_path / "frame.tif", tmp_path / "out.png"
    tifffile.imwrite(src, np.full((40, 60, 3), 0.18, np.float32), photometric="rgb")
    win.doc.set_session_value(("input", "path"), str(src), "Open image", merge=False)
    size = win.render_panel.export_size
    assert size.currentData() == 1
    size.setCurrentIndex(size.findData(2))
    with qtbot.waitSignal(win.renderer.exported, timeout=60000):
        win.export_image(str(out))
    with Image.open(out) as im:
        assert im.size == (120, 80)


def test_export_window_shows_soon_and_never_after_the_export(win, qtbot, monkeypatch):
    monkeypatch.setattr(win.renderer, "export", lambda path, scale: None)
    x = win.export_window
    win.export_image("quick.jpg")
    assert win.export_btn.isVisible() and not x.isVisible()
    win._exported("quick.jpg", "Exported")  # before the window was shown
    qtbot.wait(400)
    assert not x.isVisible() and not win.export_btn.isVisible()

    win.export_image("slow.jpg")
    qtbot.waitUntil(x.isVisible, timeout=2000)
    assert not x.isModal() and win.isEnabled()
    win._exported("slow.jpg", "Exported")
    assert not x.isVisible()


@pytest.fixture
def held(monkeypatch):
    """Exports wait until the event is set.  With the settings of each: exposure, image and target."""
    import threading

    from filmsim.gui import render_controller as rc

    go, seen = threading.Event(), []

    def render_file(rs, path, out, roots, scale, cancel, **k):
        seen.append((rs.session.input.exposure_offset_ev, Path(path).name, Path(out).name))
        cancel.plan(open=1, grain=1)
        cancel.begin("grain")
        while not go.wait(0.01):
            cancel.check()
        if "bad" in str(out):
            raise OSError("disk full")
        return 4, 6

    monkeypatch.setattr(rc, "render_file", render_file)
    yield go, seen
    go.set()


def two_folders(tmp_path):
    import tifffile

    files = [tmp_path / d / f"{d}.tif" for d in ("one", "two")]
    for f in files:
        f.parent.mkdir()
        tifffile.imwrite(f, np.full((20, 30, 3), 0.18, np.float32), photometric="rgb")
    return files


def test_another_folder_can_be_edited_and_exported_during_an_export(win, qtbot, tmp_path, held, no_dialogs):
    go, seen = held
    a, b = two_folders(tmp_path)
    x, ev = win.export_window, ("input", "exposure_offset_ev")
    win.open_image(str(a))
    win.doc.set_session_value(ev, 1.0)
    win.export_image(str(tmp_path / "a.jpg"))
    win.doc.set_session_value(ev, -1.0)  # after the export began: not for this one
    qtbot.waitUntil(lambda: x.isVisible() and x.bar.value() == 500, timeout=5000)

    n = win.renderer.renders
    assert win.open_image(str(b)) and win.act_export.isEnabled()
    win.doc.set_session_value(ev, 2.0)
    qtbot.waitUntil(lambda: win.renderer.renders > n and win.renderer.shown == str(b), timeout=20000)  # previews go on
    win.export_image(str(tmp_path / "b.jpg"))
    win.doc.set_session_value(ev, 3.0)
    assert x.waiting.text() == "1 more waiting" and win.export_btn.text() == "Export: 50%, 1 more waiting"
    win.export_image(str(tmp_path / "b.jpg"))
    assert "still being exported" in no_dialogs[-1] and len(win.renderer.exports) == 2

    x.close_btn.click()  # doesn't stop them
    assert not x.isVisible() and not win.renderer.exports[0].token.cancelled
    win.export_btn.click()
    assert x.isVisible()
    go.set()
    qtbot.waitUntil(lambda: not win.renderer.exports, timeout=5000)
    assert seen == [(1.0, "one.tif", "a.jpg"), (2.0, "two.tif", "b.jpg")]
    assert not x.isVisible() and not win.export_btn.isVisible()


def test_cancelling_an_export_leaves_those_waiting(win, qtbot, tmp_path, held):
    go, seen = held
    win.open_image(str(two_folders(tmp_path)[0]))
    for name in ("a.jpg", "b.jpg"):
        win.export_image(str(tmp_path / name))
    qtbot.waitUntil(lambda: len(seen) == 1, timeout=5000)
    win.export_window.cancel_btn.click()
    qtbot.waitUntil(lambda: len(seen) == 2 and len(win.renderer.exports) == 1, timeout=5000)
    assert "b.jpg" in win.export_window.label.text() and win.export_window.cancel_btn.isEnabled()
    assert "a.jpg cancelled" in win.statusBar().currentMessage()
    go.set()
    qtbot.waitUntil(lambda: not win.renderer.exports, timeout=5000)


def test_a_failed_export_is_told_without_blocking(win, qtbot, tmp_path, held, no_dialogs):
    go, _ = held
    x = win.export_window
    win.open_image(str(two_folders(tmp_path)[0]))
    for name in ("bad.jpg", "b.jpg"):
        win.export_image(str(tmp_path / name))
    go.set()
    qtbot.waitUntil(lambda: not win.renderer.exports, timeout=5000)
    assert x.isVisible() and x.failed.text() == "Export of bad.jpg failed: disk full" and not x.bar.isVisible()
    assert not no_dialogs and not win.export_btn.isVisible()
    x.close_btn.click()
    assert not x.failures


def test_closing_during_an_export_asks(win, qtbot, tmp_path, held, monkeypatch):
    win.open_image(str(two_folders(tmp_path)[0]))
    for name in ("a.jpg", "b.jpg"):
        win.export_image(str(tmp_path / name))
    asked, answer = [], [QMessageBox.StandardButton.No]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: asked.append(a[2]) or answer[0]))
    assert not win.close() and "still running" in asked[0]
    assert not any(j.token.cancelled for j in win.renderer.exports)
    answer[0] = QMessageBox.StandardButton.Yes
    assert win.close()
    qtbot.waitUntil(lambda: not win.renderer.exports, timeout=5000)
    assert len(held[1]) <= 1  # the waiting one never began


def test_export_blocked_by_errors(win, no_dialogs, tmp_path):
    win.doc.set_session_value(("film", "stock"), "does-not-exist", "Break", merge=False)
    win.export_image(str(tmp_path / "x.jpg"))
    assert any("blocked" in m for m in no_dialogs)
    assert not (tmp_path / "x.jpg").exists()


def test_film_format_preset_and_grain_scale(win, qtbot):
    from filmsim.gui.widgets.film_format import FilmFormatEditor
    from filmsim.schema.models import FILM_FORMATS

    win.doc.set_session("session-bw-example")
    start = win.renderer.renders
    qtbot.waitUntil(lambda: win.renderer.renders > start, timeout=15000)
    fe: FilmFormatEditor = win.stock_panel.format_editor
    assert fe.preset.currentText().startswith("135 ")
    assert "36 × 24 mm" in fe.info.text() and "3240 × 2160 px" in fe.info.text()  # the test chart
    assert "11.1 µm" in fe.info.text()  # 36 mm / 3240 px
    i = [fe.preset.itemText(k) for k in range(fe.preset.count())].index(next(
        t for t in (fe.preset.itemText(k) for k in range(fe.preset.count())) if t.startswith("120 6×7")))
    fe.preset.activated.emit(i)
    fmt = win.doc.session_entry.data["film"]["format"]
    assert fmt == {"label": "120 6×7", "width_mm": 69.5, "height_mm": 56}
    assert fe.preset.currentText().startswith("120 6×7")
    size = [fe.form.editors[k].editor.value() for k in ("width_mm", "height_mm")]
    assert size == [69.5, 56] and fe.form.editors["label"].editor.text() == "120 6×7"
    start = win.renderer.renders
    qtbot.waitUntil(lambda: win.renderer.renders > start, timeout=15000)
    assert "120 6×7 film (69.5×56 mm)" in win.preview.canvas.note
    for k, name in enumerate(FILM_FORMATS):  # the fields don't round the size away
        fe.preset.activated.emit(k)
        assert fe.preset.currentIndex() == k
        assert tuple(fe.form.editors[f].editor.value() for f in ("width_mm", "height_mm")) == FILM_FORMATS[name]
    # an edited size no longer matches a preset
    win.doc.set_session_value(("film", "format", "width_mm"), 60.0, "w", merge=False)
    assert fe.preset.currentText() == "Custom"


def test_polaroid_stocks_set_the_film_format(win):
    doc = win.doc

    def fmt():
        return doc.sres.resolved.session.film.format

    win.use_preset("stock", "generic-colour-neg-400")
    doc.set_session_value(("film", "format"), {"label": "120 6×7", "width_mm": 69.5, "height_mm": 56}, "f", merge=False)
    win.use_preset("stock", "portra-400-style")
    assert fmt().label == "120 6×7"  # sold in many formats: keeps the chosen one
    win.use_preset("stock", "polaroid-600-style")
    assert (fmt().label, fmt().width_mm, fmt().height_mm) == ("Polaroid 600", 79, 79)
    assert win.stock_panel.format_editor.preset.currentText().startswith("Polaroid 600")
    doc.undo_stack.undo()  # one step for both
    assert fmt().label == "120 6×7" and doc.sres.resolved.stock.id == "portra-400-style"
    doc.undo_stack.redo()
    combo = win.stock_panel.film_ref.combo
    combo.setCurrentIndex(combo.findData("polaroid-55-style"))
    assert fmt().label == "Polaroid 4×5"
    win.use_preset("stock", "portra-400-style")
    assert (fmt().label, fmt().width_mm, fmt().height_mm) == ("135", 36, 24)
    win.use_preset("stock", "polaroid-669-style")
    doc.set_session_value(("film", "format", "width_mm"), 60.0, "w", merge=False)
    win.use_preset("stock", "portra-400-style")
    assert fmt().width_mm == 60  # changed by hand
    win.renderer.timer.stop()
    win.renderer.wait()


def test_clumping_toggle(win):
    from filmsim.gui.panels.stock import ClumpingEditor

    win.doc.set_session("session-bw-example")
    ev(win, win.panels.index(win.stock_panel))  # only the panel on screen refreshes
    win.stock_panel.select_layer("emulsion")

    def editor() -> ClumpingEditor:  # the panel rebuilds its layer widgets after edits
        (live,) = win.stock_panel.layer_editor.body.findChildren(ClumpingEditor)
        return live

    assert editor().cb.isChecked() and not editor().form.isHidden()  # the built-in B&W stock is clumped
    editor().cb.setChecked(False)
    assert overrides(win, "stock") == {"layers": [{"id": "emulsion", "grain": {"clumping": None}}]}
    assert editor().form.isHidden() and not editor().cb.isChecked()
    editor().cb.setChecked(True)
    assert win.doc.sres.parts["stock"].data["layers"][0]["grain"]["clumping"]["radius_um"] == 1.25


def test_population_table_aspect_ratio_column(win):
    from filmsim.gui.widgets.form import PreciseSpinBox
    from filmsim.gui.widgets.population_table import COLUMNS, PopulationTable

    win.doc.set_session("session-bw-example")
    ev(win, win.panels.index(win.stock_panel))
    win.stock_panel.select_layer("emulsion")
    (tbl,) = win.stock_panel.layer_editor.body.findChildren(PopulationTable)
    col = 1 + COLUMNS.index("aspect_ratio")
    spin: PreciseSpinBox = tbl.table.cellWidget(0, col)
    assert spin.value() == pytest.approx(18.5)
    spin.setValue(0.0)  # back to the layer's shape
    pops = win.doc.sres.parts["stock"].data["layers"][0]["grain"]["populations"]
    assert pops[0].get("aspect_ratio") is None
    (tbl,) = win.stock_panel.layer_editor.body.findChildren(PopulationTable)
    assert tbl.table.cellWidget(0, col).text() == "layer"


def test_mtf_switch_sits_above_the_layers(win):
    ev(win, TAB_STOCK)
    sp = win.stock_panel
    mtf = lambda: win.doc.sres.resolved.stock.optics.mtf  # noqa: E731
    for layer in ("red", "yellow_filter"):  # whichever layer is selected
        sp.select_layer(layer)
        fe = field(win, "stock", ("optics", "mtf"))
        assert fe is sp.mtf_field and fe.isVisible()
        assert fe.mapTo(sp, fe.rect().bottomLeft()).y() <= sp.stack.mapTo(sp, sp.stack.rect().topLeft()).y()
        before = mtf()
        fe.editor.click() if hasattr(fe.editor, "click") else fe.editor.setChecked(not before)
        assert mtf() != before
    win.use_preset("output", "print-ra4-neutral")
    win.show_paper_stock()
    paper = win.output_panel.paper_panel
    assert paper.mtf_field.kind == "paper_stock" and paper.mtf_field.isVisible() and sp.mtf_field.kind == "stock"
    win.renderer.timer.stop()
    win.renderer.wait()


def test_halation_and_mtf_switches_follow_the_stock_preset(win):
    doc = win.doc
    doc.use_preset(("film", "stock"), "generic-bw-pan-400")
    ev(win, TAB_STOCK)
    win.stock_panel.select_layer("emulsion")
    for key in ("halation", "mtf"):
        fe = field(win, "stock", ("optics", key))
        assert not fe.editor.isChecked()
        fe.editor.setChecked(True)
    assert overrides(win, "stock")["optics"] == {"halation": True, "mtf": True}
    field(win, "stock", ("box_iso",)).editor.spin.setValue(200)
    # applying a preset sets the switches and drops the edits made on the previous one
    glow = win.library.resolve("generic-bw-pan-400").data | {"id": "glow", "optics": {"halation": True, "mtf": True}}
    win.library.add(PresetEntry("glow", "stock", glow))
    win.use_preset("stock", "glow")
    assert overrides(win, "stock") == {}
    assert doc.sres.resolved.stock.optics.halation and doc.sres.resolved.stock.optics.mtf
    win.use_preset("stock", "generic-bw-pan-400")
    assert not doc.sres.resolved.stock.optics.halation
    doc.undo_stack.undo()
    doc.undo_stack.undo()
    assert overrides(win, "stock")["optics"] == {"halation": True, "mtf": True}
    win.renderer.timer.stop()
    win.renderer.wait()


def test_choosing_a_stock_repopulates_every_edited_field(win):
    doc, sp = win.doc, win.stock_panel
    red = ("layers", Ident("red"))
    doc.use_preset(("film", "stock"), "generic-colour-neg-400")
    ev(win, TAB_STOCK)
    sp.select_layer("red")

    def shown():
        return [field(win, "stock", p).editor.spin.value() for p in ((*red, "dye", "max_density"), (*red, "thickness_um"), ("box_iso",))]

    set_spin(field(win, "stock", (*red, "dye", "max_density")), 1.5)
    set_spin(field(win, "stock", (*red, "thickness_um")), 9.0)
    set_spin(field(win, "stock", ("box_iso",)), 200)
    edits = copy.deepcopy(overrides(win, "stock"))
    combo = sp.film_ref.combo
    combo.setCurrentIndex(combo.findData("generic-colour-reversal-100"))
    assert shown() == [3.3, 4.0, 100]
    assert "dropped" in win.statusBar().currentMessage()
    doc.undo_stack.undo()  # one step brings the stock and the edits back
    assert overrides(win, "stock") == edits and shown() == [1.5, 9.0, 200]
    # B&W has no red layer: the leftover edit used to make the session invalid
    win.use_preset("stock", "generic-bw-pan-400")
    assert doc.sres.resolved is not None
    win.renderer.timer.stop()
    win.renderer.wait()


def _pick(combo, preset_id):
    """What Qt does when a person picks an entry: both signals, or only ``activated`` for the same one."""
    i = combo.findData(preset_id)
    combo.setCurrentIndex(i)
    combo.activated.emit(i)


@pytest.mark.parametrize("via", ["sidebar", "dropdown"])
@pytest.mark.parametrize("mode", ["override", "preset"])
def test_choosing_the_same_stock_resets_it(win, via, mode):
    doc, sp, sid = win.doc, win.stock_panel, "generic-colour-neg-400"
    ev(win, TAB_STOCK)
    win.use_preset("stock", sid)
    sp.select_layer("red")
    red = ("layers", Ident("red"), "dye", "max_density")
    set_spin(field(win, "stock", ("box_iso",)), 320)  # one edit as an override...
    doc.set_edit_mode(mode)
    set_spin(field(win, "stock", red), 1.5)  # ...and one in the current mode
    assert doc.library.get(sid).dirty == (mode == "preset")

    def pick():
        if via == "sidebar":
            lw = win.browser.lists["stock"]
            win.browser.select("stock", sid)
            before = copy.deepcopy(overrides(win, "stock"))
            lw.itemActivated.emit(lw.currentItem())  # an extra double click must not drop the edits
            assert overrides(win, "stock") == before
            assert win.browser.use_btn.text() == "Reset film"
            win.browser.use_btn.click()
        else:
            _pick(sp.film_ref.combo, sid)

    pick()
    assert overrides(win, "stock") == {} and not doc.library.get(sid).dirty
    assert field(win, "stock", ("box_iso",)).editor.spin.value() == 400
    assert field(win, "stock", red).editor.spin.value() == 2.4
    n = doc.undo_stack.count()
    pick()  # nothing left to reset
    assert doc.undo_stack.count() == n
    doc.undo_stack.undo()  # a single step brings everything back
    assert field(win, "stock", ("box_iso",)).editor.spin.value() == 320
    assert field(win, "stock", red).editor.spin.value() == 1.5
    win.renderer.timer.stop()
    win.renderer.wait()


def test_picking_another_stock_does_not_reset_unsaved_edits_to_it(win):
    ev(win, TAB_STOCK)
    win.use_preset("stock", "generic-colour-reversal-100")
    win.doc.set_edit_mode("preset")
    set_spin(field(win, "stock", ("box_iso",)), 64)
    combo = win.stock_panel.film_ref.combo
    _pick(combo, "generic-colour-neg-400")
    _pick(combo, "generic-colour-reversal-100")  # switching is not a reset of the preset file's edits
    assert field(win, "stock", ("box_iso",)).editor.spin.value() == 64
    _pick(combo, "generic-colour-reversal-100")
    assert field(win, "stock", ("box_iso",)).editor.spin.value() == 100
    win.renderer.timer.stop()
    win.renderer.wait()


def test_focal_length_is_offered_from_the_file(win):
    ev(win, TAB_INPUT)
    win.renderer.timer.stop()
    win.renderer.wait()
    lens = win.input_panel.lens
    fe = field(win, "session", ("input", "lens", "focal_length_mm"))
    value = lambda: win.doc.session_entry.data["input"].get("lens", {}).get("focal_length_mm")  # noqa: E731
    lens.set_file_lens(None, "")
    assert lens.use_btn.isHidden()
    lens.set_file_lens(33.0, "HELIOS BOOST")
    assert "HELIOS BOOST" in lens.info.text() and value() is None  # offered, not applied
    fe.enable.setChecked(True)
    assert value() == 33
    set_spin(fe, 35.0)
    assert value() == 35
    lens.use_btn.click()
    assert value() == 33 and fe.editor.spin.value() == 33
    fe.enable.setChecked(False)
    assert value() is None
    win.renderer.timer.stop()
    win.renderer.wait()


def test_using_the_files_focal_length_turns_correction_on(win):
    ev(win, TAB_INPUT)
    win.renderer.timer.stop()
    win.renderer.wait()
    lens = win.input_panel.lens
    now = lambda: win.doc.sres.session.data["input"].get("lens", {})  # noqa: E731
    lens.set_file_lens(33.0, "HELIOS BOOST")
    assert now().get("correction", "none") == "none"
    lens.use_btn.click()
    assert now()["correction"] == "manual" and now()["focal_length_mm"] == 33
    assert field(win, "session", ("input", "lens", "correction")).editor.currentData() == "manual"
    win.doc.undo_stack.undo()  # one step for both
    assert now().get("correction", "none") == "none" and now().get("focal_length_mm") is None
    r = np.array([0.5, 1.0])
    lens.set_file_lens(33.0, "HELIOS BOOST", (r, np.ones(2)))  # an empty profile
    lens.use_btn.click()
    assert now()["correction"] == "manual"
    lens.set_file_lens(23.0, "XF23mm", (r, np.array([0.99, 0.96])))
    lens.use_btn.click()
    assert now()["correction"] == "manual" and now()["focal_length_mm"] == 23  # a choice already made stays
    win.doc.set_session_value(("input", "lens", "correction"), "none", merge=False)
    lens.use_btn.click()
    assert now()["correction"] == "embedded"
    lens.set_file_lens(33.0, "HELIOS BOOST")
    lens.use_btn.click()
    assert now()["correction"] == "embedded" and now()["focal_length_mm"] == 33
    win.renderer.timer.stop()
    win.renderer.wait()


def test_lens_sliders_follow_focal_length_and_sensor(win):
    ev(win, TAB_INPUT)
    win.renderer.timer.stop()
    win.renderer.wait()
    lens = win.input_panel.lens
    hw = (5178, 7752)
    k1, k2 = (field(win, "session", ("input", "lens", k)) for k in ("k1", "k2"))
    now = lambda: Lens(**win.doc.sres.session.data["input"]["lens"])  # noqa: E731
    lens.set_file_lens(42.0, "HELIOS BOOST", None, hw)
    assert k1.editor.soft == pytest.approx((-0.12, 0.12))  # no focal length: relative to the corner
    lens.use_btn.click()
    assert "Nothing corrected" in lens.effect.text()
    for focal, sensor in ((8.0, 23.5), (42.0, 23.5), (42.0, 36.0), (100.0, 23.5)):
        win.doc.set_session_value(("input", "lens", "focal_length_mm"), focal, merge=False)
        win.doc.set_session_value(("input", "lens", "sensor_width_mm"), sensor, merge=False)
        for ed, most in ((k1, 0.12), (k2, 0.05)):
            for pos, want in ((0, -most), (ed.editor.STEPS * 3 // 4, most / 2), (ed.editor.STEPS, most)):
                ed.editor.slider.setValue(pos)
                fn, _ = factor_fn(now(), None, hw)
                assert float(fn(1.0)) - 1 == pytest.approx(want, rel=0.03)
                assert f"{abs(float(fn(1.0)) - 1):.2%}" in lens.effect.text()
            set_spin(ed, 0.0)
    set_spin(k1, 0.2)
    win.doc.set_session_value(("input", "lens", "focal_length_mm"), 25.0, merge=False)
    assert now().k1 == 0.2  # calibrated values stay as they are
    win.doc.set_session_value(("input", "lens", "focal_length_mm"), None, merge=False)
    assert k1.editor.soft == pytest.approx((-0.12, 0.12))
    win.renderer.timer.stop()
    win.renderer.wait()


def test_choosing_the_same_session_resets_it(win):
    sid = win.doc.session_id
    win.doc.set_session_value(("input", "exposure_offset_ev"), 1.5, merge=False)
    win.use_preset("session", sid)
    assert win.doc.session_entry.data["input"]["exposure_offset_ev"] == 0
    win.doc.undo_stack.undo()
    assert win.doc.session_entry.data["input"]["exposure_offset_ev"] == 1.5
    win.renderer.timer.stop()
    win.renderer.wait()


def test_choosing_development_and_output_drops_their_edits_only(win):
    doc = win.doc
    doc.target("stock").set(("box_iso",), 200)
    doc.target("development").set(("time_scale",), 2.0)
    doc.target("output").set(("scan", "auto_balance"), True)
    win.use_preset("development", "c41-push-1")
    assert overrides(win, "development") == {} and overrides(win, "stock") and overrides(win, "output")
    win.use_preset("output", "print-ra4-neutral")
    assert overrides(win, "output") == {} and overrides(win, "stock") == {"box_iso": 200}
    win.renderer.timer.stop()
    win.renderer.wait()


def test_choosing_a_film_keeps_the_paper_view(win):
    win.use_preset("output", "print-ra4-neutral")
    win.show_paper_stock()
    assert win.output_panel.paper_panel.isVisible()
    win.use_preset("stock", "generic-colour-reversal-100")
    assert win.output_panel.paper_panel.isVisible()
    ev(win, TAB_STOCK)
    assert field(win, "stock", ("box_iso",)).editor.spin.value() == 100
    win.renderer.timer.stop()
    win.renderer.wait()


def test_nothing_is_marked_no_preview(win):
    from filmsim.gui.widgets.form import FieldEditor as FE

    win.doc.use_preset(("film", "stock"), "generic-bw-pan-400")
    marked = set()
    for i in range(win.inspector.count()):
        ev(win, i)
    win.stock_panel.select_layer("emulsion")
    for fe in win.findChildren(FE):
        if fe.kind != "paper_stock" and any(c.objectName() == "noPreview" for c in fe.children() if hasattr(c, "objectName")):
            if "print" not in fe.path:
                marked.add(fe.path[-1])
    assert not marked
    win.renderer.timer.stop()
    win.renderer.wait()


def test_clipping_marks_come_from_the_film_and_the_raw(qtbot):
    from filmsim.gui.widgets.preview import BRIGHT_RGBA, DARK_RGBA, SENSOR_RGBA, PreviewPane
    from filmsim.render.interface import DisplayImage

    pane = PreviewPane()
    qtbot.addWidget(pane)
    pane.show()
    after = np.full((4, 4, 3), 0.5, np.float32)
    after[0, 0] = (1.0, 0.5, 0.5)  # one channel at full white is enough
    after[0, 1] = 0.0
    after[0, 2] = (0.0, 0.5, 0.5)  # not black
    before = np.full((4, 4, 3), 0.5, np.float32)
    before[3, 3] = 1.0
    sensor = np.zeros((4, 4), bool)
    sensor[0, 0] = sensor[1, 1] = True
    pane.set_result(DisplayImage(after, before, sensor, before_clipped=sensor))
    c = pane.canvas

    def px(img, y, x):
        return img.pixelColor(x, y).getRgb()

    assert px(c.clip, 0, 0) == BRIGHT_RGBA and px(c.clip, 0, 1) == DARK_RGBA
    assert px(c.clip, 0, 2)[3] == 0 and px(c.clip, 1, 1) == SENSOR_RGBA
    assert px(c.clip_before, 3, 3)[3] == 0 and px(c.clip_before, 0, 0) == SENSOR_RGBA  # before: only the RAW's
    assert c.clip_shares == (1 / 16, 1 / 16, 2 / 16)
    pane.clip_btn.setChecked(True)
    pane.split_btn.setChecked(True)
    assert [t for t, _ in c.clip_readout()] == ["white 6.2%", "black 6.2%", "sensor 12.5%"]
    pane.grab()


def test_factory_presets_cannot_be_overwritten(win, ids, no_dialogs, monkeypatch, tmp_path):
    import shutil

    from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

    from filmsim.presets.library import new_entry
    from filmsim.presets.search_paths import SearchRoot

    # a copy stands in for the factory folder, so a failure can't damage the real one
    # (the reload below drops the open session, so the first render must not come in after it)
    win.renderer.timer.stop()
    win.renderer.wait()
    QApplication.processEvents()
    fac = tmp_path / "factory"
    shutil.copytree(win.library.roots[0].path, fac)
    lib = win.library
    lib.roots[0] = SearchRoot(fac, True)
    lib.reload()
    files = {p: p.read_bytes() for p in fac.rglob("*.json")}
    target = fac / "stocks" / "generic-bw-pan-400.json"
    stock = lib.get("generic-bw-pan-400")

    # library: neither the path nor the id
    new = new_entry({**copy.deepcopy(stock.data), "id": "mine"})
    for path in (target, fac / "stocks" / "mine.json"):
        with pytest.raises(PermissionError):
            lib.save(new, path)
    clone = new_entry(copy.deepcopy(stock.data))
    with pytest.raises(PermissionError):
        lib.save(clone, lib.path_for(clone))
    assert lib.save(new, lib.path_for(new)).is_relative_to(lib.user_root.path)

    # export dialog pointed at a factory file
    win.browser.refresh()
    win.browser.select("stock", "generic-bw-pan-400")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))
    win.browser.export()
    assert any("read-only" in m for m in no_dialogs)

    # a factory file opened by hand is still built-in
    opened = load_file(fac / "sessions" / "session-example.json")
    lib.entries.pop(opened.id)
    lib.add(opened)
    assert opened.builtin

    # the id prompt turns a factory id down and asks again
    answers = iter([("generic-bw-pan-400", True), ("my-stock", True)])
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: next(answers)))
    assert _real_ask_id(None, "New", "x", lib) == "my-stock"
    assert {p: p.read_bytes() for p in fac.rglob("*.json")} == files
    win.renderer.timer.stop()
    win.renderer.wait()


def test_match_published_checkbox_needs_curves_for_the_film(win):
    panel = win.dev_panel
    ev(win, TAB_DEV)
    win.use_preset("stock", "tri-x-400-style")
    win.use_preset("development", "bw-standard")
    assert panel.match.isEnabled() and not panel.match.editor.isChecked()
    assert "D-76 curves stand in" in panel.match_note.text()
    win.use_preset("development", "microphen-standard")
    assert panel.match.isEnabled() and "in Microphen, so" in panel.match_note.text()
    win.use_preset("development", "d76-standard")
    assert panel.match.isEnabled() and panel.match.editor.isChecked()
    assert "7.75 min" in panel.match_note.text() and "F-4017" in panel.match_note.text()
    set_spin(field(win, "development", ("time_scale",)), 2.0)
    assert "15.5 min" in panel.match_note.text() and "general model" in panel.match_note.text()
    panel.match.editor.setChecked(False)
    assert overrides(win, "development")["match_published"] is False
    win.use_preset("stock", "generic-bw-pan-400")
    assert not panel.match.isEnabled() and "no published" in panel.match_note.text()


def test_preview_status_and_forced_refresh(win, qtbot):
    label = win.preview_label
    qtbot.waitUntil(lambda: "up to date" in label.text(), timeout=20000)
    ev(win, TAB_DEV)
    n = win.renderer.renders
    set_spin(field(win, "development", ("contrast_scale",)), 1.2)
    assert "last preview" in label.text()
    qtbot.waitUntil(lambda: "up to date" in label.text(), timeout=20000)
    assert win.renderer.renders > n
    # nothing changed: F5 still renders, from a fresh decode
    n, src = win.renderer.renders, list(win.renderer.cache.sources.values())[0].source
    win.act_refresh.trigger()
    assert "last preview" in label.text()
    qtbot.waitUntil(lambda: "up to date" in label.text(), timeout=20000)
    assert win.renderer.renders == n + 1 and list(win.renderer.cache.sources.values())[0].source is not src
    # settings with errors: the old picture must not pass for the new settings
    win.doc.set_session_value(("film", "stock"), "no-such-stock")
    win.renderer._start()
    assert "out of date" in label.text()


def test_opening_an_image_tells_how_far_it_is(win, qtbot, tmp_path, monkeypatch):
    from filmsim.gui import render_controller

    read, steps = render_controller.open_source, []
    monkeypatch.setattr(render_controller, "open_source", lambda *a: time.sleep(0.5) or read(*a))
    win.renderer.progress.connect(lambda step, share: steps.append(share) if step == "Opening the image" else None)
    for i in range(2):
        (tmp_path / f"{i}").mkdir()
        Image.fromarray(np.random.default_rng(i).integers(0, 255, (300, 400, 3), np.uint8)).save(tmp_path / f"{i}" / "a.png")
    for i in range(2):
        steps.clear()
        win.open_image(str(tmp_path / f"{i}" / "a.png"))
        qtbot.waitUntil(lambda: "up to date" in win.preview.caption.state.text(), timeout=20000)
        assert (max(steps) > 0.3) == (i == 1) and max(steps) <= 0.95  # the first has nothing to go by
    assert not win.renderer._clock.isActive()


def test_caption_names_the_film_shown_and_the_one_coming(win, qtbot):
    c, r = win.preview.caption, win.renderer
    qtbot.waitUntil(lambda: "up to date" in c.state.text(), timeout=20000)
    old, steps = win.doc.sres.resolved.stock.name, []
    r.progress.connect(lambda step, share: steps.append((step, share)))
    win.use_preset("stock", "generic-bw-pan-400")
    new = win.doc.sres.resolved.stock.name
    assert c.state.text() == f"Showing {old}" and c.detail.text() == f"Rendering {new}"
    qtbot.waitUntil(lambda: "up to date" in c.state.text(), timeout=20000)
    assert new in c.detail.text() and c.work.isHidden()
    names, shares = [s for s, _ in steps], [x for _, x in steps]
    assert "Exposing the film" in names and "Opening the image" not in names  # the same image: not opened again
    assert shares == sorted(shares) and 0 < shares[-1] <= 1
    n = len(steps)
    r._progress(r.gen - 1, "scan", 0.5)  # of a render that was replaced
    assert len(steps) == n


@pytest.mark.parametrize("quick", [True, False])
def test_quick_previews_follow_a_slider(win, qtbot, monkeypatch, quick):
    from filmsim.gui import render_controller

    monkeypatch.setattr(render_controller, "LIVE_S", 60.0 if quick else 0.0)
    r, asked, job = win.renderer, [], render_controller.RenderJob
    monkeypatch.setattr(render_controller, "RenderJob", lambda gen, rs, *a: asked.append(rs.session.input.exposure_offset_ev) or job(gen, rs, *a))
    win.doc.set_session_value(("input", "exposure_offset_ev"), 0.5)
    qtbot.waitUntil(lambda: r.renders > 0 and r.idle, timeout=60000)
    before, v, end = r.renders, 0.5, time.monotonic() + 30
    asked.clear()
    while v < 2.5 or (quick and r.renders < before + 2 and time.monotonic() < end):  # never still for long enough to count as a rest
        v = round(v + 0.01, 2) if v < 4.0 else 0.5
        win.doc.set_session_value(("input", "exposure_offset_ev"), v)
        qtbot.wait(5)
    assert (r.renders >= before + 2) == quick and bool(asked) == quick
    qtbot.waitUntil(lambda: r.idle, timeout=60000)
    assert asked[-1] == v and r.renders - before == len(asked)  # the last one shows where the slider stopped, and none was made in vain


def test_closing_during_a_drag_starts_no_render(win, qtbot):
    r = win.renderer
    qtbot.waitUntil(lambda: r.renders > 0 and r.idle, timeout=60000)
    r._live = True
    for seed in (5, 6):  # the second comes while the first is made
        win.doc.set_session_value(("render", "seed"), seed, "Seed", merge=False)
        r.timer.stop()
        r._start()
    assert r._due
    gen = r.gen
    r._began -= 60  # it takes too long: not waited for
    r._start()
    assert r.gen == gen + 1 and not r._due and not r._live
    r._live = True
    r._start()
    assert r._due and r.timer.isActive()
    gen = r.gen
    win.close()
    qtbot.wait(300)
    assert r.gen == gen and r.pool.activeThreadCount() == 0


def test_a_fault_in_a_panel_does_not_stop_the_preview(win, monkeypatch):
    win.renderer.timer.stop()
    monkeypatch.setattr(win, "refresh_current_panel", lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        win.on_changed()
    assert win.renderer.timer.isActive()


# ---------------------------------------------------------------- grouped lists, papers


def _rows(lw):
    return [(lw.item(i).text(), lw.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(lw.count())]


def test_lists_are_grouped_and_papers_have_their_own_tab(win, ids):
    b = win.browser
    ids.append("my-film")
    b.select("stock", "portra-400-style")
    b.derive()
    film, paper = _rows(b.lists["stock"]), _rows(b.lists["paper"])
    assert b.lists["stock"].sizeHintForRow(1) == b.lists["stock"].fontMetrics().height() + 8  # low rows, the list is long
    headings = [t for t, pid in film if pid is None]
    assert headings == ["My presets", "No simulation", "Generic", "Experimental", "Agfa", "CineStill", "Ferrania", "Foma", "Fujifilm", "Harman", "Ilford", "Kentmere", "Kodak", "Lomography", "Polaroid", "Rollei", "Wolfen", "Vintage"]
    assert film[1][1] == "my-film"
    papers = {pid for _, pid in paper if pid}
    assert "endura-premier-style" in papers and not papers & {pid for _, pid in film}
    combo = win.stock_panel.film_ref.combo
    assert papers.isdisjoint({combo.itemData(i) for i in range(combo.count())})
    assert not combo.model().flags(combo.model().index(0, 0))  # a heading can't be chosen


def test_stocks_are_listed_with_their_developers(win, ids):
    b = win.browser
    ids.append("my-tri-x")
    b.select("stock", "tri-x-400-style")
    b.derive()
    items = {it.data(pb_mod.PID): it for lw in (b.lists["stock"], b.lists["paper"]) for it in map(lw.item, range(lw.count()))}
    process = {pid: it.data(pb_mod.PROCESS) for pid, it in items.items()}
    assert items["tri-x-400-style"].text() == "Tri-X 400 style (35 mm)" and items["tri-x-400-style"].data(pb_mod.SPEED) == "400"
    assert process["tri-x-400-style"] == "D-76 / T-MAX" and process["velvia-50-style"] == "E-6" and process["endura-premier-style"] == "RA-4"
    assert process["polaroid-600-style"] == "Colour print"
    assert process["polaroid-55-style"] == "B&W print" and process["polaroid-55-negative-style"] == "B&W negative"
    assert process["passthrough"] == ""  # no film, so no developer
    assert process["my-tri-x"] == "D-76 / T-MAX" and items["my-tri-x"].data(pb_mod.SPEED) == "400"  # its parent's
    assert "Based on" not in items["cinestill-800t-style"].toolTip() and "Based on tri-x-400-style" in items["my-tri-x"].toolTip()
    b.select("stock", "velvia-50-style")
    assert b.name_label.text() == "Velvia 50 style" and b.facts.text() == "Fujifilm · ISO 50 · E-6 · Built-in, read-only"
    b.edit_btn.click()
    assert win.mode == "stock" and win.doc.sres.session.data["film"]["stock"] == "velvia-50-style"


def _pick_paper(win, pid):
    win.browser.select("stock", pid)
    lw = win.browser.lists[win.browser.current_tab()]
    lw.itemActivated.emit(lw.currentItem())


@pytest.mark.parametrize("tab,pid", [("stock", "portra-400-style"), ("development", "c41-push-1"), ("output", "print-ra4-neutral"),
                                     ("paper", "generic-ra4-paper"), ("session", "session-bw-example")])
def test_using_a_preset_keeps_the_inspector_tab(win, tab, pid):
    for i in range(win.inspector.count()):
        win.inspector.setCurrentIndex(i)
        win.browser.activated.emit(tab, pid)
        assert pid in win.browser.in_use() and win.inspector.currentIndex() == i
        win.doc.undo_stack.undo()


def _output(win):
    return win.doc.sres.parts["output"].data


@pytest.mark.parametrize("paper", ["multigrade-iv-rc-style", "cyanotype-paper", "generic-vc-bw-paper", "generic-ra4-paper"])
def test_choosing_a_paper_starts_a_print_and_keeps_the_film(win, paper):
    doc = win.doc
    film, n = doc.sres.session.data["film"]["stock"], doc.undo_stack.count()
    assert _output(win)["mode"] == "scan"
    _pick_paper(win, paper)
    assert _output(win)["print"]["paper_stock"] == paper and doc.sres.ok
    assert _output(win)["print"]["paper_development"] != ("ra4-standard" if paper != "generic-ra4-paper" else "bw-paper-standard")
    assert doc.sres.session.data["film"]["stock"] == film
    assert doc.undo_stack.count() == n + 1
    doc.undo_stack.undo()
    assert _output(win)["mode"] == "scan"


@pytest.mark.parametrize("film,paper", [("portra-400-style", "endura-premier-style"), ("hp5-plus-style", "multigrade-iv-rc-style"),
                                        ("passthrough", "endura-premier-style")])
def test_print_starts_on_paper_that_suits_the_film(win, film, paper):
    win.use_preset("stock", film)
    ev(win, TAB_OUTPUT)
    win.output_panel.print_rb.click()
    assert _output(win)["mode"] == "print" and _output(win)["print"]["paper_stock"] == paper and win.doc.sres.ok


def test_the_papers_layers_are_on_the_output_tab(win):
    out, paper = win.output_panel, win.output_panel.paper_panel
    ev(win, TAB_OUTPUT)
    assert not out.pages.isTabVisible(PAGE_PAPER)  # a scan has no paper
    n = win.doc.undo_stack.index()
    win.use_preset("output", "print-ra4-neutral")
    assert out.pages.isTabVisible(PAGE_PAPER)
    out.pages.setCurrentIndex(PAGE_PAPER)
    assert paper.stack.ids() == ["red", "green", "blue"] and paper.film_ref is None and paper.format_editor is None
    path = ("layers", Ident("green"), "thickness_um")
    paper.select_layer("green")
    set_spin(field(win, "paper_stock", path), 7.0)
    assert win.doc.sres.resolved.paper_stock.layers[1].thickness_um == 7.0
    ev(win, TAB_STOCK)  # the film has its own editor
    assert win.stock_panel.kind == "stock" and win.stock_panel.stack.ids()[0] == "blue"
    ev(win, TAB_OUTPUT)
    assert paper.isVisible()
    while win.doc.undo_stack.index() > n:
        win.doc.undo_stack.undo()
    assert _output(win)["mode"] == "scan" and not out.pages.isTabVisible(PAGE_PAPER) and out.scan_box.isVisible()


def test_jump_to_a_paper_layer(win):
    win.use_preset("output", "print-ra4-neutral")
    ev(win, TAB_STOCK)
    win.jump_to(Issue("error", "x", "layers", idpath=("layers", Ident("green"), "thickness_um"), target="paper_stock"))
    assert win.output_panel.paper_panel.isVisible() and win.output_panel.paper_panel.current_layer() == "green"
    assert win.last_jump[2].kind == "paper_stock"
    win.jump_to(Issue("error", "x", "print", idpath=("print", "source"), target="output"))
    assert win.output_panel.print_box.isVisible()


def test_preset_tabs_follow_the_inspector(win):
    tabs = win.browser.tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Film", "Development", "Output", "Paper", "Sessions"]


def test_passthrough_opens_in_every_panel(win):
    win.use_preset("stock", "passthrough")
    win.use_preset("development", "passthrough-development")
    assert win.doc.sres.ok and win.doc.sres.resolved.stock.layers == []
    for i in range(win.inspector.count()):
        ev(win, i)
    assert "No film" in win.stock_panel.note.text()
    dev = win.doc.sres.resolved.development.name  # has no effect, so it can't be chosen and isn't named below the picture
    combos = [c for p in (win.input_panel, win.dev_panel) for c in p.findChildren(RefCombo) if c.path == ("film", "development")]
    assert len(combos) == 2 and not any(c.isEnabled() for c in combos) and not win.dev_panel.form.isEnabled()
    win.renderer._start()
    assert dev not in win.renderer._recipe
    win.use_preset("stock", "generic-colour-neg-400")
    ev(win, TAB_DEV)
    assert win.dev_panel.ref.isEnabled() and win.dev_panel.form.isEnabled()
    win.renderer._start()
    assert win.doc.sres.resolved.development.name in win.renderer._recipe
    win.renderer.timer.stop()
    win.renderer.wait()


def test_print_source_is_on_the_output_tab(win):
    win.use_preset("output", "print-ra4-neutral")
    ev(win, TAB_OUTPUT)
    combo = field(win, "output", ("print", "source")).editor
    assert combo.isVisible() and _output(win)["print"].get("source", "auto") == "auto"
    win.doc.target("output").set(("print", "source"), "scan")
    assert win.doc.sres.resolved.output.print.source == "scan"


def test_closing_right_after_an_edit_starts_no_render(win, qtbot):
    """A render that began after the window closed kept the program running, out of sight."""
    qtbot.waitUntil(lambda: win.renderer.renders > 0, timeout=60000)
    win.doc.set_session_value(("render", "seed"), 5, "Seed", merge=False)
    gen = win.renderer.gen
    assert win.renderer.timer.isActive()
    win.close()
    win.doc.set_session_value(("render", "seed"), 6, "Seed", merge=False)
    qtbot.wait(300)
    assert win.renderer.gen == gen and not win.renderer.timer.isActive() and win.renderer.pool.activeThreadCount() == 0


# ---------------------------------------------------------------- tags


def _films(b):
    return {pid for _, pid in _rows(b.lists["stock"]) if pid}


def _tick(menu, tag):
    """As a click does: with the mouse, the menu open."""
    a = next(a for a in menu.actions() if a.data() == tag)
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(a).center())


def test_films_are_filtered_by_tags(win):
    b = win.browser
    everything, papers = _films(b), _rows(b.lists["paper"])
    menu = b.tags.menu
    menu.popup(win.mapToGlobal(win.rect().topLeft()))
    _tick(menu, "Moody")
    moody = _films(b)
    assert menu.isVisible() and "tri-x-400-style" in moody and "portra-160-style" not in moody and moody < everything
    n = next(a.text() for a in menu.actions() if a.data() == "B&W")
    _tick(menu, "B&W")  # both
    both = _films(b)
    assert n == f"B&&W  ({len(both)})" and "cinestill-800t-style" in moody - both
    assert not next(a for a in menu.actions() if a.data() == "Colour").isEnabled()  # no film has all three
    menu.close()
    assert b.tags.text.text() == "Moody, B&W" and _rows(b.lists["paper"]) == papers
    b.search.setText("hp5")
    assert _films(b) == {"hp5-plus-style"}
    b.search.setText("velvia")  # hidden by the tags: stay here and say so
    assert _rows(b.lists["stock"]) == [("No matches", None)] and b.current_tab() == "stock"
    b.select("stock", "velvia-50-style")
    assert b.current_entry().id == "velvia-50-style" and not b.tags.chosen and _films(b) == everything
    b.tags.set_tag("Night", True)
    b.tags.clear_button.click()
    assert _films(b) == everything


def test_tags_of_own_films(win, ids, monkeypatch):
    b = win.browser
    tag_menu = lambda: next(a.menu() for a in b.menu(b.lists["stock"].currentItem()).actions() if a.menu())  # noqa: E731
    b.select("stock", "portra-400-style")
    assert not tag_menu().isEnabled()  # built-in
    ids.append("my-film")
    b.derive()
    m = tag_menu()
    assert m.isEnabled() and next(a for a in m.actions() if a.data() == "Portraits").isChecked()  # its parent's
    next(a for a in m.actions() if a.data() == "Moody").trigger()
    b.tags.set_tag("Moody", True)
    assert "my-film" in _films(b) and win.doc.library.get("my-film").dirty
    monkeypatch.setattr(pb_mod.QInputDialog, "getText", staticmethod(lambda *a, **k: ("  Holiday 2026 ", True)))
    b.new_tag(b.current_entry())
    assert b.tags.count("Holiday 2026") == 1
    b.tags.clear()
    b.tags.set_tag("Holiday 2026", True)
    assert _films(b) == {"my-film"}
    win.doc.undo_stack.undo()  # the tag is gone, and with it the filter
    assert not b.tags.chosen and "gold-200-style" in _films(b)


def test_an_export_gets_an_ending_that_can_be_written(win, monkeypatch, tmp_path):
    asked, paths, answer = [], [], [QMessageBox.StandardButton.No]
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a: (str(tmp_path / "x.webp"), mw_mod.EXPORT_FILTERS["png"])))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a: asked.append(a[2]) or answer[0]))
    monkeypatch.setattr(win.renderer, "export", lambda path, scale: paths.append(Path(path).name))
    win.export_image()
    (tmp_path / "x.webp.png").write_bytes(b"")
    win.export_image()  # the dialog only asked about x.webp
    assert paths == ["x.webp.png"] and "x.webp.png already exists" in asked[0]


@pytest.mark.parametrize("film", ["aerochrome-style", "vision3-500t-style"])  # a lens filter and layers above others; tungsten light
def test_switching_to_a_target_curve_keeps_the_film(win, film):
    from filmsim.sim.pipeline import mean_density, prepare

    win.use_preset("stock", film)
    dev = win.doc.sres.parts["development"].model
    win.stock_panel.refresh()  # it is not shown
    log_h = np.linspace(-4, 2, 121)
    before = mean_density(prepare(win.doc.sres.parts["stock"].model, dev), log_h)[1]
    for lid in win.stock_panel.stack.ids():
        win.stock_panel.select_layer(lid)
        if win.doc.target("stock").get(("layers", Ident(lid), "role")) == "emulsion":
            win.stock_panel.layer_editor.response.switch.combo.setCurrentText("target")
    after = prepare(win.doc.sres.parts["stock"].model, dev)
    assert sum("fitted to target" in n for n in after.notes) == 3
    assert np.abs(np.array(mean_density(after, log_h)[1]) - before).max() < 0.03


def test_layers_and_couplers_with_the_keyboard(win, qtbot, monkeypatch):
    from PySide6.QtCore import Qt

    from filmsim.gui.widgets import coupler_matrix

    win.use_preset("stock", "portra-400-style")
    win.stock_panel.refresh()  # it is not shown
    stack = win.stock_panel.stack
    ids = stack.ids()
    win.stock_panel.select_layer(ids[0])
    assert stack.focusPolicy() & Qt.FocusPolicy.TabFocus
    qtbot.keyClick(stack, Qt.Key.Key_Up)
    assert stack.current == ids[0]
    qtbot.keyClick(stack, Qt.Key.Key_Down)
    assert stack.current == ids[1] and win.stock_panel.layer_editor.key[3] == ids[1]
    assert stack.accessibleDescription().startswith(ids[1])
    opened = []
    monkeypatch.setattr(coupler_matrix.CouplerDialog, "exec", lambda self: opened.append(self.windowTitle()))
    table = win.stock_panel.couplers.table
    table.setCurrentCell(0, 1)
    qtbot.keyClick(table, Qt.Key.Key_Return)
    assert len(opened) == 1


def test_a_layer_that_goes_away_while_it_is_dragged(win):
    stack = win.stock_panel.stack
    stack._drag_id, stack._drop_index = "gone", 0
    stack.mouseReleaseEvent(None)
    assert stack._drag_id is None


def test_curve_points_take_only_numbers_a_layer_can_reach(win):
    from PySide6.QtCore import QPointF

    win.use_preset("stock", "portra-400-style")
    path = ("layers", Ident("green"), "response")
    want = [[-4, 0.1], [-2, 1.0], [0, 2.2]]
    win.doc.target("stock").set(path, {"mode": "target", "points": want})
    win.stock_panel.select_layer("green")
    points = win.stock_panel.layer_editor.response.points
    for text in ("nan", "inf", "1e999", "much"):
        points.table.item(1, 1).setText(text)
        assert points.points() == want and points.table.item(1, 1).text() == "1"
    points.table.item(1, 1).setText("1,5")
    assert points.points()[1] == [-2, 1.5]
    points.refresh()  # the panel is not shown
    points._on_drag(QPointF(-2, 1.5), QPointF(-2, -9), True)
    assert points.points()[1] == [-2, 0]


def test_bands_start_where_the_curve_was():
    from filmsim.gui.widgets.spectral_editor import default_curve

    blue = {"model": "edge", "cut_nm": 480, "slope_nm": 5, "pass": "below"}
    assert 400 < default_curve("bands", blue, ())["bands"][0]["peak_nm"] < 460
    assert default_curve("bands", None, ())["bands"][0]["peak_nm"] == 545


def test_an_old_target_curve_is_shown_in_the_films_own_light(win):
    """Its exposures are in daylight, and stay so in the file."""
    from filmsim.render.estimate import estimate_curve

    win.use_preset("stock", "vision3-500t-style")  # for tungsten light
    win.stock_panel.select_layer("blue")
    lp = ("layers", Ident("blue"))
    t = win.doc.target("stock")
    log_h, own = estimate_curve(t.get(lp), stock=t.data)  # by its grains, in tungsten light
    t.set((*lp, "response"), {"mode": "target", "points": [[-4, 0.1], [-2, 1.0], [0, 2.2]]})
    points = win.stock_panel.layer_editor.response.points
    points.refresh()
    x, y = points.overlay_items[0].getData()
    assert np.abs(np.interp(log_h[20:-20], x, y) - own[20:-20]).max() < 0.02
    shown = points.points()
    assert shown[1][0] + 2 == pytest.approx(0.436, abs=0.01)
    points.table.item(1, 0).setText("-1.25")
    points.refresh()
    stored = win.doc.target("stock").get((*lp, "response", "points"))
    assert points.table.item(1, 0).text() == "-1.25" and stored[1][0] == pytest.approx(-1.25 - 0.436, abs=0.01)
    assert stored[0] == [-4, 0.1] and stored[2] == [0, 2.2] and "light" not in win.doc.target("stock").get((*lp, "response"))


def test_a_curve_file_from_elsewhere_is_copied_into_the_preset(win, tmp_path, monkeypatch, no_dialogs):
    from filmsim.gui.widgets.spectral_editor import SpectralCurveEditor

    path = ("layers", Ident("red"), "sensitivity", "sensitised")
    e = SpectralCurveEditor(win.doc, "stock", path, "Sensitised response")
    chosen = [tmp_path / "mine.csv"]
    chosen[0].write_text("nm,mine\n380,0\n500,1\n780,0\n", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a: (str(chosen[0]), "")))
    e._browse()
    now = e.curve_data()
    assert now["model"] == "sampled" and max(now["values"]) == 1  # the only column, whatever its name
    inside = win.library.user_root.path / "curves" / "mine.csv"
    inside.parent.mkdir(parents=True, exist_ok=True)
    chosen[0] = chosen[0].rename(inside)
    e._browse()
    assert e.curve_data()["path"] == "curves/mine.csv" and e.curve_data()["column"] == "mine"
    chosen[0].write_text("", encoding="utf-8")
    e._browse()
    assert "is empty" in no_dialogs[-1] and e.curve_data()["path"] == "curves/mine.csv"
    win.doc.undo_stack.undo()
    assert e.curve_data()["model"] == "sampled" and win.doc.sres.ok
