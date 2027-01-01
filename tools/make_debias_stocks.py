"""Make the neutral ("debias") films: grain and development of ordinary film, with the colours and tones of the RAW.

    python tools/make_debias_stocks.py [--fit [id …]]

``--fit`` fits the grains again, which now finds others than the stored ones; otherwise the stored result in ``film_data/<id>.fit.json`` is used.

Three things give a film its own colours and tones, and each is made neutral here:

* **What the layers see.**  The B&W film sees luminance.  The colour film's layers see mixtures of red, green and blue that can be
  had without negative sensitivities, and the stock's scan profile separates them, on light and not on densities, as the matrix
  of a digital camera does.  So the colours don't depend on how RGB is turned into spectra.  No such sensitisers exist.
* **The dyes.**  Each stops its own third of the spectrum evenly and nothing of the rest, so there is no mask,
  no crosstalk between the dyes and no DIR coupler.
* **The tone curve.**  The grains are fitted, with the developer's exhaustion, until the neutral scan gives back the
  light that came in.  All colour layers have the same grains, so greys stay grey at every exposure.

The number of grains then sets the granularity, which is chosen (``Film.rms``) and not measured.
"""

from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass

import numpy as np
from preset_groups import ROOT, development, format_preset, sampled, to_fit

from filmsim.presets.library import write_atomic
from filmsim.schema.models import Development, Scan, Stock
from filmsim.settings import spectral_grid
from filmsim.sim import colour, upsample
from filmsim.sim.calibrate import calibrate, channel_granularity
from filmsim.sim.fit import nelder_mead
from filmsim.sim.pipeline import clear_cache, mean_density, prepare, reference_curve, scan_profile
from filmsim.sim.positive import view
from filmsim.sim.printing import EDGE_NM, FILTER_EDGES
from filmsim.sim.scan import LUMA, set_up

DATA = ROOT / "tools/film_data"
ISO = 100
WL = np.arange(380, 781, 5)
STOPS = np.linspace(-6.0, 3.5, 39)  # around mid-grey, for the fit
CUT = 0.2  # of a sensitivity's peak
SILVER_NOISE = 2.0  # opaque grains against dye of the same density, at a net density of 1, roughly
ITERS = 500
WIDEST = 0.8  # log_sigma
BLACK = 0.001  # light that counts as black


@dataclass(frozen=True)
class Film:
    id: str
    name: str
    process: str
    development: str  # the one it is fitted in
    max_density: float
    gradient: float
    rms: float  # × 1000, 48 µm aperture, net density 1.0
    sizes: tuple[float, ...]  # µm, mean diameter of each population: ordinary fine-grained film
    aspects: tuple[float, ...]  # diameter ÷ thickness: thin fast grains add little density each
    area: float  # µm² of grains per µm² of a layer, within what the films made from datasheets have
    cloud_um: float = 0.0
    dye_limits: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0)  # few couplers around the fast grains, as in real negatives


FILMS = (
    Film("generic-pan-debias-100", "Generic pan debias 100", "bw_negative", "d76-standard", 3.0, 0.6, 7.5, (0.8, 0.5, 0.35, 0.28), (10.0, 4.0, 2.0, 1.0), 90.0),
    Film("generic-debias-100", "Generic debias 100", "colour_negative", "c41-standard", 3.2, 0.6, 5.0, (0.85, 0.55, 0.38, 0.28), (12.0, 5.0, 2.5, 1.5), 200.0, 1.4, (8.0, 3.0, 1.0, 0.0)),
    Film("generic-debias-slide-100", "Generic debias slide 100", "colour_reversal", "e6-standard", 3.8, 1.0, 8.0, (0.6, 0.45, 0.35, 0.28), (1.0, 1.0, 1.0, 1.0), 25.0, 2.0),
)


def layers_see() -> tuple[np.ndarray, np.ndarray]:
    """(sensitivities of the red, green and blue layer on ``WL``, equal for grey light; matrix from their light to linear sRGB).

    Curves that see red, green or blue alone go below zero.  So each layer also sees as little as possible of the other two, enough to
    lift its curve above zero, and the scan's matrix takes that out again.  What is left below zero (``CUT`` of the peak) is
    cut off: a small error in colour, for less of the grain that the matrix adds.
    """
    see = upsample._observer(spectral_grid())  # light → linear sRGB
    steps, curves = np.arange(0.0, 1.5, 0.01), []
    for c in range(3):
        p, q = (see[k] for k in range(3) if k != c)
        found = []
        for a in steps:
            v = see[c] + a * p + steps[:, None] * q
            ok = np.flatnonzero(v.min(axis=1) >= -CUT * v.max(axis=1))
            if ok.size:
                found.append(((a * a + steps[ok[0]] ** 2) / (1 + a + steps[ok[0]]) ** 2, v[ok[0]]))
        v = np.maximum(min(found, key=lambda f: f[0])[1], 0.0)
        curves.append(v / v.sum())
    curves = np.array(curves)
    ax = np.array([0.0, 0.05, 0.15, 0.35, 0.65, 1.0])
    rgb = np.stack(np.meshgrid(ax, ax, ax), axis=-1).reshape(-1, 3)
    rgb = rgb[rgb.max(axis=1) >= 0.35]
    up = upsample.choose("jakob_hanika")[0]  # the app's default; any spectra of the same colours give nearly the same
    seen = np.stack([up.exposure(rgb, v) for v in curves], axis=1)
    vivid = 1.0 - rgb.min(axis=1) / rgb.max(axis=1)
    w = np.sqrt(np.exp(-2.0 * vivid**2) + 0.1)[:, None] / (rgb.max(axis=1, keepdims=True) + 0.1)
    matrix = np.empty((3, 3))
    for c in range(3):  # rows add up to 1, so greys stay
        m = np.linalg.lstsq((seen[:, :2] - seen[:, 2:]) * w, (rgb[:, c : c + 1] - seen[:, 2:]) * w, rcond=None)[0][:, 0]
        matrix[c] = m[0], m[1], 1.0 - m.sum()
    return curves / colour.illuminant_photons(spectral_grid()), matrix


def sees_luminance() -> np.ndarray:
    return np.maximum(LUMA @ upsample._observer(spectral_grid()), 0.0) / colour.illuminant_photons(spectral_grid())


def layer(film: Film, lid: str, label: str, sensitivity: np.ndarray, dye: dict) -> dict:
    pops = [{"id": f"p{i + 1}", "mean_diameter_um": d, "log_sigma": 0.5, "per_um2": 1.0, "quantum_efficiency": 0.1, "hits_to_develop": 4,
             "aspect_ratio": film.aspects[i], "dye_limit": film.dye_limits[i]} for i, d in enumerate(film.sizes)]
    return {"id": lid, "role": "emulsion", "label": label, "thickness_um": 8.0 if film.process == "bw_negative" else 4.0,
            "sensitivity": {"native_blue": 0.0, "sensitised": sampled(sensitivity, 6, 1e-6)},
            "grain": {"shape": "cubic", "fog_probability": 0.001, "populations": pops},
            "response": {"mode": "emergent"},
            "dye": dye | {"max_density": film.max_density, "cloud_radius_um": film.cloud_um, "masking_coupler": None},
            "mtf": {"mode": "derived"}}


def blank(film: Film) -> dict:
    """The film before its grains are fitted."""
    channels, matrix = layers_see()
    if film.process == "bw_negative":
        s = sees_luminance()
        layers = [layer(film, "emulsion", "Panchromatic, sees luminance", s / s.max(), {"forms": "silver", "spectral_density": {"model": "neutral", "value": 1.0}})]
    else:
        top = max(s.max() for s in channels)
        lo, hi = (1.0 / (1.0 + np.exp(-(WL - e) / EDGE_NM)) for e in FILTER_EDGES)
        rows = (("blue", "yellow", channels[2], 1.0 - lo), ("green", "magenta", channels[1], lo * (1.0 - hi)), ("red", "cyan", channels[0], hi))
        layers = [layer(film, i, f"{i.capitalize()}-sensitive, forms {dye} dye", s / top, {"forms": dye, "spectral_density": sampled(d, 6, 1e-6)}) for i, dye, s, d in rows]
    out = {"schema_version": 1, "type": "stock", "id": film.id, "name": film.name, "inherits": None, "kind": "film", "process_type": film.process, "box_iso": ISO,
           "base": {"material": "triacetate", "thickness_um": 125, "base_density": 0.05, "antihalation": {"type": "dyed_base", "strength": 0.7},
                    "halation": {"mode": "derived", "back_reflectance": 0.04}},
           "layers": layers, "couplers": {"dir": []}}
    if film.process != "bw_negative":
        out["scan_profile"] = {"mode": "matrix", "acts_on": "light"} | {c: [round(float(v), 4) for v in row] for c, row in zip("rgb", matrix, strict=True)}
    return out


def scanned(stock: dict, dev: Development, stops: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(linear light N×3 that the neutral scan shows for greys, before the display's shoulder; the scan's gradients)."""
    fm = prepare(Stock.model_validate(stock), dev)
    ref = reference_curve(fm)
    d = mean_density(fm, ref.log_h_mid + stops * math.log10(2.0))[0].reshape(len(stops), -1) * np.ones(3)
    su = set_up(ref, Scan(), None, None, scan_profile(fm)[0], view(fm, ref.d_clear)[0])
    above = d - su.offset
    if not su.invert:
        return (10.0**-above if su.view is None else su.view(above)), ref.gamma
    black = su.black(su.shift)
    return (0.18 * 10.0 ** ((above * su.slope) @ su.matrix.T - su.shift) - black) * 0.18 / (0.18 - black), ref.gamma


def fitted(film: Film) -> dict[str, list]:
    """What the fit finds for the populations, the same in every layer."""
    stock, dev = blank(film), development(film.development)
    n = len(film.sizes)
    slide = film.process == "colour_reversal"
    stops = STOPS[STOPS <= math.log2(1 / 0.18) + 0.01] if slide else STOPS
    light = 0.18 * 2.0**stops
    # one layer stands for all, as they are alike: it is much faster.  Silver as an even grey dye, which has the same tones
    one = stock | {"layers": copy.deepcopy(stock["layers"][-1:]), "scan_profile": None}
    silver = film.process == "bw_negative"
    if silver:
        one["layers"][0]["dye"]["forms"] = "custom"
    rms = film.rms / (SILVER_NOISE if silver else 1.0)
    area = np.array(film.sizes) ** 2

    def put(s: dict, x: np.ndarray) -> None:
        share = np.exp(x[2 * n :] - x[2 * n :].max())
        for lay in s["layers"]:
            for i, p in enumerate(lay["grain"]["populations"]):
                p["quantum_efficiency"] = float(f"{min(math.exp(x[i]), 1.0):.4g}")
                p["log_sigma"] = float(f"{min(max(math.exp(x[n + i]), 0.1), WIDEST):.4g}")
                p["per_um2"] = float(f"{film.area * share[i] / share.sum() / area[i]:.4g}")

    def error(x: np.ndarray) -> float:
        put(one, x)
        clear_cache()
        y, gamma = scanned(one, dev, stops)
        off = np.log2((np.maximum(y[:, 0], 0.0) + BLACK) / (light + BLACK))
        out = np.mean(off**2) + 4.0 * (abs(gamma[0]) - film.gradient) ** 2 + 0.05 * sum(max(v, 0.0) ** 2 for v in x[:n])
        return float(out + 0.1 * max(math.log(noise() / rms), 0.0) ** 2)

    def noise() -> float:
        fm = prepare(Stock.model_validate(one), dev)
        ref = reference_curve(fm)
        d = ref.density[:, 0] - ref.d_clear[0]
        at = np.interp(1.0, d[::-1], ref.log_h[::-1]) if slide else np.interp(1.0, d, ref.log_h)
        return float(channel_granularity(fm, at)[0]) * 1000

    x = np.r_[np.log(np.geomspace(0.1, 0.003, n) if not slide else np.geomspace(0.3, 0.01, n)), np.log(np.full(n, 0.6)), np.zeros(n) if slide else np.log(np.array(film.aspects) / film.sizes)]
    for step in (0.6, 0.3, 0.1):
        x = nelder_mead(error, x, step=step, iters=ITERS, tol=1e-8)
        print(f"  {film.id}: {error(x):.5f}, noise {noise():.1f}", flush=True)
    put(stock, x)
    # more and smaller specks for the same density: noise falls with the root of the number
    for _ in range(4):
        clear_cache()
        got = calibrate(Stock.model_validate(stock), dev).rms_granularity * 1000
        for lay in stock["layers"]:
            for p in lay["grain"]["populations"]:
                p["per_um2"] = float(f"{p['per_um2'] * (got / film.rms) ** 2:.4g}")
    return {k: [p[k] for p in stock["layers"][0]["grain"]["populations"]] for k in ("log_sigma", "per_um2", "quantum_efficiency")}


def main() -> None:
    refit = to_fit([f.id for f in FILMS])
    for film in FILMS:
        if refit and film.id not in refit:
            continue
        path = DATA / f"{film.id}.fit.json"
        if film.id in refit:
            path.write_text(json.dumps(fitted(film), indent=1) + "\n", encoding="utf-8", newline="\n")
        stock, fit = blank(film), json.loads(path.read_text(encoding="utf-8"))
        for lay in stock["layers"]:
            for i, p in enumerate(lay["grain"]["populations"]):
                p |= {k: v[i] for k, v in fit.items()}
        write_atomic(ROOT / "presets/stocks" / f"{film.id}.json", format_preset(stock))
        clear_cache()
        dev = development(film.development)
        cal = calibrate(Stock.model_validate(stock), dev)
        stops = np.arange(-7, 5)
        y, gamma = scanned(stock, dev, stops)
        print(film.id, "ISO", round(cal.iso), "RMS", round(cal.rms_granularity * 1000, 1), "gradient", gamma.round(3), "D", round(cal.d_min, 2), round(cal.d_max, 2))
        print("  stops off:", dict(zip(stops.tolist(), np.log2(np.maximum(y[:, 1], 1e-6) / (0.18 * 2.0**stops)).round(2).tolist(), strict=True)))
        print("  ", [(p["mean_diameter_um"], p["log_sigma"], p["per_um2"], p["quantum_efficiency"]) for p in stock["layers"][0]["grain"]["populations"]])


if __name__ == "__main__":
    main()
