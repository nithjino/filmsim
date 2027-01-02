"""Image loading: RAW → linear float32 (§5.4 step 1), or TIFF/PNG.

RAWs decode at half size (LibRaw bins 2×2 photosites: fast, and no demosaic
artefacts) when the render needs no more than half the sensor's resolution,
and at full size (demosaiced) otherwise.  X-Trans is always demosaiced, in
three passes, and averaged 2×2 for half size (see ``_decode``).  ``LinearImage.scale`` records which.

Decoding is slow and doesn't depend on the settings, so it is separate from
them: ``open_source`` decodes, and ``Source.develop`` applies the white-balance
filter and the highlight reconstruction to a decode it keeps.
"""

from __future__ import annotations

import io
import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from numba import prange

from .. import fast, parallel, settings
from ..render.interface import LinearImage
from ..sim.white_balance import NEUTRAL_K, WhiteBalance, light_gains, neutral_gains
from . import logluv, xtrans
from .colourspace import PCS_D50, encode, read_profile, to_pcs
from .raf import lens_distortion, sensor_width

RAW_EXTS = {".arw", ".cr2", ".cr3", ".nef", ".nrw", ".raf", ".orf", ".rw2", ".pef", ".dng", ".srw", ".3fr", ".iiq", ".x3f", ".erf", ".kdc", ".mrw", ".raw", ".rwl"}
RASTER_EXTS = {".tif", ".tiff", ".png", ".jpg", ".jpeg"}


SRGB_TO_XYZ = xtrans.SRGB_TO_XYZ


PICK_RADIUS = 0.003  # half the size of the picked spot, in long edges
TOO_BRIGHT = "That spot is overexposed, please pick a darker one"
TOO_DARK = "That spot is too dark, please pick a brighter one"


class ImageLoadError(Exception):
    pass


class PickError(Exception):
    pass


def srgb_to_linear(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v)
    out = np.empty(v.shape, np.float32)

    def part(s):
        out[s] = np.where(v[s] <= 0.04045, v[s] / 12.92, ((v[s] + 0.055) / 1.055) ** 2.4)

    if v.ndim < 2:
        part(...)
    else:
        parallel.strips(part, v.shape[0], v.size)
    return out


def linear_to_srgb(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v)
    if v.ndim < 2 or v.size < parallel.SMALL:
        return _encode(v)
    out = np.empty(v.shape, np.float32)

    def part(s):
        out[s] = _encode(v[s])

    parallel.strips(part, v.shape[0], v.size)
    return out


def _encode(v: np.ndarray) -> np.ndarray:
    if v.dtype == np.float32 and v.ndim:
        out = np.empty(v.shape, np.float32)
        fast.srgb(np.ascontiguousarray(v).reshape(-1), out.reshape(-1))
        return out
    v = np.clip(v, 0.0, 1.0)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055).astype(np.float32)


HALF_SIZE_MAX_SCALE = 0.5


def needs_full_size(scale: float) -> bool:
    """True if a render at ``scale`` of the full RAW needs a full-size decode."""
    return scale > HALF_SIZE_MAX_SCALE + 1e-9


def load_image(
    path: str | Path,
    white_balance: str | WhiteBalance = "none",
    custom_wb: tuple[float, float, float] | None = None,
    half_size: bool = True,
    highlights: str = "none",
    with_reference: bool = True,
) -> LinearImage:
    """``highlights``: clipped-highlight reconstruction (``sim/highlights.py``).

    ``with_reference`` also keeps the plain decode (for the before view) when
    the white balance or the highlights differ from it; for RAWs that is a
    second decode.
    """
    wb = white_balance if isinstance(white_balance, WhiteBalance) else WhiteBalance(white_balance, custom_wb)
    return open_source(path, half_size).develop(wb, highlights, with_reference)


def open_source(path: str | Path, half_size: bool = True) -> Source:
    p = Path(path)
    if not p.is_file():
        raise ImageLoadError(f"file not found: {p}")
    ext = p.suffix.lower()
    if ext in RAW_EXTS:
        return RawSource(p, half_size)
    if ext in RASTER_EXTS:
        return _open_raster(p)
    raise ImageLoadError(f"unsupported file type {ext!r}")


def _spot(shape: tuple[int, ...], x: float, y: float) -> tuple[slice, slice]:
    """The pixels around (x, y), given as fractions of the frame."""
    h, w = shape[:2]
    r = max(1, round(max(h, w) * PICK_RADIUS))
    cx, cy = min(max(int(x * w), 0), w - 1), min(max(int(y * h), 0), h - 1)
    return np.s_[max(cy - r, 0) : cy + r + 1, max(cx - r, 0) : cx + r + 1]


def level_at(image: LinearImage, x: float, y: float, clipped_ok: bool = False) -> float:
    """Mean luminance of the spot around (x, y), before the exposure offset."""
    box = _spot(image.data.shape, x, y)
    if not clipped_ok and image.clipped[box].mean() > 0.5:
        raise PickError(TOO_BRIGHT)
    level = float((image.data[box].astype(float) @ SRGB_TO_XYZ[1]).mean())
    if level < 1e-5:
        raise PickError(TOO_DARK)
    return level


class Source:
    """An image as decoded, before any setting: linear sRGB, or camera RGB for RAWs."""

    is_raw = False
    lens_profile: tuple[np.ndarray, np.ndarray] | None = None
    note = ""  # see LinearImage
    from_xyz = np.linalg.inv(SRGB_TO_XYZ)  # XYZ → the channels the filter acts on

    def __init__(self, name: str, data: np.ndarray, clipped: np.ndarray, clips: bool = True):
        self.name, self.data, self.clipped, self.clips = name, data, clipped, clips

    def gains(self, wb: WhiteBalance) -> np.ndarray:
        """The filter, relative to daylight."""
        if wb.mode == "custom" and wb.custom:
            g = np.asarray(wb.custom, float)
        elif wb.mode == "temperature" and (wb.temperature_k, wb.tint) != (NEUTRAL_K, 0.0):
            g = light_gains(wb.temperature_k, wb.tint, self.from_xyz)
        else:
            g = np.ones(3)
        return g * wb.trim

    def unfiltered(self) -> np.ndarray:
        """Linear channels in daylight balance, with nothing clipped away."""
        return self.data

    def prepare(self, wb: WhiteBalance, highlights: str) -> None:
        """Do the slow part of ``develop`` now, so that it is quick later."""

    def neutral_at(self, x: float, y: float) -> tuple[float, float, float]:
        """Filter that makes the spot around (x, y), as fractions of the frame, neutral."""
        a = self.unfiltered()
        box = _spot(a.shape, x, y)
        ok = ~self.clipped[box]
        if ok.mean() < 0.5:
            raise PickError(TOO_BRIGHT)
        rgb = a[box][ok].astype(float).mean(axis=0)
        if rgb.min() < 1e-4:
            raise PickError(TOO_DARK)
        return neutral_gains(rgb)

    def develop(self, wb: WhiteBalance = WhiteBalance(), highlights: str = "none", with_reference: bool = True) -> LinearImage:
        data = self.data
        if highlights != "none" and self.clips:
            from ..sim.highlights import reconstruct

            data = reconstruct(data, (1.0, 1.0, 1.0), highlights)
        g = self.gains(wb)
        if (g != 1.0).any():
            data = data * g.astype(np.float32)
        return LinearImage(data, self.clipped, self.name, wb.mode, False, note=self.note,
                           reference=None if data is self.data else self.data, wb_gains=tuple(g / g[1]), wb_from_xyz=self.from_xyz)


def _camera_to_srgb(raw, dng: bool) -> np.ndarray:
    """Camera RGB → linear sRGB, as LibRaw builds it (rows of the inverse sum to 1).

    Or the file's own, which LibRaw only takes from DNGs.  It doesn't know the cameras of most phones and drones.
    """
    own = np.asarray(raw.color_matrix, float)[:3, :3]
    if dng and own[0, 0] > 0.125:
        return own
    m = np.asarray(raw.rgb_xyz_matrix, float)[:3] @ SRGB_TO_XYZ
    if not np.isfinite(m).all() or (np.abs(m.sum(axis=1)) < 1e-6).any():
        raise ImageLoadError("no camera colour matrix, so highlights cannot be reconstructed")
    return np.linalg.inv(m / m.sum(axis=1, keepdims=True))


def _lens_info(raw) -> tuple[float | None, str]:
    """(focal length in mm, lens name) recorded in the file; older rawpy versions don't expose them."""
    focal = float(getattr(getattr(raw, "other", None), "focal_length", 0.0) or 0.0)
    name = str(getattr(getattr(raw, "lens", None), "model", "") or "").strip("\0 ")
    return (round(focal, 1) if math.isfinite(focal) and focal > 0 else None), name


class RawSource(Source):
    """A RAW file.  Its two decodes are made when first needed, then kept.  Usually one is enough.

    * plain: LibRaw's own conversion to sRGB with the daylight multipliers, for
      the image without a filter;
    * camera: camera RGB with the same multipliers and nothing clipped, to
      which any filter can be applied afterwards.  Decoding with the filtered
      multipliers instead gives the same picture, apart from small differences
      in how the demosaic resolves edges.
    """

    is_raw = True

    def __init__(self, path: Path, half_size: bool):
        self.path, self.name, self.half_size = path, str(path), half_size
        self._plain: np.ndarray | None = None
        self._camera: np.ndarray | None = None
        self._before: np.ndarray | None = None
        self._opened = None  # the file between reading its metadata and the first decode, which needn't unpack it again
        self._read(None)
        self.lens_profile = lens_distortion(path)

    def _read(self, kind: str | None) -> None:
        """Read the file's metadata (``None``) or make one of the decodes."""
        import rawpy

        try:
            raw, self._opened = self._opened or rawpy.imread(str(self.path)), None
            daylight = _daylight_wb(raw)
            if kind is None:
                self._metadata(raw, daylight)
                self._opened = raw
                return
            with raw:
                if kind == "plain":
                    # none: the film sees scene light.  LibRaw's camera → sRGB matrix
                    # expects white-balanced input, so use the camera's *daylight*
                    # multipliers: a daylight-lit grey stays neutral, and tungsten
                    # light stays orange, as on daylight film.  Unit multipliers
                    # would leave the camera's native (green) cast in the image.
                    plain = _decode(raw, self.half_size, self.path, user_wb=daylight, output_color=rawpy.ColorSpace.sRGB)
                    plain /= np.float32(65535.0)
                    self._plain = plain
                else:
                    # Ignore scales by the largest multiplier, so nothing overflows
                    cam = _decode(raw, self.half_size, self.path, user_wb=daylight, output_color=rawpy.ColorSpace.raw,
                                  highlight_mode=rawpy.HighlightMode.Ignore)
                    cam *= np.float32(max(daylight) / 65535.0)
                    self._camera = cam
        except Exception as e:  # rawpy raises several LibRaw error types
            why = e.args[0].decode(errors="replace") if e.args and isinstance(e.args[0], bytes) else e  # LibRaw's are bytes
            raise ImageLoadError(f"cannot decode RAW {self.path.name}: {why}") from e

    def _metadata(self, raw, daylight: list[float]) -> None:
        self.focal, self.lens_name = _lens_info(raw)
        edges = sorted((raw.sizes.width, raw.sizes.height))
        self.sensor_mm = sensor_width(self.path, edges[1] / max(edges[0], 1))
        self.daylight = np.asarray(daylight[:3], float)
        self.as_shot = np.asarray(_as_shot_wb(raw)[:3], float) / self.daylight
        try:
            self.to_srgb: np.ndarray | None = _camera_to_srgb(raw, self.path.suffix.lower() == ".dng")
            self.from_xyz = np.linalg.inv(SRGB_TO_XYZ @ self.to_srgb)
        except (ImageLoadError, np.linalg.LinAlgError):
            self.to_srgb = None  # as LibRaw: camera RGB is taken for sRGB
        # read before decoding: a half-size decode halves the "visible" view's
        # size, which would leave only the sensor's top-left quarter
        white = float(np.max(raw.camera_white_level_per_channel or [raw.white_level]))
        sat = raw.raw_image_visible >= 0.98 * white
        h, w = np.rot90(sat, ROT90.get(int(raw.sizes.flip), 0)).shape[:2]
        if self.half_size:
            h, w = (h + 1) // 2, (w + 1) // 2
        self.clipped = _clip_mask(sat, int(raw.sizes.flip), h, w)

    def plain(self) -> np.ndarray:
        if self._plain is None:
            self._read("plain")
            self._fit_mask(self._plain)
        return self._plain  # type: ignore[return-value]

    def before(self) -> np.ndarray:
        """The image without a filter, for the before view.  Made from the camera decode when there is no plain one,
        since a second decode takes seconds; only edges differ a little."""
        if self._plain is not None or self._camera is None:
            return self.plain()
        if self._before is None:
            m = np.eye(3) if self.to_srgb is None else self.to_srgb
            self._before = _apply_filter(self._camera, np.ones(3), float(self.daylight.min()), m)
        return self._before

    def unfiltered(self) -> np.ndarray:
        if self._camera is None:
            self._read("camera")
            self._fit_mask(self._camera)
        return self._camera  # type: ignore[return-value]

    def _fit_mask(self, a) -> None:
        if self.clipped.shape != a.shape[:2]:  # an unusual decode size: better no mask than a wrong one
            self.clipped = np.zeros(a.shape[:2], bool)

    def gains(self, wb: WhiteBalance) -> np.ndarray:
        return self.as_shot * wb.trim if wb.mode == "as_shot" else super().gains(wb)

    def _is_plain(self, wb: WhiteBalance, highlights: str) -> bool:
        return highlights == "none" and bool((self.gains(wb) == 1.0).all())

    def prepare(self, wb: WhiteBalance, highlights: str) -> None:
        if self._is_plain(wb, highlights):
            self.plain()
        else:
            self.unfiltered()

    def develop(self, wb: WhiteBalance = WhiteBalance(), highlights: str = "none", with_reference: bool = True) -> LinearImage:
        g = self.gains(wb)
        plain = self._is_plain(wb, highlights)
        data = self.plain() if plain else self._filtered(wb, g, highlights)
        # half_size output is ceil(sensor / 2); measure the scale on the long edge
        return LinearImage(data, self.clipped, self.name, wb.mode, True, 0.5 if self.half_size else 1.0,
                           self.before() if with_reference and not plain else None, self.lens_profile, self.focal,
                           self.lens_name, self.sensor_mm, wb_gains=tuple(g / g[1]), wb_from_xyz=self.from_xyz, camera_to_srgb=self.to_srgb)

    def _filtered(self, wb: WhiteBalance, g: np.ndarray, highlights: str) -> np.ndarray:
        if highlights != "none" and self.to_srgb is None:
            raise ImageLoadError("no camera colour matrix, so highlights cannot be reconstructed")
        # where each channel clips (the camera decode clips at the daylight multipliers)
        level = self.daylight * g
        base = level / wb.trim
        # LibRaw's rule, kept for the modes that used to be decoded by it: the
        # smallest multiplier is 1.  Otherwise green stays put.
        scale = 1.0 / (base.min() if wb.mode in ("as_shot", "custom") else base[1])
        level, gain = level * scale, g * scale
        cam = self.unfiltered()
        to_srgb = np.eye(3) if self.to_srgb is None else self.to_srgb
        if highlights == "none":
            # cut every channel at the lowest clipping level, so that clipped areas
            # stay neutral, and the result at that white, as the plain decode does
            return _apply_filter(cam, gain, float(level.min()), to_srgb)
        from ..sim.highlights import reconstruct

        cam = reconstruct(cam * gain.astype(np.float32), level, highlights)
        return _apply_filter(cam, np.ones(3), np.inf, to_srgb)


@parallel.njit()
def _apply_filter(cam, gain, ceiling, m):
    h, w, _ = cam.shape
    out = np.empty((h, w, 3), np.float32)
    for y in prange(h):
        for x in range(w):
            r = min(cam[y, x, 0] * gain[0], ceiling)
            g = min(cam[y, x, 1] * gain[1], ceiling)
            b = min(cam[y, x, 2] * gain[2], ceiling)
            for c in range(3):
                out[y, x, c] = min(max(m[c, 0] * r + m[c, 1] * g + m[c, 2] * b, 0.0), ceiling)
    return out


def _as_shot_wb(raw) -> list[float]:
    """Camera as-shot multipliers normalised to green, or daylight if missing."""
    wb = [float(v) for v in raw.camera_whitebalance]
    if len(wb) < 3 or not all(v > 0 for v in wb[:3]):
        return _daylight_wb(raw)
    g = wb[1]
    return [wb[0] / g, 1.0, wb[2] / g, wb[3] / g if len(wb) > 3 and wb[3] > 0 else 1.0]


def _daylight_wb(raw) -> list[float]:
    """Camera daylight multipliers (R, G, B, G2) normalised to green, or unity."""
    try:
        wb = [float(v) for v in raw.daylight_whitebalance]
    except (AttributeError, TypeError, ValueError):
        wb = []
    if len(wb) < 3 or not all(v > 0 for v in wb[:3]):
        return [1.0, 1.0, 1.0, 1.0]
    g = wb[1]
    g2 = wb[3] if len(wb) > 3 and wb[3] > 0 else g
    return [wb[0] / g, 1.0, wb[2] / g, g2 / g]


def _pad_even(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    if h % 2 == 0 and w % 2 == 0:
        return a
    return np.pad(a, [(0, h % 2), (0, w % 2)] + [(0, 0)] * (a.ndim - 2), mode="edge")


def _average_2x2(a: np.ndarray) -> np.ndarray:
    a = _pad_even(a)
    out = a[::2, ::2].astype(np.float32)
    for part in (a[1::2, ::2], a[::2, 1::2], a[1::2, 1::2]):
        out += part
    return out / 4.0


def _is_xtrans(raw) -> bool:
    p = raw.raw_pattern
    return p is not None and p.shape == (6, 6)


def _decode(raw, half_size: bool, path: Path | None = None, **kwargs) -> np.ndarray:
    """Linear 16-bit-scaled decode (float32, 65535 = white).

    X-Trans always gets the 3-pass Markesteijn demosaic (what LibRaw's quality
    3 means for these sensors), which avoids the "worm" artefacts of a single
    pass.  Half size is its 2×2 average: LibRaw's own half-size mode is noisy
    on X-Trans and, through a thread race, different on every run.

    White is always the sensor's white level.  By default LibRaw takes the
    brightest value in the picture instead when that is a little lower, which
    would make the exposure depend on the picture.

    ``xtrans`` does the same on all cores; the preferences say which is used.
    """
    import rawpy

    kwargs = dict(gamma=(1, 1), no_auto_bright=True, adjust_maximum_thr=0.0, output_bps=16, user_flip=None) | kwargs
    if _is_xtrans(raw):
        if settings.performance().own_demosaic:
            out = xtrans.decode(raw, kwargs["user_wb"], kwargs["output_color"] == rawpy.ColorSpace.sRGB, half_size, ROT90.get(int(raw.sizes.flip), 0), path)
            if out is not None:
                return out
        full = raw.postprocess(half_size=False, demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD, **kwargs)
        return _average_2x2(full) if half_size else full.astype(np.float32)
    return raw.postprocess(half_size=half_size, **kwargs).astype(np.float32)


# LibRaw flip code → np.rot90 turns
ROT90 = {0: 0, 3: 2, 5: 1, 6: 3}


def _clip_mask(photosites: np.ndarray, flip: int, h: int, w: int) -> np.ndarray:
    """Clipped photosites → mask of the decoded image: turned like it, 'any' pooled to (h, w)."""
    m = np.rot90(photosites, ROT90.get(flip, 0))
    if m.shape != (h, w):
        m = _pad_even(m)
        m = m[::2, ::2] | m[1::2, ::2] | m[::2, 1::2] | m[1::2, 1::2]
    return np.ascontiguousarray(m) if m.shape == (h, w) else np.zeros((h, w), bool)


def _upright(arr: np.ndarray, orientation: int | None) -> np.ndarray:
    """Turned, and mirrored first, as the orientation tag says."""
    if orientation in (2, 4, 5, 7):
        arr = arr[:, ::-1]
    return np.rot90(arr, {3: 2, 4: 2, 6: 3, 7: 3, 8: 1, 5: 1}.get(orientation, 0))


FAX_LAB = (0.0, 100.0, -85.0, 85.0, -75.0, 125.0)  # lowest and highest L, a and b in ITU-T T.42, unless the file has others


def _lab_to_srgb(lab: np.ndarray, signed: bool, spans: Sequence[float] | None = None) -> np.ndarray:
    """A TIFF in Lab as sRGB with 16 bits.  ``signed``: how its a and b are written, else zero is in the middle.
    ``spans``: instead, the lowest and highest L, a and b that its numbers stand for."""
    if lab.dtype not in (np.uint8, np.uint16) or lab.shape[-1] < 3:
        raise ImageLoadError("this kind of Lab TIFF can't be read, save it as RGB")
    if spans is not None:
        low, high = np.reshape(spans, (3, 2)).T
        spans = low, (high - low) / np.iinfo(lab.dtype).max
    out = np.empty((*lab.shape[:2], 3), np.uint16)
    deep, m = lab.dtype == np.uint16, np.linalg.inv(to_pcs("sRGB")).T
    white = (65535 if signed else 65280) if deep else 255  # ICC's 16 bits are its 8 bits with zeros behind

    def part(s):
        if spans is not None:
            star = lab[s][..., :3] * spans[1] + spans[0]
            fy, ab = (star[..., 0] + 16) / 116, star[..., 1:]
        else:
            ab = lab[s][..., 1:3]
            ab = ab.view(np.int16 if deep else np.int8) if signed else ab - (32768.0 if deep else 128.0)
            fy = (lab[s][..., 0] / white * 100 + 16) / 116
            ab = ab / (256.0 if deep else 1.0)
        f = np.stack([fy + ab[..., 0] / 500, fy, fy - ab[..., 1] / 200], axis=-1)
        xyz = np.where(f > 6 / 29, f**3, (f - 4 / 29) * 3 * (6 / 29) ** 2) * PCS_D50
        out[s] = np.round(encode(xyz @ m, "sRGB") * 65535)

    parallel.strips(part, len(out), out.size)
    return out


def _read_tiff(p: Path) -> tuple[np.ndarray, bytes | None, bool]:
    """(the first page, colour profile, is it CMYK)."""
    import tifffile

    with tifffile.TiffFile(p) as tif:
        page = tif.pages[0]
        icc, kind = page.tags.valueof("InterColorProfile"), page.photometric
        if page.compression in (logluv.SGILOG, logluv.SGILOG24):
            return _upright(logluv.read(page), page.tags.valueof("Orientation")), None, False
        arr = page.asarray()
        if page.axes.startswith("S"):  # one plane per colour
            arr = np.moveaxis(arr, 0, -1)
        if arr.dtype == bool:
            arr = arr.astype(np.uint8) * 255
        if kind == tifffile.PHOTOMETRIC.PALETTE:
            arr = np.moveaxis(page.colormap[:, arr], 0, -1)
        elif kind == tifffile.PHOTOMETRIC.MINISWHITE:
            arr = (np.iinfo(arr.dtype).max if arr.dtype.kind in "iu" else 1) - arr
        elif kind in (tifffile.PHOTOMETRIC.CIELAB, tifffile.PHOTOMETRIC.ICCLAB):
            arr, icc = _lab_to_srgb(arr, kind == tifffile.PHOTOMETRIC.CIELAB), None
        elif kind == tifffile.PHOTOMETRIC.ITULAB:
            spans = page.tags.valueof(433)  # Decode
            arr, icc = _lab_to_srgb(arr, False, [a / b for a, b in zip(spans[::2], spans[1::2], strict=True)] if spans else FAX_LAB), None
        elif kind in (tifffile.PHOTOMETRIC.LOGL, tifffile.PHOTOMETRIC.LOGLUV):
            raise ImageLoadError("this kind of LogLuv TIFF can't be read, save it as RGB")
        arr = _upright(arr, page.tags.valueof("Orientation"))
    return arr, icc, kind == tifffile.PHOTOMETRIC.SEPARATED


def _png16(p: Path) -> np.ndarray:
    """All 16 bits of a colour PNG, which Pillow can't read."""
    from PySide6.QtGui import QImage, QImageReader

    QImageReader.setAllocationLimit(0)  # the default stops at 32 megapixels
    im = QImage(str(p)).convertToFormat(QImage.Format.Format_RGBX64)
    if im.isNull():
        raise ImageLoadError("damaged PNG")
    return np.frombuffer(im.constBits(), np.uint16).reshape(im.height(), im.bytesPerLine() // 8, 4)[:, : im.width(), :3].copy()


def _read_picture(p: Path) -> tuple[np.ndarray, bytes | None, bool]:
    """(a PNG or JPEG, colour profile, is it CMYK)."""
    from PIL import Image

    with Image.open(p) as im:
        deep = any("16B" in str(t) for t in im.tile)  # before the picture is loaded, which getexif may do
        icc, orientation = im.info.get("icc_profile"), im.getexif().get(274)
        if im.mode.startswith("I"):  # 16-bit grey, which convert("RGB") would cut off at 255
            arr = np.asarray(im).astype(np.uint16)
        elif deep:
            arr = _png16(p)
        else:
            arr = np.asarray(im if im.mode in ("RGB", "L", "CMYK") else im.convert("RGB"))
        return _upright(arr, orientation), icc, im.mode == "CMYK"


def _by_table(arr: np.ndarray, icc: bytes) -> np.ndarray | None:
    """Linear sRGB of a picture whose profile has a table, or None if Qt doesn't know this kind."""
    try:
        from PySide6.QtCore import QByteArray
        from PySide6.QtGui import QColorSpace, QImage
    except ImportError:  # the command line program on a Linux without a screen may lack libraries for it
        return None

    space, linear = QColorSpace.fromIccProfile(QByteArray(icc)), QColorSpace(QColorSpace.NamedColorSpace.SRgbLinear)
    cmyk, floats = arr.shape[-1] == 4, QImage.Format.Format_RGBX32FPx4
    if not space.isValid() or arr.shape[-1] < 3 or (space.colorModel() == QColorSpace.ColorModel.Cmyk) != cmyk:
        return None

    def convert(a: np.ndarray) -> np.ndarray:
        h, w = a.shape[:2]
        if cmyk:
            im = QImage(np.ascontiguousarray(a).data, w, h, 4 * w, QImage.Format.Format_CMYK8888)
        else:
            four = np.ones((h, w, 4), np.float32)
            four[..., :3] = a if a.dtype.kind == "f" else a / np.float32(np.iinfo(a.dtype).max)
            im = QImage(four.data, w, h, 16 * w, floats)
        im.setColorSpace(space)
        im = im.convertedToColorSpace(linear, floats)
        if im.isNull():
            raise ImageLoadError("not enough memory")
        return np.maximum(np.frombuffer(im.constBits(), np.float32).reshape(h, im.bytesPerLine() // 16, 4)[:, :w, :3], 0.0)

    if cmyk and arr.dtype != np.uint8:  # Qt reads 8 bits of these: every fifth, and what is between them by hand
        few = np.stack(np.meshgrid(*[np.arange(0, 256, 5, np.uint8)] * 4, indexing="ij"), axis=-1)
        nodes = linear_to_srgb(convert(few.reshape(len(few) ** 2, -1, 4))).reshape(few.shape[:-1] + (3,))
        return srgb_to_linear(_between(arr, nodes))
    out = np.empty((*arr.shape[:2], 3), np.float32)

    def part(s):
        out[s] = convert(arr[s])

    parallel.strips(part, len(arr), out.size)
    return out


@parallel.njit()
def _between(arr, nodes):
    """16-bit CMYK between the colours in ``nodes``, a table with an axis per channel and the results in the last."""
    n, out = len(nodes), np.empty((arr.shape[0], arr.shape[1], 3), np.float32)
    for y in prange(arr.shape[0]):
        low, rest = np.empty(4, np.intp), np.empty(4)
        for x in range(arr.shape[1]):
            for i in range(4):
                at = arr[y, x, i] * ((n - 1) / 65535)
                low[i] = min(int(at), n - 2)
                rest[i] = at - low[i]
            r = g = b = 0.0
            for corner in range(16):
                share = 1.0
                for i in range(4):
                    share *= rest[i] if corner >> i & 1 else 1.0 - rest[i]
                node = nodes[low[0] + (corner & 1), low[1] + (corner >> 1 & 1), low[2] + (corner >> 2 & 1), low[3] + (corner >> 3 & 1)]
                r, g, b = r + share * node[0], g + share * node[1], b + share * node[2]
            out[y, x, 0], out[y, x, 1], out[y, x, 2] = r, g, b
    return out


def _with_profile(arr: np.ndarray, icc: bytes) -> tuple[np.ndarray | None, str]:
    """(linear sRGB, note) of a picture in the colours of this profile; None to take it as sRGB."""
    from PIL import Image, ImageCms

    try:
        profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        name = ImageCms.getProfileDescription(profile).strip()
    except (ImageCms.PyCMSError, OSError):
        return None, "colour profile not readable, taken as sRGB"
    whole = arr.dtype.kind == "u"
    if whole and "srgb" in name.lower():
        return None, ""
    own = read_profile(icc)
    if own is not None and arr.shape[-1] == (3 if len(own[0]) == 3 else 1):
        curves, m = own
        out = np.empty((*arr.shape[:2], 3), np.float32)
        tables = [c(np.linspace(0.0, 1.0, np.iinfo(arr.dtype).max + 1)).astype(np.float32) for c in curves] if whole else []

        def part(s):
            light = np.stack([t[arr[s][..., i]] for i, t in enumerate(tables)] if whole else [c(arr[s][..., i]) for i, c in enumerate(curves)], axis=-1)
            out[s] = np.maximum(light @ m.T.astype(np.float32), 0.0) if len(curves) == 3 else light

        parallel.strips(part, len(arr), out.size)
        return out, ""
    data = _by_table(arr, icc)
    if data is not None:
        return data, f"colour profile {name} ends at white, brighter parts are cut off" if not whole and arr.max(initial=0.0) > 1.0 else ""
    eight = arr
    if arr.dtype != np.uint8:  # which is all that Pillow converts
        if arr.shape[-1] > 1:
            return None, f"colour profile {name} not used, save it as sRGB"
        eight = np.arange(256, dtype=np.uint8)[None, :, None]  # every grey there is, and what is between them by hand
    try:
        im = Image.fromarray(np.ascontiguousarray(eight[..., 0] if eight.shape[-1] == 1 else eight), {1: "L", 3: "RGB", 4: "CMYK"}[eight.shape[-1]])
        im = ImageCms.profileToProfile(im, profile, ImageCms.createProfile("sRGB"), outputMode="RGB")
    except (ImageCms.PyCMSError, OSError):
        return None, "colour profile not readable, taken as sRGB"
    data = np.asarray(im).astype(np.float32) / np.float32(255.0)
    if eight is not arr:
        at = arr[..., 0] / (np.iinfo(arr.dtype).max if whole else 1.0) * 255.0
        data = np.stack([np.interp(at, np.arange(256), data[0, :, i]) for i in range(3)], axis=-1).astype(np.float32)
    return srgb_to_linear(data), ""


def _open_raster(p: Path) -> Source:
    try:
        arr, icc, cmyk = (_read_tiff if p.suffix.lower() in (".tif", ".tiff") else _read_picture)(p)
    except ImageLoadError:
        raise
    except Exception as e:  # noqa: BLE001 - a damaged file can go wrong in many ways
        raise ImageLoadError(str(e) or type(e).__name__) from e
    if arr.ndim == 2:
        arr = arr[..., None]
    if arr.dtype.kind in "iu" and arr.dtype not in (np.uint8, np.uint16):
        arr = (np.maximum(arr, 0) / np.iinfo(arr.dtype).max * 65535).astype(np.uint16)
    arr = arr[..., : 4 if cmyk else 3 if arr.shape[-1] >= 3 else 1]  # without transparency
    data, note = _with_profile(arr, icc) if icc else (None, "")
    whole = arr.dtype.kind == "u"  # float: scene-linear
    if data is None:
        data = arr.astype(np.float32) / np.float32(np.iinfo(arr.dtype).max) if whole else arr.astype(np.float32)
        if cmyk:
            data = (1.0 - data[..., :3]) * (1.0 - data[..., 3:])
        if whole:
            data = srgb_to_linear(data)
        data = np.repeat(data, 3, axis=-1) if data.shape[-1] == 1 else data
    if whole:
        clipped = (arr == 0).all(axis=-1) if cmyk else (arr >= 0.999 * np.iinfo(arr.dtype).max).any(axis=-1)
    else:
        clipped = np.zeros(data.shape[:2], bool)
    src = Source(str(p), np.ascontiguousarray(data, dtype=np.float32), clipped, clips=whole)
    src.note = note
    return src


# The 24 patches of a ColorChecker Classic, row by row: nominal sRGB, 0 to 255
COLORCHECKER = (
    ((115, 82, 68), (194, 150, 130), (98, 122, 157), (87, 108, 67), (133, 128, 177), (103, 189, 170)),
    ((214, 126, 44), (80, 91, 166), (193, 90, 99), (94, 60, 108), (157, 188, 64), (224, 163, 46)),
    ((56, 61, 150), (70, 148, 73), (175, 54, 60), (231, 199, 31), (187, 86, 149), (8, 133, 161)),
    ((243, 243, 242), (200, 200, 200), (160, 160, 160), (122, 122, 121), (85, 85, 85), (52, 52, 52)),
)
CHART_H, CHART_W = 2160, 3240


def synthetic_test_image(h: int = CHART_H, w: int = CHART_W) -> LinearImage:
    return chart_source(h, w).develop()


def chart_source(h: int = CHART_H, w: int = CHART_W) -> Source:
    """A built-in test chart, so the app shows something before a file is opened.

    Top: a grey step wedge.  Middle: a ColorChecker, and beside it a smooth ramp with
    a few stronger colours.  Bottom: a hue sweep.  The ColorChecker is 2/3 of each side.
    """
    data = np.zeros((h, w, 3), np.float32)
    x = np.arange(w, dtype=np.float32) / w
    top, bottom, right = h // 6, h - h // 6, w * 2 // 3
    # top: log steps around mid-grey
    steps = 12
    idx = np.minimum((x * steps).astype(int), steps - 1)
    data[:top] = (0.18 * 2.0 ** (idx - 6.0))[None, :, None]
    # middle left: the ColorChecker, square patches on a black card
    card = data[top:bottom, :right]
    card[:] = 0.02
    cell_h, cell_w = card.shape[0] / 4, card.shape[1] / 6
    colours = srgb_to_linear(np.array(COLORCHECKER, np.float32) / 255)
    for r, row in enumerate(colours):
        for c, rgb in enumerate(row):
            y0, y1 = (int((r + e) * cell_h + 0.5) for e in (1 / 12, 11 / 12))
            x0, x1 = (int((c + e) * cell_w + 0.5) for e in (1 / 12, 11 / 12))
            card[y0:y1, x0:x1] = rgb
    # middle right: smooth luminance ramp, dark at the top, with a few colour patches
    side = data[top:bottom, right:]
    sh, sw = side.shape[:2]
    side[:] = ((np.arange(sh, dtype=np.float32) / sh) ** 2 * 1.5)[:, None, None]
    patches = [(0.40, 0.08, 0.05), (0.08, 0.30, 0.08), (0.05, 0.08, 0.40), (0.45, 0.35, 0.25), (0.60, 0.50, 0.10)]
    ph = sh // (len(patches) * 2)
    for i, rgb in enumerate(patches):
        y0 = ph // 2 + i * 2 * ph
        side[y0 : y0 + ph, sw // 4 : 3 * sw // 4] = rgb
    # bottom: hue sweep at mid exposure
    hue = x * 6.0
    r = np.clip(np.abs(hue - 3) - 1, 0, 1)
    g = np.clip(2 - np.abs(hue - 2), 0, 1)
    b = np.clip(2 - np.abs(hue - 4), 0, 1)
    data[bottom:] = np.stack([r, g, b], -1) * 0.35 + 0.02
    data[h - 6 :, : w // 4] = 2.0  # deliberately clipped strip
    clipped = (data >= 1.0).any(-1)
    return Source("<test chart>", np.minimum(data, 1.0).astype(np.float32), clipped)
