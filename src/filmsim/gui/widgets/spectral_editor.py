"""Editor for one SpectralCurve (bands / sampled / edge / neutral / file)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ... import spectral
from ...presets.paths import IdPath
from ...schema.fields import field_meta
from ...schema.models import Band, EdgeCurve, FileCurve, NeutralCurve
from ...settings import spectral_grid
from .. import theme
from ..document import Document
from .curve_editor import in_words, make_plot
from .form import ModelForm, PreciseSpinBox, edit_name, no_preview_label

MODELS = ("bands", "sampled", "edge", "neutral", "file")


def default_curve(model: str, current: dict | None, roots) -> dict:
    grid = spectral_grid()
    vals = spectral.evaluate(current, grid, roots) if current else None
    if model == "bands":  # in the middle of what the curve has now
        peak = round(float(np.average(grid.wavelengths, weights=vals))) if vals is not None and vals.sum() > 0 else 545
        return {"model": "bands", "bands": [{"peak_nm": peak, "fwhm_nm": 60, "gain": 1.0}]}
    if model == "sampled":
        if vals is None or not vals.any():
            vals = spectral.evaluate({"model": "bands", "bands": [{"peak_nm": 545, "fwhm_nm": 60, "gain": 1.0}]}, grid)
        return {"model": "sampled", "start_nm": _n(grid.start_nm), "step_nm": _n(grid.step_nm),
                "values": [round(float(v), 4) for v in vals]}
    if model == "edge":
        return {"model": "edge", "cut_nm": 505, "slope_nm": 12, "pass": "above"}
    if model == "neutral":
        return {"model": "neutral", "value": 1.0}
    return {"model": "file", "path": "curves/my-curve.csv", "column": "value"}


def _n(x: float):
    return int(x) if float(x).is_integer() else x


class SpectralCurveEditor(QWidget):
    def __init__(self, doc: Document, kind: str, path: IdPath, title: str, no_preview: bool = False,
                 y_label: str = "value"):
        super().__init__()
        self.doc, self.kind, self.path = doc, kind, path
        self._updating = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        lab = QLabel(title)
        f = lab.font()
        f.setBold(True)
        lab.setFont(f)
        head.addWidget(lab)
        if no_preview:
            head.addWidget(no_preview_label())
        head.addStretch(1)
        self.prov = QLabel()
        self.prov.setStyleSheet(theme.QUIET)
        head.addWidget(self.prov)
        self.model_combo = QComboBox()
        self.model_combo.setAccessibleName("How the curve is described")
        self.model_combo.setAccessibleDescription("How the curve is described")  # Qt gives the name on Windows only, and there is no label
        self.model_combo.addItems(MODELS)
        self.model_combo.currentTextChanged.connect(self._model_changed)
        head.addWidget(self.model_combo)
        self.reset_btn = QToolButton()
        self.reset_btn.setText("↺")
        self.reset_btn.setToolTip("Reset this curve to the parent's")
        self.reset_btn.setAutoRaise(True)
        self.reset_btn.clicked.connect(lambda: self.target and self.target.reset(self.path, f"Reset {edit_name(path, title)}"))
        head.addWidget(self.reset_btn)
        lay.addLayout(head)

        self.plot, self.vb = make_plot(130)
        self.plot.setLabel("bottom", "nm")
        self.plot.setLabel("left", y_label)
        self.plot.setAccessibleName(f"Curve: {title}")
        g = spectral_grid()
        self.plot.setXRange(g.start_nm, g.end_nm, padding=0)
        self.curve = self.plot.plot([], [], pen=pg.mkPen("#3a7bd5", width=2))
        self.vb.sigDrag.connect(self._draw)
        lay.addWidget(self.plot)

        self.pages = QStackedWidget()
        # bands
        bands = QWidget()
        bl = QVBoxLayout(bands)
        bl.setContentsMargins(0, 0, 0, 0)
        self.band_table = QTableWidget(0, 3)
        self.band_table.setAccessibleName("Bands")
        self.band_table.setHorizontalHeaderLabels(["peak nm", "FWHM nm", "gain"])
        self.band_table.verticalHeader().setVisible(False)
        self.band_table.setMaximumHeight(120)
        self.band_table.horizontalHeader().setStretchLastSection(True)
        bl.addWidget(self.band_table)
        br = QHBoxLayout()
        ab = QPushButton("Add band")
        ab.clicked.connect(self._add_band)
        rb = QPushButton("Remove band")
        rb.clicked.connect(self._remove_band)
        br.addWidget(ab)
        br.addWidget(rb)
        br.addStretch(1)
        bl.addLayout(br)
        self.pages.addWidget(bands)
        # sampled
        s = QLabel("Sampled on the app grid, click and drag on the plot to draw values")
        s.setWordWrap(True)
        s.setStyleSheet(theme.QUIET)
        self.pages.addWidget(s)
        # edge / neutral / file
        self.edge_form = ModelForm(doc, kind, EdgeCurve, path, exclude=("model",))
        self.pages.addWidget(self.edge_form)
        self.neutral_form = ModelForm(doc, kind, NeutralCurve, path, exclude=("model",))
        self.pages.addWidget(self.neutral_form)
        filep = QWidget()
        fl = QVBoxLayout(filep)
        fl.setContentsMargins(0, 0, 0, 0)
        self.file_form = ModelForm(doc, kind, FileCurve, path, exclude=("model",))
        fl.addWidget(self.file_form)
        fr = QHBoxLayout()
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        embed = QPushButton("Embed")
        embed.setToolTip("Inline the referenced CSV as a sampled curve (portable preset)")
        embed.clicked.connect(self._embed)
        fr.addWidget(browse)
        fr.addWidget(embed)
        fr.addStretch(1)
        fl.addLayout(fr)
        self.pages.addWidget(filep)
        lay.addWidget(self.pages)
        doc.register(kind, path, self)
        self.refresh()

    @property
    def target(self):
        return self.doc.target(self.kind)

    @property
    def roots(self):
        return self.doc.library.curve_roots

    def curve_data(self) -> dict:
        t = self.target
        v = t.get(self.path) if t is not None else None
        return v if isinstance(v, dict) else {}

    def refresh(self) -> None:
        t = self.target
        self.setEnabled(t is not None)
        if t is None:
            return
        c = self.curve_data()
        model = c.get("model", "bands")
        self._updating = True
        self.model_combo.blockSignals(True)
        self.model_combo.setCurrentText(model)
        self.model_combo.blockSignals(False)
        self.pages.setCurrentIndex(MODELS.index(model) if model in MODELS else 0)
        g = spectral_grid()
        ys = spectral.evaluate(c, g, self.roots)
        self.curve.setData(g.wavelengths, ys)
        self.plot.setAccessibleDescription(in_words(g.wavelengths, ys, " nm"))
        top = float(ys.max()) if ys.size else 1.0
        self.plot.setYRange(0, max(1.0, top) * 1.08, padding=0)
        self.vb.editing = model == "sampled"
        self.vb.setMouseEnabled(False, False)
        if model == "bands":
            self._fill_bands(c.get("bands") or [])
        for form in (self.edge_form, self.neutral_form, self.file_form):
            form.refresh()
        self._updating = False
        local = t.has_parent and t.is_local(self.path)
        inherited = t.has_parent and not local and not any(t.is_local(self.path + (k,)) for k in c)
        self.prov.setText(f"from {t.provenance(self.path + ('model',))}" if t.has_parent else "")
        self.prov.setStyleSheet(f"{theme.QUIET} font-style: italic;" if inherited else theme.QUIET)
        self.reset_btn.setVisible(bool(t.has_parent and (local or any(t.is_local(self.path + (k,)) for k in c))))

    # ------------------------------------------------------------ bands

    def _fill_bands(self, bands: list) -> None:
        tbl = self.band_table
        tbl.setRowCount(len(bands))
        for i, b in enumerate(bands):
            for j, key in enumerate(("peak_nm", "fwhm_nm", "gain")):
                w = tbl.cellWidget(i, j)
                if not isinstance(w, QDoubleSpinBox):
                    m = field_meta(Band, key)  # sane ranges come from the schema
                    w = PreciseSpinBox()
                    w.setRange(m.hard_min if m.hard_min is not None else 0.0, m.hard_max if m.hard_max is not None else 1e6)
                    w.setSingleStep(m.step or 0.01)
                    w.setAccessibleName(tbl.horizontalHeaderItem(j).text())
                    w.setToolTip(f"{m.description} Range {m.hard_min:g}–{m.hard_max:g}"
                                 + (f" {m.unit}" if m.unit else "") + ".")
                    w.setKeyboardTracking(False)
                    w.valueChanged.connect(self._bands_edited)
                    tbl.setCellWidget(i, j, w)
                w.blockSignals(True)
                w.setValue(float(b.get(key, 0)) if isinstance(b, dict) else 0.0)
                w.blockSignals(False)

    def _read_bands(self) -> list[dict]:
        out = []
        for i in range(self.band_table.rowCount()):
            vals = [self.band_table.cellWidget(i, j).value() for j in range(3)]  # type: ignore[union-attr]
            out.append({"peak_nm": _n(round(vals[0], 1)), "fwhm_nm": _n(round(vals[1], 1)), "gain": round(vals[2], 4)})
        return out

    def _bands_edited(self) -> None:
        if not self._updating and self.target is not None:
            self.target.set(self.path + ("bands",), self._read_bands(), text="Edit bands")

    def _add_band(self) -> None:
        bands = self._read_bands() + [{"peak_nm": 545, "fwhm_nm": 60, "gain": 1.0}]
        self.target.set(self.path + ("bands",), bands, text="Add band", merge=False)  # type: ignore[union-attr]

    def _remove_band(self) -> None:
        bands = self._read_bands()
        row = self.band_table.currentRow()
        if bands:
            del bands[row if 0 <= row < len(bands) else -1]
            self.target.set(self.path + ("bands",), bands, text="Remove band", merge=False)  # type: ignore[union-attr]

    # ------------------------------------------------------------ model / sampled / file

    def _model_changed(self, model: str) -> None:
        if self._updating or self.target is None:
            return
        self.target.set(self.path, default_curve(model, self.curve_data(), self.roots), text=f"Curve model > {model}", merge=False)

    def _draw(self, start, cur, finished) -> None:
        c = self.curve_data()
        if c.get("model") != "sampled":
            return
        g = spectral_grid()
        vals = list(c.get("values") or [])
        if len(vals) != g.count:
            vals = [round(float(v), 4) for v in spectral.evaluate(c, g, self.roots)]
        x0, x1 = sorted((start.x(), cur.x()))
        i0 = int(round((x0 - g.start_nm) / g.step_nm))
        i1 = int(round((x1 - g.start_nm) / g.step_nm))
        y = max(0.0, round(float(cur.y()), 4))
        for i in range(max(0, min(i0, i1)), min(g.count - 1, max(i0, i1)) + 1):
            vals[i] = y
        self.target.set(self.path + ("values",), vals, text="Draw sampled curve")  # type: ignore[union-attr]

    def _browse(self) -> None:
        root = self.doc.library.user_root
        start = str(root.path / "curves") if root else ""
        fn, _ = QFileDialog.getOpenFileName(self, "Curve CSV", start, "CSV (*.csv)")
        if not fn or self.target is None:
            return
        p = Path(fn).resolve()
        inside = next((p.relative_to(r.resolve()).as_posix() for r in map(Path, self.roots) if p.is_relative_to(r.resolve())), None)
        try:
            column, there = self.curve_data().get("column", "value"), spectral.curve_columns(p)
            if column not in there and there:
                column, ok = (there[0], True) if len(there) == 1 else QInputDialog.getItem(self, "Curve CSV", "Column", there, editable=False)
                if not ok:
                    return
            curve = {**self.curve_data(), "model": "file", "path": inside or str(p), "column": column}
            if inside is None:  # the path means nothing on another computer
                curve = spectral.embed_curve(curve, self.roots)
        except spectral.CurveFileError as e:
            QMessageBox.warning(self, "Curve CSV", str(e))
            return
        self.target.set(self.path, curve, text="Set curve file", merge=False)
        if inside is None:
            self.doc.message.emit("The values were copied into the preset, as the file is not in the presets folder")

    def _embed(self) -> None:
        c = self.curve_data()
        try:
            new = spectral.embed_curve(c, self.roots)
        except spectral.CurveFileError as e:
            QMessageBox.warning(self, "Embed curve", str(e))
            return
        self.target.set(self.path, new, text="Embed curve file", merge=False)  # type: ignore[union-attr]

