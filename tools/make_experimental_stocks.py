"""Make the experiments: films that were never sold, built from the ones that were.  And LomoChrome Purple, which has no datasheet.

    python tools/make_experimental_stocks.py

They change one thing in a stock that follows a datasheet, and what comes out is
what the model makes of it.  Run this after the stock they are made from has changed.
"""

from __future__ import annotations

import copy
import json
import math

import numpy as np
from preset_groups import ROOT, development, format_preset, sampled

from filmsim.presets.library import write_atomic
from filmsim.schema.models import Stock
from filmsim.sim import colour, positive
from filmsim.sim.densitometry import status_a
from filmsim.sim.pipeline import (
    clear_cache,
    layers_density,
    mean_density,
    prepare,
    reference_curve,
    scan_profile,
)

# LomoChrome Purple: how much each layer sees of the others' colours, relative to its own peak, and its couplers against Superia's.
# First fitted to the 24 patches of a ColorChecker in Lomography's own picture on the film (film_data/lomochrome-purple-chart.json):
# green 1.28 and 0.03, red 0.54 and 0.56, blue 0.13 and 0.05, couplers 0.6.  Then moved towards a landscape scan, with
# pinker foliage and greens nearer turquoise, chosen by eye.
PURPLE_SEES = {"green": {"blue": 2.2, "red": 0.03}, "red": {"blue": 0.45, "green": 0.65}, "blue": {"green": 0.09, "red": 0.035}}
PURPLE_COUPLERS = 0.8
PURPLE_SATURATION = 1.5  # of the scan: how much further apart it puts the channels than they are on the film; greys don't change


def load(kind: str, pid: str) -> dict:
    return json.loads((ROOT / f"presets/{kind}/{pid}.json").read_text(encoding="utf-8"))


def emulsions(stock: dict) -> dict[str, dict]:
    return {lay["id"]: lay for lay in stock["layers"] if lay["role"] == "emulsion"}


def grey_amounts(stock: dict, process: str = "c41-standard") -> np.ndarray:
    """Dye of each layer in a metered mid-grey."""
    clear_cache()
    fm = prepare(Stock.model_validate(stock), development(process))
    return np.array([d[0] for d in mean_density(fm, np.array([math.log10(8.0 / stock["box_iso"])]))[1]])


def tri_x_colour() -> dict:
    """Portra's layers with Tri-X's grains, each layer as fast as it was."""
    s, grain = load("stocks", "portra-400-style"), emulsions(load("stocks", "tri-x-400-style"))["emulsion"]["grain"]
    want = grey_amounts(s)
    layers = list(emulsions(s).values())
    for lay in layers:
        lay["grain"] = copy.deepcopy(grain)
    speed = np.ones(len(layers))
    for _ in range(25):
        for lay, k in zip(layers, speed, strict=True):
            for p, q in zip(lay["grain"]["populations"], grain["populations"], strict=True):
                p["quantum_efficiency"] = float(f"{min(q['quantum_efficiency'] * k, 1.0):.4g}")
        speed *= (want / grey_amounts(s)) ** 1.2
    return s | {"id": "experimental-tri-x-colour", "name": "Tri-X grain in colour (experiment)"}


def swapped() -> dict:
    s = load("stocks", "portra-400-style")
    e = emulsions(s)
    ids = list(e)
    dyes = [copy.deepcopy(e[i]["dye"]) for i in ids]
    for i, lay in enumerate(ids):
        d = dyes[(i + 1) % len(ids)]
        e[lay]["dye"] = d
        e[lay]["label"] = e[lay]["label"].split(",")[0] + f", forms {d['forms']} dye"
    return s | {"id": "experimental-swapped-dyes", "name": "Swapped dyes (experiment)"}


def ortho() -> dict:
    s = load("stocks", "portra-400-style")
    red, green = (next(lay for lay in s["layers"] if lay["role"] == "emulsion" and lay["dye"]["forms"] == f) for f in ("cyan", "magenta"))
    want = grey_amounts(s)
    red["sensitivity"] = copy.deepcopy(green["sensitivity"])
    red["label"] = "Green-sensitive too, forms cyan dye"
    i = list(emulsions(s)).index(red["id"])
    base = [p["quantum_efficiency"] for p in red["grain"]["populations"]]
    k = 1.0
    for _ in range(25):
        for p, q in zip(red["grain"]["populations"], base, strict=True):
            p["quantum_efficiency"] = float(f"{min(q * k, 1.0):.4g}")
        k *= float(want[i] / grey_amounts(s)[i]) ** 1.2
    return s | {"id": "experimental-ortho-colour", "name": "Orthochromatic colour (experiment)"}


def lomochrome_purple() -> dict:
    """Superia with the dyes of its blue- and green-sensitive layers exchanged, layers that see more than one colour, and no orange mask."""
    s = load("stocks", "superia-xtra-400-style")
    e = emulsions(s)
    want = grey_amounts(s)
    # No yellow filter: with one the fit is as good, only with more blue sensitivity behind it.
    s["layers"] = [lay for lay in s["layers"] if lay["id"] != "yellow_filter"]
    own = {i: np.array(lay["sensitivity"]["sensitised"]["values"]) for i, lay in e.items()}
    for i, others in PURPLE_SEES.items():
        v = own[i] / own[i].max() + sum(k * own[j] / own[j].max() for j, k in others.items())
        e[i]["sensitivity"]["sensitised"]["values"] = [float(f"{x:.4g}") for x in v * own[i].max()]
    for c in s["couplers"]["dir"]:
        c["strength"] = round(c["strength"] * PURPLE_COUPLERS, 4)
    # ... and each layer as fast in grey light as it was
    base = {i: [p["quantum_efficiency"] for p in lay["grain"]["populations"]] for i, lay in e.items()}
    speed = np.ones(len(e))
    for _ in range(25):
        for k, (i, lay) in zip(speed, e.items(), strict=True):
            for p, q in zip(lay["grain"]["populations"], base[i], strict=True):
                p["quantum_efficiency"] = float(f"{min(q * k, 1.0):.4g}")
        speed *= (want / grey_amounts(s)) ** 1.2
    e["blue"]["dye"], e["green"]["dye"] = e["green"]["dye"], e["blue"]["dye"]
    for lay in e.values():
        lay["dye"]["masking_coupler"] = None
        lay["label"] = lay["label"].split(",")[0] + f", forms {lay['dye']['forms']} dye"
    # The base is described as clear and greenish.  Below the emulsions, so it takes no light from them.
    s["layers"].append({"id": "base_tint", "role": "filter", "label": "Greenish base (assumed)", "thickness_um": 1.0, "removed_in_processing": False,
                        "transmittance": {"model": "bands", "bands": [{"peak_nm": 530.0, "fwhm_nm": 220.0, "gain": 0.9}]}})
    dyes = scan_profile(prepare(Stock.model_validate(s), development("c41-standard")))[0]
    m = (PURPLE_SATURATION * np.eye(3) + (1 - PURPLE_SATURATION) / 3) @ dyes
    s["scan_profile"] = {"mode": "matrix"} | {c: [round(float(v), 4) for v in row] for c, row in zip("rgb", m, strict=True)}
    return s | {"id": "lomochrome-purple-style", "name": "LomoChrome Purple style"}


def masked_kodachrome() -> dict:
    """Kodachrome 64 with what only colour negative film has: coloured masking couplers and DIR couplers.

    The masks cancel all of the unwanted absorption of the film's own magenta dye (blue light) and cyan dye (green
    light), as Portra's do.  The DIR couplers are Portra 400's, on top of the film's own inhibition.
    """
    s, portra = load("stocks", "kodachrome-64-style"), load("stocks", "portra-400-style")
    e = emulsions(s)
    want = grey_amounts(s, "k14-standard")
    wl = np.arange(380, 781, 5)

    def below(nm: float) -> np.ndarray:
        return 1.0 / (1.0 + np.exp((wl - nm) / 6.0))

    for lid, where in (("green", below(500)), ("red", (1.0 - below(500)) * below(590))):
        dye = e[lid]["dye"]
        unwanted = np.array(dye["spectral_density"]["values"]) * where
        dye["masking_coupler"] = {
            "spectral_density": sampled(unwanted / unwanted.max()),
            "density": round(float(unwanted.max()) * dye["max_density"], 4)}
    add = {(d["from"], d["to"]): d["strength"] for d in portra["couplers"]["dir"]}
    for d in s["couplers"]["dir"]:
        d["strength"] = round(d["strength"] + add[d["from"], d["to"]], 4)
    base = {i: [p["quantum_efficiency"] for p in lay["grain"]["populations"]] for i, lay in e.items()}
    speed = np.ones(len(e))
    for _ in range(40):  # less of a positive's dye is more speed
        for k, (i, lay) in zip(speed, e.items(), strict=True):
            for p, q in zip(lay["grain"]["populations"], base[i], strict=True):
                p["quantum_efficiency"] = float(f"{min(q * k, 1.0):.4g}")
        speed *= (grey_amounts(s, "k14-standard") / want) ** 0.5
    print("masked Kodachrome: grey", grey_amounts(s, "k14-standard").round(3), "wanted", want.round(3), "speed", speed.round(3))
    return s | {"id": "experimental-masked-kodachrome", "name": "Kodachrome with an orange mask (experiment)"}


# ---------------------------------------------------------------- slides that were never made

WL = np.arange(380, 781, 5)
# How much of the black each layer makes: that is how dark a colour comes out.  Chosen
EKTACHROME_BW = {"red": 0.3, "green": 0.5, "blue": 0.2}  # near the eye's
KODACHROME_BW = {"red": 0.5, "green": 0.3, "blue": 0.2}  # more red: darker skies, lighter skin
BLACK_LAYER, COLOUR_LEFT = 1.2, 0.7  # density of the fourth layer, and what is left of the three dyes
YELLOW_WITH_MAGENTA = 0.6  # two-colour slide: share of the yellow dye in the orange one, the rest is in the blue-green one
SPLIT_STOPS = 2.0  # split tone: how much slower the layer with the warm dye is
SPLIT_WARM = {"yellow": 1.6, "magenta": 1.2, "cyan": 0.8}  # dye at full development, in parts of a neutral density of 1 ...
SPLIT_COLD = {"yellow": 1.2, "magenta": 1.9, "cyan": 2.5}
BLUE_GREY = 0.9  # yellow dye in mid-grey: Aerochrome's infrared layer is slow, which would leave greys olive
GIANT = 4  # × diameter
COUPLERS, COUPLERS_UM = 4.0, 60.0  # × strength between the layers, and how far they reach


def seen(lay: dict) -> np.ndarray:
    return np.array(lay["sensitivity"]["sensitised"]["values"])


def spectrum(lay: dict) -> np.ndarray:
    return np.array(lay["dye"]["spectral_density"]["values"])


def neutral_parts(s: dict, process: str) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """(each dye's share of a grey with a visual density of 1, unexposed film's visual density)."""
    fm = prepare(Stock.model_validate(s), development(process))
    eye = colour.cmf()[1] * colour.illuminant()
    eye = eye / eye.sum()

    def density(spectra: np.ndarray) -> float:
        return -math.log10(float(10.0 ** -spectra @ eye))

    e, q = emulsions(s), grey_amounts(s, process)
    parts = {lay["dye"]["forms"]: k * spectrum(lay) for k, lay in zip(q, e.values(), strict=True)}
    full = [d[0] for d in mean_density(fm, np.array([-9.0]))[1]]
    grey = density(sum(parts.values()))
    return {k: v / grey for k, v in parts.items()}, density(sum(k * spectrum(lay) for k, lay in zip(full, e.values(), strict=True)))


def mixed_black(s: dict) -> np.ndarray:
    """The three dyes in the parts that the light box shows as grey: equal Status A densities, here 1."""
    dyes = np.stack([spectrum(lay) for lay in emulsions(s).values()])
    return (positive.dyes_for(lambda q: status_a(q @ dyes), np.ones((1, 3))) @ dyes)[0]


def black(density: float, cloud_um: float) -> dict:
    """A dye that is black, as in chromogenic B&W negative film.  Taken to be the same at every wavelength."""
    return {"forms": "custom", "spectral_density": {"model": "neutral", "value": 1.0}, "max_density": round(density, 3), "cloud_radius_um": cloud_um, "masking_coupler": None}


def hold_grey(s: dict, process: str, want: np.ndarray) -> None:
    """Change each layer's speed until a metered mid-grey has these amounts."""
    e = emulsions(s)
    base = {i: [p["quantum_efficiency"] for p in lay["grain"]["populations"]] for i, lay in e.items()}
    speed, power = np.ones(len(e)), -0.5 if development(process).reversal else 1.2
    for _ in range(60):
        got = grey_amounts(s, process)
        if np.abs(got / want - 1).max() < 1e-3:
            break
        speed *= (want / got) ** power
        for k, (i, lay) in zip(speed, e.items(), strict=True):
            for p, q in zip(lay["grain"]["populations"], base[i], strict=True):
                p["quantum_efficiency"] = float(f"{min(q * k, 1.0):.4g}")
    print(s["id"], "grey", grey_amounts(s, process).round(3), "wanted", np.round(want, 3), "speed", speed.round(3))


def as_the_eye_sees(s: dict, like: dict, process: str, greys: bool = False) -> dict:
    """A scan profile for a slide with two dyes, both mixtures of ``like``'s three: a matrix fitted to that film's light box.

    ``greys``: what is grey in the scene should look grey.
    """
    dev = development(process)
    own, other = (prepare(Stock.model_validate(x), dev) for x in (s, like))
    clear = reference_curve(other).d_clear
    view, _ = positive.view(other, clear)
    q = np.stack(np.meshgrid(np.linspace(0, 2.0, 21), np.linspace(0, 2.0, 21)), -1).reshape(-1, 2)
    d = layers_density(own, list(q.T)) - reference_curve(own).d_clear
    want = -np.log10(np.maximum(view(d.astype(np.float32)), 1e-3))
    if greys:
        log_h = math.log10(8.0 / s["box_iso"]) + np.linspace(-1.5, 0.9, 25)
        g = mean_density(own, log_h)[0] - reference_curve(own).d_clear
        d, want = np.vstack([d, g]), np.vstack([want, np.repeat(g @ positive.LUMA[:, None], 3, axis=1)])
    # rows add up to 1, so greys stay; two dyes leave one direction open, which is kept as small as it can be
    a = np.stack([d[:, 0] - d[:, 2], d[:, 1] - d[:, 2]], axis=1)
    weight = 10.0 ** -(d.mean(axis=1, keepdims=True) / 2)
    weight[len(q):] = 5.0
    rows = []
    for c in range(3):
        start = np.eye(3)[c]
        rest = want[:, c] - d @ start
        m = np.linalg.solve((a * weight).T @ (a * weight) + 0.003 * ((a * weight) ** 2).sum() * np.eye(2), (a * weight).T @ (rest * weight[:, 0]))
        rows.append(start + [m[0], m[1], -m.sum()])
    return {"mode": "matrix"} | {c: [round(float(v), 4) for v in r] for c, r in zip("rgb", rows, strict=True)}


def ektachrome_bw() -> dict:
    """Ektachrome E100 whose three layers all form black, in ordinary E-6."""
    s = load("stocks", "ektachrome-e100-style")
    _, density = neutral_parts(s, "e6-standard")
    for i, lay in emulsions(s).items():
        lay["dye"] = black(density * EKTACHROME_BW[i], lay["dye"]["cloud_radius_um"])
        lay["label"] = lay["label"].split(",")[0] + ", forms black dye"
    row = [0.2126, 0.7152, 0.0722]
    return s | {"id": "experimental-ektachrome-bw", "name": "B&W Ektachrome (experiment)", "process_type": "bw_reversal",
                "scan_profile": {"mode": "matrix", "r": row, "g": row, "b": row}}


def kodachrome_bw() -> dict:
    """Kodachrome 64 with silver for a picture: K-14 puts the dyes in, so a B&W developer in their place leaves none."""
    s = load("stocks", "kodachrome-64-style")
    _, density = neutral_parts(s, "k14-standard")
    for i, lay in emulsions(s).items():
        lay["dye"] = {"forms": "silver", "spectral_density": {"model": "neutral", "value": 1.0}, "max_density": round(density * KODACHROME_BW[i], 3),
                      "cloud_radius_um": 0.0, "masking_coupler": None}
        lay["label"] = lay["label"].split(",")[0] + ", forms silver"
    return s | {"id": "experimental-kodachrome-bw", "name": "B&W Kodachrome (experiment)", "process_type": "bw_reversal", "scan_profile": None}


def black_layer() -> dict:
    """Ektachrome E100 with a fourth layer, as printers add black to cyan, magenta and yellow."""
    s = load("stocks", "ektachrome-e100-style")
    e = emulsions(s)
    want = grey_amounts(s, "e6-standard") * COLOUR_LEFT
    for lay in e.values():
        lay["dye"]["max_density"] = round(lay["dye"]["max_density"] * COLOUR_LEFT, 3)
    more = copy.deepcopy(e["red"])
    more |= {"id": "black", "label": "Green- and red-sensitive, forms black dye"}
    more["sensitivity"]["sensitised"] = sampled((seen(e["green"]) / seen(e["green"]).max() + seen(e["red"]) / seen(e["red"]).max()) * seen(e["red"]).max() / 2)
    more["dye"] = black(BLACK_LAYER, e["red"]["dye"]["cloud_radius_um"]) | {"spectral_density": sampled(mixed_black(s))}
    s["layers"].append(more)  # below the others, so that it takes no light from them
    s["id"] = "experimental-ektachrome-black-layer"
    share = want[-1] / e["red"]["dye"]["max_density"]
    hold_grey(s, "e6-standard", np.r_[want, share * BLACK_LAYER])
    return s | {"name": "Ektachrome with a black layer (experiment)"}


def two_colour() -> dict:
    """A slide of two layers, as two-colour Technicolor and Cinecolor had, on Ektachrome's grains and dyes."""
    s = load("stocks", "ektachrome-e100-style")
    like, e = copy.deepcopy(s), emulsions(s)
    of_yellow, *want = grey_amounts(s, "e6-standard")  # blue, green, red
    s["layers"] = [e["green"], e["red"]]
    e["green"]["sensitivity"]["sensitised"] = sampled(seen(e["green"]) + seen(e["blue"]) / seen(e["blue"]).max() * seen(e["green"]).max())
    share = {"green": YELLOW_WITH_MAGENTA, "red": 1 - YELLOW_WITH_MAGENTA}
    for i, amount in zip(("green", "red"), want, strict=True):
        lay = e[i]
        yellow = share[i] * of_yellow / amount * spectrum(e["blue"])  # so that both together make Ektachrome's grey
        lay["dye"] |= {"forms": "custom", "spectral_density": sampled(spectrum(lay) + yellow)}
        lay["label"] = {"green": "Blue- and green-sensitive, forms orange dye", "red": "Red-sensitive, forms blue-green dye"}[i]
    s["couplers"]["dir"] = [d for d in s["couplers"]["dir"] if "blue" not in (d["from"], d["to"])]
    s["id"] = "experimental-two-colour-slide"
    hold_grey(s, "e6-standard", np.array(want))
    return s | {"name": "Two-colour slide (experiment)", "scan_profile": as_the_eye_sees(s, like, "e6-standard", greys=True)}


def split_tone() -> dict:
    """A B&W slide of a fast layer with a cold dye and a slow one with a warm dye: the fast one's dye is left in the shadows only."""
    s = load("stocks", "ektachrome-e100-style")
    like, e = copy.deepcopy(s), emulsions(s)
    parts, _ = neutral_parts(s, "e6-standard")
    pan = sum(seen(lay) / seen(lay).max() for lay in e.values()) * seen(e["green"]).max()
    layers = []
    for lid, dye, slower, label in (("fast", SPLIT_COLD, 0.0, "Fast, forms blue dye"), ("slow", SPLIT_WARM, SPLIT_STOPS, "Slow, forms brown dye")):
        lay = copy.deepcopy(e["green"]) | {"id": lid, "label": f"Panchromatic. {label}"}
        lay["sensitivity"]["sensitised"] = sampled(pan)
        for p in lay["grain"]["populations"]:
            p["quantum_efficiency"] = float(f"{p['quantum_efficiency'] / 2**slower:.4g}")
        d = sum(dye[k] * parts[k] for k in parts)
        lay["dye"] |= {"forms": "custom", "spectral_density": sampled(d / d.max()), "max_density": round(float(d.max()), 3)}
        layers.append(lay)
    s["layers"] = layers
    s["couplers"]["dir"] = [{"from": i, "to": i, "strength": 0.15, "spread_um": 30.0} for i in ("fast", "slow")]
    s |= {"id": "experimental-split-tone-slide", "name": "Split-tone slide (experiment)", "process_type": "bw_reversal"}
    return s | {"scan_profile": as_the_eye_sees(s, like, "e6-standard")}


def blue_aerochrome() -> dict:
    """Aerochrome with other dyes: infrared makes blue, and red and green stay what they are."""
    s = load("stocks", "aerochrome-style")
    e = emulsions(s)
    dyes = {lay["dye"]["forms"]: copy.deepcopy(lay["dye"]) for lay in e.values()}
    for i, forms in (("red", "yellow"), ("blue", "magenta"), ("green", "cyan")):
        e[i]["dye"] = dyes[forms]
        e[i]["label"] = e[i]["label"].split(",")[0] + f", forms {forms} dye"
    s["id"] = "experimental-aerochrome-blue"
    hold_grey(s, "e6-standard", np.where([i == "red" for i in e], BLUE_GREY, grey_amounts(s, "e6-standard")))
    return s | {"name": "Aerochrome with blue foliage (experiment)"}


def giant_grain() -> dict:
    """Portra 400 with every grain and dye cloud larger.  A grain catches the same light and there is as much dye, so tones and speed stay."""
    s = load("stocks", "portra-400-style")
    for lay in emulsions(s).values():
        for p in lay["grain"]["populations"]:
            p["mean_diameter_um"] = round(p["mean_diameter_um"] * GIANT, 3)
            p["per_um2"], p["quantum_efficiency"] = (float(f"{p[k] / GIANT**2:.4g}") for k in ("per_um2", "quantum_efficiency"))
        lay["dye"]["cloud_radius_um"] = round(lay["dye"]["cloud_radius_um"] * GIANT, 2)
    return s | {"id": "experimental-portra-giant-grain", "name": "Portra 400 with giant grain (experiment)"}


def strong_couplers() -> dict:
    """Ektar 100 with far stronger DIR couplers between its layers, that also reach further."""
    s = load("stocks", "ektar-100-style")
    want = grey_amounts(s)
    for d in s["couplers"]["dir"]:
        d["spread_um"] = COUPLERS_UM
        if d["from"] != d["to"]:
            d["strength"] = round(d["strength"] * COUPLERS, 4)
    s["id"] = "experimental-ektar-strong-couplers"
    hold_grey(s, "c41-standard", want)
    return s | {"name": "Ektar 100 with strong couplers (experiment)"}


def presets() -> list[dict]:
    child = {"schema_version": 1, "type": "stock"}
    return [
        child | {"id": "experimental-redscale-gold", "name": "Redscale Gold 200 (experiment)", "inherits": "gold-200-style", "optics": {"through_base": True}},
        child | {"id": "experimental-portra-no-antihalation", "name": "Portra 400 without antihalation (experiment)", "inherits": "portra-400-style", "base": {"antihalation": {"type": "none", "strength": 0.0}}, "optics": {"halation": True}},
        tri_x_colour(), swapped(), ortho(), masked_kodachrome(), lomochrome_purple(),
        ektachrome_bw(), kodachrome_bw(), black_layer(), two_colour(), split_tone(), blue_aerochrome(), giant_grain(), strong_couplers(),
    ]


def main() -> None:
    for p in presets():
        write_atomic(ROOT / "presets/stocks" / f"{p['id']}.json", format_preset(p))


if __name__ == "__main__":
    main()
