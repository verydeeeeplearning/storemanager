"""Read and stop native repeating responsibilities for the store's managers.

PLAN_70 Phase 7.3. Every store-management role may read the shared metadata and stop; only the
original acceptor sees the reviewed work text (the snapshot table is private to that actor).
A stop is one transaction in the lock order parent -> Cases (sorted) -> promises -> runs:
version/epoch CAS, repeating promise cancelled, in-flight round runs stopped with the existing
helper, Case transitions and an audit row. A responsibility never resumes; a new review has to be
accepted instead.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from src.domain.entities.manager_case import ManagerCase, transition_manager_case
from src.domain.entities.manager_intent import ManagerIntentPayload
from src.domain.entities.manager_native_responsibility import (
    NativeResponsibility,
    NativeResponsibilityState,
    resume_native_responsibility,
    stop_native_responsibility,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.wakeup_commitment import RESPONSIBILITY_ROUND, cancel_wakeup
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_native_responsibility import (
    NativeResponsibilityReview,
    NativeResponsibilityView,
    NativeRoundView,
)
from src.domain.services.manager_authority import select_case_control_target
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_native_responsibilities import (
    PARENT_COLUMNS,
    decode_native_responsibility,
)
from src.infrastructure.persistence.manager_repository_access import (
    PostgresManagerRepositoryAccess,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.persistence.wakeup_repository import COMMITMENT_COLUMNS, decode_commitment
from src.infrastructure.runtime.manager_case_control import PostgresManagerCaseControlCoordinator

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_native_responsibility import (
        ManagerNativeResponsibilityControlsPort,
    )

STOP_REASON = "responsibility_stopped"
_RECENT_ROUNDS = 10
_STOPPABLE = frozenset(
    {
        CaseLifecycle.DETECTED,
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.AWAITING_APPROVAL,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.MONITORING,
        CaseLifecycle.FAILED,
    }
)


class PostgresManagerNativeResponsibilityControls:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._cases = PostgresManagerCaseRepository(conn_factory)
        self._coordinator = PostgresManagerCaseControlCoordinator(conn_factory, cases=self._cases)

    # --- reads -------------------------------------------------------------------------------

    def list(self, identity: Any, *, store_id: str) -> tuple[NativeResponsibilityView, ...]:
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            now = db_now(cur)
            cur.execute(
                f"SELECT {PARENT_COLUMNS} FROM agent_manager_native_responsibilities "
                "WHERE tenant_id=%s AND store_id=%s ORDER BY created_at DESC,responsibility_id "
                "LIMIT 50",
                (identity.tenant_id, store_id),
            )
            parents = [decode_native_responsibility(row) for row in cur.fetchall()]
            return tuple(
                self._view(cur, parent, now, actor_id=identity.actor_id, detail=False)
                for parent in parents
            )

    def get(
        self, identity: Any, responsibility_id: str, *, store_id: str
    ) -> NativeResponsibilityView:
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            parent = self._parent(cur, identity.tenant_id, store_id, responsibility_id)
            return self._view(cur, parent, db_now(cur), actor_id=identity.actor_id, detail=True)

    def resume(
        self, identity: Any, responsibility_id: str, *, store_id: str
    ) -> NativeResponsibilityView:
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            parent = self._parent(cur, identity.tenant_id, store_id, responsibility_id)
        resume_native_responsibility(parent)  # always refuses
        raise AssertionError("a responsibility cannot resume")  # pragma: no cover

    # --- stop --------------------------------------------------------------------------------

    def stop(
        self,
        identity: Any,
        responsibility_id: str,
        *,
        store_id: str,
        expected_version: int,
        expected_stop_epoch: int,
        idempotency_key: str,
    ) -> NativeResponsibilityView:
        key = idempotency_key.strip() if isinstance(idempotency_key, str) else ""
        if not 1 <= len(key) <= 200:
            raise InvalidValue("a responsibility stop needs its idempotency key")
        UUID(responsibility_id)
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            # 1. parent (exclusive). A round admission holds the same first lock.
            cur.execute(
                f"SELECT {PARENT_COLUMNS} FROM agent_manager_native_responsibilities "
                "WHERE tenant_id=%s AND store_id=%s AND responsibility_id=%s FOR UPDATE",
                (identity.tenant_id, store_id, responsibility_id),
            )
            row = cur.fetchone()
            if row is None:
                raise PermissionDenied("responsibility is unavailable to this actor")
            parent = decode_native_responsibility(row)
            if (
                parent.state is NativeResponsibilityState.STOPPED
                and row["stop_idempotency_key"] == key
                and str(row["stopped_by"]) == identity.actor_id
            ):
                return self._view(cur, parent, db_now(cur), actor_id=identity.actor_id, detail=True)
            now = db_now(cur)
            stopped = stop_native_responsibility(
                parent,
                expected_version=expected_version,
                expected_stop_epoch=expected_stop_epoch,
                now=now,
            )
            cur.execute(
                "UPDATE agent_manager_native_responsibilities SET state='stopped',version=%s,"
                "stop_epoch=%s,stopped_at=%s,stopped_by=%s,stop_idempotency_key=%s,updated_at=%s "
                "WHERE tenant_id=%s AND responsibility_id=%s AND version=%s AND stop_epoch=%s "
                "AND state='active'",
                (
                    stopped.version,
                    stopped.stop_epoch,
                    now,
                    identity.actor_id,
                    key,
                    now,
                    identity.tenant_id,
                    responsibility_id,
                    parent.version,
                    parent.stop_epoch,
                ),
            )
            if cur.rowcount != 1:
                raise ManagerContractConflict("responsibility changed before it could be stopped")
            # 2. Cases (sorted) and their in-flight runs, then 3. the repeating promise.
            self._stop_cases(cur, parent, scope, identity.actor_id, key, now)
            self._cancel_promises(cur, parent, now)
            cur.execute(
                "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (
                    str(
                        uuid5(
                            NAMESPACE_URL,
                            f"{identity.tenant_id}:native-responsibility-stop:{responsibility_id}"
                            f":{stopped.stop_epoch}",
                        )
                    ),
                    identity.tenant_id,
                    identity.actor_id,
                    "manager.responsibility.stop",
                    responsibility_id,
                    json.dumps({"stop_epoch": stopped.stop_epoch}),
                ),
            )
            return self._view(cur, stopped, now, actor_id=identity.actor_id, detail=True)

    def _cancel_promises(self, cur: Any, parent: NativeResponsibility, now: datetime) -> None:
        cur.execute(
            f"SELECT {COMMITMENT_COLUMNS} FROM agent_wakeup_commitments WHERE tenant_id=%s "
            "AND subject_kind='responsibility' AND subject_id=%s AND purpose=%s "
            "AND status='active' ORDER BY commitment_id FOR UPDATE",
            (parent.tenant_id, parent.responsibility_id, RESPONSIBILITY_ROUND),
        )
        for row in cur.fetchall():
            closed = cancel_wakeup(decode_commitment(row), reason_code=STOP_REASON, now=now)
            cur.execute(
                "UPDATE agent_wakeup_commitments SET status=%s,closed_at=%s,version=%s,"
                "reason_code=%s WHERE tenant_id=%s AND commitment_id=%s AND version=%s "
                "AND status='active'",
                (
                    closed.status.value,
                    closed.closed_at,
                    closed.version,
                    closed.reason_code,
                    closed.tenant_id,
                    closed.commitment_id,
                    closed.version - 1,
                ),
            )
            if cur.rowcount != 1:
                raise ManagerContractConflict("the repeating promise changed concurrently")

    def _stop_cases(
        self,
        cur: Any,
        parent: NativeResponsibility,
        scope: ManagerWorkScope,
        actor_id: str,
        key: str,
        now: datetime,
    ) -> None:
        cur.execute(
            "SELECT child_case_id::text AS case_id FROM agent_manager_native_rounds "
            "WHERE tenant_id=%s AND responsibility_id=%s",
            (parent.tenant_id, parent.responsibility_id),
        )
        case_ids = sorted({parent.origin_case_id, *(str(row["case_id"]) for row in cur.fetchall())})
        for case_id in case_ids:
            case = self._cases.lock_in_transaction(cur, case_id, scope, store_id=parent.store_id)
            if case.lifecycle not in _STOPPABLE:
                continue
            self._stop_case(cur, case, scope, parent, actor_id, key, now)

    def _stop_case(
        self,
        cur: Any,
        case: ManagerCase,
        scope: ManagerWorkScope,
        parent: NativeResponsibility,
        actor_id: str,
        key: str,
        now: datetime,
    ) -> None:
        coordinator = self._coordinator
        approved = coordinator._cancel_pending_approvals(cur, case, scope, now)
        runs_stopped = coordinator._stop_runs(cur, case, scope, "stop", actor_id, now)
        outcomes, outbox_approvals = coordinator._cancel_outbox(cur, case, scope, now)
        confirmed = (
            runs_stopped
            and not case.receipt_refs
            and all(outcome.value == "confirmed" for outcome in outcomes)
            and approved.issubset(outbox_approvals)
        )
        base = f"native-stop:{parent.responsibility_id}:e{parent.stop_epoch + 1}:{case.case_id}"
        version = case.version
        if case.lifecycle is CaseLifecycle.DETECTED and not confirmed:
            # Work may still be running: keep both legal transitions instead of a false cancel.
            assessing = transition_manager_case(
                case=case,
                expected_tenant_id=scope.tenant_id,
                expected_store_id=scope.store_id,
                target=CaseLifecycle.ASSESSING,
                event_id=str(uuid5(NAMESPACE_URL, f"{base}:assessing")),
                idempotency_key=f"{base}:assessing:{key}",
                actor_type="product_user",
                actor_ref=actor_id,
                occurred_at=now,
                evidence_refs=(
                    "manager-control:stop",
                    f"manager-case-version:{version + 1}",
                    f"native-responsibility:{parent.responsibility_id}",
                ),
            )
            case = self._cases.compare_and_set_in_transaction(
                cur, assessing, version, scope, store_id=scope.store_id
            )
            version = case.version
        target = select_case_control_target(
            case.lifecycle, "stop", cancellation_confirmed=confirmed
        )
        change = transition_manager_case(
            case=case,
            expected_tenant_id=scope.tenant_id,
            expected_store_id=scope.store_id,
            target=target,
            event_id=str(uuid5(NAMESPACE_URL, f"{base}:stop")),
            idempotency_key=f"{base}:stop:{key}",
            actor_type="product_user",
            actor_ref=actor_id,
            occurred_at=now,
            evidence_refs=(
                "manager-control:stop",
                f"manager-case-version:{version + 1}",
                f"native-responsibility:{parent.responsibility_id}",
            ),
        )
        self._cases.compare_and_set_in_transaction(
            cur, change, version, scope, store_id=scope.store_id
        )

    # --- views -------------------------------------------------------------------------------

    @staticmethod
    def _parent(
        cur: Any, tenant_id: str, store_id: str, responsibility_id: str
    ) -> NativeResponsibility:
        UUID(responsibility_id)
        cur.execute(
            f"SELECT {PARENT_COLUMNS} FROM agent_manager_native_responsibilities "
            "WHERE tenant_id=%s AND store_id=%s AND responsibility_id=%s",
            (tenant_id, store_id, responsibility_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("responsibility is unavailable to this actor")
        return decode_native_responsibility(row)

    def _view(
        self,
        cur: Any,
        parent: NativeResponsibility,
        now: datetime,
        *,
        actor_id: str,
        detail: bool,
    ) -> NativeResponsibilityView:
        cur.execute(
            "SELECT due_at FROM agent_wakeup_commitments WHERE tenant_id=%s "
            "AND subject_kind='responsibility' AND subject_id=%s AND purpose=%s "
            "AND status='active'",
            (parent.tenant_id, parent.responsibility_id, RESPONSIBILITY_ROUND),
        )
        promise = cur.fetchone()
        cur.execute(
            "SELECT r.round_id::text AS round_id,r.ordinal,r.slot_at,r.business_date,"
            "r.child_case_id::text AS child_case_id,c.lifecycle FROM agent_manager_native_rounds r "
            "JOIN manager_cases c ON c.tenant_id=r.tenant_id AND c.case_id=r.child_case_id "
            "WHERE r.tenant_id=%s AND r.responsibility_id=%s "
            "ORDER BY r.stop_epoch DESC,r.ordinal DESC LIMIT %s",
            (parent.tenant_id, parent.responsibility_id, _RECENT_ROUNDS),
        )
        rounds = tuple(
            NativeRoundView(
                row["round_id"],
                row["ordinal"],
                row["slot_at"],
                row["business_date"],
                row["child_case_id"],
                str(row["lifecycle"]),
            )
            for row in cur.fetchall()
        )
        is_acceptor = parent.accepted_by == actor_id
        review = self._review(cur, parent) if detail and is_acceptor else None
        phase: Literal["running", "ended", "stopped"]
        if parent.state is NativeResponsibilityState.STOPPED:
            phase = "stopped"
        elif not parent.is_open(now):
            phase = "ended"
        else:
            phase = "running"
        return NativeResponsibilityView(
            responsibility_id=parent.responsibility_id,
            store_id=parent.store_id,
            feature_id=parent.feature_id,
            state=parent.state.value,
            phase=phase,
            version=parent.version,
            stop_epoch=parent.stop_epoch,
            starts_at=parent.schedule.starts_at,
            ends_at=parent.schedule.ends_at,
            recurrence_seconds=parent.schedule.recurrence_seconds,
            created_at=parent.created_at,
            next_round_at=promise["due_at"] if promise is not None else None,
            last_round_at=rounds[0].slot_at if rounds else None,
            stopped_at=parent.stopped_at,
            rounds=rounds if detail else (),
            review=review,
            can_view_review=is_acceptor,
        )

    @staticmethod
    def _review(cur: Any, parent: NativeResponsibility) -> NativeResponsibilityReview | None:
        cur.execute(
            "SELECT payload FROM agent_accepted_intent_snapshots WHERE tenant_id=%s "
            "AND snapshot_id=%s AND accepted_by=%s",
            (parent.tenant_id, parent.snapshot_id, parent.accepted_by),
        )
        row = cur.fetchone()
        if row is None:
            return None
        payload: ManagerIntentPayload = decode_accepted_snapshot(row["payload"]).reviewed_payload
        contract = payload.completion_contract
        conditions = [
            f"{label}:{value}"
            for label, values in (
                ("fact", contract.required_facts),
                ("internal_write", contract.required_internal_writes),
                ("approval", contract.required_approvals),
                ("external_receipt", contract.required_external_receipts),
            )
            for value in sorted(values)
        ]
        # Rounds never wait for an owner confirmation, so an older snapshot's flag is not shown.
        return NativeResponsibilityReview(payload.work_summary, tuple(conditions))


if TYPE_CHECKING:

    def _controls_conformance(
        adapter: PostgresManagerNativeResponsibilityControls,
    ) -> ManagerNativeResponsibilityControlsPort:
        return adapter
