"""Zoom with the mouse wheel and trackpad."""

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QNativeGestureEvent, QPointingDevice, QWheelEvent
from PySide6.QtWidgets import QApplication

from filmsim.gui.widgets.preview import PreviewCanvas
from filmsim.io.raw import chart_source
from test_gui import no_dialogs, win  # noqa: F401 - fixtures
from test_window import raws, w  # noqa: F401 - fixtures

POS = QPointF(300, 100)


@pytest.fixture
def canvas(qtbot):
    c = PreviewCanvas()
    qtbot.addWidget(c)
    c.resize(400, 300)
    img = np.zeros((300, 400, 3), np.float32)
    c.set_result(img, None, None)
    return c


def wheel(c, dy, dx=0):
    ev = QWheelEvent(POS, POS, QPoint(), QPoint(dx, dy), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(c, ev)


def spot(c):
    r = c.image_rect()
    return (POS.x() - r.left()) / r.width(), (POS.y() - r.top()) / r.height()


def test_wheel_zooms_by_the_scroll_amount(canvas):
    before = spot(canvas)
    wheel(canvas, 120)
    notch = canvas.scale()
    assert 1.05 < notch < 1.1
    assert spot(canvas) == pytest.approx(before)
    wheel(canvas, -120)
    assert canvas.scale() == pytest.approx(1)
    for _ in range(30):  # a trackpad: many small amounts
        wheel(canvas, 4)
    assert canvas.scale() == pytest.approx(notch)


def test_sideways_scroll_does_not_zoom(canvas):
    wheel(canvas, 0, 120)
    assert canvas.fit and canvas.scale() == 1


def test_pinch_zooms(canvas):
    before = spot(canvas)
    ev = QNativeGestureEvent(Qt.NativeGestureType.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(), 2, POS, POS, POS, 0.02, QPointF())
    assert ev.type() == QEvent.Type.NativeGesture
    QApplication.sendEvent(canvas, ev)
    assert canvas.scale() == pytest.approx(1.02)
    assert spot(canvas) == pytest.approx(before)


def test_label_follows_the_picture_size_at_fit(canvas):
    seen = []
    canvas.zoom_changed.connect(seen.append)
    canvas.set_result(np.zeros((600, 800, 3), np.float32), None, None)
    assert seen == [0.5]


def test_changing_the_image_goes_back_to_fit(w, raws, qtbot, monkeypatch):  # noqa: F811
    monkeypatch.setattr("filmsim.gui.render_controller.open_source", lambda *_: chart_source(40, 60))
    c = w.preview.canvas
    w.open_image(str(raws / "a.raf"))
    qtbot.waitUntil(lambda: c.after is not None and not w.renderer._busy, timeout=20000)
    c.set_zoom(2.0)
    c.pan = QPointF(30, 40)
    w.open_image(str(raws / "a.raf"))  # already open
    n = w.renderer.renders
    w.renderer.refresh()
    qtbot.waitUntil(lambda: w.renderer.renders > n, timeout=20000)
    assert not c.fit and c.zoom == 2.0
    w.step_image(1)
    assert w.doc.session_entry.image.name == "b.raf"
    assert c.fit and c.pan == QPointF(0, 0)
