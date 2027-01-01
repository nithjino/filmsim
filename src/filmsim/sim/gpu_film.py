"""The analytic render on the graphics card: exposure, light spread, development with its grain, scan and print.

Everything that is worked out once per film, tables included, comes from the same functions as on the
CPU; only the work per pixel (``film.cl``) is written twice.  The pictures agree to about a thousandth.

Pictures are NumPy arrays or ``Plane``s, which stay on the card, and every step takes both.  A step
that needs more memory than ``Film.budget`` leaves works through the picture in strips of rows, and its results
go to the computer's memory.
"""

from __future__ import annotations

import math
import threading
import time
import warnings
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path

import numpy as np

from .. import fast
from ..schema.models import EmulsionLayer
from ..settings import spectral_grid
from . import colour, dye, gpu, grain, mc, optics, passthrough, positive, printing, scan, upsample
from .clump import explicit_needed
from .develop import first_developer_inhibition

F, I, L = np.float32, np.int32, np.int64  # noqa: E741
OPTIONS = "-cl-mad-enable -cl-no-signed-zeros"
SHARE = 0.6  # of the card's memory
FIRST_LAUNCH = 5e8  # reads: short even on a slow card, then as many as take ``gpu.LAUNCH_S``
SILVER_ENTRIES, SILVER_TOP = 4096, 60.0  # table over a silver layer's coverage: it lets nothing through beyond the top
MOST_LAYERS, MOST_CHANNELS, MOST_SUB = 8, 16, 32
MOST_DYE = 4.0  # × the density of full development, where the tables of light end


def f4(*v) -> np.ndarray:
    return np.array([*np.ravel(v), 0.0, 0.0, 0.0, 0.0][:4], F)


class Plane:
    """A picture on the card, single precision."""

    def __init__(self, film: Film, shape: Sequence[int], zero: bool = False) -> None:
        cl = film.cl
        self.film, self.shape = film, tuple(int(n) for n in shape)
        self.ndim, self.size = len(self.shape), math.prod(self.shape)
        self.buf = cl.Buffer(film.context, cl.mem_flags.READ_WRITE, max(4 * self.size, 4))
        film.held += 4 * self.size
        if zero:
            self.fill(0.0)

    def __del__(self) -> None:
        if hasattr(self, "buf"):
            self.film.held -= 4 * self.size

    def fill(self, v: float) -> None:
        self.film.cl.enqueue_fill_buffer(self.film.queue, self.buf, F(v), 0, 4 * self.size)

    def get(self) -> np.ndarray:
        out = np.empty(self.shape, F)
        self.film.cl.enqueue_copy(self.film.queue, out, self.buf)
        return out

    def __mul__(self, k: float) -> Plane:
        out = Plane(self.film, self.shape)
        self.film.run("scaled", self.size, self.buf, out.buf, F(k))
        return out


Picture = np.ndarray | Plane


def to_host(a: Picture) -> np.ndarray:
    return a.get() if isinstance(a, Plane) else a


class Film:
    """The kernels of ``film.cl`` on one card."""

    def __init__(self, card: gpu.Card) -> None:
        self.cl, self.context, self.name = card.cl, card.context, card.name
        self.queue = self.cl.CommandQueue(self.context)
        self.lock = threading.RLock()  # one step at a time: kernels keep their arguments
        text = Path(__file__).with_name("film.cl").read_text(encoding="utf-8")
        sizes = f" -DMOST_LAYERS={MOST_LAYERS} -DMOST_CHANNELS={MOST_CHANNELS} -DMOST_SUB={MOST_SUB}"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # what the compiler says about kernels that work
            self.kernels = {k.function_name: k for k in self.cl.Program(self.context, text).build(OPTIONS + sizes).all_kernels()}
        dev = self.context.devices[0]
        self.budget, self.largest = SHARE * dev.global_mem_size, dev.max_mem_alloc_size
        self.held = 0
        self.pace: dict[str, float] = {}
        self.turns: dict[int, object] = {}  # factors of the Fourier transforms, by length
        self.proven = False

    # ------------------------------------------------------------ the card

    def run(self, name: str, size, *args) -> None:
        self.kernels[name](self.queue, size if isinstance(size, tuple) else (size,), None, *args)

    def rows(self, name: str, hw: tuple[int, int], reads: float, check, *args) -> None:
        """A kernel over a picture, in launches that are short on this card.  ``reads``: per pixel, roughly.  The picture's size comes last."""
        h, w = hw
        k = self.kernels[name]
        y = 0
        while y < h:
            pace = self.pace.get(name)
            step = max(1, int((FIRST_LAUNCH if pace is None else pace * gpu.LAUNCH_S) / (reads * w)))
            n = min(step, h - y)
            t = time.perf_counter()
            k(self.queue, (w, n), None, *args, I(w), I(h), global_offset=(0, y))
            self.queue.finish()
            t = time.perf_counter() - t
            if n == step or pace is None:
                new = n * reads * w / max(t, 1e-4)
                self.pace[name] = new if pace is None else min(new, 4.0 * pace)
            y += n
            if check is not None:
                check()

    def table(self, a, dtype=F):
        """A small constant array."""
        mf = self.cl.mem_flags
        a = np.ascontiguousarray(a, dtype)
        return self.cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=a if a.size else np.zeros(1, dtype))

    def send(self, a: np.ndarray) -> Plane:
        p = Plane(self, a.shape)
        self.cl.enqueue_copy(self.queue, p.buf, np.ascontiguousarray(a, F))
        return p

    def part(self, a: Picture, y0: int, y1: int) -> Plane:
        """Rows of a picture, on the card."""
        if not isinstance(a, Plane):
            return self.send(a[y0:y1])
        if (y0, y1) == (0, a.shape[0]):
            return a
        row = 4 * a.size // a.shape[0]
        p = Plane(self, (y1 - y0, *a.shape[1:]))
        self.cl.enqueue_copy(self.queue, p.buf, a.buf, src_offset=y0 * row, byte_count=(y1 - y0) * row)
        return p

    def stack(self, planes: Sequence[Picture], y0: int, y1: int) -> Plane:
        """Rows of several pictures, one picture after the other."""
        h, w = y1 - y0, planes[0].shape[1]
        out = Plane(self, (len(planes), h, w))
        size = 4 * h * w
        for i, a in enumerate(planes):
            if isinstance(a, Plane):
                self.cl.enqueue_copy(self.queue, out.buf, a.buf, src_offset=y0 * 4 * w, dst_offset=i * size, byte_count=size)
            else:
                self.cl.enqueue_copy(self.queue, out.buf, np.ascontiguousarray(a[y0:y1], F), dst_offset=i * size)
        return out

    def unstack(self, a: Plane) -> list[Plane]:
        out = []
        for i in range(a.shape[0]):
            p = Plane(self, a.shape[1:])
            self.cl.enqueue_copy(self.queue, p.buf, a.buf, src_offset=4 * i * p.size, byte_count=4 * p.size)
            out.append(p)
        return out

    def strips(self, hw: tuple[int, int], margin: int, per_px: float, one: Callable, wide: int = 3) -> None:
        """``one(rows it gets, rows to keep, the latter counted within the former)`` over the picture, in as few parts as fit.

        ``per_px``: values per pixel that a part needs on the card, ``wide``: of the largest array."""
        h, w = hw
        room = min((self.budget - self.held) / (4.0 * per_px), self.largest / (4.0 * wide)) / w
        side = h if room >= h else max(int(room) - 2 * margin, 64)
        for y in range(0, h, side):
            y1 = min(y + side, h)
            o0, o1 = max(y - margin, 0), min(y1 + margin, h)
            one((o0, o1), (y, y1), (y - o0, y1 - o0))

    # ------------------------------------------------------------ exposure and light spread

    def light(self, fm, lin: Picture, h_white: float, up, stock, px_um: float, check=None) -> list[list[Picture]] | None:
        """``pipeline.exposure``, ``returning_exposure`` and ``optics.spread``: per layer and population, on the card.  None: no room for it.

        ``stock``: with the optics that count.  Not for film that sees infrared.
        """
        h, w = lin.shape[:2]
        halation, moves = stock.optics.halation, stock.optics.halation or stock.optics.mtf
        plan = [[(self._weights(p, up, False), self._weights(p, up, True) if halation else None, p.halation_ratio) for p in m.pops] for m in fm.layers]
        distinct = {(i if moves else 0, a[0], b[0] if b else b"") for i, layer in enumerate(plan) for a, b, _ in layer}
        pad = self._padded(stock, px_um, h, w) if moves else (0, 0, 0)
        if 4.0 * (h * w * (3 + len(distinct) + 2) + 4 * pad[1] * pad[2]) > self.budget - self.held or max(12 * h * w, 8 * pad[1] * pad[2]) > self.largest:
            return None
        with self.lock:
            x, made, out = self.part(lin, 0, h), {}, []

            def exposed(key, how):
                if key not in made:
                    made[key] = self._expose(x, (h, w), h_white, up, how)
                return made[key]

            if not moves:
                return [[exposed(*a) for a, _, _ in layer] for layer in plan]
            mix = self._spreader(stock, px_um, h, w)
            for i, layer in enumerate(plan):
                done, res = {}, []
                for a, b, rho in layer:
                    k = a[0], b[0] if b else b""
                    if k not in done:
                        done[k] = mix(i, exposed(*a), exposed(*(b or a)), rho)
                        if check is not None:
                            self.queue.finish()
                            check()
                    res.append(done[k])
                out.append(res)
                later = {s[0] for rest in plan[i + 1 :] for a, b, _ in rest for s in (a, b) if s}
                made = {k: v for k, v in made.items() if k in later}
            self.queue.finish()
            return out

    def spread(self, phis: list[list[Plane]], stock, px_um: float, check=None) -> list[list[Plane]]:
        """``optics.spread`` without separate returning light: the paper's MTF."""
        mix, out = self._spreader(stock, px_um, *phis[0][0].shape), []
        for i, layer in enumerate(phis):
            done: dict[int, Plane] = {}
            out.append([done[id(p)] if id(p) in done else done.setdefault(id(p), mix(i, p, p, 1.0)) for p in layer])
            if check is not None:
                self.queue.finish()
                check()
        return out

    @staticmethod
    def _weights(p, up, back: bool):
        """(key, what ``_expose`` needs)."""
        sens = p.hal_sens if back else p.sens
        if isinstance(up, upsample.Faces):
            return sens.tobytes(), sens
        w = (p.hal_weights, p.hal_tail_blue, p.hal_tail_red) if back else (p.weights, p.tail_blue, p.tail_red)
        return np.r_[w[0], w[1], w[2]].tobytes(), w

    def _expose(self, x: Plane, hw, h_white: float, up, how) -> Plane:
        out, n = Plane(self, hw), hw[0] * hw[1]
        if isinstance(up, upsample.Faces):
            photons = colour.illuminant_photons(spectral_grid()) * h_white * how
            self.run("expose_faces", n, x.buf, out.buf, self.table(up.nodes), self.table(up.spectra @ photons), I(len(up.nodes)))
            return out
        w, t_blue, t_red = how
        tl = upsample.tails()
        self.run("expose", n, x.buf, out.buf, f4(w), np.array([t_blue, t_red], F), f4(tl.b_blue), f4(tl.b_red), F(h_white))
        return out

    @staticmethod
    def _padded(stock, px_um: float, h: int, w: int) -> tuple[int, int, int]:
        pad = min(int(math.ceil(optics._reach_um(stock) / px_um)), optics.MAX_PAD_PX)
        return pad, optics._fast_size(h + 2 * pad), optics._fast_size(w + 2 * pad)

    def _spreader(self, stock, px_um: float, h: int, w: int) -> Callable[[int, Plane, Plane, float], Plane]:
        """(layer, direct light, returning light, its ratio for grey) → the light that acts there.  Both go through one complex transform."""
        opt = stock.optics
        pad, nh, nw = self._padded(stock, px_um, h, w)
        f_max = 0.5 / px_um * math.sqrt(2.0)
        knee = min(f_max, 0.1)
        freq = np.r_[np.linspace(0.0, knee, 4000), np.linspace(knee, f_max, 1001)[1:]] if f_max > knee else np.linspace(0.0, f_max, 4000)
        above = 1000 / (f_max - knee) if f_max > knee else 0.0
        back, strength = optics.halation_kernel(stock, freq) if opt.halation else (np.zeros_like(freq), 0.0)
        layers = [lay for lay in stock.layers if isinstance(lay, EmulsionLayer)]
        pair = [Plane(self, (nh, nw, 2)), Plane(self, (nh, nw, 2))]

        def transform():
            for n, step, line, lines, down in ((nw, 1, nw, nh, 0), (nh, nw, 1, nw, 1)):
                if n not in self.turns:
                    a = -2.0 * math.pi * np.arange(n) / n
                    self.turns[n] = self.table(np.stack([np.cos(a), np.sin(a)], 1))
                length = 1
                for r in _radices(n):
                    self.run(f"pass{r}", (lines, n // r) if down else (n // r, lines), pair[0].buf, pair[1].buf, self.turns[n], I(n), I(length), I(step), I(line), I(down))
                    pair.reverse()
                    length *= r

        def mix(layer: int, direct: Plane, ret: Plane, rho: float) -> Plane:
            m = optics.mtf(stock, layers[layer], freq) if opt.mtf else np.ones_like(freq)
            norm = 1.0 + strength * rho
            self.run("pack", (nw, nh), direct.buf, ret.buf, pair[0].buf, I(h), I(w), I(pad))
            transform()
            self.run("transfer", (nw, nh), pair[0].buf, self.table(np.stack([m / norm, back * m / norm], 1)), F(px_um), F(knee), F(3999 / knee), F(above), I(len(freq) - 1))
            transform()
            out = Plane(self, (h, w))
            self.run("unpack", (w, h), pair[0].buf, out.buf, I(pad), I(nw), F(1.0 / (nh * nw)))
            return out

        return mix

    # ------------------------------------------------------------ development

    def develop(self, fm, phis: list[list[Picture]], px_um: float, origin: tuple[int, int], seed: int, margin: int, layers: bool,
                check=None, grown=None) -> tuple[Picture, list[Picture]]:
        """The film's (transmittance, dye amounts): with ``layers`` as from ``pipeline.develop_layers``, otherwise as from ``transmittance``, without dyes."""
        h, w = next(p for lay in phis for p in lay).shape
        start = 1.0 if layers or fm.is_colour else 10.0 ** -fm.base_density
        dyes = sum(m.is_dye for m in fm.layers)
        distinct = {id(p): p for lay in phis for p in lay}
        per_px = len(distinct) + 3 * len(fm.layers) + dyes + 12.0
        whole: list[Picture] = []

        def one(outer, inner, keep):
            y0, y1 = outer
            cut = {k: self.part(p, y0, y1) for k, p in distinct.items()}
            t, q = self._develop(fm, [[cut[id(p)] for p in lay] for lay in phis], px_um, (origin[0], origin[1] + y0), seed, start, 0, check)
            del cut
            if not layers and fm.is_colour:
                t, q = self._scanner_light(fm, t, q, px_um, check), None
            got = [t, *(self.unstack(q) if layers and q is not None else [])]
            if outer == (0, h):
                whole.extend(got)
            else:
                if not whole:
                    whole.extend(np.empty((h, *p.shape[1:]), F) for p in got)
                for a, p in zip(whole, got, strict=True):
                    a[slice(*inner)] = p.get()[slice(*keep)]
            if grown is not None:
                grown((inner[1] - inner[0]) / h)

        with self.lock:
            self.strips((h, w), margin, per_px, one, max(3, dyes))
        return whole[0], whole[1:]

    def _develop(self, fm, phis: list[list[Plane]], px_um: float, origin, seed: int, start: float, stream: int, check) -> tuple[Plane, Plane | None]:
        """(silver transmittance × ``start``, the dye amounts one after the other) of pictures on the card."""
        h, w = next(p for lay in phis for p in lay).shape
        covers = self._covering(fm, phis, px_um, h, w, check)
        t = Plane(self, (h, w))
        t.fill(start)
        dyes = sum(m.is_dye for m in fm.layers)
        q = Plane(self, (dyes, h, w), zero=True) if dyes else None
        plane = 0
        for i, m in enumerate(fm.layers):
            if m.pops:
                lam = self._coverage(m, phis[i], covers[i], h, w)
                args = m, lam, covers[i], px_um, h, w, origin, seed, stream + i, check
                if m.is_dye:
                    self._dye_layer(*args, q, plane)
                else:
                    self._silver_layer(*args, t)
            plane += m.is_dye
            covers[i] = None
        return t, q

    def _luts(self, m, activity: float | None = None):
        """Per population: the table of its moments over the light (``activity``: that of the first developer, if it has one)."""
        out = []
        for t in m.luts:
            if m.by_rate:  # as grain._left_lookup, along one activity
                lo, hi = grain.LUT_LN_ACTIVITY
                y = min(max((math.log(max(activity, 1e-12)) - lo) * (grain.LUT_ACTIVITY_SIZE - 1) / (hi - lo), 0.0), grain.LUT_ACTIVITY_SIZE - 1 - 1e-9)
                k, g = int(y), y - int(y)
                out.append(self.table(np.stack([a[:, k] * (1 - g) + a[:, k + 1] * g for a in (t.m1, t.m2)], 1)))
            else:
                out.append(self.table(np.stack([t.m1, t.m2], 1)))
        return out

    @staticmethod
    def _at() -> np.ndarray:
        per_unit = (grain.LUT_SIZE - 1) / (grain.LUT_LOG_PHI[1] - grain.LUT_LOG_PHI[0])
        return f4(10.0 ** grain.LUT_LOG_PHI[0], math.log10(2.0) * per_unit, grain.LUT_LOG_PHI[0] * per_unit, grain.LUT_SIZE - 1 - 1e-3)

    def _covering(self, fm, phis, px_um: float, h: int, w: int, check) -> list[Plane]:
        """``pipeline.covering``."""
        n = h * w
        base, inhib = [], [Plane(self, (h, w), zero=True) for _ in fm.layers]
        for m, layer in zip(fm.layers, phis, strict=True):
            f = Plane(self, (h, w), zero=True)
            for p, t in zip(layer, self._luts(m, m.activity), strict=True):
                self.run("add_fraction", n, p.buf, t, self._at(), F(1.0 / max(m.capacity, 1e-12)), f.buf)
            if m.by_rate and m.reversal:
                self.run("complement", n, f.buf)
            base.append(f)
        spread: dict[tuple, Plane] = {}
        for s in fm.inhibition:
            i, j = fm.index(s.source), fm.index(s.target)
            if i is None or j is None:
                continue
            key = i, s.runs_out_at, s.spread_um
            if key not in spread:
                a = Plane(self, (h, w))
                self.run("released", n, base[i].buf, F(s.runs_out_at or 0.0), a.buf)
                spread[key] = self._blur(a, s.spread_um / px_um, check)
            self.run("add_scaled", n, inhib[j].buf, spread[key].buf, F(s.strength))
        by_rate = any(m.by_rate for m in fm.layers)
        for m, b, c in zip(fm.layers, base, inhib, strict=True):
            if by_rate:
                self.run("activity", n, c.buf, F(m.activity), F(first_developer_inhibition(fm.inhibition, m.id)))
            else:
                xs, fs, slope = fast.table(m.match.fraction, m.match.factor) if m.match is not None else (np.zeros(1),) * 3
                self.run("covering", n, b.buf, c.buf, F(m.local), self.table(xs), self.table(fs), self.table(slope), I(len(xs) if m.match is not None else 0))
        return inhib

    def _blur(self, a: Plane, sigma: float, check=None) -> Plane:
        """``imageops.gaussian_blur`` of a picture or of RGB."""
        if sigma <= 0.05:
            return a
        r = max(1, int(3 * sigma + 0.5))
        k = np.exp(-0.5 * (np.arange(-r, r + 1, dtype=F) / F(sigma)) ** 2)
        k, name = self.table(k / k.sum()), "blur3" if a.ndim == 3 else "blur"
        for down in (1, 0):
            b = Plane(self, a.shape)
            self.rows(name, a.shape[:2], 2.0 * r + 1.0, check, a.buf, b.buf, k, I(r), I(down))
            a = b
        return a

    def _coverage(self, m, phis, cover: Plane, h: int, w: int) -> Plane:
        """``LayerModel.coverage``: Λ and Λ2 of every pixel."""
        lam = Plane(self, (h, w, 2), zero=True)
        for p, ph, t in zip(m.pops, phis, m.luts, strict=True):
            run_out = F(m.run_out(p, 1.0) if m.limited(p) else 0.0)
            table = self.table(np.stack([t.m1, t.m2], -1))
            if m.by_rate:
                lo, hi = grain.LUT_LN_ACTIVITY
                by = f4(lo, (grain.LUT_ACTIVITY_SIZE - 1) / (hi - lo), grain.LUT_ACTIVITY_SIZE - 1 - 1e-4)
                self.run("add_coverage_by_rate", h * w, ph.buf, cover.buf, table, self._at(), by, I(grain.LUT_ACTIVITY_SIZE), F(m.covering), run_out, lam.buf)
            else:
                self.run("add_coverage", h * w, ph.buf, cover.buf, table, self._at(), run_out, lam.buf)
        return lam

    def _noise(self, r: int, h: int, w: int, origin, seed: int, stream: int) -> Plane:
        """``rng.normal_field``, wider than the picture by ``r`` on each side."""
        white = Plane(self, (h + 2 * r, w + 2 * r))
        self.run("noise", (w + 2 * r, h + 2 * r), white.buf, L(origin[0] - r), L(origin[1] - r), L(seed), L(stream))
        return white

    def _clumps(self, m, lam: Plane, px_um: float, h: int, w: int, origin, seed: int, layer: int, check) -> tuple[Plane, Plane]:
        """``mc.render_clumps`` for silver, ``mc.clump_density`` for dye."""
        cl, silver = m.clump, not m.is_dye
        radius = cl.radius_eff if silver else cl.radius
        cell = mc.clump_cell(cl.radius)
        ss = min(MOST_SUB, max(1, math.ceil(px_um / (radius / 3.0))))
        first, into, tables = [], [], []
        for n, at in ((w, origin[0]), (h, origin[1])):
            edge = (at + np.arange(n)) * px_um
            c = np.floor((edge - radius) / cell).astype(np.int64)
            last = math.floor((edge[-1] + px_um + radius) / cell)
            first.append((int(c[0]), int(last - c[0] + 1)))
            into.append(edge - c * cell)
            tables += [self.table(c - c[0], I), self.table(into[-1])]
        (cx, nx), (cy, ny) = first
        counts = np.empty(nx * ny, I)
        gpu._count(float(cl.lp * cell * cell), cx, cy, nx, int(seed), mc.CLUMP_STREAM + layer, counts)
        out, out2 = Plane(self, (h, w)), Plane(self, (h, w) if silver else (1, 1))
        xs = np.linspace(0.0, SILVER_TOP, 6001)
        g = m.local_g(xs) if silver else np.zeros(2)
        near = (px_um + 2.0 * radius) ** 2 * cl.lp  # clumps that may reach a pixel
        self.rows("clumps", (h, w), 20.0 + 10.0 * near + ss * ss * (5.0 + cl.m), check, lam.buf, self.table(counts, I), I(nx), I(ny), L(cx), L(cy), L(seed),
                  L(mc.CLUMP_STREAM + layer), *tables, F(cell), F(radius), F(px_um), I(ss), F(cl.f), F(cl.m if silver else cl.lp * math.pi * cl.radius**2),
                  F(m.opacity), self.table(g), F(1.0 / (xs[1] - xs[0])), I(len(g)), I(silver), out.buf, out2.buf)
        return out, out2

    def _dye_layer(self, m, lam: Plane, cover: Plane, px_um: float, h: int, w: int, origin, seed: int, stream: int, check, out: Plane, plane: int) -> None:
        """``pipeline.analytic_dye``, into ``out[plane]``."""
        n, area, clump = h * w, px_um * px_um, 0.0
        placed = m.clump is not None and explicit_needed(m.clump.radius, px_um)
        s = self._clumps(m, lam, px_um, h, w, origin, seed, stream, check)[0] if placed else None
        if m.clump is not None and not placed:
            clump = m.clump.f**2 / (m.clump.lp * area) * dye.cloud_aperture(m.clump.radius_eff, px_um) / grain.LN10**2
        # the tables of LayerModel.picture_statistics; a layer without any has clouds of one size and even noise
        lo, hi = m.reach_span
        full = m.reach.size >= 2 and m.third_lam.size >= 2
        two = np.ones(2)
        xs = m.third_lam if full else np.array([0.0, 1.0])
        rows = [m.reach, m.third, m.third_reach, (m.reach - lo) / max(hi - lo, 1e-9)] if full else [m.cloud * two, 0.0 * two, m.cloud * two, 0.0 * two]
        parts = [fast.table(xs, r) for r in rows]
        spans = [(float(r.min()), float(r.max())) for r in (rows[0], rows[2])]
        ap = np.array([[f(v, px_um) for v in np.linspace(*span, 9)] for f, span in zip((dye.cloud_aperture, grain.aperture_third), spans, strict=True)], F)
        per = [8.0 / max(span[1] - span[0], 1e-9) for span in spans]
        amount, var, third, share = (Plane(self, (h, w)) for _ in range(4))
        self.run("statistics", n, lam.buf, cover.buf, I(m.by_rate), (s or lam).buf, I(placed), F(max(m.covering, 1e-12)), self.table(parts[0][0]),
                 self.table(np.stack([p[1] for p in parts], 1)), self.table(np.stack([p[2] for p in parts], 1)), I(len(parts[0][0])),
                 f4(spans[0][0], per[0], spans[1][0], per[1]), self.table(ap.T), I(9), f4(1.0 / area / grain.LN10**2, clump, 1.0 / px_um**4 / grain.LN10**3),
                 amount.buf, var.buf, third.buf, share.buf)
        spread = near = far = np.ones((1, 1))
        if (kernels := dye.cloud_kernels(m.cloud, px_um)) is not None:
            spread = kernels[0]
            near, far = (dye.cloud_kernels(max(v, m.cloud), px_um)[1] for v in m.reach_span)
        rs, rn, r = (k.shape[0] // 2 for k in (spread, near, far))
        d = r - rn
        both = float((near * far[d : d + 2 * rn + 1, d : d + 2 * rn + 1]).sum())
        white = self._noise(r, h, w, origin, seed, stream)
        mixed = r > 0 and hi > 1.1 * lo
        self.rows("dye_grain", (h, w), 10.0 + 4.0 * far.size + 2.0 * spread.size, check, amount.buf, var.buf, third.buf, share.buf, white.buf, self.table(spread), I(rs),
                  self.table(far), I(r), self.table(near), I(rn if mixed else -1), F(both), out.buf, I(plane))

    def _silver_layer(self, m, lam: Plane, cover: Plane, px_um: float, h: int, w: int, origin, seed: int, stream: int, check, t: Plane) -> None:
        """``pipeline.analytic_layer``, multiplied into ``t``."""
        cl, area = m.clump, px_um * px_um
        placed = cl is not None and explicit_needed(cl.radius, px_um)
        x = np.maximum((np.arange(SILVER_ENTRIES) / (SILVER_ENTRIES - 1.0)) ** 2 * SILVER_TOP, 1e-9)
        ap, o2, clumps = m.aperture(x, px_um) * np.ones_like(x), m.opacity**2, np.zeros_like(x)
        if placed:
            grains = ap / area
        elif cl is None:
            grains = grain.boolean_f(o2 * x) * m._kappa(x) * ap / area
        else:  # over the square of the mean transmittance, as everything here
            less = np.exp(2.0 * m.lam_eff(x))
            grains = cl.mixture(x, m.local_g) * ap / area * less
            clumps = cl.aperture_g(px_um)(cl.beta(m.opacity * x))
        gain = np.interp(x, m.kappa_lam, m.skew_gain) if m.kappa_lam.size > 1 else np.ones_like(x)
        tab = np.minimum(np.stack([grains, clumps, gain, gain], 1), 1e30)
        third = m.third_lam.size >= 2
        xs, tt, ts = fast.table(m.third_lam, m.third) if third else (np.zeros(1),) * 3
        kernels = dye.cloud_kernels(m.noise_radius, px_um)
        disc = np.ones((1, 1)) if kernels is None else kernels[1]
        r = disc.shape[0] // 2
        et, g = self._clumps(m, lam, px_um, h, w, origin, seed, stream, check) if placed else (lam, lam)
        white = self._noise(r, h, w, origin, seed, stream)
        self.rows("silver_grain", (h, w), 40.0 + disc.size, check, lam.buf, cover.buf, F(m.covering if m.by_rate else 0.0), self.table(tab), I(SILVER_ENTRIES),
                  F((SILVER_ENTRIES - 1.0) / math.sqrt(SILVER_TOP)), self.table(xs), self.table(tt), self.table(ts), I(len(xs) if third else 0),
                  F(grain.aperture_third(m.third_radius, px_um) / area**2), f4(cl.f if cl else 0.0, cl.m if cl else 1.0, m.opacity), et.buf, g.buf, I(placed),
                  white.buf, self.table(disc), I(r), t.buf)

    # ------------------------------------------------------------ light through the film

    def _light(self, q: Plane | None, hw, spectra, fixed, weights, inside, silver: Plane | None, planes: bool, check=None) -> Plane:
        """``dye.light_through`` × ``silver``."""
        lt = dye.light_tables(spectra, fixed, weights, inside, [(0.0, MOST_DYE * max(s.max_density, 1e-6) * 0.999) for s in spectra])
        sizes, nk, channels = [t.size for t in lt.tables], lt.lit.shape[1], len(weights)
        if len(sizes) > MOST_LAYERS or channels > MOST_CHANNELS:
            raise MemoryError("more layers than the card's kernels are made for")  # like a card without room: the CPU does it
        out = Plane(self, (channels, *hw) if planes else (*hw, channels))
        some = self.table([0.0])
        self.rows("light", hw, nk * (3.0 * len(sizes) + channels), check, q.buf if q is not None else some, I(len(sizes)),
                  self.table(np.concatenate([t.reshape(-1) for t in lt.tables]) if sizes else [0.0]), self.table(np.cumsum([0, *sizes])[:-1] if sizes else [0], I),
                  self.table([len(t) for t in lt.tables] or [0], I), self.table(lt.per_unit), self.table(lt.first), self.table(lt.lit), I(channels), I(nk),
                  silver.buf if silver is not None else some, I(silver is not None), I(planes), out.buf)
        return out

    def _scanner_light(self, fm, t: Plane, q: Plane, px_um: float, check) -> Plane:
        """As at the end of ``pipeline.transmittance``."""
        dyes = [m for m in fm.layers if m.is_dye]
        idx, wts = dye.scanner_bands()
        weights = np.zeros((3, len(fm.fixed_density)))
        np.put_along_axis(weights, idx, wts, axis=1)
        inside = [partial(m.amount_in_cloud, side_um=px_um) for m in dyes] if fm.stock.optics.light_path else None
        return self._light(q, t.shape, [m.spectra for m in dyes], fm.fixed_density, weights, inside, t, False, check)

    # ------------------------------------------------------------ the scan

    def scan(self, su: scan.SetUp, t: Picture, sc, scale: float, margin: int, check=None) -> np.ndarray:
        """``scan.scan_by``."""
        h, w = t.shape[:2]
        channels = 3 if t.ndim == 3 else 1
        how = I(channels), f4(su.offset)
        rows = [f4(r) for r in su.matrix]
        shift, gain = su.shift, np.ones(3)
        softened = sc.blur_px > 0 or sc.sharpen.amount > 0
        per_px = channels + (12.0 if softened else 3.0)
        out = np.empty((h, w, 3), F)

        def positive_light(x: Plane) -> Plane:
            view, way, m, fog, box, more = su.view, 0, rows, 0.0, [0.0], 1.0
            if isinstance(view, positive.LogMatrix):
                way, m = 1, [f4(r) for r in view.matrix]
            elif isinstance(view, positive.LightMatrix):
                way, m = 4, [f4(r) for r in view.matrix]
            elif isinstance(view, positive.LightBox):
                way, box = 2, view.table
            elif isinstance(view, positive.Plate):
                way, m, fog, more = 3, [f4(view.image), f4(view.backing), f4(0.0)], view.fog, view.gain
            elif view is not None:
                raise MemoryError(f"no kernel for {type(view).__name__}")
            y = Plane(self, (*x.shape[:2], 3))
            self.run("positive", y.size // 3, x.buf, *how, F(su.gain * more), I(way), *m, F(fog), self.table(box), F(positive.LUT_START), F(positive.LUT_STEP),
                     I(positive.LUT_SIZE), y.buf)
            return y

        with self.lock:
            if su.balance:  # the mean of the whole frame, before any part of it is made
                total = np.zeros(3)

                def measure(outer, inner, _):
                    x = self.part(t, *inner)
                    n = inner[1] - inner[0]
                    row = Plane(self, (n, 3))
                    if su.invert:
                        self.run("row_exposures", n, x.buf, *how, f4(su.slope), *rows, f4(su.shift), I(w), row.buf)
                    else:
                        self.run("row_light", n, positive_light(x).buf, I(w), row.buf)
                    total[:] += row.get().sum(axis=0, dtype=np.float64)

                self.strips((h, w), 0, per_px, measure)
                mean = total / h
                shift, gain = shift + mean - mean.mean(), 10.0 ** -(mean - mean.mean())

            def one(outer, inner, keep):
                x = self.part(t, *outer)
                if su.invert:
                    y = Plane(self, (*x.shape[:2], 3))
                    self.run("invert", y.size // 3, x.buf, *how, f4(su.slope), *rows, f4(shift), f4(su.black(shift)), F(scan.SHOULDER_START),
                             I(su.light is not None), *(f4(r) for r in (np.eye(3) if su.light is None else su.light)), y.buf)
                else:
                    y = positive_light(x)
                    if su.balance:
                        self.run("times_plus", y.size // 3, y.buf, f4(gain), F(0.0))
                del x
                self._finish(y, sc, scale, check)(out, inner, keep)
                if check is not None:
                    check()

            self.strips((h, w), margin, per_px, one)
        return out

    def _finish(self, y: Plane, sc, scale: float, check) -> Callable:
        """``scan.finish``, then a function that copies the rows to keep."""
        n = y.size // 3
        black, span, power, plain = scan.levels(sc)
        self.run("levels", n, y.buf, f4(black), f4(span), f4(power), I(plain))
        if sc.blur_px > 0:
            y = self._blur(y, sc.blur_px * scale, check)
        if sc.sharpen.amount > 0:
            self.run("sharpen", n, y.buf, self._blur(y, sc.sharpen.radius_px * scale, check).buf, F(sc.sharpen.amount))
        return partial(self._read, y)

    def _read(self, y: Plane, out: np.ndarray, inner: tuple[int, int], keep: tuple[int, int]) -> None:
        row = 4 * y.size // y.shape[0]
        self.cl.enqueue_copy(self.queue, out[slice(*inner)], y.buf, src_offset=keep[0] * row)

    # ------------------------------------------------------------ the print

    def print(self, p: printing.Printer, film, silver: Picture | None, amounts: list[Picture] | None, lin: Picture | None, colour_paper: bool,
              px_um: float, paper_px_um: float, origin: tuple[int, int], seed: int, margin: int, mtf_stock=None, check=None, grown=None) -> np.ndarray:
        """``printing.Printer.print`` as sRGB.  ``lin``: a picture, of which ``film`` is a perfect negative, instead of ``silver`` and ``amounts``.

        ``mtf_stock``: the paper, if light spreads in it."""
        h, w = (lin if lin is not None else silver).shape[:2]
        out = np.empty((h, w, 3), F)
        real = lin is None
        spectra = [m.spectra for m in film.layers if m.is_dye]
        inside = [partial(m.amount_in_cloud, side_um=px_um) for m in film.layers if m.is_dye] if real and film.stock.optics.light_path else None
        weights, eye, flare = p._weights() * 10.0**p.log_e, p._eye, p.viewing.flare
        paper, seen = p.paper, [m.spectra for m in p.paper.layers if m.is_dye]
        fft = 0.0
        if mtf_stock is not None:
            pad, nh, nw = self._padded(mtf_stock, paper_px_um, h, w)
            fft = 4.0 * nh * nw / (h * w) + 2.0 * len(weights)
        per_px = len(spectra) + 3.0 * len(weights) + 3.0 * len(paper.layers) + 14.0 + fft

        def one(outer, inner, keep):
            y0, y1 = outer
            hw = y1 - y0, w
            if real:
                s = self.part(silver, y0, y1)
                q = self.stack(amounts, y0, y1) if spectra else None
                if p.enlarger.diffusion < 1.0:
                    c, m = printing.CALLIER["fine" if film.stock.box_iso <= printing.FINE_GRAIN_ISO else "fast"]
                    k = Plane(self, hw)
                    self.run("condense", s.size, s.buf, k.buf, F(c), F(1.0 / m), F(1.0 - p.enlarger.diffusion))
                    s = k
            else:
                s, q = None, Plane(self, (3, *hw))
                self.run("perfect_negative", hw[0] * w, self.part(lin, y0, y1).buf, q.buf, I(colour_paper), f4(passthrough.LUMA), F(passthrough.GRADIENT), F(passthrough.DARKEST))
            planes = self.unstack(self._light(q, hw, spectra, film.fixed_density, weights, inside, s, True, check))
            del s, q
            phis = [[planes[i] for i in row] for row in p._which]
            del planes
            if mtf_stock is not None:
                phis = self.spread(phis, mtf_stock, paper_px_um, check)
            s, q = self._develop(paper, phis, paper_px_um, (origin[0], origin[1] + y0), seed, 1.0, printing.PAPER_STREAM, check)
            del phis
            y = self._light(q, hw, seen, paper.fixed_density, eye, None, s, False, check)
            self.run("times_plus", y.size // 3, y.buf, f4([1.0 / (1.0 + flare)] * 3), F(flare / (1.0 + flare)))
            self.run("levels", y.size // 3, y.buf, f4(0.0), f4(1.0, 1.0, 1.0), f4(1.0, 1.0, 1.0), I(1))
            self._read(y, out, inner, keep)
            if grown is not None:
                grown((inner[1] - inner[0]) / h)

        with self.lock:
            self.strips((h, w), margin, per_px, one, max(3, len(weights), len(spectra)))
        return out


def _radices(n: int) -> list[int]:
    out = []
    for r in (8, 4, 2, 5, 3):
        while n % r == 0:
            out.append(r)
            n //= r
    return out


def proves(film: Film, fm, up, stock, px_um: float) -> bool:
    """Does the card develop this film as the CPU does?  Asked once, with a small grey and coloured wedge: drivers have been wrong before."""
    from . import pipeline

    h_white = 8.0 / fm.stock.box_iso / 0.18
    ramp = 0.18 * 2.0 ** np.linspace(-6.0, 5.0, 64)
    lin = np.stack([ramp * np.array(c)[:, None] for c in ((1.0, 1.0, 1.0), (1.5, 0.8, 0.3), (0.3, 1.0, 1.4))], -1).transpose(2, 0, 1)
    lin = np.ascontiguousarray(np.repeat(lin.transpose(0, 2, 1), 12, axis=0), F)
    direct = pipeline.exposure(fm, lin, h_white, up)
    ret = pipeline.returning_exposure(fm, lin, h_white, direct, up) if stock.optics.halation else None
    want_phis = optics.spread(direct, stock, px_um, None, ret)
    phis = want_phis if fm.sees_infrared else film.light(fm, lin, h_white, up, stock, px_um)
    if phis is None:
        return True  # no room now: nothing is known, and nothing will run
    want, _ = pipeline.transmittance(fm, want_phis, px_um, (0, 0), 1)
    got = to_host(film.develop(fm, phis, px_um, (0, 0), 1, 0, False)[0])
    return bool(np.isfinite(got).all() and np.abs(got - want).mean() < 1e-3)
