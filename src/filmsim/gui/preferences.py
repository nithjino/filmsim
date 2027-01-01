"""Preferences: how this computer does the work, and how files are written.

Nothing here is part of a picture's look, so nothing here is stored with one.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import parallel, settings
from ..sim import gpu
from . import theme
from .widgets.form import CHOICE_LABELS


class _Signals(QObject):
    found = Signal(bool, str)


class _LookForGpu(QRunnable):
    """The first look loads the driver and tries the card, which takes a second or two."""

    def __init__(self, signals: _Signals):
        super().__init__()
        self.signals = signals

    def run(self) -> None:
        self.signals.found.emit(*gpu.status())


def _note(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet(theme.QUIET)
    return lab


class PerformancePage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        form = QFormLayout(self)
        n = parallel.MAX_WORKERS
        self.threads = QSpinBox()
        self.threads.setRange(0, n)
        self.threads.setSpecialValueText(f"Automatic (all {n})")
        self.threads.setToolTip("1 switches threading/multiple CPU cores off")
        form.addRow("CPU threads", self.threads)
        form.addRow(_note("More threads will typically decrease export times, fewer threads save battery"))
        self.gpu = QCheckBox("Use the graphics card")
        form.addRow("GPU", self.gpu)
        self.gpu_status = _note("Looking for a GPU")
        self.gpu_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow("", self.gpu_status)
        form.addRow(_note("Analytic grain always uses the CPU, these settings don't change the picture settings"))

        self.own_demosaic = QCheckBox("Use filmsim's own X-Trans demosaic")
        self.own_demosaic.setToolTip("Applies to images opened from now on")
        form.addRow("Fujifilm RAWs", self.own_demosaic)
        form.addRow(_note("Opens X-Trans RAWs with all CPU threads, at the same quality as LibRaw. On by default on macOS, where LibRaw only uses one thread"))

        self._forced = gpu.forced()
        if self._forced is not None:
            self.gpu.setEnabled(False)
            self.gpu.setToolTip("Decided by the environment variable FILMSIM_GPU")
        self.signals = _Signals()
        self.signals.found.connect(self._found)
        QThreadPool.globalInstance().start(_LookForGpu(self.signals))

    def _found(self, ok: bool, text: str) -> None:
        if self._forced is not None:
            text += f"\nSwitched {'on' if self._forced else 'off'} by the environment variable FILMSIM_GPU"
        self.gpu_status.setText(text if ok else f"{text}\nEverything uses the CPU")

    def show_values(self, p: settings.Performance) -> None:
        self.threads.setValue(min(p.threads, self.threads.maximum()))
        self.gpu.setChecked(p.gpu if self._forced is None else self._forced)
        self.own_demosaic.setChecked(p.own_demosaic)

    def values(self, before: settings.Performance) -> settings.Performance:
        return settings.Performance(self.threads.value(), self.gpu.isChecked() if self._forced is None else before.gpu, self.own_demosaic.isChecked())


def size_box() -> QComboBox:
    """For the size of exported pictures, set to the preferences' choice."""
    box = QComboBox()
    box.setAccessibleName("Size")
    for n in settings.SIZE_CHOICES:
        box.addItem("1x" if n == 1 else f"{n}x", n)
    box.setToolTip("2x, preferred with Monte Carlo for best grain rendering, will take longer")
    box.setCurrentIndex(box.findData(settings.export().size))
    return box


def grain_box() -> QComboBox:
    """For the grain of exported pictures, set to the preferences' choice."""
    box = QComboBox()
    box.setAccessibleName("Grain")
    for g in settings.GRAIN_CHOICES:
        box.addItem("As set for each image" if g == "image" else f"Always {CHOICE_LABELS[g]}", g)
    box.setCurrentIndex(box.findData(settings.export().grain))
    return box


class ExportPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        form = QFormLayout(self)
        self.format = QComboBox()
        self.format.setAccessibleName("Format")
        for ext, name in (("jpg", "JPEG"), ("png", "PNG"), ("tif", "TIFF 16-bit")):
            self.format.addItem(name, ext)
        form.addRow("Format", self.format)
        self.size = size_box()
        form.addRow("Size", self.size)
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Beside the image")
        self.folder.setAccessibleName("Folder")
        self.folder.setClearButtonEnabled(True)
        browse = QPushButton("Browse…")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        form.addRow("Folder", row)
        form.addRow(_note("Defaults for the export window and for Shoot"))
        self.grain = grain_box()
        form.addRow("Grain", self.grain)
        form.addRow(_note("Monte Carlo takes minutes per picture with a graphics card, otherwise, will take hours"))
        self.quality = QSpinBox()
        self.quality.setRange(*settings.JPEG_QUALITY)
        form.addRow("JPEG quality", self.quality)
        form.addRow(_note("Higher quality takes more storage space, but preserves grain quality and colours"))
        self.compression = QSpinBox()
        self.compression.setRange(*settings.PNG_COMPRESSION)
        form.addRow("PNG compression", self.compression)
        form.addRow(_note("PNG is lossless, 0 = fastest, 9 = smallest"))
        form.addRow(_note("The colour space is set on the Output tab"))

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Export folder", self.folder.text())
        if d:
            self.folder.setText(d)

    def show_values(self, x: settings.Export) -> None:
        self.format.setCurrentIndex(self.format.findData(x.format))
        self.folder.setText(x.folder)
        self.size.setCurrentIndex(self.size.findData(x.size))
        self.quality.setValue(x.jpeg_quality)
        self.grain.setCurrentIndex(self.grain.findData(x.grain))
        self.compression.setValue(x.png_compression)

    def values(self) -> settings.Export:
        return settings.Export(self.format.currentData(), self.folder.text().strip(), self.quality.value(), self.compression.value(),
                               self.grain.currentData(), self.size.currentData())


class PreferencesDialog(QDialog):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.setMinimumWidth(460)
        self.before = settings.performance(), settings.export()
        self.performance, self.export = PerformancePage(), ExportPage()
        self._show(*self.before)
        tabs = QTabWidget()
        tabs.addTab(self.performance, "Performance")
        tabs.addTab(self.export, "Export")
        B = QDialogButtonBox.StandardButton
        self.buttons = QDialogButtonBox(B.Ok | B.Cancel | B.RestoreDefaults)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(B.RestoreDefaults).clicked.connect(lambda: self._show(settings.Performance(), settings.Export()))
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(self.buttons)

    def _show(self, performance: settings.Performance, export: settings.Export) -> None:
        self.performance.show_values(performance)
        self.export.show_values(export)

    @property
    def performance_changed(self) -> bool:
        return settings.performance() != self.before[0]

    @property
    def export_changed(self) -> bool:
        return settings.export() != self.before[1]

    def accept(self) -> None:
        new = self.performance.values(self.before[0]), self.export.values()
        if new[1].folder and not Path(new[1].folder).is_dir():
            QMessageBox.warning(self, "Preferences", f"There is no folder {new[1].folder}")
            return
        if new != self.before:
            try:
                settings.save_preferences(*new)
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "Preferences", f"Could not save the preferences: {e}")
                return
            if not gpu.wanted():
                gpu.release()
        super().accept()
