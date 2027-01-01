import faulthandler
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path, PurePosixPath

import pytest

from filmsim import cli, log
from filmsim.gui import app


@pytest.fixture
def clean(monkeypatch):
    """Put logging back as it was."""
    root, level = logging.getLogger(), log.LOG.level
    handlers, hooks = list(root.handlers), (sys.excepthook, threading.excepthook)
    monkeypatch.setattr(faulthandler, "enable", lambda *a: None)  # pytest uses it for its own crash reports
    yield
    for h in [h for h in root.handlers if h not in handlers]:
        root.removeHandler(h)
        h.close()
    log.LOG.setLevel(level)
    sys.excepthook, threading.excepthook = hooks


def boom():
    raise RuntimeError("something broke")


def test_uncaught_errors_are_logged_without_a_console(clean, monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)  # as in the packaged window
    path = log.start()
    try:
        boom()
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    t = threading.Thread(target=boom, name="other")
    t.start()
    t.join()
    text = path.read_text(encoding="utf-8")
    assert log.version() in text
    assert text.count("RuntimeError: something broke") == 2 and "in boom" in text


def test_log_starts_before_numpy_loads(tmp_path):
    code = "import sys; sys.modules['numpy'] = None; from filmsim.gui.app import main; main(['filmsim-gui'])"
    env = {**os.environ, "FILMSIM_USER_DIR": str(tmp_path / "u"), "PYTHONPATH": os.pathsep.join(sys.path)}
    assert subprocess.run([sys.executable, "-c", code], env=env, capture_output=True).returncode
    assert "numpy" in (tmp_path / "u" / "filmsim.log").read_text(encoding="utf-8")


def test_large_log_is_put_aside(clean):
    path = log.log_path()
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x" * (log.KEEP_BYTES + 1))
    log.start()
    assert path.stat().st_size < 1000
    assert path.with_suffix(".old.log").stat().st_size == log.KEEP_BYTES + 1


def test_no_log_file_is_no_reason_to_stop(clean, monkeypatch, tmp_path):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("FILMSIM_USER_DIR", str(tmp_path / "file"))
    assert log.start() is None


@pytest.mark.parametrize("run", [lambda: cli.main(["--version"]), lambda: app.main(["filmsim-gui", "--version"])])
def test_version(run, capsys):
    with pytest.raises(SystemExit) as e:
        run()
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == f"filmsim {log.version()}"


def test_version_in_a_box_without_a_console(qapp, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: shown.append(a[2]))
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(SystemExit):
        app.parse(["--version"])
    assert shown == [f"filmsim {log.version()}\n"]


def test_path_argument():
    assert app.parse([]).paths == []
    assert app.parse(["a folder/b.RAF"]).paths == ["a folder/b.RAF"]
    assert app.parse(["a.RAF", "b.RAF"]).paths == ["a.RAF", "b.RAF"]


def test_several_paths_are_opened_like_dropped_ones(qapp, clean, monkeypatch):
    from filmsim.gui.main_window import MainWindow
    from filmsim.gui.render_controller import RenderController

    opened = []
    monkeypatch.setattr(RenderController, "schedule", lambda self: None)  # nobody waits for a render here
    monkeypatch.setattr(MainWindow, "open_paths", lambda self, paths: opened.append([p.name for p in paths]))
    monkeypatch.setattr(type(qapp), "exec", lambda *a: 0)
    assert app.main(["filmsim-gui", "a.RAF", "b.RAF"]) == 0
    assert opened == [["a.RAF", "b.RAF"]]


def test_wrong_argument_is_one_box(qapp, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: shown.append(a[2]))
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(SystemExit) as e:
        app.parse(["--wrong"])
    assert e.value.code == 2
    assert len(shown) == 1 and "usage:" in shown[0] and "--wrong" in shown[0]


def test_a_thread_that_ends_itself_is_no_error(clean):
    path = log.start()
    t = threading.Thread(target=sys.exit)
    t.start()
    t.join()
    assert "uncaught" not in path.read_text(encoding="utf-8")


def test_photos_that_a_mac_hands_over_are_opened_together(qtbot, tmp_path):
    """In a program of its own, since there can be only one QApplication."""
    code = """
import sys
from pathlib import Path
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QFileOpenEvent
from filmsim.gui.main_window import Application
app = Application(["filmsim-gui"])
app.given.connect(lambda files: (print(*[f.name for f in files]), app.quit()))
QTimer.singleShot(20000, app.quit)
for name in ("a.RAF", "b c.RAF"):
    app.sendEvent(app, QFileOpenEvent(QUrl.fromLocalFile(sys.argv[1] + "/" + name)))
app.exec()
"""
    got = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, timeout=120)
    assert got.stdout == "a.RAF b c.RAF\n", got.stderr


def test_the_entry_in_the_menu_of_linux(qapp, tmp_path, monkeypatch):
    from filmsim.gui import linux_menu

    monkeypatch.setattr(linux_menu.platformdirs, "user_data_dir", lambda: str(tmp_path / "share"))
    monkeypatch.setattr(linux_menu, "program", lambda: PurePosixPath("/home/a b/100% $x/filmsim-gui"))
    text = linux_menu.add().read_text(encoding="utf-8")
    assert r'Exec="/home/a b/100%% \\$x/filmsim-gui" %F' in text.splitlines()
    icon = next(line.removeprefix("Icon=") for line in text.splitlines() if line.startswith("Icon="))
    assert Path(icon).is_file()
