"""What a render takes and gives (§5.4).  Headless: no GUI imports."""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np


class Cancelled(Exception):
    pass


REPORT_STEP = 0.001


class CancelToken:
    """Goes along with a render: stops it, and tells how far it is.

    ``report`` gets the current step and the share of the whole job that is done, from any thread.
    Nothing is reported before ``plan``.
    """

    def __init__(self, report: Callable[[str, float], None] | None = None) -> None:
        self._ev = threading.Event()
        self._report = report
        self._lock = threading.Lock()
        self._plan: dict[str, tuple[float, float]] = {}
        self._step, self._done, self._told = "", 0.0, 0.0
        self._since = 0.0
        self.took: dict[str, float] = {}  # seconds per step of the current plan, once the next one begins

    def plan(self, **cost: float) -> None:
        """The steps of the job in order, and roughly how long each takes compared with the others."""
        total, at, spans = sum(cost.values()), 0.0, {}
        for step, c in cost.items():
            spans[step] = at / total, c / total
            at += c
        with self._lock:
            self._plan, self._step, self.took = spans, "", {}

    def begin(self, step: str) -> None:
        """``step`` "": the last one has ended."""
        with self._lock:
            now = time.monotonic()
            if self._step:
                self.took[self._step] = self.took.get(self._step, 0.0) + now - self._since
            self._step, self._since = "", now
            if self._report is not None and step in self._plan:
                self._step, self._done, self._told = step, 0.0, self._plan[step][0]
                self._report(step, self._told)

    def advance(self, share: float) -> None:
        """Another ``share`` of the current step is done."""
        if self._report is None:
            return
        with self._lock:  # also around the report, so that they come in order
            if not self._step:
                return
            self._done = min(self._done + share, 1.0)
            start, size = self._plan[self._step]
            now = start + size * self._done
            if now >= self._told + REPORT_STEP:
                self._told = now
                self._report(self._step, now)

    def cancel(self) -> None:
        self._ev.set()

    @property
    def cancelled(self) -> bool:
        return self._ev.is_set()

    def check(self) -> None:
        if self._ev.is_set():
            raise Cancelled()


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int


@dataclass
class LinearImage:
    """Scene-linear RGB, float32 HxWx3, plus a mask of clipped sensor pixels."""

    data: np.ndarray
    clipped: np.ndarray  # bool HxW
    source: str = ""
    white_balance: str = "none"
    is_raw: bool = False
    # resolution relative to the full source (0.5 for a half-size RAW decode)
    scale: float = 1.0
    # the plain decode for the "before" view, when ``data`` has a white-balance
    # choice or highlight reconstruction in it (None: ``data`` is plain)
    reference: np.ndarray | None = None
    # embedded lens distortion: (radii, source radius factor), 1 = corner
    lens_profile: tuple[np.ndarray, np.ndarray] | None = None
    focal_length_mm: float | None = None  # as recorded in the file
    lens_name: str = ""
    sensor_width_mm: float | None = None  # long edge, as recorded in the file
    # the white-balance filter in ``data``: gains relative to daylight (green = 1),
    # and XYZ → the channels they act on
    wb_gains: tuple[float, float, float] = (1.0, 1.0, 1.0)
    wb_from_xyz: np.ndarray | None = None
    camera_to_srgb: np.ndarray | None = None  # RAWs: the matrix that made ``data`` from camera RGB
    note: str = ""  # what the user should know about how the file was read

    # the last preview's input (settings, ``FilmInput``): most edits leave it alone
    prepared: tuple | None = field(default=None, repr=False, compare=False)
    # the last preview's developed film (what it was made with, its light and dyes): scan and print settings leave that alone
    developed: tuple | None = field(default=None, repr=False, compare=False)

    def resize_factor(self, scale: float) -> float:
        """Resize factor for a render at ``scale`` of the full source."""
        return scale / self.scale

    @property
    def full_hw(self) -> tuple[int, int]:
        """Height and width of the full source, in pixels."""
        h, w = self.data.shape[:2]
        return round(h / self.scale), round(w / self.scale)


@dataclass
class DisplayImage:
    """Display-referred RGB, float32 HxWx3 in [0, 1]."""

    data: np.ndarray
    before: np.ndarray | None = None  # unprocessed input at the same scale
    clipped: np.ndarray | None = None  # saturated photosites, aligned with ``data``
    before_clipped: np.ndarray | None = None  # the same, aligned with ``before``
    note: str = ""
    screen: tuple | None = None  # ``data`` and ``before`` as Qt pictures, if already made
    levels: np.ndarray | None = None  # histogram of ``data``: (red, green, blue) × 256
    seconds: float = math.inf  # what the preview took, without reading the file
