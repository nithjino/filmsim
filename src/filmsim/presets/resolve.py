"""Inheritance resolution and per-field provenance (§4.8).

Merge rules, parent → child:

* objects merge recursively; scalars are replaced;
* an omitted key inherits, ``null`` explicitly sets none (not RFC 7396);
* arrays of objects with an identity key (``layers``/``populations`` by
  ``id``, ``couplers.dir`` by ``(from, to)``) merge by key: matching entries
  deep-merge, new keys append, ``{"id": x, "remove": true}`` deletes;
* a child stock's ``layer_order`` reorders the resolved layers;
* all other arrays are replaced wholesale;
* changing the discriminator (``model``/``mode``/``role``) of a nested object
  replaces that object wholesale (see docs/decisions.md).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from ..schema.models import ENVELOPE_KEYS, PRESET_TYPES
from ..schema.partial import DISCRIMINATORS, IDENTITY_KEYS
from . import paths
from .issues import Issue
from .paths import Ident, IdPath

DEFAULT_LABEL = "default"


def _disc_changed(parent: dict, child: dict) -> bool:
    return any(d in child and d in parent and child[d] != parent[d] for d in DISCRIMINATORS)


def _strip_removes(v: Any, field_name: str | None = None) -> Any:
    if isinstance(v, dict):
        return {k: _strip_removes(x, k) for k, x in v.items()}
    if isinstance(v, list):
        if field_name in IDENTITY_KEYS:
            return [
                {k: _strip_removes(x, k) for k, x in e.items() if k != "remove"} if isinstance(e, dict) else copy.deepcopy(e)
                for e in v
                if not (isinstance(e, dict) and e.get("remove"))
            ]
        return copy.deepcopy(v)
    return v


class Merger:
    def __init__(self, label: str):
        self.label = label
        self.issues: list[Issue] = []

    def _issue(self, sev: str, msg: str, path: IdPath) -> None:
        self.issues.append(Issue(sev, msg, paths.to_json_path({}, path), path, self.label))  # type: ignore[arg-type]

    @staticmethod
    def _is_patch(path: IdPath) -> bool:
        # session overrides are themselves partial presets: keep their
        # `remove` entries so they still apply when merged onto the preset
        return len(path) >= 1 and path[0] == "overrides"

    def _strip(self, v: Any, field_name: str | None, path: IdPath) -> Any:
        return copy.deepcopy(v) if self._is_patch(path) else _strip_removes(v, field_name)

    def merge(self, parent: Any, child: Any, path: IdPath = ()) -> Any:
        if isinstance(parent, dict) and isinstance(child, dict):
            if path and _disc_changed(parent, child):
                return self._strip(child, None, path)
            out = dict(parent)
            for k, cv in child.items():
                kp = (*path, k)
                if k in out:
                    pv = out[k]
                    if isinstance(pv, list) and isinstance(cv, list) and k in IDENTITY_KEYS:
                        out[k] = self.merge_identity(pv, cv, k, kp)
                    elif isinstance(pv, dict) and isinstance(cv, dict):
                        out[k] = self.merge(pv, cv, kp)
                    else:
                        out[k] = self._strip(cv, k, kp)
                else:
                    if isinstance(cv, list) and k in IDENTITY_KEYS and not self._is_patch(kp):
                        for e in cv:
                            if isinstance(e, dict) and e.get("remove"):
                                key = paths.entry_key(k, e)
                                self._issue("warning", f"removes {key!r}, which is not inherited", kp)
                    out[k] = self._strip(cv, k, kp)
            return out
        return self._strip(child, None, path)

    def merge_identity(self, plist: list, clist: list, fname: str, path: IdPath) -> list:
        out = list(plist)
        for idx, entry in enumerate(clist):
            key = paths.entry_key(fname, entry)
            if key is None:
                need = "/".join(IDENTITY_KEYS[fname])
                self._issue("error", f"entry has no {need}; cannot merge by identity", (*path, idx))
                continue
            i = paths.find_entry(out, fname, key)
            if self._is_patch(path):
                if i < 0 or entry.get("remove"):
                    if i >= 0:
                        out[i] = copy.deepcopy(entry)
                    else:
                        out.append(copy.deepcopy(entry))
                elif out[i].get("remove"):
                    out[i] = copy.deepcopy(entry)
                else:
                    out[i] = self.merge(out[i], entry, (*path, Ident(key)))
                continue
            if entry.get("remove"):
                if i < 0:
                    self._issue("warning", f"removes {key!r}, which is not inherited", (*path, Ident(key)))
                else:
                    del out[i]
                continue
            body = {k: v for k, v in entry.items() if k != "remove"}
            if i < 0:
                out.append(_strip_removes(body))
            else:
                out[i] = self.merge(out[i], body, (*path, Ident(key)))
        return out


def apply_layer_order(merged: dict, order: Any, label: str) -> list[Issue]:
    issues: list[Issue] = []
    path: IdPath = ("layer_order",)
    layers = merged.get("layers")
    if not isinstance(order, list) or not all(isinstance(x, str) for x in order):
        return [Issue("error", "layer_order must be a list of layer ids", "$.layer_order", path, label)]
    if not isinstance(layers, list):
        return [Issue("error", "layer_order given but there are no layers", "$.layer_order", path, label)]
    ids = [paths.entry_key("layers", e) for e in layers]
    dup = sorted({x for x in order if order.count(x) > 1})
    missing = [x for x in ids if x not in order]
    unknown = [x for x in order if x not in ids]
    if dup:
        issues.append(Issue("error", f"layer_order lists {', '.join(dup)} more than once", "$.layer_order", path, label))
    if missing:
        issues.append(Issue("error", f"layer_order is missing {', '.join(map(str, missing))}", "$.layer_order", path, label))
    if unknown:
        issues.append(Issue("error", f"layer_order names unknown layer(s) {', '.join(unknown)}", "$.layer_order", path, label))
    if not issues:
        merged["layers"] = [layers[ids.index(x)] for x in order]
    return issues


def body_of(local: dict) -> dict:
    return {k: v for k, v in local.items() if k not in ENVELOPE_KEYS and k != "layer_order"}


def merge_chain(chain_root_first: list[tuple[str, dict]]) -> tuple[dict, list[Issue]]:
    """Merge ``(label, local data)`` pairs, root first.  Envelope comes from the last."""
    merged: dict = {}
    issues: list[Issue] = []
    for label, local in chain_root_first:
        m = Merger(label)
        merged = m.merge(merged, body_of(local))
        issues += m.issues
        if "layer_order" in local:
            issues += apply_layer_order(merged, local["layer_order"], label)
    # envelope from the nearest real preset file (session overrides have none)
    files = [local for _, local in chain_root_first if "id" in local]
    if files:
        last = files[-1]
        env = {k: copy.deepcopy(last[k]) for k in ENVELOPE_KEYS if k in last}
        merged = {**env, **merged}
    return merged, issues


@dataclass
class Resolution:
    type: str
    id: str
    data: dict
    chain: list[tuple[str, dict]]  # child first: (label, local data)
    model: BaseModel | None = None
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.model is not None and not any(i.is_error for i in self.issues)

    def provenance(self, idpath: IdPath) -> str:
        """Label of the preset (or session override) that supplied ``idpath``."""
        for label, local in self.chain:
            if paths.has(local, idpath):
                return label
            # a wholesale ancestor set locally also supplies the field
            for n in range(len(idpath) - 1, 0, -1):
                v = paths.get(local, idpath[:n], None)
                if v is not None and not isinstance(v, (dict, list)):
                    return label
        return DEFAULT_LABEL

    def provenance_map(self) -> dict[IdPath, str]:
        return {p: self.provenance(p) for p in paths.leaves(body_of(self.data))}

    def parent_value(self, idpath: IdPath, own_label: str) -> Any:
        """The value ``idpath`` would have without ``own_label``'s data."""
        rest = [(lab, loc) for lab, loc in self.chain if lab != own_label]
        merged, _ = merge_chain(list(reversed(rest)))
        return paths.get(merged, idpath)


def validate_model(type_name: str, data: dict, label: str | None) -> tuple[BaseModel | None, list[Issue]]:
    cls = PRESET_TYPES[type_name]
    try:
        return cls.model_validate(data), []
    except ValidationError as e:
        out = []
        for err in e.errors():
            idp = paths.from_loc(data, tuple(err["loc"]))
            out.append(Issue("error", err["msg"], paths.to_json_path(data, idp), idp, label))
        return None, out
