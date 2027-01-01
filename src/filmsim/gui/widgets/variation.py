"""One row: random differences on or off, and their seed."""

from __future__ import annotations

import random
from collections.abc import Callable

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...schema.models import Film, Variation
from .. import theme
from ..document import Document
from .form import IntSpinBox, sentence

MAX_SEED = 2**31 - 1


class VariationRow(QWidget):
    """``key``: ``stock_variation`` or ``development_variation`` of the session's film."""

    def __init__(self, doc: Document, key: str, label: str, describe: Callable[[int], str]):
        super().__init__()
        self.doc, self.path, self.describe = doc, ("film", key), describe
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        row = QHBoxLayout()
        self.on = QCheckBox(sentence(label))
        self.on.setToolTip(Film.model_fields[key].description or "")
        self.on.toggled.connect(lambda v: self._set("on", bool(v), False))
        lay.addWidget(self.on)
        row.addWidget(QLabel("Seed"))
        self.seed = IntSpinBox()
        self.seed.setAccessibleName("Variation seed")
        self.seed.setRange(0, MAX_SEED)
        self.seed.setMinimumWidth(110)
        self.seed.setKeyboardTracking(False)
        self.seed.setToolTip(Variation.model_fields["seed"].description or "")
        self.seed.valueChanged.connect(lambda v: self._set("seed", int(v), True))
        row.addWidget(self.seed, 1)
        self.new_btn = QPushButton("New seed")
        self.new_btn.clicked.connect(lambda: self._set("seed", random.randint(0, MAX_SEED), False))
        row.addWidget(self.new_btn)
        lay.addLayout(row)
        self.info = QLabel()
        self.info.setStyleSheet(theme.QUIET)
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        doc.register("session", self.path, self)
        self.refresh()

    def _set(self, key: str, value, merge: bool) -> None:
        self.doc.set_session_value((*self.path, key), value, f"{self.on.text()} {key}", merge=merge)

    def refresh(self) -> None:
        t = self.doc.target("session")
        d = Variation()
        on, seed = t.get((*self.path, "on"), d.on), t.get((*self.path, "seed"), d.seed)
        for w in (self.on, self.seed):
            w.blockSignals(True)
        self.on.setChecked(bool(on))
        if isinstance(seed, int):
            self.seed.setValue(seed)
        for w in (self.on, self.seed):
            w.blockSignals(False)
        self.seed.setEnabled(bool(on))
        self.new_btn.setEnabled(bool(on))
        text = self.describe(seed) if on and isinstance(seed, int) else ""
        self.info.setText(text)
        self.info.setVisible(bool(text))
