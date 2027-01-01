"""The neighbours of the open image are decoded before they are opened."""

from __future__ import annotations

import threading
import time

import numpy as np
import pytest
import tifffile

from filmsim import batch
from filmsim.gui import render_controller as rc
from filmsim.io.raw import ImageLoadError, chart_source
from filmsim.presets import jsonio, sidecar
from filmsim.render.interface import CancelToken
from filmsim.sim.white_balance import WhiteBalance
from test_gui import no_dialogs, win  # noqa: F401 - fixtures
from test_window import raws, w  # noqa: F401 - fixtures

PLAIN = WhiteBalance()


@pytest.fixture
def opened(monkeypatch):
    """The names of the files that were decoded, in order."""
    names = []

    def fake(path, half):
        names.append(rc.Path(path).name)
        return chart_source(40, 60)

    monkeypatch.setattr(rc, "open_source", fake)
    return names


def settled(w, qtbot):  # noqa: F811
    qtbot.waitUntil(lambda: not w.renderer._busy, timeout=20000)
    w.renderer.finish()


def kept(w):  # noqa: F811
    return sorted(rc.Path(k[0]).name for k, d in w.renderer.cache.sources.items() if k[0] is not None and d.source is not None)


def test_neighbours_are_decoded_once_and_others_forgotten(w, raws, qtbot, opened):  # noqa: F811
    for n in "defg":
        (raws / f"{n}.raf").write_bytes(b"")
    w.open_image(str(raws / "c.raf"))
    settled(w, qtbot)
    assert opened == ["c.raf", "d.raf", "b.raf"] and kept(w) == ["b.raf", "c.raf", "d.raf"]
    assert not (raws / "d.raf.rdv").exists()  # still counts as not opened
    w.step_image(1)
    settled(w, qtbot)
    assert opened[3:] == ["e.raf"] and kept(w) == ["c.raf", "d.raf", "e.raf"]
    w.step_image(-1)
    settled(w, qtbot)
    assert opened[4:] == ["b.raf"] and kept(w) == ["b.raf", "c.raf", "d.raf"]
    w.open_image(str(raws / "g.raf"))
    settled(w, qtbot)
    assert opened[5:] == ["g.raf", "f.raf"] and kept(w) == ["f.raf", "g.raf"]


def test_a_folder_reads_its_first_image_ahead(w, raws, qtbot, opened):  # noqa: F811
    settled(w, qtbot)
    w.open_folder(raws)
    w.renderer.finish()
    assert opened == ["a.raf"]


def test_a_neighbour_is_read_as_its_own_settings_need_it(w, raws, qtbot, monkeypatch):  # noqa: F811
    keys = []
    monkeypatch.setattr(w.renderer.cache, "read_ahead", lambda key, token: keys.append(key))
    w.open_image(str(raws / "c.raf"))
    settled(w, qtbot)
    w.open_image(str(raws / "a.raf"))
    settled(w, qtbot)
    f = sidecar.sidecar_path(raws / "c.raf")
    data = jsonio.loads(f.read_text(encoding="utf-8"))
    data["input"]["white_balance"] = "as_shot"
    data["render"]["preview_scale"] = 1.0
    f.write_text(jsonio.dumps(data), encoding="utf-8")
    keys.clear()
    w.open_image(str(raws / "b.raf"))
    settled(w, qtbot)
    (path, wb, _, half), first = keys
    assert path == str(raws / "c.raf") and wb.mode == "as_shot" and not half
    assert first[0] == str(raws / "a.raf") and first[3]


def test_opening_waits_for_a_decode_that_has_begun(monkeypatch):
    began, go, calls = threading.Event(), threading.Event(), []

    def slow(path, half):
        calls.append(path)
        began.set()
        assert go.wait(10)
        return chart_source(40, 60)

    monkeypatch.setattr(rc, "open_source", slow)
    cache, got = rc.ImageCache(), []
    ahead = threading.Thread(target=cache.read_ahead, args=(("x.raf", PLAIN, "none", True), CancelToken()))
    ahead.start()
    assert began.wait(10)
    opening = threading.Thread(target=lambda: got.append(cache.source("x.raf", True)[0]))
    opening.start()
    time.sleep(0.05)
    assert not got
    go.set()
    ahead.join(10)
    opening.join(10)
    assert len(calls) == 1 and got[0] is cache.source("x.raf", True)[0]


def test_a_broken_neighbour_is_tried_once_and_reported_when_opened(monkeypatch):
    calls = []

    def broken(path, half):
        calls.append(path)
        raise ImageLoadError("cannot decode")

    monkeypatch.setattr(rc, "open_source", broken)
    cache, key = rc.ImageCache(), ("x.raf", PLAIN, "none", True)
    cache.read_ahead(key, CancelToken())
    cache.read_ahead(key, CancelToken())
    assert len(calls) == 1
    with pytest.raises(ImageLoadError, match="cannot decode"):
        cache.get(key)
    assert len(calls) == 2


def test_cancelled_before_it_began(opened):
    token = CancelToken()
    token.cancel()
    rc.ImageCache().read_ahead(("x.raf", PLAIN, "none", True), token)
    assert opened == []


def test_an_export_uses_the_file_in_memory(win, qtbot, tmp_path, monkeypatch):  # noqa: F811
    f = tmp_path / "x.tif"
    tifffile.imwrite(f, (np.random.default_rng(1).random((40, 60, 3)) * 65535).astype(np.uint16), photometric="rgb")
    win.open_image(str(f))
    settled(win, qtbot)
    source = win.renderer.cache.loaded(str(f), False)
    before = source.data.copy()

    def export(name):
        with qtbot.waitSignal(win.renderer.exported, timeout=60000) as sig:
            assert win.renderer.export(str(tmp_path / name)) is None
        assert sig.args[0], sig.args[1]
        return (tmp_path / name).read_bytes()

    read, real = [], batch.open_source
    monkeypatch.setattr(batch, "open_source", lambda *a, **k: read.append(a) or real(*a, **k))
    from_memory = export("a.png")
    assert read == [] and np.array_equal(source.data, before)
    win.renderer.cache.clear()
    assert export("b.png") == from_memory and len(read) == 1


def test_what_counts_as_loaded(monkeypatch):
    def fake(path, half):
        s = chart_source(40, 60)
        s.is_raw = path.endswith("raf")
        return s

    monkeypatch.setattr(rc, "open_source", fake)
    cache = rc.ImageCache()
    assert cache.loaded("x.raf", False) is None and not cache.sources
    small = cache.source("x.raf", True)[0]
    assert cache.loaded("x.raf", True) is small and cache.loaded("x.raf", False) is None
    large = cache.source("x.raf", False)[0]
    assert cache.loaded("x.raf", False) is large
    assert cache.loaded("x.tif", False) is None
    assert cache.source("x.tif", True)[0] is cache.loaded("x.tif", False)
    cache.source(None, False)
    assert cache.loaded(None, False) is None  # the test chart isn't a file
