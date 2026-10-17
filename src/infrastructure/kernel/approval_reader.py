"""PostgresApprovalDecisionReader — run의 최신 승인 결정을 tri-state로 환원 (PLAN_38 F-D-3 6.1).

`ApprovalDecisionReader` 포트 구현. `approval_requests` 최신행(run_id별, created_at DESC)의 status를
'yes'/'no'/None으로 매핑해 GraphRunDriver의 `resume_resolver`에 공급한다(INV-3). RLS는 TenantScope
GUC로 강제(테넌트 격리). 시크릿/외부 의존은 composition root에서만 주입한다(infra 한정).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.core import Actor
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.domain.services.approval_proposal_identity import (
    AGENT_PROPOSER_ACTOR_ID,
    is_agent_proposer_actor,
)
from src.domain.services.manager_contact_markers import is_manager_contact_approval
from src.domain.services.manager_contact_preview import ManagerContactApprovalPreview
from src.domain.services.staff_contact_binding import (
    StaffContactApprovalPreview,
    parse_contact_approval_payload,
)
from src.domain.value_objects.approval_saga import (
    aggregate_payload_hash,
    aggregate_steps_payload,
    canonical_execute_before,
    canonicalize_aggregate_steps,
)
from src.domain.value_objects.enums import Role
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.persistence.manager_staff_contact import PostgresManagerStaffContacts

ConnFactory = Callable[[], Connection]
ApprovalGuard = Callable[[Any, dict[str, Any]], None]


class ApprovalNotFound(LookupError):
    """The namespaced approval item does not exist in the caller tenant."""


class ApprovalStateConflict(RuntimeError):
    """The preview or pending state changed before the decision CAS."""


def _status_to_resume(status: str | None) -> str | None:
    """approval_requests.status → resume 신호. 미결/만료/취소/미존재는 None(interrupt 보존)."""
    if status == "approved":
        return "yes"
    if status == "rejected":
        return "no"
    return None


class PostgresApprovalDecisionReader:
    """ApprovalDecisionReader 포트 구현 — approval_requests 최신행을 tri-state로."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def decision_for_run(self, run_id: str, scope: Any) -> str | None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status FROM approval_requests WHERE run_id = %s "
                    "ORDER BY created_at DESC LIMIT 1",
                    (run_id,),
                )
                row = cur.fetchone()
        return _status_to_resume(row["status"] if row else None)


class PostgresApprovalStatusReader:
    """승인 **한 건**의 status를 읽는다 (PLAN_45 Phase 3.4 C1).

    `PostgresApprovalDecisionReader`는 run의 *최신* 승인을 tri-state로 환원한다 — 재개
    신호용이다. 도너 집행 접합부는 자기가 stage한 **그 승인 행**의 상태를 알아야 하므로
    (run에 승인이 여럿이면 최신행이 내 것이 아닐 수 있다) 별도로 둔다.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def __call__(self, approval_request_id: str, scope: Any) -> str | None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status FROM approval_requests WHERE id = %s",
                    (approval_request_id,),
                )
                row = cur.fetchone()
        return str(row["status"]) if row else None


class PostgresApprovalOutboxRef:
    """승인에 결속된 outbox job id를 **읽는다**. 쓰기 0 (PLAN_45 Phase 3.4 C1).

    `/v1/approvals` 승인은 `PostgresApprovalProcessor._decide`가 승인 CAS · outbox insert ·
    `graph_runs` 전이를 **한 트랜잭션**에서 끝낸다. 그래서 승인 후 재개된 에이전트 tool이
    할 일은 enqueue가 **아니라** 이미 생긴 job을 가리키는 것뿐이다.

    🔒 읽기 전용인 것이 이 클래스의 요점이다. 에이전트 경로에 enqueue 권한을 주려면 승인자
    `Actor`를 들려줘야 하는데, 그건 "에이전트가 자기 행동을 승인"하는 구멍을 여는 것과 같다.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def __call__(self, approval_request_id: str, scope: Any) -> str | None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id FROM outbox WHERE approval_request_id = %s",
                    (approval_request_id,),
                )
                row = cur.fetchone()
        return str(row["id"]) if row else None


# action_risk_tier CHECK는 R2~R4만 허용 — 승인이 필요한 write는 R2 이상. 미달은 R2로 클램프.
_APPROVAL_TIERS = {"R2", "R3", "R4"}

# action(<=200) + 구분자 + detail(<=4,000) 이 그대로 들어갈 수 있어야 한다
# (`agents/executor_seam.py` 의 `_MAX_ACTION_LEN`·`_MAX_DETAIL_LEN`). 여기서 더 좁게
# 잡으면 그 상한을 지킨 집행이 승인 단계에서 거부돼, 원인이 상한 불일치인데 증상은
# "집행이 안 된다" 로 나타난다.
_MAX_ACTION_PREVIEW_LEN = 4_500
_APPROVER_ROLES = {Role.PLATFORM.value, Role.TENANT.value, Role.STORE_MGR.value}


def _approver_role(approver: Actor) -> str:
    role = str(approver.role)
    if role not in _APPROVER_ROLES:
        raise PermissionError(f"role {role} cannot approve")
    return role


def _satisfied_approval_roles(approver: Actor) -> frozenset[str]:
    """Derive role hierarchy from the trusted Actor; callers cannot elevate it."""

    role = _approver_role(approver)
    if role in {Role.PLATFORM.value, Role.TENANT.value}:
        return frozenset({"tenant", "store_mgr"})
    return frozenset({"store_mgr"})


def _validate_approver_scope(approver: Actor, scope: Any) -> None:
    if str(approver.role) != Role.PLATFORM.value and str(approver.tenant_id) != scope.tenant_id:
        raise PermissionError("approver tenant does not match approval scope")


def manager_contact_preview_from_approval(
    value: dict[str, Any],
    *,
    tenant_id: str,
) -> ManagerContactApprovalPreview | StaffContactApprovalPreview | None:
    """Verify public stored/intent scope; current authority remains the injected same-Tx guard."""
    payload = value.get("manager_contact_preview")
    semantic_hash = value.get("manager_contact_semantic_hash")
    if payload is None and semantic_hash is None:
        if is_manager_contact_approval(value):
            raise InvalidValue("manager contact approval requires its typed public preview")
        return None
    if payload is None or semantic_hash is None:
        raise InvalidValue("manager contact approval requires both payload and semantic hash")
    contact_review = parse_contact_approval_payload(payload, semantic_hash)
    expiry = value.get("execute_before")
    if not isinstance(expiry, (str, datetime)):
        raise InvalidValue("manager contact approval requires exact expiry")
    if (
        contact_review.tenant_id != tenant_id
        or contact_review.store_id != str(value.get("store_id"))
        or value.get("preview_ref")
        != (
            f"manager-contact:v{contact_review.to_payload()['schema_version']}:"
            f"sha256:{contact_review.semantic_hash}"
        )
        or value.get("action_preview") != contact_review.action_preview
        or canonical_execute_before(expiry) != contact_review.review_expires_at.isoformat()
    ):
        raise InvalidValue("manager contact public scope differs from its approval envelope")
    return contact_review


_NATIVE_DEAD_RUN_STATES = frozenset(
    {
        "failed",
        "timed_out",
        "budget_exhausted",
        "cancelled",
        "cancelling",
        "approval_rejected",
        "policy_denied",
        "model_blocked",
        "policy_drift",
    }
)


def _native_acceptor(identity: dict[str, Any], allowed: bool) -> bool:
    """A native mgr01 service run carries exactly its acting_for acceptor as caller.

    Only a native staff contact preview may stage under that identity; every other approval
    keeps the rule that a platform service run has no human caller.
    """
    authority = identity.get("authority_context")
    return (
        allowed
        and isinstance(authority, dict)
        and authority.get("manager_stage") == "agent"
        and authority.get("acting_for_actor_id") == identity.get("caller_actor_id")
    )


class PostgresApprovalStager:
    """write run park 시 approval_requests 행을 **멱등 생성**한다 (PLAN_38 F-D-3 stage 노드).

    gate는 부작용 0(INV-5)이라 승인행 생성을 이 stage가 담당한다. idempotency_key=`approve:{run_id}`
    로 UNIQUE 충돌 시 기존 행 id를 반환(재구동·재시드에도 1행). graph_resumes FK 대상이 된다.
    """

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        manager_contact_owner: Any | None = None,
        manager_contact_source_guard: Callable[
            [
                Any,
                str,
                Any,
                ManagerContactApprovalPreview | StaffContactApprovalPreview,
                dict[str, Any],
            ],
            None,
        ]
        | None = None,
    ) -> None:
        self._connect = conn_factory
        self._manager_contact_source_guard = manager_contact_source_guard
        self._manager_contact_owner = manager_contact_owner

    def bind_contact_owner(self, owner: Any) -> None:
        """Attach the native staff-contact owner after both exist.

        The owner stages its approval through this stager and this stager validates the staging
        against the owner, so neither can be built first. A second owner is refused.
        """
        if self._manager_contact_owner is not None and self._manager_contact_owner is not owner:
            raise PermissionDenied("contact approval staging already has its current-source owner")
        self._manager_contact_owner = owner

    def __call__(self, run_id: str, scope: Any, tool_intent: dict[str, Any] | None) -> str:
        intent = tool_intent or {}
        contact_preview = manager_contact_preview_from_approval(intent, tenant_id=scope.tenant_id)
        if (
            contact_preview is not None
            and self._manager_contact_source_guard is None
            and self._manager_contact_owner is None
        ):
            raise PermissionDenied(
                "manager contact staging requires a configured current source guard"
            )
        tier = intent.get("tier", "R2")
        if tier not in _APPROVAL_TIERS:
            tier = "R2"
        target_kind = intent.get("tool_name") or "capability_action"
        idem = f"approve:{run_id}"
        preview_ref = intent.get("preview_ref") or ""
        aggregate_input = intent.get("aggregate_steps")
        aggregate_steps: list[dict[str, Any]] | None = None
        aggregate_hash: str | None = None
        execute_before = intent.get("execute_before")
        if aggregate_input is not None:
            if not isinstance(aggregate_input, (list, tuple)):
                raise ValueError("aggregate_steps must be an array")
            if not isinstance(execute_before, (str, datetime)):
                raise ValueError("aggregate approval requires execute_before")
            frozen_steps = canonicalize_aggregate_steps(
                run_id=run_id,
                approval_risk_tier=tier,
                execute_before=execute_before,
                steps=aggregate_input,
            )
            aggregate_steps = aggregate_steps_payload(frozen_steps)
            aggregate_hash = aggregate_payload_hash(frozen_steps)
            execute_before = canonical_execute_before(execute_before)
        elif execute_before is not None:
            if not isinstance(execute_before, (str, datetime)):
                raise ValueError("execute_before must be ISO-8601 or datetime")
            execute_before = canonical_execute_before(execute_before)
        payload_ref = intent.get("payload_ref") or (
            f"aggregate-saga:sha256:{aggregate_hash}"
            if aggregate_hash is not None
            else f"act:{run_id}"
        )
        outbox_idempotency_key = intent.get("outbox_idempotency_key") or f"act:{run_id}"
        outbox_job_type = intent.get("job_type") or (
            "aggregate_saga" if aggregate_hash is not None else "capability_act"
        )
        if not preview_ref or not payload_ref or not outbox_idempotency_key or not outbox_job_type:
            raise ValueError("approval requires immutable preview and outbox payload bindings")
        if aggregate_hash is not None and (
            payload_ref != f"aggregate-saga:sha256:{aggregate_hash}"
            or outbox_job_type != "aggregate_saga"
        ):
            raise ValueError("aggregate approval payload/job binding mismatch")
        payload_hash = aggregate_hash or hashlib.sha256(payload_ref.encode()).hexdigest()
        required_role = intent.get("required_approval_role", "tenant")
        if required_role not in {"tenant", "store_mgr"}:
            raise ValueError("unsupported required approval role")
        # 🔴 **사람이 읽을 요약** (PLAN_54 C3 Phase 6). 없으면 검토함은 도구 이름만
        #    보여 준다 — 그때 승인은 형식이 된다. 선택 인자인 이유는 stager 호출자가
        #    여럿이기 때문이고, **누가 반드시 실어야 하는지**는
        #    `test/harness/test_approval_says_what_goes_out.py` 가 열거해 고정한다.
        action_preview = intent.get("action_preview")
        if action_preview is not None:
            if not isinstance(action_preview, str) or not action_preview.strip():
                raise ValueError("approval action_preview must be non-empty when supplied")
            if len(action_preview) > _MAX_ACTION_PREVIEW_LEN:
                raise ValueError("approval action_preview exceeds its bounded length")
        preview = json.dumps(
            {
                "run_id": run_id,
                "tool_name": target_kind,
                # 🔒 요약을 해시 **안**에 둔다. 밖에 두면 승인 뒤 문구만 바꿔치기해도
                #    `preview_hash` 가 그대로라 결정이 통과한다 — 보여 준 것과 승인된 것이
                #    갈라지는 그 상태가 정확히 이 Phase 가 없애려는 것이다.
                "action_preview": action_preview,
                "category": intent.get("category", ""),
                "tier": tier,
                "preview_ref": preview_ref,
                "payload_ref": payload_ref,
                "payload_hash": payload_hash,
                "outbox_job_type": outbox_job_type,
                "outbox_idempotency_key": outbox_idempotency_key,
                "aggregate_payload_hash": aggregate_hash,
                "execute_before": execute_before,
                "store_id": intent.get("store_id", "") or None,
                "required_approval_role": required_role,
                **(
                    {
                        "manager_contact_preview": contact_preview.to_payload(),
                        "manager_contact_semantic_hash": contact_preview.semantic_hash,
                    }
                    if contact_preview is not None
                    else {}
                ),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        preview_hash = hashlib.sha256(preview.encode()).hexdigest()
        action_hash = hashlib.sha256(
            f"{target_kind}\0{intent.get('idempotency_key', idem)}\0{payload_hash}\0"
            f"{outbox_idempotency_key}\0{aggregate_hash or ''}\0{execute_before or ''}".encode()
        ).hexdigest()
        requester = intent.get("requester_actor_id", "")
        auth_type = intent.get("auth_type", "")
        caller_actor_id = intent.get("caller_actor_id", "")
        if auth_type not in {"platform_service_account", "on_behalf_of"}:
            raise ValueError("approval requester auth_type is required")
        if auth_type == "on_behalf_of" and not caller_actor_id:
            raise ValueError("on_behalf_of approval requires caller_actor_id")
        if auth_type == "platform_service_account" and caller_actor_id:
            raise ValueError("service approval cannot carry a human caller")
        try:
            caller_actor_id = str(UUID(caller_actor_id)) if caller_actor_id else None
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("approval caller must be a UUID") from exc
        if caller_actor_id == AGENT_PROPOSER_ACTOR_ID:
            raise ValueError("reserved agent proposer cannot be an approval caller")
        try:
            requester = str(UUID(requester))
            tool_call_id = str(UUID(intent.get("tool_call_id", "")))
        except ValueError as exc:
            raise ValueError("approval requester and tool_call_id must be UUIDs") from exc
        raw_store_id = intent.get("store_id", "")
        try:
            store_id = str(UUID(raw_store_id)) if raw_store_id else None
        except ValueError as exc:
            raise ValueError("approval store_id must be a UUID") from exc
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT store_id,runtime_identity,snapshot_schema_version "
                    "FROM graph_runs WHERE run_id=%s",
                    (run_id,),
                )
                graph_run = cur.fetchone()
                if graph_run is None:
                    raise ApprovalNotFound("approval run not found")
                graph_store_id = (
                    str(graph_run["store_id"]) if graph_run["store_id"] is not None else None
                )
                if graph_store_id != store_id:
                    raise ApprovalStateConflict("approval store does not match its durable run")
                self._validate_caller_binding(
                    graph_run,
                    requester=requester,
                    auth_type=auth_type,
                    caller_actor_id=caller_actor_id,
                    native_acceptor=isinstance(contact_preview, StaffContactApprovalPreview),
                )
                row = None
                inserted = False
                if contact_preview is not None:
                    if self._manager_contact_owner is not None:
                        self._manager_contact_owner.lock_case_for_run_in_transaction(
                            cur, tenant_id=scope.tenant_id, run_id=run_id
                        )
                    cur.execute(
                        "SELECT * FROM approval_requests WHERE tenant_id=%s "
                        "AND idempotency_key=%s FOR UPDATE",
                        (scope.tenant_id, idem),
                    )
                    existing = cur.fetchone()
                    if existing is not None and existing["status"] in {
                        "approved",
                        "rejected",
                        "expired",
                        "cancelled",
                    }:
                        # An exact immutable receipt grants no fresh preview or execution.
                        row = existing
                if row is None:
                    if contact_preview is not None:
                        if self._manager_contact_owner is not None:
                            self._manager_contact_owner.validate_staging_in_transaction(
                                cur, run_id, scope, contact_preview, intent
                            )
                        else:
                            assert self._manager_contact_source_guard is not None
                            self._manager_contact_source_guard(
                                cur, run_id, scope, contact_preview, intent
                            )
                    cur.execute(
                        "INSERT INTO approval_requests(id, tenant_id, store_id, run_id, "
                        "tool_call_id, "
                        "requester_actor_id, auth_type, caller_actor_id, "
                        "required_role, action_risk_tier, "
                        "target_kind, target_id, "
                        "action_hash, preview_hash, preview_ref, payload_ref, payload_hash, "
                        "outbox_job_type, outbox_idempotency_key, execute_before, aggregate_steps, "
                        "aggregate_payload_hash, idempotency_key, action_preview, "
                        "manager_contact_preview, manager_contact_semantic_hash, status) VALUES "
                        "(gen_random_uuid(), %(t)s, %(store_id)s, %(r)s, "
                        "%(tool_call_id)s, %(requester)s, %(auth_type)s, %(caller_actor_id)s, "
                        "%(required_role)s, %(tier)s, %(tk)s, %(tid)s, %(ah)s, %(ph)s, "
                        "%(preview_ref)s, "
                        "%(payload_ref)s, %(payload_hash)s, %(outbox_job_type)s, "
                        "%(outbox_idempotency_key)s, %(execute_before)s, %(aggregate_steps)s, "
                        "%(aggregate_payload_hash)s, %(idem)s, %(action_preview)s, "
                        "%(manager_contact_preview)s, %(manager_contact_semantic_hash)s, "
                        "'pending') "
                        "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING *",
                        {
                            "t": scope.tenant_id,
                            "action_preview": action_preview,
                            "manager_contact_preview": Jsonb(contact_preview.to_payload())
                            if contact_preview is not None
                            else None,
                            "manager_contact_semantic_hash": contact_preview.semantic_hash
                            if contact_preview is not None
                            else None,
                            "store_id": store_id,
                            "r": run_id,
                            "tier": tier,
                            "requester": requester,
                            "auth_type": auth_type,
                            "caller_actor_id": caller_actor_id,
                            "tool_call_id": tool_call_id,
                            "required_role": required_role,
                            "tk": target_kind,
                            "tid": run_id,  # target_id(text) — run_id 파라미터(uuid)와 타입 분리
                            "ah": action_hash,
                            "ph": preview_hash,
                            "preview_ref": preview_ref,
                            "payload_ref": payload_ref,
                            "payload_hash": payload_hash,
                            "outbox_job_type": outbox_job_type,
                            "outbox_idempotency_key": outbox_idempotency_key,
                            "execute_before": execute_before,
                            "aggregate_steps": (
                                Jsonb(aggregate_steps) if aggregate_steps is not None else None
                            ),
                            "aggregate_payload_hash": aggregate_hash,
                            "idem": idem,
                        },
                    )
                    row = cur.fetchone()
                    inserted = row is not None
                    if row is None:
                        cur.execute(
                            "SELECT * FROM approval_requests WHERE tenant_id=%s "
                            "AND idempotency_key=%s",
                            (scope.tenant_id, idem),
                        )
                        row = cur.fetchone()
                assert row is not None
                legacy_receipt = (
                    row.get("auth_type") is None
                    and row.get("caller_actor_id") is None
                    and (
                        (
                            auth_type == "on_behalf_of"
                            and str(row["requester_actor_id"]) == caller_actor_id
                            and requester in {caller_actor_id, AGENT_PROPOSER_ACTOR_ID}
                        )
                        or (
                            auth_type == "platform_service_account"
                            and caller_actor_id is None
                            and str(row["requester_actor_id"]) == requester
                        )
                    )
                )
                if (
                    str(row["run_id"]) != run_id
                    or (str(row["store_id"]) if row["store_id"] is not None else None) != store_id
                    or str(row["tool_call_id"]) != tool_call_id
                    or (not legacy_receipt and str(row["requester_actor_id"]) != requester)
                    or (not legacy_receipt and row.get("auth_type") != auth_type)
                    or (
                        not legacy_receipt
                        and (
                            str(row["caller_actor_id"])
                            if row.get("caller_actor_id") is not None
                            else None
                        )
                        != caller_actor_id
                    )
                    or row["required_role"] != required_role
                    or row["action_risk_tier"] != tier
                    or row["target_kind"] != target_kind
                    or row["target_id"] != run_id
                    or row["action_hash"] != action_hash
                    or row["preview_hash"] != preview_hash
                    or row["preview_ref"] != preview_ref
                    or row["payload_ref"] != payload_ref
                    or row["payload_hash"] != payload_hash
                    or row["outbox_job_type"] != outbox_job_type
                    or row["outbox_idempotency_key"] != outbox_idempotency_key
                    or (
                        row["execute_before"].astimezone(UTC).isoformat()
                        if row["execute_before"] is not None
                        else None
                    )
                    != execute_before
                    or row["aggregate_steps"] != aggregate_steps
                    or row["aggregate_payload_hash"] != aggregate_hash
                    or (contact_preview is not None and row["action_preview"] != action_preview)
                    or row.get("manager_contact_preview")
                    != (contact_preview.to_payload() if contact_preview is not None else None)
                    or row.get("manager_contact_semantic_hash")
                    != (contact_preview.semantic_hash if contact_preview is not None else None)
                ):
                    raise ApprovalStateConflict(
                        "approval idempotency replay changed its immutable envelope"
                    )
                if inserted:
                    self._record_staging_audit(cur, row, scope)
                return str(row["id"])

    @staticmethod
    def _validate_caller_binding(
        graph_run: dict[str, Any],
        *,
        requester: str,
        auth_type: str,
        caller_actor_id: str | None,
        native_acceptor: bool = False,
    ) -> None:
        identity = graph_run.get("runtime_identity")
        if not isinstance(identity, dict):
            # Legacy snapshots retain their historical requester and remain denied
            # by the active dispatch boundary. They cannot acquire agent authorship.
            if requester == AGENT_PROPOSER_ACTOR_ID:
                raise ApprovalStateConflict(
                    "agent proposal requires active frozen caller authority"
                )
            if auth_type == "on_behalf_of" and requester != caller_actor_id:
                raise ApprovalStateConflict("legacy approval caller differs from its requester")
            return
        actor = str(identity.get("actor_id") or "")
        if (
            actor == AGENT_PROPOSER_ACTOR_ID
            or not actor
            or identity.get("auth_type") != auth_type
            or graph_run.get("snapshot_schema_version") != ACTIVE_SNAPSHOT_SCHEMA_VERSION
        ):
            raise ApprovalStateConflict("approval frozen caller authority is invalid")
        if auth_type == "on_behalf_of":
            if (
                caller_actor_id != actor
                or identity.get("caller_actor_id") != actor
                or requester not in {actor, AGENT_PROPOSER_ACTOR_ID}
                or identity.get("actor_role")
                not in {"owner", "hq_admin", "store_manager", "staff", "auditor"}
            ):
                raise ApprovalStateConflict("approval caller does not match its durable run")
        elif (
            requester != actor
            or caller_actor_id is not None
            or (
                identity.get("caller_actor_id") is not None
                and not _native_acceptor(identity, native_acceptor)
            )
            or identity.get("actor_role") != "platform_service_account"
        ):
            raise ApprovalStateConflict("approval service principal does not match its durable run")

    @staticmethod
    def _record_staging_audit(cur: Any, approval: dict[str, Any], scope: Any) -> None:
        evidence = {
            "event": "approval.staged",
            "approval_request_id": str(approval["id"]),
            "run_id": str(approval["run_id"]),
            "requester_actor_id": str(approval["requester_actor_id"]),
            "caller_actor_id": str(approval["caller_actor_id"])
            if approval["caller_actor_id"] is not None
            else None,
            "auth_type": approval["auth_type"],
            "preview_hash": approval["preview_hash"],
            "payload_hash": approval["payload_hash"],
        }
        audit_id = str(uuid5(NAMESPACE_URL, f"store-os:approval-staged:{approval['id']}"))
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
            "VALUES (%s,%s,%s,'approval.staged',%s,%s)",
            (
                audit_id,
                scope.tenant_id,
                approval["caller_actor_id"] or approval["requester_actor_id"],
                str(approval["id"]),
                json.dumps(evidence, sort_keys=True, separators=(",", ":")),
            ),
        )


class PostgresApprovalProcessor:
    """승인 결정을 단일 트랜잭션으로 처리 — approval_requests.status + graph_runs 전이 원자화.

    deferrable ⑤(원자성): approve/reject가 두 테이블을 한 트랜잭션에서 갱신한다 — 부분 성공 시 둘 다
    롤백되어 RESUMING↔WAITING 바운스/strand(승인 표시됐는데 큐는 WAITING, 또는 그 역)를 막는다.
    deferrable ②: 거부는 WAITING_APPROVAL→APPROVAL_REJECTED(허용 terminal 전이)로 **직접 종료**해
    재claim 0(거부 run starvation 방지). 승인은 WAITING_APPROVAL→RESUMING(claimable)로 전이해
    다음 tick이 durable checkpoint에서 resume한다. graph_runs 가드(status=WAITING_APPROVAL)로
    미주차/종료 run의 오전이를 막고, approval 가드(status='pending')로 이중 처리를 막는다(멱등).
    """

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        manager_contact_owner: PostgresManagerStaffContacts | None = None,
        manager_contact_reviewer: ProductIdentity | None = None,
    ) -> None:
        if manager_contact_owner is not None and not isinstance(
            manager_contact_owner, PostgresManagerStaffContacts
        ):
            raise PermissionDenied("contact approval needs the actual current-source owner")
        self._connect = conn_factory
        self._manager_contact_owner = manager_contact_owner
        self._manager_contact_reviewer = manager_contact_reviewer

    def approve(
        self,
        approval_request_id: str,
        scope: Any,
        *,
        approver: Actor,
        expected_preview_hash: str | None = None,
        approval_guard: ApprovalGuard | None = None,
    ) -> None:
        if not self._decide(
            approval_request_id,
            scope,
            "approved",
            RunStatus.RESUMING.value,
            None,
            approver,
            expected_preview_hash,
            approval_guard,
        ):
            raise ApprovalStateConflict("approval execution deadline expired")

    def reject(
        self,
        approval_request_id: str,
        scope: Any,
        *,
        approver: Actor,
        expected_preview_hash: str | None = None,
        approval_guard: ApprovalGuard | None = None,
    ) -> None:
        self._decide(
            approval_request_id,
            scope,
            "rejected",
            RunStatus.APPROVAL_REJECTED.value,
            "approval_rejected",
            approver,
            expected_preview_hash,
            approval_guard,
        )

    def _decide(
        self,
        approval_request_id: str,
        scope: Any,
        approval_status: str,
        run_status: str,
        termination: str | None,
        approver: Actor,
        expected_preview_hash: str | None,
        approval_guard: ApprovalGuard | None,
    ) -> bool:
        _validate_approver_scope(approver, scope)
        if is_agent_proposer_actor(approver.id):
            raise PermissionError("reserved agent proposer cannot approve")
        roles = _satisfied_approval_roles(approver)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if self._manager_contact_owner is not None:
                    reviewer = self._manager_contact_reviewer
                    if (
                        reviewer is None
                        or reviewer.actor_id != approver.id
                        or reviewer.tenant_id != scope.tenant_id
                    ):
                        raise PermissionDenied(
                            "contact reviewer differs from the verified approver"
                        )
                    self._manager_contact_owner.lock_case_for_approval_in_transaction(
                        cur,
                        tenant_id=scope.tenant_id,
                        approval_id=approval_request_id,
                        reviewer=reviewer,
                    )
                cur.execute(
                    "SELECT status, requester_actor_id, required_role, run_id, "
                    "caller_actor_id, auth_type, target_kind, target_id, "
                    "preview_hash, preview_ref, payload_ref, payload_hash, outbox_job_type, "
                    "outbox_idempotency_key, store_id, action_risk_tier, execute_before, "
                    "aggregate_steps, aggregate_payload_hash, action_preview, "
                    "manager_contact_preview, manager_contact_semantic_hash, "
                    "(execute_before IS NOT NULL AND clock_timestamp() >= execute_before) "
                    "AS execution_expired "
                    "FROM approval_requests WHERE id=%s FOR UPDATE",
                    (approval_request_id,),
                )
                approval = cur.fetchone()
                if approval is None:
                    raise ApprovalNotFound("approval request not found")
                # A native staff contact is prepared by a run that has already completed, so
                # no graph resume exists. Its decision keeps every other check and records a
                # grant row instead of moving the run.
                native = self._manager_contact_owner is not None and (
                    self._manager_contact_owner.is_native_approval(cur, scope.tenant_id, approval)
                )
                # Reserved inquiry envelopes require the actual source owner. An
                # arbitrary callback or missing public marker never grants authority.
                if approval_status == "approved" and is_manager_contact_approval(approval):
                    if (
                        not native
                        or self._manager_contact_owner is None
                        or self._manager_contact_reviewer is None
                    ):
                        raise ApprovalStateConflict("manager contact approval is not enabled")
                    try:
                        self._manager_contact_owner.validate_approval_in_transaction(
                            cur,
                            tenant_id=scope.tenant_id,
                            approval=approval,
                            reviewer=self._manager_contact_reviewer,
                        )
                    except (ManagerContractConflict, InvalidValue) as exc:
                        raise ApprovalStateConflict(
                            "manager contact approval inputs changed; create a new review"
                        ) from exc
                if approval_guard is not None:
                    approval_guard(cur, approval)
                if str(approval["requester_actor_id"]) == approver.id:
                    raise PermissionError("requester cannot approve their own run")
                if approval["required_role"] not in roles:
                    raise PermissionError("approval decision denied")
                if expected_preview_hash is not None and not hmac.compare_digest(
                    approval["preview_hash"], expected_preview_hash
                ):
                    raise ApprovalStateConflict("approval preview hash mismatch")
                if approval["status"] != "pending":
                    raise ApprovalStateConflict("approval request is no longer pending")
                payload_ref = approval["payload_ref"]
                payload_hash = approval["payload_hash"]
                job_type = approval["outbox_job_type"]
                idempotency_key = approval["outbox_idempotency_key"]
                if not all(
                    isinstance(value, str) and value
                    for value in (
                        approval["preview_ref"],
                        payload_ref,
                        payload_hash,
                        job_type,
                        idempotency_key,
                    )
                ):
                    raise ApprovalStateConflict("approval is missing immutable outbox bindings")
                aggregate_steps = approval["aggregate_steps"]
                aggregate_hash = approval["aggregate_payload_hash"]
                canonical_steps: list[dict[str, Any]] | None = None
                if aggregate_steps is None and aggregate_hash is None:
                    if not hmac.compare_digest(
                        payload_hash, hashlib.sha256(payload_ref.encode()).hexdigest()
                    ):
                        raise ApprovalStateConflict("approval payload hash mismatch")
                elif (
                    not isinstance(aggregate_steps, list)
                    or not isinstance(aggregate_hash, str)
                    or approval["execute_before"] is None
                    or job_type != "aggregate_saga"
                    or payload_ref != f"aggregate-saga:sha256:{aggregate_hash}"
                    or not hmac.compare_digest(payload_hash, aggregate_hash)
                ):
                    raise ApprovalStateConflict("aggregate approval envelope is incomplete")
                else:
                    try:
                        frozen = canonicalize_aggregate_steps(
                            run_id=str(approval["run_id"]),
                            approval_risk_tier=str(approval["action_risk_tier"]),
                            execute_before=approval["execute_before"],
                            steps=aggregate_steps,
                        )
                    except InvalidValue as exc:
                        raise ApprovalStateConflict(
                            "aggregate approval step envelope is invalid"
                        ) from exc
                    canonical_steps = aggregate_steps_payload(frozen)
                    if canonical_steps != aggregate_steps or not hmac.compare_digest(
                        aggregate_payload_hash(frozen), aggregate_hash
                    ):
                        raise ApprovalStateConflict("aggregate approval payload hash mismatch")
                cur.execute(
                    "SELECT status, store_id FROM graph_runs WHERE run_id=%s FOR UPDATE",
                    (approval["run_id"],),
                )
                graph_run = cur.fetchone()
                if graph_run is None:
                    raise ApprovalStateConflict("approval run is missing")
                approval_store_id = (
                    str(approval["store_id"]) if approval["store_id"] is not None else None
                )
                graph_store_id = (
                    str(graph_run["store_id"]) if graph_run["store_id"] is not None else None
                )
                if graph_store_id != approval_store_id:
                    raise ApprovalStateConflict("approval store differs from its durable run")
                if native:
                    if graph_run["status"] in _NATIVE_DEAD_RUN_STATES:
                        raise ApprovalStateConflict("staff contact producer run is no longer valid")
                elif graph_run["status"] != RunStatus.WAITING_APPROVAL.value:
                    raise ApprovalStateConflict("approval decision requires a waiting_approval run")
                if approval_status == "approved" and approval["execution_expired"]:
                    cur.execute(
                        "UPDATE approval_requests SET status='expired',decided_at=now(),"
                        "decided_by=NULL WHERE id=%s AND status='pending'",
                        (approval_request_id,),
                    )
                    if cur.rowcount != 1:
                        raise ApprovalStateConflict("approval expiry lost its CAS race")
                    if native:
                        return False
                    cur.execute(
                        "UPDATE graph_runs SET status='timed_out',termination_reason='timed_out',"
                        "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1,"
                        "updated_at=now() WHERE run_id=%s AND status='waiting_approval'",
                        (approval["run_id"],),
                    )
                    if cur.rowcount != 1:
                        raise ApprovalStateConflict(
                            "approval expiry requires a waiting_approval run"
                        )
                    cur.execute(
                        "INSERT INTO graph_checkpoints(tenant_id,run_id,event_name,payload_ref) "
                        "VALUES (%s,%s,'approval.execution_expired',NULL)",
                        (scope.tenant_id, approval["run_id"]),
                    )
                    return False
                cur.execute(
                    "UPDATE approval_requests SET status = %s, decided_at = now(), "
                    "decided_by = %s WHERE id = %s AND status = 'pending'",
                    (approval_status, approver.id, approval_request_id),
                )
                if cur.rowcount != 1:
                    raise ApprovalStateConflict("approval decision lost its CAS race")
                run_id = approval["run_id"]
                if approval_status == "approved":
                    cur.execute(
                        "INSERT INTO outbox(id, tenant_id, approval_request_id, idempotency_key, "
                        "job_type, payload_ref, aggregate_payload_hash, execute_before, status) "
                        "VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, %s, %s, 'pending') "
                        "ON CONFLICT (approval_request_id) DO NOTHING RETURNING id, "
                        "idempotency_key, job_type, payload_ref, aggregate_payload_hash, "
                        "execute_before",
                        (
                            scope.tenant_id,
                            approval_request_id,
                            idempotency_key,
                            job_type,
                            payload_ref,
                            aggregate_hash,
                            approval["execute_before"],
                        ),
                    )
                    outbox = cur.fetchone()
                    if outbox is None:
                        cur.execute(
                            "SELECT id, idempotency_key, job_type, payload_ref, "
                            "aggregate_payload_hash, execute_before "
                            "FROM outbox WHERE approval_request_id=%s FOR UPDATE",
                            (approval_request_id,),
                        )
                        outbox = cur.fetchone()
                    if outbox is None or (
                        outbox["idempotency_key"],
                        outbox["job_type"],
                        outbox["payload_ref"],
                        outbox["aggregate_payload_hash"],
                        outbox["execute_before"],
                    ) != (
                        idempotency_key,
                        job_type,
                        payload_ref,
                        aggregate_hash,
                        approval["execute_before"],
                    ):
                        raise ApprovalStateConflict("approval-linked outbox binding conflict")
                    if canonical_steps is not None:
                        for step in canonical_steps:
                            cur.execute(
                                "INSERT INTO approved_action_steps(tenant_id,"
                                "approval_request_id,aggregate_outbox_id,step_index,step_id,"
                                "step_kind,tool_name,tool_schema_hash,risk_tier,target_ref,"
                                "payload_ref,payload_hash,idempotency_key,precondition_step_ids,"
                                "compensation_ref,execute_before,max_attempts,"
                                "timeout_seconds,not_before) "
                                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::uuid[],"
                                "%s,%s,%s,%s,%s)",
                                (
                                    scope.tenant_id,
                                    approval_request_id,
                                    outbox["id"],
                                    step["step_index"],
                                    step["step_id"],
                                    step["step_kind"],
                                    step["tool_name"],
                                    step["tool_schema_hash"],
                                    step["risk_tier"],
                                    step["target_ref"],
                                    step["payload_ref"],
                                    step["payload_hash"],
                                    step["idempotency_key"],
                                    step["precondition_step_ids"],
                                    step["compensation_ref"],
                                    step["execute_before"],
                                    step["max_attempts"],
                                    step["timeout_seconds"],
                                    step.get("not_before"),
                                ),
                            )
                if native:
                    if approval_status == "approved":
                        assert self._manager_contact_owner is not None
                        self._manager_contact_owner.record_grant_in_transaction(
                            cur,
                            tenant_id=scope.tenant_id,
                            approval_id=approval_request_id,
                            run_id=str(run_id),
                            approver_id=approver.id,
                        )
                    return True
                cur.execute(
                    "UPDATE graph_runs SET status = %s, "
                    "termination_reason = COALESCE(%s, termination_reason), "
                    "lease_owner = NULL, lease_expires_at = NULL, "
                    "run_version = run_version + 1, updated_at = now() "
                    "WHERE run_id = %s AND status = %s",
                    (run_status, termination, run_id, RunStatus.WAITING_APPROVAL.value),
                )
                if cur.rowcount != 1:
                    raise ApprovalStateConflict("approval decision requires a waiting_approval run")
                return True


if TYPE_CHECKING:
    from src.domain.interfaces.ports import ApprovedOutboxRef

    def _outbox_ref_satisfies_the_port(reader: PostgresApprovalOutboxRef) -> ApprovedOutboxRef:
        """타입 검사 전용. 운영 구현이 읽기 전용 포트를 그대로 만족하는지 mypy 가 확인한다.

        PLAN_70 Phase 4.14(D-55): 업무 엔진이 쓰던 `Outbox.enqueue` 는 운영 `OutboxService` 와
        시그니처가 맞지 않았다. 포트 이름이 나오는 것만으로는 어댑터가 있다고 말할 수 없으므로
        적합 확인 함수로 증명한다(`test_declared_surface_has_a_runtime_path`).
        """
        return reader
