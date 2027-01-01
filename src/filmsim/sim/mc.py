"""Monte Carlo Boolean-model grain renderer (Newson et al. 2017 style), numba.

Grains are generated procedurally per (population, cell) from the hashed RNG,
never stored.  Film coordinates are in µm, so the same seed puts the same
grain at the same place on the film at any render scale or ROI.

Per tile of output pixels:

1. For every cell within reach of the tile, draw Poisson(n·cell²) grains with
   uniform positions and log-normal diameters.
2. Read the exposure φ at the grain centre (bilinear) and develop the grain
   with probability ``p = f + (1 − f)·P(k, qe·a·φ)``.  Reversal: the image is
   the grains that the first developer leaves, each with ``(1 − p)^activity``.
   Slide film developed as a negative (``rate`` 2): the ones it does develop.
3. Rasterise each developed grain as a disc of area c(x)·silver (silver =
   projected area × thickness: the crystal's volume) onto a sub-pixel grid
   (spacing ``sub_um``, a fraction of the smallest developed radius), counting
   the grains covering each sub-sample.  Pixel transmittance is the mean of
   τ^count (τ = grain transmittance; 0 = opaque) over its sub-samples, which
   is an exact area average, not a blur.
   Dye layers instead add up each grain's dye amount over its cloud (a disc
   of area π·R² + c·silver), and a pixel is the mean amount (see ``dye.py``).
4. Clumped grains (``grain.clumping``) are drawn around hashed clump centres,
   which ``render_clumps`` shares, so clumps sit at the same place in every
   mode.

CPU-parallel (a thread per tile).  ``gpu.py`` draws the same grains on a
graphics card where there is one.
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import replace

import numpy as np
from llvmlite import ir
from numba import njit, prange, types
from numba.core.typing.templates import signature
from numba.extending import intrinsic

from .. import parallel
from . import gpu
from .grain import LN10, SIZE_TAIL_SIGMAS, coupler_supply, develop_probability, lognormal_mu
from .rng import key, normal, poisson, uniform

LOG = logging.getLogger(__name__)
WATCH_S = 0.05
MAX_SUBSAMPLES_PER_PX = 16384
INV_LN10 = 1.0 / math.log(10.0)


@njit(cache=True, inline="always")
def _bilinear(img, fy, fx):
    h, w = img.shape
    fy = min(max(fy, 0.0), h - 1.0)
    fx = min(max(fx, 0.0), w - 1.0)
    y0 = int(fy)
    x0 = int(fx)
    y1 = min(y0 + 1, h - 1)
    x1 = min(x0 + 1, w - 1)
    ty = fy - y0
    tx = fx - x0
    a = img[y0, x0] * (1 - tx) + img[y0, x1] * tx
    b = img[y1, x0] * (1 - tx) + img[y1, x1] * tx
    return a * (1 - ty) + b * ty


CLOUD_SUB = 0.4  # finer sub-samples for dye clouds than for opaque grains
CLUMP_STREAM = 900_000
POPULATION_STREAMS = 1000  # random streams of populations that are drawn on their own
OFFSPRING_STREAM = 1_000_000
OFFSPRING_STRIDE = 1 << 22  # RNG indices per clump (≤ 500k grains per population per clump)


def clump_cell(radius_um: float) -> float:
    """Cell size of the hashed clump-centre grid (shared by every renderer)."""
    return max(1.0, 2.0 * radius_um)


@njit(cache=True, inline="always")
def _grain(buf, amt, cloud, k, base, gx, gy, p, phi, cover, act, mu, sg, dcap, qe, kdev, fog, thick, rate,
           px_um, ox_um, oy_um, fx0, fy0, fx1, fy1, sub, bh, bw):
    """Develop one grain and, if developed, rasterise its disc.

    Silver (``cloud`` < 0) counts discs in ``buf``; dye adds each cloud's
    density to ``amt``.
    """
    d = math.exp(mu[p] + sg[p] * normal(k, base // 2 + 1))
    if d > dcap[p]:
        d = dcap[p]
    # exposure at the grain centre (pixel centres at (i + 0.5)·px)
    ix = (gx - ox_um) / px_um - 0.5
    iy = (gy - oy_um) / px_um - 0.5
    ph = _bilinear(phi[p], iy, ix)
    a = 0.785398163397 * d * d
    pd = fog[p] + (1.0 - fog[p]) * develop_probability(kdev[p], qe[p] * a * ph)
    u = uniform(k, base + 4)
    if rate:  # 1: keep what the first developer leaves (reversal), 2: what it develops
        if (u < 1.0 - max(1.0 - pd, 0.0) ** _bilinear(act, iy, ix)) == (rate == 1):
            return
    elif u >= pd:
        return
    c = _bilinear(cover, iy, ix)
    if c <= 0.0:
        return
    t = thick[p] if thick[p] > 0.0 else d  # thickness: shared (tabular) or own diameter (cubic)
    r = 0.5 * d * math.sqrt(c * t)  # developed disc: area c · (π/4)d² · thickness
    dens = 0.0
    if cloud >= 0.0:
        grain2 = r * r
        r2c = cloud * cloud + grain2
        dens = grain2 / r2c * INV_LN10  # dye amount c·s/ln 10 over the cloud's area
        r = math.sqrt(r2c)
    if gx + r < fx0 or gx - r > fx1 or gy + r < fy0 or gy - r > fy1:
        return
    r2 = r * r
    jy0 = max(0, int(math.ceil((gy - r - fy0) / sub - 0.5)))
    jy1 = min(bh - 1, int(math.floor((gy + r - fy0) / sub - 0.5)))
    jx0 = max(0, int(math.ceil((gx - r - fx0) / sub - 0.5)))
    jx1 = min(bw - 1, int(math.floor((gx + r - fx0) / sub - 0.5)))
    for jy in range(jy0, jy1 + 1):
        dy = fy0 + (jy + 0.5) * sub - gy
        dy2 = dy * dy
        if dy2 > r2:
            continue
        for jx in range(jx0, jx1 + 1):
            dx = fx0 + (jx + 0.5) * sub - gx
            if dx * dx + dy2 <= r2:
                if cloud >= 0.0:
                    amt[jy, jx] += dens
                elif buf[jy, jx] < 255:
                    buf[jy, jx] += 1


@intrinsic
def _flag(typingctx, address):
    """The integer at this address, read anew every time.  An ordinary read is moved out of the loop, as nothing in there changes it."""
    def codegen(context, builder, signature, args):
        return builder.load_atomic(builder.inttoptr(args[0], ir.IntType(64).as_pointer()), "monotonic", 8)

    return signature(types.int64, types.intp), codegen


@intrinsic
def _bare(typingctx, a):
    """The same array, without numba counting who uses it.  Ten threads that count, for every grain, take seven times as long."""
    def codegen(context, builder, signature, args):
        out = context.make_array(signature.return_type)(context, builder, value=args[0])
        out.meminfo, out.parent = out.meminfo.type(None), out.parent.type(None)
        return out._getvalue()

    return signature(a, a), codegen


@njit(cache=True, nogil=True)
def _render_tiles(
    phi, cover, act, n, mu, sg, dcap, qe, kdev, fog, thick, rate,
    px_um, ox_um, oy_um, seed, layer, ss, tile_px, cell_um, rmax_um,
    clumped, lp, crad, ccell, mu_off, tpow, cloud,
    todo, out, stop, finished,
):
    P = phi.shape[0]
    H, W = cover.shape
    phi, cover, act, n, mu, sg, dcap = _bare(phi), _bare(cover), _bare(act), _bare(n), _bare(mu), _bare(sg), _bare(dcap)
    qe, kdev, fog, thick, mu_off, tpow = _bare(qe), _bare(kdev), _bare(fog), _bare(thick), _bare(mu_off), _bare(tpow)
    ntx = (W + tile_px - 1) // tile_px
    sub = px_um / ss
    for nth in range(todo.shape[0]):
        t = todo[nth]
        ty = t // ntx
        tx = t - ty * ntx
        py0 = ty * tile_px
        px0 = tx * tile_px
        th = min(tile_px, H - py0)
        tw = min(tile_px, W - px0)
        if th <= 0 or tw <= 0 or _flag(stop):
            continue
        bh = th * ss
        bw = tw * ss
        dye = cloud >= 0.0
        own = np.zeros((1, 1) if dye else (bh, bw), np.uint8), np.zeros((bh, bw) if dye else (1, 1), np.float32)
        buf, amt = _bare(own[0]), _bare(own[1])
        fx0 = ox_um + px0 * px_um
        fy0 = oy_um + py0 * px_um
        fx1 = fx0 + tw * px_um
        fy1 = fy0 + th * px_um
        cx_lo = int(math.floor((fx0 - rmax_um) / cell_um))
        cx_hi = int(math.floor((fx1 + rmax_um) / cell_um))
        cy_lo = int(math.floor((fy0 - rmax_um) / cell_um))
        cy_hi = int(math.floor((fy1 + rmax_um) / cell_um))
        for p in range(P):
            lam_cell = n[p] * cell_um * cell_um
            if lam_cell <= 0.0:
                continue
            for cy in range(cy_lo, cy_hi + 1):
                for cx in range(cx_lo, cx_hi + 1):
                    if _flag(stop):
                        break
                    k = key(seed, layer * 64 + p, cx, cy)
                    cnt = poisson(lam_cell, k, 0)
                    for i in range(cnt):
                        base = 8 * (i + 1)
                        gx = (cx + uniform(k, base)) * cell_um
                        gy = (cy + uniform(k, base + 1)) * cell_um
                        _grain(buf, amt, cloud, k, base, gx, gy, p, phi, cover, act, mu, sg, dcap, qe, kdev, fog, thick, rate,
                               px_um, ox_um, oy_um, fx0, fy0, fx1, fy1, sub, bh, bw)
        if clumped:
            # clumped grains: Poisson(μ_p) per clump, uniform over a disc of radius R
            reach = crad + rmax_um
            qx_lo = int(math.floor((fx0 - reach) / ccell))
            qx_hi = int(math.floor((fx1 + reach) / ccell))
            qy_lo = int(math.floor((fy0 - reach) / ccell))
            qy_hi = int(math.floor((fy1 + reach) / ccell))
            for qy in range(qy_lo, qy_hi + 1):
                for qx in range(qx_lo, qx_hi + 1):
                    if _flag(stop):
                        break
                    kp = key(seed, CLUMP_STREAM + layer, qx, qy)
                    npar = poisson(lp * ccell * ccell, kp, 0)
                    for c in range(npar):
                        cxp = (qx + uniform(kp, 2 * c + 2)) * ccell
                        cyp = (qy + uniform(kp, 2 * c + 3)) * ccell
                        if cxp + reach < fx0 or cxp - reach > fx1 or cyp + reach < fy0 or cyp - reach > fy1:
                            continue
                        for p in range(P):
                            if mu_off[p] <= 0.0:
                                continue
                            kk = key(seed, OFFSPRING_STREAM + layer * 64 + p, qx, qy)
                            off = (c + 1) * OFFSPRING_STRIDE
                            cnt = poisson(mu_off[p], kk, off)
                            for i in range(cnt):
                                base = off + 8 * (i + 1)
                                rr = crad * math.sqrt(uniform(kk, base))
                                ang = 6.283185307179586 * uniform(kk, base + 1)
                                gx = cxp + rr * math.cos(ang)
                                gy = cyp + rr * math.sin(ang)
                                _grain(buf, amt, cloud, kk, base, gx, gy, p, phi, cover, act, mu, sg, dcap, qe, kdev, fog, thick, rate,
                                       px_um, ox_um, oy_um, fx0, fy0, fx1, fy1, sub, bh, bw)
        inv = 1.0 / (ss * ss)
        for yy in range(th):
            for xx in range(tw):
                s = 0.0
                for a2 in range(ss):
                    row = yy * ss + a2
                    for b2 in range(ss):
                        if dye:
                            s += amt[row, xx * ss + b2]
                        else:
                            s += tpow[buf[row, xx * ss + b2]]  # τ^(grains covering)
                out[py0 + yy, px0 + xx] = s * inv
        finished[nth] = len(own) - 1  # 1.  Until here they are needed, which numba can't see


def plan(px_um: float, min_radius_um: float, w: int, h: int, quality: float = 1.0) -> tuple[int, int, float]:
    """(subsamples per pixel side, tile size in px, sub-sample spacing in µm).

    Sub-samples are spaced at about 0.7 × the smallest mean developed radius
    (÷ quality).  That is fine enough that area quantisation adds only a few
    percent to the grain variance.
    """
    target = max(0.05, 0.7 * min_radius_um / max(quality, 1e-3))
    ss = max(1, math.ceil(px_um / target))
    ss = min(ss, int(math.isqrt(MAX_SUBSAMPLES_PER_PX)))
    tile = max(1, min(64, 1024 // ss))
    return ss, tile, px_um / ss


def grains(pops) -> float:
    return float(sum(p.per_um2 for p in pops))


def share_of(grown: Callable[[float], None] | None, share: float) -> Callable[[float], None] | None:
    """For a part of the work, which counts from 0 to 1 itself."""
    return None if grown is None else lambda s: grown(s * share)


def render_layer(
    layer_model,
    phis: list[np.ndarray],
    cover: np.ndarray,
    px_um: float,
    origin_um: tuple[float, float],
    seed: int,
    layer_index: int,
    check: Callable[[], None] | None = None,
    quality: float = 1.0,
    typical: float | None = None,
    window: tuple[slice, slice] | None = None,
    grown: Callable[[float], None] | None = None,
) -> tuple[np.ndarray, dict]:
    """Monte Carlo transmittance of a silver layer, or mean dye amount of a dye layer.  Returns (field, info).

    ``cover``: from ``pipeline.covering``, so the first developer's activity for reversal and cross-processed slides.
    ``typical``: covering factor that the cells and sub-samples are laid out for.  It must not depend on the
    picture, or two parts of a frame would get different grains (None: the median of ``cover``).
    ``window``: rows and columns that are needed; the rest may be left empty.
    ``grown``: is told each share of the layer that is done.
    """
    dye = layer_model.is_dye
    pops = layer_model.pops
    h, w = cover.shape
    if any(layer_model.limited(p) for p in pops):  # each population has couplers of its own
        total, info = np.zeros((h, w), np.float32), {}
        for j, (p, phi) in enumerate(zip(pops, phis, strict=True)):
            alone = replace(layer_model, pops=[replace(p, dye_limit=0.0)])
            q, one = render_layer(alone, [phi], cover, px_um, origin_um, seed, layer_index + POPULATION_STREAMS * (j + 1), check, quality, typical, window,
                                  share_of(grown, grains([p]) / grains(pops)))
            if layer_model.limited(p):
                # the couplers run out with the dye expected here: with that of each pixel, tones would depend on the pixel size
                want = replace(alone, luts=[layer_model.luts[j]]).coverage([phi], cover)[0]
                x = layer_model.run_out(p, want)
                q = want / LN10 * coupler_supply(x) + (q - want / LN10) * np.exp(-x)
            total += q
            info |= one | {"under_resolved": one["under_resolved"] or info.get("under_resolved", False)}
        return total, info
    out = np.zeros((h, w), np.float32) if dye else np.ones((h, w), np.float32)
    if not pops:
        return out, {}
    phi = np.ascontiguousarray(np.stack([np.asarray(p, np.float32) for p in phis]))
    cover = np.ascontiguousarray(cover, dtype=np.float32)
    act = np.ones((1, 1), np.float32)
    if layer_model.by_rate:
        act, cover = cover, np.full((h, w), layer_model.covering, np.float32)
    rate = (1 if layer_model.reversal else 2) if layer_model.by_rate else 0
    n = np.array([p.per_um2 for p in pops], np.float64)
    cl = layer_model.clump
    if cl is not None:
        mu_off = cl.f * n / cl.lp  # clumped grains of each population per clump
        n = n * (1.0 - cl.f)  # the rest, spread at random
        clumped, lp, crad, ccell = True, cl.lp, cl.radius, clump_cell(cl.radius)
    else:
        mu_off = np.zeros_like(n)
        clumped, lp, crad, ccell = False, 0.0, 0.0, 1.0
    tau = 1.0 - float(layer_model.opacity)
    tpow = np.power(tau, np.arange(256, dtype=np.float64)) if tau > 0 else np.r_[1.0, np.zeros(255)]
    sg = np.array([p.log_sigma for p in pops], np.float64)
    mu = np.array([lognormal_mu(p.mean_d, p.log_sigma) for p in pops], np.float64)
    dcap = np.exp(mu + SIZE_TAIL_SIGMAS * sg)
    qe = np.array([p.qe for p in pops], np.float64)
    kdev = np.array([p.k for p in pops], np.float64)
    fog = np.array([p.fog for p in pops], np.float64)
    cmax = float(cover.max()) if cover.size else 0.0
    if layer_model.by_rate:
        typical = layer_model.covering
    ctyp = max(typical if typical is not None else float(np.median(cover)) if cover.size else 0.0, 1e-6)
    thick = np.array([p.thickness for p in pops], np.float64)  # 0 = cubic
    thick_max = np.where(thick > 0, thick, dcap)
    rmax = float((0.5 * dcap * np.sqrt(max(cmax, 1e-6) * thick_max)).max())
    rtyp = float((0.5 * dcap * np.sqrt(ctyp * thick_max)).max())
    rmin = float(min(0.5 * p.mean_d * math.sqrt(ctyp * (p.thickness or p.mean_d)) for p in pops))
    if dye:  # clouds are drawn at their own radius, finely enough to keep each one's dye amount
        rmax = math.hypot(rmax, layer_model.cloud_radius)
        rtyp = math.hypot(rtyp, layer_model.cloud_radius)
        rmin = math.hypot(rmin, layer_model.cloud_radius) * CLOUD_SUB
    ss, tile, sub = plan(px_um, rmin, w, h, quality)
    under = sub > 1.5 * rmin
    cell = max(1.0, 2.0 * rtyp)
    ntx = (w + tile - 1) // tile
    rows, cols = window or (slice(0, h), slice(0, w))
    todo = np.array([ty * ntx + tx for ty in range(rows.start // tile, (rows.stop + tile - 1) // tile)
                     for tx in range(cols.start // tile, (cols.stop + tile - 1) // tile)], np.int64)
    info = {"subsamples": ss, "sub_um": sub, "tile_px": tile, "cell_um": cell, "under_resolved": under}
    if gpu.available():
        try:
            gpu.render_layer(phi, cover, act, n, mu, sg, dcap, qe, kdev, fog, thick, rate, float(px_um),
                             (float(origin_um[0]), float(origin_um[1])), int(seed), int(layer_index), int(ss), float(cell), float(rmax), float(rtyp),
                             (lp, crad, ccell, mu_off) if clumped else None, tpow, float(layer_model.cloud_radius) if dye else -1.0,
                             (rows, cols), out, check, grown)
            return out, info | {"gpu": True}
        except gpu.device_errors() as e:  # out of memory, or the card was taken away: carry on without it
            LOG.warning("GPU failed, using the CPU: %s", e)
    finished = np.zeros(len(todo), np.uint8)
    with _watching(check, grown, finished) as stop:
        parallel.each(lambda i: _render_tiles(
            phi, cover, act, n, mu, sg, dcap, qe, kdev, fog, thick, rate,
            float(px_um), float(origin_um[0]), float(origin_um[1]), int(seed), int(layer_index),
            int(ss), int(tile), float(cell), float(rmax),
            clumped, float(lp), float(crad), float(ccell), mu_off, tpow,
            float(layer_model.cloud_radius) if dye else -1.0,
            todo[i : i + 1], out, stop, finished[i : i + 1],
        ), range(len(todo)), long=True)
    return out, info


@contextmanager
def _watching(check: Callable[[], None] | None, grown: Callable[[float], None] | None, finished: np.ndarray):
    """The address of a flag for the kernel. It goes up when ``check`` raises, which then comes out at the end.

    With large pixels a single tile can take a minute, so asking between calls would be too late.
    ``grown`` is told how many tiles are ``finished``.
    """
    stop = np.zeros(1, np.int64)
    if check is None and grown is None:
        yield stop.ctypes.data
        return
    if check is not None:
        check()
    done, raised, told = threading.Event(), [], 0

    def tell():
        nonlocal told
        if grown is not None and (n := int(finished.sum())) > told:
            grown((n - told) / len(finished))
            told = n

    def watch():
        while not done.wait(WATCH_S):
            try:
                if check is not None:
                    check()
                tell()
            except BaseException as e:  # noqa: BLE001 - raised again below, in the thread that renders
                raised.append(e)
                stop[0] = 1
                return

    w = threading.Thread(target=watch, daemon=True)
    w.start()
    try:
        yield stop.ctypes.data
    finally:
        done.set()
        w.join()
    if raised:
        raise raised[0]
    tell()


# ------------------------------------------------------- explicit clumps (analytic)


@parallel.njit()
def _clump_tiles(lam, f, m, lp, crad, ccell, seed, layer, px_um, ox_um, oy_um, ss, tile_px,
                 gx_step, gtab, opac, tile_lo, tile_hi, out_t, out_g):
    """Per pixel: mean of exp(−s_k Λ) and of g(s_k Λ) over sub-samples, k = clumps covering."""
    H, W = lam.shape
    ntx = (W + tile_px - 1) // tile_px
    sub = px_um / ss
    ng = gtab.shape[0]
    for t in prange(tile_lo, tile_hi):
        ty = t // ntx
        tx = t - ty * ntx
        py0 = ty * tile_px
        px0 = tx * tile_px
        th = min(tile_px, H - py0)
        tw = min(tile_px, W - px0)
        if th <= 0 or tw <= 0:
            continue
        bh = th * ss
        bw = tw * ss
        cnt = np.zeros((bh, bw), np.int32)
        fx0 = ox_um + px0 * px_um
        fy0 = oy_um + py0 * px_um
        fx1 = fx0 + tw * px_um
        fy1 = fy0 + th * px_um
        qx_lo = int(math.floor((fx0 - crad) / ccell))
        qx_hi = int(math.floor((fx1 + crad) / ccell))
        qy_lo = int(math.floor((fy0 - crad) / ccell))
        qy_hi = int(math.floor((fy1 + crad) / ccell))
        r2 = crad * crad
        for qy in range(qy_lo, qy_hi + 1):
            for qx in range(qx_lo, qx_hi + 1):
                kp = key(seed, CLUMP_STREAM + layer, qx, qy)
                npar = poisson(lp * ccell * ccell, kp, 0)
                for c in range(npar):
                    cxp = (qx + uniform(kp, 2 * c + 2)) * ccell
                    cyp = (qy + uniform(kp, 2 * c + 3)) * ccell
                    if cxp + crad < fx0 or cxp - crad > fx1 or cyp + crad < fy0 or cyp - crad > fy1:
                        continue
                    jy0 = max(0, int(math.ceil((cyp - crad - fy0) / sub - 0.5)))
                    jy1 = min(bh - 1, int(math.floor((cyp + crad - fy0) / sub - 0.5)))
                    jx0 = max(0, int(math.ceil((cxp - crad - fx0) / sub - 0.5)))
                    jx1 = min(bw - 1, int(math.floor((cxp + crad - fx0) / sub - 0.5)))
                    for jy in range(jy0, jy1 + 1):
                        dy = fy0 + (jy + 0.5) * sub - cyp
                        dy2 = dy * dy
                        if dy2 > r2:
                            continue
                        for jx in range(jx0, jx1 + 1):
                            dx = fx0 + (jx + 0.5) * sub - cxp
                            if dx * dx + dy2 <= r2:
                                cnt[jy, jx] += 1
        inv = 1.0 / (ss * ss)
        for yy in range(th):
            for xx in range(tw):
                L = lam[py0 + yy, px0 + xx]
                st = 0.0
                sgv = 0.0
                for a2 in range(ss):
                    row = yy * ss + a2
                    for b2 in range(ss):
                        x = ((1.0 - f) + f * cnt[row, xx * ss + b2] / m) * L
                        st += math.exp(-opac * x)
                        u = x / gx_step
                        i0 = int(u)
                        if i0 >= ng - 1:
                            sgv += gtab[ng - 1]
                        else:
                            fr = u - i0
                            sgv += gtab[i0] * (1.0 - fr) + gtab[i0 + 1] * fr
                out_t[py0 + yy, px0 + xx] = st * inv
                out_g[py0 + yy, px0 + xx] = sgv * inv


def clump_density(cl, h: int, w: int, px_um: float, origin_um: tuple[float, float], seed: int, layer_index: int) -> np.ndarray:
    """Per pixel: mean grain-density factor s_k from the clumps placed one by one.

    ``_clump_tiles`` averages exp(−o·s_k·Λ); at a tiny o that gives s_k itself.
    Uses the clumps' own radius: the dye clouds are spread afterwards.
    """
    o = 1e-6
    ss = min(32, max(1, math.ceil(px_um / (cl.radius / 3.0))))
    tile = max(1, min(64, 1024 // ss))
    out_t = np.empty((h, w), np.float64)
    out_g = np.empty((h, w), np.float64)
    ntiles = ((h + tile - 1) // tile) * ((w + tile - 1) // tile)
    _clump_tiles(np.ones((h, w), np.float64), cl.f, cl.lp * math.pi * cl.radius**2, cl.lp, cl.radius, clump_cell(cl.radius), int(seed),
                 int(layer_index), float(px_um), float(origin_um[0]), float(origin_um[1]), int(ss), int(tile),
                 1.0, np.zeros(2), o, 0, ntiles, out_t, out_g)
    return -np.log(out_t) / o


def render_clumps(layer_model, lam: np.ndarray, px_um: float, origin_um: tuple[float, float],
                  seed: int, layer_index: int) -> tuple[np.ndarray, np.ndarray]:
    """Clumps placed one by one (same positions as Monte Carlo), grains statistical.

    Returns, per pixel, the mean transmittance given the clumps and the mean
    grain-variance density g (multiply by a_eff/A for the pixel variance).
    Sub-samples are a third of the clump radius apart: area, not blur.
    """
    cl = layer_model.clump
    h, w = lam.shape
    ss = min(32, max(1, math.ceil(px_um / (cl.radius_eff / 3.0))))
    tile = max(1, min(64, 1024 // ss))
    xs = np.linspace(0.0, 60.0, 6001)
    gtab = np.ascontiguousarray(layer_model.local_g(xs), dtype=np.float64)
    out_t = np.empty((h, w), np.float64)
    out_g = np.empty((h, w), np.float64)
    ntiles = ((h + tile - 1) // tile) * ((w + tile - 1) // tile)
    _clump_tiles(np.ascontiguousarray(lam, dtype=np.float64), cl.f, cl.m, cl.lp, cl.radius_eff,
                 clump_cell(cl.radius), int(seed), int(layer_index), float(px_um),
                 float(origin_um[0]), float(origin_um[1]), int(ss), int(tile),
                 float(xs[1] - xs[0]), gtab, float(layer_model.opacity), 0, ntiles, out_t, out_g)
    return out_t, out_g
