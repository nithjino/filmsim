"""Grain population table for one emulsion layer."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...presets import stock_ops
from ...presets.paths import Ident, IdPath
from ...schema.fields import field_meta
from ...schema.models import Population
from .. import theme
from ..document import Document
from .form import IntSpinBox, PreciseSpinBox, edit_name

COLUMNS = ("mean_diameter_um", "log_sigma", "per_um2", "quantum_efficiency", "hits_to_develop", "aspect_ratio", "dye_limit")
HEADERS = ("id", "Ø µm", "log σ", "per µm²", "QE", "hits", "AR", "dye limit")
OPTIONAL = {"aspect_ratio"}  # 0 in the spin box = not set (the layer's shape decides)


class PopulationTable(QWidget):
    current_changed = Signal(str)

    def __init__(self, doc: Document, kind: str, layer_path: IdPath):
        super().__init__()
        self.doc, self.kind, self.layer_path = doc, kind, layer_path
        self.pops_path: IdPath = (*layer_path, "grain", "populations")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setAccessibleName("Crystal populations")
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setMaximumHeight(150)
        self.table.itemSelectionChanged.connect(self._sel)
        for i, key in enumerate(COLUMNS, start=1):
            m = field_meta(Population, key)
            tip = f"{m.description} [{m.unit}]" if m.unit else m.description
            self.table.horizontalHeaderItem(i).setToolTip(tip)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        add = QPushButton("Add population")
        add.clicked.connect(self._add)
        rm = QPushButton("Remove population")
        rm.clicked.connect(self._remove)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        lay.addLayout(row)
        self._ids: list[str] = []
        doc.register(kind, self.pops_path, self)
        self.refresh()

    def current_id(self) -> str | None:
        r = self.table.currentRow()
        return self._ids[r] if 0 <= r < len(self._ids) else None

    def _sel(self) -> None:
        pid = self.current_id()
        if pid:
            self.current_changed.emit(pid)

    def refresh(self) -> None:
        t = self.doc.target(self.kind)
        if t is None:
            return
        pops = t.get(self.pops_path) or []
        pops = [p for p in pops if isinstance(p, dict)]
        keep = self.current_id()
        self._ids = [str(p.get("id")) for p in pops]
        self.table.setRowCount(len(pops))
        for r, p in enumerate(pops):
            pid = str(p.get("id"))
            item = self.table.item(r, 0)
            if item is None:
                item = QTableWidgetItem()
                self.table.setItem(r, 0, item)
            item.setText(pid)
            src = t.provenance((*self.pops_path, Ident(pid), "id"))
            item.setToolTip(f"from {src}" + ("\nper-population sensitivity set" if p.get("sensitivity") else ""))
            if p.get("sensitivity"):
                item.setText(pid + " ✦")
            for c, key in enumerate(COLUMNS, start=1):
                path = (*self.pops_path, Ident(pid), key)
                w = self.table.cellWidget(r, c)
                integer = key == "hits_to_develop"
                if w is None or getattr(w, "_path", None) != path:
                    m = field_meta(Population, key)
                    w = IntSpinBox() if integer else PreciseSpinBox()
                    w.setAccessibleName(HEADERS[c])
                    lo = m.hard_min if m.hard_min is not None else 0
                    if m.exclusive_min:
                        lo += (m.step or 0.001) / 100
                    if key in OPTIONAL:
                        lo = 0.0
                        w.setSpecialValueText("layer")
                    w.setRange(lo, m.hard_max if m.hard_max is not None else 1e6)
                    w.setSingleStep(m.step or 0.01)
                    w.setKeyboardTracking(False)
                    w._path = path  # type: ignore[attr-defined]
                    w.valueChanged.connect(lambda v, pth=path, i=integer, opt=key in OPTIONAL: self._edit(
                        pth, None if opt and v < 1.0 else (int(v) if i else float(v))))
                    self.table.setCellWidget(r, c, w)
                    self.table.setItem(r, c, QTableWidgetItem())  # for a screen reader, which goes through the cells
                w.blockSignals(True)
                v = p.get(key)
                if isinstance(v, (int, float)):
                    w.setValue(v)
                elif key in OPTIONAL:
                    w.setValue(0.0)
                w.blockSignals(False)
                self.table.item(r, c).setData(Qt.ItemDataRole.AccessibleTextRole, f"{HEADERS[c]}: {w.text()}")
                inherited = t.is_inherited(path)
                w.setStyleSheet(theme.QUIET if inherited else "")
                w.setToolTip(f"from {t.provenance(path)}")
        if keep in self._ids:
            self.table.selectRow(self._ids.index(keep))
        elif self._ids:
            self.table.selectRow(0)

    def _edit(self, path: IdPath, value) -> None:
        t = self.doc.target(self.kind)
        if t is not None:
            t.set(path, value, text=f"Set {edit_name(path, HEADERS[COLUMNS.index(path[-1]) + 1])}")

    def _add(self) -> None:
        t = self.doc.target(self.kind)
        lid = self.layer_path[-1].key
        if t is not None:
            t.apply("Add population", lambda loc, par, res: stock_ops.add_population(loc, par, res, lid))

    def _remove(self) -> None:
        t = self.doc.target(self.kind)
        pid = self.current_id()
        lid = self.layer_path[-1].key
        if t is not None and pid is not None:
            t.apply(f"Remove population {pid}", lambda loc, par, res: stock_ops.remove_population(loc, par, lid, pid))
