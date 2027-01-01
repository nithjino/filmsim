"""Film pipeline core: exposure → development → grain → transmittance.

Headless and renderer-agnostic.  ``render/physical.py`` renders pictures
with it, and ``calibrate.py`` drives it with step wedges.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import numpy as np

from .. import parallel, spectral
from ..render.imageops import gaussian_blur
from ..schema.models import Development, EmulsionLayer, Stock
from ..settings import spectral_grid
from . import colour, infrared, mc, published, upsample
from .clump import explicit_needed
from .develop import (
    InhibitionSource,
    SelfInhibition,
    first_developer_inhibition,
    inhibition_factor,
    inhibition_sources,
)
from .dye import channel_transmittance, cloud_kernels, convolve
from .emulsion import LayerModel, build_layers, exposure_weights, light_above, neutral_phi
from .fit import fit_layer
from .grain import LN10, dye_grain, silver_grain, skewed
from .rng import normal_field
from .scan import GRADIENT_SPAN, ReferenceCurve

REF_LOG_H = np.linspace(-5.0, 2.0, 351)


@dataclass
class FilmModel:
    stock: Stock
    development: Development
    layers: list[LayerModel]
    inhibition: list[InhibitionSource]
    notes: list[str] = field(default_factory=list)
    filter_density: float = 0.0
    fixed_density: np.ndarray | None = None  # base + retained filters, on the spectral grid

    @property
    def is_colour(self) -> bool:
        return any(m.is_dye for m in self.layers)

    @property
    def base_density(self) -> float:
        """Clear-film density: the base plus filters that stay after processing."""
        return self.stock.base.base_density + self.filter_density

    @property
    def sees_infrared(self) -> bool:
        return any(p.infrared is not None for m in self.layers for p in m.pops)

    def index(self, layer_id: str) -> int | None:
        for i, m in enumerate(self.layers):
            if m.id == layer_id:
                return i
        return None


_PREP_CACHE: dict[str, FilmModel] = {}


def clear_cache() -> None:
    _PREP_CACHE.clear()


def _varied(fitted: list, specified: EmulsionLayer, actual: EmulsionLayer) -> list:
    """Populations fitted to the specified layer, with the actual layer's differences."""
    return [f.model_copy(update={k: getattr(f, k) * getattr(a, k) / getattr(s, k) for k in ("mean_diameter_um", "per_um2")})
            for f, s, a in zip(fitted, specified.grain.populations, actual.grain.populations, strict=True)]


def prepare(stock: Stock, dev: Development, roots: Sequence[Path] = (), specified: Stock | None = None) -> FilmModel:
    """Build (and cache) the film model for a resolved stock + development.

    ``specified``: ``stock`` is this film with small differences (``variation.py``).
    What is fitted to a curve is fitted for the film as specified, or the fit
    would take the differences out again.
    """
    if specified is stock:
        specified = None
    key = json.dumps([stock.model_dump(mode="json", by_alias=True), specified and specified.model_dump(mode="json", by_alias=True), dev.model_dump(mode="json", by_alias=True), [str(r) for r in roots]])
    hit = _PREP_CACHE.get(key)
    if hit is not None:
        return hit
    grid = spectral_grid()
    notes: list[str] = []
    fitted: dict[str, list] = {}
    above = light_above(specified or stock, grid, roots)  # for the fits
    kept = np.ones(grid.count)
    for lay in stock.layers:
        if lay.role == "filter":
            t = np.clip(spectral.evaluate(lay.transmittance.model_dump(by_alias=True), grid, roots), 0.0, None)
            if not lay.removed_in_processing:
                kept = kept * t
        elif isinstance(lay, EmulsionLayer) and lay.response.mode == "target":
            as_specified = next(x for x in specified.layers if x.id == lay.id) if specified is not None else lay
            pops, rms = fit_layer(as_specified, above[lay.id], grid, roots, stock.balance, stock.lens_filter)
            if specified is not None:
                pops = _varied(pops, as_specified, lay)
            fitted[lay.id] = pops
            if math.isfinite(rms):
                notes.append(f"{lay.id}: populations fitted to target (RMS ΔD {rms:.3f})")
    inhib = inhibition_sources(stock, dev)
    self_inhib = {i: SelfInhibition([s for s in inhib if s.source == s.target == i]) for i in {s.target for s in inhib}}
    pub = None
    if dev.match_published:
        pub, why = published.find(stock, dev)
        notes.append(f"development general model: {why}" if pub is None else " ".join(s for s in (why, published.describe(stock, dev, pub)) if s))
    matches = {m.id: m.match for m in prepare(specified, dev, roots).layers} if pub is not None and specified is not None else None
    layers = build_layers(stock, dev, roots, grid, fitted, self_inhib, pub, matches)
    for m in layers:
        notes.extend(f"{m.id}: {n}" for n in m.notes)
    # The B&W scan is monochrome, so a coloured filter counts by its visual density.
    # Colour scans use its full spectrum (``fixed_density``).
    vis = colour.illuminant(grid) * colour.cmf(grid)[1]
    filter_density = -math.log10(max(float((kept * vis).sum() / vis.sum()), 1e-6))
    fixed = stock.base.base_density - np.log10(np.maximum(kept, 1e-6))
    fm = FilmModel(stock, dev, layers, inhib, notes, filter_density, fixed)
    if len(_PREP_CACHE) > 16:
        _PREP_CACHE.clear()
    _PREP_CACHE[key] = fm
    return fm


@dataclass(frozen=True)
class InfraredScene:
    """How ``infrared.estimate`` reads the picture."""

    level: float = 1.0
    foliage: float = infrared.FOLIAGE
    radius: int = 4


def filter_gain(fm: FilmModel, own: FilmModel) -> float:
    """What a filter on the lens takes from grey light, in the layer that keeps the most, against the film's ``own`` filter."""
    kept = max((p.neutral_weight / q.neutral_weight for a, b in zip(fm.layers, own.layers, strict=True)
                for p, q in zip(a.pops, b.pops, strict=True) if q.neutral_weight > 0), default=1.0)
    return 1.0 / kept if kept > 0 else math.inf


def exposure(
    fm: FilmModel, lin: np.ndarray, h_white: float, up: upsample.Linear | upsample.Faces | None = None, scene: InfraredScene | None = None,
) -> list[list[np.ndarray]]:
    """Per layer, per population: effective photons/µm² (H×W float32).  ``up``: how RGB becomes a spectrum, None is ``smooth``."""
    if fm.sees_infrared:
        return _expose_infrared(fm, lin, h_white, up, scene or InfraredScene(), lambda p: p.sens)
    if up is not None:
        return _expose_by(up, fm, lin, h_white, lambda p: p.sens)
    return _expose(fm, lin, h_white, lambda p: (p.weights, p.tail_blue, p.tail_red))


def returning_exposure(
    fm: FilmModel, lin: np.ndarray, h_white: float, direct: list[list[np.ndarray]], up: upsample.Linear | upsample.Faces | None = None,
    scene: InfraredScene | None = None,
) -> list[list[tuple[np.ndarray, float]]]:
    """As ``exposure``, for light coming back from the base (halation), with its ratio ρ for grey.

    Reuses the direct field where the two spectra are the same (one layer, no filters).
    """
    def hal(p):
        return p.hal_weights, p.hal_tail_blue, p.hal_tail_red

    same = [[np.array_equal(p.hal_weights, p.weights) for p in m.pops] for m in fm.layers]
    ret = None
    if not all(all(x) for x in same) and fm.sees_infrared:
        ret = _expose_infrared(fm, lin, h_white, up, scene or InfraredScene(), lambda p: p.hal_sens)
    elif not all(all(x) for x in same):
        ret = _expose(fm, lin, h_white, hal) if up is None else _expose_by(up, fm, lin, h_white, lambda p: p.hal_sens)
    return [
        [(direct[i][j] if same[i][j] else ret[i][j], p.halation_ratio) for j, p in enumerate(m.pops)]
        for i, m in enumerate(fm.layers)
    ]


def _expose_infrared(fm: FilmModel, lin: np.ndarray, h_white: float, up, scene: InfraredScene, sens) -> list[list[np.ndarray]]:
    """The visible part as for any film, up to where the estimate takes over (``infrared.JOIN``), then the estimate."""
    grid = spectral_grid()
    own = 1.0 - infrared.joined(grid.wavelengths)
    none = np.zeros(len(infrared.beyond(grid)))
    out = _expose_by(up or upsample.Linear(upsample.basis(grid)), fm, lin, h_white, lambda p: sens(p) * own)
    rows: dict[bytes, tuple[int, np.ndarray]] = {}
    where = []
    for layer, m in zip(out, fm.layers, strict=True):
        for j, p in enumerate(m.pops):
            t = infrared.tables(sens(p), none if p.infrared is None else p.infrared, grid)
            where.append((layer, j, layer[j], rows.setdefault(t.tobytes(), (len(rows), t))[0]))
    more = infrared.estimate(lin, np.array([t for _, t in rows.values()]), scene.level, scene.foliage, scene.radius)
    done: dict[tuple[int, int], np.ndarray] = {}  # populations with the same sensitivity still share one field
    for layer, j, visible, k in where:
        key = (id(visible), k)
        if key not in done:
            done[key] = visible + np.float32(h_white) * more[k]
        layer[j] = done[key]
    return out


def _expose_by(up: upsample.Linear | upsample.Faces, fm: FilmModel, lin: np.ndarray, h_white: float, sens) -> list[list[np.ndarray]]:
    """``_expose`` with another upsampling.  ``sens``: population → its spectral sensitivity where it lies."""
    grid = spectral_grid()
    if isinstance(up, upsample.Linear):
        return _expose(fm, lin, h_white, lambda p: exposure_weights(sens(p), grid, up.basis), upsample.tails(grid, up.basis))
    light = colour.illuminant_photons(grid) * h_white
    shared: dict[bytes, np.ndarray] = {}
    todo, out = [], []
    for m in fm.layers:
        layer = []
        for p in m.pops:
            key = sens(p).tobytes()
            if key not in shared:
                shared[key] = np.empty(lin.shape[:-1], np.float32)
                todo.append((shared[key], light * sens(p)))
            layer.append(shared[key])
        out.append(layer)

    def part(s):
        for phi, photons in todo:
            phi[s] = up.exposure(lin[s], photons)

    parallel.strips(part, lin.shape[0], lin.size)
    return out


def _expose(fm: FilmModel, lin: np.ndarray, h_white: float, weights, tl: upsample.Tails | None = None) -> list[list[np.ndarray]]:
    tl = tl or upsample.tails()
    out = []
    shared: dict[bytes, np.ndarray] = {}  # populations with the same sensitivity see the same light
    todo = []
    for m in fm.layers:
        layer = []
        for p in m.pops:
            w, t_blue, t_red = weights(p)
            key = np.r_[w, t_blue, t_red].tobytes()
            if key not in shared:
                shared[key] = np.empty(lin.shape[:-1], np.float32)
                todo.append((shared[key], w.astype(np.float32), np.float32(t_blue), np.float32(t_red)))
            layer.append(shared[key])
        out.append(layer)

    def part(s):
        x = lin[s]
        r_blue = upsample.clamp_tail(x, tl.b_blue.astype(np.float32)).astype(np.float32)
        r_red = upsample.clamp_tail(x, tl.b_red.astype(np.float32)).astype(np.float32)
        for phi, w, t_blue, t_red in todo:
            phi[s] = np.maximum(np.float32(h_white) * (x @ w + t_blue * r_blue + t_red * r_red), 0.0)

    parallel.strips(part, lin.shape[0], lin.size)
    return out


def covering(fm: FilmModel, phis: list[list[np.ndarray]], px_um: float, uniform: bool = False) -> list[np.ndarray]:
    """Per layer, the field ``LayerModel.coverage`` takes: covering factor × local inhibition × published tone (if any).

    In reversal processing, and for slide film developed as a negative, the inhibition acts on the first developer instead, so the field is its activity,
    which is 1 (at normal time) where every layer is fully developed.

    The inhibitor released by a layer follows the fraction of its grains
    developed (``InhibitionSource.released``), before inhibition (one fixed-point step).  ``uniform``
    treats the input as large uniform areas (no blur), which is what a
    densitometer reading of a step wedge sees.
    """
    base = [m.developed_fraction(ph) for m, ph in zip(fm.layers, phis, strict=True)]
    inhib = [np.zeros_like(b) for b in base]
    spread: dict[tuple, np.ndarray] = {}  # one layer's inhibitor often acts on several layers
    for src in fm.inhibition:
        i_from, i_to = fm.index(src.source), fm.index(src.target)
        if i_from is None or i_to is None:
            continue
        key = (i_from, src.runs_out_at, src.spread_um)
        if key not in spread:
            d = src.released(base[i_from])
            if not uniform and d.ndim >= 2:
                d = gaussian_blur(d, src.spread_um / px_um)
            spread[key] = d
        d = spread[key]
        inhib[i_to] = inhib[i_to] + src.strength * d
    if any(m.by_rate for m in fm.layers):
        return [np.asarray(m.activity * np.exp(first_developer_inhibition(fm.inhibition, m.id) - i), np.float32)
                for m, i in zip(fm.layers, inhib, strict=True)]
    return [m.local * inhibition_factor(i) * m.tone_factor(b) for m, b, i in zip(fm.layers, base, inhib, strict=True)]


def typical_covering(fm: FilmModel) -> list[float]:
    """Per layer, ``covering`` for an even mid-grey: the scale that Monte Carlo is laid out for."""
    h = np.array([8.0 / fm.stock.box_iso])
    return [float(np.ravel(c)[0]) if np.size(c) else 0.0 for c in covering(fm, [neutral_phi(m, h) for m in fm.layers], 1.0, uniform=True)]


def analytic_layer(
    m: LayerModel, phis: list[np.ndarray], cover: np.ndarray, px_um: float,
    origin_px: tuple[int, int], seed: int, stream: int,
) -> np.ndarray:
    """Analytic-preview transmittance: exact mean and variance per pixel.

    The noise has the grains' own mean, variance and skewness (a few large grains make
    dark spots), and neighbouring pixels share the grains that lie across their edge.
    Both follow from the discs' geometry; nothing is blurred for looks.  Clumps that are not small against the pixel are
    placed one by one at fixed film positions and rasterised by area (see
    ``mc.render_clumps``); smaller clumps enter the per-pixel statistics.
    """
    lam, lam2 = m.coverage(phis, cover)
    lam64 = lam.astype(np.float64)
    h, w = lam.shape
    if m.clump is not None and explicit_needed(m.clump.radius, px_um):
        origin_um = (origin_px[0] * px_um, origin_px[1] * px_um)
        et, gmean = mc.render_clumps(m, lam64, px_um, origin_um, seed, stream)
        a_eff = np.where(lam64 > 1e-12, lam2 / np.maximum(lam64, 1e-12), 0.0)
        var = np.minimum(a_eff / (px_um * px_um) * gmean * m.aperture(lam64, px_um), et * (1.0 - et))
    else:
        et = m.mean_t(lam64)
        var = m.variance(lam, lam2, px_um * px_um)
    rel = var / np.maximum(et * et, 1e-300)
    z = _disc_noise(m.noise_radius, h, w, px_um, origin_px, seed, stream)
    return silver_grain(et, rel, m.third_moment(lam64, lam2, cover, px_um), z)


def _disc_noise(radius_um: float, h: int, w: int, px_um: float, origin_px: tuple[int, int], seed: int, stream: int) -> np.ndarray:
    """Standard normal field that is correlated as discs of this radius are in square pixels."""
    kernels = cloud_kernels(radius_um, px_um)
    if kernels is None:
        return normal_field(h, w, *origin_px, seed, stream)
    k = kernels[1]
    r = k.shape[0] // 2
    return convolve(normal_field(h + 2 * r, w + 2 * r, origin_px[0] - r, origin_px[1] - r, seed, stream), k)


def analytic_dye(
    m: LayerModel, phis: list[np.ndarray], cover: np.ndarray, px_um: float,
    origin_px: tuple[int, int], seed: int, stream: int,
) -> np.ndarray:
    """Analytic-preview dye amount per pixel, with the statistics of the real dye clouds.

    Dye lands where its cloud reaches, so clouds that cross pixel edges carry
    both image and grain into the neighbours (see ``dye.cloud_kernels``).  The
    noise is addressed by film position, so it doesn't depend on the ROI.
    """
    lam, lam2 = m.coverage(phis, cover)
    h, w = lam.shape
    ox, oy = origin_px
    stats = None
    if m.clump is not None and explicit_needed(m.clump.radius, px_um):
        s = mc.clump_density(m.clump, h, w, px_um, (ox * px_um, oy * px_um), seed, stream)
        q = lam * s / LN10
        var = m.amount_variance(lam, lam2 * s, px_um * px_um)[0]
    else:
        q = lam / np.float32(LN10)
        stats = m.picture_statistics(lam, lam2, cover, px_um)
        var = sum(m.amount_variance(lam, lam2, px_um * px_um)) if stats is None else stats[0]
    kernels = cloud_kernels(m.cloud, px_um)
    if kernels is None:
        z = normal_field(h, w, ox, oy, seed, stream)
    else:
        spread_k = kernels[0]
        r = spread_k.shape[0] // 2
        q = np.maximum(convolve(np.pad(q, r, mode="edge"), spread_k), 0.0)
        # big grains have big clouds and develop first: the noise reaches further in thin parts than in dense ones
        near, far = (cloud_kernels(max(v, m.cloud), px_um)[1] for v in m.reach_span)
        r = far.shape[0] // 2
        sd = np.pad(np.sqrt(var), r, mode="edge")
        white = sd * normal_field(h + 2 * r, w + 2 * r, ox - r, oy - r, seed, stream)
        num, var = convolve(white, far), np.maximum(convolve(sd * sd, far**2), 0.0)
        mixed = m.reach_span[1] > 1.1 * m.reach_span[0]
        cut = slice(d := r - near.shape[0] // 2, -d or None)
        if stats is not None:
            out = np.empty((h, w), np.float32)
            less = convolve(white[cut, cut], near) if mixed else np.zeros((1, 1), np.float32)
            dye_grain(np.asarray(q, np.float32), var, stats[1], num, less, stats[2], np.float32((near * far[cut, cut]).sum()), out)
            return out
        if mixed:
            share = m.far_share(lam).astype(np.float32)
            both = float((near * far[cut, cut]).sum())
            num = (share * num + (1 - share) * convolve(white[cut, cut], near)) / np.sqrt(share**2 + (1 - share) ** 2 + 2 * share * (1 - share) * both)
        z = num / np.sqrt(np.maximum(var, 1e-30))
    v = np.maximum(var, 1e-20)  # in single precision its power of 1.5 has to stay above zero
    y = skewed(z, m.third_moment(lam, lam2, cover, px_um) / LN10**3 / v / np.sqrt(v))
    return np.maximum(q + np.sqrt(var) * y, 0.0).astype(np.float32)


def transmittance(
    fm: FilmModel,
    phis: list[list[np.ndarray]],
    px_um: float,
    origin_px: tuple[int, int],
    seed: int,
    mode: str = "analytic_preview",
    check: Callable[[], None] | None = None,
    quality: float = 1.0,
    window: tuple[slice, slice] | None = None,
    grown: Callable[[float], None] | None = None,
) -> tuple[np.ndarray, dict]:
    """Total film transmittance: H×W for silver-only film, H×W×3 (scanner RGB) with dyes."""
    t, amounts, info = develop_layers(fm, phis, px_um, origin_px, seed, mode, check, quality,
                                      start=1.0 if fm.is_colour else 10.0 ** -fm.base_density, window=window, grown=grown)
    if fm.is_colour:
        out = np.empty((*t.shape, 3), np.float32)
        cut = window or (slice(None), slice(None))  # the edges of a tile are thrown away
        out[cut] = t[cut][..., None] * _dye_channels(fm, [a[cut] for a in amounts], px_um)
        t = out
    return t, info


def develop_layers(
    fm: FilmModel,
    phis: list[list[np.ndarray]],
    px_um: float,
    origin_px: tuple[int, int],
    seed: int,
    mode: str = "analytic_preview",
    check: Callable[[], None] | None = None,
    quality: float = 1.0,
    start: float = 1.0,
    stream: int = 0,
    window: tuple[slice, slice] | None = None,
    grown: Callable[[float], None] | None = None,
) -> tuple[np.ndarray, list[np.ndarray], dict]:
    """(silver transmittance × ``start``, dye amount per dye layer, info), without base and filters.

    ``window``: rows and columns that are needed.  The rest may be left empty.
    ``grown``: is told each share of the grain that is done.
    """
    covers = covering(fm, phis, px_um)
    h, w = phis[0][0].shape if phis and phis[0] else (0, 0)
    t = np.full((h, w), start, np.float32)
    info: dict = {}
    amounts = []
    typical = typical_covering(fm) if mode == "monte_carlo" else []
    grains = [mc.grains(m.pops) for m in fm.layers]  # how long a layer takes
    for li, (m, ph, cv) in enumerate(zip(fm.layers, phis, covers, strict=True)):
        if check is not None:
            check()
        if not m.pops:
            if m.is_dye:
                amounts.append(np.zeros((h, w), np.float32))
            continue
        part = mc.share_of(grown, grains[li] / (sum(grains) or 1.0))
        if mode == "monte_carlo":
            origin_um = (origin_px[0] * px_um, origin_px[1] * px_um)
            tl, info[m.id] = mc.render_layer(m, ph, cv, px_um, origin_um, seed, stream + li, check, quality, typical[li], window, part)
        elif m.is_dye:
            tl = analytic_dye(m, ph, cv, px_um, origin_px, seed, stream + li)
        else:
            tl = analytic_layer(m, ph, cv, px_um, origin_px, seed, stream + li)
        if mode != "monte_carlo" and part is not None:
            part(1.0)
        if m.is_dye:
            amounts.append(tl)
        else:
            t = t * tl
    return t, amounts, info


def _dye_channels(fm: FilmModel, amounts: list[np.ndarray], px_um: float | None = None) -> np.ndarray:
    """``px_um``: pixels of that size; None: a large uniform area."""
    dyes = [m for m in fm.layers if m.is_dye]
    inside = [partial(m.amount_in_cloud, side_um=px_um) for m in dyes] if fm.stock.optics.light_path else None
    return channel_transmittance(amounts, [m.spectra for m in dyes], fm.fixed_density, inside)


def mean_density(fm: FilmModel, log_h: np.ndarray, uniform: bool = True) -> tuple[np.ndarray, list[np.ndarray]]:
    """Large-area neutral density (incl. base) and per-layer densities vs log H.

    With dyes, the density is N×3 (scanner R, G, B) and a dye layer's own
    density is its dye amount.
    """
    h = 10.0 ** np.asarray(log_h, np.float64)
    phis = [neutral_phi(m, h) for m in fm.layers]
    covers = covering(fm, phis, 1.0, uniform=uniform)
    per = []
    for m, ph, cv in zip(fm.layers, phis, covers, strict=True):
        lam, _ = m.coverage(ph, cv)
        per.append(np.broadcast_to(m.lam_eff(lam) / LN10, h.shape))
    return layers_density(fm, per), per


def layers_density(fm: FilmModel, per: list[np.ndarray]) -> np.ndarray:
    """Total density from per-layer densities: N, or N×3 with dyes."""
    if not fm.is_colour:
        return fm.base_density + np.sum(per, axis=0)
    silver = sum((d for m, d in zip(fm.layers, per, strict=True) if not m.is_dye), np.zeros(np.shape(per[0])))
    t = _dye_channels(fm, [d for m, d in zip(fm.layers, per, strict=True) if m.is_dye])
    return silver[..., None] - np.log10(np.maximum(t, 1e-12).astype(np.float64))


def metered_grey_density(fm: FilmModel, push_stops: float = 0.0) -> np.ndarray:
    """Per channel (length 1 for B&W): density of a mid-grey metered for the film's rated, pushed speed."""
    ref = reference_curve(fm)
    return ref.at(ref.log_h_mid - push_stops * math.log10(2.0))


def scan_profile(fm: FilmModel) -> tuple[np.ndarray | None, str]:
    """(3×3 matrix on the scan's log exposures, note): the stock's colour profile for normally developed film.

    ``dyes``: each dye also absorbs in the other channels, and its mask cancels
    only part of that.  Moving one layer at a time along the neutral curve
    gives the share each layer has in each channel's change; the inverse of
    those shares turns the channels back into layers.  Rows add up to 1, so
    greys stay as they are.  What the couplers and the sensitivities do to
    colour is the film's character and stays in.
    """
    p = fm.stock.scan_profile
    if p is None or not fm.is_colour:
        return None, ""
    if p.mode == "matrix":
        return None if p.acts_on == "light" else np.array([p.r, p.g, p.b], float), ""
    if p.mode == "plate":
        return None, "a plate can't be seen by reflected light when its image is made of dyes"
    forms = list(dict.fromkeys(m.dye for m in fm.layers if m.is_dye))
    if len(forms) != 3:
        return None, "no scan profile: it needs three dyes"
    mid = math.log10(8.0 / fm.stock.box_iso)
    _, per = mean_density(fm, np.array([mid + GRADIENT_SPAN[0], mid, mid + GRADIENT_SPAN[1]]))
    share = np.empty((3, 3))
    for i, f in enumerate(forms):
        moved = [np.array([d[0], d[2]]) if m.dye == f else np.array([d[1], d[1]]) for m, d in zip(fm.layers, per, strict=True)]
        a, b = layers_density(fm, moved)
        share[:, i] = b - a
    total = share.sum(axis=1, keepdims=True)
    if (np.abs(total) < 1e-3).any():
        return None, "no scan profile: a channel doesn't respond"
    # order the layers by the channel each one mainly drives
    share = share / total
    order = [int(np.argmax(share[c])) for c in range(3)]
    if sorted(order) != [0, 1, 2] or np.linalg.cond(share) > 50:
        return None, "no scan profile: the dyes can't be told apart"
    return np.linalg.inv(share)[order], ""


def light_profile(fm: FilmModel) -> np.ndarray | None:
    """The stock's 3×3 matrix on the light of an inverted scan, if it has one."""
    p = fm.stock.scan_profile
    return np.array([p.r, p.g, p.b], float) if fm.is_colour and p is not None and p.mode == "matrix" and p.acts_on == "light" else None


def reference_curve(fm: FilmModel) -> ReferenceCurve:
    d, _ = mean_density(fm, REF_LOG_H)
    return ReferenceCurve(REF_LOG_H, d, math.log10(8.0 / fm.stock.box_iso))
