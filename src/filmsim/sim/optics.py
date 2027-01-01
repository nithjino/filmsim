"""Light spread inside the film: per-layer MTF and halation (optional).

Both are switched by the stock's ``optics`` flags: on for the films made from a datasheet, otherwise off by default.
They act on the *exposure* (photons per µm² of film), before any grain is
developed.  Grain itself is never blurred.

**MTF, derived.**  Light scatters as it goes down through the emulsion, so a
layer is softer the deeper it lies.  Frieser's form
``M(f) = 1 / (1 + (π K f / 2.3)²)``, with K = ``SCATTER`` × the depth of the
layer's lower face below the film surface (every layer above counts, spacers
included), or a layer's own ``scatter_um``.  A single 10 µm emulsion reaches 50% near 49 cycles/mm, typical of
a fast B&W film.  **Sampled** uses the given points.

**Halation, derived.**  Light that passes the emulsion enters the base as
diffuse (Lambertian) light, reflects off the back, and lands at
``r = 2 t tan θ``.  Beyond the critical angle the back reflects everything,
which makes the classic ring at about 1.8 × the base thickness (1.5 × for polyester).  Below it,
Fresnel's reflectance for unpolarised light applies, scaled to ``back_reflectance`` straight on.  Antihalation of strength s:

* ``dyed_base``: absorbs on the way, ``(1 − s)^(1/cos θ)``;
* ``remjet``: an index-matched black backing, so there is no total
  reflection, and ``1 − s`` of the rest;
* ``none``: ignored.

**Explicit** is a Gaussian of σ = ``spread_um`` and total ``strength``.

**Which layers it reaches.**  The returning light has passed every filter once
and passes the filters below a layer again, so a yellow filter keeps halation
out of the blue layer above it.  Emulsion layers absorb too: together they let
``EMULSION_TRANSMITTANCE`` through, shared out by thickness, so the bottom
(usually red) layer catches the most.  ``φ_r`` is that returning exposure; for
a single layer without filters it equals the direct exposure φ.

The spread is normalised, ``(φ + h · K∗φ_r) / (1 + h·ρ)`` with ρ = φ_r/φ for
grey: a uniform grey area keeps its exposure, because box speed is measured on
film that has its halation.

**Accurate light path** (``optics.light_path``): emulsions absorb by wavelength
(``emulsion.stack_transmittances``).  ``φ_r`` then holds all of the absorption, down and
up again, and EMULSION_TRANSMITTANCE isn't used: the glow's strength and
colour follow from the layers.

TODO(physics): SCATTER and EMULSION_TRANSMITTANCE are plausible constants,
not measurements.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from .. import fast, parallel
from ..schema.models import EmulsionLayer, Stock

BASE_INDEX = {"acetate": 1.5, "polyester": 1.64}
EMULSION_TRANSMITTANCE = 0.3  # share of the light that reaches the base
SCATTER = 1.5  # Frieser K per µm of depth
MAX_PAD_PX = 1500


def j0(x: np.ndarray) -> np.ndarray:
    """Bessel J0 (Abramowitz & Stegun 9.4.1 and 9.4.3, error < 1e-7)."""
    x = np.abs(np.asarray(x, np.float64))
    t = np.minimum(x / 3.0, 1.0) ** 2
    small = 1 + t * (-2.2499997 + t * (1.2656208 + t * (-0.3163866 + t * (0.0444479 + t * (-0.0039444 + t * 0.0002100)))))
    u = 3.0 / np.maximum(x, 3.0)
    amp = 0.79788456 + u * (-0.00000077 + u * (-0.00552740 + u * (-0.00009512 + u * (0.00137237 + u * (-0.00072805 + u * 0.00013558)))))
    ph = x - 0.78539816 + u * (-0.04166397 + u * (-0.00003954 + u * (0.00262573 + u * (-0.00054125 + u * (-0.00029333 + u * 0.00013558)))))
    return np.where(x <= 3.0, small, amp * np.cos(ph) / np.sqrt(np.maximum(x, 3.0)))


def base_index(stock: Stock) -> float:
    name = stock.base.material.lower()
    return BASE_INDEX["polyester" if any(k in name for k in ("polyester", "estar", "pet")) else "acetate"]


def fresnel(theta: np.ndarray, n: float) -> np.ndarray:
    """Reflectance inside the base (index n) at its border with air, unpolarised, 1 beyond the critical angle."""
    c, s = np.cos(theta), n * np.sin(theta)
    out = np.sqrt(np.maximum(1.0 - s * s, 0.0))
    r = 0.5 * (((n * c - out) / (n * c + out)) ** 2 + ((c - n * out) / (c + n * out)) ** 2)
    return np.where(s >= 1.0, 1.0, r)


def halation_rays(stock: Stock) -> tuple[np.ndarray, np.ndarray]:
    """Derived halation: landing radii (µm) and the share of light arriving there."""
    base = stock.base
    th = (np.arange(600) + 0.5) / 600 * math.radians(86.0)
    w = 2 * np.sin(th) * np.cos(th) * (th[1] - th[0])  # Lambertian
    s = 0.0 if base.antihalation.type == "none" else base.antihalation.strength
    n = base_index(stock)
    refl = np.minimum(fresnel(th, n) * base.halation.back_reflectance / ((n - 1.0) / (n + 1.0)) ** 2, 1.0)
    if base.antihalation.type == "remjet":
        refl = np.full_like(th, base.halation.back_reflectance * (1.0 - s))
    else:
        refl[np.sin(th) > 1.0 / n] = 1.0
        refl *= (1.0 - s) ** (1.0 / np.cos(th))
    reach = 1.0 if stock.optics.light_path else EMULSION_TRANSMITTANCE
    return 2.0 * base.thickness_um * np.tan(th), reach * w * refl


def halation_strength(stock: Stock) -> float:
    hal = stock.base.halation
    return hal.strength if hal.mode == "explicit" else float(halation_rays(stock)[1].sum())


def return_share(stock: Stock) -> dict[str, float]:
    """Share of the returning light left after the emulsion layers below each layer."""
    ems = [lay for lay in stock.layers if isinstance(lay, EmulsionLayer)]
    total = sum(lay.thickness_um for lay in ems)
    out, below = {}, 0.0
    for lay in reversed(ems):
        out[lay.id] = EMULSION_TRANSMITTANCE ** (below / total) if total > 0 else 1.0
        below += lay.thickness_um
    return out


@lru_cache(maxsize=8)
def _rays_transfer(r: bytes, w: bytes, f: bytes) -> np.ndarray:
    """Transfer of light that lands in rings of radius r with weight w.  Kept: it takes a tenth of a second, and only the film and the size of the picture change it."""
    r, w, f = np.frombuffer(r), np.frombuffer(w), np.frombuffer(f)
    out = np.concatenate([j0(2 * math.pi * c[:, None] * r[None, :]) @ w for c in np.array_split(f, max(1, f.size // 1000))])
    out.flags.writeable = False  # everyone gets the same one
    return out


def halation_kernel(stock: Stock, f: np.ndarray) -> tuple[np.ndarray, float]:
    """(h·K̂(f), h): the returning light's transfer and total, at spatial frequencies f (cycles/µm)."""
    hal = stock.base.halation
    if hal.mode == "explicit":
        h = hal.strength
        back = h * np.exp(-2.0 * (math.pi * hal.spread_um * f) ** 2)
    else:
        r, w = halation_rays(stock)
        h = float(w.sum())
        back = _rays_transfer(r.tobytes(), w.tobytes(), np.asarray(f, np.float64).tobytes()).reshape(np.shape(f))
    return back, h


def layer_depth(stock: Stock, layer_id: str) -> float:
    """Depth (µm) of a layer's lower face below the film surface."""
    z = 0.0
    for lay in stock.layers:
        z += lay.thickness_um
        if lay.id == layer_id:
            break
    return z


def mtf(stock: Stock, layer: EmulsionLayer, f: np.ndarray) -> np.ndarray:
    """Layer MTF at spatial frequencies f (cycles/µm)."""
    if layer.mtf.mode == "sampled":
        pts = sorted((x * 1e-3, y) for x, y in layer.mtf.points)
        if not pts:
            return np.ones_like(f)
        xs, ys = np.array(pts, float).T
        if xs[0] > 0:
            xs, ys = np.r_[0.0, xs], np.r_[1.0, ys]
        else:
            ys = np.r_[1.0, ys[1:]]  # a uniform area keeps its exposure
        m = np.interp(f, xs, ys)
        # past the last point: roll off as Frieser's curve does
        return np.maximum(np.where(f > xs[-1], ys[-1] * (xs[-1] / np.maximum(f, 1e-12)) ** 2, m), 0.0)
    k = layer.mtf.scatter_um or SCATTER * layer_depth(stock, layer.id)
    return 1.0 / (1.0 + (math.pi * k * f / 2.3) ** 2)


def _reach_um(stock: Stock) -> float:
    r = 0.0
    if stock.optics.mtf:
        r = max(r, 100.0)
    if stock.optics.halation:
        hal = stock.base.halation
        r = max(r, 3.0 * hal.spread_um if hal.mode == "explicit" else 8.0 * stock.base.thickness_um)
    return r


def _fast_size(n: int) -> int:
    while True:
        m = n
        for p in (2, 3, 5):
            while m % p == 0:
                m //= p
        if m == 1:
            return n
        n += 1


def spread(
    phis: list[list[np.ndarray]], stock: Stock, px_um: float, check=None,
    returning: list[list[tuple[np.ndarray, float]]] | None = None,
) -> list[list[np.ndarray]]:
    """Apply the enabled light spread to every population's photon density.

    ``phis`` is per emulsion layer, top to bottom, as from ``pipeline.exposure``.
    ``returning`` holds, per population, the exposure from light coming back
    from the base and its ratio ρ for grey (``pipeline.returning_exposure``).
    Without it, the returning light exposes every layer like the direct light.
    """
    opt = stock.optics
    if not (opt.mtf or opt.halation) or not phis or not phis[0]:
        return phis
    h, w = phis[0][0].shape
    pad = min(int(math.ceil(_reach_um(stock) / px_um)), MAX_PAD_PX)
    nh, nw = _fast_size(h + 2 * pad), _fast_size(w + 2 * pad)
    fy = np.fft.fftfreq(nh, px_um)[:, None]
    fx = np.fft.rfftfreq(nw, px_um)[None, :]
    f = np.empty((nh, nw // 2 + 1), np.float32)

    def frequencies(s):
        f[s] = np.hypot(fy[s], fx)

    parallel.strips(frequencies, nh, f.size)
    f_max = float(f.max())
    # dense at low frequencies, where the halation transfer has structure
    knee = min(f_max, 0.1)
    grid = np.r_[np.linspace(0.0, knee, 4000), np.linspace(knee, f_max, 1001)[1:]] if f_max > knee else np.linspace(0.0, f_max, 4000)
    back, strength = halation_kernel(stock, grid) if opt.halation else (np.zeros_like(grid), 0.0)

    per_unit = np.float32(3999 / knee), np.float32(1000 / (f_max - knee) if f_max > knee else 0.0)

    def looked_up(x: np.ndarray, t: np.ndarray) -> np.ndarray:
        """``t``, given on ``grid``, at frequencies x."""
        out = np.empty(x.shape, np.float32)
        fast.two_part_lookup(x.reshape(-1), np.float32(knee), *per_unit, t.astype(np.float32), out.reshape(-1))
        return out

    def fft(ph: np.ndarray) -> np.ndarray:
        return parallel.rfft2(np.pad(ph, ((pad, nh - h - pad), (pad, nw - w - pad)), mode="symmetric"))

    def times(spec: np.ndarray, t: np.ndarray, spec2: np.ndarray | None = None, t2: np.ndarray | None = None) -> np.ndarray:
        """spec · t (+ spec2 · t2), into ``spec``; the transfers are given on ``grid``."""
        def part(s):
            spec[s] *= looked_up(f[s], t)
            if spec2 is not None:
                spec[s] += spec2[s] * looked_up(f[s], t2)

        parallel.strips(part, nh, spec.size)
        return spec

    ems = [lay for lay in stock.layers if isinstance(lay, EmulsionLayer)]
    out = []
    for li, (lay, layer_phis) in enumerate(zip(ems, phis, strict=True)):
        m = mtf(stock, lay, grid) if opt.mtf else np.ones_like(grid)
        done: dict[tuple[int, int], np.ndarray] = {}  # populations sharing one exposure
        res = []
        for pi, ph in enumerate(layer_phis):
            ret, rho = returning[li][pi] if returning is not None else (ph, 1.0)
            k = (id(ph), id(ret))
            if k not in done:
                if check is not None:
                    check()
                norm = 1.0 + strength * rho
                if ret is ph or strength <= 0.0:
                    spec = times(fft(ph), (1.0 + back) / norm * m)
                else:
                    spec = times(fft(ph), m / norm, fft(ret), back * m / norm)
                s = parallel.irfft2(spec, nw)
                done[k] = np.maximum(s[pad : pad + h, pad : pad + w], 0.0).astype(np.float32)
            res.append(done[k])
        out.append(res)
    return out
