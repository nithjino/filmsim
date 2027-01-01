"""The graphics card, through OpenCL (NVIDIA, AMD, Intel and Apple), and Monte Carlo grain on it.  The analytic render is in ``gpu_film``.

The picture is the CPU's to within rounding, so which of them made it is not stored with the
image.  It can be switched off in the preferences; the environment variable ``FILMSIM_GPU``
(0 or 1) goes before those.  ``FILMSIM_GPU_DEVICE``: part of the name of the device to use.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
import warnings
from functools import cache
from pathlib import Path

import numpy as np
from numba import njit, prange

from .. import parallel
from ..settings import performance
from .grain import develop_probability_v
from .rng import key, poisson

LOG = logging.getLogger(__name__)
SUBSAMPLES = 1 << 27  # per block: 4 bytes each on the card
FIRST_LAUNCH = 5e7  # writes: short even on a slow card
LAUNCH_S = 0.2  # then as many as take this long.  Windows resets a card that is busy for 2 s
THREADS = 128
GRAINS = 64  # per thread
TABLE_LN = (-20.0, 8.0)  # ln λ
TABLE_SIZE = 8192
CLUMP_STREAM = 900_000  # as in ``mc``
F, I32, I64 = np.float32, np.int32, np.int64
BLOCK = np.dtype([(n, F) for n in ("tab_lo", "tab_per", "cloud", "px", "sub")]
                 + [(n, I32) for n in ("rate", "by", "bx", "bh", "bw", "h", "w", "ah", "aw", "tab")])

_loading = threading.Lock()


def _load() -> tuple[Card | None, str]:
    """(card, "") or (None, why not)."""
    with _loading:
        return _load_once()


@cache
def _load_once() -> tuple[Card | None, str]:
    try:
        import pyopencl as cl
    except Exception as e:  # noqa: BLE001 - not installed, or its libraries don't load
        LOG.info("GPU not used: %s", e)
        return None, "The package pyopencl isn't installed: pip install pyopencl"
    try:
        found = _devices(cl)
    except Exception as e:  # noqa: BLE001 - whatever is wrong with the driver, the CPU still works
        LOG.info("GPU not used: %s", e)
        found = []
    why = "No usable graphics card or driver found."
    for dev in found:
        name = dev.name.strip()
        try:
            card = Card(cl, dev)
            if card.draws_well():
                return card, ""
            why = f"{name} can't be used, its driver draws other grains than the CPU."
        except Exception as e:  # noqa: BLE001 - try the next one
            why = f"{name}: {type(e).__name__}: {e}"
        LOG.warning("GPU not used: %s", why)
    return None, why


def _devices(cl) -> list:
    """Graphics cards, the ones with memory of their own first and then the ones with the most."""
    want = os.environ.get("FILMSIM_GPU_DEVICE", "").lower()
    out = []
    for p in cl.get_platforms():
        if "openclon12" in p.name.lower():  # Microsoft's layer over the card's own driver
            continue
        try:
            devices = p.get_devices()
        except cl.Error:  # a driver without a device
            continue
        out += [d for d in devices if d.available and d.compiler_available and (want in d.name.lower() if want else d.type & cl.device_type.GPU)]
    return sorted(out, key=lambda d: (bool(d.host_unified_memory), -d.global_mem_size))


def forced() -> bool | None:
    """What the environment says, if anything."""
    env = os.environ.get("FILMSIM_GPU", "")
    return env != "0" if env else None


def wanted() -> bool:
    f = forced()
    return performance().gpu if f is None else f


def available() -> bool:
    return wanted() and _load()[0] is not None


def status() -> tuple[bool, str]:
    """(can it be used, the card's name or why not), whether it is wanted or not."""
    card, why = _load()
    return (False, why) if card is None else (True, f"{card.name}, ready")


def release() -> None:
    """Give the card's memory back, unless a render is using it."""
    card = _load()[0]
    if card is not None and card.lock.acquire(blocking=False):
        card.drop()
        card.lock.release()


def film():
    """The analytic render on the card (``gpu_film.Film``), or None."""
    if not available():
        return None
    card = _load()[0]
    with _loading:
        if card.film is None and not card.no_film:
            from .gpu_film import Film

            try:
                card.film = Film(card)
            except device_errors() as e:
                refuse_film(f"{type(e).__name__}: {e}")
    return card.film


def refuse_film(why: str) -> None:
    """Leave the analytic render to the CPU from now on."""
    card = _load()[0]
    card.film, card.no_film = None, True
    LOG.warning("Only Monte Carlo grain uses %s: %s", card.name, why)


def device_errors() -> tuple[type[Exception], ...]:
    """What a failing card or driver raises."""
    import pyopencl as cl

    return cl.Error, MemoryError


def render_layer(*args, **kw) -> None:
    """See ``Card.render_layer``."""
    card, why = _load()
    if card is None:
        raise RuntimeError(why)
    card.render_layer(*args, **kw)


@cache
def _develop_table(k: tuple[float, ...]) -> np.ndarray:
    lam = np.exp(np.linspace(*TABLE_LN, TABLE_SIZE))
    return np.stack([develop_probability_v(np.float64(v), lam) for v in k]).astype(F)


@cache
def _poisson_steps(mean: float) -> np.ndarray:
    """The random numbers, as whole numbers of 53 bits, up to which ``rng.poisson`` gives 0, 1, 2 …  Empty where it uses a normal approximation."""
    if mean > 400.0:
        return np.zeros(0, np.uint64)
    p = c = math.exp(-mean)
    out, n = [c], 0
    while n < mean or p > 1e-18:
        n += 1
        p *= mean / n
        c += p
        out.append(c)
    return np.floor(np.clip(np.array(out) * 2.0**53 - 0.5, 0.0, 2.0**53)).astype(np.uint64)


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _count(lam_cell, cx_lo, cy_lo, ncx, seed, stream, out):
    """Grains (or clumps) in each cell."""
    for n in prange(out.size):
        out[n] = poisson(lam_cell, key(seed, stream, cx_lo + n % ncx, cy_lo + n // ncx), 0)


class Card:
    """One graphics card, with its kernels and its memory."""

    def __init__(self, cl, dev) -> None:
        self.cl, self.name = cl, dev.name.strip()
        self.lock = threading.Lock()  # one block at a time: kernels keep their arguments
        self.context = cl.Context([dev])
        self.queue = cl.CommandQueue(self.context)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # what the compiler says about kernels that work
            program = cl.Program(self.context, Path(__file__).with_name("grains.cl").read_text(encoding="utf-8")).build(f"-DGRAINS={GRAINS}")
        self.kernels = {k.function_name: k for k in program.all_kernels()}
        most = min(k.get_work_group_info(cl.kernel_work_group_info.WORK_GROUP_SIZE, dev) for k in self.kernels.values())
        self.group = min(THREADS, 1 << int(math.log2(most)))
        self.room = min(dev.max_mem_alloc_size // 4, dev.global_mem_size // 16)  # sub-samples that fit
        self.pace: dict[str, float] = {}  # writes per second
        self.buf, self.size = None, 0
        self.film, self.no_film = None, False  # the analytic render, made when it is first used

    def drop(self) -> None:
        self.buf, self.size = None, 0

    def _to(self, a: np.ndarray, dtype=F):
        mf = self.cl.mem_flags
        a = np.ascontiguousarray(a, dtype)
        return self.cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=a if a.size else np.zeros(1, dtype))

    def _empty(self, values: int):
        return self.cl.Buffer(self.context, self.cl.mem_flags.READ_WRITE, 4 * values)

    def _run(self, name: str, threads: int, *args) -> None:
        self.kernels[name](self.queue, (-(-threads // self.group) * self.group,), (self.group,), *args)

    def _launch(self, name: str, total: int, writes: float, check, *args) -> None:
        """In pieces that are short on this card.  ``writes``: per thread, roughly."""
        first = 0
        while first < total:
            pace = self.pace.get(name)
            step = max(self.group, int((FIRST_LAUNCH if pace is None else pace * LAUNCH_S) / writes))
            last = min(total, first + step)
            t = time.perf_counter()
            self._run(name, last - first, self.buf, I64(first), I64(last), *args)
            self.queue.finish()
            t = time.perf_counter() - t
            if last - first == step:  # a full piece, not what was left over
                new = step * writes / max(t, 1e-4)
                self.pace[name] = new if pace is None else min(new, 4.0 * pace)
            first = last
            if check is not None:
                check()

    def _counted(self, mean, cx, cy, nx, ny, seed, stream):
        """Grains or clumps per cell, and the most in any."""
        c = np.empty(nx * ny, I32)
        _count(float(mean), cx, cy, nx, int(seed), int(stream), c)
        return self._to(c, I32), int(c.max())

    def render_layer(self, phi, cover, act, n, mu, sg, dcap, qe, kdev, fog, thick, rate, px_um, origin_um, seed, layer, ss,
                     cell_um, rmax_um, rtyp_um, clump, tpow, cloud, window, out, check=None, grown=None) -> None:
        """As ``mc._render_tiles``, for the rows and columns in ``window``.  ``clump``: (λp, R, cell, grains per clump) or None."""
        sub = px_um / ss
        side = max(1, min(1024, math.isqrt(min(SUBSAMPLES, self.room)) // ss))
        pops = [self._to(row) for row in np.stack([mu, sg, dcap, qe, fog, thick], axis=1)]
        tables = [self._to(row) for row in _develop_table(tuple(float(v) for v in kdev))]
        fields = [self._to(a) for a in phi]
        cover_there, act_there, powers = self._to(cover), self._to(act), self._to(tpow)
        steps = [_poisson_steps(float(v)) for v in clump[3]] if clump is not None else []
        steps_there = [self._to(s, np.uint64) for s in steps]
        writes = GRAINS * (10.0 + 4.0 * rtyp_um / 2.0 / sub)  # per thread, roughly: two for each row of a disc
        b = np.zeros(1, BLOCK)
        b["tab_lo"], b["tab_per"], b["tab"] = TABLE_LN[0], (TABLE_SIZE - 1) / (TABLE_LN[1] - TABLE_LN[0]), TABLE_SIZE
        b["cloud"], b["px"], b["sub"], b["rate"] = cloud, px_um, sub, rate
        (b["h"], b["w"]), (b["ah"], b["aw"]) = cover.shape, act.shape
        rows, cols = window
        for y in range(rows.start, rows.stop, side):
            for x in range(cols.start, cols.stop, side):
                th, tw = min(side, rows.stop - y), min(side, cols.stop - x)
                bh, bw = th * ss, tw * ss
                fx0, fy0 = origin_um[0] + x * px_um, origin_um[1] + y * px_um
                high, wide = th * px_um, tw * px_um
                b["by"], b["bx"], b["bh"], b["bw"] = y, x, bh, bw

                def cells(size, reach, at=(fx0, fy0), span=(wide, high)):
                    """First cell and number of cells across and down, then the cell's size and the place of the first in the block."""
                    (cx, cy), (ex, ey) = ([math.floor((v + s + r) / size) for v, s in zip(at, w, strict=True)] for w, r in (((0.0, 0.0), -reach), (span, reach)))
                    return cx, cy, ex - cx + 1, ey - cy + 1, (F(size), F(cx * size - at[0]), F(cy * size - at[1]))

                with self.lock:
                    try:
                        if self.size < bh * bw:
                            self.drop()
                            size = -(-max(bh * bw, min(side * ss, 4096) ** 2) // self.group) * self.group
                            self.buf, self.size = self._empty(size), size
                            self._run("clear", size, self.buf)
                        parents = None
                        for p in range(len(n)):
                            tail = fields[p], cover_there, act_there, pops[p], tables[p], b
                            if n[p] > 0.0:
                                cx, cy, nx, ny, where = cells(cell_um, rmax_um)
                                stream = layer * 64 + p
                                c, most = self._counted(n[p] * cell_um * cell_um, cx, cy, nx, ny, seed, stream)
                                slots = -(-most // GRAINS)
                                self._launch("scattered", nx * ny * slots, writes, check, c, I32(max(slots, 1)), I64(cx), I64(cy), I32(nx), *where,
                                             I64(seed), I64(stream), *tail)
                            if clump is not None and clump[3][p] > 0.0:
                                lp, radius, ccell, each = clump
                                reach, mean = radius + rmax_um, float(each[p])
                                cx, cy, nx, ny, where = cells(ccell, reach)
                                if parents is None:  # every population's grains are in the same clumps
                                    parents = self._counted(lp * ccell * ccell, cx, cy, nx, ny, seed, CLUMP_STREAM + layer)
                                c, most = parents
                                parts = math.ceil((mean + 4.0 * math.sqrt(mean) + 4.0) / GRAINS)
                                self._launch("clumped", nx * ny * most * parts, writes * min(1.0, mean / GRAINS), check, c, I32(max(most * parts, 1)), I64(cx), I64(cy), I32(nx),
                                             *where, I64(seed), I64(layer), I32(p), F(mean), steps_there[p], I32(steps[p].size), I32(parts), F(radius),
                                             F(reach), F(high), F(wide), *tail)
                        part, res = self._empty(bh * tw), self._empty(th * tw)
                        self._run("rows", bh, self.buf, I32(bh), I32(tw), I32(ss), I32(cloud >= 0.0), powers, part)
                        self._run("average", th * tw, part, I32(th), I32(tw), I32(ss), res)
                        piece = np.empty((th, tw), F)
                        self.cl.enqueue_copy(self.queue, piece, res)
                    except BaseException:
                        self.drop()  # left half drawn
                        raise
                out[y : y + th, x : x + tw] = piece
                if grown is not None:
                    grown(th * tw / ((rows.stop - rows.start) * (cols.stop - cols.start)))

    def draws_well(self) -> bool:
        """A few pixels of film against the CPU's.  Drivers have been wrong before."""
        for cloud, want in KNOWN.items():
            got = np.zeros(TEST_HW, F)
            self.render_layer(*test_layer(cloud), got)
            if not np.abs(got - np.array(want)).max() < 0.02:
                return False
        return True


TEST_HW = (3, 4)


def test_layer(cloud: float) -> tuple:
    """Arguments of ``render_layer`` up to ``out``: two populations, some of the grains in clumps, silver (cloud −1) or dye."""
    n = np.array([1.5, 0.4])
    mu, sg = np.log([0.5, 1.0]), np.array([0.3, 0.3])
    dcap = np.exp(mu + 4.0 * sg)
    rmax = math.hypot(float(dcap.max()) * 0.5 * math.sqrt(0.6 * float(dcap.max())), max(cloud, 0.0))
    phi = np.linspace(20.0, 200.0, 24, dtype=F).reshape(2, *TEST_HW)
    return (phi, np.full(TEST_HW, 0.6, F), np.ones((1, 1), F), n, mu, sg, dcap, np.array([0.1, 0.1]), np.array([3.0, 3.0]), np.array([0.01, 0.01]), np.zeros(2),
            0, 4.0, (50.0, -30.0), 7, 0, 16, 3.0, rmax, rmax, (0.05, 3.0, 6.0, np.array([12.0, 3.0])), np.r_[1.0, np.zeros(255)], cloud,
            (slice(0, TEST_HW[0]), slice(0, TEST_HW[1])))


# what the CPU makes of ``test_layer`` (a test compares them)
KNOWN = {
    -1.0: [[0.5195, 0.8398, 0.7109, 0.8047], [0.7109, 0.6406, 0.6562, 0.6094], [0.6133, 0.4883, 0.5391, 0.6836]],
    1.5: [[0.2102, 0.0978, 0.139, 0.1051], [0.1724, 0.1759, 0.1753, 0.19], [0.1886, 0.2598, 0.2882, 0.1913]],
}
