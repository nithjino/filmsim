"""What is in the middle while no photo is open."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import theme


class StartPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.addStretch(2)
        self.title, self.hint = QLabel(), QLabel("or drop photos or a folder here")
        font = self.title.font()
        font.setPointSizeF(font.pointSizeF() * 1.6)
        font.setBold(True)
        self.title.setFont(font)
        self.hint.setStyleSheet(theme.QUIET)
        self.photo_btn, self.folder_btn, self.chart_btn = QPushButton("Open photo…"), QPushButton("Open folder…"), QPushButton("Use the test chart")
        self.photo_btn.setObjectName("main")
        self.chart_btn.setToolTip("Try films without a photo: colour patches, greys and a colour wheel")
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.photo_btn)
        row.addWidget(self.folder_btn)
        row.addStretch(1)
        lay.addWidget(self.title, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addLayout(row)
        lay.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(16)
        lay.addWidget(self.chart_btn, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addStretch(3)
        self.set_folder_open(False)

    def set_folder_open(self, there: bool) -> None:
        self.title.setText("Double-click a photo below" if there else "Open a photo to begin")
