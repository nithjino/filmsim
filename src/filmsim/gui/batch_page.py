"""The Shoot mode: give many images a preset, and export them with their own settings.

Double-click an image to open and correct it in Photo, then come back and export.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import batch, settings
from ..presets import sidecar
from ..render.interface import CancelToken
from . import theme
from .panels.common import fill_combo, narrow
from .preferences import grain_box, size_box
from .render_controller import STEPS, about_left, time_left
from .widgets.image_strip import IMAGE_FILTER, THREADS, StripSignals, ThumbJob

LOG = logging.getLogger(__name__)

EMPTY = "Add images or a folder, or drop them here"
FORMATS = (("JPEG", ".jpg"), ("PNG", ".png"), ("TIFF 16-bit", ".tif"))
LEFT_OUT = "Not in this export"
HINT = "Double-click a photo to open it in Photo"
PATH, STATE, RESULT = (Qt.ItemDataRole.UserRole + i for i in range(3))  # of the first column
THUMB = QSize(72, 48)
SIDE = 300  # pixels for the settings beside the list


SETTINGS_TEXT = {sidecar.UNOPENED: "none yet", sidecar.OPENED: "not adjusted", sidecar.ADJUSTED: "adjusted", sidecar.UNREADABLE: "can't be read"}
CONFIRM_TEXT = {sidecar.UNOPENED: "not opened yet", sidecar.OPENED: "opened, not adjusted", sidecar.ADJUSTED: "adjusted, these adjustments will be lost"}


class _Signals(QObject):
    progress = Signal(int, int, object)  # finished, total, batch.Item
    started = Signal(int)  # the image, counted from 1, that ``step`` is about
    step = Signal(str, float)  # what the current image is at, share of it that is done
    done = Signal(object, str)  # Report | None, error


class BatchTime:
    """How long a batch still takes, from the average time per exported image.

    That is the time of the whole batch, since images overlap.  Skipped and failed ones take next to none, so they don't count as exported.
    """

    def __init__(self, total: int, now: float):
        self.total, self.began = total, now
        self.finished = self.exported = 0
        self.latest = now  # when the latest one was exported

    def finish(self, n: int, status: str, now: float) -> None:
        self.finished = n
        if status == batch.DONE:
            self.exported += 1
            self.latest = now

    def left(self, now: float, current: int, share: float) -> str:
        """``current``: the image being worked on, counted from 1, and the share of it that is done."""
        waiting = self.total - self.finished
        if waiting <= 0:
            return ""
        if not self.exported:  # only the first image's own progress to go by
            return time_left(now - self.began, (current - 1 + share - self.finished) / waiting)
        each = (self.latest - self.began) / self.exported
        return about_left(each * waiting - min(now - self.latest, each))


class _ExportJob(QRunnable):
    def __init__(self, lib, images, folder, ext, scale, grain, overwrite, token, signals):
        super().__init__()
        self.args = (lib, images, folder, ext, scale)
        self.overwrite, self.token, self.signals = overwrite, token, signals
        self.grain = grain

    def run(self) -> None:
        try:
            rep = batch.export(*self.args, overwrite=self.overwrite, progress=self.signals.progress.emit, cancel=self.token, grain=self.grain,
                               started=self.signals.started.emit)
            self.signals.done.emit(rep, "")
        except Exception as e:  # noqa: BLE001 - report in the UI
            LOG.exception("background job failed")
            self.signals.done.emit(None, f"Export failed: {e}")


def confirm(parent, title: str, what: str, found: dict[str, list[Path]], changed: list[str]) -> bool:
    """Ask before changing the settings of many images.  ``found``: from ``batch.sort_by_state``."""
    n = sum(len(found[k]) for k in changed)
    text = [f"{n} image{'' if n == 1 else 's'} will {what}:"]
    text += [f"{len(found[k])} {CONFIRM_TEXT[k]}" for k in changed if found[k]]
    text.append("")
    if kept := sum(len(v) for k, v in found.items() if k not in changed):
        text.append(f"{kept} will be left as {'it is' if kept == 1 else 'they are'}, adjusted or with a settings file that can't be read.")
    text.append("This can't be undone. Continue?")
    b = QMessageBox.StandardButton
    return QMessageBox.question(parent, title, "\n".join(text), b.Yes | b.Cancel, b.Cancel) == b.Yes


def with_progress(parent, text: str, images, work: Callable[[batch.Progress, CancelToken], batch.Report]) -> batch.Report:
    """Changing the settings of many images, with a dialog that can stop it if it takes longer than a moment."""
    box, token = QProgressDialog(text, "Cancel", 0, len(images), parent), CancelToken()
    box.setWindowTitle(text)
    box.setWindowModality(Qt.WindowModality.WindowModal)  # then setValue also keeps the window alive
    box.setMinimumDuration(500)
    box.canceled.connect(token.cancel)
    try:
        return work(lambda n, _total, _item: box.setValue(n), token)
    finally:
        box.canceled.disconnect()
        box.close()
        box.deleteLater()


class BatchPage(QWidget):
    summary = Signal(str)  # for the status bar, "" when nothing is exported

    def __init__(self, main):
        super().__init__()
        self.main = main  # MainWindow
        page = QHBoxLayout(self)
        lay, side = QVBoxLayout(), QVBoxLayout()
        page.addLayout(lay, 1)
        page.addLayout(side)

        row = QHBoxLayout()
        self.add_btn = QPushButton("Add images…")
        self.add_btn.clicked.connect(self._ask_images)
        self.folder_btn = QPushButton("Add folder…")
        self.folder_btn.setToolTip("Adds the RAW files in a folder, does not search subfolders")
        self.folder_btn.clicked.connect(self._ask_folder)
        self.remove_btn = QPushButton("Remove selected")
        self.remove_btn.setToolTip("Remove the selected images from the list, does not delete from disk")
        self.remove_btn.clicked.connect(self._remove)
        for b in (self.add_btn, self.folder_btn, self.remove_btn):
            row.addWidget(b)
        row.addStretch(1)
        self.counts = QLabel()
        row.addWidget(self.counts)
        lay.addLayout(row)

        row = QHBoxLayout()
        self.status = QLabel(EMPTY)
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setAccessibleName("Export progress")
        self.bar.setVisible(False)
        row.addWidget(self.bar, 1)
        self.cancel_btn = QPushButton("Cancel")
        keep = self.cancel_btn.sizePolicy()
        keep.setRetainSizeWhenHidden(True)  # the list must not move when it appears
        self.cancel_btn.setSizePolicy(keep)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel)
        row.addWidget(self.cancel_btn)
        lay.addLayout(row)

        self.list = QTreeWidget()
        self.list.setAccessibleName("Photos to export")
        self.list.setHeaderLabels(["Image", "Settings", "Result"])
        self.list.setRootIsDecorated(False)
        self.list.setIconSize(THUMB)
        self.list.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.list.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.list.setToolTip("Double-click to open an image in Photo and adjust its own settings")
        self.list.itemDoubleClicked.connect(lambda it, _c: self.main.open_image(str(it.data(0, PATH))) and self.refresh())
        lay.addWidget(self.list, 1)

        self.apply_box = QGroupBox("1. Give every image a preset")
        col = QVBoxLayout(self.apply_box)
        self.preset = narrow(QComboBox())
        self.preset.setAccessibleName("Preset")
        self.preset.setAccessibleDescription("Preset for every image")  # without a label of its own, see the curve editor
        col.addWidget(self.preset)
        self.replace_settings = QCheckBox("Also replace adjusted images")
        self.replace_settings.setToolTip("Off = images you have adjusted keep their settings.\nOn = their adjustments are lost")
        col.addWidget(self.replace_settings)
        self.apply_btn = QPushButton("Apply")
        self.apply_btn.clicked.connect(self.apply)
        col.addWidget(self.apply_btn)
        self.own_btn = QPushButton("Use films’ own developments…")
        self.own_btn.setToolTip("For images with a film in another film's development, such as a slide film in C-41.\nAsks first and says which")
        self.own_btn.clicked.connect(self.use_own_developments)
        col.addWidget(self.own_btn)
        side.addWidget(self.apply_box)

        self.export_box = QGroupBox("2. Export with their own settings")
        v = QVBoxLayout(self.export_box)
        row = QHBoxLayout()
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Export folder")
        self.folder.setAccessibleName("Export folder")
        row.addWidget(self.folder, 1)
        b = QPushButton("Browse…")
        b.clicked.connect(self._ask_target)
        row.addWidget(b)
        v.addLayout(row)
        form = QFormLayout()
        self.format = QComboBox()
        self.format.setAccessibleName("Format")
        for name, ext in FORMATS:
            self.format.addItem(name, ext)
        self.size, self.grain = size_box(), grain_box()
        self.use_export_defaults()
        form.addRow("Format", self.format)
        form.addRow("Size", self.size)
        form.addRow("Grain", self.grain)
        v.addLayout(form)
        self.replace_files = QCheckBox("Replace existing pictures")
        v.addWidget(self.replace_files)
        note = QLabel("Size and grain are for this export only, the images keep their own settings")
        note.setWordWrap(True)
        note.setStyleSheet(theme.QUIET)
        v.addWidget(note)
        self.export_btn = QPushButton("Export")
        self.export_btn.setObjectName("main")
        self.export_btn.clicked.connect(self.export)
        v.addWidget(self.export_btn)
        side.addWidget(self.export_box)
        side.addStretch(1)
        for box in (self.apply_box, self.export_box):
            box.setFixedWidth(SIDE)

        self._blank = QPixmap(2 * THUMB)  # keeps the place of a thumbnail; twice the size for high-resolution screens
        self._blank.fill(Qt.GlobalColor.transparent)
        self.thumb_pool = QThreadPool(self)
        self.thumb_pool.setMaxThreadCount(THREADS)
        self.thumb_token = CancelToken()
        self._unread = 0  # thumbnails
        self._rows: dict[Path, QTreeWidgetItem] = {}  # by image
        self._recount = QTimer(self, singleShot=True, interval=50, timeout=self._count)  # not once per thumbnail
        self.thumb_signals = StripSignals()
        self.thumb_signals.done.connect(self._thumb)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.token: CancelToken | None = None
        self.signals = _Signals()
        self.signals.progress.connect(self._progress)
        self.signals.step.connect(self._step)
        self.signals.started.connect(self._started)
        self._current = 1
        self._exporting: list[Path] = []  # the export's own list, which grows with images that are added meanwhile
        self._time = BatchTime(0, 0.0)
        self.signals.done.connect(self._done)
        self.refresh()

    def use_export_defaults(self, before: settings.Export | None = None) -> None:
        """Start from the preferences.  ``before``: they changed, so leave what was chosen here instead of those."""
        x = settings.export()
        if before is None or self.format.currentData() == f".{before.format}":
            self.format.setCurrentIndex(self.format.findData(f".{x.format}"))
        if before is None or self.size.currentData() == before.size:
            self.size.setCurrentIndex(self.size.findData(x.size))
        if before is None or self.grain.currentData() == before.grain:
            self.grain.setCurrentIndex(self.grain.findData(x.grain))
        if before is None or self.folder.text().strip() == before.folder:
            self.folder.setText(x.folder)

    # ------------------------------------------------------------ the list

    def images(self) -> list[Path]:
        return [self.list.topLevelItem(i).data(0, PATH) for i in range(self.list.topLevelItemCount())]

    def add(self, paths) -> None:
        have = {str(p).lower() for p in self.images()}
        found = batch.find_images(paths)
        for p in found:
            if str(p).lower() not in have:
                it = QTreeWidgetItem([p.name, "", ""])
                it.setData(0, PATH, p)
                it.setToolTip(0, str(p))
                it.setIcon(0, QIcon(self._blank))
                if self.token is not None:
                    self._join(p, it)
                self.list.addTopLevelItem(it)
                self._rows[p] = it
                self._unread += 1
                self.thumb_pool.start(ThumbJob(p, self.thumb_token, self.thumb_signals))
        self.status.setText(HINT if found else "No RAW files in that folder, add other images with “Add images…”")
        self.refresh()

    def _join(self, image: Path, it: QTreeWidgetItem) -> None:
        """Add an image to the export that is running, if it has settings already."""
        if not sidecar.sidecar_path(image).exists():
            it.setText(2, LEFT_OUT)
            return
        if image == self.main.doc.session_entry.image:
            self.main.save_sidecar()  # its latest edits
        self._exporting.append(image)
        self._time.total = len(self._exporting)
        self.bar.setMaximum(1000 * len(self._exporting))

    def _thumb(self, _token: CancelToken, path: Path, img: QImage | None) -> None:
        it = self._rows.get(path)
        if it is not None and img is not None:
            pic = QPixmap(self._blank)
            small = QPixmap.fromImage(img).scaled(pic.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p = QPainter(pic)
            p.drawPixmap((pic.width() - small.width()) // 2, (pic.height() - small.height()) // 2, small)
            p.end()
            it.setIcon(0, QIcon(pic))
        self._unread -= 1
        if not self._recount.isActive():
            self._recount.start()

    def _count(self) -> None:
        """How many there are, by state and result, and how many thumbnails are missing."""
        found = [(it.data(0, STATE), it.data(0, RESULT)) for it in map(self.list.topLevelItem, range(self.list.topLevelItemCount()))]
        parts = [f"{len(found)} photo{'' if len(found) == 1 else 's'}"]
        for column, names in ((0, {sidecar.ADJUSTED: "adjusted", sidecar.UNREADABLE: "with unreadable settings"}),
                              (1, {batch.DONE: "done", batch.SKIPPED: "skipped", batch.FAILED: "failed"})):
            parts += [f"{n} {text}" for key, text in names.items() if (n := sum(f[column] == key for f in found))]
        if self._unread:
            parts.append(f"reading {self._unread} thumbnail{'' if self._unread == 1 else 's'}")
        self.counts.setText(", ".join(parts) if found else "")

    def refresh(self) -> None:
        """Which images have settings, and which presets there are."""
        looks: dict[str, str | None] = {}
        for i in range(self.list.topLevelItemCount()):
            it = self.list.topLevelItem(i)
            state = sidecar.state_in(self.main.library, it.data(0, PATH), looks)
            it.setData(0, STATE, state)
            it.setText(1, SETTINGS_TEXT[state])
        self._count()
        self.main.strip.refresh_marks()
        cur = self.preset.currentData() or self.main.doc.session_entry.data.get("based_on") or sidecar.DEFAULT_SESSION
        self.preset.clear()
        lib = self.main.library
        fill_combo(self.preset, lib, [e for e in lib.by_type("session") if e.path is not None])
        first = next((i for i in range(self.preset.count()) if self.preset.itemData(i)), -1)
        i = self.preset.findData(cur)
        self.preset.setCurrentIndex(i if i >= 0 else first)
        self._set_enabled()

    def _set_enabled(self) -> None:
        idle, some = self.token is None, self.list.topLevelItemCount() > 0
        for w in (self.add_btn, self.folder_btn, self.remove_btn):
            w.setEnabled(idle)
        self.apply_box.setEnabled(idle and some)
        self.export_box.setEnabled(idle and some)

    def _show(self, item: batch.Item) -> None:
        if (it := self._rows.get(item.image)) is not None:
            it.setText(2, f"{item.status}: {item.message}" if item.message else item.status)
            it.setToolTip(2, item.message)
            it.setData(0, RESULT, item.status)

    def _clear_results(self) -> None:
        for i in range(self.list.topLevelItemCount()):
            self.list.topLevelItem(i).setText(2, "")
            self.list.topLevelItem(i).setData(0, RESULT, None)
        self._count()

    def _remove(self) -> None:
        for it in self.list.selectedItems():
            self.list.takeTopLevelItem(self.list.indexOfTopLevelItem(it))
            del self._rows[it.data(0, PATH)]
        if not self.images():
            self.status.setText(EMPTY)
        self._count()
        self._set_enabled()

    def _ask_images(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Add images", settings.last_folder(), IMAGE_FILTER)
        if files:
            settings.remember_folder(Path(files[0]).parent)
            self.add(files)

    def _ask_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Add the RAW files from a folder", settings.last_folder())
        if d:
            settings.remember_folder(Path(d))
            self.add([d])

    def _ask_target(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Export to", self.folder.text())
        if d:
            self.folder.setText(d)

    # ------------------------------------------------------------ work

    def apply(self) -> None:
        preset, over = self.preset.currentData(), self.replace_settings.isChecked()
        images = self.images()
        self._clear_results()
        opened = self.main.doc.session_entry
        items = []
        try:
            if why := batch.preset_problem(self.main.library, preset):
                raise ValueError(why)
            if opened.image in images and not self.main.save_sidecar():
                raise ValueError("The open image could not be saved, nothing was changed")
            found = batch.sort_by_state(self.main.library, images)
            changed = [sidecar.UNOPENED, sidecar.OPENED, *([sidecar.ADJUSTED] if over else [])]
            if any(found[k] for k in changed) and not confirm(self, "Apply preset", f"get the preset {preset}", found, changed):
                self.status.setText("Cancelled, nothing was changed")
                return
            if any(opened.image in found[k] for k in changed):  # its settings live in the main window: change them there, with undo
                images.remove(opened.image)
                self.main.doc.apply_session(preset)
                ok = self.main.save_sidecar()
                items.append(batch.Item(opened.image, batch.DONE if ok else batch.FAILED, "" if ok else "could not write its settings"))
            rep = with_progress(self, "Applying preset", images, lambda *how: batch.apply_preset(self.main.library, images, preset, over, *how))
        except ValueError as e:
            self.status.setText(str(e))
            return
        rep.items += items
        self._changed(rep)

    def _changed(self, rep: batch.Report) -> None:
        for item in rep.items:
            self._show(item)
        self.status.setText(f"Settings: {rep.summary()}; double-click an image to adjust it")
        self.refresh()

    def use_own_developments(self) -> None:
        main, opened = self.main, self.main.doc.session_entry
        self._clear_results()
        if opened.image in self.images() and not main.save_sidecar():
            self.status.setText("The open image could not be saved, nothing was changed")
            return
        found = batch.foreign_developments(main.library, self.images())
        if not found:
            self.status.setText("Every image has one of its film's own developments")
            return
        name = lambda i: e.name if (e := main.library.get(i)) else i  # noqa: E731
        kinds = Counter(found.values()).most_common()
        text = [f"{len(found)} image{'' if len(found) == 1 else 's'} will get the film's own development, and lose edits to the one they have:", ""]
        text += [f"{n} × {name(film)}: {name(own)} instead of {name(now)}" for (film, now, own), n in kinds[:8]]
        text += [f"and {len(kinds) - 8} more kinds"] if len(kinds) > 8 else []
        text += ["", "Some may have been chosen on purpose. This can't be undone. Continue?"]
        b = QMessageBox.StandardButton
        if QMessageBox.question(self, "Use films' own developments", "\n".join(text), b.Yes | b.Cancel, b.Cancel) != b.Yes:
            self.status.setText("Cancelled, nothing was changed")
            return
        todo, items = {image: own for image, (_, _, own) in found.items()}, []
        if own := todo.pop(opened.image, None):  # in the main window, with undo
            main.doc.use_preset(("film", "development"), own)
            ok = main.save_sidecar()
            items.append(batch.Item(opened.image, batch.DONE if ok else batch.FAILED, "" if ok else "could not write its settings"))
        rep = with_progress(self, "Changing developments", todo, lambda *how: batch.use_own_developments(main.library, todo, *how))
        rep.items += items
        self._changed(rep)

    def export(self) -> None:
        folder = self.folder.text().strip()
        if not folder:
            self._ask_target()
            folder = self.folder.text().strip()
            if not folder:
                return
        self.main.save_sidecar()  # the open image's latest edits
        self._clear_results()
        images = self._exporting = self.images()
        self.token = CancelToken(self.signals.step.emit)
        self._current = 1
        self._time = BatchTime(len(images), time.monotonic())
        self.bar.setRange(0, 1000 * len(images))
        self.bar.setValue(0)
        for w in (self.bar, self.cancel_btn):
            w.setVisible(True)
        self.status.setText(f"Exporting {len(images)} images")
        self._summarise()
        self._set_enabled()
        lib = self.main.library
        frozen = lib.view([replace(e) for e in lib.entries.values()])  # edits meanwhile must not reach the worker
        self.pool.start(_ExportJob(frozen, images, folder, self.format.currentData(), self.size.currentData(), self.grain.currentData(), self.replace_files.isChecked(),
                                   self.token, self.signals))

    def cancel(self) -> None:
        if self.token is not None:
            self.token.cancel()
            self.status.setText("Cancelling…")

    def _progress(self, n: int, total: int, item: batch.Item) -> None:
        self._advance(1000 * n)  # the next one may be on its way already
        self._time.finish(n, item.status, time.monotonic())
        self._show(item)
        self._count()

    def _advance(self, to: int) -> None:
        self.bar.setValue(max(self.bar.value(), to))
        self._summarise()

    def _summarise(self) -> None:
        self.summary.emit(f"Shoot: {100 * self.bar.value() // max(self.bar.maximum(), 1)}%" if self.token is not None else "")

    def _started(self, n: int) -> None:
        self._current = n

    def _step(self, step: str, share: float) -> None:
        self._advance(round(1000 * (self._current - 1 + share)))
        if self.token is not None and not self.token.cancelled:
            left = self._time.left(time.monotonic(), self._current, share)
            self.status.setText(f"Exporting image {self._current} of {self.bar.maximum() // 1000}: {STEPS[step]}{left}")

    def _done(self, rep: batch.Report | None, error: str) -> None:
        self.token = None
        for w in (self.bar, self.cancel_btn):
            w.setVisible(False)
        for it in (self._rows[p] for p in self._exporting if p in self._rows):
            if not it.text(2):
                it.setText(2, LEFT_OUT)  # cancelled, or added in the last moment
        self.status.setText(f"Export: {rep.summary()}." if rep is not None else error)
        self._summarise()
        self._set_enabled()

    def stop(self, ms: int = 10000) -> None:
        self.cancel()
        self.thumb_token.cancel()
        self.thumb_pool.clear()
        self.thumb_pool.waitForDone(ms)
        self.pool.waitForDone(ms)

    def may_close(self) -> bool:
        """Ask before the application closes during an export."""
        if self.token is None:
            return True
        r = QMessageBox.question(self, "Shoot", "An export in Shoot is still running, stop exporting and close now?")
        return r == QMessageBox.StandardButton.Yes
