"""Discover contact authorities from exact immutable preparation links, not opaque refs."""

from dataclasses import dataclass
from typing import Any

from src.domain.entities.manager_case import ManagerCase
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict


@dataclass(frozen=True)
class ContactAuthorities:
    run_ids: tuple[str, ...] = ()
    approval_ids: tuple[str, ...] = ()
    outbox_ids: tuple[str, ...] = ()


def read_contact_authorities(cur: Any, case: ManagerCase) -> ContactAuthorities:
    cur.execute(
        "SELECT link.run_id FROM manager_vacancy_contact_runtime_links link "
        "JOIN manager_vacancy_contact_preparations prep ON prep.tenant_id=link.tenant_id "
        "AND prep.id=link.preparation_id WHERE prep.tenant_id=%s "
        "AND prep.store_id IS NOT DISTINCT FROM %s AND prep.case_id=%s ORDER BY link.run_id",
        (case.tenant_id, case.store_id, case.case_id),
    )
    runs = tuple(str(row["run_id"]) for row in cur.fetchall())
    if not runs:
        return ContactAuthorities()
    cur.execute(
        "SELECT id,store_id FROM approval_requests WHERE tenant_id=%s "
        "AND run_id=ANY(%s::uuid[]) ORDER BY id",
        (case.tenant_id, list(runs)),
    )
    approvals = cur.fetchall()
    if any(str(row["store_id"]) != case.store_id for row in approvals):
        raise ManagerCaseConflict("contact approval store differs from its immutable run link")
    approval_ids = tuple(str(row["id"]) for row in approvals)
    cur.execute(
        "SELECT id FROM outbox WHERE tenant_id=%s "
        "AND (approval_request_id=ANY(%s::uuid[]) OR run_id=ANY(%s::uuid[])) ORDER BY id",
        (case.tenant_id, list(approval_ids), list(runs)),
    )
    return ContactAuthorities(runs, approval_ids, tuple(str(row["id"]) for row in cur.fetchall()))


def has_started_contact_work(cur: Any, case: ManagerCase) -> bool:
    """Only an actual immutable linked, approved and consumed contact child counts.

    Call with the Case prefix locked. Generic opaque refs never establish this
    execution evidence, and a known rolled-back child clears its started stamp.
    """
    cur.execute(
        "SELECT 1 FROM manager_vacancy_contact_preparations p "
        "JOIN manager_vacancy_contact_runtime_links l ON l.tenant_id=p.tenant_id "
        "AND l.preparation_id=p.id JOIN approval_requests a ON a.tenant_id=l.tenant_id "
        "AND a.run_id=l.run_id JOIN approved_action_steps s ON s.tenant_id=a.tenant_id "
        "AND s.approval_request_id=a.id JOIN outbox o ON o.tenant_id=s.tenant_id "
        "AND o.id=s.aggregate_outbox_id AND o.approval_request_id=a.id "
        "WHERE p.tenant_id=%s AND p.case_id=%s AND p.store_id IS NOT DISTINCT FROM %s "
        "AND a.status='approved' AND a.target_kind='schedule_vacancy_inquire' "
        "AND a.aggregate_payload_hash=p.aggregate_payload_hash "
        "AND a.aggregate_steps=p.aggregate_steps "
        "AND a.manager_contact_preview=p.manager_contact_preview "
        "AND a.manager_contact_semantic_hash=p.manager_contact_semantic_hash "
        "AND s.started_at IS NOT NULL AND s.tool_name='manager_vacancy_contact' "
        "AND s.tool_schema_hash='schema:manager-vacancy-contact:v1' AND s.risk_tier='R3' "
        "AND s.payload_hash=p.aggregate_steps->s.step_index->>'payload_hash' "
        "AND s.payload_ref=p.aggregate_steps->s.step_index->>'payload_ref' "
        "AND s.idempotency_key=p.aggregate_steps->s.step_index->>'idempotency_key' "
        "AND o.job_type='aggregate_saga' AND EXISTS (SELECT 1 FROM graph_resumes nonce "
        "WHERE nonce.tenant_id=a.tenant_id AND nonce.approval_request_id=a.id "
        "AND nonce.consumed_at IS NOT NULL) LIMIT 1",
        (case.tenant_id, case.case_id, case.store_id),
    )
    return cur.fetchone() is not None
