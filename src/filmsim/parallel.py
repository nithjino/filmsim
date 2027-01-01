"""Work shared out over the processor's threads.

Most of a render is NumPy, which uses one thread but lets others run meanwhile.  So a
frame is cut up, and every piece is worked on by a thread of its own.  Inside those, numba's own
parallel loops use one thread, and pieces are not cut up again.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from functools import cache, wraps

import numba
import numpy as np

from .settings import performance

MAX_WORKERS = min(os.cpu_count() or 1, numba.config.NUMBA_NUM_THREADS)
SMALL = 1 << 18  # elements: less than this isn't worth sharing out

_here = threading.local()
_turn = threading.Lock()


@numba.njit(parallel=True, cache=True)
def _touch(a):
    for i in numba.prange(a.shape[0]):
        a[i] = i


@cache
def _numba_allows_threads() -> bool:
    """numba's simplest scheduler, used where neither TBB nor OpenMP is found, stops the program when two threads use it."""
    with _turn:
        _touch(np.empty(64))
    return numba.threading_layer() != "workqueue"


def one_at_a_time(fn: Callable) -> Callable:
    """Goes above every ``njit(parallel=True)``: calls take turns where numba's scheduler can't run two at once.

    shortcut: a preview waits for a whole layer of Monte Carlo grain on the CPU then, cut ``mc._render_tiles``'s work up if someone needs that.
    """
    @wraps(fn)
    def call(*args, **kwargs):
        if _numba_allows_threads():
            return fn(*args, **kwargs)
        with _turn:
            return fn(*args, **kwargs)

    return call


def workers() -> int:
    """How many threads to use, from the preferences."""
    return min(performance().threads or MAX_WORKERS, MAX_WORKERS)


def limit_here() -> None:
    """Keep numba's own loops to that number too, when started from this thread.  numba has a setting per thread."""
    if not getattr(_here, "worker", False):
        numba.set_num_threads(min(workers(), numba.config.NUMBA_NUM_THREADS))


def _start() -> None:
    _here.worker = True
    numba.set_num_threads(1)


@cache
def _pool(n: int) -> ThreadPoolExecutor:
    return ThreadPoolExecutor(n, "filmsim", _start)


def each(fn: Callable, items: Iterable, plain: bool = False) -> list:
    """``[fn(i) for i in items]``, side by side.  The first error stops what hasn't started, and is raised.

    ``plain``: ``fn`` runs none of numba's parallel loops, so it is shared out whatever numba's scheduler can do.
    """
    items = list(items)
    n = workers()
    if len(items) < 2 or n < 2 or getattr(_here, "worker", False) or not (plain or _numba_allows_threads()):
        return [fn(i) for i in items]
    jobs = [_pool(n).submit(fn, i) for i in items]
    try:
        return [j.result() for j in jobs]
    except BaseException:
        for j in jobs:
            j.cancel()
        for j in jobs:  # nothing may still be writing to the caller's arrays
            if not j.cancelled():
                j.exception()
        raise


def strips(fn: Callable[[slice], None], n: int, size: int, plain: bool = False) -> None:
    """Call ``fn`` with slices that cover ``range(n)``; ``size``: elements in the whole job; ``plain`` as in ``each``."""
    parts = 1 if size < SMALL else min(n, 4 * workers())
    edges = [n * i // max(parts, 1) for i in range(parts + 1)]
    each(fn, [slice(a, b) for a, b in zip(edges, edges[1:], strict=False)], plain)


def rfft2(a: np.ndarray) -> np.ndarray:
    """``np.fft.rfft2``."""
    h, w = a.shape
    out = np.empty((h, w // 2 + 1), np.result_type(a.dtype, np.complex64))

    def rows(s):
        out[s] = np.fft.rfft(a[s], axis=1)

    def columns(s):
        out[:, s] = np.fft.fft(out[:, s], axis=0)

    strips(rows, h, a.size)
    strips(columns, out.shape[1], a.size)
    return out


def irfft2(spec: np.ndarray, w: int) -> np.ndarray:
    """``np.fft.irfft2`` for a real picture ``w`` wide.  Overwrites ``spec``."""
    h = spec.shape[0]
    out = np.empty((h, w), spec.real.dtype)

    def columns(s):
        spec[:, s] = np.fft.ifft(spec[:, s], axis=0)

    def rows(s):
        out[s] = np.fft.irfft(spec[s], n=w, axis=1)

    strips(columns, spec.shape[1], out.size)
    strips(rows, h, out.size)
    return out
