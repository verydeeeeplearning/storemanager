"""Durable runtime trajectory and active trace fan-out (PLAN_39 M0.5)."""

from __future__ import annotations

import json
import logging
import os
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.interfaces.ports import (
    ModelUsage,
    ObservabilityEnvelope,
    PolicySnapshot,
    RuntimeIdentity,
)
from src.domain.services.observability import (
    REQUIRED_SPAN_NAMES,
    TRACE_RETENTION_CLASS_KEY,
    has_ref_shape,
    is_opaque_ref,
    prepare_trace_export,
    tenant_trace_enabled,
    traceparent_for,
)
from src.infrastructure.app_env import app_env, is_prod
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger(__name__)

ACTIVE_TRACE_BASELINE_REF = "trace-baseline:runtime-v4"
ACTIVE_TRACE_BASELINE: dict[str, tuple[str, ...]] = {
    "no_action": ("agent.run", "agent.step", "trace.persist"),
    "model_no_action": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "trace.persist",
    ),
    "model_block": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "guardrail.block",
        "trace.persist",
    ),
    "model_no_cost_block": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "guardrail.block",
        "trace.persist",
    ),
    "policy_deny": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "guardrail.block",
        "trace.persist",
    ),
    "sync_success": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "driver.call",
        "trace.persist",
    ),
    "sync_failure": ("agent.run", "guardrail.block", "trace.persist"),
    "model_failure": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "guardrail.block",
        "trace.persist",
    ),
    "case_terminal": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "trace.persist",
    ),
    "tool_failure": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "guardrail.block",
        "trace.persist",
    ),
    "interrupt": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "approval.gate",
        "trace.persist",
    ),
    "resume_approve": ("agent.run", "approval.gate", "driver.call", "trace.persist"),
    "resume_reject": ("agent.run", "approval.gate", "trace.persist"),
    "outbox_success": ("agent.run", "outbox.dispatch", "trace.persist"),
    "outbox_failure": (
        "agent.run",
        "outbox.dispatch",
        "guardrail.block",
        "trace.persist",
    ),
}


class TracePublishError(RuntimeError):
    """A required durable or external trace sink did not accept an event."""


@dataclass(frozen=True)
class TrajectoryEventView:
    event_seq: int
    event_name: str
    span_id: str
    payload_ref: str | None
    cost_ref: str | None
    eval_ref: str | None
    graph_version: str
    prompt_version: str
    agent_version: str
    model_name: str | None
    tool_registry_version: str
    model_policy_version: str
    policy_version: str


@dataclass(frozen=True)
class TrajectoryAppendResult:
    event_id: str
    created: bool


@dataclass(frozen=True)
class TrajectoryCoverage:
    terminal_path: str
    required: int
    observed: int
    missing: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return not self.missing


TERMINAL_TRACE_PATHS = frozenset(
    {
        "no_action",
        "model_no_action",
        "model_block",
        "model_no_cost_block",
        "policy_deny",
        "sync_success",
        "sync_failure",
        "model_failure",
        "tool_failure",
        "case_terminal",
        "interrupt",
        "resume_approve",
        "resume_reject",
        "outbox_success",
        "outbox_failure",
    }
)

_TRACE_FAILURE_STATUSES = frozenset(
    {"failed", "timed_out", "cancelled", "version_unavailable", "no_progress", "stalled"}
)


def _committed_case_terminal_ref(value: str | None) -> bool:
    if not isinstance(value, str):
        return False
    namespace, _, identifier = value.partition(":")
    if namespace not in {"manager-agent-case-question", "manager-agent-handover"}:
        return False
    try:
        return str(UUID(identifier)) == identifier
    except ValueError:
        return False


def trajectory_coverage(
    event_names: tuple[str, ...],
    required_events_by_path: dict[str, tuple[str, ...]] | dict[str, list[str]],
    *,
    terminal_path: str | None = None,
    terminal_status: str | None = None,
    terminal_payload_ref: str | None = None,
) -> TrajectoryCoverage:
    """Evaluate the ordered frozen baseline for the path the run actually took."""
    if terminal_path is None:
        paths = tuple(required_events_by_path)
        if len(paths) == 1:
            terminal_path = paths[0]
        else:
            names = frozenset(event_names)
            if "outbox.dispatch" in names:
                terminal_path = "outbox_failure" if "guardrail.block" in names else "outbox_success"
            elif terminal_status in _TRACE_FAILURE_STATUSES:
                if (
                    terminal_status == "cancelled"
                    and "guardrail.block" not in names
                    and _committed_case_terminal_ref(terminal_payload_ref)
                ):
                    terminal_path = "case_terminal"
                elif "tool.call" in names or "driver.call" in names:
                    terminal_path = "tool_failure"
                elif names.intersection(
                    {
                        "privacy.policy_decision",
                        "redaction.apply",
                        "model.turn",
                        "output.sanitize",
                        "eval.sample_decision",
                    }
                ):
                    terminal_path = "model_failure"
                else:
                    terminal_path = "sync_failure"
            elif terminal_status == "approval_rejected":
                terminal_path = "resume_reject"
            elif terminal_status == "waiting_approval":
                terminal_path = "interrupt"
            elif terminal_status in {"policy_denied", "policy_drift"}:
                terminal_path = "policy_deny"
            elif terminal_status in {"model_blocked", "budget_exhausted"}:
                terminal_path = "model_block" if "model.turn" in names else "model_no_cost_block"
            elif "approval.gate" in names and "driver.call" in names:
                terminal_path = "resume_approve"
            elif "driver.call" in names:
                terminal_path = "sync_success"
            elif "model.turn" in names:
                terminal_path = "model_block" if "guardrail.block" in names else "model_no_action"
            elif "guardrail.block" in names:
                terminal_path = "sync_failure"
            else:
                terminal_path = "no_action"
    required = tuple(required_events_by_path.get(terminal_path, ()))
    if not required:
        raise ValueError("terminal path is absent from the frozen baseline")
    cursor = 0
    missing: list[str] = []
    for required_event in required:
        try:
            cursor = event_names.index(required_event, cursor) + 1
        except ValueError:
            missing.append(required_event)
    return TrajectoryCoverage(
        terminal_path,
        len(required),
        len(required) - len(missing),
        tuple(missing),
    )


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _require_ref(value: str | None, name: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    if not value or ":" not in value or any(char.isspace() for char in value):
        raise ValueError(f"{name} must be an opaque reference")


def _safe_ref(value: str | None) -> str | None:
    """`payload_ref` 를 불투명하게 만든다 — 아는 ref 모양만 통과시킨다.

    판정은 도메인이 소유한다(`is_opaque_ref`). 여기서는 **떨어진 이유가 무엇인지**를
    구분해 남긴다: 구조는 맞는데 PII 패턴에 걸려 해싱된 경우는 조인이 끊기므로
    조용히 지나가면 안 된다. 로그에는 네임스페이스만 남긴다 — 값은 남기지 않는다.
    """
    if value is None:
        return None
    if is_opaque_ref(value):
        return value
    if has_ref_shape(value):
        _log.warning(
            "payload_ref hashed despite ref shape: namespace=%s (PII pattern matched)",
            value.partition(":")[0],
        )
    return "sha256:" + sha256(value.encode()).hexdigest()


def _validate_envelope(
    envelope: ObservabilityEnvelope,
    identity: RuntimeIdentity,
    policy: PolicySnapshot,
    baseline_ref: str,
) -> None:
    _require_ref(baseline_ref, "baseline_ref")
    for name, value in (
        ("trace_id", envelope.trace_id),
        ("span_id", envelope.span_id),
        ("run_id", envelope.run_id),
        ("session_id", envelope.session_id),
        ("capability", envelope.capability),
        ("retention_class", envelope.retention_class),
    ):
        if not value or not value.strip():
            raise ValueError(f"{name} must be non-empty")
    if envelope.parent_span_id is not None and not envelope.parent_span_id.strip():
        raise ValueError("parent_span_id must be non-empty when present")
    for ref_name, ref_value in (
        ("payload_ref", envelope.payload_ref),
        ("payload_ref_acl", envelope.payload_ref_acl),
        ("cost_ref", envelope.cost_ref),
        ("eval_ref", envelope.eval_ref),
    ):
        _require_ref(ref_value, ref_name, optional=True)
    if envelope.event_name not in REQUIRED_SPAN_NAMES:
        raise ValueError("unknown runtime trace event")
    if envelope.event_seq <= 0:
        raise ValueError("event_seq must be positive")
    if envelope.event_name == "model.turn" and envelope.cost_ref is None:
        raise ValueError("model.turn requires a durable cost_ref")
    try:
        occurred_at = datetime.fromisoformat(envelope.started_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("started_at must be ISO-8601") from exc
    if occurred_at.utcoffset() is None:
        raise ValueError("started_at must be timezone-aware")

    identity_pairs = {
        "tenant_id": identity.tenant_id,
        "store_id": identity.store_id,
        "actor_id": identity.actor_id,
        "actor_role": identity.actor_role,
        "session_id": identity.session_id,
        "run_id": identity.run_id,
        "trace_id": identity.trace_id,
        "graph_version": identity.graph_version,
        "prompt_version": identity.prompt_version,
        "agent_version": identity.agent_version,
        "model_name": identity.model_name,
        "tool_registry_version": identity.tool_registry_version,
        "model_policy_version": identity.model_policy_version,
    }
    for field, expected in identity_pairs.items():
        if getattr(envelope, field) != expected:
            raise ValueError(f"trace {field} does not match frozen identity")
    policy_pairs = {
        "tenant_id": policy.tenant_id,
        "policy_snapshot_hash": policy.snapshot_hash,
        "tool_registry_version": policy.tool_registry_version,
        "model_policy_version": policy.model_policy_version,
        "redaction_policy_ref": policy.redaction_policy_ref,
        "trace_policy_ref": policy.trace_policy_ref,
    }
    for field, expected in policy_pairs.items():
        if getattr(envelope, field) != expected:
            raise ValueError(f"trace {field} does not match frozen policy")
    if identity.policy_version != policy.policy_version:
        raise ValueError("identity and policy version mismatch")


#: 재발화가 **불변 저장본과 다르면** 거부한다. 배치는 이 판정을 행마다 반복하므로 함수로 뺀다.
_IMMUTABLE_EVENT_FIELDS = (
    "event_name",
    "parent_span_id",
    "data_class",
    "retention_class",
    "payload_ref",
    "payload_ref_acl",
    "cost_ref",
    "eval_ref",
)


def _replayed(
    envelope: ObservabilityEnvelope, existing: Any, baseline_ref: str
) -> tuple[TrajectoryAppendResult, ObservabilityEnvelope]:
    """이미 있는 span 을 `created=False` 로 돌려준다. 저장본과 다르면 거부한다."""
    expected: dict[str, Any] = {name: getattr(envelope, name) for name in _IMMUTABLE_EVENT_FIELDS}
    expected["baseline_ref"] = baseline_ref
    if any(existing[name] != value for name, value in expected.items()):
        raise ValueError("trajectory retry differs from the immutable stored event")
    stored = replace(
        envelope,
        event_seq=int(existing["event_seq"]),
        started_at=existing["occurred_at"].isoformat(),
    )
    return TrajectoryAppendResult(str(existing["id"]), False), stored


def _trajectory_event_id(identity: RuntimeIdentity, stored: ObservabilityEnvelope) -> str:
    """이벤트 id 는 (tenant, run, seq, span) 에서 결정론적으로 파생된다."""
    return str(
        uuid5(
            NAMESPACE_URL,
            f"store-os:trajectory:{identity.tenant_id}:{identity.run_id}:"
            f"{stored.event_seq}:{stored.span_id}",
        )
    )


def _insert_trajectory_event(
    cur: Any,
    identity: RuntimeIdentity,
    policy: PolicySnapshot,
    stored: ObservabilityEnvelope,
    baseline_ref: str,
    event_id: str,
) -> None:
    """append-only 기록. 컬럼 목록은 단일 출처다 — 배치·단건이 같은 문장을 쓴다."""
    cur.execute(
        "INSERT INTO agent_trajectory_events("
        "id,tenant_id,run_id,trace_id,session_id,capability,event_seq,event_name,"
        "span_id,parent_span_id,occurred_at,graph_version,prompt_version,agent_version,"
        "model_name,tool_registry_version,model_policy_version,policy_version,"
        "policy_snapshot_hash,redaction_policy_ref,trace_policy_ref,data_class,"
        "retention_class,payload_ref,payload_ref_acl,cost_ref,eval_ref,baseline_ref) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
        "%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            event_id,
            identity.tenant_id,
            identity.run_id,
            identity.trace_id,
            identity.session_id,
            stored.capability,
            stored.event_seq,
            stored.event_name,
            stored.span_id,
            stored.parent_span_id,
            stored.started_at,
            identity.graph_version,
            identity.prompt_version,
            identity.agent_version,
            identity.model_name,
            identity.tool_registry_version,
            identity.model_policy_version,
            identity.policy_version,
            policy.snapshot_hash,
            policy.redaction_policy_ref,
            policy.trace_policy_ref,
            stored.data_class,
            stored.retention_class,
            stored.payload_ref,
            stored.payload_ref_acl,
            stored.cost_ref,
            stored.eval_ref,
            baseline_ref,
        ),
    )


class PostgresTrajectoryStore:
    """Append-only, RLS-scoped trajectory store with exact run snapshot binding."""

    def __init__(self, conn_factory: Any) -> None:
        self._connect = conn_factory

    def register_baseline(
        self,
        *,
        tenant_id: str,
        capability: str,
        baseline_ref: str,
        revision: int,
        required_events_by_path: dict[str, tuple[str, ...]],
    ) -> str:
        _require_ref(baseline_ref, "baseline_ref")
        if revision <= 0 or not required_events_by_path:
            raise ValueError("baseline revision and terminal paths are required")
        for path, events in required_events_by_path.items():
            if (
                path not in TERMINAL_TRACE_PATHS
                or not events
                or any(event not in REQUIRED_SPAN_NAMES for event in events)
            ):
                raise ValueError("invalid terminal trace baseline")
        baseline_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:trace-baseline:{tenant_id}:{capability}:{baseline_ref}",
            )
        )
        payload = {path: list(events) for path, events in sorted(required_events_by_path.items())}
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO agent_trace_baselines("
                    "id,tenant_id,capability,baseline_ref,revision,required_events_by_path) "
                    "VALUES (%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,capability,baseline_ref) DO NOTHING",
                    (
                        baseline_id,
                        tenant_id,
                        capability,
                        baseline_ref,
                        revision,
                        Jsonb(payload),
                    ),
                )
                cur.execute(
                    "SELECT revision,required_events_by_path FROM agent_trace_baselines "
                    "WHERE tenant_id=%s AND capability=%s AND baseline_ref=%s",
                    (tenant_id, capability, baseline_ref),
                )
                frozen = cur.fetchone()
                assert frozen is not None
                if int(frozen["revision"]) != revision or _canonical(
                    frozen["required_events_by_path"]
                ) != _canonical(payload):
                    raise ValueError("baseline_ref is already frozen to another revision")
        return baseline_ref

    def append(
        self,
        envelope: ObservabilityEnvelope,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
    ) -> TrajectoryAppendResult:
        _validate_envelope(envelope, identity, policy, baseline_ref)
        event_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:trajectory:{identity.tenant_id}:{identity.run_id}:"
                f"{envelope.event_seq}:{envelope.span_id}",
            )
        )
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT runtime_identity, policy_snapshot, capability "
                    "FROM graph_runs WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (identity.tenant_id, identity.run_id),
                )
                run = cur.fetchone()
                if run is None:
                    raise ValueError("trajectory run does not exist in tenant scope")
                if _canonical(run["runtime_identity"]) != _canonical(asdict(identity)):
                    raise ValueError("trajectory identity differs from frozen run identity")
                if _canonical(run["policy_snapshot"]) != _canonical(asdict(policy)):
                    raise ValueError("trajectory policy differs from frozen run policy")
                if run["capability"] != envelope.capability:
                    raise ValueError("trajectory capability differs from frozen run")
                cur.execute(
                    "SELECT * FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s AND event_seq=%s",
                    (identity.tenant_id, identity.run_id, envelope.event_seq),
                )
                existing = cur.fetchone()
                if existing is not None:
                    occurred_at = datetime.fromisoformat(envelope.started_at.replace("Z", "+00:00"))
                    expected = {
                        "id": event_id,
                        "trace_id": identity.trace_id,
                        "session_id": identity.session_id,
                        "capability": envelope.capability,
                        "event_name": envelope.event_name,
                        "span_id": envelope.span_id,
                        "parent_span_id": envelope.parent_span_id,
                        "occurred_at": occurred_at,
                        "graph_version": identity.graph_version,
                        "prompt_version": identity.prompt_version,
                        "agent_version": identity.agent_version,
                        "model_name": identity.model_name,
                        "tool_registry_version": identity.tool_registry_version,
                        "model_policy_version": identity.model_policy_version,
                        "policy_version": identity.policy_version,
                        "policy_snapshot_hash": policy.snapshot_hash,
                        "redaction_policy_ref": policy.redaction_policy_ref,
                        "trace_policy_ref": policy.trace_policy_ref,
                        "data_class": envelope.data_class,
                        "retention_class": envelope.retention_class,
                        "payload_ref": envelope.payload_ref,
                        "payload_ref_acl": envelope.payload_ref_acl,
                        "cost_ref": envelope.cost_ref,
                        "eval_ref": envelope.eval_ref,
                        "baseline_ref": baseline_ref,
                    }
                    if all(
                        (str(existing[name]) if name == "id" else existing[name]) == value
                        for name, value in expected.items()
                    ):
                        return TrajectoryAppendResult(event_id, False)
                    raise ValueError("trajectory retry differs from the immutable stored event")
                cur.execute(
                    "INSERT INTO agent_trajectory_events("
                    "id,tenant_id,run_id,trace_id,session_id,capability,event_seq,event_name,"
                    "span_id,parent_span_id,occurred_at,graph_version,prompt_version,agent_version,"
                    "model_name,tool_registry_version,model_policy_version,policy_version,"
                    "policy_snapshot_hash,redaction_policy_ref,trace_policy_ref,data_class,"
                    "retention_class,payload_ref,payload_ref_acl,cost_ref,eval_ref,baseline_ref) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                    "%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        event_id,
                        identity.tenant_id,
                        identity.run_id,
                        identity.trace_id,
                        identity.session_id,
                        envelope.capability,
                        envelope.event_seq,
                        envelope.event_name,
                        envelope.span_id,
                        envelope.parent_span_id,
                        envelope.started_at,
                        identity.graph_version,
                        identity.prompt_version,
                        identity.agent_version,
                        identity.model_name,
                        identity.tool_registry_version,
                        identity.model_policy_version,
                        identity.policy_version,
                        policy.snapshot_hash,
                        policy.redaction_policy_ref,
                        policy.trace_policy_ref,
                        envelope.data_class,
                        envelope.retention_class,
                        envelope.payload_ref,
                        envelope.payload_ref_acl,
                        envelope.cost_ref,
                        envelope.eval_ref,
                        baseline_ref,
                    ),
                )
        return TrajectoryAppendResult(event_id, True)

    def append_next(
        self,
        envelope: ObservabilityEnvelope,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
    ) -> tuple[TrajectoryAppendResult, ObservabilityEnvelope]:
        """Append one logical event with a DB-assigned sequence.

        ``span_id`` is the durable idempotency key.  This keeps node retry and
        process-restart replay exact without putting a mutable counter in a
        LangGraph checkpoint.

        🔒 **단건은 배치의 특수 케이스다.** 자기 INSERT 를 다시 갖지 않는다 — 트라제토리
        이벤트를 쓰는 경로가 둘이 되면 한쪽만 타는 테스트가 다른 쪽의 결함을 가린다
        (`[[upsert-tests-half-the-code]]`). 그래서 기존 단건 테스트 전부가 그대로 배치
        경로의 회귀 센서로 계속 일한다. 이 위임은
        `test_trajectory_append_many_pg.py` 가 코드로 고정한다.
        """
        return self.append_many([envelope], identity, policy, baseline_ref=baseline_ref)[0]

    def append_many(
        self,
        envelopes: Sequence[ObservabilityEnvelope],
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
    ) -> list[tuple[TrajectoryAppendResult, ObservabilityEnvelope]]:
        """N 이벤트를 **한 트랜잭션·부모 락 1회**로 기록한다.

        ## 무엇이 줄어드나

        단건 경로는 이벤트마다 5 쿼리다(GUC · `graph_runs FOR UPDATE` · 멱등 판정 ·
        `max(event_seq)+1` · INSERT). 배치는 앞 4개를 **run 당 1회**로 접고 INSERT 만 N회
        남긴다 → `4 + N`. 실측 정본은 `test_trajectory_query_budget_pg.py` 다.

        ⚠️ **DB 안의 행 단위 작업은 줄지 않는다.** `enforce_trajectory_sequence` 는
        `FOR EACH ROW` 트리거라 행마다 부모 락과 `max(event_seq)` 집계를 다시 한다. 여기서
        줄는 것은 **클라이언트 왕복**이다 — 그 사실은
        `test_trajectory_append_cost_budget.py` 가 고정한다.

        ## 🔒 언제 쓰면 안 되나

        배치는 **기록 시점을 늦춘다.** 위험한 동작(모델 호출·외부 드라이버) *전에* 남겨야
        하는 착수 흔적은 배치에 넣지 않는다 — 그 사이에 프로세스가 죽으면 흔적이 통째로
        사라진다. `agent.run` 이 대표적이고(`composition.py` 의 착수 발화), 모델 호출 **전**의
        `privacy.policy_decision`·`redaction.apply` 도 같은 이유로 단건으로 남긴다.

        ## 전부 또는 전무

        하나가 거부되면 트랜잭션이 통째로 롤백된다. 반쪽 트레이스가 남으면 커버리지 판정이
        "이 run 은 이만큼 했다"로 거짓 보고한다.
        """
        batch = list(envelopes)
        if not batch:
            return []
        span_ids = [envelope.span_id for envelope in batch]
        if len(set(span_ids)) != len(span_ids):
            # 조용히 하나만 넣으면 이벤트가 **사라진다**. 호출자 버그는 시끄럽게 막는다.
            raise ValueError("duplicate span_id inside one trajectory batch")
        for envelope in batch:
            _validate_envelope(replace(envelope, event_seq=1), identity, policy, baseline_ref)

        results: list[tuple[TrajectoryAppendResult, ObservabilityEnvelope]] = []
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT runtime_identity,policy_snapshot,capability FROM graph_runs "
                    "WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (identity.tenant_id, identity.run_id),
                )
                run = cur.fetchone()
                if run is None:
                    raise ValueError("trajectory run does not exist in tenant scope")
                if _canonical(run["runtime_identity"]) != _canonical(asdict(identity)):
                    raise ValueError("trajectory identity differs from frozen run identity")
                if _canonical(run["policy_snapshot"]) != _canonical(asdict(policy)):
                    raise ValueError("trajectory policy differs from frozen run policy")
                for envelope in batch:
                    if run["capability"] != envelope.capability:
                        raise ValueError("trajectory capability differs from frozen run")

                cur.execute(
                    "SELECT * FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s AND span_id = ANY(%s)",
                    (identity.tenant_id, identity.run_id, span_ids),
                )
                existing_rows = {str(row["span_id"]): row for row in cur.fetchall()}
                cur.execute(
                    "SELECT COALESCE(max(event_seq),0)+1 AS next_seq "
                    "FROM agent_trajectory_events WHERE tenant_id=%s AND run_id=%s",
                    (identity.tenant_id, identity.run_id),
                )
                next_seq = int(cur.fetchone()["next_seq"])

                for envelope in batch:
                    existing = existing_rows.get(envelope.span_id)
                    if existing is not None:
                        results.append(_replayed(envelope, existing, baseline_ref))
                        continue
                    stored = replace(envelope, event_seq=next_seq)
                    event_id = _trajectory_event_id(identity, stored)
                    _insert_trajectory_event(cur, identity, policy, stored, baseline_ref, event_id)
                    results.append((TrajectoryAppendResult(event_id, True), stored))
                    # 🔑 **삽입한 행만** 센다. envelope 개수만큼 밀면 재발화가 섞인 배치에서
                    #    seq 가 불연속이 되어 트리거가 raise 한다.
                    next_seq += 1
        return results

    def list_run(self, *, tenant_id: str, run_id: str) -> tuple[TrajectoryEventView, ...]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT event_seq,event_name,span_id,payload_ref,cost_ref,eval_ref,"
                    "graph_version,prompt_version,agent_version,model_name,tool_registry_version,"
                    "model_policy_version,policy_version FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s ORDER BY event_seq",
                    (tenant_id, run_id),
                )
                return tuple(TrajectoryEventView(**dict(row)) for row in cur.fetchall())

    def baseline_ref_for_run(self, *, tenant_id: str, run_id: str) -> str | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT baseline_ref FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s",
                    (tenant_id, run_id),
                )
                refs = tuple(row[0] for row in cur.fetchall())
        if len(refs) > 1:
            raise ValueError("trajectory contains mixed frozen baselines")
        return refs[0] if refs else None

    def coverage_for_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        terminal_path: str | None = None,
        terminal_status: str | None = None,
    ) -> TrajectoryCoverage:
        if terminal_path is not None and terminal_path not in TERMINAL_TRACE_PATHS:
            raise ValueError("unknown terminal trace path")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT capability,baseline_ref,"
                    "array_agg(event_name ORDER BY event_seq) AS events,"
                    "(array_agg(payload_ref ORDER BY event_seq DESC) "
                    "FILTER (WHERE event_name='trace.persist'))[1] AS terminal_payload_ref "
                    "FROM agent_trajectory_events WHERE tenant_id=%s AND run_id=%s "
                    "GROUP BY capability,baseline_ref",
                    (tenant_id, run_id),
                )
                trajectories = cur.fetchall()
                if not trajectories:
                    raise ValueError("trajectory does not exist in tenant scope")
                if len(trajectories) != 1:
                    raise ValueError("trajectory contains mixed frozen baselines")
                trajectory = trajectories[0]
                cur.execute(
                    "SELECT required_events_by_path FROM agent_trace_baselines "
                    "WHERE tenant_id=%s AND capability=%s AND baseline_ref=%s",
                    (tenant_id, trajectory["capability"], trajectory["baseline_ref"]),
                )
                baseline = cur.fetchone()
                if baseline is None:
                    raise ValueError("trajectory baseline is unavailable")
        return trajectory_coverage(
            tuple(trajectory["events"]),
            baseline["required_events_by_path"],
            terminal_path=terminal_path,
            terminal_status=terminal_status,
            terminal_payload_ref=trajectory["terminal_payload_ref"],
        )


class RuntimeTracePublisher:
    """Persist first, then export the same redacted envelope to the selected sink.

    run 하나가 가는 sink 는 **하나**다(AGENTS.md §5, 결정 D2-1 2026-10-10). 어느 sink 인지는
    이 클래스가 아니라 주입된 `otel_exporter` 가 정한다: 선택된 sink 하나(Langfuse OTLP 또는
    LangSmith) 또는 전환 중에 run 마다 하나로 보내는 `RoutedTraceSink`. 이 클래스가 fan-out 으로
    둘에 동시에 보내는 경로는 없고, 만들면 안 된다(이중 전송 0 은 센서가 고정한다).
    """

    def __init__(
        self,
        *,
        trajectory_store: Any,
        otel_exporter: Any,
        fail_closed: bool = False,
    ) -> None:
        self._store = trajectory_store
        self._otel = otel_exporter
        self._fail_closed = fail_closed

    def publish(
        self,
        envelope: ObservabilityEnvelope,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
        payload: dict[str, Any] | None = None,
        tenant_trace_enabled: bool = True,
    ) -> TrajectoryAppendResult:
        result = self._store.append(envelope, identity, policy, baseline_ref=baseline_ref)
        return self._fan_out(
            result,
            envelope,
            payload=payload,
            tenant_trace_enabled=tenant_trace_enabled,
        )

    def publish_next(
        self,
        envelope: ObservabilityEnvelope,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
        payload: dict[str, Any] | None = None,
        tenant_trace_enabled: bool = True,
        usage: Any | None = None,
        termination_reason: str | None = None,
    ) -> TrajectoryAppendResult:
        result, stored = self._store.append_next(
            envelope, identity, policy, baseline_ref=baseline_ref
        )
        return self._fan_out(
            result,
            stored,
            payload=payload,
            tenant_trace_enabled=tenant_trace_enabled,
            usage=usage,
            termination_reason=termination_reason,
        )

    def publish_many(
        self,
        specs: Sequence[tuple[ObservabilityEnvelope, Any | None, str | None]],
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
        tenant_trace_enabled: bool = True,
    ) -> list[TrajectoryAppendResult]:
        """N 이벤트를 **한 트랜잭션**으로 영속화한 뒤 건별로 export 한다.

        🔒 영속이 정본이고 export 는 파생이다. 그래서 배치는 **DB 쪽만** 묶는다 — span 은
        하나씩 나가야 각자의 이름·시각·usage 를 갖는다.

        `specs` 는 `(envelope, usage, termination_reason)` 3-튜플이다. 이벤트마다 다른 값이라
        배치 인자로 접을 수 없다 — 접으면 `model.turn` 의 usage 가 형제 span 에 번진다.
        """
        batch = list(specs)
        if not batch:
            return []
        appended = self._store.append_many(
            [envelope for envelope, _usage, _reason in batch],
            identity,
            policy,
            baseline_ref=baseline_ref,
        )
        results: list[TrajectoryAppendResult] = []
        for (result, stored), (_envelope, usage, termination_reason) in zip(
            appended, batch, strict=True
        ):
            results.append(
                self._fan_out(
                    result,
                    stored,
                    payload=None,
                    tenant_trace_enabled=tenant_trace_enabled,
                    usage=usage,
                    termination_reason=termination_reason,
                )
            )
        return results

    def _fan_out(
        self,
        result: TrajectoryAppendResult,
        envelope: ObservabilityEnvelope,
        *,
        payload: dict[str, Any] | None,
        tenant_trace_enabled: bool,
        usage: Any | None = None,
        termination_reason: str | None = None,
    ) -> TrajectoryAppendResult:
        if not result.created:
            return result
        failures: list[str] = []
        try:
            projection = prepare_trace_export(
                envelope,
                payload,
                tenant_trace_enabled=tenant_trace_enabled,
                usage=usage,
                termination_reason=termination_reason,
            )
        except (TypeError, ValueError) as exc:
            failures.append(f"privacy:{type(exc).__name__}")
            if self._fail_closed:
                raise TracePublishError(
                    "required trace sinks unavailable: " + ",".join(failures)
                ) from exc
            return result
        if not projection["external_export"]:
            return result
        try:
            if not self._otel.export(
                envelope,
                payload,
                span_name=envelope.event_name,
                tenant_trace_enabled=tenant_trace_enabled,
                usage=usage,
                termination_reason=termination_reason,
            ):
                failures.append("otel")
        except Exception as exc:  # sink details remain behind the publisher boundary
            failures.append(f"otel:{type(exc).__name__}")
        if failures and self._fail_closed:
            raise TracePublishError("required trace sinks unavailable: " + ",".join(failures))
        return result


class ActiveRuntimeTracer:
    """Build and persist ref-only envelopes for the active graph/outbox path."""

    def __init__(
        self,
        *,
        publisher: RuntimeTracePublisher,
        trajectory_store: PostgresTrajectoryStore,
        run_store: Any,
        conn_factory: Any,
    ) -> None:
        self._publisher = publisher
        self._trajectory = trajectory_store
        self._runs = run_store
        self._connect = conn_factory
        self._registered: set[tuple[str, str]] = set()
        self._dropped = 0
        self._coverage_shortfalls = 0
        self._baseline_cache: OrderedDict[tuple[str, str], str] = OrderedDict()

    #: run 스코프 baseline 캐시 상한. 프로세스는 오래 살고 run 은 계속 새로 생기므로
    #: 무한 dict 는 누수다.
    BASELINE_CACHE_MAX = 256

    @property
    def baseline_cache_size(self) -> int:
        return len(self._baseline_cache)

    def _baseline_ref(self, identity: RuntimeIdentity) -> str | None:
        """이 run 의 baseline ref — 한 run 에 **한 번만** 조회한다 (PLAN_51 Phase 2 · X-8).

        이벤트 1건이 3 커넥션 / 9 statement 를 쓰는데 그중 하나가 이 조회였고 캐시가 없었다.
        Phase 5가 span 을 3종 → 12종으로 늘리므로 그 전에 줄인다.

        🔒 **`None` 은 캐시하지 않는다.** 첫 이벤트는 항상 `None`(아직 행이 없다)을 받아
        `ACTIVE_TRACE_BASELINE_REF` 로 떨어진다. 그것을 캐시하면 다른 baseline 으로 등록된
        run 이 영원히 fallback 을 쓴다 — 캐시가 **성능이 아니라 의미**를 바꾼다.

        🔒 키에 `tenant_id` 가 들어간다. `run_id` 만으로 잡으면 프로세스 하나가 여러 테넌트의
        tick 을 도는 상황에서 캐시가 **테넌트 경계를 넘는 통로**가 된다.
        """
        key = (identity.tenant_id, identity.run_id)
        cached = self._baseline_cache.get(key)
        if cached is not None:
            self._baseline_cache.move_to_end(key)
            return cached
        resolver = getattr(self._trajectory, "baseline_ref_for_run", None)
        if not callable(resolver):
            return None
        ref = resolver(tenant_id=identity.tenant_id, run_id=identity.run_id)
        if ref:
            self._baseline_cache[key] = ref
            self._baseline_cache.move_to_end(key)
            while len(self._baseline_cache) > self.BASELINE_CACHE_MAX:
                self._baseline_cache.popitem(last=False)
        return ref

    @staticmethod
    def _span_id(identity: RuntimeIdentity, logical_key: str) -> str:
        return sha256(f"{identity.run_id}:{logical_key}".encode()).hexdigest()[:32]

    def record(
        self,
        ctx: Any,
        event_name: str,
        logical_key: str,
        *,
        payload_ref: str | None = None,
        cost_ref: str | None = None,
        eval_ref: str | None = None,
        data_class: str = "confidential",
        payload_ref_acl: str | None = None,
        usage: Any | None = None,
        termination_reason: str | None = None,
        started_at: datetime | None = None,
    ) -> TrajectoryAppendResult:
        return self._record_snapshot(
            identity=ctx.identity,
            policy=ctx.policy,
            capability=ctx.capability,
            event_name=event_name,
            logical_key=logical_key,
            payload_ref=payload_ref,
            cost_ref=cost_ref,
            eval_ref=eval_ref,
            data_class=data_class,
            payload_ref_acl=payload_ref_acl,
            usage=usage,
            termination_reason=termination_reason,
            started_at=started_at,
        )

    def record_many_guarded(
        self,
        ctx: Any,
        specs: Sequence[tuple[str, str, dict[str, Any]]],
    ) -> None:
        """N 이벤트를 **한 트랜잭션**으로 기록한다. 어떤 실패도 호출자에게 전파하지 않는다.

        `specs` = `[(event_name, logical_key, kwargs), …]`. kwargs 는 단건 `record` 와 같다
        (`payload_ref`·`cost_ref`·`usage`·`termination_reason` …).

        ## 🔒 무엇을 넣으면 안 되나

        **위험한 동작 전에 남겨야 하는 착수 흔적**은 넣지 않는다 — 배치는 기록을 늦추므로
        그 사이에 프로세스가 죽으면 흔적이 통째로 사라진다. `agent.run` 과 모델 호출 **전**의
        `privacy.policy_decision`·`redaction.apply` 가 그것이다.

        실패를 삼키는 이유는 `record_guarded` 와 같다(SC-7) — 관측이 제품을 죽이지 않는다.
        """
        batch = list(specs)
        if not batch:
            return
        try:
            published: list[tuple[ObservabilityEnvelope, Any | None, str | None]] = []
            baseline_ref = ACTIVE_TRACE_BASELINE_REF
            for event_name, logical_key, kwargs in batch:
                usage = kwargs.get("usage")
                baseline_ref, envelope = self._build_snapshot(
                    identity=ctx.identity,
                    policy=ctx.policy,
                    capability=ctx.capability,
                    event_name=event_name,
                    logical_key=logical_key,
                    payload_ref=kwargs.get("payload_ref"),
                    cost_ref=kwargs.get("cost_ref"),
                    eval_ref=kwargs.get("eval_ref"),
                    data_class=kwargs.get("data_class", "confidential"),
                    payload_ref_acl=kwargs.get("payload_ref_acl"),
                    usage=usage,
                    started_at=kwargs.get("started_at"),
                )
                published.append((envelope, usage, kwargs.get("termination_reason")))
            self._publisher.publish_many(
                published,
                ctx.identity,
                ctx.policy,
                baseline_ref=baseline_ref,
                tenant_trace_enabled=tenant_trace_enabled(ctx.policy.trace_retention_policy),
            )
        except Exception as exc:  # noqa: BLE001 -- 관측 실패가 제품을 죽이지 않는다(SC-7)
            # 🔑 배치는 **전부 또는 전무**다 — 한 건이 아니라 배치 전량을 유실로 센다.
            self._dropped += len(batch)
            _log.warning(
                "trace batch dropped: events=%s kind=%s",
                [name for name, _key, _kw in batch],
                type(exc).__name__,
            )

    def record_guarded(
        self,
        ctx: Any,
        event_name: str,
        logical_key: str,
        **kwargs: Any,
    ) -> TrajectoryAppendResult | None:
        """`record` 를 호출하되 **어떤 실패도 호출자에게 전파하지 않는다**(SC-7).

        ## 왜 `record` 자체를 바꾸지 않는가

        `record` 가 삼키면 게이트와 테스트가 결함을 볼 수 없다. 특히 `register_baseline` 의
        내용 불일치 raise 는 **보호 장치**다(A-6) — 삼키면 baseline 이 조용히 갈라진다.
        그래서 계약은 그대로 두고, **관측이 부수 효과인 호출 지점**만 봉쇄한다.

        ## 왜 봉쇄가 필요한가

        발화 경로의 raise 지점은 10곳 이상이고 대부분 `fail_closed` **앞**에 있다
        (`_validate_envelope` · `register_baseline` · 내구 저장소). 그리고 tick 은 그것을
        잡지 않는다 — `tick.py:196-206` 이 lease 를 반납하고 다시 raise 하므로 관측 결함
        하나가 **결정론적 무한 재시도**가 된다. 관측 때문에 제품이 멈추면 안 된다.

        🔒 조용히 삼키지 않는다 — ERROR 로 남기고 `dropped_events` 를 올린다. 로그에는
        예외 **타입**만 넣는다(본문에 컬럼 값·payload 가 실릴 수 있다).
        """
        try:
            return self.record(ctx, event_name, logical_key, **kwargs)
        except Exception as exc:  # noqa: BLE001 -- 관측 실패가 제품 경로를 죽이지 않는다
            self._dropped += 1
            _log.error(
                "runtime trace event dropped: event=%s run=%s tenant=%s kind=%s",
                event_name,
                getattr(getattr(ctx, "identity", None), "run_id", "unknown"),
                getattr(getattr(ctx, "identity", None), "tenant_id", "unknown"),
                type(exc).__name__,
            )
            return None

    def check_terminal_coverage(
        self, ctx: Any, *, terminal_status: str
    ) -> TrajectoryCoverage | None:
        """이 run 의 trace 커버리지를 판정한다. **절대 raise 하지 않는다** (PLAN_51 Phase 6).

        ## 왜 `validate_terminal` 을 직접 부르지 않는가

        그 메서드는 미달 시 `TracePublishError` 를 raise 한다. tick 이 잡지 않으면
        `tick.py:196-206` 이 lease 를 반납하고 다시 raise 하므로 **관측 미달 하나가 제품을
        결정론적 무한 재시도로 만든다.** 커버리지는 관측 게이트이고 제품 게이트가 아니다.

        그래서 판정은 경고 + `coverage_shortfalls` 카운터로 끝난다. 그 값이 readiness 의
        입력이다 — "관측이 조용히 비어 있는가" 에 답하는 두 번째 신호다(첫째는 `dropped_events`).

        ⚠️ `ACTIVE_TRACE_BASELINE["interrupt"]` 는 `trace.persist` 를 요구하지만 승인 대기는
        `done=False` 라 종결 이벤트를 내지 않는다 — **구조적 도달 불가**다(검토 M-1). 그래서
        호출자는 **종료된 run** 에만 이것을 부른다.
        """
        try:
            coverage = self._trajectory.coverage_for_run(
                tenant_id=ctx.identity.tenant_id,
                run_id=ctx.identity.run_id,
                terminal_status=terminal_status,
            )
        except Exception as exc:  # noqa: BLE001 -- 판정 실패가 run 을 죽이지 않는다
            self._dropped += 1
            _log.warning(
                "terminal coverage lookup failed: run=%s kind=%s",
                ctx.identity.run_id,
                type(exc).__name__,
            )
            return None
        if not coverage.complete:
            self._coverage_shortfalls += 1
            _log.warning(
                "incomplete %s trace: run=%s missing=%s",
                coverage.terminal_path,
                ctx.identity.run_id,
                ",".join(coverage.missing),
            )
        return coverage

    @property
    def coverage_shortfalls(self) -> int:
        """커버리지 미달 건수 — readiness 가 읽는다. 제품 경로를 막지는 않는다."""
        return self._coverage_shortfalls

    @property
    def dropped_events(self) -> int:
        """봉쇄된 발화 유실 건수 — readiness 가 "관측이 조용히 비어 있는가"에 답하는 값."""
        return self._dropped

    def record_run(
        self,
        run_id: str,
        tenant_id: str,
        event_name: str,
        logical_key: str,
        *,
        payload_ref: str | None = None,
        cost_ref: str | None = None,
        eval_ref: str | None = None,
        data_class: str = "confidential",
        payload_ref_acl: str | None = None,
    ) -> TrajectoryAppendResult:
        state = self._runs.load(run_id, GucTenantScope(tenant_id))
        if state.policy is None:
            raise ValueError("runtime trace requires the frozen policy snapshot")
        return self._record_snapshot(
            identity=state.identity,
            policy=state.policy,
            capability=state.capability,
            event_name=event_name,
            logical_key=logical_key,
            payload_ref=payload_ref,
            cost_ref=cost_ref,
            eval_ref=eval_ref,
            data_class=data_class,
            payload_ref_acl=payload_ref_acl,
        )

    def model_cost_ref(self, ctx: Any, request_id: str) -> str | None:
        """Return a cost ref only when the active ledger row actually exists."""
        return self.model_settlement(ctx, request_id)[0]

    def model_settlement(self, ctx: Any, request_id: str) -> tuple[str | None, ModelUsage | None]:
        """원장이 확정한 `(cost_ref, 청구 사용량)` 을 한 번의 조회로 돌려준다 (P71-C04).

        청구 사용량은 `model_budget_reservations` 의 `actual_*` 열이다. provider 가 추정
        사용량을 보고하면 원장은 예약량으로 올려 청구하므로(`budget_ledger._charged_usage`),
        trace 에 싣는 비용은 보고 값이 아니라 이 값이어야 원장과 같아진다.

        정산 행이 없으면 운영에서는 `(None, None)` 이다. 비운영은 시험이 원장 없이 이 경계를
        지나므로 기존처럼 ref 만 주고 사용량은 `None` 으로 둔다(호출자가 보고 값을 쓴다).
        """
        with self._connect() as conn, conn.transaction():
            GucTenantScope(ctx.identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT actual_input_tokens,actual_output_tokens,actual_cost_krw,"
                    "actual_model_name,actual_latency_ms,usage_provenance,"
                    "usage_estimator_version FROM model_budget_reservations "
                    "WHERE tenant_id=%s AND run_id=%s AND request_id=%s "
                    "AND status='settled' AND actual_cost_krw IS NOT NULL",
                    (ctx.identity.tenant_id, ctx.identity.run_id, request_id),
                )
                row = cur.fetchone()
        ref = f"model-budget:{request_id}"
        if row is not None:
            return ref, ModelUsage(
                input_tokens=int(row["actual_input_tokens"]),
                output_tokens=int(row["actual_output_tokens"]),
                model_name=str(row["actual_model_name"]),
                latency_ms=int(row["actual_latency_ms"]),
                estimated_cost_krw=int(row["actual_cost_krw"]),
                usage_provenance=row["usage_provenance"],
                usage_estimator_version=str(row["usage_estimator_version"]),
            )
        return (ref, None) if not is_prod() else (None, None)

    def record_failed_terminal(self, run_id: str, tenant_id: str) -> None:
        """tick 이 종결로 판정한 실패 run 을 trace 에 닫는다. **절대 raise 하지 않는다** (P71-C04).

        드라이버가 예외로 끝난 run 은 `_record_terminal_events` 를 지나지 못해 `guardrail.block`
        과 `trace.persist` 가 없다. 이 메서드가 재시도가 소진된 뒤(= tick 이 종결로 확정한 뒤)
        한 번 닫는다. 모든 이벤트는 run 기준 결정론 키라 재호출과 프로세스 재시작에서도 같은 span
        이고, 재시도(비종결) 실패에서는 부르지 않으므로 같은 run 의 다음 시도가 이어서 기록한다.

        root(`agent.run`)가 아직 없는 run(첫 발화 전에 죽음)도 여기서 root 가 생겨 자식이 존재하는
        부모를 가리킨다.
        """
        try:
            state = self._runs.load(run_id, GucTenantScope(tenant_id))
            if state.policy is None:
                return
            ctx = SimpleNamespace(
                identity=state.identity, policy=state.policy, capability=state.capability
            )
            reason = state.termination_reason or "failed"
            self.record_guarded(ctx, "agent.run", f"agent:run:{run_id}:start")
            self.record_guarded(
                ctx,
                "guardrail.block",
                f"agent:run:{run_id}:failed",
                termination_reason=reason,
            )
            self.record_guarded(
                ctx,
                "trace.persist",
                f"agent:run:{run_id}:persist",
                termination_reason=reason,
            )
            # 예외로 끝난 run 의 경로는 사유(정책 거부, 한도 등)가 아니라 실제 이벤트가 정한다.
            self.check_terminal_coverage(ctx, terminal_status="failed")
        except Exception as exc:  # noqa: BLE001 -- 종결 기록 실패가 tick 을 죽이지 않는다
            self._dropped += 1
            _log.warning(
                "failed-run terminal trace dropped: run=%s kind=%s", run_id, type(exc).__name__
            )

    def validate_terminal(
        self, run_id: str, tenant_id: str, terminal_status: str
    ) -> TrajectoryCoverage:
        coverage = self._trajectory.coverage_for_run(
            tenant_id=tenant_id,
            run_id=run_id,
            terminal_status=terminal_status,
        )
        if not coverage.complete:
            raise TracePublishError(
                f"incomplete {coverage.terminal_path} trace: {','.join(coverage.missing)}"
            )
        return coverage

    def _build_snapshot(
        self,
        *,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        capability: str,
        event_name: str,
        logical_key: str,
        payload_ref: str | None,
        cost_ref: str | None,
        eval_ref: str | None,
        data_class: str,
        payload_ref_acl: str | None,
        usage: Any | None = None,
        started_at: datetime | None = None,
    ) -> tuple[str, ObservabilityEnvelope]:
        """봉투 1건을 만든다(발행은 하지 않는다).

        🔒 **단건과 배치가 이 빌더 하나를 공유한다.** 봉투를 만드는 코드가 둘이 되면 한쪽만
        고쳐지는 순간 두 경로가 갈라지고, 필드명이 같아 확신은 똑같이 든다
        (`[[upsert-tests-half-the-code]]`).
        """
        payload_ref = _safe_ref(payload_ref)
        baseline_ref = self._baseline_ref(identity) or ACTIVE_TRACE_BASELINE_REF
        key = (identity.tenant_id, capability)
        if baseline_ref == ACTIVE_TRACE_BASELINE_REF and key not in self._registered:
            self._trajectory.register_baseline(
                tenant_id=identity.tenant_id,
                capability=capability,
                baseline_ref=ACTIVE_TRACE_BASELINE_REF,
                revision=4,
                required_events_by_path=ACTIVE_TRACE_BASELINE,
            )
            self._registered.add(key)
        root_span = self._span_id(identity, "run:start")
        # 🔑 `agent.run` 의 span id 는 **logical key 와 무관하게 root span id** 다. 자식은 이 값을
        #    부모로 가리키는데, 운영 호출은 `agent:run:{run_id}:start` 같은 다른 key 를 써서
        #    `agent.run` 의 span id 가 root 와 달랐다. 그러면 모든 운영 trace 의 부모가 존재하지
        #    않는 span 이 된다(P71-C04). key 가 달라도 같은 run 의 `agent.run` 은 하나의 span 이다.
        span_id = root_span if event_name == "agent.run" else self._span_id(identity, logical_key)
        started = started_at or datetime.now(UTC)
        if started.tzinfo is None or started.utcoffset() is None:
            raise ValueError("trace start must be timezone-aware")
        started = started.astimezone(UTC)
        now = started.isoformat()
        # 🔑 지연을 알면 span 이 그만큼의 폭을 갖는다(C-6). 모르면 `started_at` 을 그대로 둔다 —
        #    폭을 지어내지 않는다. exporter 가 이 두 값을 OTel start/end 로 옮긴다.
        latency_ms = int(usage["latency_ms"]) if usage and usage.get("latency_ms") else 0
        ended = (started + timedelta(milliseconds=latency_ms)).isoformat() if latency_ms else now
        envelope = ObservabilityEnvelope(
            trace_id=identity.trace_id,
            span_id=span_id,
            parent_span_id=None if event_name == "agent.run" else root_span,
            # 🔑 `agent.run` 은 **진짜 root** 다 — traceparent 를 붙이면 존재하지 않는 부모를
            #    가리키는 dangling parent 가 되어 계층이 아니라 형제 N개가 된다(3S 실측).
            #    자식은 이 run 의 root span 을 부모로 지목한다. 파생은 도메인이 소유한다 —
            #    두 층이 각자 계산하면 어긋나는 순간 형식 위반이 되고, 그 증상은 예외가
            #    아니라 **무음 새 root** 다.
            traceparent=(
                None
                if event_name == "agent.run"
                else traceparent_for(trace_id=identity.trace_id, parent_span_id=root_span)
            ),
            run_id=identity.run_id,
            session_id=identity.session_id,
            tenant_id=identity.tenant_id,
            store_id=identity.store_id,
            actor_id=identity.actor_id,
            actor_role=identity.actor_role,
            capability=capability,
            event_seq=1,
            event_name=event_name,
            span_kind=event_name,
            started_at=now,
            ended_at=ended,
            service_name="store-os",
            service_version=os.environ.get("SERVICE_VERSION", "dev"),
            deployment_env=app_env(),
            graph_version=identity.graph_version,
            prompt_version=identity.prompt_version,
            agent_version=identity.agent_version,
            model_name=identity.model_name,
            tool_registry_version=identity.tool_registry_version,
            model_policy_version=identity.model_policy_version,
            policy_snapshot_hash=policy.snapshot_hash,
            data_class=data_class,
            redaction_profile="default",
            redaction_policy_ref=policy.redaction_policy_ref,
            trace_policy_ref=policy.trace_policy_ref,
            retention_class=policy.trace_retention_policy.get(
                TRACE_RETENTION_CLASS_KEY, "trace_standard"
            ),
            payload_ref=payload_ref,
            payload_ref_acl=(payload_ref_acl or "tenant:read") if payload_ref else None,
            cost_ref=cost_ref,
            eval_ref=eval_ref,
        )
        return baseline_ref, envelope

    def _record_snapshot(
        self,
        *,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        capability: str,
        event_name: str,
        logical_key: str,
        payload_ref: str | None,
        cost_ref: str | None,
        eval_ref: str | None,
        data_class: str,
        payload_ref_acl: str | None,
        usage: Any | None = None,
        termination_reason: str | None = None,
        started_at: datetime | None = None,
    ) -> TrajectoryAppendResult:
        """이벤트 1건을 기록·발행한다 — 배치의 특수 케이스가 아니라 **즉시 기록 경로**다.

        위험한 동작(모델 호출·외부 드라이버) 전에 남겨야 하는 착수 흔적은 이 경로를 쓴다.
        배치는 기록 시점을 늦추므로 그 사이에 죽으면 흔적이 통째로 사라진다.
        """
        baseline_ref, envelope = self._build_snapshot(
            identity=identity,
            policy=policy,
            capability=capability,
            event_name=event_name,
            logical_key=logical_key,
            payload_ref=payload_ref,
            cost_ref=cost_ref,
            eval_ref=eval_ref,
            data_class=data_class,
            payload_ref_acl=payload_ref_acl,
            usage=usage,
            started_at=started_at,
        )
        return self._publisher.publish_next(
            envelope,
            identity,
            policy,
            baseline_ref=baseline_ref,
            payload=None,
            # 🔒 옵트아웃 공급자는 여기다(P0.5). 이 인자를 넘기지 않으면 3층에 걸친 배선이
            #    전부 기본값으로 동작한다 — 즉 "전 테넌트 항상 국외 전송"이 된다.
            tenant_trace_enabled=tenant_trace_enabled(policy.trace_retention_policy),
            usage=usage,
            termination_reason=termination_reason,
        )

    def record_outbox(self, job: dict[str, Any], status: str, _raw_ref: str | None = None) -> None:
        tenant_id = str(job["tenant_id"])
        run_id = self._outbox_run_id(job, tenant_id)
        if run_id is None:
            return
        attempt = int(job["attempts"])
        key = f"outbox:{job['id']}:{attempt}"
        payload_ref = f"outbox:{job['id']}"
        self.record_run(
            run_id,
            tenant_id,
            "outbox.dispatch",
            key,
            payload_ref=payload_ref,
        )
        if status != "dispatched":
            self.record_run(
                run_id,
                tenant_id,
                "guardrail.block",
                f"{key}:failed",
                payload_ref=payload_ref,
            )
        self.record_run(
            run_id,
            tenant_id,
            "trace.persist",
            f"{key}:persist",
            payload_ref=payload_ref,
        )

    def _outbox_run_id(self, job: dict[str, Any], tenant_id: str) -> str | None:
        idempotency_key = str(job.get("idempotency_key") or "")
        if idempotency_key.startswith("act:"):
            return idempotency_key.removeprefix("act:") or None
        approval_id = job.get("approval_request_id")
        if approval_id is None:
            return None
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT run_id FROM approval_requests WHERE tenant_id=%s AND id=%s",
                    (tenant_id, approval_id),
                )
                row = cur.fetchone()
                return str(row["run_id"]) if row is not None and row["run_id"] else None
