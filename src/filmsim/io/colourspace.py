"""Output colour spaces: conversion from the renderers' sRGB, and ICC profiles.

Renders are display-referred sRGB.  Export converts them to the chosen space
and embeds a matching ICC v2 matrix profile, generated here from the published
primaries and transfer curves, so no profile files are bundled.  Profiles of
that kind in photos are read here too (``read_profile``).
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from functools import cache

import numpy as np

D65 = (0.3127, 0.3290)
D50 = (0.3457, 0.3585)
PCS_D50 = np.array([0.9642, 1.0, 0.8249])
BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])

# name: (primaries, white, transfer curve)
SPACES = {
    "sRGB": (((0.64, 0.33), (0.30, 0.60), (0.15, 0.06)), D65, "srgb"),
    "Display P3": (((0.680, 0.320), (0.265, 0.690), (0.150, 0.060)), D65, "srgb"),
    "Adobe RGB": (((0.64, 0.33), (0.21, 0.71), (0.15, 0.06)), D65, 563 / 256),
    "Rec.2020": (((0.708, 0.292), (0.170, 0.797), (0.131, 0.046)), D65, "bt2020"),
    "ProPhoto RGB": (((0.7347, 0.2653), (0.1596, 0.8404), (0.0366, 0.0001)), D50, 1.8),
}
_A, _B = 1.09929682680944, 0.018053968510807


def _xyz(xy) -> np.ndarray:
    x, y = xy
    return np.array([x / y, 1.0, (1 - x - y) / y])


def _adapt(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    return np.linalg.inv(BRADFORD) @ np.diag((BRADFORD @ dst) / (BRADFORD @ src)) @ BRADFORD


@cache
def to_pcs(name: str) -> np.ndarray:
    """Linear RGB of the space → XYZ, adapted to D50."""
    prim, white, _ = SPACES[name]
    p = np.stack([_xyz(c) for c in prim], axis=1)
    w = _xyz(white)
    return _adapt(w, PCS_D50) @ (p * np.linalg.solve(p, w)[None, :])


def encode(v: np.ndarray, name: str) -> np.ndarray:
    v = np.clip(v, 0.0, 1.0)
    trc = SPACES[name][2]
    if trc == "srgb":
        return np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)
    if trc == "bt2020":
        return np.where(v < _B, 4.5 * v, _A * v**0.45 - (_A - 1))
    return v ** (1.0 / trc)


def decode(e: np.ndarray, name: str) -> np.ndarray:
    e = np.clip(e, 0.0, 1.0)
    trc = SPACES[name][2]
    if trc == "srgb":
        return np.where(e <= 0.04045, e / 12.92, ((e + 0.055) / 1.055) ** 2.4)
    if trc == "bt2020":
        return np.where(e < 4.5 * _B, e / 4.5, ((e + _A - 1) / _A) ** (1 / 0.45))
    return e**trc


def from_srgb(rgb: np.ndarray, name: str) -> np.ndarray:
    """sRGB-encoded RGB → RGB encoded in ``name`` (same colours, new numbers)."""
    if name == "sRGB":
        return rgb
    m = (np.linalg.inv(to_pcs(name)) @ to_pcs("sRGB")).astype(np.float32)
    return encode(decode(rgb, "sRGB") @ m.T, name).astype(np.float32)


@cache
def icc_profile(name: str) -> bytes:
    """A minimal ICC v2.1 display profile (matrix + tone curves)."""

    def s15(v) -> bytes:
        return b"".join(struct.pack(">i", round(float(x) * 65536)) for x in v)

    trc = SPACES[name][2]
    if isinstance(trc, float):
        curve = b"curv\0\0\0\0" + struct.pack(">IH", 1, round(trc * 256))
    else:
        table = np.round(decode(np.linspace(0, 1, 4096), name) * 65535).astype(">u2")
        curve = b"curv\0\0\0\0" + struct.pack(">I", table.size) + table.tobytes()
    text = f"filmsim {name}".encode("ascii") + b"\0"
    desc = b"desc\0\0\0\0" + struct.pack(">I", len(text)) + text + bytes(4 + 4 + 2 + 1 + 67)
    m = to_pcs(name)
    tags = [
        (b"desc", desc),
        (b"cprt", b"text\0\0\0\0No copyright, use freely\0"),
        (b"wtpt", b"XYZ \0\0\0\0" + s15(PCS_D50)),
        *((k, b"XYZ \0\0\0\0" + s15(m[:, i])) for i, k in enumerate((b"rXYZ", b"gXYZ", b"bXYZ"))),
        *((k, curve) for k in (b"rTRC", b"gTRC", b"bTRC")),
    ]
    pos = 128 + 4 + 12 * len(tags)
    table, body, seen = b"", b"", {}
    for sig, data in tags:
        if data not in seen:
            seen[data] = pos + len(body)
            body += data + bytes(-len(data) % 4)
        table += sig + struct.pack(">II", seen[data], len(data))
    head = struct.pack(">I4sI4s4s4s", pos + len(body), b"\0\0\0\0", 0x02100000, b"mntr", b"RGB ", b"XYZ ")
    head += struct.pack(">6H", 2026, 1, 1, 0, 0, 0) + b"acsp" + bytes(4 + 4 + 4 + 4 + 8 + 4) + s15(PCS_D50)
    head += bytes(128 - len(head))
    return head + struct.pack(">I", len(tags)) + table + body


def _tone_curve(tag: bytes) -> Callable[[np.ndarray], np.ndarray]:
    """An ICC ``curv`` or ``para`` tag: encoded value → light, both 0 to 1."""
    if tag[:4] == b"curv":
        n = struct.unpack(">I", tag[8:12])[0]
        if n > 1:
            table = np.frombuffer(tag, ">u2", n, 12) / 65535.0
            return lambda v: np.interp(v, np.linspace(0.0, 1.0, n), table)
        g = struct.unpack(">H", tag[12:14])[0] / 256 if n else 1.0
        return lambda v: np.maximum(v, 0.0) ** g
    if tag[:4] != b"para":
        raise ValueError("unknown tone curve")
    kind = struct.unpack(">H", tag[8:10])[0]
    p = np.frombuffer(tag, ">i4", (1, 3, 4, 5, 7)[kind], 12) / 65536.0
    g, a, b, c, d, e, f = [*p, *[0.0] * (7 - len(p))]
    if kind == 0:
        a = 1.0
    elif kind in (1, 2):  # below where a·v + b reaches 0: the offset alone
        c, d, e, f = 0.0, -b / a, c, c
    return lambda v: np.where(v >= d, np.maximum(a * v + b, 0.0) ** g + e, c * v + f)


def read_profile(icc: bytes) -> tuple[list[Callable[[np.ndarray], np.ndarray]], np.ndarray] | None:
    """(tone curve of each channel, matrix from their light to linear sRGB) of an ICC profile for RGB or grey.

    None for a profile of another kind, which describes its colours with a table.
    """
    try:
        tags = {}
        for i in range(struct.unpack(">I", icc[128:132])[0]):
            sig, start, size = struct.unpack(">4sII", icc[132 + 12 * i : 144 + 12 * i])
            tags[sig] = icc[start : start + size]
        if icc[20:24] != b"XYZ ":
            return None
        if icc[16:20] == b"GRAY":
            return [_tone_curve(tags[b"kTRC"])], np.eye(3)
        curves = [_tone_curve(tags[k]) for k in (b"rTRC", b"gTRC", b"bTRC")]
        m = np.stack([np.frombuffer(tags[k], ">i4", 3, 8) / 65536.0 for k in (b"rXYZ", b"gXYZ", b"bXYZ")], axis=1)
    except (KeyError, ValueError, IndexError, struct.error, ZeroDivisionError):
        return None
    return curves, np.linalg.inv(to_pcs("sRGB")) @ m
