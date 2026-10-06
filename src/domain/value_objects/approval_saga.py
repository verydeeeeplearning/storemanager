"""Canonical immutable payload for one approval-bound aggregate action."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from src.domain.errors import InvalidValue

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_RISK_TIERS = {"R2", "R3", "R4"}


def _required_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidValue(f"{label} must be non-empty text")
    return value.strip()


def _deadline(value: Any, label: str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise InvalidValue(f"{label} must be ISO-8601") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{label} must be timezone-aware")
    return value.astimezone(UTC)


def canonical_execute_before(value: datetime | str) -> str:
    """Normalize an immutable effect deadline to one UTC ISO representation."""

    return _deadline(value, "execute_before").isoformat()


@dataclass(frozen=True)
class ApprovedActionStep:
    """One server-validated child effect frozen before human approval."""

    step_index: int
    step_id: str
    step_kind: str
    tool_name: str
    tool_schema_hash: str
    risk_tier: str
    target_ref: str
    payload_ref: str
    payload_hash: str
    idempotency_key: str
    precondition_step_ids: tuple[str, ...]
    compensation_ref: str | None
    execute_before: str
    max_attempts: int
    timeout_seconds: int
    not_before: str | None = None


def canonicalize_aggregate_steps(
    *,
    run_id: str,
    approval_risk_tier: str,
    execute_before: datetime | str,
    steps: Sequence[Mapping[str, Any]],
) -> tuple[ApprovedActionStep, ...]:
    """Validate and freeze ordered child steps without widening one approval."""

    if approval_risk_tier not in _RISK_TIERS:
        raise InvalidValue("aggregate approval risk tier must be R2, R3, or R4")
    bundle_deadline = _deadline(execute_before, "execute_before")
    if not steps:
        raise InvalidValue("aggregate approval requires at least one step")
    if len(steps) > 50:
        raise InvalidValue("aggregate approval supports at most 50 steps")

    canonical: list[ApprovedActionStep] = []
    known_ids: set[str] = set()
    for index, raw in enumerate(steps):
        if not isinstance(raw, Mapping):
            raise InvalidValue("aggregate step must be an object")
        idempotency_key = _required_text(raw.get("idempotency_key"), "idempotency_key")
        raw_step_id = raw.get("step_id")
        step_id = (
            str(uuid5(NAMESPACE_URL, f"store-os:{run_id}:{index}:{idempotency_key}"))
            if raw_step_id is None
            else _required_text(raw_step_id, "step_id")
        )
        try:
            UUID(step_id)
        except ValueError as exc:
            raise InvalidValue("step_id must be a UUID") from exc
        if step_id in known_ids:
            raise InvalidValue("aggregate step_id must be unique")

        risk_tier = _required_text(raw.get("risk_tier"), "risk_tier")
        if risk_tier != approval_risk_tier:
            raise InvalidValue("aggregate steps cannot widen or mix approval risk tiers")
        payload_ref = _required_text(raw.get("payload_ref"), "payload_ref")
        payload_hash = raw.get("payload_hash") or hashlib.sha256(payload_ref.encode()).hexdigest()
        if not isinstance(payload_hash, str) or not _SHA256.fullmatch(payload_hash):
            raise InvalidValue("payload_hash must be a lowercase sha256")
        step_deadline = _deadline(raw.get("execute_before", bundle_deadline), "step execute_before")
        if step_deadline > bundle_deadline:
            raise InvalidValue("step execute_before cannot exceed the approval deadline")
        start = raw.get("not_before")
        not_before = None if start is None else _deadline(start, "step not_before")
        if not_before is not None and not_before >= step_deadline:
            raise InvalidValue("step not_before must precede its execution deadline")

        raw_preconditions = raw.get("precondition_step_ids")
        preconditions: tuple[str, ...]
        if raw_preconditions is None:
            preconditions = (canonical[-1].step_id,) if canonical else ()
        elif isinstance(raw_preconditions, (list, tuple)):
            preconditions = tuple(
                _required_text(item, "precondition_step_id") for item in raw_preconditions
            )
        else:
            raise InvalidValue("precondition_step_ids must be an array")
        if len(set(preconditions)) != len(preconditions) or any(
            item not in known_ids for item in preconditions
        ):
            raise InvalidValue("step preconditions must reference unique earlier steps")

        max_attempts = raw.get("max_attempts", 1)
        timeout_seconds = raw.get("timeout_seconds", 300)
        if type(max_attempts) is not int or not 1 <= max_attempts <= 10:
            raise InvalidValue("max_attempts must be an integer between 1 and 10")
        if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 3600:
            raise InvalidValue("timeout_seconds must be an integer between 1 and 3600")
        compensation = raw.get("compensation_ref")
        if compensation is not None:
            compensation = _required_text(compensation, "compensation_ref")

        step = ApprovedActionStep(
            step_index=index,
            step_id=step_id,
            step_kind=_required_text(raw.get("step_kind"), "step_kind"),
            tool_name=_required_text(raw.get("tool_name"), "tool_name"),
            tool_schema_hash=_required_text(raw.get("tool_schema_hash"), "tool_schema_hash"),
            risk_tier=risk_tier,
            target_ref=_required_text(raw.get("target_ref"), "target_ref"),
            payload_ref=payload_ref,
            payload_hash=payload_hash,
            idempotency_key=idempotency_key,
            precondition_step_ids=preconditions,
            compensation_ref=compensation,
            execute_before=step_deadline.isoformat(),
            max_attempts=max_attempts,
            timeout_seconds=timeout_seconds,
            not_before=None if not_before is None else not_before.isoformat(),
        )
        canonical.append(step)
        known_ids.add(step_id)
    return tuple(canonical)


def _step_payload(step: ApprovedActionStep) -> dict[str, Any]:
    item = asdict(step)
    item["precondition_step_ids"] = list(item["precondition_step_ids"])
    # Absence preserves every historical frozen envelope and approval hash.
    if item["not_before"] is None:
        item.pop("not_before")
    return item


def aggregate_steps_payload(steps: Sequence[ApprovedActionStep]) -> list[dict[str, Any]]:
    """Return the JSON-safe representation stored on the approval envelope."""

    return [_step_payload(step) for step in steps]


def aggregate_payload_hash(
    steps: Sequence[Mapping[str, Any]] | Sequence[ApprovedActionStep],
) -> str:
    """Hash the exact ordered step bundle with canonical JSON encoding."""

    payload: list[dict[str, Any]] = []
    for step in steps:
        if isinstance(step, ApprovedActionStep):
            payload.append(_step_payload(step))
        else:
            payload.append(dict(step))
    try:
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise InvalidValue("aggregate steps must be canonical JSON") from exc
    return hashlib.sha256(encoded).hexdigest()
