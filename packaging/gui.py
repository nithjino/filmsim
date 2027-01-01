import multiprocessing
import os
import sys


def check() -> int:
    """``--check``, for tools/package_windows.py: 0 if the window opens and shows a render of the test chart.
    A file name after it: save a picture of the window there."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from filmsim import log
    from filmsim.gui import theme
    from filmsim.gui.main_window import MainWindow

    if log.start() is None:
        return 5

    app = QApplication(sys.argv[:1])
    theme.start()
    win = MainWindow()
    picture = sys.argv[sys.argv.index("--check") + 1 :]

    def rendered(out, msg) -> None:
        saved = not picture or win.grab().save(picture[0])
        app.exit(0 if out is not None and saved else 1)

    win.renderer.rendered.connect(rendered)
    win.renderer.blocked.connect(lambda msg: app.exit(4))  # errors in the settings, or no presets
    QTimer.singleShot(500_000, lambda: app.exit(2))  # the first render compiles the loops
    win.show()
    return app.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--check" in sys.argv:
        code = 3
        try:
            code = check()
        finally:
            os._exit(code)  # an error would open a message box, and nobody is there to close it
    from filmsim.gui.app import main

    sys.exit(main())
