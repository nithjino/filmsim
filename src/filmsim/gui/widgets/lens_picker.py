"""Choosing a lens from a Lensfun database."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ... import settings
from ...io import lensfun
from ...schema.models import LensProfile


def describe(p: LensProfile) -> str:
    return f"{p.name}  (measured at crop factor {p.crop_factor:g})"


class LensPicker(QDialog):
    def __init__(self, parent, file_lens: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Choose lens")
        self.resize(560, 480)
        self.file_lens = file_lens
        self.found: list[LensProfile] = []
        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search")
        self.search.setAccessibleName("Search lenses")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill)
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        self.list.currentRowChanged.connect(lambda r: self.ok.setEnabled(r >= 0))
        lay.addWidget(self.list, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout()
        row.addWidget(self.info, 1)
        self.download = QPushButton("Download…")
        self.download.setToolTip("Download the Lensfun database as a zip in your browser. Extract it, then choose its folder with Folder…")
        self.download.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(lensfun.DOWNLOAD_URL)))
        row.addWidget(self.download)
        folder = QPushButton("Folder…")
        folder.setToolTip("Choose the folder of a Lensfun database, such as the extracted download")
        folder.clicked.connect(self._pick_folder)
        row.addWidget(folder)
        lay.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setEnabled(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._load()

    def _load(self) -> None:
        folder = lensfun.find_folder(settings.lensfun_folder())
        self.found = lensfun.profiles(folder) if folder is not None else []
        self.info.setText(f"{len(self.found)} lenses in {folder}" if folder is not None
                          else "No Lensfun database found. Press Download…, extract the zip, then choose its folder with Folder…")
        self.search.setText(lensfun.first_search(self.found, self.file_lens))
        self._fill()

    def _fill(self) -> None:
        self.list.clear()
        for p in lensfun.search(self.found, self.search.text()):
            it = QListWidgetItem(describe(p))
            it.setData(Qt.ItemDataRole.UserRole, p.model_dump(mode="json"))
            self.list.addItem(it)
        self.list.setCurrentRow(0 if self.list.count() == 1 else -1)

    def _pick_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Folder of a Lensfun database", settings.lensfun_folder())
        if d:
            if not lensfun.profiles(Path(d)):
                self.info.setText(f"No lens profiles found in {d}, if it is a zip, extract it first")
                return
            settings.remember_lensfun_folder(d)
            self._load()

    def chosen(self) -> dict | None:
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it is not None else None
