"""Compiled loops for work that is done per pixel, in single precision.

numba has no vector version of log, exp and pow, so those run one pixel at a time.  ``log2`` and ``exp2``
here are polynomials that the compiler can run on many pixels at once, right to about 1 part in 100,000 of a stop, and of the value.
The kernels use one thread each: callers share the work out (``parallel``, ``render.tiles``).
``error_model="numpy"`` matters: numba's own test for a division by zero stops vectorising.
"""

from __future__ import annotations

import math

import numpy as np
from numba import njit, prange
from numpy.polynomial import Polynomial
from numpy.polynomial.chebyshev import Chebyshev

from . import parallel

# Not "reassoc": the compiler could then add up in another order for the last pixels of a strip,
# and the picture would depend, in its last digits, on how the work is shared out.
MATH = {"nnan", "ninf", "nsz", "contract"}
F = np.float32
ONE, HALF, ZERO = F(1.0), F(0.5), F(0.0)


def _fit(f, lo: float, hi: float, degree: int) -> list[np.float32]:
    return [F(c) for c in Chebyshev.interpolate(f, degree, domain=[lo, hi]).convert(kind=Polynomial).coef]


# log2(m) = (m − 1) · poly on 1..2, exact at m = 1
A0, A1, A2, A3, A4, A5, A6, A7, A8 = _fit(lambda m: np.log2(m) / (m - 1.0), 1.0 + 1e-9, 2.0, 8)
B0, B1, B2, B3, B4, B5, B6 = _fit(np.exp2, 0.0, 1.0, 6)

LOG10_2, LOG2_10, LN2 = F(math.log10(2.0)), F(math.log2(10.0)), F(math.log(2.0))


@njit(inline="always", fastmath=MATH, error_model="numpy")
def log2(x):
    """x > 0."""
    i = F(x).view(np.int32)
    m = np.int32((i & np.int32(0x7FFFFF)) | np.int32(0x3F800000)).view(np.float32)
    p = ((((((((A8 * m + A7) * m + A6) * m + A5) * m + A4) * m + A3) * m + A2) * m + A1) * m + A0)
    return F((i >> np.int32(23)) - np.int32(127)) + p * (m - ONE)


@njit(inline="always", fastmath=MATH, error_model="numpy")
def exp2(x):
    """From 2^-120 to 2^120, limited to that outside."""
    x = min(max(x, F(-120.0)), F(120.0))
    whole = np.floor(x)
    f = x - whole
    p = (((((B6 * f + B5) * f + B4) * f + B3) * f + B2) * f + B1) * f + B0
    return p * np.int32((np.int32(whole) + np.int32(127)) << np.int32(23)).view(np.float32)


@njit(inline="always", fastmath=MATH, error_model="numpy")
def _srgb(y):
    """Linear 0..1 → sRGB."""
    curve = F(1.055) * exp2(log2(max(y, F(1e-6))) * F(1.0 / 2.4)) - F(0.055)
    return min(max(curve if y > F(0.0031308) else y * F(12.92), ZERO), ONE)


@njit(cache=True, nogil=True, fastmath=MATH, error_model="numpy")
def srgb(v, out):
    for i in range(v.size):
        out[i] = _srgb(min(max(v[i], ZERO), ONE))


BLOCK = 512  # pixels: the channels are pulled apart, so that each loop runs along one of them


@njit(cache=True, nogil=True, fastmath=MATH, error_model="numpy")
def invert(t, offset, slope, matrix, shift, black, shoulder, out, light=None):
    """Transmittance (pixels × 1 or 3) → linear light for the display: ``scan`` for negatives.

    density d = −log10 t − ``offset``; exposure L = ``matrix`` · (d · ``slope``) − ``shift``;
    light 0.18 · 10^L, with ``black`` taken to 0 and 0.18 kept; then ``light`` · light, if there is
    such a matrix; then the shoulder above ``shoulder``.
    """
    n, channels = t.shape
    lg = np.empty((3, BLOCK), np.float32)
    l0, l1, l2 = lg[0], lg[1], lg[2]
    v = np.empty(BLOCK, np.float32)
    room = ONE - shoulder
    bend = ONE / (room * LN2)
    for b in range(0, n, BLOCK):
        e = min(BLOCK, n - b)
        for c in range(3):
            line = lg[c]
            src = c if channels == 3 else 0
            for i in range(e):
                v[i] = t[b + i, src]
            o, s = offset[c], slope[c]
            for i in range(e):
                line[i] = (-LOG10_2 * log2(max(v[i], F(1e-7))) - o) * s
        for c in range(3):
            m0, m1, m2 = matrix[c, 0], matrix[c, 1], matrix[c, 2]
            less, y0 = shift[c], black[c]
            gain = F(0.18) / (F(0.18) - y0)
            for i in range(e):
                x = m0 * l0[i] + m1 * l1[i] + m2 * l2[i] - less
                y = max((F(0.18) * exp2(min(max(x, F(-8.0)), F(8.0)) * LOG2_10) - y0) * gain, ZERO)
                v[i] = y if y <= shoulder or light is not None else shoulder + room * (ONE - exp2(-(y - shoulder) * bend))
            for i in range(e):
                out[b + i, c] = v[i]
        if light is not None:
            for i in range(b, b + e):
                y0, y1, y2 = out[i, 0], out[i, 1], out[i, 2]
                for c in range(3):
                    y = max(light[c, 0] * y0 + light[c, 1] * y1 + light[c, 2] * y2, ZERO)
                    out[i, c] = y if y <= shoulder else shoulder + room * (ONE - exp2(-(y - shoulder) * bend))


@njit(cache=True, nogil=True, fastmath=MATH, error_model="numpy")
def levels(lin, black, span, power, plain, out):
    """Linear light (pixels × 3) → sRGB, then each channel's black point, range and 1 ÷ gamma.  ``plain``: levels that do nothing."""
    n = lin.shape[0]
    v = np.empty(BLOCK, np.float32)
    for b in range(0, n, BLOCK):
        e = min(BLOCK, n - b)
        for c in range(3):
            for i in range(e):
                v[i] = lin[b + i, c]
            for i in range(e):
                v[i] = _srgb(min(max(v[i], ZERO), ONE))
            if not plain:
                lo, per, p = black[c], ONE / span[c], power[c]
                for i in range(e):
                    x = min(max((v[i] - lo) * per, ZERO), ONE)
                    v[i] = min(exp2(log2(max(x, F(1e-12))) * p), ONE) if x > ZERO else ZERO
            for i in range(e):
                out[b + i, c] = v[i]


@njit(cache=True, nogil=True, error_model="numpy")
def to_codes(rgb, top, out):
    """0..1 → whole numbers up to ``top``, rounded.  Not a number → 0."""
    for i in range(rgb.size):
        v = rgb[i]
        v = v if v > ZERO else ZERO
        out[i] = np.uint16((v if v < ONE else ONE) * top + HALF)


@njit(cache=True, nogil=True)
def png_rows(px, start, out):
    """Rows of ``px`` (rows × bytes, three to a pixel) from ``start`` on, as PNG stores them: each with the filter that leaves the smallest numbers."""
    n = px.shape[1]
    here, above, trial = np.zeros(n + 3, np.uint8), np.zeros(n + 3, np.uint8), np.empty(n, np.uint8)  # left of the first pixel is black
    for y in range(out.shape[0]):
        here[3:] = px[start + y]
        if start + y > 0:
            above[3:] = px[start + y - 1]
        least = -1
        for kind in range(5):  # none, left, above, their mean, Paeth's
            total = 0
            for i in range(n):
                a, b, c = np.int32(here[i]), np.int32(above[i + 3]), np.int32(above[i])
                if kind == 0:
                    guess = np.int32(0)
                elif kind == 1:
                    guess = a
                elif kind == 2:
                    guess = b
                elif kind == 3:
                    guess = np.int32((a + b) >> 1)
                else:
                    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - c - c)
                    guess = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                v = np.uint8(np.int32(here[i + 3]) - guess)
                trial[i] = v
                total += min(np.int32(v), np.int32(256) - np.int32(v))
            if least < 0 or total < least:
                least = total
                out[y, 0] = kind
                out[y, 1:] = trial


@njit(cache=True, nogil=True, error_model="numpy")
def to_screen(rgb, out):
    """0..1 (pixels × 3) → 0xffRRGGBB, as Qt's RGB32."""
    for i in range(rgb.shape[0]):
        r, g, b = min(max(rgb[i, 0], ZERO), ONE), min(max(rgb[i, 1], ZERO), ONE), min(max(rgb[i, 2], ZERO), ONE)
        r8, g8, b8 = np.uint32(np.int32(r * F(255.0) + HALF)), np.uint32(np.int32(g * F(255.0) + HALF)), np.uint32(np.int32(b * F(255.0) + HALF))
        out[i] = np.uint32(0xFF000000) | (r8 << np.uint32(16)) | (g8 << np.uint32(8)) | b8


@njit(cache=True, nogil=True)
def count_levels(px, out):
    """Adds the pixels of ``to_screen`` to ``out``, (red, green, blue) × 256."""
    for i in range(px.size):
        v = px[i]
        out[0, (v >> np.uint32(16)) & np.uint32(255)] += 1
        out[1, (v >> np.uint32(8)) & np.uint32(255)] += 1
        out[2, v & np.uint32(255)] += 1


@njit(cache=True, nogil=True, fastmath=MATH, error_model="numpy")
def two_part_lookup(x, knee, below, above, table, out):
    """``out`` = table(x) for a table with evenly spaced entries up to ``knee`` and, further apart, beyond it.

    ``below``, ``above``: entries per unit of x in the two parts.
    """
    last = table.size - 2
    corner = knee * below
    for i in range(x.size):
        v = x[i]
        at = v * below if v <= knee else corner + (v - knee) * above
        j = min(np.int32(at), np.int32(last))
        f = at - F(j)
        out[i] = table[j] + f * (table[j + 1] - table[j])


BLOCK = 1024  # pixels searched together, small enough for the nearest cache
BEYOND = F(3e38)


@njit(fastmath=MATH, error_model="numpy")
def search(xp, v, at):
    """``at``: the last place in ``xp`` that is not beyond each of ``v``.  ``xp`` is filled up with ``BEYOND`` to a power of two, so
    every pixel takes the same steps, and many go at once."""
    at[:] = 0
    step = xp.shape[0] // 2
    while step > 0:
        for i in range(v.shape[0]):
            q = at[i] + np.int32(step)
            at[i] = q if xp[q] <= v[i] else at[i]
        step //= 2


@parallel.njit(fastmath=MATH, error_model="numpy")
def _interp(x, xp, fp, slope, out):
    """``xp``, ``fp``, ``slope``: from ``table``."""
    for b in prange((x.shape[0] + BLOCK - 1) // BLOCK):
        v, o = x[b * BLOCK : (b + 1) * BLOCK], out[b * BLOCK : (b + 1) * BLOCK]
        at = np.empty(v.shape[0], np.int32)
        search(xp, v, at)
        for i in range(v.shape[0]):
            j = at[i]
            o[i] = fp[j] + slope[j] * (max(v[i], xp[0]) - xp[j])


def interp(x, xp, fp) -> np.ndarray:
    """``np.interp``, much faster and in single precision for pictures (two axes or more); curves and single values go there."""
    if np.ndim(x) < 2:
        return np.interp(x, xp, fp)
    xs, fs, slope = table(xp, fp)
    flat = np.ascontiguousarray(x, dtype=F).reshape(-1)
    out = np.empty(flat.size, F)
    _interp(flat, xs, fs, slope, out)
    return out.reshape(np.shape(x))


def table(xp, fp) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For the search in ``_interp``: the places, filled up to a power of two, the values there and the slopes after them."""
    n = len(xp)
    full = 1 << max(1, (n - 1).bit_length())
    xs, fs, slope = np.full(full, BEYOND, F), np.zeros(full, F), np.zeros(full, F)
    xs[:n], fs[:n] = xp, fp
    dx = np.diff(np.asarray(xp, np.float64))
    slope[: n - 1] = np.divide(np.diff(np.asarray(fp, np.float64)), dx, out=np.zeros(n - 1), where=dx > 0)
    return xs, fs, slope
