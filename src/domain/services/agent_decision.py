"""Strict parser for the only model-authored capability decision shape."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal, cast

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import AgentDecision

_V1_FIELDS = {"action", "tool_name", "arguments", "evidence_refs", "reason"}
_V2_FIELDS = _V1_FIELDS | {"uncertainty"}
_UNCERTAINTY = {"low", "medium", "high", "unknown"}
_MAX_REASON_CHARS = 2_000
_MAX_EVIDENCE_REFS = 64
_Uncertainty = Literal["low", "medium", "high", "unknown"]


def parse_agent_decision(
    raw: str | Mapping[str, Any], *, allow_legacy_v1: bool = False
) -> AgentDecision:
    """Parse exact v2 JSON; optionally admit stored v1 results as ``unknown``."""

    try:
        value = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise InvalidValue("agent decision is not valid JSON") from exc
    if not isinstance(value, dict):
        raise InvalidValue("agent decision must be an object")
    field_names = set(value)
    if field_names == _V1_FIELDS and allow_legacy_v1:
        value["uncertainty"] = "unknown"
    elif field_names != _V2_FIELDS:
        raise InvalidValue("agent decision fields do not match agent-decision.v2")
    action = value["action"]
    tool_name = value["tool_name"]
    arguments = value["arguments"]
    evidence_refs = value["evidence_refs"]
    reason = value["reason"]
    uncertainty_value = value["uncertainty"]
    if action not in {"NO_ACTION", "USE_TOOL"}:
        raise InvalidValue("unknown agent decision action")
    if not isinstance(arguments, dict) or not _is_json_value(arguments):
        raise InvalidValue("agent decision arguments must be a JSON object")
    if (
        not isinstance(evidence_refs, list)
        or len(evidence_refs) > _MAX_EVIDENCE_REFS
        or any(not isinstance(ref, str) or not ref for ref in evidence_refs)
    ):
        raise InvalidValue("agent decision evidence_refs are invalid")
    if not isinstance(reason, str) or not reason or len(reason) > _MAX_REASON_CHARS:
        raise InvalidValue("agent decision reason is invalid")
    if not isinstance(uncertainty_value, str) or uncertainty_value not in _UNCERTAINTY:
        raise InvalidValue("agent decision uncertainty is invalid")
    uncertainty = cast(_Uncertainty, uncertainty_value)
    if action == "NO_ACTION":
        if tool_name is not None or arguments:
            raise InvalidValue("NO_ACTION cannot carry a tool or arguments")
    elif not isinstance(tool_name, str) or not tool_name:
        raise InvalidValue("USE_TOOL requires tool_name")
    return AgentDecision(
        action=action,
        tool_name=tool_name,
        arguments=arguments,
        evidence_refs=tuple(evidence_refs),
        reason=reason,
        uncertainty=uncertainty,
    )


def _is_json_value(value: Any) -> bool:
    if value is None or isinstance(value, str | bool | int | float):
        return True
    if isinstance(value, list):
        return all(_is_json_value(item) for item in value)
    if isinstance(value, dict):
        return all(isinstance(key, str) and _is_json_value(item) for key, item in value.items())
    return False
