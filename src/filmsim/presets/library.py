"""The preset library: every preset file found on the search paths.

Entries hold the file's *local* data (what is on disk, possibly edited in
memory).  Resolution always reads the current in-memory data, so unsaved
edits to a parent are visible in its children immediately.
"""

from __future__ import annotations

import copy
import marshal
import os
import re
import shutil
import stat
import time
import uuid
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

from ..schema.models import PRESET_ID_PATTERN, PRESET_TYPES, SCHEMA_VERSION, TYPE_DIRS
from . import jsonio
from .issues import Issue
from .migrate import MigrationError, migrate
from .resolve import Resolution, merge_chain, validate_model
from .search_paths import SearchRoot, default_roots

T = TypeVar("T")


def _frozen(data: dict) -> bytes | None:
    try:
        return marshal.dumps(data, 2)  # quick, and unlike == it tells 1 from 1.0 and True
    except ValueError:
        return None


@dataclass(eq=False)
class PresetEntry:
    id: str
    type: str | None
    data: dict
    path: Path | None = None
    root: SearchRoot | None = None
    saved_text: str | None = None
    load_issues: list[Issue] = field(default_factory=list)
    shadows: PresetEntry | None = None  # built-in hidden by this user preset
    image: Path | None = None  # set for a sidecar: the image it belongs to
    _checked: tuple[bytes, str | None, bool] | None = field(default=None, init=False, repr=False)  # data, saved_text → dirty

    @property
    def builtin(self) -> bool:
        return bool(self.root and self.root.builtin)

    @property
    def dirty(self) -> bool:
        """Asked for every preset after each edit, and writing the text is slow: only done again when the data differ."""
        now = _frozen(self.data)
        if now is not None and self._checked is not None and self._checked[:2] == (now, self.saved_text):
            return self._checked[2]
        try:
            dirty = jsonio.format_preset(self.data) != self.saved_text
        except ValueError:
            dirty = True
        self._checked = (now, self.saved_text, dirty) if now is not None else None
        return dirty

    def mark_saved(self) -> None:
        self.saved_text = jsonio.format_preset(self.data)

    @property
    def name(self) -> str:
        return str(self.data.get("name") or self.id)

    @property
    def inherits(self) -> str | None:
        v = self.data.get("inherits")
        return v if isinstance(v, str) else None


class Library:
    def __init__(self, roots: Iterable[SearchRoot] | None = None, *, load: bool = True):
        self.roots: list[SearchRoot] = list(roots) if roots is not None else default_roots()
        self.entries: dict[str, PresetEntry] = {}
        self.broken: list[PresetEntry] = []  # files that could not be parsed
        if load:
            self.reload()

    # ------------------------------------------------------------ loading

    @property
    def user_root(self) -> SearchRoot | None:
        for r in self.roots:
            if not r.builtin:
                return r
        return None

    def factory_root(self, path: Path) -> SearchRoot | None:
        """The built-in preset folder that ``path`` lies in, if any."""
        p = Path(path).resolve()
        return next((r for r in self.roots if r.builtin and p.is_relative_to(r.path.resolve())), None)

    @property
    def curve_roots(self) -> list[Path]:
        return [r.path for r in reversed(self.roots)]  # user curves shadow built-ins

    def reload(self) -> None:
        self.entries.clear()
        self.broken.clear()
        for root in self.roots:
            for tname, dname in TYPE_DIRS.items():
                d = root.path / dname
                if not d.is_dir():
                    continue
                for p in sorted(d.glob("*.json")) + sorted(d.glob("*.jsonc")):
                    self._add_loaded(load_file(p, root, expected_type=tname))

    def _add_loaded(self, entry: PresetEntry) -> None:
        if entry.type is None:
            self.broken.append(entry)
            return
        existing = self.entries.get(entry.id)
        if existing is None:
            self.entries[entry.id] = entry
            return
        if existing.root == entry.root:
            entry.load_issues.append(
                Issue("error", f"duplicate id {entry.id!r} (also in {existing.path})", "$.id", ("id",), entry.id, scope="file")
            )
            self.broken.append(entry)
        elif existing.builtin and not entry.builtin:
            entry.shadows = existing
            entry.load_issues.append(
                Issue("warning", f"user preset replaces built-in {entry.id!r}", "$.id", ("id",), entry.id, scope="file")
            )
            self.entries[entry.id] = entry
        else:
            self.broken.append(entry)

    def add(self, entry: PresetEntry) -> None:
        if entry.root is None and entry.path is not None:
            entry.root = self.factory_root(entry.path)  # opened by hand from the factory folder
        if entry.id in self.entries and self.entries[entry.id] is not entry:
            prev = self.entries[entry.id]
            if prev.builtin and not entry.builtin:
                entry.shadows = prev
            else:
                raise KeyError(f"id {entry.id!r} already exists")
        self.entries[entry.id] = entry

    def remove(self, entry_id: str) -> None:
        e = self.entries.pop(entry_id, None)
        if e is not None and e.shadows is not None:
            self.entries[entry_id] = e.shadows

    def get(self, preset_id: str) -> PresetEntry | None:
        return self.entries.get(preset_id)

    def by_type(self, type_name: str) -> list[PresetEntry]:
        """Presets of one type (sidecars belong to an image and are not presets)."""
        return sorted((e for e in self.entries.values() if e.type == type_name and e.image is None), key=lambda e: e.id)

    def unique_id(self, base: str) -> str:
        if base not in self.entries:
            return base
        n = 2
        while f"{base}-{n}" in self.entries:
            n += 1
        return f"{base}-{n}"

    def view(self, extra: Iterable[PresetEntry]) -> Library:
        """This library with some entries added or replaced; the library itself is unchanged."""
        v = copy.copy(self)
        v.entries = {**self.entries, **{e.id: e for e in extra}}
        return v

    # ------------------------------------------------------------ resolution

    def chain(self, preset_id: str) -> tuple[list[PresetEntry], list[Issue]]:
        """Inheritance chain, child first."""
        out: list[PresetEntry] = []
        issues: list[Issue] = []
        seen: set[str] = set()
        cur = self.entries.get(preset_id)
        if cur is None:
            return [], [Issue("error", f"unknown preset id {preset_id!r}", "$", (), preset_id)]
        while cur is not None:
            if cur.id in seen:
                cyc = " → ".join([e.id for e in out] + [cur.id])
                issues.append(Issue("error", f"inheritance cycle: {cyc}", "$.inherits", ("inherits",), out[-1].id))
                break
            seen.add(cur.id)
            out.append(cur)
            parent_id = cur.inherits
            if parent_id is None:
                break
            parent = self.entries.get(parent_id)
            if parent is None:
                issues.append(Issue("error", f"inherits unknown preset {parent_id!r}", "$.inherits", ("inherits",), cur.id))
                break
            if parent.type != cur.type:
                issues.append(
                    Issue(
                        "error",
                        f"inherits {parent_id!r} of type {parent.type!r}, expected {cur.type!r}",
                        "$.inherits", ("inherits",), cur.id,
                    )
                )
                break
            cur = parent
        return out, issues

    def resolve(
        self,
        preset_id: str,
        *,
        overrides: list[tuple[str, dict]] | None = None,
        validate: bool = True,
    ) -> Resolution:
        from .validate import validate_resolution  # local: validate imports library types

        entries, issues = self.chain(preset_id)
        type_name = entries[0].type if entries else None
        chain = [(e.id, e.data) for e in entries]
        if overrides:  # (label, partial data), nearest first
            chain = [*overrides, *chain]
        merged, merge_issues = merge_chain(list(reversed(chain)))
        res = Resolution(type=type_name or "?", id=preset_id, data=merged, chain=chain, issues=issues + merge_issues)
        if type_name in PRESET_TYPES and not any(i.is_error for i in issues):
            model, errs = validate_model(type_name, merged, preset_id)
            res.model = model
            res.issues += errs
        elif type_name in PRESET_TYPES:
            pass
        if validate and entries:
            try:
                res.issues += validate_resolution(self, res)
            except Exception:  # a list where a name belongs, for example
                if res.model is not None:
                    raise  # else the errors above say what is wrong
        return res

    # ------------------------------------------------------------ saving

    def path_for(self, entry: PresetEntry, root: SearchRoot | None = None) -> Path:
        root = root or self.user_root
        if root is None:
            raise PermissionError("no writable preset directory")
        if not re.fullmatch(PRESET_ID_PATTERN, entry.id):  # an imported file may say "../x", which is outside the folder
            raise PermissionError(f"{entry.id!r} can't be a preset id: use lowercase letters, digits and single hyphens")
        return root.path / TYPE_DIRS[entry.type or "stock"] / f"{entry.id}.json"

    def save(self, entry: PresetEntry, path: Path | None = None) -> Path:
        """Write a preset.  Factory presets are never written, whatever the caller asks."""
        if entry.builtin and path is None:
            raise PermissionError(f"{entry.id!r} is a built-in preset (read-only)")
        current = self.entries.get(entry.id)
        if current is not None and current is not entry and current.builtin:
            raise PermissionError(f"{entry.id!r} is the id of a built-in preset: choose another id")
        if path is None:
            path = entry.path if entry.path is not None else self.path_for(entry)
        if self.factory_root(path) is not None:
            raise PermissionError(f"{path} is in the built-in preset folder (read-only)")
        if entry.path is None and path.exists():  # one that could not be read, so its id looks free
            raise FileExistsError(f"{path} already exists")
        text = jsonio.format_preset(entry.data)
        write_atomic(path, text, like=entry.image)
        entry.saved_text = text
        if entry.path is None or entry.root is None or entry.root.builtin:
            entry.path = path
            entry.root = self.user_root
        else:
            entry.path = path
        return path


def patiently(fn: Callable[[], T], seconds: float = 1.0) -> T:
    """Windows refuses to replace a file while anything has it open, and to open one that is being replaced:
    the thumbnails' background reading, a virus scanner, a backup.  That takes milliseconds, so try again."""
    end = time.monotonic() + seconds
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.01)


def write_atomic(path: Path, text: str, like: Path | None = None) -> None:
    """Replace a file, with the same rights.  ``like``: the photo it belongs to, which others may read."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "x", encoding="utf-8", newline="\n") as fh:  # not mkstemp: its files are for the user alone
            fh.write(text)
        with suppress(FileNotFoundError):
            if not (like and stat.S_IMODE(path.stat().st_mode) == 0o600 and like.stat().st_mode & 0o077):  # settings files were written like that until 2027
                shutil.copymode(path, tmp)
        patiently(lambda: os.replace(tmp, path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_file(path: Path, root: SearchRoot | None = None, expected_type: str | None = None) -> PresetEntry:
    """Load one preset file.  Never raises: problems become load issues."""
    stem = path.stem
    try:
        text = patiently(lambda: path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as e:
        return PresetEntry(stem, None, {}, path, root, None, [Issue("error", f"cannot read: {e}", "$", (), stem, scope="file")])
    try:
        data = jsonio.loads(text)
    except jsonio.JsonSyntaxError as e:
        return PresetEntry(stem, None, {}, path, root, None, [Issue("error", f"invalid JSON: {e}", "$", (), stem, scope="file")])
    from . import sidecar  # local: it builds on this module

    if not sidecar.is_sidecar(path):
        return entry_from_data(data, path, root, expected_type, text)
    if not isinstance(data, dict) or data.get("type") != "session":
        return PresetEntry(stem, None, {}, path, root, None, [Issue("error", "not a filmsim sidecar file", "$", (), stem, scope="file")])
    image = sidecar.image_of(path)
    try:
        sidecar.migrate_copies(data)
    except MigrationError as e:
        return PresetEntry(stem, None, {}, path, root, None, [Issue("error", f"preset copy: {e}", "$.presets", ("presets",), stem, scope="file")])
    e = entry_from_data(sidecar.bind(data, image), None, root)
    e.path, e.image = path, image
    return e


def entry_from_data(
    data: object,
    path: Path | None = None,
    root: SearchRoot | None = None,
    expected_type: str | None = None,
    text: str | None = None,
) -> PresetEntry:
    stem = path.stem if path else "?"
    issues: list[Issue] = []
    if not isinstance(data, dict):
        return PresetEntry(stem, None, {}, path, root, None, [Issue("error", "a preset must be a JSON object", "$", (), stem, scope="file")])
    pid = data.get("id")
    t = data.get("type")
    if not isinstance(pid, str):
        return PresetEntry(stem, None, data, path, root, None, [Issue("error", "missing string 'id'", "$.id", ("id",), stem, scope="file")])
    if not isinstance(t, str) or t not in PRESET_TYPES:
        return PresetEntry(pid, None, data, path, root, None, [Issue("error", f"unknown type {t!r}", "$.type", ("type",), pid, scope="file")])
    try:
        data, migrated = migrate(copy.deepcopy(data))
    except MigrationError as e:
        return PresetEntry(pid, None, data, path, root, None, [Issue("error", str(e), "$.schema_version", ("schema_version",), pid, scope="file")])
    if expected_type and t != expected_type:
        issues.append(Issue("warning", f"type {t!r} file is in the {TYPE_DIRS[expected_type]}/ folder", "$.type", ("type",), pid, scope="file"))
    if path is not None and path.stem != pid:
        issues.append(Issue("warning", f"file name {path.name!r} does not match id {pid!r}", "$.id", ("id",), pid, scope="file"))
    # saved_text is the canonical text of what was loaded, so a freshly loaded
    # (even non-canonical) file is not dirty; a migrated file is.
    try:
        saved = jsonio.format_preset(data)
    except ValueError as e:  # NaN or infinity
        return PresetEntry(pid, None, data, path, root, None, [Issue("error", f"invalid number: {e}", "$", (), pid, scope="file")])
    e = PresetEntry(pid, t, data, path, root, None if migrated else saved, issues)
    if (now := _frozen(data)) is not None:
        e._checked = now, e.saved_text, migrated  # ``dirty`` would write every text again to find this out
    return e


def new_entry(data: dict) -> PresetEntry:
    data.setdefault("schema_version", SCHEMA_VERSION)
    return PresetEntry(str(data["id"]), str(data["type"]), data)
