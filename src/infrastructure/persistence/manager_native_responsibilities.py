"""Adopt a human-accepted native responsibility as a parent with its first repeating promise.

PLAN_70 Phase 7.1. The signed snapshot, its review hash, command receipt, link and origin Case are
only read. The parent is a separate record keyed by the snapshot, so the acceptance hook and the
bounded backlog pass converge on one parent and one first promise. Lock order is parent first.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.rows import dict_row

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_native_responsibility import (
    NativeResponsibility,
    NativeResponsibilityState,
    first_wakeup_due_at,
)
from src.domain.entities.manager_recurring_intent import (
    ManagerRecurringIntentPayload,
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.wakeup_commitment import (
    RESPONSIBILITY_ROUND,
    WakeupSubjectKind,
    schedule_wakeup,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_native_responsibility import (
        ManagerNativeResponsibilityAdoptionPort,
    )
    from src.infrastructure.persistence.manager_agent_operational_sources import (
        PostgresManagerAgentOperationalSources,
    )

PARENT_COLUMNS = (
    "tenant_id,responsibility_id,snapshot_id,origin_case_id,store_id,accepted_by,acting_for_role,"
    "feature_id,starts_at,ends_at,recurrence_seconds,restart_mode,expires_at,state,version,"
    "stop_epoch,stopped_at,stopped_by,stop_idempotency_key,created_at,updated_at"
)


def decode_native_responsibility(row: dict[str, Any]) -> NativeResponsibility:
    return NativeResponsibility(
        tenant_id=str(row["tenant_id"]),
        snapshot_id=str(row["snapshot_id"]),
        origin_case_id=str(row["origin_case_id"]),
        store_id=str(row["store_id"]),
        accepted_by=str(row["accepted_by"]),
        acting_for_role=row["acting_for_role"],
        feature_id=row["feature_id"],
        schedule=ManagerResponsibilitySchedule(
            starts_at=row["starts_at"],
            ends_at=row["ends_at"],
            recurrence_seconds=row["recurrence_seconds"],
            restart_mode=ResponsibilityRestartMode(row["restart_mode"]),
        ),
        expires_at=row["expires_at"],
        created_at=row["created_at"],
        state=NativeResponsibilityState(row["state"]),
        version=row["version"],
        stop_epoch=row["stop_epoch"],
        stopped_at=row["stopped_at"],
    )


class PostgresManagerNativeResponsibilities:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        operational_sources: PostgresManagerAgentOperationalSources,
        ledger: PostgresWakeupLedger,
    ) -> None:
        self._connect, self._sources, self._ledger = conn_factory, operational_sources, ledger

    def _bind_acceptor(self, cur: Any, access: ConversationAccess) -> None:
        """Private snapshot RLS needs the canonical current membership, also on recovery."""
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(cur.connection)
        cur.execute(
            "SELECT id::text,store_id::text AS store_id FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "AND (role IN ('owner','hq_admin') OR store_id=ANY(%s::uuid[])) "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (access.tenant_id, access.actor_id, access.role, sorted(access.authorized_store_ids)),
        )
        membership = cur.fetchone()
        if membership is None:
            raise PermissionDenied(
                "responsibility adoption requires its current original membership"
            )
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

    @staticmethod
    def _by_snapshot(cur: Any, tenant_id: str, snapshot_id: str) -> NativeResponsibility | None:
        cur.execute(
            f"SELECT {PARENT_COLUMNS} FROM agent_manager_native_responsibilities "
            "WHERE tenant_id=%s AND snapshot_id=%s",
            (tenant_id, snapshot_id),
        )
        row = cur.fetchone()
        return decode_native_responsibility(row) if row is not None else None

    def adopt_in_transaction(
        self, cur: Any, *, snapshot_id: str, access: ConversationAccess
    ) -> NativeResponsibility | None:
        """The exact signed responsibility is already the human command; no new approval."""
        UUID(snapshot_id)
        self._bind_acceptor(cur, access)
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
            raise PermissionDenied(
                "responsibility adoption needs its actual signed private command"
            )
        snapshot = decode_accepted_snapshot(row["payload"])
        declaration = (snapshot.reviewed_payload.tool_arguments or {}).get(
            "autonomous_declaration", {}
        )
        if declaration.get("kind") != "responsibility":
            return None
        payload = snapshot.reviewed_payload
        if not isinstance(payload, ManagerRecurringIntentPayload):
            raise InvalidValue("a responsibility acceptance carries its typed recurring review")
        store_id, case_id = str(row["store_id"]), str(row["case_id"])
        require_store_in_scope(cur, access, store_id)
        if (
            snapshot.case_id != case_id
            or snapshot.scope.tenant_id != access.tenant_id
            or snapshot.scope.store_id != store_id
            or snapshot.accepted_by != access.actor_id
        ):
            raise PermissionDenied("responsibility differs from its exact signed acceptance")
        existing = self._by_snapshot(cur, access.tenant_id, snapshot_id)
        if existing is not None:
            return existing
        now = db_now(cur)  # Caller clocks never create scheduling authority.
        schedule = payload.schedule
        first_due = first_wakeup_due_at(schedule, now=now)
        if snapshot.expires_at <= now or first_due >= schedule.ends_at:
            return None  # The reviewed window is over; nothing is left to adopt.
        parent = NativeResponsibility(
            tenant_id=access.tenant_id,
            snapshot_id=snapshot_id,
            origin_case_id=case_id,
            store_id=store_id,
            accepted_by=access.actor_id,
            acting_for_role=access.role,
            feature_id=payload.feature_id,
            schedule=schedule,
            expires_at=snapshot.expires_at,
            created_at=now,
        )
        cur.execute(
            f"INSERT INTO agent_manager_native_responsibilities({PARENT_COLUMNS}) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,NULL,%s,%s)",
            (
                parent.tenant_id,
                parent.responsibility_id,
                parent.snapshot_id,
                parent.origin_case_id,
                parent.store_id,
                parent.accepted_by,
                parent.acting_for_role,
                parent.feature_id,
                schedule.starts_at,
                schedule.ends_at,
                schedule.recurrence_seconds,
                schedule.restart_mode.value,
                parent.expires_at,
                parent.state.value,
                parent.version,
                parent.stop_epoch,
                now,
                now,
            ),
        )
        change = schedule_wakeup(
            current=None,
            tenant_id=access.tenant_id,
            commitment_id=parent.first_commitment_id,
            subject_kind=WakeupSubjectKind.RESPONSIBILITY,
            subject_id=parent.responsibility_id,
            store_id=store_id,
            purpose=RESPONSIBILITY_ROUND,
            due_at=first_due,
            recurrence_seconds=schedule.recurrence_seconds,
            source_ref=parent.first_source_ref,
            reason_code="native_responsibility_adopted",
            created_by=access.actor_id,
            now=now,
        )
        self._ledger._apply(cur, change)
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (
                str(
                    uuid5(NAMESPACE_URL, f"{access.tenant_id}:native-responsibility:{snapshot_id}")
                ),
                access.tenant_id,
                access.actor_id,
                "manager.responsibility.adopt",
                parent.responsibility_id,
                json.dumps({"snapshot_id": snapshot_id}),
            ),
        )
        return parent

    def adopt_pending(self, tenant_id: str, *, limit: int = 100) -> tuple[tuple[str, str], ...]:
        """Bounded backlog pass: find unadopted snapshots, then re-enter each acceptor's scope."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("responsibility adoption must be bounded")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM app.pending_native_responsibilities(%s,%s)", (tenant_id, limit)
                )
                rows = cur.fetchall()
        outcomes: list[tuple[str, str]] = []
        for row in rows:
            snapshot_id = str(row["snapshot_id"])
            try:
                access = self._sources._access.resolve(
                    _product_identity(
                        tenant_id, str(row["accepted_by"]), row["role"], str(row["store_id"])
                    )
                )
                if (
                    access.tenant_id != tenant_id
                    or access.actor_id != str(row["accepted_by"])
                    or access.role != row["role"]
                    or str(row["store_id"]) not in access.authorized_store_ids
                ):
                    raise PermissionDenied("adoption lookup cannot replace the original scope")
                with self._connect() as conn, conn.transaction():
                    GucTenantScope(tenant_id, access.actor_id, access.role).apply(conn)
                    with conn.cursor(row_factory=dict_row) as cur:
                        adopted = self.adopt_in_transaction(
                            cur, snapshot_id=snapshot_id, access=access
                        )
                outcomes.append((snapshot_id, "adopted" if adopted else "skipped"))
            except (InvalidValue, PermissionDenied, ManagerContractConflict):
                outcomes.append((snapshot_id, "failed"))
        return tuple(outcomes)


def _product_identity(tenant_id: str, actor_id: str, role: Any, store_id: str) -> Any:
    from src.application.use_cases.product_actions import ProductIdentity

    return ProductIdentity(tenant_id, actor_id, role, store_id)


if TYPE_CHECKING:

    def _adoption_conformance(
        adapter: PostgresManagerNativeResponsibilities,
    ) -> ManagerNativeResponsibilityAdoptionPort:
        return adapter
