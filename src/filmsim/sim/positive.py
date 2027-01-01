"""How a slide looks on a light box, from what the scanner's three channels measure.

A negative is only an intermediate, so its scan is inverted.  A slide is the
finished picture: the scan should show what the eye sees when light shines
through it.  The scanner's narrow bands don't see that by themselves (660 nm lies
on the peak of the cyan dye, where the eye is nearly blind), so a profile is
needed, as for any slide scanner:

    channel densities → amounts of the three dyes → spectrum of the slide
    → CIE XYZ → linear sRGB, with clear film as white

The dyes are the stock's own, so the profile is worked out and not fitted.  It is
tabulated over the channels' densities above clear film.  Colours outside sRGB
come out negative and are clipped by the scan.

The light box is CIE daylight D50 (ISO 3664 asks for it, and so do Fujifilm's
sheets), and the eye is taken to be adapted to clear film on it (Bradford).

**What is grey.**  Film makers balance a slide film so that a grey scale has equal
Status A densities.  Through the eye's curves such a patch comes out slightly
cyan (by about 0.06 D in red), because the dyes leave a gap near 500 nm.  That
is within what dye charts and the approximate observer can tell, so the maker is
taken at their word: equal Status A densities above clear film are shown as
grey.  A stock whose sheet shows what a neutral is made of can say so itself
(``DyesProfile.neutral``): Kodachrome's has more density in red.  Where the film's own curves for grey differ, that cast stays.

**Plates** (``Plate``).  Daguerreotypes, tintypes and ambrotypes are negatives that look
like positives: the silver is pale and lies on something dark.  What the eye
sees is the share of the plate that silver covers, which is 1 − T of the silver:

    seen = backing + (image − backing) · (1 − T)

It is seen by reflected light, so nothing is inverted and D-min isn't white but the
darkest tone.  On a polished plate this holds for a viewer who sees something dark mirrored in it.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import TYPE_CHECKING

import numpy as np
from numba import njit, prange

from .. import parallel
from . import colour
from .densitometry import status_a

if TYPE_CHECKING:
    from .pipeline import FilmModel

LIGHT_BOX_K = 5003.0  # D50
AMOUNTS = (-2.0, 8.0)  # dye amounts looked at
LUMA = np.array([0.2126, 0.7152, 0.0722])
BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])
LUT_START, LUT_STEP, LUT_SIZE = -0.24, 0.12, 43  # density above clear film: −0.24 to 4.8


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _lookup(d, table, start, step, out):
    n = table.shape[0]
    for i in prange(d.shape[0]):
        x = np.empty(3)
        j = np.empty(3, np.int64)
        for c in range(3):
            v = min(max((d[i, c] - start) / step, 0.0), n - 1 - 1e-9)
            j[c] = int(v)
            x[c] = v - j[c]
        for c in range(3):
            s = 0.0
            for a in range(2):
                wa = x[0] if a else 1.0 - x[0]
                for b in range(2):
                    wb = x[1] if b else 1.0 - x[1]
                    for e in range(2):
                        s += wa * wb * (x[2] if e else 1.0 - x[2]) * table[j[0] + a, j[1] + b, j[2] + e, c]
            out[i, c] = s


class LightBox:
    """Densities above clear film (…×3, scanner R, G, B) → linear sRGB, clear film = 1."""

    def __init__(self, table: np.ndarray):
        self.table = table

    def __call__(self, d: np.ndarray) -> np.ndarray:
        flat = np.ascontiguousarray(d, np.float32).reshape(-1, 3)
        out = np.empty_like(flat)
        _lookup(flat, self.table, LUT_START, LUT_STEP, out)
        return out.reshape(d.shape)


class LogMatrix:
    """The stock's own 3×3 matrix, on the channels' densities above clear film."""

    def __init__(self, matrix: np.ndarray):
        self.matrix = matrix

    def __call__(self, d: np.ndarray) -> np.ndarray:
        return 10.0 ** -(d @ self.matrix.T.astype(d.dtype))


class LightMatrix:
    """The stock's own 3×3 matrix, on the channels' light."""

    def __init__(self, matrix: np.ndarray):
        self.matrix = matrix

    def __call__(self, d: np.ndarray) -> np.ndarray:
        return np.maximum(10.0**-d @ self.matrix.T.astype(d.dtype), 0.0)


class Plate:
    """Silver density above the clearest part of the plate → linear light."""

    def __init__(self, image, backing, fog_density: float = 0.0, gain: float = 1.0):
        self.image, self.backing, self.fog, self.gain = np.array(image, np.float32), np.array(backing, np.float32), np.float32(fog_density), gain

    def __call__(self, d: np.ndarray) -> np.ndarray:
        covered = 1.0 - 10.0 ** -np.maximum(d + self.fog, 0.0)
        return (self.gain * (self.backing + (self.image - self.backing) * covered)).astype(np.float32)


def plate(fm: FilmModel, d_clear: np.ndarray, d_grey: np.ndarray, held: np.ndarray | None) -> Plate | None:
    """The plate's look, if the stock is one.  ``held``: density of the grey that should look like ``d_grey``."""
    p = fm.stock.scan_profile
    if p is None or p.mode != "plate" or fm.is_colour:
        return None
    look = Plate(p.image, p.backing, float(d_clear[0]) - fm.base_density)
    if held is not None:
        look.gain = float((look(d_grey - d_clear) @ LUMA) / (look(held - d_clear) @ LUMA))
    return look


def picture_dyes(fm: FilmModel) -> list[int] | None:
    """The three layers whose dyes make the colours, if there are.

    The density of a further layer is read as if the three had made it.  For a black mixed from the same dyes that is exact,
    but for the light between its clouds (``optics.light_path``).
    Silver, or another black, gets a slight colour, because the scanner can't tell it from dye.
    """
    if len(fm.layers) == 3 and len({m.dye for m in fm.layers if m.is_dye}) == 3:
        return [0, 1, 2]
    found = [i for i, m in enumerate(fm.layers) if m.dye in ("yellow", "magenta", "cyan")]
    rest = [m for m in fm.layers if m.dye not in ("yellow", "magenta", "cyan")]
    if len(found) != 3 or len({fm.layers[i].dye for i in found}) != 3 or any(m.is_dye and m.spectra.mask.any() for m in rest):
        return None
    return found


def film_spectrum(fm: FilmModel, amounts: np.ndarray) -> np.ndarray:
    """N×wavelengths density for N×3 amounts of the picture's dyes, or N×layers."""
    layers = fm.layers if amounts.shape[1] == len(fm.layers) else [fm.layers[i] for i in picture_dyes(fm)]
    d = fm.fixed_density + amounts @ np.stack([m.spectra.dye for m in layers])
    for i, m in enumerate(layers):
        if m.spectra.mask.any():
            d = d + np.outer(np.maximum(1.0 - amounts[:, i] / m.max_density, 0.0), m.spectra.mask)
    return d


def scanner_density(fm: FilmModel, amounts: np.ndarray) -> np.ndarray:
    from .pipeline import layers_density

    if amounts.shape[1] == len(fm.layers):
        return layers_density(fm, list(amounts.T))
    per = [np.zeros(len(amounts))] * len(fm.layers)
    for i, a in zip(picture_dyes(fm), amounts.T, strict=True):
        per[i] = a
    return layers_density(fm, per)


def dyes_for(f: Callable[[np.ndarray], np.ndarray], density: np.ndarray) -> np.ndarray:
    """N×3 dye amounts for which ``f`` gives these N×3 densities (Newton's method).

    Negative where no amount of dye gives the colour, and only near the answer far outside what dyes can do.
    """
    step = 0.02
    q = np.zeros((1, 3))
    jac = np.stack([(f(q + step * e) - f(q)) / step for e in np.eye(3)], axis=2)
    q = np.clip(np.linalg.solve(jac, (density - f(q))[..., None])[..., 0], *AMOUNTS)
    for _ in range(12):
        r = density - f(q)
        if np.abs(r).max() < 1e-4:
            break
        jac = np.stack([(f(q + step * e) - f(q - step * e)) / (2 * step) for e in np.eye(3)], axis=2)
        q = np.clip(q + np.linalg.solve(jac + 1e-6 * np.eye(3), r[..., None])[..., 0], *AMOUNTS)
    return q


_CACHE: dict[int, tuple[FilmModel, LightBox | LogMatrix | None, str]] = {}


def view(fm: FilmModel, d_clear: np.ndarray) -> tuple[LightBox | LogMatrix | LightMatrix | None, str]:
    """(profile, note) for a positive on this film; None without one: the channels are shown as they are."""
    p = fm.stock.scan_profile
    if p is None or not fm.is_colour:
        return None, ""
    if p.mode == "matrix":
        return (LightMatrix if p.acts_on == "light" else LogMatrix)(np.array([p.r, p.g, p.b], float)), ""
    hit = _CACHE.get(id(fm))
    if hit is not None and hit[0] is fm:
        return hit[1], hit[2]
    out = _light_box(fm, d_clear)
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[id(fm)] = (fm, *out)
    return out


def _light_box(fm: FilmModel, d_clear: np.ndarray) -> tuple[LightBox | None, str]:
    if picture_dyes(fm) is None:
        return None, "no scan profile: it needs three layers with three dyes"
    axis = LUT_START + LUT_STEP * np.arange(LUT_SIZE)
    nodes = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), axis=-1).reshape(-1, 3)
    nodes = np.vstack([np.zeros((1, 3)), nodes]) + d_clear  # clear film first
    try:
        q = dyes_for(lambda a: scanner_density(fm, a), nodes)
    except np.linalg.LinAlgError:
        q = np.full(nodes.shape, math.nan)
    if not np.isfinite(q).all():
        return None, "no scan profile: the dyes can't be told apart"
    white = (colour.cmf() * colour.illuminant()).sum(axis=1)  # the white of the app's sRGB
    light = (colour.cmf() * colour.daylight(LIGHT_BOX_K)).T
    clear = BRADFORD @ (10.0 ** -film_spectrum(fm, q[:1]) @ light)[0]

    def cones(amounts: np.ndarray) -> np.ndarray:
        """What the eye's three receptors get from the film, clear film = 1.  Never negative, unlike sRGB."""
        return 10.0 ** -np.clip(film_spectrum(fm, amounts), -2.0, 12.0) @ light @ BRADFORD.T / clear

    to_xyz = (BRADFORD @ white)[:, None] * np.linalg.inv(BRADFORD).T
    # what a neutral patch looks like, and the factors that make it grey.  They are applied to the receptors, as for the light:
    # a dense black is outside sRGB, with a red near or below zero that no factor can mend
    neutral = np.array(getattr(fm.stock.scan_profile, "neutral", None) or (1.0, 1.0, 1.0))
    even = status_a(film_spectrum(fm, q[:1])) + np.linspace(0.0, 3.6, 73)[:, None] * neutral / neutral.mean()
    grey = cones(dyes_for(lambda a: status_a(film_spectrum(fm, a)), even))
    y, seen = (grey @ to_xyz)[:, 1] / white[1], cones(q[1:])
    at = np.log10(np.maximum((seen @ to_xyz)[:, 1] / white[1], 1e-9))
    for c in range(3):
        seen[:, c] *= np.interp(at, np.log10(y[::-1]), (y / grey[:, c])[::-1])
    rgb = seen @ to_xyz @ np.linalg.inv(colour.rgb_to_xyz_matrix(white)).T
    return LightBox(rgb.reshape(LUT_SIZE, LUT_SIZE, LUT_SIZE, 3)), ""
