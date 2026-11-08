"""Native tool receipt -> existing publication/admission -> same private Case projection."""

import hashlib
import logging
from collections.abc import Callable, Sequence
from typing import Any

from psycopg.rows import dict_row

from src.domain.entities.manager_case import ManagerCase
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity, RunContext
from src.domain.services.reminder_policy import ReminderPolicy
from src.domain.value_objects.case_notification import CaseNotification
from src.infrastructure.persistence.notification_delivery_stage import delivery_stage_from_row
from src.infrastructure.persistence.notification_reminders import PostgresNotificationAdmission
from src.infrastructure.persistence.tenant_scope import GucTenantScope


class PostgresManagerCaseNotifications:
    def __init__(self, connect: Callable[[], Any]) -> None:
        self._connect = connect

    @staticmethod
    def _available(cur: Any) -> bool:
        cur.execute(
            "SELECT EXISTS(SELECT 1 FROM pg_attribute "
            "WHERE attrelid=to_regclass('public.notification_reminder_attempts') "
            "AND attname='native_receipt_id' AND NOT attisdropped) "
            "AND EXISTS(SELECT 1 FROM pg_constraint "
            "WHERE conrelid=to_regclass('public.notification_reminder_attempts') "
            "AND conname='notification_reminder_opt_out_outcome') AS ready"
        )
        return cur.fetchone()["ready"] is True

    def publish_in_transaction(
        self,
        cur: Any,
        context: RunContext,
        access: Any,
        source: Any,
        *,
        receipt_id: str,
    ) -> None:
        if not self._available(cur):
            # Older rollout schemas keep their canonical question; no publication is claimed.
            return
        recipient = source.wakeup.acting_for_actor_id
        if recipient != access.actor_id or source.wakeup.acting_for_role != access.role:
            raise PermissionDenied("native notification requires its current actual recipient")
        scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
        gate = PostgresNotificationAdmission(
            self._connect,
            context=context,
            scope=scope,
            policy=ReminderPolicy.from_limits(context.policy.autonomy_limits),
            connection=cur.connection,
            recipient_ref=recipient,
            native_receipt_id=receipt_id,
        )
        key = f"manager-case-notification:{receipt_id}"
        attempt = hashlib.sha256(key.encode()).hexdigest()

        def emit(connection: Any):
            # Resolve the existing driver here so failure injection follows production I/O.
            from src.infrastructure.api.notification_preferences import opted_out_user_ids
            from src.infrastructure.drivers.notify import (
                InAppNotifyDriver,
                build_state_notification_deliver,
            )
            from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

            repo = PostgresStateRepository(self._connect, connection=connection)
            try:
                with connection.transaction():
                    blocked = opted_out_user_ids(
                        cur, tenant_id=access.tenant_id, topic="task_assigned", channel="inapp"
                    )
            except Exception:  # noqa: BLE001 - existing preference policy is fail-open
                logging.getLogger(__name__).warning("Native notification preference lookup failed")
                blocked = set()
            return InAppNotifyDriver(
                deliver=build_state_notification_deliver(repo, scope), opt_out=blocked
            ).send(
                {"id": recipient},
                {
                    "title": "매니저 확인 요청",
                    "text": "확인이 필요한 업무가 있습니다. 오늘의 업무에서 확인해 주세요.",
                    "ref": key,
                    "run_id": context.identity.run_id,
                },
                "app",
            )

        result = gate.dispatch(
            case_ref=source.current_case.case_id,
            attempt_ref=attempt,
            notification_key=key,
            channel="app",
            emit=emit,
        )
        if result.status not in {"delivered", "skipped_frequency", "skipped_opt_out"}:
            gate.record_native_failure(
                case_ref=source.current_case.case_id, attempt_ref=attempt, key=key
            )

    def read_many(
        self,
        identity: AuthoringIdentity,
        cases: Sequence[ManagerCase],
    ) -> dict[str, CaseNotification]:
        selected = [
            c
            for c in cases
            if c.tenant_id == identity.tenant_id
            and c.store_id
            and any(ref.startswith("manager-run:") for ref in c.run_refs)
        ]
        if not selected or identity.role not in {"owner", "hq_admin", "store_manager"}:
            return {}
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            if not self._available(cur):
                return {}
            cur.execute(
                "WITH visible AS (SELECT * FROM unnest(%s::uuid[],%s::int[]) "
                "AS v(case_id,version)) "
                "SELECT DISTINCT ON (t.case_id) a.*,n.published_at,n.accepted_at,n.reached_at,"
                "n.read_at,n.unknown_since,t.case_id FROM visible v "
                "JOIN manager_cases c ON c.case_id=v.case_id AND c.version=v.version "
                "AND c.tenant_id=%s "
                "JOIN agent_manager_case_tool_receipts t ON t.tenant_id=c.tenant_id "
                "AND t.case_id=c.case_id AND t.store_id=c.store_id AND t.after_version=c.version "
                "JOIN notification_reminder_attempts a ON a.tenant_id=t.tenant_id "
                "AND a.native_receipt_id=t.receipt_id AND a.run_id=t.run_id "
                "AND a.store_id=t.store_id AND a.case_ref=t.case_id::text "
                "AND a.recipient_ref=t.acting_for_actor_id::text "
                "LEFT JOIN notification_deliveries n ON n.tenant_id=a.tenant_id "
                "AND n.id=a.notification_ref AND n.target_ref=a.recipient_ref "
                "WHERE t.acting_for_actor_id::text=%s AND t.acting_for_role=%s "
                "AND t.expires_at>clock_timestamp() AND t.terminal "
                "AND t.action IN ('ask_owner','handover') "
                "ORDER BY t.case_id,a.created_at DESC,a.attempt_ref DESC",
                (
                    [c.case_id for c in selected],
                    [c.version for c in selected],
                    identity.tenant_id,
                    identity.actor_id,
                    identity.role,
                ),
            )
            states = {}
            for row in cur.fetchall():
                if row["disposition"] == "suppressed":
                    state = CaseNotification(
                        "suppressed", reason=row["suppression_reason"], retry_at=row["retry_at"]
                    )
                else:
                    stage = delivery_stage_from_row(row)
                    state = CaseNotification(stage.value, delivery_stage=stage)
                states[str(row["case_id"])] = state
            return states
