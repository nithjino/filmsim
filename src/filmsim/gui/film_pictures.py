"""Small pictures of the open photo for the film list: what choosing each film would give.

Made one at a time, for the films in view, while nothing else is being rendered.  An edit stops them.
At this size there is no grain to see, only colour and tone.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from .. import parallel
from ..presets.session import ResolvedSession
from ..render.interface import Cancelled, CancelToken, LinearImage
from ..render.physical import select_renderer
from .document import Document
from .render_controller import RenderController
from .widgets.preview import to_qimage

LOG = logging.getLogger(__name__)
LONG_EDGE = 144  # pixels: twice the size in the list, for high-resolution screens
KEEP = 1000  # pictures, of 55 kB each


class _Signals(QObject):
    done = Signal(str, str, object)  # id, recipe, QImage, or None where the film can't be rendered
    ended = Signal()


class _Job(QRunnable):
    def __init__(self, preset_id: str, recipe: str, rs: ResolvedSession, image: LinearImage, roots, token: CancelToken, signals: _Signals):
        super().__init__()
        self.preset_id, self.recipe, self.rs, self.image = preset_id, recipe, rs, image
        self.roots, self.token, self.signals = roots, token, signals

    def run(self) -> None:
        pic = None
        try:
            parallel.limit_here()
            self.token.check()
            renderer, why = select_renderer(self.rs, self.roots)
            if not why:  # a placeholder would pass for the film here
                pic = to_qimage(renderer.render(self.rs, self.image, None, LONG_EDGE / max(self.image.full_hw), self.token).data)
            self.token.check()
            self.signals.done.emit(self.preset_id, self.recipe, pic)
        except Cancelled:
            pass
        except Exception:  # the list does without it
            LOG.exception("background job failed")
            self.signals.done.emit(self.preset_id, self.recipe, None)
        finally:
            self.signals.ended.emit()


class FilmPictures(QObject):
    made = Signal(str, object)  # a film's id, QImage

    def __init__(self, doc: Document, renderer: RenderController, in_view: Callable[[], list[str]]):
        """``in_view``: the films that need a picture, the most urgent first."""
        super().__init__()
        self.doc, self.renderer, self.in_view = doc, renderer, in_view
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.token: CancelToken | None = None  # of the one being made
        self.signals = _Signals()
        self.signals.done.connect(self._done)
        self.signals.ended.connect(self._ended)
        self._kept: dict[str, QImage | None] = {}  # by recipe, for all photos
        self._shown: dict[str, str] = {}  # id → recipe of its picture in the list
        self._plans: dict[str, tuple[str, ResolvedSession | None]] = {}  # id → recipe and settings, until an edit
        self._image: tuple[LinearImage, LinearImage] | None = None  # the preview's, and a copy with a place of its own for what is prepared from it
        doc.changed.connect(self._plans.clear)
        renderer.state.connect(lambda kind, *_: self.stop() if kind == "busy" else None)
        renderer.settled.connect(self.work)

    def forget(self, all_photos: bool = False) -> None:
        """Another photo is being opened; ``all_photos``: make every picture again."""
        self.stop()
        self._shown.clear()
        self._image = None
        if all_photos:
            self._kept.clear()

    def stop(self) -> None:
        if self.token is not None:
            self.token.cancel()

    def work(self) -> None:
        """Show what is known, and begin the next picture.  The test chart has none."""
        image = self.renderer.current_image()
        if self.token is not None or not self.renderer.idle or image is None or self.renderer.shown is None:
            return
        for pid in self.in_view():
            if pid not in self._plans:
                self._plans[pid] = self._plan(pid)
            recipe, rs = self._plans[pid]
            if self._shown.get(pid) == recipe:
                continue
            if rs is None or recipe in self._kept:
                self._show(pid, recipe)
                continue
            if self._image is None or self._image[0] is not image:
                self._image = image, replace(image, prepared=None, developed=None)
            self.token = CancelToken()
            self.pool.start(_Job(pid, recipe, rs, self._image[1], self.doc.library.curve_roots, self.token, self.signals))
            return

    def _plan(self, pid: str) -> tuple[str, ResolvedSession | None]:
        rs = self.doc.with_film(pid)
        if rs is None:
            return "", None
        s = rs.session.model_copy(deep=True)
        s.render.grain, s.render.seed, s.render.preview_scale = "analytic_preview", 0, 1.0  # nothing of these shows
        rs = replace(rs, session=s)
        parts = (s.input, s.film, rs.stock, rs.development, rs.output, rs.paper_stock, rs.paper_development)
        return "\n".join("" if m is None else m.model_dump_json() for m in parts), rs

    def _show(self, pid: str, recipe: str) -> None:
        self._shown[pid] = recipe
        self.made.emit(pid, self._kept.get(recipe))

    def _done(self, pid: str, recipe: str, pic: QImage | None) -> None:
        self._kept[recipe] = pic
        if len(self._kept) > KEEP:
            del self._kept[next(iter(self._kept))]
        if self._plans.get(pid, ("",))[0] == recipe:  # else an edit came first
            self._show(pid, recipe)

    def _ended(self) -> None:
        self.token = None
        self.work()

    def close(self, ms: int = 3000) -> None:
        self.stop()
        self.pool.waitForDone(ms)
