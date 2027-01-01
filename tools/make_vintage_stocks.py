"""Make the oldest processes: plates that are the picture themselves, hand-coated papers, and the Autochrome.

    python tools/make_vintage_stocks.py

None of these follows a datasheet: there are none.  What is known (sources in
``docs/decisions.md``): wet collodion is rated at about ISO 0.5 to 1 and sees only blue and violet
(to about 530 nm); a daguerreotype plate has an exposure index near 0.05;
a good cyanotype reaches a density of about 1.5, and Prussian blue is what colours it.
The rest is chosen to be plausible, and docs/preset-sources.md says where.

The Autochrome (1907) has measured colours, of an unfaded plate (``film_data/autochrome-screen.json``).  Its emulsion has no data.

The model fits them well all the same.  A plate's silver covers part of a dark
surface (``sim/positive.py``).  The papers are many tiny "grains"; how many hits each needs sets
the scale of the tone curve, about 1.1 log H for the classic cyanotype and longer for the salt print.
"""

from __future__ import annotations

import json
import math

import numpy as np
from preset_groups import ROOT, bands, format_preset, sampled

from filmsim.presets.library import write_atomic
from filmsim.schema.models import ColourScreen, Development, Stock
from filmsim.settings import spectral_grid
from filmsim.sim import colour, screen
from filmsim.sim.pipeline import clear_cache, mean_density, prepare
from filmsim.sim.positive import LUMA, plate

GREY = 0.18  # how light a metered mid-grey looks on a plate, against white

# Autochrome.  The colours and numbers of the grains are published; the emulsion and the tones are chosen
GRAINS = {"orange": 32, "green": 41, "violet": 27}  # % of the grains (autochromes.fr)
GRAIN_UM, PER_MM2 = 15.0, 6200  # 10 to 20 µm in the literature; 4 million per square inch
AUTOCHROME_ISO = 0.25  # 1 s at f/8 in full summer sun, which is f/16 at 4 s
PLATE_GREY = 0.16  # how light a metered mid-grey is, against the clear plate
BLUE, GREEN_PEAK, RED_PEAK = (430, 120), (550, 80), (620, 80)  # nm: the silver halide itself, and what its dyes add
GREEN = 0.5  # sensitivity there, against blue
YELLOW_FILTER = (500, 40)  # nm: where the filter on the lens starts to pass everything, and how gradually


def material(pid: str, name: str, iso: float, sens: dict, grain: dict, dye: dict, *, paper: bool, **more) -> dict:
    return {
        "schema_version": 1, "type": "stock", "id": pid, "name": name, "inherits": None,
        "kind": "paper" if paper else "film", "process_type": "bw_paper" if paper else "bw_negative", "box_iso": iso,
        "base": {"material": "paper" if paper else "metal plate", "thickness_um": 200, "base_density": 0.0,
                 "antihalation": {"type": "none", "strength": 0.0}, "halation": {"mode": "derived", "back_reflectance": 0.0}},
        "layers": [{
            "id": "emulsion", "role": "emulsion", "label": "Light-sensitive layer", "thickness_um": 1.0,
            "sensitivity": {"native_blue": 0.0, "sensitised": sens},
            "grain": {"shape": "cubic", "fog_probability": grain["fog"], "populations": [
                {"id": "grains", "mean_diameter_um": grain["um"], "log_sigma": grain["sigma"], "per_um2": grain["per_um2"],
                 "quantum_efficiency": grain["qe"], "hits_to_develop": grain["hits"]}]},
            "response": {"mode": "emergent"}, "dye": dye, "mtf": {"mode": "derived"}}],
        "couplers": {"dir": []}, **more,
    }


def silver(max_density: float) -> dict:
    return {"forms": "silver", "spectral_density": {"model": "neutral", "value": 1.0}, "max_density": max_density,
            "cloud_radius_um": 0.0, "masking_coupler": None}


def pigment(spectrum: dict, max_density: float) -> dict:
    return silver(max_density) | {"forms": "custom", "spectral_density": spectrum}


def development(pid: str, name: str, process: str) -> dict:
    d = json.loads((ROOT / "presets/development/bw-paper-standard.json").read_text(encoding="utf-8"))
    return d | {"id": pid, "name": name, "process": process,
                "developer": {"name": process, "exhaustion": 0.0, "exhaustion_spread_um": 60, "solvent_action": 0.0}}


def output(pid: str, name: str, paper: str, dev: str) -> dict:
    o = json.loads((ROOT / "presets/output/print-bw-multigrade.json").read_text(encoding="utf-8"))
    o |= {"id": pid, "name": name}
    o["print"] |= {"paper_stock": paper, "paper_development": dev}
    o["print"]["enlarger"] |= {"illuminant": "D65", "balance": "manual", "contrast_filter": "none", "diffusion": 1.0}
    return o


def grey_look(stock: dict, dev: dict, stops=(0.0,)) -> np.ndarray:
    """How light neutral patches look on a plate, ``stops`` from a metered mid-grey."""
    clear_cache()
    fm = prepare(Stock.model_validate(stock), Development.model_validate(dev))
    d = mean_density(fm, math.log10(8.0 / stock["box_iso"]) + np.array(stops) * math.log10(2.0))[0]
    clear = mean_density(fm, np.array([-6.0]))[0]
    return plate(fm, clear, clear, None)(np.repeat((d - clear)[:, None], 3, axis=1)) @ LUMA


def metered(stock: dict, dev: dict) -> dict:
    """The plate with the quantum efficiency at which its rated speed puts a mid-grey at ``GREY``."""
    pop = stock["layers"][0]["grain"]["populations"][0]
    lo, hi = 1e-9, 1.0
    for _ in range(40):
        pop["quantum_efficiency"] = math.sqrt(lo * hi)
        lo, hi = (lo, pop["quantum_efficiency"]) if grey_look(stock, dev)[0] > GREY else (pop["quantum_efficiency"], hi)
    pop["quantum_efficiency"] = float(f"{math.sqrt(lo * hi):.4g}")
    return stock


def autochrome() -> dict:
    dyes = json.loads((ROOT / "tools/film_data/autochrome-screen.json").read_text(encoding="utf-8"))
    mosaic = {"elements": [{"id": k, "share": n, "transmittance": sampled(10.0 ** -np.array(dyes["density"][k]))} for k, n in GRAINS.items()],
              "grain_um": GRAIN_UM, "grain_sigma": 0.12, "per_mm2": PER_MM2}
    grid = spectral_grid()
    wl, through = grid.wavelengths, screen.transmittances(ColourScreen.model_validate(mosaic), grid) * colour.illuminant_photons(grid)

    def band(peak, width):
        return np.exp(-4.0 * math.log(2.0) * ((wl - peak) / width) ** 2)

    # The Lumières' filter was made to let every colour of grain give the same grey.  So are these: how much blue the filter lets through, and how much red the emulsion sees
    rise = 1.0 / (1.0 + np.exp(-(wl - YELLOW_FILTER[0]) / (YELLOW_FILTER[1] / 4.4)))

    def uneven(blue, red):
        got = through @ ((band(*BLUE) + GREEN * band(*GREEN_PEAK) + red * band(*RED_PEAK)) * (blue + (1.0 - blue) * rise))
        return np.log(got[[0, 2]] / got[1])

    x = np.log([0.2, 0.5])
    for _ in range(30):
        f = uneven(*np.exp(x))
        x = x - np.clip(np.linalg.solve(np.stack([(uneven(*np.exp(x + e)) - f) / 1e-4 for e in 1e-4 * np.eye(2)], 1), f), -0.5, 0.5)
    blue, red = np.exp(x)
    p = material("autochrome-style", "Autochrome", AUTOCHROME_ISO,
                 bands((*BLUE, 1.0), (*GREEN_PEAK, GREEN), (*RED_PEAK, round(float(red), 4))),
                 {"um": 0.45, "sigma": 0.7, "per_um2": 10.0, "hits": 2, "fog": 0.003, "qe": 0.01}, silver(2.6), paper=False, screen=mosaic)
    p["process_type"] = "bw_reversal"
    p["base"] |= {"material": "glass", "thickness_um": 1000}
    p["layers"].insert(0, {"id": "yellow-filter", "role": "filter", "label": "Yellow filter on the lens", "thickness_um": 0.0,
                           "transmittance": sampled(blue + (1.0 - blue) * rise), "removed_in_processing": True})
    return as_light(p, json.loads((ROOT / "presets/development/bw-reversal.json").read_text(encoding="utf-8")))


def as_light(stock: dict, dev: dict) -> dict:
    """The slide plate with the quantum efficiency at which its rated speed makes a mid-grey ``PLATE_GREY`` of the clear plate."""
    pop = stock["layers"][-1]["grain"]["populations"][0]
    mid = math.log10(8.0 / stock["box_iso"])
    lo, hi = 1e-7, 1.0
    for _ in range(40):
        pop["quantum_efficiency"] = math.sqrt(lo * hi)
        clear_cache()
        grey, clear = mean_density(prepare(Stock.model_validate(stock), Development.model_validate(dev)), np.array([mid, mid + 4.0]))[0]
        lo, hi = (pop["quantum_efficiency"], hi) if 10.0 ** (clear - grey) < PLATE_GREY and 10.0**-grey < PLATE_GREY else (lo, pop["quantum_efficiency"])
    pop["quantum_efficiency"] = float(f"{math.sqrt(lo * hi):.4g}")
    return stock


def presets() -> dict[str, dict]:
    out = {}
    mercury = development("daguerreotype-mercury", "Daguerreotype, mercury vapour", "Mercury vapour")
    iron = development("collodion-iron", "Wet collodion, iron developer", "Ferrous sulphate")
    blue = development("cyanotype-wash", "Cyanotype, water wash", "Water")
    fixed = development("salt-print-fix", "Salt print, fixed", "Printed out")
    for d in (mercury, iron, blue, fixed):
        out[f"development/{d['id']}"] = d
    out["stocks/daguerreotype-plate"] = metered(material(
        "daguerreotype-plate", "Daguerreotype plate",
        0.05, bands((425, 90, 1.0)), {"um": 0.3, "sigma": 0.35, "per_um2": 25.0, "hits": 2, "fog": 0.002, "qe": 0.01}, silver(1.5),
        paper=False, scan_profile={"mode": "plate", "image": [0.95, 0.91, 0.84], "backing": [0.005, 0.005, 0.006]}), mercury)
    out["stocks/tintype-plate"] = metered(material(
        "tintype-plate", "Tintype, wet collodion",
        1.0, bands((425, 110, 1.0)), {"um": 0.4, "sigma": 0.4, "per_um2": 12.0, "hits": 3, "fog": 0.003, "qe": 0.01}, silver(1.3),
        paper=False, scan_profile={"mode": "plate", "image": [0.72, 0.66, 0.56], "backing": [0.009, 0.008, 0.007]}), iron)
    fine = {"um": 0.1, "per_um2": 100.0, "fog": 0.0, "qe": 0.1}
    out["stocks/autochrome-style"] = autochrome()
    out["stocks/cyanotype-paper"] = material(
        "cyanotype-paper", "Cyanotype paper",
        0.01, bands((380, 80, 1.0)), fine | {"hits": 3, "sigma": 0.12}, pigment(bands((690, 330, 1.0), (570, 120, 0.2), (400, 100, 0.25)), 2.0), paper=True)
    out["stocks/salt-paper"] = material(
        "salt-paper", "Salted paper",
        0.01, bands((380, 60, 1.0)), fine | {"hits": 2, "sigma": 0.2}, pigment(bands((450, 200, 1.0), (650, 250, 0.6)), 1.4), paper=True)
    out["output/print-cyanotype"] = output("print-cyanotype", "Cyanotype print", "cyanotype-paper", "cyanotype-wash")
    out["output/print-salt"] = output("print-salt", "Salt print", "salt-paper", "salt-print-fix")
    return out


def main() -> None:
    for path, p in presets().items():
        write_atomic(ROOT / "presets" / f"{path}.json", format_preset(p))


if __name__ == "__main__":
    main()
