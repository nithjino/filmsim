"""What the maker tools share: what the lists and panels say about the built-in presets, and a few helpers.

The headings are here (see ``filmsim/presets/groups.py``).  The notes and each stock's developers, tags and film format are in preset_text.json;
docs/preset-sources.md has the long version: what was measured and what is assumed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from filmsim.presets import jsonio
from filmsim.schema.models import Development

ROOT = Path(__file__).resolve().parents[1]

TEXT = Path(__file__).with_name("preset_text.json")
# From the makers' sheets, see docs/preset-sources.md.  A filter of density d in a layer's light: that layer lost d / 0.301 stops less
RECIPROCITY = json.loads(Path(__file__).with_name("reciprocity.json").read_text(encoding="utf-8"))

GROUPS = {
    "Generic": ("generic-", "session-"),
    "Experimental": ("experimental-", "impossible-", "aerochrome-", "hie-", "sfx-", "rollei-infrared-"),
    "No simulation": ("passthrough",),
    "Kodak": ("tri-x-", "tmax-1", "tmax-4", "plus-x-", "portra-", "ektar-", "gold-", "kodak-2", "vision-", "vision3-", "kodachrome-", "endura-", "royal-gold-", "ektachrome-", "double-x-"),
    "Fujifilm": ("acros-", "superia-", "reala-", "pro-", "velvia-", "provia-", "astia-", "sensia-", "t64-", "neopan-", "crystal-archive-", "fujicolor-", "fujichrome-", "natura-", "nexia-"),
    "Ilford": ("hp5-", "pan-f-", "fp4-", "delta-", "multigrade-", "paper-negative-"),
    "Kentmere": ("kentmere-",),
    "Harman": ("phoenix-",),
    "Agfa": ("agfacolor-", "agfachrome-", "agfapan-", "agfa-"),
    "Rollei": ("rollei-retro-", "rollei-superpan-"),
    "Ferrania": ("ferrania-",),
    "Foma": ("fomapan-",),
    "CineStill": ("cinestill-",),
    "Lomography": ("lomochrome-",),
    "Polaroid": ("polaroid-",),
    "Wolfen": ("wolfen-",),
    "Vintage": ("autochrome-", "daguerreotype-", "tintype-", "cyanotype-", "salt-", "collodion-"),
    "Colour film": ("c41-", "e6-", "ecn2-", "k14-standard"),
    "B&W film": ("bw-standard", "bw-reversal", "k14-bw", "d76-", "d96-", "tmax-standard", "hc110-", "microphen-", "ilfotec-", "microfine-", "xtol-", "refinal-", "rodinal-", "g74c-", "orwo-", "d97-"),
    "Instant film": ("instant-",),
    "Paper": ("ra4-", "bw-paper-"),
    "Scans": ("scan-",),
    "Prints": ("print-",),
}


def group(preset_id: str) -> str:
    found = [g for g, starts in GROUPS.items() if preset_id.startswith(starts)]
    if len(found) != 1:
        raise ValueError(f"{preset_id}: {len(found)} groups; put it in exactly one in {__file__}")
    return found[0]


def labels(preset_id: str) -> dict:
    """The group, the notes and, for a stock, its developers, tags, film format and reciprocity."""
    more = {"reciprocity": RECIPROCITY[preset_id]} if preset_id in RECIPROCITY else {}
    return {"group": group(preset_id), "notes": ""} | json.loads(TEXT.read_text(encoding="utf-8")).get(preset_id, {}) | more


def format_preset(data: dict) -> str:
    """The preset as it is written to its file, with its labels."""
    own = labels(data["id"])
    out = {}
    for k, v in data.items():
        if k not in own:
            out[k] = v
        if k == "name":
            out |= own
    return jsonio.format_preset(own | out)


def to_fit(known) -> list[str]:
    """What the command line asks to fit again: the names after ``--fit``, or all if there are none."""
    if len(sys.argv) < 2:
        return []
    if sys.argv[1] != "--fit" or not set(sys.argv[2:]) <= set(known):
        sys.exit(f"Use: {Path(sys.argv[0]).name} [--fit [name …]], with names out of: {', '.join(known)}")
    return sys.argv[2:] or list(known)


def development(pid: str, **changes) -> Development:
    return Development.model_validate(json.loads((ROOT / f"presets/development/{pid}.json").read_text(encoding="utf-8")) | changes)


def curve(points) -> tuple[np.ndarray, np.ndarray]:
    a = np.array(points, float)
    return a[:, 0], a[:, 1]


def sampled(values, digits: int = 4, least: float = 1e-5) -> dict:
    """A spectral curve from values at 380, 385 … 780 nm."""
    return {"model": "sampled", "start_nm": 380, "step_nm": 5, "values": [float(f"{v:.{digits}g}") if v > least else 0.0 for v in values]}


def bands(*b) -> dict:
    return {"model": "bands", "bands": [{"peak_nm": p, "fwhm_nm": w, "gain": g} for p, w, g in b]}
