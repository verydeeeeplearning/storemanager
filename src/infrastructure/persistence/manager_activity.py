"""Current scoped metadata feed; source plaintext and private review titles are never selected."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from src.domain.entities.manager_activity import (
    ActivityEntry,
    ActivityKind,
    ActivityPosition,
    ActivityReadPage,
)
from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity
from src.domain.value_objects.manager import NextActionKind
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.wakeup_claim_repository import db_now

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerActivityReadPort

ApprovalReader = Callable[[Any], Sequence[Mapping[str, Any]]]

# CASE events and actual audit rows are distinct stable sources. The audit target
# must resolve to real scoped metadata; neither JSON/diff_ref nor a model chooses scope.
_SOURCES = """
 SELECT 'audit_case:'||e.event_id::text AS entry_id,'audit' AS kind,
   e.store_id,e.occurred_at,'recorded' AS status,NULL::timestamptz AS scheduled_for,
   e.case_id,NULL::text AS approval_id
 FROM manager_case_events e JOIN manager_cases c ON c.tenant_id=e.tenant_id AND c.case_id=e.case_id
 JOIN scope q ON q.tenant_id=c.tenant_id AND q.store_id=c.store_id
 WHERE e.store_id=c.store_id
 UNION ALL
 SELECT 'audit_log:'||a.id::text,'audit',c.store_id,a.ts,'recorded',NULL,c.case_id,NULL
 FROM audit_log a JOIN manager_cases c ON c.tenant_id=a.tenant_id AND a.target=c.case_id::text
 JOIN scope q ON q.tenant_id=c.tenant_id AND q.store_id=c.store_id
 WHERE a.action=ANY(%s::text[])
 UNION ALL
 SELECT 'audit_log:'||a.id::text,'audit',r.store_id,a.ts,'recorded',NULL,NULL,NULL
 FROM audit_log a JOIN agent_manager_message_publications p
   ON p.tenant_id=a.tenant_id AND p.source_message_id::text=a.target
 JOIN graph_runs r ON r.tenant_id=p.tenant_id AND r.run_id=p.run_id
 JOIN scope q ON q.tenant_id=r.tenant_id AND q.store_id=r.store_id
 WHERE a.action='manager_agent_answer' AND p.acting_for_actor_id=%s
 UNION ALL
 SELECT 'run_finished:'||r.run_id::text,'run_finished',r.store_id,r.updated_at,
   r.status,NULL,NULL,NULL
 FROM graph_runs r JOIN scope q ON q.tenant_id=r.tenant_id AND q.store_id=r.store_id
 WHERE r.execution_mode='live' AND r.status=ANY(%s::text[])
 UNION ALL
 SELECT 'case_active:'||c.case_id::text,'case_active',c.store_id,c.updated_at,
   c.lifecycle,NULL,c.case_id,NULL
 FROM manager_cases c JOIN scope q ON q.tenant_id=c.tenant_id AND q.store_id=c.store_id
 WHERE c.lifecycle NOT IN ('resolved','cancelled','failed')
 UNION ALL
 SELECT 'followup_scheduled:'||w.commitment_id::text,'followup_scheduled',w.store_id,w.created_at,
   'active',w.due_at,c.case_id,NULL
 FROM agent_wakeup_commitments w JOIN manager_cases c
   ON c.tenant_id=w.tenant_id AND c.case_id=w.subject_id AND c.store_id=w.store_id
 JOIN scope q ON q.tenant_id=c.tenant_id AND q.store_id=c.store_id
 WHERE w.subject_kind='manager_case' AND w.status='active' AND c.lifecycle='monitoring'
"""
_QUESTIONS = """
 UNION ALL
 SELECT 'owner_question:'||n.note_id::text,'owner_question',n.store_id,n.created_at,
   'pending',NULL,n.case_id,NULL
 FROM agent_manager_case_notes n JOIN agent_manager_case_tool_receipts t
   ON t.tenant_id=n.tenant_id AND t.receipt_id=n.receipt_id AND t.case_id=n.case_id
   AND t.store_id=n.store_id AND t.acting_for_actor_id=n.owner_actor_id
 JOIN manager_cases c ON c.tenant_id=n.tenant_id AND c.case_id=n.case_id AND c.store_id=n.store_id
 JOIN scope q ON q.tenant_id=c.tenant_id AND q.store_id=c.store_id
 WHERE n.kind='question' AND n.owner_actor_id=%s AND n.expires_at>clock_timestamp()
   AND t.expires_at>clock_timestamp() AND t.action='ask_owner' AND t.terminal
   AND c.version=t.after_version AND c.lifecycle='needs_takeover' AND c.user_attention='decision'
    AND c.next_user_action->>'kind'=%s
   AND t.result_ref='manager-agent-case-question:'||n.note_id::text
"""
_CASE_AUDITS = (
    "manager_case_created",
    "manager_case_assigned",
    "manager_case_stopped",
    "manager_agent_result",
    "manager_agent_complete",
    "manager_agent_schedule_check",
    "manager_agent_ask_owner",
    "manager_agent_handover",
)


class PostgresManagerActivityRead:
    def __init__(self, app_factory: Callable[[], Any], *, approval_reader: ApprovalReader) -> None:
        self._access = PostgresManagerRepositoryAccess(app_factory)
        self._approvals = approval_reader

    def page(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        *,
        as_of: datetime,
        before: ActivityPosition | None,
        limit: int,
        now: datetime,
    ) -> ActivityReadPage:
        _uuid(store_id, "activity store")
        for value in (as_of, now):
            _aware(value, "activity snapshot")
        if type(limit) is not int or not 1 <= limit <= 100 or as_of > now:
            raise InvalidValue("activity snapshot bounds are invalid")
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        self._access.resolve_human(identity, scope=scope)
        # The actual queue may wait for its own current approval/preview locks.
        # Read source TTL and question heads only after that wait has ended.
        approvals = tuple(self._approvals(identity))
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            if as_of > db_now(cur):
                raise InvalidValue("activity snapshot cannot be in the database future")
            cur.execute(
                "SELECT to_regclass('public.agent_manager_case_notes') IS NOT NULL "
                "AND to_regclass('public.agent_manager_case_tool_receipts') IS NOT NULL AS ready"
            )
            questions = cur.fetchone()["ready"] is True
            params: list[Any] = [
                identity.tenant_id,
                store_id,
                list(_CASE_AUDITS),
                identity.actor_id,
                sorted(str(status) for status in TERMINAL_STATES),
            ]
            if questions:
                params.extend((identity.actor_id, NextActionKind.PROVIDE_FACTS.value))
            params.extend(
                [
                    as_of,
                    before.occurred_at if before else None,
                    before.occurred_at if before else None,
                    before.entry_id if before else "",
                    limit + 1,
                ]
            )
            cur.execute(
                "WITH scope AS (SELECT %s::uuid tenant_id,%s::uuid store_id),activity AS ("
                + _SOURCES
                + (_QUESTIONS if questions else "")
                + ") "
                "SELECT entry_id,kind,store_id,occurred_at,status,scheduled_for,"
                "case_id,approval_id "
                "FROM activity WHERE occurred_at<=%s AND (%s::timestamptz IS NULL OR "
                '(occurred_at,entry_id COLLATE "C")<(%s::timestamptz,%s::text COLLATE "C")) '
                'ORDER BY occurred_at DESC,entry_id COLLATE "C" DESC LIMIT %s',
                params,
            )
            entries = [self._entry(row) for row in cur.fetchall()]
        # Existing review authority, preview readiness and self-approval guards
        # remain with the real queue. Only its current visible metadata is copied.
        for approval in approvals:
            if str(approval.get("store_id")) != store_id or approval.get("status") != "pending":
                continue
            created = approval.get("created_at")
            if isinstance(created, str):
                created = datetime.fromisoformat(created)
            if not isinstance(created, datetime):
                continue
            entry = ActivityEntry(
                entry_id=f"approval_pending:{approval['id']}",
                kind=ActivityKind.APPROVAL_PENDING,
                store_id=store_id,
                occurred_at=created,
                status="pending",
                approval_id=str(approval["id"]),
            )
            if entry.occurred_at <= as_of and (
                before is None
                or (entry.occurred_at, entry.entry_id) < (before.occurred_at, before.entry_id)
            ):
                entries.append(entry)
        ordered = sorted(
            {entry.entry_id: entry for entry in entries}.values(),
            key=lambda entry: (entry.occurred_at, entry.entry_id),
            reverse=True,
        )
        if any(entry.store_id != store_id for entry in ordered):
            raise PermissionDenied("activity metadata differs from its current store scope")
        return ActivityReadPage(tuple(ordered[:limit]), has_more=len(ordered) > limit)

    @staticmethod
    def _entry(row: Mapping[str, Any]) -> ActivityEntry:
        return ActivityEntry(
            entry_id=str(row["entry_id"]),
            kind=ActivityKind(row["kind"]),
            store_id=str(row["store_id"]),
            occurred_at=row["occurred_at"],
            status=row["status"],
            scheduled_for=row["scheduled_for"],
            case_id=str(row["case_id"]) if row["case_id"] is not None else None,
            approval_id=row["approval_id"],
        )


if TYPE_CHECKING:

    def _activity_satisfies_the_port(
        adapter: PostgresManagerActivityRead,
    ) -> ManagerActivityReadPort:
        return adapter
