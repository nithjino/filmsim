"""TIFFs in LogLuv, a format for pictures with a large range of brightness, which Greg Ward made for SGI.

Brightness is a logarithm, and colour a place in the CIE u'v' diagram: two numbers of 8 bits in the kind with
32 bits per pixel, and the number of a small square in the one with 24.  The squares are numbered row by row.
How many squares a row has, and where it begins, is from libtiff's ``uvcode.h``, whose notice is:

Copyright (c) 1988-1997 Sam Leffler
Copyright (c) 1991-1997 Silicon Graphics, Inc.

Permission to use, copy, modify, distribute, and sell this software and its documentation for any purpose is hereby
granted without fee, provided that (i) the above copyright notices and this permission notice appear in all copies of
the software and related documentation, and (ii) the names of Sam Leffler and Silicon Graphics may not be used in any
advertising or publicity relating to the software without the specific, prior written permission of Sam Leffler and
Silicon Graphics.

THE SOFTWARE IS PROVIDED "AS-IS" AND WITHOUT WARRANTY OF ANY KIND, EXPRESS, IMPLIED OR OTHERWISE, INCLUDING WITHOUT
LIMITATION, ANY WARRANTY OF MERCHANTABILITY OR FITNESS FOR A PARTICULAR PURPOSE.
"""

from __future__ import annotations

import numpy as np

from .. import parallel

SGILOG, SGILOG24 = 34676, 34677  # the TIFF tag's numbers for the two ways of packing
SQUARE, FIRST_V = 0.0035, 0.01694
ROW_U = np.array([  # where each row begins, in millionths
    247663, 243779, 241684, 237874, 235906, 232153, 228352, 226259, 222371, 220410, 214710, 212714, 210721, 204976, 202986, 199245, 195525, 193560,
    189878, 186216, 186216, 182592, 179003, 175466, 172001, 172001, 168612, 168612, 163575, 158642, 158642, 158642, 153815, 153815, 149097, 149097,
    142746, 142746, 142746, 138270, 138270, 138270, 132166, 132166, 126204, 126204, 126204, 120381, 120381, 120381, 120381, 112962, 112962, 112962,
    107450, 107450, 107450, 107450, 100343, 100343, 100343, 95126, 95126, 95126, 95126, 88276, 88276, 88276, 88276, 81523, 81523, 81523, 81523, 74861,
    74861, 74861, 74861, 68290, 68290, 68290, 68290, 63573, 63573, 63573, 63573, 57219, 57219, 57219, 57219, 50985, 50985, 50985, 50985, 50985, 44859,
    44859, 44859, 44859, 40571, 40571, 40571, 40571, 36339, 36339, 36339, 36339, 32139, 32139, 32139, 32139, 27947, 27947, 27947, 23739, 23739, 23739,
    23739, 19504, 19504, 19504, 16976, 16976, 16976, 16976, 12639, 12639, 12639, 9991, 9991, 9991, 9016, 9016, 9016, 6217, 6217, 5097, 5097, 5097,
    3909, 3909, 2340, 2389, 1068, 1653, 717, 1614, 270, 484, 1103, 1242, 1188, 1011, 709, 301, 2416, 3251, 3246, 4141, 5963, 8839, 10490, 16994,
    23659,
]) / 1e6
ROW_N = np.array([  # its squares
    4, 6, 7, 9, 10, 12, 14, 15, 17, 18, 21, 22, 23, 26, 27, 29, 31, 32, 34, 36, 36, 38, 40, 42, 44, 44, 46, 46, 49, 52, 52, 52, 55, 55, 58, 58, 62,
    62, 62, 65, 65, 65, 69, 69, 73, 73, 73, 77, 77, 77, 77, 82, 82, 82, 86, 86, 86, 86, 91, 91, 91, 95, 95, 95, 95, 100, 100, 100, 100, 105, 105, 105,
    105, 110, 110, 110, 110, 115, 115, 115, 115, 119, 119, 119, 119, 124, 124, 124, 124, 129, 129, 129, 129, 129, 134, 134, 134, 134, 138, 138, 138,
    138, 142, 142, 142, 142, 146, 146, 146, 146, 150, 150, 150, 154, 154, 154, 154, 158, 158, 158, 161, 161, 161, 161, 165, 165, 165, 168, 168, 168,
    170, 170, 170, 173, 173, 175, 175, 175, 177, 177, 177, 170, 164, 157, 150, 143, 136, 129, 123, 115, 109, 103, 97, 89, 82, 76, 69, 62, 55, 47, 40,
    31, 21,
])
# XYZ with equal parts as white → linear RGB with sRGB's primaries, as in libtiff
TO_RGB = np.array([[2.690, -1.276, -0.414], [-1.022, 1.978, 0.044], [0.061, -0.224, 1.163]])


@parallel.njit()
def _unpack(data, h, w, planes):
    """Row by row, the highest byte of all pixels first: a count from 128 repeats the byte after it, a lower one is followed by that many bytes."""
    out = np.zeros((h, w), np.uint32)
    at, end = 0, len(data)
    for y in range(h):
        for p in range(planes - 1, -1, -1):
            x = 0
            while x < w and at < end:
                n = int(data[at])
                at += 1
                repeat = n >= 128
                if repeat:
                    n -= 126
                for _ in range(n):
                    if x < w and at < end:
                        out[y, x] |= np.uint32(data[at]) << np.uint32(8 * p)
                        x += 1
                    if not repeat:
                        at += 1
                if repeat:
                    at += 1
            if x < w:
                raise ValueError("the picture's data ends too early")
    return out


def _light(log: np.ndarray, steps: int, zero: int) -> np.ndarray:
    return np.where(log > 0, np.exp2((log + 0.5) / steps - zero), 0.0)


def decode(data: bytes, h: int, w: int, packing: int, grey: bool) -> np.ndarray:
    """A strip or tile of ``h`` × ``w`` pixels as linear light, h × w × 3, or × 1 if ``grey``."""
    raw = np.frombuffer(data, np.uint8)
    if packing == SGILOG24:
        if len(raw) < 3 * h * w:
            raise ValueError("the picture's data ends too early")
        b = raw[: 3 * h * w].reshape(h, w, 3).astype(np.int64)
        p = b[..., 0] << 16 | b[..., 1] << 8 | b[..., 2]
        y, square = _light(p >> 14 & 0x3FF, 64, 12), p & 0x3FFF
        first = np.cumsum(ROW_N) - ROW_N
        row = np.searchsorted(first, square, "right") - 1
        known = square < ROW_N.sum()
        u = np.where(known, ROW_U[row] + (square - first[row] + 0.5) * SQUARE, 4 / 19)  # else white
        v = np.where(known, FIRST_V + (row + 0.5) * SQUARE, 9 / 19)
    else:
        p = _unpack(raw, h, w, 2 if grey else 4).astype(np.int64)
        log = p if grey else p >> 16
        y = _light(log & 0x7FFF, 256, 64) * np.where(log & 0x8000, -1, 1)
        u, v = (((p >> s & 0xFF) + 0.5) / 410 for s in (8, 0))
    if grey:
        return y[..., None].astype(np.float32)
    xyz = np.stack([9 * u / (4 * v), np.ones_like(u), (12 - 3 * u - 20 * v) / (4 * v)], axis=-1) * y[..., None]
    return np.maximum(xyz @ TO_RGB.T, 0.0).astype(np.float32)


def read(page) -> np.ndarray:
    """All of a page of ``tifffile``."""
    grey = page.photometric == 32844
    h, w = page.imagelength, page.imagewidth
    ph, pw = (page.tilelength, page.tilewidth) if page.is_tiled else (min(page.rowsperstrip, h), w)
    out = np.empty((h, w, 1 if grey else 3), np.float32)
    file = page.parent.filehandle
    corners = ((y, x) for y in range(0, h, ph) for x in range(0, w, pw))
    for (y, x), start, size in zip(corners, page.dataoffsets, page.databytecounts, strict=False):
        file.seek(start)
        rows = ph if page.is_tiled else min(ph, h - y)
        out[y : y + ph, x : x + pw] = decode(file.read(size), rows, pw, page.compression, grey)[: h - y, : w - x]
    return out
