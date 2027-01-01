"""The app's text as a sheet for rewriting: text/app-text.csv.

    python tools/text_sheet.py export    write the sheet again; what is in the column "new" stays
    python tools/text_sheet.py check     look for mistakes in the column "new"
    python tools/text_sheet.py apply     put the column "new" into the app, and start a new sheet

An empty "new" keeps the current text.  {words in braces} are filled in by the app and must stay as they are.
"""

from __future__ import annotations

import ast
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

from preset_groups import TEXT as PRESET_TEXT
from preset_groups import format_preset

ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / "text/app-text.csv"
COLUMNS = ["kind", "where", "current", "new", "id"]
FILES: dict[str, list[dict]] = {}  # file in src/filmsim → its rows, filled by rows()
KINDS = {"schema": "tooltip", "gui": "app"}


def text_of(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else ast.unparse(ast.JoinedStr([v]))[2:-1] for v in node.values)
    return None


def is_prose(s: str) -> bool:
    return len(s.split()) >= 3 and bool(re.search("[a-z]{3}", s)) and not re.search(r"\(\?:|\*\.\w+ |^[a-z-]+: ?[^;]+;|^\s*Q\w+ ?\{|^<svg ", s)


def strings(path: Path):
    """(where, text) of the strings in a module that people may see."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip: set[int] = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body and isinstance(n.body[0], ast.Expr):
            skip.add(id(n.body[0].value))  # a docstring
    names = {id(c): f"{k.name}.{a.target.id.rstrip('_')}" for k in ast.walk(tree) if isinstance(k, ast.ClassDef)
             for a in k.body if isinstance(a, ast.AnnAssign) and a.value is not None for c in ast.walk(a.value)}
    found = []
    for n in ast.walk(tree):
        s = text_of(n)
        if s is None or id(n) in skip:
            continue
        skip |= {id(c) for c in ast.walk(n)}
        if is_prose(s):
            found.append((n.lineno, names.get(id(n), ""), s))
    return [(name or f"line {line}", s) for line, name, s in sorted(found)]


def rows() -> list[dict]:
    out, seen = [], set()
    FILES.clear()

    def add(kind: str, where: str, key: str, s: str) -> None:
        if key not in seen:
            seen.add(key)
            out.append({"kind": kind, "where": where, "current": s, "new": "", "id": key})

    for folder in ("stocks", "development", "output", "sessions"):
        for p in sorted((ROOT / "presets" / folder).glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("notes"):
                add("preset notes", f"{folder}: {d['id']}", d["id"], d["notes"])
    code = [(KINDS.get(p.relative_to(ROOT / "src/filmsim").parts[0], "message"), p) for p in (ROOT / "src/filmsim").rglob("*.py")]
    for kind, p in sorted(code, key=lambda c: (["tooltip", "app", "message"].index(c[0]), str(c[1]))):
        rel = p.relative_to(ROOT / "src/filmsim").as_posix()
        if rel == "schema/export.py":
            continue
        for where, s in strings(p):
            start = len(out)
            add(kind, where if kind == "tooltip" and "." in where else f"{rel} {where}", "t" + hashlib.sha1(f"{rel}\n{s}".encode()).hexdigest()[:8], s)
            FILES.setdefault(rel, []).extend(out[start:])
    return out


def read() -> list[dict]:
    try:
        s = SHEET.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise SystemExit("the sheet isn't UTF-8: save it as 'CSV UTF-8'") from None
    return list(csv.DictReader(io.StringIO(s, newline=""), delimiter=max(",;\t", key=s.split("\n")[0].count)))


def write(sheet: list[dict]) -> None:
    with SHEET.open("w", encoding="utf-8-sig", newline="") as f:  # Excel needs the byte order mark
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(sheet)


def problems(sheet: list[dict]) -> list[str]:
    now, out = {r["id"]: r for r in rows()}, []
    for r in sheet:
        new, at = (r["new"] or "").strip(), f"{r['where']} ({r['id']})"
        if not new:
            continue
        if r["id"] not in now:
            out.append(f"{at}: this text is no longer in the app")
            continue
        fields = [set(re.findall(r"\{[^}]*\}", s)) for s in (new, now[r["id"]]["current"])]
        if now[r["id"]]["kind"] != "preset notes" and fields[0] - fields[1]:
            out.append(f"{at}: unknown {', '.join(sorted(fields[0] - fields[1]))}")
        if "\ufffd" in new:
            out.append(f"{at}: a character was lost")
    return out


def literal(node: ast.AST, src: bytes, new: str) -> str:
    """A string literal with the new text; what stands in braces is code, taken from the old one."""
    quote = lambda s: json.dumps(s, ensure_ascii=False)[1:-1]  # noqa: E731
    if isinstance(node, ast.Constant):
        return f'"{quote(new)}"'
    code = {}
    for v in node.values:
        if isinstance(v, ast.FormattedValue):
            seg = ast.get_source_segment(src.decode(), v) or ""
            shown = ast.unparse(ast.JoinedStr([v]))[2:-1]
            code[shown] = seg if seg.startswith("{") and '"' not in seg else shown
    parts = re.split("(" + "|".join(re.escape(c) for c in sorted(code, key=len, reverse=True)) + ")", new)
    return 'f"' + "".join(code.get(p) or quote(p) for p in parts) + '"'


def rewrite(path: Path, changes: dict[str, str]) -> None:
    src = path.read_bytes().replace(b"\r\n", b"\n")
    starts = [0]
    for line in src.split(b"\n"):
        starts.append(starts[-1] + len(line) + 1)
    todo, inside = [], set()
    for n in ast.walk(ast.parse(src)):
        s = text_of(n)
        if s is None or id(n) in inside:
            continue
        inside |= {id(c) for c in ast.walk(n)}
        if s in changes:
            todo.append((starts[n.lineno - 1] + n.col_offset, starts[n.end_lineno - 1] + n.end_col_offset, literal(n, src, changes[s])))
    for a, b, new in sorted(todo, reverse=True):
        src = src[:a] + new.encode() + src[b:]
    ast.parse(src)
    path.write_bytes(src)


def apply(sheet: list[dict]) -> int:
    known = json.loads(PRESET_TEXT.read_text(encoding="utf-8"))
    code: dict[str, dict[str, str]] = {}
    now, n = {r["id"]: r for r in rows()}, 0
    files = {r["id"]: f for f, r in ((f, r) for f in FILES for r in FILES[f])}
    for r in sheet:
        new = r["new"].strip()
        if not new:  # its text may be gone from the app by now
            continue
        old = now[r["id"]]["current"]
        n += 1
        if r["id"] in known:
            known[r["id"]]["notes"] = new
        else:  # spaces and line breaks around a text belong to the app
            core = old.strip()
            code.setdefault(files[r["id"]], {})[old] = old[: old.index(core)] + new + old[old.index(core) + len(core):]
    for rel, changes in code.items():
        rewrite(ROOT / "src/filmsim" / rel, changes)
    PRESET_TEXT.write_text(json.dumps(known, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for p in (ROOT / "presets").glob("*/*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        if d["id"] in known:
            p.write_text(format_preset(d), encoding="utf-8", newline="\n")
    return n


def main() -> None:
    if sys.argv[1:] == ["export"]:
        old = {r["id"]: r["new"] for r in read()} if SHEET.exists() else {}
        sheet = [r | {"new": old.pop(r["id"], "")} for r in rows()]
        write(sheet)
        print(f"{len(sheet)} texts, {sum(bool(r['new']) for r in sheet)} rewritten")
        for key, new in old.items():
            if new:
                print(f"dropped, its text is no longer in the app: {key} {new}")
    elif sys.argv[1:] == ["check"]:
        found = problems(read())
        print("\n".join(found) or "no problems")
        sys.exit(bool(found))
    elif sys.argv[1:] == ["apply"]:
        sheet = read()
        if found := problems(sheet):
            raise SystemExit("\n".join(found))
        print(f"{apply(sheet)} texts replaced")
        write(rows())
        print("now run: filmsim schema export")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
