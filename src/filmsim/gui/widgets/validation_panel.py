"""Errors and warnings: a notice for the status bar, which opens a window with the list.  Clicking one there jumps to its field."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHeaderView,
    QLabel,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...presets.issues import Issue
from .. import theme


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


class ValidationPanel(QWidget):
    activated = Signal(object)  # Issue

    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.summary = QLabel()
        lay.addWidget(self.summary)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Problems")
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["", "part", "preset", "field", "message"])
        self.tree.setRootIsDecorated(False)
        self.tree.header().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.tree.itemActivated.connect(self._act)
        self.tree.itemClicked.connect(self._act)
        lay.addWidget(self.tree)
        self.issues: list[Issue] = []

    def set_issues(self, issues: list[Issue]) -> None:
        self.issues = sorted(issues, key=lambda i: (not i.is_error, i.target or "", i.path))
        self.tree.clear()
        n_err = self.errors()
        n_warn = len(issues) - n_err
        self.summary.setText(
            "No problems" if not issues else f"{_count(n_err, 'error')}, saving and rendering are blocked" if n_err
            else f"{_count(n_warn, 'warning')}, nothing is blocked"
        )
        self.summary.setStyleSheet(f"{theme.ERROR} font-weight: bold;" if n_err else "")
        for i in self.issues:
            it = QTreeWidgetItem(["✖" if i.is_error else "⚠", i.target or "", i.preset_id or "", i.path, i.message])
            it.setForeground(0, self.palette().brightText() if i.is_error else self.palette().linkVisited())  # theme.ERROR and WARNING
            it.setData(0, Qt.ItemDataRole.UserRole, i)
            it.setToolTip(4, i.message)
            self.tree.addTopLevelItem(it)
        for c in range(4):
            self.tree.resizeColumnToContents(c)

    def errors(self) -> int:
        return sum(i.is_error for i in self.issues)

    def _act(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        self.activated.emit(item.data(0, Qt.ItemDataRole.UserRole))


class ValidationWindow(QDialog):
    """Stays open beside the main window, which it belongs to."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle("Problems")
        self.resize(760, 260)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.panel = ValidationPanel()
        lay.addWidget(self.panel)
        self.notice = QToolButton()
        self.notice.setAutoRaise(True)
        self.notice.setToolTip("Show the list of problems")
        self.notice.clicked.connect(self.open)

    def open(self) -> None:
        """Without blocking the main window, unlike QDialog's own."""
        self.show()
        self.raise_()
        self.activateWindow()

    def set_issues(self, issues: list[Issue]) -> None:
        self.panel.set_issues(issues)
        n_err = self.panel.errors()
        n_warn = len(issues) - n_err
        parts = [_count(n, what) for n, what in ((n_err, "error"), (n_warn, "warning")) if n]
        self.notice.setText(", ".join(parts) or "No problems")
        self.notice.setStyleSheet(f"{theme.ERROR} font-weight: bold;" if n_err else theme.WARNING if n_warn else "")
