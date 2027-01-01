"""The part of a render that happens before the film, shared by all renderers.

Lens correction → crop and scale → denoise → tone and colour.  The exposure
offset is left to the caller.  The ``before`` image gets the exposure offset
and nothing else: no white-balance choice, highlight reconstruction, lens
correction, denoise or tone.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from ..io.raw import linear_to_srgb
from ..schema.models import Input
from ..sim import lens
from ..sim.denoise import denoise
from ..sim.tone import apply_tone
from .imageops import resize
from .interface import CancelToken, LinearImage, Rect

KEEP_PX = 12_000_000  # larger previews are not kept: they take up to 25 bytes per pixel


@dataclass
class FilmInput:
    lin: np.ndarray  # linear, without the exposure offset
    clipped: np.ndarray
    before: np.ndarray | None  # display sRGB
    before_clipped: np.ndarray
    notes: list[str] = field(default_factory=list)


def _crop(a: np.ndarray, roi: Rect | None) -> np.ndarray:
    return a if roi is None else a[roi.y : roi.y + roi.h, roi.x : roi.x + roi.w]


def plain_view(inp: Input, image: LinearImage, scale: float, with_wb: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """The picture to click in for the pickers: display sRGB, and the clipped photosites.

    White balance and lens correction only, so it lines up with the film picture.  No exposure offset or tone.
    Without ``with_wb`` it is the image as decoded: no white-balance choice or highlight reconstruction either.
    """
    k = image.resize_factor(scale)
    data = image.data if with_wb or image.reference is None else image.reference
    lin, clip, _ = lens.correct(data, image.clipped, inp.lens, image.lens_profile)
    return linear_to_srgb(resize(lin, k)), resize(clip, k)


def film_input(inp: Input, image: LinearImage, roi: Rect | None, scale: float, cancel: CancelToken, with_before: bool = True) -> FilmInput:
    """Kept with the image for the next preview.  Its arrays must not be changed."""
    h, w = image.full_hw
    if roi is not None or not with_before or h * w * scale * scale > KEEP_PX:
        return _film_input(inp, image, roi, scale, cancel, with_before)
    key = (inp.model_dump_json(), scale)
    kept = image.prepared
    if kept is None or kept[0] != key:
        kept = image.prepared = key, _film_input(inp, image, roi, scale, cancel, with_before)
    return replace(kept[1], notes=list(kept[1].notes))


def _film_input(inp: Input, image: LinearImage, roi: Rect | None, scale: float, cancel: CancelToken, with_before: bool) -> FilmInput:
    k = image.resize_factor(scale)
    before = None
    if with_before:
        plain = image.data if image.reference is None else image.reference
        before = linear_to_srgb(resize(_crop(plain, roi), k) * 2.0**inp.exposure_offset_ev)
    before_clipped = resize(_crop(image.clipped, roi), k)
    cancel.check()
    lin, clip, note = lens.correct(image.data, image.clipped, inp.lens, image.lens_profile)
    cancel.check()
    lin, clip = _crop(lin, roi), resize(_crop(clip, roi), k)
    if k > 1.0:  # the noise is the sensor's, so it goes before its pixels are spread over several
        lin = resize(denoise(lin, inp.noise.denoise_strength), k)
    else:
        lin = denoise(resize(lin, k), inp.noise.denoise_strength)
    lin = apply_tone(lin, inp.tone, inp.exposure_offset_ev)
    cancel.check()
    return FilmInput(lin, clip, before, before_clipped, [n for n in (image.note, note) if n])
