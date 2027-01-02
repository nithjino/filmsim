"""Write display-referred renders to PNG, JPEG or TIFF."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np

from .. import fast, parallel, settings
from .colourspace import from_srgb, icc_profile

PNG_PIECE = 1 << 20  # bytes that one thread packs.  Fixed, so that the file doesn't depend on the number of threads
EXPORT_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".tif": "TIFF", ".tiff": "TIFF"}


class ExportError(Exception):
    pass


def _codes(rgb: np.ndarray, colourspace: str, kind: type) -> np.ndarray:
    """sRGB 0..1 → whole numbers in ``colourspace``, strip by strip.  Anything outside 0..1 is cut, and what is not a number is black."""
    rgb = np.asarray(rgb, np.float32)
    out = np.empty(rgb.shape, kind)
    top = np.float32(np.iinfo(kind).max)

    def part(s):
        a = np.ascontiguousarray(rgb[s])
        if colourspace != "sRGB":
            a = from_srgb(np.clip(np.nan_to_num(a), 0.0, 1.0), colourspace)
        fast.to_codes(a.reshape(-1), top, out[s].reshape(-1))

    parallel.strips(part, len(rgb), rgb.size)
    return out


def _png(px: np.ndarray, level: int, icc: bytes) -> list[bytes]:
    """A PNG file of H×W×3 bytes, in parts.  Pillow packs on one thread, which can take longer than the render.

    The pieces are packed side by side.  Each may refer to the 32 KB before it, so the file is hardly larger for it.
    """
    h, w, _ = px.shape
    flat = px.reshape(h, -1)
    rows = np.empty((h, w * 3 + 1), np.uint8)
    parallel.strips(lambda s: fast.png_rows(flat, s.start, rows[s]), h, px.size)
    data = memoryview(rows).cast("B")

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(body, zlib.crc32(kind)))

    def pack(at: int) -> bytes:
        end = at + PNG_PIECE
        z = zlib.compressobj(level, zlib.DEFLATED, -15, zdict=data[max(at - 32768, 0) : at])
        body = z.compress(data[at:end]) + z.flush(zlib.Z_SYNC_FLUSH if end < len(data) else zlib.Z_FINISH)
        return chunk(b"IDAT", (b"" if at else b"\x78\x9c") + body)

    return [b"\x89PNG\r\n\x1a\n", chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)), chunk(b"iCCP", b"ICC Profile\0\0" + zlib.compress(icc)),
            *parallel.each(pack, range(0, len(data), PNG_PIECE)), chunk(b"IDAT", struct.pack(">I", zlib.adler32(data))), chunk(b"IEND", b"")]


def save_image(path: str | Path, rgb: np.ndarray, colourspace: str = "sRGB") -> Path:
    """Save sRGB-encoded float RGB in [0, 1], converted to ``colourspace``.

    The matching ICC profile is embedded.

    PNG is 8-bit and lossless.  JPEG uses 4:4:4 chroma (no subsampling), so
    fine grain survives.  TIFF is 16-bit.  JPEG quality and PNG compression come from the preferences.
    """
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in EXPORT_FORMATS:
        raise ExportError(f"unsupported export format {ext!r}: use .png, .jpg or .tif")
    icc = icc_profile(colourspace)
    try:
        if EXPORT_FORMATS[ext] == "TIFF":
            import tifffile

            tifffile.imwrite(str(p), _codes(rgb, colourspace, np.uint16), photometric="rgb", iccprofile=icc)
            return p
        px = _codes(rgb, colourspace, np.uint8)
        if EXPORT_FORMATS[ext] == "PNG":
            parts = _png(px, settings.export().png_compression, icc)
            with p.open("wb") as f:
                f.writelines(parts)
            return p
        from PIL import Image

        Image.fromarray(px, "RGB").save(p, "JPEG", quality=settings.export().jpeg_quality, subsampling=0, icc_profile=icc)  # optimize=True fails on grainy images
    except OSError as e:
        raise ExportError(f"cannot write {p.name}: {e}") from e
    return p
