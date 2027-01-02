"""Main window.  Three modes arrange the same panels around one document:

photo: preset browser (left), preview (centre), histogram and inspector (right), thumbnails (bottom)
shoot: the batch page instead of the preview
stock: the film's layers in a wide inspector, without the preset browser

Problems are in the status bar and a window of their own.
"""

from __future__ import annotations

import copy
import os
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import batch, log, settings
from ..io.raw import RAW_EXTS
from ..presets import jsonio, sidecar
from ..presets.groups import inherited
from ..presets.issues import Issue
from ..presets.library import Library, PresetEntry, load_file, new_entry
from ..presets.paths import Ident
from ..presets.templates import new_preset
from ..sim import gpu
from . import linux_menu, theme
from .batch_page import BatchPage, confirm, with_progress
from .document import Document
from .export_window import ExportWindow
from .film_pictures import FilmPictures
from .panels.common import scrolled
from .panels.development import DevelopmentPanel
from .panels.input import InputPanel
from .panels.output import PAGE_PAPER, PAGE_SETTINGS, OutputPanel
from .panels.render import RenderPanel
from .panels.stock import StockPanel
from .preferences import PreferencesDialog
from .render_controller import UNREADABLE, RenderController
from .widgets.form import Fold
from .widgets.histogram import Histogram
from .widgets.image_strip import IMAGE_FILTER, ImageStrip
from .widgets.preset_browser import PresetBrowser, ask_id
from .widgets.preview import PreviewPane
from .widgets.start_page import StartPage
from .widgets.validation_panel import ValidationWindow

TAB_INPUT, TAB_STOCK, TAB_DEV, TAB_OUTPUT, TAB_RENDER = range(5)
AUTOSAVE_MS = 800
POSITION_WIDTH = 400  # pixels for folder and file name in the status bar
SAVED_WIDTH = 150  # for the save state: a fixed width, so that nothing beside it moves with every edit
INSPECTOR_WIDTH = {False: 364, True: 560}  # at least; True: with the film's or paper's layers
LAYOUT_VERSION = 3  # of the panels: a saved layout with another number is not used
MODES = {"photo": ("Photo", "Choose a film and adjust the open image"),
         "shoot": ("Shoot", "Give many images a preset and export them"),
         "stock": ("Stock", "Change the film itself, layer by layer")}
HIDDEN = {"photo": (), "shoot": ("presets", "histogram", "inspector", "images"), "stock": ("presets", "histogram")}  # panels a mode starts without
PREVIEW_TIP = "Shows if the preview is up to date. Press Enter or Tab after typing a value"
IMAGE_EXTS = RAW_EXTS | {".tif", ".tiff", ".png", ".jpg", ".jpeg", sidecar.SUFFIX}
EXPORT_FILTERS = {"jpg": "JPEG (*.jpg *.jpeg)", "png": "PNG (*.png)", "tif": "TIFF 16-bit (*.tif *.tiff)"}
KIND_TAB = {"stock": TAB_STOCK, "paper_stock": TAB_OUTPUT, "development": TAB_DEV, "output": TAB_OUTPUT,
            "paper_development": TAB_DEV}


def untitled_session(lib: Library) -> PresetEntry:
    sid = lib.unique_id("untitled-session")
    base = lib.get("session-example")
    if base is not None and base.type == "session":
        data = copy.deepcopy(base.data)
        data.update({"id": sid, "name": "Untitled session", "inherits": None})
        data.setdefault("input", {})["path"] = None
    else:
        data = new_preset("session", sid, "Untitled session")
    e = new_entry(data)
    e.saved_text = jsonio.format_preset(e.data)  # clean until edited
    lib.add(e)
    return e


class Application(QApplication):
    """On a Mac the system tells the program which photos to open, also when it runs already, and one by one."""

    given = Signal(list)

    def __init__(self, argv: list[str]) -> None:
        super().__init__(argv)
        self._files: list[Path] = []
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(200)
        self._soon.timeout.connect(self._give)

    def event(self, ev: QEvent) -> bool:
        if ev.type() != QEvent.Type.FileOpen or not ev.file():
            return super().event(ev)
        self._files.append(Path(ev.file()))
        self._soon.start()
        return True

    def _give(self) -> None:
        if self.activeModalWidget() is not None:  # a question is open: after that
            self._soon.start()
            return
        files, self._files = self._files, []
        self.given.emit(files)


class MainWindow(QMainWindow):
    def __init__(self, library: Library | None = None, session_id: str | None = None):
        super().__init__()
        self.library = library if library is not None else Library()
        if session_id is None or self.library.get(session_id) is None:
            session_id = untitled_session(self.library).id
        self.doc = Document(self.library, session_id)
        self.resize(1500, 950)

        # centre
        self.preview = PreviewPane()
        self.start = StartPage()
        self.start.photo_btn.clicked.connect(self.ask_image)
        self.start.folder_btn.clicked.connect(self.ask_folder)
        self.start.chart_btn.clicked.connect(self._use_chart)
        self._at_start = True  # no photo is open, and the test chart wasn't asked for
        self.centre = QStackedWidget()  # the batch page joins it below
        self.centre.addWidget(self.start)
        self.centre.addWidget(self.preview)
        self.setCentralWidget(self.centre)

        # inspector
        self.inspector = QTabWidget()
        self.input_panel = InputPanel(self.doc)
        self.stock_panel = StockPanel(self.doc)
        self.dev_panel = DevelopmentPanel(self.doc)
        self.output_panel = OutputPanel(self.doc)
        self.render_panel = RenderPanel(self.doc)
        self.panels = [self.input_panel, self.stock_panel, self.dev_panel, self.output_panel, self.render_panel]
        for p, title in zip(self.panels, ("Basic", "Stock", "Development", "Output", "Render"), strict=True):
            self.inspector.addTab(p if p in (self.stock_panel, self.output_panel) else scrolled(p), title)
        self.inspector.currentChanged.connect(self._tab_changed)
        self.output_panel.pages.currentChanged.connect(self._fit_inspector)
        self.inspector.setTabVisible(TAB_STOCK, False)  # the Stock mode shows it
        for p in (self.stock_panel, self.output_panel.paper_panel):
            p.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # the narrow tabs must not get the width of this one
        self.target_row = QWidget()
        row = QHBoxLayout(self.target_row)
        row.addWidget(label := QLabel("Edits go to"))
        self.mode_combo = QComboBox()
        label.setBuddy(self.mode_combo)
        self.mode_combo.setAccessibleName("Edits go to")
        self.mode_combo.addItems(["This image / session", "The preset file"])
        self.mode_combo.setToolTip("Save the changes as a new preset with 'Save as preset'")
        self.mode_combo.currentIndexChanged.connect(lambda i: self.doc.set_edit_mode("override" if i == 0 else "preset"))
        row.addWidget(self.mode_combo, 1)
        inspector = QWidget()
        col = QVBoxLayout(inspector)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(self.inspector)
        col.addWidget(self.target_row)
        self.mode = "photo"
        self._levels = None  # of the picture in the preview, for the histogram
        self._photo_tab = TAB_INPUT  # to come back to
        self._layouts: dict[str, QByteArray] = {}  # of the panels, for the modes seen so far
        self.browser = PresetBrowser(self.doc)
        self.browser.setMinimumWidth(250)
        self.browser.activated.connect(self.use_preset)
        self.browser.edit_requested.connect(self.edit_film)
        self.strip = ImageStrip(lambda pid: sidecar.preset_look(self.library, pid))
        self.strip.open_requested.connect(self._open_from_strip)
        self.strip.batch_requested.connect(self._add_to_batch)
        self.strip.copy_requested.connect(self.copy_settings)
        self.strip.reading.connect(self._show_reading)
        self.histogram = Histogram()
        self.docks: dict[str, QDockWidget] = {}
        for name, title, w in (("presets", "Presets", self.browser), ("histogram", "Histogram", self.histogram),
                               ("inspector", "Adjustments", inspector), ("images", "Images", self.strip)):
            self.docks[name] = d = QDockWidget(title, self)
            d.setObjectName(name)
            d.setWidget(w)
            d.topLevelChanged.connect(lambda _, d=d: QTimer.singleShot(0, d, lambda: theme.tint_buttons(d)))  # Qt sets them again
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self._tab_changed(TAB_INPUT)
        self.reset_layout()
        self.setAcceptDrops(True)
        self.problems = ValidationWindow(self, self.doc.name_of)
        self.validation = self.problems.panel
        self.validation.activated.connect(self.jump_to)

        self.status_label = QLabel()
        self._build_actions()
        self.position_label = QLabel()
        self.strip.moved.connect(self._show_position)
        self.statusBar().addPermanentWidget(self.position_label)
        self.statusBar().addPermanentWidget(self.problems.notice)
        self.export_btn, self.batch_btn = QToolButton(), QToolButton()  # there during exports only
        for b, tip in ((self.export_btn, "Show the export window"), (self.batch_btn, "Show the exports in Shoot")):
            b.setAutoRaise(True)
            b.setToolTip(tip)
            b.hide()
            self.statusBar().addPermanentWidget(b)
        self.preview_label = self.preview.caption.state
        self.preview_label.setToolTip(PREVIEW_TIP)
        btn = QToolButton()
        btn.setDefaultAction(self.act_refresh)
        btn.setAutoRaise(True)
        self.preview.caption.layout().addWidget(btn)

        self.renderer = RenderController(self.doc, self._neighbours, self._start_preset)
        self.renderer.rendered.connect(self._rendered)
        self.strip.moved.connect(self.renderer.read_ahead)
        self.doc.session_switched.connect(self.input_panel.forget_image)
        self.renderer.blocked.connect(self._blocked)
        self.renderer.opening.connect(self._opening)
        self.film_pictures = FilmPictures(self.doc, self.renderer, self.browser.films_in_view)
        self.film_pictures.made.connect(self.browser.set_picture)
        self.browser.looked.connect(self.film_pictures.work)
        self.renderer.state.connect(self.preview.caption.set_state)
        self.renderer.progress.connect(self.preview.caption.set_progress)
        self.act_refresh.triggered.connect(lambda: self.film_pictures.forget(all_photos=True))
        self.act_refresh.triggered.connect(self.renderer.refresh)
        self.renderer.exported.connect(self._exported)
        self.export_window = ExportWindow(self, self.centre)
        self.export_window.cancelled.connect(self.renderer.cancel_export)
        self.export_window.summary.connect(lambda text: self._show_running(self.export_btn, text))
        self.export_btn.clicked.connect(self.export_window.open_beside)
        self.renderer.export_progress.connect(self.export_window.progress)
        self.renderer.picked.connect(self._picked)
        self.pick_buttons = {"neutral": self.input_panel.wb.pick_btn, **self.input_panel.exposure.buttons}
        self.renderer.plain.connect(self.preview.canvas.set_plain)
        self.doc.session_switched.connect(lambda *_: self.preview.canvas.set_plain(None))
        self._picking = ""  # which of them is waiting for a click
        for what, b in self.pick_buttons.items():
            b.toggled.connect(lambda on, what=what: self._pick(what, on))
        self.preview.canvas.picked.connect(lambda x, y: self.renderer.pick(self._picking, x, y))
        self.preview.canvas.pick_ended.connect(lambda: self.pick_buttons[self._picking].setChecked(False))
        self._last_export_dir = ""
        self.batch = BatchPage(self)
        self.batch.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # it has the whole window, and mustn't widen the preview's place
        self.centre.addWidget(self.batch)
        self.batch.summary.connect(lambda text: self._show_running(self.batch_btn, text))
        self.batch_btn.clicked.connect(self.open_batch)
        self._untouched: dict | None = None  # settings an image without a sidecar was opened with

        self.autosave = QTimer(self)  # sidecars save themselves shortly after an edit
        self.autosave.setSingleShot(True)
        self.autosave.setInterval(AUTOSAVE_MS)
        self.autosave.timeout.connect(self.save_sidecar)

        self.doc.changed.connect(self.on_changed)
        self.doc.message.connect(lambda m: self.statusBar().showMessage(m, 10000))
        self.doc.library_changed.connect(self.browser.refresh)
        self.doc.mode_changed.connect(lambda m: self.mode_combo.setCurrentIndex(0 if m == "override" else 1))
        self.on_changed()
        self._restore_layout()
        QTimer.singleShot(0, self, self._new_colours)

    # ------------------------------------------------------------ layout

    def set_mode(self, mode: str) -> None:
        """One of MODES.  Each keeps its own arrangement of the panels; where edits go stays as it is."""
        self.mode_acts[mode].setChecked(True)
        if mode == self.mode:
            return
        self._layouts[self.mode] = self.saveState(LAYOUT_VERSION)
        self.mode = mode
        self.setUpdatesEnabled(False)
        try:
            for d in self.docks.values():  # those of both modes together would widen the window
                d.hide()
            if mode == "shoot":
                self.save_sidecar()  # the list reads the files
                self.batch.refresh()
            else:
                self.inspector.setCurrentIndex(TAB_STOCK if mode == "stock" else self._photo_tab)
                self._fit_inspector()
            self._show_centre()
            if not self.restoreState(self._layouts.get(mode, QByteArray()), LAYOUT_VERSION):
                self.reset_layout()
        finally:
            self.setUpdatesEnabled(True)

    def _show_centre(self) -> None:
        """The chart is rendered behind the start page: then the first photo finds the film ready.  Stock shows it, a film can be made without a photo."""
        at_start = self._at_start and self.mode == "photo"
        self.centre.setCurrentWidget(self.batch if self.mode == "shoot" else self.start if at_start else self.preview)
        self._show_mode_buttons()
        self.histogram.set_levels(None if at_start else self._levels)

    def _use_chart(self) -> None:
        self._at_start = False
        self._show_centre()

    def _show_mode_buttons(self) -> None:
        self.main_export.setVisible(self.mode == "photo")  # the batch page has its own
        self.main_preset.setVisible(self.mode == "stock")
        for a in self.step_acts:
            a.setEnabled(self.mode != "shoot")
        for w in (self.act_export, self.main_export):  # there is no picture to export
            w.setEnabled(self.centre.currentWidget() is self.preview)

    def _tab_changed(self, tab: int) -> None:
        """The film's layers belong to the Stock mode and the other tabs to Photo, whatever asked for them."""
        stock = tab == TAB_STOCK
        if not stock:
            self._photo_tab = tab
        self.inspector.tabBar().setVisible(not stock)
        self.target_row.setVisible(tab in (TAB_STOCK, TAB_DEV, TAB_OUTPUT))  # the other settings always belong to the image
        self.refresh_current_panel()
        mode = "stock" if stock else "photo"
        if mode != self.mode:
            self.set_mode(mode)
        else:
            self._fit_inspector()

    def _fit_inspector(self) -> None:
        tab = self.inspector.currentIndex()
        wide = tab == TAB_STOCK or tab == TAB_OUTPUT and self.output_panel.pages.currentIndex() == PAGE_PAPER
        before, now = self.inspector.minimumWidth(), INSPECTOR_WIDTH[wide]
        self.inspector.setMinimumWidth(now)
        box = self.inspector.parentWidget()
        while box is not None:  # a hidden panel keeps the old width otherwise, and then widens the window
            box.layout().invalidate()
            box.layout().activate()
            box = box.parentWidget()
        if now < before and self.docks:  # Qt widens a panel for its minimum, but doesn't make it narrow again
            self.resizeDocks([self.docks["inspector"]], [now], Qt.Orientation.Horizontal)

    def reset_layout(self) -> None:
        """The mode's own arrangement of the panels."""
        areas = {"presets": Qt.DockWidgetArea.LeftDockWidgetArea, "histogram": Qt.DockWidgetArea.RightDockWidgetArea,
                 "inspector": Qt.DockWidgetArea.RightDockWidgetArea,
                 "images": Qt.DockWidgetArea.BottomDockWidgetArea}
        for name, d in self.docks.items():
            d.setFloating(False)
            self.addDockWidget(areas[name], d)
            d.setVisible(name not in HIDDEN[self.mode])
        self.splitDockWidget(self.docks["histogram"], self.docks["inspector"], Qt.Orientation.Vertical)  # above it, also if they were moved
        self.resizeDocks([self.docks["histogram"], self.docks["inspector"]], [120, 640], Qt.Orientation.Vertical)
        self.resizeDocks([self.docks["images"]], [160], Qt.Orientation.Vertical)
        self.resizeDocks([self.docks["presets"], self.docks["inspector"]], [320, self.inspector.minimumWidth()], Qt.Orientation.Horizontal)

    def _restore_layout(self) -> None:
        def unpack(s) -> QByteArray:
            return QByteArray.fromBase64(str(s).encode())

        saved = settings.window()
        self.browser.pictures_btn.setChecked(saved.get("previews") is not False)
        if isinstance(saved.get("closed_groups"), list):
            self.browser.closed = {g for g in saved["closed_groups"] if isinstance(g, str)}
            self.browser.refresh()
        for f in self.input_panel.folds:
            f.set_open(f.title in str(saved.get("folds")))  # a list, unless someone changed the file
        if saved.get("geometry"):
            self.restoreGeometry(unpack(saved["geometry"]))
        states = saved.get("state")
        if isinstance(states, dict):  # one text for all before there were modes
            self._layouts = {m: unpack(s) for m, s in states.items()}
        if "photo" in self._layouts:
            self.restoreState(self._layouts["photo"], LAYOUT_VERSION)

    def _save_layout(self) -> None:
        self._layouts[self.mode] = self.saveState(LAYOUT_VERSION)
        try:
            settings.save_window({"geometry": self.saveGeometry().toBase64().toStdString(),
                                  "state": {m: s.toBase64().toStdString() for m, s in self._layouts.items()},
                                  "previews": self.browser.pictures_btn.isChecked(),
                                  "closed_groups": sorted(self.browser.closed),
                                  "folds": [f.title for f in self.input_panel.folds if f.head.isChecked()]})
        except (OSError, ValueError):
            pass  # not worth a message while closing

    # ------------------------------------------------------------ actions

    def _build_actions(self) -> None:
        m = self.menuBar()
        f = m.addMenu("&File")
        opens = [f.addAction("Open image…", self.ask_image, QKeySequence("Ctrl+O")),
                 f.addAction("Open folder…", self.ask_folder, QKeySequence("Ctrl+Shift+O"))]
        self.step_acts = []
        for text, step, key in (("Next image", 1, "Space"), ("Previous image", -1, "Shift+Space")):
            act = f.addAction(text, lambda step=step: self.step_image(step), QKeySequence(key))
            act.setAutoRepeat(False)  # every image opened gets a sidecar: holding the key mustn't run through the folder
            self.step_acts.append(act)
        self.act_close_image = f.addAction("Close image", self.close_image)
        self.act_close_image.setToolTip("Close the image and edit its session preset")
        f.addSeparator()
        self.act_new = f.addAction("New session preset", self.new_session)
        self.act_open = f.addAction("Open session preset", self.open_session)
        self.act_export = f.addAction("Export", self.export_image, QKeySequence("Ctrl+E"))
        self.act_export.setToolTip("Render with the current settings and save, the size is set on the Render tab")
        self.render_panel.export_btn.setDefaultAction(self.act_export)
        f.addAction("Shoot", self.open_batch, QKeySequence("Ctrl+B"))
        f.addSeparator()
        self.act_save = f.addAction("Save", self.save, QKeySequence.StandardKey.Save)
        ses = f.addAction("Save as session preset", self.save_session_as, QKeySequence("Ctrl+Shift+S"))
        ses.setToolTip("Make a session preset from everything set for this image, to use on other images")
        f.addSeparator()
        f.addAction("Quit", self.close, QKeySequence.StandardKey.Quit)
        e = m.addMenu("&Edit")
        self.act_undo = self.doc.undo_stack.createUndoAction(self, "Undo")
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_redo = self.doc.undo_stack.createRedoAction(self, "Redo")
        self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)
        e.addAction(self.act_undo)
        e.addAction(self.act_redo)
        e.addSeparator()
        self.act_preferences = e.addAction("Preferences…", self.open_preferences, QKeySequence("Ctrl+,"))
        self.act_preferences.setMenuRole(QAction.MenuRole.PreferencesRole)
        v = m.addMenu("&View")
        group = QActionGroup(self)  # one at a time
        self.mode_acts: dict[str, QAction] = {}
        for mode, (text, tip) in MODES.items():
            act = self.mode_acts[mode] = group.addAction(text)
            act.setCheckable(True)
            act.setToolTip(tip)
            act.triggered.connect(lambda _=False, mode=mode: self.set_mode(mode))
            v.addAction(act)
        self.mode_acts[self.mode].setChecked(True)
        v.addSeparator()
        self.act_refresh = v.addAction("Refresh preview")
        self.act_refresh.setShortcut(QKeySequence("F5"))
        v.addSeparator()
        pv = self.preview
        for text, btn, key in (("Fit to window", pv.fit_btn, "Ctrl+0"), ("Preview @ 100%", pv.full_btn, "Ctrl+1"),
                               ("Preview @ 200%", pv.double_btn, "Ctrl+2"), ("Before/after", pv.split_btn, "F6"), ("Show Clipping Pixels", pv.clip_btn, "F7")):
            act = v.addAction(text, btn.click, QKeySequence(key))
            if btn.isCheckable():
                act.setCheckable(True)
                btn.toggled.connect(act.setChecked)
            btn.setToolTip(f"{btn.toolTip()}\nShortcut: {key}")
        v.addSeparator()
        for d in self.docks.values():
            v.addAction(d.toggleViewAction())
        v.addAction("Problems", self.problems.open)
        v.addAction("Reset layout", self.reset_layout)
        v.addSeparator()
        themes = v.addMenu("Theme")
        self.theme_acts = QActionGroup(self)  # one at a time
        for name, text in theme.LABELS.items():
            act = self.theme_acts.addAction(text)
            act.setCheckable(True)
            act.setData(name)
            act.setChecked(name == settings.theme())
            act.triggered.connect(lambda _=False, name=name: self.set_theme(name))
            themes.addAction(act)
        self.act_refresh.setToolTip("Render the preview again, reading the image from disk (F5)")
        p = m.addMenu("&Presets")
        p.addAction("Find preset", self.find_preset, QKeySequence.StandardKey.Find)
        p.addAction("New preset", self.browser.new)
        p.addAction("Import preset…", self.browser.import_)
        p.addSeparator()
        sov = p.addAction("Save as preset", self.save_overrides_as_preset)
        p.addAction("Reload presets from disk", self.reload_presets)
        p.addAction("Open my presets folder", self.open_user_presets)
        h = m.addMenu("&Help")
        h.addAction("Open log folder", self.open_log_folder)
        if sys.platform == "linux":
            h.addAction("Add to the menu of programs", self.add_to_menu)
        h.addAction("About filmsim", self.about).setMenuRole(QAction.MenuRole.AboutRole)

        self._build_header([*opens, self.act_open], [self.act_save, ses, sov])

    def _build_header(self, opens: list[QAction], saves: list[QAction]) -> None:
        def button(text: str, menu: list[QAction] | None = None) -> QToolButton:
            b = QToolButton()
            b.setText(text)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            if menu is not None:
                b.setMenu(QMenu(b))
                b.menu().addActions(menu)
                b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            return b

        def side(*widgets: QWidget) -> QWidget:
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            for w in widgets:
                row.addWidget(w)
            return box

        open_btn, save_btn = button("Open", opens), button("Save", saves)
        undo, redo = button(""), button("")
        for b, act in ((undo, self.act_undo), (redo, self.act_redo)):
            b.setDefaultAction(act)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            b.setAutoRaise(True)
            act.setIconVisibleInMenu(False)
        modes = []
        for act in self.mode_acts.values():
            modes.append(b := button(""))
            b.setDefaultAction(act)
            b.setObjectName("mode")
            act.setIconVisibleInMenu(False)
        self.main_export, self.main_preset = button("Export"), button("Save as preset")
        self.main_export.clicked.connect(self.act_export.trigger)
        self.main_export.setToolTip(f"{self.act_export.toolTip()}\nShortcut: {self.act_export.shortcut().toString(QKeySequence.SequenceFormat.NativeText)}")
        self.main_preset.clicked.connect(self.save_overrides_as_preset)
        self.main_preset.setToolTip("Save what was changed in the film, development and output as new presets")
        for b in (self.main_export, self.main_preset):
            b.setObjectName("main")
        self.status_label.setFixedWidth(SAVED_WIDTH)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._icons = {open_btn: "open", self.act_undo: "undo", self.act_redo: "redo", self.main_export: "export", self.main_preset: "stock",
                       **{act: mode for mode, act in self.mode_acts.items()}}

        header = QWidget()
        row = QHBoxLayout(header)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(side(open_btn, undo, redo), 1, Qt.AlignmentFlag.AlignLeft)
        row.addWidget(side(*modes))
        row.addWidget(side(self.status_label, save_btn, self.main_export, self.main_preset), 1, Qt.AlignmentFlag.AlignRight)
        tb = QToolBar("Main")
        tb.setObjectName("main-toolbar")
        tb.setMovable(False)
        tb.toggleViewAction().setEnabled(False)  # without it there is no way to another mode but the menu
        tb.addWidget(header)
        self.addToolBar(tb)
        self._show_mode_buttons()

    def set_theme(self, name: str) -> None:
        theme.apply(name)
        try:
            settings.save_theme(name)
        except (OSError, ValueError) as e:
            self.statusBar().showMessage(f"Could not save the theme: {e}", 10000)

    def changeEvent(self, ev) -> None:  # noqa: N802
        super().changeEvent(ev)
        if ev.type() == QEvent.Type.PaletteChange and hasattr(self, "renderer"):  # not while the window is being made
            QTimer.singleShot(0, self, self._new_colours)
        elif ev.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and self.preview.canvas.message.startswith(UNREADABLE):
            self.renderer.schedule()  # the file may be back

    def _new_colours(self) -> None:
        for w, name in self._icons.items():
            w.setIcon(theme.icon(name, QPalette.ColorRole.Window if w in (self.main_export, self.main_preset) else QPalette.ColorRole.ButtonText))
        self.problems.set_issues(self.doc.sres.issues)
        self.strip.restyle()
        for d in self.docks.values():
            theme.tint_buttons(d)

    def open_preferences(self) -> None:
        dlg = PreferencesDialog(self)
        done = dlg.exec()
        if done and dlg.export_changed:
            self._last_export_dir = ""
            self.batch.use_export_defaults(dlg.before[1])
            size = self.render_panel.export_size
            if size.currentData() == dlg.before[1].size:
                size.setCurrentIndex(size.findData(settings.export().size))
            self.render_panel.refresh()
        if done and dlg.performance_changed:
            self.renderer.schedule()  # the picture stays the same, but a slow render may now be a quick one
        dlg.deleteLater()

    # ------------------------------------------------------------ refresh

    def refresh_current_panel(self) -> None:
        self.panels[self.inspector.currentIndex()].refresh()

    def on_changed(self) -> None:
        self.renderer.schedule()  # first: a fault in a panel must not leave an old preview
        self.refresh_current_panel()
        self.problems.set_issues(self.doc.sres.issues)
        self.browser.refresh_if_changed()
        self._show_saved_state()
        e = self.doc.session_entry
        self.act_close_image.setEnabled(e.image is not None)
        if e.image is not None and e.dirty:
            self.autosave.start()

    def _show_saved_state(self) -> None:
        e = self.doc.session_entry
        dirty = self.doc.dirty_entries()
        names = ", ".join(x.path.name if x.image is not None and x.path is not None else x.name for x in dirty)
        title = e.image.name if e.image is not None else self.doc.session_id
        self.setWindowTitle(f"filmsim — {title}{' *' if dirty else ''}")
        text = f"Unsaved: {names}" if dirty else "All saved"
        self.status_label.setText(self.status_label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, SAVED_WIDTH))
        self.status_label.setToolTip(text)

    # ------------------------------------------------------------ images and their sidecars

    def ask_image(self) -> None:
        fn, _ = QFileDialog.getOpenFileName(self, "Open image", settings.last_folder(), IMAGE_FILTER)
        if fn:
            self.open_image(fn)

    def ask_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Open folder", settings.last_folder())
        if d:
            self.open_folder(d)

    def open_folder(self, folder: str | Path) -> bool:
        """Show a folder's RAW files.  None is opened: that would give it a sidecar, which a batch then leaves alone."""
        try:
            images = batch.find_images([folder])
        except OSError as ex:
            self.statusBar().showMessage(f"Could not read {folder}: {ex}", 10000)
            return False
        if not images:
            self.statusBar().showMessage(f"No RAW files in {folder}", 10000)
            return False
        settings.remember_folder(images[0].parent)
        self._show_strip(images)
        return True

    def open_paths(self, paths: list[Path]) -> bool:
        """What was dropped on the window: a folder, an image or several."""
        if len(paths) == 1 and paths[0].is_dir():
            return self.open_folder(paths[0])
        images = batch.find_images([p for p in paths if p.is_dir() or p.suffix.lower() in IMAGE_EXTS])
        if not images:
            self.statusBar().showMessage("No images in what was dropped", 10000)
            return False
        if len(images) > 1:
            self._show_strip(images)
        return self.open_image(str(images[0]))

    def _show_picture(self) -> None:
        """Shoot has none."""
        if self.mode == "shoot":
            self.set_mode("photo")

    def _show_strip(self, images: list[Path]) -> None:
        self._show_picture()
        self.docks["images"].show()
        cur = self.doc.session_entry.image
        self.strip.set_images(images, cur)
        self.start.set_folder_open(bool(images))

    def _show_position(self) -> None:
        name, place = self.strip.position()
        lab = self.position_label
        short = lab.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, POSITION_WIDTH)  # a long name must not widen the window
        lab.setText(f"{short} {place}".strip())
        lab.setToolTip(str(self.strip.current or ""))

    def _show_reading(self, text: str) -> None:
        d = self.docks["images"]
        d.setWindowTitle(f"Images    {text}".rstrip())
        d.toggleViewAction().setText("Images")  # Qt gives the menu the title

    def _open_from_strip(self, image: Path) -> None:
        if not self.open_image(str(image)):
            self.strip.show_current(self.doc.session_entry.image)

    def _finish_typing(self) -> None:
        """A shortcut leaves the focus where it is: what was typed there belongs to the image that is still open."""
        w = self.focusWidget()
        if isinstance(w, QAbstractSpinBox):
            w.interpretText()
        elif isinstance(w, QLineEdit) and w is not self.browser.search:
            w.clearFocus()

    def step_image(self, step: int) -> None:
        image = self.strip.neighbour(step)
        if image is not None:
            self._open_from_strip(image)

    def _neighbours(self) -> list[Path]:
        """The next and the previous image in the strip."""
        found = (self.strip.neighbour(step) for step in (1, -1))
        return list(dict.fromkeys(p for p in found if p is not None))  # with none open, both are the first one

    def _add_to_batch(self, images: list[Path]) -> None:
        self.open_batch()
        self.batch.add(images)

    def dragEnterEvent(self, ev) -> None:  # noqa: N802
        if any(u.isLocalFile() for u in ev.mimeData().urls()):
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:  # noqa: N802
        ev.acceptProposedAction()
        self.take([Path(u.toLocalFile()) for u in ev.mimeData().urls() if u.isLocalFile()])

    def take(self, paths: list[Path]) -> None:
        """Photos or folders that were dropped on the window, or on the program's icon on a Mac."""
        self.batch.add(paths) if self.mode == "shoot" else self.open_paths(paths)

    def open_image(self, fn: str) -> bool:
        """Open an image with the edits in its sidecar, or start one from the current session preset."""
        ok = self._open_image(fn)
        if ok:
            self._show_picture()
        return ok

    def _open_image(self, fn: str) -> bool:
        self._finish_typing()
        image = Path(os.path.abspath(fn))
        if sidecar.is_sidecar(image):
            image = sidecar.image_of(image)
        cur = self.doc.session_entry
        if not image.is_file():
            QMessageBox.warning(self, "Open image", f"File not found: {image}")
            return False
        if cur.image is not None and cur.image.exists() and os.path.samefile(cur.image, image):
            return True
        if not self._leave_image():
            return False
        path = sidecar.sidecar_path(image)
        pending = cur.image is None and cur.dirty  # edits made without an image
        moved = False
        if path.exists():
            new = load_file(path)
            if new.type is None:  # never overwrite edits we can't read
                QMessageBox.warning(self, "Open image", f"Cannot read the edits in {path}:\n"
                                    + "\n".join(i.message for i in new.load_issues)
                                    + "\n\nThe image was not opened; fix, move or delete that file first")
                return False
            if new.inherits or not new.data.get("presets"):  # hand-written: make it complete
                new.data = sidecar.freeze(new.data, self.library)
        else:
            moved = pending
            data = sidecar.blank(image, self._start_preset())
            if moved:
                data = sidecar.bind({**copy.deepcopy(cur.data), "name": image.name, "notes": ""}, image)
            if moved:  # the edits are already in, so this isn't a preset's look
                data = sidecar.freeze(data, self.library)
                sidecar.use_file_lens(data, image)
            else:
                data = sidecar.from_preset(data, self.library, image)
            new = sidecar.new_sidecar(image, data)
        sidecar.add_unique(self.library, new)
        self._switch_session(new.id)
        self._untouched = None if moved or path.exists() else copy.deepcopy(new.data)
        self.save_sidecar()  # even if never edited: later preset changes must not reach this image
        self.strip.show_current(image)
        settings.remember_folder(image.parent)
        if moved:  # the edits made before opening belong to the image now
            if cur.saved_text is not None:
                cur.data = jsonio.loads(cur.saved_text)
            self.doc.notify()
        elif pending:  # never a question: nothing is lost
            self.statusBar().showMessage(f"Loaded {path.name}, your unsaved edits are still in session {cur.id!r}", 8000)
        return True

    def copy_settings(self, images: list[Path]) -> None:
        """Give ``images`` the open image's film, development, output and render settings."""
        self._finish_typing()
        e = self.doc.session_entry
        images = [p for p in images if e.image is None or not batch.same_file(p, e.image)]
        if e.image is None or not images:
            return
        if self.doc.sres.resolved is None:
            self.statusBar().showMessage("The settings have errors, nothing was copied", 10000)
            return
        if not self.save_sidecar():
            return  # it says why
        found = batch.sort_by_state(self.library, images)
        changed = [sidecar.UNOPENED, sidecar.OPENED, sidecar.ADJUSTED]
        if any(found[k] for k in changed) and not confirm(self, "Copy settings", f"get the film, development and output of {e.image.name}", found, changed):
            return
        rep = with_progress(self, "Copying settings", images, lambda *how: batch.copy_settings(self.library, self.doc.session_entry.data, images, *how))
        self.strip.refresh_marks()
        self.batch.refresh()
        self.statusBar().showMessage(f"Settings of {e.image.name} copied: {rep.summary()}", 10000)
        if failed := rep.of(batch.FAILED):
            QMessageBox.warning(self, "Copy settings", "\n".join(f"{i.image.name}: {i.message}" for i in failed[:10]))

    def _start_preset(self) -> str:
        """Session preset for an image without a sidecar: the one in use."""
        cur = self.doc.session_entry
        pid = cur.data.get("based_on") if cur.image is not None else cur.id if cur.path is not None else None
        if pid is not None and self.library.get(pid) is not None:
            return pid
        if self.library.get(sidecar.DEFAULT_SESSION) is not None:
            return sidecar.DEFAULT_SESSION
        return untitled_session(self.library).id

    def close_image(self) -> None:
        if self.doc.session_entry.image is None or not self._leave_image():
            return
        parent = self.library.get(self.doc.session_entry.data.get("based_on") or "")
        if parent is None or parent.builtin:
            parent = untitled_session(self.library)
        self._switch_session(parent.id)

    def save_sidecar(self) -> bool:
        """Write the open image's sidecar if it changed.  True if nothing is left to save."""
        self.autosave.stop()
        e = self.library.get(self.doc.session_id)
        if e is None or e.image is None or not e.dirty:
            return True
        ok = self._write_sidecar(e)
        self._show_saved_state()
        return ok

    def _write_sidecar(self, e: PresetEntry) -> bool:
        try:  # errors in the settings don't matter here: the file must hold what is on screen
            self.library.save(e)
        except (OSError, ValueError) as ex:
            self.statusBar().showMessage(f"Could not save {e.path}: {ex}", 10000)
            return False
        self.strip.refresh_mark(e.image)
        return True

    def _leave_image(self) -> bool:
        if self.save_sidecar() or self.doc.session_entry.data == self._untouched:
            return True  # nothing is lost with an unedited image in a read-only folder
        r = QMessageBox.question(self, "Edits not saved", f"{self.doc.session_entry.path} could not be written, leave the image and lose its latest edits?")
        return r == QMessageBox.StandardButton.Yes

    def _switch_session(self, session_id: str) -> None:
        """Show another session.  A sidecar leaves the library with its image; call _leave_image first."""
        old = self.doc.session_entry
        self.autosave.stop()
        self.doc.set_session(session_id)
        if old.image != self.doc.session_entry.image:
            self.preview.canvas.set_zoom(None)
        if old.image is not None and old.id != session_id:
            self.library.remove(old.id)
        self.doc.library_changed.emit()
        if self.doc.session_entry.image is None:
            self.strip.show_current(None)

    # ------------------------------------------------------------ export

    def _default_export_path(self) -> str:
        s = self.doc.sres.session.data
        src = (s.get("input") or {}).get("path")
        x = settings.export()
        chosen = self._last_export_dir or (x.folder if Path(x.folder).is_dir() and x.folder else "")
        if src:
            p = Path(src)
            if not p.is_absolute() and self.doc.session_entry.path is not None:
                p = self.doc.session_entry.path.parent / p
            out = Path(chosen or p.parent) / f"{p.stem}.{x.format}"
            return str(out.with_stem(f"{p.stem}_2") if batch.same_file(out, p) else out)  # a JPEG or TIFF was opened
        return str(Path(chosen or Path.home()) / f"test-chart.{x.format}")

    def export_image(self, path: str | None = None) -> None:
        """Ask for a file, then render in the background and save it.  Meanwhile other images can be edited and exported."""
        if path is None:
            path, flt = QFileDialog.getSaveFileName(
                self, "Export", self._default_export_path(),
                ";;".join(EXPORT_FILTERS.values()), EXPORT_FILTERS[settings.export().format])
            if not path:
                return
            if Path(path).suffix.lower() not in batch.EXPORT_FORMATS:
                path += "." + next((ext for ext, f in EXPORT_FILTERS.items() if f == flt), settings.export().format)
                if Path(path).exists() and QMessageBox.question(self, "Export", f"{Path(path).name} already exists, replace it?") != QMessageBox.StandardButton.Yes:
                    return  # the file dialog asked about another name
        image = self.doc.session_entry.image
        if image is not None and batch.same_file(Path(path), image):
            QMessageBox.warning(self, "Export", "The export would replace the image itself, choose another name")
            return
        size = self.render_panel.export_size.currentData()
        err = self.renderer.export(path, size)
        if err:
            QMessageBox.warning(self, "Export", err)
            return
        self._last_export_dir = str(Path(path).parent)
        grain = self.render_panel.export_grain()
        slow = ", Monte Carlo grain takes " + ("a few minutes" if gpu.available() else "hours without the GPU (see Preferences)") if grain == "monte_carlo" else ""
        self.export_window.add(f"Rendering {Path(path).name} at {size}x{slow}")
        self.statusBar().showMessage(f"Exporting {Path(path).name}…", 8000)

    def open_batch(self) -> None:
        self.set_mode("shoot")

    def _show_running(self, btn: QToolButton, text: str) -> None:
        btn.setText(text)
        btn.setVisible(bool(text))

    def _exported(self, path: str, msg: str) -> None:
        self.export_window.finish("" if path or msg.endswith("cancelled.") else msg)
        self.statusBar().showMessage(msg, 8000)

    def _may_close(self) -> bool:
        """Ask before the application closes during an export."""
        if not self.renderer.exports:
            return True
        r = QMessageBox.question(self, "Export", "An export is still running, stop exporting and close now?")
        return r == QMessageBox.StandardButton.Yes

    def _rendered(self, out, msg: str) -> None:
        if out is None:
            if msg.startswith(UNREADABLE):  # the last picture, if any, would pass for it
                self.preview.clear(f"{msg}\n\nRefresh the preview to try again")
                self._levels = None
                self.histogram.set_levels(None)
            else:
                self.preview.canvas.set_message(msg)
            return
        self.preview.set_result(out)
        if self.preview.canvas.picking:  # a setting was changed while a picker waits
            self._ask_plain()
        self._levels = out.levels
        if self.centre.currentWidget() is not self.start:
            self.histogram.set_levels(out.levels)
        self.preview_label.setToolTip(f"{msg}\n{PREVIEW_TIP}")
        img = self.renderer.current_image()
        self.stock_panel.set_image_hw(img.full_hw if img is not None else None)
        self.input_panel.wb.set_filter(img)
        self.input_panel.lens.set_file_lens(*((img.focal_length_mm, img.lens_name, img.lens_profile, img.full_hw, img.sensor_width_mm) if img is not None else (None, "")))

    def _pick(self, what: str, on: bool) -> None:
        if on:
            before, self._picking = self._picking, what
            if before and before != what:
                self.pick_buttons[before].setChecked(False)
            self.preview.canvas.set_picking(True)
            self._ask_plain()
        elif what == self._picking:
            self.preview.canvas.set_picking(False)

    def _ask_plain(self) -> None:
        """The picture to click in.  The white balance picker's has no white balance changes."""
        self.renderer.ask_plain(with_wb=self._picking != "neutral")

    def _picked(self, what: str, result, msg: str) -> None:
        if result is not None and what == "neutral":
            self.input_panel.wb.set_picked(result)
        elif result is not None:
            msg = self.input_panel.exposure.set_picked(what, result)
        if msg:
            self.statusBar().showMessage(msg, 10000)

    def _opening(self, name: str) -> None:
        """Nothing of the last image stays on screen under the new one's name."""
        self.preview.clear(f"Opening {name}" if name else "Preparing the test chart")
        self._levels = None
        self._at_start = not name
        self._show_centre()
        self.preview_label.setToolTip(PREVIEW_TIP)
        self.film_pictures.forget()
        self.browser.set_photo(bool(name))

    def _blocked(self, msg: str) -> None:
        self.preview.canvas.set_message(msg)

    # ------------------------------------------------------------ presets / sessions

    def use_preset(self, type_name: str, preset_id: str) -> None:
        """Use a preset from the list.  The inspector stays on its tab."""
        if type_name == "session" and self.doc.session_entry.image is not None:
            self.doc.apply_session(preset_id)
            return
        if type_name == "session":
            if preset_id == self.doc.session_id:
                if self.doc.session_entry.dirty and self._confirm_reset():
                    self.doc.revert_preset(preset_id)
                return
            if self.doc.session_entry.dirty and not self._confirm_discard():
                return
            self.doc.set_session(preset_id)
            return
        if type_name == "paper":
            self._use_paper(preset_id)
            return
        path = {"stock": ("film", "stock"), "development": ("film", "development"), "output": ("output",)}[type_name]
        self.doc.use_preset(path, preset_id)

    def edit_film(self, preset_id: str) -> None:
        if preset_id not in self.browser.in_use():  # using it again would reset it
            self.use_preset("stock", preset_id)
        self.set_mode("stock")

    def _use_paper(self, preset_id: str) -> None:
        """A paper belongs to a print, never to the camera."""
        t = self.doc.target("output")
        if t is None or t.get(("mode",)) != "print":
            self.start_print(preset_id)
        elif t.get(("print", "paper_stock")) != preset_id:
            t.set(("print", "paper_stock"), preset_id, text=f"Print on {self.doc.name_of(preset_id)}", merge=False)
        else:
            self.doc.renew_copy("paper_stock", preset_id)

    def start_print(self, paper: str) -> None:
        """Change the output from a scan to a print on ``paper``.  One undo step."""
        prints = {e.data["print"].get("paper_stock"): e.id for e in self.library.by_type("output")
                  if e.builtin and e.data.get("mode") == "print" and isinstance(e.data.get("print"), dict)}
        output = prints.get(paper)
        if output is None:  # a paper without an output preset of its own
            output = "print-bw-multigrade" if str(inherited(self.library, paper, "process_type")).startswith("bw") else "print-ra4-neutral"
        self.doc.undo_stack.beginMacro(f"Print on {self.doc.name_of(paper)}")
        try:
            self.doc.use_preset(("output",), output)
            t = self.doc.target("output")
            if t is not None and t.get(("print", "paper_stock")) != paper:
                t.set(("print", "paper_stock"), paper, text=f"Print on {self.doc.name_of(paper)}", merge=False)
        finally:
            self.doc.undo_stack.endMacro()
        self.doc.message.emit(f"The output is now a print ({self.doc.name_of(output)}), can be undone")

    def show_paper_stock(self) -> None:
        """The paper's layers, on the Output tab.  Only a print has them."""
        self.inspector.setCurrentIndex(TAB_OUTPUT)
        if self.output_panel.pages.isTabVisible(PAGE_PAPER):
            self.output_panel.pages.setCurrentIndex(PAGE_PAPER)

    def find_preset(self) -> None:
        self._show_picture()
        self.docks["presets"].show()
        self.browser.search.setFocus()
        self.browser.search.selectAll()

    def _confirm_discard(self) -> bool:
        r = QMessageBox.question(self, "Unsaved session", "The current session has unsaved changes, switch anyway?")
        return r == QMessageBox.StandardButton.Yes

    def _confirm_reset(self) -> bool:
        r = QMessageBox.question(self, "Reset session", "Reset the session to its last saved state, including the image and presets? Can be undone")
        return r == QMessageBox.StandardButton.Yes

    def new_session(self) -> None:
        if self._leave_image():
            self._switch_session(untitled_session(self.library).id)

    def open_session(self) -> None:
        fn, _ = QFileDialog.getOpenFileName(self, "Open session", "", "Session (*.json *.jsonc)")
        if not fn:
            return
        e = load_file(Path(fn))
        if e.type != "session":
            QMessageBox.warning(self, "Open session", "Not a session preset")
            return
        existing = self.library.get(e.id)
        if existing is None or existing.path is None or existing.path.resolve() != Path(fn).resolve():
            if existing is not None:
                QMessageBox.warning(self, "Open session", f"A preset with id {e.id!r} is already loaded")
                return
            self.library.add(e)
            self.doc.library_changed.emit()
        if self._leave_image():
            self._switch_session(e.id)

    def open_user_presets(self) -> None:
        root = self.library.user_root
        if root is not None:
            root.path.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(root.path)))

    def add_to_menu(self) -> None:
        try:
            file = linux_menu.add()
        except OSError as ex:
            self.statusBar().showMessage(f"Could not add filmsim to the menu of programs: {ex}", 10000)
        else:
            self.statusBar().showMessage(f"filmsim is in the menu of programs now. To remove it, delete {file}", 20000)

    def open_log_folder(self) -> None:
        folder = log.log_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def about(self) -> None:
        QMessageBox.about(self, "About filmsim", f"filmsim {log.version()}\n\nFilm emulsion simulator for camera RAW files. MIT licence.")

    def reload_presets(self) -> None:
        self.save_sidecar()
        if self.doc.dirty_entries():
            QMessageBox.warning(self, "Reload", "Save or undo your changes first")
            return
        sid = self.doc.session_id
        keep = self.library.get(sid)
        self.library.reload()
        if self.library.get(sid) is None and keep is not None:
            self.library.add(keep)
        self.doc.undo_stack.clear()
        self.doc.library_changed.emit()
        self.doc.notify()

    # ------------------------------------------------------------ saving

    def entry_errors(self, e: PresetEntry) -> list[Issue]:
        return [i for i in self.library.resolve(e.id).issues if i.is_error]

    def save(self) -> bool:
        dirty = self.doc.dirty_entries()
        # presets first, then the session (it may be retargeted to new ids)
        dirty.sort(key=lambda e: e.type == "session")
        for e in dirty:
            if not self._save_entry(e):
                return False
        self.on_changed()
        self.statusBar().showMessage("Saved.", 3000)
        return True

    def _write_new(self, new: PresetEntry) -> bool:
        """Write a new preset into the user's own preset folder."""
        try:
            self.library.save(new, self.library.path_for(new))
        except OSError as ex:
            QMessageBox.critical(self, "Save", str(ex))
            return False
        new.root = self.library.user_root
        return True

    def _save_entry(self, e: PresetEntry) -> bool:
        if e.image is not None:
            return self._write_sidecar(e)
        errs = self.entry_errors(e)
        if errs:
            QMessageBox.warning(self, "Cannot save", f"{e.id!r} has {len(errs)} error(s); fix them first\n\n"
                                + "\n".join(i.format() for i in errs[:8]))
            self.jump_to(self._issue_for_entry(e, errs[0]))
            return False
        if e.builtin:
            pid = ask_id(self, f"Save built-in {e.name} as", self.library.unique_id(f"{e.id}-edit"), self.library)
            if not pid:
                return False
            data = copy.deepcopy(e.data)
            data["id"] = pid
            new = new_entry(data)
            if not self._write_new(new):
                return False
            if e.saved_text is not None:
                e.data = jsonio.loads(e.saved_text)  # the built-in stays as shipped
            self.library.add(new)
            if new.type == "session":
                self.doc.set_session(new.id)
            else:
                self.browser._retarget_session(e.id, new.id)
            self.doc.library_changed.emit()
            return True
        try:
            self.library.save(e)
        except OSError as ex:
            QMessageBox.critical(self, "Save", str(ex))
            return False
        return True

    def _issue_for_entry(self, e: PresetEntry, issue: Issue) -> Issue:
        if e.type == "session":
            issue.target = "session"
        elif issue.target is None:
            for kind, res in self.doc.sres.parts.items():
                if res is not None and res.id == e.id:
                    issue.target = kind
                    break
        return issue

    def save_session_as(self) -> None:
        e = self.doc.session_entry
        own = e.image is None and e.id != "untitled-session"
        pid = ask_id(self, "Save as session preset", self.library.unique_id(e.id if own else "my-session"), self.library)
        if not pid:
            return
        if e.image is not None:
            data = sidecar.as_preset(e.data, pid, self.doc.own_copies())
        else:
            data = copy.deepcopy(e.data)
            data["id"] = pid
        new = new_entry(data)
        if [i for i in self.library.resolve(e.id).issues if i.is_error]:
            QMessageBox.warning(self, "Save session", "Fix the session's errors first")
            return
        if not self._write_new(new):
            return
        self.library.add(new)
        self.doc.library_changed.emit()
        if e.image is None:
            self.doc.set_session(pid)
        else:
            self.statusBar().showMessage(f"Saved session preset {pid}. {e.image.name} keeps its own edits", 8000)

    def save_overrides_as_preset(self) -> None:
        types = {"paper_stock": "stock", "paper_development": "development", "stock": "stock", "development": "development", "output": "output"}  # the output last, it names the paper
        if not any(self.doc.effective_overrides(k) for k in types) and not self.doc.own_copies():
            QMessageBox.information(self, "Save as preset", "Nothing was changed in the film, development, output or paper")
            return
        for kind in types:
            res, ov, own = self.doc.sres.parts.get(kind), self.doc.effective_overrides(kind), kind in self.doc.own_copies()
            if res is None or not (ov or own):
                continue
            parent = res.id
            pid = ask_id(self, f"Save this {kind.replace('_', ' ')} (from {self.doc.name_of(parent)}) as a new preset", self.library.unique_id(f"{parent}-custom"), self.library)
            if not pid:
                continue
            data = {"schema_version": 1, "type": types[kind], "id": pid, "name": pid, "notes": "",
                    "inherits": parent, **copy.deepcopy(ov)}
            if own:  # the session's copy differs from the parent: save it whole
                data = {**sidecar.snapshot(self.library.view([new_entry(copy.deepcopy(res.data))]), res.id),
                        "id": pid, "name": pid, "notes": ""}
            new = new_entry(data)
            self.library.add(new)
            errs = self.entry_errors(new)
            if errs:
                self.library.remove(pid)
                QMessageBox.warning(self, "Save as preset", "The changes have errors:\n" + "\n".join(i.format() for i in errs[:8]))
                continue
            if not self._write_new(new):
                self.library.remove(pid)
                continue
            path = {"stock": ("film", "stock"), "development": ("film", "development"), "output": ("output",)}.get(kind, ("overrides", "output", "print", kind))

            def fn(d, path=path, pid=pid, kind=kind):
                from ..presets import paths

                paths.set_(d, path, pid)
                if path[0] == "overrides":
                    (d.get("presets") or {}).pop(kind, None)
                else:
                    d.setdefault("overrides", {})[kind] = {}

            self.doc.edit(self.doc.session_entry, f"Save as preset {pid}", fn)
        self.doc.library_changed.emit()
        self.doc.notify()

    # ------------------------------------------------------------ navigation

    def jump_to(self, issue: Issue) -> None:
        if issue is None:
            return
        self._show_picture()
        kind = issue.target or "session"
        path = tuple(issue.idpath)
        if kind == "session":
            if path[:1] == ("overrides",) and len(path) >= 2:
                kind, path = path[1], path[2:]
            elif path[:2] == ("film", "stock"):
                self.inspector.setCurrentIndex(TAB_STOCK)
            elif path[:2] == ("film", "development"):
                self.inspector.setCurrentIndex(TAB_DEV)
            elif path[:1] == ("output",):
                self.inspector.setCurrentIndex(TAB_OUTPUT)
            elif path[:1] == ("render",):
                self.inspector.setCurrentIndex(TAB_RENDER)
            else:
                self.inspector.setCurrentIndex(TAB_INPUT)
        if kind in KIND_TAB:
            self.inspector.setCurrentIndex(KIND_TAB[kind])
        if kind in ("stock", "paper_stock"):
            sp = self.stock_panel
            if kind == "paper_stock":
                sp = self.output_panel.paper_panel
                self.show_paper_stock()
            if len(path) >= 2 and path[0] == "layers" and isinstance(path[1], Ident):
                sp.tabs.setCurrentIndex(0)
                sp.refresh()
                sp.select_layer(str(path[1].key))
            elif path[:1] == ("couplers",):
                sp.tabs.setCurrentIndex(2)
            elif path[:1] == ("layer_order",) or path[:1] == ("layers",):
                sp.tabs.setCurrentIndex(0)
            else:
                sp.tabs.setCurrentIndex(3)
        elif self.inspector.currentIndex() == TAB_OUTPUT:
            self.output_panel.pages.setCurrentIndex(PAGE_SETTINGS)
        self.refresh_current_panel()
        w = self.doc.lookup("session" if issue.target in (None, "session") and kind == "session" else kind, path)
        if w is None and issue.target in (None, "session"):
            w = self.doc.lookup("session", tuple(issue.idpath))
        if w is not None:
            QTimer.singleShot(0, lambda: self._reveal(w))
        self.last_jump = (kind, path, w)

    def _reveal(self, w: QWidget) -> None:
        try:
            around, p = [], w.parent()
            while p is not None:
                around.append(p)
                p = p.parent()
            for p in around:
                if isinstance(p, Fold):
                    p.set_open(True)
                    self.refresh_current_panel()
                    QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)  # its place is known then
                if isinstance(p, QScrollArea):
                    p.ensureWidgetVisible(w)
            if hasattr(w, "flash"):
                w.flash()
            else:
                w.setFocus()
        except RuntimeError:
            pass

    def closeEvent(self, ev) -> None:  # noqa: N802
        if not self._may_close() or not self.batch.may_close():
            ev.ignore()
            return
        self.save_sidecar()
        lost = [e for e in self.doc.dirty_entries() if e.image is None or e.data != self._untouched]
        if lost and not getattr(self, "_skip_close_check", False):
            r = QMessageBox.question(self, "Unsaved changes", "Save changes before closing?",
                                     QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
            if r == QMessageBox.StandardButton.Cancel or (r == QMessageBox.StandardButton.Save and not self.save()):
                ev.ignore()
                return
        self._save_layout()
        self.renderer.stop()
        self.film_pictures.close()
        self.batch.stop()
        self.strip.stop()
        ev.accept()
