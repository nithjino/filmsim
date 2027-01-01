"""Make the film stock presets that follow a maker's datasheet.

    python tools/make_film_stocks.py [--fit [film …]]

Reads ``tools/film_data/<film>.json`` (traced by ``trace_datasheet.py``) and writes
``presets/stocks/``.  ``--fit`` fits the grain populations again (one to two
minutes a film; all films if none is named); otherwise the stored result in ``film_data/<film>.fit.json`` is used.

What is measured and what is not: tone curve, fog, spectral sensitivity, MTF
and granularity come from the datasheet.  Grain sizes, their silver and the
clumps do not: they are parameters of the model, chosen so that it reproduces
the curve and the granularity.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import preset_groups
from preset_groups import ROOT, curve, format_preset, to_fit

from filmsim.presets.library import write_atomic
from filmsim.schema.models import Development, Stock
from filmsim.settings import spectral_grid
from filmsim.sim import colour, pipeline
from filmsim.sim.calibrate import analytic_granularity, calibrate
from filmsim.sim.emulsion import LayerModel
from filmsim.sim.fit import nelder_mead
from filmsim.sim.pipeline import mean_density, prepare

DATA = Path(__file__).resolve().parent / "film_data"
GRID = np.arange(380, 781, 5)
INFRARED = np.arange(785, 946, 5)


def at_time(family: dict, minutes: float) -> tuple[np.ndarray, np.ndarray]:
    """Characteristic curve at a time between the published ones (linear in log time)."""
    times = sorted(family, key=float)
    x = curve(family[times[0]])[0]
    d = np.stack([np.interp(x, *curve(family[t])) for t in times])
    lt = np.log([float(t) for t in times])
    return x, np.array([np.interp(math.log(minutes), lt, d[:, i]) for i in range(len(x))])


ACETATE_D = 0.12  # assumed where the sheet can't tell base and fog apart


def base_and_fog(family: dict, minutes: float) -> tuple[float, float]:
    """(base density, fog density) from how the unexposed density grows, as time^1.5 (``sim/develop.py``)."""
    t = np.array([float(k) for k in family])
    d = np.array([v[0][1] for v in family.values()])
    if len(t) == 1:  # one time only: the usual base, the rest is fog
        return ACETATE_D, float(d[0]) - ACETATE_D
    slope, base = np.polyfit((t / minutes) ** 1.5, d, 1)
    return float(base), float(slope)


def speed_point(x: np.ndarray, d: np.ndarray) -> tuple[float, float]:
    """(log H at 0.1 above the first density, average gradient over the next 1.3 log H)."""
    d = np.maximum.accumulate(d)
    lh = float(np.interp(d[0] + 0.1, d, x))
    return lh, float((np.interp(lh + 1.3, x, d) - d[0] - 0.1) / 1.3)


SPECTROGRAM_DECADES = 2.0  # assumed height of Foma's spectrogram charts, whose scale has no numbers
LAMP_K = 2850.0


def foma(data: dict) -> dict:
    """Foma's relative charts → the absolute ones that Kodak prints.

    Speed, contrast and fog per time come from the leaflet's time charts.  A
    developer without tone curves of its own, and Fomapan 100, whose tone
    curves are another film's, get them rebuilt: the drawn shape, with its
    density above fog scaled to the measured contrast.
    """
    ch = data["charts"]
    drawn = ch["tone_microphen"]["curves"]
    first = data["developments"][0]

    def at(chart: str, what: str, t: float) -> float:
        return float(np.interp(t, *curve(ch[chart]["curves"][what])))

    charts, ratio = {}, 1.0
    own = data["film"] != "Fomapan 100 Classic, 35 mm"
    if own:
        x, d = at_time(drawn, first["minutes"])
        lh, g = speed_point(x, d)
        shift = math.log10(0.8 / at("time_microphen", "speed", first["minutes"])) - lh
        ratio = g / at("time_microphen", "gradient", first["minutes"])  # Foma's gradient is measured over another range
        fog = "fog" in ch["time_microphen"]["curves"]
        charts["tone_microphen"] = {"curves": {
            t: [[a + shift, b - pts[0][1] + at("time_microphen", "fog", float(t)) if fog else b] for a, b in pts]
            for t, pts in drawn.items()}}
    x, d = curve(drawn[min(drawn, key=float)])
    net = np.maximum.accumulate(d) - d[0]
    for tone, chart in (("tone_microphen", "time_microphen"), ("tone_d76", "time_d76")):
        if chart not in ch or tone in charts:
            continue
        charts[tone] = {"curves": {}}
        for t in (5, 7, 9, 11):
            want, k = ratio * at(chart, "gradient", t), 1.0
            for _ in range(30):
                k *= want / speed_point(x, k * net)[1]
            shift = math.log10(0.8 / at(chart, "speed", t)) - speed_point(x, k * net)[0]
            charts[tone]["curves"][str(t)] = [[float(a + shift), float(b)] for a, b in zip(x, at(chart, "fog", t) + k * net, strict=True)]
    nm, height = curve(ch["spectrogram"]["curves"]["35 mm"])
    log_s = SPECTROGRAM_DECADES * height - lamp(nm, LAMP_K)
    charts["log_sensitivity"] = {"curves": {"0.3 above fog": [[float(a), float(b)] for a, b in zip(nm, log_s, strict=True)]}}
    charts["mtf"] = ch["mtf"]
    if "time_microphen" in ch and "fog" in ch["time_microphen"]["curves"]:
        charts["fog"] = {str(int(t)): [[0.0, v]] for t, v in ch["time_microphen"]["curves"]["fog"]}
    names = {"Microphen": "tone_microphen", "D-76": "tone_d76"}
    return data | {"charts": charts, "developments": [v | {"chart": names[v["developer"]]} for v in data["developments"]]}


def lamp(nm: np.ndarray, kelvin: float) -> np.ndarray:
    """log10 energy per nm of a blackbody (Planck), at most 0."""
    e = nm**-5.0 / np.expm1(1.4388e7 / (nm * kelvin))
    return np.log10(e / e.max())


def unlit(chart: dict, kelvin: float) -> dict:
    """A spectrogram with log10 scale → log sensitivity: the light it was made with is divided out."""
    ((_, points),) = chart["curves"].items()
    nm, height = curve(points)
    return {"curves": {"0.3 above fog": [[float(a), float(b)] for a, b in zip(nm, height - lamp(nm, kelvin), strict=True)]}}


# (ISO speed at the first developer's normal time, RMS granularity × 1000), neither of which these sheets give for that chart
ILFORD = {
    "hp5-plus": (400, 17.0),  # as Kodak gives for Tri-X 400, a cubic film of the same speed
    "pan-f-plus": (50, 8.0),  # as Kodak gives for T-Max 100
    "fp4-plus": (125, 10.0),  # as Kodak gives for Plus-X, a cubic film of the same speed
    "sfx-200": (200, 17.0),  # as Kodak gives for Tri-X 400
    "hie": (50, 18.0),  # the exposure index with a No. 25 filter, from the sheet, as is the granularity
    "delta-3200": (1000, 18.0),  # a guess: often quoted for T-MAX P3200, not confirmed. The sheet's ISO speed is for ID-11
}


# (ISO speed in D-76, RMS granularity × 1000, density of base and fog).  Only P30's has been measured: XTOL gives it 28, whatever the box says, and 0.27.
# D-76's curve has the same shape at the same speed.  The Italian sheet exposed every film "at its nominal speed"; if P30 is 28 there, P33 comes to 150 and Orto to 47, so those are as fast as
# their boxes say.  The granularities are guesses: between the films of about that speed that have one (Pan F Plus 8, Plus-X 10, Double-X 14)
FERRANIA = {"ferrania-p30": (28, 9.0, 0.27), "ferrania-p33": (160, 12.0, 0.27), "ferrania-orto": (50, 8.0, 0.27)}
FERRANIA_FOG = 0.05  # assumed; the rest of it is the base


def ferrania(name: str, data: dict) -> dict:
    """Two private tests → absolute charts."""
    ch, (iso, rms, least) = data["charts"], FERRANIA[name]
    charts = {"log_sensitivity": unlit(ch["spectrogram"], LAMP_K)}
    for v in data["developments"]:
        ((t, pts),) = ch[v["chart"]]["curves"].items()
        x, d = curve(pts)
        if not v.get("absolute"):
            # single readings that jump by 0.02 or so: a parabola through every five of them (Savitzky-Golay) leaves the shape as it is
            d = np.maximum.accumulate(np.r_[d[:2], np.convolve(d, np.array([-3, 12, 17, 12, -3]) / 35, mode="valid"), d[-2:]])
            d = d - d[0] + least
            x = x + math.log10(0.8 / iso) - speed_point(x, d)[0]
        d = np.maximum.accumulate(d)
        charts[v["chart"]] = {"curves": {t: [[round(float(a), 3), round(float(b), 4)] for a, b in zip(x, d, strict=True)]}}
    return data | {"charts": charts, "granularity": {"rms_x1000": rms}, "base": least - FERRANIA_FOG}


# RMS granularity × 1000 of films whose sheets are absolute but say nothing about grain
ASSUMED_RMS = {
    "neopan-400": 17.0,  # as Kodak gives for Tri-X 400, a cubic film of the same speed
    "neopan-1600": 18.0,  # as assumed for Delta 3200
    "neopan-ortho": 8.0,  # as assumed for Pan F Plus
    "wolfen-tf12": 9.0,  # as Filmotec gives for DP 31 (at most) and Kodak for 2366, films for the laboratory too
}


def ilford(name: str, data: dict) -> dict:
    """Ilford's relative charts → absolute ones; one shift for all developers puts the first at the film's ISO speed."""
    ch, first, (iso, rms) = data["charts"], data["developments"][0], ILFORD[name]
    shift = math.log10(0.8 / iso) - speed_point(*at_time(ch[first["chart"]]["curves"], first["minutes"]))[0]
    # SFX 200's is not divided by the lamp: that would make its No. 89B filter cost 5.5 stops instead of the sheet's 4
    seen = ch["log_sensitivity"] if "log_sensitivity" in ch else {"curves": {"0.3 above fog": next(iter(ch["spectrogram"]["curves"].values()))}} if name == "sfx-200" else unlit(ch["spectrogram"], LAMP_K)
    charts = {"log_sensitivity": seen} | ({"mtf": ch["mtf"]} if "mtf" in ch else {})
    for v in data["developments"]:
        charts[v["chart"]] = {"curves": {t: [[a + shift, b] for a, b in zip(curve(pts)[0].tolist(), np.maximum.accumulate(curve(pts)[1]).tolist(), strict=True)]
                                         for t, pts in ch[v["chart"]]["curves"].items()}}
    return data | {"charts": charts, "granularity": {"rms_x1000": rms}}


ARTDOL_GRADIENT = {"5": 0.47, "7": 0.53, "10": 0.57}  # printed beside the curves


def neopan_ortho(data: dict) -> dict:
    """The sheet's curves are for Artdol.  D-76 has only a chart of average gradient against time: its curves are Artdol's of the same gradient.

    Below Artdol's lowest gradient, that curve with its density above fog scaled down.
    """
    ch = data["charts"]
    artdol = [curve(ch["tone_artdol"]["curves"][t]) for t in ARTDOL_GRADIENT]
    known, x = np.array(list(ARTDOL_GRADIENT.values())), artdol[0][0]
    family = {}
    for t in (8, 10, 12, 13):
        g = float(np.interp(t, *curve(ch["gradient"]["curves"]["D-76"])))
        d = np.array([np.interp(g, known, row) for row in np.stack([d for _, d in artdol], axis=1)])
        d = d[0] + (d - d[0]) * min(g / known[0], 1.0)
        family[str(t)] = [[round(float(a), 3), round(float(b), 4)] for a, b in zip(x, np.maximum.accumulate(d), strict=True)]
    return data | {"charts": {"tone_d76": {"curves": family}, "log_sensitivity": unlit(ch["spectrogram"], 3200.0)}, "granularity": {"rms_x1000": ASSUMED_RMS["neopan-ortho"]}}


# ISO speed of the sheets, in the first developer's normal time.  By their curves the APX films are 1.1 to 2 times as fast, so the exposures are taken as relative.
# Aviphot Pan 80 and 400S keep theirs: they come out at 57 and 521, near enough to the 80 and 400 they are sold as
AGFA_ISO = {"apx-25": 25, "apx-100": 100, "apx-400": 400, "apx-200-s": 200, "rollei-superpan-200": 200}


def moved(points: list, shift: float) -> list:
    return [[round(a + shift, 3), round(b, 4)] for a, b in points]


def agfa(name: str, data: dict) -> dict:
    """Agfa's sheets → absolute charts for every developer.

    The 1995 sheets have one tone curve, taken as Refinal's.  Other times and Rodinal get its shape with the density above fog scaled to
    the gamma-time chart, and each developer is as fast as its exposure index says.
    """
    ch, first = data["charts"], data["developments"][0]
    if name in AGFA_ISO:
        family = {t: [[x, float(d)] for x, d in zip(curve(pts)[0].tolist(), np.maximum.accumulate(curve(pts)[1]), strict=True)] for t, pts in ch["tone"]["curves"].items()}
        shift = math.log10(0.8 / AGFA_ISO[name]) - speed_point(*at_time(family, first["minutes"]))[0]
        ch = ch | {"tone": {"curves": {t: moved(pts, shift) for t, pts in family.items()}}}
    if "gamma" in ch:
        ((_, drawn),) = ch["tone"]["curves"].items()
        x, d = curve(drawn)
        gamma = {k: curve(v) for k, v in ch["gamma"]["curves"].items()}
        at_first = float(np.interp(first["minutes"], *gamma[first["developer"]]))
        for v in data["developments"]:
            t, g = gamma[v["developer"]]
            family = {f"{m:g}": d[0] + (d - d[0]) * float(np.interp(m, t, g)) / at_first for m in sorted({float(v["minutes"]), t[0], t[-1], round(t[0] + t[-1]) / 2})}
            shift = math.log10(0.8 / data["exposure_index"][v["developer"]]) - speed_point(x, family[f"{v['minutes']:g}"])[0]
            ch = ch | {v["chart"]: {"curves": {m: moved(list(zip(x.tolist(), row.tolist(), strict=True)), shift) for m, row in family.items()}}}
    if "fog" in data:  # the curves start above the unexposed film
        family = {}
        for t, pts in ch["tone"]["curves"].items():
            x, d = curve(pts)
            least, down = data["fog"][t][0][1], x[0] - np.arange(1.0, 0.0, -0.1)
            family[t] = moved(list(zip(np.r_[down, x].tolist(), np.r_[least + (d[0] - least) * 10.0 ** (TOE * (down - x[0])), np.maximum.accumulate(d)].tolist(), strict=True)), 0.0)
        ch = ch | {"tone": {"curves": family}, "fog": data["fog"]}
    return data | {"charts": ch}


SOUND_DENSITY = 1.3  # of mid-grey on TF 12d: what its sheet aims at for digital sound tracks


def filmotec(name: str, data: dict) -> dict:
    """Filmotec's relative exposures → absolute ones, by the speed in each developer.  A developer without curves gets the other one's shape."""
    ch, first = data["charts"], next(v for v in data["developments"] if v["chart"] in data["charts"])
    family = {t: [[a, float(b)] for a, b in zip(curve(pts)[0].tolist(), np.maximum.accumulate(curve(pts)[1]), strict=True)] for t, pts in ch[first["chart"]]["curves"].items()}
    x, d = at_time(family, first["minutes"])
    charts = {k: v for k, v in ch.items() if k in ("log_sensitivity", "mtf")}
    for v in data["developments"]:
        if name == "wolfen-tf12":  # so steep that 0.1 above fog says nothing about its mid-grey
            shift = math.log10(8.0 / FILMS[name].box_iso) - float(np.interp(SOUND_DENSITY, d, x))
        else:
            shift = math.log10(0.8 / data["exposure_index"][v["developer"]]) - speed_point(x, d)[0]
        own = family if v is first else {f"{v['minutes']:g}": list(zip(x.tolist(), d.tolist(), strict=True))}
        charts[v["chart"]] = {"curves": {t: moved(pts, shift) for t, pts in own.items()}}
    return data | {"charts": charts} | ({} if "granularity" in data else {"granularity": {"rms_x1000": ASSUMED_RMS[name]}})


# Kentmere's sheets have no charts.  (average gradient, density of base and fog, RMS granularity × 1000, the RPX films whose sensitivity it gets).
# The gradient of 0.615 is what the ISO speed is defined for: 0.8 more density for 1.3 more log H.  Pan 200's sheet promises "mid-high" contrast (0.68 assumed).
# Base and fog: 0.28 to 0.34 in D-76 by users' measurements (Photrio); Pan 200 has a "low density base" (0.22 assumed).
# RPX 100 and 400 are reported to be Pan 100 and 400; their sheets give granularities of 7 and 14, and Pan 200 lies between
KENTMERE = {"kentmere-100": (0.615, 0.30, 7.0, ("rpx-100",)), "kentmere-200": (0.68, 0.22, 10.0, ("rpx-100", "rpx-400")), "kentmere-400": (0.615, 0.31, 14.0, ("rpx-400",))}
KENTMERE_FOG = 0.06  # as HP5 Plus; the rest is the base
RED_EDGE = 635.0  # nm


def rpx_sensitivity(name: str) -> tuple[np.ndarray, np.ndarray]:
    """Rollei's chart, one point every 50 nm.

    Straight from 600 to 650 nm a No. 25 filter would cost 11 times the light and not the sheet's 5, so red holds until ``RED_EDGE`` and then falls.
    """
    ((_, points),) = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))["charts"]["log_sensitivity"]["curves"].items()
    x, y = curve(points)
    x, y = np.r_[x[:-1], RED_EDGE, x[-1], 660.0], np.r_[y[:-1], y[-2] - 0.05, y[-1], y[-1] - 1.0]
    nm = np.arange(380.0, 661.0, 5.0)
    return nm, np.interp(nm, x, y) - y.max()


def kentmere(name: str, data: dict) -> dict:
    """HP5 Plus's curve, with the contrast and at the speed of the Kentmere film; the same for every developer, each at its own time from the sheet."""
    gradient, least, rms, rpx = KENTMERE[name]
    hp5 = load("hp5-plus")
    v = hp5["developments"][0]
    x, d = at_time(hp5["charts"][v["chart"]]["curves"], v["minutes"])
    net = np.maximum.accumulate(d) - d[0]
    k = 1.0
    for _ in range(30):
        k *= gradient / speed_point(x, k * net)[1]
    x = x + math.log10(0.8 / data["exposure_index"]) - speed_point(x, k * net)[0]
    points = [[round(float(a), 3), round(float(b), 4)] for a, b in zip(x, least + k * net, strict=True)]
    nm = rpx_sensitivity(rpx[0])[0]
    seen = np.mean([rpx_sensitivity(n)[1] for n in rpx], axis=0)
    charts = {dev["chart"]: {"curves": {f"{dev['minutes']:g}": points}} for dev in data["developments"]}
    charts["log_sensitivity"] = {"curves": {"0.3 above fog": [[float(a), round(float(b), 4)] for a, b in zip(nm, seen, strict=True)]}}
    return data | {"charts": charts, "granularity": {"rms_x1000": rms}, "base": least - KENTMERE_FOG}


REAGENT = "Polaroid reagent"  # the developer in the pod
INSTANT_GREY = 0.75  # density of a print for mid-grey at the box speed: assumed


def instant_shift(x: np.ndarray, d: np.ndarray, iso: float) -> float:
    """What turns a Polaroid sheet's relative log exposures into absolute ones, from the print's (falling) curve."""
    return math.log10(8.0 / iso) - float(np.interp(-INSTANT_GREY, -d, x))


def instant_negative(data: dict, iso: float) -> dict:
    """The negative of T-55 or T-665: exposed together with the print, so one shift holds for both.  Its granularity is a guess, as for Pan F Plus."""
    ch = data["charts"]
    x, d = curve(ch["tone"]["curves"]["print"])
    shift = instant_shift(x, np.minimum.accumulate(d), iso)
    a, b = curve(ch["tone"]["curves"]["negative"])
    minutes = {50: 0.38, 80: 0.5}[iso]
    charts = {"tone": {"curves": {str(minutes): [[u + shift, v] for u, v in zip(a.tolist(), np.maximum.accumulate(b).tolist(), strict=True)]}},
              "log_sensitivity": {"curves": {"0.3 above fog": ch["log_sensitivity"]["curves"]["print"]}}}
    return data | {"charts": charts, "granularity": {"rms_x1000": 8.0},
                   "developments": [{"developer": REAGENT, "chart": "tone", "minutes": minutes, "conditions": data["process"].replace(" at ", ", ")}]}


TOE = 2.0  # assumed: below the first point of a chart, density above fog falls with this power of the exposure


def in_daylight(data: dict) -> dict:
    """Printing film exposed to a lamp of ``lamp_k`` → its curves in daylight, which has more of the blue that it sees, for the same lux·s.

    A sheet that gives base and fog as numbers has curves that start above them; the toe is continued down to there.
    """
    g = spectral_grid()
    nm, log_s = curve(data["charts"]["log_sensitivity"]["curves"]["0.3 above fog"])
    s = np.where(nm[-1] >= g.wavelengths, 10.0 ** np.interp(g.wavelengths, nm, log_s), 0.0)

    def seen(energy: np.ndarray) -> float:
        return float((energy * s).sum() / (energy * colour.cmf(g)[1]).sum())

    shift = math.log10(seen(colour.daylight(5503.0, g)) / seen(colour.blackbody(data["lamp_k"], g)))
    charts = dict(data["charts"])
    for v in data["developments"]:
        family = {}
        for t, pts in charts[v["chart"]]["curves"].items():
            x, d = curve(pts)
            d = np.maximum.accumulate(d)
            if "net_fog" in data:
                least = data["base_density"] + data["net_fog"][t]
                down = x[0] - np.arange(1.0, 0.0, -0.1)
                x, d = np.r_[down, x], np.r_[least + (d[0] - least) * 10.0 ** (TOE * (down - x[0])), d]
            family[t] = [[round(float(a - shift), 4), round(float(b), 4)] for a, b in zip(x, d, strict=True)]
        charts[v["chart"]] = charts[v["chart"]] | {"curves": family}
    if "net_fog" in data:
        charts["fog"] = {t: [[0.0, data["base_density"] + f]] for t, f in data["net_fog"].items()}
    return data | {"charts": charts}


def load(name: str) -> dict:
    if name in ("polaroid-55-negative", "polaroid-665-negative"):
        return instant_negative(json.loads((DATA / f"{name[:-9]}.json").read_text(encoding="utf-8")), 50 if "-55-" in name else 80)
    data = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    if name in ILFORD:
        return ilford(name, data)
    if name in FERRANIA:
        return ferrania(name, data)
    if name == "neopan-ortho":
        return neopan_ortho(data)
    if name.startswith(("apx-", "rollei-")):
        return agfa(name, data)
    if name.startswith("wolfen-"):
        return filmotec(name, data)
    if name in KENTMERE:
        return kentmere(name, data)
    if "lamp_k" in data:
        return in_daylight(data)
    if "spectrogram" in data["charts"] and not name.startswith("fomapan"):  # Fujifilm
        grain = {"granularity": {"rms_x1000": ASSUMED_RMS[name]}} if name in ASSUMED_RMS else {}
        return data | grain | {"charts": data["charts"] | {"log_sensitivity": unlit(data["charts"]["spectrogram"], 5400.0)}}
    return foma(data) if name.startswith("fomapan") else data


def photon_sensitivity(points) -> list[float]:
    """Published log sensitivity (per unit of energy) → relative sensitivity per photon on the app's grid.

    A photon of wavelength λ carries energy ∝ 1/λ, hence the division by λ.
    """
    return per_photon(points, GRID)


def per_photon(points, nm: np.ndarray) -> list[float]:
    x, y = curve(points)
    slope = (y[-1] - y[-3]) / (x[-1] - x[-3])
    log_s = np.where(x[-1] >= nm, np.interp(nm, x, y), y[-1] + slope * (nm - x[-1]))
    s = 10.0**log_s / nm / (10.0 ** np.interp(GRID, x, y) / GRID).max()
    return [float(f"{v:.4g}") if v > 1e-5 else 0.0 for v in s]


def published(data: dict, base: float) -> list[dict]:
    """The sheet's curves per developer, as density above the base."""
    return [{"developer": v["developer"], "conditions": v["conditions"], "source": v.get("source", data["source"]), "normal_minutes": v["minutes"],
             "curves": [{"minutes": float(t), "points": [[round(x, 3), round(max(d - base, 0.0), 4)] for x, d in pts]}
                        for t, pts in sorted(data["charts"][v["chart"]]["curves"].items(), key=lambda kv: float(kv[0]))]}
            for v in data["developments"]]


@dataclass(frozen=True)
class Film:
    """What the datasheet doesn't say: names, and the model's starting point."""

    id: str
    name: str
    box_iso: float
    # mean diameter (µm) and diameter ÷ thickness of the model's grains; the default is generic-bw-pan-400's
    geometry: tuple = ((1.14, 18.5), (0.4, 2.16), (0.37, 1.0))
    grains_per_clump: float = 45
    base_um: float = 125
    lens_filter: str | None = None  # infrared film: the filter it is meant for
    label: str = "Panchromatic emulsion"
    toe_weight: float = 1.0  # how much more the toe counts in the fit, where the speed is measured
    base: dict = field(default_factory=dict)  # what is different about it
    start: dict = field(default_factory=lambda: {
        "log_sigma": [0.6, 0.6, 0.6], "per_um2": [21.6, 65.5, 59.6], "quantum_efficiency": [0.0178, 0.00752, 0.000423],
        "max_density": 2.8})


# Frieser's K (µm) for a sheet without an MTF chart, from the nearest film that has one: T-Max 100 6, Plus-X 11, Tri-X 14, Double-X 17
SCATTER = {"sfx-200": 14, "acros-100-ii": 7, "pan-f-plus": 8.5, "fp4-plus": 11, "hp5-plus": 14, "neopan-400": 14, "neopan-1600": 18.5, "delta-3200": 18.5,
           "ferrania-p30": 10, "ferrania-p33": 12, "ferrania-orto": 8.5, "neopan-ortho": 8.5,
           "wolfen-un54": 12, "wolfen-np100": 12, "wolfen-dn21": 12, "wolfen-dp31": 16, "wolfen-p400": 14,
           "kentmere-100": 11, "kentmere-200": 12, "kentmere-400": 14}  # Kentmere: as FP4 Plus and HP5 Plus; Filmotec: 0.80 or 0.70 at 30 cycles/mm; P 400 as Tri-X


# for a sheet without a spectral sensitivity chart: the generic panchromatic stock's peaks and widths
WINDOW = {"native_blue": 1.0, "sensitised": {"model": "bands", "bands": [
    {"peak_nm": 540, "fwhm_nm": 60, "gain": 0.8}, {"peak_nm": 630, "fwhm_nm": 50, "gain": 0.7}]}}


def stock(film: Film, data: dict, fit: dict) -> dict:
    ch = data["charts"]
    pops = [{"id": i, "mean_diameter_um": d, "log_sigma": s, "per_um2": n, "quantum_efficiency": q, "hits_to_develop": 4, "aspect_ratio": a}
            for i, (d, a), s, n, q in zip(("fast", "medium", "slow"), film.geometry, fit["log_sigma"], fit["per_um2"],
                                          fit["quantum_efficiency"], strict=True)]
    # above 100% are the developer's edge effects, which the development model makes itself
    mtf = {"mode": "sampled", "points": [[f, min(round(r / 100, 3), 1.0)] for f, r in ch["mtf"]["curves"]["mtf"]]} if "mtf" in ch else {"mode": "derived"} | ({"scatter_um": SCATTER[key]} if (key := film.id.removesuffix("-style").replace("kentmere-pan", "kentmere")) in SCATTER else {})
    return {
        "schema_version": 1, "type": "stock", "id": film.id, "name": film.name,
        "inherits": None, "kind": "film", "process_type": "bw_negative", "box_iso": film.box_iso,
        **({"lens_filter": film.lens_filter} if film.lens_filter else {}),
        "base": {"material": "triacetate", "thickness_um": film.base_um, "base_density": fit["base_density"],
                 "antihalation": {"type": "dyed_base", "strength": 0.62},
                 "halation": {"mode": "derived", "back_reflectance": 0.04}} | film.base,
        "optics": {"halation": True, "mtf": True, "light_path": True},
        "layers": [{
            "id": "emulsion", "role": "emulsion", "label": "Infrared-sensitive emulsion" if film.lens_filter else film.label, "thickness_um": 10.0,
            "sensitivity": {"native_blue": 0.0, "sensitised": {
                "model": "sampled", "start_nm": 380, "step_nm": 5,
                "values": photon_sensitivity(ch["log_sensitivity"]["curves"]["0.3 above fog"])}} | ({"infrared": {
                    "model": "sampled", "start_nm": 785, "step_nm": 5,
                    "values": per_photon(ch["log_sensitivity"]["curves"]["0.3 above fog"], INFRARED)}} if film.lens_filter else {}) if "log_sensitivity" in ch else WINDOW,
            "grain": {"shape": "tabular", "fog_probability": fit["fog_probability"], "populations": pops,
                      "clumping": {"radius_um": 1.25, "grains_per_clump": film.grains_per_clump, "fraction": 0.1}},
            "response": {"mode": "emergent"},
            "dye": {"forms": "silver", "spectral_density": {"model": "neutral", "value": 1.0},
                    "max_density": fit["max_density"], "cloud_radius_um": 0.0, "masking_coupler": None},
            "mtf": mtf,
        }],
        "couplers": {"dir": []},
        "published_development": published(data, fit["base_density"]),
    }


FILMS = {
    "tri-x-400": Film("tri-x-400-style", "Tri-X 400 style (35 mm)", 400),
    "hp5-plus": Film("hp5-plus-style", "HP5 Plus style (35 mm)", 400,
        geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0))),
    "pan-f-plus": Film("pan-f-plus-style", "Pan F Plus style", 50,
        geometry=((0.55, 4.0), (0.32, 2.0), (0.25, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [45.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0008],
               "max_density": 3.0}),
    "fp4-plus": Film("fp4-plus-style", "FP4 Plus style", 125,
        geometry=((0.75, 5.0), (0.38, 2.0), (0.3, 1.0)),
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0006],
               "max_density": 2.8}),
    "polaroid-55-negative": Film("polaroid-55-negative-style", "Polaroid 55 style (negative)", 50,
        geometry=((0.55, 4.0), (0.32, 2.0), (0.25, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [45.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0008],
               "max_density": 2.5}),
    "polaroid-665-negative": Film("polaroid-665-negative-style", "Polaroid 665 style (negative)", 80,
        geometry=((0.55, 4.0), (0.32, 2.0), (0.25, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [45.0, 120.0, 120.0], "quantum_efficiency": [0.03, 0.01, 0.0012],
               "max_density": 2.2}),
    "delta-3200": Film("delta-3200-style", "Delta 3200 style (35 mm)", 3200,
        geometry=((1.5, 12.0), (0.6, 3.0), (0.45, 1.0)),
        start={"log_sigma": [0.6, 0.6, 0.6], "per_um2": [15.0, 35.0, 40.0], "quantum_efficiency": [0.03, 0.01, 0.0006],
               "max_density": 2.8}),
    "acros-100-ii": Film("acros-100-ii-style", "Neopan Acros 100 II style", 100,
        geometry=((0.7, 14.0), (0.32, 3.0), (0.25, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [45.0, 120.0, 120.0], "quantum_efficiency": [0.012, 0.004, 0.0005],
               "max_density": 3.2}),
    "neopan-400": Film("neopan-400-style", "Neopan 400 style (35 mm)", 400,
        geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0))),
    "neopan-1600": Film("neopan-1600-style", "Neopan 1600 style (35 mm)", 1600,
        geometry=((1.3, 8.0), (0.55, 3.0), (0.42, 1.0)),
        start={"log_sigma": [0.6, 0.6, 0.6], "per_um2": [18.0, 40.0, 45.0], "quantum_efficiency": [0.025, 0.008, 0.0005],
               "max_density": 2.6}),
    "neopan-ortho": Film("neopan-ortho-style", "Neopan Ortho style (sheet film)", 20, base_um=175, base={"material": "polyester (PET)"}, label="Orthochromatic emulsion",
        geometry=((0.55, 4.0), (0.32, 2.0), (0.25, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [45.0, 120.0, 120.0], "quantum_efficiency": [0.01, 0.003, 0.0004],
               "max_density": 2.4}),
    "double-x": Film("double-x-style", "Double-X style", 250,
        geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0))),
    # Printing films, on 4.7 mil ESTAR.  Box ISO: from their own curves, in daylight.  2234's base is grey; 2366's is clear, and a yellow
    # dye in the emulsion holds back the only light that it sees (the strength is assumed)
    "kodak-2234": Film("kodak-2234-style", "Kodak 2234 duplicating negative style", 4, base_um=120, base={"material": "polyester (ESTAR)"},
        geometry=((0.32, 3.0), (0.2, 2.0), (0.15, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [100.0, 200.0, 200.0], "quantum_efficiency": [0.004, 0.001, 0.0002],
               "max_density": 2.8}),
    "kodak-2366": Film("kodak-2366-style", "Kodak 2366 duplicating positive style", 2, base_um=120, label="Blue-sensitive emulsion",
        base={"material": "polyester (ESTAR)", "antihalation": {"type": "dyed_base", "strength": 0.9}},
        geometry=((0.5, 3.0), (0.3, 2.0), (0.22, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [50.0, 120.0, 120.0], "quantum_efficiency": [0.0015, 0.0005, 0.0001],
               "max_density": 4.2}),
    # P30's box says 80; its own curves say 28, so it comes out with dark shadows, as it is known for
    "ferrania-p30": Film("ferrania-p30-style", "Ferrania P30 style (35 mm)", 80,
        geometry=((0.75, 5.0), (0.38, 2.0), (0.3, 1.0)),
        start={"log_sigma": [0.4, 0.4, 0.5], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.005, 0.002, 0.0004],
               "max_density": 3.2}),
    "ferrania-p33": Film("ferrania-p33-style", "Ferrania P33 style (35 mm)", 160,
        geometry=((0.75, 5.0), (0.38, 2.0), (0.3, 1.0)),
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0006],
               "max_density": 2.8}),
    "ferrania-orto": Film("ferrania-orto-style", "Ferrania Orto style (35 mm)", 50, label="Orthochromatic emulsion",
        geometry=((0.55, 4.0), (0.32, 2.0), (0.25, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [45.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0008],
               "max_density": 3.4}),
    "tmax-400": Film("tmax-400-style", "T-Max 400 style", 400,
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 150.0, 150.0], "quantum_efficiency": [0.06, 0.015, 0.001],
               "max_density": 3.2}),
    "tmax-100": Film("tmax-100-style", "T-Max 100 style", 100,
        geometry=((0.7, 14.0), (0.32, 3.0), (0.25, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [45.0, 120.0, 120.0], "quantum_efficiency": [0.012, 0.004, 0.0005],
               "max_density": 3.2}),
    "tri-x-pan-1999": Film("tri-x-pan-1999-style", "Tri-X Pan 1999 style (35 mm)", 400),
    "plus-x-2002": Film("plus-x-2002-style", "Plus-X Pan 2002 style (35 mm)", 125,
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.012, 0.004, 0.0004],
               "max_density": 3.0}),
    # HIE's base is 4 mil ESTAR with nothing against halation.  The strength stands for what the emulsion scatters back
    # before it gets there: with it the base returns a quarter of the exposure, as the MTF chart's start at 80% says.
    "hie": Film("hie-style", "Kodak HIE infrared style", 50, geometry=((1.14, 6.0), (0.5, 2.0), (0.4, 1.0)), base_um=102, lens_filter="25",
        base={"material": "polyester (ESTAR)", "antihalation": {"type": "dyed_base", "strength": 0.39}}),
    "sfx-200": Film("sfx-200-style", "Ilford SFX 200 style", 200, geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0)), lens_filter="89B"),
    "apx-25": Film("agfapan-apx-25-style", "Agfapan APX 25 style", 25, base_um=120,
        geometry=((0.55, 4.0), (0.32, 2.0), (0.25, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [45.0, 120.0, 120.0], "quantum_efficiency": [0.01, 0.003, 0.0004],
               "max_density": 2.6}),
    "apx-100": Film("agfapan-apx-100-style", "Agfapan APX 100 style", 100, base_um=120,
        geometry=((0.75, 5.0), (0.38, 2.0), (0.3, 1.0)),
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0006],
               "max_density": 2.8}),
    "apx-400": Film("agfapan-apx-400-style", "Agfapan APX 400 style", 400, base_um=120,
        geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0))),
    "apx-200-s": Film("agfapan-apx-200-s-style", "Agfapan APX 200 S style", 200, base_um=100, base={"material": "polyester (PET)"}, label="Extended red emulsion",
        geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0))),
    "rollei-infrared-400": Film("rollei-infrared-400-style", "Rollei Infrared 400 style", 400, base_um=100, base={"material": "polyester (PET)"}, lens_filter="89B",  # a long, flat curve with little grain: takes flat grains of many sizes
        toe_weight=10.0, geometry=((1.45, 20.0), (0.5, 6.0), (0.3, 1.5)),
        start={"log_sigma": [0.7, 0.8, 0.6], "per_um2": [50.0, 300.0, 200.0], "quantum_efficiency": [0.6, 0.02, 0.0004],
               "max_density": 2.6}),
    "rollei-retro-80s": Film("rollei-retro-80s-style", "Rollei Retro 80S style", 80, base_um=100, base={"material": "polyester (PET)"}, label="Extended red emulsion",
        geometry=((0.75, 5.0), (0.38, 2.0), (0.3, 1.0)),
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.012, 0.004, 0.0004],
               "max_density": 2.8}),
    "rollei-superpan-200": Film("rollei-superpan-200-style", "Rollei Superpan 200 style", 200, base_um=100, base={"material": "polyester (PET)"}, label="Extended red emulsion",
        geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0))),
    # Filmotec.  The strength of 0.9 is for films with a layer against halation under the emulsion; P 400 has none and a clear base, so as HIE
    "wolfen-un54": Film("wolfen-un54-style", "Wolfen UN54 style", 100, base_um=135,
        geometry=((0.75, 5.0), (0.38, 2.0), (0.3, 1.0)),
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0006],
               "max_density": 2.4}),
    "wolfen-np100": Film("wolfen-np100-style", "Wolfen NP100 style", 100, base={"antihalation": {"type": "dyed_base", "strength": 0.9}},
        geometry=((0.75, 5.0), (0.38, 2.0), (0.3, 1.0)),
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0006],
               "max_density": 2.4}),
    "wolfen-p400": Film("wolfen-p400-style", "Wolfen P400 style", 250, base_um=100,
        base={"material": "polyester (PET)", "antihalation": {"type": "dyed_base", "strength": 0.39}},
        geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0))),
    "wolfen-dn21": Film("wolfen-dn21-style", "Wolfen DN21 duplicating negative style", 13,
        base={"material": "polyester (PET)", "antihalation": {"type": "dyed_base", "strength": 0.9}},
        geometry=((0.5, 3.0), (0.3, 2.0), (0.22, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [50.0, 120.0, 120.0], "quantum_efficiency": [0.01, 0.003, 0.0004],
               "max_density": 2.8}),
    "wolfen-dp31": Film("wolfen-dp31-style", "Wolfen DP31 duplicating positive style", 3,
        base={"material": "polyester (PET)", "antihalation": {"type": "dyed_base", "strength": 0.9}},
        geometry=((0.5, 3.0), (0.3, 2.0), (0.22, 1.0)),
        start={"log_sigma": [0.5, 0.5, 0.5], "per_um2": [50.0, 120.0, 120.0], "quantum_efficiency": [0.0015, 0.0005, 0.0001],
               "max_density": 3.4}),
    "wolfen-tf12": Film("wolfen-tf12-style", "Wolfen TF12 sound recording style", 50, label="Orthochromatic emulsion",
        base={"material": "polyester (PET)", "antihalation": {"type": "dyed_base", "strength": 0.9}},
        geometry=((0.5, 3.0), (0.3, 2.0), (0.22, 1.0)),
        start={"log_sigma": [0.3, 0.3, 0.3], "per_um2": [50.0, 120.0, 120.0], "quantum_efficiency": [0.004, 0.002, 0.0008],
               "max_density": 5.2}),
    "kentmere-100": Film("kentmere-pan-100-style", "Kentmere Pan 100 style", 100,
        geometry=((0.75, 5.0), (0.38, 2.0), (0.3, 1.0)),
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [30.0, 120.0, 120.0], "quantum_efficiency": [0.02, 0.006, 0.0006],
               "max_density": 2.8}),
    "kentmere-200": Film("kentmere-pan-200-style", "Kentmere Pan 200 style", 200,
        geometry=((0.85, 5.0), (0.42, 2.0), (0.33, 1.0)),
        start={"log_sigma": [0.5, 0.6, 0.6], "per_um2": [26.0, 90.0, 90.0], "quantum_efficiency": [0.02, 0.006, 0.0006],
               "max_density": 2.8}),
    "kentmere-400": Film("kentmere-pan-400-style", "Kentmere Pan 400 style", 400,
        geometry=((0.95, 5.0), (0.45, 2.0), (0.37, 1.0))),
    "fomapan-100": Film("fomapan-100-style", "Fomapan 100 style (35 mm)", 100, base_um=135,
        start={"log_sigma": [0.6, 0.6, 0.6], "per_um2": [30.0, 90.0, 90.0], "quantum_efficiency": [0.007, 0.0025, 0.0003],
               "max_density": 2.8}),
    "fomapan-200": Film("fomapan-200-style", "Fomapan 200 style (35 mm)", 200, base_um=135,
        start={"log_sigma": [0.6, 0.6, 0.6], "per_um2": [30.0, 90.0, 90.0], "quantum_efficiency": [0.012, 0.004, 0.0003],
               "max_density": 3.2}),
    "fomapan-400": Film("fomapan-400-style", "Fomapan 400 style (35 mm)", 400, base_um=135),
}


def development() -> Development:
    """D-76 by the general model: the grains are fitted without the help of the published curves."""
    return preset_groups.development("d76-standard", match_published=False)


def fit_film(film: Film, data: dict, last: dict | None = None) -> dict:
    """``last``: an earlier fit, which is the starting point if it is better than the film's own."""
    first, start = data["developments"][0], film.start
    family, minutes = data["charts"][first["chart"]]["curves"], first["minutes"]
    x, want = at_time(family, minutes)
    # less light than the first point changes nothing: that is the unexposed film
    dark = x[0] - np.arange(3.0, 0.0, -0.3)
    x, want = np.concatenate([dark, x]), np.concatenate([np.full(len(dark), want[0]), want])
    base, fog = base_and_fog(data["charts"].get("fog", family), minutes)
    if "base" in data:
        base, fog = data["base"], base + fog - data["base"]
    if fog < 0.01:  # no growth with time to tell them apart
        base, fog = base + fog - 0.01, 0.01
    dev, rms = development(), data["granularity"]["rms_x1000"]

    def unpack(p) -> dict:
        s, n, q = np.exp(p[:3]), np.exp(p[3:6]), np.exp(p[6:9])
        return {"log_sigma": np.clip(s, 0.15, 0.9).tolist(), "per_um2": np.clip(n, 0.1, 500).tolist(),
                "quantum_efficiency": np.clip(q, 1e-7, 1).tolist(), "max_density": float(np.clip(math.exp(p[9]), start["max_density"] - 0.2, start["max_density"] + 0.6)),
                "fog_probability": float(np.clip(math.exp(p[10]), 0, 0.2)), "base_density": round(base, 3)}

    weight = np.where(want < want[0] + 0.25, film.toe_weight, 1.0)
    exact = 1.0  # exact granularity ÷ the quick one used while fitting

    def loss(p) -> float:
        f = unpack(p)
        made = Stock.model_validate(stock(film, data, f))
        fm = prepare(made, dev)
        d = mean_density(fm, x)[0]
        cal = calibrate(made, dev)
        # thinner parts have less grain, with the root of the density above base and fog (BBC Monograph 54)
        shape = 0.0
        for net in (0.25, 0.5):
            at = analytic_granularity(fm, float(np.interp(net, cal.density - cal.d_min, cal.log_h)))
            shape += math.log(at / cal.rms_granularity / math.sqrt(net)) ** 2
        away = sum((math.log(a / b)) ** 2 for k in ("log_sigma",) for a, b in zip(f[k], start[k], strict=True))
        return float(np.average((d - want) ** 2, weights=weight) + (3e-2 * math.log(cal.rms_granularity * exact * 1000 / rms)) ** 2
                     + 1e-4 * shape + 1e-5 * away + 1e-5 * math.log(f["max_density"] / start["max_density"]) ** 2)

    begin = [np.log([*start["log_sigma"], *start["per_um2"], *start["quantum_efficiency"], start["max_density"], fog / start["max_density"]])]
    if last is not None:
        begin.append(np.log([*last["log_sigma"], *last["per_um2"], *last["quantum_efficiency"], last["max_density"], max(last["fog_probability"], 1e-6)]))
    table = LayerModel._build_kappa  # exact, but most of the time of an evaluation
    LayerModel._build_kappa = lambda self: None
    p = min(begin, key=loss)
    LayerModel._build_kappa = table
    pipeline.clear_cache()
    for step in (0.3, 0.15, 0.08):
        LayerModel._build_kappa = lambda self: None
        try:
            p = nelder_mead(loss, p, step=step, iters=500, tol=1e-9)
            made = Stock.model_validate(stock(film, data, unpack(p)))
            quick = calibrate(made, dev).rms_granularity
        finally:
            LayerModel._build_kappa = table
        pipeline.clear_cache()
        true = calibrate(made, dev).rms_granularity
        pipeline.clear_cache()
        exact = true / quick
        print(f"{film.id}: loss {loss(p):.3g}, granularity {true * 1000:.1f}")
        pipeline.clear_cache()
    return {k: [float(f"{v:.4g}") for v in val] if isinstance(val, list) else float(f"{val:.4g}") for k, val in unpack(p).items()}


def main() -> None:
    refit = to_fit(FILMS)
    for name, film in FILMS.items():
        data = load(name)
        fit_path = DATA / f"{name}.fit.json"
        if name in refit:
            last = json.loads(fit_path.read_text(encoding="utf-8")) if fit_path.exists() else None
            fit_path.write_text(json.dumps(fit_film(film, data, last), indent=1) + "\n", encoding="utf-8", newline="\n")
        elif refit and len(refit) < len(FILMS):
            continue  # so that films can be fitted at the same time
        fit = json.loads(fit_path.read_text(encoding="utf-8"))
        write_atomic(ROOT / "presets/stocks" / f"{film.id}.json", format_preset(stock(film, data, fit)))


if __name__ == "__main__":
    main()
