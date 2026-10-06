"""F03 deterministic approval decision and exact aggregate effect handlers.

The product route stores an immutable preparation.  A normal frozen ``peo01``
run then restores that preparation inside the shared LangGraph skeleton, passes
the parent command through ``ToolPolicyGateway``, and stages the exact child
steps.  Only the aggregate worker below may commit the shift version or enqueue
the approved in-app staff messages.
"""

from __future__ import annotations

import hmac
import re
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.rows import dict_row

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    ActionRiskTier,
    DecideResult,
    TerminationReason,
    ToolCallEnvelope,
)
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.approval_saga import (
    aggregate_payload_hash,
    aggregate_steps_payload,
    canonicalize_aggregate_steps,
)
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregatePermanentDispatchError,
    AggregateSagaToolRegistry,
    AggregateSagaToolSpec,
)

ConnFactory = Callable[[], Any]

SCHEDULE_COMMIT_TOOL = "schedule_shift_version_commit"
SCHEDULE_NOTIFY_TOOL = "schedule_staff_notify"
SCHEDULE_COMMIT_SCHEMA = "schema:schedule-shift-version-commit:v1"
SCHEDULE_NOTIFY_SCHEMA = "schema:schedule-staff-notification:v1"
SCHEDULE_REVISION_SCHEMA = "schema:schedule-shift-version-commit:v2"

_PAYLOAD_REF = re.compile(
    r"^state:schedule_approval_preparations:"
    r"(?P<preparation>[0-9a-f-]{36}):step:(?P<index>[0-9]+)$"
)


class ScheduleApprovalStale(RuntimeError):
    """The frozen preparation no longer matches current schedule inputs."""


def current_schedule_vacancy_replies(
    cur: Any, *, tenant_id: str, cycle_id: str, store_id: str
) -> list[dict[str, Any]]:
    """Read the existing immutable own-response history in this exact store/week."""
    cur.execute(
        "SELECT artifact.id,artifact.vacancy_id,artifact.subject_staff_id,"
        "artifact.artifact_kind,artifact.payload,artifact.payload_hash,artifact.created_at,"
        "vacancy.shift_start_at,vacancy.shift_end_at "
        "FROM schedule_vacancy_artifacts artifact JOIN schedule_vacancies vacancy "
        "ON vacancy.tenant_id=artifact.tenant_id AND vacancy.store_id=artifact.store_id "
        "AND vacancy.id=artifact.vacancy_id JOIN schedule_cycles cycle "
        "ON cycle.tenant_id=vacancy.tenant_id AND cycle.store_id=vacancy.store_id "
        "WHERE artifact.tenant_id=%s AND artifact.store_id=%s AND cycle.id=%s "
        "AND artifact.artifact_kind IN ('candidate_response','withdrawal') "
        "AND (vacancy.shift_start_at AT TIME ZONE cycle.timezone)::date "
        ">=cycle.week_start AND (vacancy.shift_start_at AT TIME ZONE cycle.timezone)::date "
        "<cycle.week_start+7 ORDER BY artifact.vacancy_id,artifact.subject_staff_id,"
        "artifact.created_at,artifact.id",
        (tenant_id, store_id, cycle_id),
    )
    return [dict(row) for row in cur.fetchall()]


def current_schedule_input_watermark(
    cur: Any, *, tenant_id: str, cycle_id: str, store_id: str
) -> str:
    """Reproduce the F03 input watermark from latest employee-self versions."""

    cur.execute(
        "SELECT DISTINCT ON (staff_id) staff_id,version,payload_hash "
        "FROM schedule_availability_versions WHERE tenant_id=%s AND cycle_id=%s "
        "ORDER BY staff_id,version DESC,id DESC",
        (tenant_id, cycle_id),
    )
    latest = {str(row["staff_id"]): row for row in cur.fetchall()}
    cur.execute(
        "SELECT membership.user_id FROM tenant_memberships membership JOIN staff "
        "ON staff.tenant_id=membership.tenant_id "
        "AND staff.staff_id=membership.user_id "
        "WHERE membership.tenant_id=%s AND membership.store_id=%s "
        "AND membership.role='staff' AND membership.status='active' "
        "AND staff.employment_status='employed' ORDER BY membership.user_id",
        (tenant_id, store_id),
    )
    staff_ids = [str(row["user_id"]) for row in cur.fetchall()]
    payload: dict[str, Any] = {
        "cycle_id": cycle_id,
        "availability": [
            {
                "staff_id": staff_id,
                "version": int(latest[staff_id]["version"]) if staff_id in latest else 0,
                "payload_hash": (
                    str(latest[staff_id]["payload_hash"]) if staff_id in latest else None
                ),
            }
            for staff_id in staff_ids
        ],
    }
    # An empty reply history preserves previously frozen weekly-only hashes.
    replies = current_schedule_vacancy_replies(
        cur, tenant_id=tenant_id, cycle_id=cycle_id, store_id=store_id
    )
    current = {}
    for row in replies:
        if str(row["subject_staff_id"]) in staff_ids:
            current[(str(row["vacancy_id"]), str(row["subject_staff_id"]))] = row
    if current:
        payload["vacancy_replies"] = [
            {
                "vacancy_id": vacancy,
                "staff_id": staff,
                "id": str(row["id"]),
                "artifact_kind": row["artifact_kind"],
                "payload_hash": row["payload_hash"],
            }
            for (vacancy, staff), row in sorted(current.items())
        ]
    return canonical_payload_hash(payload)


def cancel_schedule_queued_notifications(
    cur: Any, *, tenant_id: str, store_id: str, cycle_id: str
) -> None:
    """Cancel only unsent F03 notices under the caller's already held cycle lock."""
    cur.execute(
        "UPDATE notification_deliveries delivery SET status='cancelled' "
        "FROM approved_action_steps step JOIN outbox envelope "
        "ON envelope.tenant_id=step.tenant_id AND envelope.id=step.aggregate_outbox_id "
        "JOIN approval_requests approval ON approval.tenant_id=envelope.tenant_id "
        "AND approval.id=envelope.approval_request_id "
        "JOIN schedule_approval_runtime_links link ON link.tenant_id=approval.tenant_id "
        "AND link.run_id=approval.run_id JOIN schedule_approval_preparations preparation "
        "ON preparation.tenant_id=link.tenant_id AND preparation.id=link.preparation_id "
        "WHERE delivery.tenant_id=%s AND delivery.tenant_id=step.tenant_id "
        "AND delivery.idempotency_key=step.idempotency_key AND delivery.status='queued' "
        "AND delivery.channel='app' AND step.tool_name='schedule_staff_notify' "
        "AND preparation.store_id=%s AND preparation.cycle_id=%s",
        (tenant_id, store_id, cycle_id),
    )


def _schedule_aggregate(steps: Any) -> bool:
    return isinstance(steps, list) and any(
        isinstance(step, Mapping)
        and step.get("tool_name") in {SCHEDULE_COMMIT_TOOL, SCHEDULE_NOTIFY_TOOL}
        for step in steps
    )


def validate_schedule_approval_from_cursor(
    cur: Any,
    *,
    tenant_id: str,
    run_id: str,
    approval: Mapping[str, Any],
    lock_cycle: bool,
) -> dict[str, Any] | None:
    """Validate an F03 aggregate without widening generic approval behavior."""

    steps = approval.get("aggregate_steps")
    if not _schedule_aggregate(steps):
        return None
    lock = " FOR UPDATE OF cycle" if lock_cycle else " FOR SHARE OF cycle"
    cur.execute(
        "SELECT preparation.*,cycle.current_draft_version,cycle.confirmed_version,"
        "cycle.status AS cycle_status,draft.payload_hash AS current_draft_payload_hash "
        "FROM schedule_approval_runtime_links link "
        "JOIN schedule_approval_preparations preparation "
        "ON preparation.tenant_id=link.tenant_id "
        "AND preparation.id=link.preparation_id "
        "JOIN schedule_cycles cycle ON cycle.tenant_id=preparation.tenant_id "
        "AND cycle.id=preparation.cycle_id "
        "JOIN schedule_draft_versions draft ON draft.tenant_id=preparation.tenant_id "
        "AND draft.id=preparation.draft_id "
        "WHERE link.tenant_id=%s AND link.run_id=%s" + lock,
        (tenant_id, run_id),
    )
    row = cur.fetchone()
    if row is None:
        raise ScheduleApprovalStale("schedule approval run has no immutable preparation link")
    preparation = dict(row)
    if (
        int(preparation["current_draft_version"]) != int(preparation["draft_version"])
        or preparation["current_draft_payload_hash"] != preparation["draft_payload_hash"]
        or preparation["cycle_status"] not in {"draft_ready", "approval_required"}
        or (
            preparation["confirmed_version"] is not None
            and preparation["confirmed_version"] >= preparation["draft_version"]
        )
    ):
        raise ScheduleApprovalStale("schedule draft version changed before approval")
    if preparation["confirmed_version"] is not None:
        payloads = preparation.get("step_payloads")
        payload = payloads[0] if isinstance(payloads, list) and payloads else None
        commit = steps[0] if isinstance(steps, list) and steps else None
        if (
            not isinstance(payload, Mapping)
            or not isinstance(commit, Mapping)
            or commit.get("tool_schema_hash") != SCHEDULE_REVISION_SCHEMA
            or payload.get("previous_draft_version") != preparation["confirmed_version"]
        ):
            raise ScheduleApprovalStale("schedule revision has no exact prior publication")
        cur.execute(
            "SELECT * FROM schedule_confirmations WHERE tenant_id=%s AND store_id=%s "
            "AND cycle_id=%s AND draft_version=%s",
            (
                tenant_id,
                preparation["store_id"],
                preparation["cycle_id"],
                preparation["confirmed_version"],
            ),
        )
        previous = cur.fetchone()
        if (
            previous is None
            or str(previous["id"]) != payload.get("previous_confirmation_id")
            or previous["aggregate_payload_hash"] != payload.get("previous_aggregate_payload_hash")
        ):
            raise ScheduleApprovalStale("schedule revision prior publication changed")
        preparation["_previous_confirmation"] = dict(previous)
    watermark = current_schedule_input_watermark(
        cur,
        tenant_id=tenant_id,
        cycle_id=str(preparation["cycle_id"]),
        store_id=str(preparation["store_id"]),
    )
    if watermark != preparation["input_watermark"]:
        raise ScheduleApprovalStale("schedule inputs changed before approval")
    try:
        frozen = canonicalize_aggregate_steps(
            run_id=run_id,
            approval_risk_tier="R3",
            execute_before=preparation["execute_before"],
            steps=preparation["aggregate_steps"],
        )
    except InvalidValue as exc:
        raise ScheduleApprovalStale("schedule aggregate preparation is invalid") from exc
    canonical = aggregate_steps_payload(frozen)
    digest = aggregate_payload_hash(frozen)
    if (
        canonical != preparation["aggregate_steps"]
        or not hmac.compare_digest(digest, preparation["aggregate_payload_hash"])
        or canonical != steps
        or not hmac.compare_digest(digest, str(approval.get("aggregate_payload_hash") or ""))
    ):
        raise ScheduleApprovalStale("schedule aggregate binding changed")
    return preparation


class PostgresSchedulePreparedDecisionResolver:
    """Restore one server-created F03 preparation as a deterministic graph decision."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        tool_policy: Any,
        registry: Any,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._connect = conn_factory
        self._policy = tool_policy
        self._registry = registry
        # The staging deadline must be judged against the same now() the rest of the
        # F03 surface used to validate and persist the preparation; mixing an injected
        # clock with the wall clock makes an in-window preparation look expired.
        self._clock = clock or (lambda: datetime.now(UTC))

    def __call__(self, ctx: Any, scope: Any) -> tuple[DecideResult, dict[str, Any]] | None:
        authority = dict(ctx.identity.authority_context)
        if authority.get("authority_kind") != "product_preparation":
            return None
        if authority.get("preparation_kind") != "f03_schedule_approval":
            raise InvalidValue("unknown product preparation kind")
        preparation_id = str(authority.get("preparation_id") or "")
        try:
            UUID(preparation_id)
        except ValueError as exc:
            raise InvalidValue("schedule preparation authority is malformed") from exc
        if ctx.capability != "peo01" or ctx.identity.tenant_id != scope.tenant_id:
            raise InvalidValue("schedule preparation run authority is inconsistent")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                preparation = validate_schedule_approval_from_cursor(
                    cur,
                    tenant_id=scope.tenant_id,
                    run_id=ctx.identity.run_id,
                    approval={
                        "aggregate_steps": self._linked_steps(cur, scope.tenant_id, preparation_id),
                        "aggregate_payload_hash": authority.get("aggregate_payload_hash"),
                    },
                    lock_cycle=False,
                )
        assert preparation is not None
        if str(preparation["id"]) != preparation_id:
            raise InvalidValue("schedule preparation run link changed")
        expected_hash = str(authority.get("aggregate_payload_hash") or "")
        if not hmac.compare_digest(expected_hash, preparation["aggregate_payload_hash"]):
            raise InvalidValue("schedule preparation authority hash changed")
        if preparation["execute_before"].astimezone(UTC) <= self._clock():
            raise InvalidValue("schedule approval preparation expired before staging")
        spec = self._registry.resolve("schedule_confirm", ctx.capability)
        if spec is None:
            raise InvalidValue("schedule confirmation tool is unavailable")
        tool_call_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:f03-approval:{scope.tenant_id}:{ctx.identity.run_id}:{preparation_id}",
            )
        )
        call = ToolCallEnvelope(
            tool_call_id=tool_call_id,
            identity=ctx.identity,
            tool_name=spec.name,
            category=spec.category,
            action_risk_tier=ActionRiskTier.R3,
            args_schema_ref=spec.args_schema_ref,
            arguments={
                "preparation_ref": f"schedule-approval:{preparation_id}",
                "aggregate_payload_hash": preparation["aggregate_payload_hash"],
            },
            idempotency_key=f"f03:schedule-confirm:{preparation_id}",
            policy_version=ctx.policy.policy_version,
            input_schema_hash=spec.input_schema_hash,
            evidence_refs=(
                f"schedule-draft:{preparation['draft_id']}:v{preparation['draft_version']}",
                f"schedule-input-watermark:{preparation['input_watermark']}",
            ),
        )
        prepared = self._policy.prepare(call, ctx.policy)
        blocked = prepared.decision.kind == "DENY"
        result = DecideResult(
            model_result=None,
            termination_reason=(
                TerminationReason.POLICY_DENIED if blocked else TerminationReason.COMPLETED
            ),
            blocked=blocked,
            tool_call=prepared.call,
            tool_decision=prepared.decision,
        )
        return result, {
            # 🔴 **무엇이 나가는지는 도메인이 말한다** (PLAN_54 C6 Phase 6). 접합부가 문장을
            #    지어내면 F03 어휘가 두 곳에 생긴다. 없으면 검토함은 도구 이름과 64자리
            #    해시만 보여 주고, 그때 승인은 형식이 된다.
            "action_preview": (
                f"근무표 확정 — 초안 v{preparation['draft_version']} · "
                f"직원 알림 {len(preparation['recipient_ids'])}명"
            ),
            "aggregate_steps": preparation["aggregate_steps"],
            "execute_before": preparation["execute_before"].astimezone(UTC).isoformat(),
            "job_type": "aggregate_saga",
            "outbox_idempotency_key": f"f03:aggregate:{preparation_id}",
            "payload_ref": ("aggregate-saga:sha256:" + preparation["aggregate_payload_hash"]),
            "preview_ref": (
                f"schedule-approval:{preparation_id}:sha256:{preparation['aggregate_payload_hash']}"
            ),
        }

    @staticmethod
    def _linked_steps(cur: Any, tenant_id: str, preparation_id: str) -> list[dict[str, Any]]:
        cur.execute(
            "SELECT preparation.aggregate_steps FROM schedule_approval_preparations preparation "
            "JOIN schedule_approval_runtime_links link "
            "ON link.tenant_id=preparation.tenant_id AND link.preparation_id=preparation.id "
            "WHERE preparation.tenant_id=%s AND preparation.id=%s",
            (tenant_id, preparation_id),
        )
        row = cur.fetchone()
        if row is None or not isinstance(row["aggregate_steps"], list):
            raise InvalidValue("schedule preparation runtime link is unavailable")
        return row["aggregate_steps"]


class _ScheduleAggregateHandlers:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _payload_binding(claim: Any) -> tuple[str, int]:
        match = _PAYLOAD_REF.fullmatch(claim.payload_ref)
        if match is None:
            raise AggregatePermanentDispatchError("schedule payload reference is invalid")
        return match.group("preparation"), int(match.group("index"))

    @staticmethod
    def _load_payload(cur: Any, claim: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        preparation_id, index = _ScheduleAggregateHandlers._payload_binding(claim)
        cur.execute(
            "SELECT preparation.* FROM schedule_approval_preparations preparation "
            "JOIN schedule_approval_runtime_links link "
            "ON link.tenant_id=preparation.tenant_id AND link.preparation_id=preparation.id "
            "JOIN approval_requests approval ON approval.tenant_id=link.tenant_id "
            "AND approval.run_id=link.run_id "
            "WHERE preparation.tenant_id=%s AND preparation.id=%s "
            "AND approval.id=%s AND approval.status='approved'",
            (claim.tenant_id, preparation_id, claim.approval_request_id),
        )
        preparation = cur.fetchone()
        if preparation is None:
            raise AggregatePermanentDispatchError("schedule approval binding is unavailable")
        payloads = preparation["step_payloads"]
        if not isinstance(payloads, list) or not 0 <= index < len(payloads):
            raise AggregatePermanentDispatchError("schedule step payload index is invalid")
        payload = payloads[index]
        if not isinstance(payload, dict) or not hmac.compare_digest(
            canonical_payload_hash(payload), claim.payload_hash
        ):
            raise AggregatePermanentDispatchError("schedule step payload hash changed")
        return dict(preparation), payload

    def commit(self, claim: Any, scope: Any) -> str:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                preparation, payload = self._load_payload(cur, claim)
                if (
                    payload.get("kind") != SCHEDULE_COMMIT_TOOL
                    or claim.target_ref
                    != f"schedule-draft:{preparation['draft_id']}:v{preparation['draft_version']}"
                ):
                    raise AggregatePermanentDispatchError("schedule commit target changed")
                # A durable confirmation is an acknowledgement of an effect
                # already committed, including a retry after its child receipt
                # was lost. New effects still validate current inputs below.
                existing = self._confirmation_receipt(cur, claim, preparation)
                if existing is not None:
                    return existing
                try:
                    validated = validate_schedule_approval_from_cursor(
                        cur,
                        tenant_id=claim.tenant_id,
                        run_id=self._run_id(cur, claim),
                        approval={
                            "aggregate_steps": preparation["aggregate_steps"],
                            "aggregate_payload_hash": preparation["aggregate_payload_hash"],
                        },
                        lock_cycle=True,
                    )
                except ScheduleApprovalStale as exc:
                    # The cycle lock can wait for another exact commit. Recheck
                    # its immutable receipt before rejecting a new stale effect.
                    existing = self._confirmation_receipt(cur, claim, preparation)
                    if existing is not None:
                        return existing
                    raise AggregatePermanentDispatchError(str(exc)) from exc
                confirmation_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:f03-confirmation:{claim.tenant_id}:{preparation['id']}",
                    )
                )
                cur.execute(
                    "INSERT INTO schedule_confirmations(id,tenant_id,store_id,preparation_id,"
                    "run_id,approval_request_id,cycle_id,draft_id,draft_version,"
                    "aggregate_payload_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        confirmation_id,
                        claim.tenant_id,
                        preparation["store_id"],
                        preparation["id"],
                        self._run_id(cur, claim),
                        claim.approval_request_id,
                        preparation["cycle_id"],
                        preparation["draft_id"],
                        preparation["draft_version"],
                        preparation["aggregate_payload_hash"],
                    ),
                )
                previous = validated.get("_previous_confirmation") if validated else None
                if previous is not None:
                    self._supersede_prior_shifts(cur, claim, preparation, previous)
                for assignment in payload.get("assignments", []):
                    if not isinstance(assignment, dict):
                        raise AggregatePermanentDispatchError(
                            "schedule assignment payload is invalid"
                        )
                    assignment_id = str(assignment.get("assignment_id") or "")
                    shift_id = str(
                        uuid5(
                            NAMESPACE_URL,
                            "store-os:f03-shift:"
                            f"{claim.tenant_id}:{preparation['cycle_id']}:"
                            f"{preparation['draft_version']}:{assignment_id}",
                        )
                    )
                    cur.execute(
                        "INSERT INTO shifts(id,tenant_id,store_id,user_id,start_at,end_at,role,"
                        "shift_id,staff_id,break_minutes,status,schedule_confirmation_id,"
                        "schedule_assignment_id) "
                        "VALUES (%s,%s,%s,NULL,%s,%s,%s,%s,%s,%s,'committed',%s,%s) "
                        "ON CONFLICT (tenant_id,store_id,shift_id) WHERE shift_id IS NOT NULL "
                        "DO NOTHING RETURNING id",
                        (
                            shift_id,
                            claim.tenant_id,
                            preparation["store_id"],
                            assignment.get("start_at"),
                            assignment.get("end_at"),
                            assignment.get("role"),
                            (
                                f"f03:{preparation['cycle_id']}:v{preparation['draft_version']}:"
                                f"{assignment_id}"
                                if previous is not None
                                else assignment_id
                            ),
                            assignment.get("staff_id"),
                            int(assignment.get("break_minutes") or 0),
                            confirmation_id,
                            assignment_id,
                        ),
                    )
                    if cur.fetchone() is None:
                        raise AggregatePermanentDispatchError(
                            "schedule assignment id already exists"
                        )
                cur.execute(
                    "UPDATE schedule_cycles SET status='confirmed',confirmed_version=%s,"
                    "updated_at=GREATEST(updated_at,now()) WHERE tenant_id=%s AND id=%s "
                    "AND current_draft_version=%s AND confirmed_version IS NOT DISTINCT FROM %s "
                    "AND status IN ('draft_ready','approval_required')",
                    (
                        preparation["draft_version"],
                        claim.tenant_id,
                        preparation["cycle_id"],
                        preparation["draft_version"],
                        previous["draft_version"] if previous is not None else None,
                    ),
                )
                if cur.rowcount != 1:
                    raise AggregatePermanentDispatchError("schedule confirmation CAS failed")
                return f"state:schedule_confirmations:{confirmation_id}"

    @staticmethod
    def _supersede_prior_shifts(
        cur: Any, claim: Any, preparation: dict[str, Any], previous: dict[str, Any]
    ) -> None:
        """Retire only exact F03-owned rows; preserve manual work and receipt history."""
        cur.execute(
            "SELECT assignments FROM schedule_draft_versions WHERE tenant_id=%s AND id=%s "
            "AND cycle_id=%s AND version=%s",
            (
                claim.tenant_id,
                previous["draft_id"],
                preparation["cycle_id"],
                previous["draft_version"],
            ),
        )
        draft = cur.fetchone()
        if draft is None:
            raise AggregatePermanentDispatchError("prior schedule draft is missing")
        cur.execute(
            "SELECT aggregate_steps FROM schedule_approval_preparations "
            "WHERE tenant_id=%s AND store_id=%s AND id=%s",
            (claim.tenant_id, preparation["store_id"], previous["preparation_id"]),
        )
        prior_preparation = cur.fetchone()
        if prior_preparation is None or not prior_preparation["aggregate_steps"]:
            raise AggregatePermanentDispatchError("prior schedule preparation is missing")
        prior_schema = prior_preparation["aggregate_steps"][0].get("tool_schema_hash")
        if prior_schema not in {SCHEDULE_COMMIT_SCHEMA, SCHEDULE_REVISION_SCHEMA}:
            raise AggregatePermanentDispatchError("prior schedule schema is unsupported")
        for assignment in sorted(draft["assignments"], key=lambda row: row["assignment_id"]):
            assignment_id = assignment["assignment_id"]
            physical_id = str(
                uuid5(
                    NAMESPACE_URL,
                    "store-os:f03-shift:"
                    f"{claim.tenant_id}:{preparation['cycle_id']}:"
                    f"{previous['draft_version']}:{assignment_id}",
                )
            )
            cur.execute(
                "SELECT * FROM shifts WHERE tenant_id=%s AND store_id=%s AND id=%s FOR UPDATE",
                (claim.tenant_id, preparation["store_id"], physical_id),
            )
            old = cur.fetchone()
            if (
                old is None
                or old["status"] != "committed"
                or old["shift_id"]
                != (
                    f"f03:{preparation['cycle_id']}:v{previous['draft_version']}:{assignment_id}"
                    if prior_schema == SCHEDULE_REVISION_SCHEMA
                    else assignment_id
                )
                or old["staff_id"] != assignment["staff_id"]
                or old["start_at"] != datetime.fromisoformat(assignment["start_at"])
                or old["end_at"] != datetime.fromisoformat(assignment["end_at"])
                or int(old["break_minutes"] or 0) != int(assignment["break_minutes"] or 0)
                or old["role"] != assignment.get("role")
                or (
                    old["schedule_confirmation_id"] is not None
                    and str(old["schedule_confirmation_id"]) != str(previous["id"])
                )
                or (
                    old["schedule_assignment_id"] is not None
                    and old["schedule_assignment_id"] != assignment_id
                )
            ):
                raise AggregatePermanentDispatchError("prior published schedule changed")
            cur.execute(
                "UPDATE shifts SET status='superseded' WHERE tenant_id=%s AND store_id=%s "
                "AND id=%s AND status='committed'",
                (claim.tenant_id, preparation["store_id"], physical_id),
            )
            if cur.rowcount != 1:
                raise AggregatePermanentDispatchError("prior published schedule CAS failed")

    @staticmethod
    def _confirmation_receipt(cur: Any, claim: Any, preparation: dict[str, Any]) -> str | None:
        cur.execute(
            "SELECT * FROM schedule_confirmations WHERE tenant_id=%s AND preparation_id=%s",
            (claim.tenant_id, preparation["id"]),
        )
        existing = cur.fetchone()
        if existing is None:
            return None
        if (
            str(existing["approval_request_id"]) != claim.approval_request_id
            or existing["aggregate_payload_hash"] != preparation["aggregate_payload_hash"]
        ):
            raise AggregatePermanentDispatchError("schedule confirmation replay changed authority")
        return f"state:schedule_confirmations:{existing['id']}"

    def notify(self, claim: Any, scope: Any) -> str:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                preparation, payload = self._load_payload(cur, claim)
                recipient_id = str(payload.get("recipient_id") or "")
                if (
                    payload.get("kind") != "schedule_staff_notification"
                    or claim.target_ref != f"staff:{recipient_id}"
                ):
                    raise AggregatePermanentDispatchError("schedule notification target changed")
                if payload.get("channel") != "app":
                    raise AggregatePermanentDispatchError(
                        "schedule external notification connector is not bound"
                    )
                if int(payload.get("expected_cost_krw") or 0) != 0:
                    raise AggregatePermanentDispatchError(
                        "in-app schedule notification cannot carry provider cost"
                    )
                cur.execute(
                    "SELECT id FROM schedule_confirmations WHERE tenant_id=%s "
                    "AND preparation_id=%s AND approval_request_id=%s",
                    (claim.tenant_id, preparation["id"], claim.approval_request_id),
                )
                if cur.fetchone() is None:
                    raise AggregatePermanentDispatchError(
                        "schedule notification requires a committed schedule"
                    )
                # The cycle lock shares the prefix held by new own reply/withdrawal
                # writers. A new queued notice must still match its exact frozen
                # draft and sources; durable prior receipts remain acknowledgements.
                cur.execute(
                    "SELECT * FROM notification_deliveries WHERE tenant_id=%s "
                    "AND idempotency_key=%s",
                    (claim.tenant_id, claim.idempotency_key),
                )
                old_delivery = cur.fetchone()
                if old_delivery is None:
                    cur.execute(
                        "SELECT current_draft_version,confirmed_version FROM schedule_cycles "
                        "WHERE tenant_id=%s AND store_id=%s AND id=%s FOR SHARE",
                        (claim.tenant_id, preparation["store_id"], preparation["cycle_id"]),
                    )
                    cycle = cur.fetchone()
                    watermark = current_schedule_input_watermark(
                        cur,
                        tenant_id=claim.tenant_id,
                        store_id=str(preparation["store_id"]),
                        cycle_id=str(preparation["cycle_id"]),
                    )
                    if (
                        cycle is None
                        or cycle["current_draft_version"] != preparation["draft_version"]
                        or cycle["confirmed_version"] != preparation["draft_version"]
                        or watermark != preparation["input_watermark"]
                    ):
                        raise AggregatePermanentDispatchError(
                            "schedule inputs changed before notification"
                        )
                delivery_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:f03-notification:{claim.tenant_id}:{claim.idempotency_key}",
                    )
                )
                cur.execute(
                    "INSERT INTO notification_deliveries(id,tenant_id,channel,template_id,"
                    "target_ref,idempotency_key,status) "
                    "VALUES (%s,%s,'app','schedule_confirmed:v1',%s,%s,'queued') "
                    "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING",
                    (
                        delivery_id,
                        claim.tenant_id,
                        recipient_id,
                        claim.idempotency_key,
                    ),
                )
                cur.execute(
                    "SELECT id,status,target_ref FROM notification_deliveries "
                    "WHERE tenant_id=%s AND idempotency_key=%s",
                    (claim.tenant_id, claim.idempotency_key),
                )
                delivery = cur.fetchone()
                if (
                    delivery is None
                    or delivery["target_ref"] != recipient_id
                    or delivery["status"] not in {"queued", "sent", "delivered"}
                ):
                    raise AggregatePermanentDispatchError(
                        "schedule notification replay changed binding"
                    )
                return f"state:notification_deliveries:{delivery['id']}:{delivery['status']}"

    @staticmethod
    def _run_id(cur: Any, claim: Any) -> str:
        cur.execute(
            "SELECT run_id FROM approval_requests WHERE tenant_id=%s AND id=%s",
            (claim.tenant_id, claim.approval_request_id),
        )
        row = cur.fetchone()
        if row is None:
            raise AggregatePermanentDispatchError("schedule approval run is unavailable")
        return str(row["run_id"])


def build_schedule_aggregate_registry(conn_factory: ConnFactory) -> AggregateSagaToolRegistry:
    handlers = _ScheduleAggregateHandlers(conn_factory)
    return AggregateSagaToolRegistry(
        (
            AggregateSagaToolSpec(
                SCHEDULE_COMMIT_TOOL,
                SCHEDULE_COMMIT_SCHEMA,
                "R3",
                handlers.commit,
                policy_tool_name="schedule_confirm",
            ),
            AggregateSagaToolSpec(
                SCHEDULE_COMMIT_TOOL,
                SCHEDULE_REVISION_SCHEMA,
                "R3",
                handlers.commit,
                policy_tool_name="schedule_confirm",
            ),
            AggregateSagaToolSpec(
                SCHEDULE_NOTIFY_TOOL,
                SCHEDULE_NOTIFY_SCHEMA,
                "R3",
                handlers.notify,
                policy_tool_name="schedule_confirm",
            ),
        )
    )


__all__ = [
    "PostgresSchedulePreparedDecisionResolver",
    "SCHEDULE_COMMIT_SCHEMA",
    "SCHEDULE_COMMIT_TOOL",
    "SCHEDULE_REVISION_SCHEMA",
    "SCHEDULE_NOTIFY_SCHEMA",
    "SCHEDULE_NOTIFY_TOOL",
    "ScheduleApprovalStale",
    "build_schedule_aggregate_registry",
    "cancel_schedule_queued_notifications",
    "current_schedule_input_watermark",
    "validate_schedule_approval_from_cursor",
]
