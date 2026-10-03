"""Durable run state machine — RunStateStore/Checkpointer 구현 (PLAN_27 Task 1, SPEC §3.0.2).

전이는 DB compare-and-set(run_version + status)로만 수행하고, 허용 규칙은 도메인
`run_transition`이 강제한다. terminal immutable. checkpoint는 모든 런타임 경계에 기록.
HITL resume nonce는 graph_resumes UNIQUE로 정확히 한 번만 소비한다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import asdict
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    HITL_APPROVAL_TIMEOUT_KEY,
    PolicySnapshot,
    RuntimeControlKnobs,
    RuntimeIdentity,
    RuntimeState,
    WorkflowBinding,
)
from src.domain.services.approval_action_policy import (
    ACTIVE_SNAPSHOT_SCHEMA_VERSION,
    parse_frozen_timeout_ms,
)
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus, run_transition

ConnFactory = Callable[[], Connection]


class RunCASConflict(Exception):
    """compare-and-set 실패 — run_version/status가 기대와 다름(동시성)."""


class ResumeAlreadyConsumed(Exception):
    """동일 approval_request_id/resume_nonce 재소비 시도 (멱등 위반)."""


# Schema v2 is already the PLAN_39 executable-digest contract. Delegation
# authority is therefore additive schema v3; v1/v2 are terminalization-only.
#
# v4 (PLAN_54 C3 Phase 2) carries the *compiled* delegation decision -- the owner's
# forbidden/allowed-A0 action lists -- not just its ref and digest. A v3 row cannot be
# resumed under v4: its JSON has no such lists, and defaulting them to empty would mean
# guessing that the owner forbade nothing. That guess is exactly the fail-open the gate
# exists to prevent, so v3 joins v1/v2 as terminalization-only.
#
# 🔒 도메인 상수를 그대로 쓴다 — 이 숫자를 두 곳에 적으면 언젠가 한쪽만 올라간다.
_SNAPSHOT_SCHEMA_VERSION = ACTIVE_SNAPSHOT_SCHEMA_VERSION
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_SHA256_REF = re.compile(r"sha256:[0-9a-f]{64}\Z")
_REQUIRED_IDENTITY_VERSIONS = (
    "graph_version",
    "executable_digest",
    "prompt_version",
    "agent_version",
    "tool_registry_version",
    "model_policy_version",
    "policy_version",
    "okf_commit_sha",
    "ruleset_version",
)
_REQUIRED_IDENTITY_TEXT_FIELDS = (
    "tenant_id",
    "actor_id",
    "actor_role",
    "session_id",
    "thread_id",
    "run_id",
    "trace_id",
    "event_id",
    "idempotency_key",
    *_REQUIRED_IDENTITY_VERSIONS,
)
_REQUIRED_POLICY_TEXT_FIELDS = (
    "tenant_id",
    "snapshot_hash",
    "policy_version",
    "tool_registry_version",
    "model_policy_version",
    "tool_policy_version",
    "budget_policy_version",
    "approval_policy_version",
    "data_classification_policy_ref",
    "redaction_policy_ref",
    "trace_policy_ref",
    "delegation_policy_ref",
    "delegation_policy_hash",
    "compiled_authorization_digest",
)
_POLICY_MAPPING_FIELDS = (
    "allowed_tools",
    "approval_thresholds",
    "autonomy_limits",
    "budget_caps",
    "trace_retention_policy",
)


def _validate_nonempty_text_fields(value: Any, names: tuple[str, ...], label: str) -> None:
    invalid = [
        name
        for name in names
        if not isinstance(getattr(value, name, None), str) or not getattr(value, name)
    ]
    if invalid:
        raise ValueError(f"{label} fields must be non-empty strings: {', '.join(invalid)}")


def _validate_string_mapping(name: str, value: Any) -> None:
    if not isinstance(value, Mapping) or any(
        not isinstance(key, str) or not key or not isinstance(item, str) or not item
        for key, item in value.items()
    ):
        raise ValueError(f"policy.{name} must map non-empty strings to non-empty strings")


def _validate_nonnegative_int_mapping(name: str, value: Any) -> None:
    if not isinstance(value, Mapping) or any(
        not isinstance(key, str)
        or not key
        or isinstance(item, bool)
        or not isinstance(item, int)
        or item < 0
        for key, item in value.items()
    ):
        raise ValueError(f"policy.{name} must map strings to non-negative integers")


def _validate_snapshot_bundle(
    identity: RuntimeIdentity,
    policy: PolicySnapshot,
    *,
    tenant_id: str,
    run_id: str,
    store_id: str | None,
) -> None:
    """Validate the frozen bundle before persistence or after strict decoding."""
    _validate_nonempty_text_fields(identity, _REQUIRED_IDENTITY_TEXT_FIELDS, "runtime identity")
    _validate_nonempty_text_fields(policy, _REQUIRED_POLICY_TEXT_FIELDS, "policy")
    if identity.auth_type not in {"on_behalf_of", "platform_service_account"}:
        raise ValueError("identity.auth_type is invalid")
    if not isinstance(identity.authority_context, Mapping) or any(
        not isinstance(key, str)
        or not key
        or isinstance(value, bool)
        or not isinstance(value, (str, int))
        or (isinstance(value, str) and not value)
        for key, value in identity.authority_context.items()
    ):
        raise ValueError("identity.authority_context must contain typed non-empty values")
    if identity.tenant_id != tenant_id or policy.tenant_id != tenant_id:
        raise ValueError("identity/policy tenant_id must match the scoped graph_runs row")
    if identity.run_id != run_id:
        raise ValueError("identity.run_id must match graph_runs.run_id")
    if identity.store_id != store_id:
        raise ValueError("identity.store_id must match graph_runs.store_id")
    if not isinstance(identity.model_name, str) or not identity.model_name:
        raise ValueError("identity.model_name must be selected at run creation")
    for name in ("policy_version", "tool_registry_version", "model_policy_version"):
        if getattr(identity, name) != getattr(policy, name):
            raise ValueError(f"identity.{name} must match policy.{name}")
    if identity.model_name not in policy.allowed_models:
        raise ValueError("identity.model_name must be in policy.allowed_models")
    for name in (
        "allowed_models",
        "provider_allowlist",
        "forbidden_actions",
        "allowed_a0_actions",
    ):
        values = getattr(policy, name)
        if not isinstance(values, tuple) or any(
            not isinstance(item, str) or not item for item in values
        ):
            raise ValueError(f"policy.{name} must contain non-empty strings")
    embedding_route = (policy.embedding_provider, policy.embedding_model)
    if (embedding_route[0] is None) != (embedding_route[1] is None):
        raise ValueError("policy embedding provider and model must be pinned together")
    if embedding_route[0] is not None and (
        not embedding_route[0]
        or not embedding_route[1]
        or embedding_route[0] not in policy.provider_allowlist
    ):
        raise ValueError("policy embedding route is not in the provider allowlist")
    for name in ("allowed_tools", "approval_thresholds", "trace_retention_policy"):
        _validate_string_mapping(name, getattr(policy, name))
    # 판독 규칙 정본은 도메인이다(진단 #21) — 쓰기 게이트가 통과시킨 값만 저장되므로
    # 이 엄격도가 다른 세 지점(런타임 knob·만료 청소기·버튼 노출)의 전제가 된다.
    if parse_frozen_timeout_ms(policy.approval_thresholds.get(HITL_APPROVAL_TIMEOUT_KEY)) is None:
        raise ValueError("policy HITL approval timeout is missing or out of bounds")
    for name in ("autonomy_limits", "budget_caps"):
        _validate_nonnegative_int_mapping(name, getattr(policy, name))
    if type(policy.delegation_policy_version) is not int or policy.delegation_policy_version < 1:
        raise ValueError("policy.delegation_policy_version must be a positive integer")
    if not _SHA256.fullmatch(policy.delegation_policy_hash):
        raise ValueError("policy.delegation_policy_hash must be a lowercase sha256")
    if not _SHA256_REF.fullmatch(policy.compiled_authorization_digest):
        raise ValueError("policy.compiled_authorization_digest must be a prefixed lowercase sha256")
    if type(policy.revocation_epoch) is not int or policy.revocation_epoch < 0:
        raise ValueError("policy.revocation_epoch must be a non-negative integer")


def _decode_identity(raw: Any) -> RuntimeIdentity:
    if not isinstance(raw, dict):
        raise ValueError("runtime_identity must be a JSON object")
    return RuntimeIdentity(**raw)


def _decode_policy(raw: Any) -> PolicySnapshot:
    if not isinstance(raw, dict):
        raise ValueError("policy_snapshot must be a JSON object")
    values = dict(raw)
    # ⚠️ JSON 은 튜플을 모른다. 되돌리지 않으면 선언된 타입이 거짓이 되고, 같은 정책이
    #    새 run 과 재개된 run 에서 서로 다른 객체가 된다.
    for name in (
        "allowed_models",
        "provider_allowlist",
        "forbidden_actions",
        "allowed_a0_actions",
    ):
        value = values.get(name)
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError(f"policy_snapshot.{name} must be a JSON string array")
        values[name] = tuple(value)
    for name in _POLICY_MAPPING_FIELDS:
        value = values.get(name)
        if not isinstance(value, dict):
            raise ValueError(f"policy_snapshot.{name} must be a JSON object")
        values[name] = dict(value)
    return PolicySnapshot(**values)


def _decode_workflow(row: dict[str, Any]) -> WorkflowBinding | None:
    """durable 행 → 결속. 셋이 함께 없으면 결속 없는 run 이다(기존 capability run).

    🔒 **반쪽은 없다.** `graph_runs_workflow_triple` CHECK 이 DB 에서 막고, 여기서도
    `ref` 하나만 보고 세우지 않는다 — 반쪽으로 세우면 *"결속이 있는 것처럼"* 보이면서
    핀은 못 지킨다.

    ⚠️ 형식 위반은 **삼키지 않는다.** `WorkflowBinding` 생성자가 `ValueError` 를 내고,
    호출자(`_to_state`)의 `except (TypeError, ValueError)` 가 그것을 `VersionUnavailable`
    로 바꾼다 — 버전 없는 핀으로 도는 것보다 fail-closed 가 낫다.
    """
    ref = row.get("workflow_declaration_ref")
    pattern = row.get("workflow_pattern_id")
    subject = row.get("workflow_subject_ref")
    if ref is None or pattern is None or subject is None:
        return None
    return WorkflowBinding(
        pattern_id=str(pattern),
        declaration_ref=str(ref),
        subject_ref=str(subject),
        standard_refs=tuple(row.get("workflow_standard_refs") or ()),
    )


def _to_state(row: dict[str, Any]) -> RuntimeState:
    run_id = str(row["run_id"])
    tenant_id = str(row["tenant_id"])
    store_id = str(row["store_id"]) if row.get("store_id") is not None else None
    try:
        if row.get("snapshot_schema_version") != _SNAPSHOT_SCHEMA_VERSION:
            raise ValueError("runtime snapshot schema is missing or unsupported")
        identity = _decode_identity(row.get("runtime_identity"))
        policy = _decode_policy(row.get("policy_snapshot"))
        _validate_snapshot_bundle(
            identity,
            policy,
            tenant_id=tenant_id,
            run_id=run_id,
            store_id=store_id,
        )
    except (TypeError, ValueError) as exc:
        raise VersionUnavailable(
            f"run {run_id} has no usable frozen version bundle: {exc}"
        ) from exc
    return RuntimeState(
        run_id=run_id,
        run_version=row["run_version"],
        status=row["status"],
        identity=identity,
        control=RuntimeControlKnobs(),
        policy=policy,
        termination_reason=row.get("termination_reason"),
        stop_requested_at=row.get("stop_requested_at"),
        stop_reason=row.get("stop_reason"),
        stop_requested_by=row.get("stop_requested_by"),
        stop_requested_run_version=row.get("stop_requested_run_version"),
        stop_consumed_at=row.get("stop_consumed_at"),
        capability=row.get("capability") or "",  # NULL/미존재 → '' (F-D-2)
        workflow=_decode_workflow(row),
    )


class PostgresRunStateStore:
    """RunStateStore 포트 구현 (app role 커넥션 + TenantScope GUC)."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def create(
        self,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        scope: Any,
        status: RunStatus = RunStatus.CREATED,
        *,
        capability: str | None = None,
        workflow: WorkflowBinding | None = None,
    ) -> RuntimeState:
        run_id = identity.run_id
        store_id = identity.store_id
        _validate_snapshot_bundle(
            identity,
            policy,
            tenant_id=str(scope.tenant_id),
            run_id=run_id,
            store_id=store_id,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO graph_runs(run_id, tenant_id, store_id, run_version, "
                    "status, capability, runtime_identity, policy_snapshot, "
                    "snapshot_schema_version, workflow_pattern_id, "
                    "workflow_declaration_ref, workflow_subject_ref, workflow_standard_refs) "
                    "VALUES (%s, %s, %s, 0, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (run_id) DO UPDATE SET "
                    "updated_at = graph_runs.updated_at "
                    "WHERE graph_runs.tenant_id = EXCLUDED.tenant_id "
                    "AND graph_runs.store_id IS NOT DISTINCT FROM EXCLUDED.store_id "
                    "AND graph_runs.capability IS NOT DISTINCT FROM EXCLUDED.capability "
                    "AND graph_runs.runtime_identity = EXCLUDED.runtime_identity "
                    "AND graph_runs.policy_snapshot = EXCLUDED.policy_snapshot "
                    "AND graph_runs.snapshot_schema_version = EXCLUDED.snapshot_schema_version "
                    # 🔴 결속도 멱등 술어에 넣는다. 빼면 같은 run_id 를 **다른 선언으로**
                    #    다시 만드는 것이 조용히 성공한다 — 재시도가 핀을 갈아 끼운다.
                    "AND graph_runs.workflow_declaration_ref IS NOT DISTINCT FROM "
                    "EXCLUDED.workflow_declaration_ref "
                    "AND graph_runs.workflow_subject_ref IS NOT DISTINCT FROM "
                    "EXCLUDED.workflow_subject_ref "
                    "RETURNING *",
                    (
                        run_id,
                        scope.tenant_id,
                        store_id,
                        status.value,
                        capability,
                        Jsonb(asdict(identity)),
                        Jsonb(asdict(policy)),
                        _SNAPSHOT_SCHEMA_VERSION,
                        workflow.pattern_id if workflow else None,
                        workflow.declaration_ref if workflow else None,
                        workflow.subject_ref if workflow else None,
                        list(workflow.standard_refs) if workflow else [],
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise ValueError(f"run {run_id} already exists with a different snapshot")
                return _to_state(row)

    def load(self, run_id: str, scope: Any) -> RuntimeState:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT * FROM graph_runs WHERE run_id = %s", (run_id,))
                row = cur.fetchone()
                if row is None:
                    raise KeyError(f"run not found: {run_id}")
                return _to_state(row)

    def compare_and_set(self, current: RuntimeState, next_status: str, scope: Any) -> RuntimeState:
        # 도메인이 허용 전이/terminal immutability를 강제(불법 시 IllegalTransition).
        target = run_transition(RunStatus(current.status), RunStatus(next_status))
        termination = target.value if target in TERMINAL_STATES else None
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE graph_runs SET status = %s, run_version = run_version + 1, "
                    "termination_reason = COALESCE(%s, termination_reason), updated_at = now() "
                    "WHERE run_id = %s AND run_version = %s AND status = %s "
                    "AND stop_requested_at IS NULL RETURNING *",
                    (
                        target.value,
                        termination,
                        current.run_id,
                        current.run_version,
                        current.status,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise RunCASConflict(
                        f"CAS 실패: run={current.run_id} "
                        f"expected v{current.run_version}/{current.status}"
                    )
                return _to_state(row)

    def checkpoint(self, run_id: str, event_name: str, payload_ref: str | None, scope: Any) -> None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "INSERT INTO graph_checkpoints(tenant_id, run_id, event_name, payload_ref) "
                "VALUES (%s, %s, %s, %s)",
                (scope.tenant_id, run_id, event_name, payload_ref),
            )

    def checkpoints(self, run_id: str, scope: Any) -> list[str]:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT event_name FROM graph_checkpoints WHERE run_id = %s ORDER BY seq",
                    (run_id,),
                )
                return [r[0] for r in cur.fetchall()]

    def consume_resume_nonce(
        self,
        run_id: str,
        approval_request_id: str,
        resume_nonce: str,
        scope: Any,
        *,
        connection: Connection | None = None,
    ) -> None:
        """graph_resumes UNIQUE로 정확히 한 번만 소비 — 중복 시 ResumeAlreadyConsumed."""
        from psycopg.errors import UniqueViolation

        with nullcontext(connection) if connection is not None else self._connect() as conn:
            try:
                with conn.transaction():
                    scope.apply(conn)
                    conn.execute(
                        "INSERT INTO graph_resumes(id, tenant_id, run_id, approval_request_id, "
                        "resume_nonce, consumed_at) "
                        "VALUES (gen_random_uuid(), %s, %s, %s, %s, now())",
                        (scope.tenant_id, run_id, approval_request_id, resume_nonce),
                    )
            except UniqueViolation as exc:
                raise ResumeAlreadyConsumed(
                    f"resume 재소비 거부: approval={approval_request_id}"
                ) from exc

    def resume_nonce_matches(
        self,
        run_id: str,
        approval_request_id: str,
        resume_nonce: str,
        scope: Any,
        *,
        connection: Connection | None = None,
    ) -> bool:
        """A UNIQUE conflict is idempotent only for the same fully consumed binding."""
        with nullcontext(connection) if connection is not None else self._connect() as conn:
            with conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT tenant_id,run_id,approval_request_id,resume_nonce,consumed_at "
                        "FROM graph_resumes WHERE tenant_id=%s "
                        "AND (approval_request_id=%s OR resume_nonce=%s) FOR SHARE",
                        (scope.tenant_id, approval_request_id, resume_nonce),
                    )
                    rows = cur.fetchall()
        return (
            len(rows) == 1
            and (
                str(rows[0]["tenant_id"]),
                str(rows[0]["run_id"]),
                str(rows[0]["approval_request_id"]),
                rows[0]["resume_nonce"],
            )
            == (str(scope.tenant_id), run_id, approval_request_id, resume_nonce)
            and (rows[0]["consumed_at"] is not None)
        )


class PostgresResumeNonceConsumer:
    """graph_resumes 단일소비 어댑터 — capability 그래프 consume_resume 노드 백킹 (INV-2/INV-6).

    `PostgresRunStateStore.consume_resume_nonce`를 재사용(단일 구현). run당 결정적 nonce로
    INSERT를 시도하고, UNIQUE 충돌이면 False(이미 소비)를 반환해 노드가 act를 우회하게 한다.
    """

    def __init__(self, store: PostgresRunStateStore) -> None:
        self._store = store

    def __call__(
        self,
        run_id: str,
        approval_request_id: str,
        scope: Any,
        *,
        connection: Connection | None = None,
    ) -> bool:
        nonce = f"{run_id}:resume"
        try:
            self._store.consume_resume_nonce(
                run_id, approval_request_id, nonce, scope, connection=connection
            )
            return True
        except ResumeAlreadyConsumed:
            if not self._store.resume_nonce_matches(
                run_id, approval_request_id, nonce, scope, connection=connection
            ):
                raise InvalidValue("resume nonce binding conflict") from None
            return False
