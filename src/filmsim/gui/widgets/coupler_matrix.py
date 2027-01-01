"""DIR coupler matrix: emulsion layers × emulsion layers (rows = from, cols = to)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...presets import stock_ops
from ...presets.paths import Ident
from .. import theme
from ..document import Document


class CouplerDialog(QDialog):
    def __init__(self, parent, frm: str, to: str, strength: float, spread: float, exists: bool, runs_out_at: float | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"DIR coupler {frm} > {to}")
        self.removed = False
        lay = QFormLayout(self)
        self.strength = QDoubleSpinBox()
        self.strength.setRange(0, 10)
        self.strength.setSingleStep(0.01)
        self.strength.setDecimals(3)
        self.strength.setValue(strength)
        self.spread = QDoubleSpinBox()
        self.spread.setRange(0, 1000)
        self.spread.setSingleStep(0.5)
        self.spread.setValue(spread)
        lay.addRow("strength", self.strength)
        lay.addRow("spread µm", self.spread)
        self.runs_out = QDoubleSpinBox()
        self.runs_out.setRange(0, 10)
        self.runs_out.setSingleStep(0.01)
        self.runs_out.setDecimals(3)
        self.runs_out.setSpecialValueText("never")  # shown at 0
        self.runs_out.setValue(runs_out_at or 0.0)
        self.runs_out.setToolTip("Share of developed grains at which the coupler is mostly used up")
        lay.addRow("runs out at", self.runs_out)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        if exists:
            rm = QPushButton("Remove coupler")
            bb.addButton(rm, QDialogButtonBox.ButtonRole.DestructiveRole)
            rm.clicked.connect(self._remove)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def _remove(self) -> None:
        self.removed = True
        self.accept()


class _Table(QTableWidget):
    def keyPressEvent(self, ev) -> None:  # noqa: N802 - Qt API
        if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.currentRow() >= 0:
            self.cellClicked.emit(self.currentRow(), self.currentColumn())
        else:
            super().keyPressEvent(ev)


class CouplerMatrix(QWidget):
    def __init__(self, doc: Document, kind: str):
        super().__init__()
        self.doc, self.kind = doc, kind
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        info = QLabel("Rows: layer that releases the inhibitor, Columns: layer that is inhibited; click a cell or press Return to edit")
        info.setWordWrap(True)
        info.setStyleSheet(theme.QUIET)
        lay.addWidget(info)
        self.table = _Table()
        self.table.setAccessibleName("Couplers")
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setTabKeyNavigation(False)  # Tab leaves the table, the arrows move in it
        self.table.cellClicked.connect(self._clicked)
        lay.addWidget(self.table)
        self.ids: list[str] = []
        doc.register(kind, ("couplers",), self)
        doc.register(kind, ("couplers", "dir"), self)
        self.refresh()

    def _edges(self) -> dict[tuple[str, str], dict]:
        t = self.doc.target(self.kind)
        edges = (t.get(("couplers", "dir")) if t else None) or []
        return {(e.get("from"), e.get("to")): e for e in edges if isinstance(e, dict)}

    def refresh(self) -> None:
        t = self.doc.target(self.kind)
        if t is None:
            self.table.setRowCount(0)
            return
        layers = t.get(("layers",)) or []
        self.ids = [lay["id"] for lay in layers if isinstance(lay, dict) and lay.get("role") == "emulsion" and isinstance(lay.get("id"), str)]
        n = len(self.ids)
        self.table.setRowCount(n)
        self.table.setColumnCount(n)
        self.table.setHorizontalHeaderLabels([f"→ {i}" for i in self.ids])
        self.table.setVerticalHeaderLabels([f"{i} →" for i in self.ids])
        edges = self._edges()
        for r, a in enumerate(self.ids):
            for c, b in enumerate(self.ids):
                e = edges.get((a, b))
                item = QTableWidgetItem()
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if e is not None:
                    item.setText(f"{e.get('strength', 0):g}\n{e.get('spread_um', 0):g} µm")
                    path = ("couplers", "dir", Ident((a, b)))
                    inherited = t.is_inherited(path)
                    item.setToolTip(f"strength {e.get('strength')}, spread {e.get('spread_um')} µm"
                                    + (f", runs out at {e['runs_out_at']}" if e.get("runs_out_at") else "") + f"\nfrom {t.provenance(path + ('strength',))}")
                    alpha = int(60 + 150 * min(1.0, float(e.get("strength", 0) or 0) / 0.3))
                    item.setBackground(QColor(58, 123, 213, alpha))
                    if inherited:
                        item.setForeground(QColor(130, 130, 130))
                else:
                    item.setText("–")
                self.table.setItem(r, c, item)
        self.table.resizeRowsToContents()

    def _clicked(self, r: int, c: int) -> None:
        t = self.doc.target(self.kind)
        if t is None:
            return
        a, b = self.ids[r], self.ids[c]
        e = self._edges().get((a, b))
        dlg = CouplerDialog(self, a, b, float((e or {}).get("strength", 0.1)), float((e or {}).get("spread_um", 10)), e is not None,
                            (e or {}).get("runs_out_at"))
        if not dlg.exec():
            return
        if dlg.removed:
            t.apply(f"Remove coupler {a} > {b}", lambda loc, par, res: stock_ops.remove_coupler(loc, par, a, b))
        else:
            s, sp = dlg.strength.value(), dlg.spread.value()
            out = dlg.runs_out.value() or None
            t.apply(f"Set coupler {a} > {b}", lambda loc, par, res: stock_ops.set_coupler(loc, par, a, b, s, sp, out))
