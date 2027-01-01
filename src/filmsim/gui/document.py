"""The editing document: library + current session + undo stack.

All model changes go through :meth:`Document.edit`, which pushes a snapshot
command on the ``QUndoStack``.  Presets are small, so storing before/after
copies of the edited file's data is simple and makes every edit undoable,
structural ones included.

An :class:`EditTarget` says where an edit to the stock / development / output
panel lands: in the session's ``overrides`` (default) or in the referenced
preset file itself.
"""

from __future__ import annotations

import copy
import time
import weakref
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack

from ..presets import jsonio, paths, sidecar
from ..presets.groups import developments_of, inherited
from ..presets.library import Library, PresetEntry
from ..presets.paths import IdPath
from ..presets.resolve import Resolution, merge_chain
from ..presets.session import ResolvedSession, SessionResolution, merged_overrides, resolve_session
from ..schema.models import FILM_FORMATS, FilmFormat

MERGE_WINDOW_S = 2.0
OVERRIDE_KINDS = ("stock", "development", "output")


class SnapshotCommand(QUndoCommand):
    def __init__(self, doc: Document, changes: list[tuple[PresetEntry, dict, dict]], text: str, merge_key: Any):
        super().__init__(text)
        self.doc = doc
        self.entries = [e for e, _, _ in changes]
        self.before = [b for _, b, _ in changes]
        self.after = [a for _, _, a in changes]
        self.merge_key = merge_key
        self.stamp = time.monotonic()
        self._first = True

    def id(self) -> int:  # noqa: A003 - Qt API
        return 1 if self.merge_key is not None else -1

    def mergeWith(self, other: QUndoCommand) -> bool:  # noqa: N802 - Qt API
        if (
            isinstance(other, SnapshotCommand)
            and other.entries == self.entries
            and other.merge_key == self.merge_key
            and other.stamp - self.stamp < MERGE_WINDOW_S
        ):
            self.after = other.after
            self.stamp = other.stamp
            return True
        return False

    def redo(self) -> None:
        self._put(self.after)

    def undo(self) -> None:
        self._put(self.before)

    def _put(self, data: list[dict]) -> None:
        for e, d in zip(self.entries, data, strict=True):
            e.data = copy.deepcopy(d)
        self.doc.notify()


class Document(QObject):
    changed = Signal()  # data changed (re-resolved)
    library_changed = Signal()  # presets added / removed / renamed
    session_switched = Signal()
    mode_changed = Signal(str)
    message = Signal(str)  # for the status bar

    def __init__(self, library: Library, session_id: str):
        super().__init__()
        self.library = library
        self.session_id = session_id
        self.undo_stack = QUndoStack(self)
        self.edit_mode = "override"  # or "preset"
        self.registry: dict[tuple[str, IdPath], weakref.ref] = {}
        self.sres: SessionResolution = resolve_session(library, session_id)
        self._current: dict[str, bool] = {}

    # ------------------------------------------------------------ state

    @property
    def session_entry(self) -> PresetEntry:
        e = self.library.get(self.session_id)
        assert e is not None
        return e

    def notify(self) -> None:
        self._current = {}
        self.sres = resolve_session(self.library, self.session_id)
        self.changed.emit()

    def set_session(self, session_id: str) -> None:
        self.session_id = session_id
        self._current = {}
        self.undo_stack.clear()
        self.sres = resolve_session(self.library, session_id)
        self.session_switched.emit()
        self.changed.emit()

    def set_edit_mode(self, mode: str) -> None:
        if mode != self.edit_mode:
            self.edit_mode = mode
            self.mode_changed.emit(mode)
            self.changed.emit()

    def dirty_entries(self) -> list[PresetEntry]:
        return [e for e in self.library.entries.values() if e.dirty]

    # ------------------------------------------------------------ editing

    def edit(self, entry: PresetEntry, text: str, fn: Callable[[dict], None], merge_key: Any = None) -> bool:
        before = copy.deepcopy(entry.data)
        after = copy.deepcopy(before)
        fn(after)
        if after == before:
            return False
        if entry.image is not None:
            sidecar.sync(after, self.library)
        changes = [(entry, before, after)]
        if entry is not self.session_entry:
            changes += self._follow(entry, after)
        self.undo_stack.push(SnapshotCommand(self, changes, text, merge_key))
        return True

    # ------------------------------------------------------------ preset copies

    def copy_is_current(self, kind: str) -> bool:
        """Whether the session's own copy of a preset still equals the library's."""
        if kind not in self._current:
            c = self.sres.copies.get(kind)
            e = self.library.get(c["id"]) if c is not None else None
            self._current[kind] = e is not None and e.type == c["type"] and sidecar.same_look(c, sidecar.snapshot(self.library, e.id))
        return self._current[kind]

    def own_copies(self) -> list[str]:
        """Parts whose copy in the session differs from the library's preset, or has none."""
        return [k for k, ref in self.sres.references().items()
                if self.sres.copies.get(k, {}).get("id") == ref and not self.copy_is_current(k)]

    def _follow(self, entry: PresetEntry, after: dict) -> list[tuple[PresetEntry, dict, dict]]:
        """An edit to a preset itself also updates the open session's copy, if that was up to date.

        This lets a preset be tuned on a photo.  Other images never change.
        """
        kinds = [k for k in self.sres.copies if self.copy_is_current(k)]
        s = self.session_entry
        if not kinds or not isinstance(s.data.get("presets"), dict):
            return []
        edited = self.library.view([replace(entry, data=after)])
        new = copy.deepcopy(s.data)
        for k in kinds:
            if new["presets"].get(k):
                new["presets"][k] = sidecar.snapshot(edited, new["presets"][k]["id"])
        if s.image is not None:
            sidecar.sync(new, edited)  # the edit may have chosen another paper
        return [(s, copy.deepcopy(s.data), new)] if new != s.data else []

    def name_of(self, preset_id: str) -> str:
        """A preset in a text: its name, or its id where neither the library nor the image has it."""
        e = self.library.get(preset_id)
        held = next((c for c in self.sres.copies.values() if c.get("id") == preset_id), {})
        return e.name if e is not None else str(held.get("name") or preset_id)

    def renew_copy(self, kind: str, preset_id: str) -> None:
        """Choose the paper already in use again: take the library's version, without unsaved edits."""
        s = self.session_entry
        stale = kind in self.sres.copies and self.library.get(preset_id) is not None and not self.copy_is_current(kind)
        if not stale:
            self.revert_preset(preset_id)
            return
        text = f"Reset {self.name_of(preset_id)}"
        self.undo_stack.beginMacro(text)
        self.edit(s, text, lambda d: d.get("presets", {}).pop(kind, None))
        self.revert_preset(preset_id)
        self.undo_stack.endMacro()
        self.message.emit(f"Reset {self.name_of(preset_id)}, can be undone")

    def set_session_value(self, path: IdPath, value: Any, text: str | None = None, merge: bool = True) -> None:
        entry = self.session_entry
        self.edit(
            entry,
            text or f"Set {'.'.join(map(str, path))}",
            lambda d: paths.set_(d, path, value),
            merge_key=("session", path) if merge else None,
        )

    def use_preset(self, path: IdPath, preset_id: str, text: str | None = None) -> None:
        """Load a preset into the session.

        Session overrides on that part are dropped in the same undo step.
        Kept, they would hide the preset's values, or name layers it doesn't
        have.  Choosing the preset already in use resets it: its overrides go,
        and so do unsaved edits to the preset itself.

        A stock brings its own development, and its film format if it has one.
        """
        kind = path[-1]
        session = self.session_entry
        same = paths.get(self.sres.session.data, path) == preset_id  # maybe inherited
        dropped = bool((session.data.get("overrides") or {}).get(kind))

        stale = same and kind in self.sres.copies and self.library.get(preset_id) is not None and not self.copy_is_current(kind)
        if not same:
            dev = self._development_for(preset_id) if kind == "stock" else None
            lost = [k for k in (kind, *(["development"] if dev else [])) if (session.data.get("overrides") or {}).get(k)]
            self.edit(session, text or f"Use {self.name_of(preset_id)}", self._loader(path, preset_id))
            if dev or lost:
                brought = f" with {self.name_of(dev)}" if dev else ""
                gone = f", edits to the previous {' and '.join(lost)} were dropped" if lost else ""
                self.message.emit(f"Loaded {self.name_of(preset_id)}{brought}{gone}; can be undone")
            return
        entry = self.library.get(preset_id)
        if not dropped and not stale and (entry is None or not entry.dirty):
            return

        def fn(d: dict) -> None:
            if stale and isinstance(d.get("presets"), dict):
                d["presets"].pop(kind, None)
            if dropped:
                d["overrides"][kind] = {}

        self.undo_stack.beginMacro(f"Reset {self.name_of(preset_id)}")  # one undo step for both
        self.edit(session, f"Reset {self.name_of(preset_id)}", fn)
        self.revert_preset(preset_id)
        self.undo_stack.endMacro()
        self.message.emit(f"Reset {self.name_of(preset_id)}, can be undone")

    def _loader(self, path: IdPath, preset_id: str) -> Callable[[dict], None]:
        """Changes a session's data to another preset for one part."""
        stock = path[-1] == "stock"
        film_format = self._format_for(preset_id) if stock else None
        refs = {path: preset_id}
        if stock and (dev := self._development_for(preset_id)) is not None:
            refs["film", "development"] = dev

        def fn(d: dict) -> None:
            for p, ref in refs.items():
                if isinstance(d.get("presets"), dict):
                    d["presets"].pop(p[-1], None)
                if (d.get("overrides") or {}).get(p[-1]):
                    d["overrides"][p[-1]] = {}
                paths.set_(d, p, ref)
            if film_format is not None:
                paths.set_(d, ("film", "format"), film_format)

        return fn

    def with_film(self, preset_id: str) -> ResolvedSession | None:
        """The settings as choosing this film would leave them, None if they have errors.  Nothing changes."""
        if paths.get(self.sres.session.data, ("film", "stock")) == preset_id:
            return self.sres.resolved
        s = self.session_entry
        data = copy.deepcopy(s.data)
        self._loader(("film", "stock"), preset_id)(data)
        found = resolve_session(self.library.view([replace(s, data=data)]), s.id)
        return found.resolved if found.ok else None

    def developments_of(self, stock: Any) -> list[str]:
        """A film's own, the preferred one first."""
        return developments_of(self.library, stock)

    def _development_for(self, stock: str) -> str | None:
        """The development to change to for a new stock, None = keep the present one.

        It stays if the new stock can have it, and if it was chosen by hand: it isn't one of the previous stock's own.
        """
        film = self.sres.session.data.get("film") or {}
        now, old, new = film.get("development"), self.developments_of(film.get("stock")), self.developments_of(stock)
        return new[0] if new and now not in new and (now in old or not old) else None

    def _format_for(self, stock: str) -> dict | None:
        """The film format to change to for a new stock, None = keep the present one.

        After a stock with its own format, one without goes back to 135, unless the format was changed by hand.
        """
        def own(preset_id: Any) -> tuple[str, float, float] | None:
            name = inherited(self.library, preset_id, "film_format")
            return (name, *FILM_FORMATS[name]) if name in FILM_FORMATS else None

        film = self.sres.session.data.get("film") or {}
        new, old = own(stock), own(film.get("stock"))
        if new is not None:
            return dict(zip(("label", "width_mm", "height_mm"), new, strict=True))
        now = FilmFormat().model_dump() | (film.get("format") or {})
        if old is not None and (now["width_mm"], now["height_mm"]) == old[1:]:
            return FilmFormat().model_dump()
        return None

    def apply_session(self, preset_id: str) -> None:
        """Copy a session preset's settings into the open image, dropping the image's own edits.

        Applying the one already in use resets the image, and unsaved edits to
        the preset itself.
        """
        entry = self.session_entry
        assert entry.image is not None
        same = entry.data.get("based_on") == preset_id
        preset = self.library.get(preset_id)
        revert = same and preset is not None and preset.dirty
        if not revert and entry.data == sidecar.rebase(entry.data, preset_id, self.library, entry.image):
            return

        def fn(d: dict) -> None:
            after = sidecar.rebase(d, preset_id, self.library, entry.image)
            d.clear()
            d.update(after)

        text = f"{'Reset to' if same else 'Apply'} {self.name_of(preset_id)}"
        self.undo_stack.beginMacro(text)
        if revert:
            self.revert_preset(preset_id)
        self.edit(entry, text, fn)
        self.undo_stack.endMacro()
        self.message.emit(f"{'Reset' if same else 'Applied'} {self.name_of(preset_id)}{' on' if same else ' to'} {entry.image.name}, can be undone")

    def effective_overrides(self, kind: str) -> dict:
        """Overrides applied to ``kind``, including those inherited from a session preset."""
        return merged_overrides(self.sres.session, kind)

    def revert_preset(self, preset_id: str) -> bool:
        """Undo-able return of a preset to its saved state.  False if there was nothing to revert."""
        entry = self.library.get(preset_id)
        if entry is None or entry.saved_text is None or not entry.dirty:
            return False
        saved = jsonio.loads(entry.saved_text)

        def fn(d: dict) -> None:
            d.clear()
            d.update(saved)

        if not self.edit(entry, f"Reset {self.name_of(preset_id)}", fn):
            return False
        self.message.emit(f"Reset {self.name_of(preset_id)} to its saved values, can be undone")
        return True

    @property
    def develops(self) -> bool:
        """False with passthrough, where the development has no effect."""
        rs = self.sres.resolved
        return rs is None or rs.stock.process_type != "passthrough"

    def target(self, kind: str) -> EditTarget | None:
        if kind == "session":
            return EditTarget(self, "session", "preset", self.session_id)
        res = self.sres.parts.get(kind)
        if res is None:
            return None
        mode = self.edit_mode if kind in OVERRIDE_KINDS else "preset"
        if self.sres.copies.get(kind, {}).get("id") == res.id and mode == "preset":
            # an edit to the preset would not show if the session's copy differs
            if (kind not in OVERRIDE_KINDS and self.edit_mode == "override") or not self.copy_is_current(kind):
                mode = "override" if kind in OVERRIDE_KINDS else "copy"
        return EditTarget(self, kind, mode, res.id)

    # ------------------------------------------------------------ navigation

    def register(self, kind: str, path: IdPath, widget: Any) -> None:
        self.registry[(kind, path)] = weakref.ref(widget)

    def lookup(self, kind: str, path: IdPath) -> Any:
        """Registered widget for ``path`` or its nearest registered ancestor."""
        for n in range(len(path), -1, -1):
            ref = self.registry.get((kind, path[:n]))
            w = ref() if ref is not None else None
            if w is not None:
                try:
                    w.isVisible()
                except RuntimeError:  # deleted C++ object
                    continue
                return w
        return None


class EditTarget:
    """Where edits to one part of the session land, and how to read values."""

    def __init__(self, doc: Document, kind: str, mode: str, preset_id: str):
        self.doc = doc
        self.kind = kind
        self.mode = mode
        self.preset_id = preset_id

    # -- reading

    @property
    def resolution(self) -> Resolution | None:
        if self.kind == "session":
            return self.doc.sres.session
        return self.doc.sres.parts.get(self.kind)

    @property
    def data(self) -> dict:
        r = self.resolution
        return r.data if r is not None else {}

    def get(self, path: IdPath, default: Any = None) -> Any:
        return paths.get(self.data, path, default)

    @property
    def owner(self) -> PresetEntry:
        if self.mode != "preset":
            return self.doc.session_entry
        e = self.doc.library.get(self.preset_id)
        assert e is not None
        return e

    @property
    def label(self) -> str:
        return f"session:{self.doc.session_id}" if self.mode == "override" else self.preset_id

    @property
    def note(self) -> str:
        """Where edits go, for the panel."""
        pid = self.preset_id
        name = self.doc.name_of(pid or "")
        if self.mode == "preset":
            return f"Edits change the preset {name} itself" + (" (built-in: save it under a new id)" if self.builtin else "")
        text = f"Edits stay with this image or session, on top of {name}"
        if self.kind in self.doc.sres.copies and self.mode == "override" and not self.doc.copy_is_current(self.kind):
            text += (". The preset has changed since this copy was made; apply it again to update to newer values"
                     if self.doc.library.get(pid) is not None else ". The preset no longer exists; current settings remain unchanged")
        return text

    def local_of(self, owner_data: dict, create: bool = True) -> dict:
        if self.mode == "copy":
            held = self.doc.sres.copies[self.kind]
            if not create:
                return held
            presets = owner_data.setdefault("presets", {})
            if not presets.get(self.kind):
                presets[self.kind] = copy.deepcopy(held)
            return presets[self.kind]
        if self.mode != "override":
            return owner_data
        if not create:
            ov = owner_data.get("overrides") or {}
            return ov.get(self.kind) or {}
        ov = owner_data.setdefault("overrides", {})
        if not isinstance(ov.get(self.kind), dict):
            ov[self.kind] = {}
        return ov[self.kind]

    @property
    def local(self) -> dict:
        return self.local_of(self.owner.data, create=False)

    @property
    def has_parent(self) -> bool:
        if self.mode != "preset":
            return self.mode == "override"
        return self.owner.inherits is not None

    def parent_data(self) -> dict | None:
        """Resolved data without this target's own local data."""
        if not self.has_parent:
            return None
        r = self.resolution
        if r is None:
            return None
        rest = [(lab, loc) for lab, loc in r.chain if lab != self.label]
        merged, _ = merge_chain(list(reversed(rest)))
        return merged

    def is_local(self, path: IdPath) -> bool:
        return paths.has(self.local, path)

    def is_inherited(self, path: IdPath) -> bool:
        return self.has_parent and not self.is_local(path)

    def provenance(self, path: IdPath) -> str:
        """The name of the preset a value comes from."""
        r = self.resolution
        src = r.provenance(path) if r is not None else "?"
        return "the edits to this image or session" if src.startswith("session:") else self.doc.name_of(src)

    @property
    def builtin(self) -> bool:
        return self.owner.builtin

    # -- writing

    def set(self, path: IdPath, value: Any, text: str | None = None, merge: bool = True) -> bool:
        return self.doc.edit(
            self.owner,
            text or f"Set {self.kind} {_fmt_path(path)}",
            lambda d: paths.set_(self.local_of(d), path, value),
            merge_key=(self.kind, self.mode, path) if merge else None,
        )

    def reset(self, path: IdPath, text: str | None = None) -> bool:
        return self.doc.edit(
            self.owner, text or f"Reset {_fmt_path(path)} to parent", lambda d: paths.delete(self.local_of(d), path)
        )

    def apply(self, text: str, fn: Callable[[dict, dict | None, dict], None]) -> bool:
        """Structural edit: ``fn(local, parent_data, resolved_data)``."""
        parent = self.parent_data()
        resolved = copy.deepcopy(self.data)
        return self.doc.edit(self.owner, text, lambda d: fn(self.local_of(d), parent, resolved))


def _fmt_path(path: IdPath) -> str:
    out = []
    for s in path:
        out.append(repr(s) if isinstance(s, paths.Ident) else str(s))
    return ".".join(out)
