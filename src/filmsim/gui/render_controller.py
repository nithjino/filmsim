"""Debounced, cancellable background rendering (§5.4).

Edits restart a ~150 ms timer; when it fires, the previous job is cancelled
and a new one is queued on the thread pool.  Results from stale jobs are
dropped.  Built now because the real renderer will be slow.
"""

from __future__ import annotations

import copy
import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from .. import parallel, settings
from ..batch import render_costs, render_file, same_file
from ..io.raw import (
    ImageLoadError,
    PickError,
    Source,
    chart_source,
    level_at,
    needs_full_size,
    open_source,
)
from ..presets import paths, sidecar
from ..presets.library import load_file
from ..render.input_stage import plain_view
from ..render.interface import Cancelled, CancelToken, LinearImage
from ..render.physical import select_renderer
from ..schema.models import Session
from ..sim import fit, pipeline
from ..sim.lens import source_point
from ..sim.white_balance import WhiteBalance
from .document import Document
from .widgets.histogram import count_levels
from .widgets.preview import clip_overlay, to_qimage

LOG = logging.getLogger(__name__)

DEBOUNCE_MS = 150
LIVE_S = 1.0  # previews that take less follow a slider while it moves.  The last one then comes later, by up to this long
UNREADABLE = "This photo can't be read: "


class _Signals(QObject):
    done = Signal(int, object, str)  # generation, DisplayImage | None, message
    progress = Signal(int, str, float)  # generation, step (one of STEPS), share done
    reading = Signal(int, float)  # generation, seconds that reading the file takes, by how long the last ones took
    picked = Signal(object, str, object, str)  # image path, what was picked, result | None, message
    plain = Signal(object, object)  # image path, (picture, overlay, share clipped)


class _Decoded:
    """A place for one decoded file.  Whoever holds the lock reads the file; others wait for it."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.source: Source | None = None
        self.message = ""
        self.failed = False  # when read ahead: don't try again after every edit


def _name(path: str | None) -> str | None:
    return None if path is None else os.path.normcase(path)


class ImageCache:
    """Decoded files, and the image the last render used.

    Decodes don't depend on the settings, so changing the white balance or the
    highlights only repeats the cheap part.  Kept for the open image and its
    neighbours in the strip (``keep_only``).  ``read_ahead`` runs in a thread of its own,
    the rest in the render thread, apart from ``image``.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()  # for the dictionary, never held while a file is read
        self.sources: dict[tuple, _Decoded] = {}  # by (path, half size)
        self.key: tuple | None = None
        self.image: LinearImage | None = None

    def clear(self) -> None:
        with self.lock:
            self.sources.clear()
        self.key = self.image = None

    def keep_only(self, paths: list[str | None]) -> None:
        """Forget the decodes of all other files."""
        names = {_name(p) for p in paths}
        with self.lock:
            for k in [k for k in self.sources if k[0] not in names]:
                del self.sources[k]

    def _place(self, path: str | None, half: bool) -> _Decoded:
        with self.lock:
            return self.sources.setdefault((_name(path), half), _Decoded())

    def state(self, path: str | None, half: bool) -> str:
        """"" if nobody has asked for the file yet, "begun" or "read"."""
        with self.lock:
            d = self.sources.get((_name(path), half))
        return "" if d is None else "begun" if d.source is None else "read"

    def source(self, path: str | None, half: bool) -> tuple[Source, str]:
        d = self._place(path, half)
        with d.lock:
            if d.source is None:
                if path is None:
                    d.source, d.message = chart_source(), "No image: showing the built-in test chart"
                else:
                    d.source = open_source(path, half)
            return d.source, d.message

    def loaded(self, path: str | None, half: bool) -> Source | None:
        """The file if it is in memory at that size or larger, or is being read right now.  Any thread."""
        for size in (half, not half):
            with self.lock:
                d = self.sources.get((_name(path), size))
            if d is None:
                continue
            with d.lock:
                src = d.source if path is not None else None
            if src is not None and (size == half or not size or not src.is_raw):  # only RAWs have a half size
                return src
        return None

    def read_ahead(self, key: tuple, token: CancelToken) -> None:
        """Decode a file that may be opened next.  Its errors are reported when it is opened."""
        path, wb, highlights, half = key
        with self.lock:  # a neighbour needs one size only
            self.sources.pop((_name(path), not half), None)
        d = self._place(path, half)
        with d.lock:
            if token.cancelled or d.failed:
                return
            try:
                if d.source is None:
                    d.source = open_source(path, half)
                d.source.prepare(wb, highlights)
            except (ImageLoadError, OSError, ValueError, MemoryError):
                d.source, d.failed = None, True

    def get(self, key: tuple) -> tuple[LinearImage, str]:
        """Raises ImageLoadError where the file can't be read.  The next call tries again."""
        path, wb, highlights, half = key
        if key != self.key or self.image is None:
            self.key = self.image = None  # frees it before the next one is made
            self.image = self.source(path, half)[0].develop(wb, highlights)
            self.key = key
        msg = self.source(path, half)[1]
        if not msg:
            fh, fw = self.image.full_hw
            msg = f"{Path(path).name}: {fw}×{fh}, decoded at {'half' if half else 'full'} size"
        return self.image, ", ".join(filter(None, (msg, self.image.note)))


class RenderJob(QRunnable):
    def __init__(self, gen, rs, image_key, cache, roots, token, signals, fresh=False):
        super().__init__()
        self.fresh = fresh  # read the file and build the film model again
        self.gen, self.rs, self.image_key, self.cache = gen, rs, image_key, cache
        self.roots, self.token, self.signals = roots, token, signals

    def run(self) -> None:
        self.began = time.monotonic()
        try:
            parallel.limit_here()
            self.token.check()
            if self.fresh:
                self.cache.clear()
                pipeline.clear_cache()
                fit.clear_cache()
            if self.cache.key != self.image_key:
                self.signals.progress.emit(self.gen, "open", 0.0)
            img, msg = self._read()
            self.token.check()
            self.signals.progress.emit(self.gen, "prepare", 0.0)
            self.token.plan(**render_costs(self.rs, self.rs.session.render.preview_scale))
            out = select_renderer(self.rs, self.roots).render(self.rs, img, None, self.rs.session.render.preview_scale, self.token)
            self.token.check()
            out.screen = tuple(None if a is None else to_qimage(a) for a in (out.data, out.before))  # here, so that the window doesn't wait
            out.levels = count_levels(out.screen[0])
            out.seconds = time.monotonic() - self.began
            self.signals.done.emit(self.gen, out, msg)
        except Cancelled:
            return
        except ImageLoadError as e:
            self.signals.done.emit(self.gen, None, f"{UNREADABLE}{e}")
        except Exception as e:  # noqa: BLE001 - report renderer bugs in the UI
            LOG.exception("background job failed")
            self.signals.done.emit(self.gen, None, f"render failed: {e}")


    def _read(self) -> tuple[LinearImage, str]:
        """The readers can't tell how far they are, so the progress bar goes by the time that files of this kind and size took."""
        path, _, _, half = self.image_key
        state = self.cache.state(path, half)
        if path is None or state == "read" or not os.path.isfile(path):
            return self.cache.get(self.image_key)
        kind, mb, began = f"read {Path(path).suffix.lower()} {'half' if half else 'full'}", os.path.getsize(path) / 1e6, time.monotonic()
        if usual := settings.pace().get(kind):
            self.signals.reading.emit(self.gen, usual * mb)
        found = self.cache.get(self.image_key)
        self.began = time.monotonic()  # the next edits don't read the file
        if not state:  # else it was read ahead, in part
            settings.learn_pace({kind: (self.began - began) / max(mb, 0.1)})
        return found


def image_key(path: str | None, session: Session) -> tuple:
    """What decides how an image is read: path, white balance, highlights, half size or not."""
    inp = session.input
    return path, WhiteBalance.of(inp), inp.highlights.reconstruction, not needs_full_size(session.render.preview_scale)


class ReadAheadJob(QRunnable):
    """Decode a neighbour of the open image, as its own settings need it."""

    def __init__(self, path: Path, start: Session | None, cache: ImageCache, token: CancelToken):
        """``start``: the settings it would get if it has none yet."""
        super().__init__()
        self.path, self.start, self.cache, self.token = path, start, cache, token

    def run(self) -> None:
        if self.token.cancelled:
            return
        try:
            session, f = self.start, sidecar.sidecar_path(self.path)
            if f.exists():
                try:
                    session = Session.model_validate(load_file(f).data)
                except ValidationError:
                    pass  # written by hand or damaged: most likely it is read the same way
            if session is not None:
                self.cache.read_ahead(image_key(str(self.path), session), self.token)
        except Exception:  # the image can still be opened as usual
            LOG.exception("background job failed")


class PickJob(QRunnable):
    """Measure one spot: for "neutral" the filter that makes it so, for the exposure pickers its brightness."""

    def __init__(self, what, image_key, lens, x, y, cache, signals):
        super().__init__()
        self.what = what
        self.image_key, self.lens, self.x, self.y = image_key, lens, x, y
        self.cache, self.signals = cache, signals

    def run(self) -> None:
        path, _wb, _highlights, half = self.image_key
        try:
            if self.what == "neutral":
                src, _ = self.cache.source(path, half)
                h, w = src.clipped.shape
                result = src.neutral_at(*source_point(self.x, self.y, h, w, self.lens, src.lens_profile))
            else:
                img, _ = self.cache.get(self.image_key)
                h, w = img.data.shape[:2]
                result = level_at(img, *source_point(self.x, self.y, h, w, self.lens, img.lens_profile), self.what == "brightest")
            self.signals.picked.emit(path, self.what, result, "")
        except (PickError, ImageLoadError) as e:
            self.signals.picked.emit(path, self.what, None, str(e))
        except Exception as e:  # noqa: BLE001 - report in the UI
            LOG.exception("background job failed")
            self.signals.picked.emit(path, self.what, None, f"Pick failed: {e}")


class PlainJob(QRunnable):
    """The picture to click in for the pickers: the image without exposure, tone and film."""

    def __init__(self, path, inp, image: LinearImage, scale: float, with_wb: bool, signals):
        super().__init__()
        self.path, self.inp, self.image, self.scale, self.with_wb, self.signals = path, inp, image, scale, with_wb, signals

    def run(self) -> None:
        try:
            parallel.limit_here()
            rgb, clipped = plain_view(self.inp, self.image, self.scale, self.with_wb)
            over, shares = clip_overlay(rgb, clipped, film=False)
            self.signals.plain.emit(self.path, (to_qimage(rgb), over, shares[2]))
        except Exception:  # the film picture stays, a click works there too
            LOG.exception("background job failed")


STEPS = {"open": "Opening the image", "prepare": "Preparing the film", "light": "Exposing the film", "grain": "Developing the grain", "scan": "Scanning", "print": "Printing", "save": "Saving"}


def time_left(elapsed_s: float, share: float) -> str:
    """"" while it is too early to tell."""
    if elapsed_s < 3 or share < 0.01:
        return ""
    return about_left(elapsed_s * (1 - share) / share)


def about_left(s: float) -> str:
    if s < 60:
        return f", about {max(5, 5 * round(s / 5))} s left"
    return f", about {round(s / 60)} min left" if s < 5400 else f", about {round(s / 3600)} hours left"


class _ExportSignals(QObject):
    progress = Signal(str, float)  # step (one of STEPS), share done
    done = Signal(str, str)  # path ("" on failure or cancel), message


@dataclass
class Export:
    """One that is running or waiting."""

    out_path: str
    token: CancelToken


class ExportJob(QRunnable):
    """Render the current settings and save.  ``scale`` 1: every sensor pixel."""

    def __init__(self, rs, image_key, cache, roots, out_path, scale, token, signals):
        super().__init__()
        self.cache = cache
        self.rs, self.image_key, self.roots = rs, image_key, roots
        self.out_path, self.scale, self.token, self.signals = out_path, scale, token, signals
        self.grain = settings.export().grain

    def run(self) -> None:
        try:
            self.token.check()  # cancelled while it waited for another export
            path = self.image_key[0]
            h, w = render_file(self.rs, path, self.out_path, self.roots, self.scale, cancel=self.token, grain=self.grain,
                               source=self.cache.loaded(path, not needs_full_size(self.scale)))
            self.signals.done.emit(str(self.out_path), f"Exported {Path(self.out_path).name} ({w}×{h}).")
        except Cancelled:
            self.signals.done.emit("", f"Export of {Path(self.out_path).name} cancelled.")
        except Exception as e:  # noqa: BLE001 - report in the UI
            LOG.exception("background job failed")
            self.signals.done.emit("", f"Export of {Path(self.out_path).name} failed: {e}")


class RenderController(QObject):
    rendered = Signal(object, str)  # DisplayImage, message
    blocked = Signal(str)
    exported = Signal(str, str)  # path ("" on failure or cancel), message
    export_progress = Signal(float, str)  # share done, what it is doing
    picked = Signal(str, object, str)  # what was picked, gains or brightness | None, message
    plain = Signal(object)  # the open image without exposure, tone and film: (picture, overlay, share clipped)
    opening = Signal(str)  # another image, by its file name, "" for the test chart: what is on screen belongs to the last one
    state = Signal(str, str, str)  # "busy", "done", "blocked" or "failed"; two lines for below the picture
    progress = Signal(str, float)  # what the preview is doing, share done, 0 while that can't be told
    settled = Signal()  # the preview is done and nothing else is due

    def __init__(self, doc: Document, neighbours: Callable[[], list[Path]] = list, start_preset: Callable[[], str] | None = None):
        """``neighbours``: the images that may be opened next, likeliest first.
        ``start_preset``: the session preset for those without settings."""
        super().__init__()
        self.doc, self.neighbours, self.start_preset = doc, neighbours, start_preset
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(DEBOUNCE_MS)
        self.timer.timeout.connect(self._start)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.gen = 0
        self.token: CancelToken | None = None
        self.cache = ImageCache()
        self.signals = _Signals()
        self.signals.done.connect(self._done)
        self.signals.progress.connect(self._progress)
        self.signals.reading.connect(self._reading)
        self._clock = QTimer(self)  # runs while a file is read and it is known how long that takes
        self._clock.setInterval(100)
        self._clock.timeout.connect(self._tick)
        self._read_began, self._read_s = 0.0, 1.0
        self.signals.picked.connect(self._picked)
        self.signals.plain.connect(self._plain)
        self.plain_pool = QThreadPool(self)  # separate, so it doesn't wait for a preview
        self.plain_pool.setMaxThreadCount(1)
        self.renders = 0  # completed renders (tests)
        self._fresh = False
        self._stopped = False
        self._began = 0.0
        self.last_key: tuple | None = None
        self.shown: str | None = None  # path of the image in the preview
        self._wanted: str | None = ""  # path of the image last asked for; "" before the first
        self._film = self._recipe = ""  # names of the film and of everything that is being rendered
        self._shown_film = ""  # of the one in the preview, "" while that is empty
        self.ahead_pool = QThreadPool(self)  # separate, so an edit doesn't wait for a neighbour's decode
        self.ahead_pool.setMaxThreadCount(1)
        self.ahead_token = CancelToken()
        self._busy = False  # a preview is due or running
        self._live = False  # the last preview of this image was a quick one
        self._due = False  # another one follows the one that is running
        self.export_pool = QThreadPool(self)  # separate, so previews keep working
        self.export_pool.setMaxThreadCount(1)
        self.exports: deque[Export] = deque()  # the running one and those waiting
        self.export_signals = _ExportSignals()
        self.export_signals.done.connect(self._export_done)
        self.export_signals.progress.connect(self._export_progress)
        self._export_began = 0.0

    def schedule(self) -> None:
        if self._stopped:
            return
        path = self._path()
        if path != self._wanted:
            self._wanted, self._shown_film, self._live = path, "", False
            self._drop_running()  # its picture must not appear under the new image's name
            self.opening.emit(Path(path).name if path else "")
            self.progress.emit(STEPS["open"], 0.0)
        elif not self._busy:
            self.progress.emit(STEPS["prepare"], 0.0)
        self._busy = True
        self._stop_reading_ahead()
        self._say_busy()
        if not (self._live and self.timer.isActive()):  # a slow preview waits until the slider rests
            self.timer.start()

    @property
    def idle(self) -> bool:
        return not self._busy and not self._stopped

    def _drop_running(self) -> None:
        if self.token is not None:
            self.token.cancel()
        self.token, self._due = None, False
        self._clock.stop()
        self.gen += 1

    def _showing(self) -> str:
        return f"Showing {self._shown_film}" if self._shown_film else "No preview yet"

    def _say_busy(self) -> None:
        rs = self.doc.sres.resolved
        film = rs.stock.name if rs is not None else ""
        self.state.emit("busy", "Showing the last preview" if film and film == self._shown_film else self._showing(), f"Rendering {film}".strip())

    def _progress(self, gen: int, step: str, share: float) -> None:
        if gen == self.gen:
            self._clock.stop()
            self.progress.emit(STEPS[step], share)

    def _reading(self, gen: int, seconds: float) -> None:
        if gen == self.gen:
            self._read_began, self._read_s = time.monotonic(), max(seconds, 0.1)
            self._clock.start()

    def _tick(self) -> None:
        self.progress.emit(STEPS["open"], min((time.monotonic() - self._read_began) / self._read_s, 0.95))

    def _stop_reading_ahead(self) -> None:
        """A decode that has begun is finished."""
        self.ahead_token.cancel()
        self.ahead_pool.clear()

    def read_ahead(self) -> None:
        """Decode the neighbours of the open image, unless a preview needs the processor.  It is called again after that."""
        if self._stopped or self._busy:
            return
        self._stop_reading_ahead()
        paths = self.neighbours()
        self.cache.keep_only([self.last_key[0] if self.last_key else None, *map(str, paths)])
        start = None
        if self.start_preset is not None and any(not sidecar.sidecar_path(p).exists() for p in paths):
            start = self.doc.library.resolve(self.start_preset(), validate=False).model
        self.ahead_token = CancelToken()
        for p in paths:
            self.ahead_pool.start(ReadAheadJob(p, start, self.cache, self.ahead_token))

    def refresh(self) -> None:
        """Render again now, from the file on disk and without anything cached."""
        self._fresh = True
        self.schedule()

    def _path(self) -> str | None:
        """The open image, also while the settings have errors."""
        path = paths.get(self.doc.sres.session.data, ("input", "path"))
        if not path or not isinstance(path, str):
            return None
        p, sp = Path(path), self.doc.session_entry.path
        return str(p if p.is_absolute() or sp is None else sp.parent / p)

    def _image_key(self, rs) -> tuple:
        return image_key(self._path(), rs.session)

    def pick(self, what: str, x: float, y: float) -> None:
        """``what``: neutral, darkest, middle or brightest.  Measure the spot at (x, y), fractions of the picture shown; ``picked`` has the result."""
        rs = self.doc.sres.resolved
        if rs is not None and self._image_key(rs)[0] == self.shown:  # else the click was on the last image's picture
            self.pool.start(PickJob(what, self._image_key(rs), copy.deepcopy(rs.session.input.lens), x, y, self.cache, self.signals))

    def _picked(self, path, what: str, result, msg: str) -> None:
        rs = self.doc.sres.resolved
        if rs is not None and self._image_key(rs)[0] == path:  # else another image was opened meanwhile
            self.picked.emit(what, result, msg)

    def ask_plain(self, with_wb: bool) -> None:
        """Make the picture for the pickers; ``plain`` has it.  Nothing happens while the settings
        need another decode or white balance than the last preview had: ask again after the next one."""
        rs, img = self.doc.sres.resolved, self.current_image()
        if self._stopped or rs is None or img is None or self._image_key(rs) != self.last_key or self.last_key[0] != self.shown:
            return
        inp = copy.deepcopy(rs.session.input)
        self.plain_pool.start(PlainJob(self.shown, inp, img, rs.session.render.preview_scale, with_wb, self.signals))

    def _plain(self, path, view: tuple) -> None:
        rs = self.doc.sres.resolved
        if rs is not None and self._image_key(rs)[0] == path:  # else another image was opened meanwhile
            self.plain.emit(view)

    def _start(self) -> None:
        if self._live and self.token is not None:
            if time.monotonic() - self._began < LIVE_S:  # show that one first, or nothing would show while a slider moves
                self._due = True
                self.timer.start()  # it may turn out to be a slow one
                return
            self._live = False
        self._drop_running()  # nothing that is still running may be shown as the current settings
        sres = self.doc.sres
        errs = [i for i in sres.issues if i.is_error]
        rs = sres.resolved
        if errs or rs is None:
            self.blocked.emit(f"Rendering blocked: {len(errs)} error(s), click the notice in the status bar")
            self.state.emit("blocked", "Preview out of date, the settings have errors", self._showing())
            self._busy = False
            self.read_ahead()
            return
        self.token = CancelToken(lambda step, share, gen=self.gen: self.signals.progress.emit(gen, step, share))
        self.last_key = self._image_key(rs)
        self._film = rs.stock.name
        self._recipe = " · ".join((Path(self.last_key[0]).name if self.last_key[0] else "Test chart", rs.stock.name, *([rs.development.name] if self.doc.develops else []), rs.output.name))
        self.cache.keep_only([self.last_key[0], *map(str, self.neighbours())])  # before the next one is read: they are large
        rs = copy.deepcopy(rs)
        rs.session.render.grain = "analytic_preview"  # Monte Carlo is for exports: a preview must not take minutes
        job = RenderJob(self.gen, rs, self.last_key, self.cache,
                        self.doc.library.curve_roots, self.token, self.signals, self._fresh)
        self._fresh = False
        self._began = time.monotonic()
        self.pool.start(job)

    def export(self, out_path: str, scale: float = 1.0) -> str | None:
        """Export the current settings, after the exports that were started before; an error message if blocked."""
        if any(same_file(Path(out_path), Path(j.out_path)) for j in self.exports):
            return f"{Path(out_path).name} is still being exported, choose another name"
        sres = self.doc.sres
        errs = [i for i in sres.issues if i.is_error]
        if errs or sres.resolved is None:
            return f"Export blocked: {len(errs)} error(s), click the notice in the status bar"
        rs = copy.deepcopy(sres.resolved)
        token = CancelToken(self.export_signals.progress.emit)
        if not self.exports:
            self._export_began = time.monotonic()
        self.exports.append(Export(out_path, token))
        self.export_pool.start(ExportJob(rs, self._image_key(rs), self.cache, self.doc.library.curve_roots,
                                         out_path, scale, token, self.export_signals))
        return None

    def cancel_export(self) -> None:
        """Stop the one that is running.  The next one follows."""
        if self.exports:
            self.exports[0].token.cancel()

    def _export_progress(self, step: str, share: float) -> None:
        self.export_progress.emit(share, STEPS[step] + time_left(time.monotonic() - self._export_began, share))

    def _export_done(self, path: str, msg: str) -> None:
        self.exports.popleft()
        self._export_began = time.monotonic()  # of the next one
        self.exported.emit(path, msg)

    def _done(self, gen: int, out, msg: str) -> None:
        if gen != self.gen:
            return  # stale
        self.token = None
        self._live = out is not None and out.seconds < LIVE_S
        self._clock.stop()
        self.renders += 1
        self.shown = self.last_key[0] if self.last_key else None
        if out is not None:
            self._shown_film = self._film
        if self._due or self.timer.isActive():
            self._say_busy()  # changed again meanwhile: still updating
        elif out is None:
            self.state.emit("failed", "The photo can't be read" if msg.startswith(UNREADABLE) else "Preview failed, refresh to try again", self._showing())
        else:
            img = self.current_image()
            note = f", {img.note}" if img is not None and img.note else ""
            self.state.emit("done", f"Preview up to date ({time.monotonic() - self._began:.1f} s){note}", self._recipe)
        self.rendered.emit(out, msg)
        if self._due:
            self.timer.stop()
            self._start()
        elif not self.timer.isActive():
            self._busy = False
            self.read_ahead()
            self.settled.emit()

    def stop(self, ms: int = 3000) -> None:
        """The window closes: end what runs, and start nothing more.  The program can't quit before its threads do."""
        self._stopped, self._due = True, False
        self.timer.stop()
        self._clock.stop()
        self._stop_reading_ahead()  # not waited for here, or the window would hang: see ``finish``
        for t in (self.token, *(j.token for j in self.exports)):
            if t is not None:
                t.cancel()
        if all([p.waitForDone(ms) for p in (self.pool, self.plain_pool, self.export_pool)]):
            self.cache.clear()  # its signals keep a closed window in memory, 200 MB each in the tests

    def finish(self) -> None:
        """Wait for the last neighbour's decode, once the window is gone."""
        self.ahead_pool.waitForDone()

    def wait(self, ms: int = 5000) -> bool:
        return self.pool.waitForDone(ms)

    def current_image(self) -> LinearImage | None:
        """The image the latest render used (None before the first render)."""
        return self.cache.image if self.last_key is not None and self.cache.key == self.last_key else None
