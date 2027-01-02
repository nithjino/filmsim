"""Scene tone and colour, applied to the linear image before the film.

Contrast, gamma, highlights and shadows act on scene luminance after the exposure offset, and scale
R, G and B together, so hue and saturation stay put:

* ``contrast`` c: ``Y → 0.18 · (Y / 0.18)^c``.  Mid-grey is fixed.
* ``gamma`` g: ``Y → Y^(1/g)``.  White (1.0) is fixed; g > 1 lifts the shadows.
* ``highlights`` and ``shadows``, -2 to +4 as on Fujifilm cameras, then change the
  contrast on one side of mid-grey: ``x → x + 0.15 · n · x² / (|x| + 1)`` for
  highlights, minus for shadows, with x in stops from mid-grey.  The slope is 1
  at mid-grey, so the two sides join smoothly, and tends to 1 + 0.15 n: 0.7 at
  -2, 1.6 at +4.  It never reaches 0, so tones keep their order.

``brightness`` then multiplies the light, and ``saturation`` and ``hue`` change
colour at constant luminance.
"""

from __future__ import annotations

import math

import numba
import numpy as np

from .. import parallel
from ..schema.models import Tone

MID_GREY = 0.18
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
SIDE_STEP = 0.15  # change of slope for each step of highlights or shadows, far from mid-grey (our choice: Fujifilm publishes no curves)
WHITE_STOPS = -math.log2(MID_GREY)  # where "pick brightest" puts its spot: the sensor's white, 1.0
BLACK_STOPS = -6.0  # where "pick darkest" puts its spot, about 9/255 on a screen without a film (our choice)
FLOOR = 2.0**-16  # below this the gain is held constant


# linear sRGB → cone response and → Oklab (Ottosson 2020), and back
M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
               [0.2119034982, 0.6806995451, 0.1073969566],
               [0.0883024619, 0.2817188376, 0.6299787005]])
M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
               [1.9779984951, -2.4285922050, 0.4505937099],
               [0.0259040371, 0.7827717662, -0.8086757660]])


def apply_tone(lin: np.ndarray, tone: Tone, exposure_ev: float = 0.0) -> np.ndarray:
    """``lin`` excludes the exposure offset, and so does the result."""
    sides = tone.highlights != 0.0 or tone.shadows != 0.0
    if tone.contrast != 1.0 or tone.gamma != 1.0 or sides:
        ev = 2.0**exposure_ev
        out = np.empty(lin.shape, np.float32)

        def rows(s):
            log_y = np.log(np.maximum((lin[s] @ LUMA) * ev, FLOOR))
            log_out = (np.log(MID_GREY) + tone.contrast * (log_y - np.log(MID_GREY))) / tone.gamma
            if sides:
                log_out = _sides(log_out, tone.highlights, tone.shadows)
            out[s] = lin[s] * np.exp(log_out - log_y)[..., None]

        parallel.strips(rows, lin.shape[0], lin.size)
        lin = out
    if tone.brightness != 1.0:
        lin = lin * np.float32(tone.brightness)
    if tone.saturation != 1.0 or tone.hue % 360.0 != 0.0:
        lin = _colour(lin, tone.saturation, tone.hue)
    return lin


def _sides(log_y: np.ndarray, highlights: float, shadows: float) -> np.ndarray:
    """Harder (+) or softer (-) highlights and shadows, on natural log luminance."""
    x = (log_y - math.log(MID_GREY)) / math.log(2.0)
    bend = x * x / (np.abs(x) + 1.0)
    x = x + SIDE_STEP * np.where(x > 0, highlights * bend, -shadows * bend)
    return (x * math.log(2.0) + math.log(MID_GREY)).astype(log_y.dtype)


def exposure_for_mid_grey(level: float, tone: Tone) -> float:
    """Exposure offset in EV that brings scene luminance ``level`` to mid-grey, after ``tone``."""
    t = -math.log2(max(tone.brightness, 1e-3))
    k = 1.0 + SIDE_STEP * (tone.highlights if t > 0 else tone.shadows)
    a = abs(t)  # undo _sides: k·x² + (1 - a)·x - a = 0
    x = math.copysign((a - 1.0 + math.sqrt((1.0 - a) ** 2 + 4.0 * k * a)) / (2.0 * k), t)
    mid = math.log2(MID_GREY)
    return mid + ((x + mid) * tone.gamma - mid) / tone.contrast - math.log2(level)


def side_for(level: float, target_stops: float, tone: Tone, exposure_ev: float) -> float | None:
    """The highlights (target above mid-grey) or shadows setting that brings scene luminance ``level`` to
    ``target_stops`` from mid-grey, limits not considered.  None if the level is on the other side of mid-grey."""
    mid = math.log2(MID_GREY)
    x = (mid + tone.contrast * (math.log2(level) + exposure_ev - mid)) / tone.gamma - mid
    sign = math.copysign(1.0, target_stops)
    x *= sign
    if x < 0.05:  # next to mid-grey the setting does nothing
        return None
    want = sign * (target_stops - math.log2(max(tone.brightness, 1e-3)))
    return (want - x) * (x + 1.0) / (SIDE_STEP * x * x)


def _colour(lin: np.ndarray, saturation: float, hue_deg: float) -> np.ndarray:
    """Scale and turn Oklab chroma, then restore each pixel's luminance.

    Oklab scales with the light level, so the result doesn't depend on
    exposure.  A colour that would leave sRGB (a negative channel) moves towards
    grey until it fits.  That happens in linear light, where sRGB is convex, so
    neighbouring colours stay neighbours.
    """
    c, s = saturation * math.cos(math.radians(hue_deg)), saturation * math.sin(math.radians(hue_deg))
    turn = np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])
    cones = np.linalg.inv(M2) @ turn @ M2  # acts on the cube-rooted cone response
    # the published matrices are rounded: make their rows keep greys exactly
    m1 = M1 / M1.sum(axis=1, keepdims=True)
    cones /= cones.sum(axis=1, keepdims=True)
    light = M2[0] / M2[0].sum()
    src = np.ascontiguousarray(lin, dtype=np.float32)
    return _colour_kernel(src.reshape(-1, 3), m1, cones, light, np.linalg.inv(m1), LUMA.astype(np.float64)).reshape(lin.shape)


@parallel.njit()
def _colour_kernel(rgb, m1, cones, light, back, luma):
    out = np.empty_like(rgb)
    for i in numba.prange(rgb.shape[0]):
        r, g, b = float(rgb[i, 0]), float(rgb[i, 1]), float(rgb[i, 2])
        y = luma[0] * r + luma[1] * g + luma[2] * b
        l0 = np.cbrt(m1[0, 0] * r + m1[0, 1] * g + m1[0, 2] * b)
        l1 = np.cbrt(m1[1, 0] * r + m1[1, 1] * g + m1[1, 2] * b)
        l2 = np.cbrt(m1[2, 0] * r + m1[2, 1] * g + m1[2, 2] * b)
        ok = light[0] * l0 + light[1] * l1 + light[2] * l2
        if y <= 0.0 or ok <= 0.0:
            out[i] = rgb[i]
            continue
        k0 = (cones[0, 0] * l0 + cones[0, 1] * l1 + cones[0, 2] * l2) ** 3
        k1 = (cones[1, 0] * l0 + cones[1, 1] * l1 + cones[1, 2] * l2) ** 3
        k2 = (cones[2, 0] * l0 + cones[2, 1] * l1 + cones[2, 2] * l2) ** 3
        r = back[0, 0] * k0 + back[0, 1] * k1 + back[0, 2] * k2
        g = back[1, 0] * k0 + back[1, 1] * k1 + back[1, 2] * k2
        b = back[2, 0] * k0 + back[2, 1] * k1 + back[2, 2] * k2
        low = min(r, g, b)
        if low < 0.0:
            grey = ok * ok * ok
            t = grey / (grey - low)
            r, g, b = (max(grey + t * (r - grey), 0.0), max(grey + t * (g - grey), 0.0), max(grey + t * (b - grey), 0.0))
        f = y / (luma[0] * r + luma[1] * g + luma[2] * b)
        out[i, 0], out[i, 1], out[i, 2] = r * f, g * f, b * f
    return out
