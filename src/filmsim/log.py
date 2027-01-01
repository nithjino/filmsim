"""The app's log file, ``filmsim.log`` in the user's data folder: warnings, errors and crashes.

The packaged window has no console, so without this an error leaves nothing behind.
"""

from __future__ import annotations

import faulthandler
import logging
import os
import platform
import sys
import threading
from importlib import metadata
from pathlib import Path

from .settings import user_data_dir

LOG = logging.getLogger("filmsim")
KEEP_BYTES = 1_000_000  # a larger file becomes filmsim.old.log at the next start


def version() -> str:
    """The version, and in a package the commit it was made from."""
    try:
        v = metadata.version("filmsim")
    except metadata.PackageNotFoundError:
        return "unknown"
    try:
        commit = (Path(sys._MEIPASS) / "commit.txt").read_text(encoding="utf-8").strip() if hasattr(sys, "_MEIPASS") else ""
    except OSError:
        commit = ""
    return f"{v} ({commit})" if commit else v


def log_path() -> Path:
    return user_data_dir() / "filmsim.log"


def start() -> Path | None:
    """Write to the log file from now on, uncaught errors included.  None if the file can't be written."""
    root = logging.getLogger()
    LOG.setLevel(logging.INFO)
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setLevel(logging.WARNING)
        root.addHandler(console)
    sys.excepthook = _uncaught
    threading.excepthook = lambda a: _uncaught(a.exc_type, a.exc_value, a.exc_traceback)
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > KEEP_BYTES:
            try:
                os.replace(path, path.with_suffix(".old.log"))
            except OSError:
                pass  # another window has it open
        handler = logging.FileHandler(path, encoding="utf-8", errors="replace")
    except OSError as e:
        LOG.warning("no log file: %s", e)
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    faulthandler.enable(handler.stream)  # crashes outside Python, e.g. in a graphics driver
    LOG.info("filmsim %s, Python %s, %s", version(), platform.python_version(), platform.platform())
    return path


def _uncaught(kind, error, tb) -> None:
    if issubclass(kind, SystemExit):  # a thread that ends itself is no error
        return
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, error, tb)
        return
    LOG.critical("uncaught error", exc_info=(kind, error, tb))
