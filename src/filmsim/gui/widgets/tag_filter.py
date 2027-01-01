"""Choosing tags: a menu that stays open while tags are ticked, and the filter above the film list, which has the processes and developers too."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QToolButton, QWidget

from ...presets.tags import DEVELOPER, in_sections


class TagMenu(QMenu):
    """Ticking a tag leaves the menu open, so that several can be chosen."""

    def _tick(self) -> bool:
        a = self.activeAction()
        if a is None or not a.isCheckable():
            return False
        if a.isEnabled():
            a.trigger()
        return True

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802 - Qt API
        if self.actionAt(ev.position().toPoint()) is not self.activeAction() or not self._tick():
            super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev) -> None:  # noqa: N802 - Qt API
        if ev.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) or not self._tick():
            super().keyPressEvent(ev)

    def add_tags(self, tags: Iterable[str], chosen: Iterable[str], toggled: Callable[[str, bool], None], developers: Iterable[str] = ()) -> None:
        chosen = set(chosen)
        for heading, members in in_sections(tags, developers):
            menu = self
            if heading == DEVELOPER:  # too many for this menu
                menu = TagMenu(heading, self)
                self.addMenu(menu)
            else:
                self.addSeparator()
                head = self.addAction(heading)  # not addSection: some styles leave its text out
                head.setEnabled(False)
            for t in members:
                a = menu.addAction(t.replace("&", "&&"))
                a.setData(t)
                a.setCheckable(True)
                a.setChecked(t in chosen)
                a.triggered.connect(lambda on, t=t: toggled(t, on))

    def tags(self) -> list[QAction]:
        return [x for a in self.actions() for x in (a.menu().actions() if a.menu() else [a]) if x.data()]


class TagFilter(QWidget):
    """The chosen tags; a film must have all of them."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.chosen: list[str] = []
        self._films: list[set[str]] = []  # the tags of each film
        self._developers: set[str] = set()  # those of the tags that are one
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.button = QToolButton()
        self.button.setText("Tags")
        self.button.setToolTip("Show only films with everything that is ticked")
        self.button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = TagMenu(self.button)
        self.menu.aboutToShow.connect(self._fill)
        self.button.setMenu(self.menu)
        lay.addWidget(self.button)
        self.text = QLabel()
        self.text.setWordWrap(True)
        lay.addWidget(self.text, 1)
        self.clear_button = QToolButton()
        self.clear_button.setText("Clear")
        self.clear_button.setToolTip("Show all films")
        self.clear_button.clicked.connect(self.clear)
        lay.addWidget(self.clear_button)
        self._show()

    def set_films(self, films: Iterable[Iterable[str]], developers: Iterable[str] = ()) -> None:
        """What there is to choose from.  A chosen tag that no film has any more is dropped."""
        self._films, self._developers = [set(f) for f in films], set(developers)
        there = set().union(*self._films)
        if any(t not in there for t in self.chosen):
            self.chosen = [t for t in self.chosen if t in there]
            self._show()

    def matches(self, tags: Iterable[str]) -> bool:
        return set(self.chosen) <= set(tags)

    def count(self, tag: str) -> int:
        """Films left when this tag is ticked as well."""
        want = {*self.chosen, tag}
        return sum(want <= f for f in self._films)

    def set_tag(self, tag: str, on: bool) -> None:
        if on != (tag in self.chosen):
            self.chosen = [*self.chosen, tag] if on else [t for t in self.chosen if t != tag]
            self._show()
            self.changed.emit()

    def clear(self) -> None:
        if self.chosen:
            self.chosen = []
            self._show()
            self.changed.emit()

    def _show(self) -> None:
        self.text.setText(", ".join(self.chosen) or "All films")
        self.text.setEnabled(bool(self.chosen))
        self.clear_button.setVisible(bool(self.chosen))

    def _fill(self) -> None:
        for a in self.menu.actions():
            if a.menu():
                a.menu().deleteLater()  # clear() leaves it
        self.menu.clear()
        self.menu.add_tags(set().union(*self._films), self.chosen, self._ticked, self._developers)
        self._count()

    def _ticked(self, tag: str, on: bool) -> None:
        self.set_tag(tag, on)
        self._count()

    def _count(self) -> None:
        for a in self.menu.tags():
            t = a.data()
            n = self.count(t)
            a.setText(f"{t.replace('&', '&&')}  ({n})")
            a.setEnabled(n > 0 or t in self.chosen)
