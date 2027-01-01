"""Batch work: one preset over many images, export with each image's own settings."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import tifffile
from PIL import Image

from filmsim import batch, settings
from filmsim.cli import main
from filmsim.gui.main_window import TAB_INPUT
from filmsim.presets.library import Library
from filmsim.render.interface import CancelToken
from test_gui import ev, no_dialogs, win  # noqa: F401 - fixtures

BW = "session-bw-example"


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def brighten(side, ev_):
    d = read(side)
    d["input"]["exposure_offset_ev"] = ev_
    side.write_text(json.dumps(d), encoding="utf-8")


@pytest.fixture
def photos(tmp_path):
    d = tmp_path / "photos"
    d.mkdir()
    for n in ("a.tif", "b.tif", "c.tif"):
        tifffile.imwrite(d / n, np.full((40, 60, 3), 0.18, np.float32), photometric="rgb")
    return d


def names(d):
    return [d / n for n in ("a.tif", "b.tif", "c.tif")]


def test_find_images(photos):
    for n in ("z.RAF", "Y.raf", "z.RAF.rdv", "._Y.raf"):
        (photos / n).write_bytes(b"")
    (photos / "sub.raf").mkdir()
    found = batch.find_images([photos, photos / "a.tif", photos / "z.RAF.rdv", photos / "a.tif"])
    assert [p.name for p in found] == ["Y.raf", "z.RAF", "a.tif"]  # RAWs only from a folder, no duplicates


def test_apply_gives_each_image_its_own_complete_sidecar(photos):
    lib = Library()
    rep = batch.apply_preset(lib, names(photos)[:2], BW)
    assert rep.summary() == "2 done"
    d = read(photos / "a.tif.rdv")
    assert d["inherits"] is None and d["based_on"] == BW and d["input"]["path"] == "a.tif"
    assert d["presets"]["stock"]["id"] == "generic-bw-pan-400"
    assert read(photos / "b.tif.rdv")["input"]["path"] == "b.tif"
    # a second preset leaves the adjusted image alone, unless asked
    brighten(photos / "a.tif.rdv", 1.5)
    rep = batch.apply_preset(lib, names(photos), "session-example")
    assert [i.status for i in rep.items] == ["skipped", "done", "done"]
    assert read(photos / "b.tif.rdv")["based_on"] == "session-example"
    assert read(photos / "a.tif.rdv")["input"]["exposure_offset_ev"] == 1.5
    rep = batch.apply_preset(lib, names(photos), "session-example", overwrite=True)
    d = read(photos / "a.tif.rdv")
    assert rep.summary() == "3 done" and d["based_on"] == "session-example" and d["input"]["exposure_offset_ev"] == 0


def test_apply_reports_failures_and_goes_on(photos):
    (photos / "b.tif.rdv").write_text("{ broken", encoding="utf-8")
    (photos / "x.txt").write_text("no image")
    images = [photos / "gone.tif", photos / "b.tif", photos / "x.txt", photos / "a.tif"]
    rep = batch.apply_preset(Library(), images, BW, overwrite=True)
    assert [i.status for i in rep.items] == ["failed", "failed", "failed", "done"]
    assert (photos / "b.tif.rdv").read_text(encoding="utf-8") == "{ broken"  # edits we can't read stay
    assert not (photos / "gone.tif.rdv").exists() and not (photos / "x.txt.rdv").exists()
    for bad in ("generic-bw-pan-400", "nope"):
        with pytest.raises(ValueError, match="not a session preset"):
            batch.apply_preset(Library(), images, bad)


def test_export_uses_each_images_own_settings(photos, tmp_path):
    lib, out = Library(), tmp_path / "out"
    batch.apply_preset(lib, names(photos), BW)
    brighten(photos / "b.tif.rdv", 2.0)
    (photos / "c.tif").write_bytes(b"not a tiff")
    seen = []
    images = [photos / "c.tif", photos / "a.tif", photos / "b.tif"]
    rep = batch.export(lib, images, out, ".png", progress=lambda n, t, i: seen.append((n, t, i.status)))
    assert seen == [(1, 3, "failed"), (2, 3, "done"), (3, 3, "done")]
    assert rep.of("failed")[0].image == photos / "c.tif" and rep.of("failed")[0].message
    files = sorted(p.name for p in out.iterdir())
    assert files == ["a.png", "b.png"]  # and no leftovers
    a, b = (np.asarray(Image.open(out / f)).mean() for f in files)
    assert b > a + 40
    # existing pictures stay unless asked
    (out / files[0]).write_bytes(b"mine")
    assert batch.export(lib, images[1:2], out, ".png").items[0].status == "skipped"
    assert (out / files[0]).read_bytes() == b"mine"
    assert batch.export(lib, images[1:2], out, ".png", overwrite=True).items[0].status == "done"


def test_export_needs_settings_and_keeps_same_names_apart(photos, tmp_path):
    other = photos / "other"
    other.mkdir()
    (other / "a.tif").write_bytes((photos / "a.tif").read_bytes())
    lib = Library()
    batch.apply_preset(lib, [photos / "a.tif", other / "a.tif"], BW)
    rep = batch.export(lib, [photos / "a.tif", other / "a.tif", photos / "b.tif"], tmp_path / "out")
    assert [i.status for i in rep.items] == ["done", "done", "skipped"] and "apply a preset" in rep.items[2].message
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["a.jpg", "a_2.jpg"]
    assert not (photos / "b.tif.rdv").exists()  # exporting writes no settings


def test_export_never_replaces_the_cameras_picture_or_the_image(photos):
    lib = Library()
    batch.apply_preset(lib, names(photos)[:2], BW)
    exif = Image.Exif()
    exif[batch.MAKE] = "FUJIFILM"
    Image.new("RGB", (8, 8)).save(photos / "a.jpg", exif=exif)  # beside the RAW
    before = (photos / "a.jpg").read_bytes()
    for over in (False, True):
        rep = batch.export(lib, names(photos)[:2], photos, overwrite=over)
        assert rep.items[0].status == "skipped" and "camera" in rep.items[0].message
    assert rep.items[1].status == "done"  # an export of ours, replaced
    assert (photos / "a.jpg").read_bytes() == before and not batch.from_camera(photos / "b.jpg")
    source = (photos / "a.tif").read_bytes()
    assert batch.export(lib, names(photos)[:1], photos, ".tif", overwrite=True).items[0].status == "failed"
    assert (photos / "a.tif").read_bytes() == source


def test_single_export_suggests_the_images_name(b, photos, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    from filmsim import settings

    w = b.main
    assert Path(w._default_export_path()).name == "test-chart.jpg"
    w.open_image(str(photos / "a.tif"))
    assert Path(w._default_export_path()) == photos / "a.jpg"
    settings.save_preferences(settings.Export(format="tif"))
    assert Path(w._default_export_path()) == photos / "a_2.tif"  # not the image itself
    started = []
    monkeypatch.setattr(w.renderer, "export", lambda p, scale: started.append(p) or "stop here")
    for chosen in ("a.tif", "my name.tif"):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, c=chosen: (str(photos / c), "")))
        w.export_image()
    assert [Path(p).name for p in started] == ["my name.tif"]


def test_export_can_be_cancelled(photos, tmp_path):
    lib, tok = Library(), CancelToken()
    batch.apply_preset(lib, names(photos), BW)
    rep = batch.export(lib, names(photos), tmp_path / "out", progress=lambda *_: tok.cancel(), cancel=tok)
    assert rep.cancelled and len(rep.items) == 1 and len(list((tmp_path / "out").iterdir())) == 1


@pytest.mark.parametrize("preset,grain,limit", [(BW, "analytic_preview", 400_000), (BW, "monte_carlo", 400_000), ("session-example", "monte_carlo", 1), (BW, "analytic_preview", 1)])
def test_export_tells_how_far_it_is(photos, tmp_path, monkeypatch, preset, grain, limit):
    from filmsim.render import tiles

    for k in ("WHOLE_PX", "GRAIN_WHOLE_PX"):
        monkeypatch.setattr(tiles, k, limit)
    for k in ("TILE_PX", "GRAIN_TILE_PX"):
        monkeypatch.setattr(tiles, k, 20)
    lib, seen, ends = Library(), [], {}
    batch.apply_preset(lib, names(photos)[:1], preset)
    side = photos / "a.tif.rdv"
    d = read(side)
    d["film"]["format"] = {"label": "tiny", "width_mm": 0.18, "height_mm": 0.12}  # 3 µm pixels: few grains to draw
    side.write_text(json.dumps(d), encoding="utf-8")
    tok = CancelToken(lambda step, share: seen.append((step, share)))
    real = tok.begin
    monkeypatch.setattr(tok, "begin", lambda step: (ends.setdefault(tok._step, tok._done), real(step)))
    assert batch.export(lib, names(photos)[:1], tmp_path / "out", cancel=tok, grain=grain).summary() == "1 done"
    assert list(dict.fromkeys(s for s, _ in seen)) == ["open", "light", "grain", "scan", "save"]
    shares = [x for _, x in seen]
    assert np.diff(shares).min() > -1e-9 and shares[0] == 0 and shares[-1] < 1 + 1e-9
    assert ends["grain"] == pytest.approx(1.0)  # every tile, layer and population counted once


@pytest.mark.parametrize("ahead", [1, 2])
def test_exports_overlap_but_are_told_in_order(photos, tmp_path, monkeypatch, ahead):
    """The next image is opened while one renders, and the one before it saved."""
    import threading
    import time

    from filmsim.sim import gpu

    lib, log, busy, most = Library(), [], {"open": 0, "save": 0}, {"open": 0, "save": 0}
    batch.apply_preset(lib, names(photos), BW)
    lock = threading.Lock()

    def slow(kind, real, s):
        def run(*a, **k):
            with lock:
                log.append(kind)
                busy[kind] += 1
                most[kind] = max(most[kind], busy[kind])
            time.sleep(s)
            try:
                return real(*a, **k)
            finally:
                with lock:
                    busy[kind] -= 1
                    log.append("/" + kind)
        return run

    monkeypatch.setattr(gpu, "available", lambda: ahead == 2)
    monkeypatch.setattr(gpu, "film", lambda: None)  # there may be no card
    monkeypatch.setattr(batch, "_open", slow("open", batch._open, 0.1))
    monkeypatch.setattr(batch, "_save", slow("save", batch._save, 0.3))
    told, started = [], []
    images = [photos / "a.tif", photos / "b.tif", photos / "none.tif", photos / "a.tif"]
    rep = batch.export(lib, images, tmp_path / "out", ".png", progress=lambda n, t, i: told.append((n, i.image.name, i.status)), started=started.append)
    assert told == [(1, "a.tif", "done"), (2, "b.tif", "done"), (3, "none.tif", "failed"), (4, "a.tif", "done")] and started == [1, 2, 3, 4]
    assert rep.summary() == "3 done, 1 failed" and [i.message for i in rep.of("done")] == ["a.png", "b.png", "a_2.png"]
    assert most == {"open": ahead, "save": ahead}
    assert log.index("open", 2) < log.index("/save")  # overlapped


def test_an_export_takes_images_that_are_added_meanwhile(photos, tmp_path):
    lib, (a, b_, c) = Library(), names(photos)
    batch.apply_preset(lib, [a, b_, c], BW)
    images, more, told = [a], [b_, c], []

    def progress(n, total, item):
        told.append((n, total, item.image.name))

    rep = batch.export(lib, images, tmp_path / "out", progress=progress, started=lambda n: images.append(more.pop(0)) if more else None)
    assert rep.summary() == "3 done" and told == [(1, 3, "a.tif"), (2, 3, "b.tif"), (3, 3, "c.tif")]


def test_a_picture_that_cannot_be_saved_does_not_stop_the_rest(photos, tmp_path, monkeypatch):
    lib, real = Library(), batch.save_image
    batch.apply_preset(lib, names(photos), BW)

    def save(path, *a, **k):
        if ".a.part" in str(path):
            raise OSError("disk full")
        return real(path, *a, **k)

    monkeypatch.setattr(batch, "save_image", save)
    rep = batch.export(lib, [photos / "a.tif", photos / "b.tif"], tmp_path / "out", ".png")
    assert [(i.status, i.image.name) for i in rep.items] == [("failed", "a.tif"), ("done", "b.tif")] and "disk full" in rep.items[0].message
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["b.png"]


def test_progress_without_a_plan_or_a_listener():
    seen = []
    t = CancelToken(lambda *a: seen.append(a))
    t.begin("grain")
    t.advance(0.5)
    assert not seen
    CancelToken().advance(1.0)
    t.plan(open=1, grain=3)
    t.begin("grain")
    t.advance(0.5)
    t.advance(0.9)  # more than there is
    assert seen == [("grain", 0.25), ("grain", 0.625), ("grain", 1.0)]


def test_time_left():
    from filmsim.gui.render_controller import time_left

    assert time_left(1, 0.5) == "" and time_left(60, 0.001) == ""
    assert time_left(10, 0.25) == ", about 30 s left" and time_left(60, 0.25) == ", about 3 min left"
    assert time_left(3600, 0.25) == ", about 3 hours left"


def test_cli(photos, tmp_path, capsys):
    files = [str(p) for p in names(photos)[:2]]
    assert main(["batch", "apply", BW, *files]) == 0
    assert main(["batch", "export", *files, "-o", str(tmp_path / "out"), "--format", "tif", "--scale", "0.5"]) == 0
    assert tifffile.imread(tmp_path / "out" / "a.tif").shape == (20, 30, 3)
    capsys.readouterr()
    assert main(["batch", "export", str(photos / "gone.tif"), *files, "-o", str(tmp_path / "out2")]) == 1
    got = capsys.readouterr()
    assert "2 done, 1 failed" in got.out and "gone.tif: file not found" in got.err
    assert main(["batch", "apply", BW, str(tmp_path / "out")]) == 1  # a folder without RAWs


def test_time_left_of_a_batch():
    from filmsim.gui.batch_page import BatchTime

    t = BatchTime(12, 100.0)
    assert t.left(101, 1, 0.5) == ""  # too early
    t.finish(1, batch.SKIPPED, 101)
    assert t.left(110, 2, 0.5) == ", about 4 min left"  # half an image in 10 s, 10.5 to go
    t.finish(2, batch.DONE, 120)
    assert t.left(120, 3, 0.9) == ", about 3 min left"  # 10 images at 20 s
    t.finish(3, batch.DONE, 130)  # 15 s each
    for n in range(4, 10):
        t.finish(n, batch.SKIPPED, 130)  # these say nothing about the speed
    assert t.left(130, 10, 0.0) == ", about 45 s left"
    assert t.left(140, 10, 0.5) == ", about 35 s left"
    assert t.left(500, 10, 0.9) == ", about 30 s left"  # a slow one: the others still have to come
    t.finish(12, batch.DONE, 510)
    assert t.left(510, 12, 1.0) == ""


# ---------------------------------------------------------------- GUI


@pytest.fixture
def b(win):  # noqa: F811
    win.open_batch()
    yield win.batch
    win.batch.stop()
    win.autosave.stop()
    win.renderer.timer.stop()
    win.renderer.wait()


def column(b, c):
    return [b.list.topLevelItem(i).text(c) for i in range(b.list.topLevelItemCount())]


def test_window_applies_and_exports(b, photos, tmp_path, qtbot):
    w = b.main
    assert not b.apply_box.isEnabled()
    b.add(names(photos)[:2])
    b.add(names(photos)[1:])  # no duplicates
    assert column(b, 0) == ["a.tif", "b.tif", "c.tif"] and column(b, 1) == ["none yet"] * 3 and b.counts.text() == "3 photos, reading 3 thumbnails"
    picture = lambda i: b.list.topLevelItem(i).icon(0).pixmap(72, 48).toImage().pixelColor(36, 24).alpha()  # noqa: E731
    qtbot.waitUntil(lambda: all(picture(i) for i in range(3)), timeout=10000)
    qtbot.waitUntil(lambda: b.counts.text() == "3 photos", timeout=2000)
    b.preset.setCurrentIndex(b.preset.findData(BW))
    b.apply_btn.click()
    assert column(b, 1) == ["not adjusted"] * 3 and column(b, 2) == ["done"] * 3
    # fix one image in the main window; its latest edit is exported although it was not saved yet
    b.list.itemDoubleClicked.emit(b.list.topLevelItem(1), 0)
    assert w.doc.session_entry.image == photos / "b.tif"
    ev(w, TAB_INPUT)
    w.doc.set_session_value(("input", "exposure_offset_ev"), 2.0)
    w.set_mode("shoot")
    b.folder.setText(str(tmp_path / "out"))
    b.format.setCurrentIndex(b.format.findData(".png"))
    b.export_btn.click()
    b._time.began -= 60  # as if it took longer: these are done before there is anything to tell
    texts = []
    b.signals.step.connect(lambda *_: texts.append(b.status.text()))
    assert not b.apply_box.isEnabled() and b.cancel_btn.isVisibleTo(b)
    (photos / "late").mkdir()
    shutil.copy(photos / "a.tif", photos / "late" / "d.tif")
    b.add([photos / "late" / "d.tif"])
    assert column(b, 2)[3] == "Not in this export"  # it has no settings
    for end in ("", ".rdv"):
        shutil.copy(photos / f"a.tif{end}", photos / "late" / f"e.tif{end}")
    b.add([photos / "late" / "e.tif"])
    assert column(b, 2)[4] == "" and b.bar.maximum() == 4000
    b.list.topLevelItem(3).setSelected(True)
    qtbot.waitUntil(lambda: b.token is None, timeout=60000)
    assert any(t.startswith("Exporting image ") and t.endswith(" left") for t in texts)
    b._remove()
    assert "4 done" in b.status.text() and b.export_box.isEnabled() and b.counts.text() == "4 photos, 1 adjusted, 4 done"
    means = [np.asarray(Image.open(p)).mean() for p in sorted((tmp_path / "out").iterdir())]
    assert means[1] > means[0] + 40 and abs(means[2] - means[0]) < 5 and means[3] == means[0]


def test_replacing_settings_of_the_open_image_can_be_undone(b, photos):
    w = b.main
    assert w.open_image(str(photos / "a.tif"))
    w.doc.set_session_value(("input", "exposure_offset_ev"), 1.0)
    b.add(names(photos)[:2])
    b.preset.setCurrentIndex(b.preset.findData(BW))
    b.apply_btn.click()  # keeps it
    assert w.doc.target("session").get(("input", "exposure_offset_ev")) == 1.0
    b.replace_settings.setChecked(True)
    b.apply_btn.click()
    assert w.doc.target("session").get(("film", "stock")) == "generic-bw-pan-400" and column(b, 2) == ["done"] * 2
    assert read(photos / "a.tif.rdv")["based_on"] == BW
    w.doc.undo_stack.undo()
    assert w.doc.target("session").get(("input", "exposure_offset_ev")) == 1.0


def test_applying_asks_first_and_can_be_cancelled(b, photos, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    w = b.main
    assert w.open_image(str(photos / "a.tif")) and w.open_image(str(photos / "b.tif"))
    w.doc.set_session_value(("input", "exposure_offset_ev"), 1.0)  # b is adjusted, and not saved yet
    b.add(names(photos))
    b.preset.setCurrentIndex(b.preset.findData(BW))
    asked, answer = [], [QMessageBox.StandardButton.Cancel]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: asked.append(a[2]) or answer[0]))
    b.apply_btn.click()
    assert asked[-1].startswith("2 images will get the preset") and "1 not opened yet" in asked[-1] and "1 opened, not adjusted" in asked[-1]
    assert "1 will be left as it is" in asked[-1] and "nothing was changed" in b.status.text()
    assert read(photos / "a.tif.rdv")["based_on"] == "session-example" and not (photos / "c.tif.rdv").exists()
    answer[0] = QMessageBox.StandardButton.Yes
    b.apply_btn.click()
    assert [read(photos / f"{n}.tif.rdv")["based_on"] for n in "abc"] == [BW, "session-example", BW]
    assert column(b, 1) == ["not adjusted", "adjusted", "not adjusted"] and column(b, 2)[1].startswith("skipped")
    b.replace_settings.setChecked(True)
    b.apply_btn.click()
    assert asked[-1].startswith("3 images") and "1 adjusted, these adjustments will be lost" in asked[-1]
    assert read(photos / "b.tif.rdv")["based_on"] == BW and w.doc.undo_stack.canUndo()
    # only adjusted images: nothing to ask
    w.doc.set_session_value(("input", "exposure_offset_ev"), 1.0)
    b.replace_settings.setChecked(False)
    for i in (2, 0):
        b.list.takeTopLevelItem(i)
    n = len(asked)
    b.apply_btn.click()
    assert len(asked) == n and column(b, 2)[0].startswith("skipped")


def test_films_in_anothers_development_get_their_own(b, photos, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    w, lib = b.main, b.main.library
    a, second, third = names(photos)
    batch.apply_preset(lib, [a, second, third], "session-example")
    for p in (a, second):
        side = p.with_name(p.name + ".rdv")
        d = read(side)
        d["film"]["stock"], d["overrides"]["development"] = "velvia-100-style", {"time_scale": 1.2}
        side.write_text(json.dumps(d), encoding="utf-8")
    assert w.open_image(str(a))
    b.add(names(photos))
    asked, answer = [], [QMessageBox.StandardButton.Cancel]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *q, **k: asked.append(q[2]) or answer[0]))
    b.own_btn.click()
    assert asked[0].startswith("2 images will get") and "2 × " in asked[0] and read(second.with_name("b.tif.rdv"))["film"]["development"] == "c41-standard"
    answer[0] = QMessageBox.StandardButton.Yes
    b.own_btn.click()
    assert column(b, 2) == ["done", "done", ""]
    for p in (a, second):
        d = read(p.with_name(p.name + ".rdv"))
        assert d["film"]["development"] == "e6-standard" == d["presets"]["development"]["id"] and not d["overrides"]["development"]
    assert read(third.with_name("c.tif.rdv"))["film"]["development"] == "c41-standard"
    b.own_btn.click()
    assert len(asked) == 2 and b.status.text().startswith("Every image")
    w.doc.undo_stack.undo()
    assert w.doc.sres.session.data["film"]["development"] == "c41-standard"


def test_changing_many_images_can_be_stopped(b, photos, monkeypatch):
    from filmsim.gui import batch_page

    class Box(batch_page.QProgressDialog):
        def setValue(self, n):  # noqa: N802
            self.canceled.emit()

    monkeypatch.setattr(batch_page, "QProgressDialog", Box)
    b.add(names(photos))
    b.apply_btn.click()
    assert column(b, 1) == ["not adjusted", "none yet", "none yet"] and "(cancelled)" in b.status.text()


def test_the_progress_bar_learns_how_long_the_steps_take(photos, monkeypatch):
    lib = Library()
    batch.apply_preset(lib, names(photos)[:1], BW)
    rs = batch.image_session(names(photos)[0], lib)
    now = [0.0]
    monkeypatch.setattr("filmsim.render.interface.time.monotonic", lambda: now[0])

    def export() -> dict[str, float]:
        """The shares of the steps, which take 1, 2, 3, 4 and 0 s."""
        begins, tok = {}, CancelToken(lambda step, share: begins.setdefault(step, share))
        batch._plan(rs, "a.jpg", tok, 1.0)
        for s, step in enumerate(("open", "light", "grain", "scan", "save"), 1):
            tok.begin(step)
            now[0] += s % 5
        batch._learn(rs, "a.jpg", tok, 1.0)
        return begins

    assert export()["scan"] != pytest.approx(0.6, abs=0.05)
    assert export() == pytest.approx({"open": 0, "light": 0.1, "grain": 0.3, "scan": 0.6, "save": 1.0}, abs=0.001)
    assert set(settings.pace()) == {"open", "light", "grain analytic_preview", "scan", "save"}  # still known after a restart
    (settings.user_data_dir() / "config.json").write_text('{"pace": {"open": "?", "light": -1, "scan": 2}}', encoding="utf-8")
    assert settings.pace() == {"scan": 2.0} and export()
