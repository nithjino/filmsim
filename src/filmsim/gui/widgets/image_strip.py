"""Strip of thumbnails: the images of a folder, a double click opens one.

The thumbnails are the camera's own previews from the RAW files, read in the
background.  They don't show the film.
"""

from __future__ import annotations

import io
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import rawpy
from PIL import Image, ImageOps
from PySide6.QtCore import (
    QObject,
    QPointF,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QImageReader,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSizePolicy,
    QStackedLayout,
    QWidget,
)

from ...batch import find_images
from ...io.raw import RASTER_EXTS, RAW_EXTS
from ...presets import sidecar
from ...render.interface import CancelToken
from .. import theme

LOG = logging.getLogger(__name__)
THUMB = QSize(150, 100)
THREADS = 2  # the preview needs the rest
PATH = Qt.ItemDataRole.UserRole
_PATTERNS = sorted(f"*{ext}" for ext in RAW_EXTS | RASTER_EXTS)
if sys.platform == "linux":  # its file dialogs tell capitals apart, and cameras write them
    _PATTERNS += [p.upper() for p in _PATTERNS]
IMAGE_FILTER = f"Images ({' '.join(_PATTERNS)});;All files (*)"
MARK = QColor(255, 150, 0)
LIST_STYLE = "QListWidget::item:selected { background: palette(highlight); color: palette(highlighted-text); }"
STATE_TEXT = {
    sidecar.UNOPENED: "Not opened yet",
    sidecar.OPENED: "Opened, not adjusted",
    sidecar.ADJUSTED: "Adjusted",
    sidecar.UNREADABLE: "The settings file can't be read",
}
TURNS = {3: 180, 5: 270, 6: 90}  # LibRaw's flip → degrees clockwise


def _read(reader: QImageReader) -> QImage | None:
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid():  # JPEGs decode much faster at a smaller size
        longest = max(THUMB.width(), THUMB.height())
        reader.setScaledSize(size.scaled(longest, longest, Qt.AspectRatioMode.KeepAspectRatio))
    img = reader.read()
    return None if img.isNull() else img


def thumbnail(path: Path) -> QImage | None:
    """A small picture of the file, or None if it has none that can be read."""
    if path.suffix.lower() not in RAW_EXTS:
        return _read(QImageReader(str(path)))
    try:
        with rawpy.imread(str(path)) as raw:
            t = raw.extract_thumb()
            turn = TURNS.get(raw.sizes.flip, 0)
        px = t.data
        if t.format == rawpy.ThumbFormat.JPEG:  # LibRaw makes sure that it says which way is up
            # Not with a QImageReader: reading from memory it waits for Python while it holds a lock that the window's icons need, which froze the program
            with Image.open(io.BytesIO(px)) as im:
                im.thumbnail((max(THUMB.width(), THUMB.height()),) * 2)
                px, turn = np.asarray(ImageOps.exif_transpose(im).convert("RGB")), 0
    except (rawpy.LibRawError, OSError):
        return None
    h, w = px.shape[:2]
    return QImage(px.tobytes(), w, h, 3 * w, QImage.Format.Format_RGB888).copy().transformed(QTransform().rotate(turn))


def framed(pic: QPixmap, colour: QColor) -> QPixmap:
    out = QPixmap(pic)
    p = QPainter(out)
    p.setPen(QPen(QColor(255, 255, 255), 8))  # the white line shows on a selected thumbnail
    p.drawRect(out.rect())
    p.setPen(QPen(colour, 5))
    p.drawRect(out.rect())
    p.end()
    return out


def marked(pic: QPixmap) -> QPixmap:
    """With a dot in the corner."""
    out = QPixmap(pic)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(255, 255, 255), 2))
    p.setBrush(MARK)
    p.drawEllipse(QPointF(out.width() - 12, 12), 6, 6)
    p.end()
    return out


class StripSignals(QObject):
    done = Signal(object, object, object)  # token, path, QImage, or None if the file has no picture that can be read
    state = Signal(object, object, int, object)  # token, path, number of the request, sidecar.state()


class _StateJob(QRunnable):
    def __init__(self, path: Path, token: CancelToken, number: int, signals: StripSignals):
        super().__init__()
        self.path, self.token, self.number, self.signals = path, token, number, signals

    def run(self) -> None:
        if not self.token.cancelled:
            self.signals.state.emit(self.token, self.path, self.number, sidecar.state(self.path))


class ThumbJob(QRunnable):
    def __init__(self, path: Path, token: CancelToken, signals: StripSignals):
        super().__init__()
        self.path, self.token, self.signals = path, token, signals

    def run(self) -> None:
        if self.token.cancelled:
            return
        try:
            img = thumbnail(self.path)
        except Exception:  # a damaged file can go wrong in many ways: it has no picture, and the others follow
            LOG.exception("background job failed")
            img = None
        if not self.token.cancelled:
            self.signals.done.emit(self.token, self.path, img)


def _key(p: Path) -> str:
    return os.path.normcase(os.path.abspath(p))


class EnterList(QListWidget):
    def keyPressEvent(self, ev) -> None:  # noqa: N802 - Qt API
        super().keyPressEvent(ev)
        if sys.platform == "darwin" and ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem() is not None:
            self.itemActivated.emit(self.currentItem())  # Qt does this itself on other systems


class ImageStrip(QWidget):
    open_requested = Signal(object)  # Path
    batch_requested = Signal(list)  # Paths
    moved = Signal()  # another image is open, or the strip has other images
    copy_requested = Signal(list)  # Paths: give them the open image's settings
    reading = Signal(str)  # how far the thumbnails are, "" when all are read

    def __init__(self, preset_look: Callable[[str], str | None] = lambda _pid: None) -> None:
        """``preset_look``: ``sidecar.preset_look`` with the library."""
        super().__init__()
        self.preset_look = preset_look
        self._looks: dict[str, str | None] = {}
        self.stack = QStackedLayout(self)
        image, folder = (QKeySequence(k).toString(QKeySequence.SequenceFormat.NativeText) for k in ("Ctrl+O", "Ctrl+Shift+O"))  # ⌘O on macOS
        self.hint = QLabel(f"Open an image ({image}) or a folder ({folder}), or drop one on the window")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setStyleSheet(theme.QUIET)
        self.hint.setWordWrap(True)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # one long line would widen the window
        self.stack.addWidget(self.hint)
        self.list = EnterList()
        self.list.setAccessibleName("Images")
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setFlow(QListWidget.Flow.LeftToRight)
        self.list.setWrapping(False)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setIconSize(THUMB)
        self.restyle()
        text = self.list.fontMetrics().height()
        self.list.setGridSize(QSize(THUMB.width() + 12, THUMB.height() + text + 14))
        self.list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.list.setMinimumHeight(THUMB.height() + text + 36)
        self.list.setToolTip("Double-click to open, Ctrl or Shift to select several. Frame = open, dot = adjusted")
        self.list.itemActivated.connect(lambda it: self.open_requested.emit(it.data(PATH)))  # double click or Enter
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.stack.addWidget(self.list)
        self._blank = QPixmap(THUMB)
        self._blank.fill(Qt.GlobalColor.darkGray)
        self._pics: dict[str, QPixmap] = {}
        self._states: dict[str, str] = {}
        self._asked: dict[str, int] = {}  # the latest request for an image: older answers don't count
        self._current: Path | None = None
        self._items: dict[str, QListWidgetItem] = {}
        self._token = CancelToken()
        self._signals = StripSignals()
        self._signals.done.connect(self._thumb)
        self._signals.state.connect(self._state)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(THREADS)

    # ------------------------------------------------------------ images

    def restyle(self) -> None:
        """Also after a change of theme: a style sheet keeps the colours it was set with."""
        self.list.setStyleSheet("")
        self.list.setStyleSheet(LIST_STYLE)

    def images(self) -> list[Path]:
        return [self.list.item(i).data(PATH) for i in range(self.list.count())]

    def set_images(self, images: list[Path], current: Path | None = None) -> None:
        """``current``: the open image.  It may be missing here."""
        self._current = current
        self._token.cancel()
        self.pool.clear()
        self._token = CancelToken()
        self.list.clear()
        self._items, self._pics, self._states = {}, {}, {}
        self._read = 0
        for p in images:
            it = QListWidgetItem(QIcon(self._blank), p.name)
            it.setData(PATH, p)
            self.list.addItem(it)
            self._items[_key(p)] = it
            self._show(_key(p))
        self.refresh_marks()  # before the pictures, which take longer
        for p in images:
            self.pool.start(ThumbJob(p, self._token, self._signals))
        self._tell()
        self.stack.setCurrentIndex(1 if images else 0)
        if current is not None and _key(current) in self._items:
            self.show_current(current)
        else:
            self.moved.emit()

    def show_current(self, image: Path | None) -> None:
        """Mark the open image.  One that isn't in the strip brings the RAW files of its folder."""
        before, self._current = self._current, image
        for p in (before, image):
            if p is not None and _key(p) in self._items:
                self._show(_key(p))
        if image is None:
            self.list.clearSelection()
            self.list.setCurrentItem(None)
            self.moved.emit()
            return
        it = self._items.get(_key(image))
        if it is None:
            try:
                found = find_images([image.parent])
            except OSError:
                found = []
            if _key(image) not in {_key(p) for p in found}:  # not a RAW file
                found = sorted([*found, image], key=lambda p: p.name.lower())
            self.set_images(found, image)  # calls this again
            return
        self.list.setCurrentItem(it)
        self.list.scrollToItem(it)
        self.moved.emit()

    def refresh_marks(self) -> None:
        """Read again, in the background, which images are adjusted."""
        self._looks.clear()  # presets may have changed
        for k, it in self._items.items():
            self._asked[k] = self._asked.get(k, 0) + 1
            self.pool.start(_StateJob(it.data(PATH), self._token, self._asked[k], self._signals))

    def refresh_mark(self, image: Path) -> None:
        """One image, at once."""
        k = _key(image)
        if k in self._items:
            self._asked[k] = self._asked.get(k, 0) + 1
            self._state(self._token, image, self._asked[k], sidecar.state(image))

    def state_of(self, image: Path) -> str | None:
        return self._states.get(_key(image))

    def _state(self, token: CancelToken, path: Path, number: int, found: tuple) -> None:
        k = _key(path)
        if token is not self._token or number != self._asked.get(k):
            return
        state, older = found
        if older is not None and older[1] is not None:
            if older[0] not in self._looks:
                self._looks[older[0]] = self.preset_look(older[0])
            if older[1] == self._looks[older[0]]:
                state = sidecar.OPENED
        self._states[k] = state
        self._show(k)

    def _show(self, k: str) -> None:
        it, state = self._items[k], self._states.get(k)
        pic = self._pics.get(k, self._blank)
        is_open = self._current is not None and _key(self._current) == k
        if is_open:
            pic = framed(pic, self.palette().accent().color())
        pic = marked(pic) if state == sidecar.ADJUSTED else pic
        icon = QIcon(pic)
        icon.addPixmap(pic, QIcon.Mode.Selected)  # without the tint Qt gives it
        it.setIcon(icon)
        it.setToolTip("\n".join(x for x in (str(it.data(PATH)), "Open now" if is_open else "", STATE_TEXT.get(state or "")) if x))

    @property
    def current(self) -> Path | None:
        return self._current

    def position(self) -> tuple[str, str]:
        """The open image as ("folder/file", "(1/10)").  Empty without one, or where it isn't in the strip."""
        p = self._current
        if p is None:
            return "", ""
        it = self._items.get(_key(p))
        name = f"{p.parent.name}/{p.name}" if p.parent.name else p.name  # a drive has no name
        return name, f"({self.list.row(it) + 1}/{self.list.count()})" if it is not None else ""

    def neighbour(self, step: int) -> Path | None:
        """The image ``step`` places from the open one, or None at the end."""
        images = self.images()
        keys = [_key(p) for p in images]
        if self._current is None or _key(self._current) not in keys:
            return images[0] if images else None
        i = keys.index(_key(self._current)) + step
        return images[i] if 0 <= i < len(images) else None

    def _thumb(self, token: CancelToken, path: Path, img: QImage | None) -> None:
        if token is not self._token:
            return
        self._read += 1
        self._tell()
        if img is not None and _key(path) in self._items:
            self._pics[_key(path)] = QPixmap.fromImage(img)
            self._show(_key(path))

    def _tell(self) -> None:
        n = self.list.count()
        self.reading.emit(f"Reading thumbnails, {self._read} of {n}" if self._read < n else "")

    def stop(self) -> None:
        self._token.cancel()
        self.pool.clear()
        self.pool.waitForDone(5000)

    # ------------------------------------------------------------ mouse

    def _menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        if it is None:
            return
        m = self.menu(it)
        m.exec(self.list.viewport().mapToGlobal(pos))
        m.deleteLater()

    def menu(self, it: QListWidgetItem) -> QMenu:
        chosen = [i.data(PATH) for i in self.list.selectedItems()] if it.isSelected() else [it.data(PATH)]
        m = QMenu(self)
        m.setToolTipsVisible(True)
        m.addAction("Open", lambda: self.open_requested.emit(it.data(PATH)))
        m.addAction(f"Add {len(chosen)} images to Shoot" if len(chosen) > 1 else "Add to Shoot", lambda: self.batch_requested.emit(chosen))
        m.addAction("Add all to Shoot", lambda: self.batch_requested.emit(self.images()))
        m.addSeparator()
        m.addAction("Select all", self.list.selectAll)
        others = [p for p in chosen if self._current is None or _key(p) != _key(self._current)]
        text = "Copy settings to the selected images"
        if self._current is not None and others:
            text = f"Copy settings of {self._current.name} to {others[0].name if len(others) == 1 else f'{len(others)} images'}"
        a = m.addAction(text, lambda: self.copy_requested.emit(others))
        a.setEnabled(self._current is not None and bool(others))
        a.setToolTip("Film, development, output and render settings of the open image. Exposure, tone, white balance and lens stay as they are")
        return m
