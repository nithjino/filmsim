"""Basic inspector: film process, exposure and tone, and folded away white balance, lens, noise, highlights, spectral upsampling."""

from __future__ import annotations

import math

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...presets import paths
from ...schema.fields import field_meta
from ...schema.models import Input, Lens, Tone
from ...sim.lens import corner_radius, factor_fn, usable
from ...sim.tone import BLACK_STOPS, WHITE_STOPS, exposure_for_mid_grey, side_for
from ...sim.white_balance import LIGHT_SOURCES, MAX_K, MIN_K, light_of
from .. import theme
from ..document import Document
from ..widgets.form import FieldEditor, Fold, ModelForm, section_label
from ..widgets.lens_picker import LensPicker
from .common import RefCombo, refresh_tree


class InputPanel(QWidget):
    """The Basic tab: what most photos need is always in view, the rest is folded away."""

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        lay.addWidget(section_label("Film process"))
        lay.addWidget(RefCombo(doc, "session", ("film", "development"), "development", "Development"))
        self.own_btn = QPushButton()
        self.own_btn.setToolTip("The development in use is not one of this film's own")
        self.own_btn.clicked.connect(lambda: doc.use_preset(("film", "development"), self._own_development()))
        lay.addWidget(self.own_btn)
        lay.addWidget(RefCombo(doc, "session", ("output",), "output", "Output"))
        lay.addSpacing(8)
        lay.addWidget(section_label("Exposure and tone"))
        main = ("contrast", "highlights", "shadows", "saturation")
        lay.addWidget(ModelForm(doc, "session", Input, ("input",), include=("exposure_offset_ev",), labels={"exposure_offset_ev": "Exposure"}))
        lay.addWidget(ModelForm(doc, "session", Tone, ("input", "tone"), include=main))
        self.exposure = ExposurePickers(doc)
        row = QHBoxLayout()
        for b in self.exposure.buttons.values():
            row.addWidget(b)
        lay.addLayout(row)
        lay.addSpacing(8)
        self.wb = WhiteBalanceEditor(doc)
        self.lens = LensEditor(doc)
        ssf = QWidget()
        ss = QHBoxLayout(ssf)
        ss.setContentsMargins(0, 0, 0, 0)
        ssf_file = FieldEditor(doc, "session", ("input", "camera_spectral_sensitivity"), Input, "camera_spectral_sensitivity", "camera SSF file")
        ssf_file.only_with = ("input", "spectral_upsampling"), ("camera_ssf",)
        ss.addWidget(ssf_file, 1)
        pick = QPushButton("Browse…")
        pick.clicked.connect(self._pick_ssf)
        ss.addWidget(pick)
        self.folds = [
            Fold("More tone", ModelForm(doc, "session", Tone, ("input", "tone"), exclude=main)),
            Fold("White balance", self.wb),
            Fold("Lens", self.lens),
            Fold("Noise, clipping and infrared", ModelForm(doc, "session", Input, ("input",), include=("noise", "highlights", "infrared"), labels={"highlights": "Clipped highlights"})),
            Fold("Colour to spectrum", ModelForm(doc, "session", Input, ("input",), include=("spectral_upsampling",)), ssf),
        ]
        lay.setSpacing(4)
        for f in self.folds:
            lay.addWidget(f)
        lay.addStretch(1)

    def _pick_ssf(self) -> None:
        fn, _ = QFileDialog.getOpenFileName(self, "Camera spectral sensitivity", "", "CSV (*.csv);;All files (*)")
        if fn:
            def set_file(d: dict) -> None:
                paths.set_(d, ("input", "camera_spectral_sensitivity"), fn)
                paths.set_(d, ("input", "camera_ssf_curves"), None)  # read again, even if it is the same file

            self.doc.edit(self.doc.session_entry, "Set camera SSF", set_file)

    def forget_image(self) -> None:
        """Another image is open: until it is rendered, no button may use what is known of the last one."""
        self.wb.gains, self.wb.light = (1.0, 1.0, 1.0), None
        self.lens.focal = self.lens.sensor = self.lens.form.editors["focal_length_mm"].suggested = None

    def _own_development(self) -> str | None:
        """The one the film is usually given, None if the present one is among its own.  Crossing them stays possible."""
        film = self.doc.sres.session.data.get("film") or {}
        own = self.doc.developments_of(film.get("stock"))
        return own[0] if own and film.get("development") not in own else None

    def refresh(self) -> None:
        refresh_tree(self)
        own = self._own_development()
        self.own_btn.setVisible(own is not None)
        if own is not None:
            self.own_btn.setText(f"Use {self.doc.library.get(own).name} instead")


class ExposurePickers:
    """Buttons to set the exposure and tone by clicking in the picture.  The panel places them.

    Middle sets the exposure offset, darkest the shadows and brightest the highlights.  Those two leave
    mid-grey where it is, so each picker has a setting of its own.  Picking the middle moves
    everything, so the darkest and brightest spots picked before are then set again.
    """

    TIPS = {"darkest": "Click the darkest part of the picture, sets shadows so that it becomes nearly black",
            "middle": "Click something of middle brightness, sets the exposure so that it becomes mid-grey",
            "brightest": "Click the brightest part of the picture, sets highlights so that it becomes white"}
    LABELS = {"darkest": "Pick darkest", "middle": "Pick middle", "brightest": "Pick brightest"}
    SIDES = {"darkest": ("shadows", BLACK_STOPS), "brightest": ("highlights", WHITE_STOPS)}

    def __init__(self, doc: Document):
        self.doc = doc
        self.buttons: dict[str, QPushButton] = {}
        for what, tip in self.TIPS.items():
            b = self.buttons[what] = QPushButton(self.LABELS[what])
            b.setCheckable(True)
            b.setToolTip(f"{tip}, pressing Escape or right clicking to cancel")
        self._path: str | None = None
        self._levels: dict[str, tuple[float, float]] = {}  # darkest and brightest: (brightness, setting it got)

    def set_picked(self, what: str, level: float) -> str:
        """Use a spot's brightness.  Returns a message if it can't be brought all the way."""
        inp = self.doc.sres.resolved.session.input
        if inp.path != self._path:
            self._path, self._levels = inp.path, {}
        ev, tone = inp.exposure_offset_ev, inp.tone
        values: dict[tuple[str, ...], float] = {}
        msg = ""
        if what == "middle":
            want = exposure_for_mid_grey(level, tone)
            ev = values["input", "exposure_offset_ev"] = _limited(Input, "exposure_offset_ev", want)
            if abs(ev - want) > 0.01:
                msg = f"Exposure is at its limit of {ev:+g} EV"
            # not those changed by hand or undone since
            sides = {k: lv for k, (lv, was) in self._levels.items() if getattr(tone, self.SIDES[k][0]) == was}
        else:
            sides = {what: level}
        for k, lv in sides.items():
            key, target = self.SIDES[k]
            want = side_for(lv, target, tone, ev)
            if want is None:
                if k == what:
                    return ("That spot is darker than mid-grey, pick a brighter one or pick the middle first" if k == "brightest"
                            else "That spot is brighter than mid-grey, pick a darker one or pick the middle first")
                continue
            n = values["input", "tone", key] = _limited(Tone, key, want)
            self._levels[k] = lv, n
            if abs(n - want) > 0.01 and not msg:
                msg = f"{key.capitalize()} is at its limit of {n:+g}, the {k} spot is still too {'dark' if (want > n) == (k == 'brightest') else 'bright'}"

        def fn(d: dict) -> None:
            for path, v in values.items():
                paths.set_(d, path, v)

        self.doc.edit(self.doc.session_entry, f"Pick {what}", fn)
        return msg


def _limited(model, key: str, v: float) -> float:
    """``v`` within the field's limits, with two decimals."""
    m = field_meta(model, key)
    return round(min(max(v, m.hard_min), m.hard_max), 2) + 0.0


class LensEditor(QWidget):
    """Lens correction, with the focal length recorded in the opened file on offer.

    The k1 and k2 sliders follow the focal length and sensor width, so that their
    ends always correct the same amount at the corner, whatever units k1 and k2 are in.
    """

    PATH = ("input", "lens")

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.chosen = QLabel()
        self.chosen.setWordWrap(True)
        row.addWidget(self.chosen, 1)
        self.choose_btn = QPushButton("Choose lens…")
        self.choose_btn.setToolTip("Choose a lens profile from a Lensfun database")
        self.choose_btn.clicked.connect(self._choose)
        row.addWidget(self.choose_btn)
        lay.addLayout(row)
        self.form = ModelForm(doc, "session", Lens, ("input", "lens"))
        lay.addWidget(self.form)
        for key, modes in (("focal_length_mm", ("lensfun", "manual")), ("sensor_width_mm", ("lensfun", "manual")), ("k1", ("manual",)), ("k2", ("manual",)),
                           ("fill_frame", ("embedded", "lensfun", "manual"))):
            self.form.editors[key].only_with = (*self.PATH, "correction"), modes
        self.effect = QLabel()
        self.effect.setWordWrap(True)
        lay.addWidget(self.effect)
        row = QHBoxLayout()
        self.info = QLabel()
        self.info.setStyleSheet(theme.QUIET)
        self.info.setWordWrap(True)
        row.addWidget(self.info, 1)
        self.use_btn = QPushButton()
        self.use_btn.setToolTip("Use the focal length and sensor width in metadata, turns on correction if it is off")
        self.use_btn.clicked.connect(self._use)
        row.addWidget(self.use_btn)
        lay.addLayout(row)
        self.focal: float | None = None
        self.profiled = False
        self.profile = None
        self.hw = (2, 3)
        self.sensor: float | None = None
        self.name = ""
        self.set_file_lens(None, "")

    def _lens(self) -> Lens | None:
        """The settings in use, or None while they are invalid."""
        t = self.doc.target("session")
        try:
            return Lens(**{k: t.get((*self.PATH, k), ed.default) for k, ed in self.form.editors.items()},
                        profile=t.get((*self.PATH, "profile"), None))
        except ValueError:
            return None

    def refresh(self) -> None:
        lens = self._lens()
        if lens is None:
            self.effect.hide()
            return
        a = corner_radius(lens, *self.hw) ** 2
        for key, unit in (("k1", a), ("k2", a * a)):
            ed = self.form.editors[key]
            m = ed.meta
            lo, hi = max(m.soft_min / unit, m.hard_min), min(m.soft_max / unit, m.hard_max)
            step = min(m.step * 10.0 ** math.floor(math.log10(hi / m.soft_max)), hi / 50)
            if ed.editor.soft != (lo, hi):
                ed.editor.set_soft(lo, hi, step)
        self.chosen.setText(f"Lens: {lens.profile.name}" if lens.profile is not None else "No lens chosen")
        for key, modes in (("focal_length_mm", ("none", "lensfun", "manual")), ("sensor_width_mm", ("none", "lensfun", "manual")),
                           ("k1", ("none", "manual")), ("k2", ("none", "manual"))):
            self.form.editors[key].setVisible(lens.correction in modes)
        self.effect.setText(self._effect(lens))
        self.effect.setVisible(lens.correction != "none")

    def _effect(self, lens: Lens) -> str:
        if lens.correction == "manual" and lens.k1 == 0 and lens.k2 == 0:
            return "Nothing corrected yet, choose a lens, or set k1 or k2"
        fn, note = factor_fn(lens, self.profile, self.hw)
        if fn is None:
            return note[:1].upper() + note[1:]
        d = float(fn(1.0) / fn(0.0)) - 1.0
        kind = "barrel" if d < 0 else "pincushion"
        return f"Corrects {abs(d):.2%} {kind} at the corner"

    def set_file_lens(self, focal: float | None, name: str, profile=None, hw: tuple[int, int] = (2, 3),
                      sensor: float | None = None) -> None:
        self.focal = focal
        self.sensor = sensor
        self.name = name
        self.profile = profile
        self.hw = hw
        self.profiled = usable(profile)
        known = focal is not None
        self.info.setText(f"File: {name or 'unnamed lens'}, {focal:g} mm" if known else "No focal length in metadata")
        self.use_btn.setText(f"Use {focal:g} mm" if known else "")
        self.use_btn.setVisible(known)
        ed = self.form.editors["focal_length_mm"]
        if ed.suggested != focal:
            ed.suggested = focal
            ed.refresh()
        self.refresh()

    def _use(self) -> None:
        if self.focal is None:
            return
        off = paths.get(self.doc.sres.session.data, (*self.PATH, "correction"), "none") == "none"  # maybe inherited

        def fn(d: dict) -> None:
            paths.set_(d, (*self.PATH, "focal_length_mm"), self.focal)
            if self.sensor is not None:
                paths.set_(d, (*self.PATH, "sensor_width_mm"), self.sensor)
            if off:
                paths.set_(d, (*self.PATH, "correction"), "embedded" if self.profiled else "manual")

        self.doc.edit(self.doc.session_entry, "Focal length from file", fn)

    def _choose(self) -> None:
        dlg = LensPicker(self, self.name)
        if dlg.exec() and (profile := dlg.chosen()) is not None:
            self.use_profile(profile)

    def use_profile(self, profile: dict) -> None:
        """Correct with ``profile``, at the focal length in the file unless one is set already."""
        t = self.doc.target("session")
        focal = t.get((*self.PATH, "focal_length_mm"), None) or self.focal or profile["points"][0]["focal_mm"]

        def fn(d: dict) -> None:
            paths.set_(d, (*self.PATH, "correction"), "lensfun")
            paths.set_(d, (*self.PATH, "profile"), profile)
            paths.set_(d, (*self.PATH, "focal_length_mm"), focal)
            if self.sensor is not None:
                paths.set_(d, (*self.PATH, "sensor_width_mm"), self.sensor)

        self.doc.edit(self.doc.session_entry, f"Lens {profile['name']}", fn)


class WhiteBalanceEditor(QWidget):
    """The filter in front of the film: mode, light-source presets, neutral picker and sliders."""

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        row = QHBoxLayout()
        self.pick_btn = QPushButton("Pick neutral")
        self.pick_btn.setCheckable(True)
        self.pick_btn.setToolTip("Click something in the picture that should be grey, pressing Escape or right clicking to cancel")
        row.addWidget(self.pick_btn)
        self.sources = QComboBox()
        self.sources.setAccessibleName("Light source")
        self.sources.setToolTip("Set the temperature and tint of a light source")
        self.sources.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.sources.setMinimumContentsLength(12)
        self.sources.addItem("Light source…")
        for name, (k, tint) in LIGHT_SOURCES.items():
            self.sources.addItem(f"{name} ({k:g} K)", (float(k), float(tint)))
        self.sources.activated.connect(self._source)
        row.addWidget(self.sources, 1)
        lay.addLayout(row)
        self.mode = FieldEditor(doc, "session", ("input", "white_balance"), Input, "white_balance", "mode")
        self.mode.editor.setItemText(self.mode.editor.findData("none"), "None (daylight)")
        lay.addWidget(self.mode)
        self.fields = {}
        for key, label in (("wb_temperature_k", "temperature"), ("wb_tint", "tint"), ("custom_wb", "multipliers R G B"),
                           ("wb_red_ev", "red ±"), ("wb_blue_ev", "blue ±"),
                           ("daylight_filter", "Daylight on tungsten film")):
            self.fields[key] = FieldEditor(doc, "session", ("input", key), Input, key, label)
            lay.addWidget(self.fields[key])
        for key, mode in (("wb_temperature_k", "temperature"), ("wb_tint", "temperature"), ("custom_wb", "custom")):
            self.fields[key].only_with = ("input", "white_balance"), (mode,)
        # "custom" is an error without multipliers: start from the filter in use
        self.mode.editor.currentIndexChanged.disconnect()
        self.mode.editor.currentIndexChanged.connect(self._mode_chosen)
        self.info = QLabel()
        self.info.setStyleSheet(theme.QUIET)
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        row = QHBoxLayout()
        self.to_temp = QPushButton("Edit as temperature")
        self.to_temp.setToolTip("Convert the filter to temperature and tint")
        self.to_temp.clicked.connect(self._as_temperature)
        row.addWidget(self.to_temp)
        row.addStretch(1)
        lay.addLayout(row)
        self.gains = (1.0, 1.0, 1.0)
        self.light: tuple[float, float] | None = None
        self.set_filter(None)
        self.refresh()

    def refresh(self) -> None:
        for ed in (self.mode, *self.fields.values()):
            ed.refresh()
        mode = self.mode.editor.currentData()
        self.fields["wb_temperature_k"].setVisible(mode == "temperature")
        self.fields["wb_tint"].setVisible(mode == "temperature")
        self.fields["custom_wb"].setVisible(mode == "custom")
        t = self.doc.target("session")
        light = (t.get(("input", "wb_temperature_k"), 6500.0), t.get(("input", "wb_tint"), 0.0)) if mode == "temperature" else None
        self.sources.setCurrentIndex(max(next((i for i in range(1, self.sources.count()) if self.sources.itemData(i) == light), 0), 0))
        self._enable_to_temp()

    def set_filter(self, img) -> None:
        """Show the filter the last render used (``LinearImage``)."""
        self.gains = tuple(float(g) for g in img.wb_gains) if img is not None else (1.0, 1.0, 1.0)
        self.light = None
        text = "No filter"
        if any(abs(g - 1) > 1e-6 for g in self.gains) and img.wb_from_xyz is not None:
            k, tint = (float(v) for v in light_of(self.gains, img.wb_from_xyz))
            self.light = (min(max(round(k / 10) * 10.0, MIN_K), MAX_K), min(max(round(tint, 1), -150.0), 150.0))
            r, _, b = self.gains
            text = f"Filter: red ×{r:.2f}, blue ×{b:.2f}, makes light of about {self.light[0]:.0f} K, tint {self.light[1]:+.0f}, neutral"
        self.info.setText(text)
        self._enable_to_temp()

    def _enable_to_temp(self) -> None:
        """Always visible, so that the panel below doesn't move."""
        self.to_temp.setEnabled(self.mode.editor.currentData() != "temperature" and self.light is not None)

    def _set(self, text: str, **values) -> None:
        def fn(d: dict) -> None:
            for k, v in values.items():
                paths.set_(d, ("input", k), v)

        self.doc.edit(self.doc.session_entry, text, fn)

    def _mode_chosen(self, i: int) -> None:
        mode = self.mode.editor.itemData(i)
        t = self.doc.target("session")
        if mode == "custom" and not t.get(("input", "custom_wb")):
            trim = [2.0 ** t.get(("input", k), 0.0) for k in ("wb_red_ev", "wb_blue_ev")]
            r, g, b = self.gains
            self._set("Custom white balance", white_balance=mode, custom_wb=[r / trim[0], g, b / trim[1]])
        else:
            self._set(f"White balance: {self.mode.editor.itemText(i)}", white_balance=mode)

    def _source(self, i: int) -> None:
        light = self.sources.itemData(i)
        if light is not None:
            self._set(f"White balance for {self.sources.itemText(i)}", white_balance="temperature",
                      wb_temperature_k=light[0], wb_tint=light[1], wb_red_ev=0.0, wb_blue_ev=0.0)

    def _as_temperature(self) -> None:
        if self.light is not None:
            self._set("White balance as temperature", white_balance="temperature", wb_temperature_k=self.light[0],
                      wb_tint=self.light[1], wb_red_ev=0.0, wb_blue_ev=0.0)

    def set_picked(self, gains) -> None:
        """Use a picked filter.  The red and blue sliders go back to 0, or the spot would not be neutral."""
        self._set("Pick neutral", white_balance="custom", custom_wb=[float(f"{g:.5g}") for g in gains], wb_red_ev=0.0, wb_blue_ev=0.0)
