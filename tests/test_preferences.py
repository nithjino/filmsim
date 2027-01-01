"""Preferences: threads and graphics card, kept per computer."""

from __future__ import annotations

import json

import numba
import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QDialogButtonBox, QFileDialog, QMessageBox

from filmsim import parallel, settings
from filmsim.gui import main_window, preferences, render_controller
from filmsim.io.export import save_image
from filmsim.presets.library import Library
from filmsim.render import physical, tiles
from filmsim.render.interface import CancelToken
from filmsim.settings import Export, Performance
from filmsim.sim import gpu
from test_tiles import picture, session


@pytest.fixture
def config():
    p = settings.user_data_dir() / "config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


@pytest.fixture
def no_env(monkeypatch):
    monkeypatch.delenv("FILMSIM_GPU")
    monkeypatch.setattr(gpu, "_load", lambda: (None, "no card here"))  # quick, and the same everywhere


@pytest.fixture
def dialog(qtbot, no_env, monkeypatch):
    monkeypatch.setattr(parallel, "MAX_WORKERS", 8)

    def make():
        d = preferences.PreferencesDialog()
        qtbot.addWidget(d)
        qtbot.waitUntil(lambda: "no card here" in d.performance.gpu_status.text())
        return d

    return make


def test_defaults_and_keeping_the_rest_of_the_file(config):
    assert settings.performance() == Performance(0, True)
    config.write_text('{"spectral_grid": {"step_nm": 5}}', encoding="utf-8")
    settings.save_preferences(Performance(3, False))
    assert settings.performance() == Performance(3, False)
    assert json.loads(config.read_text(encoding="utf-8")) == {"spectral_grid": {"step_nm": 5}, "performance": {"threads": 3, "gpu": False, "own_demosaic": Performance.own_demosaic}}


@pytest.mark.parametrize("text", ['{"performance": {"threads": "many", "gpu": 7}}', '{"performance": {"threads": -2}}', '{"performance": 1}', "[1]", "{oops"])
def test_nonsense_in_the_file_means_defaults(config, text):
    config.write_text(text, encoding="utf-8")
    assert settings.performance() == Performance()


def test_threads_are_limited(config, monkeypatch):
    monkeypatch.setattr(parallel, "MAX_WORKERS", 8)
    assert parallel.workers() == 8
    settings.save_preferences(Performance(threads=3))
    assert parallel.workers() == 3
    settings.save_preferences(Performance(threads=99))
    assert parallel.workers() == 8


@pytest.mark.skipif(not parallel._numba_allows_threads(), reason="without OpenMP work isn't shared out, see docs/install.md")
def test_a_render_keeps_to_the_limit(config, monkeypatch):
    monkeypatch.setattr(parallel, "SMALL", 1)
    monkeypatch.setattr(parallel, "MAX_WORKERS", 4)
    monkeypatch.setattr(tiles, "WHOLE_PX", 1)
    limits, pools = [], []
    monkeypatch.setattr(numba, "set_num_threads", lambda n: limits.append(n))
    real = parallel._pool
    monkeypatch.setattr(parallel, "_pool", lambda n: pools.append(n) or real(n))
    lib = Library()
    rs = session(lib, "portra-400-style", "c41-standard", "scan-neutral")

    def render():
        return physical.PhysicalRenderer(lib.curve_roots).render(rs, picture(), None, 1.0, CancelToken()).data

    settings.save_preferences(Performance(threads=2))
    two = render()
    assert limits[0] == min(2, numba.config.NUMBA_NUM_THREADS) and set(pools) == {2}
    pools.clear()
    settings.save_preferences(Performance(threads=1))
    assert np.array_equal(render(), two) and not pools


def test_the_gpu_preference_and_the_environment(config, monkeypatch):
    monkeypatch.setattr(gpu, "_load", lambda: ("card", ""))
    monkeypatch.delenv("FILMSIM_GPU")
    assert gpu.available()
    settings.save_preferences(Performance(gpu=False))
    assert not gpu.available()
    monkeypatch.setenv("FILMSIM_GPU", "1")
    assert gpu.available()
    settings.save_preferences(Performance(gpu=True))
    monkeypatch.setenv("FILMSIM_GPU", "0")
    assert not gpu.available()


def test_dialog_saves_cancels_and_restores(dialog):
    d = dialog()
    assert d.performance.threads.text() == "Automatic (all 8)" and d.performance.gpu.isChecked()
    d.performance.threads.setValue(5)
    d.performance.gpu.setChecked(False)
    d.reject()
    assert settings.performance() == Performance() and not d.performance_changed
    d.accept()
    assert settings.performance() == Performance(5, False) and d.performance_changed
    d = dialog()
    assert d.performance.threads.value() == 5 and not d.performance.gpu.isChecked()
    d.buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).click()
    assert settings.performance() == Performance(5, False)  # only once accepted
    d.accept()
    assert settings.performance() == Performance()


def test_the_demosaic_is_a_choice(dialog):
    d = dialog()
    box = d.performance.own_demosaic
    assert box.isChecked() is Performance.own_demosaic
    box.setChecked(not Performance.own_demosaic)
    d.accept()
    assert settings.performance() == Performance(own_demosaic=not Performance.own_demosaic)
    assert dialog().performance.own_demosaic.isChecked() is not Performance.own_demosaic


def test_the_environment_locks_the_box_and_the_preference_survives(dialog, monkeypatch):
    settings.save_preferences(Performance(gpu=True))
    monkeypatch.setenv("FILMSIM_GPU", "0")
    d = dialog()
    assert not d.performance.gpu.isEnabled() and not d.performance.gpu.isChecked() and "FILMSIM_GPU" in d.performance.gpu_status.text()
    d.performance.threads.setValue(2)
    d.accept()
    assert settings.performance() == Performance(2, True)


def test_a_preference_that_is_gone_does_no_harm(config):
    config.write_text('{"performance": {"threads": 2, "gpu": false, "fast_grain": true}}', encoding="utf-8")
    assert settings.performance() == Performance(2, False)


def test_a_broken_file_is_not_overwritten(dialog, config, monkeypatch):
    said = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: said.append(a[2])))
    config.write_text("{oops", encoding="utf-8")
    d = dialog()
    d.performance.threads.setValue(2)
    d.accept()
    assert said and not d.result() and config.read_text(encoding="utf-8") == "{oops"


def test_the_window_renders_again_after_a_change(qtbot, no_env, monkeypatch):
    w = main_window.MainWindow()
    w._skip_close_check = True
    qtbot.addWidget(w)
    asked = []
    monkeypatch.setattr(w.renderer, "schedule", lambda: asked.append(1))
    monkeypatch.setattr(preferences.PreferencesDialog, "exec", lambda d: (d.performance.threads.setValue(1), d.accept(), d.result())[-1])
    w.act_preferences.trigger()
    assert settings.performance().threads == 1 and len(asked) == 1
    w.act_preferences.trigger()  # nothing changed this time
    assert len(asked) == 1


# ---------------------------------------------------------------- export


@pytest.fixture
def win(qtbot, no_env):
    w = main_window.MainWindow()
    w._skip_close_check = True
    qtbot.addWidget(w)
    return w


def change(monkeypatch, win, fill):
    """Open the preferences, fill something in and press OK."""
    monkeypatch.setattr(preferences.PreferencesDialog, "exec", lambda d: (fill(d), d.accept(), d.result())[-1])
    win.act_preferences.trigger()


def test_export_preferences_are_read_with_care(config):
    config.write_text(json.dumps({"export": {"format": "webp", "folder": 3, "jpeg_quality": 101, "png_compression": True}}), encoding="utf-8")
    assert settings.export() == Export()
    config.write_text(json.dumps({"export": {"format": "tif", "jpeg_quality": 80}, "performance": {"threads": 2}}), encoding="utf-8")
    settings._preferences.cache_clear()
    assert settings.export() == Export("tif", "", 80, 6) and settings.performance().threads == 2
    settings.save_preferences(Export(jpeg_quality=70))
    assert settings.performance().threads == 2 and settings.export().jpeg_quality == 70


def test_quality_and_compression_reach_the_files(tmp_path):
    rgb = np.random.default_rng(1).normal(0.5, 0.1, (120, 160, 3)).astype(np.float32)
    size = {}
    for q, c in ((60, 0), (100, 9)):
        settings.save_preferences(Export(jpeg_quality=q, png_compression=c))
        size["jpg", q] = save_image(tmp_path / f"{q}.jpg", rgb).stat().st_size
        size["png", c] = save_image(tmp_path / f"{c}.png", rgb).stat().st_size
    assert size["jpg", 60] < 0.6 * size["jpg", 100] and size["png", 9] < 0.95 * size["png", 0]
    with Image.open(tmp_path / "0.png") as a, Image.open(tmp_path / "9.png") as b:
        assert np.array_equal(np.asarray(a), np.asarray(b))


def test_export_window_starts_with_the_preferences(win, monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a: asked.append(a) or ("", "")))
    win.export_image()
    assert asked[-1][2].endswith(".jpg") and asked[-1][4].startswith("JPEG")
    win._last_export_dir = str(tmp_path / "earlier")

    def fill(d):
        d.export.format.setCurrentIndex(d.export.format.findData("tif"))
        d.export.folder.setText(str(tmp_path))

    renders = []
    monkeypatch.setattr(win.renderer, "schedule", lambda: renders.append(1))
    change(monkeypatch, win, fill)
    assert not renders  # the picture has nothing to do with it
    win.export_image()
    assert asked[-1][2] == str(tmp_path / "test-chart.tif") and asked[-1][4].startswith("TIFF")
    settings.save_preferences(Export(folder=str(tmp_path / "unplugged")))
    assert "unplugged" not in win._default_export_path()


def test_a_name_without_an_ending_gets_the_chosen_format(win, monkeypatch, tmp_path):
    out = []
    monkeypatch.setattr(win.renderer, "export", lambda p, scale: out.append(p) or "stop here")
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: None))
    for flt in ("PNG (*.png)", ""):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, f=flt: (str(tmp_path / "x"), f)))
        settings.save_preferences(Export(format="tif"))
        win.export_image()
    assert [p[-4:] for p in out] == [".png", ".tif"]


def test_batch_window_follows_unless_something_else_was_chosen(win, monkeypatch, tmp_path):
    b = win.batch
    change(monkeypatch, win, lambda d: (d.export.format.setCurrentIndex(1), d.export.folder.setText(str(tmp_path))))
    assert b.format.currentData() == ".png" and b.folder.text() == str(tmp_path)
    b.format.setCurrentIndex(b.format.findData(".tif"))
    change(monkeypatch, win, lambda d: (d.export.format.setCurrentIndex(0), d.export.folder.clear()))
    assert b.format.currentData() == ".tif" and b.folder.text() == ""


def test_a_folder_that_does_not_exist_is_refused(dialog, monkeypatch, tmp_path):
    said = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: said.append(a[2])))
    d = dialog()
    d.export.folder.setText(str(tmp_path / "nowhere"))
    d.accept()
    assert said and not d.result() and settings.export() == Export()
    d.buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).click()
    d.accept()
    assert d.result()


# ---------------------------------------------------------------- grain of exports


class Modes(list):
    scales: list  # of the same renders


@pytest.fixture
def modes(monkeypatch):
    """The grain mode of every full-size render, without the wait."""
    from filmsim.render.interface import DisplayImage

    seen, scales = Modes(), []
    seen.scales = scales

    class Quick:
        def render(self, rs, img, *a, **k):
            seen.append(rs.session.render.grain)
            scales.append(a[1])
            return DisplayImage(data=np.zeros((4, 4, 3), np.float32), before=None, clipped=None, before_clipped=None, placeholder=False, note="")

    monkeypatch.setattr(physical, "select_renderer", lambda rs, roots: (Quick(), ""))
    return seen


def test_render_tab_exports_and_names_the_grain(win, qtbot, modes, monkeypatch, tmp_path):
    win.start.chart_btn.click()
    p = win.render_panel
    win.inspector.setCurrentIndex(main_window.TAB_RENDER)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a: (str(tmp_path / "x.png"), "")))

    def export():
        with qtbot.waitSignal(win.renderer.exported, timeout=60000) as sig:
            p.export_btn.click()
            assert p.export_btn.isEnabled()  # another one can follow, like in the menu
        assert sig.args[0]
        return modes[-1]

    assert p.export_note.text() == "Exports with Analytic grain" and export() == "analytic_preview"
    win.doc.set_session_value(("render", "grain"), "monte_carlo", "Grain", merge=False)
    assert p.export_note.text() == "Exports with Monte Carlo grain" and export() == "monte_carlo"
    change(monkeypatch, win, lambda d: d.export.grain.setCurrentIndex(d.export.grain.findData("analytic_preview")))
    assert "Analytic grain for every image" in p.export_note.text() and export() == "analytic_preview"
    assert win.doc.sres.resolved.session.render.grain == "monte_carlo"  # the image keeps its own
    assert win.batch.grain.currentData() == "analytic_preview"


def test_the_preview_is_always_analytic(win, qtbot, modes, monkeypatch):
    monkeypatch.setattr(render_controller, "select_renderer", physical.select_renderer)  # the quick one
    win.doc.set_session_value(("render", "grain"), "monte_carlo", "Grain", merge=False)
    start = win.renderer.renders
    qtbot.waitUntil(lambda: win.renderer.renders > start, timeout=20000)
    assert set(modes) == {"analytic_preview"}
    assert win.doc.sres.resolved.session.render.grain == "monte_carlo"  # what the image keeps, and exports use


def test_batch_uses_the_grain_and_size_chosen_in_its_window(win, qtbot, modes, tmp_path):
    from filmsim import batch
    from filmsim.presets import sidecar

    src = tmp_path / "a.tif"
    save_image(src, np.full((20, 30, 3), 0.5, np.float32))
    batch.apply_preset(win.library, [src], "session-bw-example")
    side = sidecar.sidecar_path(src)
    own = side.read_bytes()
    for grain, size, want in (("monte_carlo", 2, "monte_carlo"), ("image", 1, "analytic_preview")):
        win.batch.grain.setCurrentIndex(win.batch.grain.findData(grain))
        win.batch.size.setCurrentIndex(win.batch.size.findData(size))
        win.batch.folder.setText(str(tmp_path / "out"))
        win.batch.replace_files.setChecked(True)
        win.batch.add([str(src)])
        said = []
        win.batch.signals.step.connect(lambda *_, said=said: said.append(win.batch.status.text()))
        win.batch.export()
        assert win.batch.bar.maximum() == 1000
        qtbot.waitUntil(lambda: win.batch.token is None, timeout=60000)
        assert said[0] == "Exporting image 1 of 1: Opening the image"
        assert "1 done" in win.batch.status.text() and (modes[-1], modes.scales[-1]) == (want, size)
    assert side.read_bytes() == own and settings.export() == Export()  # only for the exports


def test_batch_keeps_the_grain_chosen_there(win, monkeypatch):
    b = win.batch.grain
    b.setCurrentIndex(b.findData("monte_carlo"))
    change(monkeypatch, win, lambda d: d.export.quality.setValue(70))
    assert b.currentData() == "monte_carlo"


def test_grain_names_in_the_window_and_in_the_files(win, monkeypatch):
    from PySide6.QtWidgets import QComboBox

    combo = next(c for c in win.render_panel.findChildren(QComboBox) if c.findData("monte_carlo") >= 0)
    assert [combo.itemText(i) for i in range(combo.count())] == ["Analytic", "Monte Carlo"]
    combo.setCurrentIndex(1)
    assert win.doc.sres.resolved.session.render.grain == "monte_carlo"


def test_the_export_size_is_a_default_for_both_windows(win, monkeypatch, config):
    tab, many = win.render_panel.export_size, win.batch.size
    assert (tab.currentData(), many.currentData()) == (1, 1)
    change(monkeypatch, win, lambda d: d.export.size.setCurrentIndex(d.export.size.findData(2)))
    assert settings.export().size == 2 and (tab.currentData(), many.currentData()) == (2, 2)
    tab.setCurrentIndex(tab.findData(1))  # chosen here, so it stays
    change(monkeypatch, win, lambda d: d.export.quality.setValue(70))
    assert (tab.currentData(), many.currentData()) == (1, 2)


@pytest.mark.parametrize("size", [0, 3, True, "2", 1.5])
def test_nonsense_export_sizes_mean_the_default(config, size):
    config.write_text(json.dumps({"export": {"size": size}}), encoding="utf-8")
    assert settings.export().size == 1
