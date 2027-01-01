"""JSON(C) parsing and stable, diff-friendly formatting.

Save format (§4.10): 2-space indent, UTF-8, trailing newline, keys in model
field order, floats in shortest round-trip form (Python ``repr``).  Arrays of
scalars and arrays of short scalar tuples (curve points) are kept on one
line so curves stay readable and diffs stay local.
"""

from __future__ import annotations

import json
import math
from typing import Any

from pydantic import BaseModel

from ..schema.partial import (
    child_model_for,
    key_order,
    model_of,
    partial_body_model,
    partial_preset_model,
)

_BODY_TYPES = ("stock", "development", "output")


class JsonSyntaxError(ValueError):
    def __init__(self, msg: str, line: int = 0, col: int = 0):
        super().__init__(f"{msg} (line {line}, column {col})" if line else msg)
        self.line, self.col = line, col


def strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments and trailing commas, outside strings."""
    out: list[str] = []
    i, n = 0, len(text)
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            # keep newlines so error line numbers still match
            chunk = text[i : (n if j < 0 else j + 2)]
            out.append("\n" * chunk.count("\n"))
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    s = "".join(out)
    # trailing commas
    res: list[str] = []
    in_str = False
    i = 0
    while i < len(s):
        c = s[i]
        if in_str:
            res.append(c)
            if c == "\\" and i + 1 < len(s):
                res.append(s[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            res.append(c)
        elif c == ",":
            j = i + 1
            while j < len(s) and s[j] in " \t\r\n":
                j += 1
            if j < len(s) and s[j] in "]}":
                i += 1
                continue
            res.append(c)
        else:
            res.append(c)
        i += 1
    return "".join(res)


def loads(text: str) -> Any:
    try:
        try:
            return json.loads(text)
        except json.JSONDecodeError:  # only now, since taking out comments is slow and few files have any
            return json.loads(strip_jsonc(text))
    except json.JSONDecodeError as e:
        raise JsonSyntaxError(e.msg, e.lineno, e.colno) from e
    except RecursionError as e:
        raise JsonSyntaxError("nested too deeply") from e


# ---------------------------------------------------------------- key order


def order_keys(data: Any, model: type[BaseModel] | None) -> Any:
    if isinstance(data, dict):
        keys = key_order(model) if model is not None else []
        ordered = {k: data[k] for k in keys if k in data}
        for k in data:  # unknown keys keep their relative order, at the end
            if k not in ordered:
                ordered[k] = data[k]
        out = {}
        for k, v in ordered.items():
            if model is not None and model.__name__ == "PartialOverrides" and k in _BODY_TYPES:
                sub: type[BaseModel] | None = partial_body_model(k)
            else:
                sub = model_of(child_model_for(model, k))
            out[k] = order_keys(v, sub)
        return out
    if isinstance(data, list):
        return [order_keys(v, model) for v in data]
    return data


# ---------------------------------------------------------------- formatting


INLINE_WIDTH = 110


def _scalar(v: Any) -> str:
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            raise ValueError("NaN/Infinity cannot be saved as JSON")
        return float.__repr__(v)  # numpy's floats are floats too, but their own repr is "np.float64(1.0)"
    return json.dumps(v, ensure_ascii=False)


def _is_scalar(v: Any) -> bool:
    return v is None or isinstance(v, (bool, int, float, str))


def _inline(v: Any) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(_inline(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{json.dumps(k, ensure_ascii=False)}: {_inline(x)}" for k, x in v.items()) + " }" if v else "{}"
    return _scalar(v)


def _fmt(v: Any, indent: int) -> str:
    pad = "  " * indent
    pad1 = "  " * (indent + 1)
    if isinstance(v, dict):
        if not v:
            return "{}"
        if all(_is_scalar(x) for x in v.values()):
            one = _inline(v)
            if len(pad1) + len(one) <= INLINE_WIDTH:
                return one
        items = [f"{pad1}{json.dumps(k, ensure_ascii=False)}: {_fmt(x, indent + 1)}" for k, x in v.items()]
        return "{\n" + ",\n".join(items) + "\n" + pad + "}"
    if isinstance(v, list):
        if not v:
            return "[]"
        if all(_is_scalar(x) for x in v):
            return _inline(v)
        if all(isinstance(x, list) and all(_is_scalar(y) for y in x) for x in v):
            return "[\n" + ",\n".join(pad1 + _inline(x) for x in v) + "\n" + pad + "]"
        return "[\n" + ",\n".join(pad1 + _fmt(x, indent + 1) for x in v) + "\n" + pad + "]"
    return _scalar(v)


def dumps(data: Any) -> str:
    return _fmt(data, 0) + "\n"


def format_preset(data: dict) -> str:
    """Canonical text of a preset file (keys in model order)."""
    t = data.get("type") if isinstance(data, dict) else None
    model = partial_preset_model(t) if t in ("stock", "development", "output", "session") else None
    return dumps(order_keys(data, model))
