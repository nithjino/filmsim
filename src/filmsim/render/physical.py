"""Physical renderer (B&W film, colour negative and colour reversal, scanned).

Linear RAW → lens correction, denoise, contrast and gamma (``input_stage``) →
spectral exposure per population → optional light spread (MTF, halation) → development
(threshold, fog, covering power, adjacency/DIR inhibition, reversal) →
grain (analytic preview or Monte Carlo) → silver transmittance, or dye clouds and
masking couplers read by the scanner's channels → scanner (inversion via the
stock's own curves), or an enlarger and paper (``sim/printing.py``) → display.

Film or paper without an emulsion can't be simulated: ``select_renderer`` refuses it.
"""

from __future__ import annotations

import logging
import math
import threading

import numpy as np

from .. import parallel, spectral
from ..io.raw import linear_to_srgb, srgb_to_linear
from ..presets.session import ResolvedSession
from ..schema.models import Channels, EmulsionLayer, Input, Scan, Tone
from ..sim import gpu, positive, reciprocity, screen, upsample
from ..sim.develop import cross_processed, exposure_scale, normal_development
from ..sim.emulsion import white_exposure
from ..sim.gpu_film import Plane, proves, to_host
from ..sim.optics import halation_strength, spread
from ..sim.passthrough import PerfectNegative
from ..sim.pipeline import (
    InfraredScene,
    develop_layers,
    exposure,
    filter_gain,
    light_profile,
    mean_density,
    metered_grey_density,
    prepare,
    reference_curve,
    returning_exposure,
    scan_profile,
    transmittance,
)
from ..sim.printing import Printer
from ..sim.scan import C41_PROFILE, finish, ordinary_c41, scan_by, set_up
from ..sim.variation import vary
from ..sim.white_balance import WhiteBalance, daylight_filter
from .input_stage import KEEP_PX, film_input
from .interface import CancelToken, DisplayImage, LinearImage, Rect
from .tiles import develop_margin, scan_margin, spread_margin, tiles

LOG = logging.getLogger(__name__)
ENGINE_LABEL = "SIMULATION"
FILTER_GAIN_LIMIT = 2.0**8
CLEAR_LOG_H = 4.0  # this far from mid-grey, film is black or clear


def support(rs: ResolvedSession) -> tuple[bool, str]:
    """Can the physical engine render this session?  (ok, reason if not)."""
    stock, out = rs.stock, rs.output
    if out.mode == "print":
        if rs.paper_stock is None or rs.paper_development is None or not any(isinstance(lay, EmulsionLayer) for lay in rs.paper_stock.layers):
            return False, "the paper has no emulsion layer"
    elif out.scan is None:
        return False, "no scan settings"
    ems = [lay for lay in stock.layers if isinstance(lay, EmulsionLayer)]
    if not ems and stock.process_type != "passthrough":
        return False, "stock has no emulsion layer"
    if stock.screen is not None and any(lay.dye.forms != "silver" for lay in ems):
        return False, "a colour screen needs a silver image behind it"
    return True, ""


def on_paper(stock) -> bool:
    """Is the picture taken on paper (a paper negative)?"""
    return stock.base.material in ("rc_paper", "fibre_paper")


def _untouched(inp: Input, sc: Scan) -> bool:
    """Is every setting that passthrough still applies at its default?"""
    return (WhiteBalance.of(inp).is_none and inp.exposure_offset_ev == 0 and inp.tone == Tone() and inp.lens.correction == "none"
            and inp.highlights.reconstruction == "none" and inp.noise.denoise_strength == 0
            and sc.channels == Channels() and sc.blur_px == 0 and sc.sharpen.amount == 0)


def prints_from_scan(rs: ResolvedSession) -> bool:
    """Is the paper exposed through a negative made from a scan, instead of through the film?"""
    if on_paper(rs.stock):  # the enlarger can't shine through it
        return True
    if rs.stock.screen is not None:  # the mosaic would have to line up with the paper's grains
        return True
    source = rs.output.print.source
    if source == "auto":  # a slide on ordinary paper would print as a negative, and only a scan has a matrix on light to separate the layers with
        p = rs.stock.scan_profile
        return (rs.development.reversal or (p is not None and p.mode == "matrix" and p.acts_on == "light")) and not rs.paper_development.reversal
    return source == "scan"


def film_pixel_um(rs: ResolvedSession, full_hw: tuple[int, int]) -> float:
    """Film µm per pixel of the full source (long image edge = long frame edge)."""
    fmt = rs.session.film.format
    return max(fmt.width_mm, fmt.height_mm) * 1000.0 / max(full_hw)


def _cut(phis, part) -> list[list[np.ndarray]]:
    """That part of every population's exposure; populations that share one still do."""
    done: dict[int, np.ndarray] = {}
    return [[done.setdefault(id(p), p[part]) for p in layer] for layer in phis]


def _on_either(card, on_card, on_cpu, *pictures):
    """``on_card()`` where there is one.  If it fails, ``on_cpu()``, unless some of the ``pictures`` it needs are on the card: then the whole render starts again."""
    if card is not None:
        try:
            return on_card()
        except gpu.device_errors() as e:
            if any(isinstance(p, Plane) for p in pictures):
                raise
            LOG.warning("graphics card failed, using the CPU: %s", e)
    return on_cpu()


def _by_tile(hw: tuple[int, int], margin: int, cancel: CancelToken, one) -> np.ndarray:
    """``one(rows and columns, (x, y) of their corner)`` → that part of the picture, put together."""
    todo = list(tiles(*hw, margin))
    if todo[0].only:
        return one(todo[0].outer, todo[0].origin)
    out = np.empty((*hw, 3), np.float32)

    def work(tile):
        cancel.check()
        out[tile.inner] = one(tile.outer, tile.origin)[tile.keep]
        cancel.advance(1.0 / len(todo))

    parallel.each(work, todo)
    return out


class PhysicalRenderer:
    def __init__(self, curve_roots=()):
        self.curve_roots = list(curve_roots)

    def render(self, rs: ResolvedSession, image: LinearImage, roi: Rect | None, scale: float, cancel: CancelToken, quality: float = 1.0,
               with_before: bool = True) -> DisplayImage:
        parallel.limit_here()
        card = gpu.film()
        if card is not None:
            try:
                return self._render(rs, image, roi, scale, cancel, quality, with_before, card)
            except gpu.device_errors() as e:  # out of memory, or the card was taken away
                LOG.warning("graphics card failed, starting again on the CPU: %s", e)
                image.developed = None
        return self._render(rs, image, roi, scale, cancel, quality, with_before, None)

    def _render(
        self,
        rs: ResolvedSession,
        image: LinearImage,
        roi: Rect | None,
        scale: float,
        cancel: CancelToken,
        quality: float,
        with_before: bool,
        card,
    ) -> DisplayImage:
        s = rs.session
        stock, dev, sc = rs.stock, rs.development, rs.output.scan
        printing = rs.output.mode == "print"
        via_scan = printing and stock.process_type != "passthrough" and prints_from_scan(rs)
        notes: list[str] = []

        px_um = film_pixel_um(rs, image.full_hw) / scale
        ox, oy = (round(roi.x * scale), round(roi.y * scale)) if roi is not None else (0, 0)
        ev = s.input.exposure_offset_ev
        film_in = film_input(s.input, image, roi, scale, cancel, with_before)
        lin, clip, before = film_in.lin, film_in.clipped, film_in.before
        notes.extend(film_in.notes)
        if stock.process_type == "passthrough":
            return self._passthrough(rs, film_in, px_um, (ox, oy), image.full_hw, scale, cancel, card)
        film_in.lin, n = daylight_filter(lin, s.input, stock)
        lin = None  # film_in has the only one, to let go of it in time
        if n:
            notes.append(n)
        method = s.input.spectral_upsampling
        ssf = spectral.camera_sensitivity(s.input.model_dump(), self.curve_roots)[0] if method == "camera_ssf" else None
        up, n = upsample.choose(method, ssf, image.camera_to_srgb)
        if n:
            notes.append(n)

        # the scanner and enlarger are set up for the film as specified; what is exposed and developed may differ a little
        asked = fm = prepare(stock, dev, self.curve_roots)
        specified, specified_dev = stock, dev
        stock, dev, varied = vary(s.film, stock, dev)
        wanted = s.input.infrared.lens_filter
        if wanted not in ("film", stock.lens_filter):
            stock = stock.model_copy(update={"lens_filter": wanted})
        if varied or stock.lens_filter != specified.lens_filter:
            fm = prepare(stock, dev, self.curve_roots, specified)
        # behind a colour screen the emulsion is another film for every colour of the mosaic
        mosaic = stock.screen if stock.screen is not None and stock.screen.elements else None
        films, usual_films = [fm], [asked]
        if mosaic:
            films = [prepare(b, dev, self.curve_roots, a) for b, a in zip(screen.behind(stock), screen.behind(specified), strict=True)]
            usual_films = [prepare(a, specified_dev, self.curve_roots) for a in screen.behind(specified)]
        notes.extend([*asked.notes, *varied])
        cancel.check()
        h_white = white_exposure(stock.box_iso, ev, exposure_scale(specified_dev))
        if stock.lens_filter != "none":
            notes.append(f"No. {stock.lens_filter} filter")
        if stock.lens_filter != specified.lens_filter:
            gain = min(filter_gain(a, b) for a, b in zip(films, usual_films, strict=True))
            h_white *= min(gain, FILTER_GAIN_LIMIT)
            if gain > FILTER_GAIN_LIMIT:
                notes.append("this film sees almost nothing through the filter")
            else:
                notes.append(f"exposure {math.log2(gain):+.1f} stops for the filter")
        scene = InfraredScene(2.0**ev, s.input.infrared.foliage, max(1, round(4 * scale)))
        if fm.sees_infrared:
            notes.append("infrared is estimated from colour")
        lit = stock
        if stock.optics.through_base:
            lit = stock.model_copy(update={"optics": stock.optics.model_copy(update={"halation": False})})
            notes.append("exposed through the base" + (", without halation" if stock.optics.halation else ""))
        if lit.optics.halation:
            h = halation_strength(stock)
            if fm.is_colour or stock.optics.light_path:
                notes.append("halation " + ", ".join(f"{m.id} {h * m.pops[0].halation_ratio:.1%}" for m in fm.layers if m.pops))
            else:
                notes.append(f"halation {h:.1%}")
        if stock.optics.mtf:
            notes.append("layer MTF")
        if roi is not None and (lit.optics.halation or stock.optics.mtf):
            notes.append("light from outside the region is not included")

        if card is not None and not card.proven:
            card.proven = proves(card, films[0], up, lit, px_um)
            if not card.proven:
                gpu.refuse_film("its driver gives another picture than the CPU")
                card = None
        cancel.check()

        mode, layers = s.render.grain, printing and not via_scan
        h, w = image.full_hw
        key = None
        if roi is None and with_before and h * w * scale * scale <= KEEP_PX:
            key = (s.input.model_dump_json(), s.film.model_dump_json(), specified.model_dump_json(), specified_dev.model_dump_json(), str(self.curve_roots),
                   scale, mode, s.render.seed, quality, layers, gpu.available(), card is not None)
        kept = image.developed  # read once: another render may replace it
        if key is not None and kept is not None and kept[0] == key:
            t, amounts, info, n = kept[1]
        else:
            kept = image.developed = None  # frees it before the next one is made
            seen = []
            for k, film in enumerate(films):
                t, amounts, info, n = self._behind(film, film_in, h_white, up, scene, stock, lit, s, px_um, (ox, oy), layers, quality, cancel, card,
                                                   last=k == len(films) - 1)
                if mosaic:
                    seen.append(to_host(t))
            if mosaic:  # from here on it is a picture, not a film
                t = screen.look(mosaic, np.stack(seen), screen.colours(mosaic, self.curve_roots), px_um, (ox, oy), s.render.seed)
            del seen
            if key is not None:  # nothing after this may write to them
                image.developed = key, (t, amounts, info, n)
        if n:
            notes.append(n)
        if mode == "monte_carlo" and any(i.get("under_resolved") for i in info.values()):
            notes.append("grain is too fine for this preview scale, raise it")
        cancel.check()

        # scanned as normally developed film: a reference with this development's own
        # time, contrast, fog and per-layer changes would cancel them
        stock, dev = specified, specified_dev
        normal = normal_development(dev)
        # and as film that was loaded the right way round
        usual = stock.model_copy(update={"optics": stock.optics.model_copy(update={"through_base": False})}) if stock.optics.through_base else stock
        fm_normal = asked if normal == dev and usual is stock else prepare(usual, normal, self.curve_roots)
        if mosaic:
            notes.append(f"seen through a screen of {mosaic.grain_um:g} µm grains")
            t = self._clear_is_white(t, sc or Scan(), asked, fm_normal, mosaic)
        if not via_scan:
            cancel.begin("print" if printing else "scan")
        if mosaic and via_scan:
            img, n = self._print_picture(rs, t, px_um, (ox, oy), image.full_hw, scale, cancel, card)
        elif mosaic:
            img, n = _by_tile(t.shape[:2], scan_margin(sc, scale), cancel, lambda c, _: finish(t[c], sc, scale)), []
        elif via_scan:
            img, n = self._scan(Scan(), asked, fm_normal, t, scale, cancel, card)
            del t
            notes.extend([*n, "printed from a scan of the film"])
            img, n = self._print_picture(rs, srgb_to_linear(img), px_um, (ox, oy), image.full_hw, scale, cancel, card)
        elif printing:
            img, n = self._print(rs, fm, asked, fm_normal, t, amounts, px_um, (ox, oy), image.full_hw, scale, cancel, card)
        else:
            img, n = self._scan(sc, asked, fm_normal, t, scale, cancel, card)
        notes.extend(n)
        if stock.process_type.endswith("_reversal") and not dev.reversal:
            notes.append("reversal stock developed as a negative")
        elif stock.process_type.endswith("_negative") and dev.reversal:
            notes.append("negative stock reversal-processed")

        grain = "Monte Carlo grain" if mode == "monte_carlo" else "analytic grain"
        if any(i.get("gpu") for i in info.values()):
            grain += " (GPU)"
        fmt = s.film.format
        head = (f"{ENGINE_LABEL} · {'colour' if fm.is_colour or mosaic else 'B&W'} · {grain} · {fmt.label} film ({max(fmt.width_mm, fmt.height_mm):g}×"
                f"{min(fmt.width_mm, fmt.height_mm):g} mm) · {px_um:.1f} µm/px")
        return DisplayImage(
            data=img,
            before=before,
            clipped=clip,
            before_clipped=film_in.before_clipped,
            note="; ".join([head, *notes]),
        )

    @staticmethod
    def _clear_is_white(t, sc, asked, fm_normal, mosaic) -> np.ndarray:
        """What a colour screen plate shows, with the clear plate as white."""
        ref, dev = reference_curve(fm_normal), asked.development
        # these plates are so slow that the reference curve can end before they are clear
        clear = float(mean_density(fm_normal, ref.log_h_mid + np.array([-CLEAR_LOG_H, CLEAR_LOG_H]))[0].min())
        gain = 10.0**clear / screen.open_share(mosaic)
        if sc.hold_mid_grey and (fm_normal.development != dev or dev.push_pull_stops != 0):
            gain *= 10.0 ** float((metered_grey_density(asked, dev.push_pull_stops) - ref.d_mid)[0])
        return t * np.float32(gain)

    def _behind(self, fm, film_in, h_white, up, scene, stock, lit, s, px_um, origin, layers, quality, cancel, card, last) -> tuple:
        """(transmittance, dye amounts, info, a note) of one film.  ``last``: the picture isn't needed after this."""
        mode, lin = s.render.grain, film_in.lin
        cancel.begin("light")

        def on_cpu():
            direct = exposure(fm, lin, h_white, up, scene)
            ret = returning_exposure(fm, lin, h_white, direct, up, scene) if lit.optics.halation else None
            return spread(direct, lit, px_um, cancel.check, ret)

        phis = None
        if not fm.sees_infrared:
            phis = _on_either(card, lambda: card.light(fm, lin, h_white, up, lit, px_um, cancel.check), lambda: None)
        if phis is None:
            phis = on_cpu()
        phis, n = reciprocity.apply(phis, [m.id for m in fm.layers], stock, s.film.exposure_time_s)
        cancel.check()
        if last:
            on_cpu = lin = film_in.lin = None  # large, and no longer needed
        if card is not None and mode != "monte_carlo":
            cancel.begin("grain")
            t, amounts = card.develop(fm, phis, px_um, origin, s.render.seed, develop_margin(fm, px_um), layers, cancel.check, cancel.advance)
            return t, amounts, {"": {"gpu": True}}, n
        at_home: dict[int, np.ndarray] = {}  # populations that share an exposure keep sharing it
        for p in (p for layer in phis for p in layer):
            if id(p) not in at_home:
                at_home[id(p)] = to_host(p)
        phis = [[at_home[id(p)] for p in layer] for layer in phis]
        del at_home
        return *self._develop(fm, phis, px_um, origin, s.render.seed, mode, cancel, quality, layers=layers), n

    def _develop(self, fm, phis, px_um, origin, seed, mode, cancel, quality, layers) -> tuple[np.ndarray, list, dict]:
        """(transmittance, dye amount per dye layer, info), tile by tile.  ``layers``: leave the dyes out of the transmittance."""
        h, w = phis[0][0].shape
        monte_carlo = mode == "monte_carlo"
        todo = list(tiles(h, w, develop_margin(fm, px_um), monte_carlo))
        cancel.begin("grain")
        info: dict = {}
        whole: list[np.ndarray] = []
        lock = threading.Lock()

        def one(tile):
            cancel.check()
            rows, cols = tile.inner
            part_of_all = (rows.stop - rows.start) * (cols.stop - cols.start) / (h * w)

            def grown(share):
                cancel.advance(share * part_of_all)

            part = _cut(phis, tile.outer)
            at = (origin[0] + tile.origin[0], origin[1] + tile.origin[1])
            if layers:
                pt, pa, pi = develop_layers(fm, part, px_um, at, seed, mode, cancel.check, quality, window=tile.keep, grown=grown)
            else:
                pt, pi = transmittance(fm, part, px_um, at, seed, mode, cancel.check, quality, tile.keep, grown)
                pa = []
            with lock:
                if not whole:  # now their shapes are known
                    whole.extend([pt, *pa] if tile.only else [np.empty((h, w, *a.shape[2:]), np.float32) for a in (pt, *pa)])
                for k, v in pi.items():
                    info[k] = info.get(k, {}) | v | {"under_resolved": v.get("under_resolved") or info.get(k, {}).get("under_resolved")}
            if not tile.only:
                for a, piece in zip(whole, [pt, *pa], strict=True):
                    a[tile.inner] = piece[tile.keep]

        if monte_carlo:  # uses every thread, or the GPU, for each tile
            for tile in todo:
                one(tile)
        else:
            parallel.each(one, todo)
        return whole[0], whole[1:], info

    def _passthrough(self, rs, film_in, px_um, origin, full_hw, scale, cancel, card) -> DisplayImage:
        """No film and no developer: the picture itself, or a print from a perfect negative of it."""
        cancel.begin("print" if rs.output.mode == "print" else "scan")
        lin = film_in.lin * np.float32(2.0**rs.session.input.exposure_offset_ev)
        if rs.output.mode == "print":
            img, notes = self._print_picture(rs, lin, px_um, origin, full_hw, scale, cancel, card)
            head = f"{ENGINE_LABEL} · paper only, no film"
        else:
            img, notes = _by_tile(lin.shape[:2], scan_margin(rs.output.scan, scale), cancel, lambda c, _: finish(lin[c], rs.output.scan, scale)), []
            head = "NO SIMULATION · passthrough: " + ("the picture as it came in" if _untouched(rs.session.input, rs.output.scan) else "no film, your adjustments only")
        return DisplayImage(data=img, before=film_in.before, clipped=film_in.clipped, before_clipped=film_in.before_clipped,
                            note="; ".join([head, *film_in.notes, *notes]))

    def _print_picture(self, rs, lin, px_um, origin, full_hw, scale, cancel, card) -> tuple[np.ndarray, list[str]]:
        """Print from a perfect negative of a picture (linear sRGB)."""
        film = PerfectNegative(rs.stock)
        colour = len({lay.dye.forms for lay in rs.paper_stock.layers if isinstance(lay, EmulsionLayer)} - {"silver"}) >= 3
        return self._print(rs, film, film, film, None, lin, px_um, origin, full_hw, scale, cancel, card, colour)

    def _print(self, rs, fm, asked, fm_normal, silver, amounts, px_um, origin, full_hw, scale, cancel, card, colour=None) -> tuple[np.ndarray, list[str]]:
        """``asked``: the film as specified, for which the enlarger is set up.  ``colour``: ``amounts`` is a picture, of which ``fm`` is a perfect negative, for colour paper or not."""
        pr = rs.output.print
        real_film = not isinstance(fm, PerfectNegative)
        push = rs.development.push_pull_stops if real_film else 0.0
        positive_film = rs.development.reversal and real_film
        paper_stock = rs.paper_stock
        profile = rs.stock.scan_profile
        plate = real_film and profile is not None and profile.mode == "plate"
        paper = prepare(paper_stock, rs.paper_development, self.curve_roots)
        cancel.check()
        p = Printer(paper, pr.enlarger, pr.viewing)
        p.set_up(asked, fm_normal, push)
        cancel.check()
        paper_px = pr.enlarger.print_long_edge_mm * 1000.0 / max(full_hw) / scale
        blur, only_mtf, picture = None, None, colour is not None
        if paper_stock.optics.mtf:
            only_mtf = paper_stock.model_copy(update={"optics": paper_stock.optics.model_copy(update={"halation": False})})

            def blur(phis):
                return spread(phis, only_mtf, paper_px, cancel.check)

        def one(cut, at):
            part = fm.amounts(amounts[cut], colour) if picture else [a[cut] for a in amounts]
            s = np.float32(1.0) if silver is None else silver[cut]
            lin = p.print(fm, s, part, px_um, paper_px, (origin[0] + at[0], origin[1] + at[1]), rs.session.render.seed, cancel.check, blur)
            return linear_to_srgb(np.clip(lin, 0.0, 1.0).astype(np.float32))

        margin = develop_margin(paper, paper_px) + (spread_margin(paper_stock, paper_px) if blur is not None else 0)
        inputs = [amounts] if picture else [silver, *amounts]
        img = _on_either(card, lambda: card.print(p, fm, *((None, None, amounts) if picture else (silver, amounts, None)), bool(colour), px_um, paper_px, origin,
                                                  rs.session.render.seed, margin, only_mtf, cancel.check, cancel.advance),
                         lambda: _by_tile(inputs[0].shape[:2], margin, cancel, one), *inputs)
        notes = [p.describe(), *p.notes, *(f"paper {n}" for n in paper.notes)]
        if paper_stock.optics.halation:
            notes.append("halation in paper is not simulated")
        if positive_film != rs.paper_development.reversal:
            notes.append("this combination gives a negative print")
        if plate:
            notes.append("a metal plate can't be printed; shown as if it was a glass plate")
        return img, notes

    def _scan(self, sc, fm, fm_normal, t, scale, cancel, card) -> tuple[np.ndarray, list[str]]:
        """``fm``: the film as specified, for which the scanner is set up."""
        dev, normal, notes = fm.development, fm_normal.development, []
        ref = reference_curve(fm_normal)
        cross = cross_processed(fm.stock, dev)
        c41 = fm.is_colour and not dev.reversal and (sc.set_up_for == "c41" or (sc.set_up_for == "auto" and cross))
        if c41:
            ref = ordinary_c41(ref)
            notes.append("scanned as ordinary C-41 film")
        profile, view, n = None, None, ""
        def every_tile(**how):
            su = set_up(ref, sc, **how)
            margin = scan_margin(sc, scale)
            return _on_either(card, lambda: card.scan(su, t, sc, scale, margin, cancel.check), lambda: on_cpu(su, margin), t), su.note

        def on_cpu(su, margin):
            mean = None
            parts = list(tiles(*t.shape[:2], 0))
            if sc.auto_balance and len(parts) > 1:  # the whole frame's average, not each tile's
                size = np.array([(p.inner[0].stop - p.inner[0].start) * (p.inner[1].stop - p.inner[1].start) for p in parts], float)
                mean = size @ np.stack(parallel.each(lambda p: scan_by(su, t[p.inner], sc, scale, measure=True), parts)) / size.sum()

            def one(cut, _):
                return scan_by(su, t[cut], sc, scale, mean)

            return _by_tile(t.shape[:2], margin, cancel, one)

        held = None
        if sc.hold_mid_grey and (normal != dev or dev.push_pull_stops != 0):
            held = metered_grey_density(fm, dev.push_pull_stops)
        if sc.film_profile and sc.invert != "always" and not dev.reversal:
            plate = positive.plate(fm_normal, ref.d_clear, ref.d_mid, held)
            if plate is not None:
                img, n = every_tile(negative_hint=False, view=plate)
                return img, ["plate seen by reflected light", *([n] if n else [])]
        light = None
        if sc.film_profile and not dev.reversal:
            profile, n = (C41_PROFILE, "") if c41 else scan_profile(fm_normal)
            light = None if c41 else light_profile(fm_normal)
        elif sc.film_profile and sc.invert != "always":
            view, n = positive.view(fm_normal, ref.d_clear)
        if n:
            notes.append(n)
        img, n = every_tile(negative_hint=not dev.reversal, held=held, profile=profile, view=view, light=light)
        if n:
            notes.append(n)
        return img, notes


def select_renderer(rs: ResolvedSession, curve_roots=()) -> PhysicalRenderer:
    ok, why = support(rs)
    if not ok:  # the checks of the presets stop these earlier
        raise ValueError(why)
    return PhysicalRenderer(curve_roots)
