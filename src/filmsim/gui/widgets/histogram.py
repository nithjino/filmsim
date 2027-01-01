"""Histogram of the picture shown."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ... import fast, parallel

COLOURS = (QColor(130, 35, 35), QColor(35, 115, 35), QColor(35, 50, 130))  # added together: grey where all three meet


def count_levels(img: QImage) -> np.ndarray:
    """How many pixels have each 8-bit value: (red, green, blue) × 256.  ``img`` is from ``to_qimage``."""
    h, w = img.height(), img.width()
    px = np.frombuffer(img.constBits(), np.uint32).reshape(h, w)
    parts: list[np.ndarray] = []

    def part(s):
        n = np.zeros((3, 256), np.int64)
        fast.count_levels(px[s].reshape(-1), n)
        parts.append(n)

    parallel.strips(part, h, h * w)
    return np.sum(parts, axis=0)


def in_words(levels: np.ndarray | None) -> str:
    """For a screen reader."""
    if levels is None or not levels.any():
        return "No picture"
    share = 100 * levels / levels.sum(axis=1, keepdims=True)
    quarters = share.mean(axis=0).reshape(4, 64).sum(axis=1)
    mean = share @ np.arange(256) / 255
    return ("From dark to bright, the quarters hold {:.0f}, {:.0f}, {:.0f} and {:.0f}% of the picture. ".format(*quarters)
            + "On average red is at {:.0f}, green at {:.0f} and blue at {:.0f}%".format(*mean))


class Histogram(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.levels: np.ndarray | None = None
        self.setAccessibleName("Histogram")
        self.setMinimumHeight(80)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.setToolTip("Red, green and blue in the picture shown, from black on the left to white on the right")

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(300, 160)

    def set_levels(self, levels: np.ndarray | None) -> None:
        self.levels = levels
        self.setAccessibleDescription(in_words(levels))
        self.update()

    def heights(self) -> np.ndarray | None:
        """0..1.  Full black and white don't set the scale: clipped areas would flatten everything else."""
        if self.levels is None:
            return None
        top = self.levels[:, 1:-1].max() or self.levels.max()
        return np.minimum(self.levels / max(top, 1), 1.0)

    def paintEvent(self, ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(30, 30, 30))
        w, h = self.width(), self.height()
        heights = self.heights()
        if heights is not None:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            p.setPen(Qt.PenStyle.NoPen)
            x = np.repeat(np.arange(257) * w / 256, 2)[1:-1]  # both edges of each bar
            for row, colour in zip(heights, COLOURS, strict=True):
                y = h - np.repeat(row, 2) * (h - 4)
                p.setBrush(colour)
                p.drawPolygon(QPolygonF([QPointF(0, h), *map(QPointF, x.tolist(), y.tolist()), QPointF(w, h)]))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        for i in (1, 2, 3):
            p.drawLine(QPointF(w * i / 4, 0), QPointF(w * i / 4, h))
        p.end()
