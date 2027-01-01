"""Small image operations shared by the renderers (numpy + Pillow)."""

from __future__ import annotations

import math

import numpy as np
from numba import njit, prange
from PIL import Image

from .. import parallel

MAX_DIRECT_SIGMA = 48.0  # px; wider blurs work on a reduced image


def gaussian_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian blur of an H×W or H×W×C image, σ in pixels, edges repeated, cut off at 3σ."""
    if sigma <= 0.05:
        return img
    if img.ndim == 3:
        return np.stack([gaussian_blur(img[..., c], sigma) for c in range(img.shape[2])], axis=-1)
    src = np.ascontiguousarray(img, dtype=np.float32)
    if sigma > MAX_DIRECT_SIGMA:
        return _wide_blur(src, sigma)
    return _direct_blur(src, sigma)


def _direct_blur(src: np.ndarray, sigma: float) -> np.ndarray:
    r = max(1, int(3 * sigma + 0.5))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k = (k / k.sum()).astype(np.float32)
    tmp, out = np.empty_like(src), np.empty_like(src)
    _blur_columns(src, k, tmp)
    _blur_rows(tmp, k, out)
    return out


def _wide_blur(src: np.ndarray, sigma: float) -> np.ndarray:
    """Average blocks of s × s pixels, blur those, and interpolate back.

    With s = σ/16 the blocks are far finer than the blur.  Averaging and linear
    interpolation add s²/12 + s²/6 to its variance, which is taken off first.
    """
    s = int(sigma // 16)
    pad = math.ceil(3 * sigma / s) + 1  # blocks beyond the edge, so that it is repeated pixel by pixel as in a direct blur
    small = _block_mean(src, s, pad)
    small = _direct_blur(small, math.sqrt(sigma * sigma - s * s / 4.0) / s)
    out = np.empty_like(src)
    _enlarge(small, s, pad, out)
    return out


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=True)
def _blur_columns(src, k, out):
    h, w = src.shape
    r = len(k) // 2
    for y in prange(h):
        acc = np.zeros(w, np.float32)
        for i in range(len(k)):
            row = src[min(max(y + i - r, 0), h - 1)]
            kv = k[i]
            for x in range(w):
                acc[x] += kv * row[x]
        out[y] = acc


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=True)
def _blur_rows(src, k, out):
    h, w = src.shape
    r = len(k) // 2
    for y in prange(h):
        line = np.empty(w + 2 * r, np.float32)
        line[:r] = src[y, 0]
        line[r : r + w] = src[y]
        line[r + w :] = src[y, w - 1]
        acc = np.zeros(w, np.float32)
        for i in range(len(k)):
            kv = k[i]
            for x in range(w):
                acc[x] += kv * line[x + i]
        out[y] = acc


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _block_mean(src, s, pad):
    h, w = src.shape
    bh, bw = (h + s - 1) // s + 2 * pad, (w + s - 1) // s + 2 * pad
    out = np.empty((bh, bw), np.float32)
    for i in prange(bh):
        for j in range(bw):
            t = 0.0
            for y in range((i - pad) * s, (i - pad + 1) * s):
                for x in range((j - pad) * s, (j - pad + 1) * s):
                    t += src[min(max(y, 0), h - 1), min(max(x, 0), w - 1)]
            out[i, j] = t / (s * s)
    return out


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _enlarge(small, s, pad, out):
    h, w = out.shape
    for y in prange(h):
        fy = (y + 0.5) / s - 0.5 + pad
        i = int(fy)
        a = fy - i
        for x in range(w):
            fx = (x + 0.5) / s - 0.5 + pad
            j = int(fx)
            b = fx - j
            out[y, x] = (1 - a) * ((1 - b) * small[i, j] + b * small[i, j + 1]) + a * ((1 - b) * small[i + 1, j] + b * small[i + 1, j + 1])


@njit(cache=True)
def _cubic(n, size, scale):
    """Per output pixel: the source pixel before it, and the Catmull-Rom weights of the four around it."""
    first, weights = np.empty(size, np.int64), np.empty((size, 4), np.float32)
    for i in range(size):
        x = (i + 0.5) / scale - 0.5
        k = math.floor(x)
        t = x - k
        first[i] = k
        weights[i, 0] = ((2.0 - t) * t - 1.0) * t / 2
        weights[i, 1] = ((3.0 * t - 5.0) * t * t + 2.0) / 2
        weights[i, 2] = ((4.0 - 3.0 * t) * t + 1.0) * t / 2
        weights[i, 3] = (t - 1.0) * t * t / 2
    return first, weights


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _enlarge_smooth(src, nh, nw):
    h, w, n = src.shape
    out = np.empty((nh, nw, n), np.float32)
    ys, wy = _cubic(h, nh, nh / h)
    xs, wx = _cubic(w, nw, nw / w)
    for y in prange(nh):
        rows = np.empty((4, w, n), np.float32)
        for i in range(4):
            rows[i] = src[min(max(ys[y] + i - 1, 0), h - 1)]
        line, low, high = np.empty((w, n), np.float32), np.empty((w, n), np.float32), np.empty((w, n), np.float32)
        for x in range(w):
            for c in range(n):
                a, b = rows[1, x, c], rows[2, x, c]
                line[x, c] = wy[y, 0] * rows[0, x, c] + wy[y, 1] * a + wy[y, 2] * b + wy[y, 3] * rows[3, x, c]
                low[x, c], high[x, c] = min(a, b), max(a, b)
        for x in range(nw):
            k = xs[x]
            i0, i1, i2, i3 = max(k - 1, 0), max(k, 0), min(k + 1, w - 1), min(k + 2, w - 1)
            for c in range(n):
                v = wx[x, 0] * line[i0, c] + wx[x, 1] * line[i1, c] + wx[x, 2] * line[i2, c] + wx[x, 3] * line[i3, c]
                out[y, x, c] = min(max(v, min(low[i1, c], low[i2, c])), max(high[i1, c], high[i2, c]))
    return out


def resize(img: np.ndarray, scale: float) -> np.ndarray:
    """Smaller: the mean over each new pixel's area.  Larger: cubic, but never outside the four pixels around a point.

    Otherwise the light would fall below zero beside a highlight, and film would show that as a black edge.
    """
    if abs(scale - 1.0) < 1e-6:
        return img
    h, w = img.shape[:2]
    nh, nw = max(1, round(h * scale)), max(1, round(w * scale))
    if img.ndim == 2:
        if img.dtype == bool:
            return np.asarray(Image.fromarray(img.astype(np.uint8) * 255).resize((nw, nh), Image.NEAREST)) > 127
        if scale > 1.0:
            return _enlarge_smooth(np.ascontiguousarray(img[..., None], np.float32), nh, nw)[..., 0]
        return np.asarray(Image.fromarray(img.astype(np.float32)).resize((nw, nh), Image.BOX))
    if scale > 1.0:
        return _enlarge_smooth(np.ascontiguousarray(img, np.float32), nh, nw)
    out = np.empty((nh, nw, img.shape[2]), np.float32)

    def channel(c):
        out[..., c] = np.asarray(Image.fromarray(np.ascontiguousarray(img[..., c], dtype=np.float32)).resize((nw, nh), Image.BOX))

    parallel.each(channel, range(img.shape[2]))
    return out


__all__ = ["gaussian_blur", "resize"]
