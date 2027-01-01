"""Make the colour reversal (slide) stock presets that follow a maker's datasheet.

    python tools/make_reversal_stocks.py [--fit [film …]]

Reads ``tools/film_data/<film>.json`` (traced by ``trace_datasheet.py``) and writes
``presets/stocks/``.  ``--fit`` fits the films again; otherwise the stored result in
``film_data/<film>.fit.json`` is used.  Shares its groundwork with ``make_colour_stocks.py``.

From the sheet:

* **Tone** (Status A, daylight): turned into the amount of each dye, which the grains are fitted to.
* **Dyes**: each one's own spectrum.  Slide film has no masks.
* **Sensitivities**: as measured, so behind the layers above; the light path is divided out again.
* **MTF**: one curve for the film, or one per layer (Ektachrome), split into a blur and the couplers' edge effect, which gives the couplers their
  strength.  100% stands for coarse detail.
* **Granularity**: the RMS value, taken as a visual reading through all layers.  The Ektachrome sheets have one per Status A channel.
* **What is grey**: Kodak's sheets show a neutral made of the three dyes; Fujifilm's don't (see ``sim/positive.py``).
* **D-min**: from the tone chart.  It has no spectrum there, so it is taken as neutral.

Not on any sheet, so assumed: which layer inhibits which (as for the negatives), that the couplers don't run out, the first developer's fog, the yellow filter, absorptances, layer thicknesses, and the size of the grains
and dye clouds.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

import make_colour_stocks as cs
import numpy as np
import preset_groups
from make_colour_stocks import (
    AREA,
    DATA,
    GRAINS,
    GRID,
    LAYERS,
    RGB,
    SHARES,
    SPREAD_UM,
)
from preset_groups import ROOT, format_preset, sampled, to_fit

from filmsim.presets.library import write_atomic
from filmsim.schema.models import Development, Stock
from filmsim.settings import spectral_grid
from filmsim.sim import colour
from filmsim.sim.densitometry import status_a
from filmsim.sim.emulsion import neutral_phi
from filmsim.sim.fit import nelder_mead
from filmsim.sim.grain import LN10, coupler_supply
from filmsim.sim.pipeline import clear_cache, covering, mean_density, prepare
from filmsim.sim.positive import dyes_for

DYE = {"R": "C", "G": "M", "B": "Y"}  # the layer that records a colour → its dye
FOG = 0.005  # grains the first developer develops without light (assumed; pushing raises it, which lowers D-max)
SIZE = 0.6  # grains against those of the ISO 400 negatives (assumed)
CLOUD_UM = {"B": 1.8, "G": 2.1, "R": 2.4}  # assumed: nobody has published those of slide film
TURNS = 11
LOG_H_SHIFT = {"Fujichrome T64 Professional [RTP]": 0.41}  # its chart would make it ISO 164 instead of 64
FRESH = (2, 5)  # turns that also search from the start values
SETTLE = 4  # last turns, with the couplers left alone
START = {"log_sigma": [0.5, 0.5, 0.5], "per_um2": [20.0, 60.0, 150.0], "quantum_efficiency": [0.2, 0.06, 0.015]}


@dataclass(frozen=True)
class Film:
    id: str
    name: str
    box_iso: float
    sheet: str
    base_um: float = 127
    maker: str = "Fujifilm"
    process: str = "e6-standard"
    balance: str = "daylight"
    lens_filter: str | None = None
    material: str = "triacetate"
    hits: float = 4  # a grain needs this many photons: more make a steeper curve


FILMS = {
    "velvia-50": Film("velvia-50-style", "Velvia 50 style", 50, "AF3-0221E2 (2007)"),
    "velvia-100": Film("velvia-100-style", "Velvia 100 style", 100, "for RVP100"),
    "provia-100f": Film("provia-100f-style", "Provia 100F style", 100, "AF3-036E (2000)"),
    "astia-100f": Film("astia-100f-style", "Astia 100F style", 100, "AF3-149E (2003)"),
    "kodachrome-25": Film("kodachrome-25-style", "Kodachrome 25 style", 25, "E-55 (2009)", maker="Kodak", process="k14-standard"),
    "kodachrome-64": Film("kodachrome-64-style", "Kodachrome 64 style", 64, "E-55 (2009)", maker="Kodak", process="k14-standard"),
    "kodachrome-200": Film("kodachrome-200-style", "Kodachrome 200 style", 200, "E-55 (2009)", maker="Kodak", process="k14-standard"),
    "provia-400x": Film("provia-400x-style", "Provia 400X style", 400, "AF3-0213E (2006)"),
    "velvia-100f": Film("velvia-100f-style", "Velvia 100F style", 100, "AF3-148E"),
    "sensia-100": Film("sensia-100-style", "Sensia 100 style", 100, "AF3-091E"),
    "fujichrome-100ix": Film("fujichrome-100ix-style", "Fujichrome 100ix style (APS)", 100, "163Ai079A (1997)", base_um=cs.APS_BASE_UM, material=cs.APS_BASE),
    "t64": Film("t64-style", "Fujichrome T64 style", 64, "AF3-178E (2005)", balance="tungsten"),
    "ektachrome-e100": Film("ektachrome-e100-style", "Ektachrome E100 style", 100, "5294/7294", maker="Kodak"),
    "ektachrome-100d": Film("ektachrome-100d-style", "Ektachrome 100D style", 100, "H-1-5285 (2000)", maker="Kodak"),
    "ektachrome-64t": Film("ektachrome-64t-style", "Ektachrome 64T style", 64, "H-1-7280 (2005)", maker="Kodak", balance="tungsten"),
    "rsx-ii-50": Film("agfachrome-rsx-ii-50-style", "Agfachrome RSX II 50 style", 50, "F-PF-E4 (2004)", maker="Agfa", base_um=120),
    "rsx-ii-100": Film("agfachrome-rsx-ii-100-style", "Agfachrome RSX II 100 style", 100, "F-PF-E4 (2004)", maker="Agfa", base_um=120),
    "rsx-ii-200": Film("agfachrome-rsx-ii-200-style", "Agfachrome RSX II 200 style", 200, "F-PF-E4 (2004)", maker="Agfa", base_um=120),
    "aerochrome": Film("aerochrome-style", "Kodak Aerochrome infrared style", 40, "AS-77", base_um=102, maker="Kodak", lens_filter="12", material="polyester (ESTAR)", hits=12),
}


def shoulder(x: np.ndarray, a: np.ndarray, b: np.ndarray, d_max: float | None) -> np.ndarray:
    """The curve at ``x``. Where the sheet cuts it off while it still rises, it bends smoothly to an assumed ``d_max``."""
    d = np.interp(x, a, b)
    if d_max is None:
        return d
    slope, room = (b[0] - b[3]) / (a[3] - a[0]), d_max - b[0]
    return np.where(x < a[0], d_max - room * np.exp(np.minimum(slope * (x - a[0]) / room, 0.0)), d)


def tone(data: dict) -> tuple[np.ndarray, np.ndarray]:
    """(log H, N×3 Status A density), falling, with the unexposed film continued to the left."""
    ch = data["charts"]["tone"]["curves"]
    x = cs.curve(ch["G"])[0]
    d = np.stack([np.minimum.accumulate(shoulder(x, *cs.curve(ch[c]), data.get("assumed_d_max", {}).get(c))) for c in RGB], axis=1)
    x = x + LOG_H_SHIFT.get(data["film"], 0.0)
    dark = x[0] - np.arange(1.5, 0.0, -0.3)
    return np.concatenate([dark, x]), np.concatenate([np.repeat(d[:1], len(dark), axis=0), d])


def dyes(data: dict) -> dict[str, np.ndarray]:
    curves = data["charts"]["dyes"]["curves"]
    out = {c: np.maximum(cs.on_grid(curves[DYE[c]]), 0.0) for c in RGB}
    return {c: v / v.max() for c, v in out.items()} if "neutral" in curves else out  # others are at a peak of 1 already


def neutral(data: dict) -> list[float] | None:
    """Status A densities (R, G, B) of the sheet's visual neutral, green = 1."""
    curves = data["charts"]["dyes"]["curves"]
    if "neutral" not in curves:
        return None
    d = status_a(cs.on_grid(curves["neutral"]))
    return [round(float(v), 3) for v in d / d[1]]


def base_density(data: dict) -> float:
    return float(tone(data)[1][-1].mean())


def dye_amounts(data: dict) -> tuple[np.ndarray, np.ndarray]:
    """(log H, N×3 amounts of the red, green and blue layers' dyes) that give the sheet's curves above D-min."""
    x, want = tone(data)
    return x, amounts_for(data, want - want[-1])


def amounts_for(data: dict, want: np.ndarray) -> np.ndarray:
    """Dye, spread evenly, that gives these Status A densities above D-min."""
    spectra = np.array([dyes(data)[c] for c in RGB])
    return np.maximum(dyes_for(lambda q: status_a(q @ spectra), want), 0.0)


def development(name: str = "velvia-50") -> Development:
    return preset_groups.development(FILMS[name].process)


def stock(name: str, data: dict, fit: dict) -> dict:
    film, sens, dye = FILMS[name], cs.photon_sensitivities(data), dyes(data)
    labels = {"B": ("Blue-sensitive, forms yellow dye", "yellow"), "G": ("Green-sensitive, forms magenta dye", "magenta"),
              "R": ("Red-sensitive, forms cyan dye", "cyan")}
    if film.lens_filter:
        labels = {"B": ("Green-sensitive, forms yellow dye", "yellow"), "G": ("Red-sensitive, forms magenta dye", "magenta"),
                  "R": ("Infrared-sensitive, forms cyan dye", "cyan")}
    layers = []
    for c in cs.order(data):
        f = fit["layers"][c]
        radius = CLOUD_UM[c]
        x, y = cs.mtf_curve(data, c)
        light = y / 100 / cs.disc_mtf(radius, x) / np.array(fit["edge"][c])  # the couplers and the dye clouds make their own part
        layers.append({
            "id": LAYERS[c], "role": "emulsion", "label": labels[c][0], "thickness_um": cs.THICKNESS[c], "absorptance": cs.ABSORPTANCE[c],
            "sensitivity": {"native_blue": 0.0, "sensitised": sampled(sens[c])},
            "grain": {"shape": "tabular", "fog_probability": FOG, "populations": [
                {"id": i, "mean_diameter_um": round(d * SIZE, 3), "log_sigma": s, "per_um2": n, "quantum_efficiency": q,
                 "hits_to_develop": film.hits, "aspect_ratio": a}
                for i, (d, a), s, n, q in zip(("fast", "medium", "slow"), GRAINS[c], f["log_sigma"], f["per_um2"],
                                              f["quantum_efficiency"], strict=True)]},
            "response": {"mode": "emergent"},
            "dye": {"forms": labels[c][1], "spectral_density": sampled(dye[c]), "max_density": f["max_density"],
                    "cloud_radius_um": radius, "masking_coupler": None},
            "mtf": {"mode": "sampled", "points": [[a, round(min(b, 1.0), 3)] for a, b in zip(x.tolist(), light.tolist(), strict=True)]},
        })
        if film.lens_filter and c == cs.order(data)[0]:
            layers[-1]["sensitivity"]["infrared"] = {"model": "sampled", "start_nm": 785, "step_nm": 5, "values": cs.infrared_sensitivity(data)}
        if c == "B" and data.get("yellow_filter", True):
            layers.append({"id": "yellow_filter", "role": "filter", "label": "Yellow filter", "thickness_um": 1.0,
                           "transmittance": sampled(cs.yellow_filter()), "removed_in_processing": True})
    return {
        "schema_version": 1, "type": "stock", "id": film.id, "name": film.name, "inherits": None,
        "kind": "film", "process_type": "colour_reversal", "box_iso": film.box_iso,
        **({} if film.balance == "daylight" else {"balance": film.balance, "daylight_filter_ev": cs.DAYLIGHT_FILTER[name]}),
        **({"lens_filter": film.lens_filter} if film.lens_filter else {}),
        "base": {"material": film.material, "thickness_um": film.base_um, "base_density": round(base_density(data), 3),
                 "antihalation": {"type": "remjet", "strength": 0.99} if film.process == "k14-standard" else {"type": "dyed_base", "strength": 0.9}, "halation": {"mode": "derived", "back_reflectance": 0.04}},
        "layers": layers,
        "couplers": {"dir": [
            {"from": LAYERS[src], "to": LAYERS[to], "strength": round(fit["inhibition"][to] * share, 4), "spread_um": SPREAD_UM}
            for to in "BGR" for src, share in SHARES[to].items()]},
        "optics": {"halation": True, "mtf": True, "light_path": True},
        "scan_profile": {"mode": "dyes"} | ({"neutral": neutral(data)} if neutral(data) else {}),
    }


# ---------------------------------------------------------------- measuring a stock


def film_status_a(fm, log_h: np.ndarray) -> np.ndarray:
    """N×3 Status A density of a neutral wedge."""
    d = cs.film_spectrum(fm, mean_density(fm, log_h)[1])
    return status_a(np.stack([np.interp(GRID, spectral_grid().wavelengths, row) for row in d]))


def edge_gain(fm, log_h: float, f_mm: np.ndarray) -> np.ndarray:
    """N×3 (R, G, B layers): contrast of small neutral ripples at ``f_mm`` against very wide ones, from inhibition alone."""
    h, d = 10.0 ** np.array([log_h - 0.02, log_h + 0.02]), 0.04
    phis = {m.id: neutral_phi(m, h) for m in fm.layers}
    share = {m.id: np.asarray(m.developed_fraction(phis[m.id]), float) for m in fm.layers}
    local = dict(zip(phis, covering(fm, list(phis.values()), 1.0, uniform=True), strict=True))
    out = np.zeros((len(f_mm), 3))
    for k, c in enumerate(RGB):
        m = fm.layers[fm.index(LAYERS[c])]
        a = float(np.mean(local[m.id]))
        fixed = m.coverage(phis[m.id], np.full(2, a))[0]
        both = m.coverage([np.full(2, p.mean()) for p in phis[m.id]], a * np.exp([-0.05, 0.05]))[0]
        light, act = float(fixed[1] - fixed[0]) / d, float(both[1] - both[0]) / 0.1
        wide, fine = 0.0, np.zeros(len(f_mm))
        for s in fm.inhibition:
            if s.target == m.id:
                r = s.released(share[s.source])
                part = -s.strength * float(r[1] - r[0]) / d * act
                wide += part
                fine += part * np.exp(-2 * (math.pi * f_mm / 1000 * s.spread_um) ** 2)
        out[:, k] = (light + fine) / (light + wide)
    return out


def visual_rms(fm, gross: bool = False) -> float:
    """σ_D of a neutral patch as the eye sees it, at a density of 1.0 (above D-min, or ``gross``), 48 µm aperture."""
    g = spectral_grid()
    eye = colour.cmf(g)[1] * colour.illuminant(g)
    return patch_rms(fm, lambda amounts: -np.log10(10.0 ** -cs.film_spectrum(fm, amounts) @ (eye / eye.sum())), gross)


def channel_rms(fm, gross: bool = False) -> dict[str, float]:
    """The same as a densitometer sees it through each Status A filter, each where that channel is at 1.0."""
    def channel(i):
        return lambda amounts: status_a(np.stack([np.interp(GRID, spectral_grid().wavelengths, row) for row in cs.film_spectrum(fm, amounts)]))[:, i]

    return {c: patch_rms(fm, channel(i), gross) for i, c in enumerate(RGB)}


def patch_rms(fm, density, gross: bool) -> float:
    """σ_D of a neutral patch at 1.0; ``density``: what turns the layers' dye amounts into the density that is read."""

    x = np.linspace(1.5, -3.5, 400)
    d = density(mean_density(fm, x)[1])
    phis = [neutral_phi(m, np.array([10.0 ** float(np.interp(1.0 if gross else d[0] + 1.0, d, x))])) for m in fm.layers]
    covers = [m.coverage(p, c) for m, p, c in zip(fm.layers, phis, covering(fm, phis, 1.0, uniform=True), strict=True)]
    q = [np.broadcast_to(m.lam_eff(a) / LN10, (1,)) for m, (a, _) in zip(fm.layers, covers, strict=True)]
    total, step = 0.0, 0.02
    for i, (m, (a, b)) in enumerate(zip(fm.layers, covers, strict=True)):
        slope = float((density([v + step * (k == i) for k, v in enumerate(q)]) - density(q))[0]) / step
        total += slope**2 * float(np.sum([v.sum() for v in m.amount_variance(a, b, AREA)]))
    return math.sqrt(total)


def errors(name: str, data: dict, fit: dict) -> np.ndarray:
    """N×3 Status A error of the finished stock."""
    x, want = tone(data)
    return film_status_a(prepare(Stock.model_validate(stock(name, data, fit)), development(name)), x) - want


# ---------------------------------------------------------------- the fit


def fit_film(name: str, data: dict) -> dict:
    dev, target = development(name), cs.edge_effect(data)
    x, even = (v[1::2] for v in dye_amounts(data))
    want = even
    h, mid = 10.0**x, math.log10(8.0 / FILMS[name].box_iso)
    cycles = {c: cs.mtf_curve(data, c)[0] for c in RGB}  # an MTF chart may start later for one colour
    speed = {c: FILMS[name].hits / 4 * FILMS[name].box_iso / 400 / float(cs.photon_sensitivities(data)[c].max()) for c in RGB}
    fit = {"inhibition": dict.fromkeys(RGB, 1.5), "edge": {c: [1.0] * len(cycles[c]) for c in RGB},
           "layers": {c: {k: list(v) for k, v in START.items()} for c in RGB}}
    for i, c in enumerate(RGB):
        fit["layers"][c]["quantum_efficiency"] = [q * speed[c] for q in START["quantum_efficiency"]]
        fit["layers"][c]["max_density"] = round(float(want[0, i]) / (1 - FOG), 3)
    goal, ex = dict.fromkeys(RGB, 0.01), dev.developer.exhaustion
    sheet = data["granularity"]["rms_x1000"]
    best = (math.inf, fit)
    for turn in range(TURNS):
        fm = prepare(Stock.model_validate(stock(name, data, fit)), dev)
        if turn:  # dye in clouds takes less light than the same dye spread evenly
            got = film_status_a(fm, x)
            looks = cs.look(amounts_for(data, got - got[-1]), fm, x)
            amounts = np.stack([mean_density(fm, x)[1][fm.index(LAYERS[c])] for c in RGB], axis=1)
            # the search knows the loss at the dye's peak; what is left is how the densitometer's filters see it
            rest = np.stack([looks[:, i] / coupler_supply(LN10 * fm.layers[fm.index(LAYERS[c])].amount_in_cloud(amounts[:, i]).astype(float))
                             for i, c in enumerate(RGB)], axis=1)
            want = even / rest
        models = {c: fm.layers[fm.index(LAYERS[c])] for c in RGB}
        share = {c: np.asarray(m.developed_fraction([h * p.neutral_weight for p in m.pops]), float) for c, m in models.items()}
        for i, c in enumerate(RGB):
            m, tot = models[c], fit["inhibition"][c]
            mine = tot * SHARES[c].get(c, 0.0)
            other = sum(tot * s * (1 - share[k]) for k, s in SHARES[c].items() if k != c)
            dmax = fit["layers"][c]["max_density"]

            def run(p, m=m, other=other, mine=mine):
                dmax = math.exp(min(p[9], 3.0))
                s, n, q = np.clip(np.exp(p[:3]), 0.15, 0.8), np.clip(np.exp(p[3:6]), 0.1, 2000), np.clip(np.exp(p[6:9]), 1e-6, 1.0)
                pops = [type(o)(o.id, float(b), o.mean_d, float(a), float(e), o.k, o.fog, o.weights, o.tail_blue, o.tail_red, o.thickness, balanced_weight=o.balanced_weight, infrared_weight=o.infrared_weight)
                        for o, a, b, e in zip(m.pops, s, n, q, strict=True)]
                cap = sum(o.per_um2 * o.mean_silver for o in pops)
                left = [1.0 - o.p_develop(h * o.neutral_weight) for o in pops]
                first = 1.0 - sum(o.per_um2 * (u * o.silver) @ o.w for o, u in zip(pops, left, strict=True)) / cap
                act = np.exp((ex + mine) * (1 - first) + other)[:, None]
                cover = dmax * LN10 / cap
                left = [u**act for u in left]
                amount = sum(o.per_um2 * (u * o.silver) @ o.w for o, u in zip(pops, left, strict=True)) * cover / LN10
                var = sum(o.per_um2 * (u * o.silver**2) @ o.w for o, u in zip(pops, left, strict=True)) * cover**2 / AREA / LN10**2
                inside = sum(o.per_um2 * (u * o.silver * cover * o.silver / (math.pi * m.cloud_radius**2 + cover * o.silver)) @ o.w
                             for o, u in zip(pops, left, strict=True)) * cover / LN10
                seen = coupler_supply(inside / np.maximum(amount, 1e-9))
                return amount * seen, np.sqrt(var) * seen, (s, n, q)

            start0 = np.log(np.r_[START["log_sigma"], START["per_um2"]])

            def loss(p, i=i, run=run, start0=start0, goal=goal[c], want=want):
                amount, sd, _ = run(p)
                grain = float(np.interp(-1.0, -amount, sd))
                return float(np.mean((amount - want[:, i]) ** 2) + (0.05 * math.log(grain / goal)) ** 2
                             + 1e-6 * float(((p[:6] - start0) ** 2).sum()))

            p = np.log([*fit["layers"][c]["log_sigma"], *fit["layers"][c]["per_um2"], *fit["layers"][c]["quantum_efficiency"], dmax])
            for step in (0.5, 0.2, 0.1) if turn == 0 else (0.1,):
                p = nelder_mead(loss, p, step=step, iters=1200, tol=1e-10)
            if turn in FRESH:  # the search can get stuck with a population that has shrunk to nothing
                for scale in (0.3, 1.0):  # of the number of grains
                    q0 = np.log(np.r_[START["log_sigma"], np.multiply(START["per_um2"], scale), np.multiply(START["quantum_efficiency"], speed[c] / math.sqrt(scale)), dmax])
                    for step in (0.5, 0.2, 0.1):
                        q0 = nelder_mead(loss, q0, step=step, iters=900, tol=1e-10)
                    p = min(p, q0, key=loss)
            _, _, (s, n, q) = run(p)
            fit["layers"][c] |= {k: [float(f"{v:.4g}") for v in a] for k, a in
                                 (("log_sigma", s), ("per_um2", n), ("quantum_efficiency", q))}
            fit["layers"][c]["max_density"] = round(math.exp(min(p[9], 3.0)), 3)
        clear_cache()
        fm = prepare(Stock.model_validate(stock(name, data, fit)), dev)
        gross = "gross_density" in data["granularity"]
        seen = channel_rms(fm, gross) if isinstance(sheet, dict) else dict.fromkeys(RGB, visual_rms(fm, gross))
        goal = {c: v * ((sheet[c] if isinstance(sheet, dict) else sheet) / 1000 / seen[c]) ** 0.7 for c, v in goal.items()}
        got = edge_gain(fm, mid, np.array([1e4]))[0] - 1
        off = np.abs(errors(name, data, fit)).max(axis=0)
        print(name, turn, "error", off.round(3), "RMS", [round(v * 1000, 2) for v in seen.values()], "edge effect", got.round(3),
              "sheet", round(target["G"], 3), fit["inhibition"], flush=True)
        if turn < TURNS - SETTLE:
            for i, c in enumerate(RGB):
                fit["inhibition"][c] = round(float(np.clip(fit["inhibition"][c] * min(max(target[c] / got[i], 0.4), 2.5) ** 0.4, 0.02, 3.0)), 4)
        fit["edge"] = {c: np.round(edge_gain(fm, mid, cycles[c])[:, i], 4).tolist() for i, c in enumerate(RGB)}
        if turn >= TURNS - SETTLE:
            worst = max(abs(math.log(seen[c] * 1000 / (sheet[c] if isinstance(sheet, dict) else sheet))) for c in RGB)
            best = min(best, (float(off.max()) + worst, json.loads(json.dumps(fit))), key=lambda b: b[0])
        clear_cache()
    return best[1]


def main() -> None:
    refit = to_fit(FILMS)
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
