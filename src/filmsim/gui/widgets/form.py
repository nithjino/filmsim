"""Generated scalar forms.

Each :class:`FieldEditor` edits one scalar field at an id-path of an edit
target.  Its editor comes from the schema metadata (type, hard and soft
limits, step, unit, description).  Inherited values have a dimmed, italic
label, local ones a normal label and a reset-to-parent button, provenance on hover,
and a "no preview" marker for fields that no renderer uses yet.
"""

from __future__ import annotations

import types
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...presets.paths import Ident, IdPath
from ...schema.fields import FieldMeta, meta_from_fieldinfo
from .. import theme
from ..document import Document

NO_PREVIEW_TIP = "Not used by the preview"
BIG = 1e9

# where the name in the files would mislead; they keep it
CHOICE_LABELS = {"analytic_preview": "Analytic", "monte_carlo": "Monte Carlo", "jakob_hanika": "Jakob and Hanika", "camera_ssf": "Camera SSF",
                 "c41": "C-41", "poly3": "poly3", "poly5": "poly5", "sRGB": "sRGB"}


# labels, where the name in the files doesn't read well
FIELD_LABELS = {
    "r": "red", "g": "green", "b": "blue", "c": "cyan", "m": "magenta", "y": "yellow",
    "k1": "distortion k1", "k2": "distortion k2", "mtf": "MTF", "box_iso": "box ISO", "base_rgb": "base RGB",
    "contrast_scale": "contrast", "fog_scale": "fog", "time_scale": "time", "dir_scale": "DIR couplers",
    "custom_wb": "multipliers R G B", "hits_to_develop": "hits", "log_sigma": "log σ", "push_pull_stops": "push / pull", "filtration_cc": "filtration", "output_colourspace": "output colour space",
}
UNIT_SUFFIX = {"EV": "_ev", "µm": "_um", "mm": "_mm", "nm": "_nm", "K": "_k", "px": "_px", "stops": "_stops"}


def field_label(key: str, unit: str | None = None) -> str:
    """The unit is shown behind the value, so the label leaves it out."""
    return sentence(FIELD_LABELS.get(key) or key.removesuffix(UNIT_SUFFIX.get(unit or "", "\0")))


def sentence(name: str) -> str:
    """A name from the files as text: "as_shot" is "As shot"."""
    name = name.replace("_", " ")
    return name[:1].upper() + name[1:]


def choice_label(value: Any) -> str:
    return CHOICE_LABELS.get(value) or sentence(str(value))


def edit_name(path: IdPath, label: str) -> str:
    """A setting as the undo list names it: its label, then the layer, population or colour channel it belongs to."""
    inside = [s.key if isinstance(s.key, str) else " > ".join(s.key) for s in path if isinstance(s, Ident)]
    if path[0] == "layer_overrides":
        inside.append(path[1])
    return ", ".join([label, *inside, *(FIELD_LABELS[s] for s in path[:-1] if s in ("r", "g", "b"))])


class SpaceThrough:
    """A number has no spaces, so the key is left to the window's shortcut (next image)."""

    def event(self, ev) -> bool:
        if ev.type() == QEvent.Type.ShortcutOverride and ev.key() == Qt.Key.Key_Space:
            ev.ignore()
            return False
        return super().event(ev)


class IntSpinBox(SpaceThrough, QSpinBox):
    pass


class PreciseSpinBox(SpaceThrough, QDoubleSpinBox):
    """A double spin box that never rounds values away.

    QDoubleSpinBox rounds every value to its ``decimals()``, so a quantum
    efficiency of 0.0000552 shown with 3 decimals became 0 and the next edit
    wrote 0 back.  This keeps 12 decimals internally and displays up to 6
    significant digits.  Out-of-range entries clamp to the nearest limit.
    """

    SIG = 6

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setDecimals(12)

    def textFromValue(self, value: float) -> str:  # noqa: N802
        if value == self.minimum() and self.specialValueText():
            return self.specialValueText()
        if value == 0:
            return "0"
        text = f"{value:.{self.SIG}g}"
        if "e" in text:  # prefer plain decimals for the small values presets use
            plain = f"{value:.12f}".rstrip("0").rstrip(".")
            if len(plain) <= 14:
                text = plain
        return text

    def valueFromText(self, text: str) -> float:  # noqa: N802
        if self.specialValueText() and text.strip() == self.specialValueText():
            return self.minimum()
        try:
            v = float(text.strip().replace(",", "."))
        except ValueError:
            return self.value()
        return min(max(v, self.minimum()), self.maximum())  # clamp to the nearest limit

    def validate(self, text: str, pos: int):  # noqa: D401
        from PySide6.QtGui import QValidator

        t = text.strip().replace(",", ".")
        try:
            v = float(t)
        except ValueError:
            ok = t in ("", "-", "+", ".", "-.", "+.") or t.lower().endswith(("e", "e-", "e+"))
            return (QValidator.State.Intermediate if ok else QValidator.State.Invalid, text, pos)
        if v != v:  # NaN
            return (QValidator.State.Invalid, text, pos)
        return (QValidator.State.Acceptable, text, pos)  # out-of-range values are clamped on commit


def _strip_optional(ann: Any) -> tuple[Any, bool]:
    origin = get_origin(ann)
    if origin is Union or origin is types.UnionType:
        args = [a for a in get_args(ann) if a is not type(None)]
        if len(args) == 1:
            return args[0], True
    return ann, False


def is_scalar_annotation(ann: Any) -> bool:
    base, _ = _strip_optional(ann)
    if base in (bool, int, float, str):
        return True
    if get_origin(base) is Literal:
        return True
    if get_origin(base) is tuple and all(a is float for a in get_args(base)):
        return True
    return False


def no_preview_label() -> QLabel:
    lab = QLabel("⊘ no preview")
    lab.setToolTip(NO_PREVIEW_TIP)
    f = lab.font()
    f.setPointSizeF(max(6.0, f.pointSizeF() - 1.5))
    lab.setFont(f)
    lab.setStyleSheet(theme.WARNING)
    lab.setObjectName("noPreview")
    return lab


class SpinSlider(QWidget):
    """Double spin box plus a slider over the soft range."""

    valueEdited = Signal(float, bool)  # value, from_slider

    STEPS = 1000

    def __init__(self, meta: FieldMeta, integer: bool = False):
        super().__init__()
        self.meta = meta
        self.soft = (meta.soft_min, meta.soft_max)
        self.step = meta.step or 0.0
        self.integer = integer
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.spin: QSpinBox | QDoubleSpinBox
        if integer:
            self.spin = IntSpinBox()
            self.spin.setRange(int(meta.hard_min if meta.hard_min is not None else -10**9),
                               int(meta.hard_max if meta.hard_max is not None else 10**9))
            self.spin.setSingleStep(int(meta.step or 1))
        else:
            self.spin = PreciseSpinBox()
            step = meta.step or 0.01
            lo = meta.hard_min if meta.hard_min is not None else -BIG
            hi = meta.hard_max if meta.hard_max is not None else BIG
            if meta.exclusive_min:
                lo = lo + step / 100
            if meta.exclusive_max:
                hi = hi - step / 100
            self.spin.setRange(lo, hi)
            self.spin.setSingleStep(step)
        self.spin.setKeyboardTracking(False)
        self.spin.setMinimumWidth(70)
        self.spin.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        lay.addWidget(self.spin)
        self.slider: QSlider | None = None
        if meta.soft_min is not None and meta.soft_max is not None and meta.soft_max > meta.soft_min:
            self.slider = QSlider(Qt.Orientation.Horizontal)
            self.slider.setRange(0, self.STEPS)
            self.slider.setMinimumWidth(40)
            lay.addWidget(self.slider, 1)
            self.slider.valueChanged.connect(self._slider_moved)
        self.spin.valueChanged.connect(lambda v: self.valueEdited.emit(float(v), False))

    def set_soft(self, lo: float, hi: float, step: float) -> None:
        """Another slider range and step, for a field whose useful values depend on other fields.  The value stays."""
        self.soft, self.step = (lo, hi), step
        self.spin.setSingleStep(step)
        self.setValue(self.value())

    def _to_slider(self, v: float) -> int:
        lo, hi = self.soft
        return int(round((min(max(v, lo), hi) - lo) / (hi - lo) * self.STEPS))  # type: ignore[operator]

    def _slider_moved(self, pos: int) -> None:
        if self.slider is None or self.slider.signalsBlocked():
            return
        lo, hi = self.soft
        v = lo + (hi - lo) * pos / self.STEPS  # type: ignore[operator]
        step = self.step
        if step:
            v = round(round(v / step) * step, 10)
        if self.integer:
            v = int(round(v))
        self.spin.blockSignals(True)
        self.spin.setValue(v)
        self.spin.blockSignals(False)
        self.valueEdited.emit(float(v), True)

    def setValue(self, v: float) -> None:  # noqa: N802
        for w in (self.spin, self.slider):
            if w is not None:
                w.blockSignals(True)
        try:
            if self.spin.value() != v:
                self.spin.setValue(int(v) if self.integer else float(v))
            if self.slider is not None:
                self.slider.setValue(self._to_slider(float(v)))
        finally:
            for w in (self.spin, self.slider):
                if w is not None:
                    w.blockSignals(False)

    def value(self) -> float:
        return float(self.spin.value())


class FieldEditor(QWidget):
    """One scalar field of an edit target at ``path``."""

    LABEL_WIDTH = 104

    def __init__(
        self,
        doc: Document,
        kind: str,
        path: IdPath,
        model_cls: type[BaseModel],
        key: str,
        label: str | None = None,
        preview: bool | None = None,
    ):
        super().__init__()
        self.doc = doc
        self.kind = kind
        self.path = path
        fi = next(f for n, f in model_cls.model_fields.items() if (f.alias or n) == key)
        self.meta = meta_from_fieldinfo(key, fi)
        self.annotation, self.optional = _strip_optional(fi.annotation)
        self.default = None if fi.is_required() else fi.get_default(call_default_factory=True)
        self.only_with: tuple[IdPath, tuple[str, ...]] | None = None  # another setting, and its values with which this one has an effect
        self.suggested: float | None = None  # value to start from when an optional field is switched on
        self._updating = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 1, 0, 1)
        lay.setSpacing(5)
        self.name = QLabel(sentence(label) if label else field_label(key, self.meta.unit))
        self.name.setFixedWidth(self.LABEL_WIDTH)
        self.name.setWordWrap(True)
        self.name.setToolTip(self.meta.description)
        lay.addWidget(self.name)
        self.enable: QCheckBox | None = None
        if self.optional and self.annotation is not str:
            self.enable = QCheckBox()
            self.enable.setToolTip("Unticked = automatic or not set")
            self.enable.setAccessibleName(f"Set {self.name.text()}")
            self.enable.toggled.connect(self._toggle_enabled)
            lay.addWidget(self.enable)
        self.editor = self._make_editor()
        lay.addWidget(self.editor, 1)
        self.name.setBuddy(self.editor)  # on macOS and Linux, Qt tells a screen reader the name of a list only so
        said = f"{self.name.text()}, {self.meta.unit}" if self.meta.unit else self.name.text()  # by a screen reader
        for w in (self.editor, *self.editor.findChildren(QWidget)):
            if w is self.editor or isinstance(w, (QAbstractSpinBox, QSlider)):
                w.setAccessibleName(said)
        if self.meta.unit:
            u = QLabel(self.meta.unit)
            u.setMinimumWidth(24)
            lay.addWidget(u)
        show_np = (not self.meta.preview) if preview is None else (not preview)
        if show_np:
            lay.addWidget(no_preview_label())
        self.reset_btn = QToolButton()
        self.reset_btn.setText("↺")
        self.reset_btn.setToolTip("Reset to parent value")
        self.reset_btn.setAccessibleName(f"Reset {self.name.text()}")
        self.reset_btn.setAutoRaise(True)
        self.reset_btn.clicked.connect(self._reset)
        sp = self.reset_btn.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self.reset_btn.setSizePolicy(sp)
        lay.addWidget(self.reset_btn)
        doc.register(kind, path, self)
        self.refresh()

    # ------------------------------------------------------------ editors

    def _make_editor(self) -> QWidget:
        ann = self.annotation
        if ann is bool:
            w = QCheckBox()
            w.toggled.connect(lambda v: self._commit(bool(v), merge=False))
            return w
        if ann in (int, float):
            w = SpinSlider(self.meta, integer=ann is int)
            w.valueEdited.connect(lambda v, s: self._commit(int(v) if ann is int else v, merge=True))
            return w
        if get_origin(ann) is Literal:
            w = QComboBox()
            for v in get_args(ann):
                w.addItem(choice_label(v), v)
            w.currentIndexChanged.connect(lambda i: self._commit(w.itemData(i), merge=False))
            return w
        if get_origin(ann) is tuple:
            box = QWidget()
            hl = QHBoxLayout(box)
            hl.setContentsMargins(0, 0, 0, 0)
            self._tuple_spins = []
            for _ in get_args(ann):
                s = PreciseSpinBox()
                s.setRange(-BIG, BIG)
                s.setSingleStep(0.01)
                s.setKeyboardTracking(False)
                s.valueChanged.connect(lambda _v: self._commit([sp.value() for sp in self._tuple_spins], merge=True))
                hl.addWidget(s)
                self._tuple_spins.append(s)
            return box
        w = QLineEdit()
        w.editingFinished.connect(lambda: self._commit(w.text() if (w.text() or not self.optional) else None, merge=False))
        return w

    def _set_editor(self, v: Any) -> None:
        e = self.editor
        if isinstance(e, QCheckBox):
            e.setChecked(bool(v))
        elif isinstance(e, SpinSlider):
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                e.setValue(v)
        elif isinstance(e, QComboBox):
            i = e.findData(v)
            if i < 0 and v is not None:
                e.addItem(f"{v} (invalid)", v)
                i = e.count() - 1
            e.setCurrentIndex(i)
        elif isinstance(e, QLineEdit):
            if not e.hasFocus():
                e.setText("" if v is None else str(v))
        else:
            for s, x in zip(self._tuple_spins, v or [], strict=False):
                s.setValue(float(x))

    # ------------------------------------------------------------ data

    @property
    def target(self):
        return self.doc.target(self.kind)

    def refresh(self) -> None:
        t = self.target
        if t is None:
            self.setEnabled(False)
            return
        self.setEnabled(True)
        missing = object()
        v = t.get(self.path, missing)
        if v is missing:
            v = self.default
        self._updating = True
        try:
            blockers = [self.editor, *self.editor.findChildren(QWidget)]
            for w in blockers:
                w.blockSignals(True)
            if self.enable is not None:
                self.enable.blockSignals(True)
                self.enable.setChecked(v is not None)
                self.enable.blockSignals(False)
                self.editor.setEnabled(v is not None)
                if v is None:
                    v = self._fallback_value()
            self._set_editor(v)
        finally:
            for w in blockers:
                w.blockSignals(False)
            self._updating = False
        inherited = t.is_inherited(self.path)
        local = t.has_parent and t.is_local(self.path)
        style = theme.QUIET if inherited else ""
        self.name.setStyleSheet(style)
        f = self.name.font()
        f.setItalic(inherited)
        self.name.setFont(f)
        src = t.provenance(self.path)
        tip = self.meta.description + ("\n\n" if self.meta.description else "") + f"from {src}"
        self.setToolTip(tip)
        self.name.setToolTip(tip)
        self.reset_btn.setVisible(local)

    def in_use(self) -> bool:
        """Whether the value is another than a new session's, and has an effect."""
        t = self.target
        if t is None or (self.only_with is not None and t.get(self.only_with[0]) not in self.only_with[1]):
            return False
        return t.get(self.path, self.default) != self.default

    def _fallback_value(self) -> Any:
        if self.suggested is not None:
            return self.suggested
        if self.annotation is float or self.annotation is int:
            lo = self.meta.soft_min if self.meta.soft_min is not None else 0
            hi = self.meta.soft_max if self.meta.soft_max is not None else lo
            return 1.0 if lo <= 1.0 <= hi else lo
        if get_origin(self.annotation) is tuple:
            return [1.0] * len(get_args(self.annotation))
        return self.default

    def _toggle_enabled(self, on: bool) -> None:
        self.editor.setEnabled(on)
        if self._updating:
            return
        if on:
            v = self._read_editor()
            self._commit(v, merge=False)
        else:
            self._commit(None, merge=False)

    def _read_editor(self) -> Any:
        e = self.editor
        if isinstance(e, SpinSlider):
            return int(e.value()) if self.annotation is int else e.value()
        if isinstance(e, QCheckBox):
            return e.isChecked()
        if isinstance(e, QComboBox):
            return e.currentData()
        if isinstance(e, QLineEdit):
            return e.text()
        return [s.value() for s in self._tuple_spins]

    def _commit(self, value: Any, merge: bool) -> None:
        if self._updating:
            return
        t = self.target
        if t is None:
            return
        if t.get(self.path, object()) == value and t.is_local(self.path):
            return
        t.set(self.path, value, text=f"Set {edit_name(self.path, self.name.text())}", merge=merge)

    def _reset(self) -> None:
        t = self.target
        if t is not None:
            t.reset(self.path, f"Reset {edit_name(self.path, self.name.text())}")

    def flash(self) -> None:
        self.setAutoFillBackground(True)
        self.setStyleSheet("FieldEditor { background: rgba(255, 190, 40, 130); }")
        self.editor.setFocus()
        QTimer.singleShot(1200, self, lambda: self.setStyleSheet(""))  # not if it is gone by then


class ModelForm(QWidget):
    """Scalar fields of ``model_cls`` (and nested plain models, as groups)."""

    def __init__(
        self,
        doc: Document,
        kind: str,
        model_cls: type[BaseModel],
        prefix: IdPath = (),
        exclude: tuple[str, ...] = (),
        include: tuple[str, ...] | None = None,
        recurse: bool = True,
        labels: dict[str, str] | None = None,
    ):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.editors: dict[str, FieldEditor] = {}
        for name, f in model_cls.model_fields.items():
            key = f.alias or name
            if key in exclude or (include is not None and key not in include):
                continue
            ann = f.annotation
            if is_scalar_annotation(ann):
                ed = FieldEditor(doc, kind, (*prefix, key), model_cls, key, (labels or {}).get(key))
                self.editors[key] = ed
                lay.addWidget(ed)
            elif recurse and isinstance(ann, type) and issubclass(ann, BaseModel):
                box = QGroupBox((labels or {}).get(key) or field_label(key))
                bl = QVBoxLayout(box)
                bl.setContentsMargins(6, 4, 6, 4)
                sub = ModelForm(doc, kind, ann, (*prefix, key), recurse=True)
                bl.addWidget(sub)
                lay.addWidget(box)

    def refresh(self) -> None:
        for ed in self.findChildren(FieldEditor):
            ed.refresh()


class Fold(QWidget):
    """A heading that opens and closes what is below it.  Closed, it says if something in there is in use."""

    def __init__(self, title: str, *content: QWidget):
        super().__init__()
        self.title = title
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.head = QToolButton()
        self.head.setObjectName("fold")
        self.head.setText(title)
        self.head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.head.setCheckable(True)
        self.head.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.head.toggled.connect(self._show)
        row = QHBoxLayout(self.head)
        row.addStretch(1)
        self.note = QLabel()
        self.note.setStyleSheet(theme.QUIET)
        self.note.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.note)
        lay.addWidget(self.head)
        self.body = QWidget()
        col = QVBoxLayout(self.body)
        col.setContentsMargins(0, 2, 0, 10)
        for w in content:
            col.addWidget(w)
        lay.addWidget(self.body)
        self._show(False)

    def _show(self, on: bool) -> None:
        self.body.setVisible(on)
        self.head.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)

    def set_open(self, on: bool) -> None:
        self.head.setChecked(on)

    def refresh(self) -> None:
        used = any(ed.in_use() for ed in self.body.findChildren(FieldEditor))
        self.note.setText("In use" if used else "")
        self.head.setAccessibleName(f"{self.title}, in use" if used else self.title)


def section_label(text: str, no_preview: bool = False) -> QWidget:
    w = QWidget()
    hl = QHBoxLayout(w)
    hl.setContentsMargins(0, 6, 0, 2)
    lab = QLabel(text)
    f = lab.font()
    f.setWeight(QFont.Weight.DemiBold)
    lab.setFont(f)
    hl.addWidget(lab)
    if no_preview:
        hl.addWidget(no_preview_label())
    hl.addStretch(1)
    return w


def grid() -> QGridLayout:
    g = QGridLayout()
    g.setContentsMargins(0, 0, 0, 0)
    return g
