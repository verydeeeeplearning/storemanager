"""Atomic authority-first control for linked ManagerCase work."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.manager_case import ManagerCase, transition_manager_case
from src.domain.services.manager_authority import (
    plan_run_cancellation,
    select_case_control_target,
)
from src.domain.value_objects.manager import CancelOutcome, CaseLifecycle
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.manager_contact_links import (
    has_started_contact_work,
    read_contact_authorities,
)

ConnFactory = Callable[[], Connection]


def _ref_ids(values: tuple[str, ...], label: str) -> tuple[str, ...]:
    resolved: set[str] = set()
    for value in values:
        raw = value.rsplit(":", 1)[-1]
        try:
            resolved.add(str(UUID(raw)))
        except ValueError as exc:
            raise ManagerCaseConflict(f"linked {label} ref is not a UUID") from exc
    return tuple(sorted(resolved))


class PostgresManagerCaseControlCoordinator:
    """Change canonical authorities, then append the case transition atomically."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        cases: PostgresManagerCaseRepository | None = None,
    ) -> None:
        self._connect = conn_factory
        self._cases = cases or PostgresManagerCaseRepository(conn_factory)
        self._outbox = OutboxService(conn_factory)
        self._aggregate = PostgresAggregateSagaService(conn_factory)

    def control(
        self,
        *,
        case_id: str,
        store_id: str | None,
        scope: Any,
        command: Literal["stop", "takeover"],
        expected_version: int,
        event_id: str,
        idempotency_key: str,
        actor_ref: str,
        occurred_at: datetime,
        evidence_refs: tuple[str, ...],
    ) -> ManagerCase:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                case = self._cases.lock_in_transaction(
                    cur,
                    case_id,
                    scope,
                    store_id=store_id,
                )
                if case.version != expected_version:
                    cur.execute(
                        "SELECT 1 FROM manager_case_events WHERE tenant_id=%s "
                        "AND case_id=%s AND event_id=%s",
                        (scope.tenant_id, case_id, event_id),
                    )
                    if cur.fetchone() is not None:
                        return case
                    raise ManagerCaseConflict("manager case version conflict")

                # Case is already locked. Link creation holds the same prefix,
                # so the discovered set cannot gain new executions after this scan.
                contact = read_contact_authorities(cur, case)
                contact_started = bool(contact.run_ids) and has_started_contact_work(cur, case)
                approved = self._cancel_pending_approvals(
                    cur, case, scope, occurred_at, linked_ids=contact.approval_ids
                )
                runs_stopped = self._stop_runs(
                    cur,
                    case,
                    scope,
                    command,
                    actor_ref,
                    occurred_at,
                    linked_ids=contact.run_ids,
                )
                outbox_outcomes, outbox_approvals = self._cancel_outbox(
                    cur,
                    case,
                    scope,
                    occurred_at,
                    linked_ids=contact.outbox_ids,
                )
                cancellation_confirmed = (
                    runs_stopped
                    and not case.receipt_refs
                    and not contact_started
                    and all(outcome is CancelOutcome.CONFIRMED for outcome in outbox_outcomes)
                    and approved.issubset(outbox_approvals)
                )
                if case.lifecycle is CaseLifecycle.DETECTED and contact_started:
                    # Actual approved work has started. Preserve both legal audited
                    # transitions in this same authority cancellation transaction.
                    started = transition_manager_case(
                        case=case,
                        expected_tenant_id=scope.tenant_id,
                        expected_store_id=store_id,
                        target=CaseLifecycle.ASSESSING,
                        event_id=str(uuid5(NAMESPACE_URL, f"contact-started:{event_id}")),
                        idempotency_key=f"contact-started:{idempotency_key}",
                        actor_type="product_user",
                        actor_ref=actor_ref,
                        occurred_at=occurred_at,
                        evidence_refs=("manager-contact:canonical-started",),
                    )
                    case = self._cases.compare_and_set_in_transaction(
                        cur, started, expected_version, scope, store_id=store_id
                    )
                    expected_version = case.version
                    evidence_refs = tuple(
                        ref
                        for ref in evidence_refs
                        if ref != f"manager-case-version:{expected_version}"
                    ) + (f"manager-case-version:{expected_version + 1}",)
                target = select_case_control_target(
                    case.lifecycle,
                    command,
                    cancellation_confirmed=cancellation_confirmed,
                )
                change = transition_manager_case(
                    case=case,
                    expected_tenant_id=scope.tenant_id,
                    expected_store_id=store_id,
                    target=target,
                    event_id=event_id,
                    idempotency_key=idempotency_key,
                    actor_type="product_user",
                    actor_ref=actor_ref,
                    occurred_at=occurred_at,
                    evidence_refs=evidence_refs,
                )
                # Authority rows above deliberately precede this case snapshot/event CAS.
                return self._cases.compare_and_set_in_transaction(
                    cur,
                    change,
                    expected_version,
                    scope,
                    store_id=store_id,
                )

    @staticmethod
    def _cancel_pending_approvals(
        cur: Any,
        case: ManagerCase,
        scope: Any,
        now: datetime,
        *,
        linked_ids: tuple[str, ...] = (),
    ) -> set[str]:
        approval_ids = tuple(
            sorted(set(_ref_ids(case.approval_refs, "approval")) | set(linked_ids))
        )
        if not approval_ids:
            return set()
        cur.execute(
            "SELECT id::text,status FROM approval_requests WHERE tenant_id=%s "
            "AND id=ANY(%s::uuid[]) ORDER BY id FOR UPDATE",
            (scope.tenant_id, list(approval_ids)),
        )
        rows = list(cur.fetchall())
        found = {str(row["id"]) for row in rows}
        if found != set(approval_ids):
            raise ManagerCaseConflict("linked approval authority is missing")
        pending = [str(row["id"]) for row in rows if row["status"] == "pending"]
        if pending:
            cur.execute(
                "UPDATE approval_requests SET status='cancelled',decided_at=%s,"
                "decided_by=NULL WHERE tenant_id=%s AND id=ANY(%s::uuid[]) "
                "AND status='pending'",
                (now, scope.tenant_id, pending),
            )
            if cur.rowcount != len(pending):
                raise ManagerCaseConflict("approval cancellation lost its CAS race")
        return {str(row["id"]) for row in rows if row["status"] == "approved"}

    @staticmethod
    def _stop_runs(
        cur: Any,
        case: ManagerCase,
        scope: Any,
        command: str,
        actor_ref: str,
        now: datetime,
        *,
        linked_ids: tuple[str, ...] = (),
    ) -> bool:
        # Native operational runs keep their exact private Case binding in the
        # wakeup journal. Creation locks this Case first, so no new run can enter
        # after the control transaction's locked discovery.
        cur.execute(
            "SELECT run_id::text FROM agent_manager_wakeups WHERE tenant_id=%s "
            "AND store_id IS NOT DISTINCT FROM %s AND subject_id=%s "
            "AND kind IN ('scheduled','source_receipt','responsibility_round','morning_check',"
            "'derived_task') "
            "ORDER BY run_id",
            (scope.tenant_id, case.store_id, case.case_id),
        )
        native_ids = {str(row["run_id"]) for row in cur.fetchall()}
        run_ids = tuple(sorted(set(_ref_ids(case.run_refs, "run")) | set(linked_ids) | native_ids))
        if not run_ids:
            return True
        cur.execute(
            "SELECT run_id::text,status,run_version,lease_owner,lease_expires_at,"
            "stop_requested_at,stop_requested_run_version FROM graph_runs WHERE tenant_id=%s "
            "AND run_id=ANY(%s::uuid[]) ORDER BY run_id FOR UPDATE",
            (scope.tenant_id, list(run_ids)),
        )
        rows = list(cur.fetchall())
        if {str(row["run_id"]) for row in rows} != set(run_ids):
            raise ManagerCaseConflict("linked graph run authority is missing")
        confirmed = True
        for row in rows:
            try:
                current = RunStatus(str(row["status"]))
            except ValueError as exc:
                raise ManagerCaseConflict("linked graph run has an unknown status") from exc
            target, stopped = plan_run_cancellation(current)
            if target is None and not stopped and current is not RunStatus.CANCELLING:
                raise ManagerCaseConflict("linked graph run is not at a safe cancellation boundary")
            if target is None and stopped:
                continue
            lease_active = (
                row["lease_owner"] is not None
                and row["lease_expires_at"] is not None
                and row["lease_expires_at"] > now
            )
            if target is RunStatus.CANCELLED and current is RunStatus.CREATED and lease_active:
                # The tick worker drives a claimed mgr01 agent run while it is still
                # `created`. A live lease means the work may be executing, so request a
                # stop at its next step instead of cancelling under the worker. This
                # also keeps the producer lease that its own handover receipt is bound to.
                target = RunStatus.CANCELLING
            reason = "manager.take_over" if command == "takeover" else "manager.stop_after_step"
            if target is RunStatus.CANCELLED:
                cur.execute(
                    "UPDATE graph_runs SET status='cancelled',termination_reason='cancelled',"
                    "stop_requested_at=COALESCE(stop_requested_at,%s),"
                    "stop_reason=COALESCE(stop_reason,%s),"
                    "stop_requested_by=COALESCE(stop_requested_by,%s),"
                    "stop_requested_run_version=COALESCE(stop_requested_run_version,run_version),"
                    "stop_consumed_at=COALESCE(stop_consumed_at,%s),"
                    "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1,"
                    "updated_at=%s WHERE tenant_id=%s AND run_id=%s AND status=%s "
                    "AND run_version=%s",
                    (
                        now,
                        reason,
                        actor_ref,
                        now,
                        now,
                        scope.tenant_id,
                        row["run_id"],
                        current.value,
                        row["run_version"],
                    ),
                )
                if cur.rowcount != 1:
                    raise ManagerCaseConflict("graph run cancellation lost its CAS race")
                event = "cancelled"
            else:
                if row["stop_requested_at"] is None:
                    cur.execute(
                        "UPDATE graph_runs SET stop_requested_at=%s,stop_reason=%s,"
                        "stop_requested_by=%s,stop_requested_run_version=run_version,"
                        "run_version=run_version+1,updated_at=%s WHERE tenant_id=%s "
                        "AND run_id=%s AND status=%s AND run_version=%s "
                        "AND stop_requested_at IS NULL",
                        (
                            now,
                            reason,
                            actor_ref,
                            now,
                            scope.tenant_id,
                            row["run_id"],
                            current.value,
                            row["run_version"],
                        ),
                    )
                    if cur.rowcount != 1:
                        raise ManagerCaseConflict("graph run stop request lost its CAS race")
                if lease_active:
                    confirmed = False
                    event = "stop_requested"
                else:
                    if current is not RunStatus.CANCELLING:
                        cur.execute(
                            "UPDATE graph_runs SET status='cancelling',"
                            "run_version=run_version+1,updated_at=%s WHERE tenant_id=%s "
                            "AND run_id=%s AND status=%s AND stop_requested_at IS NOT NULL "
                            "AND stop_consumed_at IS NULL",
                            (now, scope.tenant_id, row["run_id"], current.value),
                        )
                        if cur.rowcount != 1:
                            raise ManagerCaseConflict("graph run stop boundary was lost")
                    cur.execute(
                        "UPDATE graph_runs SET status='cancelled',termination_reason='cancelled',"
                        "stop_consumed_at=%s,lease_owner=NULL,lease_expires_at=NULL,"
                        "run_version=run_version+1,updated_at=%s WHERE tenant_id=%s "
                        "AND run_id=%s AND status='cancelling' AND stop_consumed_at IS NULL",
                        (now, now, scope.tenant_id, row["run_id"]),
                    )
                    if cur.rowcount != 1:
                        raise ManagerCaseConflict("graph run stop consumption was lost")
                    event = "cancelled"
            cur.execute(
                "INSERT INTO graph_checkpoints(tenant_id,run_id,event_name,payload_ref) "
                "VALUES (%s,%s,%s,%s)",
                (
                    scope.tenant_id,
                    row["run_id"],
                    f"manager.{command}.{event}",
                    f"manager-case:{case.case_id}",
                ),
            )
        return confirmed

    def _cancel_outbox(
        self,
        cur: Any,
        case: ManagerCase,
        scope: Any,
        now: datetime,
        *,
        linked_ids: tuple[str, ...] = (),
    ) -> tuple[tuple[CancelOutcome, ...], set[str]]:
        outbox_ids = tuple(sorted(set(_ref_ids(case.outbox_refs, "outbox")) | set(linked_ids)))
        outcomes: list[CancelOutcome] = []
        approval_ids: set[str] = set()
        for outbox_id in outbox_ids:
            cur.execute(
                "SELECT job_type,approval_request_id::text FROM outbox "
                "WHERE tenant_id=%s AND id=%s FOR UPDATE",
                (scope.tenant_id, outbox_id),
            )
            row = cur.fetchone()
            if row is None:
                raise ManagerCaseConflict("linked outbox authority is missing")
            if row["approval_request_id"] is not None:
                approval_ids.add(str(row["approval_request_id"]))
            if row["job_type"] == "aggregate_saga":
                outcome = self._aggregate.request_cancel_outbox_in_transaction(
                    cur,
                    tenant_id=scope.tenant_id,
                    outbox_id=outbox_id,
                    now=now,
                )
            else:
                outcome = self._outbox.request_cancel_in_transaction(
                    cur,
                    tenant_id=scope.tenant_id,
                    outbox_id=outbox_id,
                    now=now,
                )
            outcomes.append(outcome)
        return tuple(outcomes), approval_ids


__all__ = ["PostgresManagerCaseControlCoordinator"]
