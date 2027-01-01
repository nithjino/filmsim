"""Cross-section view of a stock's layers.

Bands are drawn proportional to thickness (with a minimum height), light
enters from the top, the base sits at the bottom.  Click, or Up and Down,
selects; drag reorders.  Each band shows a colour chip for its dye (emulsions) or its
transmitted colour (filters), plus a chip for peak sensitivity.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ... import spectral
from ...settings import spectral_grid

DYE_COLOURS = {
    "yellow": QColor(235, 205, 40),
    "magenta": QColor(205, 40, 150),
    "cyan": QColor(30, 175, 210),
    "silver": QColor(90, 90, 90),
    "custom": QColor(150, 120, 200),
}


def layer_colours(layer: dict, eff: dict, roots) -> tuple[QColor, QColor | None]:
    """(main chip colour, peak-sensitivity chip colour)."""
    role = layer.get("role")
    if role == "emulsion":
        forms = (layer.get("dye") or {}).get("forms")
        main = DYE_COLOURS.get(forms, QColor(150, 150, 150))
        e = eff.get(layer.get("id"))
        pk = spectral.peak_nm(e["own"]) if e is not None else None
        return main, QColor(*spectral.wavelength_rgb(pk)) if pk is not None else None
    if role == "filter":
        g = spectral_grid()
        t = np.clip(spectral.evaluate(layer.get("transmittance"), g, roots), 0, 1)
        wl = g.wavelengths
        rgb = []
        for lo, hi in ((580, 700), (490, 580), (400, 490)):
            m = (wl >= lo) & (wl < hi)
            rgb.append(float(t[m].mean()) if m.any() else 0.0)
        return QColor(*(int(40 + 200 * c) for c in rgb)), None
    return QColor(200, 200, 200), None


class LayerStackWidget(QWidget):
    selected = Signal(str)
    moved = Signal(str, int)  # layer id, new index

    MIN_BAND = 26
    PX_PER_UM = 9.0
    TOP = 26
    BASE_H = 30

    def __init__(self) -> None:
        super().__init__()
        self.layers: list[dict] = []
        self.colours: list[tuple[QColor, QColor | None]] = []
        self.current: str | None = None
        self._press: QPointF | None = None
        self._drag_id: str | None = None
        self._drop_index: int | None = None
        self.base_label = "base"
        self.setMinimumHeight(160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Layers")

    def set_layers(self, layers: list[dict], roots=()) -> None:
        self.layers = [lay for lay in layers if isinstance(lay, dict)]
        eff = spectral.effective_sensitivities(self.layers, spectral_grid(), roots)
        self.colours = [layer_colours(lay, eff, roots) for lay in self.layers]
        ids = [lay.get("id") for lay in self.layers]
        if self.current not in ids:
            self.current = ids[0] if ids else None
        self.setMinimumHeight(int(self._total_height()) + 8)
        self._describe()
        self.update()

    def ids(self) -> list[str]:
        return [str(lay.get("id")) for lay in self.layers]

    def select(self, lid: str | None, emit: bool = True) -> None:
        if lid != self.current:
            self.current = lid
            self._describe()
            self.update()
            if emit and lid is not None:
                self.selected.emit(lid)

    def _describe(self) -> None:
        """Tell screen readers which layer is selected."""
        self.setAccessibleDescription(next((f"{lay.get('id')}, {lay.get('role')}, {lay.get('label') or ''}" for lay in self.layers
                                            if lay.get("id") == self.current), ""))

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(ev.key())
        ids = self.ids()
        if step is None or self.current not in ids:
            super().keyPressEvent(ev)
            return
        self.select(ids[min(max(ids.index(self.current) + step, 0), len(ids) - 1)])

    # ------------------------------------------------------------ geometry

    def middle_of(self, lid: str) -> QPoint:
        return self._rects()[self.ids().index(lid)].center().toPoint()

    def _band_heights(self) -> list[float]:
        out = []
        for lay in self.layers:
            try:
                t = float(lay.get("thickness_um", 1.0))
            except (TypeError, ValueError):
                t = 1.0
            out.append(max(self.MIN_BAND, t * self.PX_PER_UM))
        return out

    def _total_height(self) -> float:
        return self.TOP + sum(self._band_heights()) + self.BASE_H + 4

    def _rects(self) -> list[QRectF]:
        y = float(self.TOP)
        out = []
        w = self.width() - 8
        for h in self._band_heights():
            out.append(QRectF(4, y, w, h))
            y += h
        return out

    def _index_at(self, y: float) -> int | None:
        for i, r in enumerate(self._rects()):
            if r.top() <= y < r.bottom():
                return i
        return None

    def _drop_at(self, y: float) -> int:
        rects = self._rects()
        for i, r in enumerate(rects):
            if y < r.center().y():
                return i
        return len(rects)

    # ------------------------------------------------------------ painting

    def paintEvent(self, ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        fg = pal.color(pal.ColorRole.WindowText)
        # light arrow
        p.setPen(QPen(fg, 1))
        x = self.width() / 2
        p.drawLine(QPointF(x, 3), QPointF(x, self.TOP - 6))
        p.setBrush(QBrush(fg))
        p.drawPolygon(QPolygonF([QPointF(x - 4, self.TOP - 10), QPointF(x + 4, self.TOP - 10), QPointF(x, self.TOP - 4)]))
        p.drawText(QRectF(x + 8, 0, 200, self.TOP - 4), Qt.AlignmentFlag.AlignVCenter, "light")
        rects = self._rects()
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() - 1))
        for i, (lay, r) in enumerate(zip(self.layers, rects, strict=False)):
            main, peak = self.colours[i] if i < len(self.colours) else (QColor(200, 200, 200), None)
            role = lay.get("role")
            bg = QColor(main)
            bg.setAlpha(70 if role == "emulsion" else 55)
            p.setPen(QPen(pal.color(pal.ColorRole.Mid), 1))
            p.setBrush(QBrush(bg))
            if role == "interlayer":
                p.setBrush(QBrush(bg, Qt.BrushStyle.Dense6Pattern))
            p.drawRect(r)
            # chips
            chip = QRectF(r.left() + 6, r.center().y() - 7, 14, 14)
            p.setBrush(QBrush(main))
            p.setPen(QPen(QColor(0, 0, 0, 120), 1))
            p.drawRoundedRect(chip, 3, 3)
            if peak is not None:
                chip2 = QRectF(chip.right() + 4, chip.top(), 14, 14)
                p.setBrush(QBrush(peak))
                p.drawEllipse(chip2)
            p.setPen(QPen(fg))
            txt = f"{lay.get('id')} · {role}"
            label = lay.get("label") or ""
            p.drawText(r.adjusted(44, 0, -60, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       f"{txt}   {label}" if r.height() < 40 else f"{txt}\n{label}")
            p.setFont(small)
            p.drawText(r.adjusted(0, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       f"{lay.get('thickness_um', '?')} µm")
            p.setFont(self.font())
            if lay.get("id") == self.current:
                p.setPen(QPen(pal.color(pal.ColorRole.Accent), 4 if self.hasFocus() else 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(r.adjusted(1, 1, -1, -1))
        # base
        y = rects[-1].bottom() if rects else float(self.TOP)
        base = QRectF(4, y, self.width() - 8, self.BASE_H)
        p.setPen(QPen(pal.color(pal.ColorRole.Mid), 1))
        p.setBrush(QBrush(pal.color(pal.ColorRole.Mid), Qt.BrushStyle.BDiagPattern))
        p.drawRect(base)
        p.setPen(QPen(fg))
        p.drawText(base, Qt.AlignmentFlag.AlignCenter, self.base_label)
        # drop indicator
        if self._drag_id is not None and self._drop_index is not None:
            yy = rects[self._drop_index].top() if self._drop_index < len(rects) else y
            p.setPen(QPen(pal.color(pal.ColorRole.Accent), 3))
            p.drawLine(QPointF(4, yy), QPointF(self.width() - 4, yy))
        p.end()

    # ------------------------------------------------------------ mouse

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.MouseButton.LeftButton:
            i = self._index_at(ev.position().y())
            if i is not None:
                self._press = ev.position()
                self.select(self.layers[i].get("id"))

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if self._press is None:
            return
        if self._drag_id is None and (ev.position() - self._press).manhattanLength() > 6:
            i = self._index_at(self._press.y())
            self._drag_id = self.layers[i].get("id") if i is not None else None
        if self._drag_id is not None:
            self._drop_index = self._drop_at(ev.position().y())
            self.update()

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        ids = self.ids()
        if self._drag_id in ids and self._drop_index is not None:  # an undo may have taken the layer away
            old = ids.index(self._drag_id)
            new = self._drop_index - (1 if self._drop_index > old else 0)
            if new != old:
                self.moved.emit(self._drag_id, new)
        self._press = None
        self._drag_id = None
        self._drop_index = None
        self.update()
