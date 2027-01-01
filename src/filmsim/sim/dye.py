"""Dye images: clouds, masking couplers and the scanner's spectral channels (Phase 3).

A colour layer's silver is bleached out after development.  What stays is the
dye that formed around each developed grain.

* **Amount.**  A developed grain of silver area ``c·s`` leaves the dye amount
  ``c·s / ln 10`` (density × µm², at the peak of the dye's spectral density).
  Amounts add, so a layer's mean amount is ``q = Λ / ln 10``, and ``c`` is set
  so that full development gives ``max_density``.  Dye doesn't hide dye, so
  there is none of the opaque-grain overlap that silver has.
* **Clouds.**  The dye fills a hard-edged disc of area ``π R² + c·s``, with R
  the layer's ``cloud_radius_um``.  Monte Carlo draws every cloud.  The
  analytic preview gets the same result statistically (``cloud_kernels``): each
  pixel's dye is spread over the disc, and the grain noise has the exact
  variance and pixel-to-pixel covariance of overlapping discs.  Both kernels
  come from the disc's geometry; no softening is added for its own sake.
* **Masking coupler.**  Unreacted coupler is coloured, and it is used up as dye
  forms: its density is ``density · (1 − q / max_density)``.
* **Channels.**  Density adds up per wavelength.  Each scanner channel then
  averages *transmittance* over its band.

**Light between the clouds.**  A pixel's transmittance is the mean over its area, and
clouds leave thinner and denser spots inside it.  For randomly placed clouds
that each add the density δ where they lie, the mean transmittance of a
layer with mean amount q is ``10^−(q·(1 − e^(−δ′))/δ′)`` with δ′ = δ·ln 10 at that
wavelength.  Used with ``optics.light_path``; without it the pixel's mean amount
goes through the exponential (δ = 0), as before.  Clumps are left out.

TODO(physics): the scanner bands are plausible narrow LED-like bands, not a
measured scanner.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, lru_cache

import numpy as np
from numba import njit, prange

from .. import parallel
from ..settings import SpectralGrid, spectral_grid
from .grain import LN10, _disc_overlap

SCANNER_BANDS = ((660.0, 30.0), (545.0, 30.0), (450.0, 30.0))  # R, G, B: (peak, FWHM) nm
BAND_REACH = 1.5  # × FWHM kept on each side of the peak


@cache
def _bands_cached(start: float, end: float, step: float) -> tuple[np.ndarray, np.ndarray]:
    wl = SpectralGrid(start, end, step).wavelengths
    sel, wts = [], []
    k = max(int((np.abs(wl - p) <= BAND_REACH * f).sum()) for p, f in SCANNER_BANDS)
    for p, f in SCANNER_BANDS:
        i = np.sort(np.argsort(np.abs(wl - p), kind="stable")[:k])
        w = np.exp(-4.0 * math.log(2.0) * ((wl[i] - p) / f) ** 2)
        sel.append(i)
        wts.append(w / w.sum())
    return np.array(sel), np.array(wts)


def scanner_bands(grid: SpectralGrid | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(grid indices, weights), both 3×K; weights sum to 1 per channel."""
    g = grid or spectral_grid()
    return _bands_cached(g.start_nm, g.end_nm, g.step_nm)


@dataclass
class DyeSpectra:
    """Spectral densities of one dye layer on the app grid."""

    dye: np.ndarray  # per unit amount
    mask: np.ndarray  # of the unreacted coupler, at full strength (0 without one)
    max_density: float


def channel_transmittance(amounts: list[np.ndarray], spectra: list[DyeSpectra], fixed: np.ndarray,
                          in_cloud: list[Callable] | None = None) -> np.ndarray:
    """Scanner RGB transmittance (…×3) for per-layer dye amounts.

    ``fixed`` is the density of everything that doesn't change with exposure
    (base, retained filters), on the grid.  ``in_cloud``: per layer, amount → the amount
    that one cloud adds where it lies (None: dye spread evenly in the pixel).
    """
    idx, wts = scanner_bands()
    weights = np.zeros((3, len(fixed)))
    np.put_along_axis(weights, idx, wts, axis=1)
    return light_through(amounts, spectra, fixed, weights, in_cloud)


STEPS = 512  # table entries per unit of dye amount: linear steps are then within 3e-6 of the light
FEW = 4096  # values, on a curve and not in a picture; fewer are worked out directly


def light_through(amounts: list[np.ndarray], spectra: list[DyeSpectra], fixed: np.ndarray, weights: np.ndarray,
                  in_cloud: list[Callable] | None = None) -> np.ndarray:
    """Σ_λ weights(c, λ) · T(λ) of the dye layers and ``fixed``: …×C.

    A layer's transmittance at each wavelength depends on its dye amount alone, so it comes from a table,
    and the layers' values are multiplied.  The tables only go below 0 when asked to, by the solver in ``positive.py``.
    """
    k, lit = _seen(fixed, weights)
    clouds = in_cloud or [None] * len(amounts)
    shape = np.shape(amounts[0])
    if len(shape) < 2 and np.size(amounts[0]) < FEW:  # pictures always use the tables, so that a small tile gets what the whole gets
        t = np.ones(())
        for a, s, cloud in zip(amounts, spectra, clouds, strict=True):
            t = t * _layer_light(np.asarray(a, np.float64).reshape(-1), s.dye[k], s.mask[k], s.max_density, cloud)
        return (t @ lit.T).astype(np.float32).reshape(*shape, len(weights))
    q = np.stack([np.asarray(a, np.float32).reshape(-1) for a in amounts])
    lt = light_tables(spectra, fixed, weights, in_cloud, [(float(a.min()), float(a.max())) for a in q])
    out = np.empty((q.shape[1], len(weights)), np.float32)
    if len(lt.tables) == 3 and len(lt.lit) == 3:
        _multiply_three(q, *(t.reshape(-1) for t in lt.tables), np.array([len(t) for t in lt.tables]), lt.per_unit, lt.first, lt.lit, out)
    else:
        _multiply(q, tuple(lt.tables), lt.per_unit, lt.first, lt.lit, out)
    return out.reshape(*shape, len(weights))


def _seen(fixed: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(the wavelengths that count, ``weights`` there behind ``fixed``)."""
    size = np.abs(weights).max(axis=0)
    k = np.flatnonzero(size > 1e-7 * size.max())
    return k, weights[:, k] * 10.0 ** -fixed[k]


@dataclass
class LightTables:
    tables: list[np.ndarray]  # per layer: dye amount × wavelength → transmittance
    per_unit: np.ndarray  # entries per unit of dye amount
    first: np.ndarray  # number of the first entry, 0 for no dye
    lit: np.ndarray  # channel × wavelength


def light_tables(spectra: list[DyeSpectra], fixed: np.ndarray, weights: np.ndarray, in_cloud: list[Callable] | None,
                 spans: list[tuple[float, float]]) -> LightTables:
    """For ``light_through``, with amounts in ``spans``."""
    k, lit = _seen(fixed, weights)
    tables, per_unit, first = [], [], []
    for (least, most), s, cloud in zip(spans, spectra, in_cloud or [None] * len(spectra), strict=True):
        full = max(s.max_density, 1e-6)
        n = max(math.ceil(full * STEPS), 1)  # full development, where the mask is used up, falls on an entry
        top = 1
        while top * full <= most:
            top *= 2
        below = 0
        while below * full < -least:
            below = max(2 * below, 1)
        nodes = np.arange(-below * n, top * n + 2) * (full / n)
        tables.append(_table(s.dye[k].tobytes(), s.mask[k].tobytes(), s.max_density, full / n, -below * n, nodes.size,
                             None if cloud is None else np.asarray(cloud(nodes), np.float64).tobytes()))
        per_unit.append(n / full)
        first.append(-below * n)
    wide = np.zeros((len(lit), _padded(len(k))), np.float32)
    wide[:, : len(k)] = lit
    return LightTables(tables, np.array(per_unit, np.float32), np.array(first, np.float32), wide)


def _layer_light(a: np.ndarray, dye: np.ndarray, mask: np.ndarray, max_density: float, cloud: Callable | None) -> np.ndarray:
    """N×K transmittance of one layer for N dye amounts."""
    a = a[:, None]
    d = a * dye * LN10
    if cloud is not None:
        x = np.clip(np.asarray(cloud(a[:, 0]), np.float64)[:, None] * dye * LN10, 0.0, 3.0)
        # (1 − e^−x) / x
        d = d * np.where(x < 1e-6, 1.0, -np.expm1(-x) / np.maximum(x, 1e-6))
    return np.exp(-d - np.maximum(0.0, 1.0 - a / max(max_density, 1e-6)) * mask * LN10)


@lru_cache(maxsize=48)
def _table(dye: bytes, mask: bytes, max_density: float, step: float, first: int, n: int, cloud: bytes | None) -> np.ndarray:
    inside = None if cloud is None else (lambda _: np.frombuffer(cloud))
    light = _layer_light(np.arange(first, first + n) * step, np.frombuffer(dye), np.frombuffer(mask), max_density, inside)
    out = np.zeros((n, _padded(light.shape[1])), np.float32)
    out[:, : light.shape[1]] = light
    return out


def _padded(wavelengths: int) -> int:
    """Room for whole groups of 16, which the processor multiplies at once.  What is added gives no light."""
    return -(-wavelengths // 16) * 16


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=True, error_model="numpy")
def _multiply_three(q, ta, tb, tc, entries, per_unit, first, lit, out):
    """``_multiply`` for the usual three dyes and three channels, in one loop."""
    n, nk = q.shape[1], lit.shape[1]
    r, g, b = lit[0], lit[1], lit[2]
    zero = np.float32(0.0)
    block = 1024
    for part in prange((n + block - 1) // block):
        for i in range(part * block, min((part + 1) * block, n)):
            xa = max(q[0, i] * per_unit[0] - first[0], zero)
            xb = max(q[1, i] * per_unit[1] - first[1], zero)
            xc = max(q[2, i] * per_unit[2] - first[2], zero)
            ja, jb, jc = min(int(xa), entries[0] - 2), min(int(xb), entries[1] - 2), min(int(xc), entries[2] - 2)
            fa, fb, fc = xa - np.float32(ja), xb - np.float32(jb), xc - np.float32(jc)
            a, d, c = ta[ja * nk : (ja + 2) * nk], tb[jb * nk : (jb + 2) * nk], tc[jc * nk : (jc + 2) * nk]
            s0 = s1 = s2 = zero
            for k in range(nk):
                t = (a[k] + fa * (a[k + nk] - a[k])) * (d[k] + fb * (d[k + nk] - d[k])) * (c[k] + fc * (c[k + nk] - c[k]))
                s0 += r[k] * t
                s1 += g[k] * t
                s2 += b[k] * t
            out[i, 0], out[i, 1], out[i, 2] = s0, s1, s2


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=True, error_model="numpy")
def _multiply(q, tables, per_unit, first, lit, out):
    nl, n = q.shape
    nc, nk = lit.shape
    block = 1024
    for b in prange((n + block - 1) // block):
        t = np.empty(nk, np.float32)
        for i in range(b * block, min((b + 1) * block, n)):
            t[:] = 1.0
            for m in range(nl):
                tab = tables[m]
                x = max(q[m, i] * per_unit[m] - first[m], np.float32(0.0))
                j = min(int(x), tab.shape[0] - 2)
                f = x - np.float32(j)
                lo, hi = tab[j], tab[j + 1]
                for k in range(nk):
                    t[k] *= lo[k] + f * (hi[k] - lo[k])
            for c in range(nc):
                s = np.float32(0.0)
                for k in range(nk):
                    s += lit[c, k] * t[k]
                out[i, c] = s


def cloud_aperture(radius_um: float, side_um: float) -> float:
    """Var of a square pixel's mean amount ÷ its large-pixel (Selwyn) value.

    Shot noise of discs: 1 for clouds far smaller than the pixel, and
    ``side² / (π R²)`` when the pixel is far smaller than a cloud.
    """
    return _cloud_aperture(round(float(radius_um), 4), round(float(side_um), 6))


MIN_CLOUD_PX = 1.0 / 32.0  # clouds smaller than this (radius ÷ pixel) stay in their pixel
MAX_DIRECT_REACH = 8  # px; wider kernels are applied by FFT


def cloud_kernels(radius_um: float, px_um: float) -> tuple[np.ndarray, np.ndarray] | None:
    """(spread, noise) kernels of a dye cloud on the pixel grid, or None if it fits in a pixel.

    * ``spread`` (sums to 1): the share of a pixel's dye that lands in each
      neighbour, for grains uniform over the source pixel.
    * ``noise`` (squares sum to 1): turns independent pixel noise into noise
      with the covariance of disc shot noise averaged over square pixels.
    """
    return _cloud_kernels(round(radius_um / px_um, 3))


@cache
def _cloud_kernels(ratio: float) -> tuple[np.ndarray, np.ndarray] | None:
    if ratio < MIN_CLOUD_PX:
        return None
    s = 2 * max(1, min(16, math.ceil(6.0 / ratio)))  # sub-samples per pixel side (even)
    reach = math.ceil(2.0 * ratio) + 1  # px: two clouds in pixels further apart never overlap
    n = 2 * (2 * reach + 2)  # periodic working grid, px
    m = n * s
    x = (np.arange(m) + m // 2) % m - m // 2  # sub-sample coordinate, 0 at index 0
    # disc coverage of each sub-sample, area-averaged at its rim
    fine = (np.arange(8) + 0.5) / 8 - 0.5
    disc = np.zeros((m, m))
    r2 = (ratio * s) ** 2
    for a in fine:
        for b in fine:
            disc += (x[:, None] + a) ** 2 + (x[None, :] + b) ** 2 <= r2
    d = np.fft.fft2(disc / disc.sum()).real  # symmetric, so real
    k = np.fft.fftfreq(m) * m
    box = np.where(k == 0, 1.0, np.sin(np.pi * k / n) / np.where(k == 0, 1.0, s * np.sin(np.pi * k / m)))  # pixel average

    def fold(a: np.ndarray) -> np.ndarray:  # sampling at pixel centres
        return a.reshape(s, n, s, n).sum(axis=(0, 2))

    box2 = np.outer(box, box) ** 2
    power = fold(d * d * box2)
    base = (np.fft.fftfreq(n) * n).astype(int) % m
    root = np.sqrt(np.maximum(power, 0.0)) * np.where(d[np.ix_(base, base)] < 0, -1.0, 1.0)
    # the signed root keeps the kernel close to the disc itself, so it is compact
    i = np.arange(-reach, reach + 1) % n
    spread = np.maximum(np.fft.ifft2(fold(d * box2)).real[np.ix_(i, i)], 0.0)
    noise = np.fft.ifft2(root).real[np.ix_(i, i)]
    return spread / spread.sum(), noise / math.sqrt(float((noise**2).sum()))


def convolve(img: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Convolve an image already padded by the kernel's reach; returns the unpadded size."""
    r = kernel.shape[0] // 2
    h, w = img.shape[0] - 2 * r, img.shape[1] - 2 * r
    if r <= MAX_DIRECT_REACH:
        out = np.empty((h, w), np.float32)
        _convolve(np.ascontiguousarray(img, dtype=np.float32), kernel.astype(np.float32), out)
        return out
    # by FFT, in tiles that overlap by the kernel's reach: the same result as in one piece
    size = 512
    while size < 8 * r:
        size *= 2
    step = size - 2 * r
    spec = np.fft.rfft2(kernel, s=(size, size))
    out = np.empty((h, w), np.float32)

    def one(at: tuple[int, int]) -> None:
        y, x = at
        part = img[y : y + size, x : x + size]
        res = np.fft.irfft2(np.fft.rfft2(part, s=(size, size)) * spec, s=(size, size))
        nh, nw = min(step, h - y), min(step, w - x)
        out[y : y + nh, x : x + nw] = res[2 * r : 2 * r + nh, 2 * r : 2 * r + nw]

    parallel.each(one, [(y, x) for y in range(0, h, step) for x in range(0, w, step)])
    return out


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=True)
def _convolve(img, kern, out):
    n = kern.shape[0]
    h, w = out.shape
    for y in prange(h):
        row = np.zeros(w, np.float32)
        for a in range(n):
            for b in range(n):
                k = kern[a, b]
                for x in range(w):
                    row[x] += k * img[y + a, x + b]
        out[y] = row


@cache
def _cloud_aperture(radius: float, side: float) -> float:
    if radius <= 0.0:
        return 1.0
    reach = min(side, 2.0 * radius)
    n = 256
    u = (np.arange(n) + 0.5) * reach / n
    xx, yy = np.meshgrid(u, u, indexing="ij")
    cov = _disc_overlap(np.hypot(xx, yy) / radius) / (math.pi * radius * radius)
    tri = (1.0 - xx / side) * (1.0 - yy / side)
    return float((cov * tri).sum() * 4.0 * (reach / n) ** 2)
