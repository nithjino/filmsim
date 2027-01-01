"""Shared panel helpers."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QScrollArea, QWidget

from ...presets.groups import grouped
from ...presets.library import Library, PresetEntry
from ...presets.paths import IdPath
from ..document import Document
from ..widgets.form import FieldEditor, sentence

REFRESHABLE = ("FieldEditor", "PointsEditor", "SpectralCurveEditor", "PopulationTable", "CouplerMatrix",
               "SpectralOverview", "RefCombo", "WhiteBalanceEditor", "LensEditor", "VariationRow", "Fold")


NOT_DEVELOPED = "Passthrough has no film, so nothing is developed"
ITEM_FLAGS = Qt.ItemDataRole.UserRole - 1  # where Qt's standard item model keeps an item's flags


def refresh_tree(root: QWidget) -> None:
    """Call refresh() on every refreshable descendant (and root)."""
    seen = set()
    for w in [root, *root.findChildren(QWidget)]:
        if type(w).__name__ in REFRESHABLE and id(w) not in seen:
            seen.add(id(w))
            w.refresh()


def scrolled(w: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setWidget(w)
    sa.setFrameShape(QScrollArea.Shape.NoFrame)
    return sa


def preset_label(e: PresetEntry) -> str:
    return e.name + (" ⚠" if e.shadows is not None else "")


def fill_combo(combo: QComboBox, lib: Library, entries: Iterable[PresetEntry]) -> None:
    """Presets under their headings, which can't be chosen."""
    for heading, members in grouped(lib, entries):
        combo.addItem(heading)
        i = combo.count() - 1  # set through roles: Python handles on the items would outlive clear()
        combo.setItemData(i, 0, ITEM_FLAGS)
        font = QFont(combo.font())
        font.setBold(True)
        combo.setItemData(i, font, Qt.ItemDataRole.FontRole)
        for e in members:
            combo.addItem(preset_label(e), e.id)


def narrow(combo: QComboBox) -> QComboBox:
    """A long entry doesn't widen the panel: it is cut off, and whole in the open list."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(10)
    return combo


class RefCombo(QWidget):
    """Combo box choosing a preset id, written to ``path`` of an edit target."""

    def __init__(self, doc: Document, kind: str, path: IdPath, ptype: str, label: str,
                 accept: Callable[[PresetEntry], bool] | None = None):
        super().__init__()
        self.doc, self.kind, self.path, self.ptype, self.accept = doc, kind, path, ptype, accept
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lab = QLabel(sentence(label))
        lab.setFixedWidth(FieldEditor.LABEL_WIDTH)
        lab.setWordWrap(True)
        lay.addWidget(lab)
        self.combo = narrow(QComboBox())
        self.combo.setAccessibleName(lab.text())
        lab.setBuddy(self.combo)  # as in FieldEditor
        self.combo.currentIndexChanged.connect(self._changed)
        self.combo.activated.connect(self._activated)  # also sent when the same entry is picked again
        self._just_chosen: str | None = None
        lay.addWidget(self.combo, 1)
        doc.register(kind, path, self)
        self.refresh()

    def refresh(self) -> None:
        t = self.doc.target(self.kind)
        cur = t.get(self.path) if t is not None else None
        self.combo.blockSignals(True)
        self.combo.clear()
        lib = self.doc.library
        fill_combo(self.combo, lib, [e for e in lib.by_type(self.ptype) if self.accept is None or self.accept(e) or e.id == cur])
        i = self.combo.findData(cur) if cur is not None else -1
        if i < 0 and cur is not None:
            held = any(c.get("id") == cur for c in self.doc.sres.copies.values())
            self.combo.addItem(f"{cur} ({'only in this image' if held else 'missing'})", cur)
            i = self.combo.count() - 1
        self.combo.setCurrentIndex(i)
        self.combo.blockSignals(False)
        unused = self.path == ("film", "development") and not self.doc.develops
        self.setEnabled(t is not None and not unused)
        self.combo.setToolTip(NOT_DEVELOPED if unused else "")

    def _changed(self, i: int) -> None:
        t = self.doc.target(self.kind)
        v = self.combo.itemData(i)
        if t is not None and v is not None and v != t.get(self.path):
            self._just_chosen = v
            text = f"Choose {self.doc.name_of(v)}"
            if self.kind == "session":
                self.doc.use_preset(self.path, v, text)
            else:
                t.set(self.path, v, text=text, merge=False)

    def _activated(self, i: int) -> None:
        """The entry already in use was picked: reset it."""
        v = self.combo.itemData(i)
        chosen, self._just_chosen = self._just_chosen, None
        t = self.doc.target(self.kind)
        if t is None or v is None or v == chosen or v != t.get(self.path):
            return  # a new choice, handled by _changed
        if self.kind == "session":
            self.doc.use_preset(self.path, v)
        else:
            self.doc.renew_copy(self.path[-1], v)

    def flash(self) -> None:
        self.combo.setFocus()
