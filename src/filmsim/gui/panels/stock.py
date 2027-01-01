"""Stock inspector: layer stack, layer editor, spectral overview, couplers, base."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSplitter,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...presets import stock_ops
from ...presets.groups import is_paper
from ...presets.paths import Ident, IdPath
from ...render.estimate import daylight_shift, estimate_curve
from ...schema.models import (
    Clumping,
    ColourScreen,
    DerivedHalation,
    Dye,
    EmulsionLayer,
    ExplicitHalation,
    Film,
    FilmBase,
    FilterLayer,
    Grain,
    InterlayerLayer,
    MaskingCoupler,
    MatrixProfile,
    Optics,
    PlateProfile,
    Sensitivity,
    Stock,
)
from .. import theme
from ..document import Document
from ..widgets.coupler_matrix import CouplerMatrix
from ..widgets.curve_editor import PointsEditor
from ..widgets.film_format import FilmFormatEditor
from ..widgets.form import (
    FieldEditor,
    ModelForm,
    choice_label,
    edit_name,
    field_label,
    section_label,
)
from ..widgets.layer_stack import LayerStackWidget
from ..widgets.population_table import PopulationTable
from ..widgets.spectral_editor import SpectralCurveEditor
from ..widgets.spectral_overview import SpectralOverview
from ..widgets.variation import VariationRow
from .common import RefCombo, refresh_tree, scrolled

DEFAULT_MTF = [[2, 1.02], [10, 0.95], [20, 0.8], [40, 0.5], [80, 0.2]]


def _group(title: str, *widgets: QWidget) -> QGroupBox:
    box = QGroupBox(title)
    lay = QVBoxLayout(box)
    lay.setContentsMargins(6, 4, 6, 6)
    for w in widgets:
        lay.addWidget(w)
    return box


class ModeSwitch(QWidget):
    """Combo that switches a discriminated union object at ``path``."""

    def __init__(self, doc: Document, kind: str, path: IdPath, label: str, options: dict[str, callable]):
        super().__init__()
        self.doc, self.kind, self.path, self.options = doc, kind, path, options
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lab = QLabel(label)
        lab.setFixedWidth(150)
        lay.addWidget(lab)
        self.combo = QComboBox()
        self.combo.setAccessibleName(label)
        lab.setBuddy(self.combo)  # as in FieldEditor
        self.combo.addItems(list(options))
        self.combo.currentTextChanged.connect(self._changed)
        lay.addWidget(self.combo, 1)
        self.reset_btn = QToolButton()
        self.reset_btn.setText("↺")
        self.reset_btn.setAutoRaise(True)
        self.reset_btn.setToolTip("Reset to parent")
        self.reset_btn.clicked.connect(lambda: self.doc.target(self.kind).reset(self.path, f"Reset {self._name()}"))
        lay.addWidget(self.reset_btn)
        doc.register(kind, path, self)

    def _name(self) -> str:
        return edit_name(self.path, field_label(self.path[-1]))

    def mode(self) -> str | None:
        t = self.doc.target(self.kind)
        v = t.get(self.path) if t else None
        return v.get("mode") if isinstance(v, dict) else "none" if "none" in self.options else None

    def refresh(self) -> None:
        t = self.doc.target(self.kind)
        self.combo.blockSignals(True)
        self.combo.setCurrentText(self.mode() or "")
        self.combo.blockSignals(False)
        if t is not None:
            self.reset_btn.setVisible(t.has_parent and t.is_local(self.path))
            self.setToolTip(f"from {t.provenance(self.path + ('mode',))}")

    def _changed(self, mode: str) -> None:
        t = self.doc.target(self.kind)
        if t is None or mode == self.mode():
            return
        t.set(self.path, self.options[mode](), text=f"{self._name()}: {choice_label(mode)}", merge=False)


class LayerEditor(QWidget):
    """Editor for the selected layer; rebuilt when the layer or its role changes."""

    def __init__(self, doc: Document, panel: StockPanel):
        super().__init__()
        self.doc = doc
        self.panel = panel
        self.key = None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.body: QWidget | None = None
        self.extra: list = []  # widgets needing refresh that refresh_tree can't see

    @property
    def kind(self) -> str:
        return self.panel.kind

    def sync(self, lid: str | None) -> None:
        t = self.doc.target(self.kind)
        layer = t.get(("layers", Ident(lid))) if (t and lid) else None
        role = layer.get("role") if isinstance(layer, dict) else None
        key = (self.kind, t.mode if t else None, t.preset_id if t else None, lid, role)
        if key != self.key:
            self.key = key
            self._build(lid, role)
        self.refresh()

    def _build(self, lid: str | None, role: str | None) -> None:
        if self.body is not None:
            self.lay.removeWidget(self.body)
            self.body.hide()
            self.body.setParent(None)
            self.body.deleteLater()
        self.extra = []
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        if lid is None or role is None:
            bl.addWidget(QLabel("Select a layer:"))
        else:
            lp: IdPath = ("layers", Ident(lid))
            k = self.kind
            if role == "emulsion":
                bl.addWidget(_group("Layer", ModelForm(self.doc, k, EmulsionLayer, lp, include=("label", "thickness_um", "absorptance"))))
                sens = QWidget()
                sl = QVBoxLayout(sens)
                sl.setContentsMargins(0, 0, 0, 0)
                sl.addWidget(FieldEditor(self.doc, k, (*lp, "sensitivity", "native_blue"), Sensitivity, "native_blue"))
                sl.addWidget(SpectralCurveEditor(self.doc, k, (*lp, "sensitivity", "sensitised"), "Sensitised response", y_label="rel."))
                bl.addWidget(_group("Spectral sensitivity", sens))
                grain = QWidget()
                gl = QVBoxLayout(grain)
                gl.setContentsMargins(0, 0, 0, 0)
                gl.addWidget(ModelForm(self.doc, k, Grain, (*lp, "grain"), include=("shape", "aspect_ratio", "fog_probability")))
                gl.addWidget(section_label("Grain populations"))
                self.pops = PopulationTable(self.doc, k, lp)
                gl.addWidget(self.pops)
                self.pop_sens = PopulationSensitivity(self.doc, k, lp)
                self.pops.current_changed.connect(self.pop_sens.set_population)
                gl.addWidget(self.pop_sens)
                gl.addWidget(ClumpingEditor(self.doc, k, lp))
                bl.addWidget(_group("Grain", grain))
                self.response = ResponseEditor(self.doc, k, lp)
                bl.addWidget(_group("Response (characteristic curve)", self.response))
                bl.addWidget(_group("Dye", DyeEditor(self.doc, k, lp)))
                mtf = QWidget()
                ml = QVBoxLayout(mtf)
                ml.setContentsMargins(0, 0, 0, 0)
                ms = ModeSwitch(self.doc, k, (*lp, "mtf"), "mode", {
                    "derived": lambda: {"mode": "derived"},
                    "sampled": lambda: {"mode": "sampled", "points": [list(p) for p in DEFAULT_MTF]},
                })
                ml.addWidget(ms)
                self.mtf_points = PointsEditor(self.doc, k, (*lp, "mtf", "points"), "cycles/mm", "response", (0, 100), (0, 1.2))
                ml.addWidget(self.mtf_points)
                self.mtf_switch = ms
                bl.addWidget(_group("MTF (switched on above the layers)", mtf))
            elif role == "filter":
                bl.addWidget(_group("Filter", ModelForm(self.doc, k, FilterLayer, lp, include=("label", "thickness_um", "removed_in_processing"))))
                bl.addWidget(SpectralCurveEditor(self.doc, k, (*lp, "transmittance"), "Transmittance", y_label="T"))
            else:
                bl.addWidget(_group("Interlayer", ModelForm(self.doc, k, InterlayerLayer, lp, include=("label", "thickness_um"))))
                bl.addWidget(QLabel("Spacer: makes the layers below softer when MTF is derived"))
        bl.addStretch(1)
        self.body = body
        self.lay.addWidget(body)

    def refresh(self) -> None:
        if self.body is None:
            return
        refresh_tree(self.body)
        for w in self.body.findChildren(QWidget):
            if type(w).__name__ in ("ModeSwitch", "ResponseEditor", "DyeEditor", "PopulationSensitivity", "ClumpingEditor"):
                w.refresh()
        if hasattr(self, "mtf_switch") and self.key and self.key[-1] == "emulsion":
            try:
                self.mtf_points.setVisible(self.mtf_switch.mode() == "sampled")
            except RuntimeError:
                pass


class ResponseEditor(QWidget):
    def __init__(self, doc: Document, kind: str, lp: IdPath):
        super().__init__()
        self.doc, self.kind, self.lp = doc, kind, lp
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.switch = ModeSwitch(doc, kind, (*lp, "response"), "mode", {
            "emergent": lambda: {"mode": "emergent"},
            "target": self._target_from_estimate,
        })
        lay.addWidget(self.switch)
        self.points = PointsEditor(doc, kind, (*lp, "response", "points"), "log₁₀ H (lux·s)", "density",
                                   (-4.5, 1.0), (0, 3.5), overlays=self._overlays, shift=self._shift)
        lay.addWidget(self.points)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(theme.QUIET)
        lay.addWidget(self.note)

    def _layer(self) -> dict:
        t = self.doc.target(self.kind)
        v = t.get(self.lp) if t else None
        return v if isinstance(v, dict) else {}

    def _estimate(self):
        t = self.doc.target(self.kind)
        process = str(t.get(("process_type",)) if t else "")
        return estimate_curve(self._layer(), reversal=process.endswith("_reversal"),
                              stock=t.data if t else None, roots=self.doc.library.curve_roots)

    def _overlays(self):
        x, d = self._estimate()
        return [(x + self._shift(), d, "estimate")]

    def _shift(self) -> float:
        """Old curves keep their exposures in daylight, and are shown in the film's own light."""
        t = self.doc.target(self.kind)
        return daylight_shift(self._layer(), t.data, self.doc.library.curve_roots) if t else 0.0

    def _target_from_estimate(self) -> dict:
        x, d = self._estimate()
        xs = np.linspace(x[0] + 0.5, x[-1] - 0.5, 7)
        ys = np.interp(xs, x, d)
        return {"mode": "target", "light": "balanced", "points": [[round(float(a), 2), round(float(b), 3)] for a, b in zip(xs, ys, strict=True)]}

    def refresh(self) -> None:
        self.switch.refresh()
        mode = self.switch.mode()
        self.points.setEnabled(mode == "target")
        self.points.table.setVisible(mode == "target")
        self.points.refresh()
        self.note.setText(
            "Dashed: this layer behind the ones above it, without couplers\n"
            + ("Emergent mode: the curve comes from the grains"
               if mode != "target"
               else "Target mode: grains are fitted to these points")
        )


class ClumpingEditor(QWidget):
    """Optional grain clumping: texture at the clump scale, fixed on the film."""

    DEFAULT = {"radius_um": 1.25, "grains_per_clump": 45, "fraction": 0.1}

    def __init__(self, doc: Document, kind: str, lp: IdPath):
        super().__init__()
        self.doc, self.kind, self.lp = doc, kind, lp
        path = (*lp, "grain", "clumping")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        self.cb = QCheckBox("Grain clumping")
        self.cb.setToolTip("Gathers some of the grains into clumps. Maximum density stays the same")
        self.cb.toggled.connect(self._toggle)
        lay.addWidget(self.cb)
        self.form = QWidget()
        fl = QVBoxLayout(self.form)
        fl.setContentsMargins(12, 0, 0, 0)
        fl.addWidget(ModelForm(doc, kind, Clumping, path))
        lay.addWidget(self.form)
        doc.register(kind, path, self.cb)
        self.refresh()

    def refresh(self) -> None:
        t = self.doc.target(self.kind)
        v = t.get((*self.lp, "grain", "clumping")) if t else None
        self.cb.blockSignals(True)
        self.cb.setChecked(isinstance(v, dict))
        self.cb.blockSignals(False)
        self.form.setVisible(isinstance(v, dict))

    def _toggle(self, on: bool) -> None:
        t = self.doc.target(self.kind)
        if t is None:
            return
        t.set((*self.lp, "grain", "clumping"), dict(self.DEFAULT) if on else None, text="Toggle grain clumping", merge=False)


class DyeEditor(QWidget):
    def __init__(self, doc: Document, kind: str, lp: IdPath):
        super().__init__()
        self.doc, self.kind, self.lp = doc, kind, lp
        dp = (*lp, "dye")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(ModelForm(doc, kind, Dye, dp, include=("forms", "max_density", "grain_transmittance", "cloud_radius_um")))
        lay.addWidget(SpectralCurveEditor(doc, kind, (*dp, "spectral_density"), "Dye spectral density", y_label="D"))
        self.mask_cb = QCheckBox("Masking coupler (orange mask)")
        self.mask_cb.toggled.connect(self._toggle)
        lay.addWidget(self.mask_cb)
        self.mask = QWidget()
        mlay = QVBoxLayout(self.mask)
        mlay.setContentsMargins(12, 0, 0, 0)
        mlay.addWidget(FieldEditor(doc, kind, (*dp, "masking_coupler", "density"), MaskingCoupler, "density"))
        mlay.addWidget(SpectralCurveEditor(doc, kind, (*dp, "masking_coupler", "spectral_density"), "Mask spectral density", y_label="D"))
        lay.addWidget(self.mask)
        doc.register(kind, (*dp, "masking_coupler"), self.mask_cb)

    def refresh(self) -> None:
        t = self.doc.target(self.kind)
        mc = t.get((*self.lp, "dye", "masking_coupler")) if t else None
        self.mask_cb.blockSignals(True)
        self.mask_cb.setChecked(isinstance(mc, dict))
        self.mask_cb.blockSignals(False)
        self.mask.setVisible(isinstance(mc, dict))

    def _toggle(self, on: bool) -> None:
        t = self.doc.target(self.kind)
        if t is None:
            return
        v = {"spectral_density": {"model": "bands", "bands": [{"peak_nm": 445, "fwhm_nm": 60, "gain": 1.0}]}, "density": 0.3} if on else None
        t.set((*self.lp, "dye", "masking_coupler"), v, text="Toggle masking coupler", merge=False)


class PopulationSensitivity(QWidget):
    """Optional per-population sensitivity (mixed emulsions, VC paper)."""

    def __init__(self, doc: Document, kind: str, lp: IdPath):
        super().__init__()
        self.doc, self.kind, self.lp = doc, kind, lp
        self.pid: str | None = None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.cb = QCheckBox()
        self.cb.toggled.connect(self._toggle)
        self.lay.addWidget(self.cb)
        self.inner: QWidget | None = None

    def _path(self) -> IdPath:
        return (*self.lp, "grain", "populations", Ident(self.pid), "sensitivity")

    def set_population(self, pid: str) -> None:
        if pid == self.pid:
            return
        self.pid = pid
        if self.inner is not None:
            self.lay.removeWidget(self.inner)
            self.inner.hide()
            self.inner.setParent(None)
            self.inner.deleteLater()
        self.inner = QWidget()
        il = QVBoxLayout(self.inner)
        il.setContentsMargins(12, 0, 0, 0)
        il.addWidget(FieldEditor(self.doc, self.kind, (*self._path(), "native_blue"), Sensitivity, "native_blue"))
        il.addWidget(SpectralCurveEditor(self.doc, self.kind, (*self._path(), "sensitised"), f"Population {pid} sensitised response"))
        self.lay.addWidget(self.inner)
        self.refresh()

    def refresh(self) -> None:
        t = self.doc.target(self.kind)
        if t is None or self.pid is None:
            self.setVisible(False)
            return
        self.setVisible(True)
        v = t.get(self._path())
        self.cb.blockSignals(True)
        self.cb.setText(f"Population '{self.pid}' has its own spectral sensitivity")
        self.cb.setChecked(isinstance(v, dict))
        self.cb.blockSignals(False)
        if self.inner is not None:
            self.inner.setVisible(isinstance(v, dict))
            if isinstance(v, dict):
                refresh_tree(self.inner)

    def _toggle(self, on: bool) -> None:
        t = self.doc.target(self.kind)
        if t is None or self.pid is None:
            return
        layer_sens = t.get((*self.lp, "sensitivity")) if on else None
        t.set(self._path(), layer_sens if on else None, text="Toggle population sensitivity", merge=False)


class BaseEditor(QWidget):
    def __init__(self, doc: Document, kind: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.doc, self.kind = doc, kind
        lay.addWidget(ModelForm(doc, kind, FilmBase, ("base",), exclude=("halation",)))
        self.switch = ModeSwitch(doc, kind, ("base", "halation"), "halation mode", {
            "derived": lambda: {"mode": "derived", "back_reflectance": 0.04},
            "explicit": lambda: {"mode": "explicit", "strength": 0.05, "spread_um": 200},
        })
        lay.addWidget(FieldEditor(doc, kind, ("optics", "light_path"), Optics, "light_path", "accurate light path"))
        lay.addWidget(FieldEditor(doc, kind, ("optics", "through_base"), Optics, "through_base", "exposed through the base (redscale)"))
        lay.addWidget(FieldEditor(doc, kind, ("optics", "halation"), Optics, "halation", "halation on"))
        lay.addWidget(self.switch)
        self.derived = ModelForm(doc, kind, DerivedHalation, ("base", "halation"), exclude=("mode",))
        self.explicit = ModelForm(doc, kind, ExplicitHalation, ("base", "halation"), exclude=("mode",))
        lay.addWidget(self.derived)
        lay.addWidget(self.explicit)
        self.profile = ModeSwitch(doc, kind, ("scan_profile",), "scan profile", {
            "none": lambda: None,
            "dyes": lambda: {"mode": "dyes"},
            "matrix": lambda: MatrixProfile().model_dump(mode="json"),
            "plate": lambda: PlateProfile().model_dump(mode="json"),
        })
        self.profile.setToolTip(Stock.model_fields["scan_profile"].description or "")
        lay.addWidget(self.profile)
        self.matrix = ModelForm(doc, kind, MatrixProfile, ("scan_profile",), exclude=("mode",))
        lay.addWidget(self.matrix)
        self.plate = ModelForm(doc, kind, PlateProfile, ("scan_profile",), exclude=("mode",))
        lay.addWidget(self.plate)
        self.screen = QGroupBox("Colour screen")
        QVBoxLayout(self.screen).addWidget(ModelForm(doc, kind, ColourScreen, ("screen",)))
        lay.addWidget(self.screen)

    def refresh(self) -> None:
        self.switch.refresh()
        m = self.switch.mode()
        self.derived.setVisible(m == "derived")
        self.explicit.setVisible(m == "explicit")
        self.profile.refresh()
        self.matrix.setVisible(self.profile.mode() == "matrix")
        self.plate.setVisible(self.profile.mode() == "plate")
        t = self.doc.target(self.kind)
        self.screen.setVisible(t is not None and t.get(("screen",)) is not None)


class StockPanel(QWidget):
    """Editor for the film (``stock``, the Stock tab) or the print's paper (``paper_stock``, on the Output tab)."""

    def __init__(self, doc: Document, kind: str = "stock"):
        super().__init__()
        self.doc = doc
        self.kind = kind
        lay = QVBoxLayout(self)
        self.film_ref: RefCombo | None = None
        if kind == "stock":  # the paper is chosen with the print's settings
            self.film_ref = RefCombo(doc, "session", ("film", "stock"), "stock", "Film stock",
                                     accept=lambda e: not is_paper(doc.library, e.id))
            lay.addWidget(self.film_ref)
            self.variation = VariationRow(doc, "stock_variation", "manufacturing variation", lambda _seed: "")
            lay.addWidget(self.variation)
            lay.addWidget(FieldEditor(doc, "session", ("film", "exposure_time_s"), Film, "exposure_time_s", "exposure time on film"))
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(theme.QUIET)
        lay.addWidget(self.note)
        self.invalid = QLabel()
        self.invalid.setStyleSheet(theme.ERROR)
        lay.addWidget(self.invalid)

        self.tabs = QTabWidget()
        # Layers tab: the MTF switch stays in view above the layer order
        layers_page = QWidget()
        self.layers_lay = QVBoxLayout(layers_page)
        self.layers_lay.setContentsMargins(0, 4, 0, 0)
        self.mtf_field = FieldEditor(doc, kind, ("optics", "mtf"), Optics, "mtf", "MTF on (all layers)")
        self.layers_lay.addWidget(self.mtf_field)
        self.split = split = QSplitter(Qt.Orientation.Vertical)
        self._stack_height: int | None = 0  # None once the user has moved the divider
        split.splitterMoved.connect(self._divider_moved)
        stack_box = QWidget()
        sb = QVBoxLayout(stack_box)
        sb.setContentsMargins(0, 0, 0, 0)
        self.stack = LayerStackWidget()
        self.stack.selected.connect(self._layer_selected)
        self.stack.moved.connect(self._move)
        sb.addWidget(self.stack)
        btns = QHBoxLayout()
        add = QPushButton("Add…")
        menu = QMenu(add)
        for role in ("emulsion", "filter", "interlayer"):
            menu.addAction(f"Add {role}", lambda r=role: self._add(r))
        add.setMenu(menu)
        self.add_btn = add
        btns.addWidget(add)
        for text, fn in (("Duplicate", self._duplicate), ("Delete", self._delete), ("▲", lambda: self._nudge(-1)), ("▼", lambda: self._nudge(1))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            if len(text) == 1:
                b.setFixedWidth(32)
            btns.addWidget(b)
        btns.addStretch(1)
        sb.addLayout(btns)
        self.stack_box = stack_box
        self.stack_scroll = scrolled(stack_box)
        split.addWidget(self.stack_scroll)
        self.layer_editor = LayerEditor(doc, self)
        split.addWidget(scrolled(self.layer_editor))
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        self.layers_lay.addWidget(split, 1)
        self.tabs.addTab(layers_page, "Layers")
        self.overview = SpectralOverview(doc, self.kind)
        self.tabs.addTab(self.overview, "Spectral")
        self.couplers = CouplerMatrix(doc, self.kind)
        self.tabs.addTab(self.couplers, "Couplers")
        props = QWidget()
        pl = QVBoxLayout(props)
        self.props_form = ModelForm(doc, self.kind, Stock, (), include=("group", "kind", "process_type", "box_iso"))
        pl.addWidget(self.props_form)
        self.base = BaseEditor(doc, self.kind)
        pl.addWidget(_group("Base", self.base))
        self.format_editor: FilmFormatEditor | None = None
        if kind == "stock":
            self.format_editor = FilmFormatEditor(self.doc)
            pl.addWidget(_group("Film format (session): sets the grain scale", self.format_editor))
        pl.addStretch(1)
        self.tabs.addTab(scrolled(props), "Stock && base")
        lay.addWidget(self.tabs, 1)

    # ------------------------------------------------------------ helpers

    def set_image_hw(self, hw: tuple[int, int] | None) -> None:
        """Full size of the loaded image, for the grain-scale readout."""
        if self.format_editor is not None:
            self.format_editor.set_image_hw(hw)

    @property
    def target(self):
        return self.doc.target(self.kind)

    def current_layer(self) -> str | None:
        return self.stack.current

    def select_layer(self, lid: str) -> None:
        self.stack.select(lid, emit=False)
        self.layer_editor.sync(lid)

    # ------------------------------------------------------------ actions

    def _layer_selected(self, lid: str) -> None:
        self.layer_editor.sync(lid)
        self.stack_scroll.ensureVisible(0, self.stack.mapTo(self.stack_box, self.stack.middle_of(lid)).y(), 0, 30)

    def _add(self, role: str) -> None:
        t = self.target
        if t is None:
            return
        ids = self.stack.ids()
        idx = ids.index(self.stack.current) + 1 if self.stack.current in ids else len(ids)
        new_id: list[str] = []
        t.apply(f"Add {role} layer", lambda loc, par, res: new_id.append(stock_ops.add_layer(loc, par, res, role, idx)))
        if new_id:
            self.select_layer(new_id[0])

    def _duplicate(self) -> None:
        t, lid = self.target, self.stack.current
        if t is None or lid is None:
            return
        new_id: list[str] = []
        t.apply(f"Duplicate layer {lid}", lambda loc, par, res: new_id.append(stock_ops.duplicate_layer(loc, par, res, lid)))
        if new_id:
            self.select_layer(new_id[0])

    def _delete(self) -> None:
        t, lid = self.target, self.stack.current
        if t is None or lid is None:
            return
        t.apply(f"Delete layer {lid}", lambda loc, par, res: stock_ops.delete_layer(loc, par, res, lid))

    def _move(self, lid: str, index: int) -> None:
        t = self.target
        if t is not None:
            t.apply(f"Move layer {lid}", lambda loc, par, res: stock_ops.move_layer(loc, par, res, lid, index))
            self.select_layer(lid)

    def _nudge(self, d: int) -> None:
        lid = self.stack.current
        ids = self.stack.ids()
        if lid in ids:
            j = ids.index(lid) + d
            if 0 <= j < len(ids):
                self._move(lid, j)

    def _divider_moved(self, *_) -> None:
        self._stack_height = None

    def _fit_stack(self) -> None:
        """Room for all layers, up to half of the height."""
        total = sum(self.split.sizes())
        want = min(self.stack_box.minimumSizeHint().height() + 4, total // 2)
        if self._stack_height is not None and total and want != self._stack_height:
            self._stack_height = want
            self.split.setSizes([want, total - want])

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        QTimer.singleShot(0, self, self._fit_stack)  # the height is known after the layout

    # ------------------------------------------------------------ refresh

    def refresh(self) -> None:
        t = self.target
        mode_txt = ""
        if t is not None:
            mode_txt = t.note
        if t is not None and t.get(("process_type",)) == "passthrough":
            mode_txt = f"No film simulation. {mode_txt}"
        self.note.setText(mode_txt)
        self.invalid.setText("" if t is not None else "No valid stock: pick one, or fix the errors")
        self.tabs.setEnabled(t is not None)
        if t is None:
            return
        layers = t.get(("layers",)) or []
        self.stack.base_label = f"base · {t.get(('base', 'material'), '')} · {t.get(('base', 'thickness_um'), '?')} µm"
        self.stack.set_layers(layers, self.doc.library.curve_roots)
        self.layer_editor.sync(self.stack.current)
        self._fit_stack()
        if self.film_ref is not None:
            self.film_ref.refresh()
            self.variation.refresh()
        self.mtf_field.refresh()
        self.overview.refresh()
        self.couplers.refresh()
        self.props_form.refresh()
        self.base.refresh()
        refresh_tree(self.base)
