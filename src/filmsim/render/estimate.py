"""Characteristic-curve estimate shown in the response editor.

When the layer validates, this is the Phase 2 simulation's own large-area
curve for the layer in its film (``sim.fit.layer_curve``: behind the layers above it,
standard development, before adjacency effects).  This is what a target curve is fitted as.  For half-edited
layers that don't validate, it falls back to the Phase 1 rough model below.

Fallback: Poisson hit-threshold model per population:

* diameters ~ log-normal(mean_diameter_um, log_sigma), integrated by quantiles
* hits on a grain ~ Poisson(QE · area · photons/µm²(H))
* a grain develops when hits ≥ hits_to_develop
* density ∝ Σ per_um2 · area · P(develop), scaled so saturation = max_density

Spectral weighting is ignored in the fallback (H is treated as
555 nm-equivalent).
"""

from __future__ import annotations

import math

import numpy as np

PHOTONS_PER_UM2_PER_LUX_S = 4.09e3  # at 555 nm


def _poisson_sf(k: int, lam: np.ndarray) -> np.ndarray:
    """P(X >= k) for X ~ Poisson(lam)."""
    if k <= 0:
        return np.ones_like(lam)
    term = np.exp(-lam)
    cdf = term.copy()
    for i in range(1, k):
        term = term * lam / i
        cdf = cdf + term
    return np.clip(1.0 - cdf, 0.0, 1.0)


def estimate_curve(
    layer: dict, fog_scale: float = 1.0, log_h: np.ndarray | None = None, reversal: bool = False,
    stock: dict | None = None, roots=(),
) -> tuple[np.ndarray, np.ndarray]:
    """(log H, density above base) of one layer of ``stock``, or of one on its own in daylight; ``reversal``: reversal-processed."""
    if log_h is None:
        log_h = np.linspace(-5.0, 2.0, 141)
    try:
        return log_h, _model_curve(layer, fog_scale, log_h, reversal, stock, roots)
    except Exception:  # noqa: BLE001 - invalid/half-edited layer: rough fallback
        d = _rough_curve(layer, fog_scale, log_h)
        return log_h, float((layer.get("dye") or {}).get("max_density", 2.4)) - d if reversal else d


def _model_curve(layer: dict, fog_scale: float, log_h: np.ndarray, reversal: bool, stock: dict | None, roots) -> np.ndarray:
    from ..schema.models import EmulsionLayer, Stock
    from ..settings import spectral_grid
    from ..sim.emulsion import light_above
    from ..sim.fit import layer_curve

    lay = EmulsionLayer.model_validate(layer)
    grid = spectral_grid()
    if stock is None:
        return layer_curve(lay, lay.grain.populations, np.ones(grid.count), grid, roots, log_h, fog_scale, reversal)
    film = Stock.model_validate(stock)
    return layer_curve(lay, lay.grain.populations, light_above(film, grid, roots)[lay.id], grid, roots, log_h, fog_scale, reversal,
                       film.balance, film.lens_filter)


def daylight_shift(layer: dict, stock: dict, roots=()) -> float:
    """What to add to the log H of a target curve with exposures in daylight, to have them in the light the film is balanced for.

    Exact if all grains of the layer see the same colours, and otherwise their mean.
    """
    from ..schema.models import EmulsionLayer, Stock
    from ..settings import spectral_grid
    from ..sim.emulsion import light_above, population_models
    from ..sim.fit import STANDARD

    try:
        lay, film, grid = EmulsionLayer.model_validate(layer), Stock.model_validate(stock), spectral_grid()
        if lay.response.mode != "target" or lay.response.light != "daylight":
            return 0.0
        above = light_above(film, grid, roots)[lay.id]
        day = population_models(lay, above, grid, roots, STANDARD)
        own = population_models(lay, above, grid, roots, STANDARD, balance=film.balance, lens_filter=film.lens_filter)
        shift = float(np.mean([math.log10(a.neutral_weight / b.neutral_weight) for a, b in zip(day, own, strict=True)]))
        return round(shift, 3) if math.isfinite(shift) else 0.0  # few digits, so that a typed number is shown as it was typed
    except Exception:  # noqa: BLE001 - invalid/half-edited film, which has its own message
        return 0.0


def _rough_curve(layer: dict, fog_scale: float, log_h: np.ndarray) -> np.ndarray:
    h = 10.0 ** log_h
    grain = layer.get("grain") or {}
    pops = grain.get("populations") or []
    dmax = float((layer.get("dye") or {}).get("max_density", 2.4))
    fog = float(grain.get("fog_probability", 0.0)) * fog_scale
    q = (np.arange(16) + 0.5) / 16
    # inverse normal CDF via erfinv-free rational approximation
    z = np.sqrt(2) * np.array([_erfinv(2 * x - 1) for x in q])
    total = np.zeros_like(h)
    cap = 0.0
    for p in pops:
        try:
            mean = float(p["mean_diameter_um"])
            s = float(p.get("log_sigma", 0.3))
            n = float(p["per_um2"])
            qe = float(p.get("quantum_efficiency", 0.4))
            k = int(p.get("hits_to_develop", 4))
        except (KeyError, TypeError, ValueError):
            continue
        mu = math.log(max(mean, 1e-6)) - 0.5 * s * s
        d = np.exp(mu + s * z)
        area = math.pi * d**2 / 4
        lam = qe * area[None, :] * PHOTONS_PER_UM2_PER_LUX_S * h[:, None]
        pdev = _poisson_sf(k, lam)
        pdev = fog + (1 - fog) * pdev
        total += n * (area[None, :] * pdev).mean(axis=1)
        cap += n * float(area.mean())
    if cap <= 0:
        return np.zeros_like(log_h)
    return dmax * total / cap


def _erfinv(y: float) -> float:
    a = 0.147
    ln = math.log(1 - y * y)
    t = 2 / (math.pi * a) + ln / 2
    return math.copysign(math.sqrt(math.sqrt(t * t - ln / a) - t), y)
