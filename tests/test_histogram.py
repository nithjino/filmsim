"""The histogram panel."""

import numpy as np
import pytest

from filmsim.gui.main_window import MainWindow
from filmsim.gui.widgets.histogram import Histogram, count_levels
from filmsim.gui.widgets.preview import to_qimage


@pytest.mark.parametrize("shape", [(7, 5, 3), (900, 1201, 3)])  # one piece, and shared out over threads
def test_levels_are_counted_per_channel(shape):
    rgb = np.random.default_rng(1).random(shape).astype(np.float32) * 1.2 - 0.1
    want = np.floor(np.clip(rgb, 0, 1) * 255 + 0.5).astype(int)
    got = count_levels(to_qimage(rgb))
    for c in range(3):
        np.testing.assert_array_equal(got[c], np.bincount(want[..., c].ravel(), minlength=256))


def test_clipped_areas_do_not_flatten_the_rest(qtbot):
    w = Histogram()
    qtbot.addWidget(w)
    levels = np.zeros((3, 256), np.int64)
    levels[:, 255], levels[:, 100] = 100000, 50
    w.set_levels(levels)
    assert w.heights()[0, 100] == 1 and w.heights()[0, 255] == 1
    w.set_levels(np.where(np.arange(256) == 0, 9, 0) * np.ones((3, 1), np.int64))  # all black
    assert w.heights()[0, 0] == 1
    w.resize(300, 150)
    assert not w.grab().isNull()


def test_the_window_shows_the_histogram_of_the_preview(qtbot):
    w = MainWindow()
    w._skip_close_check = True
    qtbot.addWidget(w)
    w.resize(1500, 950)
    w.show()
    w.start.chart_btn.click()
    qtbot.waitUntil(lambda: w.histogram.levels is not None, timeout=60000)
    n = w.preview.canvas.after.width() * w.preview.canvas.after.height()
    assert (w.histogram.levels.sum(axis=1) == n).all()
    a, b = w.docks["histogram"].geometry(), w.docks["inspector"].geometry()
    assert b.top() > a.bottom() and abs(b.left() - a.left()) < 3
