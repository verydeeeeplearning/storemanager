"""Current private result projection, with canonical source retention after Case locks."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from src.domain.entities.manager_case import ManagerCase
from src.domain.entities.manager_operational_result import ManagerOperationalResult
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.wakeup_claim_repository import db_now

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerOperationalResultReadPort

_COLUMNS = """
 o.output_id,o.tenant_id,o.store_id,o.case_id,o.owner_actor_id,o.owner_role,o.case_version,
 o.body,o.content_sha256,o.created_at,
"""
_BASE = """
 FROM agent_manager_operational_outputs o
 JOIN agent_manager_case_run_bindings b ON b.tenant_id=o.tenant_id AND b.run_id=o.run_id
   AND b.case_id=o.case_id AND b.store_id=o.store_id
   AND b.retention_policy_ref=o.retention_policy_ref
 JOIN agent_manager_wakeups w ON w.tenant_id=b.tenant_id AND w.run_id=b.run_id
   AND w.subject_id=b.case_id AND w.store_id=b.store_id
   AND w.acting_for_actor_id=o.owner_actor_id AND w.acting_for_role=o.owner_role
 JOIN manager_cases c ON c.tenant_id=o.tenant_id AND c.case_id=o.case_id AND c.store_id=o.store_id
"""
_BOUNDS_HEAD = """
 o.tenant_id=%s AND o.store_id=%s AND o.case_id=%s AND o.owner_actor_id=%s AND o.owner_role=%s
 AND c.version=%s AND b.frozen_case_version<=o.case_version AND o.case_version<=c.version
 AND w.kind IN ("""
_BOUNDS_TAIL = """) AND o.created_at>=w.prepared_at
 AND o.created_at<w.expires_at
"""
_BOUNDS = _BOUNDS_HEAD + "'scheduled','source_receipt','morning_check'" + _BOUNDS_TAIL
# A round child's operational run is its own wakeup kind; no other source may read that kind.
_ROUND_BOUNDS = _BOUNDS_HEAD + "'responsibility_round'" + _BOUNDS_TAIL
# So is a derived task's run: only its own witness branch reads the derived_task kind.
_DERIVED_BOUNDS = _BOUNDS_HEAD + "'derived_task'" + _BOUNDS_TAIL
_BRANCH_COUNT = 5
_QUERY = (
    "WITH retained AS (SELECT "
    + _COLUMNS
    + "LEAST(o.expires_at,s.expires_at,COALESCE(g.expires_at,s.expires_at)) AS retained_until"
    + _BASE
    + """
 JOIN agent_accepted_intent_snapshots s ON s.tenant_id=b.tenant_id
   AND s.snapshot_id=b.accepted_snapshot_id AND s.case_id=b.case_id AND s.store_id=b.store_id
   AND s.accepted_by=o.owner_actor_id AND s.producer_kind='agent'
   AND s.retention_policy_ref=o.retention_policy_ref
 JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
   AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id
   AND l.producer_run_id=s.producer_run_id
 JOIN agent_intent_commands a ON a.tenant_id=s.tenant_id
   AND a.command_receipt_id=s.command_receipt_id AND a.actor_id=s.accepted_by
   AND a.signing_store_id=s.store_id
 LEFT JOIN manager_goals g ON g.tenant_id=s.tenant_id AND g.goal_id=s.goal_id
   AND g.store_id=s.store_id AND g.accepted_by=s.accepted_by
   AND g.command_receipt_id=s.command_receipt_id AND g.producer_run_id=s.producer_run_id
 WHERE """
    + _BOUNDS
    + """
 AND c.source_type='manager_intent' AND c.source_ref='accepted-intent:'||s.snapshot_id::text
 AND c.feature_id=s.payload->'reviewed_payload'->>'feature_id'
 AND ((s.goal_id IS NULL AND c.goal_ref=c.source_ref) OR
   (s.goal_id IS NOT NULL AND g.goal_id IS NOT NULL
     AND c.goal_ref='manager-goal:'||g.goal_id::text))
 UNION ALL SELECT """
    + _COLUMNS
    + "LEAST(o.expires_at,d.expires_at) AS retained_until"
    + _BASE
    + """
 JOIN agent_manager_deadline_sources d ON d.tenant_id=b.tenant_id
   AND d.source_id=b.grant_alert_id AND d.store_id=b.store_id
   AND d.retention_policy_ref=o.retention_policy_ref
 JOIN grant_deadline_alerts a ON a.tenant_id=d.tenant_id AND a.store_id=d.store_id
   AND a.grant_id=d.grant_id AND a.alert_date=d.alert_date
   AND a.deadline=d.deadline AND a.days_left=d.days_left
 WHERE """
    + _BOUNDS
    + """
 AND c.source_type='grant_deadline' AND c.feature_id='F06'
 AND c.source_ref='grant-deadline:'||d.source_id::text
 AND c.goal_ref='goal:grant-deadline:'||d.source_id::text
 UNION ALL SELECT """
    + _COLUMNS
    + "LEAST(o.expires_at,md.expires_at) AS retained_until"
    + _BASE
    + """
 JOIN agent_manager_morning_days md ON md.tenant_id=b.tenant_id
   AND md.day_id=b.morning_day_id AND md.store_id=b.store_id
   AND md.child_case_id=b.case_id AND md.retention_policy_ref=o.retention_policy_ref
 WHERE """
    + _BOUNDS
    + """
 AND c.source_type='manager_morning_check'
 AND c.source_ref='morning-check:'||md.setting_id::text||':'||md.business_date::text
 UNION ALL SELECT """
    + _COLUMNS
    + "LEAST(o.expires_at,dt.expires_at) AS retained_until"
    + _BASE
    + """
 JOIN agent_manager_derived_tasks dt ON dt.tenant_id=b.tenant_id
   AND dt.task_id=b.derived_task_id AND dt.store_id=b.store_id
   AND dt.child_case_id=b.case_id AND dt.retention_policy_ref=o.retention_policy_ref
   AND dt.acting_for_actor_id=o.owner_actor_id AND dt.acting_for_role=o.owner_role
 WHERE """
    + _DERIVED_BOUNDS
    + """
 AND c.source_type='manager_derived_task'
 AND c.source_ref='derived-task:'||dt.task_id::text
 UNION ALL SELECT """
    + _COLUMNS
    + "LEAST(o.expires_at,rd.expires_at) AS retained_until"
    + _BASE
    + """
 JOIN agent_manager_native_rounds rd ON rd.tenant_id=b.tenant_id
   AND rd.round_id=b.round_id AND rd.store_id=b.store_id AND rd.child_case_id=b.case_id
   AND rd.acting_for_actor_id=o.owner_actor_id AND rd.acting_for_role=o.owner_role
 WHERE """
    + _ROUND_BOUNDS
    + """
 AND c.source_type='manager_native_round'
 ) SELECT * FROM retained WHERE retained_until>clock_timestamp()
 ORDER BY created_at DESC,output_id DESC LIMIT 1
"""
)


class PostgresManagerOperationalResults:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)

    def read(
        self, identity: AuthoringIdentity, case: ManagerCase
    ) -> ManagerOperationalResult | None:
        if (
            case.store_id is None
            or identity.tenant_id != case.tenant_id
            or identity.role not in {"owner", "hq_admin", "store_manager"}
        ):
            return None
        scope = ManagerWorkScope(case.tenant_id, case.store_id)
        try:
            actor = self._access.resolve_human(identity, scope=scope)
            with self._access.session(scope, actor) as cur:
                cur.execute(
                    "SELECT to_regclass('public.agent_manager_operational_outputs') IS NOT NULL "
                    "AND to_regclass('public.agent_manager_case_run_bindings') IS NOT NULL "
                    "AND to_regclass('public.agent_manager_deadline_sources') IS NOT NULL "
                    "AND to_regclass('public.agent_manager_morning_days') IS NOT NULL "
                    "AND to_regclass('public.agent_manager_derived_tasks') IS NOT NULL AS ready"
                )
                if cur.fetchone()["ready"] is not True:
                    return None
                cur.execute(
                    "SELECT c.version FROM manager_cases c WHERE c.tenant_id=%s AND c.store_id=%s "
                    "AND c.case_id=%s AND c.version=%s FOR SHARE",
                    (scope.tenant_id, scope.store_id, case.case_id, case.version),
                )
                if cur.fetchone() is None:
                    return None
                params = (
                    scope.tenant_id,
                    scope.store_id,
                    case.case_id,
                    identity.actor_id,
                    identity.role,
                    case.version,
                )
                cur.execute(_QUERY, params * _BRANCH_COUNT)
                rows = cur.fetchall()
                if len(rows) != 1:
                    return None
                row = rows[0]
                if not self._current_row(row, identity, case) or not (
                    row["created_at"] <= db_now(cur) < row["retained_until"]
                ):
                    return None
                return ManagerOperationalResult(
                    f"manager-operational-output:{row['output_id']}", row["body"], row["created_at"]
                )
        except (PermissionDenied, InvalidValue):
            return None

    @staticmethod
    def _current_row(
        row: Mapping[str, Any], identity: AuthoringIdentity, case: ManagerCase
    ) -> bool:
        return (
            str(row["tenant_id"]) == identity.tenant_id
            and str(row["store_id"]) == case.store_id
            and str(row["case_id"]) == case.case_id
            and str(row["owner_actor_id"]) == identity.actor_id
            and row["owner_role"] == identity.role
            and 0 < row["case_version"] <= case.version
            and isinstance(row["body"], str)
            and hashlib.sha256(row["body"].encode()).hexdigest() == row["content_sha256"]
        )


if TYPE_CHECKING:

    def _result_reader_satisfies_port(
        adapter: PostgresManagerOperationalResults,
    ) -> ManagerOperationalResultReadPort:
        return adapter
