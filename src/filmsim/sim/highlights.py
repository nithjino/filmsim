"""Clipped-highlight reconstruction, before the film sees the image.

Works in the space the sensor clipped in (camera RGB for RAWs), where each
channel has a known clipping level.  In a clipped pixel:

* the **colour** (channel ratios) is filled in smoothly from the unclipped
  pixels around the area;
* the **brightness** comes from the channels that did not clip, divided by
  those ratios.  Where every channel clipped, ``inpaint`` stays at the lowest
  brightness that explains the clipping.  ``extend`` also continues the
  brightness slope measured at the edge of the area inwards, levelling off at
  ``MAX_EXTEND_EV``.

Unclipped channels are never changed, and nothing gets darker.
``extend`` invents brightness: it is a plausible guess, not data.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
from numba import njit

from .. import parallel

CLIP_FRACTION = 0.98  # of a channel's clipping level
COLOUR_RING_PX = 16
SLOPE_RING_PX = 6
MAX_EXTEND_EV = 2.0


def _half(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    a = np.pad(a, [(0, h % 2), (0, w % 2)] + [(0, 0)] * (a.ndim - 2))
    return a[::2, ::2] + a[1::2, ::2] + a[::2, 1::2] + a[1::2, 1::2]


def _double(a: np.ndarray, h: int, w: int) -> np.ndarray:
    """Bilinear 2× upsampling to (h, w), pixel centres aligned."""
    for axis, n in ((0, h), (1, w)):
        i, j, t = _between(np.arange(n), a.shape[axis])
        t = t.reshape([-1 if k == axis else 1 for k in range(a.ndim)])
        a = np.take(a, i, axis) * (1 - t) + np.take(a, j, axis) * t
    return a


def _between(at: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The two of ``n`` pixels that pixel ``at`` of a picture twice the size is between, and how far along."""
    x = np.clip((at - 0.5) / 2.0, 0, n - 1)
    i = np.floor(x).astype(int)
    return i, np.minimum(i + 1, n - 1), (x - i).astype(np.float32)


def fill(rows: Callable, h: int, w: int, channels: int, at: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    """Values for the pixels ``at``, smoothly from the pixels around them (pull-push pyramid).

    ``rows(s)`` gives the values, H×W×C, and the weights, H×W, of a slice of the h×w picture.
    The pixels ``at`` have weight 0, so only half the size and below is ever needed whole.
    """
    half_v, half_w = (np.empty(((h + 1) // 2, (w + 1) // 2, c), np.float32) for c in (channels, 1))

    def halve(s):
        v, weight = rows(slice(2 * s.start, min(2 * s.stop, h)))
        weight = weight.astype(np.float32)[..., None]
        half_v[s], half_w[s] = _lower(v.astype(np.float32) * weight, weight)

    parallel.strips(halve, half_v.shape[0], h * w * channels)
    small = _pyramid(half_v, half_w)
    i, j, t = _between(at[0], small.shape[0])
    k, m, u = _between(at[1], small.shape[1])
    t, u = t[:, None], u[:, None]
    return (small[i, k] * (1 - t) + small[j, k] * t) * (1 - u) + (small[i, m] * (1 - t) + small[j, m] * t) * u


def _lower(vw: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Weighted values and weights at half the size."""
    cw = _half(w)
    k = 1.0 / np.maximum(cw, 1.0)
    return _half(vw) * k, cw * k


def _pyramid(vw: np.ndarray, w: np.ndarray) -> np.ndarray:
    val = vw / np.maximum(w, 1e-9)
    h, wd = w.shape[:2]
    if max(h, wd) <= 1:
        return val
    a = np.minimum(w, 1.0)
    return val * a + _double(_pyramid(*_lower(vw, w)), h, wd) * (1.0 - a)

@njit(cache=True)
def distance(inside: np.ndarray) -> np.ndarray:
    """Approximate Euclidean distance (px) from each True pixel to the nearest False one."""
    h, w = inside.shape
    big = np.float32(1e6)
    dg = np.float32(math.sqrt(2.0))
    one = np.float32(1.0)
    d = np.empty((h, w), np.float32)
    for y in range(h):
        for x in range(w):
            v = big if inside[y, x] else np.float32(0)
            if v > 0:
                if x > 0:
                    v = min(v, d[y, x - 1] + one)
                if y > 0:
                    v = min(v, d[y - 1, x] + one)
                    if x > 0:
                        v = min(v, d[y - 1, x - 1] + dg)
                    if x < w - 1:
                        v = min(v, d[y - 1, x + 1] + dg)
            d[y, x] = v
    for y in range(h - 1, -1, -1):
        for x in range(w - 1, -1, -1):
            v = d[y, x]
            if v > 0:
                if x < w - 1:
                    v = min(v, d[y, x + 1] + one)
                if y < h - 1:
                    v = min(v, d[y + 1, x] + one)
                    if x < w - 1:
                        v = min(v, d[y + 1, x + 1] + dg)
                    if x > 0:
                        v = min(v, d[y + 1, x - 1] + dg)
            d[y, x] = v
    return d


def reconstruct(rgb: np.ndarray, levels, mode: str) -> np.ndarray:
    """``rgb`` linear H×W×3; ``levels``: the value each channel clips at."""
    if mode == "none":
        return rgb
    h, w = rgb.shape[:2]
    white = CLIP_FRACTION * np.asarray(levels, np.float32)
    clipped, solid = np.empty((h, w), bool), np.empty((h, w), bool)

    def look(s):
        sat = rgb[s] >= white
        clipped[s], solid[s] = sat.any(axis=-1), sat.all(axis=-1)

    parallel.strips(look, h, rgb.size)
    if not clipped.any() or clipped.all():
        return rgb
    outside = distance(~clipped)

    def mean(s):
        return np.maximum(rgb[s].mean(axis=-1), 1e-6)

    def around(s):
        # skip the pixels touching the area: they average clipped and unclipped photosites
        ring = (outside[s] > 1.5) & (outside[s] <= COLOUR_RING_PX)
        m = mean(s)
        # weight by brightness: the light around the area, not the branches in front of it
        return np.maximum(rgb[s], 0.0) / m[..., None], ring * np.minimum(m, 1.0) ** 4

    # from here on, lists of the clipped pixels
    at = np.nonzero(clipped)
    colour = np.maximum(fill(around, h, w, 3, at), 0.02)
    px = rgb[at]
    sat, whole = px >= white, solid[at]
    # brightness by each channel: the unclipped ones measure it, the clipped ones
    # only bound it from below (applied per channel at the end)
    by_channel = px / colour
    n = np.maximum((~sat).sum(axis=-1), 1)
    level = np.where(whole, by_channel.max(axis=-1), (by_channel * ~sat).sum(axis=-1) / n)
    if mode == "extend" and whole.any():
        edge = distance(~solid)
        log_l = np.empty((h, w), np.float32)

        def log_mean(s):
            log_l[s] = np.log2(mean(s))

        parallel.strips(log_mean, h, rgb.size)
        log_l[at] = np.log2(np.maximum(level, 1e-6))

        def near(s):
            # the first ring's differences would straddle the clipped plateau
            return (edge[s] > 1.5) & (edge[s] <= SLOPE_RING_PX + 1.5)

        def rising(s):
            a = max(s.start - 1, 0)  # a gradient needs the rows beside it
            ly, lx = np.gradient(log_l[a : s.stop + 1])
            ey, ex = np.gradient(edge[a : s.stop + 1])
            slope = np.maximum(-(ly * ey + lx * ex), 0.0)  # rise towards the area, stops per px
            return slope[s.start - a :][: s.stop - s.start, :, None], near(s)

        if near(slice(None)).any():
            deep = np.nonzero(solid)
            g = fill(rising, h, w, 1, deep)[:, 0]
            level[whole] *= 2.0 ** (MAX_EXTEND_EV * (1.0 - np.exp(-g * distance(solid)[deep] / MAX_EXTEND_EV)))
    out = rgb.astype(np.float32)
    out[at] = np.where(sat, np.maximum(colour * level[:, None], px), px)
    return out
