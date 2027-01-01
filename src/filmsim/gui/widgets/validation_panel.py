"""Errors and warnings: a notice for the status bar, which opens a window with the list.  Clicking one there jumps to its field."""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import cache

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
from ...presets.paths import Ident, IdPath
from ...schema import models
from .. import theme
from .form import CHOICE_LABELS, FIELD_LABELS, choice_label, field_label


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


@cache
def _field_names() -> set[str]:
    return {f for m in vars(models).values() if isinstance(m, type) and issubclass(m, models.Base) for f in m.model_fields}


def readable(message: str, name_of: Callable[[str], str]) -> str:
    """A message as the window says it: presets and settings by the names they have there, not by those in the files."""
    def setting(m: re.Match) -> str:
        key = m[0]
        return f'"{choice_label(key) if key in CHOICE_LABELS else field_label(key)}"' if key in CHOICE_LABELS or key in FIELD_LABELS or key in _field_names() else key

    message = re.sub(r"(?<![\w'/.])[a-z0-9]+(?:_[a-z0-9]+)+(?![\w'/.])", setting, message)
    return re.sub(r"'([\w.-]+)'", lambda m: f'"{name}"' if (name := name_of(m[1])) != m[1] else m[0], message)


def where(path: IdPath) -> str:
    """"Layers, blue, Grain": the steps to a setting, which the window has as headings."""
    steps = (s.key if isinstance(s, Ident) else s for s in path)
    return ", ".join(" > ".join(s) if isinstance(s, tuple) else str(s + 1) if isinstance(s, int) else field_label(s) if s in _field_names() else s for s in steps)


class ValidationPanel(QWidget):
    activated = Signal(object)  # Issue

    def __init__(self, name_of: Callable[[str], str] = str) -> None:
        super().__init__()
        self.name_of = name_of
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
            message = readable(i.message, self.name_of)
            it = QTreeWidgetItem(["✖" if i.is_error else "⚠", field_label(i.target or ""), self.name_of(i.preset_id or ""), where(i.idpath) or i.path, message])
            it.setForeground(0, self.palette().brightText() if i.is_error else self.palette().linkVisited())  # theme.ERROR and WARNING
            it.setData(0, Qt.ItemDataRole.UserRole, i)
            for c, text in ((2, i.preset_id or ""), (3, i.path), (4, message)):  # with the names in the files
                it.setToolTip(c, text)
            self.tree.addTopLevelItem(it)
        for c in range(4):
            self.tree.resizeColumnToContents(c)

    def errors(self) -> int:
        return sum(i.is_error for i in self.issues)

    def _act(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        self.activated.emit(item.data(0, Qt.ItemDataRole.UserRole))


class ValidationWindow(QDialog):
    """Stays open beside the main window, which it belongs to."""

    def __init__(self, parent: QWidget, name_of: Callable[[str], str]):
        super().__init__(parent)
        self.setWindowTitle("Problems")
        self.resize(760, 260)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.panel = ValidationPanel(name_of)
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
