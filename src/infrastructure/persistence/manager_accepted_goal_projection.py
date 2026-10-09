"""Current human projection of the original retained, reviewed operational goal."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import ManagerCase
from src.domain.entities.manager_intent_acceptance import ManagerAgentAcceptedIntentSnapshot
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.infrastructure.persistence.manager_intent_acceptance_repository import (
    decode_accepted_snapshot,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class PostgresManagerAcceptedGoals:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)

    def read(self, identity: ProductIdentity, case: ManagerCase) -> str | None:
        if case.store_id is None or not case.goal_ref.startswith(
            ("accepted-intent:", "manager-goal:")
        ):
            return None
        scope = ManagerWorkScope(case.tenant_id, case.store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            # Exact original receipt/link and current Case binding; an arbitrary ref
            # cannot borrow another accepted goal. Snapshot/private grants stay unchanged.
            cur.execute(
                "SELECT s.payload FROM agent_accepted_intent_snapshots s "
                "JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id "
                "AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id "
                "AND l.command_receipt_id=s.command_receipt_id "
                "JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id "
                "AND c.store_id=s.store_id "
                "WHERE c.tenant_id=%s AND c.case_id=%s AND c.store_id=%s AND c.version=%s "
                "AND c.goal_ref=%s AND c.source_ref='accepted-intent:'||s.snapshot_id::text "
                "AND (c.goal_ref=c.source_ref OR (s.producer_kind='agent' AND "
                "c.goal_ref='manager-goal:'||s.goal_id::text AND EXISTS(SELECT 1 "
                "FROM manager_goals g WHERE g.tenant_id=s.tenant_id AND g.goal_id=s.goal_id "
                "AND g.store_id=s.store_id AND g.accepted_by=s.accepted_by "
                "AND g.command_receipt_id=s.command_receipt_id "
                "AND g.producer_run_id=s.producer_run_id AND g.expires_at>clock_timestamp()))) "
                "AND s.accepted_by=%s FOR SHARE OF c",
                (
                    scope.tenant_id,
                    case.case_id,
                    scope.store_id,
                    case.version,
                    case.goal_ref,
                    identity.actor_id,
                ),
            )
            rows = cur.fetchall()
            if len(rows) != 1:
                return None
            snapshot = decode_accepted_snapshot(rows[0]["payload"])
            if (
                snapshot.scope != scope
                or snapshot.accepted_by != identity.actor_id
                or snapshot.case_id != case.case_id
                or snapshot.reviewed_payload.feature_id != case.feature_id
                or case.source_ref != f"accepted-intent:{snapshot.snapshot_id}"
                or case.goal_ref
                != (
                    f"manager-goal:{snapshot.goal_id}"
                    if isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot) and snapshot.goal_id
                    else case.source_ref
                )
                or snapshot.expires_at <= db_now(cur)
            ):
                return None
            # This is the reviewed operational summary, never the private source text.
            return snapshot.reviewed_payload.work_summary
