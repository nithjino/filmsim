"""Evaluation of SpectralCurve objects on the app grid (headless, numpy).

Phase 1 only needs this for plots, warnings and the effective-sensitivity
overview (sensitivity × transmittance of filters above).  It works on plain
dicts so that it can draw curves of invalid, half-edited presets too.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from functools import cache
from importlib import resources
from pathlib import Path

import numpy as np

from .settings import SpectralGrid, spectral_grid, user_data_dir

_FWHM_TO_SIGMA = 1.0 / (2.0 * np.sqrt(2.0 * np.log(2.0)))


class CurveFileError(Exception):
    pass


def find_curve_file(path: str, roots: Iterable[Path]) -> Path | None:
    p = Path(path)
    if p.is_absolute():
        return p if p.is_file() else None
    for root in roots:
        cand = Path(root) / p
        if cand.is_file():
            return cand
    return None


def _rows(path: Path) -> list[list[str]]:
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh))
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise CurveFileError(f"cannot read {path}: {e}") from e
    if not rows:
        raise CurveFileError(f"{path} is empty")
    return rows


def curve_columns(path: Path) -> list[str]:
    """The names of a CSV's curves."""
    return [h.strip() for h in _rows(path)[0][1:]]


def read_curve_csv(path: Path, column: str) -> tuple[np.ndarray, np.ndarray]:
    """Read a CSV whose first column is wavelength in nm."""
    rows = _rows(path)
    header = [h.strip() for h in rows[0]]
    if column not in header:
        raise CurveFileError(f"{path}: no column {column!r} (have {', '.join(header)})")
    ci = header.index(column)
    wl, vals = [], []
    for r in rows[1:]:
        if not r or not r[0].strip() or r[0].lstrip().startswith("#"):
            continue
        try:
            wl.append(float(r[0]))
            vals.append(float(r[ci]))
        except (ValueError, IndexError) as e:
            raise CurveFileError(f"{path}: bad row {r}") from e
    order = np.argsort(wl)
    return np.asarray(wl)[order], np.asarray(vals)[order]


def evaluate(
    curve: dict | None,
    grid: SpectralGrid | None = None,
    roots: Sequence[Path] = (),
) -> np.ndarray:
    """Evaluate a spectral-curve dict on the grid. Unknown/invalid → zeros."""
    grid = grid or spectral_grid()
    wl = grid.wavelengths
    if not isinstance(curve, dict):
        return np.zeros_like(wl)
    model = curve.get("model")
    try:
        if model == "bands":
            out = np.zeros_like(wl)
            for b in curve.get("bands") or []:
                sigma = float(b["fwhm_nm"]) * _FWHM_TO_SIGMA
                if sigma <= 0:
                    continue
                out += float(b.get("gain", 1.0)) * np.exp(-0.5 * ((wl - float(b["peak_nm"])) / sigma) ** 2)
            return out
        if model == "sampled":
            vals = np.asarray(curve.get("values") or [], dtype=np.float64)
            if vals.size == 0:
                return np.zeros_like(wl)
            start = float(curve.get("start_nm", grid.start_nm))
            step = float(curve.get("step_nm", grid.step_nm))
            src = start + step * np.arange(vals.size)
            return np.interp(wl, src, vals, left=0.0, right=0.0)
        if model == "edge":
            cut = float(curve["cut_nm"])
            s = max(float(curve.get("slope_nm", 10)), 1e-6) / (2.0 * np.log(9.0))
            up = 1.0 / (1.0 + np.exp(-(wl - cut) / s))
            return up if curve.get("pass", "above") == "above" else 1.0 - up
        if model == "neutral":
            return np.full_like(wl, float(curve.get("value", 1.0)))
        if model == "file":
            found = find_curve_file(str(curve.get("path", "")), roots)
            if found is None:
                return np.zeros_like(wl)
            x, y = read_curve_csv(found, str(curve.get("column", "value")))
            return np.interp(wl, x, y, left=0.0, right=0.0)
    except (KeyError, TypeError, ValueError, CurveFileError):
        return np.zeros_like(wl)
    return np.zeros_like(wl)


def read_camera_csv(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """(wavelengths, 3×N) from a CSV with wavelength, red, green, blue, with or without a header line."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = [[c.strip() for c in r] for r in csv.reader(fh) if r and r[0].strip() and not r[0].lstrip().startswith("#")]
    except (OSError, UnicodeDecodeError) as e:
        raise CurveFileError(f"cannot read {path}: {e}") from e
    pick = (1, 2, 3)
    try:
        float(rows[0][0])
    except IndexError:
        raise CurveFileError(f"{path} is empty") from None
    except ValueError:  # a header: the channels may be in any order
        first = [c.casefold()[:1] for c in rows.pop(0)]
        if all(first[1:].count(c) == 1 for c in "rgb"):
            pick = tuple(first.index(c, 1) for c in "rgb")
    try:
        a = np.array([[float(r[0]), *(float(r[i]) for i in pick)] for r in rows])
    except (ValueError, IndexError) as e:
        raise CurveFileError(f"{path}: expected wavelength, red, green, blue") from e
    if len(a) < 2 or not np.isfinite(a).all() or a[:, 0].max() < 100:
        raise CurveFileError(f"{path}: expected wavelengths in nm, with red, green, blue")
    a = a[np.argsort(a[:, 0], kind="stable")]
    if (a[:, 1:].max(axis=0) <= 0).any():
        raise CurveFileError(f"{path}: a channel has no sensitivity")
    return a[:, 0], np.maximum(a[:, 1:].T, 0.0)


def embed_camera(name: str, roots: Sequence[Path]) -> dict:
    """A camera's sensitivities on the grid, to be kept with an image."""
    grid = spectral_grid()
    found = find_curve_file(name, roots)
    if found is None:
        raise CurveFileError(f"camera SSF file not found: {name}")
    x, y = read_camera_csv(found)
    top = y.max()
    return {"file": name, "start_nm": _num(grid.start_nm), "step_nm": _num(grid.step_nm)} | {
        c: [round(float(v), 6) for v in np.interp(grid.wavelengths, x, s, left=0.0, right=0.0) / top]
        for c, s in zip(("red", "green", "blue"), y, strict=True)}


def camera_sensitivity(inp: dict, roots: Sequence[Path] = ()) -> tuple[np.ndarray | None, str]:
    """(3×N on the grid, problem) for an input's camera SSF: the curves kept with the image, or else the file."""
    name, kept = inp.get("camera_spectral_sensitivity"), inp.get("camera_ssf_curves")
    if not name:
        return None, "no camera SSF file"
    try:
        if not isinstance(kept, dict) or kept.get("file") != name:
            kept = embed_camera(str(name), roots)
        wl = spectral_grid().wavelengths
        x = float(kept["start_nm"]) + float(kept["step_nm"]) * np.arange(len(kept["red"]))
        return np.array([np.interp(wl, x, kept[c], left=0.0, right=0.0) for c in ("red", "green", "blue")]), ""
    except CurveFileError as e:
        return None, str(e)
    except (KeyError, TypeError, ValueError):
        return None, "bad camera SSF curves"


def embed_curve(curve: dict, roots: Sequence[Path], grid: SpectralGrid | None = None) -> dict:
    """Turn a ``file`` curve into an inline ``sampled`` curve on the grid."""
    grid = grid or spectral_grid()
    found = find_curve_file(str(curve.get("path", "")), roots)
    if found is None:
        raise CurveFileError(f"curve file not found: {curve.get('path')}")
    x, y = read_curve_csv(found, str(curve.get("column", "value")))
    vals = np.interp(grid.wavelengths, x, y, left=0.0, right=0.0)
    return {
        "model": "sampled",
        "start_nm": _num(grid.start_nm),
        "step_nm": _num(grid.step_nm),
        "values": [round(float(v), 6) for v in vals],
    }


def _num(x: float) -> float | int:
    return int(x) if float(x).is_integer() else float(x)


# ---------------------------------------------------------------- native blue


def _default_native_blue(wl: np.ndarray) -> np.ndarray:
    """Built-in intrinsic AgBr(I) response: flat in UV/violet, falling off ~490 nm.

    TODO(physics): replace with measured data (licence-compatible) in Phase 2.
    """
    return 1.0 / (1.0 + np.exp((wl - 485.0) / 9.0))


@cache
def _native_blue_table() -> tuple[np.ndarray, np.ndarray] | None:
    override = user_data_dir() / "spectral" / "native_blue.csv"
    for path in (override,):
        if path.is_file():
            try:
                return read_curve_csv(path, "native_blue")
            except CurveFileError:
                pass
    try:
        ref = resources.files("filmsim.data").joinpath("native_blue.csv")
        with resources.as_file(ref) as p:
            return read_curve_csv(Path(p), "native_blue")
    except (FileNotFoundError, CurveFileError, ModuleNotFoundError):
        return None


def native_blue(grid: SpectralGrid | None = None) -> np.ndarray:
    grid = grid or spectral_grid()
    wl = grid.wavelengths
    table = _native_blue_table()
    if table is None:
        return _default_native_blue(wl)
    return np.interp(wl, table[0], table[1], left=float(table[1][0]), right=0.0)


def sensitivity(sens: dict | None, grid: SpectralGrid | None = None, roots: Sequence[Path] = ()) -> np.ndarray:
    """Spectral sensitivity of an emulsion: native_blue × intrinsic + sensitised."""
    grid = grid or spectral_grid()
    if not isinstance(sens, dict):
        return np.zeros(grid.count)
    nb = float(sens.get("native_blue", 0) or 0)
    return nb * native_blue(grid) + evaluate(sens.get("sensitised"), grid, roots)


def emulsion_transmittance(sens: np.ndarray, absorptance: float) -> np.ndarray:
    """Light an emulsion lets through: it absorbs what it records, ``absorptance`` at its peak."""
    peak = float(sens.max()) if sens.size else 0.0
    return 1.0 - absorptance * np.clip(sens, 0.0, None) / peak if peak > 0 else np.ones_like(sens)


def effective_sensitivities(
    layers: list[dict], grid: SpectralGrid | None = None, roots: Sequence[Path] = (), light_path: bool = False,
) -> dict[str, dict[str, np.ndarray]]:
    """For each emulsion layer: own sensitivity, and × transmittance of filters above.

    Returns ``{layer_id: {"own": arr, "effective": arr, "above": arr}}``.
    With ``light_path`` the emulsions above absorb too.
    """
    grid = grid or spectral_grid()
    above = np.ones(grid.count)
    out: dict[str, dict[str, np.ndarray]] = {}
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        role = layer.get("role")
        if role == "emulsion":
            own = sensitivity(layer.get("sensitivity"), grid, roots)
            out[str(layer.get("id"))] = {"own": own, "effective": own * above, "above": above.copy()}
            if light_path:
                above = above * emulsion_transmittance(own, float(layer.get("absorptance", 0.4) or 0.0))
        elif role == "filter":
            above = above * np.clip(evaluate(layer.get("transmittance"), grid, roots), 0.0, None)
    return out


def peak_nm(values: np.ndarray, grid: SpectralGrid | None = None) -> float | None:
    grid = grid or spectral_grid()
    if values.size == 0 or float(values.max()) <= 0:
        return None
    return float(grid.wavelengths[int(np.argmax(values))])


def wavelength_rgb(nm: float) -> tuple[int, int, int]:
    """Approximate display colour of a wavelength (for colour chips)."""
    if nm < 440:
        r, g, b = -(nm - 440) / 60, 0.0, 1.0
    elif nm < 490:
        r, g, b = 0.0, (nm - 440) / 50, 1.0
    elif nm < 510:
        r, g, b = 0.0, 1.0, -(nm - 510) / 20
    elif nm < 580:
        r, g, b = (nm - 510) / 70, 1.0, 0.0
    elif nm < 645:
        r, g, b = 1.0, -(nm - 645) / 65, 0.0
    else:
        r, g, b = 1.0, 0.0, 0.0
    return tuple(int(255 * max(0.0, min(1.0, c)) ** 0.8) for c in (r, g, b))  # type: ignore[return-value]
