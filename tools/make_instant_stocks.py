"""Make the stock presets for Polaroid prints, and for B&W slide film, that follow the makers' datasheets.

    python tools/make_instant_stocks.py [--fit [film …]]

Reads ``tools/film_data/<film>.json`` (traced by ``trace_datasheet.py``) and writes ``presets/stocks/`` and
``presets/development/``.  ``--fit`` fits the films again; otherwise the stored result in ``film_data/<film>.fit.json`` is used.

An instant print is made of what the developed grains don't hold back: where light fell, the dye (or the silver) stays
in the negative, and the rest moves over to the paper.  So the print is built from the grains that did *not* develop,
which is what the engine does for reversal film.  The negatives of T-55 and T-665 are made by ``make_film_stocks.py``.

Tri-X reversal film, Agfa Scala and Filmotec's UN 54 (reversed) are silver of one layer, so they are fitted the same way.  Kodak's sheet has absolute exposures and a granularity.

From the sheet:

* **Tone**: density of the print, per colour.
* **Sensitivities**, relative.
* **MTF**: T-600, T-667, T-664, T-665 and T-55.  T-669, T-690 and T-64 borrow T-600's.  Past the chart it falls as the engine does for every
  film; for T-600 that leaves 5% at 8.5 line pairs/mm, and the sheet has a resolution of 7 to 10.

Not on any sheet, so assumed: where mid-grey lies (a density of 0.75, the "neutral density" the sheets' sensitivities are for,
at the box speed), the dyes (Endura paper's), Status A for the densities, the granularity, the size of the dye clouds, grain sizes,
layer thicknesses, absorptances and the yellow filter.  The dyes and silver are taken to have no couplers and no edge effects.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

import make_colour_stocks as cs
import make_film_stocks as fs
import make_reversal_stocks as rs
import numpy as np
from make_colour_stocks import AREA, DATA, GRAINS, LAYERS, RGB
from preset_groups import ROOT, format_preset, sampled, to_fit

from filmsim.presets.library import write_atomic
from filmsim.schema.models import Development, Stock
from filmsim.sim.calibrate import analytic_granularity
from filmsim.sim.fit import nelder_mead
from filmsim.sim.pipeline import clear_cache, mean_density, prepare
from filmsim.sim.positive import dyes_for

START = {"log_sigma": [0.5, 0.5, 0.5], "per_um2": [20.0, 60.0, 150.0], "quantum_efficiency": [0.2, 0.06, 0.015]}  # at ISO 400
FOG = 0.005
CLOUD_UM = 5.0  # dye spreads on its way to the paper (assumed)
TURNS = 4


@dataclass(frozen=True)
class Film:
    id: str
    name: str
    box_iso: float
    rms: float  # RMS granularity × 1000 of the print (assumed)
    colour: bool = True
    mtf_from: str = "polaroid-600"
    balance: str = "daylight"
    process: str = "instant-print"
    scatter_um: float | None = None  # Frieser's K for a sheet without an MTF chart


FILMS = {
    "polaroid-600": Film("polaroid-600-style", "Polaroid 600 style", 640, 8.0),
    "polaroid-669": Film("polaroid-669-style", "Polaroid 669 style", 80, 8.0),
    "polaroid-690": Film("polaroid-690-style", "Polaroid 690 style", 125, 8.0),
    "polaroid-667": Film("polaroid-667-style", "Polaroid 667 style", 3000, 12.0, colour=False, mtf_from="polaroid-667"),
    "polaroid-55": Film("polaroid-55-style", "Polaroid 55 style (print)", 50, 8.0, colour=False, mtf_from="polaroid-55"),
    "polaroid-64t": Film("polaroid-64t-style", "Polaroid 64T style", 64, 8.0, balance="tungsten"),
    "polaroid-664": Film("polaroid-664-style", "Polaroid 664 style", 100, 8.0, colour=False, mtf_from="polaroid-664"),
    "polaroid-665": Film("polaroid-665-style", "Polaroid 665 style (print)", 80, 8.0, colour=False, mtf_from="polaroid-665"),
    "tri-x-reversal": Film("tri-x-reversal-style", "Tri-X Reversal style", 200, 18.0, colour=False, mtf_from="tri-x-reversal", process="bw-reversal"),
    "scala-200x": Film("agfa-scala-200x-style", "Agfa Scala 200x style", 200, 11.0, colour=False, mtf_from="scala-200x", process="bw-reversal"),
    # the granularity is that of the negative, and an upper limit
    "wolfen-un54-reversal": Film("wolfen-un54-reversal-style", "Wolfen UN54 style (slide)", 100, 12.0, colour=False, process="bw-reversal", scatter_um=fs.SCATTER["wolfen-un54"]),
}

DEVELOPMENTS = {
    f"instant-{kind}": {
        "schema_version": 1, "type": "development", "id": f"instant-{kind}", "name": f"Polaroid, {kind}", "inherits": None,
        "process": "Instant", **({"match_published": True} if kind == "negative" else {}),
        "push_pull_stops": 0, "time_scale": 1.0, "contrast_scale": 1.0, "fog_scale": 1.0, "dir_scale": 1.0,
        "developer": {"name": fs.REAGENT, "exhaustion": 0.0, "exhaustion_spread_um": 60, "solvent_action": 0.0},
        "reversal": kind == "print", "layer_overrides": {},
    }
    for kind in ("print", "negative")
}
DEVELOPMENTS["bw-reversal"] = DEVELOPMENTS["instant-print"] | {
    "id": "bw-reversal", "name": "B&W reversal", "process": "B&W reversal",
    "developer": DEVELOPMENTS["instant-print"]["developer"] | {"name": "B&W reversal"}}
PRINT = Development.model_validate(DEVELOPMENTS["instant-print"])


def is_print(name: str) -> bool:
    return FILMS[name].process == "instant-print"


def development(name: str) -> Development:
    return Development.model_validate(DEVELOPMENTS[FILMS[name].process])


def slide_iso(x: np.ndarray, d: np.ndarray) -> float:
    """ISO 2240 speed from a falling curve: 0.2 and 2.0 above the lowest density.

    A curve that doesn't get that dark: instead of the 2.0, where a straight line from the first point just touches it.
    """
    low = float(np.interp(-d[-1] - 0.2, -d, x))
    high = float(np.interp(-d[-1] - 2.0, -d, x))
    if d[0] < d[-1] + 2.0:
        left = x < low - 0.1
        high = float(x[left][np.argmax((d[left] - d[-1] - 0.2) / (low - x[left]))])
    return 10 / 10 ** ((low + high) / 2)


def tone(name: str, data: dict) -> tuple[np.ndarray, np.ndarray]:
    """(log H, N×3 or N×1 density), falling, with the unexposed print continued to the left."""
    ch = data["charts"]["tone"]["curves"]
    names = RGB if FILMS[name].colour else ("print",)
    x = cs.curve(ch[names[0]])[0]
    d = np.stack([np.minimum.accumulate(np.interp(x, *cs.curve(ch[c]))) for c in names], axis=1)
    if is_print(name):  # the others have absolute exposures
        x = x + fs.instant_shift(x, d[:, len(names) // 2], FILMS[name].box_iso)
    elif name != "tri-x-reversal":  # Scala's are printed over exposures from 0.001 to 1000 lux·s, 1.7 log units off its speed; UN 54's are relative
        x = x + math.log10(slide_iso(x, d[:, 0]) / FILMS[name].box_iso)
    dark = x[0] - np.arange(1.5, 0.0, -0.3)
    return np.concatenate([dark, x]), np.concatenate([np.repeat(d[:1], len(dark), axis=0), d])


def dyes() -> dict[str, np.ndarray]:
    """Per layer, at a peak of 1: those of Kodak's Endura paper."""
    curves = cs.load("endura-premier")["charts"]["dyes"]["curves"]
    out = {c: np.maximum(cs.on_grid(curves[rs.DYE[c]]), 0.0) for c in RGB}
    return {c: v / v.max() for c, v in out.items()}


def amounts(name: str, data: dict) -> tuple[np.ndarray, np.ndarray]:
    """(log H, what each layer has to leave in the print): dye that gives the sheet's densities, or silver."""
    x, want = tone(name, data)
    want = want - want[-1]
    if not FILMS[name].colour:
        return x, want
    spectra = np.array([dyes()[c] for c in RGB])
    return x, np.maximum(dyes_for(lambda q: rs.status_a(q @ spectra), want), 0.0)


def emulsion(c: str, fit: dict, sens: dict, dye: dict, mtf: list, **more) -> dict:
    f = fit["layers"][c]
    return {
        "id": LAYERS.get(c, "emulsion"), "role": "emulsion", **more,
        "sensitivity": {"native_blue": 0.0, "sensitised": sens},
        "grain": {"shape": "tabular", "fog_probability": FOG, "populations": [
            {"id": i, "mean_diameter_um": d, "log_sigma": s, "per_um2": n, "quantum_efficiency": q, "hits_to_develop": 4, "aspect_ratio": a}
            for i, (d, a), s, n, q in zip(("fast", "medium", "slow"), GRAINS.get(c, GRAINS["G"]), f["log_sigma"], f["per_um2"],
                                          f["quantum_efficiency"], strict=True)]},
        "response": {"mode": "emergent"},
        "dye": dye | {"max_density": f["max_density"], "masking_coupler": None},
        "mtf": {"mode": "sampled", "points": mtf},
    }


def stock(name: str, data: dict, fit: dict) -> dict:
    film = FILMS[name]
    if film.scatter_um is None:
        x, y = cs.curve(cs.load(film.mtf_from)["charts"]["mtf"]["curves"]["all"])
        x, y = x.tolist(), y / 100
    if film.colour:
        sens, dye = cs.photon_sensitivities(data), dyes()
        mtf = [[a, round(min(float(b), 1.0), 3)] for a, b in zip(x, y / cs.disc_mtf(CLOUD_UM, np.array(x)), strict=True)]
        layers = []
        for c, colour, forms in (("B", "Blue", "yellow"), ("G", "Green", "magenta"), ("R", "Red", "cyan")):
            layers.append(emulsion(c, fit, sampled(sens[c]), {"forms": forms, "spectral_density": sampled(dye[c]), "cloud_radius_um": CLOUD_UM}, mtf,
                                   label=f"{colour}-sensitive, lets go of {forms} dye", thickness_um=cs.THICKNESS[c], absorptance=cs.ABSORPTANCE[c]))
            if c == "B":
                layers.append({"id": "yellow_filter", "role": "filter", "label": "Yellow filter", "thickness_um": 1.0,
                               "transmittance": sampled(cs.yellow_filter()), "removed_in_processing": True})
    else:
        ((_, points),) = data["charts"]["log_sensitivity"]["curves"].items()
        layers = [emulsion("one", fit, {"model": "sampled", "start_nm": 380, "step_nm": 5, "values": fs.photon_sensitivity(points)},
                           {"forms": "silver", "spectral_density": {"model": "neutral", "value": 1.0}, "cloud_radius_um": 0.0},
                           [] if film.scatter_um else [[a, round(min(float(b), 1.0), 3)] for a, b in zip(x, y, strict=True)], label="Panchromatic emulsion", thickness_um=10.0)]
        if film.scatter_um:
            layers[0]["mtf"] = {"mode": "derived", "scatter_um": film.scatter_um}
    return {
        "schema_version": 1, "type": "stock", "id": film.id, "name": film.name, "inherits": None,
        "kind": "film", "process_type": "colour_reversal" if film.colour else "bw_reversal", "box_iso": film.box_iso,
        **({} if film.balance == "daylight" else {"balance": film.balance, "daylight_filter_ev": cs.DAYLIGHT_FILTER[name]}),
        "base": {**({"material": "rc_paper", "thickness_um": 220} if is_print(name) else {"material": "triacetate", "thickness_um": 125}), "base_density": round(float(tone(name, data)[1][-1].mean()), 3),
                 "antihalation": {"type": "dyed_base", "strength": 0.9}, "halation": {"mode": "derived", "back_reflectance": 0.04}},
        "layers": layers, "couplers": {"dir": []},
        "optics": {"halation": True, "mtf": True, "light_path": True},
        **({"scan_profile": {"mode": "dyes"}} if film.colour else {}),
    }


def errors(name: str, data: dict, fit: dict) -> np.ndarray:
    """The finished stock's density less the sheet's, on the sheet's exposures; above paper white, as that is taken as neutral."""
    x, want = tone(name, data)
    fm = prepare(Stock.model_validate(stock(name, data, fit)), development(name))
    got = rs.film_status_a(fm, x) if FILMS[name].colour else mean_density(fm, x)[0][:, None]
    return (got - got[-1]) - (want - want[-1])


def silver_rms(name: str, fm) -> float:
    """σ_D of a B&W print or slide at a density of 1.0, above the base for a print."""
    x = np.linspace(1.5, -5.0, 500)
    d = mean_density(fm, x)[0]
    return analytic_granularity(fm, float(np.interp(1.0 + (d[0] if is_print(name) else 0.0), d, x)))


def fit_film(name: str, data: dict) -> dict:
    film, (x, want), dev = FILMS[name], amounts(name, data), development(name)
    h, names = 10.0**x, RGB if film.colour else ("one",)
    peak = {c: float(s.max()) for c, s in cs.photon_sensitivities(data).items()} if film.colour else {"one": 1.0}
    fit = {"layers": {c: {k: list(v) for k, v in START.items()} | {"max_density": round(float(want[0, i]) / (1 - FOG), 3)} for i, c in enumerate(names)}}
    for c in names:
        fit["layers"][c]["quantum_efficiency"] = [min(q * film.box_iso / 400 / peak[c], 1.0) for q in START["quantum_efficiency"]]
    goal = film.rms / 1000
    for turn in range(TURNS):
        fm = prepare(Stock.model_validate(stock(name, data, fit)), dev)
        for i, c in enumerate(names):
            m, f = fm.layers[fm.index(LAYERS.get(c, "emulsion"))], fit["layers"][c]

            def run(p, m=m, dmax=f["max_density"]):
                s, n, q = np.clip(np.exp(p[:3]), 0.15, 0.8), np.clip(np.exp(p[3:6]), 0.1, 2000), np.clip(np.exp(p[6:9]), 1e-6, 1.0)
                pops = [type(o)(o.id, float(b), o.mean_d, float(a), float(e), o.k, o.fog, o.weights, o.tail_blue, o.tail_red, o.thickness, balanced_weight=o.balanced_weight)
                        for o, a, b, e in zip(m.pops, s, n, q, strict=True)]
                cover = dmax / sum(o.per_um2 * o.mean_silver for o in pops)
                left = [1.0 - o.p_develop(h * o.neutral_weight) for o in pops]
                amount = sum(o.per_um2 * (u * o.silver) @ o.w for o, u in zip(pops, left, strict=True)) * cover
                var = sum(o.per_um2 * (u * o.silver**2) @ o.w for o, u in zip(pops, left, strict=True)) * cover**2 / AREA
                return amount, np.sqrt(var), (s, n, q)

            def loss(p, i=i, run=run, start0=np.log(np.r_[START["log_sigma"], START["per_um2"]]), goal=goal):
                amount, sd, _ = run(p)
                return float(np.mean((amount - want[:, i]) ** 2) + (0.05 * np.log(np.interp(-1.0, -amount, sd) / goal)) ** 2
                             + 1e-6 * ((p[:6] - start0) ** 2).sum())

            p = np.log([*f["log_sigma"], *f["per_um2"], *f["quantum_efficiency"]])
            for step in (0.5, 0.2, 0.1) if turn == 0 else (0.1,):
                p = nelder_mead(loss, p, step=step, iters=900, tol=1e-10)
            amount, _, (s, n, q) = run(p)
            f |= {k: [float(f"{v:.4g}") for v in a] for k, a in (("log_sigma", s), ("per_um2", n), ("quantum_efficiency", q))}
            f["max_density"] = round(f["max_density"] * float(want[0, i] / amount[0]), 3)
        clear_cache()
        fm = prepare(Stock.model_validate(stock(name, data, fit)), dev)
        seen = (rs.visual_rms(fm) if film.colour else silver_rms(name, fm)) * 1000
        goal *= (film.rms / seen) ** 0.8
        print(name, turn, "error", np.abs(errors(name, data, fit)).max(axis=0).round(3), "RMS", round(seen, 2), flush=True)
        clear_cache()
    return fit


def main() -> None:
    refit = to_fit(FILMS)
    for pid, dev in DEVELOPMENTS.items():
        write_atomic(ROOT / "presets/development" / f"{pid}.json", format_preset(dev))
    for name, film in FILMS.items():
        if refit and name not in refit:
            continue  # so that films can be fitted at the same time
        data, path = cs.load(name), DATA / f"{name}.fit.json"
        if name in refit:
            path.write_text(json.dumps(fit_film(name, data), indent=1) + "\n", encoding="utf-8", newline="\n")
        fit = json.loads(path.read_text(encoding="utf-8"))
        write_atomic(ROOT / "presets/stocks" / f"{film.id}.json", format_preset(stock(name, data, fit)))


if __name__ == "__main__":
    main()
