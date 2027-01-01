"""X-Trans RAWs → camera RGB on all processor cores, with the same result as LibRaw's three passes.

LibRaw does this on one core where it is built without OpenMP, as in rawpy's package for macOS.

The method is Frank Markesteijn's, after ``xtrans_interpolate`` in Dave Coffin's dcraw.c 9.28 ("free for all uses").
The picture is cut into overlapping tiles.  Nothing a tile reads is ever written to, so the result doesn't depend on
the tiles or on which is ready first.  LibRaw's tiles do overwrite each other's margins: along their edges
its decodes differ a little, from this one and from each other.
"""

from __future__ import annotations

import platform

import numpy as np
from numba import njit

from .. import parallel
from .raf import xtrans_pattern

TILE = 192  # small enough for a core's own cache
MARGIN = 16  # of a tile, on each side, that its neighbours fill in: with less, the picture depends on the tiles
BORDER = 8  # pixels along the edges of the picture that are filled in more simply, as in LibRaw
EDGE = 3  # pixels around the picture that no tile starts in
MIN_SIDE = 32
# linear sRGB (D65) → XYZ, the constants LibRaw 0.22 uses
SRGB_TO_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
D65 = (0.95047, 1.0, 1.08883)

ORTH = (1, 0, 0, 1, -1, 0, 0, -1, 1, 0, 0, 1)
PATTERNS = ((0, 1, 0, -1, 2, 0, -1, 0, 1, 1, 1, -1, 0, 0, 0, 0), (0, 1, 0, -2, 1, 0, -2, 0, 1, 1, -2, -2, 1, -1, -1, 1))

F = np.float32
# In single precision, as LibRaw's: the last digit decides now and then which direction a pixel is taken from
_t = np.arange(0x10000, dtype=F) / F(65535)
# the power in double precision: on Linux, NumPy's own single one is less exact on processors with AVX-512
CUBE_ROOT = np.where(_t > F(0.008856), np.power(_t, float(F(1) / F(3)), dtype=float).astype(F), F(7.787) * _t + F(16) / F(116))


# LibRaw's builds for ARM processors, so for every new Mac, round once where a product is added, those for others round twice
MATH = {"contract"} if platform.machine().lower() in ("arm64", "aarch64") else set()


def _is_pattern(cfa: np.ndarray) -> bool:
    return [int((cfa == c).sum()) for c in range(3)] == [8, 20, 8]


def _hexagons(cfa: np.ndarray) -> tuple[np.ndarray, int, int]:
    """(row and column steps from each kind of pixel to the hexagon of the other kind around it, row and column of the lone green pixel)."""
    if not _is_pattern(cfa):
        raise ValueError("not an X-Trans pattern")
    hexes = np.zeros((3, 3, 8, 2), np.int64)
    lone = None
    for row in range(3):
        for col in range(3):
            ng = 0
            for d in range(0, 10, 2):
                g = int(cfa[row, col] == 1)
                ng = 0 if cfa[(row + ORTH[d]) % 6, (col + ORTH[d + 2]) % 6] == 1 else ng + 1
                if ng == 4:
                    lone = row, col
                if ng == g + 1:
                    for c in range(8):
                        a, b = PATTERNS[g][c * 2], PATTERNS[g][c * 2 + 1]
                        hexes[row, col, c ^ (g * 2 & d)] = ORTH[d] * a + ORTH[d + 1] * b, ORTH[d + 2] * a + ORTH[d + 3] * b
    if lone is None:
        raise ValueError("not an X-Trans pattern")
    return hexes, *lone


@njit(cache=True, nogil=True)
def _scale(raw, cfa, black, mul, out, r0, r1):
    """Sensor values → 0..65535 with the black level taken off and the white balance applied."""
    for y in range(r0, r1):
        for x in range(raw.shape[1]):
            c = cfa[y % 6, x % 6]
            v = np.float32(np.int32(raw[y, x]) - black) * mul[c]
            out[y, x] = min(max(np.int32(v), 0), 65535)


@njit(inline="always")
def _clip(v):
    return min(max(v, 0), 65535)


@njit(inline="always")
def _limit(v, a, b):
    return max(a, min(v, b))


@njit(inline="always")
def _div(a, b):
    """As in C: towards 0."""
    q = abs(a) // b
    return q if a >= 0 else -q


@njit(cache=True, nogil=True, fastmath=MATH)
def _tile(m, cfa, hexes, sgrow, sgcol, xyz_cam, cube_root, top, left, T, margin, out):
    h, w = m.shape
    bottom, right = min(top + T, h - EDGE), min(left + T, w - EDGE)
    H, W = bottom - top, right - left
    rgb = np.zeros((8, T * T, 3), np.uint16)
    lo, hi = np.zeros((T, T), np.int32), np.zeros((T, T), np.int32)
    color = np.zeros((3, 6), np.int64)
    diff = np.zeros(6, np.float32)
    flat = np.empty((3, 3, 8), np.int64)
    for a in range(3):
        for b in range(3):
            for c in range(8):
                flat[a, b, c] = hexes[a, b, c, 0] * T + hexes[a, b, c, 1]

    # what is known, and green in four directions, within the range of the green hexagon around
    for y in range(top, bottom):
        for x in range(left, right):
            p = (y - top) * T + x - left
            f = cfa[y % 6, x % 6]
            v = m[y, x]
            for d in range(4):
                rgb[d, p, f] = v
            if f == 1:
                continue
            hx = hexes[y % 3, x % 3]
            a = b = np.int64(m[y + hx[0, 0], x + hx[0, 1]])
            for c in range(1, 6):
                n = np.int64(m[y + hx[c, 0], x + hx[c, 1]])
                a, b = min(a, n), max(b, n)
            lo[y - top, x - left], hi[y - top, x - left] = a, b
            v0 = np.int64(v)
            g0 = (174 * (np.int64(m[y + hx[1, 0], x + hx[1, 1]]) + np.int64(m[y + hx[0, 0], x + hx[0, 1]]))
                  - 46 * (np.int64(m[y + 2 * hx[1, 0], x + 2 * hx[1, 1]]) + np.int64(m[y + 2 * hx[0, 0], x + 2 * hx[0, 1]])))
            g1 = (223 * np.int64(m[y + hx[3, 0], x + hx[3, 1]]) + 33 * np.int64(m[y + hx[2, 0], x + hx[2, 1]])
                  + 92 * (v0 - np.int64(m[y - hx[2, 0], x - hx[2, 1]])))
            flip = 1 if (y - sgrow) % 3 == 0 else 0
            rgb[flip, p, 1] = _limit(g0 >> 8, a, b)
            rgb[1 ^ flip, p, 1] = _limit(g1 >> 8, a, b)
            for c in range(2):
                dy, dx = hx[4 + c, 0], hx[4 + c, 1]
                g = (164 * np.int64(m[y + dy, x + dx]) + 92 * np.int64(m[y - 2 * dy, x - 2 * dx])
                     + 33 * (2 * v0 - np.int64(m[y + 3 * dy, x + 3 * dx]) - np.int64(m[y - 3 * dy, x - 3 * dx])))
                rgb[(2 + c) ^ flip, p, 1] = _limit(g >> 8, a, b)

    for step in range(3):
        base = 4 if step else 0
        if step == 1:
            rgb[4:] = rgb[:4]
        if step:  # green again, from the closer pixels' own colours
            for y in range(top + 2, bottom - 2):
                flip = 1 if (y - sgrow) % 3 == 0 else 0
                for x in range(left + 2, right - 2):
                    f = cfa[y % 6, x % 6]
                    if f == 1:
                        continue
                    p = (y - top) * T + x - left
                    a, b = lo[y - top, x - left], hi[y - top, x - left]
                    for d in range(3, 6):
                        r = rgb[base + ((d - 2) ^ flip)]
                        k = flat[y % 3, x % 3, d]
                        val = (np.int64(r[p - 2 * k, 1]) + 2 * np.int64(r[p + k, 1]) - np.int64(r[p - 2 * k, f])
                               - 2 * np.int64(r[p + k, f]) + 3 * np.int64(r[p, f]))
                        r[p, 1] = _limit(val // 3, a, b)

        # red and blue for lone green pixels
        for y in range((top - sgrow + 4) // 3 * 3 + sgrow, bottom - 2, 3):
            for x in range((left - sgcol + 4) // 3 * 3 + sgcol, right - 2, 3):
                p = (y - top) * T + x - left
                k = cfa[y % 6, (x + 1) % 6]
                j = 0  # direction
                for d in range(6):
                    i = T if d & 1 else 1
                    r = rgb[base + j]
                    diff[d] = 0
                    for c in range(2):
                        q = i << c
                        g = 2 * np.int64(r[p, 1]) - np.int64(r[p + q, 1]) - np.int64(r[p - q, 1])
                        color[k, d] = g + np.int64(r[p + q, k]) + np.int64(r[p - q, k])
                        if d > 1:
                            s = np.int64(r[p + q, 1]) - np.int64(r[p - q, 1]) - np.int64(r[p + q, k]) + np.int64(r[p - q, k])
                            diff[d] += np.float32(s * s + g * g)
                        k = 2 - k
                    k = 2 - k
                    if d > 1 and d & 1 and diff[d - 1] < diff[d]:
                        color[0, d], color[2, d] = color[0, d - 1], color[2, d - 1]
                    if d < 2 or d & 1:
                        r[p, 0] = _clip(color[0, d] // 2)
                        r[p, 2] = _clip(color[2, d] // 2)
                        j += 1

        # red for blue pixels and the other way round
        for y in range(top + 3, bottom - 3):
            upright = (y - sgrow) % 3 != 0
            c, k = (T, 3) if upright else (1, 3 * T)
            for x in range(left + 3, right - 3):
                f = 2 - cfa[y % 6, x % 6]
                if f == 1:
                    continue
                p = (y - top) * T + x - left
                for d in range(4):
                    r = rgb[base + d]
                    g = np.int64(r[p, 1])
                    i = c
                    if d < 2 and (d & 1) == (0 if upright else 1):
                        near = abs(g - np.int64(r[p + c, 1])) + abs(g - np.int64(r[p - c, 1]))
                        far = abs(g - np.int64(r[p + k, 1])) + abs(g - np.int64(r[p - k, 1]))
                        if near >= 2 * far:
                            i = k
                    r[p, f] = _clip((np.int64(r[p + i, f]) + np.int64(r[p - i, f]) + 2 * g - np.int64(r[p + i, 1]) - np.int64(r[p - i, 1])) // 2)

        # red and blue for the green pixels in blocks of 2 × 2
        for y in range(top + 2, bottom - 2):
            if (y - sgrow) % 3 == 0:
                continue
            for x in range(left + 2, right - 2):
                if (x - sgcol) % 3 == 0:
                    continue
                p = (y - top) * T + x - left
                for d in range(4):
                    r = rgb[base + d]
                    i, k = flat[y % 3, x % 3, 2 * d], flat[y % 3, x % 3, 2 * d + 1]
                    if i + k:
                        g = 3 * np.int64(r[p, 1]) - 2 * np.int64(r[p + i, 1]) - np.int64(r[p + k, 1])
                        r[p, 0] = _clip((g + 2 * np.int64(r[p + i, 0]) + np.int64(r[p + k, 0])) // 3)
                        r[p, 2] = _clip((g + 2 * np.int64(r[p + i, 2]) + np.int64(r[p + k, 2])) // 3)
                    else:
                        g = 2 * np.int64(r[p, 1]) - np.int64(r[p + i, 1]) - np.int64(r[p + k, 1])
                        r[p, 0] = _clip((g + np.int64(r[p + i, 0]) + np.int64(r[p + k, 0])) // 2)
                        r[p, 2] = _clip((g + np.int64(r[p + i, 2]) + np.int64(r[p + k, 2])) // 2)

    # how much each candidate changes along its own direction, in CIELab
    drv = np.empty((8, T, T), np.float32)
    lab = np.empty((3, T, T), np.int32)
    steps = ((0, 1), (1, 0), (1, 1), (1, -1))
    for d in range(8):
        r = rgb[d]
        for y in range(2, H - 2):
            for x in range(2, W - 2):
                p = y * T + x
                a, b, c = np.float32(r[p, 0]), np.float32(r[p, 1]), np.float32(r[p, 2])
                half = np.float32(0.5)
                fx = cube_root[_clip(np.int32(half + xyz_cam[0, 0] * a + xyz_cam[0, 1] * b + xyz_cam[0, 2] * c))]
                fy = cube_root[_clip(np.int32(half + xyz_cam[1, 0] * a + xyz_cam[1, 1] * b + xyz_cam[1, 2] * c))]
                fz = cube_root[_clip(np.int32(half + xyz_cam[2, 0] * a + xyz_cam[2, 1] * b + xyz_cam[2, 2] * c))]
                lab[0, y, x] = np.int32(np.float32(64) * (np.float32(116) * fy - np.float32(16)))
                lab[1, y, x] = np.int32(np.float32(32000) * (fx - fy))
                lab[2, y, x] = np.int32(np.float32(12800) * (fy - fz))
        dy, dx = steps[d & 3]
        for y in range(3, H - 3):
            for x in range(3, W - 3):
                g = 2 * lab[0, y, x] - lab[0, y + dy, x + dx] - lab[0, y - dy, x - dx]
                a = 2 * lab[1, y, x] - lab[1, y + dy, x + dx] - lab[1, y - dy, x - dx] + _div(g * 500, 232)
                b = 2 * lab[2, y, x] - lab[2, y + dy, x + dx] - lab[2, y - dy, x - dx] - _div(g * 500, 580)
                ga, aa, ba = np.float64(g), np.float64(a), np.float64(b)
                drv[d, y, x] = np.float32(ga * ga + aa * aa + ba * ba)

    # where it changes little, in 3 × 3 pixels, then summed over 5 × 5
    tr = np.empty((T, T), np.float32)
    for y in range(4, H - 4):
        for x in range(4, W - 4):
            t = drv[0, y, x]
            for d in range(1, 8):
                t = min(t, drv[d, y, x])
            tr[y, x] = t * np.float32(8)
    hm = np.zeros((8, T, T), np.uint8)
    homo = np.empty((T + 4, T + 4), np.uint8)
    rows = np.empty((T + 4, T), np.uint8)
    for d in range(8):
        homo[:] = 0  # shifted by 2, so that sums may reach over the edge
        q = drv[d]
        for y in range(4, H - 4):
            for v in range(-1, 2):
                for x in range(4, W - 4):
                    t = tr[y, x]
                    homo[y + 2, x + 2] += np.uint8(q[y + v, x - 1] <= t) + np.uint8(q[y + v, x] <= t) + np.uint8(q[y + v, x + 1] <= t)
        for y in range(H + 4):
            for x in range(W):
                rows[y, x] = homo[y, x] + homo[y, x + 1] + homo[y, x + 2] + homo[y, x + 3] + homo[y, x + 4]
        for y in range(H):
            for x in range(W):
                hm[d, y, x] = rows[y, x] + rows[y + 1, x] + rows[y + 2, x] + rows[y + 3, x] + rows[y + 4, x]

    # the average of the best candidates
    y0, x0 = top + margin if top > EDGE else BORDER, left + margin if left > EDGE else BORDER
    y1 = h - BORDER if bottom == h - EDGE else bottom - margin
    x1 = w - BORDER if right == w - EDGE else right - margin
    s = np.empty(8, np.int32)
    for y in range(y0, y1):
        for x in range(x0, x1):
            p = (y - top) * T + x - left
            most = 0
            for d in range(4):
                a, b = np.int32(hm[d, y - top, x - left]), np.int32(hm[d + 4, y - top, x - left])
                s[d], s[d + 4] = (0 if a < b else a), (0 if a > b else b)
                most = max(most, a, b)
            most -= most >> 3
            r = g = b = n = 0
            for d in range(8):
                if s[d] >= most:
                    r += np.int64(rgb[d, p, 0])
                    g += np.int64(rgb[d, p, 1])
                    b += np.int64(rgb[d, p, 2])
                    n += 1
            out[y, x, 0], out[y, x, 1], out[y, x, 2] = r // n, g // n, b // n


@njit(cache=True, nogil=True)
def _border(m, cfa, out):
    """The outermost pixels: the averages of each colour in 3 × 3."""
    h, w = m.shape
    total, n = np.zeros(3, np.int64), np.zeros(3, np.int64)
    for y in range(h):
        x = 0
        while x < w:
            if x == BORDER and BORDER <= y < h - BORDER:
                x = w - BORDER
            total[:] = 0
            n[:] = 0
            for v in range(max(y - 1, 0), min(y + 2, h)):
                for u in range(max(x - 1, 0), min(x + 2, w)):
                    c = cfa[v % 6, u % 6]
                    total[c] += m[v, u]
                    n[c] += 1
            own = cfa[y % 6, x % 6]
            for c in range(3):
                out[y, x, c] = m[y, x] if c == own else (total[c] // n[c] if n[c] else 0)
            x += 1


@njit(cache=True, nogil=True, fastmath=MATH)
def _to_srgb(rgb, m):
    """Camera RGB → linear sRGB in place, cut to whole numbers as LibRaw does."""
    for y in range(rgb.shape[0]):
        for x in range(rgb.shape[1]):
            r, g, b = np.float32(rgb[y, x, 0]), np.float32(rgb[y, x, 1]), np.float32(rgb[y, x, 2])
            for c in range(3):
                rgb[y, x, c] = _clip(np.int32(m[c, 0] * r + m[c, 1] * g + m[c, 2] * b))


@njit(cache=True, nogil=True)
def _half(rgb, out, r0, r1):
    """The averages of 2 × 2 pixels.  With an odd size the last row or column counts twice."""
    h, w, _ = rgb.shape
    for y in range(r0, r1):
        a, b = 2 * y, min(2 * y + 1, h - 1)
        for x in range(out.shape[1]):
            u, v = 2 * x, min(2 * x + 1, w - 1)
            for c in range(3):
                out[y, x, c] = np.float32(np.int32(rgb[a, u, c]) + np.int32(rgb[a, v, c]) + np.int32(rgb[b, u, c]) + np.int32(rgb[b, v, c])) * np.float32(0.25)


def _xyz_matrix(camera_to_srgb: np.ndarray) -> np.ndarray:
    """Camera RGB → XYZ, white at 1.  Added up in single precision, see CUBE_ROOT."""
    m = np.asarray(camera_to_srgb, F).astype(float)
    out = np.zeros((3, 3), F)
    for k in range(3):
        out += (SRGB_TO_XYZ[:, k, None] * m[k] / np.asarray(D65)[:, None]).astype(F)
    return out


def scale(raw: np.ndarray, cfa: np.ndarray, black: int, mul) -> np.ndarray:
    out = np.empty(raw.shape, np.uint16)
    mul = np.asarray(mul, np.float32)
    parallel.strips(lambda s: _scale(raw, cfa, black, mul, out, s.start, s.stop), raw.shape[0], raw.size)
    return out


def demosaic(mosaic: np.ndarray, cfa: np.ndarray, camera_to_srgb: np.ndarray, tile: int = TILE, margin: int = MARGIN) -> np.ndarray:
    """``mosaic``: white-balanced, 0..65535.  ``cfa``: 6 × 6 of 0, 1, 2 for red, green, blue.  Returns uint16 RGB."""
    h, w = mosaic.shape
    if min(h, w) < MIN_SIDE:
        raise ValueError("picture too small")
    cfa = np.ascontiguousarray(cfa, np.int64)
    hexes, sgrow, sgcol = _hexagons(cfa)
    xyz = _xyz_matrix(camera_to_srgb)
    out = np.empty((h, w, 3), np.uint16)
    step = tile - 2 * margin
    corners = [(y, x) for y in range(EDGE, h - EDGE - 2 * margin, step) for x in range(EDGE, w - EDGE - 2 * margin, step)]
    parallel.each(lambda c: _tile(mosaic, cfa, hexes, sgrow, sgcol, xyz, CUBE_ROOT, c[0], c[1], tile, margin, out), corners)
    _border(mosaic, cfa, out)
    return out


def camera_matrix(raw) -> np.ndarray | None:
    """Camera RGB → linear sRGB as LibRaw has it: a DNG's own, or from its table of cameras.  ``None`` if there is neither."""
    own = np.asarray(raw.color_matrix, float)[:3, :3]
    if own[0, 0] > 0.125:
        return own
    m = np.asarray(raw.rgb_xyz_matrix, float)[:3] @ SRGB_TO_XYZ
    if not np.isfinite(m).all() or (np.abs(m.sum(axis=1)) < 1e-5).any():
        return None
    return np.linalg.inv(m / m.sum(axis=1, keepdims=True))


def decode(raw, wb, to_srgb: bool, half_size: bool, turns: int, path=None) -> np.ndarray | None:
    """As ``postprocess`` of rawpy's ``raw``, float32 with 65535 = white; ``None`` if this RAW isn't of a kind known here.

    ``to_srgb``: linear sRGB, white where the first channel clips; otherwise camera RGB with nothing clipped.
    ``turns``: quarter turns, as for ``np.rot90``.  ``path``: the file, for the pattern in a RAF.
    """
    sensor = raw.raw_image_visible
    cfa = np.asarray(raw.raw_colors_visible[:6, :6]).astype(np.int64)
    cfa[cfa == 3] = 1  # a second green
    if path is not None and not _is_pattern(cfa):  # LibRaw 0.22 decodes RAFs with a crop from the camera rightly, but tells nonsense here
        found = xtrans_pattern(path, raw.sizes.top_margin, raw.sizes.left_margin)
        cfa = cfa if found is None else found.astype(np.int64)
    black = {int(b) for b in raw.black_level_per_channel}
    camera_to_srgb = camera_matrix(raw)
    if camera_to_srgb is None or sensor.ndim != 2 or sensor.dtype != np.uint16 or min(sensor.shape) < MIN_SIDE or cfa.shape != (6, 6) or len(black) != 1:
        return None
    level = black.pop()
    mul = np.asarray(wb, float)
    mul = mul[:3] / (mul.min() if to_srgb else mul.max()) * 65535.0 / (raw.white_level - level)
    try:
        rgb = demosaic(scale(sensor, cfa, level, mul), cfa, camera_to_srgb)
    except ValueError:  # not the usual pattern
        return None
    if to_srgb:
        m = np.asarray(camera_to_srgb, F)
        parallel.strips(lambda s: _to_srgb(rgb[s], m), rgb.shape[0], rgb.size)
    rgb = np.rot90(rgb, turns)
    h, w, _ = rgb.shape
    if half_size:
        out = np.empty(((h + 1) // 2, (w + 1) // 2, 3), F)
        parallel.strips(lambda s: _half(rgb, out, s.start, s.stop), out.shape[0], rgb.size)
    else:
        out = np.empty((h, w, 3), F)

        def copy(s):
            out[s] = rgb[s]

        parallel.strips(copy, h, rgb.size)
    return out
