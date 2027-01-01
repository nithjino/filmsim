"""Sidecar files: ``abc.RAF.rdv`` beside ``abc.RAF`` holds everything that makes that image.

A sidecar is a session file that stands alone: every setting is written out,
adjusted or not, and ``presets`` holds full copies of the stock, development,
output and paper presets it uses.  Changing, renaming or deleting a preset
therefore never changes an image that was made with it.  ``based_on`` only
records which session preset the settings were copied from.

The image is always the file the sidecar is named after: the id and
``input.path`` are derived from the file name on loading, so a sidecar can be
copied or renamed along with (or onto) another image.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ..schema.models import PRESET_TYPES, SCHEMA_VERSION
from ..settings import spectral_grid
from . import jsonio
from .library import Library, PresetEntry, new_entry, patiently
from .migrate import migrate
from .session import COPY_TYPES, SessionResolution, merged_overrides, resolve_session

SUFFIX = ".rdv"
DEFAULT_SESSION = "session-example"  # what an image without a sidecar starts from
KEPT = ("schema_version", "type", "id", "name", "group", "notes")  # describe the image, not the look
PARTS = ("stock", "development", "output")
LABELS = ("schema_version", "id", "name", "group", "notes", "inherits", "film_format", "tags")  # don't change the picture by themselves


# ---------------------------------------------------------------- file names


def is_sidecar(path: Path) -> bool:
    return path.suffix.lower() == SUFFIX


def sidecar_path(image: Path) -> Path:
    return image.with_name(image.name + SUFFIX)


def image_of(sidecar: Path) -> Path:
    return sidecar.with_name(sidecar.name[: -len(SUFFIX)])


def image_id(image: Path) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", image.name.lower()).strip("-")
    return f"image-{slug}" if slug else "image"


# ---------------------------------------------------------------- preset copies


def _inline_curves(node: Any, lib: Library) -> Any:
    """Replace curves read from CSV files by their values: the file may change too."""
    from .. import spectral

    if isinstance(node, dict):
        if node.get("model") == "file":
            grid = spectral_grid()
            try:  # evaluate() reads a missing or bad file as zeros: check first
                found = spectral.find_curve_file(str(node.get("path")), lib.curve_roots)
                if found is None:
                    return node  # validation reports it
                spectral.read_curve_csv(found, str(node.get("column", "value")))
            except (OSError, ValueError, spectral.CurveFileError):
                return node
            values = spectral.evaluate(node, grid, lib.curve_roots)
            return {"model": "sampled", "start_nm": grid.start_nm, "step_nm": grid.step_nm,
                    "values": [float(v) for v in values]}
        return {k: _inline_curves(v, lib) for k, v in node.items()}
    if isinstance(node, list):
        return [_inline_curves(v, lib) for v in node]
    return node


def _full(res, lib: Library) -> dict:
    data = res.model.model_dump(mode="json", by_alias=True) if res.model is not None else copy.deepcopy(res.data)
    data["inherits"] = None
    return _inline_curves(data, lib)


def snapshot(lib: Library, preset_id: str) -> dict:
    """A preset as it is now, complete and independent of the library."""
    return _full(lib.resolve(preset_id, validate=False), lib)


def same_look(a: dict, b: dict) -> bool:
    def look(d: dict) -> dict:
        return {k: v for k, v in d.items() if k not in LABELS}

    def complete(d: dict) -> dict:
        """With the defaults of fields that didn't exist yet when it was written."""
        try:
            return look(PRESET_TYPES[d["type"]].model_validate(d).model_dump(mode="json", by_alias=True))
        except (KeyError, ValidationError):
            return look(d)

    return look(a) == look(b) or complete(a) == complete(b)


# ---------------------------------------------------------------- session data


def _resolve(lib: Library, data: dict) -> SessionResolution:
    return resolve_session(lib.view([PresetEntry(data["id"], "session", data)]), data["id"])


def sync(data: dict, lib: Library) -> None:
    """Copy in every preset the sidecar refers to and has no copy of yet, and the curves from files."""
    _keep_camera(data.get("input"), lib)
    if isinstance(data.get("overrides"), dict):
        data["overrides"] = _inline_curves(data["overrides"], lib)
    presets = data.get("presets")
    if not isinstance(presets, dict):
        presets = data["presets"] = {}
    for kind, ref in _resolve(lib, data).references().items():
        have = presets.get(kind)
        if isinstance(have, dict) and have.get("id") == ref:
            continue
        e = lib.get(ref)
        there = e is not None and e.type == COPY_TYPES[kind]
        if not there and presets.get(kind, ...) is None:
            continue  # looked for already; validation reports it
        presets[kind] = snapshot(lib, ref) if there else None
        if kind in PARTS:
            sync(data, lib)  # the output decides which paper is used
            return


def _keep_camera(inp: Any, lib: Library) -> None:
    from .. import spectral

    if not isinstance(inp, dict):
        return
    name, kept = inp.get("camera_spectral_sensitivity"), inp.get("camera_ssf_curves")
    if isinstance(kept, dict) and kept.get("file") == name:
        return
    curves = None
    if name:
        try:
            curves = spectral.embed_camera(str(name), lib.curve_roots)
        except spectral.CurveFileError:
            pass  # validation reports it
    if curves is not None or kept is not None:
        inp["camera_ssf_curves"] = curves


def freeze(data: dict, lib: Library) -> dict:
    """Session data that may inherit → the same look, complete and standing alone."""
    sres = _resolve(lib, data)
    if sres.session.model is None:
        return data  # e.g. inherits a missing preset: leave it for the user to repair
    out = _full(sres.session, lib)
    out["based_on"] = data.get("inherits") or data.get("based_on")
    out["overrides"] = {k: merged_overrides(sres.session, k) for k in PARTS}
    out["presets"] = copy.deepcopy(sres.copies)
    sync(out, lib)
    return out


def use_file_lens(data: dict, image: Path) -> None:
    """Correct the lens with the profile in the file, if it has one and no correction is chosen.

    The same as the button on the Basic tab, but without a usable profile nothing changes.
    """
    from ..io.raf import focal_length, lens_distortion
    from ..sim.lens import usable

    inp = data.get("input")
    lens = inp.get("lens") if isinstance(inp, dict) else None
    if not isinstance(lens, dict) or lens.get("correction") != "none" or not usable(lens_distortion(image)):
        return
    lens["correction"] = "embedded"
    mm = focal_length(image)
    if mm is not None:
        lens["focal_length_mm"] = mm


def from_preset(data: dict, lib: Library, image: Path) -> dict:
    """``freeze`` for settings that come straight from a preset, with the lens of ``image``: remembers them as the start."""
    out = freeze(data, lib)
    use_file_lens(out, image)
    out["start"] = fingerprint(out)
    return out


def bind(data: dict, image: Path) -> dict:
    """Point session data at ``image``."""
    data["id"] = image_id(image)
    data["type"] = "session"
    inp = data.get("input")
    data["input"] = {**(inp if isinstance(inp, dict) else {}), "path": image.name}
    return data


def blank(image: Path, preset_id: str) -> dict:
    return bind({"schema_version": SCHEMA_VERSION, "type": "session", "id": "", "name": image.name,
                 "notes": "", "inherits": preset_id}, image)


def rebase(data: dict, preset_id: str, lib: Library, image: Path) -> dict:
    """The sidecar with ``preset_id`` applied afresh: only what identifies the image stays."""
    out = {k: copy.deepcopy(data[k]) for k in KEPT if k in data}
    return from_preset({**out, "inherits": preset_id, "input": {"path": data["input"]["path"]}}, lib, image)


def with_look_of(data: dict, source: dict) -> dict:
    """The sidecar ``data`` with all settings of the sidecar ``source``, apart from ``input``: exposure, tone, white balance, lens and what else is set on the Basic tab."""
    out = {k: v for k, v in copy.deepcopy(source).items() if k not in KEPT}
    out.update({k: copy.deepcopy(data[k]) for k in (*KEPT, "input") if k in data})
    if isinstance(data.get("start"), str) and data["start"] == fingerprint(data):  # not adjusted, and another lens is no adjustment
        lens = (source.get("input") or {}).get("lens")
        if fingerprint({**out, "input": {**out["input"], "lens": lens}}) == out.get("start"):
            out["start"] = fingerprint(out)
    return out


def as_preset(data: dict, preset_id: str, own_copies: list[str]) -> dict:
    """Session preset data with the sidecar's look, without its image.

    A preset refers to stocks etc. by id.  Only copies that differ from the
    library's version (``own_copies``) stay, or the look would change.
    """
    out = copy.deepcopy(data)
    out.update({"id": preset_id, "name": preset_id, "notes": "", "based_on": None, "start": None})
    out.setdefault("input", {})["path"] = None
    lens = out["input"].get("lens")
    if isinstance(lens, dict) and lens.get("correction") == "embedded":  # this image's lens: others get their own, if they have a profile
        lens.update(correction="none", focal_length_mm=None)
    out["presets"] = {k: v for k, v in (out.get("presets") or {}).items() if k in own_copies}
    return out


# ---------------------------------------------------------------- adjusted or not

UNOPENED, OPENED, ADJUSTED, UNREADABLE = "unopened", "opened", "adjusted", "unreadable"


def _numbers(v: Any) -> Any:
    """1.0 as 1: files and sliders write either."""
    if isinstance(v, dict):
        return {k: _numbers(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_numbers(x) for x in v]
    return int(v) if isinstance(v, float) and v.is_integer() else v


def fingerprint(data: dict) -> str:
    """Of everything that makes the picture: not the names, the image's path or the preview's size."""
    d = {k: v for k, v in data.items() if k not in (*LABELS, "type", "based_on", "start")}
    for part, key in (("input", "path"), ("render", "preview_scale")):
        if isinstance(d.get(part), dict):
            d[part] = {k: v for k, v in d[part].items() if k != key}
    return hashlib.blake2b(json.dumps(_numbers(d), sort_keys=True).encode(), digest_size=12).hexdigest()


def _old_look(data: dict) -> str | None:
    """For sidecars from before ``start``: without the presets' copies, because the presets have changed since."""
    try:
        full = PRESET_TYPES["session"].model_validate(data).model_dump(mode="json", by_alias=True)
    except ValidationError:
        return None
    return fingerprint({**full, "presets": None})


def state(image: Path) -> tuple[str, tuple[str, str | None] | None]:
    """(state, None).  For an older sidecar also (its preset, its look), to compare with ``preset_look``."""
    try:
        data = jsonio.loads(patiently(lambda: sidecar_path(image).read_text(encoding="utf-8-sig")))
    except FileNotFoundError:
        return UNOPENED, None
    except (OSError, ValueError):
        return UNREADABLE, None
    if not isinstance(data, dict):
        return UNREADABLE, None
    if isinstance(data.get("start"), str):
        return (OPENED if fingerprint(data) == data["start"] else ADJUSTED), None
    return ADJUSTED, (str(data.get("based_on") or ""), _old_look(data))


def preset_look(lib: Library, preset_id: str) -> str | None:
    """What an older sidecar looks like if nothing was adjusted after ``preset_id``."""
    e = lib.get(preset_id)
    if e is None or e.type != "session":
        return None
    return _old_look(freeze(blank(Path("x"), preset_id), lib))


def state_in(lib: Library, image: Path, looks: dict[str, str | None]) -> str:
    """``state``, with older sidecars compared to their preset.  ``looks``: start with {} and reuse it for the next image."""
    found, older = state(image)
    if older is not None and older[1] is not None:
        if older[0] not in looks:
            looks[older[0]] = preset_look(lib, older[0])
        if older[1] == looks[older[0]]:
            return OPENED
    return found


# ---------------------------------------------------------------- entries


def new_sidecar(image: Path, data: dict) -> PresetEntry:
    """An entry for ``image``, not on disk yet."""
    e = new_entry(bind(data, image))
    e.path, e.image = sidecar_path(image), image
    return e


def migrate_copies(data: dict) -> None:
    """Bring the preset copies in a sidecar to the current schema version."""
    presets = data.get("presets")
    if isinstance(presets, dict):
        for k, v in presets.items():
            if isinstance(v, dict):
                presets[k] = migrate(v)[0]


def add_unique(lib: Library, e: PresetEntry) -> None:
    """Add a sidecar to the library; its id gives way to a preset's."""
    pid = lib.unique_id(e.id)
    if pid != e.id:
        clean = not e.dirty
        e.id = e.data["id"] = pid
        if clean:
            e.mark_saved()
    lib.add(e)
