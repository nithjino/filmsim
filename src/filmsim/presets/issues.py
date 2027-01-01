from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from .paths import IdPath

Severity = Literal["error", "warning"]


@dataclass
class Issue:
    severity: Severity
    message: str
    path: str = "$"  # display JSON path
    idpath: IdPath = ()  # stable path for GUI navigation
    preset_id: str | None = None  # file the issue is about
    target: str | None = None  # session-level: session|stock|development|output|paper_stock|paper_development
    scope: Literal["file", "resolved"] = field(default="resolved")

    @property
    def is_error(self) -> bool:
        return self.severity == "error"

    def format(self) -> str:
        where = f"{self.preset_id}: " if self.preset_id else ""
        tgt = f"[{self.target}] " if self.target else ""
        return f"{self.severity.upper():7} {tgt}{where}{self.path}: {self.message}"
