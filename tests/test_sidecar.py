"""Sidecar files: per-image settings beside the image, independent of the presets."""

from __future__ import annotations

import json
import shutil

import numpy as np
import pytest
import tifffile
from PySide6.QtWidgets import QMessageBox

from filmsim import spectral
from filmsim.gui.main_window import TAB_INPUT, TAB_STOCK
from filmsim.presets import sidecar
from filmsim.presets.library import Library, load_file, new_entry
from filmsim.presets.paths import Ident
from filmsim.presets.session import resolve_session
from filmsim.settings import spectral_grid
from test_gui import _pick, ev, field, ids, no_dialogs, set_spin, win  # noqa: F401 - fixtures

EXPOSURE = ("input", "exposure_offset_ev")
CONTRAST = ("input", "tone", "contrast")


@pytest.fixture
def photos(tmp_path):
    d = tmp_path / "photos"
    d.mkdir()
    for n in ("a.tif", "b.tif"):
        tifffile.imwrite(d / n, np.full((40, 60, 3), 9000, np.uint16), photometric="rgb")
    return d


@pytest.fixture
def w(win):  # noqa: F811
    yield win
    win.autosave.stop()
    win.renderer.timer.stop()
    win.renderer.wait()


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def value(w, path):
    return w.doc.target("session").get(path)


def test_settings_save_themselves_beside_the_image(w, photos, qtbot):
    side = photos / "a.tif.rdv"
    assert w.open_image(str(photos / "a.tif"))
    first = read(side)  # written at once, complete, although nothing was adjusted
    assert not w.doc.dirty_entries() and first["inherits"] is None and first["based_on"] == "session-example"
    assert first["input"]["path"] == "a.tif" and first["input"]["tone"]["contrast"] == 1
    assert first["presets"]["stock"]["id"] == "generic-colour-neg-400" and len(first["presets"]["stock"]["layers"]) > 3
    assert first["presets"]["development"] and first["presets"]["output"]
    assert "a.tif" in w.windowTitle()
    ev(w, TAB_INPUT)
    set_spin(field(w, "session", CONTRAST), 1.4)
    qtbot.waitUntil(lambda: read(side)["input"]["tone"]["contrast"] == 1.4, timeout=5000)
    first["input"]["tone"]["contrast"] = 1.4
    assert read(side) == first
    assert w.status_label.text() == "All saved"
    qtbot.waitUntil(lambda: "a.tif" in w.preview_label.toolTip(), timeout=15000)  # found beside the sidecar
    assert "not found" not in w.preview_label.toolTip()


def test_each_image_keeps_its_own_edits(w, photos):
    a, b = str(photos / "a.tif"), str(photos / "b.tif")
    w.open_image(a)
    w.doc.set_session_value(EXPOSURE, 1.0)
    w.open_image(b)  # no waiting: leaving an image saves it
    assert value(w, EXPOSURE) == 0
    w.doc.set_session_value(EXPOSURE, -2.0)
    w.doc.target("stock").set(("box_iso",), 200)
    w.open_image(a)
    assert value(w, EXPOSURE) == 1 and w.doc.target("stock").get(("box_iso",)) == 400
    assert not w.doc.undo_stack.canUndo()
    w.open_image(b + ".rdv")  # the sidecar opens its image
    assert value(w, EXPOSURE) == -2 and w.doc.target("stock").get(("box_iso",)) == 200
    # sidecars are not presets, and only the open one is loaded
    assert not [e for e in w.library.by_type("session") if e.image]
    assert [e.image.name for e in w.library.entries.values() if e.image] == ["b.tif"]
    # an undo is saved too, and closing saves
    w.doc.set_session_value(EXPOSURE, 3.0, merge=False)
    w.close()
    assert read(photos / "b.tif.rdv")["input"]["exposure_offset_ev"] == 3


def test_edits_made_before_opening_move_to_the_image(w, photos):
    untitled = w.doc.session_entry
    w.doc.set_session_value(EXPOSURE, 0.5)
    w.doc.use_preset(("film", "stock"), "generic-bw-pan-400")
    w.open_image(str(photos / "a.tif"))
    assert value(w, EXPOSURE) == 0.5 and value(w, ("film", "stock")) == "generic-bw-pan-400"
    assert not untitled.dirty
    assert w.save_sidecar() and read(photos / "a.tif.rdv")["input"]["exposure_offset_ev"] == 0.5


def test_preset_from_a_sidecar_and_back_onto_another_image(w, photos, ids):  # noqa: F811
    w.open_image(str(photos / "a.tif"))
    w.doc.set_session_value(CONTRAST, 1.4)
    w.doc.target("stock").set(("box_iso",), 200)
    ids.append("my-look")
    w.save_session_as()
    assert w.doc.session_entry.image is not None  # still on the image
    look = w.library.get("my-look")
    assert look.data["input"]["path"] is None and look.data["input"]["tone"]["contrast"] == 1.4
    assert look.name == "my-look" and look.data["presets"] == {}  # refers to the library's presets

    w.open_image(str(photos / "b.tif"))
    w.doc.set_session_value(EXPOSURE, 1.0)
    w.use_preset("session", "my-look")
    e = w.doc.session_entry
    assert e.data["based_on"] == "my-look" and e.data["inherits"] is None and value(w, EXPOSURE) == 0
    assert value(w, CONTRAST) == 1.4 and w.doc.target("stock").get(("box_iso",)) == 200
    w.doc.undo_stack.undo()
    assert value(w, EXPOSURE) == 1 and value(w, CONTRAST) == 1
    w.doc.undo_stack.redo()
    # tailoring the image leaves the preset alone, and applying it again resets the image
    w.doc.set_session_value(CONTRAST, 1.1)
    w.doc.target("stock").set(("box_iso",), 100)
    assert not look.dirty
    w.use_preset("session", "my-look")
    assert value(w, CONTRAST) == 1.4 and w.doc.target("stock").get(("box_iso",)) == 200
    n = w.doc.undo_stack.count()
    w.use_preset("session", "my-look")
    assert w.doc.undo_stack.count() == n
    # the next new image starts from the same preset; closing goes to the preset
    w.close_image()
    assert w.doc.session_id == "my-look"
    (photos / "b.tif.rdv").unlink()
    w.open_image(str(photos / "b.tif"))
    assert w.doc.session_entry.data["based_on"] == "my-look" and value(w, CONTRAST) == 1.4


def test_choosing_the_same_stock_or_another(w, photos):
    lib = w.library
    look = new_entry({"type": "session", "id": "look", "name": "look", "notes": "", "inherits": "session-example",
                      "overrides": {"stock": {"layers": [{"id": "red", "thickness_um": 6.5}]}}})
    look.mark_saved()
    lib.add(look)
    w.open_image(str(photos / "a.tif"))
    w.use_preset("session", "look")
    red = lambda: w.doc.sres.parts["stock"].data["layers"][3]["thickness_um"]  # noqa: E731
    assert red() == 6.5
    ev(w, TAB_STOCK)
    w.doc.target("stock").set(("box_iso",), 100)
    _pick(w.stock_panel.film_ref.combo, "generic-colour-neg-400")  # the one in use: reset
    assert w.doc.target("stock").get(("box_iso",)) == 400 and red() == 5.0
    _pick(w.stock_panel.film_ref.combo, "generic-bw-pan-400")  # has no red layer
    assert w.doc.sres.ok and w.doc.effective_overrides("stock") == {}


def test_overrides_to_preset_include_inherited_ones(w, photos, ids):  # noqa: F811
    look = new_entry({"type": "session", "id": "look", "name": "look", "notes": "", "inherits": "session-example",
                      "overrides": {"stock": {"layers": [{"id": "red", "thickness_um": 6.5}]}}})
    look.mark_saved()
    w.library.add(look)
    w.open_image(str(photos / "a.tif"))
    w.use_preset("session", "look")
    w.doc.target("stock").set(("box_iso",), 200)
    before = w.doc.sres.resolved.stock
    ids.append("my-stock")
    w.save_overrides_as_preset()
    after = w.doc.sres.resolved.stock
    assert after.id == "my-stock" and after.layers == before.layers and after.box_iso == 200
    assert w.doc.session_entry.data["overrides"]["stock"] == {}


def test_unreadable_sidecar_is_left_alone(w, photos, no_dialogs):  # noqa: F811
    side = photos / "a.tif.rdv"
    for text in ("{ half a file", '{"type": "stock", "id": "x"}', '{"schema_version": 99, "type": "session", "id": "x"}'):
        side.write_text(text, encoding="utf-8")
        sid = w.doc.session_id
        assert not w.open_image(str(photos / "a.tif"))
        assert "Cannot read" in no_dialogs[-1] and w.doc.session_id == sid
        assert side.read_text(encoding="utf-8") == text
    assert not w.open_image(str(photos / "missing.tif")) and "not found" in no_dialogs[-1]


def test_failed_save_is_reported_and_can_keep_the_image_open(w, photos, monkeypatch):
    w.open_image(str(photos / "a.tif"))
    w.doc.set_session_value(EXPOSURE, 1.0)
    monkeypatch.setattr(w.library, "save", lambda *a: (_ for _ in ()).throw(PermissionError("read-only")))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    assert not w.save_sidecar() and "a.tif.rdv" in w.status_label.toolTip()  # the text is cut to its width
    assert not w.open_image(str(photos / "b.tif"))
    assert w.doc.session_entry.image.name == "a.tif" and value(w, EXPOSURE) == 1


def test_sidecar_follows_its_file_name(w, photos):
    w.open_image(str(photos / "a.tif"))
    w.doc.set_session_value(EXPOSURE, 1.0)
    w.save_sidecar()
    shutil.copy(photos / "a.tif.rdv", photos / "b.tif.rdv")
    e = load_file(photos / "b.tif.rdv")
    assert (e.id, e.image, e.data["input"]["path"]) == ("image-b-tif", photos / "b.tif", "b.tif")
    assert not e.dirty and not e.load_issues


def test_csv_curves_are_written_out_unless_unreadable(tmp_path):
    lib = Library()
    ref = lib.get("generic-ra4-paper").data
    found = []

    def walk(n):
        if isinstance(n, dict):
            found.extend([n] if n.get("model") == "file" else [])
            [walk(v) for v in n.values()]
        elif isinstance(n, list):
            [walk(v) for v in n]

    walk(ref)
    grid = spectral_grid()
    out = sidecar._inline_curves(found[0], lib)
    assert out["model"] == "sampled" and max(out["values"]) > 0
    assert np.array_equal(spectral.evaluate(out, grid), spectral.evaluate(found[0], grid, lib.curve_roots))
    for bad in ({**found[0], "path": "curves/gone.csv"}, {**found[0], "column": "nope"}):
        assert sidecar._inline_curves(bad, lib) == bad  # not frozen as zeros: the error stays visible


def _my_stock(w, ids):  # noqa: F811
    ids.append("my-neg")
    w.browser.select("stock", "generic-colour-neg-400")
    e = w.browser.derive()
    ids.append("look")
    w.save_session_as()
    return e


def test_changing_or_deleting_a_preset_leaves_images_alone(w, photos, ids, tmp_path):  # noqa: F811
    """The user's case: a preset is changed for good after a batch was made with it."""
    e = _my_stock(w, ids)
    a, side = str(photos / "a.tif"), photos / "a.tif.rdv"
    w.open_image(a)
    resolved, text = w.doc.sres.resolved, side.read_text(encoding="utf-8")
    w.close_image()

    e.data["box_iso"] = 25
    e.data["layers"] = [{"id": "red", "thickness_um": 9.0}]
    w.library.save(e)
    look = w.library.get("look")
    look.data["input"] = {"exposure_offset_ev": 3.0}
    w.library.save(look)
    w.open_image(a)
    assert w.doc.sres.resolved == resolved and side.read_text(encoding="utf-8") == text
    assert "has changed since" in w.doc.target("stock").note
    # it still edits, resets and saves on its own copy
    w.doc.target("stock").set(("box_iso",), 100)
    assert w.doc.sres.resolved.stock.box_iso == 100
    w.doc.target("stock").reset(("box_iso",))
    assert w.doc.sres.resolved.stock == resolved.stock
    # choosing the preset again takes its present version, undoably
    ev(w, TAB_STOCK)
    _pick(w.stock_panel.film_ref.combo, "my-neg")
    assert w.doc.sres.resolved.stock.box_iso == 25 and w.doc.copy_is_current("stock")
    w.doc.undo_stack.undo()
    assert w.doc.sres.resolved == resolved
    w.close_image()

    for pid in ("look", "my-neg"):  # gone altogether
        w.library.get(pid).path.unlink()
        w.library.remove(pid) if pid != w.doc.session_id else None
    w.new_session()
    w.library.remove("look")
    assert w.open_image(a) and w.doc.sres.ok and w.doc.sres.resolved == resolved
    assert "no longer exists" in w.doc.target("stock").note
    # and its stock can be recovered as a preset, even without edits
    ids.append("rescued")
    w.save_overrides_as_preset()
    got = Library(w.library.roots).resolve("rescued").model
    assert got.box_iso == resolved.stock.box_iso and got.layers == resolved.stock.layers


def test_a_session_preset_from_an_outdated_image_keeps_its_look(w, photos, ids):  # noqa: F811
    e = _my_stock(w, ids)
    w.open_image(str(photos / "a.tif"))
    e.data["box_iso"] = 25
    w.library.save(e)
    w.doc.notify()
    ids.append("old-look")
    w.save_session_as()
    assert list(w.library.get("old-look").data["presets"]) == ["stock"]
    w.open_image(str(photos / "b.tif"))
    w.use_preset("session", "old-look")
    assert w.doc.sres.resolved.stock.box_iso == 400
    w.use_preset("session", "look")
    assert w.doc.sres.resolved.stock.box_iso == 25


def test_tuning_a_preset_on_a_photo(w, photos, ids):  # noqa: F811
    e = _my_stock(w, ids)
    w.open_image(str(photos / "a.tif"))
    w.open_image(str(photos / "b.tif"))
    w.doc.set_edit_mode("preset")
    for v in (6.1, 6.2, 6.3):  # a drag is one undo step
        w.doc.target("stock").set(("layers", Ident("red"), "thickness_um"), v)
    red = lambda: w.doc.sres.parts["stock"].data["layers"][3]["thickness_um"]  # noqa: E731
    assert red() == 6.3 and e.data["layers"] == [{"id": "red", "thickness_um": 6.3}]
    assert w.doc.undo_stack.count() == 1
    w.doc.undo_stack.undo()
    assert red() == 5.0 and "layers" not in e.data and w.doc.copy_is_current("stock")
    w.doc.undo_stack.redo()
    w.save()
    w.open_image(str(photos / "a.tif"))  # another image made with it keeps its copy
    assert red() == 5.0
    t = w.doc.target("stock")
    assert t.mode == "override"  # an edit to the preset would not show here
    # paper too is edited in the image, or in the preset
    w.doc.set_edit_mode("override")
    w.use_preset("output", "print-ra4-neutral")
    paper = w.library.get(w.doc.sres.references()["paper_stock"])
    w.doc.target("paper_stock").set(("box_iso",), 7)
    assert w.doc.sres.parts["paper_stock"].data["box_iso"] == 7 and not paper.dirty
    w.doc.renew_copy("paper_stock", paper.id)
    assert w.doc.sres.parts["paper_stock"].data["box_iso"] != 7


def test_a_paper_edited_on_a_photo_can_become_a_preset(w, photos, ids):  # noqa: F811
    w.open_image(str(photos / "a.tif"))
    w.doc.set_edit_mode("override")
    w.use_preset("output", "print-ra4-neutral")
    w.doc.target("paper_stock").set(("box_iso",), 7)
    w.doc.target("output").set(("print", "enlarger", "exposure_stops"), 0.5)
    before = w.doc.sres.resolved
    ids += ["my-paper", "my-print"]
    w.save_overrides_as_preset()
    new, now = Library(w.library.roots), w.doc.sres.resolved
    assert new.resolve("my-paper").model.box_iso == 7 and new.get("my-paper").data["kind"] == "paper"
    assert new.resolve("my-print").model.print.paper_stock == "my-paper" and not ids
    assert (now.output.id, now.paper_stock.id) == ("my-print", "my-paper") and not w.doc.own_copies()
    assert now.paper_stock.layers == before.paper_stock.layers and now.output.print.enlarger == before.output.print.enlarger


def test_a_curve_file_chosen_for_a_photo_is_copied_into_its_settings(w, photos):
    w.open_image(str(photos / "a.tif"))
    w.doc.set_edit_mode("override")
    f = w.library.user_root.path / "curves" / "x.csv"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("nm,value\n380,0\n550,1\n780,0\n", encoding="utf-8")
    at = ("layers", Ident("red"), "sensitivity", "sensitised")
    w.doc.target("stock").set(at, {"model": "file", "path": "curves/x.csv", "column": "value"})
    w.save_sidecar()
    f.unlink()
    curve = next(x for x in json.loads((photos / "a.tif.rdv").read_text(encoding="utf-8"))["overrides"]["stock"]["layers"] if x["id"] == "red")["sensitivity"]["sensitised"]
    assert curve["model"] == "sampled" and max(curve["values"]) == 1
    assert not [i.format() for i in w.doc.sres.issues if i.is_error]


def test_opening_an_image_never_asks(w, photos, monkeypatch):
    a, b = str(photos / "a.tif"), str(photos / "b.tif")
    w.open_image(a)
    w.doc.use_preset(("film", "stock"), "generic-bw-pan-400")
    w.doc.set_session_value(EXPOSURE, 1.0)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: pytest.fail("asked")))
    monkeypatch.setattr(QMessageBox, "exec", lambda *a: pytest.fail("asked"))
    stock = lambda: w.doc.sres.resolved.stock.id  # noqa: E731
    assert w.open_image(b) and stock() == "generic-colour-neg-400"
    assert w.open_image(a) and stock() == "generic-bw-pan-400" and value(w, EXPOSURE) == 1
    # from the test chart, with edits there: the image's own settings load, the edits stay in their session
    w.new_session()
    chart = w.doc.session_entry
    w.doc.set_session_value(EXPOSURE, -3.0)
    assert w.open_image(a) and stock() == "generic-bw-pan-400" and value(w, EXPOSURE) == 1
    assert chart.data["input"]["exposure_offset_ev"] == -3 and chart.id in w.statusBar().currentMessage()


def test_unedited_image_in_a_read_only_folder_can_be_left(w, photos, monkeypatch):
    monkeypatch.setattr(w.library, "save", lambda *a: (_ for _ in ()).throw(PermissionError("read-only")))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: pytest.fail("asked")))
    assert w.open_image(str(photos / "a.tif")) and w.open_image(str(photos / "b.tif"))


@pytest.mark.parametrize("sid", ["session-example", "session-bw-example"])
def test_frozen_settings_resolve_identically(sid, tmp_path):
    lib = Library()
    for stock in [e.id for e in lib.by_type("stock")]:
        img = tmp_path / "x.raf"
        live = {**sidecar.blank(img, sid), "film": {"stock": stock}}
        want = sidecar._resolve(lib, live)
        frozen = sidecar.freeze(live, lib)
        empty = Library(roots=[], load=False)
        empty.roots = lib.roots  # curves of overrides only
        got = sidecar._resolve(empty, frozen)  # without any preset
        assert [i for i in got.issues if i.is_error] == [i for i in want.issues if i.is_error] == []
        for k in ("development", "output"):
            assert getattr(got.resolved, k) == getattr(want.resolved, k)
        g, x = (r.resolved.stock.model_dump(exclude={"inherits"}) for r in (got, want))
        if "ra4" in stock:  # its CSV curve is written out as values
            assert '"model": "file"' not in json.dumps(frozen)
        else:
            assert g == x
        assert got.resolved.session.input == want.resolved.session.input and got.resolved.session.film == want.resolved.session.film


def test_renaming_the_stock_in_use_keeps_the_look(w, photos, ids):  # noqa: F811
    ids.append("my-neg")
    w.browser.select("stock", "generic-colour-neg-400")
    w.browser.derive()  # activates it in the untitled session
    ids.append("look")
    w.save_session_as()
    w.doc.target("stock").set(("box_iso",), 200)
    w.save()
    w.open_image(str(photos / "a.tif"))
    assert w.doc.session_entry.data["based_on"] == "look"
    w.browser.select("stock", "my-neg")
    ids.append("my-neg-2")
    w.browser.rename()
    assert w.doc.sres.resolved.stock.id == "my-neg-2" and w.doc.sres.resolved.stock.box_iso == 200


def test_cli_renders_an_image_with_its_sidecar(photos, tmp_path):
    from filmsim import cli

    def render(target, out):
        assert cli.main(["render", str(target), "-o", str(tmp_path / out), "--scale", "1"]) == 0
        return tifffile.imread(tmp_path / out).mean()

    plain = render(photos / "a.tif", "1.tif")
    (photos / "a.tif.rdv").write_text(json.dumps({"schema_version": 1, "type": "session", "id": "x", "inherits": "session-example",
                                                  "input": {"exposure_offset_ev": 2.0}}), encoding="utf-8")
    brighter = render(photos / "a.tif", "2.tif")
    assert brighter > plain * 1.1
    assert render(photos / "a.tif.rdv", "3.tif") == brighter
    assert cli.main(["validate", str(photos / "a.tif.rdv")]) == 0


def test_cli_says_what_is_wrong_with_a_file(photos, tmp_path, capsys):
    from filmsim import cli

    (photos / "b.tif").write_bytes(b"junk")
    for image, out, said in (("b.tif", "x.png", "TIFF"), ("a.tif", "x.webp", "unsupported export format"), ("a.tif", "no/x.png", "cannot write")):
        assert cli.main(["render", str(photos / image), "-o", str(tmp_path / out)]) == 1
        assert said in capsys.readouterr().err


def test_a_settings_file_with_a_byte_order_mark(photos):
    image = photos / "a.tif"
    lib = Library()
    lib.save(sidecar.new_sidecar(image, sidecar.from_preset(sidecar.blank(image, sidecar.DEFAULT_SESSION), lib, image)))
    f = sidecar.sidecar_path(image)
    f.write_bytes(b"\xef\xbb\xbf" + f.read_bytes())
    assert sidecar.state(image)[0] == sidecar.OPENED


def test_child_sessions_drop_overrides_meant_for_another_stock(make_lib):
    base = Library().get("session-example").data
    parent = {**base, "id": "p", "overrides": {"stock": {"box_iso": 100}, "development": {"time_scale": 2.0}}}
    kid = {"schema_version": 1, "type": "session", "id": "c", "inherits": "p"}
    r = resolve_session(make_lib(parent, kid, with_builtins=True), "c")
    assert r.parts["stock"].data["box_iso"] == 100 and r.parts["stock"].provenance(("box_iso",)) == "session:p"
    r = resolve_session(make_lib(parent, {**kid, "film": {"stock": "generic-colour-reversal-100"}}, with_builtins=True), "c")
    assert r.parts["stock"].chain[0][0] == "generic-colour-reversal-100"
    assert r.parts["development"].data["time_scale"] == 2.0


def test_saving_waits_for_whatever_is_reading_the_file(tmp_path):
    """Windows can't replace an open file, and the thumbnails' marks are read in the background."""
    import threading
    import time

    from filmsim.presets.library import write_atomic

    f = tmp_path / "a.tif.rdv"
    f.write_text("old", encoding="utf-8")
    opened = threading.Event()

    def reader():
        with f.open(encoding="utf-8"):
            opened.set()
            time.sleep(0.2)

    t = threading.Thread(target=reader)
    t.start()
    opened.wait()
    write_atomic(f, "new")
    t.join()
    assert f.read_text(encoding="utf-8") == "new" and [p.name for p in tmp_path.iterdir()] == ["a.tif.rdv"]


def test_a_film_that_does_not_exist_is_a_problem_to_repair(w, photos, qtbot):
    """Named by a settings file edited by hand."""
    image, side = photos / "a.tif", photos / "a.tif.rdv"
    w.open_image(str(image))
    w.open_image(str(photos / "b.tif"))
    d = read(side)
    d["film"]["stock"], d["presets"]["stock"] = "no-such-film", None
    side.write_text(json.dumps(d), encoding="utf-8")
    assert w.open_image(str(image))
    assert any("no-such-film" in i.message for i in w.doc.sres.issues if i.is_error)
    w.doc.set_session_value(EXPOSURE, 1.0)  # an edit looks for the missing copies
    assert w.save_sidecar() and read(side)["film"]["stock"] == "no-such-film"
    w.use_preset("stock", "gold-200-style")
    assert w.doc.sres.ok and read(photos / "b.tif.rdv")["film"]["stock"] != "gold-200-style"
    w.doc.set_session_value(("film", "stock"), "nor-this-one")  # by a script: the window offers only what there is
    assert not w.doc.sres.ok
