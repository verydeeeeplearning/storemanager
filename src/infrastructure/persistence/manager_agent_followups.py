"""Same-transaction authority, Case CAS, private notes and one tool mutation receipt."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from hashlib import sha256
from typing import TYPE_CHECKING, Any, cast
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.manager_agent_followup import (
    CONTACT_WAIT_REASON,
    ManagerAgentCaseToolReceipt,
    activate_manager_agent_check,
    complete_manager_agent_case,
    hold_manager_agent_case,
    manager_agent_accepted_assessment_only,
    plan_contact_wait_due,
    plan_manager_agent_next_check,
    prepare_manager_agent_assessment,
    record_manager_agent_result,
    require_manager_case_for_agent,
)
from src.domain.entities.manager_case import (
    CaseChange,
    CompletionEvidence,
    ManagerCase,
    reschedule_manager_case_recheck,
    transition_manager_case,
)
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intent_acceptance import ManagerAgentAcceptedIntentSnapshot
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.entities.wakeup_commitment import (
    CASE_AGENT_FOLLOWUP,
    MAX_WAKEUP_HORIZON,
    MIN_RECURRENCE_SECONDS,
    WakeupCommitment,
)
from src.domain.errors import (
    FollowupLoopStopped,
    FollowupScheduleRejected,
    InvalidValue,
    PermissionDenied,
)
from src.domain.interfaces.ports import ManagerRepositoryActor, RunContext, TenantScope
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.services.loop_limits import (
    FOLLOWUP_LOOP_LIMITS,
    FRAMEWORK_LIMIT_KINDS,
    FollowupRun,
    assess_followup_chain,
    followup_loop_call_id,
)
from src.domain.services.manager_workload_catalog import MANAGER_RESULT_FACTS
from src.domain.value_objects.manager import (
    CaseLifecycle,
    EffectCapability,
)
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.manager_agent_case_notes import PostgresManagerAgentCaseNotes
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
    _case_values,
    _decode_case,
)
from src.infrastructure.persistence.manager_contact_links import read_contact_authorities
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.manager_case_control import (
    PostgresManagerCaseControlCoordinator,
    _ref_ids,
)

_HANDOVER_REASONS = frozenset({"needs_human", "instruction_conflict", "source_stale"}) | (
    FRAMEWORK_LIMIT_KINDS
)
"""`handover` 도구와 사전 점검이 받는 이유 코드. 한도 이유는 `loop_limits` 의 목록을 따른다."""

_FOLLOWUP_HISTORY_ROWS = 600
"""후속 확인 고리 판정이 읽는 선택 행의 상한. 24시간 안의 이력만 읽고, 넘치면 최신 쪽부터 쓴다."""

if TYPE_CHECKING:
    from src.domain.interfaces.ports import (
        ManagerAgentCaseNotesPort,
        ManagerAgentCaseToolsPort,
        ManagerAgentHumanAttestationReaderPort,
    )
    from src.domain.interfaces.ports.manager_staff_contact import (
        ManagerContactFollowupSettlementPort,
    )
    from src.infrastructure.persistence.manager_agent_operational_sources import (
        PostgresManagerAgentOperationalSources,
    )
    from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources


def _json(value: Any) -> Any:
    if isinstance(value, Jsonb):
        return _json(value.obj)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, frozenset)):
        return [_json(item) for item in value]
    return value


def _digest(value: Any) -> str:
    return sha256(
        json.dumps(_json(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _result_case(row: Any) -> ManagerCase:
    values = dict(row["result_case"])
    for name in ("due_at", "next_check_at", "opened_at", "updated_at", "resolved_at"):
        if values.get(name):
            values[name] = datetime.fromisoformat(values[name])
    return _decode_case(values)


def _receipt(row: Any) -> ManagerAgentCaseToolReceipt:
    return ManagerAgentCaseToolReceipt(
        receipt_id=str(row["receipt_id"]),
        run_id=str(row["run_id"]),
        case_id=str(row["case_id"]),
        tool_call_id=row["tool_call_id"],
        action=row["action"],
        before_version=row["before_version"],
        after_version=row["after_version"],
        result_ref=row["result_ref"],
        terminal=row["terminal"],
        producer_run_version=row["producer_run_version"],
        producer_lease_owner=row["producer_lease_owner"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        arguments_sha256=row["args_sha256"],
        result_lifecycle=row["result_case"]["lifecycle"],
    )


class PostgresManagerAgentFollowups(PostgresManagerAgentCaseNotes):
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        operational_sources: PostgresManagerAgentOperationalSources,
        cases: PostgresManagerCaseRepository,
        ledger: PostgresWakeupLedger,
        work_sources: PostgresManagerWorkSources,
        retention_policy_ref: str,
        retention_seconds: int,
        attestations: ManagerAgentHumanAttestationReaderPort | None = None,
    ) -> None:
        if not retention_policy_ref.strip() or not 0 < retention_seconds <= 31_536_000:
            raise InvalidValue("manager followup records require explicit bounded retention")
        self._connect, self._sources = conn_factory, operational_sources
        self._cases, self._ledger, self._work = cases, ledger, work_sources
        self._retention_ref, self._retention_seconds = retention_policy_ref, retention_seconds
        self._attestations = attestations
        self._control = PostgresManagerCaseControlCoordinator(conn_factory, cases=cases)
        from src.infrastructure.persistence.manager_case_notifications import (
            PostgresManagerCaseNotifications,
        )

        self._notifications = PostgresManagerCaseNotifications(conn_factory)

    @contextmanager
    def _command(self, context: RunContext, case_id: str) -> Iterator[tuple[Any, Any, Any]]:
        access = self._sources.resolve_access(context)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if context.identity.store_id is None:
                    raise PermissionDenied("followup requires its actual store")
                require_store_in_scope(cur, access, context.identity.store_id)
                # A round run takes its parent before the child Case (stop uses the same order).
                self._sources.lock_round_parent_in_transaction(cur, access, context)
                self._cases.lock_in_transaction(
                    cur,
                    case_id,
                    GucTenantScope(access.tenant_id),
                    store_id=context.identity.store_id,
                )
                source = self._sources.validate_in_transaction(
                    cur, access, context, case_id=case_id
                )
                cur.execute(
                    "SELECT commitment_id FROM agent_wakeup_commitments WHERE tenant_id=%s "
                    "AND subject_kind='manager_case' AND subject_id=%s AND status='active' "
                    "ORDER BY commitment_id FOR UPDATE",
                    (access.tenant_id, case_id),
                )
                cur.fetchall()
                row = PostgresManagerAgentMessages._run(
                    cur, context.identity.run_id, access.tenant_id, lock=True
                )
                if row["runtime_identity"] != asdict(context.identity):
                    raise PermissionDenied("followup context differs from its actual service run")
                PostgresManagerAgentMessages._require_lease(cur, row, context)
                yield cur, access, source

    @staticmethod
    def _key(
        context: RunContext, action: str, case_id: str, call_id: str, arguments: Any
    ) -> tuple[str, str]:
        try:
            UUID(case_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("followup requires an actual Case UUID") from exc
        if not isinstance(call_id, str) or not 0 < len(call_id.strip()) <= 200:
            raise InvalidValue("followup requires the actual bounded runtime tool call identity")
        receipt_id = str(
            uuid5(
                NAMESPACE_URL,
                f"manager-agent-tool:{context.identity.tenant_id}:{context.identity.run_id}:{call_id}",
            )
        )
        return receipt_id, _digest({"action": action, "case_id": case_id, "arguments": arguments})

    @staticmethod
    def _existing(cur: Any, context: RunContext, call_id: str, args_hash: str) -> Any:
        cur.execute(
            "SELECT * FROM agent_manager_case_tool_receipts WHERE tenant_id=%s "
            "AND run_id=%s AND tool_call_id=%s",
            (context.identity.tenant_id, context.identity.run_id, call_id),
        )
        row = cur.fetchone()
        if row is not None and row["args_sha256"] != args_hash:
            raise ManagerContractConflict("same manager case tool call changed its arguments")
        return row

    def _stage(
        self,
        cur: Any,
        context: RunContext,
        access: ConversationAccess,
        source: Any,
        *,
        receipt_id: str,
        call_id: str,
        action: str,
        args_hash: str,
        before: ManagerCase,
        after: ManagerCase,
        result_ref: str,
        terminal: bool,
        now: datetime,
    ) -> None:
        expiry = min(
            now + timedelta(seconds=self._retention_seconds),
            source.operational_expires_at,
        )
        cur.execute(
            "INSERT INTO agent_manager_case_tool_receipts(tenant_id,receipt_id,run_id,tool_call_id,"
            "case_id,store_id,acting_for_actor_id,acting_for_role,before_version,after_version,action,"
            "args_sha256,result_ref,terminal,producer_run_version,producer_lease_owner,result_case,"
            "created_at,expires_at,retention_policy_ref) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
            "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                receipt_id,
                context.identity.run_id,
                call_id,
                before.case_id,
                before.store_id,
                access.actor_id,
                access.role,
                before.version,
                after.version,
                action,
                args_hash,
                result_ref,
                terminal,
                context.run_version,
                context.lease_owner,
                Jsonb(_json(_case_values(after))),
                now,
                expiry,
                self._retention_ref,
            ),
        )

    def _note(
        self,
        cur: Any,
        access: ConversationAccess,
        source: Any,
        receipt_id: str,
        kind: str,
        text: str,
        now: datetime,
        *,
        conflicting_instructions: bool = False,
        question_purpose: str = "facts",
    ) -> str:
        note_id = str(uuid5(UUID(receipt_id), kind))
        expiry = min(
            now + timedelta(seconds=self._retention_seconds),
            source.operational_expires_at,
        )
        cur.execute(
            "INSERT INTO agent_manager_case_notes(tenant_id,note_id,receipt_id,case_id,store_id,"
            "owner_actor_id,kind,body,content_sha256,created_at,expires_at,retention_policy_ref,"
            "conflicting_instructions,question_purpose) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                note_id,
                receipt_id,
                source.current_case.case_id,
                source.current_case.store_id,
                access.actor_id,
                kind,
                text,
                sha256(text.encode()).hexdigest(),
                now,
                expiry,
                self._retention_ref,
                conflicting_instructions,
                question_purpose,
            ),
        )
        return f"manager-agent-case-{kind}:{note_id}"

    @staticmethod
    def _audit(
        cur: Any,
        context: RunContext,
        receipt_id: str,
        action: str,
        result_ref: str,
        reason_code: str | None = None,
    ) -> None:
        detail = {"result_ref": result_ref}
        if reason_code is not None:
            # 한도 때문에 사람에게 넘긴 이유(P71 loop). 활동·감사 기록에서 이유를 읽는 자리다.
            detail["reason_code"] = reason_code
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (
                str(uuid5(UUID(receipt_id), "audit")),
                context.identity.tenant_id,
                context.identity.actor_id,
                f"manager.agent.{action}",
                receipt_id,
                json.dumps(detail),
            ),
        )

    def schedule_check(
        self, context: RunContext, case_id: str, due_at: datetime, tool_call_id: str
    ) -> WakeupCommitment:
        receipt_id, digest = self._key(
            context, "schedule_check", case_id, tool_call_id, {"due_at": due_at}
        )
        stopped: FollowupLoopStopped | None = None
        with self._command(context, case_id) as (cur, access, source):
            replay = self._existing(cur, context, tool_call_id, digest)
            if replay:
                commitment = self._ledger.get_in_transaction(
                    cur, access.tenant_id, replay["result_ref"].rsplit(":", 1)[-1]
                )
                if commitment is None:
                    raise ManagerContractConflict("registered commitment is missing")
                return commitment
            now = db_now(cur)
            if due_at.tzinfo is None or due_at.utcoffset() is None:
                raise InvalidValue("manager next check must use timezone-aware timestamps")
            earliest = now + timedelta(seconds=MIN_RECURRENCE_SECONDS)
            if due_at >= source.operational_expires_at:
                raise FollowupScheduleRejected(
                    "next check is outside current operational retention",
                    reason_code="outside_operational_retention",
                    earliest_due_at=earliest,
                    retention_expires_at=source.operational_expires_at,
                )
            if not earliest <= due_at <= now + MAX_WAKEUP_HORIZON:
                raise FollowupScheduleRejected(
                    "manager next check must be between 300 seconds and 366 days ahead",
                    reason_code="outside_operational_window",
                    earliest_due_at=earliest,
                    retention_expires_at=source.operational_expires_at,
                )
            case = source.current_case
            if (
                case.feature_id == "F07"
                and case.effect_capability is EffectCapability.INTERNAL_WRITE
                and case.lifecycle is not CaseLifecycle.MONITORING
                and self._inventory_effect_recorded(cur, context, case)
                and not self._inventory_wait_recorded(cur, context, case)
            ):
                raise FollowupScheduleRejected(
                    "record the current inventory result before scheduling its check",
                    reason_code="current_result_required",
                    earliest_due_at=earliest,
                    retention_expires_at=source.operational_expires_at,
                )
            loop_reason = self._followup_loop_reason(
                cur, context, access, source.current_case.case_id, now
            )
            if loop_reason is None:
                return self._schedule_in_transaction(
                    cur,
                    context,
                    access,
                    source,
                    due_at=due_at,
                    tool_call_id=tool_call_id,
                    receipt_id=receipt_id,
                    digest=digest,
                    now=now,
                )
            # 진척 없이 스스로를 다시 예약하는 고리다.
            # 예약 대신 사람 인계를 같은 트랜잭션에서 확정한다.
            handover_call = followup_loop_call_id(
                loop_reason, _digest({"tool_call_id": tool_call_id})
            )
            handover_id, handover_digest = self._key(
                context, "handover", case_id, handover_call, {"reason_code": loop_reason}
            )
            held = self._hold_in_transaction(
                cur,
                context,
                access,
                source,
                receipt_id=handover_id,
                digest=handover_digest,
                call_id=handover_call,
                action="handover",
                reason_code=loop_reason,
            )
            stopped = FollowupLoopStopped(loop_reason, held.version)
        # 트랜잭션이 커밋된 뒤에 알린다. 예외 안에서 던지면 인계가 롤백된다.
        raise stopped

    def settle_followup_for_pending_contact(
        self,
        context: RunContext,
        case_id: str,
        *,
        wait_until: datetime,
        tool_call_id: str,
    ) -> WakeupCommitment | None:
        """연락 준비를 마친 run 이 처리해야 하는 예약 확인 약속을 승인 대기 약속으로 대체한다.

        약속을 처리하지 않고 끝난 예약 확인 run 은 다음 due pass 에서 `run_ended_unapplied` 로
        닫히고 업무가 사람에게 넘어가며, 그 인계가 방금 만든 승인 요청을 취소한다. 연락 준비 도구가
        `schedule_check` 와 같은 방식(비종결 영수증, 업무 다음 확인 시각, 원장 supersede)으로 약속을
        처리하면 모델이 마무리 도구를 부르지 않아도 승인 요청이 유지된다.

        이 run 이 연결된 active 약속이 없거나(원천 수신으로 열린 run 등) 예약할 수 있는 시각이
        없으면 아무것도 바꾸지 않고 None 을 돌려준다. 같은 호출의 재실행은 같은 약속을 돌려준다.
        """
        settle_call = f"staff-contact-wait:{sha256(tool_call_id.encode()).hexdigest()[:32]}"
        receipt_id, digest = self._key(
            context,
            "schedule_check",
            case_id,
            settle_call,
            {"reason_code": CONTACT_WAIT_REASON, "wait_until": wait_until},
        )
        with self._command(context, case_id) as (cur, access, source):
            replay = self._existing(cur, context, settle_call, digest)
            if replay:
                return self._ledger.get_in_transaction(
                    cur, access.tenant_id, replay["result_ref"].rsplit(":", 1)[-1]
                )
            case = source.current_case
            if case.lifecycle is not CaseLifecycle.MONITORING or source.accepted_snapshot is None:
                return None
            cur.execute(
                "SELECT c.commitment_id FROM agent_wakeup_commitments c "
                "JOIN agent_wakeup_claims k ON k.tenant_id=c.tenant_id "
                "AND k.commitment_id=c.commitment_id "
                "WHERE c.tenant_id=%s AND c.subject_kind='manager_case' AND c.subject_id=%s "
                "AND c.purpose=%s AND c.status='active' AND k.status='linked' AND k.run_id=%s",
                (access.tenant_id, case_id, CASE_AGENT_FOLLOWUP, context.identity.run_id),
            )
            if cur.fetchone() is None:
                return None
            now = db_now(cur)
            due_at = plan_contact_wait_due(
                wait_until=wait_until,
                now=now,
                retained_until=source.accepted_snapshot.expires_at,
            )
            if due_at is None:
                return None
            return self._schedule_in_transaction(
                cur,
                context,
                access,
                source,
                due_at=due_at,
                tool_call_id=settle_call,
                receipt_id=receipt_id,
                digest=digest,
                now=now,
                reason_code=CONTACT_WAIT_REASON,
            )

    def _followup_loop_reason(
        self, cur: Any, context: RunContext, access: Any, case_id: str, now: datetime
    ) -> str | None:
        """같은 Case 의 후속 확인이 진척 없이 이어지는지 판정한다(기준은 `loop_limits`)."""
        limits = FOLLOWUP_LOOP_LIMITS
        since = now - limits.window
        cur.execute(
            "SELECT run_id::text AS run_id,tool_name,signature_hash,created_at "
            "FROM agent_manager_action_choices WHERE tenant_id=%s AND case_id=%s "
            "AND NOT handed_over AND created_at>%s ORDER BY sequence DESC LIMIT %s",
            (access.tenant_id, case_id, since, _FOLLOWUP_HISTORY_ROWS),
        )
        grouped: dict[str, list[Any]] = {}
        for row in reversed(cur.fetchall()):
            grouped.setdefault(row["run_id"], []).append(row)
        runs = {
            run_id: FollowupRun(
                run_id=run_id,
                started_at=min(row["created_at"] for row in rows),
                fingerprint=tuple(row["signature_hash"] for row in rows),
                scheduled=any(row["tool_name"] == "schedule_check" for row in rows),
            )
            for run_id, rows in grouped.items()
        }
        own = context.identity.run_id
        current = runs.pop(own, FollowupRun(own, now, (), True))
        cur.execute(
            "SELECT count(*) AS n FROM agent_manager_case_tool_receipts WHERE tenant_id=%s "
            "AND case_id=%s AND action='schedule_check' AND created_at>%s",
            (access.tenant_id, case_id, since),
        )
        return assess_followup_chain(
            list(runs.values()),
            current,
            scheduled_checks_in_window=int(cur.fetchone()["n"]),
            now=now,
            limits=limits,
        )

    def _schedule_in_transaction(
        self,
        cur: Any,
        context: RunContext,
        access: Any,
        source: Any,
        *,
        due_at: datetime,
        tool_call_id: str,
        receipt_id: str,
        digest: str,
        now: datetime,
        reason_code: str = "agent_next_check",
    ) -> WakeupCommitment:
        case = source.current_case
        change = plan_manager_agent_next_check(
            case=case,
            tenant_id=access.tenant_id,
            store_id=cast(str, case.store_id),
            due_at=due_at,
            now=now,
            run_ref=f"manager-run:{context.identity.run_id}",
            evidence_ref=f"manager-agent-tool:{receipt_id}",
            event_id=receipt_id,
            idempotency_key=f"manager-agent-tool:{receipt_id}",
            internal_inventory_result_recorded=self._inventory_wait_recorded(cur, context, case),
        )
        commitment_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:wakeup:{access.tenant_id}:manager-agent-tool:{receipt_id}",
            )
        )
        result_ref = f"wakeup:{commitment_id}"
        self._stage(
            cur,
            context,
            access,
            source,
            receipt_id=receipt_id,
            call_id=tool_call_id,
            action="schedule_check",
            args_hash=digest,
            before=case,
            after=change.case,
            result_ref=result_ref,
            terminal=False,
            now=now,
        )
        case = self._cases.compare_and_set_in_transaction(
            cur, change, case.version, GucTenantScope(access.tenant_id), store_id=case.store_id
        )
        commitment = self._ledger._schedule_case(
            cur,
            case,
            purpose=CASE_AGENT_FOLLOWUP,
            due_at=due_at,
            source_ref=f"manager-agent-tool:{receipt_id}",
            reason_code=reason_code,
            created_by=access.actor_id,
            now=now,
        )
        self._audit(cur, context, receipt_id, "schedule_check", result_ref)
        return commitment

    @staticmethod
    def _inventory_effect_recorded(cur: Any, context: RunContext, case: ManagerCase) -> bool:
        return bool(
            cur.execute(
                "SELECT 1 FROM (SELECT tenant_id,store_id,case_id,created_by_run_id,"
                "authority_basis FROM inventory_supply_apportionments UNION ALL "
                "SELECT tenant_id,store_id,case_id,created_by_run_id,authority_basis "
                "FROM inventory_pending_reallocations) inventory "
                "WHERE tenant_id=%s AND store_id=%s AND case_id=%s AND created_by_run_id=%s "
                "AND authority_basis='standing_delegation' LIMIT 1",
                (case.tenant_id, case.store_id, case.case_id, context.identity.run_id),
            ).fetchone()
        )

    @staticmethod
    def _inventory_wait_recorded(cur: Any, context: RunContext, case: ManagerCase) -> bool:
        if case.feature_id != "F07" or case.lifecycle is not CaseLifecycle.EXECUTING:
            return False
        return bool(
            cur.execute(
                "SELECT 1 FROM agent_manager_case_tool_receipts r WHERE r.tenant_id=%s "
                "AND r.case_id=%s AND r.run_id=%s AND r.action='record_result' AND EXISTS("
                "SELECT 1 FROM (SELECT tenant_id,case_id,created_by_run_id,authority_basis "
                "FROM inventory_supply_apportionments UNION ALL "
                "SELECT tenant_id,case_id,created_by_run_id,authority_basis "
                "FROM inventory_pending_reallocations) effect WHERE effect.tenant_id=r.tenant_id "
                "AND effect.case_id=r.case_id AND effect.created_by_run_id=r.run_id "
                "AND effect.authority_basis='standing_delegation') LIMIT 1",
                (case.tenant_id, case.case_id, context.identity.run_id),
            ).fetchone()
        )

    def record_result(
        self, context: RunContext, case_id: str, summary: str, tool_call_id: str
    ) -> ManagerCase:
        receipt_id, digest = self._key(
            context, "record_result", case_id, tool_call_id, {"summary": summary}
        )
        summary = normalize_summary_body(mask_identity_in_model_text(summary))
        with self._command(context, case_id) as (cur, access, source):
            replay = self._existing(cur, context, tool_call_id, digest)
            if replay:
                return _result_case(replay)
            now, before = db_now(cur), source.current_case
            steps = prepare_manager_agent_assessment(
                case=before,
                tenant_id=access.tenant_id,
                store_id=cast(str, before.store_id),
                receipt_id=receipt_id,
                actor_ref=context.identity.actor_id,
                now=now,
                accepted_assessment_only=manager_agent_accepted_assessment_only(
                    before, source.accepted_snapshot
                ),
                internal_inventory_write_recorded=self._inventory_effect_recorded(
                    cur, context, before
                )
                if before.feature_id == "F07"
                else False,
            )
            case = steps[-1].case if steps else before
            result_ref = f"manager-agent-case-result:{uuid5(UUID(receipt_id), 'result')}"
            change = record_manager_agent_result(
                case=case,
                tenant_id=access.tenant_id,
                store_id=cast(str, case.store_id),
                event_id=receipt_id,
                idempotency_key=f"manager-agent-tool:{receipt_id}",
                actor_ref=context.identity.actor_id,
                result_ref=result_ref,
                run_ref=f"manager-run:{context.identity.run_id}",
                now=now,
            )
            self._stage(
                cur,
                context,
                access,
                source,
                receipt_id=receipt_id,
                call_id=tool_call_id,
                action="record_result",
                args_hash=digest,
                before=before,
                after=change.case,
                result_ref=result_ref,
                terminal=False,
                now=now,
            )
            self._note(cur, access, source, receipt_id, "result", summary, now)
            current = before
            for step in steps:
                current = self._cases.compare_and_set_in_transaction(
                    cur,
                    step,
                    current.version,
                    GucTenantScope(access.tenant_id),
                    store_id=current.store_id,
                )
            result = self._cases.compare_and_set_in_transaction(
                cur, change, case.version, GucTenantScope(access.tenant_id), store_id=case.store_id
            )
            self._audit(cur, context, receipt_id, "record_result", result_ref)
            return result

    def complete_case(self, context: RunContext, case_id: str, tool_call_id: str) -> ManagerCase:
        receipt_id, digest = self._key(context, "complete_case", case_id, tool_call_id, {})
        with self._command(context, case_id) as (cur, access, source):
            replay = self._existing(cur, context, tool_call_id, digest)
            if replay:
                return _result_case(replay)
            case, now = source.current_case, db_now(cur)
            change = self._completion_change_in_transaction(
                cur, context, access, source, receipt_id=receipt_id, now=now
            )
            result_ref = f"manager-agent-completion:{receipt_id}"
            self._stage(
                cur,
                context,
                access,
                source,
                receipt_id=receipt_id,
                call_id=tool_call_id,
                action="complete_case",
                args_hash=digest,
                before=case,
                after=change.case,
                result_ref=result_ref,
                terminal=True,
                now=now,
            )
            result = self._cases.compare_and_set_in_transaction(
                cur, change, case.version, GucTenantScope(access.tenant_id), store_id=case.store_id
            )
            self._audit(cur, context, receipt_id, "complete_case", result_ref)
            return result

    def _completion_change_in_transaction(
        self,
        cur: Any,
        context: RunContext,
        access: Any,
        source: Any,
        *,
        receipt_id: str,
        now: datetime,
    ) -> CaseChange:
        from src.domain.entities.manager_agent_attestation import manager_completion_contract_hash

        case_id = source.current_case.case_id
        snapshot = source.accepted_snapshot
        if snapshot is None:
            if source.feature_id != "F07" or source.derived is None:
                raise PermissionDenied("case has no signed accepted completion contract")
            from src.infrastructure.persistence.manager_inventory_goals import (
                verify_derived_inventory_goal,
            )

            contract, evidence, inventory_refs = verify_derived_inventory_goal(
                cur,
                tenant_id=access.tenant_id,
                store_id=source.current_case.store_id,
                case_id=case_id,
                actor_id=access.actor_id,
            )
            return complete_manager_agent_case(
                case=source.current_case,
                tenant_id=access.tenant_id,
                store_id=source.current_case.store_id,
                contract=contract,
                evidence=evidence,
                evidence_refs=inventory_refs,
                run_ref=f"manager-run:{context.identity.run_id}",
                event_id=receipt_id,
                idempotency_key=f"manager-agent-tool:{receipt_id}",
                actor_ref=context.identity.actor_id,
                now=now,
            )
        case = source.current_case
        if source.feature_id == "F07" and source.inventory_objective is not None:
            from src.infrastructure.persistence.demand_ledger import LedgerWriter
            from src.infrastructure.persistence.manager_inventory_goals import (
                verify_accepted_inventory_goal,
            )

            inventory_evidence, accepted_inventory_refs = verify_accepted_inventory_goal(
                cur,
                LedgerWriter(access.tenant_id, str(case.store_id), access.actor_id),
                source.inventory_objective,
                snapshot.snapshot_id,
            )
            return complete_manager_agent_case(
                case=case,
                tenant_id=access.tenant_id,
                store_id=str(case.store_id),
                contract=snapshot.reviewed_payload.completion_contract,
                evidence=inventory_evidence,
                evidence_refs=accepted_inventory_refs,
                run_ref=f"manager-run:{context.identity.run_id}",
                event_id=receipt_id,
                idempotency_key=f"manager-agent-tool:{receipt_id}",
                actor_ref=context.identity.actor_id,
                now=now,
            )
        identity = replace(
            context.identity,
            actor_id=access.actor_id,
            actor_role=access.role,
            auth_type="on_behalf_of",
            caller_actor_id=access.actor_id,
            authority_context={
                **context.identity.authority_context,
                "manager_feature_id": source.feature_id,
                **(
                    {"manager_business_date": source.business_date.isoformat()}
                    if source.business_date
                    else {}
                ),
            },
        )
        projection = self._work.read_from_cursor(
            cur, identity, cast(TenantScope, GucTenantScope(access.tenant_id))
        )
        complete = projection["coverage"] == "complete" and not projection["missing_inputs"]
        refs: tuple[str, ...] = (f"manager-agent-observation:{_digest(projection)}",)
        attestation = (
            None
            if self._attestations is None
            else self._attestations.read_in_transaction(
                cur,
                tenant_id=access.tenant_id,
                store_id=cast(str, case.store_id),
                case_id=case_id,
                accepted_snapshot_id=snapshot.snapshot_id,
                contract_hash=manager_completion_contract_hash(snapshot),
                now=now,
            )
        )
        if attestation is not None and (
            not attestation.confirmed
            or attestation.tenant_id != access.tenant_id
            or attestation.store_id != case.store_id
            or attestation.actor_id != snapshot.accepted_by
            or attestation.case_version != case.version
            or attestation.case_id != case_id
            or attestation.accepted_snapshot_id != snapshot.snapshot_id
            or attestation.contract_hash != manager_completion_contract_hash(snapshot)
            or not attestation.recorded_at <= now < attestation.expires_at
        ):
            raise PermissionDenied("human completion confirmation is not current and exact")
        if attestation:
            refs += (attestation.evidence_ref,)
        evidence = CompletionEvidence(
            facts=frozenset({MANAGER_RESULT_FACTS[source.feature_id]}) if complete else frozenset(),
            human_attestation_ref=attestation.evidence_ref if attestation else None,
        )
        contract = snapshot.reviewed_payload.completion_contract
        if source.round is not None and contract.human_attestation_required:
            # A round child is complete once its source fact is current: no per-round owner
            # confirmation, and its Case cannot carry one (the confirmation binds the origin).
            contract = replace(contract, human_attestation_required=False)
        return complete_manager_agent_case(
            case=case,
            tenant_id=access.tenant_id,
            store_id=cast(str, case.store_id),
            contract=contract,
            evidence=evidence,
            evidence_refs=refs,
            run_ref=f"manager-run:{context.identity.run_id}",
            event_id=receipt_id,
            idempotency_key=f"manager-agent-tool:{receipt_id}",
            actor_ref=context.identity.actor_id,
            now=now,
        )

    def ask_owner(
        self,
        context: RunContext,
        case_id: str,
        question: str,
        tool_call_id: str,
        *,
        conflicting_instructions: bool = False,
        question_purpose: str = "facts",
        artifact_ref: str | None = None,
        expected_interaction_version: int | None = None,
    ) -> ManagerCase:
        if (
            question_purpose not in {"facts", "feedback"}
            or (
                question_purpose == "facts"
                and (artifact_ref is not None or expected_interaction_version is not None)
            )
            or (question_purpose == "feedback" and conflicting_instructions)
        ):
            raise InvalidValue("facts, conflicting instructions and optional feedback are distinct")
        return self._hold(
            context,
            case_id,
            tool_call_id,
            action="ask_owner",
            arguments={
                "question": question,
                "conflicting_instructions": conflicting_instructions,
                **(
                    {
                        "question_purpose": "feedback",
                        "artifact_ref": artifact_ref,
                        "expected_interaction_version": expected_interaction_version,
                    }
                    if question_purpose == "feedback"
                    else {}
                ),
            },
            text=normalize_summary_body(mask_identity_in_model_text(question)),
            conflicting_instructions=conflicting_instructions,
            feedback_artifact_ref=artifact_ref if question_purpose == "feedback" else None,
            expected_interaction_version=expected_interaction_version,
        )

    def handover(
        self, context: RunContext, case_id: str, reason_code: str, tool_call_id: str
    ) -> ManagerCase:
        if reason_code not in _HANDOVER_REASONS:
            raise InvalidValue("unsupported manager handover reason")
        return self._hold(
            context,
            case_id,
            tool_call_id,
            action="handover",
            arguments={"reason_code": reason_code},
        )

    @staticmethod
    def _feedback_has_pending_effects(cur: Any, case: ManagerCase, current_run_id: str) -> bool:
        contacts = read_contact_authorities(cur, case)
        approvals = sorted(
            set(_ref_ids(case.approval_refs, "approval")) | set(contacts.approval_ids)
        )
        if approvals:
            cur.execute(
                "SELECT status FROM approval_requests WHERE tenant_id=%s AND id=ANY(%s::uuid[])",
                (case.tenant_id, approvals),
            )
            rows = cur.fetchall()
            if len(rows) != len(approvals) or any(row["status"] == "pending" for row in rows):
                return True
        outbox = sorted(set(_ref_ids(case.outbox_refs, "outbox")) | set(contacts.outbox_ids))
        if outbox:
            cur.execute(
                "SELECT status FROM outbox WHERE tenant_id=%s AND id=ANY(%s::uuid[])",
                (case.tenant_id, outbox),
            )
            rows = cur.fetchall()
            terminal = {"dispatched", "cancelled", "dead_letter", "expired_unexecuted"}
            if len(rows) != len(outbox) or any(row["status"] not in terminal for row in rows):
                return True
        runs = sorted(
            (set(_ref_ids(case.run_refs, "run")) | set(contacts.run_ids)) - {current_run_id}
        )
        if runs:
            cur.execute(
                "SELECT status FROM graph_runs WHERE tenant_id=%s AND run_id=ANY(%s::uuid[])",
                (case.tenant_id, runs),
            )
            rows = cur.fetchall()
            if len(rows) != len(runs) or any(
                row["status"] not in {state.value for state in TERMINAL_STATES} for row in rows
            ):
                return True
        return False

    def _hold(
        self,
        context: RunContext,
        case_id: str,
        call_id: str,
        *,
        action: str,
        arguments: dict[str, Any],
        text: str | None = None,
        conflicting_instructions: bool = False,
        feedback_artifact_ref: str | None = None,
        expected_interaction_version: int | None = None,
    ) -> ManagerCase:
        receipt_id, digest = self._key(context, action, case_id, call_id, arguments)
        with self._command(context, case_id) as (cur, access, source):
            replay = self._existing(cur, context, call_id, digest)
            if replay:
                return _result_case(replay)
            interaction = None
            artifact_expiry = None
            if arguments.get("question_purpose") == "feedback":
                if self._feedback_has_pending_effects(
                    cur, source.current_case, context.identity.run_id
                ):
                    raise InvalidValue("optional feedback cannot interrupt pending approved work")
                from src.infrastructure.persistence.manager_interaction import (
                    PostgresManagerInteraction,
                )

                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"manager-interaction:{access.tenant_id}:{case_id}",),
                )
                interaction = PostgresManagerInteraction._get(
                    cur, access, source.current_case.store_id, case_id
                )
                if (
                    interaction is None
                    or not feedback_artifact_ref
                    or expected_interaction_version is None
                ):
                    raise InvalidValue(
                        "feedback requires this Task's selected mode and current artifact"
                    )
                cur.execute(
                    "SELECT LEAST(n.expires_at,t.expires_at) AS expires_at "
                    "FROM agent_manager_case_notes n JOIN agent_manager_case_tool_receipts t "
                    "ON t.tenant_id=n.tenant_id AND t.receipt_id=n.receipt_id "
                    "WHERE n.tenant_id=%s AND n.case_id=%s AND n.store_id=%s "
                    "AND n.owner_actor_id=%s AND n.kind='result' "
                    "AND t.result_ref=%s AND t.after_version=%s AND n.expires_at>clock_timestamp()",
                    (
                        access.tenant_id,
                        case_id,
                        source.current_case.store_id,
                        access.actor_id,
                        feedback_artifact_ref,
                        source.current_case.version,
                    ),
                )
                artifact = cur.fetchone()
                if (
                    artifact is None
                    or feedback_artifact_ref not in source.current_case.evidence_refs
                ):
                    raise InvalidValue("feedback artifact is not the current retained Case result")
                artifact_expiry = artifact["expires_at"]
            result = self._hold_in_transaction(
                cur,
                context,
                access,
                source,
                receipt_id=receipt_id,
                digest=digest,
                call_id=call_id,
                action=action,
                text=text,
                conflicting_instructions=conflicting_instructions,
                question_purpose=arguments.get("question_purpose", "facts"),
                feedback_artifact_ref=feedback_artifact_ref if interaction is not None else None,
                feedback_interaction_version=interaction.version + 1
                if interaction is not None
                else None,
            )
            if interaction is not None:
                from src.domain.entities.manager_task_feedback import TaskFeedbackBinding
                from src.infrastructure.persistence.manager_interaction import (
                    INTERACTION_NAMESPACE,
                    _put,
                    interaction_payload,
                )
                from src.infrastructure.persistence.manager_task_feedback import (
                    save_feedback_binding,
                )

                note_id = str(uuid5(UUID(receipt_id), "question"))
                interaction = interaction.request_feedback(
                    cast(str, feedback_artifact_ref),
                    note_id=note_id,
                    case_version=result.version,
                    expected_version=cast(int, expected_interaction_version),
                    now=result.updated_at,
                )
                cur.execute(
                    "SELECT expires_at FROM agent_manager_case_notes "
                    "WHERE tenant_id=%s AND note_id=%s",
                    (access.tenant_id, note_id),
                )
                note_expiry = cur.fetchone()["expires_at"]
                _put(
                    cur,
                    access.tenant_id,
                    [INTERACTION_NAMESPACE, access.actor_id],
                    case_id,
                    interaction_payload(interaction),
                )
                save_feedback_binding(
                    cur,
                    TaskFeedbackBinding(
                        access.tenant_id,
                        access.actor_id,
                        source.current_case.store_id,
                        case_id,
                        note_id,
                        cast(str, interaction.feedback_artifact_ref),
                        interaction.version,
                        min(
                            interaction.expires_at,
                            source.operational_expires_at,
                            note_expiry,
                            cast(datetime, artifact_expiry),
                        ),
                    ),
                )
            return result

    def _hold_in_transaction(
        self,
        cur: Any,
        context: RunContext,
        access: Any,
        source: Any,
        *,
        receipt_id: str,
        digest: str,
        call_id: str,
        action: str,
        text: str | None = None,
        conflicting_instructions: bool = False,
        reason_code: str | None = None,
        question_purpose: str = "facts",
        feedback_artifact_ref: str | None = None,
        feedback_interaction_version: int | None = None,
    ) -> ManagerCase:
        before, case, now = source.current_case, source.current_case, db_now(cur)
        intermediate = None
        if case.lifecycle is CaseLifecycle.DETECTED:
            intermediate = transition_manager_case(
                case=case,
                expected_tenant_id=access.tenant_id,
                expected_store_id=case.store_id,
                target=CaseLifecycle.ASSESSING,
                event_id=str(uuid5(UUID(receipt_id), "assessment")),
                idempotency_key=f"manager-agent-tool:{receipt_id}:assessment",
                actor_type="platform_service_account",
                actor_ref=context.identity.actor_id,
                occurred_at=now,
            )
            case = intermediate.case
        result_ref = (
            f"manager-agent-case-question:{uuid5(UUID(receipt_id), 'question')}"
            if text
            else f"manager-agent-handover:{receipt_id}"
        )
        change = hold_manager_agent_case(
            case=case,
            tenant_id=access.tenant_id,
            store_id=cast(str, case.store_id),
            event_id=receipt_id,
            idempotency_key=f"manager-agent-tool:{receipt_id}",
            actor_ref=context.identity.actor_id,
            evidence_ref=result_ref,
            run_ref=f"manager-run:{context.identity.run_id}",
            now=now,
            question=text is not None,
            feedback_artifact_ref=feedback_artifact_ref,
            feedback_interaction_version=feedback_interaction_version,
        )
        self._stage(
            cur,
            context,
            access,
            source,
            receipt_id=receipt_id,
            call_id=call_id,
            action=action,
            args_hash=digest,
            before=before,
            after=change.case,
            result_ref=result_ref,
            terminal=True,
            now=now,
        )
        if text:
            self._note(
                cur,
                access,
                source,
                receipt_id,
                "question",
                text,
                now,
                conflicting_instructions=conflicting_instructions,
                question_purpose=question_purpose,
            )
        self._notifications.publish_in_transaction(
            cur, context, access, source, receipt_id=receipt_id
        )
        contact = read_contact_authorities(cur, before)
        self._control._cancel_pending_approvals(
            cur, before, GucTenantScope(access.tenant_id), now, linked_ids=contact.approval_ids
        )
        self._control._stop_runs(
            cur,
            before,
            GucTenantScope(access.tenant_id),
            "takeover",
            context.identity.actor_id,
            now,
            linked_ids=tuple(sorted(set(contact.run_ids) | {context.identity.run_id})),
        )
        self._control._cancel_outbox(
            cur, before, GucTenantScope(access.tenant_id), now, linked_ids=contact.outbox_ids
        )
        if intermediate:
            self._cases.compare_and_set_in_transaction(
                cur,
                intermediate,
                before.version,
                GucTenantScope(access.tenant_id),
                store_id=before.store_id,
            )
        result = self._cases.compare_and_set_in_transaction(
            cur, change, case.version, GucTenantScope(access.tenant_id), store_id=case.store_id
        )
        self._audit(cur, context, receipt_id, action, result_ref, reason_code)
        return result

    def handover_after_limit(self, context: RunContext, reason_code: str) -> ManagerCase | None:
        if reason_code not in FRAMEWORK_LIMIT_KINDS:
            raise InvalidValue("unknown manager framework limit")
        case_id = context.identity.authority_context.get("manager_case_id")
        if case_id is None:
            return None
        return self.handover(context, str(case_id), reason_code, f"framework-limit:{reason_code}")

    def preflight_action_in_transaction(
        self,
        cur: Any,
        context: RunContext,
        access: Any,
        source: Any,
        *,
        tool_name: str,
        arguments: Any,
        witness_id: str,
    ) -> dict[str, Any]:
        """No writes: reuse actual business readers and mutation preconditions."""
        from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES

        case, now = source.current_case, db_now(cur)
        day = source.business_date
        feature = source.feature_id
        routes = {
            tool: route.feature_id
            for route in MANAGER_WORKLOAD_ROUTES.values()
            for tool in (route.context_tool, route.compute_tool)
            if tool
        }
        if tool_name in routes:
            feature = routes[tool_name]
            requested = arguments.get("business_date")
            if requested is not None:
                try:
                    day = date.fromisoformat(requested)
                except (ValueError, TypeError) as exc:
                    raise InvalidValue("business choice date must be canonical YYYY-MM-DD") from exc
                if day.isoformat() != requested:
                    raise InvalidValue("business choice date must be canonical YYYY-MM-DD")
        elif tool_name == "schedule_check":
            try:
                due = datetime.fromisoformat(arguments["due_at"])
            except (ValueError, TypeError) as exc:
                raise InvalidValue("business choice due must be an aware ISO timestamp") from exc
            if due.tzinfo is None or due.utcoffset() is None:
                raise InvalidValue("business choice due must be an aware ISO timestamp")
            if due >= source.operational_expires_at:
                raise InvalidValue("next check is outside current operational retention")
            plan_manager_agent_next_check(
                case=case,
                tenant_id=access.tenant_id,
                store_id=case.store_id,
                due_at=due,
                now=now,
                run_ref=f"manager-run:{context.identity.run_id}",
                evidence_ref=f"manager-action-choice:{witness_id}",
                event_id=witness_id,
                idempotency_key=f"manager-action-choice:{witness_id}",
                internal_inventory_result_recorded=self._inventory_wait_recorded(
                    cur, context, case
                ),
            )
        elif tool_name == "complete_case":
            self._completion_change_in_transaction(
                cur, context, access, source, receipt_id=witness_id, now=now
            )
        elif tool_name == "record_result":
            text = normalize_summary_body(mask_identity_in_model_text(arguments["summary"]))
            if not text.strip() or len(text.encode()) > 8000:
                raise InvalidValue("business result must be bounded nonempty text")
            steps = prepare_manager_agent_assessment(
                case=case,
                tenant_id=access.tenant_id,
                store_id=case.store_id,
                receipt_id=witness_id,
                actor_ref=context.identity.actor_id,
                now=now,
                accepted_assessment_only=manager_agent_accepted_assessment_only(
                    case, source.accepted_snapshot
                ),
            )
            record_manager_agent_result(
                case=steps[-1].case if steps else case,
                tenant_id=access.tenant_id,
                store_id=case.store_id,
                event_id=witness_id,
                idempotency_key=f"manager-action-choice:{witness_id}",
                actor_ref=context.identity.actor_id,
                result_ref=f"manager-action-choice:{witness_id}",
                run_ref=f"manager-run:{context.identity.run_id}",
                now=now,
            )
        elif tool_name == "ask_owner":
            text = normalize_summary_body(mask_identity_in_model_text(arguments["question"]))
            if not text.strip() or len(text.encode()) > 8000:
                raise InvalidValue("business question must be bounded nonempty text")
        elif tool_name == "handover":
            if arguments["reason_code"] not in _HANDOVER_REASONS:
                raise InvalidValue("unsupported business handover reason")
        else:
            raise PermissionDenied("tool is outside canonical business choices")
        authority = {**context.identity.authority_context, "manager_feature_id": feature}
        authority.pop("manager_business_date", None)
        if day is not None:
            authority["manager_business_date"] = day.isoformat()
        if tool_name == "manager_inventory_context":
            authority.update(
                {
                    f"manager_inventory_{key}": arguments[key]
                    for key in (
                        "sku",
                        "after_sku",
                        "expected_state_ref",
                        "view",
                        "demand_id",
                        "after_demand_id",
                        "after_allocation_id",
                    )
                    if key in arguments
                }
            )
        identity = replace(
            context.identity,
            actor_id=access.actor_id,
            actor_role=access.role,
            auth_type="on_behalf_of",
            caller_actor_id=access.actor_id,
            authority_context=authority,
        )
        return self._work.read_from_cursor(
            cur, identity, cast(TenantScope, GucTenantScope(access.tenant_id))
        )

    def handover_repeated_action_in_transaction(
        self,
        cur: Any,
        context: RunContext,
        access: Any,
        source: Any,
        *,
        selection_id: str,
        tool_call_id: str,
    ) -> ManagerAgentCaseToolReceipt:
        """Called only after the real third signature, on the current guarded cursor."""
        receipt_id, call_id, digest = self.repeated_action_handover_key(
            context,
            source.current_case.case_id,
            selection_id=selection_id,
            tool_call_id=tool_call_id,
        )
        self._hold_in_transaction(
            cur,
            context,
            access,
            source,
            receipt_id=receipt_id,
            digest=digest,
            call_id=call_id,
            action="handover",
        )
        cur.execute(
            "SELECT * FROM agent_manager_case_tool_receipts WHERE tenant_id=%s AND receipt_id=%s",
            (access.tenant_id, receipt_id),
        )
        return _receipt(cur.fetchone())

    @classmethod
    def repeated_action_handover_key(
        cls,
        context: RunContext,
        case_id: str,
        *,
        selection_id: str,
        tool_call_id: str,
    ) -> tuple[str, str, str]:
        choice_hash = _digest({"selection_id": selection_id, "tool_call_id": tool_call_id})
        call_id = f"repeated-action:{choice_hash}"
        receipt_id, digest = cls._key(
            context, "handover", case_id, call_id, {"reason_code": "repeated_action"}
        )
        return receipt_id, call_id, digest

    def handover_due_in_transaction(
        self, cur: Any, access: ConversationAccess, case: ManagerCase, reason_code: str
    ) -> None:
        """Caller owns the accepted Case/active promise/ATTENTION CAS in this cursor."""
        from src.infrastructure.persistence.manager_agent_case_wakeups import (
            PostgresManagerAgentCaseWakeups,
        )

        if reason_code != "attempt_limit" or case.store_id is None:
            raise PermissionDenied("due attention only accepts its actual bounded attempt limit")
        require_store_in_scope(cur, access, case.store_id)
        current = self._cases.lock_in_transaction(
            cur, case.case_id, GucTenantScope(access.tenant_id), store_id=case.store_id
        )
        if current != case or case.lifecycle is not CaseLifecycle.MONITORING:
            raise PermissionDenied("due attention current Case or version changed")
        require_manager_case_for_agent(case, tenant_id=access.tenant_id, store_id=case.store_id)
        accepted = PostgresManagerAgentCaseWakeups._accepted(cur, access, case.case_id)
        now = db_now(cur)
        if (
            case.source_type != "manager_intent"
            or case.source_ref != f"accepted-intent:{accepted['snapshot_id']}"
            or accepted["expires_at"] <= now
        ):
            raise PermissionDenied("due attention accepted source is not current and exact")
        principal = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
        receipt_id = str(
            uuid5(
                NAMESPACE_URL,
                f"manager-agent-due-attention:{case.tenant_id}:{case.case_id}:{case.version}:attempt_limit",
            )
        )
        evidence_ref = f"manager-agent-due-attention:{receipt_id}"
        contact = read_contact_authorities(cur, case)
        scope = GucTenantScope(access.tenant_id)
        self._control._cancel_pending_approvals(
            cur, case, scope, now, linked_ids=contact.approval_ids
        )
        self._control._stop_runs(
            cur, case, scope, "takeover", principal.principal_id, now, linked_ids=contact.run_ids
        )
        self._control._cancel_outbox(cur, case, scope, now, linked_ids=contact.outbox_ids)
        change = transition_manager_case(
            case=case,
            expected_tenant_id=access.tenant_id,
            expected_store_id=case.store_id,
            target=CaseLifecycle.NEEDS_TAKEOVER,
            event_id=receipt_id,
            idempotency_key=evidence_ref,
            actor_type="platform_service_account",
            actor_ref=principal.principal_id,
            occurred_at=now,
            evidence_refs=(evidence_ref,),
        )
        self._cases.compare_and_set_in_transaction(
            cur, change, case.version, scope, store_id=case.store_id
        )
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
            "VALUES (%s,%s,%s,'manager.agent.due_attempt_limit',%s,%s)",
            (
                str(uuid5(UUID(receipt_id), "audit")),
                access.tenant_id,
                principal.principal_id,
                case.case_id,
                json.dumps({"reason_code": reason_code, "evidence_ref": evidence_ref}),
            ),
        )

    def terminal_receipt(self, context: RunContext) -> ManagerAgentCaseToolReceipt | None:
        access = self._sources.resolve_access(context)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.terminal_receipt_in_transaction(cur, access, context)

    def terminal_receipt_in_transaction(
        self, cur: Any, access: ConversationAccess, context: RunContext
    ) -> ManagerAgentCaseToolReceipt | None:
        """Exact producer result replay/finalization only; never admits a new business call."""
        if type(context.run_version) is not int or not context.lease_owner:
            raise PermissionDenied("terminal receipt requires its actual graph claim")
        if context.identity.store_id is None:
            raise PermissionDenied("terminal receipt requires its actual store")
        require_store_in_scope(cur, access, context.identity.store_id)
        principal = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
        if principal.principal_id != context.identity.actor_id:
            raise PermissionDenied("terminal receipt service identity changed")
        cur.execute(
            "SELECT * FROM agent_manager_case_tool_receipts WHERE tenant_id=%s "
            "AND run_id=%s AND terminal AND producer_run_version=%s "
            "AND producer_lease_owner=%s AND expires_at>clock_timestamp() "
            "ORDER BY created_at DESC LIMIT 1",
            (
                access.tenant_id,
                context.identity.run_id,
                context.run_version,
                context.lease_owner,
            ),
        )
        row = cur.fetchone()
        if row is None:
            return None
        self._sources.validate_for_finalize_in_transaction(
            cur, access, context, case_id=str(row["case_id"]), lock=True
        )
        run = PostgresManagerAgentMessages._run(cur, context.identity.run_id, access.tenant_id)
        if run["runtime_identity"] != asdict(context.identity):
            raise PermissionDenied("terminal receipt identity differs")
        own_stop = (
            row["action"] in {"ask_owner", "handover"}
            and run["stop_requested_at"] is not None
            and run["stop_reason"] == "manager.take_over"
            and str(run["stop_requested_by"]) == context.identity.actor_id
            and run["stop_requested_run_version"] == context.run_version
            and run["run_version"] == context.run_version + 1
        )
        if (
            run["lease_owner"] != context.lease_owner
            or run["lease_expires_at"] is None
            or run["lease_expires_at"] <= db_now(cur)
            or not (run["run_version"] == context.run_version or own_stop)
            or row["expires_at"] <= db_now(cur)
            or run["status"] in TERMINAL_STATES
            or (run["stop_requested_at"] is not None and not own_stop)
        ):
            raise PermissionDenied("terminal receipt cannot restore a stale graph claim")
        if principal.credential_version != context.identity.authority_context[
            "service_credential_version"
        ] or principal.revocation_epoch != int(
            context.identity.authority_context["service_revocation_epoch"]
        ):
            raise PermissionDenied("terminal receipt service credential changed")
        return replace(_receipt(row), own_run_stop=own_stop)

    def recover_terminal_receipt(self, context: RunContext) -> ManagerAgentCaseToolReceipt | None:
        """Finish a hard-exit terminal commit under a new claim; never re-execute a tool."""
        if type(context.run_version) is not int or not context.lease_owner:
            raise PermissionDenied("terminal recovery requires its actual new graph claim")
        access = self._sources.resolve_access(context)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if context.identity.store_id is None:
                    raise PermissionDenied("terminal recovery requires its actual store")
                require_store_in_scope(cur, access, context.identity.store_id)
                cur.execute(
                    "SELECT * FROM agent_manager_case_tool_receipts WHERE tenant_id=%s "
                    "AND run_id=%s AND terminal AND expires_at>clock_timestamp() "
                    "ORDER BY after_version DESC LIMIT 1",
                    (access.tenant_id, context.identity.run_id),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                source = self._sources.validate_for_finalize_in_transaction(
                    cur, access, context, case_id=str(row["case_id"]), lock=True
                )
                run = PostgresManagerAgentMessages._run(
                    cur, context.identity.run_id, access.tenant_id, lock=True
                )
                if run["runtime_identity"] != asdict(context.identity):
                    raise PermissionDenied("terminal recovery cannot change frozen run identity")
                PostgresManagerAgentMessages._require_lease(cur, run, context)
                expected_lifecycle = {
                    "complete_case": "resolved",
                    "ask_owner": "needs_takeover",
                    "handover": "needs_takeover",
                }.get(row["action"])
                if (
                    row["producer_run_version"] >= context.run_version
                    or row["expires_at"] <= db_now(cur)
                    or source.current_case.version != row["after_version"]
                    or source.current_case.lifecycle.value != row["result_case"]["lifecycle"]
                    or expected_lifecycle is None
                    or row["result_case"]["lifecycle"] != expected_lifecycle
                ):
                    raise PermissionDenied("terminal recovery has no exact older committed result")
                return _receipt(row)

    def activate_accepted_check_in_transaction(
        self,
        cur: Any,
        *,
        snapshot_id: str,
        access: ConversationAccess,
        now: datetime | None = None,
    ) -> WakeupCommitment | None:
        """Start retained CHECK or F07 TASK through the same due worker; no second command."""
        UUID(snapshot_id)
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(cur.connection)
        # Private snapshot RLS needs the canonical current human membership ref,
        # including recovery transactions that have only bound actor JWT claims.
        cur.execute(
            "SELECT id::text,store_id::text AS store_id FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "AND (role IN ('owner','hq_admin') OR store_id=ANY(%s::uuid[])) "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (access.tenant_id, access.actor_id, access.role, sorted(access.authorized_store_ids)),
        )
        membership = cur.fetchone()
        if membership is None:
            raise PermissionDenied("accepted check requires its current original membership")
        self._sources._metadata.bind_in_transaction(
            cur,
            ManagerWorkScope(access.tenant_id, membership["store_id"]),
            ManagerRepositoryActor(
                access.tenant_id,
                access.actor_id,
                "human",
                f"membership:{membership['id']}",
                db_now(cur),
                0,
            ),
        )
        cur.execute(
            "SELECT s.payload,s.case_id,s.store_id FROM agent_accepted_intent_snapshots s "
            "JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id "
            "AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id "
            "AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id "
            "JOIN agent_intent_commands c ON c.tenant_id=l.tenant_id "
            "AND c.command_receipt_id=l.command_receipt_id AND c.producer_run_id=s.producer_run_id "
            "JOIN graph_runs producer ON producer.tenant_id=s.tenant_id "
            "AND producer.run_id=s.producer_run_id "
            "WHERE s.tenant_id=%s AND s.snapshot_id=%s AND s.producer_kind='agent' "
            "AND s.accepted_by=%s AND c.actor_id=%s AND s.expires_at>clock_timestamp() "
            "AND producer.runtime_identity->>'store_id'=s.store_id::text "
            "AND producer.runtime_identity->>'caller_actor_id'=s.accepted_by::text "
            "AND producer.runtime_identity->'authority_context'->>'acting_for_actor_id'"
            "=s.accepted_by::text "
            "AND producer.runtime_identity->'authority_context'->>'acting_for_role'=%s",
            (access.tenant_id, snapshot_id, access.actor_id, access.actor_id, access.role),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("accepted check needs its actual signed private command")
        snapshot = decode_accepted_snapshot(row["payload"])
        declaration = (snapshot.reviewed_payload.tool_arguments or {}).get(
            "autonomous_declaration", {}
        )
        immediate_task = declaration.get(
            "kind"
        ) == "task" and snapshot.reviewed_payload.feature_id in {"F05", "F07"}
        if declaration.get("kind") != "check" and not immediate_task:
            return None
        store_id, case_id = str(row["store_id"]), str(row["case_id"])
        require_store_in_scope(cur, access, store_id)
        case = self._cases.lock_in_transaction(
            cur, case_id, GucTenantScope(access.tenant_id), store_id=store_id
        )
        if (
            not isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot)
            or snapshot.case_id != case_id
            or snapshot.scope.tenant_id != access.tenant_id
            or snapshot.scope.store_id != store_id
            or snapshot.accepted_by != access.actor_id
            or case.source_ref != f"accepted-intent:{snapshot_id}"
            or snapshot.reviewed_payload.feature_id != case.feature_id
        ):
            raise PermissionDenied("accepted check differs from its exact current Case")
        now = db_now(cur)  # Caller clocks never create scheduling authority.
        if (
            immediate_task
            and case.feature_id == "F07"
            and case.lifecycle is CaseLifecycle.MONITORING
        ):
            recovery_ref = f"manager-inventory-completion-recovery:{snapshot_id}"
            cur.execute(
                "SELECT app.inventory_completion_recovery_ready(%s,%s,%s,%s) AS ready",
                (access.tenant_id, case_id, snapshot_id, case.version),
            )
            if cur.fetchone()["ready"]:
                recovery_due = now + timedelta(microseconds=1)
                if recovery_due >= snapshot.expires_at:
                    return None
                change = reschedule_manager_case_recheck(
                    case=case,
                    expected_tenant_id=access.tenant_id,
                    expected_store_id=store_id,
                    next_check_at=recovery_due,
                    run_ref=case.run_refs[-1],
                    evidence_ref=recovery_ref,
                    event_id=str(uuid5(UUID(snapshot_id), "inventory-completion-recovery")),
                    idempotency_key=recovery_ref,
                    occurred_at=now,
                )
                result = self._cases.compare_and_set_in_transaction(
                    cur, change, case.version, GucTenantScope(access.tenant_id), store_id=store_id
                )
                return self._ledger._schedule_case(
                    cur,
                    result,
                    purpose=CASE_AGENT_FOLLOWUP,
                    due_at=recovery_due,
                    source_ref=recovery_ref,
                    reason_code="inventory_completion_recovery",
                    created_by=access.actor_id,
                    now=now,
                )
        start_kind = "task" if immediate_task else "check"
        source_ref = f"manager-agent-accepted-{start_kind}:{snapshot_id}"
        replay = self._ledger._select(
            cur,
            "tenant_id=%s AND purpose=%s AND source_ref=%s",
            (access.tenant_id, CASE_AGENT_FOLLOWUP, source_ref),
        )
        if replay is not None:
            return replay
        due = (
            snapshot.accepted_at + timedelta(microseconds=1)
            if immediate_task
            else snapshot.reviewed_payload.due_at
        )
        if due is None or due >= snapshot.expires_at:
            raise InvalidValue("accepted check has no retained explicit due date")
        change = activate_manager_agent_check(
            case=case,
            tenant_id=access.tenant_id,
            store_id=store_id,
            due_at=due,
            now=now,
            accepted_at=snapshot.accepted_at,
            evidence_ref=f"accepted-intent:{snapshot_id}",
            event_id=str(uuid5(UUID(snapshot_id), f"{start_kind}-activated")),
            idempotency_key=source_ref,
            immediate_task=immediate_task,
        )
        result = self._cases.compare_and_set_in_transaction(
            cur, change, case.version, GucTenantScope(access.tenant_id), store_id=store_id
        )
        return self._ledger._schedule_case(
            cur,
            result,
            purpose=CASE_AGENT_FOLLOWUP,
            due_at=due,
            source_ref=source_ref,
            reason_code="accepted_task" if immediate_task else "accepted_check",
            created_by=access.actor_id,
            now=snapshot.accepted_at,
        )

    def activate_pending_checks(
        self, tenant_id: str, *, limit: int = 100
    ) -> tuple[tuple[str, str], ...]:
        """Bounded recovery discovers metadata, then re-enters the signer's private scope."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("accepted check recovery must be bounded")
        outcomes = []
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM app.pending_manager_agent_checks(%s,%s)", (tenant_id, limit)
                )
                rows = cur.fetchall()
        for row in rows:
            try:
                access = self._sources._access.resolve(
                    # The lookup role is only a candidate; verify it again.
                    self._product_identity(
                        tenant_id, str(row["accepted_by"]), row["role"], str(row["store_id"])
                    )
                )
                if (
                    access.tenant_id != tenant_id
                    or access.actor_id != str(row["accepted_by"])
                    or access.role != row["role"]
                    or str(row["store_id"]) not in access.authorized_store_ids
                ):
                    raise PermissionDenied(
                        "recovery lookup cannot replace the original acting scope"
                    )
                with self._connect() as conn, conn.transaction():
                    GucTenantScope(tenant_id, access.actor_id, access.role).apply(conn)
                    with conn.cursor(row_factory=dict_row) as cur:
                        commitment = self.activate_accepted_check_in_transaction(
                            cur, snapshot_id=str(row["snapshot_id"]), access=access
                        )
                        outcomes.append(
                            (str(row["snapshot_id"]), "registered" if commitment else "skipped")
                        )
            except (InvalidValue, PermissionDenied, ManagerContractConflict):
                outcomes.append((str(row["snapshot_id"]), "failed"))
        return tuple(outcomes)

    @staticmethod
    def _product_identity(tenant_id: str, actor_id: str, role: Any, store_id: str) -> Any:
        from src.application.use_cases.product_actions import ProductIdentity

        return ProductIdentity(tenant_id, actor_id, role, store_id)


if TYPE_CHECKING:

    def _followups_satisfy_the_port(
        adapter: PostgresManagerAgentFollowups,
    ) -> ManagerAgentCaseToolsPort:
        return adapter

    def _notes_satisfy_the_port(
        adapter: PostgresManagerAgentFollowups,
    ) -> ManagerAgentCaseNotesPort:
        return adapter

    def _settlement_satisfies_the_port(
        adapter: PostgresManagerAgentFollowups,
    ) -> ManagerContactFollowupSettlementPort:
        return adapter
