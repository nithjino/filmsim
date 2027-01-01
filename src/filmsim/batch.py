"""Work on many images (headless).  Every image keeps its own sidecar.

* ``apply_preset`` gives each image its own ``.rdv``, a complete copy of a
  session preset's settings, to be adjusted per image afterwards.
* ``export`` renders each image with the settings in its own sidecar.

An image that fails doesn't stop the others: it is listed in the report.
"""

from __future__ import annotations

import copy
import logging
import os
from collections import deque
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from . import parallel, settings
from .io.export import EXPORT_FORMATS, ExportError, save_image
from .io.raw import RASTER_EXTS, RAW_EXTS, Source, chart_source, needs_full_size, open_source
from .presets import sidecar
from .presets.groups import developments_of
from .presets.library import Library, load_file
from .presets.session import ResolvedSession, resolve_session
from .render.interface import Cancelled, CancelToken, LinearImage
from .sim.white_balance import WhiteBalance

LOG = logging.getLogger(__name__)

DONE, SKIPPED, FAILED = "done", "skipped", "failed"

MAKE = 271  # EXIF: who made the camera


@dataclass
class Item:
    image: Path
    status: str
    message: str = ""


@dataclass
class Report:
    items: list[Item] = field(default_factory=list)
    cancelled: bool = False

    def of(self, status: str) -> list[Item]:
        return [i for i in self.items if i.status == status]

    def summary(self) -> str:
        parts = [f"{len(self.of(s))} {s}" for s in (DONE, SKIPPED, FAILED) if self.of(s) or s == DONE]
        return ", ".join(parts) + (" (cancelled)" if self.cancelled else "")


Progress = Callable[[int, int, Item], None]  # images finished, in total, the latest


def find_images(paths: Iterable[str | Path]) -> list[Path]:
    """Images named directly, and the RAW files in folders (not subfolders), without duplicates.

    A folder's TIFF, PNG and JPEG files are left out: they are often exports.  So are the "._" files that macOS puts
    next to the photos on memory cards and network drives.
    """
    out: dict[str, Path] = {}
    for p in map(Path, paths):
        p = Path(os.path.abspath(p))
        if p.is_dir():
            found = sorted((f for f in p.iterdir() if f.suffix.lower() in RAW_EXTS and not f.name.startswith("._") and f.is_file()), key=lambda f: f.name.lower())
        else:
            found = [sidecar.image_of(p) if sidecar.is_sidecar(p) else p]
        for f in found:
            out.setdefault(os.path.normcase(f), f)
    return list(out.values())


def _run(images: list[Path], one: Callable[[Path], Item], progress: Progress | None, cancel: CancelToken | None) -> Report:
    rep = Report()
    for image in images:
        try:
            if cancel is not None:
                cancel.check()
            item = one(image)
        except Cancelled:
            rep.cancelled = True
            break
        except Exception as e:  # noqa: BLE001 - one bad image must not stop the rest
            item = _failed(image, e)
        rep.items.append(item)
        if progress is not None:
            progress(len(rep.items), len(images), item)
    return rep


# ---------------------------------------------------------------- apply


def preset_problem(lib: Library, preset_id: str) -> str:
    """Why a preset can't be applied to images, or ''."""
    e = lib.get(preset_id)
    if e is None or e.type != "session":
        return f"{preset_id!r} is not a session preset"
    errs = [i for i in resolve_session(lib, preset_id).issues if i.is_error]
    return f"{preset_id!r} has errors: {errs[0].message}" if errs else ""


def sort_by_state(lib: Library, images: list[Path]) -> dict[str, list[Path]]:
    """The images that can have settings, by ``sidecar.state_in``."""
    out: dict[str, list[Path]] = {k: [] for k in (sidecar.UNOPENED, sidecar.OPENED, sidecar.ADJUSTED, sidecar.UNREADABLE)}
    looks: dict[str, str | None] = {}
    for p in images:
        if p.is_file() and p.suffix.lower() in RAW_EXTS | RASTER_EXTS:
            out[sidecar.state_in(lib, p, looks)].append(p)
    return out


def apply_preset(lib: Library, images: list[Path], preset_id: str, overwrite: bool = False,
                 progress: Progress | None = None, cancel: CancelToken | None = None) -> Report:
    """Write each image a sidecar from a session preset.  Adjusted images keep theirs, unless ``overwrite``."""
    if why := preset_problem(lib, preset_id):
        raise ValueError(why)
    looks: dict[str, str | None] = {}

    def one(image: Path) -> Item:
        side = sidecar.sidecar_path(image)
        if not image.is_file():
            return Item(image, FAILED, "file not found")
        if image.suffix.lower() not in RAW_EXTS | RASTER_EXTS:
            return Item(image, FAILED, f"unsupported file type {image.suffix!r}")
        if not overwrite and sidecar.state_in(lib, image, looks) == sidecar.ADJUSTED:
            return Item(image, SKIPPED, "adjusted, keeps its settings")
        if side.exists():
            old = load_file(side)
            if old.type is None:  # never overwrite edits we can't read
                return Item(image, FAILED, f"cannot read {side.name}: {old.load_issues[0].message}")
            data = sidecar.rebase(old.data, preset_id, lib, image)
        else:
            data = sidecar.from_preset(sidecar.blank(image, preset_id), lib, image)
        lib.save(sidecar.new_sidecar(image, data))
        return Item(image, DONE)

    return _run(images, one, progress, cancel)


def copy_settings(lib: Library, source: dict, images: list[Path], progress: Progress | None = None, cancel: CancelToken | None = None) -> Report:
    """Give each image the settings of the sidecar data ``source``, apart from ``input``: exposure, tone, white balance, lens and what else is set on the Basic tab.

    An image without a sidecar gets the ``input`` of the preset that ``source`` started from.
    """
    origin = source.get("based_on") or ""
    if preset_problem(lib, origin):
        origin = sidecar.DEFAULT_SESSION
    fresh: list[dict] = []  # made when the first image needs it, the same for all

    def one(image: Path) -> Item:
        side = sidecar.sidecar_path(image)
        if not image.is_file():
            return Item(image, FAILED, "file not found")
        if side.exists():
            old = load_file(side)
            if old.type is None:  # never overwrite edits we can't read
                return Item(image, FAILED, f"cannot read {side.name}: {old.load_issues[0].message}")
            data = old.data
            if data.get("inherits"):  # hand-written: its Input settings may come from the preset
                data = sidecar.freeze(data, lib)
        else:
            if not fresh:
                fresh.append(sidecar.freeze(sidecar.blank(image, origin), lib))
            data = sidecar.bind({**copy.deepcopy(fresh[0]), "name": image.name}, image)
            sidecar.use_file_lens(data, image)
            data["start"] = sidecar.fingerprint(data)
        lib.save(sidecar.new_sidecar(image, sidecar.with_look_of(data, source)))
        return Item(image, DONE)

    return _run(images, one, progress, cancel)


def foreign_developments(lib: Library, images: list[Path]) -> dict[Path, tuple[str, str, str]]:
    """The images whose development is none of their film's own: (film, its development, the film's usual one)."""
    out = {}
    for image in images:
        e = load_file(sidecar.sidecar_path(image))
        film = (sidecar.freeze(e.data, lib) if e.inherits else e.data).get("film") if e.type else None
        if isinstance(film, dict) and (own := developments_of(lib, film.get("stock"))) and film.get("development") not in own:
            out[image] = str(film["stock"]), str(film.get("development")), own[0]
    return out


def use_own_developments(lib: Library, images: dict[Path, str], progress: Progress | None = None, cancel: CancelToken | None = None) -> Report:
    """Give each image that development, without the edits to the one it had."""

    def one(image: Path) -> Item:
        data = load_file(sidecar.sidecar_path(image)).data
        if data.get("inherits"):
            data = sidecar.freeze(data, lib)
        data["film"]["development"] = images[image]
        for part, empty in (("presets", None), ("overrides", {})):
            if isinstance(data.get(part), dict):
                data[part]["development"] = empty
        sidecar.sync(data, lib)
        lib.save(sidecar.new_sidecar(image, data))
        return Item(image, DONE)

    return _run(list(images), one, progress, cancel)


# ---------------------------------------------------------------- export


def image_session(image: Path, lib: Library) -> ResolvedSession | None:
    """The settings in an image's sidecar, or None if it has none.  ValueError if they are unusable."""
    side = sidecar.sidecar_path(image)
    if not side.exists():
        return None
    e = load_file(side)
    if e.type is None:
        raise ValueError(f"cannot read {side.name}: {e.load_issues[0].message}")
    if e.inherits or not e.data.get("presets"):  # hand-written: complete it, as opening the image does
        e.data = sidecar.freeze(e.data, lib)
    sres = resolve_session(lib.view([e]), e.id)
    errs = [i for i in sres.issues if i.is_error]
    if errs or sres.resolved is None:
        raise ValueError(f"{side.name} has errors: {errs[0].message if errs else 'incomplete settings'}")
    return sres.resolved


def render_file(rs: ResolvedSession, image: str | Path | None, out: str | Path, roots, scale: float = 1.0,
                cancel: CancelToken | None = None, grain: str = "image", source: Source | None = None) -> tuple[int, int]:
    """Render ``image`` (None: the test chart) and save it.  ``grain``: "image" (as in ``rs``) or a grain mode.
    ``source``: ``image`` as already decoded, large enough for ``scale``.

    Returns the size: height, width.
    """
    cancel = cancel or CancelToken()
    parallel.limit_here()
    rs = _with_grain(rs, grain)
    _plan(rs, out, cancel, scale)
    cancel.begin("open")
    img = _open(rs, image, scale, source)
    del source
    data = _render(rs, img, roots, scale, cancel)
    del img
    cancel.begin("save")
    _save(rs, data, out)
    _learn(rs, out, cancel, scale)
    return data.shape[:2]


def _with_grain(rs: ResolvedSession, grain: str) -> ResolvedSession:
    if grain == "image":
        return rs
    return replace(rs, session=rs.session.model_copy(update={"render": rs.session.render.model_copy(update={"grain": grain})}))


def render_costs(rs: ResolvedSession, scale: float) -> dict[str, float]:
    """Seconds per step for a 40 MP image, for the progress bar: only their proportions matter."""
    from .sim import gpu

    card = gpu.available()
    area = scale * scale  # Monte Carlo takes its time per grain, the rest per pixel
    film_s = area * (0.4 if card else 2.0 * min(len(rs.stock.layers), 3))
    grain_s = film_s if rs.session.render.grain != "monte_carlo" else 50.0 if card else 5000.0
    output = {"print": area * (0.6 if card else 5.0)} if rs.output.mode == "print" else {"scan": area * 0.3}
    return {"light": area * (0.5 if card else 1.5), "grain": grain_s, **output}


def _costs(rs: ResolvedSession, out: str | Path, scale: float) -> dict[str, float]:
    """By step, with the kind of grain behind its name: ``settings.pace`` has how long it took in the last exports, compared with this."""
    costs = {"open": 2.5, **render_costs(rs, scale), "save": scale * scale * (2.5 if Path(out).suffix.lower() == ".png" else 0.4)}
    return {f"grain {rs.session.render.grain}" if step == "grain" else step: c for step, c in costs.items()}


def _plan(rs: ResolvedSession, out: str | Path, cancel: CancelToken, scale: float) -> None:
    costs, pace = _costs(rs, out, scale), settings.pace()
    known = [pace[k] for k in costs if k in pace]
    usual = float(np.median(known)) if known else 1.0
    cancel.plan(**{k.split()[0]: c * pace.get(k, usual) for k, c in costs.items()})


def _learn(rs: ResolvedSession, out: str | Path, cancel: CancelToken, scale: float) -> None:
    """After an export: the next one's progress bar goes by how long the steps took here."""
    cancel.begin("")
    settings.learn_pace({k: max(cancel.took[k.split()[0]], 1e-3) / c for k, c in _costs(rs, out, scale).items() if k.split()[0] in cancel.took})


def _open(rs: ResolvedSession, image: str | Path | None, scale: float, source: Source | None = None) -> LinearImage:
    src = source or open_source(image, half_size=not needs_full_size(scale)) if image else chart_source()
    return src.develop(WhiteBalance.of(rs.session.input), rs.session.input.highlights.reconstruction, with_reference=False)


def _render(rs: ResolvedSession, img: LinearImage, roots, scale: float, cancel: CancelToken) -> np.ndarray:
    from .render.physical import select_renderer

    cancel.check()
    data = select_renderer(rs, roots).render(rs, img, None, scale, cancel, with_before=False).data
    cancel.check()
    return data


def _save(rs: ResolvedSession, data: np.ndarray, out: str | Path) -> None:
    out = Path(out)
    tmp = out.with_name(f".{out.stem}.part{out.suffix}")  # a failure leaves no half-written picture
    try:
        save_image(tmp, data, colourspace=rs.output.colourspace)
        os.replace(tmp, out)
    except OSError as e:
        raise ExportError(f"cannot write {out.name}: {e}") from e
    finally:
        tmp.unlink(missing_ok=True)


def same_file(a: Path, b: Path) -> bool:
    """Also through another spelling of the path.  Either may be missing."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def from_camera(picture: Path) -> bool:
    """Was it taken by a camera (which says so in it), and not made here?  A RAW's JPEG has the name of its export."""
    from PIL import Image

    try:
        with Image.open(picture) as im:
            return bool(im.getexif().get(MAKE))
    except (OSError, ValueError, SyntaxError):
        return False


def export(lib: Library, images: list[Path], folder: str | Path, ext: str = ".jpg", scale: float = 1.0, overwrite: bool = False,
           progress: Progress | None = None, cancel: CancelToken | None = None, grain: str = "image", started: Callable[[int], None] | None = None) -> Report:
    """Render every image with its own settings into ``folder``, named after the image.  ``grain``: see ``render_file``.

    While one image renders, the next one is opened and the one before it is saved.  A graphics card renders faster
    than a RAW opens or a PNG is packed, so then two of those go side by side.  More would only take memory.
    Images added to the list ``images`` meanwhile are exported too.
    ``progress`` still comes image by image, in order.  ``started`` is told which image, counted from 1, the steps of ``cancel`` are about.
    """
    from .sim import gpu

    folder = Path(folder)
    if ext.lower() not in EXPORT_FORMATS:
        raise ValueError(f"unsupported export format {ext!r}")
    folder.mkdir(parents=True, exist_ok=True)
    cancel = cancel or CancelToken()
    parallel.limit_here()
    written: set[str] = set()
    rep = Report()

    def job(image: Path) -> Item | tuple[ResolvedSession, Path]:
        """What to do with it.  One after the other, because of the names."""
        if not image.is_file():
            return Item(image, FAILED, "file not found")
        rs = image_session(image, lib)
        if rs is None:
            return Item(image, SKIPPED, "no settings yet: apply a preset first")
        out = folder / f"{image.stem}{ext}"
        if os.path.normcase(out) in written:  # e.g. a.RAF and a.TIF, or two folders
            n = 2
            while os.path.normcase(c := out.with_stem(f"{out.stem}_{n}")) in written:
                n += 1
            out = c
        written.add(os.path.normcase(out))
        if same_file(out, image):
            return Item(image, FAILED, "the export would replace the image itself")
        if out.exists() and from_camera(out):  # even if asked to replace: that is meant for exports
            return Item(image, SKIPPED, f"{out.name} is a picture from the camera, choose another folder")
        if out.exists() and not overwrite:
            return Item(image, SKIPPED, f"{out.name} already exists")
        return _with_grain(rs, grain), out

    def open_it(rs: ResolvedSession, image: Path) -> LinearImage:
        cancel.check()
        return _open(rs, image, scale)

    def tell(item: Item) -> None:
        rep.items.append(item)
        if progress is not None:
            progress(len(rep.items), len(images), item)

    ahead = 2 if gpu.available() else 1
    behind = ahead if ext.lower() == ".png" else 1
    saving: deque[tuple[Item, Future]] = deque()

    def settle(leave: int = 0) -> None:
        """Wait until all but so many of the pictures before this one are saved."""
        while len(saving) > leave:
            item, done = saving.popleft()
            try:
                done.result()
            except Exception as e:  # noqa: BLE001 - one bad image must not stop the rest
                item = _failed(item.image, e)
            tell(item)

    coming: deque[tuple[Item | tuple[ResolvedSession, Path], Future | None]] = deque()
    with ThreadPoolExecutor(ahead, "open", parallel.limit_here) as opener, ThreadPoolExecutor(behind, "save", parallel.limit_here) as saver:
        looked_at = 0

        def look_ahead(last: int) -> None:
            nonlocal looked_at
            for image in images[looked_at:last]:
                looked_at += 1
                try:
                    todo = job(image)
                except Exception as e:  # noqa: BLE001 - one bad image must not stop the rest
                    todo = _failed(image, e)
                coming.append((todo, None if isinstance(todo, Item) else opener.submit(open_it, todo[0], image)))

        try:
            for i, image in enumerate(images):
                cancel.check()
                look_ahead(i + ahead)
                if started is not None:
                    started(i + 1)
                todo, opened = coming.popleft()
                if opened is None:
                    look_ahead(i + 1 + ahead)
                    settle()
                    tell(todo)
                    continue
                rs, out = todo
                try:
                    _plan(rs, out, cancel, scale)
                    cancel.begin("open")
                    try:
                        img = opened.result()
                    finally:
                        del opened
                        look_ahead(i + 1 + ahead)  # only now: this one's place is free
                    data = _render(rs, img, lib.curve_roots, scale, cancel)
                    del img
                except Cancelled:
                    raise
                except Exception as e:  # noqa: BLE001
                    settle()
                    tell(_failed(image, e))
                    continue
                settle(behind - 1)
                cancel.check()
                _learn(rs, out, cancel, scale)  # not the saving, which goes on beside the next one
                cancel.begin("save")
                saving.append((Item(image, DONE, out.name), saver.submit(_save, rs, data, out)))
                del data
            settle()
        except Cancelled:
            rep.cancelled = True
            settle()  # it was finished, all but for writing it
    return rep


def _failed(image: Path, e: Exception) -> Item:
    LOG.info("%s failed", image, exc_info=e)  # info: the caller shows the message itself
    return Item(image, FAILED, str(e) or type(e).__name__)
