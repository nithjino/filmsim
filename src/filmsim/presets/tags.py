"""Tags on film stocks: what a film suits and how it looks, for the filter in the preset list.

They never affect the picture.  Any text can be a tag; those below are the ones the built-in films use.
A preset without ``tags`` takes its parent's, an empty list means none.
"""

from __future__ import annotations

from collections.abc import Iterable

from .groups import inherited
from .library import Library

SECTIONS: dict[str, tuple[str, ...]] = {
    "Type": ("Colour", "B&W"),
    "Subject": ("Portraits", "Landscape", "Architecture", "Street", "Travel", "Night", "Everyday"),
    "Look": ("Moody", "Vivid", "Muted", "High contrast", "Fine grain", "Coarse grain", "Cinematic", "Vintage", "Unusual colours"),
}
PROCESSES = ("C-41", "E-6", "ECN-2", "K-14", "Instant")  # those that come with the film; the developers of B&W films are a choice
DEVELOPER, OWN = "Developer", "My tags"  # headings of the developers of B&W films, and of the tags that aren't above
_KNOWN = {t.casefold(): t for tags in SECTIONS.values() for t in tags}


def clean(tag: str) -> str:
    """Without extra spaces, and the built-in tags in their own spelling."""
    tag = " ".join(tag.split())
    return _KNOWN.get(tag.casefold(), tag)


def tags_of(lib: Library, preset_id: str) -> list[str]:
    found = inherited(lib, preset_id, "tags")
    if not isinstance(found, list):  # the file may hold anything
        return []
    return list(dict.fromkeys(t for t in (clean(t) for t in found if isinstance(t, str)) if t))


def processes_of(lib: Library, preset_id: str) -> list[str]:
    """The film's processes, for the same filter.  They aren't tags: nobody sets them."""
    ids = inherited(lib, preset_id, "developers")
    found = [inherited(lib, i, "process") for i in ids if isinstance(i, str)] if isinstance(ids, list) else []
    return [p for p in PROCESSES if p in found]


def in_sections(tags: Iterable[str], developers: Iterable[str] = ()) -> list[tuple[str, list[str]]]:
    """(heading, tags) in the order of the menus, without empty headings.  ``developers``: those of the tags that are one."""
    tags, known = set(tags), {*_KNOWN.values(), *PROCESSES}
    developers = (tags & set(developers)) - known
    out = [("Process", [p for p in PROCESSES if p in tags]), (DEVELOPER, sorted(developers, key=str.casefold))]
    out += [(name, [t for t in members if t in tags]) for name, members in SECTIONS.items()]
    out.append((OWN, sorted(tags - known - developers, key=str.casefold)))
    return [(name, found) for name, found in out if found]
