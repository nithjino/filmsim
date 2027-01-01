"""Point-list curve editor (response target curves, sampled MTF).

Drag a point to move it; double-click to add; right-click a point to delete.
The table below gives exact values.  The whole list is a wholesale array, so
every edit writes the full list to the edit target.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QPointF, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...presets.paths import IdPath
from .. import theme
from ..document import Document
from .form import edit_name

pg.setConfigOptions(antialias=True, background=None, foreground="#888")


class EditViewBox(pg.ViewBox):
    """ViewBox that reports drags/clicks in data coordinates instead of panning."""

    sigDrag = Signal(object, object, bool)  # start QPointF, current QPointF, finished
    sigDoubleClick = Signal(object)
    sigRightClick = Signal(object)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.editing = True
        self.setMouseEnabled(x=False, y=False)
        self.setMenuEnabled(False)

    def mouseDragEvent(self, ev, axis=None):  # noqa: N802
        if self.editing and ev.button() == Qt.MouseButton.LeftButton:
            ev.accept()
            start = self.mapSceneToView(ev.buttonDownScenePos())
            cur = self.mapSceneToView(ev.scenePos())
            self.sigDrag.emit(start, cur, ev.isFinish())
        else:
            super().mouseDragEvent(ev, axis)

    def mouseClickEvent(self, ev):  # noqa: N802
        if not self.editing:
            return super().mouseClickEvent(ev)
        p = self.mapSceneToView(ev.scenePos())
        if ev.button() == Qt.MouseButton.RightButton:
            ev.accept()
            self.sigRightClick.emit(p)
        elif ev.double():
            ev.accept()
            self.sigDoubleClick.emit(p)
        else:
            ev.accept()
            self.sigDrag.emit(p, p, True)

    def pixel_size(self) -> tuple[float, float]:
        px = self.viewPixelSize()
        return float(px[0]), float(px[1])


class Plot(pg.PlotWidget):
    """The numbers and names of the axes have the colour of the other quiet text, in both themes."""

    def __init__(self, view: pg.ViewBox):
        super().__init__(viewBox=view)
        self._colour_text()

    def changeEvent(self, ev) -> None:  # noqa: N802
        super().changeEvent(ev)
        if ev.type() == QEvent.Type.PaletteChange and self.plotItem is not None:  # not while it is being made
            self._colour_text()

    def _colour_text(self) -> None:
        for side in ("left", "bottom"):
            self.getAxis(side).setTextPen(self.palette().placeholderText().color())


def make_plot(height: int = 160, editing: bool = True) -> tuple[pg.PlotWidget, EditViewBox]:
    vb = EditViewBox()
    vb.editing = editing
    pw = Plot(vb)
    pw.setMinimumHeight(height)
    pw.setMaximumHeight(int(height * 1.6))
    pw.showGrid(x=True, y=True, alpha=0.2)
    pw.getPlotItem().hideButtons()
    return pw, vb


def in_words(xs, ys, unit: str = "") -> str:
    """A curve for a screen reader."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    xs, ys = xs[np.isfinite(ys)], ys[np.isfinite(ys)]
    if not len(ys):
        return "No curve"
    top = ys.max()
    upper = xs[ys >= top / 2] if top > 0 else xs
    return f"Highest {top:.3g} at {xs[ys.argmax()]:.4g}{unit}, at least half of that from {upper[0]:.4g} to {upper[-1]:.4g}{unit}"


class PointsEditor(QWidget):
    """Edits a list of [x, y] points at ``path`` (must increase in x)."""

    edited = Signal()

    def __init__(
        self,
        doc: Document,
        kind: str,
        path: IdPath,
        x_label: str,
        y_label: str,
        x_range: tuple[float, float],
        y_range: tuple[float, float],
        overlays: Callable[[], list[tuple[np.ndarray, np.ndarray, str]]] | None = None,
        shift: Callable[[], float] | None = None,  # added to the stored x where they are shown
    ):
        super().__init__()
        self.doc, self.kind, self.path = doc, kind, path
        self.x_range, self.y_range = x_range, y_range
        self.overlays = overlays
        self.shift = shift
        self._shift = 0.0
        self._drag_index: int | None = None
        self._pts: list[list[float]] = []
        self._updating = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.plot, self.vb = make_plot()
        self.plot.setLabel("bottom", x_label)
        self.plot.setLabel("left", y_label)
        self.plot.setAccessibleName(f"Curve of {y_label} by {x_label}, its points are in the table below")
        self.plot.setXRange(*x_range, padding=0.02)
        self.plot.setYRange(*y_range, padding=0.05)
        self.overlay_items: list[pg.PlotDataItem] = []
        self.line = self.plot.plot([], [], pen=pg.mkPen("#3a7bd5", width=2))
        self.scatter = pg.ScatterPlotItem(size=9, brush=pg.mkBrush("#3a7bd5"), pen=pg.mkPen("w"))
        self.plot.addItem(self.scatter)
        lay.addWidget(self.plot)
        hint = QLabel("drag points | double-click to add | right click to delete")
        hint.setStyleSheet(f"{theme.QUIET} font-size: 9pt;")
        row = QHBoxLayout()
        row.addWidget(hint)
        row.addStretch(1)
        self.reset_btn = QToolButton()
        self.reset_btn.setText("↺ reset to parent")
        self.reset_btn.setAutoRaise(True)
        self.reset_btn.clicked.connect(self._reset)
        row.addWidget(self.reset_btn)
        lay.addLayout(row)
        self.table = QTableWidget(0, 2)
        self.table.setAccessibleName("Points of the curve")
        self.table.setHorizontalHeaderLabels([x_label, y_label])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setMaximumHeight(130)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self._table_edited)
        lay.addWidget(self.table)
        btns = QHBoxLayout()
        add = QPushButton("Add point")
        add.clicked.connect(self._add_after_selection)
        rm = QPushButton("Remove point")
        rm.clicked.connect(self._remove_selected)
        btns.addWidget(add)
        btns.addWidget(rm)
        btns.addStretch(1)
        lay.addLayout(btns)
        self.vb.sigDrag.connect(self._on_drag)
        self.vb.sigDoubleClick.connect(self._on_double)
        self.vb.sigRightClick.connect(self._on_right)
        doc.register(kind, path, self)
        self.refresh()

    # ------------------------------------------------------------ data

    def points(self) -> list[list[float]]:
        t = self.doc.target(self.kind)
        v = t.get(self.path) if t is not None else None
        try:
            return [[float(p[0]) + self._shift, float(p[1])] for p in (v or [])]
        except (TypeError, ValueError, IndexError):
            return []

    def _commit(self, pts: list[list[float]], merge: bool = True) -> None:
        t = self.doc.target(self.kind)
        if t is None:
            return
        clean = [[_r(x - self._shift), max(_r(y), 0.0)] for x, y in pts]  # densities and responses, which have no negative values
        t.set(self.path, clean, text="Edit curve points", merge=merge)
        self.edited.emit()

    def refresh(self) -> None:
        t = self.doc.target(self.kind)
        self._shift = self.shift() if self.shift is not None else 0.0
        self._pts = self.points()
        xs = [p[0] for p in self._pts]
        ys = [p[1] for p in self._pts]
        self.line.setData(xs, ys)
        self.scatter.setData(xs, ys)
        self.plot.setAccessibleDescription(in_words(xs, ys))
        for it in self.overlay_items:
            self.plot.removeItem(it)
        self.overlay_items.clear()
        if self.overlays is not None:
            for x, y, name in self.overlays():
                it = self.plot.plot(x, y, pen=pg.mkPen("#999", width=1.5, style=Qt.PenStyle.DashLine), name=name)
                self.overlay_items.append(it)
        self._updating = True
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._pts))
        for i, (x, y) in enumerate(self._pts):
            for j, v in enumerate((x, y)):
                item = self.table.item(i, j)
                if item is None:
                    item = QTableWidgetItem()
                    self.table.setItem(i, j, item)
                item.setText(f"{v:g}")
        self.table.blockSignals(False)
        self._updating = False
        local = t is not None and t.has_parent and t.is_local(self.path)
        self.reset_btn.setVisible(bool(local))
        if t is not None:
            self.setToolTip(f"from {t.provenance(self.path)}")

    def _reset(self) -> None:
        t = self.doc.target(self.kind)
        if t is not None:
            t.reset(self.path, f"Reset {edit_name(self.path, 'curve points')}")

    # ------------------------------------------------------------ interaction

    def _nearest(self, p: QPointF) -> int | None:
        if not self._pts:
            return None
        sx, sy = self.vb.pixel_size()
        best, bi = 1e18, None
        for i, (x, y) in enumerate(self._pts):
            d = ((x - p.x()) / max(sx, 1e-12)) ** 2 + ((y - p.y()) / max(sy, 1e-12)) ** 2
            if d < best:
                best, bi = d, i
        return bi if best <= 12**2 else None

    def _on_drag(self, start: QPointF, cur: QPointF, finished: bool) -> None:
        if self._drag_index is None:
            self._drag_index = self._nearest(start)
        i = self._drag_index
        if i is not None and i < len(self._pts):  # an undo may have taken the point away
            pts = [list(p) for p in self._pts]
            lo = pts[i - 1][0] + 1e-3 if i > 0 else self.x_range[0] - 10
            hi = pts[i + 1][0] - 1e-3 if i + 1 < len(pts) else self.x_range[1] + 10
            pts[i] = [min(max(cur.x(), lo), hi), cur.y()]
            self._commit(pts, merge=True)
        if finished:
            self._drag_index = None

    def _on_double(self, p: QPointF) -> None:
        pts = sorted([*self._pts, [p.x(), p.y()]], key=lambda q: q[0])
        self._commit(pts, merge=False)

    def _on_right(self, p: QPointF) -> None:
        i = self._nearest(p)
        if i is not None:
            pts = [q for j, q in enumerate(self._pts) if j != i]
            self._commit(pts, merge=False)

    def _table_edited(self, item: QTableWidgetItem) -> None:
        if self._updating:
            return
        try:
            v = float(item.text().strip().replace(",", "."))
        except ValueError:
            v = math.nan
        if not math.isfinite(v):
            self.refresh()
            return
        pts = [list(p) for p in self._pts]
        pts[item.row()][item.column()] = v
        self._commit(pts, merge=False)

    def _add_after_selection(self) -> None:
        pts = [list(p) for p in self._pts]
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not pts:
            pts = [[self.x_range[0], self.y_range[0]]]
        else:
            i = rows[-1] if rows else len(pts) - 1
            if i + 1 < len(pts):
                new = [(pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2]
            else:
                new = [pts[i][0] + 0.5 * (self.x_range[1] - self.x_range[0]) / 10, pts[i][1]]
            pts.insert(i + 1, new)
        self._commit(pts, merge=False)

    def _remove_selected(self) -> None:
        rows = {i.row() for i in self.table.selectedIndexes()}
        if not rows and self._pts:
            rows = {len(self._pts) - 1}
        self._commit([p for j, p in enumerate(self._pts) if j not in rows], merge=False)


def _r(v: float) -> float:
    return float(f"{v:.4g}") if abs(v) < 1e4 else round(v, 2)
