"""Sensor-noise reduction before the film sees the image (§3.7).

The grain simulation re-samples photon shot noise at the film's scale, so the
sensor's own noise would be counted twice.  ``denoise_strength`` blends from
the RAW as captured (0) to fully denoised (1).

Method: a self-guided filter (He et al., "Guided Image Filtering", 2010) on
the square root of the linear signal.  The square root roughly stabilises
shot-noise variance.  Luminance guides all channels, which keeps edges.  The
regularisation follows a noise estimate taken from the image (median absolute
deviation of a Laplacian).
"""

from __future__ import annotations

import numpy as np
from numba import njit

from .. import parallel


@njit(cache=True, nogil=True)
def _box(img: np.ndarray, r: int) -> np.ndarray:
    """Mean over a (2r+1)² window, edges handled by reflection."""
    h, w = img.shape
    out = np.empty((h, w), np.float32)
    line = np.empty(w + 2 * r)  # sums down the columns
    total = np.empty(w)
    for y in range(h):
        line[:] = 0.0
        for d in range(y - r, y + r + 1):
            row = img[abs(d) if d < h else 2 * (h - 1) - d]
            for x in range(w):
                line[x + r] += row[x]
        for d in range(r):
            line[d], line[w + 2 * r - 1 - d] = line[2 * r - d], line[w - 1 + d]
        total[:] = 0.0
        for d in range(2 * r + 1):
            for x in range(w):
                total[x] += line[x + d]
        for x in range(w):
            out[y, x] = total[x] / (2 * r + 1) ** 2
    return out


def noise_sigma(v: np.ndarray) -> float:
    """Robust σ of white noise in a 2-D image (MAD of a 3×3 Laplacian)."""
    if min(v.shape[:2]) < 3:
        return 0.0
    lap = v[1:-1, 1:-1] * 4 - v[:-2, 1:-1] - v[2:, 1:-1] - v[1:-1, :-2] - v[1:-1, 2:]
    return float(np.median(np.abs(lap - np.median(lap))) * 1.4826 / np.sqrt(20.0))


def denoise(lin: np.ndarray, strength: float, radius: int = 2) -> np.ndarray:
    if strength <= 0 or min(lin.shape[:2]) < 2 * radius + 2:
        return lin
    h = lin.shape[0]
    guide = np.empty(lin.shape[:2], np.float32)

    def look(s):
        guide[s] = _root(lin[s]).mean(axis=-1)

    parallel.strips(look, h, lin.size)
    sigma = noise_sigma(guide)
    if sigma <= 0:
        return lin
    out = np.empty(lin.shape, np.float32)

    def piece(s):
        a, b = max(s.start - 2 * radius, 0), s.stop + 2 * radius  # the filter looks 2 radii far
        filtered = _filter(_root(lin[a:b]), guide[a:b], (2.0 * sigma) ** 2, radius)[s.start - a :][: s.stop - s.start]
        out[s] = lin[s] * (1.0 - strength) + filtered * strength

    parallel.strips(piece, h, lin.size)
    return out


def _root(lin: np.ndarray) -> np.ndarray:
    return np.sqrt(np.maximum(lin, 0.0)).astype(np.float32)


def _filter(sq: np.ndarray, guide: np.ndarray, eps: float, radius: int) -> np.ndarray:
    mean_i = _box(guide, radius)
    var_i = _box(guide * guide, radius) - mean_i * mean_i
    out = np.empty_like(sq)
    for c in range(sq.shape[-1]):
        p = sq[..., c]
        mean_p = _box(p, radius)
        cov = _box(guide * p, radius) - mean_i * mean_p
        a = cov / (var_i + eps)
        b = mean_p - a * mean_i
        out[..., c] = _box(a, radius) * guide + _box(b, radius)
    return np.maximum(out, 0.0) ** 2
