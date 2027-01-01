"""Command line: validate, resolve, schema export (§5.5); render, calibrate (Phase 2)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .log import version
from .presets import jsonio, sidecar
from .presets.library import Library, load_file
from .presets.search_paths import SearchRoot, default_roots
from .schema.models import TYPE_DIRS


def _library_with(files: list[Path]) -> tuple[Library, list]:
    """Default library, plus the given files (which take precedence)."""
    roots = list(default_roots())
    for f in files:
        # a file inside <root>/<typedir>/ makes <root> a search root too
        parent = f.resolve().parent
        if parent.name in TYPE_DIRS.values():
            r = SearchRoot(parent.parent, False)
            if r.path not in [x.path for x in roots]:
                roots.append(r)
    lib = Library(roots)
    entries = []
    for f in files:
        e = load_file(f.resolve())
        if e.type is not None:
            existing = lib.get(e.id)
            if existing is not None and existing.path and existing.path.resolve() == f.resolve():
                e = existing
            else:
                lib.entries[e.id] = e
        entries.append(e)
    return lib, entries


def cmd_validate(args: argparse.Namespace) -> int:
    lib, entries = _library_with([Path(p) for p in args.files])
    n_err = 0
    for f, e in zip(args.files, entries, strict=True):
        issues = list(e.load_issues) if e.type is None else lib.resolve(e.id).issues
        if e.type == "session":
            from .presets.session import resolve_session

            issues = resolve_session(lib, e.id).issues
        errs = [i for i in issues if i.is_error]
        n_err += len(errs)
        status = "FAIL" if errs else "ok"
        print(f"{status:4} {f}")
        for i in issues:
            print("     " + i.format())
    return 1 if n_err else 0


def _jsonable(o):
    if isinstance(o, tuple):
        return [_jsonable(x) for x in o]
    return o


def cmd_resolve(args: argparse.Namespace) -> int:
    lib, entries = _library_with([Path(args.file)])
    e = entries[0]
    if e.type is None:
        for i in e.load_issues:
            print(i.format(), file=sys.stderr)
        return 1
    res = lib.resolve(e.id)
    errs = [i for i in res.issues if i.is_error]
    for i in res.issues:
        print(i.format(), file=sys.stderr)
    data = res.model.model_dump(mode="json", by_alias=True) if res.model is not None else res.data
    data = jsonio.order_keys(data, None) if res.model is None else data
    if args.provenance:
        prov = res.provenance_map()
        from .presets.paths import to_json_path

        out = {
            "resolved": data,
            "provenance": {to_json_path(res.data, p): src for p, src in prov.items()},
            "chain": [label for label, _ in res.chain],
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(jsonio.dumps(data), end="")
    return 1 if errs else 0


def cmd_schema_export(args: argparse.Namespace) -> int:
    from .schema.export import export

    out = Path(args.out) if args.out else Path(__file__).resolve().parents[2] / "schemas"
    for p in export(out):
        print(p)
    return 0


def _lib_and_id(ref: str) -> tuple[Library, str, Path | None]:
    """A preset given as a file path or as an id from the search paths."""
    p = Path(ref)
    if p.is_file() and p.suffix.lower() not in (".json", ".jsonc", sidecar.SUFFIX):  # an image
        side = sidecar.sidecar_path(p.resolve())
        if not side.is_file():
            lib = Library(default_roots())
            e = sidecar.new_sidecar(p.resolve(), sidecar.from_preset(sidecar.blank(p.resolve(), sidecar.DEFAULT_SESSION), lib, p.resolve()))
            sidecar.add_unique(lib, e)
            return lib, e.id, side
        p = side
    if p.is_file():
        lib, entries = _library_with([p])
        e = entries[0]
        if e.type is None:
            raise SystemExit("; ".join(i.format() for i in e.load_issues))
        return lib, e.id, p.resolve()
    lib = Library(default_roots())
    if lib.get(ref) is None:
        raise SystemExit(f"no preset file or id {ref!r}")
    e = lib.get(ref)
    return lib, ref, e.path if e is not None else None


def _print_issues(issues) -> bool:
    errs = False
    for i in issues:
        print(i.format(), file=sys.stderr)
        errs = errs or i.is_error
    return errs


def cmd_render(args: argparse.Namespace) -> int:
    from .io.export import EXPORT_FORMATS, ExportError
    from .io.raw import ImageLoadError

    for f in filter(None, (args.out, args.before)):  # before the render, which takes a while
        if Path(f).suffix.lower() not in EXPORT_FORMATS:
            print(f"{f}: unsupported export format, use .png, .jpg or .tif", file=sys.stderr)
            return 1
    try:
        return _render(args)
    except (ImageLoadError, ExportError) as e:
        print(e, file=sys.stderr)
        return 1


def _render(args: argparse.Namespace) -> int:
    import numpy as np

    from .io.raw import chart_source, load_image, needs_full_size
    from .presets.session import resolve_session
    from .render.interface import CancelToken, Rect
    from .render.physical import select_renderer
    from .sim.white_balance import WhiteBalance

    lib, sid, spath = _lib_and_id(args.session)
    sres = resolve_session(lib, sid)
    if _print_issues(sres.issues) or sres.resolved is None:
        print("render blocked by errors", file=sys.stderr)
        return 1
    rs = sres.resolved
    upd = {}
    if args.grain:
        upd["grain"] = args.grain
    if args.seed is not None:
        upd["seed"] = args.seed
    if upd:
        rs.session = rs.session.model_copy(update={"render": rs.session.render.model_copy(update=upd)})
    inp = rs.session.input
    path = args.input or inp.path
    if path:
        p = Path(path)
        if not p.is_absolute() and not args.input and spath is not None:
            p = spath.parent / p
    scale = args.scale if args.scale is not None else rs.session.render.preview_scale
    if path:
        img = load_image(p, WhiteBalance.of(inp), half_size=not needs_full_size(scale), highlights=inp.highlights.reconstruction,
                         with_reference=bool(args.before))
    else:
        img = chart_source().develop(WhiteBalance.of(inp), inp.highlights.reconstruction)
    roi = Rect(*[int(v) for v in args.roi.split(",")]) if args.roi else None
    out = select_renderer(rs, lib.curve_roots).render(rs, img, roi, scale, CancelToken())
    print(out.note, file=sys.stderr)
    _save_image(Path(args.out), out.data, rs.output.colourspace)
    if args.before and out.before is not None:
        _save_image(Path(args.before), out.before)
    print(f"wrote {args.out} ({out.data.shape[1]}x{out.data.shape[0]})")
    return 0 if np.isfinite(out.data).all() else 1


def _save_image(path: Path, rgb, colourspace: str = "sRGB") -> None:
    from .io.export import save_image

    save_image(path, rgb, colourspace=colourspace)


def cmd_batch(args: argparse.Namespace) -> int:
    from . import batch

    def show(n: int, total: int, item: batch.Item) -> None:
        print(f"[{n}/{total}] {item.status:7} {item.image.name}" + (f": {item.message}" if item.message else ""), flush=True)

    images = batch.find_images(args.images)
    if not images:
        print("no images found (a folder counts only its RAW files)", file=sys.stderr)
        return 1
    try:
        if args.batch_cmd == "apply":
            lib, pid, _ = _lib_and_id(args.preset)
            rep = batch.apply_preset(lib, images, pid, args.overwrite, show)
        else:
            rep = batch.export(Library(default_roots()), images, args.out, f".{args.format}", args.scale, args.overwrite, show, grain=args.grain or "image")
    except (OSError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print(rep.summary())
    failed = rep.of(batch.FAILED)
    if failed:
        print("failed:", file=sys.stderr)
        for i in failed:
            print(f"  {i.image}: {i.message}", file=sys.stderr)
    return 1 if failed else 0


def cmd_calibrate(args: argparse.Namespace) -> int:
    import math

    from .sim.calibrate import APERTURE_UM, calibrate

    lib, stock_id, _ = _lib_and_id(args.stock)
    dev_id = args.development
    if dev_id is None:
        st_data = lib.resolve(stock_id).data
        process = str(st_data.get("process_type", ""))
        dev_id = "bw-paper-standard" if stock_id.startswith("paper-negative") else str(st_data["developers"][0]) if stock_id.startswith(("polaroid", "tri-x-reversal", "experimental-")) else "bw-standard" if process.startswith("bw") else "k14-standard" if stock_id.startswith("kodachrome") else "e6-standard" if process == "colour_reversal" else \
            "ecn2-standard" if stock_id.startswith("vision3") else "c41-standard"
    sres, dres = lib.resolve(stock_id), lib.resolve(dev_id)
    if sres.data.get("process_type") == "passthrough":
        raise SystemExit("passthrough is no film: there is nothing to calibrate")
    if _print_issues([*sres.issues, *dres.issues]) or sres.model is None or dres.model is None:
        return 1
    if sres.model.type != "stock" or dres.model.type != "development":
        raise SystemExit("calibrate needs a stock and a development preset")
    cal = calibrate(sres.model, dres.model, lib.curve_roots, monte_carlo=args.mc, seed=args.seed)
    if args.json:
        print(json.dumps({
            "stock": stock_id, "development": dev_id, "iso": cal.iso, "d_min": cal.d_min, "d_max": cal.d_max,
            "avg_gradient": cal.avg_gradient, "log_h_speed": cal.log_h_speed,
            "rms_granularity_x1000": cal.rms_granularity * 1000,
            "rms_granularity_mc_x1000": None if cal.rms_granularity_mc is None else cal.rms_granularity_mc * 1000,
            "channels": {
                n: {"d_min": c.d_min, "d_max": c.d_max, "avg_gradient": c.avg_gradient, "log_h_speed": c.log_h_speed,
                    "rms_granularity_x1000": c.rms_granularity * 1000,
                    "rms_granularity_mc_x1000": None if c.rms_granularity_mc is None else c.rms_granularity_mc * 1000,
                    "curve": c.table(args.step)}
                for n, c in cal.channels.items()
            },
            "clumps": cal.clumps, "curve": cal.table(args.step), "notes": cal.notes,
        }, indent=2))
        return 0

    def f(v, fmt):
        return format(v, fmt) if v is not None and math.isfinite(v) else "n/a"

    lit = "3200 K light" if sres.model.balance == "tungsten" else "daylight"
    if cal.channels:
        print(f"{stock_id} developed in {dev_id}   (log H in lux·s of {lit}; D per scanner channel)")
        how = ("10 / H, midway between D-min + 0.2 and + 2.0 of the green channel" if dres.model.reversal
               else "√2 / H, green and slowest channel at D-min + 0.15")
        print(f"  speed          ISO {f(cal.iso, '.0f')}   ({how})")
        for n, c in cal.channels.items():
            gran = f"{f(c.rms_granularity * 1000, '.1f')}"
            if c.rms_granularity_mc is not None:
                gran += f" (Monte Carlo {f(c.rms_granularity_mc * 1000, '.1f')})"
            print(f"  {n}  D-min {f(c.d_min, '.3f')}  D-max {f(c.d_max, '.2f')}  gradient {f(c.avg_gradient, '.3f')}  "
                  f"speed point {f(c.log_h_speed, '.2f')}  σD×1000 {gran}")
        for n in cal.notes:
            print(f"  note: {n}")
        print("  log H     R       G       B")
        for rows in zip(*(c.table(args.step) for c in cal.channels.values()), strict=True):
            print(f"  {rows[0][0]:5.2f}  " + "  ".join(f"{d:6.3f}" for _, d in rows))
        return 0
    print(f"{stock_id} developed in {dev_id}   (log H in lux·s of {lit}; D is total diffuse density)")
    print(f"  speed          ISO {f(cal.iso, '.0f')}   (0.8 / H at D-min + 0.1; log H {f(cal.log_h_speed, '.2f')})")
    print(f"  D-min / D-max  {f(cal.d_min, '.3f')} / {f(cal.d_max, '.2f')}")
    print(f"  avg gradient   {f(cal.avg_gradient, '.3f')}   (speed point to +1.3 log H)")
    gran = f"{f(cal.rms_granularity * 1000, '.1f')} analytic"
    if cal.rms_granularity_mc is not None:
        gran += f", {f(cal.rms_granularity_mc * 1000, '.1f')} Monte Carlo"
    print(f"  RMS granularity  σD×1000 = {gran}   ({APERTURE_UM:.0f} µm aperture, net D 1.0)")
    for c in cal.clumps:
        print(f"  clumps ({c['layer']})  {c['diameter_um']:.1f} µm across, {c['clumps_per_point']:.2f} per point, "
              f"{c['fraction']:.0%} of grains; {c['share_of_variance']:.0%} of the granularity variance")
    for n in cal.notes:
        print(f"  note: {n}")
    print("  log H     D")
    for x, d in cal.table(args.step):
        print(f"  {x:5.2f}  {d:6.3f}")
    return 0


def _scale(text: str) -> float:
    v = float(text)
    if not 0 < v <= 2:
        raise argparse.ArgumentTypeError("must be above 0 and at most 2")
    return v


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a piped Windows console may lack σ, √ and µ
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(prog="filmsim", description="Film emulsion simulator")
    ap.add_argument("--version", action="version", version=f"filmsim {version()}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="validate preset files (exit 1 on errors)")
    v.add_argument("files", nargs="+")
    v.set_defaults(fn=cmd_validate)
    r = sub.add_parser("resolve", help="print the fully resolved preset")
    r.add_argument("file")
    r.add_argument("--provenance", action="store_true", help="annotate where each value came from")
    r.set_defaults(fn=cmd_resolve)
    s = sub.add_parser("schema", help="JSON Schema tools")
    ssub = s.add_subparsers(dest="schema_cmd", required=True)
    se = ssub.add_parser("export", help="regenerate schemas/")
    se.add_argument("--out", help="output directory (default: repo schemas/)")
    se.set_defaults(fn=cmd_schema_export)
    rd = sub.add_parser("render", help="render a session to an image file")
    rd.add_argument("session", help="an image (rendered with its .rdv sidecar if it has one), a sidecar, or a session file or id")
    rd.add_argument("-o", "--out", required=True, help="output .png or .tif (16-bit)")
    rd.add_argument("--input", help="image to render instead of the session's input.path")
    rd.add_argument("--scale", type=float, help="render scale relative to the full-resolution RAW; 1 = every sensor pixel, 2 = twice the width and height (default: session preview_scale)")
    rd.add_argument("--grain", choices=["analytic_preview", "monte_carlo"], help="override render.grain")
    rd.add_argument("--seed", type=int, help="override render.seed")
    rd.add_argument("--roi", help="x,y,w,h in scale-1 pixels")
    rd.add_argument("--before", help="also write the input here, with only the exposure offset applied")
    rd.set_defaults(fn=cmd_render)
    b = sub.add_parser("batch", help="many images, each with its own .rdv sidecar")
    bsub = b.add_subparsers(dest="batch_cmd", required=True)
    ba = bsub.add_parser("apply", help="give each image its own sidecar, copied from a session preset")
    ba.add_argument("preset", help="session preset id or file")
    ba.add_argument("images", nargs="+", help="images, or folders (their RAW files)")
    ba.add_argument("--overwrite", action="store_true", help="also replace the settings of adjusted images")
    be = bsub.add_parser("export", help="render each image with its own sidecar")
    be.add_argument("images", nargs="+", help="images, or folders (their RAW files)")
    be.add_argument("-o", "--out", required=True, help="output folder")
    be.add_argument("--format", choices=["jpg", "png", "tif"], default="jpg")
    be.add_argument("--scale", type=_scale, default=1.0, help="relative to the full-resolution RAW, 2 = twice the width and height (default: 1)")
    be.add_argument("--grain", choices=["analytic_preview", "monte_carlo"], help="for all images, instead of each one's own setting")
    be.add_argument("--overwrite", action="store_true", help="replace existing output files")
    b.set_defaults(fn=cmd_batch)
    c = sub.add_parser("calibrate", help="simulate a step wedge: curve, speed, gradient, granularity")
    c.add_argument("stock", help="stock file or id")
    c.add_argument("--development", "-d", help="development id (default: bw-standard / c41-standard)")
    c.add_argument("--mc", action="store_true", help="also measure granularity on a Monte Carlo render")
    c.add_argument("--seed", type=int, default=1)
    c.add_argument("--step", type=float, default=0.25, help="log H step of the printed curve")
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_calibrate)
    args = ap.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())



