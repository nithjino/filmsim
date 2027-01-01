"""Progress of the exports from the main window.

It stays beside the main window, where the next image can be edited and exported meanwhile.
Exports run one after the other.  Closing this window doesn't stop them.
"""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

SHOW_AFTER_MS = 300  # a quick export needs no window
MARGIN = 16  # pixels to the edges of the widget it is put on


class ExportWindow(QDialog):
    cancelled = Signal()  # stop the export that is running, the next one follows
    summary = Signal(str)  # for the status bar, "" when nothing is exported

    def __init__(self, parent: QWidget, over: QWidget):
        """``over``: it first appears in the lower right corner of that widget."""
        super().__init__(parent)
        self.over, self._placed = over, False
        self.names: deque[str] = deque()  # the running export and those waiting
        self.failures: list[str] = []
        self.setWindowTitle("Export")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # typing goes on in the main window
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.doing = QLabel()
        self.bar = QProgressBar()
        self.bar.setAccessibleName("Export progress")
        self.bar.setRange(0, 1000)
        self.waiting = QLabel()
        self.failed = QLabel()
        self.failed.setWordWrap(True)
        self.failed.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for w in (self.label, self.doing, self.bar, self.waiting, self.failed):
            lay.addWidget(w)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setToolTip("Stop this export, the ones waiting are still done")
        self.cancel_btn.clicked.connect(self._cancel)
        self.close_btn = QPushButton("Close")
        self.close_btn.setToolTip("Exports go on, click the progress in the status bar to see this window again")
        self.close_btn.clicked.connect(self.close)
        for b in (self.cancel_btn, self.close_btn):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space opens the next image, it must not press these
            b.setAutoDefault(False)
            row.addWidget(b)
        lay.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SHOW_AFTER_MS)
        self._timer.timeout.connect(self.open_beside)

    def add(self, name: str) -> None:
        """An export was started, or has to wait for those before it."""
        self.names.append(name)
        if len(self.names) == 1:
            self._begin()
            self._timer.start()
        else:
            self._show_waiting()

    def _begin(self) -> None:
        self.label.setText(self.names[0])
        self.doing.setText("")
        self.bar.setValue(0)
        self.cancel_btn.setEnabled(True)
        self._show_waiting()

    def _show_waiting(self) -> None:
        busy, n = bool(self.names), len(self.names) - 1
        for w in (self.label, self.doing, self.bar, self.cancel_btn):
            w.setVisible(busy)
        self.waiting.setText(f"{n} more waiting")
        self.waiting.setVisible(n > 0)
        self.failed.setText("\n".join(self.failures))
        self.failed.setVisible(bool(self.failures))
        self.adjustSize()
        self._summarise()

    def _summarise(self) -> None:
        n = len(self.names) - 1
        self.summary.emit(f"Export: {self.bar.value() // 10}%{f', {n} more waiting' if n > 0 else ''}" if self.names else "")

    def progress(self, share: float, doing: str) -> None:
        self.bar.setValue(round(1000 * share))
        if self.cancel_btn.isEnabled():
            self.doing.setText(doing)
        self._summarise()

    def finish(self, failure: str = "") -> None:
        """The running export has ended."""
        if not self.names:  # it was started without this window
            return
        self.names.popleft()
        if failure:
            self.failures.append(failure)
        if self.names:
            self._begin()
        else:
            self._timer.stop()
            self._show_waiting()
            if not self.failures:
                self.hide()
        if failure:  # shown here and not in a box of its own, which would block the main window
            self.open_beside()

    def _cancel(self) -> None:
        self.cancel_btn.setEnabled(False)
        self.doing.setText("Cancelling…")
        self.cancelled.emit()

    def open_beside(self) -> None:
        if not self._placed:
            self._placed = True
            self.adjustSize()
            corner = self.over.mapToGlobal(QPoint(self.over.width(), self.over.height()))
            self.move(corner - QPoint(self.width() + MARGIN, self.frameGeometry().height() + 2 * MARGIN))
        self.show()
        self.raise_()

    def hideEvent(self, ev) -> None:  # noqa: N802
        super().hideEvent(ev)
        if not ev.spontaneous():  # the failures were seen
            self.failures.clear()
            self.failed.hide()
