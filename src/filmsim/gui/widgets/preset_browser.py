"""Preset browser: a search over all presets, tabs per type, and file actions in a right-click menu.

Built-ins carry a lock and are read-only; a user preset that shadows a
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

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QStyledItemDelegate,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...presets import jsonio, paths, sidecar
from ...presets.groups import grouped, is_paper
from ...presets.library import PresetEntry, entry_from_data, load_file, new_entry, write_atomic
from ...presets.tags import SECTIONS, clean, tags_of
from ...presets.templates import derived_preset, new_preset
from ...schema.models import PRESET_ID_PATTERN, TYPE_DIRS
from ..document import Document
from .tag_filter import TagFilter, TagMenu

PAPER = "paper"  # a tab of its own: stocks that are printed on, not exposed in a camera
TABS = (("stock", "Film"), ("development", "Development"), ("output", "Output"), (PAPER, "Paper"), ("session", "Sessions"))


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


class LowRows(QStyledItemDelegate):
    """Rows as high as their text.  Qt 6.10 and newer make them almost twice as high on Windows 11, and the list is long."""

    def sizeHint(self, option, index):  # noqa: N802
        size = super().sizeHint(option, index)
        size.setHeight(option.fontMetrics.height() + 2)
        return size


class PresetBrowser(QWidget):
    activated = Signal(str, str)  # tab (a preset type, or "paper"), id

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 2, 2, 2)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search presets")
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("Searches all tabs by id, name, group and developer")
        self.search.textChanged.connect(self._searched)
        lay.addWidget(self.search)
        self.tabs = QTabWidget()
        self.lists: dict[str, QListWidget] = {}
        for t, title in TABS:
            lw = QListWidget()
            lw.setItemDelegate(LowRows(lw))
            lw.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # long names are cut off, and whole in the tooltip
            lw.itemDoubleClicked.connect(lambda item, tt=t: self._use(item, tt))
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
                pl.addWidget(self.tags)
                pl.addWidget(lw)
            self.tabs.addTab(page, title)
        lay.addWidget(self.tabs)
        hint = "Double-click to use. Double-click again to reset. Right-click for more. 🔒 built-in · ⚠ replaces a built-in · ● unsaved"
        self.setToolTip(hint)
        self.refresh()

    # ------------------------------------------------------------ state

    @property
    def lib(self):
        return self.doc.library

    def current_tab(self) -> str:
        return TABS[self.tabs.currentIndex()][0]

    def current_type(self) -> str:
        t = self.current_tab()
        return "stock" if t == PAPER else t

    def tab_of(self, entry: PresetEntry) -> str:
        return PAPER if entry.type == "stock" and is_paper(self.lib, entry.id) else entry.type or "stock"

    def _use(self, item: QListWidgetItem, tab: str) -> None:
        pid = item.data(Qt.ItemDataRole.UserRole)
        if pid is not None:  # not a heading
            self.activated.emit(tab, pid)

    def current_entry(self) -> PresetEntry | None:
        item = self.lists[self.current_tab()].currentItem()
        return self.lib.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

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
        return any(lw.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lw.count()))

    def _matches(self, e: PresetEntry, heading: str, devs: list[str]) -> bool:
        text = " ".join([e.id, e.name, heading, *devs]).lower()
        return all(w in text for w in self.search.text().lower().split())

    def refresh(self) -> None:
        used = self.in_use()
        for t, lw in self.lists.items():
            cur = lw.currentItem().data(Qt.ItemDataRole.UserRole) if lw.currentItem() else None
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
                self.tags.set_films(tags.values())
                entries = [e for e in entries if self.tags.matches(tags[e.id])]
            for heading, members in grouped(self.lib, entries):
                if members := [e for e in members if self._matches(e, heading, devs_of(e))]:
                    rows += [heading, *members]
            if not rows and (self.search.text().strip() or (t == "stock" and self.tags.chosen)):
                rows = ["No matches"]
            for e in rows:
                if isinstance(e, str):
                    it = QListWidgetItem(e)
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled)  # can't be selected
                    it.setForeground(self.palette().placeholderText())
                    lw.addItem(it)
                    continue
                text = ("🔒 " if e.builtin else "") + e.id + (" ⚠" if e.shadows else "") + (" ●" if e.dirty else "")
                devs = devs_of(e)
                named = e.name != e.id
                if named and not (devs and e.builtin):  # a built-in stock's name only repeats its id
                    text += f"  |  {e.name}"
                if devs:
                    text += f"  |  {' / '.join(devs)}"
                if e.inherits and not e.builtin:  # what a built-in preset is made from is in its description
                    text += f"   ⟵ {e.inherits}"
                it = QListWidgetItem(text)
                it.setData(Qt.ItemDataRole.UserRole, e.id)
                tip = [e.name] if named else []
                if e.data.get("notes"):
                    tip.append(str(e.data["notes"]))
                if tags.get(e.id):
                    tip.append(f"Tags: {', '.join(tags[e.id])}")
                tip.append(str(e.path) if e.path else "(not saved yet)")
                if e.shadows is not None:
                    tip.append(f"Shadows built-in {e.shadows.path}")
                it.setToolTip("\n".join(tip))
                if e.id in used:
                    f = QFont(it.font())
                    f.setBold(True)
                    it.setFont(f)
                lw.addItem(it)
                if e.id == cur:
                    lw.setCurrentItem(it)
            lw.blockSignals(False)

    def select(self, type_name: str, preset_id: str) -> None:
        e = self.lib.get(preset_id)
        tab = self.tab_of(e) if e is not None else type_name
        self.tabs.setCurrentIndex([t for t, _ in TABS].index(tab))
        lw = self.lists[tab]
        if not any(lw.item(i).data(Qt.ItemDataRole.UserRole) == preset_id for i in range(lw.count())):
            self.search.clear()  # it may be hiding the preset
            if tab == "stock":
                self.tags.clear()
        for i in range(lw.count()):
            if lw.item(i).data(Qt.ItemDataRole.UserRole) == preset_id:
                lw.setCurrentRow(i)

    def menu(self, item: QListWidgetItem | None) -> QMenu:
        """The right-click menu for a row.  A heading or empty space has only what needs no preset."""
        m = QMenu(self)
        tab = self.current_tab()
        if item is not None and item.data(Qt.ItemDataRole.UserRole) is not None:
            self.lists[tab].setCurrentItem(item)
            e = self.current_entry()
            own = e is not None and not e.builtin
            m.addAction("Use", lambda: self._use(item, tab))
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
        pid = pid or ask_id(self, f"Derive from {e.id}", self.lib.unique_id(f"{e.id}-variant"), self.lib)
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
        e.data["id"] = e.data["name"] = pid
        e.id = pid
        self.lib.entries.pop(old_id, None)
        self.lib.add(e)
        e.path = self.lib.path_for(e)
        self.lib.save(e, e.path)
        if old_path is not None and old_path != e.path and old_path.exists():
            old_path.unlink()
        refs = [x.id for x in self.lib.entries.values() if x.inherits == old_id and x.image is None]
        self._retarget_session(old_id, pid)
        if refs:
            QMessageBox.information(self, "Rename", f"These presets still inherit {old_id!r}: {', '.join(refs)}, update them by hand")
        self.doc.library_changed.emit()
        self.doc.notify()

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

        self.doc.edit(entry, f"Use {new}", fn)

    def delete(self) -> None:
        e = self.current_entry()
        if e is None or e.builtin:
            return
        if QMessageBox.question(self, "Delete preset", f"Delete {e.id!r} ({e.path})? This cannot be undone") != QMessageBox.StandardButton.Yes:
            return
        if e.id in (self.doc.session_id, self.doc.session_entry.inherits):
            QMessageBox.warning(self, "Delete preset", "Cannot delete the session preset already in use")
            return
        if e.path is not None and e.path.exists():
            e.path.unlink()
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
