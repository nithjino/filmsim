"""Work shared out over the processor's threads.

Most of a render is NumPy, which uses one thread but lets others run meanwhile.  So a
frame is cut up, and every piece is worked on by a thread of its own.  Inside those, loops of ``njit``
use one thread, and pieces are not cut up again.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from functools import cache, wraps
from types import FunctionType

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


def njit(**options) -> Callable[[Callable], Callable]:
    """``numba.njit`` for functions with a ``prange``, which is shared out over the threads.

    Compiled twice.  The second, on one thread, is for where numba's scheduler can't run two at once: for calls from
    ``each``'s threads, and for when another loop is running.  Elsewhere it isn't used, as its last digit can differ.
    """
    def wrap(fn: Callable) -> Callable:
        shared = numba.njit(cache=True, parallel=True, **options)(fn)
        copy = FunctionType(fn.__code__, fn.__globals__, f"{fn.__name__}_alone", fn.__defaults__)  # numba keeps what it compiled by name
        copy.__qualname__, copy.__module__ = f"{fn.__qualname__}_alone", fn.__module__
        alone = numba.njit(cache=True, nogil=True, **options)(copy)

        @wraps(fn)
        def call(*args):
            if _numba_allows_threads():
                return shared(*args)
            if getattr(_here, "worker", False):
                return alone(*args)
            if not _turn.acquire(blocking=False):
                return alone(*args)
            try:
                return shared(*args)
            finally:
                _turn.release()

        return call

    return wrap


def workers() -> int:
    """How many threads to use, from the preferences."""
    return min(performance().threads or MAX_WORKERS, MAX_WORKERS)


def limit_here() -> None:
    """Keep numba's own loops to that number too, when started from this thread.  numba has a setting per thread."""
    if not getattr(_here, "worker", False):
        numba.set_num_threads(min(workers(), numba.config.NUMBA_NUM_THREADS))


def _start() -> None:
    _here.worker = True
    if _numba_allows_threads():
        numba.set_num_threads(1)


@cache
def _pool(n: int) -> ThreadPoolExecutor:
    return ThreadPoolExecutor(n, "filmsim", _start)


def each(fn: Callable, items: Iterable, long: bool = False) -> list:
    """``[fn(i) for i in items]``, side by side.  The first error stops what hasn't started, and is raised.

    ``long``: takes minutes, so it gets threads of its own and others don't wait for it.  The system shares out the processor.
    """
    items = list(items)
    n = workers()
    if len(items) < 2 or n < 2 or getattr(_here, "worker", False):
        return [fn(i) for i in items]
    if long:
        with ThreadPoolExecutor(n, "filmsim-long", _start) as own:
            return _all(own, fn, items)
    return _all(_pool(n), fn, items)


def _all(pool: ThreadPoolExecutor, fn: Callable, items: list) -> list:
    jobs = [pool.submit(fn, i) for i in items]
    try:
        return [j.result() for j in jobs]
    except BaseException:
        for j in jobs:
            j.cancel()
        for j in jobs:  # nothing may still be writing to the caller's arrays
            if not j.cancelled():
                j.exception()
        raise


def strips(fn: Callable[[slice], None], n: int, size: int) -> None:
    """Call ``fn`` with slices that cover ``range(n)``; ``size``: elements in the whole job."""
    parts = 1 if size < SMALL else min(n, 4 * workers())
    edges = [n * i // max(parts, 1) for i in range(parts + 1)]
    each(fn, [slice(a, b) for a, b in zip(edges, edges[1:], strict=False)])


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
