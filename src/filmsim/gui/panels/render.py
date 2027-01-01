"""Render inspector: preview scale, grain mode, seed, and export."""

from __future__ import annotations

import random

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ... import settings
from ...schema.models import Render
from .. import theme
from ..document import Document
from ..preferences import size_box
from ..widgets.form import CHOICE_LABELS, ModelForm
from .common import refresh_tree


class RenderPanel(QWidget):
    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        lay.addWidget(ModelForm(doc, "session", Render, ("render",)))
        b = QPushButton("New seed")
        b.clicked.connect(lambda: doc.set_session_value(("render", "seed"), random.randint(0, 2**31 - 1), "New seed", merge=False))
        lay.addWidget(b)
        note = QLabel("Monte Carlo draws every grain at the chosen resolution. Only exported images use it, as fast previews use analytic mode.")
        note.setWordWrap(True)
        note.setStyleSheet(theme.QUIET)
        lay.addWidget(note)
        row = QHBoxLayout()
        row.addWidget(label := QLabel("Export size"))
        self.export_size = size_box()
        label.setBuddy(self.export_size)
        row.addWidget(self.export_size, 1)
        lay.addLayout(row)
        self.export_btn = QToolButton()  # shows the File menu's action, which the main window gives it
        self.export_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay.addWidget(self.export_btn)
        self.export_note = QLabel()
        self.export_note.setWordWrap(True)
        self.export_note.setStyleSheet(theme.QUIET)
        lay.addWidget(self.export_note)
        lay.addStretch(1)

    def export_grain(self) -> str:
        """The grain mode an export uses now ("" while the settings have errors)."""
        rs = self.doc.sres.resolved
        g = settings.export().grain
        return g if g != "image" else rs.session.render.grain if rs is not None else ""

    def refresh(self) -> None:
        refresh_tree(self)
        g = self.export_grain()
        why = "" if settings.export().grain == "image" else " for every image, as set in Preferences"
        self.export_note.setText(f"Exports with {CHOICE_LABELS[g]} grain{why}" if g else "")
