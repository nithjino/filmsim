"""Puts filmsim into the menu of programs on Linux, which also gives its windows their icon on some desktops."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import platformdirs

from . import theme

NAME = "filmsim"  # the window goes by it too: see app.py
OPENS = ("image/jpeg", "image/tiff", "image/png", "image/x-adobe-dng", "image/x-fuji-raf", "image/x-canon-cr2", "image/x-canon-cr3", "image/x-nikon-nef",
         "image/x-sony-arw", "image/x-olympus-orf", "image/x-panasonic-rw2", "image/x-pentax-pef")


def program() -> Path:
    """What starts the window: of the package, or of the environment that filmsim is installed in."""
    return Path(sys.executable) if getattr(sys, "frozen", False) else Path(sys.executable).with_name("filmsim-gui")


def entry(start: Path, icon: Path) -> str:
    quoted = re.sub(r'(["`$\\])', r"\\\1", str(start)).replace("\\", "\\\\").replace("%", "%%")  # escaped for the command, and again for the file
    return "\n".join((
        "[Desktop Entry]", "Type=Application", f"Name={NAME}", "Comment=Makes photos look as if taken on film", f'Exec="{quoted}" %F', f"Icon={icon}", "Terminal=false",
        f"StartupWMClass={NAME}", "Categories=Graphics;Photography;", f"MimeType={';'.join(OPENS)};", ""))


def add() -> Path:
    """Returns the file that stands for the program.  OSError if it can't be written."""
    data = Path(platformdirs.user_data_dir())
    icon, file = data / "icons/hicolor/256x256/apps" / f"{NAME}.png", data / "applications" / f"{NAME}.desktop"
    for f in (icon, file):
        f.parent.mkdir(parents=True, exist_ok=True)
    if not theme.app_image(256).save(str(icon)):
        raise OSError(f"could not write {icon}")
    file.write_text(entry(program(), icon), encoding="utf-8")
    return file
