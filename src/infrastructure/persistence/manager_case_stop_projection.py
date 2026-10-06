"""Tenant-scoped, read-only authority evidence for the U05 stop display."""

from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row

from src.domain.entities.manager_case import CaseEvent, ManagerCase
from src.domain.services.manager_case_stop_progress import StopProgress, project_stop_progress
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_contact_links import read_contact_authorities


def _ids(refs: tuple[str, ...]) -> list[str]:
    result = []
    for ref in refs:
        try:
            result.append(str(UUID(ref.rsplit(":", 1)[-1])))
        except ValueError:
            continue
    return sorted(set(result))


def read_case_stop_progress(
    connect: Callable[[], Any],
    case: ManagerCase,
    scope: Any,
    *,
    requested: bool = False,
    events: tuple[CaseEvent, ...] = (),
) -> StopProgress:
    if case.lifecycle not in {CaseLifecycle.CANCELLED, CaseLifecycle.NEEDS_TAKEOVER}:
        return project_stop_progress(requested=False)
    run_ids, outbox_ids = _ids(case.run_refs), _ids(case.outbox_refs)
    reset_at: datetime | None = None
    if events:
        requested, reset_at = _current_stop_request(events, case.version)
    with connect() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            contact = read_contact_authorities(cur, case)
            expected_runs = len(case.run_refs) + len(set(contact.run_ids) - set(run_ids))
            expected_outboxes = len(case.outbox_refs) + len(
                set(contact.outbox_ids) - set(outbox_ids)
            )
            run_ids = sorted(set(run_ids) | set(contact.run_ids))
            outbox_ids = sorted(set(outbox_ids) | set(contact.outbox_ids))
            cur.execute(
                "SELECT status,stop_requested_at,stop_reason FROM graph_runs "
                "WHERE tenant_id=%s AND store_id IS NOT DISTINCT FROM %s "
                "AND run_id=ANY(%s::uuid[])",
                (case.tenant_id, case.store_id, run_ids),
            )
            runs = cur.fetchall()
            cur.execute(
                "SELECT o.id,o.status,o.cancel_requested_at FROM outbox o "
                "LEFT JOIN approval_requests a ON a.tenant_id=o.tenant_id "
                "AND a.id=o.approval_request_id "
                "LEFT JOIN graph_runs ar ON ar.tenant_id=a.tenant_id AND ar.run_id=a.run_id "
                "LEFT JOIN graph_runs r ON r.tenant_id=o.tenant_id AND r.run_id=o.run_id "
                "WHERE o.tenant_id=%s AND o.id=ANY(%s::uuid[]) "
                "AND COALESCE(a.store_id,ar.store_id,r.store_id) IS NOT DISTINCT FROM %s "
                "AND (ar.run_id IS NULL OR ar.store_id IS NOT DISTINCT FROM %s) "
                "AND (r.run_id IS NULL OR r.store_id IS NOT DISTINCT FROM %s)",
                (case.tenant_id, outbox_ids, case.store_id, case.store_id, case.store_id),
            )
            outboxes = cur.fetchall()
            cur.execute(
                "SELECT CASE WHEN s.approval_request_id=o.approval_request_id THEN s.status "
                "ELSE 'authority_missing' END AS status, "
                "CASE WHEN s.approval_request_id=o.approval_request_id THEN s.receipt_ref "
                "END AS receipt_ref FROM approved_action_steps s "
                "JOIN outbox o ON o.tenant_id=s.tenant_id AND o.id=s.aggregate_outbox_id "
                "WHERE s.tenant_id=%s AND s.aggregate_outbox_id=ANY(%s::uuid[])",
                (case.tenant_id, [str(row["id"]) for row in outboxes]),
            )
            steps = cur.fetchall()
    requested = (
        requested
        or case.lifecycle is CaseLifecycle.CANCELLED
        or any(
            row["stop_requested_at"] is not None
            and (reset_at is None or row["stop_requested_at"] > reset_at)
            and row["stop_reason"] in {"manager.stop_after_step", "manager.take_over"}
            for row in runs
        )
        or any(
            row["cancel_requested_at"] is not None
            and (reset_at is None or row["cancel_requested_at"] > reset_at)
            for row in outboxes
        )
    )
    return project_stop_progress(
        requested=requested,
        pending_runs=sum(row["status"] not in {"completed", "cancelled", "failed"} for row in runs),
        outbox_statuses=(
            *tuple(row["status"] for row in outboxes),
            *("outcome_unknown" for row in steps if row["status"] == "outcome_unknown"),
        ),
        has_receipts=bool(case.receipt_refs)
        or any(row["status"] == "completed" and row["receipt_ref"] for row in steps),
        authority_missing=len(runs) != expected_runs
        or len(outboxes) != expected_outboxes
        or any(row["status"] == "authority_missing" for row in steps),
    )


def _current_stop_request(
    events: tuple[CaseEvent, ...], version: int
) -> tuple[bool, datetime | None]:
    resets = [
        event
        for event in events
        if event.event_type
        in {
            "case.monitoring_resumed",
            "case.plan_revised",
            "case.reopened",
            "case.assigned",
            "case.acknowledged",
            "case.manual_result_attested",
        }
    ]
    reset_at = max((event.occurred_at for event in resets), default=None)

    def event_version(event: CaseEvent) -> int:
        for ref in reversed(event.evidence_refs):
            if ref.startswith("manager-case-version:"):
                try:
                    value = int(ref.rsplit(":", 1)[-1])
                except ValueError:
                    return 0
                return value if 0 < value <= version else 0
        return 0

    reset_version = max((event_version(event) for event in resets), default=0)
    legacy_resets = any(event_version(event) == 0 for event in resets)
    for event in events:
        if event.event_type != "case.lifecycle_transitioned" or not any(
            ref in {"manager-control:stop", "manager-control:takeover"}
            for ref in event.evidence_refs
        ):
            continue
        control_version = event_version(event)
        if control_version and reset_version and not legacy_resets:
            if control_version > reset_version:
                return True, reset_at
        elif reset_at is None or event.occurred_at > reset_at:
            return True, reset_at
    return False, reset_at
