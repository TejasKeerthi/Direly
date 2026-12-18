"""Strict, bounded evaluation ingestion contracts."""
from __future__ import annotations

import re
from typing import Any, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Slug = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
Name = Annotated[str, StringConstraints(min_length=1, max_length=120)]
ShortText = Annotated[str, StringConstraints(max_length=2000)]
Text = Annotated[str, StringConstraints(max_length=10000)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Failure(StrictModel):
    category: Name
    component: Name
    message: ShortText


class TraceEvent(StrictModel):
    timestamp_ms: float = Field(ge=0, le=3600000)
    type: Name
    component: Name = "agent"
    message: ShortText
    status: Literal["info", "success", "warning", "failure"] = "info"
    data: dict[str, Any] = Field(default_factory=dict, max_length=30)


class CaseResult(StrictModel):
    case_id: Slug
    input: Text
    expected: Text
    matcher: Literal["exact", "contains"] = "exact"
    output: Text = ""
    passed: bool
    latency_ms: float = Field(ge=0, le=3600000)
    error: Failure | None = None
    events: list[TraceEvent] = Field(default_factory=list, max_length=60)
    tags: list[Slug] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def check_failure(self):
        if self.passed and self.error is not None:
            raise ValueError("Passing cases cannot have a terminal error")
        if any(a.timestamp_ms > b.timestamp_ms for a, b in zip(self.events, self.events[1:])):
            raise ValueError("Trace timestamps must be chronological")
        return self


class RunUpload(StrictModel):
    project_id: Slug
    project_name: Name
    suite_id: Slug
    version: Slug
    description: ShortText = ""
    manifest: dict[Name, ShortText] = Field(default_factory=dict, max_length=80)
    cases: list[CaseResult] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def unique_cases(self):
        if len({c.case_id for c in self.cases}) != len(self.cases):
            raise ValueError("case_id must be unique within each run")
        return self


class ReplayRequest(StrictModel):
    baseline_id: Slug
    candidate_id: Slug
    scope: Literal["regressions", "full"] = "regressions"
    patch_id: Slug | None = None


_SECRET_KEY = re.compile(r"(^|[_.-])(api.?key|access.?token|refresh.?token|authorization|password|secret|private.?key|cookie|credentials)($|[_.-])", re.I)
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{6,}")
_INLINE_SECRET = re.compile(r"(?i)([\"']?(?:api[_-]?key|access[_-]?token|password|authorization|secret)[\"']?\s*[:=]\s*[\"']?)[^\s\"',;}]+")
_URI_CREDENTIALS = re.compile(r"(://)[^\s/@:]+:[^\s/@]+@")


def redact(value: Any) -> Any:
    """Best-effort redaction, not a replacement for sanitizing evaluation data."""
    if isinstance(value, dict):
        return {k: "[REDACTED]" if _SECRET_KEY.search(k) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        value = _BEARER.sub("Bearer [REDACTED]", value)
        value = _INLINE_SECRET.sub(r"\1[REDACTED]", value)
        return _URI_CREDENTIALS.sub(r"\1[REDACTED]@", value)
    return value
