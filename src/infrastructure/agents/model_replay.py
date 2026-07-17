"""Durable exact replay for bounded inner-agent model turns.

The outer LangGraph checkpoint is intentionally the only graph checkpoint.  A
provider response can nevertheless settle before that checkpoint is committed,
so each inner model turn first claims a durable request identity and persists a
PII-free typed result before returning it to LangChain.  A pending claim is never
automatically stolen: without provider-side idempotency, retrying an ambiguous
remote call would be less safe than failing closed for operator reconciliation.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from threading import Lock
from typing import Any, Protocol

from psycopg import Connection
from psycopg.errors import CheckViolation, InsufficientPrivilege
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    AgentDecision,
    ModelDecision,
    ModelRequest,
    ModelResult,
    ModelUsage,
    PolicySnapshot,
)
from src.domain.services.agent_decision import parse_agent_decision
from src.domain.services.model_pricing import estimate_cost_krw
from src.domain.services.safe_model_data import (
    contains_person_name_field,
    contains_sensitive_identity_data,
    sanitize_model_data,
    sanitize_model_text,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]

_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,500}$")
_REQUIRED_USAGE_FIELDS = frozenset(
    {
        "input_tokens",
        "output_tokens",
        "model_name",
        "latency_ms",
        "estimated_cost_krw",
        "usage_provenance",
        "usage_estimator_version",
    }
)


class ModelReplayError(RuntimeError):
    """Base class for a fail-closed inner model replay condition."""


class ModelReplayConflict(ModelReplayError):
    """A logical request identity was reused with different frozen inputs/results."""


class ModelReplayPending(ModelReplayError):
    """Another worker owns an ambiguous or in-flight provider call."""


@dataclass(frozen=True)
class ModelReplayClaim:
    owner_token: str | None = None
    result: ModelResult | None = None


class InnerModelReplayStore(Protocol):
    """Claim once and complete once for one tenant/run/model request."""

    def claim(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        binding_digest: str,
    ) -> ModelReplayClaim: ...

    def complete(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        binding_digest: str,
        owner_token: str,
        result: ModelResult,
    ) -> ModelResult: ...


@dataclass
class _MemoryRecord:
    binding_digest: str
    owner_token_digest: str
    runtime_identity: dict[str, Any]
    policy_snapshot: dict[str, Any]
    result_payload: dict[str, Any] | None = None
    result_digest: str | None = None


class InMemoryInnerModelReplayStore:
    """Thread-safe contract twin; production composition uses the Postgres store."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._records: dict[tuple[str, str, str], _MemoryRecord] = {}

    def claim(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        binding_digest: str,
    ) -> ModelReplayClaim:
        _validate_key(request, binding_digest)
        key = _key(request)
        with self._lock:
            record = self._records.get(key)
            if record is None:
                token = secrets.token_hex(32)
                self._records[key] = _MemoryRecord(
                    binding_digest=binding_digest,
                    owner_token_digest=_owner_token_digest(token),
                    runtime_identity=asdict(request.identity),
                    policy_snapshot=asdict(policy),
                )
                return ModelReplayClaim(owner_token=token)
            if (
                record.binding_digest != binding_digest
                or record.runtime_identity != asdict(request.identity)
                or record.policy_snapshot != asdict(policy)
            ):
                raise ModelReplayConflict("inner model request binding collision")
            if record.result_payload is None:
                raise ModelReplayPending("inner model request has an unresolved durable claim")
            return ModelReplayClaim(result=_result_from_payload(record.result_payload))

    def complete(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        binding_digest: str,
        owner_token: str,
        result: ModelResult,
    ) -> ModelResult:
        _validate_key(request, binding_digest)
        canonical = canonical_model_result(request, result)
        payload = _result_payload(canonical)
        digest = _payload_digest(payload)
        key = _key(request)
        with self._lock:
            record = self._records.get(key)
            if record is None:
                raise ModelReplayConflict("inner model replay claim is missing")
            if (
                record.binding_digest != binding_digest
                or record.runtime_identity != asdict(request.identity)
                or record.policy_snapshot != asdict(policy)
            ):
                raise ModelReplayConflict("inner model request binding collision")
            if record.result_payload is not None:
                if record.result_digest != digest or record.result_payload != payload:
                    raise ModelReplayConflict("inner model result collision")
                return _result_from_payload(record.result_payload)
            if not secrets.compare_digest(
                record.owner_token_digest, _owner_token_digest(owner_token)
            ):
                raise ModelReplayConflict("inner model replay claim owner mismatch")
            record.result_payload = payload
            record.result_digest = digest
            return canonical


class PostgresInnerModelReplayStore:
    """Function-only durable claim and immutable typed-result ledger.

    The application role deliberately has no table privileges.  The two
    SECURITY DEFINER functions repeat the live graph-run lease checks while
    holding the run row lock; this adapter never reads or mutates replay rows
    directly and never sends the bearer owner token to Postgres.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def claim(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        binding_digest: str,
    ) -> ModelReplayClaim:
        _validate_key(request, binding_digest)
        identity = request.identity
        lease_owner, run_version = _active_run_claim(request)
        owner_token = secrets.token_hex(32)
        owner_digest = _owner_token_digest(owner_token)
        try:
            with self._connect() as conn, conn.transaction():
                GucTenantScope(
                    identity.tenant_id,
                    actor_id=lease_owner,
                    actor_role="platform_service_account",
                ).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT * FROM app.claim_inner_model_result("
                        "%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            identity.tenant_id,
                            identity.run_id,
                            request.request_id,
                            binding_digest,
                            owner_digest,
                            Jsonb(asdict(identity)),
                            Jsonb(asdict(policy)),
                            lease_owner,
                            run_version,
                        ),
                    )
                    row = cur.fetchone()
        except (CheckViolation, InsufficientPrivilege) as exc:
            raise ModelReplayConflict("inner model replay claim was rejected") from exc
        if row is None:
            raise ModelReplayConflict("inner model replay claim returned no result")
        if row["claimed"]:
            if (
                row["replay_status"] != "pending"
                or row["replay_result_payload"] is not None
                or row["replay_result_digest"] is not None
            ):
                raise ModelReplayConflict("inner model replay claim is non-canonical")
            return ModelReplayClaim(owner_token=owner_token)
        if row["replay_status"] != "completed" or row["replay_result_payload"] is None:
            raise ModelReplayPending("inner model request has an unresolved durable claim")
        payload = dict(row["replay_result_payload"])
        if row["replay_result_digest"] != _payload_digest(payload):
            raise ModelReplayConflict("inner model replay payload digest mismatch")
        return ModelReplayClaim(result=_result_from_payload(payload))

    def complete(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        binding_digest: str,
        owner_token: str,
        result: ModelResult,
    ) -> ModelResult:
        _validate_key(request, binding_digest)
        if not isinstance(owner_token, str) or len(owner_token) != 64:
            raise ModelReplayConflict("inner model replay claim owner is invalid")
        canonical = canonical_model_result(request, result)
        payload = _result_payload(canonical)
        digest = _payload_digest(payload)
        identity = request.identity
        lease_owner, run_version = _active_run_claim(request)
        try:
            with self._connect() as conn, conn.transaction():
                GucTenantScope(
                    identity.tenant_id,
                    actor_id=lease_owner,
                    actor_role="platform_service_account",
                ).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT * FROM app.complete_inner_model_result("
                        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            identity.tenant_id,
                            identity.run_id,
                            request.request_id,
                            binding_digest,
                            _owner_token_digest(owner_token),
                            Jsonb(asdict(identity)),
                            Jsonb(asdict(policy)),
                            lease_owner,
                            run_version,
                            Jsonb(payload),
                            digest,
                        ),
                    )
                    row = cur.fetchone()
        except (CheckViolation, InsufficientPrivilege) as exc:
            raise ModelReplayConflict("inner model replay completion was rejected") from exc
        if row is None or row["replay_status"] != "completed":
            raise ModelReplayConflict("inner model replay completion returned no result")
        existing = dict(row["replay_result_payload"] or {})
        if row["replay_result_digest"] != digest or existing != payload:
            raise ModelReplayConflict("inner model result collision")
        return _result_from_payload(existing)


def canonical_model_result(request: ModelRequest, result: ModelResult) -> ModelResult:
    """Return the only replayable, PII-free representation of one gateway result."""

    if result.request_id != request.request_id:
        raise ModelReplayConflict("model result request identity mismatch")
    if result.memory_candidates or result.model_request_ids:
        raise ModelReplayConflict("per-turn model result contains outer-runtime state")

    structured = result.structured_output
    if result.decision is not ModelDecision.BLOCK and structured is None:
        try:
            structured = parse_agent_decision(result.output_ref or "", allow_legacy_v1=True)
        except InvalidValue as exc:
            raise ModelReplayConflict("model result has no replayable AgentDecision") from exc
    if result.decision is ModelDecision.BLOCK and structured is not None:
        raise ModelReplayConflict("blocked model result cannot carry a decision")

    safe_decision: AgentDecision | None = None
    if structured is not None:
        raw_decision = {
            "action": structured.action,
            "tool_name": structured.tool_name,
            "arguments": dict(structured.arguments),
            "evidence_refs": list(structured.evidence_refs),
            "reason": structured.reason,
            "uncertainty": structured.uncertainty,
        }
        try:
            safe_payload = sanitize_model_data(
                raw_decision,
                max_depth=12,
                max_collection=100,
                max_string_bytes=4_096,
            )
        except ValueError as exc:
            raise ModelReplayConflict("model result is unsafe for durable replay") from exc
        if _has_sensitive_text(safe_payload):
            raise ModelReplayConflict("model result contains PII or secret material")
        try:
            safe_decision = parse_agent_decision(safe_payload, allow_legacy_v1=True)
        except InvalidValue as exc:
            raise ModelReplayConflict("model result is not a compatible agent decision") from exc

    safe_reason: str | None = None
    if result.reason is not None:
        try:
            safe_reason = sanitize_model_text(result.reason, max_bytes=2_000)
        except ValueError as exc:
            raise ModelReplayConflict("model result reason is unsafe") from exc
        if _has_sensitive_text(safe_reason):
            raise ModelReplayConflict("model result reason contains PII or secret material")

    usage = _canonical_usage(result.usage, request, blocked=result.decision is ModelDecision.BLOCK)
    output_ref = (
        None
        if result.output_ref is None
        else "sha256:" + hashlib.sha256(result.output_ref.encode("utf-8")).hexdigest()
    )
    if result.output_ref is not None and re.fullmatch(r"sha256:[0-9a-f]{64}", result.output_ref):
        output_ref = result.output_ref
    return ModelResult(
        request_id=request.request_id,
        decision=result.decision,
        output_ref=output_ref,
        structured_output=safe_decision,
        usage=usage,
        reason=safe_reason,
    )


def _canonical_usage(
    usage: Mapping[str, Any], request: ModelRequest, *, blocked: bool
) -> ModelUsage:
    keys = frozenset(usage)
    if keys != _REQUIRED_USAGE_FIELDS:
        raise ModelReplayConflict("model usage is not replayable")
    counters = ("input_tokens", "output_tokens", "latency_ms", "estimated_cost_krw")
    if any(type(usage[name]) is not int or usage[name] < 0 for name in counters):
        raise ModelReplayConflict("model usage counters are invalid")
    model_name = usage["model_name"]
    if not isinstance(model_name, str):
        raise ModelReplayConflict("model usage model name is invalid")
    try:
        model_name = sanitize_model_text(model_name, max_bytes=300)
    except ValueError as exc:
        raise ModelReplayConflict("model usage model name is unsafe") from exc
    if not blocked and (not model_name or model_name != request.identity.model_name):
        raise ModelReplayConflict("model usage model identity mismatch")
    expected_cost = estimate_cost_krw(
        model_name,
        int(usage["input_tokens"]),
        int(usage["output_tokens"]),
    )
    if usage["estimated_cost_krw"] != expected_cost:
        raise ModelReplayConflict("model usage cost evidence is inconsistent")
    provenance = usage["usage_provenance"]
    estimator = usage["usage_estimator_version"]
    if provenance not in {"measured", "estimated"}:
        raise ModelReplayConflict("model usage provenance is invalid")
    if not isinstance(estimator, str):
        raise ModelReplayConflict("model usage estimator evidence is invalid")
    try:
        estimator = sanitize_model_text(estimator, max_bytes=300)
    except ValueError as exc:
        raise ModelReplayConflict("model usage estimator evidence is unsafe") from exc
    if not estimator:
        raise ModelReplayConflict("model usage estimator evidence is invalid")
    return ModelUsage(
        input_tokens=int(usage["input_tokens"]),
        output_tokens=int(usage["output_tokens"]),
        model_name=model_name,
        latency_ms=int(usage["latency_ms"]),
        estimated_cost_krw=int(usage["estimated_cost_krw"]),
        usage_provenance=provenance,
        usage_estimator_version=estimator,
    )


def _has_sensitive_text(value: Any) -> bool:
    return contains_sensitive_identity_data(value) or contains_person_name_field(value)


def _result_payload(result: ModelResult) -> dict[str, Any]:
    decision = result.structured_output
    return {
        "request_id": result.request_id,
        "decision": result.decision.value,
        "output_ref": result.output_ref,
        "structured_output": (
            None
            if decision is None
            else {
                "action": decision.action,
                "tool_name": decision.tool_name,
                "arguments": dict(decision.arguments),
                "evidence_refs": list(decision.evidence_refs),
                "reason": decision.reason,
                "uncertainty": decision.uncertainty,
            }
        ),
        "usage": dict(result.usage),
        "reason": result.reason,
    }


def _result_from_payload(payload: Mapping[str, Any]) -> ModelResult:
    expected = {"request_id", "decision", "output_ref", "structured_output", "usage", "reason"}
    if set(payload) != expected:
        raise ModelReplayConflict("inner model replay payload shape mismatch")
    output_ref = payload["output_ref"]
    if output_ref is not None and (
        not isinstance(output_ref, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", output_ref)
    ):
        raise ModelReplayConflict("inner model replay output reference is invalid")
    # A validated content digest is opaque entropy. Scanning it as prose can
    # produce false phone-number matches and reject an otherwise canonical row.
    scannable_payload = {key: value for key, value in payload.items() if key != "output_ref"}
    if contains_sensitive_identity_data(scannable_payload) or contains_person_name_field(
        scannable_payload
    ):
        raise ModelReplayConflict("inner model replay payload contains sensitive identity data")
    raw_decision = payload["structured_output"]
    try:
        structured = (
            None
            if raw_decision is None
            else parse_agent_decision(raw_decision, allow_legacy_v1=True)
        )
        decision = ModelDecision(str(payload["decision"]))
    except (InvalidValue, ValueError, TypeError) as exc:
        raise ModelReplayConflict("inner model replay payload is invalid") from exc
    usage = payload["usage"]
    if not isinstance(usage, Mapping):
        raise ModelReplayConflict("inner model replay usage is invalid")
    usage_keys = frozenset(usage)
    if usage_keys != _REQUIRED_USAGE_FIELDS:
        raise ModelReplayConflict("inner model replay usage is invalid")
    counters = ("input_tokens", "output_tokens", "latency_ms", "estimated_cost_krw")
    if any(type(usage[name]) is not int or usage[name] < 0 for name in counters):
        raise ModelReplayConflict("inner model replay usage is invalid")
    if not isinstance(usage["model_name"], str):
        raise ModelReplayConflict("inner model replay usage is invalid")
    expected_cost = estimate_cost_krw(
        usage["model_name"], usage["input_tokens"], usage["output_tokens"]
    )
    if usage["estimated_cost_krw"] != expected_cost:
        raise ModelReplayConflict("inner model replay usage cost is inconsistent")
    provenance = usage["usage_provenance"]
    estimator = usage["usage_estimator_version"]
    if provenance not in {"measured", "estimated"} or not isinstance(estimator, str):
        raise ModelReplayConflict("inner model replay usage is invalid")
    if not estimator.strip():
        raise ModelReplayConflict("inner model replay usage is invalid")
    decoded_usage = ModelUsage(
        input_tokens=usage["input_tokens"],
        output_tokens=usage["output_tokens"],
        model_name=usage["model_name"],
        latency_ms=usage["latency_ms"],
        estimated_cost_krw=usage["estimated_cost_krw"],
        usage_provenance=provenance,
        usage_estimator_version=estimator,
    )
    reason = payload["reason"]
    if reason is not None and not isinstance(reason, str):
        raise ModelReplayConflict("inner model replay reason is invalid")
    result = ModelResult(
        request_id=str(payload["request_id"]),
        decision=decision,
        output_ref=output_ref,
        structured_output=structured,
        usage=decoded_usage,
        reason=reason,
    )
    # Stored rows were canonicalized before insert; digest plus this bounded decode
    # prevents a future migration from silently broadening the replay payload.
    if _result_payload(result) != dict(payload):
        raise ModelReplayConflict("inner model replay payload is non-canonical")
    return result


def _payload_digest(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_key(request: ModelRequest, binding_digest: str) -> None:
    if (
        not _REQUEST_ID.fullmatch(request.request_id)
        or not _DIGEST.fullmatch(binding_digest)
        or not request.identity.tenant_id
        or not request.identity.run_id
    ):
        raise ModelReplayConflict("inner model replay key is invalid")


def _active_run_claim(request: ModelRequest) -> tuple[str, int]:
    lease_owner = request.lease_owner
    run_version = request.run_version
    if (
        not isinstance(lease_owner, str)
        or not lease_owner.strip()
        or type(run_version) is not int
        or run_version < 0
    ):
        raise ModelReplayConflict("inner model replay requires an active run claim")
    return lease_owner, run_version


def _owner_token_digest(owner_token: str) -> str:
    if not isinstance(owner_token, str) or not re.fullmatch(r"[0-9a-f]{64}", owner_token):
        raise ModelReplayConflict("inner model replay claim owner is invalid")
    return hashlib.sha256(owner_token.encode("ascii")).hexdigest()


def _key(request: ModelRequest) -> tuple[str, str, str]:
    identity = request.identity
    return identity.tenant_id, identity.run_id, request.request_id
