"""Light and dark windows."""

import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QLabel

from filmsim import settings
from filmsim.gui import app, theme
from filmsim.gui.main_window import MainWindow
from filmsim.gui.widgets.curve_editor import make_plot


def test_the_programs_icon_is_drawn_at_every_size(qapp):
    for size in theme.app_icon().availableSizes():
        im = theme.app_image(size.width())
        middle = im.pixelColor(size.width() * 2 // 5, size.width() * 2 // 5)
        assert im.pixelColor(0, 0).alpha() == 0 and middle.blue() > 200 > middle.red()


@pytest.fixture
def asked(monkeypatch):
    """The schemes asked of Qt, which can't draw them all without a screen."""
    out = []

    class Hints:
        def setColorScheme(self, s):  # noqa: N802
            out.append(s)

        def colorScheme(self):  # noqa: N802
            return out[-1]

    monkeypatch.setattr(theme.QGuiApplication, "styleHints", staticmethod(lambda: Hints()))
    app = QApplication.instance() or QApplication([])
    before = app.palette()
    yield out
    app.setStyleSheet("")
    app.setPalette(before)


@pytest.fixture
def old_colours(qapp):
    before = qapp.palette()
    yield
    qapp.setStyleSheet("")
    qapp.setPalette(before)


@pytest.fixture
def window(qtbot):
    def make():
        w = MainWindow()
        w._skip_close_check = True
        qtbot.addWidget(w)
        return w

    return make


def test_the_theme_is_applied_and_remembered(asked, window):
    w = window()
    assert w.theme_acts.checkedAction().data() == "system"
    next(a for a in w.theme_acts.actions() if a.data() == "dark").trigger()
    assert asked == [Qt.ColorScheme.Dark] and settings.theme() == "dark"
    assert window().theme_acts.checkedAction().data() == "dark"
    theme.apply()  # as at the next start
    assert asked[-1] == Qt.ColorScheme.Dark


def test_all_text_can_be_read_in_both_themes():
    def light(name):
        parts = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in QColor(name).getRgbF()[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2] + 0.05

    for c in (theme.DARK, theme.LIGHT):
        pairs = [(c[text], c[back]) for text in ("ink", "quiet", "error", "warning") for back in ("panel", "paper", "bar")]
        for text, back in [*pairs, (c["ink"], c["selection"]), (c["on_key"], c["key"])]:
            a, b = light(text), light(back)
            assert max(a, b) / min(a, b) >= 4.5, (text, back)


def test_notes_and_problems_follow_a_change_of_theme(asked, qtbot):
    lab = QLabel("█████")
    lab.setStyleSheet(theme.ERROR)
    qtbot.addWidget(lab)
    for name, c in (("dark", theme.DARK), ("light", theme.LIGHT)):
        theme.apply(name)
        img = lab.grab().toImage()
        assert c["error"] in {img.pixelColor(x, img.height() // 2).name() for x in range(img.width())}


def test_nonsense_means_the_systems_theme():
    p = settings.user_data_dir() / "config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    for v in ("purple", 3, ["dark"]):
        p.write_text(json.dumps({"theme": v}), encoding="utf-8")
        assert settings.theme() == "system"


def test_a_file_that_cannot_be_saved_is_reported(asked, window):
    w = window()
    p = settings.user_data_dir() / "config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{oops", encoding="utf-8")
    w.set_theme("dark")
    assert asked == [Qt.ColorScheme.Dark] and "Could not save" in w.statusBar().currentMessage()


def test_follow_system_follows_the_system(old_colours):
    theme.start()
    hints = QGuiApplication.styleHints()
    try:
        for scheme, colours in ((Qt.ColorScheme.Light, theme.LIGHT), (Qt.ColorScheme.Dark, theme.DARK)):
            hints.colorSchemeChanged.emit(scheme)  # as Qt does when the system changes
            assert QGuiApplication.palette().window().color().name() == colours["panel"]
    finally:
        hints.colorSchemeChanged.disconnect(theme.paint)


def test_the_numbers_of_a_curve_follow_the_theme(old_colours, qtbot):
    theme.paint(Qt.ColorScheme.Dark)
    plot, _ = make_plot()
    qtbot.addWidget(plot)
    plot.show()
    theme.paint(Qt.ColorScheme.Light)
    qtbot.waitUntil(lambda: plot.getAxis("bottom").textPen().color().name() == theme.LIGHT["quiet"], timeout=2000)


def test_the_window_follows_new_colours(window, qtbot):
    w = window()
    w.show()
    calls = []
    real = w.strip.restyle
    w.strip.restyle = lambda: (calls.append(1), real())
    old = QGuiApplication.palette()
    new = QPalette(old)
    new.setColor(QPalette.ColorRole.Window, Qt.GlobalColor.black)
    try:
        QGuiApplication.setPalette(new)
        qtbot.waitUntil(lambda: bool(calls), timeout=3000)
        qtbot.wait(100)
        assert len(calls) < 5  # it doesn't set itself off again
    finally:
        QGuiApplication.setPalette(old)


def test_panel_buttons_take_the_colour_of_the_text(qtbot):
    from PySide6.QtWidgets import QAbstractButton, QDockWidget

    d = QDockWidget("x")
    qtbot.addWidget(d)
    pal = d.palette()
    pal.setColor(QPalette.ColorRole.WindowText, Qt.GlobalColor.green)
    d.setPalette(pal)
    theme.tint_buttons(d)
    b = d.findChild(QAbstractButton, "qt_dockwidget_closebutton")
    img = b.icon().pixmap(b.iconSize()).toImage()
    seen = [c for x in range(img.width()) for y in range(img.height()) if (c := img.pixelColor(x, y)).alpha() > 200]
    assert seen and all(c.green() > 200 and c.red() < 60 for c in seen)


def test_gnome_tells_the_program_its_colours_at_the_start(monkeypatch):
    monkeypatch.setattr(app.sys, "platform", "linux")
    monkeypatch.delenv("QT_QPA_PLATFORMTHEME", raising=False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    assert app.for_qt(["filmsim-gui", "a.raf"]) == ["filmsim-gui", "-platformtheme", "xdgdesktopportal", "a.raf"]
    monkeypatch.setenv("QT_QPA_PLATFORMTHEME", "gtk3")  # the user's own choice
    assert app.for_qt(["filmsim-gui"]) == ["filmsim-gui"]
