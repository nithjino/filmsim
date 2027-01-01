"""Boolean-model grain statistics (§3.1, §3.2).

Model
-----
* Grains of one population are discs at Poisson positions (``per_um2`` per
  µm² of film, summed over depth) with log-normal diameters.  Their *arithmetic
  mean* diameter is ``mean_diameter_um``, and ``log_sigma`` is the standard
  deviation of ln(diameter).
* A grain of crystal area ``a`` exposed to ``φ`` effective photons/µm²
  receives Poisson(qe·a·φ) hits.  It develops when hits ≥ ``k`` (the
  development threshold), so ``P_dev = P(k, qe·a·φ)``, the regularised lower
  incomplete gamma function.  That is exact for integer k and continuous for
  the fractional thresholds that development produces.  Fogged grains develop
  anyway: ``P = f + (1 − f)·P_dev``.  In reversal processing the second
  development forms the image from the grains that were *not* developed by the
  first developer: ``P_rev = (1 − P)^a``, with a the first developer's
  activity (time and local inhibition, see develop.py).  Slide film developed as
  a negative keeps those that it did develop: ``1 − (1 − P)^a``.
* A developed grain is an **opaque** disc of area ``c·a``.  ``c`` is the
  covering factor (developed silver vs. crystal projection).  ``c`` is set so
  that full development reaches the dye's ``max_density`` (see develop.py),
  and development and inhibition modulate it.

The local transmittance is then ``T = exp(−Λ)``, with the coverage
``Λ = c · Σ_p n_p E[a·P]``.  Large-area density is ``D = Λ / ln 10``.

Grain noise (Boolean model covariance, cf. Newson et al. 2017 and Zhang et al.
2023): ``Cov T(τ) = E[T]² (exp(Λ g(τ)) − 1)``, where ``g`` is the normalised
disc overlap.  Averaged over a pixel (scanner aperture) of area A that is
large compared with the grains:

    Var T_px ≈ E[T]² · a_eff · F(Λ) / A,        a_eff = c·Σ n E[a² P] / Σ n E[a P]

where ``F(u) = (1/π) ∫ (exp(u·g(ρ)) − 1) d²ρ`` for unit-radius discs.
``F(u) ≈ u`` for sparse grain, and the formula reduces to Selwyn's law
(σ_D ∝ 1/√A).  It is capped by the point variance ``E[T](1 − E[T])``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cache

import numpy as np
from numba import njit, prange, vectorize

from .. import parallel
from ..fast import BLOCK, LN2, MATH, exp2, interp, log2, search

LN10 = math.log(10.0)
N_NODES = 121  # quadrature nodes over the log-normal size distribution
LUT_LOG_PHI = (-4.0, 8.0)  # log10 effective photons / µm²
LUT_SIZE = 1536


# --------------------------------------------------------------- P(k, λ)


def _gammainc_lower(a: float, x: float) -> float:
    """Regularised lower incomplete gamma P(a, x) (Numerical Recipes gser/gcf)."""
    if a <= 0.0:
        return 1.0
    if x <= 0.0:
        return 0.0
    gln = math.lgamma(a)
    if x < a + 1.0:
        ap = a
        s = 1.0 / a
        d = s
        for _ in range(500):
            ap += 1.0
            d *= x / ap
            s += d
            if abs(d) < abs(s) * 1e-12:
                break
        return min(1.0, s * math.exp(-x + a * math.log(x) - gln))
    b = x + 1.0 - a
    c = 1.0 / 1e-300
    d = 1.0 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-300:
            d = 1e-300
        c = b + an / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-12:
            break
    return max(0.0, 1.0 - math.exp(-x + a * math.log(x) - gln) * h)


develop_probability = njit(cache=True)(_gammainc_lower)
develop_probability_v = vectorize(["float64(float64, float64)"], cache=True)(_gammainc_lower)


# --------------------------------------------------------------- sizes


def lognormal_mu(mean_d: float, log_sigma: float) -> float:
    """ln-space location for a log-normal with arithmetic mean ``mean_d``."""
    return math.log(max(mean_d, 1e-6)) - 0.5 * log_sigma * log_sigma


SIZE_TAIL_SIGMAS = 4.0  # diameters truncated (clamped) at mu + 4σ, same as Monte Carlo


@cache
def _z_nodes(n: int) -> tuple[np.ndarray, np.ndarray]:
    """Standard-normal nodes and weights on [-6, 6], tail clamped at +4σ.

    Development in the toe is dominated by the rare largest grains, so the
    upper tail must be integrated properly (equal-quantile nodes miss it).
    """
    z = np.linspace(-6.0, 6.0, n)
    w = np.exp(-0.5 * z * z)
    w /= w.sum()
    return np.minimum(z, SIZE_TAIL_SIGMAS), w


def size_nodes(mean_d: float, log_sigma: float, n: int = N_NODES) -> tuple[np.ndarray, np.ndarray]:
    """Diameter nodes (µm) and weights of the log-normal size distribution."""
    z, w = _z_nodes(n)
    return np.exp(lognormal_mu(mean_d, log_sigma) + log_sigma * z), w


# --------------------------------------------------------------- population


@dataclass
class PopulationModel:
    """One grain population, ready to simulate (development already applied).

    Two areas per size node.  ``area`` = π d²/4 is the projected crystal area:
    it catches light, so it sets speed.  ``silver`` = area · thickness is
    proportional to the crystal's volume: a cubic grain is as thick as it is
    wide, while a tabular population shares one thickness (mean diameter ÷
    aspect ratio) whatever each grain's diameter.  With constant covering
    power, a developed grain's density is proportional to its silver, so the
    developed disc has area c · silver.  Thin tabular grains are fast but add
    little density each, which is why T-grain films are finer at the same
    speed.
    """

    id: str
    per_um2: float
    mean_d: float
    log_sigma: float
    qe: float
    k: float  # development threshold (hits), may be fractional
    fog: float  # fog probability
    weights: np.ndarray  # (3,) linear RGB → effective photons/µm² per lux·s (visible range)
    tail_blue: float = 0.0  # × clamped blue-tail reflectance (see upsample)
    tail_red: float = 0.0  # × clamped red-tail reflectance
    thickness: float = 0.0  # µm, shared by a tabular population; 0 = cubic (each grain as thick as wide)
    hal_weights: np.ndarray | None = None  # as weights and tails, for light coming back from the base
    hal_tail_blue: float = 0.0
    hal_tail_red: float = 0.0
    balanced_weight: float | None = None  # effective photons/µm² per lux·s of the light the film is balanced for; None: the scene illuminant
    sens: np.ndarray | None = None  # spectral sensitivity behind the layers above (for light that isn't a scene, as in printing)
    hal_sens: np.ndarray | None = None  # the same for light coming back from the base
    infrared: np.ndarray | None = None  # sensitivity beyond the grid (``infrared.beyond``), behind the filter on the lens
    infrared_weight: float = 0.0  # what it adds to daylight_weight
    dye_limit: float = 0.0  # dye that all these grains would form with couplers to spare ÷ the most that their couplers can form
    diam: np.ndarray = field(init=False)
    area: np.ndarray = field(init=False)
    silver: np.ndarray = field(init=False)
    w: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        self.diam, self.w = size_nodes(self.mean_d, self.log_sigma)
        self.area = math.pi / 4.0 * self.diam**2
        self.silver = self.area * (self.thickness if self.thickness > 0 else self.diam)

    @property
    def neutral_weight(self) -> float:
        """Effective photons/µm² per lux·s for grey (flat reflectance) in the light the film is balanced for."""
        return self.daylight_weight if self.balanced_weight is None else self.balanced_weight

    @property
    def daylight_weight(self) -> float:
        """The same in the scene illuminant."""
        return float(self.weights.sum()) + self.tail_blue + self.tail_red + self.infrared_weight

    @property
    def halation_ratio(self) -> float:
        """Returning ÷ direct exposure for grey, before the base's own losses (1 for one layer)."""
        if self.hal_weights is None or self.daylight_weight <= 0:
            return 1.0
        return (float(self.hal_weights.sum()) + self.hal_tail_blue + self.hal_tail_red + self.infrared_weight) / self.daylight_weight

    @property
    def mean_area(self) -> float:
        return float(self.area @ self.w)

    @property
    def mean_silver(self) -> float:
        return float(self.silver @ self.w)

    def p_develop(self, phi: np.ndarray, reversal: bool = False, activity: float = 1.0) -> np.ndarray:
        """P(the grain is part of the image) per size node: shape phi.shape + (N_NODES,)."""
        lam = self.qe * self.area * np.asarray(phi, np.float64)[..., None]
        p = develop_probability_v(np.float64(self.k), lam)
        p = self.fog + (1.0 - self.fog) * p
        if reversal:
            return (1.0 - p) ** activity
        return p if activity == 1.0 else 1.0 - (1.0 - p) ** activity

    def moments(self, phi: np.ndarray, reversal: bool = False, activity: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
        """(n·E[s·P], n·E[s²·P]) at photon densities ``phi`` (s = silver per grain)."""
        p = self.p_develop(phi, reversal, activity)
        m1 = self.per_um2 * (p * self.silver) @ self.w
        m2 = self.per_um2 * (p * self.silver**2) @ self.w
        return m1, m2


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _lut_lookup(phi, lo, per_unit, m1, m2, o1, o2):
    """Linear interpolation of two tables that are uniform in log10 φ."""
    last = m1.shape[0] - 1
    floor = 10.0**lo
    for i in prange(phi.shape[0]):
        x = (math.log10(max(float(phi[i]), floor)) - lo) * per_unit
        if x >= last:
            o1[i], o2[i] = m1[last], m2[last]
            continue
        j = int(max(x, 0.0))
        f = max(x, 0.0) - j
        o1[i] = m1[j] + (m1[j + 1] - m1[j]) * f
        o2[i] = m2[j] + (m2[j + 1] - m2[j]) * f


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=MATH, error_model="numpy")
def _lut_lookup_single(phi, lo, per_unit, m1, m2, o1, o2):
    """The same in single precision, for pictures."""
    last = m1.shape[0] - 1
    floor, scale, start = np.float32(10.0**lo), np.float32(math.log10(2.0) * per_unit), np.float32(lo * per_unit)
    top = np.float32(last) - np.float32(1e-3)
    for i in prange(phi.shape[0]):
        x = min(max(log2(max(phi[i], floor)) * scale - start, np.float32(0.0)), top)
        j = np.int32(x)
        f = x - np.float32(j)
        o1[i] = m1[j] + (m1[j + 1] - m1[j]) * f
        o2[i] = m2[j] + (m2[j + 1] - m2[j]) * f


@dataclass
class MomentLUT:
    """m1, m2 of a population tabulated over log10 φ, for fast per-pixel lookup."""

    log_phi: np.ndarray
    m1: np.ndarray
    m2: np.ndarray

    @classmethod
    def build(cls, pop: PopulationModel) -> MomentLUT:
        lp = np.linspace(*LUT_LOG_PHI, LUT_SIZE)
        m1, m2 = pop.moments(10.0**lp)
        return cls(lp, m1, m2)

    def __call__(self, phi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        phi = np.asarray(phi)
        flat = np.ascontiguousarray(phi, dtype=np.float64 if phi.dtype == np.float64 else np.float32).reshape(-1)
        o1, o2 = np.empty(flat.size, np.float32), np.empty(flat.size, np.float32)
        per_unit = (LUT_SIZE - 1) / (LUT_LOG_PHI[1] - LUT_LOG_PHI[0])
        if flat.dtype == np.float32:  # never by size: tiles and whole pictures must agree
            _lut_lookup_single(flat, LUT_LOG_PHI[0], per_unit, self.m1.astype(np.float32), self.m2.astype(np.float32), o1, o2)
        else:
            _lut_lookup(flat, LUT_LOG_PHI[0], per_unit, self.m1, self.m2, o1, o2)
        return o1.reshape(phi.shape), o2.reshape(phi.shape)


LUT_LN_ACTIVITY = (-6.0, 3.0)
LUT_ACTIVITY_SIZE = 91


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _left_table(log_left, ws, ws2, ln_a, m1, m2):
    for i in prange(log_left.shape[0]):
        for j in range(ln_a.shape[0]):
            a = math.exp(ln_a[j])
            s1 = s2 = 0.0
            for n in range(ws.shape[0]):
                u = math.exp(a * log_left[i, n])
                s1 += u * ws[n]
                s2 += u * ws2[n]
            m1[i, j], m2[i, j] = s1, s2


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _left_lookup(phi, act, lo, per_unit, alo, aper, m1, m2, o1, o2):
    """Bilinear interpolation, uniform in log10 φ and ln activity.  ``act`` may have length 1."""
    last, alast = m1.shape[0] - 1, m1.shape[1] - 1
    floor = 10.0**lo
    one = act.shape[0] == 1
    for i in prange(phi.shape[0]):
        x = min(max((math.log10(max(float(phi[i]), floor)) - lo) * per_unit, 0.0), last - 1e-9)
        y = min(max((math.log(max(float(act[0]) if one else float(act[i]), 1e-12)) - alo) * aper, 0.0), alast - 1e-9)
        j, k = int(x), int(y)
        f, g = x - j, y - k
        o1[i] = (m1[j, k] * (1 - f) + m1[j + 1, k] * f) * (1 - g) + (m1[j, k + 1] * (1 - f) + m1[j + 1, k + 1] * f) * g
        o2[i] = (m2[j, k] * (1 - f) + m2[j + 1, k] * f) * (1 - g) + (m2[j, k + 1] * (1 - f) + m2[j + 1, k + 1] * f) * g


@dataclass
class ReversalLUT:
    """As ``MomentLUT``, for the grains the first developer leaves, over log10 φ and its activity.

    ``developed``: for those it develops instead (slide film developed as a negative).
    """

    m1: np.ndarray
    m2: np.ndarray

    @classmethod
    def build(cls, pop: PopulationModel, developed: bool = False) -> ReversalLUT:
        lp = np.linspace(*LUT_LOG_PHI, LUT_SIZE)
        left = np.log(np.maximum(1.0 - pop.p_develop(10.0**lp), 1e-300))
        ws = pop.per_um2 * pop.silver * pop.w
        m1, m2 = (np.empty((LUT_SIZE, LUT_ACTIVITY_SIZE)) for _ in range(2))
        _left_table(left, ws, ws * pop.silver, np.linspace(*LUT_LN_ACTIVITY, LUT_ACTIVITY_SIZE), m1, m2)
        if developed:
            m1, m2 = np.maximum(ws.sum() - m1, 0.0), np.maximum((ws * pop.silver).sum() - m2, 0.0)
        return cls(m1, m2)

    def __call__(self, phi: np.ndarray, activity: np.ndarray | float) -> tuple[np.ndarray, np.ndarray]:
        phi = np.asarray(phi)
        act = np.asarray(activity, np.float32)
        if act.size > 1 and act.shape != phi.shape:
            phi, act = np.broadcast_arrays(phi, act)
        flat = np.ascontiguousarray(phi, dtype=np.float64 if phi.dtype == np.float64 else np.float32).reshape(-1)
        o1, o2 = np.empty(flat.size, np.float32), np.empty(flat.size, np.float32)
        _left_lookup(flat, np.ascontiguousarray(act).reshape(-1), LUT_LOG_PHI[0], (LUT_SIZE - 1) / (LUT_LOG_PHI[1] - LUT_LOG_PHI[0]),
                     LUT_LN_ACTIVITY[0], (LUT_ACTIVITY_SIZE - 1) / (LUT_LN_ACTIVITY[1] - LUT_LN_ACTIVITY[0]), self.m1, self.m2, o1, o2)
        return o1.reshape(phi.shape), o2.reshape(phi.shape)


# --------------------------------------------------------------- variance


def _disc_overlap(rho: np.ndarray) -> np.ndarray:
    """Overlap area of two unit discs at distance rho, divided by π."""
    r = np.clip(rho / 2.0, 0.0, 1.0)
    return (2.0 / math.pi) * (np.arccos(r) - r * np.sqrt(1.0 - r * r))


@cache
def _f_table() -> tuple[np.ndarray, np.ndarray]:
    u = np.linspace(0.0, 40.0, 801)
    rho = np.linspace(0.0, 2.0, 2001)
    g = _disc_overlap(rho)
    integrand = np.expm1(u[:, None] * g[None, :]) * 2.0 * rho[None, :]  # (1/π)·2πρ
    f = np.trapezoid(integrand, rho, axis=1)
    return u, f


def boolean_f(u: np.ndarray) -> np.ndarray:
    """F(u) = (1/π)∫(exp(u·g) − 1) d²ρ for unit discs (≈ u for small u)."""
    us, fs = _f_table()
    u = np.asarray(u, np.float64)
    out = interp(u, us, fs)
    big = u > us[-1]
    if np.any(big):  # beyond the table: dominated by g≈1 near ρ=0, grows ~e^u/u
        out = np.where(big, fs[-1] * np.exp(np.minimum(u - us[-1], 50.0)), out)
    return out


def pixel_variance(
    lam: np.ndarray, lam2: np.ndarray, area_px: float, kappa: np.ndarray | float = 1.0, opacity: float = 1.0,
) -> np.ndarray:
    """Var of the pixel-averaged transmittance for coverage Λ and Λ2 = c²Σ n E[a²P].

    Grains let through τ = 1 − ``opacity``.  The number of grains covering a
    point is Poisson(Λ), so T = τ^N, E[T] = exp(−oΛ), and the covariance at
    distance r is E[T]²·(exp(o²·E(r)) − 1), with E(r) the expected number of
    grains covering both points.  ``kappa`` corrects the single-effective-
    radius approximation (see ``covariance_integral``).
    """
    lam = np.asarray(lam, np.float64)
    o = float(opacity)
    et = np.exp(-o * lam)
    a_eff = np.where(lam > 1e-12, lam2 / np.maximum(lam, 1e-12), 0.0)
    v = et * et * a_eff * boolean_f(o * o * lam) * kappa / max(area_px, 1e-12)
    return np.minimum(v, et * et * np.expm1(o * o * lam))  # point variance


# Third moment of a pixel through opaque or semi-transparent discs, per (opacity, coverage): −κ₃(ln T)·A²/(o³·Λ₃), 1 for sparse grain.
# From exp(o²(E₁₂ + E₁₃ + E₂₃) − o³E₁₂₃) over the overlaps of two and three equal discs, integrated with 200 000 quasi-random points.
_SKEW_LAM = np.array([0.0, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0])
_SKEW_OPACITY = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
_SKEW = np.array([
    [1.0] * 12,
    [1.0, 1.021, 1.042, 1.083, 1.124, 1.163, 1.240, 1.312, 1.378, 1.437, 1.528, 1.572],
    [1.0, 1.083, 1.169, 1.347, 1.534, 1.729, 2.135, 2.541, 2.907, 3.160, 2.767, -0.835],
    [1.0, 1.190, 1.400, 1.891, 2.492, 3.224, 5.176, 7.903, 11.31, 14.36, -6.339, -327.7],
    [1.0, 1.347, 1.778, 2.982, 4.873, 7.888, 20.86, 57.78, 171.4, 549.3, 7122.0, 121000.0],
])


def boolean_skew(lam: np.ndarray, opacity: float = 1.0) -> np.ndarray:
    """How much overlap raises the third moment of ln T over that of sparse grain (see ``_SKEW``)."""
    lam = np.clip(np.asarray(lam, np.float64), 0.0, _SKEW_LAM[-1])
    i = int(np.clip(np.searchsorted(_SKEW_OPACITY, opacity) - 1, 0, len(_SKEW_OPACITY) - 2))
    f = (opacity - _SKEW_OPACITY[i]) / (_SKEW_OPACITY[i + 1] - _SKEW_OPACITY[i])
    row = np.arcsinh(_SKEW[i]) * (1.0 - f) + np.arcsinh(_SKEW[i + 1]) * f  # spans many decades
    return np.sinh(interp(lam, _SKEW_LAM, row))


@cache
def _disc_in_square(ratio: float) -> tuple[float, float]:
    """∫ s² and ∫ s³ over all positions of a disc of radius ``ratio`` × the side of a square, s = its share inside, ÷ the square's area."""
    n = 96
    reach = 0.5 + ratio
    x = (np.arange(n) + 0.5) * reach / n  # one quadrant
    u = (np.arange(64) + 0.5) / 64 * 2.0 - 1.0  # slices through the disc
    half = np.sqrt(1.0 - u * u)
    at = x[:, None] + ratio * u[None, :]
    inside = (np.abs(at) <= 0.5).astype(np.float64)
    lo = np.maximum(x[:, None] - ratio * half[None, :], -0.5)
    hi = np.minimum(x[:, None] + ratio * half[None, :], 0.5)
    chord = np.maximum(hi - lo, 0.0) / ratio  # in units of the radius
    share = inside @ chord.T * (2.0 / 64) / math.pi
    cell = 4.0 * (reach / n) ** 2
    return float((share**2).sum() * cell), float((share**3).sum() * cell)


def aperture_third(radius_um: float, side_um: float) -> float:
    """Third moment of a square pixel's grain ÷ its large-pixel value (as ``cloud_aperture`` for the variance)."""
    ratio = round(float(radius_um) / max(side_um, 1e-9), 3)
    return 1.0 if ratio < 0.004 else min(1.0, _disc_in_square(ratio)[1])


@njit(inline="always", fastmath=MATH, error_model="numpy")
def _bend(z, g):
    one, half = np.float32(1.0), np.float32(0.5)
    a = min(abs(g), np.float32(8.0))
    h = half * a * a + a * np.sqrt(one + np.float32(0.25) * a * a)
    b = exp2(log2(one + h) * np.float32(1.0 / 3.0))
    w = b + one / b - one  # e^(σ²) of the log-normal with this skewness
    s2 = max(log2(max(w, one)) * LN2, np.float32(0.0))
    sign = one if g > 0 else -one
    bent = sign * (exp2((np.sqrt(s2) * sign * z - half * s2) / LN2) - one) / np.sqrt(max(w - one, np.float32(1e-9)))
    # nearly even noise: the first term of the series
    return bent if a >= np.float32(0.02) else z + g / np.float32(6.0) * (z * z - one)


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=MATH, error_model="numpy")
def _skewed(z, skew, out):
    for i in prange(z.shape[0]):
        out[i] = _bend(z[i], skew[i])


def skewed(z: np.ndarray, skew: np.ndarray) -> np.ndarray:
    """Standard normal field → mean 0, variance 1 and this skewness: a shifted log-normal, which rises with z."""
    z = np.ascontiguousarray(z, dtype=np.float32)
    skew = np.ascontiguousarray(np.broadcast_to(skew, z.shape), dtype=np.float32)
    out = np.empty(z.size, np.float32)
    _skewed(z.reshape(-1), skew.reshape(-1), out)
    return out.reshape(z.shape)


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=True)
def _silver_grain(et, rel, third, z, out):
    for i in prange(et.shape[0]):
        v, e = float(rel[i]), float(et[i])
        if v <= 1e-12:
            out[i] = min(max(e, 0.0), 1.0)
            continue
        log_v = math.log1p(v)
        u = math.expm1(min(log_v / 0.3, 50.0))  # not below a shape of 0.3
        theta = min(max(0.5 * float(third[i]) / log_v, 0.02 * math.sqrt(v)), u + math.sqrt(u * u + u))
        k = log_v / math.log1p(theta * theta / (1.0 + 2.0 * theta))
        g = max(1.0 - 1.0 / (9.0 * k) + float(z[i]) / (3.0 * math.sqrt(k)), 0.0)  # Wilson and Hilferty: normal → gamma
        t = e * math.exp(k * (math.log1p(theta) - theta * g * g * g))
        out[i] = min(max(t, 0.0), 1.0)


def silver_grain(et: np.ndarray, rel_var: np.ndarray, third: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Transmittance of each pixel from its mean, variance ÷ mean², the third moment of −ln T and a standard normal field.

    −ln T is a shifted gamma variable, as for a sum of few unequal grains.  Its mean and variance of T
    have a closed form, so that both come out right however strong the noise is.
    """
    out = np.empty(et.size, np.float32)
    flat = [np.ascontiguousarray(np.broadcast_to(a, et.shape), dtype=t).reshape(-1)
            for a, t in ((et, np.float64), (rel_var, np.float64), (third, np.float64), (z, np.float32))]
    _silver_grain(*flat, out)
    return out.reshape(et.shape)


def coupler_supply(run_out: np.ndarray | float) -> np.ndarray | float:
    """Share of the wanted dye that forms, (1 − e^−x) / x, where x is that dye ÷ the most the couplers can form."""
    if isinstance(run_out, np.ndarray) and run_out.dtype == np.float32:
        out = np.empty(run_out.shape, np.float32)
        _coupler_supply(np.ascontiguousarray(run_out).reshape(-1), out.reshape(-1))
        return out
    x = np.maximum(run_out, 1e-6)
    return -np.expm1(-x) / x


@njit(inline="always", fastmath=MATH, error_model="numpy")
def _supply(x, left):
    """``coupler_supply`` for x > 0 and ``left`` = e^−x."""
    one = np.float32(1.0)
    few = one - x * (np.float32(1 / 2) - x * (np.float32(1 / 6) - x * (np.float32(1 / 24) - x * np.float32(1 / 120))))
    many = (one - left) / x
    return few if x < np.float32(0.2) else many


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=MATH, error_model="numpy")
def _coupler_supply(run_out, out):
    for i in prange(run_out.size):
        x = max(run_out[i], np.float32(1e-6))
        out[i] = _supply(x, exp2(x * (np.float32(-1.0) / LN2)))


def covariance_integral(
    pops: list[PopulationModel], phis: list[float], cover: float, reversal: bool = False, moments: bool = False,
    opacity: float = 1.0, activity: float = 1.0,
):
    """Exact ∫(exp(E(τ)) − 1) dτ over the size nodes, and (Λ, Λ2).

    With ``moments``, also the first two τ-moments of that integrand (µm, µm²),
    for the finite-pixel correction (see ``aperture_factor``).

    ``E(τ) = Σ_nodes n·w·P·γ(τ; R)``, where γ is the overlap area of two
    developed discs of radius ``R = √(c·a/π)``.  With several populations or a
    wide size spread this differs from the single-effective-radius
    ``a_eff·F(Λ)`` by up to ~30%.  Monte Carlo agrees with this exact form.
    """
    weights, radii = [], []
    lam = lam2 = 0.0
    for p, ph in zip(pops, phis, strict=True):
        pd = p.p_develop(np.array([ph]), reversal, activity)[0]
        wa = p.per_um2 * p.w * pd * cover * p.silver  # coverage per node
        weights.append(wa)
        radii.append(np.sqrt(cover * p.silver / math.pi))
        lam += float(wa.sum())
        lam2 += float((wa * cover * p.silver).sum())
    if lam <= 0:
        return (0.0, 0.0, 0.0, 0.0, 0.0) if moments else (0.0, 0.0, 0.0)
    wts = np.concatenate(weights)
    rad = np.concatenate(radii)
    keep = wts > 1e-12 * lam
    wts, rad = wts[keep], rad[keep]
    tau = np.linspace(0.0, 2.0 * float(rad.max()), 801)
    e = (wts[None, :] * _disc_overlap(tau[:, None] / rad[None, :])).sum(axis=1)
    integrand = np.expm1(opacity * opacity * e) * 2.0 * math.pi * tau
    total = float(np.trapezoid(integrand, tau))
    if not moments:
        return total, lam, lam2
    m1 = float(np.trapezoid(integrand * tau, tau)) / max(total, 1e-300)
    m2 = float(np.trapezoid(integrand * tau * tau, tau)) / max(total, 1e-300)
    return total, lam, lam2, m1, m2


def aperture_factor(m1: np.ndarray | float, m2: np.ndarray | float, side_um: float) -> np.ndarray:
    """(1/A²)∫∫C over a square pixel ÷ (1/A)∫C: grains straddling pixel edges.

    Uses the isotropic covariogram of a square of side p,
    γ̄(τ) = p² − (4/π)pτ + τ²/π (τ ≤ p): exact while grains are within a
    pixel of each other's reach, i.e. at any pixel above ~2 grain diameters.
    """
    p = max(side_um, 1e-9)
    f = 1.0 - (4.0 / math.pi) * np.asarray(m1) / p + np.asarray(m2) / (math.pi * p * p)
    return np.clip(f, 0.05, 1.0)


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=MATH, error_model="numpy")
def _add_coverage(phi, c, lo, per_unit, m1, m2, run_out, lam, lam2):
    """Adds one population: ``_lut_lookup_single``, then ``_coupler_supply`` where ``run_out`` > 0 (per wanted coverage)."""
    last = m1.shape[0] - 1
    floor, scale, start_at = np.float32(10.0**lo), np.float32(math.log10(2.0) * per_unit), np.float32(lo * per_unit)
    top = np.float32(last) - np.float32(1e-3)
    for block in prange((phi.shape[0] + BLOCK - 1) // BLOCK):
        start, end = block * BLOCK, min((block + 1) * BLOCK, phi.shape[0])
        ph, cv, l1, l2 = phi[start:end], c[start:end], lam[start:end], lam2[start:end]
        a, b = np.empty(end - start, np.float32), np.empty(end - start, np.float32)
        x = np.empty(end - start, np.float32)
        for i in range(end - start):
            x[i] = min(max(log2(max(ph[i], floor)) * scale - start_at, np.float32(0.0)), top)
        for i in range(end - start):  # reads all over the tables, so the compiler does it pixel by pixel: nothing else in here
            j = np.int32(x[i])
            f = x[i] - np.float32(j)
            a[i] = m1[j] + (m1[j + 1] - m1[j]) * f
            b[i] = m2[j] + (m2[j + 1] - m2[j]) * f
        if run_out > np.float32(0.0):
            for i in range(end - start):
                r = max(run_out * a[i] * cv[i], np.float32(1e-6))
                left = exp2(r * (np.float32(-1.0) / LN2))
                a[i], b[i] = a[i] * _supply(r, left), b[i] * left * left
        for i in range(end - start):  # apart from the rest, or the compiler rounds the last pixels of a strip differently
            l1[i] += a[i]
            l2[i] += b[i]


def picture_coverage(phis, luts, run_outs, c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(Λ, Λ2) of a layer over a picture in single precision, in one pass per population."""
    c = np.ascontiguousarray(c)
    lam, lam2 = np.zeros(c.shape, np.float32), np.zeros(c.shape, np.float32)
    per_unit = (LUT_SIZE - 1) / (LUT_LOG_PHI[1] - LUT_LOG_PHI[0])
    for phi, lut, r in zip(phis, luts, run_outs, strict=True):
        _add_coverage(np.ascontiguousarray(phi).reshape(-1), c.reshape(-1), LUT_LOG_PHI[0], per_unit, lut.m1.astype(np.float32), lut.m2.astype(np.float32),
                      np.float32(r), lam.reshape(-1), lam2.reshape(-1))
    lam *= c
    lam2 *= c * c
    return lam, lam2


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=MATH, error_model="numpy")
def dye_statistics(lam, lam2, cover, covering, xs, tab, slope, lo, per, ap, var_scale, clump_scale, third_scale, var, third, share):
    """For every pixel of a dye layer, in one pass: what ``amount_variance``, ``third_moment`` and ``far_share`` of the layer give.

    ``tab``, ``slope``: over the coverage per covering factor ``xs`` (see ``fast.table``), the reach of the noise, the third moment,
    the reach for that, and the far share.  ``ap``: how much of the noise and of its third moment a pixel sees, over the
    reach, from ``lo`` on with ``per`` steps per µm.  ``cover``: the layer's covering factor at the pixel, which the third moment goes by.
    """
    tiny, one, zero = np.float32(1e-12), np.float32(1.0), np.float32(0.0)
    top, first, per_covering = np.float32(ap.shape[1] - 1) - np.float32(1e-4), xs[0], one / covering
    reach, moment, reach3, far = tab[0], tab[1], tab[2], tab[3]
    d_reach, d_moment, d_reach3, d_far = slope[0], slope[1], slope[2], slope[3]
    ap2, ap3 = ap[0], ap[1]
    lo2, lo3, per2, per3 = lo[0], lo[1], per[0], per[1]
    for b in prange((lam.shape[0] + BLOCK - 1) // BLOCK):
        start, end = b * BLOCK, min((b + 1) * BLOCK, lam.shape[0])
        n = end - start
        l1, l2, cv = lam[start:end], lam2[start:end], cover[start:end]
        v, t, s = var[start:end], third[start:end], share[start:end]
        x, at, seen = np.empty(n, np.float32), np.empty(n, np.int32), np.empty(n, np.float32)
        for i in range(n):
            x[i] = max(l1[i] * per_covering, first)
        search(xs, x, at)
        for i in range(n):
            k = at[i]
            d = x[i] - xs[k]
            seen[i] = min(max((reach[k] + d_reach[k] * d - lo2) * per2, zero), top)
            s[i] = far[k] + d_far[k] * d
        for i in range(n):
            k = np.int32(seen[i])
            v[i] = l2[i] * var_scale * (ap2[k] + (ap2[k + 1] - ap2[k]) * (seen[i] - np.float32(k))) + l1[i] * l1[i] * clump_scale
        for i in range(n):
            x[i] = max(max(l1[i], tiny) / max(cv[i], tiny), first)
        search(xs, x, at)
        for i in range(n):
            k = at[i]
            d = x[i] - xs[k]
            seen[i] = min(max((reach3[k] + d_reach3[k] * d - lo3) * per3, zero), top)
            t[i] = (moment[k] + d_moment[k] * d) * l2[i] * l2[i] / max(l1[i], tiny) * third_scale
        for i in range(n):
            k = np.int32(seen[i])
            t[i] *= ap3[k] + (ap3[k + 1] - ap3[k]) * (seen[i] - np.float32(k))


@parallel.one_at_a_time
@njit(cache=True, parallel=True, fastmath=MATH, error_model="numpy")
def dye_grain(amount, var, third, far, near, share, both, out):
    """Mean dye amount and noise → the amount in every pixel.  ``far``, ``near``: noise that reaches far and less far, mixed by
    ``share`` (``both``: how alike they are); without ``near``, ``far`` alone."""
    one, zero = np.float32(1.0), np.float32(0.0)
    mix = near.shape[0] > 1
    for y in prange(out.shape[0]):
        for x in range(out.shape[1]):
            v = max(var[y, x], np.float32(1e-20))  # its power of 1.5 has to stay above zero
            sd = np.sqrt(v)
            z = far[y, x]
            if mix:
                f = share[y, x]
                g = one - f
                z = (f * z + g * near[y, x]) / np.sqrt(f * f + g * g + np.float32(2.0) * f * g * both)
            out[y, x] = max(max(amount[y, x], zero) + sd * _bend(z / sd, third[y, x] / v / sd), zero)
