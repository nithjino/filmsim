"""Partial models: the shape of preset files on disk.

Generated from the resolved models: every field becomes optional, nested
models become partial, discriminated unions become one merged partial model
(a child may patch a variant without restating its discriminator), and
identity-keyed arrays (``layers``, ``populations``, ``couplers.dir``) accept
patch entries ``{"id": ..., ...}`` and ``{"id": ..., "remove": true}``.

Arrays that are replaced wholesale (bands, sampled values, curve points) keep
their full item type.  Use ``model_dump(exclude_unset=True)`` semantics: an
omitted key inherits, an explicit ``null`` sets none.
"""

from __future__ import annotations

import types
from functools import cache
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, create_model
from pydantic.fields import FieldInfo

from .models import PRESET_TYPES

# field key -> identity key(s) used to merge arrays of objects
IDENTITY_KEYS: dict[str, tuple[str, ...]] = {
    "layers": ("id",),
    "populations": ("id",),
    "dir": ("from", "to"),
    "elements": ("id",),
}

DISCRIMINATORS = ("model", "mode", "role")


class PartialBase(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False)


def _is_model(t: Any) -> bool:
    return isinstance(t, type) and issubclass(t, BaseModel)


def _union_members(t: Any) -> list[Any] | None:
    origin = get_origin(t)
    if origin is Union or origin is types.UnionType:
        return list(get_args(t))
    return None


def _strip_annotated(t: Any) -> Any:
    if get_origin(t) is Annotated:
        return get_args(t)[0]
    return t


def _copy_field(f: FieldInfo, annotation: Any, *, required: bool = False) -> tuple[Any, FieldInfo]:
    kwargs: dict[str, Any] = {
        "description": f.description,
        "json_schema_extra": f.json_schema_extra,
        "alias": f.alias,
    }
    new = Field(... if required else None, **kwargs)
    # keep constraints (ge/le/pattern...) so partial files are type-checked too
    new.metadata = list(f.metadata)
    ann = annotation if required else annotation | None
    return ann, new


@cache
def _merged_union_model(name: str, members: tuple[type[BaseModel], ...]) -> type[BaseModel]:
    fields: dict[str, tuple[Any, FieldInfo]] = {}
    anns: dict[str, list[Any]] = {}
    infos: dict[str, FieldInfo] = {}
    for m in members:
        for fname, f in m.model_fields.items():
            anns.setdefault(fname, []).append(partial_annotation(f.annotation, fname=f.alias or fname))
            infos.setdefault(fname, f)
    for fname, alist in anns.items():
        uniq: list[Any] = []
        for a in alist:
            if a not in uniq:
                uniq.append(a)
        if all(get_origin(a) is Literal for a in uniq):
            lits: list[Any] = []
            for a in uniq:
                lits.extend(v for v in get_args(a) if v not in lits)
            ann: Any = Literal[tuple(lits)]  # type: ignore[valid-type]
        else:
            ann = uniq[0] if len(uniq) == 1 else Union[tuple(uniq)]  # noqa: UP007
        fields[fname] = _copy_field(infos[fname], ann)
    return create_model(name, __base__=PartialBase, **fields)  # type: ignore[call-overload]


@cache
def partial_model(cls: type[BaseModel]) -> type[BaseModel]:
    fields: dict[str, tuple[Any, FieldInfo]] = {}
    for fname, f in cls.model_fields.items():
        fields[fname] = _copy_field(f, partial_annotation(f.annotation, fname=f.alias or fname))
    return create_model(f"Partial{cls.__name__}", __base__=PartialBase, **fields)  # type: ignore[call-overload]


@cache
def identity_entry_model(item: Any, key: str) -> type[BaseModel]:
    """Partial model for one entry of an identity-keyed array."""
    base = _item_partial(item)
    keys = IDENTITY_KEYS[key]
    fields: dict[str, tuple[Any, FieldInfo]] = {}
    # identity key(s) first, then `remove`, then the rest
    for fname, f in base.model_fields.items():
        if (f.alias or fname) in keys:
            ann = _strip_none(f.annotation)
            fields[fname] = _copy_field(f, ann, required=True)
    fields["remove"] = (bool | None, Field(None, description="Delete this entry from the inherited array"))
    for fname, f in base.model_fields.items():
        if fname not in fields:
            fields[fname] = (f.annotation, f)
    return create_model(f"{base.__name__}Entry", __base__=PartialBase, **fields)  # type: ignore[call-overload]


def _strip_none(ann: Any) -> Any:
    members = _union_members(ann)
    if members:
        rest = [m for m in members if m is not type(None)]
        return rest[0] if len(rest) == 1 else Union[tuple(rest)]  # noqa: UP007
    return ann


def _item_partial(item: Any) -> type[BaseModel]:
    item = _strip_annotated(item)
    members = _union_members(item)
    if members and all(_is_model(m) for m in members):
        return _merged_union_model("Partial" + "Or".join(m.__name__ for m in members), tuple(members))
    if _is_model(item):
        return partial_model(item)
    raise TypeError(f"identity array of non-model {item!r}")


def partial_annotation(ann: Any, *, fname: str = "") -> Any:
    ann = _strip_annotated(ann)
    if _is_model(ann):
        return partial_model(ann)
    members = _union_members(ann)
    if members:
        non_none = [m for m in members if m is not type(None)]
        stripped = [_strip_annotated(m) for m in non_none]
        if len(stripped) > 1 and all(_is_model(m) for m in stripped):
            merged = _merged_union_model("Partial" + "Or".join(m.__name__ for m in stripped), tuple(stripped))
            return merged
        parts = [partial_annotation(m) for m in non_none]
        return parts[0] if len(parts) == 1 else Union[tuple(parts)]  # noqa: UP007
    origin = get_origin(ann)
    if origin is list:
        (item,) = get_args(ann)
        if fname in IDENTITY_KEYS:
            return list[identity_entry_model(item, fname)]  # type: ignore[misc]
        return ann  # replaced wholesale → full item type
    if origin is dict:
        k, v = get_args(ann)
        v = _strip_annotated(v)
        if _is_model(v):
            return dict[k, partial_model(v)]  # type: ignore[misc,valid-type]
        return ann
    return ann


@cache
def partial_preset_model(type_name: str) -> type[BaseModel]:
    """Model for a whole preset file of the given type."""
    cls = PRESET_TYPES[type_name]
    base = partial_model(cls)
    extra: dict[str, Any] = {}
    # envelope fields are required in every file
    for key in ("schema_version", "type", "id"):
        f = cls.model_fields[key]
        extra[key] = _copy_field(f, f.annotation, required=True)
    if type_name == "stock":
        extra["layer_order"] = (
            list[str] | None,
            Field(None, description="Child stocks only, reorder the resolved layers (each id exactly once)"),
        )
    fields = {n: (f.annotation, f) for n, f in base.model_fields.items()}
    fields.update(extra)
    # keep model field order, with layer_order right after layers
    ordered: dict[str, Any] = {}
    for n in cls.model_fields:
        ordered[n] = fields[n]
        if n == "layers" and "layer_order" in fields:
            ordered["layer_order"] = fields["layer_order"]
    return create_model(f"{cls.__name__}File", __base__=PartialBase, **ordered)  # type: ignore[call-overload]


@cache
def partial_body_model(type_name: str) -> type[BaseModel]:
    """Model for session overrides: a partial preset body without the envelope."""
    file_model = partial_preset_model(type_name)
    fields = {
        n: (f.annotation | None if n in ("schema_version", "type", "id") else f.annotation,
            Field(None) if n in ("schema_version", "type", "id") else f)
        for n, f in file_model.model_fields.items()
    }
    return create_model(f"{file_model.__name__}Overrides", __base__=PartialBase, **fields)  # type: ignore[call-overload]


def key_order(model: type[BaseModel]) -> list[str]:
    return [f.alias or n for n, f in model.model_fields.items()]


def child_model_for(model: type[BaseModel] | None, key: str) -> Any:
    """The (partial) annotation for JSON key ``key`` of ``model``."""
    if model is None:
        return None
    for n, f in model.model_fields.items():
        if (f.alias or n) == key:
            return f.annotation
    return None


def model_of(ann: Any) -> type[BaseModel] | None:
    """Unwrap Optional/list/dict to the model class used for key ordering."""
    ann = _strip_annotated(ann)
    if _is_model(ann):
        return ann
    members = _union_members(ann)
    if members:
        for m in members:
            r = model_of(m)
            if r is not None:
                return r
        return None
    origin = get_origin(ann)
    if origin in (list, dict):
        args = get_args(ann)
        return model_of(args[-1]) if args else None
    return None
