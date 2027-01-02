"""Preset browser: a search over all presets, tabs per type, what is known of the chosen one, and file actions in a right-click menu.

A click on a heading closes its group.  Films can carry a small picture each: the open photo on that film, see ``film_pictures.py``.

Built-ins are read-only; a user preset that shadows a
built-in id carries a warning.  New / Duplicate / Derive / Import write a
file to the user preset directory straight away (file operations are not on
the undo stack); edits to preset contents are.
"""

from __future__ import annotations

import copy
import os
import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QFontMetrics, QImage, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...presets import jsonio, paths, sidecar
from ...presets.groups import group_of, grouped, inherited, is_paper
from ...presets.library import PresetEntry, entry_from_data, load_file, new_entry, write_atomic
from ...presets.tags import SECTIONS, clean, processes_of, tags_of
from ...presets.templates import derived_preset, new_preset
from ...schema.models import PRESET_ID_PATTERN, TYPE_DIRS
from .. import theme
from ..document import Document
from .image_strip import EnterList
from .tag_filter import TagFilter, TagMenu

PAPER = "paper"  # a tab of its own: stocks that are printed on, not exposed in a camera
TABS = (("stock", "Film"), ("development", "Development"), ("output", "Output"), (PAPER, "Paper"), ("session", "Sessions"))
RESET = {"stock": "Reset film", "development": "Reset development", "output": "Reset output", PAPER: "Reset paper", "session": "Reset session"}  # not the photo's adjustments
PID, SPEED, PROCESS, USED, CLOSED, COUNT = (Qt.ItemDataRole.UserRole + i for i in range(6))  # what a row holds besides its text; CLOSED and COUNT are for headings
PICTURE = QSize(72, 48)
REFS = (("inherits",), ("film", "stock"), ("film", "development"), ("output",), ("print", "paper_stock"), ("print", "paper_development"))  # where a preset names another


def ask_id(parent, title: str, default: str, lib) -> str | None:
    while True:
        text, ok = QInputDialog.getText(parent, title, "Preset id (kebab-case):", text=default)
        if not ok:
            return None
        text = text.strip()
        if not re.match(PRESET_ID_PATTERN, text):
            QMessageBox.warning(parent, title, "Use lowercase letters, digits and single hyphens, e.g. my-stock-400")
            continue
        existing = lib.get(text)
        if existing is not None:
            what = "is a built-in preset, which can't be replaced/modified" if existing.builtin else "already exists"
            QMessageBox.warning(parent, title, f"{text!r} {what}, please choose another id")
            continue
        return text


def developers(lib, preset_id: str) -> list[str]:
    """Names of a stock's developers, the preferred one first.  A stock that doesn't say takes its parent's.

    Polaroid's reagent is the same for all, so those stocks say what comes out instead: a print or a negative.
    """
    stock_id, seen = preset_id, set()
    while preset_id not in seen and (e := lib.get(preset_id)) is not None:
        seen.add(preset_id)
        ids = e.data.get("developers")
        if isinstance(ids, list):
            found = [lib.resolve(p).data for p in ids if (d := lib.get(p)) is not None and d.type == "development"]
            if any(d.get("process") == "Instant" for d in found):
                colour = str(lib.resolve(stock_id).data.get("process_type", "")).startswith("colour")
                return [f"{'Colour' if colour else 'B&W'} {'print' if d.get('reversal') else 'negative'}" for d in found]
            return list(dict.fromkeys((d.get("developer") or {}).get("name") or d.get("process") or d["id"] for d in found))
        preset_id = e.inherits or ""
    return []


def speed(lib, e: PresetEntry) -> str:
    """"ISO 100" for a film, "" for other presets and where it isn't known."""
    iso = inherited(lib, e.id, "box_iso") if e.type == "stock" and not is_paper(lib, e.id) else None
    return f"ISO {iso:g}" if isinstance(iso, (int, float)) else ""


class PresetList(EnterList):
    fold = Signal(object, bool)  # a row, close its group or open it: the arrow keys, as in a tree

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        if ev.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right) and self.currentItem() is not None:
            self.fold.emit(self.currentItem(), ev.key() == Qt.Key.Key_Left)
        else:
            super().keyPressEvent(ev)


class Rows(QStyledItemDelegate):
    """An arrow for a heading.  A check mark for what is in use, the film's picture, the name, and the speed at the right."""

    def __init__(self, view: QListWidget, pictures: dict[str, QImage] | None = None):
        super().__init__(view)
        self.pictures = pictures  # by preset id, None while the rows have none.  The picture is None where the film can't be rendered

    def sizeHint(self, option, index):  # noqa: N802
        """Given here, because Qt's own rows are almost twice as high on Windows 11."""
        text = option.fontMetrics.height()
        return QSize(0, PICTURE.height() + 6 if self.pictures is not None and index.data(PID) is not None else text + 8)

    def paint(self, p: QPainter, option, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        name, opt.text = opt.text, ""
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, p, opt.widget)
        pid, pal, r = index.data(PID), opt.palette, opt.rect.adjusted(4, 0, -8, 0)
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        font = QFont(opt.font)
        font.setBold(pid is None or bool(index.data(USED)))
        p.setFont(font)
        quiet = pal.color(QPalette.ColorRole.PlaceholderText)
        p.setPen(quiet)
        if speed := index.data(SPEED):
            p.drawText(r, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, speed)
            r.setRight(r.right() - p.fontMetrics().horizontalAdvance(speed) - 8)
        if pid is None:
            if (closed := index.data(CLOSED)) is not None:
                x, y = r.left() + 7.0, r.center().y() + 1.0
                p.setPen(QPen(quiet, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline([QPointF(x - 2, y - 4), QPointF(x + 2, y), QPointF(x - 2, y + 4)] if closed
                               else [QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
                p.setPen(quiet)
            r.setLeft(r.left() + 18)  # in line with the names
        else:
            if index.data(USED):
                x, y = r.left() + 2.0, r.center().y() + 1.0
                p.setPen(QPen(pal.accent().color(), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline([QPointF(x, y), QPointF(x + 3.5, y + 3.5), QPointF(x + 10, y - 4)])
            r.setLeft(r.left() + 18)
            if self.pictures is not None:
                place = QRect(r.left(), r.top() + 3, PICTURE.width(), PICTURE.height())
                pic = self.pictures.get(pid)
                if pic is None:
                    p.fillRect(place, pal.alternateBase())
                    if pid in self.pictures:
                        p.setFont(opt.font)
                        p.setPen(quiet)
                        p.drawText(place, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, "No preview")
                        p.setFont(font)
                else:
                    size = pic.size().scaled(PICTURE, Qt.AspectRatioMode.KeepAspectRatio)
                    p.drawImage(QRectF(place.x() + (place.width() - size.width()) / 2, place.y() + (place.height() - size.height()) / 2,
                                       size.width(), size.height()), pic)
                r.setLeft(place.right() + 10)
            p.setPen(pal.color(QPalette.ColorRole.Text))
        if count := index.data(COUNT):  # of a heading
            p.setFont(opt.font)
            p.drawText(r.adjusted(QFontMetrics(font).horizontalAdvance(name) + 6, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, str(count))
            p.setFont(font)
        line = p.fontMetrics().height()
        process = index.data(PROCESS) if pid is not None and self.pictures is not None else None
        if process:
            r = QRect(r.left(), r.center().y() - line, r.width(), line)
        p.drawText(r, Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, r.width()))
        if process:
            p.setFont(opt.font)
            p.setPen(quiet)
            r.translate(0, line)
            p.drawText(r, Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(process, Qt.TextElideMode.ElideRight, r.width()))
        p.restore()


class PresetBrowser(QWidget):
    activated = Signal(str, str)  # tab (a preset type, or "paper"), id.  One that is in use already is reset
    edit_requested = Signal(str)  # a film's id: change it in the Stock mode
    looked = Signal()  # other films may be in view

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 2, 2, 2)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search presets")
        self.search.setAccessibleName("Search presets")
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("Searches all tabs by name, id, group and developer")
        self.search.textChanged.connect(self._searched)
        lay.addWidget(self.search)
        self.tabs = QTabWidget()
        self.lists: dict[str, QListWidget] = {}
        self.pictures: dict[str, QImage | None] = {}  # of the films, for the open photo
        self.closed: set[str] = set()  # groups, as "tab/heading"
        self._used: dict[str, str | None] = {}  # by tab, what is in use there
        self._has_photo = False
        self._look = QTimer(self)
        self._look.setSingleShot(True)
        self._look.setInterval(150)  # not for every film that is scrolled past
        self._look.timeout.connect(self.looked)
        for t, title in TABS:
            lw = PresetList()
            lw.setAccessibleName(title)
            lw.setItemDelegate(Rows(lw))
            lw.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # long names are cut off, and whole in the tooltip
            lw.itemActivated.connect(lambda item, tt=t: self._use(item, tt))  # a double click or Enter
            # later: the list is filled again, and Qt is still busy with the click
            lw.itemClicked.connect(lambda it, tt=t: it.data(PID) is None and QTimer.singleShot(0, self, lambda name=it.text(): self._fold(tt, name)))
            lw.fold.connect(lambda it, close, tt=t: self._fold(tt, self._heading_of(it), close))
            lw.currentItemChanged.connect(lambda *_: self._show_details())
            lw.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            lw.customContextMenuRequested.connect(lambda pos, w=lw: self._show_menu(w, pos))
            self.lists[t] = lw
            page: QWidget = lw
            if t == "stock":  # only films have tags
                page = QWidget()
                self.tags = TagFilter()
                self.tags.changed.connect(self.refresh)
                pl = QVBoxLayout(page)
                pl.setContentsMargins(0, 0, 0, 0)
                pl.setSpacing(0)
                row = QHBoxLayout()
                row.addWidget(self.tags, 1)
                self.pictures_btn = QToolButton()
                self.pictures_btn.setText("Previews")
                self.pictures_btn.setCheckable(True)
                self.pictures_btn.setChecked(True)
                self.pictures_btn.setToolTip("Show the open photo on each film, small. They show colour and tone, not grain")
                self.pictures_btn.toggled.connect(self._show_pictures)
                row.addWidget(self.pictures_btn)
                pl.addLayout(row)
                self.pictures_note = QLabel("Previews show colour and tone, not grain")
                self.pictures_note.setStyleSheet(theme.QUIET)
                self.pictures_note.setContentsMargins(4, 0, 0, 4)
                pl.addWidget(self.pictures_note)
                pl.addWidget(lw)
                lw.verticalScrollBar().valueChanged.connect(lambda _: self._look.start())
            self.tabs.addTab(page, title)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self._details())
        self.tabs.currentChanged.connect(lambda _: (self._show_details(), self._look.start()))
        self.setToolTip("Double-click or press Enter to use. Right-click for more. ✓ in use · ⚠ replaces a built-in · ● unsaved")
        self._show_pictures()
        self.refresh()

    # ------------------------------------------------------------ state

    @property
    def lib(self):
        return self.doc.library

    # ------------------------------------------------------------ the chosen preset

    def _details(self) -> QWidget:
        """Below the lists: what is known of the chosen preset, and what can be done with it."""
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(8, 8, 8, 8)
        self.name_label, self.facts, self.tags_label = QLabel(), QLabel(), QLabel()
        font = self.name_label.font()
        font.setBold(True)
        self.name_label.setFont(font)
        for lab in (self.name_label, self.facts, self.tags_label):
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.TextFormat.PlainText)
            col.addWidget(lab)
        for lab in (self.facts, self.tags_label):
            lab.setStyleSheet(theme.QUIET)
        row = QHBoxLayout()
        self.use_btn, self.edit_btn = QPushButton(), QPushButton("Edit in Stock")
        self.use_btn.clicked.connect(self._use_or_reset)
        self.edit_btn.setToolTip("Use this film and change its layers")
        self.edit_btn.clicked.connect(lambda: (e := self._chosen()) is not None and self.edit_requested.emit(e.id))
        row.addWidget(self.use_btn, 1)
        row.addWidget(self.edit_btn, 1)
        col.addLayout(row)
        return box

    def _chosen(self) -> PresetEntry | None:
        """The selected preset of this tab, or else the one in use."""
        return self.current_entry() or self.lib.get(self._used.get(self.current_tab()))

    def _show_details(self) -> None:
        e, tab = self._chosen(), self.current_tab()
        for w in (self.name_label, self.facts, self.tags_label, self.use_btn):
            w.setVisible(e is not None)
        self.edit_btn.setVisible(e is not None and tab == "stock")
        if e is None:
            return
        self.name_label.setText(e.name)
        facts = [group_of(self.lib, e), speed(self.lib, e), " / ".join(developers(self.lib, e.id)) if e.type == "stock" else "",
                 "Built-in, read-only" if e.builtin else f"Based on {e.inherits}" if e.inherits else "", "Not saved" if e.dirty else ""]
        self.facts.setText(" · ".join(f for f in facts if f))
        self.tags_label.setText(", ".join(tags_of(self.lib, e.id)) if tab == "stock" else "")
        self.tags_label.setVisible(bool(self.tags_label.text()))
        used = e.id in self.in_use()
        self.use_btn.setText(RESET[tab] if used else "Use")
        self.use_btn.setToolTip("Put back this preset's saved values, can be undone" if used else "Double-click or Enter does the same")

    def _use_or_reset(self) -> None:
        if (e := self._chosen()) is not None:
            self.activated.emit(self.current_tab(), e.id)

    # ------------------------------------------------------------ pictures of the films

    def set_photo(self, there: bool) -> None:
        """Another photo is being opened, or none."""
        self.pictures.clear()
        self._has_photo = there
        self._show_pictures()

    def set_picture(self, preset_id: str, pic: QImage | None) -> None:
        self.pictures[preset_id] = pic
        self.lists["stock"].viewport().update()

    def _show_pictures(self) -> None:
        on, lw = self.pictures_btn.isChecked() and self._has_photo, self.lists["stock"]
        self.pictures_note.setVisible(on)
        rows = lw.itemDelegate()
        if on != (rows.pictures is not None):
            rows.pictures = self.pictures if on else None
            lw.doItemsLayout()
            if lw.currentItem() is not None:
                lw.scrollToItem(lw.currentItem())
        self._look.start()

    def films_in_view(self) -> list[str]:
        """Those that need a picture, from the top."""
        lw = self.lists["stock"]
        if not lw.isVisible() or lw.itemDelegate().pictures is None:
            return []
        area = lw.viewport().rect()
        return [it.data(PID) for it in map(lw.item, range(lw.count())) if it.data(PID) is not None and lw.visualItemRect(it).intersects(area)]

    def resizeEvent(self, ev) -> None:  # noqa: N802
        super().resizeEvent(ev)
        self._look.start()

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        self._look.start()

    # ------------------------------------------------------------ the lists

    def current_tab(self) -> str:
        return TABS[self.tabs.currentIndex()][0]

    def current_type(self) -> str:
        t = self.current_tab()
        return "stock" if t == PAPER else t

    def tab_of(self, entry: PresetEntry) -> str:
        return PAPER if entry.type == "stock" and is_paper(self.lib, entry.id) else entry.type or "stock"

    def _use(self, item: QListWidgetItem, tab: str) -> None:
        """What is in use already stays as it is: an extra click must not drop any edits.  The button resets it."""
        pid = item.data(PID)
        if pid is not None and not item.data(USED):  # None: a heading
            self.activated.emit(tab, pid)

    def current_entry(self) -> PresetEntry | None:
        item = self.lists[self.current_tab()].currentItem()
        return self.lib.get(item.data(PID)) if item else None

    def in_use(self) -> set[str]:
        s = self.doc.sres.session.data
        film = s.get("film") or {}
        entry = self.lib.get(self.doc.session_id)
        origin = (entry.data.get("based_on") if entry.image is not None else entry.inherits) if entry is not None else None
        used = {self.doc.session_id, origin, film.get("stock"), film.get("development"), s.get("output")}
        out = self.doc.sres.parts.get("output")
        if out is not None and isinstance(out.data.get("print"), dict):
            used |= {out.data["print"].get("paper_stock"), out.data["print"].get("paper_development")}
        return {u for u in used if isinstance(u, str)}

    def _searched(self) -> None:
        self.refresh()
        if self.search.text().strip() and not self._found(self.current_tab()) and not (self.current_tab() == "stock" and self.tags.chosen):  # go where the matches are
            i = next((i for i, (t, _) in enumerate(TABS) if self._found(t)), None)
            if i is not None:
                self.tabs.setCurrentIndex(i)

    def _found(self, tab: str) -> bool:
        lw = self.lists[tab]
        return any(lw.item(i).data(PID) for i in range(lw.count()))

    def _matches(self, e: PresetEntry, heading: str, devs: list[str]) -> bool:
        text = " ".join([e.id, e.name, heading, *devs]).lower()
        return all(w in text for w in self.search.text().lower().split())

    def _filtered(self, tab: str) -> bool:
        """Then only matches are listed, all of them: groups can't be closed."""
        return bool(self.search.text().strip() or (tab == "stock" and self.tags.chosen))

    def _heading_of(self, item: QListWidgetItem) -> str:
        lw = item.listWidget()
        return next(it.text() for it in map(lw.item, range(lw.row(item), -1, -1)) if it.data(PID) is None)

    def _fold(self, tab: str, heading: str, close: bool | None = None) -> None:
        """Close or open a group, without ``close`` the other way round."""
        key = f"{tab}/{heading}"
        if self._filtered(tab) or close == (key in self.closed):
            return
        self.closed ^= {key}
        self.refresh()
        lw = self.lists[tab]
        lw.setCurrentItem(next(it for it in map(lw.item, range(lw.count())) if it.data(PID) is None and it.text() == heading))

    def _fold_all(self, tab: str, close: bool) -> None:
        lw = self.lists[tab]
        keys = {f"{tab}/{it.text()}" for it in map(lw.item, range(lw.count())) if it.data(PID) is None}
        self.closed = self.closed | keys if close else self.closed - keys
        self.refresh()

    def refresh_if_changed(self) -> None:
        """After an edit.  Most are to the open photo, which isn't listed, and filling the lists is most of the work of one."""
        (used, old), (now_used, now) = self._made_from, self._contents()
        if used == now_used and len(old) == len(now) and all(a is b for a, b in zip(old, now, strict=True)):
            self._look.start()
        else:
            self.refresh()

    def _contents(self) -> tuple[set[str], list]:
        """What the lists are made from.  An edit gives a preset new data, it doesn't change the old (``SnapshotCommand``)."""
        return self.in_use(), [x for e in self.lib.entries.values() if e.image is None for x in (e, e.data, e.saved_text)]

    def refresh(self) -> None:
        self._made_from = self._contents()
        used = self._made_from[0]
        for t, lw in self.lists.items():
            cur = lw.currentItem().data(PID) if lw.currentItem() else None
            top = lw.verticalScrollBar().value()
            lw.blockSignals(True)
            lw.clear()
            rows: list[PresetEntry | str] = []
            known: dict[str, list[str]] = {}

            def devs_of(e: PresetEntry, known=known) -> list[str]:
                if e.id not in known:
                    known[e.id] = developers(self.lib, e.id) if e.type == "stock" else []
                return known[e.id]

            entries = [e for e in self.lib.by_type("stock" if t == PAPER else t) if self.tab_of(e) == t]
            tags = {e.id: tags_of(self.lib, e.id) for e in entries} if t == "stock" else {}
            if t == "stock":
                process = {e.id: processes_of(self.lib, e.id) for e in entries}
                offered = {e.id: [*tags[e.id], *(process[e.id] or devs_of(e))] for e in entries}
                self.tags.set_films(offered.values(), {d for e in entries if not process[e.id] for d in devs_of(e)})
                entries = [e for e in entries if self.tags.matches(offered[e.id])]
            filtered, here, counts = self._filtered(t), [], {}
            for heading, members in grouped(self.lib, entries):
                if members := [e for e in members if self._matches(e, heading, devs_of(e))]:
                    counts[heading] = len(members)
                    here += [e.id for e in members if e.id in used]
                    rows += [heading, *([] if f"{t}/{heading}" in self.closed and not filtered else members)]
            self._used[t] = here[0] if here else None
            if not rows and filtered:
                rows = ["No matches"]
            for e in rows:
                if isinstance(e, str):
                    it = QListWidgetItem(e)
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled)  # can't be selected
                    closed = f"{t}/{e}" in self.closed
                    it.setData(COUNT, counts.get(e))
                    if not filtered:
                        it.setData(CLOSED, closed)
                        it.setData(Qt.ItemDataRole.AccessibleTextRole, f"{e}, {counts[e]}, {'closed' if closed else 'open'}")
                    if closed and not filtered:
                        it.setData(SPEED, "In use" if any(group_of(self.lib, self.lib.get(i)) == e for i in here) else "")
                    elif t == "stock" and len(rows) > 1:
                        it.setData(SPEED, "ISO")
                    lw.addItem(it)
                    continue
                it = QListWidgetItem(e.name + (" ⚠" if e.shadows else "") + (" ●" if e.dirty else ""))
                it.setData(PID, e.id)
                it.setData(USED, e.id in used)
                if t == "stock":
                    it.setData(SPEED, speed(self.lib, e).removeprefix("ISO "))
                process = " / ".join(devs_of(e))
                it.setData(PROCESS, process)
                tip = [e.name, *([e.id] if e.id != e.name else []), *([process] if process else [])]
                if e.inherits and not e.builtin:  # what a built-in preset is made from is in its description
                    tip.append(f"Based on {e.inherits}")
                if e.data.get("notes"):
                    tip.append(str(e.data["notes"]))
                if tags.get(e.id):
                    tip.append(f"Tags: {', '.join(tags[e.id])}")
                tip.append(str(e.path) if e.path else "(not saved yet)")
                if e.shadows is not None:
                    tip.append(f"Replaces built-in {e.shadows.path}")
                it.setToolTip("\n".join(tip))
                if e.id in used:
                    it.setData(Qt.ItemDataRole.AccessibleTextRole, f"{it.text()}, in use")
                lw.addItem(it)
                if e.id == cur:
                    lw.setCurrentItem(it)
            lw.doItemsLayout()  # or there is nothing to scroll yet
            lw.verticalScrollBar().setValue(top)
            lw.blockSignals(False)
        self._show_details()
        self._look.start()

    def select(self, type_name: str, preset_id: str) -> None:
        e = self.lib.get(preset_id)
        tab = self.tab_of(e) if e is not None else type_name
        self.tabs.setCurrentIndex([t for t, _ in TABS].index(tab))
        lw = self.lists[tab]
        if not any(lw.item(i).data(PID) == preset_id for i in range(lw.count())):
            self.search.clear()  # it may be hiding the preset
            if tab == "stock":
                self.tags.clear()
            if e is not None:
                self._fold(tab, group_of(self.lib, e), close=False)
        for i in range(lw.count()):
            if lw.item(i).data(PID) == preset_id:
                lw.setCurrentRow(i)

    def menu(self, item: QListWidgetItem | None) -> QMenu:
        """The right-click menu for a row.  A heading or empty space has only what needs no preset."""
        m = QMenu(self)
        tab = self.current_tab()
        if item is not None and item.data(PID) is not None:
            self.lists[tab].setCurrentItem(item)
            e = self.current_entry()
            own = e is not None and not e.builtin
            m.addAction(RESET[tab] if item.data(USED) else "Use", self._use_or_reset)
            if tab == "stock" and e is not None:
                m.addAction("Edit in Stock", lambda: self.edit_requested.emit(e.id))
            m.addSeparator()
            m.addAction("Duplicate", self.duplicate)
            m.addAction("Derive", lambda: self.derive()).setToolTip("New preset based on this one")
            m.addAction("Rename", self.rename).setEnabled(own)  # built-in presets are read-only
            m.addAction("Delete", self.delete).setEnabled(own)
            if tab == "stock" and e is not None:
                m.addMenu(self._tag_menu(m, e))
            m.addSeparator()
            m.addAction("Export…", self.export)
            m.addAction("Reveal in file manager", self.reveal)
            m.addSeparator()
        for text, close in (("Close all groups", True), ("Open all groups", False)):
            m.addAction(text, lambda close=close: self._fold_all(tab, close)).setEnabled(not self._filtered(tab))
        m.addSeparator()
        m.addAction("New", self.new)
        m.addAction("Import…", self.import_)
        m.setToolTipsVisible(True)
        return m

    def _tag_menu(self, parent: QMenu, e: PresetEntry) -> QMenu:
        """The film's tags, to tick.  Built-in presets are read-only."""
        sub = TagMenu("Tags", parent)
        sub.setEnabled(not e.builtin)
        known = {t for tags in SECTIONS.values() for t in tags}
        known |= {t for x in self.lib.by_type("stock") for t in tags_of(self.lib, x.id)}
        sub.add_tags(known, tags_of(self.lib, e.id), lambda t, on: self.set_tag(e, t, on))
        sub.addSeparator()
        sub.addAction("New tag…", lambda: self.new_tag(e))
        return sub

    def _show_menu(self, lw: QListWidget, pos) -> None:
        m = self.menu(lw.itemAt(pos))
        m.exec(lw.viewport().mapToGlobal(pos))
        m.deleteLater()

    # ------------------------------------------------------------ helpers

    def _create(self, data: dict, activate: bool = True) -> PresetEntry | None:
        entry = new_entry(data)
        try:
            self.lib.save(entry, self.lib.path_for(entry))
        except OSError as e:
            QMessageBox.critical(self, "Save preset", str(e))
            return None
        entry.root = self.lib.user_root
        self.lib.add(entry)
        self.doc.library_changed.emit()
        self.doc.notify()
        self.select(entry.type or "stock", entry.id)
        if activate:
            self.activated.emit(self.tab_of(entry), entry.id)
        return entry

    # ------------------------------------------------------------ actions

    def new(self) -> None:
        t, tab = self.current_type(), self.current_tab()
        pid = ask_id(self, f"New {tab}", self.lib.unique_id(f"my-{tab}"), self.lib)
        if pid:
            data = new_preset(t, pid, pid)
            if tab == PAPER:
                data.update({"kind": "paper", "process_type": "bw_paper"})
            self._create(data)

    def duplicate(self) -> PresetEntry | None:
        e = self.current_entry()
        if e is None:
            return None
        pid = ask_id(self, "Duplicate", self.lib.unique_id(f"{e.id}-copy"), self.lib)
        if not pid:
            return None
        data = copy.deepcopy(e.data)
        data["id"] = pid
        data["name"] = pid
        return self._create(data)

    def derive(self, pid: str | None = None) -> PresetEntry | None:
        e = self.current_entry()
        if e is None:
            return None
        pid = pid or ask_id(self, f"Derive from {e.name}", self.lib.unique_id(f"{e.id}-variant"), self.lib)
        if not pid:
            return None
        return self._create(derived_preset(e.type or "stock", pid, e.id, pid))

    def set_tag(self, e: PresetEntry, tag: str, on: bool) -> None:
        """An edit to the preset like any other: it can be undone, and is saved with the preset."""
        now = tags_of(self.lib, e.id)
        if e.builtin or on == (tag in now):
            return
        new = [*now, tag] if on else [t for t in now if t != tag]
        self.doc.edit(e, f"{'Add' if on else 'Remove'} tag {tag}", lambda d: d.update(tags=new))

    def new_tag(self, e: PresetEntry) -> None:
        text, ok = QInputDialog.getText(self, "New tag", "Tag:")
        if ok and (tag := clean(text)):
            self.set_tag(e, tag, True)

    def rename(self) -> None:
        e = self.current_entry()
        if e is None or e.builtin:
            return
        pid = ask_id(self, f"Rename {e.id}", e.id, self.lib)
        if not pid or pid == e.id:
            return
        old_id, old_path = e.id, e.path
        new = new_entry({**e.data, "id": pid, "name": pid})
        try:  # before anything changes here
            self.lib.save(new, self.lib.path_for(new))
        except OSError as ex:
            QMessageBox.critical(self, "Rename", str(ex))
            return
        self.lib.remove(old_id)  # a built-in preset that it hid comes back
        e.data["id"] = e.data["name"] = e.id = pid
        e.path, e.root, e.saved_text, e.shadows, e.load_issues = new.path, new.root, new.saved_text, None, []
        self.lib.add(e)
        self._retarget_session(old_id, pid)
        if refs := self._used_by(old_id):
            QMessageBox.information(self, "Rename", f"These presets still use {old_id!r}: {', '.join(refs)}, update them by hand")
        self._unlink(old_path)
        self.doc.library_changed.emit()
        self.doc.notify()

    def _used_by(self, pid: str) -> list[str]:
        return [x.id for x in self.lib.entries.values() if x.image is None and any(paths.get(x.data, p) == pid for p in REFS)]

    def _unlink(self, path: Path | None) -> bool:
        try:
            if path is not None:
                path.unlink(missing_ok=True)
        except OSError as ex:
            QMessageBox.critical(self, "Delete preset", str(ex))
            return False
        return True

    def _retarget_session(self, old: str, new: str) -> None:
        entry = self.doc.session_entry
        s = self.doc.sres.session.data  # the reference may be inherited
        # inherited overrides stop applying once this session names another preset: keep them
        moved = {p: self.doc.effective_overrides(p[-1]) for p in (("film", "stock"), ("film", "development"), ("output",))
                 if paths.get(s, p) == old}
        for p in list(moved):  # a copy that differs from the preset stays as it is
            c = self.doc.sres.copies.get(p[-1])
            if c is not None and not sidecar.same_look(c, sidecar.snapshot(self.lib, new)):
                del moved[p]

        def fn(d: dict) -> None:
            if d.get("inherits") == old:
                d["inherits"] = new
            for p, ov in moved.items():
                paths.set_(d, p, new)
                if ov:
                    paths.set_(d, ("overrides", p[-1]), ov)

        self.doc.edit(entry, f"Use {self.doc.name_of(new)}", fn)

    def delete(self) -> None:
        e = self.current_entry()
        if e is None or e.builtin:
            return
        used = [] if e.shadows is not None else self._used_by(e.id)  # the built-in preset takes over
        what = f"Delete {e.id!r} ({e.path})? This cannot be undone" + (f"\n\nThese presets use it and will stop working: {', '.join(used)}" if used else "")
        if QMessageBox.question(self, "Delete preset", what) != QMessageBox.StandardButton.Yes:
            return
        if e.id in (self.doc.session_id, self.doc.session_entry.inherits):
            QMessageBox.warning(self, "Delete preset", "Cannot delete the session preset already in use")
            return
        if not self._unlink(e.path):
            return
        self.lib.remove(e.id)
        self.doc.library_changed.emit()
        self.doc.notify()

    def import_(self) -> None:
        fn, _ = QFileDialog.getOpenFileName(self, "Import preset", "", "Preset (*.json *.jsonc)")
        if not fn:
            return
        e = load_file(Path(fn))
        if e.type is None:
            QMessageBox.warning(self, "Import", "\n".join(i.message for i in e.load_issues))
            return
        if self.lib.get(e.id) is not None:
            pid = ask_id(self, "Import: id exists", self.lib.unique_id(e.id), self.lib)
            if not pid:
                return
            e.data["id"] = pid
        self._create(copy.deepcopy(e.data), activate=False)

    def export(self) -> None:
        e = self.current_entry()
        if e is None:
            return
        fn, _ = QFileDialog.getSaveFileName(self, "Export preset", f"{e.id}.json", "Preset (*.json)")
        if not fn:
            return
        if self.lib.factory_root(Path(fn)) is not None:
            QMessageBox.warning(self, "Export preset", "The built-in preset folder is read-only, choose another folder")
            return
        try:
            write_atomic(Path(fn), jsonio.format_preset(e.data))
        except OSError as ex:
            QMessageBox.critical(self, "Export preset", str(ex))

    def reveal(self) -> None:
        e = self.current_entry()
        if e is None:
            return
        target = e.path if e.path is not None else (self.lib.user_root.path / TYPE_DIRS[e.type or "stock"] if self.lib.user_root else None)
        if target is None:
            return
        if sys.platform == "win32":
            if target.is_file():
                subprocess.Popen(["explorer", "/select,", str(target)])
            else:
                target.mkdir(parents=True, exist_ok=True)
                os.startfile(str(target))  # type: ignore[attr-defined]
        else:
            folder = target.parent if target.is_file() else target
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])


__all__ = ["PresetBrowser", "ask_id", "entry_from_data"]
