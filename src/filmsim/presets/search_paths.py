"""Preset search paths: built-ins shipped in the repo, then the user dir."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from ..settings import user_data_dir


@dataclass(frozen=True)
class SearchRoot:
    path: Path
    builtin: bool

    @property
    def label(self) -> str:
        return "built-in" if self.builtin else "user"


def builtin_root() -> Path:
    env = os.environ.get("FILMSIM_BUILTIN_PRESETS")
    if env:
        return Path(env)
    if hasattr(sys, "_MEIPASS"):  # a package, see tools/package.py
        return Path(sys._MEIPASS) / "presets"
    # src/filmsim/presets/search_paths.py -> repo root
    return Path(__file__).resolve().parents[3] / "presets"


def user_root() -> Path:
    return user_data_dir() / "presets"


def default_roots() -> list[SearchRoot]:
    return [SearchRoot(builtin_root(), True), SearchRoot(user_root(), False)]
