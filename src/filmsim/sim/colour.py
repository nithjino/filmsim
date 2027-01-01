"""Colorimetry on the app's spectral grid.

* CIE 1931 2° colour matching functions from the analytic multi-lobe fit of
  Wyman, Sloan & Shirley, "Simple Analytic Approximations to the CIE XYZ Color
  Matching Functions", JCGT 2(2), 2013.  Analytic, so no tabulated CIE data is
  bundled (MIT licence, see docs/decisions.md).
* The scene illuminant is CIE daylight D65, from the CIE's three measured components
  S0, S1 and S2 (``daylight``).  Lamps are blackbodies.
* sRGB primaries, with the white point taken from that illuminant so that
  RGB (1, 1, 1) maps exactly to the illuminant's spectrum.
"""

from __future__ import annotations

from functools import cache

import numpy as np

from ..settings import SpectralGrid, spectral_grid

H_PLANCK = 6.62607015e-34  # J·s
C_LIGHT = 2.99792458e8  # m/s
K_BOLTZMANN = 1.380649e-23  # J/K
KM = 683.0  # lm/W, maximum luminous efficacy

SRGB_PRIMARIES = ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06))
ILLUMINANT_CCT = 6504.0  # D65
# CIE daylight components S0, S1, S2 (CIE 015), 380 to 780 nm in steps of 5
DAYLIGHT_NM = np.arange(380.0, 781.0, 5.0)
DAYLIGHT = np.array([
    [
     63.4, 64.6, 65.8, 80.3, 94.8, 99.8, 104.8, 105.35, 105.9, 101.35, 96.8, 105.35, 113.9, 119.75, 125.6, 125.55,
     125.5, 123.4, 121.3, 121.3, 121.3, 117.4, 113.5, 113.3, 113.1, 111.95, 110.8, 108.65, 106.5, 107.65, 108.8, 107.05,
     105.3, 104.85, 104.4, 102.2, 100, 98, 96, 95.55, 95.1, 92.1, 89.1, 89.8, 90.5, 90.4, 90.3, 89.35,
     88.4, 86.2, 84, 84.55, 85.1, 83.5, 81.9, 82.25, 82.6, 83.75, 84.9, 83.1, 81.3, 76.6, 71.9, 73.1,
     74.3, 75.35, 76.4, 69.85, 63.3, 67.5, 71.7, 74.35, 77, 71.1, 65.2, 56.45, 47.7, 58.15, 68.6, 66.8,
     65,
    ],
    [
     38.5, 36.75, 35, 39.2, 43.4, 44.85, 46.3, 45.1, 43.9, 40.5, 37.1, 36.9, 36.7, 36.3, 35.9, 34.25,
     32.6, 30.25, 27.9, 26.1, 24.3, 22.2, 20.1, 18.15, 16.2, 14.7, 13.2, 10.9, 8.6, 7.35, 6.1, 5.15,
     4.2, 3.05, 1.9, 0.95, 0, -0.8, -1.6, -2.55, -3.5, -3.5, -3.5, -4.65, -5.8, -6.5, -7.2, -7.9,
     -8.6, -9.05, -9.5, -10.2, -10.9, -10.8, -10.7, -11.35, -12, -13, -14, -13.8, -13.6, -12.8, -12, -12.65,
     -13.3, -13.1, -12.9, -11.75, -10.6, -11.1, -11.6, -11.9, -12.2, -11.2, -10.2, -9, -7.8, -9.5, -11.2, -10.8,
     -10.4,
    ],
    [
     3, 2.1, 1.2, 0.05, -1.1, -0.8, -0.5, -0.6, -0.7, -0.95, -1.2, -1.9, -2.6, -2.75, -2.9, -2.85,
     -2.8, -2.7, -2.6, -2.6, -2.6, -2.2, -1.8, -1.65, -1.5, -1.4, -1.3, -1.25, -1.2, -1.1, -1, -0.75,
     -0.5, -0.4, -0.3, -0.15, 0, 0.1, 0.2, 0.35, 0.5, 1.3, 2.1, 2.65, 3.2, 3.65, 4.1, 4.4,
     4.7, 4.9, 5.1, 5.9, 6.7, 7, 7.3, 7.95, 8.6, 9.2, 9.8, 10, 10.2, 9.25, 8.3, 8.95,
     9.6, 9.05, 8.5, 7.75, 7, 7.3, 7.6, 7.8, 8, 7.35, 6.7, 5.95, 5.2, 6.3, 7.4, 7.1,
     6.8,
    ],
])


def _lobe(wl: np.ndarray, mu: float, s1: float, s2: float) -> np.ndarray:
    s = np.where(wl < mu, s1, s2)
    return np.exp(-0.5 * ((wl - mu) / s) ** 2)


def cmf(grid: SpectralGrid | None = None) -> np.ndarray:
    """CIE 1931 x̄ ȳ z̄ on the grid, shape (3, N)."""
    wl = (grid or spectral_grid()).wavelengths
    x = 1.056 * _lobe(wl, 599.8, 37.9, 31.0) + 0.362 * _lobe(wl, 442.0, 16.0, 26.7) - 0.065 * _lobe(wl, 501.1, 20.4, 26.2)
    y = 0.821 * _lobe(wl, 568.8, 46.9, 40.5) + 0.286 * _lobe(wl, 530.9, 16.3, 31.1)
    z = 1.217 * _lobe(wl, 437.0, 11.8, 36.0) + 0.681 * _lobe(wl, 459.0, 26.0, 13.8)
    return np.stack([x, y, z])


def blackbody(cct: float, grid: SpectralGrid | None = None) -> np.ndarray:
    """Relative spectral radiance of a blackbody, normalised to 1 at 560 nm."""
    wl = (grid or spectral_grid()).wavelengths * 1e-9

    def planck(lam):
        return lam**-5 / np.expm1(H_PLANCK * C_LIGHT / (lam * K_BOLTZMANN * cct))

    return planck(wl) / planck(560e-9)


def daylight(cct: float, grid: SpectralGrid | None = None) -> np.ndarray:
    """Relative energy of CIE daylight of this temperature (4000 to 25000 K; D50 is 5003 K), 1 at 560 nm."""
    t = 1000.0 / cct
    if cct <= 7000.0:
        x = -4.6070 * t**3 + 2.9678 * t**2 + 0.09911 * t + 0.244063
    else:
        x = -2.0064 * t**3 + 1.9018 * t**2 + 0.24748 * t + 0.237040
    y = -3.0 * x * x + 2.870 * x - 0.275
    m = 0.0241 + 0.2562 * x - 0.7341 * y
    m1, m2 = round((-1.3515 - 1.7703 * x + 5.9114 * y) / m, 3), round((0.0300 - 31.4424 * x + 30.0717 * y) / m, 3)
    return np.interp((grid or spectral_grid()).wavelengths, DAYLIGHT_NM, DAYLIGHT[0] + m1 * DAYLIGHT[1] + m2 * DAYLIGHT[2]) / 100.0


def illuminant(grid: SpectralGrid | None = None) -> np.ndarray:
    return daylight(ILLUMINANT_CCT, grid)


def rgb_to_xyz_matrix(white_xyz: np.ndarray, primaries=SRGB_PRIMARIES) -> np.ndarray:
    """RGB → XYZ for the given primaries and white (RGB (1,1,1) → white)."""
    cols = []
    for x, y in primaries:
        cols.append([x / y, 1.0, (1 - x - y) / y])
    p = np.array(cols).T
    s = np.linalg.solve(p, white_xyz)
    return p * s[None, :]


@cache
def _photon_weights_cached(start: float, end: float, step: float) -> tuple[np.ndarray, float]:
    grid = SpectralGrid(start, end, step)
    e = illuminant(grid)
    ybar = cmf(grid)[1]
    lux = KM * float(np.sum(e * ybar) * step)  # lux·s for the unscaled illuminant (W/m²/nm units)
    wl = grid.wavelengths * 1e-9
    photons = e / lux * wl / (H_PLANCK * C_LIGHT) * 1e-12 * step  # photons/µm²/(lux·s) per grid bin
    return photons, float(photons.sum())


def photons(energy: np.ndarray, grid: SpectralGrid | None = None) -> np.ndarray:
    """Photons per µm² in each grid bin for 1 lux·s of light with this (relative) spectrum of energy."""
    g = grid or spectral_grid()
    lux = KM * float(np.sum(energy * cmf(g)[1]) * g.step_nm)
    return energy / lux * g.wavelengths * 1e-9 / (H_PLANCK * C_LIGHT) * 1e-12 * g.step_nm


def illuminant_photons(grid: SpectralGrid | None = None) -> np.ndarray:
    """Photons per µm² in each grid bin for 1 lux·s of the scene illuminant."""
    g = grid or spectral_grid()
    return _photon_weights_cached(g.start_nm, g.end_nm, g.step_nm)[0]
