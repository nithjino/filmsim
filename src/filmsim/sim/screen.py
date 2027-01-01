"""Colour screen plates (Autochrome): a mosaic of coloured grains in front of a B&W emulsion.

The light passes a coloured grain on its way to the emulsion, so what is developed behind it says how much
light of that colour there was.  The plate is reversed into a positive, and seen through the same
mosaic: each grain then lets its own colour through, as much as there was in the scene.  The eye mixes them.

**What a pixel shows.**  For grain colour c with a transmittance F_c(λ), the emulsion behind it is an ordinary
B&W film with F_c as a filter in front (``behind``).  Its transmittance T_c is worked out for the whole
picture as for any other film, once per colour.  A pixel of which grains of colour c cover the share a_c shows

    Σ a_c · T_c · (colour of light through F_c)

which holds whether a pixel covers a hundred grains or a tenth of one.  What it takes for granted is that the scene
is even across one pixel, and that no light spreads behind the mosaic from one grain to the next.

**The mosaic** (``cover``).  The grains are discs, one layer deep, with random places and colours.  Where they
would overlap they meet in a straight line, as they do under a press, and what none of them covers is black.
Every grain's place, size and colour are hashed from its number and the seed, so the mosaic is the same
at every scale and in every tile.  Pixels are sampled at points closer together than the grains.

**White** is the clear plate as the eye sees it, on the same light box as a slide (``positive.py``), with
the eye adapted to it.  A real plate lets less than a tenth of the light through and needs a strong lamp.

TODO(physics): developer that runs out behind one grain doesn't affect its neighbours, only its own colour.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

import numpy as np
from numba import njit, prange

from .. import parallel, spectral
from ..fast import MATH
from ..schema.models import ColourScreen, Stock
from ..settings import SpectralGrid, spectral_grid
from . import colour
from .positive import BRADFORD, LIGHT_BOX_K
from .rng import key, normal, uniform

JITTER = 0.25  # how far a grain lies from its place in an even pattern, at most, as a share of the distance between grains
REACH = 1.05  # largest radius, as a share of that distance: the search looks no further
STREAM = 7001  # keeps these random numbers apart from the emulsion's
SAMPLE = 0.36  # distance between sample points, as a share of the distance between grains
AT_LEAST = 3  # sample points along each side of a pixel


def transmittances(screen: ColourScreen, grid: SpectralGrid, roots: Sequence[Path] = ()) -> np.ndarray:
    """Colours × wavelengths."""
    return np.stack([np.clip(spectral.evaluate(e.transmittance.model_dump(by_alias=True), grid, roots), 0.0, 1.0) for e in screen.elements])


def shares(screen: ColourScreen) -> np.ndarray:
    s = np.array([e.share for e in screen.elements], float)
    return s / s.sum()


def average(screen: ColourScreen, grid: SpectralGrid, roots: Sequence[Path] = ()) -> np.ndarray:
    """What the coloured grains let through together: the light that the emulsion gets on average."""
    return shares(screen) @ transmittances(screen, grid, roots)


def behind(stock: Stock) -> list[Stock]:
    """Per grain colour, the film as it is behind those grains."""
    return [stock.model_copy(update={"screen": stock.screen.model_copy(update={"elements": [e]})}) for e in stock.screen.elements]


def colours(screen: ColourScreen, roots: Sequence[Path] = ()) -> np.ndarray:
    """Per grain colour, the light it adds as linear sRGB where it covers everything.  The clear mosaic, its black not counted, is (1, 1, 1)."""
    grid = spectral_grid()
    xyz = transmittances(screen, grid, roots) @ (colour.cmf(grid) * colour.daylight(LIGHT_BOX_K, grid)).T
    white = (colour.cmf(grid) * colour.illuminant(grid)).sum(axis=1)
    cones = xyz @ BRADFORD.T
    seen = cones / np.maximum(shares(screen) @ cones, 1e-12) * (BRADFORD @ white)
    return seen @ np.linalg.inv(BRADFORD).T @ np.linalg.inv(colour.rgb_to_xyz_matrix(white)).T


@njit(cache=True, inline="always")
def _grain(kx, ky, seed, dx, dy, jitter, radius, sigma, largest, upto):
    """(x, y, radius squared, colour) of one grain."""
    k = key(seed, STREAM, kx, ky)
    x = (kx + 0.5 + 0.5 * (ky & 1)) * dx + (2.0 * uniform(k, 0) - 1.0) * jitter
    y = (ky + 0.5) * dy + (2.0 * uniform(k, 1) - 1.0) * jitter
    r = min(max(radius * (1.0 + sigma * normal(k, 1)), 0.0), largest)
    u = uniform(k, 4)
    c = 0
    while c < len(upto) - 1 and u >= upto[c]:
        c += 1
    return x, y, r * r, c


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=MATH, error_model="numpy")
def _add_up(h, w, px, x0, y0, seed, pitch, radius, sigma, upto, n, light, seen, out):
    """out[y, x] = Σ over the colours: share of the pixel × its light × how it is seen."""
    dx, dy = pitch * math.sqrt(2.0 / math.sqrt(3.0)), pitch * math.sqrt(math.sqrt(3.0) / 2.0)
    jitter, largest, step = JITTER * pitch, REACH * pitch, px / n
    kx0 = int(math.floor(x0 * px / dx)) - 2
    cells = int(math.ceil(w * px / dx)) + 5
    m, channels = len(upto), seen.shape[1]
    for y in prange(h):
        first = int(math.floor((y0 + y) * px / dy)) - 1
        rows = int(math.floor((y0 + y + 1) * px / dy)) + 2 - first
        gx, gy, g2 = np.empty((rows, cells), np.float32), np.empty((rows, cells), np.float32), np.empty((rows, cells), np.float32)
        gc = np.empty((rows, cells), np.int32)
        ax, ay = x0 * px, (y0 + y) * px  # single precision is enough within a row
        for r in range(rows):
            for i in range(cells):
                a, b, c, e = _grain(kx0 + i, first + r, seed, dx, dy, jitter, radius, sigma, largest, upto)
                gx[r, i], gy[r, i], g2[r, i], gc[r, i] = a - ax, b - ay, c, e
        hits = np.zeros((w, m), np.int32)
        for j in range(n):
            py = np.float32((j + 0.5) * step)
            row = int(math.floor(((y0 + y) * px + py) / dy))
            for x in range(w):
                for i in range(n):
                    qx = np.float32((x + (i + 0.5) / n) * px)
                    best, who = np.float32(0.0), -1
                    for ky in range(row - 1, row + 2):
                        r = min(max(ky - first, 0), rows - 1)
                        near = int(math.floor((ax + qx) / dx - 0.5 * (ky & 1))) - kx0
                        for q in range(near - 1, near + 2):
                            ex, ey = qx - gx[r, q], py - gy[r, q]
                            d = ex * ex + ey * ey - g2[r, q]
                            if d < best:
                                best, who = d, gc[r, q]
                    if who >= 0:
                        hits[x, who] += 1
        for x in range(w):
            for c in range(channels):
                v = 0.0
                for e in range(m):
                    v += hits[x, e] * light[e, y, x] * seen[e, c]
                out[y, x, c] = v / (n * n)


def _numbers(screen: ColourScreen) -> tuple:
    return 1000.0 / math.sqrt(screen.per_mm2), screen.grain_um / 2.0, screen.grain_sigma, np.cumsum(shares(screen))


def cover(screen: ColourScreen, h: int, w: int, px_um: float, origin_px: tuple[int, int], seed: int) -> np.ndarray:
    """H×W×colours: the share of each pixel that grains of each colour cover.  The rest is black."""
    n = len(screen.elements)
    return look(screen, np.ones((n, h, w), np.float32), np.eye(n), px_um, origin_px, seed)


def look(screen: ColourScreen, light: np.ndarray, seen: np.ndarray, px_um: float, origin_px: tuple[int, int], seed: int) -> np.ndarray:
    """``light``: colours × H × W, how much the emulsion lets through behind each.  ``seen``: colours × channels.  → H×W×channels."""
    pitch, radius, sigma, upto = _numbers(screen)
    n = max(AT_LEAST, math.ceil(px_um / (SAMPLE * pitch)))
    out = np.empty((*light.shape[1:], seen.shape[1]), np.float32)
    _add_up(*light.shape[1:], px_um, *origin_px, seed, pitch, radius, sigma, upto, n, light, np.asarray(seen, np.float64), out)
    return out


@lru_cache(maxsize=16)
def _open(pitch: float, radius: float, sigma: float) -> float:
    h = w = 256
    out = np.empty((h, w, 1), np.float32)
    _add_up(h, w, pitch, 0, 0, 1, pitch, radius, sigma, np.ones(1), 12, np.ones((1, h, w), np.float32), np.ones((1, 1)), out)
    return float(out.mean(dtype=np.float64))


def open_share(screen: ColourScreen) -> float:
    """The share of the plate that is not black."""
    return _open(*_numbers(screen)[:3])
