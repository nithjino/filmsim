"""Field metadata helpers.

Every scalar field carries its unit, hard limits (validation), soft limits
(slider range), step and description (tooltip) in the schema itself, so the GUI
can generate forms from the models.  ``preview=False`` marks a field that the
simulation doesn't use yet ("no preview effect yet").  Descriptive fields (names, notes, labels) are not
marked: they are not meant to have an effect.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import annotated_types as at
from pydantic import Field
from pydantic.fields import FieldInfo


def F(
    default: Any = ...,
    *,
    unit: str | None = None,
    ge: float | None = None,
    le: float | None = None,
    gt: float | None = None,
    lt: float | None = None,
    soft: tuple[float, float] | None = None,
    step: float | None = None,
    desc: str = "",
    preview: bool = True,
    alias: str | None = None,
    **kw: Any,
) -> Any:
    extra: dict[str, Any] = {}
    if unit:
        extra["unit"] = unit
    if soft is not None:
        extra["soft_min"], extra["soft_max"] = soft
    if step is not None:
        extra["step"] = step
    if not preview:
        extra["preview"] = False
    return Field(
        default,
        ge=ge,
        le=le,
        gt=gt,
        lt=lt,
        description=desc or None,
        json_schema_extra=extra or None,
        alias=alias,
        **kw,
    )


@dataclass
class FieldMeta:
    name: str
    key: str  # JSON key (alias if any)
    description: str
    unit: str | None
    hard_min: float | None
    hard_max: float | None
    exclusive_min: bool
    exclusive_max: bool
    soft_min: float | None
    soft_max: float | None
    step: float | None
    preview: bool


def meta_from_fieldinfo(name: str, f: FieldInfo) -> FieldMeta:
    extra = f.json_schema_extra if isinstance(f.json_schema_extra, dict) else {}
    hmin = hmax = None
    exmin = exmax = False
    for m in f.metadata:
        if isinstance(m, at.Ge):
            hmin = m.ge
        elif isinstance(m, at.Gt):
            hmin, exmin = m.gt, True
        elif isinstance(m, at.Le):
            hmax = m.le
        elif isinstance(m, at.Lt):
            hmax, exmax = m.lt, True
    return FieldMeta(
        name=name,
        key=f.alias or name,
        description=f.description or "",
        unit=extra.get("unit"),
        hard_min=hmin,
        hard_max=hmax,
        exclusive_min=exmin,
        exclusive_max=exmax,
        soft_min=extra.get("soft_min"),
        soft_max=extra.get("soft_max"),
        step=extra.get("step"),
        preview=extra.get("preview", True),
    )


def field_meta(model_cls: type, key: str) -> FieldMeta:
    """Metadata for the field whose JSON key is ``key`` on ``model_cls``."""
    for name, f in model_cls.model_fields.items():
        if (f.alias or name) == key:
            return meta_from_fieldinfo(name, f)
    raise KeyError(f"{model_cls.__name__} has no field {key!r}")
