"""Development inspector: published curves on or off, all fields, plus per-layer overrides keyed by the stock's layers."""

from __future__ import annotations

from PySide6.QtWidgets import QGroupBox, QLabel, QVBoxLayout, QWidget

from ...schema.models import Development, LayerOverride
from ...sim import published, variation
from .. import theme
from ..document import Document
from ..widgets.form import FieldEditor, ModelForm
from ..widgets.variation import VariationRow
from .common import NOT_DEVELOPED, RefCombo, refresh_tree


class DevelopmentPanel(QWidget):
    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        self.ref = RefCombo(doc, "session", ("film", "development"), "development", "Development")
        lay.addWidget(self.ref)
        self.variation = VariationRow(doc, "development_variation", "development variation", self._describe_variation)
        lay.addWidget(self.variation)
        self.note = QLabel()
        self.note.setStyleSheet(theme.QUIET)
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.match = FieldEditor(doc, "development", ("match_published",), Development, "match_published", "match published curves")
        lay.addWidget(self.match)
        self.match_note = QLabel()
        self.match_note.setStyleSheet(theme.QUIET)
        self.match_note.setWordWrap(True)
        lay.addWidget(self.match_note)
        self.form = ModelForm(doc, "development", Development, (), exclude=("schema_version", "type", "id", "name", "notes", "inherits", "match_published",
                                                                                 "layer_overrides"))
        lay.addWidget(self.form)
        self.ov_box = QGroupBox("Per-layer overrides (layers of the current stock)")
        self.ov_lay = QVBoxLayout(self.ov_box)
        lay.addWidget(self.ov_box)
        lay.addStretch(1)
        self._ov_key: tuple = ()

    def _describe_variation(self, seed: int) -> str:
        stock, dev = (getattr(self.doc.sres.parts.get(k), "model", None) for k in ("stock", "development"))
        if stock is None or dev is None:
            return ""
        if not variation.varies(dev):
            return "Nothing to vary without a development"
        return f"Developed {variation.describe_time(stock, dev, seed)}"

    def _rebuild_overrides(self) -> None:
        st = self.doc.sres.parts.get("stock")
        ids = tuple(lay.get("id") for lay in (st.data.get("layers") or []) if isinstance(lay, dict) and lay.get("role") == "emulsion") if st else ()
        t = self.doc.target("development")
        extra = tuple(sorted(k for k in ((t.get(("layer_overrides",)) or {}) if t else {}) if k not in ids))
        key = (ids, extra, t.mode if t else None)
        if key == self._ov_key:
            return
        self._ov_key = key
        while self.ov_lay.count():
            w = self.ov_lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if not ids:
            self.ov_lay.addWidget(QLabel("No valid stock selected"))
        for lid in ids + extra:
            box = QGroupBox(lid if lid in ids else f"{lid} (not in stock!)")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(6, 2, 6, 2)
            bl.addWidget(ModelForm(self.doc, "development", LayerOverride, ("layer_overrides", lid)))
            self.ov_lay.addWidget(box)

    def _refresh_match(self) -> None:
        """The checkbox is usable where the stock has curves, if need be those of another developer."""
        stock, dev = (getattr(self.doc.sres.parts.get(k), "model", None) for k in ("stock", "development"))
        if stock is None or dev is None or not self.doc.develops:
            self.match.setEnabled(False)
            self.match_note.setText("")
            return
        pub, why = published.find(stock, dev)
        self.match.setEnabled(pub is not None)
        if pub is None:
            self.match_note.setText(why + ". Any developer still works, by the general model")
            return
        text = ". ".join(s for s in (why, published.describe(stock, dev, pub)) if s)
        where = ", ".join(s for s in (pub.source, pub.conditions) if s)
        self.match_note.setText(text + (f". {where}" if where else ""))

    def refresh(self) -> None:
        t = self.doc.target("development")
        develops = self.doc.develops
        for w in (self.form, self.ov_box):
            w.setEnabled(t is not None and develops)
        self.variation.setEnabled(develops)
        if t is not None:
            self.note.setText(t.note if develops else NOT_DEVELOPED)
        self._rebuild_overrides()
        refresh_tree(self)
        self._refresh_match()
