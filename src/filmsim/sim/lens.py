"""Lens distortion correction: a radial remap of the linear image.

Radii are normalised to the half-diagonal (1 = corner).  An output pixel at
radius r is read from radius ``r · f(r)``:

* ``manual``: ``f = 1 + k1·r² + k2·r⁴`` (k1 < 0 corrects barrel, > 0 pincushion);
  With a focal length set, k1 and k2 are instead in the pinhole convention of
  lens calibration (OpenCV): the radius is measured in focal lengths, on a
  sensor ``sensor_width_mm`` wide, and centred on the image.  The mapping is the
  same (undistorted → distorted), so calibrated values can be used as they are;
* ``lensfun``: the chosen lens's profile from a Lensfun database, see ``profile_fn``;
* ``embedded``: the profile the camera wrote into the file (``io/raf.py``).

``fill_frame`` scales the result to the largest view with no empty edges.
Resampling is Catmull–Rom (interpolating, so it adds no softness of its own
beyond resampling), done once, at the decoded resolution, before the image is
scaled down.
"""

from __future__ import annotations

import math

import numpy as np
from numba import njit, prange

from .. import parallel
from ..schema.models import Lens, LensPoint

R2_MAX = 6.0  # table range in r², room for fill_frame scales
TABLE = 8192
FULL_FRAME_HALF_DIAGONAL = math.hypot(36.0, 24.0) / 2.0  # mm, what a crop factor is relative to
STRONG = 0.3  # corner distortion beyond which manual values are probably a mistake


def corner_radius(lens: Lens, h: int, w: int) -> float:
    """The image corner's radius in the units of k1 and k2: focal lengths, or 1."""
    if lens.focal_length_mm is None:
        return 1.0
    return lens.sensor_width_mm * math.hypot(h, w) / max(h, w) / 2.0 / lens.focal_length_mm


def usable(profile) -> bool:
    """Whether a file's embedded profile corrects anything: it is empty for manual or already corrected lenses."""
    return profile is not None and not np.allclose(np.asarray(profile[1], float), 1.0, atol=1e-6)


def _point_fn(p: LensPoint, r):
    """Lensfun's distorted / undistorted radius, r in half short edges of the camera the lens was measured with."""
    c = p.coefficients
    if p.model == "poly3":
        return 1.0 - c[0] + c[0] * r**2
    if p.model == "poly5":
        return 1.0 + c[0] * r**2 + c[1] * r**4
    a, b, c = c
    return 1.0 - a - b - c + c * r + b * r**2 + a * r**3


def profile_fn(lens: Lens, h: int, w: int):
    """f(r²) of the chosen lens at the focal length, r = 1 at the corner.

    Between two measured focal lengths it is interpolated.  Outside them, as with
    a 35 mm lens recorded as 25 mm, a speed booster or teleconverter scaled the
    lens's picture, so the nearest one is used at the radius it had in front of that.
    """
    prof = lens.profile
    pts = sorted(prof.points, key=lambda p: p.focal_mm)
    focal = lens.focal_length_mm or pts[0].focal_mm
    near = min(max(focal, pts[0].focal_mm), pts[-1].focal_mm)
    i = next(i for i, p in enumerate(pts) if p.focal_mm >= near)
    hi, lo = pts[i], pts[max(i - 1, 0)]
    t = (near - lo.focal_mm) / (hi.focal_mm - lo.focal_mm) if hi is not lo else 1.0
    short_mm = FULL_FRAME_HALF_DIAGONAL / prof.crop_factor / math.hypot(1.0, max(prof.aspect, 1.0 / prof.aspect))
    corner_mm = lens.sensor_width_mm * math.hypot(h, w) / max(h, w) / 2.0
    k = corner_mm * near / focal / short_mm
    r_end = math.hypot(1.0, max(prof.aspect, 1.0 / prof.aspect))  # nothing was measured beyond that camera's corner

    def fn(u):
        r = np.minimum(np.sqrt(u) * k, r_end)
        return (1.0 - t) * _point_fn(lo, r) + t * _point_fn(hi, r)

    return fn


def factor_fn(lens: Lens, profile, hw: tuple[int, int] = (2, 3)) -> tuple[object, str]:
    """(f(r²) or None for no correction, note), r = 1 at the corner of an image of shape ``hw``."""
    if lens.correction == "manual":
        if lens.k1 == 0 and lens.k2 == 0:
            return None, ""
        a = corner_radius(lens, *hw) ** 2
        k1, k2 = lens.k1 * a, lens.k2 * a * a
        edge = k1 + k2
        note = ""
        if abs(edge) > STRONG:
            note = f"manual lens correction is {edge:+.0%} at the corner: check k1, k2, focal length and sensor width"
        return (lambda u: 1.0 + k1 * u + k2 * u * u), note
    if lens.correction == "lensfun":
        if lens.profile is None:
            return None, "no lens chosen: distortion not corrected"
        return profile_fn(lens, *hw), ""
    if lens.correction == "embedded":
        if profile is None:
            return None, "no embedded lens profile in this file (Fujifilm RAF only): distortion not corrected"
        if not usable(profile):
            return None, "the file's lens profile is empty (manual or already corrected lens): nothing to correct"
        r, f = (np.asarray(v, float) for v in profile)
        # f is even in r and f(0) = 1: a polynomial in r² without constant term
        deg = min(5, len(r))
        a = np.stack([r ** (2 * k) for k in range(1, deg + 1)], axis=1)
        c = np.linalg.lstsq(a, f - 1.0, rcond=None)[0]
        u_end = float(r[-1] ** 2)

        def fn(u):
            u = np.minimum(u, u_end)
            return 1.0 + sum(ck * u ** (k + 1) for k, ck in enumerate(c))

        return fn, ""
    return None, ""


def fill_scale(fn, h: int, w: int) -> float:
    """Largest output scale whose border still lies inside the source frame."""
    half = math.hypot(h, w) / 2.0
    ax, ay = w / 2.0 / half, h / 2.0 / half
    t = np.linspace(0.0, 1.0, 129)
    r2 = np.concatenate([ax**2 + (ay * t) ** 2, ay**2 + (ax * t) ** 2])
    s = np.linspace(0.4, 2.0, 3201)
    ok = (s[:, None] * fn(r2[None, :] * s[:, None] ** 2) <= 1.0).all(axis=1)
    bad = np.flatnonzero(~ok)
    if bad.size == 0:
        return float(s[-1])
    return float(s[max(bad[0] - 1, 0)])


@njit(cache=True)
def _cubic(t):
    t2, t3 = t * t, t * t * t
    return (-0.5 * t + t2 - 0.5 * t3, 1.0 - 2.5 * t2 + 1.5 * t3, 0.5 * t + 2.0 * t2 - 1.5 * t3, 0.5 * (t3 - t2))


@parallel.one_at_a_time
@njit(cache=True, parallel=True)
def _remap(img, table, u_step, scale):
    h, w, nc = img.shape
    out = np.zeros((h, w, nc), np.float32)
    cy, cx = (h - 1) / 2.0, (w - 1) / 2.0
    inv = 4.0 / (h * h + w * w)
    for y in prange(h):
        dy = (y - cy) * scale
        for x in range(w):
            dx = (x - cx) * scale
            p = (dx * dx + dy * dy) * inv / u_step
            i = min(int(p), table.size - 2)
            f = table[i] + (table[i + 1] - table[i]) * min(p - i, 1.0)
            sx, sy = cx + dx * f, cy + dy * f
            if sx < -0.51 or sy < -0.51 or sx > w - 0.49 or sy > h - 0.49:
                continue  # outside the source: unexposed
            x0, y0 = int(math.floor(sx)), int(math.floor(sy))
            wx, wy = _cubic(sx - x0), _cubic(sy - y0)
            for c in range(nc):
                acc = 0.0
                for j in range(4):
                    yy = min(max(y0 - 1 + j, 0), h - 1)
                    row = 0.0
                    for k in range(4):
                        row += wx[k] * img[yy, min(max(x0 - 1 + k, 0), w - 1), c]
                    acc += wy[j] * row
                out[y, x, c] = max(acc, 0.0)
    return out


def source_point(x: float, y: float, h: int, w: int, lens: Lens, profile=None) -> tuple[float, float]:
    """Where a point of the corrected image comes from, both as fractions of the frame."""
    fn, _ = factor_fn(lens, profile, (h, w))
    if fn is None:
        return x, y
    scale = fill_scale(fn, h, w) if lens.fill_frame else 1.0
    dx, dy = (x - 0.5) * w * scale, (y - 0.5) * h * scale
    f = float(fn(np.float64((dx * dx + dy * dy) * 4.0 / (h * h + w * w))))
    return 0.5 + dx * f / w, 0.5 + dy * f / h


def correct(img: np.ndarray, clipped: np.ndarray, lens: Lens, profile=None) -> tuple[np.ndarray, np.ndarray, str]:
    """(image, clip mask, note) with the distortion removed; same size."""
    fn, note = factor_fn(lens, profile, img.shape[:2])
    if fn is None:
        return img, clipped, note
    h, w = img.shape[:2]
    scale = fill_scale(fn, h, w) if lens.fill_frame else 1.0
    table = np.asarray(fn(np.linspace(0.0, R2_MAX, TABLE)), np.float64)
    step = R2_MAX / (TABLE - 1)
    out = _remap(np.ascontiguousarray(img, np.float32), table, step, scale)
    if clipped.any():
        clipped = _remap(clipped.astype(np.float32)[..., None], table, step, scale)[..., 0] > 0.5
    return out, clipped, note
