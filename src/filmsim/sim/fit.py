"""Population fitting for response ``target`` mode (§3.2).

A user-drawn curve is a *target*.  The backend fits the layer's grain
populations to it, so grain and tone stay consistent: the grain you see comes
from the populations that produce the curve.

Convention: target points are ``[log10 H (lux·s of the light the film is
balanced for; of daylight without ``light: balanced``), D]``.  D is the layer's
diffuse density above base (fog included), under standard development (time,
contrast and fog scale 1) and before adjacency and DIR effects.  A target that falls with exposure is a reversal film's, so it
is fitted as reversal-processed.  ``filmsim calibrate`` prints curves in the same convention.

Fitted per population: ln(mean diameter), ln(log_sigma) and ln(per_um2),
minimising squared density error with Nelder–Mead.  ``max_density`` still
sets the saturation density through the covering factor.  Quantum efficiency
and hits_to_develop are kept, because exposure scale and threshold trade off
against diameter.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

from ..settings import SpectralGrid
from .develop import LayerDevelopment
from .emulsion import clump_model, covering_factor, is_dye, layer_opacity, population_models
from .grain import LN10, coupler_supply

BOUNDS = {"d": (0.03, 6.0), "s": (0.02, 1.5), "n": (1e-3, 1e4)}
_CACHE: dict[str, tuple[list, float]] = {}
STANDARD = LayerDevelopment(1.0, 1.0, 1.0, False)


def clear_cache() -> None:
    _CACHE.clear()


def nelder_mead(f: Callable[[np.ndarray], float], x0: np.ndarray, step: float = 0.3, iters: int = 2000, tol: float = 1e-9) -> np.ndarray:
    n = len(x0)
    pts = [np.asarray(x0, float)] + [np.asarray(x0, float) + step * np.eye(n)[i] for i in range(n)]
    vals = [f(p) for p in pts]
    for _ in range(iters):
        order = np.argsort(vals)
        pts = [pts[i] for i in order]
        vals = [vals[i] for i in order]
        if abs(vals[-1] - vals[0]) < tol:
            break
        c = np.mean(pts[:-1], axis=0)
        xr = c + (c - pts[-1])
        fr = f(xr)
        if fr < vals[0]:
            xe = c + 2 * (c - pts[-1])
            fe = f(xe)
            pts[-1], vals[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = c + 0.5 * (pts[-1] - c)
            fc = f(xc)
            if fc < vals[-1]:
                pts[-1], vals[-1] = xc, fc
            else:
                pts = [pts[0]] + [pts[0] + 0.5 * (p - pts[0]) for p in pts[1:]]
                vals = [vals[0]] + [f(p) for p in pts[1:]]
    return pts[int(np.argmin(vals))]


def layer_curve(layer, pops, above, grid, roots, log_h: np.ndarray, fog_scale: float = 1.0,
                reversal: bool = False, balance: str = "daylight", lens_filter: str = "none") -> np.ndarray:
    """Layer density above base vs log H, standard development, no inhibition."""
    if layer.response.mode == "target" and layer.response.light == "daylight":
        balance, lens_filter = "daylight", "none"
    ld = STANDARD if fog_scale == 1.0 else LayerDevelopment(1.0, 1.0, fog_scale, False)
    models = population_models(layer, above, grid, roots, ld, pops, balance=balance, lens_filter=lens_filter)
    clump = clump_model(layer, models)
    o = layer_opacity(layer)
    c0, _ = covering_factor(layer.dye.max_density, models, clump, o, is_dye(layer))
    lam = 0.0
    h = 10.0**log_h
    for m in models:
        one = m.moments(h * m.neutral_weight, reversal)[0]
        if is_dye(layer) and m.dye_limit > 0:
            one = one * coupler_supply(m.dye_limit * one / (m.per_um2 * m.mean_silver))
        lam = lam + one
    lam = o * c0 * lam
    return (clump.lam_eff(lam) if clump is not None and not is_dye(layer) else lam) / LN10


def _clamp(v: float, lo_hi: tuple[float, float]) -> float:
    return min(max(v, lo_hi[0]), lo_hi[1])


def fit_layer(layer, above: np.ndarray, grid: SpectralGrid, roots: Sequence[Path] = (),
              balance: str = "daylight", lens_filter: str = "none") -> tuple[list, float]:
    """Fitted populations (schema objects) and RMS density error."""
    pts = np.asarray(layer.response.points, float)
    pops = list(layer.grain.populations)
    if len(pts) < 2 or not pops:
        return pops, float("nan")
    key = json.dumps([layer.model_dump(mode="json", by_alias=True), np.round(above, 6).tolist(), [str(r) for r in roots], balance, lens_filter])
    if (hit := _CACHE.get(key)) is not None:  # one look-up: a refresh of the preview may clear it during an export
        return hit
    xs, ys = pts[:, 0], pts[:, 1]

    def unpack(x: np.ndarray) -> list:
        out = []
        for i, p in enumerate(pops):
            out.append(p.model_copy(update={
                "mean_diameter_um": _clamp(math.exp(x[3 * i]), BOUNDS["d"]),
                "log_sigma": _clamp(math.exp(x[3 * i + 1]), BOUNDS["s"]),
                "per_um2": _clamp(math.exp(x[3 * i + 2]), BOUNDS["n"]),
            }))
        return out

    def objective(x: np.ndarray) -> float:
        d = layer_curve(layer, unpack(x), above, grid, roots, xs, reversal=bool(ys[-1] < ys[0]), balance=balance, lens_filter=lens_filter)
        return float(np.mean((d - ys) ** 2))

    x0 = np.array([v for p in pops for v in (math.log(p.mean_diameter_um), math.log(max(p.log_sigma, 0.02)), math.log(p.per_um2))])
    best = nelder_mead(objective, x0)
    best = nelder_mead(objective, best, step=0.1)  # restart to escape a collapsed simplex
    result = (unpack(best), math.sqrt(objective(best)))
    _CACHE[key] = result
    return result
