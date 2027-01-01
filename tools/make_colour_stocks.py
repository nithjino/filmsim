"""Make the colour negative stock presets that follow a maker's datasheet (Kodak, Fujifilm, Agfa, InovisCoat, Harman).

    python tools/make_colour_stocks.py [--fit [film …]]

Reads ``tools/film_data/<film>.json`` (traced by ``trace_datasheet.py``) and writes
``presets/stocks/``.  ``--fit`` fits the films again; otherwise the stored result in
``film_data/<film>.fit.json`` is used.

From the sheet:

* **Tone** (Status M, daylight): turned into the amount of each dye, which the grains are fitted to.
* **Dyes**: the spectrum of a mid-grey patch above D-min is exactly the sum of the three dyes.  The Vision3 sheet has each dye's own.
* **Masks**: the D-min spectrum above the clear base.
* **Sensitivities**: as measured, so behind the layers above; the light path is divided out again.
* **MTF**: each layer's curve is split into a blur and the couplers' edge effect, which gives the couplers their
  strength.  This takes the curves to start from 100% at coarse detail.
* **Granularity**: Kodak gives only its ratio between films, from the print grain index.  Fujifilm gives an RMS
  value, taken as a visual reading through all layers.  The Vision3 sheet has a value for each layer.
* **Colours from another film** (``colours_from``): Wolfen NC500's sheet has only tone curves.  Sensitivities, dyes and MTF are
  Agfacolor Portrait 160's, with the masks and the base adjusted to NC500's own D-min.
* **Phoenix II** has only its sensitivities on the sheet.  Its tone curves are made from the first Phoenix's (``phoenix_ii``), its dyes and MTF are
  Agfa Vista 200's.  It has no masks: the dyes' unwanted absorption stays, and the purple of its base is a stain.
* **Fourth layer** (most Fujifilm negatives): the sensitivity of its cyan-sensitive layer, and that its image is a light magenta.

Not on any sheet, so assumed: how the neutral spectrum divides into three dyes, that each mask cancels all of its
dye's unwanted absorption, which layer inhibits which, that the couplers run out at a mid-grey, the yellow filter,
absorptances, layer thicknesses, the granularity of Portra 400, and how dense the fourth layer gets and how much it inhibits.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

import numpy as np
import preset_groups
from preset_groups import ROOT, curve, format_preset, sampled, to_fit

from filmsim.presets.library import write_atomic
from filmsim.schema.models import Development, Stock
from filmsim.settings import spectral_grid
from filmsim.sim import colour
from filmsim.sim.calibrate import calibrate
from filmsim.sim.emulsion import neutral_phi
from filmsim.sim.fit import nelder_mead
from filmsim.sim.grain import LN10, coupler_supply
from filmsim.sim.pipeline import clear_cache, covering, mean_density, prepare
from filmsim.sim.positive import dyes_for

DATA = Path(__file__).resolve().parent / "film_data"
GRID = np.arange(380, 781, 5)
RGB = "RGB"
LAYERS = {"R": "red", "G": "green", "B": "blue", "C": "cyan"}  # C: a fourth layer, if the film has one

# ISO 5-3 Status M: log10 of the relative spectral products (peak 5), every 10 nm
STATUS_M = {
    "B": (410, (2.103, 4.111, 4.632, 4.871, 5.000, 4.955, 4.743, 4.343, 3.743, 2.990, 1.852)),
    "G": (470, (1.152, 2.207, 3.156, 3.804, 4.272, 4.626, 4.872, 5.000, 4.995, 4.818, 4.458, 3.915, 3.172, 2.239, 1.070)),
    "R": (610, (2.109, 4.479, 5.000, 4.899, 4.578, 4.252, 3.875, 3.491, 3.099, 2.687)),
}


def load(name: str) -> dict:
    data = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    if name in D_MIN_IN_DYES:
        dyes = data["charts"]["dyes"]
        dyes["curves"] = without_d_min(dyes["curves"], D_MIN_IN_DYES[name])
    film = FILMS.get(name)
    if name == "phoenix-ii":
        data = phoenix_ii(data)
    if film is not None and film.colours_from:
        other = json.loads((DATA / f"{film.colours_from}.json").read_text(encoding="utf-8"))["charts"]
        dyes = other["dyes"] | {"curves": with_d_min(other["dyes"]["curves"], tone(data)[1][0])}
        data["charts"] |= {"log_sensitivity": other["log_sensitivity"], "dyes": dyes, "mtf": other["mtf"]}
    if film is not None and film.assumed_rms:
        data["granularity"] = {"rms_x1000": film.assumed_rms}
    if film is not None and film.at_box_speed:
        x, d = tone(data)
        shift = math.log10(sheet_iso(x, d) / film.box_iso)
        ch = data["charts"]["tone"]["curves"]
        ch |= {c: [[round(a + shift, 4), b] for a, b in pts] for c, pts in ch.items()}
    return data


# Phoenix II against the first Phoenix, which Harman calls "higher contrast than most conventional colour films".  The second has "a more normal contrast" and
# "a wider exposure latitude".  Harman has labs scan the first with less contrast and saturation (-3, -3) and the second with more (+3, +2), so it can't be far from
# an ordinary film.  Slope × 0.6 (assumed), of which users' "less dense" negatives are the one part and the latitude the other
PHOENIX_DENSITY, PHOENIX_LATITUDE = 0.75, 1.25
PHOENIX_DYES = "vista-200"  # of the same speed, with each chart that is needed


def phoenix_ii(data: dict) -> dict:
    """The sheet's sensitivities, without the daylight they were measured with, and what stands in for the other charts."""
    ch = data["charts"]
    day = np.log10(colour.daylight(5503.0, spectral_grid()))
    sens = {c: [[a, round(b - float(np.interp(a, spectral_grid().wavelengths, day)), 4)] for a, b in pts if a >= 380] for c, pts in ch["spectrogram"]["curves"].items()}
    top = max(b for pts in sens.values() for _, b in pts)
    sens = {c: [[a, round(b - top, 4)] for a, b in pts] for c, pts in sens.items()}
    first = json.loads((DATA / "phoenix-200.json").read_text(encoding="utf-8"))["charts"]["tone"]["curves"]
    curves = {c: [[round(a * PHOENIX_LATITUDE, 4), round(pts[0][1] + (b - pts[0][1]) * PHOENIX_DENSITY, 4)] for a, b in pts] for c, pts in first.items()}
    # Vista 200's dyes with the absorption that its masks cancel in Vista itself
    other = json.loads((DATA / f"{PHOENIX_DYES}.json").read_text(encoding="utf-8"))["charts"]
    preset = json.loads((ROOT / f"presets/stocks/{FILMS[PHOENIX_DYES].id}.json").read_text(encoding="utf-8"))
    dyes = {d: np.array(next(lay for lay in preset["layers"] if lay["id"] == LAYERS[c])["dye"]["spectral_density"]["values"]) for c, d in zip("BGR", "YMC", strict=True)}
    # base: grey, magenta and a little blue absorption that give the D-min of the first film's three curves
    want = np.array([curves[c][0][1] for c in RGB])
    parts = np.array([np.ones(len(GRID)), np.exp(-4 * math.log(2) * ((GRID - 545) / 90) ** 2), 1 - smoothstep(500, 6)])
    p = np.array([want.min(), 0.4, 0.0])
    for _ in range(20):
        jac = np.stack([(status_m((p + 1e-4 * e) @ parts) - status_m(p @ parts)) / 1e-4 for e in np.eye(3)], axis=1)
        p = p + np.linalg.solve(jac, want - status_m(p @ parts))
    mid = [float(np.interp(math.log10(8.0 / 200) - math.log10(math.sqrt(2) / 200) + speed_log_h(curves), *curve(curves[c]))) - curves[c][0][1] for c in RGB]

    def listed(v: np.ndarray) -> list:
        return [[int(a), round(float(b), 4)] for a, b in zip(GRID, v, strict=True)]

    made = {"d_min": listed(p @ parts)} | {k: listed(v) for k, v in dyes.items()}
    amounts = amounts_for({"base": 0.0, "mask": {}, "stain": p @ parts, "dye": {c: dyes[d] for c, d in zip("BGR", "YMC", strict=True)}}, np.array([mid]))[0]
    made["midscale"] = listed(sum(q * dyes[d] for q, d in zip(amounts, "CMY", strict=True)))
    return data | {"unmasked": True, "charts": {"tone": {"curves": curves}, "log_sensitivity": {"curves": sens}, "dyes": {"curves": made}, "mtf": other["mtf"]}}


def speed_log_h(curves: dict) -> float:
    """log H of the ISO 5800 speed point of these curves."""
    at = {c: float(np.interp(pts[0][1] + 0.15, np.maximum.accumulate([b for _, b in pts]), [a for a, _ in pts])) for c, pts in curves.items()}
    return (at["G"] + max(at.values())) / 2


def without_d_min(curves: dict, share: dict[str, float]) -> dict:
    """Dye curves that were printed with a part of D-min in them → the dyes alone, at a peak of 1."""
    d_min, out = dict(map(tuple, curves["d_min"])), dict(curves)
    for c, k in share.items():
        net = {nm: max(v - k * d_min[nm], 0.0) for nm, v in curves[c]}
        out[c] = [[nm, round(v / max(net.values()), 4)] for nm, v in net.items()]
    return out


def with_d_min(curves: dict, want: np.ndarray) -> dict:
    """Another film's dye chart, with its base and its two masks scaled to this Status M D-min (R, G, B).  The dyes stay."""
    nm, old = curve(curves["d_min"])
    base = float(old[(nm >= 600) & (nm <= 700)].min())
    red = 1.0 / (1.0 + np.exp(-(nm - 500) / 6))  # where the cyan dye's mask is; the magenta dye's is below, as in spectra()
    parts = np.array([np.ones(len(nm)), (old - base) * (1 - red), (old - base) * red])

    def seen(p):
        return status_m(np.interp(GRID, nm, p @ parts))

    p = np.array([base, 1.0, 1.0])
    for _ in range(20):
        jac = np.stack([(seen(p + 1e-4 * e) - seen(p)) / 1e-4 for e in np.eye(3)], axis=1)
        p = p + np.linalg.solve(jac, want - seen(p))
    new = p @ parts
    at, mid = curve(curves["midscale"])  # one of the two may reach a little further
    return {"d_min": [[a, round(b, 4)] for a, b in zip(nm.tolist(), new.tolist(), strict=True)],
            "midscale": [[a, round(b, 4)] for a, b in zip(at.tolist(), (mid + np.interp(at, nm, new - old)).tolist(), strict=True)]}


def sheet_iso(x: np.ndarray, d: np.ndarray) -> float:
    """ISO 5800 speed of a colour negative film's published curves."""
    at = [np.interp(d[0, i] + 0.15, d[:, i], x) for i in range(3)]
    return math.sqrt(2) / 10 ** ((at[1] + max(at)) / 2)


def on_grid(points) -> np.ndarray:
    return np.interp(GRID, *curve(points))


def order(data: dict) -> str:
    """The film's emulsion layers, top to bottom."""
    if "layer_order" in data:
        return data["layer_order"]
    return "BGCR" if "C" in data["charts"]["log_sensitivity"]["curves"] else "BGR"


def mtf_curve(data: dict, c: str) -> tuple[np.ndarray, np.ndarray]:
    """(cycles/mm, %) of a layer; some sheets have one curve for the whole film."""
    curves = data["charts"]["mtf"]["curves"]
    return curve(curves[c] if c in curves else curves["all"])


@cache
def status_m_weights() -> np.ndarray:
    out = np.zeros((3, len(GRID)))
    for i, c in enumerate(RGB):
        start, logs = STATUS_M[c]
        x = start + 10.0 * np.arange(len(logs))
        out[i] = np.where((x[0] <= GRID) & (x[-1] >= GRID), 10.0 ** np.interp(GRID, x, logs), 0.0)
    return out / out.sum(axis=1, keepdims=True)


def status_m(spectral_density: np.ndarray) -> np.ndarray:
    """…×wavelengths → …×3 (R, G, B)."""
    return -np.log10(10.0**-spectral_density @ status_m_weights().T)


def tone(data: dict) -> tuple[np.ndarray, np.ndarray]:
    """(log H, N×3 Status M density), monotone, with the unexposed film continued to the left."""
    ch = data["charts"]["tone"]["curves"]
    x = curve(ch["G"])[0]
    d = np.stack([np.maximum.accumulate(np.interp(x, *curve(ch[c]))) for c in RGB], axis=1)
    dark = x[0] - np.arange(1.5, 0.0, -0.3)
    return np.concatenate([dark, x]), np.concatenate([np.repeat(d[:1], len(dark), axis=0), d])


def smoothstep(centre: float, width: float) -> np.ndarray:
    """0 below ``centre``, 1 above, on the grid."""
    return 1.0 / (1.0 + np.exp(-(GRID - centre) / width))


def spectra(data: dict) -> dict:
    """Base density, mask spectra, and the spectrum of each dye per unit of amount (net of its mask's loss)."""
    d_min, mid = (on_grid(data["charts"]["dyes"]["curves"][k]) for k in ("d_min", "midscale"))
    if data.get("gross_midscale"):  # the intermediate films' chart has D-min in it
        mid = mid - d_min
    base = float(d_min[(GRID >= 600) & (GRID <= 700)].min())
    mask = np.where(GRID < 640, np.maximum(d_min - base, 0.0), 0.0)
    own = data["charts"]["dyes"]["curves"]
    if "Y" in own:  # measured one by one, D-min subtracted, so without what the masks lose
        s = np.array([on_grid(own[k]) for k in "YMC"])
        if data.get("gross_midscale"):
            s = np.maximum(s, 0.0)  # the chart goes a little below 0
        s[:, GRID < 400] *= np.linspace(0.3, 1.0, int((GRID < 400).sum()))  # beyond the chart
        k = (GRID >= 405) & (GRID <= 695)
        q, *_ = np.linalg.lstsq(s[:, k].T, (mid)[k], rcond=None)
        if data.get("unmasked"):  # what the base has besides grey stays where it is
            return {"base": base, "mask": {}, "stain": np.maximum(d_min - base, 0.0), "dye": dict(zip("BGR", s, strict=True)),
                    "midscale": dict(zip("BGR", q.tolist(), strict=True)), "fit": float(np.sqrt(np.mean((q @ s - mid)[k] ** 2)))}
        return {"base": base, "mask": {"G": mask * (1 - smoothstep(500, 6)), "R": mask * smoothstep(500, 6)},
                "dye": dict(zip("BGR", s, strict=True)), "midscale": dict(zip("BGR", q.tolist(), strict=True)),
                "fit": float(np.sqrt(np.mean((q @ s - mid)[k] ** 2)))}
    off = float(np.mean(tone(data)[1][0] - status_m(d_min)))
    if abs(off) > 0.1:  # the two charts disagree on D-min; the tone chart is the one measured in Status M
        base = max(base + off, 0.03)
    red_side = smoothstep(500, 6)
    net = np.maximum(mid - d_min, 0.0)
    seen = (GRID >= 405) & (GRID <= 695)

    def gauss(p, w):
        return np.exp(-4 * math.log(2) * ((GRID - p) / w) ** 2)

    def shapes(p):
        return [gauss(p[0], p[1]), gauss(p[2], p[3]), gauss(p[4], p[5])]

    def loss(p):
        s = np.array(shapes(p))
        q, *_ = np.linalg.lstsq(s[:, seen].T, net[seen], rcond=None)
        far = sum(((a - b) / 30) ** 2 for a, b in zip(p, START, strict=True))
        return float(np.mean((q @ s - net)[seen] ** 2) + 1e-5 * far + 10 * np.minimum(q, 0).sum() ** 2)

    START = (450.0, 90.0, 545.0, 80.0, 690.0, 130.0)
    p = nelder_mead(loss, np.array(START), step=5.0, iters=1500, tol=1e-12)
    s = np.array(shapes(p))
    q, *_ = np.linalg.lstsq(s[:, seen].T, net[seen], rcond=None)
    fit = float(np.sqrt(np.mean((q @ s - net)[seen] ** 2)))
    s = s * np.where(seen, net / np.maximum(q @ s, 1e-6), 1.0)  # the dyes together give exactly the sheet's spectrum
    peak = s.max(axis=1)
    return {"base": base, "mask": {"G": mask * (1 - red_side), "R": mask * red_side},
            "dye": dict(zip("BGR", s / peak[:, None], strict=True)), "midscale": dict(zip("BGR", (q * peak).tolist(), strict=True)),
            "bands": p, "fit": fit}


def dye_amounts(data: dict, sp: dict) -> tuple[np.ndarray, np.ndarray]:
    """(log H, N×3 amounts of the red, green and blue layers' dyes) that give the sheet's curves."""
    x, want = tone(data)
    return x, amounts_for(sp, want - want[0])


def amounts_for(sp: dict, want: np.ndarray) -> np.ndarray:
    """Dye, spread evenly, that gives these Status M densities above D-min."""
    clear = sp["base"] + sum(sp["mask"].values()) + sp.get("stain", 0.0)
    zero = status_m(clear)
    dyes = np.array([sp["dye"][c] for c in RGB])
    return np.maximum(dyes_for(lambda q: status_m(clear + q @ dyes) - zero, want), 0.0)


def bunched(fm, x: np.ndarray, sp: dict) -> np.ndarray:
    """What the dye of each colour looks like ÷ what there is: in clouds it takes less light than spread evenly."""
    got = film_status_m(fm, x)
    return look(amounts_for(sp, got - got[0]), fm, x)


def look(seen: np.ndarray, fm, x: np.ndarray) -> np.ndarray:
    q = mean_density(fm, x)[1]
    out = np.ones_like(seen)
    for i, c in enumerate(RGB):
        there = q[fm.index(LAYERS[c])] + (q[fm.index(LAYERS["C"])] if c == "G" and LAYERS["C"] in [m.id for m in fm.layers] else 0.0)
        there = there - there.min()
        ok = np.flatnonzero(there > 0.05)
        ok = ok[np.argsort(there[ok])]
        out[:, i] = np.interp(there, there[ok], np.clip(seen[ok, i] / there[ok], 0.2, 1.1))
    return out


# ---------------------------------------------------------------- the stock

ABSORPTANCE = {"B": 0.4, "G": 0.5, "R": 0.4, "C": 0.15}
THICKNESS = {"B": 4.0, "G": 5.0, "R": 5.0, "C": 1.5}
CLOUD_UM = {"B": 1.4, "G": 1.6, "R": 1.8, "C": 1.6}  # for Portra 400: measured in magenta layers of C-41 film, 1.1 to 1.75 (US 6696230); finer-grained films have smaller ones
GRAINS = {"B": ((1.2, 10.0), (0.6, 4.0), (0.35, 1.5)), "G": ((1.1, 12.0), (0.55, 4.0), (0.33, 1.5)),
          "R": ((1.15, 12.0), (0.55, 4.0), (0.33, 1.5))}  # (mean diameter µm, diameter ÷ thickness), as in the generic stock
TURNS = 9
FRESH = (1, 3)  # turns that also search from the start values
SPREAD_UM = 30.0  # the sheets' MTFs are up by 5 to 9% at 5 cycles/mm already and peak at 10–15, which takes a reach of about this size
# who inhibits whom: shares of the total each layer receives (assumed)
SHARES = {"R": {"G": 0.7, "R": 0.3}, "G": {"R": 0.35, "B": 0.25, "G": 0.4}, "B": {"G": 0.6, "B": 0.4}}
CYAN_SHARE = 0.35  # of what the red layer receives, taken over from the green layer when there is a cyan-sensitive one (assumed)
CYAN_D_MAX = 0.15  # the cyan-sensitive layer's magenta against the green-sensitive one's (assumed; the sheet says "light")
PORTRA_400_RMS = 9.0  # × 1000, 48 µm aperture, net density 1: assumed, as for the generic stock
YELLOW_FILTER_D = 0.4  # the most that leaves every film's green layer more sensitive to green than to the blue that gets through


def shares(data: dict) -> dict[str, dict[str, float]]:
    if "C" not in order(data):
        return SHARES
    return SHARES | {"R": {"C": CYAN_SHARE, "G": SHARES["R"]["G"] - CYAN_SHARE, "R": SHARES["R"]["R"]}}


def yellow_filter() -> np.ndarray:
    return 10.0 ** (-YELLOW_FILTER_D * (1.0 - smoothstep(495, 6)))


def photon_sensitivities(data: dict) -> dict[str, np.ndarray]:
    """Each layer's own sensitivity per photon: the measured one with the light path above divided out.

    The layers keep the sheet's relative heights: behind the layers above, the film's highest peak is 1.
    """
    above, out, seen = np.ones(len(GRID)), {}, {}
    for c in order(data):
        if c == "G" and data.get("yellow_filter", True):
            above = above * yellow_filter()
        x, y = curve(data["charts"]["log_sensitivity"]["curves"][c])
        lo, hi = max((y[2] - y[0]) / (x[2] - x[0]), 0.02), min((y[-1] - y[-3]) / (x[-1] - x[-3]), -0.02)
        logs = np.where(x[0] > GRID, y[0] + lo * (GRID - x[0]), np.where(x[-1] < GRID, y[-1] + hi * (GRID - x[-1]), np.interp(GRID, x, y)))
        s = 10.0**logs / GRID / above
        shape = s / s.max()
        out[c] = np.where(shape < 1e-4, 0.0, s)
        seen[c] = (s * above).max()
        above = above * (1.0 - ABSORPTANCE[c] * shape)
    return {c: s / max(seen.values()) for c, s in out.items()}


def infrared_sensitivity(data: dict) -> list[float]:
    """Of the top layer, from 785 nm, on the scale of ``photon_sensitivities``."""
    c, nm = order(data)[0], np.arange(785, 946, 5)
    x, y = curve(data["charts"]["log_sensitivity"]["curves"][c])
    at = np.interp([700, *nm], x, y, right=-9.0)
    s = 10.0**at / [700, *nm]
    return [float(f"{v:.4g}") if v > 1e-5 else 0.0 for v in s[1:] / s[0] * photon_sensitivities(data)[c][int(np.searchsorted(GRID, 700))]]


def disc_mtf(radius_um: float, f_mm: np.ndarray) -> np.ndarray:
    """MTF of a hard-edged disc."""
    t = np.linspace(-1, 1, 2001)
    w = np.sqrt(1 - t * t)
    return np.array([(w * np.cos(2 * math.pi * f / 1000 * radius_um * t)).sum() / w.sum() for f in np.atleast_1d(f_mm)])


@dataclass(frozen=True)
class Film:
    id: str
    name: str
    box_iso: float
    sheet: str
    mtf_from: str | None = None  # the film whose edge effect and light scatter stand in when the sheet has no MTF chart
    maker: str = "Kodak"
    year: int = 2016
    base_um: float = 125
    material: str = "triacetate"
    process: str = "c41-standard"
    balance: str = "daylight"
    antihalation: tuple[str, float] | None = None  # None = remjet for ECN-2 film, otherwise a dyed base
    at_box_speed: bool = False  # Fujifilm draws all its charts over the same exposures, so films of ISO 100 and 800 look equally fast: taken as relative
    colours_from: str | None = None  # the traced film whose sensitivities, dyes and MTF stand in when the sheet has only tone curves
    layers_um: float | None = None  # all layers on the base together, if not THICKNESS's 15
    assumed_rms: float | None = None  # its granularity then, as a visual reading through all layers
    turns: int = TURNS  # of the fit, if the couplers haven't settled by then


# Tungsten films: red and blue (EV) that make a mid-grey in daylight neutral, found by rendering grey patches
DAYLIGHT_FILTER = {"vision3-500t": [0.97, -1.29], "vision3-200t": [0.98, -1.33], "t64": [0.93, -1.39], "ektachrome-64t": [1.46, -1.88], "polaroid-64t": [0.51, -1.51]}

APS_BASE, APS_BASE_UM = "polyethylene naphthalate (PEN)", 90  # the material is on the sheets, its thickness is not (assumed)


def agfa(name: str, iso: float, sheet: str, year: int) -> Film:
    """The speed is measured on the very curves the sheet shows, but by those they are 1.1 to 3.3 times as fast as the box says: so their exposures are taken as relative."""
    return Film(name.lower().replace(" ", "-") + "-style", f"{name} style", iso, sheet, maker="Agfa", year=year, base_um=120, at_box_speed=True)


FILMS = {
    "portra-400": Film("portra-400-style", "Portra 400 style", 400, "E-4050"),
    "portra-160": Film("portra-160-style", "Portra 160 style", 160, "E-4051"),
    "portra-800": Film("portra-800-style", "Portra 800 style", 800, "E-4040", year=2025, base_um=100, material="polyester (ESTAR)"),
    "ektar-100": Film("ektar-100-style", "Ektar 100 style", 100, "E-4046"),
    "gold-200": Film("gold-200-style", "Gold 200 style", 200, "E-7022", mtf_from="portra-400"),
    "superia-xtra-400": Film("superia-xtra-400-style", "Superia X-TRA 400 style", 400, "AF3-0217E", maker="Fujifilm", year=2006, base_um=122, at_box_speed=True),
    "pro-400h": Film("pro-400h-style", "Pro 400H style", 400, "AF3-176E", maker="Fujifilm", year=2005, base_um=122, at_box_speed=True),
    "vision3-500t": Film("vision3-500t-style", "Vision3 500T style", 500, "H-1-5219", year=2022, process="ecn2-standard", balance="tungsten"),
    "vision3-250d": Film("vision3-250d-style", "Vision3 250D style", 250, "H-1-5207", process="ecn2-standard"),
    "royal-gold-400": Film("royal-gold-400-style", "Royal Gold 400 style", 400, "E-7007", mtf_from="portra-400", year=2003),
    "superia-100": Film("superia-100-style", "Superia 100 style", 100, "AF3-007E", maker="Fujifilm", base_um=122, year=1998, at_box_speed=True),
    "superia-200": Film("superia-200-style", "Superia 200 style", 200, "AF3-008E", maker="Fujifilm", base_um=122, year=1998, at_box_speed=True),
    "superia-xtra-800": Film("superia-xtra-800-style", "Superia X-TRA 800 style", 800, "AF3-068E", maker="Fujifilm", base_um=122, year=2000, at_box_speed=True),
    "superia-1600": Film("superia-1600-style", "Superia 1600 style", 1600, "AF3-145E", maker="Fujifilm", base_um=122, year=2003, at_box_speed=True),
    "fujicolor-100": Film("fujicolor-100-style", "Fujicolor 100 / Industrial 100 style", 100, "013AR0317A", maker="Fujifilm", base_um=122, year=2007, at_box_speed=True),
    "natura-1600": Film("natura-1600-style", "Natura 1600 style", 1600, "013AR313B", maker="Fujifilm", base_um=122, year=2006, at_box_speed=True),
    "nexia-400": Film("nexia-400-style", "Nexia 400 style (APS)", 400, "013Ai183A", maker="Fujifilm", base_um=APS_BASE_UM, material=APS_BASE, year=2001, at_box_speed=True),
    "nexia-800": Film("nexia-zoom-master-800-style", "Nexia Zoom Master 800 style (APS)", 800, "013Ai179A", maker="Fujifilm", base_um=APS_BASE_UM, material=APS_BASE, year=2000, at_box_speed=True),
    "reala-100": Film("reala-100-style", "Reala 100 style", 100, "AF3-967E", maker="Fujifilm", base_um=122, year=2000, at_box_speed=True),
    "pro-160s": Film("pro-160s-style", "Pro 160S style", 160, "AF3-174E", maker="Fujifilm", base_um=122, year=2005, at_box_speed=True),
    "pro-160c": Film("pro-160c-style", "Pro 160C style", 160, "AF3-175E", maker="Fujifilm", base_um=122, year=2005, at_box_speed=True),
    "pro-800z": Film("pro-800z-style", "Pro 800Z style", 800, "AF3-177E", maker="Fujifilm", base_um=122, year=2005, at_box_speed=True),
    "vision3-200t": Film("vision3-200t-style", "Vision3 200T style", 200, "H-1-5213", year=2015, process="ecn2-standard", balance="tungsten"),
    "vision3-50d": Film("vision3-50d-style", "Vision3 50D style", 50, "H-1-5203", year=2015, process="ecn2-standard"),
    "portrait-160": agfa("Agfacolor Portrait 160", 160, "F-PF-E4", 2004),
    "ultra-50": agfa("Agfacolor Ultra 50", 50, "PF (1998)", 1998),
    "optima-ii-100": agfa("Agfacolor Optima II 100", 100, "PF (1998)", 1998),
    "optima-ii-200": replace(agfa("Agfacolor Optima II 200", 200, "PF (1998)", 1998), turns=10),
    "optima-ii-400": agfa("Agfacolor Optima II 400", 400, "PF (1998)", 1998),
    "vista-100": agfa("Agfa Vista 100", 100, "F-AF-E6", 2003),
    "vista-200": agfa("Agfa Vista 200", 200, "F-AF-E6", 2003),
    "vista-400": agfa("Agfa Vista 400", 400, "F-AF-E6", 2003),
    "vista-800": agfa("Agfa Vista 800", 800, "F-AF-E6", 2003),
    "ultra-100": agfa("Agfa Ultra 100", 100, "F-AF-E6", 2003),
    # Layers: Agfa's films of ISO 400 have 19 µm of them, Vista 800 has 22, so 20 for the 500 in this film's name (user, 2026-12-26).
    # The grey base is its only known antihalation: as strong as for the B&W films, which have one too.  Granularity: Superia 1600's and
    # Natura 1600's, the highest on any colour negative sheet here, because reviewers call it the grainiest colour negative they know
    "wolfen-nc400": Film("wolfen-nc400-style", "Wolfen NC400 style", 400, "WOLFEN NC400", maker="InovisCoat", year=2024, material="triacetate (grey)",
                         antihalation=("dyed_base", 0.62), at_box_speed=True, colours_from="optima-ii-400", assumed_rms=5.5, layers_um=19),
    "wolfen-nc500": Film("wolfen-nc500-style", "Wolfen NC500 style", 400, "WOLFEN NC500", maker="InovisCoat", year=2023, material="triacetate (grey)",
                         antihalation=("dyed_base", 0.62), at_box_speed=True, colours_from="portrait-160", assumed_rms=7,
                         layers_um=20),
    # Phoenix II "can exhibit halation": as strong as for the other films without much against it, HIE and P 400.  Granularity: it is called fine only against the first Phoenix,
    # so between Vista 800's 5 and NC500's 7
    "phoenix-ii": Film("phoenix-ii-style", "Phoenix II style", 200, "Phoenix II", maker="Harman", year=2025, antihalation=("dyed_base", 0.39),
                       at_box_speed=True, assumed_rms=6),
    # Printing films.  Their greys are neutral only through the filters of a printer or recorder: "daylight" stands for daylight through such a filter.
    # 2254's exposures are a laser recorder's, so its speed is 2242's and the 1½ stops that Kodak says it is faster
    "vision-2242": Film("vision-2242-style", "Vision 2242 intermediate style", 1.2, "H-1-2242", year=2026, base_um=120, material="polyester (ESTAR)",
                        process="ecn2-standard", antihalation=("dyed_base", 0.9)),
    "vision3-2254": Film("vision3-2254-style", "Vision3 2254 digital intermediate style", 3.4, "H-1-2254", year=2026, base_um=120, material="polyester (ESTAR)",
                         process="ecn2-standard", antihalation=("dyed_base", 0.9), at_box_speed=True),
}

PGI = {"portra-800": {4.4: 48, 8.8: 70, 17.8: 99}, "portra-400": {4.4: 37, 8.8: 59, 17.8: 89}, "portra-160": {4.4: 28, 8.8: 50, 17.8: 79},
       "ektar-100": {8.8: 38, 17.8: 66}, "gold-200": {4.4: 44}, "royal-gold-400": {4.4: 39}}


def granularity_ratio(name: str) -> float:
    """Granularity against Portra 400's, from Kodak's print grain index for 35 mm.

    Enlarging a negative twice as much doubles its grain in the print, so a film whose print matches
    Portra 400's at another magnification has the granularity of that ratio.  Fujifilm gives an RMS value
    instead; the fit finds the ratio that leads to it.
    """
    each = load(name).get("granularity", {}).get("rms_x1000")
    if isinstance(each, dict):
        return each["G"] / PORTRA_400_RMS
    if name not in PGI:
        path = DATA / f"{name}.fit.json"
        return json.loads(path.read_text(encoding="utf-8")).get("granularity_ratio", 0.8) if path.exists() else 0.8
    m, i = np.array(sorted(PGI["portra-400"].items()), float).T
    slope = np.polyfit(np.log(m), i, 1)
    inverse = []
    for mag, index in PGI[name].items():
        if i[0] <= index <= i[-1]:
            same = math.exp(np.interp(index, i, np.log(m)))
        else:
            same = math.exp((index - slope[1]) / slope[0])
        inverse.append(math.log(same / mag))
    return math.exp(float(np.mean(inverse)))


def layer_rms(name: str) -> dict[str, float]:
    """The σ_D that each scanner channel should have at a net density of 1."""
    each = load(name).get("granularity", {}).get("rms_x1000")
    return {c: (each[c] if isinstance(each, dict) else PORTRA_400_RMS * granularity_ratio(name)) / 1000 for c in RGB}


def stock(name: str, data: dict, fit: dict) -> dict:
    film, sp, sens = FILMS[name], spectra(data), photon_sensitivities(data)
    finer = math.sqrt(fit.get("granularity_ratio") or granularity_ratio(name))
    labels = {"B": ("Blue-sensitive, forms yellow dye", "yellow"), "G": ("Green-sensitive, forms magenta dye", "magenta"),
              "R": ("Red-sensitive, forms cyan dye", "cyan"), "C": ("Cyan-sensitive, forms light magenta dye", "magenta")}
    thicker = (film.layers_um - 1.0) / sum(THICKNESS[c] for c in order(data)) if film.layers_um else 1.0  # 1 µm is the yellow filter
    layers = []
    for c in order(data):
        f = fit["layers"][c]
        radius = round(CLOUD_UM[c] * finer, 2)
        like = "G" if c == "C" else c  # the fourth layer's dye and grains
        mask, dye = sp["mask"].get(c), sp["dye"][like]
        coupler = None
        if mask is not None:  # as dye forms the mask goes; the dye's own unwanted absorption takes its place
            peak = float(mask.max())
            coupler = {"spectral_density": sampled(mask / peak), "density": round(peak, 4)}
            dye = dye + mask / f["max_density"]
        mtf = {"mode": "derived"}
        if film.mtf_from:  # scatters light like that film
            other = json.loads((ROOT / f"presets/stocks/{FILMS[film.mtf_from].id}.json").read_text(encoding="utf-8"))
            mtf = next(lay["mtf"] for lay in other["layers"] if lay["id"] == LAYERS[like])
        elif "mtf" in data["charts"]:
            x, y = mtf_curve(data, c)
            # the couplers and the dye clouds make their own part of it
            light = y / 100 / disc_mtf(radius, x) / np.array(fit["edge"][like])
            mtf = {"mode": "sampled", "points": [[a, round(min(b, 1.0), 3)] for a, b in zip(x.tolist(), light.tolist(), strict=True)]}
        layers.append({
            "id": LAYERS[c], "role": "emulsion", "label": labels[c][0], "thickness_um": round(THICKNESS[c] * thicker, 2), "absorptance": ABSORPTANCE[c],
            "sensitivity": {"native_blue": 0.0, "sensitised": sampled(sens[c])},
            "grain": {"shape": "tabular", "fog_probability": 0.0, "populations": [
                {"id": i, "mean_diameter_um": round(d * finer, 3), "log_sigma": s, "per_um2": n, "quantum_efficiency": q,
                 "hits_to_develop": 4, "aspect_ratio": a, "dye_limit": k}
                for i, (d, a), s, n, q, k in zip(("fast", "medium", "slow"), GRAINS[like], f["log_sigma"], f["per_um2"],
                                                 f["quantum_efficiency"], f["dye_limit"], strict=True)]},
            "response": {"mode": "emergent"},
            "dye": {"forms": labels[c][1], "spectral_density": sampled(dye), "max_density": f["max_density"],
                    "cloud_radius_um": radius, "masking_coupler": coupler},
            "mtf": mtf,
        })
        if c == "B":
            layers.append({"id": "yellow_filter", "role": "filter", "label": "Yellow filter", "thickness_um": 1.0,
                           "transmittance": sampled(yellow_filter()), "removed_in_processing": True})
    if "stain" in sp:  # below the emulsions, so it takes no light from them
        layers.append({"id": "base_tint", "role": "filter", "label": "Purple base", "thickness_um": 1.0, "transmittance": sampled(10.0 ** -sp["stain"]), "removed_in_processing": False})
    return {
        "schema_version": 1, "type": "stock", "id": film.id, "name": film.name, "inherits": None,
        "kind": "film", "process_type": "colour_negative", "box_iso": film.box_iso,
        **({} if film.balance == "daylight" else {"balance": film.balance, "daylight_filter_ev": DAYLIGHT_FILTER[name]}),
        "base": {"material": film.material, "thickness_um": film.base_um, "base_density": round(sp["base"], 3),
                 "antihalation": {"type": film.antihalation[0], "strength": film.antihalation[1]} if film.antihalation else {"type": "remjet", "strength": 0.99} if film.process == "ecn2-standard" else {"type": "dyed_base", "strength": 0.9}, "halation": {"mode": "derived", "back_reflectance": 0.04}},
        "layers": layers,
        "couplers": {"dir": [
            {"from": LAYERS[src], "to": LAYERS[to], "strength": round(fit["inhibition"][to] * share, 4), "spread_um": SPREAD_UM}
            | {"runs_out_at": round(fit["runs_out_at"][src], 4)}
            for to in "BGR" for src, share in shares(data)[to].items()]},
        "optics": {"halation": True, "mtf": True, "light_path": True},
        "scan_profile": {"mode": "dyes"},
    }


# ---------------------------------------------------------------- the fit


def development(name: str = "") -> Development:
    return preset_groups.development(FILMS[name].process if name else "c41-standard")


START = {"log_sigma": [0.6, 0.6, 0.5], "per_um2": [4.0, 15.0, 60.0], "quantum_efficiency": [0.12, 0.04, 0.008], "dye_limit": [2.0, 1.2, 0.4]}
# Granularity of each channel in the shadows (net density 0.15) and at the top of the curve (1.9) ÷ at 1.0, from Kodak's
# charts.  Films without such a chart get the middle of these two
GRAIN_SHAPE = {"vision3-500t": {"R": (1.64, 0.86), "G": (1.90, 0.82), "B": (1.59, 0.51)},
               "vision3-250d": {"R": (1.85, 0.80), "G": (1.67, 0.73), "B": (1.23, 0.46)}}


# 2254's dye curves have D-min's narrow peak at 530 nm in them.  These shares of D-min, fitted, leave 2242's dyes, which Kodak says are
# about the same; and then the sheet's mid-grey takes 1.0 of each dye (0.6, 0.4 and 1.1 of the printed ones)
D_MIN_IN_DYES = {"vision3-2254": {"Y": 0.501, "M": 0.347, "C": 0.375}}
INTERMEDIATE_SHAPE = {"R": (0.84, 1.03), "G": (1.15, 1.0), "B": (1.37, 1.0)}  # from 2242's chart; 2254's grain is "similar"


def grain_shape(name: str, c: str) -> np.ndarray:
    if name in ("vision-2242", "vision3-2254"):
        return np.array(INTERMEDIATE_SHAPE[c])
    known = [GRAIN_SHAPE[name]] if name in GRAIN_SHAPE else GRAIN_SHAPE.values()
    return np.mean([k[c] for k in known], axis=0)


AREA = math.pi * 24.0**2


def edge_gain(fm, log_h: float, f_mm: np.ndarray) -> np.ndarray:
    """N×3 (R, G, B layers): contrast of small neutral ripples at ``f_mm`` against very wide ones, from inhibition alone."""
    d = 0.02
    h = np.array([log_h - d, log_h + d])
    _, per = mean_density(fm, h)
    ids = [m.id for m in fm.layers]
    frac = [np.asarray(m.developed_fraction([10.0**h * p.neutral_weight for p in m.pops]), float) for m in fm.layers]
    out = np.zeros((len(f_mm), 3))
    for k, c in enumerate(RGB):
        i = ids.index(LAYERS[c])
        slope = math.log(per[i][1] / per[i][0]) / (2 * d)
        lost = np.zeros(len(f_mm))
        for s in fm.inhibition:
            if s.target == LAYERS[c]:
                f = frac[ids.index(s.source)]
                r = s.released(f)
                lost += s.strength * (r[1] - r[0]) / (2 * d) * (1 - np.exp(-2 * (math.pi * f_mm / 1000 * s.spread_um) ** 2))
        out[:, k] = 1 + lost / slope
    return out


def edge_effect(data: dict) -> dict[str, float]:
    """How much each layer's fine detail gains over coarse detail, from its MTF curve.

    The curve is the edge effect × a blur that falls off as 1 / (1 + (f/f₀)^p), with 100% at coarse detail.
    """
    if "edge_effect" in data:
        return dict.fromkeys(RGB, data["edge_effect"])
    out = {}
    for c in RGB:
        f, y = mtf_curve(data, c)
        rise = 1 - np.exp(-2 * (math.pi * f / 1000 * SPREAD_UM) ** 2)

        def loss(q, f=f, y=np.log(y / 100), rise=rise):
            return float(np.mean((np.log1p(math.exp(q[0]) * rise) - np.log1p((f / math.exp(q[1])) ** (1 + math.exp(q[2]))) - y) ** 2))

        tries = [nelder_mead(loss, np.array([math.log(e), math.log(k), 0.3]), step=0.3, iters=900, tol=1e-12) for e in (0.1, 0.4) for k in (40, 80)]
        out[c] = math.exp(min(tries, key=loss)[0])
    return out


def fit_film(name: str, data: dict, target: dict[str, float]) -> dict:
    sp, dev = spectra(data), development(name)
    x, want = dye_amounts(data, sp)
    ratio, who = granularity_ratio(name), shares(data)
    top = want.max(axis=0)
    cycles = mtf_curve(data, "G")[0] if "mtf" in data["charts"] else np.zeros(0)
    fit = {"inhibition": dict.fromkeys(RGB, 0.6), "runs_out_at": dict.fromkeys(order(data), 0.3), "edge": {c: [1.0] * len(cycles) for c in RGB},
           "layers": {c: {k: list(v) for k, v in START.items()} for c in RGB}}

    def set_d_max() -> None:
        """Room above the chart's last point, after what the other layers' couplers hold back."""
        for i, c in enumerate(RGB):
            others = fit["inhibition"][c] * sum(s for k, s in who[c].items() if k != c)
            fit["layers"][c]["max_density"] = min(round((float(top[i]) + 0.4) * math.exp(others), 2), 6.0)  # the most the schema allows
        fourth_layer()

    def fourth_layer() -> None:
        """The green-sensitive layer's grains, with less dye."""
        if "C" in order(data):
            g = fit["layers"]["G"]
            fit["layers"]["C"] = {k: list(g[k]) for k in START} | {"max_density": round(CYAN_D_MAX * g["max_density"], 3)}

    set_d_max()
    for c in RGB:
        speed = FILMS[name].box_iso / 400 / float(photon_sensitivities(data)[c].max())
        fit["layers"][c]["quantum_efficiency"] = [min(q * speed, 0.9) for q in START["quantum_efficiency"]]
    fourth_layer()

    ex = dev.developer.exhaustion
    each = isinstance(data.get("granularity", {}).get("rms_x1000"), dict)
    goals = layer_rms(name) if each else dict.fromkeys(RGB, PORTRA_400_RMS / 1000 * ratio)  # of each layer's dye, so that its scanner channel gets this
    turns = FILMS[name].turns
    for turn in range(turns):
        fm = prepare(Stock.model_validate(stock(name, data, fit)), dev)
        models = {c: fm.layers[fm.index(LAYERS[c])] for c in order(data)}
        h = 10.0**x
        frac = {c: np.asarray(m.developed_fraction([h * p.neutral_weight for p in m.pops]), float) for c, m in models.items()}
        if turn:
            even = want / bunched(fm, x, sp)
            top = even[-1]
        goal_amount = (even if turn else want).copy()  # of each colour's own layer
        if "C" in models:
            goal_amount[:, 1] -= mean_density(fm, x)[1][fm.index(LAYERS["C"])]
        for i, c in enumerate(RGB):
            m, tot = models[c], fit["inhibition"][c]
            mine, f0 = tot * who[c].get(c, 0.0), fit["runs_out_at"]
            other = sum(tot * s * (1 - np.exp(-frac[k] / f0[k])) for k, s in who[c].items() if k != c)
            phi = [h * p.neutral_weight for p in m.pops]
            start = np.log([*fit["layers"][c]["log_sigma"], *fit["layers"][c]["per_um2"], *fit["layers"][c]["quantum_efficiency"],
                            *fit["layers"][c]["dye_limit"]])
            dmax = fit["layers"][c]["max_density"]
            goal, shape = goals[c], grain_shape(name, c)

            def run(p, m=m, phi=phi, other=other, mine=mine, f0=f0[c], dmax=dmax):
                s, n, q = np.clip(np.exp(p[:3]), 0.2, 0.8), np.clip(np.exp(p[3:6]), 0.1, 500), np.clip(np.exp(p[6:9]), 1e-6, 1.0)
                k = np.clip(np.exp(p[9:12]), 0.01, 20.0)
                pops = [type(o)(o.id, float(b), o.mean_d, float(a), float(e), o.k, 0.0, o.weights, o.tail_blue, o.tail_red, o.thickness)
                        for o, a, b, e in zip(m.pops, s, n, q, strict=True)]
                each = [o.per_um2 * o.mean_silver for o in pops]
                mom = [o.moments(f) for o, f in zip(pops, phi, strict=True)]
                part = sum(a for a, _ in mom) / sum(each)
                full = dmax * LN10 / sum(e * coupler_supply(v) for e, v in zip(each, k, strict=True))
                more = np.exp(ex * (1 - part) + mine * (np.exp(-part / f0) - math.exp(-1 / f0)) - other)
                out = [v * a / e * more for (a, _), e, v in zip(mom, each, k, strict=True)]  # how far the couplers run out
                amount = sum(a * coupler_supply(o) for (a, _), o in zip(mom, out, strict=True)) * full * more / LN10
                sd = np.sqrt(sum(b * np.exp(-2 * o) for (_, b), o in zip(mom, out, strict=True)) / AREA) * full * more / LN10
                return amount, sd, (s, n, q, k)

            def loss(p, i=i, goal=goal, goal_amount=goal_amount, start0=np.log(np.r_[START["log_sigma"], START["per_um2"]]), run=run, shape=shape):
                amount, sd, _ = run(p)
                if amount[-1] <= 1:
                    return 10.0 + float(np.mean((amount - goal_amount[:, i]) ** 2))
                rising = np.maximum.accumulate(amount)
                grain = float(np.interp(1.0, rising, sd))
                ends = np.interp([0.15, min(1.9, float(goal_amount[-1, i]))], rising, sd) / grain
                return float(np.mean((amount - goal_amount[:, i]) ** 2) + (0.05 * math.log(grain / goal)) ** 2
                             + ((0.02 * np.log(np.maximum(ends, 1e-3) / shape)) ** 2).sum()
                             + 1e-6 * float(((p[:6] - start0) ** 2).sum()))

            p = start
            for step in (0.4, 0.15) if turn == 0 else (0.1,):
                p = nelder_mead(loss, p, step=step, iters=1500, tol=1e-10)
            if turn in FRESH:  # the search can get stuck at the limits of a population
                first = START["quantum_efficiency"], FILMS[name].box_iso / 400 / float(photon_sensitivities(data)[c].max())
                for scale in (0.5, 2.0):  # of the number of grains
                    q0 = np.log(np.r_[START["log_sigma"], np.multiply(START["per_um2"], scale), np.multiply(first[0], first[1] / math.sqrt(scale)), START["dye_limit"]])
                    for step in (0.4, 0.15, 0.1):
                        q0 = nelder_mead(loss, q0, step=step, iters=1500, tol=1e-10)
                    p = min(p, q0, key=loss)
            _, _, (s, n, q, k) = run(p)
            fit["layers"][c] |= {k: [float(f"{v:.4g}") for v in a] for k, a in
                                 (("log_sigma", s), ("per_um2", n), ("quantum_efficiency", q), ("dye_limit", k))}
        fourth_layer()
        clear_cache()
        made = calibrate(Stock.model_validate(stock(name, data, fit)), dev).channels
        if "granularity" in data and not each:
            seen = visual_rms(prepare(Stock.model_validate(stock(name, data, fit)), dev)) * 1000
            better = ratio * data["granularity"]["rms_x1000"] / seen
            goals = {c: g * better / ratio for c, g in goals.items()}
            made = {c: replace(m, rms_granularity=m.rms_granularity * better / ratio) for c, m in made.items()}
            ratio = fit["granularity_ratio"] = round(better, 4)
        sheet = layer_rms(name) if each else dict.fromkeys(RGB, PORTRA_400_RMS / 1000 * ratio)
        goals = {c: g * sheet[c] / made[c].rms_granularity for c, g in goals.items()}
        clear_cache()
        if turn < turns - 2:
            # couplers: they run out in the midtones, and each layer gets the strength that gives its edge effect
            fm = prepare(Stock.model_validate(stock(name, data, fit)), dev)
            mid = float(np.interp(sp["midscale"]["G"], want[:, 1], x))
            got = edge_gain(fm, mid, np.array([1e4]))[0] - 1
            for i, c in enumerate(RGB):
                fit["inhibition"][c] = round(float(np.clip(fit["inhibition"][c] * min(max(target[c] / got[i], 0.6), 1.5), 0.05, 1.5)), 4)
            for c in order(data):
                m = fm.layers[fm.index(LAYERS[c])]
                f = float(m.developed_fraction([np.array([10.0**mid * p.neutral_weight]) for p in m.pops])[0])
                fit["runs_out_at"][c] = round(math.sqrt(fit["runs_out_at"][c] * f), 4)
            if len(cycles):
                fit["edge"] = {c: np.round(edge_gain(fm, mid, cycles)[:, i], 4).tolist() for i, c in enumerate(RGB)}
            print(name, turn, "edge effect", got.round(3), "sheet", [round(target[c], 3) for c in RGB], fit["inhibition"], fit["runs_out_at"], flush=True)
            set_d_max()
            clear_cache()
    return fit


def errors(name: str, data: dict, fit: dict) -> tuple[np.ndarray, np.ndarray]:
    """(log H, N×3 Status M error) of the finished stock."""
    fm = prepare(Stock.model_validate(stock(name, data, fit)), development(name))
    x, want = tone(data)
    return x, film_status_m(fm, x) - want + want[0] - film_status_m(fm, x[:1])[0]


def film_spectrum(fm, amounts) -> np.ndarray:
    """N×wavelengths density on the engine's grid, for each layer's dye amounts."""
    d = np.broadcast_to(fm.fixed_density, (len(amounts[0]), spectral_grid().count)).copy()
    for m, q in zip(fm.layers, amounts, strict=True):
        dye = np.outer(q, m.spectra.dye)
        if fm.stock.optics.light_path:  # as the engine: dye in clouds takes less light than the same dye spread evenly
            dye *= coupler_supply(np.clip(np.outer(m.amount_in_cloud(q), m.spectra.dye) * LN10, 0.0, 3.0))
        d += dye + np.outer(np.maximum(1 - q / m.max_density, 0), m.spectra.mask)
    return d


def film_status_m(fm, log_h: np.ndarray) -> np.ndarray:
    """N×3 Status M density of a neutral wedge on a colour film."""
    d = film_spectrum(fm, mean_density(fm, log_h)[1])
    return status_m(np.stack([np.interp(GRID, spectral_grid().wavelengths, row) for row in d]))


def visual_rms(fm) -> float:
    """σ_D of a neutral patch as the eye sees it (all layers together), 1.0 above D-min, 48 µm aperture."""
    g = spectral_grid()
    eye = colour.cmf(g)[1] * colour.illuminant_photons(g) / g.wavelengths

    def density(amounts):
        return -np.log10(10.0 ** -film_spectrum(fm, amounts) @ (eye / eye.sum()))

    x = np.linspace(-3.5, 1.0, 300)
    d = density(mean_density(fm, x)[1])
    phis = [neutral_phi(m, np.array([10.0 ** float(np.interp(d[0] + 1.0, d, x))])) for m in fm.layers]
    covers = [m.coverage(p, c) for m, p, c in zip(fm.layers, phis, covering(fm, phis, 1.0, uniform=True), strict=True)]
    q = [np.broadcast_to(m.lam_eff(a) / LN10, (1,)) for m, (a, _) in zip(fm.layers, covers, strict=True)]
    total, step = 0.0, 0.02
    for i, (m, (a, b)) in enumerate(zip(fm.layers, covers, strict=True)):
        moved = [v + step * (k == i) for k, v in enumerate(q)]
        slope = float((density(moved) - density(q))[0]) / step
        total += slope**2 * float(np.sum([v.sum() for v in m.amount_variance(a, b, AREA)]))
    return math.sqrt(total)


CINESTILL = {
    "schema_version": 1, "type": "stock", "id": "cinestill-800t-style", "name": "CineStill 800T style",
    "inherits": "vision3-500t-style", "box_iso": 800,
    "base": {"antihalation": {"type": "none", "strength": 0.0}}, "optics": {"halation": True},
}


def main() -> None:
    refit = to_fit(FILMS)
    for name, film in FILMS.items():
        if refit and name not in refit:
            continue  # so that films can be fitted at the same time
        data, path = load(name), DATA / f"{name}.fit.json"
        if name in refit:
            target = edge_effect(load(film.mtf_from) if film.mtf_from else data)
            path.write_text(json.dumps(fit_film(name, data, target), indent=1) + "\n", encoding="utf-8", newline="\n")
        fit = json.loads(path.read_text(encoding="utf-8"))
        write_atomic(ROOT / "presets/stocks" / f"{film.id}.json", format_preset(stock(name, data, fit)))
    write_atomic(ROOT / "presets/stocks/cinestill-800t-style.json", format_preset(CINESTILL))


if __name__ == "__main__":
    main()
