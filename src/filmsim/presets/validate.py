"""Semantic validation (§4.9).

Errors block saving and rendering; warnings never block.  Checks work on the
merged dict, defensively, so that a half-valid preset still gets useful
messages.  Every issue carries an id-path for the GUI to jump to.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from pydantic import ValidationError

from .. import spectral
from ..schema.partial import partial_body_model, partial_preset_model
from ..settings import spectral_grid
from . import paths
from .issues import Issue
from .paths import Ident, IdPath

if TYPE_CHECKING:
    from .library import Library, PresetEntry
    from .resolve import Resolution

COLOUR_PROCESSES = {"colour_negative", "colour_reversal", "colour_paper"}
LOG_SIGMA_EXTREME = (0.02, 0.9)
BLUE_BAND = (420.0, 480.0)


class _Ctx:
    def __init__(self, data: dict, label: str | None):
        self.data = data
        self.label = label
        self.issues: list[Issue] = []

    def add(self, sev: str, msg: str, idpath: IdPath) -> None:
        self.issues.append(Issue(sev, msg, paths.to_json_path(self.data, idpath), idpath, self.label))  # type: ignore[arg-type]

    def error(self, msg: str, idpath: IdPath) -> None:
        self.add("error", msg, idpath)

    def warn(self, msg: str, idpath: IdPath) -> None:
        self.add("warning", msg, idpath)


# ---------------------------------------------------------------- file level


def validate_file(entry: PresetEntry) -> list[Issue]:
    """Structural check of a file's own (partial) data."""
    issues = list(entry.load_issues)
    if entry.type is None:
        return issues
    try:
        partial_preset_model(entry.type).model_validate(entry.data)
    except ValidationError as e:
        for err in e.errors():
            idp = paths.from_loc(entry.data, tuple(err["loc"]))
            issues.append(Issue("error", err["msg"], paths.to_json_path(entry.data, idp), idp, entry.id, scope="file"))
    return issues


def validate_partial_body(type_name: str, data: dict, label: str, prefix: IdPath) -> list[Issue]:
    try:
        partial_body_model(type_name).model_validate(data)
    except ValidationError as e:
        out = []
        for err in e.errors():
            idp = prefix + paths.from_loc(data, tuple(err["loc"]))
            out.append(Issue("error", err["msg"], "$." + ".".join(map(str, prefix)) + paths.to_json_path(data, idp[len(prefix):])[1:], idp, label))
        return out
    return []


# ---------------------------------------------------------------- resolved


def validate_resolution(lib: Library, res: Resolution) -> list[Issue]:
    ctx = _Ctx(res.data, res.id)
    entry = lib.get(res.id)
    if entry is not None:
        for i in validate_file(entry):
            if i not in ctx.issues:
                ctx.issues.append(i)
    if res.type == "stock":
        check_stock(ctx, res.data, lib)
    elif res.type == "output":
        check_output(ctx, res.data, lib)
    elif res.type == "session":
        check_session(ctx, res.data, lib)
    return ctx.issues


def _walk_curves(node: Any, path: IdPath, out: list[tuple[IdPath, dict]], field: str | None = None) -> None:
    if isinstance(node, dict):
        if node.get("model") in ("sampled", "file", "bands", "edge", "neutral"):
            out.append((path, node))
        for k, v in node.items():
            _walk_curves(v, (*path, k), out, k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            key = paths.entry_key(field or "", v)
            _walk_curves(v, (*path, Ident(key) if key is not None else i), out, field)


def check_curves(ctx: _Ctx, data: dict, lib: Library) -> None:
    grid = spectral_grid()
    curves: list[tuple[IdPath, dict]] = []
    _walk_curves(data, (), curves)
    for path, c in curves:
        if c.get("model") == "sampled":
            vals = c.get("values")
            if not isinstance(vals, list):
                continue
            start, step = c.get("start_nm", grid.start_nm), c.get("step_nm", grid.step_nm)
            if path[-1] == "infrared":
                if step != grid.step_nm or start != grid.end_nm + grid.step_nm:
                    ctx.error(f"infrared sensitivity must start at {grid.end_nm + grid.step_nm:g} nm, in steps of {grid.step_nm:g} nm", (*path, "values"))
                continue
            if start != grid.start_nm or step != grid.step_nm or len(vals) != grid.count:
                ctx.error(
                    f"sampled curve has {len(vals)} values from {start} nm step {step} nm; the grid is "
                    f"{grid.count} values from {grid.start_nm:g} nm step {grid.step_nm:g} nm",
                    (*path, "values"),
                )
        elif c.get("model") == "file":
            p = c.get("path")
            if not isinstance(p, str):
                continue
            found = spectral.find_curve_file(p, lib.curve_roots)
            if found is None:
                ctx.error(f"curve file {p!r} not found in the preset search paths", (*path, "path"))
                continue
            if Path(p).is_absolute():
                ctx.warn("the curve file is outside the presets folder, so the preset only works on this computer: Embed puts the values into the preset", (*path, "path"))
            try:
                spectral.read_curve_csv(found, str(c.get("column", "value")))
            except spectral.CurveFileError as e:
                ctx.error(str(e), (*path, "column"))


def _increasing(points: Any) -> bool:
    try:
        xs = [float(p[0]) for p in points]
    except (TypeError, ValueError, IndexError):
        return True  # structural problem; reported by the model
    return all(b > a for a, b in zip(xs, xs[1:], strict=False))


def check_stock(ctx: _Ctx, data: dict, lib: Library) -> None:
    layers = data.get("layers")
    if not isinstance(layers, list):
        return
    ids = [lay.get("id") for lay in layers if isinstance(lay, dict)]
    for dup in sorted({i for i in ids if isinstance(i, str) and ids.count(i) > 1}):
        ctx.error(f"duplicate layer id {dup!r}", ("layers", Ident(dup), "id"))
    emulsions = [lay for lay in layers if isinstance(lay, dict) and lay.get("role") == "emulsion"]
    passthrough = data.get("process_type") == "passthrough"
    if passthrough and data.get("kind") == "paper":
        ctx.error("a paper can't be passthrough: choose a scan to leave out the print", ("process_type",))
    elif passthrough and emulsions:
        ctx.warn("passthrough: the layers are not used", ("layers",))
    elif not emulsions and not passthrough:
        ctx.error("stock has no emulsion layer", ("layers",))

    for lay in layers:
        if not isinstance(lay, dict) or not isinstance(lay.get("id"), str):
            continue
        lp: IdPath = ("layers", Ident(lay["id"]))
        if lay.get("role") != "emulsion":
            continue
        grain = lay.get("grain") or {}
        pops = grain.get("populations") if isinstance(grain, dict) else None
        if isinstance(pops, list):
            pids = [p.get("id") for p in pops if isinstance(p, dict)]
            for dup in sorted({i for i in pids if isinstance(i, str) and pids.count(i) > 1}):
                ctx.error(f"duplicate population id {dup!r}", (*lp, "grain", "populations", Ident(dup), "id"))
            if not pops:
                ctx.warn("emulsion layer has no grain populations", (*lp, "grain", "populations"))
            for p in pops:
                if not isinstance(p, dict) or not isinstance(p.get("id"), str):
                    continue
                pp = (*lp, "grain", "populations", Ident(p["id"]))
                h = p.get("hits_to_develop")
                if isinstance(h, (int, float)) and h < 1:
                    ctx.warn("hits_to_develop < 1: every grain develops without exposure", (*pp, "hits_to_develop"))
                s = p.get("log_sigma")
                if isinstance(s, (int, float)) and not (LOG_SIGMA_EXTREME[0] <= s <= LOG_SIGMA_EXTREME[1]):
                    ctx.warn(
                        f"log_sigma {s} is extreme (typical {LOG_SIGMA_EXTREME[0]}–{LOG_SIGMA_EXTREME[1]})",
                        (*pp, "log_sigma"),
                    )
        if isinstance(grain, dict) and grain.get("shape") == "tabular" and grain.get("aspect_ratio") is None:
            pops_ = grain.get("populations") if isinstance(grain.get("populations"), list) else []
            if any(isinstance(p, dict) and p.get("aspect_ratio") is None for p in pops_):
                ctx.warn("tabular layer without an aspect_ratio: populations without their own use 8",
                         (*lp, "grain", "aspect_ratio"))
        resp = lay.get("response")
        if isinstance(resp, dict) and resp.get("mode") == "target":
            pts = resp.get("points")
            if not _increasing(pts):
                ctx.error("target curve points must increase in log H", (*lp, "response", "points"))
            elif isinstance(pts, list) and len(pts) < 2:
                ctx.error("target curve needs at least 2 points", (*lp, "response", "points"))
        mtf = lay.get("mtf")
        if isinstance(mtf, dict) and mtf.get("mode") == "sampled" and not _increasing(mtf.get("points")):
            ctx.error("MTF points must increase in frequency", (*lp, "mtf", "points"))

    check_published(ctx, data.get("published_development"))

    mosaic = data.get("screen")
    if isinstance(mosaic, dict):
        found = [e.get("id") for e in mosaic.get("elements") or [] if isinstance(e, dict)]
        if not found:
            ctx.error("a colour screen needs at least one colour", ("screen", "elements"))
        for dup in sorted({i for i in found if isinstance(i, str) and found.count(i) > 1}):
            ctx.error(f"duplicate colour {dup!r}", ("screen", "elements", Ident(dup), "id"))
        if any((lay.get("dye") or {}).get("forms") != "silver" for lay in emulsions if isinstance(lay.get("dye"), dict)):
            ctx.error("a colour screen needs a silver image: every emulsion layer has to form silver", ("screen",))

    # couplers
    couplers = data.get("couplers")
    edges = couplers.get("dir") if isinstance(couplers, dict) else None
    emulsion_ids = {lay.get("id") for lay in emulsions}
    if isinstance(edges, list):
        seen: set = set()
        for e in edges:
            if not isinstance(e, dict):
                continue
            key = (e.get("from"), e.get("to"))
            ep = ("couplers", "dir", Ident(key)) if all(isinstance(k, str) for k in key) else ("couplers", "dir")
            if key in seen:
                ctx.error(f"duplicate coupler {key[0]} → {key[1]}", ep)
            seen.add(key)
            for end in ("from", "to"):
                lid = e.get(end)
                if lid not in ids:
                    ctx.error(f"coupler {end} unknown layer id {lid!r}", (*ep, end))
                elif lid not in emulsion_ids:
                    ctx.error(f"coupler {end} {lid!r} is not an emulsion layer", (*ep, end))

    # dyes formed
    if data.get("process_type") in COLOUR_PROCESSES:
        formed = {(lay.get("dye") or {}).get("forms") for lay in emulsions if isinstance(lay.get("dye"), dict)}
        for dye in ("yellow", "magenta", "cyan"):
            if dye not in formed:
                ctx.warn(f"colour stock has no layer forming {dye} dye", ("layers",))

    check_blue_exposure(ctx, layers, lib)
    check_curves(ctx, data, lib)


def check_published(ctx: _Ctx, entries: Any) -> None:
    if not isinstance(entries, list):
        return
    seen: set[str] = set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            continue
        p: IdPath = ("published_development", i)
        name = " ".join(str(e.get("developer", "")).split()).casefold()
        if name in seen:
            ctx.error(f"second set of published curves for {e.get('developer')!r}", (*p, "developer"))
        seen.add(name)
        curves = e.get("curves")
        if not isinstance(curves, list):
            continue
        times = [c.get("minutes") for c in curves if isinstance(c, dict)]
        if len(set(times)) < len(times):
            ctx.error("two published curves have the same development time", (*p, "curves"))
        for j, c in enumerate(curves):
            pts = c.get("points") if isinstance(c, dict) else None
            if isinstance(pts, list) and (len(pts) < 2 or not _increasing(pts)):
                ctx.error("a published curve needs at least 2 points, increasing in log H", (*p, "curves", j, "points"))


def _blue_mean(arr: np.ndarray) -> float:
    wl = spectral_grid().wavelengths
    m = (wl >= BLUE_BAND[0]) & (wl <= BLUE_BAND[1])
    return float(arr[m].mean()) if m.any() else 0.0


def check_blue_exposure(ctx: _Ctx, layers: list, lib: Library) -> None:
    """Warn when an emulsion is blue-sensitive, nothing above blocks blue, and a
    layer above is meant to own blue (its sensitivity peaks below 500 nm)."""
    grid = spectral_grid()
    try:
        eff = spectral.effective_sensitivities(layers, grid, lib.curve_roots)
    except Exception:  # noqa: BLE001 - malformed data is reported elsewhere
        return
    blue_owners: list[str] = []
    for lay in layers:
        if not isinstance(lay, dict) or lay.get("role") != "emulsion" or not isinstance(lay.get("id"), str):
            continue
        lid = lay["id"]
        e = eff.get(lid)
        if e is None:
            continue
        nb = (lay.get("sensitivity") or {}).get("native_blue", 0) if isinstance(lay.get("sensitivity"), dict) else 0
        blue_reaching = _blue_mean(e["above"])
        if blue_owners and isinstance(nb, (int, float)) and nb > 0 and blue_reaching > 0.2:
            ctx.warn(
                f"blue light will also expose this layer: no blue-blocking filter above it, "
                f"and {blue_owners[-1]!r} above is meant to record blue",
                ("layers", Ident(lid), "sensitivity", "native_blue"),
            )
        pk = spectral.peak_nm(e["own"], grid)
        if pk is not None and pk < 500:
            blue_owners.append(lid)


def check_output(ctx: _Ctx, data: dict, lib: Library) -> None:
    mode = data.get("mode")
    scan, prn = data.get("scan"), data.get("print")
    if mode == "scan" and (scan is None or prn is not None):
        ctx.error("mode 'scan' needs scan set and print null", ("scan",) if scan is None else ("print",))
    if mode == "print" and (prn is None or scan is not None):
        ctx.error("mode 'print' needs print set and scan null", ("print",) if prn is None else ("scan",))
    if isinstance(prn, dict):
        ps = prn.get("paper_stock")
        if isinstance(ps, str):
            e = lib.get(ps)
            if e is None:
                ctx.error(f"unknown paper stock {ps!r}", ("print", "paper_stock"))
            elif e.type != "stock":
                ctx.error(f"{ps!r} is a {e.type}, not a stock", ("print", "paper_stock"))
            else:
                kind = _resolved_field(lib, ps, "kind")
                if kind != "paper":
                    ctx.error(f"{ps!r} is not a paper stock (kind {kind!r})", ("print", "paper_stock"))
        pd = prn.get("paper_development")
        if isinstance(pd, str):
            e = lib.get(pd)
            if e is None:
                ctx.error(f"unknown development {pd!r}", ("print", "paper_development"))
            elif e.type != "development":
                ctx.error(f"{pd!r} is a {e.type}, not a development", ("print", "paper_development"))


def _resolved_field(lib: Library, preset_id: str, key: str) -> Any:
    for e in lib.chain(preset_id)[0]:
        if key in e.data:
            return e.data[key]
    return None


def check_session(ctx: _Ctx, data: dict, lib: Library) -> None:
    film = data.get("film") if isinstance(data.get("film"), dict) else {}
    refs = [(("film", "stock"), film.get("stock"), "stock"),
            (("film", "development"), film.get("development"), "development"),
            (("output",), data.get("output"), "output")]
    for path, ref, want in refs:
        if not isinstance(ref, str):
            continue
        e = lib.get(ref)
        if e is None:
            ctx.error(f"unknown {want} preset {ref!r}", path)
        elif e.type != want:
            ctx.error(f"{ref!r} is a {e.type}, not a {want}", path)
    inp = data.get("input") if isinstance(data.get("input"), dict) else {}
    if inp.get("white_balance") == "custom" and not inp.get("custom_wb"):
        ctx.error("white_balance 'custom' needs custom_wb multipliers", ("input", "custom_wb"))
    elif inp.get("white_balance") == "custom" and any(isinstance(v, (int, float)) and v <= 0 for v in inp["custom_wb"]):
        ctx.error("custom_wb multipliers must be above 0", ("input", "custom_wb"))
    if inp.get("spectral_upsampling") == "camera_ssf" and (why := spectral.camera_sensitivity(inp, lib.curve_roots)[1]):
        ctx.warn(f"camera_ssf can't be used, smooth is used instead: {why}", ("input", "camera_spectral_sensitivity"))
    ov = data.get("overrides")
    if isinstance(ov, dict):
        for kind in ("stock", "development", "output"):
            body = ov.get(kind)
            if isinstance(body, dict) and body:
                ctx.issues += validate_partial_body(kind, body, ctx.label or "session", ("overrides", kind))
