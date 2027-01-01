"""Film format: preset picker, the format fields, and a grain-scale readout.

The frame size sets how much film each pixel covers, and so how large the
grain looks.  The readout turns that into numbers you can judge: film µm per
pixel (full size and preview), the size of the largest grains in pixels, and
the equivalent print size and enlargement.
"""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QVBoxLayout, QWidget

from ...schema.models import FILM_FORMATS, EmulsionLayer, FilmFormat
from .. import theme
from ..document import Document
from .form import ModelForm

CUSTOM = "Custom"
PRINT_DPI = 300


def grain_scale_text(fmt: FilmFormat, image_hw: tuple[int, int] | None, preview_scale: float,
                     largest_grain_um: float | None) -> str:
    """Plain-language grain scale for a frame and image size."""
    long_mm, short_mm = max(fmt.width_mm, fmt.height_mm), min(fmt.width_mm, fmt.height_mm)
    lines = [f"Frame {fmt.label}: {long_mm:g} × {short_mm:g} mm of film"]
    if not image_hw:
        lines.append("Open an image to see how much film each pixel covers")
        return "\n".join(lines)
    h, w = image_hw
    long_px, short_px = max(h, w), min(h, w)
    um = long_mm * 1000.0 / long_px
    lines.append(f"Image {w} × {h} px > {um:.1f} µm of film per pixel at full size, {um / preview_scale:.0f} µm in the preview (scale {preview_scale:g})")
    if largest_grain_um:
        lines.append(f"Largest grains ≈ {largest_grain_um:.2f} µm = {largest_grain_um / um:.2f} px at full size")
    cm_long = long_px / PRINT_DPI * 2.54
    cm_short = short_px / PRINT_DPI * 2.54
    lines.append(f"Full size at {PRINT_DPI} dpi prints {cm_long:.0f} × {cm_short:.0f} cm, a {cm_long * 10 / long_mm:.1f}× enlargement of the frame")
    img_aspect, film_aspect = long_px / short_px, long_mm / short_mm
    if abs(img_aspect / film_aspect - 1) > 0.02:
        lines.append(f"Image is {img_aspect:.2f}:1, frame is {film_aspect:.2f}:1, covers {short_px * um / 1000:.1f} mm of the short edge")
    return "\n".join(lines)


class FilmFormatEditor(QWidget):
    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        self.image_hw: tuple[int, int] | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        top = QFormLayout()
        self.preset = QComboBox()
        self.preset.setAccessibleName("Film format")
        self.preset.addItems([*(f"{k}  ({w:g} × {h:g} mm)" for k, (w, h) in FILM_FORMATS.items()), CUSTOM])
        self.preset.setToolTip("Common camera formats (image area), pick one to set the label and frame size")
        self.preset.activated.connect(self._picked)
        top.addRow("Preset", self.preset)
        lay.addLayout(top)
        self.form = ModelForm(doc, "session", FilmFormat, ("film", "format"))
        lay.addWidget(self.form)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet(theme.QUIET)
        lay.addWidget(self.info)
        doc.changed.connect(self.refresh)
        self.refresh()

    def _format(self) -> FilmFormat:
        rs = self.doc.sres.resolved
        if rs is not None:
            return rs.session.film.format
        data = (self.doc.sres.session.data.get("film") or {}).get("format") or {}
        try:
            return FilmFormat.model_validate(data)
        except Exception:  # noqa: BLE001 - half-edited
            return FilmFormat()

    def _picked(self, i: int) -> None:
        keys = list(FILM_FORMATS)
        if i >= len(keys):
            return
        w, h = FILM_FORMATS[keys[i]]
        self.doc.set_session_value(("film", "format"), {"label": keys[i], "width_mm": w, "height_mm": h},
                                   f"Film format {keys[i]}", merge=False)

    def set_image_hw(self, hw: tuple[int, int] | None) -> None:
        self.image_hw = hw
        self.refresh()

    def _largest_grain_um(self) -> float | None:
        rs = self.doc.sres.resolved
        if rs is None:
            return None
        ds = [p.mean_diameter_um for lay in rs.stock.layers if isinstance(lay, EmulsionLayer)
              for p in lay.grain.populations]
        return max(ds) if ds else None

    def refresh(self) -> None:
        fmt = self._format()
        match = next((i for i, (w, h) in enumerate(FILM_FORMATS.values())
                      if {w, h} == {fmt.width_mm, fmt.height_mm}), len(FILM_FORMATS))
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(match)
        self.preset.blockSignals(False)
        self.form.refresh()
        rs = self.doc.sres.resolved
        scale = rs.session.render.preview_scale if rs is not None else 0.5
        self.info.setText(grain_scale_text(fmt, self.image_hw, scale, self._largest_grain_um()))
