"""Spectral overview: every emulsion's sensitivity (solid), every filter's
transmittance (dotted), and each emulsion's *effective* sensitivity – its own
× the transmittance of the filters above it – dashed.  A cheap multiply that
makes stack-order consequences visible (allowed in Phase 1)."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from ... import spectral
from ...settings import spectral_grid
from .. import theme
from ..document import Document
from .curve_editor import Plot, in_words
from .layer_stack import DYE_COLOURS


class SpectralOverview(QWidget):
    def __init__(self, doc: Document, kind: str):
        super().__init__()
        self.doc, self.kind = doc, kind
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.plot = Plot(pg.ViewBox())
        self.plot.setMinimumHeight(220)
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.plot.setLabel("bottom", "wavelength", units="nm")
        self.plot.setLabel("left", "sensitivity / transmittance")
        self.plot.setAccessibleName("Spectral sensitivity of the layers")
        self.plot.addLegend(offset=(-5, 5), labelTextSize="8pt")
        g = spectral_grid()
        self.plot.setXRange(g.start_nm, g.end_nm, padding=0)
        lay.addWidget(self.plot)
        self.log_scale = QCheckBox("logarithmic scale, as in datasheets")
        self.log_scale.setToolTip("Log10 of the sensitivity per photon, datasheets use sensitivity per energy, where blue is slightly lower")
        self.log_scale.toggled.connect(self._set_log)
        lay.addWidget(self.log_scale)
        note = QLabel("Solid: layer sensitivity · dashed: with the layers above · dotted: filter transmittance")
        note.setWordWrap(True)
        note.setStyleSheet(theme.QUIET)
        lay.addWidget(note)
        self.curves: dict[str, pg.PlotDataItem] = {}
        self.data: dict[str, np.ndarray] = {}
        self.refresh()

    def _set_log(self, on: bool) -> None:
        self.plot.setLabel("left", "log10 of sensitivity / transmittance" if on else "sensitivity / transmittance")
        self.refresh()
        if on:
            self.plot.setYRange(-3.0, 0.1, padding=0)
        else:
            self.plot.enableAutoRange(axis="y")

    def _y(self, v: np.ndarray) -> np.ndarray:
        """As plotted.  On the log scale nothing is drawn below a ten-thousandth."""
        return np.log10(np.where(v > 1e-4, v, np.nan)) if self.log_scale.isChecked() else v

    def refresh(self) -> None:
        self.plot.clear()
        self.curves.clear()
        self.data.clear()
        t = self.doc.target(self.kind)
        if t is None:
            return
        layers = [lay for lay in (t.get(("layers",)) or []) if isinstance(lay, dict)]
        g = spectral_grid()
        wl = g.wavelengths
        roots = self.doc.library.curve_roots
        eff = spectral.effective_sensitivities(layers, g, roots, bool(t.get(("optics", "light_path"), False)))
        peak = max([float(e["own"].max()) for e in eff.values()] + [1e-9])
        for lay in layers:
            lid = str(lay.get("id"))
            role = lay.get("role")
            if role == "emulsion" and lid in eff:
                colour = DYE_COLOURS.get((lay.get("dye") or {}).get("forms"), DYE_COLOURS["custom"])
                own = eff[lid]["own"] / peak
                e = eff[lid]["effective"] / peak
                self.data[f"{lid}"] = own
                self.data[f"{lid} effective"] = e
                self.curves[lid] = self.plot.plot(wl, self._y(own), connect="finite", pen=pg.mkPen(colour, width=2), name=lid)
                self.curves[f"{lid} effective"] = self.plot.plot(
                    wl, self._y(e), connect="finite", pen=pg.mkPen(colour, width=2, style=Qt.PenStyle.DashLine), name=f"{lid} effective")
            elif role == "filter":
                tr = spectral.evaluate(lay.get("transmittance"), g, roots)
                self.data[f"{lid} T"] = tr
                self.curves[f"{lid} T"] = self.plot.plot(
                    wl, self._y(tr), connect="finite", pen=pg.mkPen("#888", width=1.5, style=Qt.PenStyle.DotLine), name=f"{lid} (T)")
        self.plot.setAccessibleDescription(". ".join(f"{name}: {in_words(wl, v, ' nm')}" for name, v in self.data.items()))
