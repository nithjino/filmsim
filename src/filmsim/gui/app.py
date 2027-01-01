"""GUI entry point: ``filmsim-gui [image or folder]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import log


class Parser(argparse.ArgumentParser):
    """Shows its text in a message box when there is no console, as in the Windows package."""

    def _print_message(self, message, file=None):
        if file is not None or sys.stderr is not None:
            super()._print_message(message, file)
        elif message:
            from PySide6.QtWidgets import QApplication, QMessageBox

            app = QApplication.instance() or QApplication(sys.argv[:1])  # noqa: F841 - a message box needs one
            QMessageBox.information(None, "filmsim", message)

    def error(self, message):
        self.exit(2, self.format_usage() + f"{self.prog}: {message}\n")  # in one piece, for one message box


def parse(argv: list[str]) -> argparse.Namespace:
    ap = Parser(prog="filmsim-gui", description="Film emulsion simulator")
    ap.add_argument("paths", nargs="*", metavar="path", help="images or folder to open")
    ap.add_argument("--version", action="version", version=f"filmsim {log.version()}")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    args = parse(argv[1:])
    log.start()

    from PySide6.QtWidgets import QApplication

    from . import theme
    from .main_window import MainWindow

    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("filmsim")
    app.setWindowIcon(theme.app_icon())
    theme.start()
    win = MainWindow()
    if len(args.paths) > 1:  # e.g. several photos dropped on the program's icon
        win.open_paths([Path(p) for p in args.paths])
    elif args.paths:
        path = Path(args.paths[0])
        win.open_folder(path) if path.is_dir() else win.open_image(args.paths[0])
    win.show()
    code = app.exec()
    win.renderer.finish()
    return code


if __name__ == "__main__":
    sys.exit(main())
