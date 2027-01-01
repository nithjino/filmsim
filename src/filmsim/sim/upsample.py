"""Camera RGB → spectrum (§3.4).

Every method gives grey a flat reflectance, so metering and neutral tones are the same with all of them, and
every method is proportional to the light level, so exposure never shifts a colour.  They differ in the
spectra they give to colours.

``smooth`` (also used for the legacy value ``placeholder``): the spectrum is
``illuminant(λ) · r(λ)`` with ``r = B @ rgb``.  ``B`` (N×3) is the smoothest
reflectance basis, in the sense of minimum second-difference energy, whose
projection through the CIE observer and the sRGB matrix reproduces ``rgb``
exactly.  Grey maps to a flat reflectance, so RGB (1, 1, 1) is exactly the
illuminant.

Tails.  Below ``TAIL_BLUE_NM`` and above ``TAIL_RED_NM`` the observer is
nearly blind, so the colour data says almost nothing about the spectrum
there, and the sensor's IR-cut filter has usually removed that light anyway.
Left to the smoothness rule alone, the basis would keep ramping (pure red
would peak at 780 nm).  So:

1. The basis is **flat beyond the tail edges**: r(λ) = r(edge).  This is built
   into the solve, so the colour round trip stays exact.
2. Per pixel, each tail reflectance is **clamped to [0, max(rgb)]**: never
   negative and never brighter than the pixel's brightest channel.  This only
   changes saturated colours, and only in the near-blind tails.  The
   colorimetric error that remains is tiny (see tests).

Inside the tails the method is linear, so exposure per population is
``rgb · w`` plus one clamped scalar per tail (see ``exposure.py``).  The cost
is that saturated colours still get small negative lobes inside the visible
range, and exposure is clamped at zero per pixel.

``smits`` (Smits 1999): white, cyan, magenta, yellow, red, green and blue each have a spectrum, the one with the
smallest slopes between 0 and 1 that gives the colour exactly.  A pixel is a sum of three of them.  The spectra are
solved for this app's light and observer, not taken from the paper's table, which is for other primaries.

``jakob_hanika`` (Jakob and Hanika 2019): r(λ) = ½ + x / (2 √(1 + x²)) with x a quadratic polynomial in λ, which
is smooth and always within 0 to 1.  Its shape depends on the brightness, so every colour is fitted at a
brightest channel of ½ and scaled, as renderers do for light sources.

``camera_ssf``: as ``jakob_hanika``, but the spectrum reproduces the *camera's* RGB, through its measured
sensitivities.  Pixels are linear sRGB here, so they go back through the camera's matrix first.  Colours
outside sRGB were clipped when the RAW was decoded, and stay so.

These three aren't linear in RGB.  As they are proportional to the light, their spectra only have to be known where
the brightest channel is 1: three faces of the RGB cube (``Faces``).  All are flat in the tails too.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache, lru_cache

import numpy as np
from numba import njit

from ..settings import SpectralGrid, spectral_grid
from . import colour

TAIL_BLUE_NM = 400.0
TAIL_RED_NM = 700.0


@dataclass(frozen=True)
class Tails:
    blue: np.ndarray  # bool mask (N,): λ < TAIL_BLUE_NM
    red: np.ndarray  # bool mask (N,): λ > TAIL_RED_NM
    b_blue: np.ndarray  # (3,): tail reflectance = clip(rgb · b_blue, 0, max rgb)
    b_red: np.ndarray  # (3,)


def _edges(grid: SpectralGrid) -> tuple[int, int]:
    wl = grid.wavelengths
    lo = int(np.searchsorted(wl, TAIL_BLUE_NM - 1e-9))
    hi = int(np.searchsorted(wl, TAIL_RED_NM + 1e-9)) - 1
    lo = min(max(lo, 0), grid.count - 1)
    hi = min(max(hi, lo), grid.count - 1)
    return lo, hi


def _observer(grid: SpectralGrid) -> np.ndarray:
    """3×N: reflectance in the scene illuminant → linear sRGB."""
    e = colour.illuminant(grid)
    xyz_bar = colour.cmf(grid)
    white = xyz_bar @ e * grid.step_nm
    m = colour.rgb_to_xyz_matrix(white)
    return np.linalg.solve(m, xyz_bar * e[None, :] * grid.step_nm)


def _flat_tails(grid: SpectralGrid) -> np.ndarray:
    """N×K: values between the tail edges → the grid, with the edge values copied into the tails."""
    n = grid.count
    lo, hi = _edges(grid)
    k = hi - lo + 1
    t = np.zeros((n, k))
    for i in range(n):
        t[i, min(max(i, lo), hi) - lo] = 1.0
    return t


def _smoothest(a: np.ndarray, grid: SpectralGrid) -> np.ndarray:
    """N×3: the smoothest reflectance for each of the three channels that ``a`` (3×N) measures."""
    t = _flat_tails(grid)
    k = t.shape[1]
    ar = a @ t
    d2 = np.diff(np.eye(k), 2, axis=0) if k > 2 else np.zeros((0, k))
    d1 = np.diff(np.eye(k), 1, axis=0) if k > 1 else np.zeros((0, k))
    q = d2.T @ d2 + 1e-3 * d1.T @ d1 + 1e-9 * np.eye(k)
    qi_at = np.linalg.solve(q, ar.T)  # k×3
    return t @ (qi_at @ np.linalg.inv(ar @ qi_at))  # N×3


@cache
def _basis_cached(start: float, end: float, step: float) -> np.ndarray:
    grid = SpectralGrid(start, end, step)
    return _smoothest(_observer(grid), grid)


def basis(grid: SpectralGrid | None = None) -> np.ndarray:
    """Linear reflectance basis B (N×3), flat in the tails (before clamping)."""
    g = grid or spectral_grid()
    return _basis_cached(g.start_nm, g.end_nm, g.step_nm)


def tails(grid: SpectralGrid | None = None, b: np.ndarray | None = None) -> Tails:
    g = grid or spectral_grid()
    b = basis(g) if b is None else b
    lo, hi = _edges(g)
    wl = g.wavelengths
    return Tails(wl < TAIL_BLUE_NM - 1e-9, wl > TAIL_RED_NM + 1e-9, b[lo].copy(), b[hi].copy())


def clamp_tail(rgb: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Tail reflectance per pixel: rgb · b clamped to [0, max channel]."""
    rgb = np.asarray(rgb)
    top = np.maximum(rgb.max(axis=-1), 0.0)
    return np.clip(rgb @ b, 0.0, top)


def reflectance(rgb: np.ndarray, grid: SpectralGrid | None = None) -> np.ndarray:
    """Reflectance r(λ) for linear sRGB values (…×3 → …×N), tails clamped."""
    g = grid or spectral_grid()
    tl = tails(g)
    rgb = np.asarray(rgb, np.float64)
    r = rgb @ basis(g).T
    r[..., tl.blue] = clamp_tail(rgb, tl.b_blue)[..., None]
    r[..., tl.red] = clamp_tail(rgb, tl.b_red)[..., None]
    return r


def spectrum(rgb: np.ndarray, grid: SpectralGrid | None = None) -> np.ndarray:
    """Relative spectral radiance for linear sRGB values (…×3 → …×N)."""
    g = grid or spectral_grid()
    return reflectance(rgb, g) * colour.illuminant(g)


# ---------------------------------------------------------------- the other methods


@dataclass(frozen=True)
class Linear:
    """A reflectance basis (N×3) for linear sRGB, clamped in the tails as ``smooth`` is."""

    basis: np.ndarray


@dataclass(frozen=True)
class Faces:
    """Reflectances where the brightest channel is 1: (that channel, i, j, λ), the other two channels at ``nodes[i]`` and ``nodes[j]``."""

    nodes: np.ndarray
    spectra: np.ndarray

    def exposure(self, rgb: np.ndarray, photons: np.ndarray) -> np.ndarray:
        """Σ_λ photons(λ) · r(λ) per pixel (…×3 → …)."""
        rgb = np.asarray(rgb)
        flat = np.ascontiguousarray(rgb, np.float32).reshape(-1, 3)
        return _look_up(flat, self.nodes, self.spectra @ np.asarray(photons, np.float64)).reshape(rgb.shape[:-1])


@njit(nogil=True, cache=True)
def _look_up(rgb, nodes, table):
    """Linear between the nodes, on triangles that meet along the line where the two other channels are equal."""
    n = nodes.size
    out = np.empty(rgb.shape[0], np.float32)
    for p in range(rgb.shape[0]):
        c = 0
        for k in (1, 2):
            if rgb[p, k] > rgb[p, c]:
                c = k
        top = float(rgb[p, c])
        if not top > 0.0:
            out[p] = 0.0
            continue
        u = max(float(rgb[p, 1 if c == 0 else 0]) / top, 0.0)
        v = max(float(rgb[p, 1 if c == 2 else 2]) / top, 0.0)
        # the nodes are at (i / (n − 1))²
        i = min(int(np.sqrt(u) * (n - 1)), n - 2)
        j = min(int(np.sqrt(v) * (n - 1)), n - 2)
        fu = (u - nodes[i]) / (nodes[i + 1] - nodes[i])
        fv = (v - nodes[j]) / (nodes[j + 1] - nodes[j])
        t00, t11 = table[c, i, j], table[c, i + 1, j + 1]
        if fu >= fv:
            t = t00 + fu * (table[c, i + 1, j] - t00) + fv * (t11 - table[c, i + 1, j])
        else:
            t = t00 + fv * (table[c, i, j + 1] - t00) + fu * (t11 - table[c, i, j + 1])
        out[p] = top * t
    return out


def _faces_rgb(nodes: np.ndarray) -> np.ndarray:
    """(3, n, n, 3): the colours of ``Faces.spectra``."""
    n = nodes.size
    out = np.ones((3, n, n, 3))
    for c, (a, b) in enumerate(((1, 2), (0, 2), (0, 1))):
        out[c, :, :, a] = nodes[:, None]
        out[c, :, :, b] = nodes[None, :]
    return out


def _least_slope(a: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    """The values within 0 to 1 with the smallest squared steps for which ``a @ r = rgb`` (active set)."""
    k = a.shape[1]
    d1 = np.diff(np.eye(k), axis=0)
    q = d1.T @ d1 + 1e-9 * np.eye(k)
    at = np.full(k, np.nan)  # the bound a value is held at
    for _ in range(20 * k):
        free = np.isnan(at)
        held = np.where(free, 0.0, at)
        nf = int(free.sum())
        kkt = np.zeros((nf + 3, nf + 3))
        kkt[:nf, :nf] = q[np.ix_(free, free)]
        kkt[:nf, nf:] = a[:, free].T
        kkt[nf:, :nf] = a[:, free]
        sol = np.linalg.solve(kkt, np.r_[-(q @ held)[free], rgb - a @ held])
        r = held.copy()
        r[free] = sol[:nf]
        over = np.maximum(r - 1.0, -r)
        if over.max() > 1e-9:
            i = int(np.argmax(over))
            at[i] = 1.0 if r[i] > 0.5 else 0.0
            continue
        # a held value must push against its bound
        push = q @ r + a.T @ sol[nf:]
        wrong = np.where(free, 0.0, np.where(at == 1.0, push, -push))
        if wrong.max() <= 1e-9:
            return np.clip(r, 0.0, 1.0)
        at[int(np.argmax(wrong))] = np.nan
    raise RuntimeError("no spectrum found for a primary colour")


@cache
def _smits(start: float, end: float, step: float) -> Faces:
    grid = SpectralGrid(start, end, step)
    t = _flat_tails(grid)
    a = _observer(grid) @ t
    nodes = np.array([0.0, 1.0])
    rgb = _faces_rgb(nodes)
    return Faces(nodes, np.array([_least_slope(a, c) for c in rgb.reshape(-1, 3)]).reshape(3, 2, 2, -1) @ t.T)


JH_NODES = 49
JH_LEVEL = 0.5  # brightest channel that the spectra are fitted at


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 0.5 + x / (2.0 * np.sqrt(1.0 + x * x))


@cache
def _jakob_hanika(start: float, end: float, step: float) -> Faces:
    grid = SpectralGrid(start, end, step)
    return _sigmoids(_observer(grid), grid)


def _sigmoids(a: np.ndarray, grid: SpectralGrid) -> Faces:
    """``a`` (3×N) gives the colour of a reflectance."""
    x = (np.clip(grid.wavelengths, TAIL_BLUE_NM, TAIL_RED_NM) - 550.0) / 150.0
    powers = np.stack([x * x, x, np.ones_like(x)])
    nodes = (np.arange(JH_NODES) / (JH_NODES - 1)) ** 2
    rgb = _faces_rgb(nodes).reshape(-1, 3)
    c = np.zeros((len(rgb), 3))
    # from grey, whose polynomial is 0, step by step to the colour
    for part in np.linspace(0.0, 1.0, 11)[1:]:
        want = JH_LEVEL * (1.0 + part * (rgb - 1.0))
        c = _gauss_newton(c, want, a, powers, 25 if part == 1.0 else 4)
    return Faces(nodes, (_sigmoid(c @ powers) / JH_LEVEL).reshape(3, JH_NODES, JH_NODES, -1))


def _gauss_newton(c: np.ndarray, want: np.ndarray, a: np.ndarray, powers: np.ndarray, turns: int) -> np.ndarray:
    """Damped, all colours at once."""
    damp = np.full(len(c), 1e-6)
    pairs = (powers[:, None] * a[None]).reshape(9, -1).T  # N×(k, channel)
    err = _sigmoid(c @ powers) @ a.T - want
    for _ in range(turns):
        poly = c @ powers
        slope = 0.5 * (1.0 + poly * poly) ** -1.5
        jac = (slope @ pairs).reshape(-1, 3, 3).transpose(0, 2, 1)
        jtj = np.einsum("pck,pcl->pkl", jac, jac)
        diag = np.einsum("pkk->pk", jtj)
        jtj = jtj + damp[:, None, None] * (np.eye(3) * (diag[:, None, :] + 1e-12))
        trial = c - np.linalg.solve(jtj, np.einsum("pck,pc->pk", jac, err)[..., None])[..., 0]
        new = _sigmoid(trial @ powers) @ a.T - want
        better = (new**2).sum(axis=1) < (err**2).sum(axis=1)
        c = np.where(better[:, None], trial, c)
        err = np.where(better[:, None], new, err)
        damp = np.clip(np.where(better, damp * 0.2, damp * 10.0), 1e-12, 1e6)
    return c


def camera_faces(ssf: np.ndarray, to_srgb: np.ndarray, grid: SpectralGrid | None = None) -> Faces:
    """Reflectances for linear sRGB made from camera RGB with ``to_srgb``.

    ``ssf`` (3×N): the camera's sensitivities per unit of energy, in any scale: white balance makes the scene
    illuminant neutral, which sets the scale of each channel.
    """
    g = grid or spectral_grid()
    seen = np.maximum(ssf, 0.0) * colour.illuminant(g)
    total = seen.sum(axis=1, keepdims=True)
    if not (total > 0).all():
        raise ValueError("a channel sees no light")
    a = np.asarray(to_srgb, float) @ (seen / total)
    if not np.isfinite(a).all() or np.linalg.cond(a) > 1e6:
        raise ValueError("the channels can't be told apart")
    return _camera_faces(a.tobytes(), g)


@lru_cache(maxsize=4)  # one per camera, about a second each
def _camera_faces(a: bytes, grid: SpectralGrid) -> Faces:
    return _sigmoids(np.frombuffer(a).reshape(3, -1), grid)


def choose(method: str, ssf: np.ndarray | None = None, to_srgb: np.ndarray | None = None) -> tuple[Faces | None, str]:
    """(method, note).  None is ``smooth``."""
    g = spectral_grid()
    if method == "smits":
        return _smits(g.start_nm, g.end_nm, g.step_nm), "spectra by Smits"
    if method == "jakob_hanika":
        return _jakob_hanika(g.start_nm, g.end_nm, g.step_nm), "spectra by Jakob and Hanika"
    if method == "camera_ssf":
        why = "no camera SSF file" if ssf is None else "the image is not a RAW with a colour matrix" if to_srgb is None else ""
        if not why:
            try:
                return camera_faces(ssf, to_srgb, g), "spectra from the camera's sensitivities"
            except (ValueError, np.linalg.LinAlgError) as e:
                why = str(e)
        return None, f"Camera SSF can't be used ({why}), using smooth"
    return None, ""
