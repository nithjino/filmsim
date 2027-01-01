"""How preset lists are grouped, and which stocks are papers.

The user's own presets come first, then the headings in ``FIRST``, then every
other ``group`` (film makers) by name, then those in ``LAST``.  A preset
without a group takes its parent's.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .library import Library, PresetEntry

MINE = "My presets"
FIRST = ("No simulation", "Generic", "Experimental", "Scans", "Prints")
LAST = ("Vintage",)
OTHER = "Other"


def inherited(lib: Library, preset_id: str, key: str) -> Any:
    """A field of a preset, or of the nearest parent that sets it."""
    return next((e.data[key] for e in lib.chain(preset_id)[0] if key in e.data), None)


def developments_of(lib: Library, stock: Any) -> list[str]:
    """A film's own, the preferred one first."""
    ids = inherited(lib, stock, "developers")
    return [i for i in ids if isinstance(i, str) and (e := lib.get(i)) is not None and e.type == "development"] if isinstance(ids, list) else []


def is_paper(lib: Library, preset_id: str) -> bool:
    return inherited(lib, preset_id, "kind") == "paper"


def group_of(lib: Library, entry: PresetEntry) -> str:
    if not entry.builtin:
        return MINE
    g = inherited(lib, entry.id, "group")
    return g if isinstance(g, str) and g.strip() else OTHER


def _place(group: str) -> tuple[int, int, str]:
    if group == MINE:
        return 0, 0, ""
    if group in FIRST:
        return 1, FIRST.index(group), ""
    if group in LAST:
        return 3, LAST.index(group), ""
    return (4 if group == OTHER else 2), 0, group.casefold()


def grouped(lib: Library, entries: Iterable[PresetEntry]) -> list[tuple[str, list[PresetEntry]]]:
    """(heading, presets in their given order), in the order of the lists."""
    out: dict[str, list[PresetEntry]] = {}
    for e in entries:
        out.setdefault(group_of(lib, e), []).append(e)
    return sorted(out.items(), key=lambda kv: _place(kv[0]))
