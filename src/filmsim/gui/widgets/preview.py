"""Preview: image, before/after split, zoom (incl. 100%), clipped overlay, renderer badge, and the caption below."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ... import fast, parallel
from ...render.clipping import too_bright, too_dark
from .. import theme

PLAIN_NOTE = "Image without exposure, tone and film"
WHEEL_ZOOM = 2 ** (1 / 8)  # per wheel notch: eight notches double the size
PROGRESS_AFTER_MS = 250  # shorter work shows no progress bar, it would only flicker


def to_qimage(rgb: np.ndarray) -> QImage:
    h, w = rgb.shape[:2]
    img = QImage(w, h, QImage.Format.Format_RGB32)  # what the screen uses: drawn without converting it again
    to = np.frombuffer(img.bits(), np.uint32).reshape(h, w)

    def part(s):
        fast.to_screen(np.ascontiguousarray(rgb[s], np.float32).reshape(-1, 3), to[s].reshape(-1))

    parallel.strips(part, h, h * w)
    return img


SENSOR_RGBA = (255, 0, 200, 170)  # magenta
BRIGHT_RGBA = (255, 40, 0, 220)  # red
DARK_RGBA = (0, 110, 255, 220)  # blue


def clip_overlay(rgb: np.ndarray, sensor: np.ndarray | None, film: bool = True) -> tuple[QImage | None, tuple[float, float, float]]:
    """Overlay for one picture, and the shares (too bright, too dark, sensor).

    Without ``film`` (the before view) only the sensor's clipping is marked.
    """
    bright, dark = (too_bright(rgb), too_dark(rgb)) if film else (np.zeros(rgb.shape[:2], bool),) * 2
    if sensor is None or sensor.shape != bright.shape:
        sensor = np.zeros_like(bright)
    shares = (float(bright.mean()), float(dark.mean()), float(sensor.mean()))
    if not any(shares):
        return None, shares
    h, w = bright.shape
    a = np.zeros((h, w, 4), np.uint8)
    # the film on top: where it holds the highlights, the sensor's own clipping still shows
    a[sensor] = SENSOR_RGBA
    a[bright] = BRIGHT_RGBA
    a[dark] = DARK_RGBA
    return QImage(np.ascontiguousarray(a).data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy(), shares


def in_words(rgb: np.ndarray) -> str:
    """For a screen reader: the size, and where it is bright and dark."""
    h, w = rgb.shape[:2]
    grey = np.asarray(rgb[:: max(h // 90, 1), :: max(w // 90, 1)], np.float32).mean(axis=-1)
    parts = [(float(part.mean()), f"{row} {column}".replace("middle centre", "centre")) for row, strip in zip(("top", "middle", "bottom"), np.array_split(grey, 3), strict=True)
             for column, part in zip(("left", "centre", "right"), np.array_split(strip, 3, axis=1), strict=True) if part.size]
    return f"{w} by {h} pixels, brightest at the {max(parts)[1]}, darkest at the {min(parts)[1]}"


class PreviewCanvas(QWidget):
    zoom_changed = Signal(float)
    picked = Signal(float, float)  # a click in pick mode, as fractions of the picture
    pick_ended = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.picking = False
        self.plain: tuple[QImage, QImage | None, float] | None = None  # shown while picking: picture, overlay, share clipped in the sensor
        self.after: QImage | None = None
        self.before: QImage | None = None
        self._clip_from: tuple | None = None  # (the clipped photosites of after, before, its clipped photosites)
        self._clip_made: tuple = (None, None, (0.0, 0.0, 0.0))
        self.message = "No image yet"
        self.note = ""
        self.fit = True
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.split = False
        self.split_pos = 0.5
        self.show_clipped = False
        self._drag: QPointF | None = None
        self._drag_split = False
        self.setAccessibleName("Picture")
        self.setMinimumSize(240, 180)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def set_result(self, after: np.ndarray, before: np.ndarray | None, clipped: np.ndarray | None,
                   note: str = "", before_clipped: np.ndarray | None = None, screen: tuple | None = None) -> None:
        self.after, self.before = screen or (to_qimage(after), to_qimage(before) if before is not None else None)
        self._clip_from = clipped, before, before_clipped
        self.note = note
        self.message = ""
        self.setAccessibleDescription(in_words(after))
        if self.fit:  # the size may be another one
            self.zoom_changed.emit(self.scale())
        self.update()

    def clear(self, message: str) -> None:
        """Take the picture away: another image is coming."""
        self.after = self.before = self.plain = self._clip_from = None
        self._clip_made = (None, None, (0.0, 0.0, 0.0))
        self.set_message(message)

    def set_plain(self, view: tuple | None) -> None:
        """The image without the film, shown while a picker waits for a click."""
        self.plain = view if self.picking else None
        self.update()

    def _clips(self) -> tuple:
        """The overlays and shares, made the first time they are shown."""
        if self._clip_from is not None:
            clipped, before, before_clipped = self._clip_from
            self._clip_from = None
            # from what is on the screen, as the picture itself would stay in memory for this alone
            pixels = np.frombuffer(self.after.constBits(), np.uint8).reshape(self.after.height(), self.after.width(), 4)
            over, shares = clip_overlay(pixels[..., :3] / np.float32(255.0), clipped)
            self._clip_made = over, clip_overlay(before, before_clipped, film=False)[0] if before is not None else None, shares
        return self._clip_made

    @property
    def clip(self) -> QImage | None:
        return self._clips()[0]

    @property
    def clip_before(self) -> QImage | None:
        return self._clips()[1]

    @property
    def clip_shares(self) -> tuple[float, float, float]:
        """Of the film picture: too bright, too dark, sensor."""
        return self._clips()[2]

    def set_message(self, text: str) -> None:
        self.message = text
        self.setAccessibleDescription(text or self.accessibleDescription())
        self.update()

    def scale(self) -> float:
        if self.after is None:
            return 1.0
        if self.fit:
            return min(self.width() / self.after.width(), self.height() / self.after.height())
        return self.zoom

    def set_zoom(self, z: float | None) -> None:
        if z is None:
            self.fit = True
            self.pan = QPointF(0, 0)
        else:
            self.fit = False
            self.zoom = max(0.05, min(16.0, z))
        self.zoom_changed.emit(self.scale())
        self.update()

    def image_rect(self) -> QRectF:
        if self.after is None:
            return QRectF()
        s = self.scale()
        w, h = self.after.width() * s, self.after.height() * s
        return QRectF((self.width() - w) / 2 + self.pan.x(), (self.height() - h) / 2 + self.pan.y(), w, h)

    def paintEvent(self, ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(25, 25, 25))
        if self.after is not None:
            r = self.image_rect()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.scale() < 1.0)
            if self.plain is not None:
                p.drawImage(r, self.plain[0])
                if self.show_clipped and self.plain[1] is not None:
                    p.drawImage(r, self.plain[1])
            elif self.split and self.before is not None:
                sx = r.left() + r.width() * self.split_pos
                p.save()
                p.setClipRect(QRectF(r.left(), r.top(), sx - r.left(), r.height()))
                p.drawImage(r, self.before)
                if self.show_clipped and self.clip_before is not None:
                    p.drawImage(r, self.clip_before)
                p.restore()
                p.save()
                p.setClipRect(QRectF(sx, r.top(), r.right() - sx, r.height()))
                p.drawImage(r, self.after)
                if self.show_clipped and self.clip is not None:
                    p.drawImage(r, self.clip)
                p.restore()
                p.setPen(QPen(QColor(255, 255, 255, 220), 2))
                p.drawLine(QPointF(sx, r.top()), QPointF(sx, r.bottom()))
                p.drawText(QRectF(r.left() + 6, r.bottom() - 22, 120, 20), Qt.AlignmentFlag.AlignLeft, "before")
                p.drawText(QRectF(r.right() - 126, r.bottom() - 22, 120, 20), Qt.AlignmentFlag.AlignRight, "after")
            else:
                p.drawImage(r, self.after)
                if self.show_clipped and self.clip is not None:
                    p.drawImage(r, self.clip)
        if self.message:
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            if self.after is not None:  # readable on top of a picture
                p.fillRect(p.boundingRect(self.rect().adjusted(20, 20, -20, -20), flags, self.message).adjusted(-10, -6, 10, 6), QColor(20, 20, 20, 200))
            p.setPen(QColor(220, 220, 220))
            p.drawText(self.rect().adjusted(20, 20, -20, -20), flags, self.message)
        if self.after is not None:  # what the picture is made with
            text = PLAIN_NOTE if self.plain is not None else self.note
            if text:
                text = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self.width() - 40)
                br = p.fontMetrics().boundingRect(text)
                box = QRectF(10, 10, min(br.width() + 20, self.width() - 20), br.height() + 10)
                p.fillRect(box, QColor(20, 20, 20, 170))
                p.setPen(QColor("white"))
                p.drawText(box, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine, text)
        if self.show_clipped and self.after is not None:
            f = QFont(self.font())
            p.setFont(f)
            x, h = 10.0, p.fontMetrics().height() + 8
            for text, rgba in self.clip_readout():
                box = QRectF(x, 44, p.fontMetrics().horizontalAdvance(text) + 14, h)
                p.fillRect(box, QColor(20, 20, 20, 200))
                p.setPen(QColor(*rgba[:3]).lighter(130))
                p.drawText(box, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine, text)
                x += box.width()
        p.end()

    def clip_readout(self) -> list[tuple[str, tuple[int, int, int, int]]]:
        """Shares of the picture shown, in the overlay's colours."""
        shares = self.clip_shares if self.plain is None else (0.0, 0.0, self.plain[2])
        pct = [f"{x:.1%}" if x == 0 or x >= 0.0005 else "<0.1%" for x in shares]
        if self.plain is not None:
            return [(f"sensor {pct[2]}", SENSOR_RGBA)]
        return [(f"white {pct[0]}", BRIGHT_RGBA), (f"black {pct[1]}", DARK_RGBA), (f"sensor {pct[2]}", SENSOR_RGBA)]

    # ------------------------------------------------------------ mouse

    def _near_split(self, x: float) -> bool:
        r = self.image_rect()
        return self.split and abs(x - (r.left() + r.width() * self.split_pos)) < 8

    def set_picking(self, on: bool) -> None:
        """The next click picks a spot.  Right-click or Esc cancels."""
        if on == self.picking:
            return
        self.picking = on
        self.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        if on:
            self.setFocus()
        else:
            self.set_plain(None)
            self.pick_ended.emit()

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        if self.picking and ev.key() == Qt.Key.Key_Escape:
            self.set_picking(False)
        else:
            super().keyPressEvent(ev)

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if self.picking:
            r, p = self.image_rect(), ev.position()
            if ev.button() == Qt.MouseButton.LeftButton:
                if not r.contains(p):
                    return
                self.picked.emit((p.x() - r.left()) / r.width(), (p.y() - r.top()) / r.height())
            self.set_picking(False)
            return
        self._drag = ev.position()
        self._drag_split = self._near_split(ev.position().x())

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if self.picking:
            return
        self.setCursor(Qt.CursorShape.SplitHCursor if self._near_split(ev.position().x()) else Qt.CursorShape.ArrowCursor)
        if self._drag is None:
            return
        if self._drag_split:
            r = self.image_rect()
            if r.width() > 0:
                self.split_pos = min(1.0, max(0.0, (ev.position().x() - r.left()) / r.width()))
        elif not self.fit:
            self.pan += ev.position() - self._drag
            self._drag = ev.position()
        self.update()

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        self._drag = None
        self._drag_split = False

    def wheelEvent(self, ev) -> None:  # noqa: N802
        # 120 per wheel notch; trackpads and fine wheels send smaller amounts
        self.zoom_by(WHEEL_ZOOM ** (ev.angleDelta().y() / 120), ev.position())

    def event(self, ev) -> bool:
        # trackpad pinch on macOS and Linux; Windows sends it as wheel events
        if ev.type() == QEvent.Type.NativeGesture and ev.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self.zoom_by(max(0.1, 1 + ev.value()), ev.position())
            return True
        return super().event(ev)

    def zoom_by(self, f: float, pos: QPointF) -> None:
        """Zoom by a factor; the spot of the picture at ``pos`` stays in place."""
        if self.after is None or f == 1:
            return
        old = self.scale()
        r = self.image_rect()
        rel = QPointF((pos.x() - r.left()) / old, (pos.y() - r.top()) / old)
        self.fit = False
        self.zoom = max(0.05, min(16.0, old * f))
        nr = self.image_rect()
        self.pan += QPointF(pos.x() - (nr.left() + rel.x() * self.zoom), pos.y() - (nr.top() + rel.y() * self.zoom))
        self.zoom_changed.emit(self.zoom)
        self.update()


class CutLabel(QLabel):
    """One line that ends in an ellipsis where the place is too small.  It never widens the window."""

    def __init__(self) -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, super().sizeHint().height())

    minimumSizeHint = sizeHint  # noqa: N815

    def paintEvent(self, ev) -> None:  # noqa: N802
        r = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, r.width())
        QPainter(self).drawText(r, self.alignment() | Qt.AlignmentFlag.AlignVCenter, text)


class Caption(QWidget):
    """Below the picture: what it shows, and what is being done for the next one."""

    def __init__(self) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 6, 4)
        self.state, self.detail = CutLabel(), CutLabel()
        texts = QVBoxLayout()
        texts.setSpacing(0)
        for lab in (self.state, self.detail):
            texts.addWidget(lab)
        lay.addLayout(texts, 1)
        self.work = QWidget()
        self.work.setFixedWidth(200)
        self.step, self.bar = QLabel(), QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName("Preview progress")
        work = QVBoxLayout(self.work)
        work.setContentsMargins(0, 0, 0, 0)
        work.setSpacing(2)
        work.addWidget(self.step)
        work.addWidget(self.bar)
        self.setMinimumHeight(self.work.sizeHint().height() + 8)  # the picture must not move when it appears
        self.work.hide()
        lay.addWidget(self.work)
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(PROGRESS_AFTER_MS)
        self._delay.timeout.connect(self.work.show)

    def set_state(self, state: str, text: str, detail: str) -> None:
        self.state.setText(text)
        self.state.setStyleSheet(theme.ERROR if state in ("blocked", "failed") else "")
        self.detail.setText(detail)
        self.detail.setToolTip(detail)
        if state != "busy":
            self._delay.stop()
            self.work.hide()
        elif self.work.isHidden() and not self._delay.isActive():
            self._delay.start()

    def set_progress(self, step: str, share: float) -> None:
        done = min(99, int(share * 100))
        self.step.setText(f"{step}, {done}%" if done else step)
        self.bar.setRange(0, 100 if done else 0)  # 0 to 0 is a moving bar
        self.bar.setValue(done)


class PreviewPane(QWidget):
    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QToolBar()  # has a menu for what doesn't fit in a narrow window
        bar.setContentsMargins(6, 4, 6, 0)
        self.canvas = PreviewCanvas()

        def tb(text, tip, checkable=False):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setCheckable(checkable)
            b.setAutoRaise(True)
            bar.addWidget(b)
            return b

        self.fit_btn = tb("Fit", "Fit to window")
        self.fit_btn.clicked.connect(lambda: self.canvas.set_zoom(None))
        self.full_btn = tb("100%", "One preview pixel per screen pixel. The preview is smaller than the export unless the preview scale is 1")
        self.full_btn.clicked.connect(lambda: self.canvas.set_zoom(1.0))
        self.double_btn = tb("200%", "One preview pixel on 2×2 screen pixels")
        self.double_btn.clicked.connect(lambda: self.canvas.set_zoom(2.0))
        self.split_btn = tb("Before/after", "Drag the divider. Before: the photo with only Exposure applied, without white balance, tone, lens correction or film", True)
        self.split_btn.toggled.connect(self._split)
        self.clip_btn = tb("Clipping", "Red = full white in the film picture\nBlue = full black in the film picture\nMagenta = clipped in the RAW", True)
        self.clip_btn.toggled.connect(self._clip)
        self.zoom_label = QLabel("fit")
        bar.addWidget(self.zoom_label)
        self.info = CutLabel()
        self.info.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.info.setStyleSheet(theme.QUIET)
        bar.addWidget(self.info)
        lay.addWidget(bar)
        lay.addWidget(self.canvas, 1)
        self.caption = Caption()
        lay.addWidget(self.caption)
        self.canvas.zoom_changed.connect(lambda z: self.zoom_label.setText(f"Zoom {z * 100:.0f}%" if self.canvas.after is not None else ""))

    def _split(self, on: bool) -> None:
        self.canvas.split = on
        self.canvas.update()

    def clear(self, message: str) -> None:
        self.canvas.clear(message)
        self.info.clear()
        self.zoom_label.clear()

    def set_result(self, out) -> None:
        """Show a render (``DisplayImage``)."""
        self.canvas.set_result(out.data, out.before, out.clipped, out.note, out.before_clipped, out.screen)
        h, w = out.data.shape[:2]
        self.info.setText(f"preview {w}×{h}")

    def _clip(self, on: bool) -> None:
        self.canvas.show_clipped = on
        self.canvas.update()
