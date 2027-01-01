"""The look of the windows: dark grey with blue, and a light version.  What surrounds the picture stays the same in both.

Fusion draws the controls on every system, from the palette.  The style sheet only adds what a palette can't say.
Widgets take their colours from the palette, so that they follow a change of theme.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QApplication, QDockWidget

from .. import settings

LABELS = {"system": "Follow system", "light": "Light", "dark": "Dark"}
SCHEMES = {"system": Qt.ColorScheme.Unknown, "light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}

DARK = {"panel": "#292b2f", "paper": "#373a40", "bar": "#202226", "line": "#43464e", "edge": "#5b6069",
        "ink": "#f3f4f7", "quiet": "#bdc2cc", "off": "#878c96", "key": "#95c3ff", "on_key": "#152334", "selection": "#314e72",
        "error": "#ff9486", "warning": "#eab54f"}
LIGHT = {"panel": "#f1f2f4", "paper": "#ffffff", "bar": "#e3e5e9", "line": "#c8ccd3", "edge": "#9aa0aa",
         "ink": "#1c1e22", "quiet": "#555b65", "off": "#858b95", "key": "#1d5da6", "on_key": "#ffffff", "selection": "#c9def8",
         "error": "#ad231b", "warning": "#7a5000"}

QUIET = "color: palette(placeholder-text);"  # notes, and values that come from a parent preset
ERROR = "color: palette(bright-text);"  # a palette has no roles for these two, and Fusion doesn't use them
WARNING = "color: palette(link-visited);"

ROLES = {"Window": "panel", "WindowText": "ink", "Base": "paper", "AlternateBase": "bar", "Text": "ink", "Button": "paper", "ButtonText": "ink",
         "ToolTipBase": "paper", "ToolTipText": "ink", "PlaceholderText": "quiet", "Highlight": "selection", "HighlightedText": "ink",
         "Accent": "key", "Link": "key", "BrightText": "error", "LinkVisited": "warning"}

SHEET = """
QToolBar { background: %(bar)s; border: 0; border-bottom: 1px solid %(line)s; padding: 6px 8px; }
QStatusBar { background: %(bar)s; border-top: 1px solid %(line)s; }
QStatusBar::item { border: 0; }
QMainWindow::separator { background: %(line)s; width: 3px; height: 3px; }
QMainWindow::separator:hover { background: %(key)s; }
QDockWidget::title { background: %(panel)s; padding: 7px 10px; }

QToolButton, QDockWidget { font-size: %(size)spt; }
QPushButton, QToolButton { background: %(paper)s; border: 2px solid transparent; border-radius: 5px; padding: 3px 9px; }
QToolButton[autoRaise="true"] { background: transparent; padding: 2px 4px; }
QPushButton:hover, QToolButton:hover { background: %(line)s; }
QPushButton:pressed, QToolButton:pressed { background: %(edge)s; }
QPushButton:checked, QToolButton:checked { background: %(selection)s; }
QPushButton:disabled, QToolButton:disabled { color: %(off)s; }
QPushButton:focus, QToolButton:focus { border-color: %(key)s; }
QToolButton[popupMode="2"] { padding-right: 20px; }
QToolButton::menu-indicator { subcontrol-position: right center; right: 6px; }
QToolButton#fold { background: transparent; border: 0; border-top: 1px solid %(line)s; border-radius: 0; padding: 8px 2px; font-weight: bold; }
QToolButton#fold:hover { background: %(paper)s; }
QToolButton#fold:focus { border: 1px solid %(key)s; }
QToolButton#mode { background: transparent; padding: 4px 16px; border-radius: 4px; }
QToolButton#mode:hover { background: %(panel)s; }
QToolButton#mode:checked { background: %(selection)s; }
QPushButton#main, QToolButton#main { background: %(key)s; color: %(on_key)s; font-weight: bold; }
QPushButton#main:disabled, QToolButton#main:disabled { background: %(paper)s; color: %(off)s; }
QPushButton#main:focus, QToolButton#main:focus { border-color: %(ink)s; }

QTabWidget::pane { border: 0; border-top: 1px solid %(line)s; }
QTabBar::tab { background: transparent; color: %(quiet)s; padding: 6px; border: 0; border-bottom: 2px solid transparent; }
QTabBar::tab:hover { color: %(ink)s; }
QTabBar::tab:selected { color: %(ink)s; border-bottom-color: %(key)s; }
QTabBar QToolButton { padding: 0; }
QTabBar::tab:focus { background: %(selection)s; }

QComboBox { background: %(paper)s; border: 1px solid %(edge)s; border-radius: 4px; padding: 3px 7px; }
QComboBox:hover { background: %(line)s; }
QComboBox:focus { border-color: %(key)s; }
QComboBox:disabled { color: %(off)s; }

QGroupBox { border: 0; border-top: 1px solid %(line)s; margin-top: 12px; padding-top: 20px; font-weight: bold; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; top: 20px; }

QListView, QTreeView, QTableView { background: %(panel)s; alternate-background-color: %(bar)s; border: 0; }
QTreeView::item { padding: 4px 2px; }
QHeaderView::section { background: %(bar)s; color: %(quiet)s; border: 0; border-bottom: 1px solid %(line)s; padding: 5px 8px; }

QProgressBar { background: %(line)s; border: 0; border-radius: 2px; }
QProgressBar::chunk { background: %(key)s; border-radius: 2px; }
QScrollBar { background: transparent; border: 0; margin: 0; }
QScrollBar:vertical { width: 10px; }
QScrollBar:horizontal { height: 10px; }
QScrollBar::handle { background: %(edge)s; border-radius: 3px; margin: 2px; min-width: 24px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSlider::groove:horizontal { background: %(edge)s; height: 2px; border-radius: 1px; }
QSlider::handle:horizontal { background: %(ink)s; width: 12px; height: 12px; margin: -5px 0; border-radius: 6px; }
QSlider::handle:horizontal:disabled { background: %(edge)s; }
QSlider::handle:horizontal:focus { background: %(key)s; }
QToolTip { background: %(paper)s; color: %(ink)s; border: 1px solid %(edge)s; padding: 3px; }
"""

ICONS = {  # lines in a 24×24 box
    "open": "M2 6V4h7l3 3h9v3M2 6v13h17l3-9H5l-3 9",
    "undo": "M3 9h11a7 7 0 0 1 7 7v2M8 4 3 9l5 5",
    "redo": "M21 9H10a7 7 0 0 0-7 7v2M16 4l5 5-5 5",
    "photo": "M3 4h18v16H3z M3 16l6-6 4 4 3-3 5 5 M15 8h.1",
    "shoot": "M3 4h7v6H3z M14 4h7v6h-7z M3 14h7v6H3z M14 14h7v6h-7z",
    "stock": "M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5",
    "export": "M12 15V3m-5 5 5-5 5 5M4 13v7h16v-7",
}
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="%s" fill="none" stroke="%s" '
       'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def icon(name: str, role: QPalette.ColorRole = QPalette.ColorRole.ButtonText) -> QIcon:
    """One of ICONS in a colour of the palette, which it keeps: ask again after a change of theme."""
    out = QIcon()
    for mode, group in ((QIcon.Mode.Normal, QPalette.ColorGroup.Active), (QIcon.Mode.Disabled, QPalette.ColorGroup.Disabled)):
        pic = QPixmap(36, 36)  # 18 pixels on a high-resolution screen
        pic.fill(Qt.GlobalColor.transparent)
        p = QPainter(pic)
        svg = SVG % (ICONS[name], QGuiApplication.palette().color(group, role).name())
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, 36, 36))
        p.end()
        pic.setDevicePixelRatio(2)
        out.addPixmap(pic, mode)
    return out


def app_image(size: int) -> QImage:
    """The program's own icon.  Also for tools/package.py."""
    small = size <= 24
    svg = (Path(__file__).parent / ("icon-small.svg" if small else "icon.svg")).read_bytes()
    out = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r = QSvgRenderer(QByteArray(svg))
    if not small and sys.platform != "darwin":  # without the margin that macOS wants
        r.setViewBox(QRectF(100, 100, 824, 824))
    r.render(p)
    p.end()
    return out


def app_icon() -> QIcon:
    out = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        out.addPixmap(QPixmap.fromImage(app_image(size)))
    return out


def tint_buttons(dock: QDockWidget) -> None:
    """Qt's icons for floating and closing a panel are dark in both themes: draw them in the colour of the text."""
    for name in ("qt_dockwidget_floatbutton", "qt_dockwidget_closebutton"):
        b = dock.findChild(QAbstractButton, name)
        if b is None or b.icon().isNull():
            continue
        pic = b.icon().pixmap(b.iconSize(), b.devicePixelRatioF())
        p = QPainter(pic)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(pic.rect(), dock.palette().windowText())
        p.end()
        b.setIcon(QIcon(pic))


def paint(scheme: Qt.ColorScheme) -> None:
    """Give every window the colours of a scheme."""
    c = LIGHT if scheme == Qt.ColorScheme.Light else DARK
    pal = QPalette(QColor(c["paper"]), QColor(c["panel"]))  # Qt works out the shades for edges
    for role, name in ROLES.items():
        pal.setColor(getattr(QPalette.ColorRole, role), QColor(c[name]))
    for role in ("WindowText", "Text", "ButtonText", "HighlightedText"):
        pal.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor(c["off"]))
    app = QApplication.instance()
    app.setPalette(pal)
    app.setStyleSheet(SHEET % {**c, "size": app.font().pointSizeF()})  # macOS has smaller letters for tool buttons


def apply(theme: str | None = None) -> None:
    """``theme``: one of ``settings.THEMES``, or None for the saved one."""
    hints = QGuiApplication.styleHints()
    hints.setColorScheme(SCHEMES[theme or settings.theme()])
    paint(hints.colorScheme())


def start() -> None:
    """Once, before the first window.  With "Follow system" the colours then change with the system's."""
    QApplication.setStyle("Fusion")
    apply()
    QGuiApplication.styleHints().colorSchemeChanged.connect(paint)
