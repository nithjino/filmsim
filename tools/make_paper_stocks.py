"""Make the paper presets that follow a maker's datasheet.

    python tools/make_paper_stocks.py [--fit [paper …]]

Reads ``tools/film_data/<paper>.json`` (traced by ``trace_datasheet.py``) and writes
``presets/stocks/``.  ``--fit`` fits the papers again; otherwise the stored result in
``film_data/<paper>.fit.json`` is used.

**Colour paper.**  From the sheet: the tone curves (Status A), turned into the amount of
each dye, which each layer's grains are fitted to; the dyes; the sensitivities, whose absolute
height places each layer's curve.  The sheet doesn't say for which density; 1.0 above D-min is assumed.

Crystal Archive's sheet has no tone curves and only relative sensitivities.  It borrows Endura's
curves (its own dyes make them) and the height of Endura's green sensitivity.

**Variable-contrast paper.**  Ilford's design: three emulsions in one layer, about equally
sensitive to blue but not to green, so blue light prints with high contrast and green light with low.
The fit finds them from the tone curves of all seven filters and from the sensitivities at
three densities.  Along with them it finds how strong the yellow or magenta filter must be for each number
(``filmsim.sim.printing.CONTRAST_FILTERS``, printed by ``--fit``).

Kentmere VC Select is made the same way, for the same filters: their strengths are Multigrade IV's and not fitted again.
Its sheet has one sensitivity curve, taken to be for a density of 0.6, where the paper speed is measured.

Not on the sheets, so assumed: grain sizes and numbers, cloud sizes, layer thickness, sharpness.
"""

from __future__ import annotations

import json
import math

import make_colour_stocks as cs
import make_reversal_stocks as rs
import numpy as np
from make_colour_stocks import DATA, GRID, LAYERS, RGB
from preset_groups import ROOT, curve, development, format_preset, sampled, to_fit

from filmsim.presets.library import write_atomic
from filmsim.schema.models import Stock
from filmsim.sim import colour, printing
from filmsim.sim.densitometry import status_a
from filmsim.sim.fit import nelder_mead
from filmsim.sim.grain import LN10, PopulationModel
from filmsim.sim.pipeline import mean_density, prepare
from filmsim.sim.positive import dyes_for

NAMES = {"endura-premier": "endura-premier-style", "crystal-archive": "crystal-archive-style", "multigrade-iv-rc": "multigrade-iv-rc-style", "vc-select": "kentmere-vc-select-style"}
HITS = 4
PHOTON = 6.62607015e-34 * 2.99792458e8 / 1e-9  # J · nm
DIAMETERS = {"B": (0.75, 0.6), "G": (0.45, 0.35), "R": (0.45, 0.35)}  # µm, cubic silver chloride; blue is the coarsest (assumed)
EXHAUSTION = 0.05  # ra4-standard


def load(name: str) -> dict:
    data = cs.load(name)
    if "tone" not in data["charts"]:  # borrowed, see above
        endura = cs.load("endura-premier")["charts"]
        data["charts"]["tone"] = endura["tone"]
        sens = data["charts"]["log_sensitivity"]["curves"]
        up = max(v for _, v in endura["log_sensitivity"]["curves"]["G"]) - max(v for _, v in sens["G"])
        data["charts"]["log_sensitivity"]["curves"] = {c: [[x, v + up] for x, v in pts] for c, pts in sens.items()}
    return data


def base(density: float, thickness_um: float = 220) -> dict:
    return {"material": "rc_paper", "thickness_um": thickness_um, "base_density": round(density, 3),
            "antihalation": {"type": "none", "strength": 0.0}, "halation": {"mode": "derived", "back_reflectance": 0.85}}


def pop(pid, d, s, n, q, **more) -> dict:
    return {"id": pid, "mean_diameter_um": d, "log_sigma": s, "per_um2": n, "quantum_efficiency": q, "hits_to_develop": HITS} | more


# ---------------------------------------------------------------- colour


def rising(data: dict) -> tuple[np.ndarray, np.ndarray]:
    ch = data["charts"]["tone"]["curves"]
    x = curve(ch["G"])[0]
    d = np.stack([np.maximum.accumulate(np.interp(x, *curve(ch[c]))) for c in RGB], axis=1)
    dark = x[0] - np.arange(1.5, 0.0, -0.3)
    return np.concatenate([dark, x]), np.concatenate([np.repeat(d[:1], len(dark), axis=0), d])


def paper_dyes(data: dict) -> dict[str, np.ndarray]:
    out = {}
    for c in RGB:
        s = np.maximum(cs.on_grid(data["charts"]["dyes"]["curves"][rs.DYE[c]]), 0.0)
        out[c] = s / s.max()
    return out


def paper_amounts(data: dict) -> tuple[np.ndarray, np.ndarray, float]:
    """(log H, N×3 dye amounts, neutral base density) that give the sheet's curves."""
    x, want = rising(data)
    d0 = float(want[0].mean())
    dyes = np.array([paper_dyes(data)[c] for c in RGB])
    return x, np.maximum(dyes_for(lambda q: status_a(q @ dyes), want - want[0]), 0.0), d0


def paper_sensitivity(data: dict, c: str) -> tuple[np.ndarray, float]:
    """(relative sensitivity per photon, photons/µm² at its peak that give the sheet's density)."""
    x, y = curve(data["charts"]["log_sensitivity"]["curves"][c])
    lo, hi = max((y[2] - y[0]) / (x[2] - x[0]), 0.02), min((y[-1] - y[-3]) / (x[-1] - x[-3]), -0.02)
    logs = np.where(x[0] > GRID, y[0] + lo * (GRID - x[0]), np.where(x[-1] < GRID, y[-1] + hi * (GRID - x[-1]), np.interp(GRID, x, y)))
    s = 10.0**logs / GRID
    i = int(np.argmax(s))
    joules = 10.0 ** -logs[i] * 1e-7 * 1e-8  # erg/cm² → J/µm²
    return np.where(s / s.max() < 1e-4, 0.0, s / s.max()), joules * GRID[i] / PHOTON


def fit_colour(data: dict) -> dict:
    x, want, _ = paper_amounts(data)
    fit = {"layers": {}}
    for i, c in enumerate(RGB):
        goal, phi1 = want[:, i], paper_sensitivity(data, c)[1]
        phi = phi1 * 10.0 ** (x - np.interp(1.0, goal, x))
        d = DIAMETERS[c]

        def run(p, phi=phi, d=d, goal=goal):
            s, n, q = np.clip(np.exp(p[:2]), 0.05, 0.6), np.clip(np.exp(p[2:4]), 0.05, 200), np.clip(np.exp(p[4:6]), 1e-6, 1.0)
            pops = [PopulationModel(str(j), float(n[j]), d[j], float(s[j]), float(q[j]), HITS, 0.0, np.zeros(3)) for j in range(2)]
            part = sum(o.moments(phi)[0] for o in pops) / sum(o.per_um2 * o.mean_silver for o in pops)
            top = float(np.clip(math.exp(p[6]), goal[-1], goal[-1] + 0.4))
            return top * part * np.exp(EXHAUSTION * (1 - part)), (s, n, q, top)

        p = np.log([0.2, 0.2, 6.0, 12.0, 0.1, 0.05, goal[-1] + 0.05])
        p[4:6] += math.log(20.0 / phi1 / d[0] ** 2 / 0.1)
        for step in (0.5, 0.3, 0.1, 0.05):
            p = nelder_mead(lambda p, run=run, goal=goal: float(np.mean((run(p)[0] - goal) ** 2)) + 1e-6 * float(((p[2:4] - math.log(9)) ** 2).sum()),
                            p, step=step, iters=1500, tol=1e-11)
        got, (s, n, q, top) = run(p)
        print(c, "worst", round(float(np.abs(got - goal).max()), 3), "photons/µm² at 1.0:", round(phi1, 1), flush=True)
        fit["layers"][c] = {"log_sigma": [float(f"{v:.4g}") for v in s], "per_um2": [float(f"{v:.4g}") for v in n],
                            "quantum_efficiency": [float(f"{v:.4g}") for v in q], "max_density": round(top, 3)}
    return fit


COLOUR = {
    "endura-premier": ("endura-premier-style", "Endura Premier style paper"),
    "crystal-archive": ("crystal-archive-style", "Crystal Archive style paper"),
}


def colour_paper(name: str, data: dict, fit: dict) -> dict:
    pid, title = COLOUR[name]
    dyes, layers = paper_dyes(data), []
    names = {"R": ("Red-sensitive, forms cyan dye", "cyan"), "G": ("Green-sensitive, forms magenta dye", "magenta"),
             "B": ("Blue-sensitive, forms yellow dye", "yellow")}
    for c in RGB:  # red on top, as in RA-4 papers
        f = fit["layers"][c]
        layers.append({
            "id": LAYERS[c], "role": "emulsion", "label": names[c][0], "thickness_um": 2.0,
            "sensitivity": {"native_blue": 0.0, "sensitised": sampled(paper_sensitivity(data, c)[0])},
            "grain": {"shape": "cubic", "fog_probability": 0.0, "populations": [
                pop(i, d, s, n, q) for i, d, s, n, q in zip(("fast", "slow"), DIAMETERS[c], f["log_sigma"], f["per_um2"], f["quantum_efficiency"], strict=True)]},
            "response": {"mode": "emergent"},
            "dye": {"forms": names[c][1], "spectral_density": sampled(dyes[c]), "max_density": f["max_density"], "cloud_radius_um": 1.0,
                    "masking_coupler": None},
            "mtf": {"mode": "derived"}})
    return {
        "schema_version": 1, "type": "stock", "id": pid, "name": title,
        "inherits": None, "kind": "paper", "process_type": "colour_paper", "box_iso": 100, "base": base(paper_amounts(data)[2]),
        "layers": layers, "couplers": {"dir": []}, "optics": {"halation": False}}


def colour_errors(data: dict, st: dict) -> np.ndarray:
    """N×3: Status A error of the finished paper, each layer in its own light (as on the sheet, whose curves are balanced)."""
    fm = prepare(Stock.model_validate(st), development("ra4-standard"))
    x, want = rising(data)
    _, goal, _ = paper_amounts(data)
    amounts = []
    for i, c in enumerate(RGB):
        m = fm.layers[fm.index(LAYERS[c])]
        phi = paper_sensitivity(data, c)[1] * 10.0 ** (x - np.interp(1.0, goal[:, i], x))
        part = m.developed_fraction([phi] * len(m.pops))
        amounts.append(m.max_density * part * np.exp(EXHAUSTION * (1 - part)))
    d = np.array(amounts).T @ np.array([paper_dyes(data)[c] for c in RGB]) + fm.fixed_density[0]
    return status_a(d) - want


# ---------------------------------------------------------------- variable contrast

FILTERS = ("00", "0", "1", "2", "3", "4", "5")
LAMP = "tungsten_3200K"
VC_N = 4  # Ilford has three emulsions; with four of the model's, the soft filters' curves come out even
VC_D = 0.42  # µm (assumed)
VC_TOP = 2.1
VC_SELECT_AT = 0.6  # density above white that VC Select's sensitivity curve is taken to be for (assumed)
VC_HITS = 12  # so that three alike emulsions can be as steep as filter 5 (assumed)


def vc_curves(data: dict) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    ch = data["charts"]
    out = {}
    for f in FILTERS:
        x, d = curve((ch["tone"] if f in ch["tone"]["curves"] else ch["tone_hard"])["curves"][f])
        if "tone_hard" not in ch:  # VC Select's all start and end at the same densities, and what goes on beyond is flat
            d = np.minimum(d, d[-1])
        out[f] = (x, np.maximum(np.maximum.accumulate(d) - d[0], 0.0))
    return out


def vc_sensitivity(data: dict) -> tuple[np.ndarray, np.ndarray, dict[float, np.ndarray]]:
    """(blue part, green part) per photon at a peak of 1, and the chart as log sensitivity per photon on the grid."""
    seen = {}
    for k, pts in data["charts"]["log_sensitivity"]["curves"].items():
        x, y = curve(pts)
        seen[VC_SELECT_AT if k == "unnamed" else float(k)] = np.where((x[0] <= GRID) & (x[-1] >= GRID), np.interp(GRID, x, y) - np.log10(GRID), np.nan)
    # below 455 nm only the crystals' own blue sensitivity counts, above 500 only the dye's
    b, g = (seen[1.5], seen[0.5]) if 1.5 in seen else (seen[VC_SELECT_AT],) * 2
    k = (GRID >= 440) & (GRID <= 455)
    slope = min(np.polyfit(GRID[k], b[k], 1)[0], -0.02)
    first = float(b[~np.isnan(b)][0])
    blue = np.where(GRID <= 455, np.where(np.isnan(b), first, b), b[GRID == 455][0] + slope * (GRID - 455.0))
    k = (GRID >= 500) & (GRID <= 545)
    last = float(g[~np.isnan(g)][-1])
    green = np.where(np.isnan(g) & (GRID > 500), last - 0.06 * (GRID - GRID[~np.isnan(g)][-1]), g)
    i = int(np.nanargmax(np.where(k, green, np.nan)))
    green = np.where(GRID < 500, green[GRID == 500][0] - 0.02 * (500.0 - GRID), green)
    out = [10.0 ** (v - m) for v, m in ((blue, blue.max()), (green, green[i]))]
    return *(np.where(v < 1e-4, 0.0, v) for v in out), seen


def fit_vc(data: dict, filters: dict | None = None) -> dict:
    """``filters``: the strengths of the yellow and magenta filters, if they are known already."""
    curves = vc_curves(data)
    blue, green, seen = vc_sensitivity(data)
    wl_ok = [(d, j) for d, s in seen.items() for j in range(0, len(GRID), 2) if not np.isnan(s[j]) and GRID[j] <= 540]
    lamp = colour.blackbody(printing.LAMPS[LAMP]) * GRID
    lamp = lamp / lamp.sum()
    log_phi = np.linspace(-2.5, 3.5, 121)

    SPLIT = np.cumsum([VC_N, VC_N - 1, VC_N - 1, VC_N, 1])

    def unpack(p):
        sigma, share, blues, greens, qe, strength = np.split(p, SPLIT)
        strength = np.minimum(np.exp(strength), 3.0) if filters is None else np.r_[filters["yellow"], filters["magenta"]]
        return {"log_sigma": np.clip(np.exp(sigma), 0.03, 0.7), "share": np.exp(np.r_[0.0, share]), "green": np.exp(greens), "qe": np.exp(qe[0]),
                "blue": np.exp(np.r_[0.0, blues]),
                "yellow": strength[:3], "magenta": strength[3:6]}

    def pieces(f):
        """Developed share of each emulsion against log photons."""
        out = []
        for j in range(VC_N):
            o = PopulationModel("", 1.0, VC_D, float(f["log_sigma"][j]), 1.0, VC_HITS, 0.0, np.zeros(3))
            out.append(o.moments(10.0**log_phi * f["qe"] * 100)[0] / o.mean_silver)
        return np.array(out) * (f["share"] / f["share"].sum())[:, None]

    def density(part, f, b, g, lh):
        """Density in light with these blue and green contents, per unit of exposure."""
        return VC_TOP * sum(np.interp(lh + math.log10(b * f["blue"][j] + g * f["green"][j]), log_phi, part[j]) for j in range(VC_N))

    def light(f, name):
        k = FILTERS.index(name)
        cc = np.array([0, f["magenta"][k - 4] if k > 3 else 0, f["yellow"][2 - k] if k < 3 else 0]) * 100
        t = lamp * printing.filter_transmittance(cc)
        return float((t * blue).sum()), float((t * green).sum())

    grid = np.linspace(-1.5, 5.0, 261)

    def parts(p):
        f = unpack(p)
        part, res = pieces(f), {}
        for name, (x, want) in curves.items():
            b, g = light(f, name)
            d = density(part, f, b, g, grid)
            if d[-1] < 1.2:
                return f, None, None
            shift = float(np.interp(0.6, d, grid)) - float(np.interp(0.6, want, x))
            res[name] = np.interp(x + shift, grid, d) - want
        miss = []
        table = {}
        for d0, j in wl_ok:
            if j not in table:
                table[j] = density(part, f, blue[j], green[j], grid)
            miss.append(-float(np.interp(d0, table[j], grid)) - seen[d0][j])
        miss = np.array(miss)
        return f, res, miss - miss.mean()

    def loss(p):
        _, res, miss = parts(p)
        if res is None:
            return 10.0
        steps = np.mean([np.mean((np.diff(r) / 0.05) ** 2) for r in res.values()])  # an even slope matters as much as the density
        return float(np.mean([np.mean(r**2) for r in res.values()]) + 0.01 * steps + 0.01 * np.mean(miss**2) + (1e-4 * float((np.log(np.exp(p[-6:]) + 0.02) ** 2).mean()) if filters is None else 0.0) + 2e-3 * float((p[2 * VC_N - 1 : 3 * VC_N - 2] ** 2).sum()))

    p = np.log([0.15] * VC_N + [1.0] * (VC_N - 1) + [1.0] * (VC_N - 1) + [3.0, 1.0, 0.25, 0.04] + [0.2] + ([0.4, 0.6, 1.0, 0.4, 0.8, 2.5] if filters is None else []))
    for step in (0.4, 0.3, 0.2, 0.1):
        p = nelder_mead(loss, p, step=step, iters=1500, tol=1e-10)
        print("loss", round(loss(p), 6), flush=True)
    f, res, miss = parts(p)
    print({k: round(float(np.abs(r).max()), 3) for k, r in res.items()}, "sensitivity rms", round(float(np.sqrt(np.mean(miss**2))), 3))
    return {k: [float(f"{x:.4g}") for x in np.atleast_1d(v)] for k, v in f.items()}


VC_PAPERS = {"multigrade-iv-rc": ("Multigrade IV RC style paper", 220), "vc-select": ("Kentmere VC Select style paper", 245)}  # name, base in µm


def vc_paper(data: dict, fit: dict, name: str = "multigrade-iv-rc") -> dict:
    title, base_um = VC_PAPERS[name]
    blue, green, _ = vc_sensitivity(data)
    total = 24.0  # grains/µm² (assumed)
    share = np.array(fit["share"]) / sum(fit["share"])
    qe = fit["qe"][0]
    pops = [pop(i, d, s, float(f"{total * a:.4g}"), qe, hits_to_develop=VC_HITS,
                sensitivity={"native_blue": 0.0, "sensitised": sampled(b * blue + g * green)})
            for i, d, s, a, b, g in zip(("green_1", "green_2", "green_3", "green_4"), [VC_D] * VC_N, fit["log_sigma"], share, fit["blue"], fit["green"], strict=True)]
    return {
        "schema_version": 1, "type": "stock", "id": NAMES[name], "name": title,
        "inherits": None, "kind": "paper", "process_type": "bw_paper", "box_iso": 50, "base": base(0.05, base_um),
        "layers": [{
            "id": "emulsion", "role": "emulsion", "label": "Mixed emulsions in one layer", "thickness_um": 6.0,
            "sensitivity": {"native_blue": 0.0, "sensitised": sampled(blue + green)},
            "grain": {"shape": "cubic", "fog_probability": 0.0, "populations": pops},
            "response": {"mode": "emergent"},
            "dye": {"forms": "silver", "spectral_density": {"model": "neutral", "value": 1.0}, "max_density": VC_TOP, "cloud_radius_um": 0.0, "masking_coupler": None},
            "mtf": {"mode": "derived"}}],
        "couplers": {"dir": []}, "optics": {"halation": False}}


PAPER_NEGATIVE_ISO = 6.0  # the usual exposure index for paper negatives, not a measurement
PAPER_NEGATIVE_MID = 0.7  # density above white of a metered mid-grey (assumed)


def paper_negative(vc: dict) -> dict:
    """The variable-contrast paper as a film for the camera, with grains slow enough for its usual exposure index."""
    st = json.loads(json.dumps(vc)) | {
        "id": "paper-negative-multigrade", "name": "Paper negative (Multigrade IV RC style)", "kind": "film", "process_type": "bw_negative",
        "box_iso": PAPER_NEGATIVE_ISO}
    fm = prepare(Stock.model_validate(st), development("bw-paper-standard"))
    x = np.linspace(-6, 3, 901)
    d = mean_density(fm, x)[0]
    faster = 10.0 ** (float(np.interp(d[0] + PAPER_NEGATIVE_MID, d, x)) - math.log10(8.0 / PAPER_NEGATIVE_ISO))
    for p in st["layers"][0]["grain"]["populations"]:
        p["quantum_efficiency"] = float(f"{p['quantum_efficiency'] * faster:.4g}")
    return st


def vc_errors(data: dict, st: dict) -> dict[str, np.ndarray]:
    """Per filter: density error of the finished paper, lined up at 0.6 above white (the exposure is free)."""
    fm = prepare(Stock.model_validate(st), development("bw-paper-standard"))
    m, out = fm.layers[0], {}
    lh = np.linspace(-6, 6, 961)
    for name, (x, want) in vc_curves(data).items():
        mg, y = printing.CONTRAST_FILTERS[name]
        t = printing.lamp_photons(LAMP) * printing.filter_transmittance(np.array([0, mg, y]) * 100)
        lam = m.coverage([10.0**lh * float((t * p.sens).sum()) for p in m.pops], m.covering)[0]
        d = m.lam_eff(lam) / LN10
        out[name] = np.interp(x + np.interp(0.6, d, lh) - np.interp(0.6, want, x), lh, d) - want
    return out


def main() -> None:
    refit = to_fit(NAMES)
    for name, pid in NAMES.items():
        if refit and name not in refit:
            continue
        data, path = load(name), DATA / f"{name}.fit.json"
        colour_kind = name in COLOUR
        if name in refit:
            known = {"filters": json.loads((DATA / "multigrade-iv-rc.fit.json").read_text(encoding="utf-8"))} if name == "vc-select" else {}
            made = (fit_colour if colour_kind else fit_vc)(data, **known)
            if known:  # the fit leaves the speed open, and the exposure is always set for the negative: as Multigrade's, by the unfiltered ISO P 640 and 500
                made["qe"] = [round(known["filters"]["qe"][0] * data["iso_speed"]["none"] / 500, 4)]
            path.write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8", newline="\n")
        fit = json.loads(path.read_text(encoding="utf-8"))
        st = colour_paper(name, data, fit) if colour_kind else vc_paper(data, fit, name)
        write_atomic(ROOT / "presets/stocks" / f"{pid}.json", format_preset(st))
        if colour_kind:
            print(name, "worst error", np.abs(colour_errors(data, st)).max(axis=0).round(3))
        elif name == "vc-select":
            print(name, "worst error", {k: round(float(np.abs(v).max()), 3) for k, v in vc_errors(data, st).items()})
        else:
            negative = paper_negative(st)
            write_atomic(ROOT / "presets/stocks" / f"{negative['id']}.json", format_preset(negative))
            made = {f: (0.0, round(v, 3)) for f, v in zip(("1", "0", "00"), fit["yellow"], strict=True)} | {"2": (0.0, 0.0)} \
                | {f: (round(v, 3), 0.0) for f, v in zip(("3", "4", "5"), fit["magenta"], strict=True)}
            if any(printing.CONTRAST_FILTERS[f] != v for f, v in made.items()):
                print("put into printing.CONTRAST_FILTERS:", dict(sorted(made.items())))
            print(name, "worst error", {k: round(float(np.abs(v).max()), 3) for k, v in vc_errors(data, st).items()})


if __name__ == "__main__":
    main()
