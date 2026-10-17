"""Discover native staff-contact authorities from exact immutable preparations, not opaque refs."""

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
        "SELECT staff.run_id FROM manager_staff_contact_preparations staff "
        "WHERE staff.tenant_id=%s AND staff.store_id IS NOT DISTINCT FROM %s "
        "AND staff.case_id=%s ORDER BY run_id",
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
    """Only an approved native staff-contact grant whose child step actually started counts.

    Call with the Case prefix locked. Generic opaque refs never establish this
    execution evidence, and a known rolled-back child clears its started stamp.
    """
    cur.execute(
        "SELECT 1 FROM manager_staff_contact_preparations p "
        "JOIN manager_staff_contact_grants g ON g.tenant_id=p.tenant_id AND g.preparation_id=p.id "
        "JOIN approval_requests a ON a.tenant_id=g.tenant_id AND a.id=g.approval_request_id "
        "JOIN approved_action_steps s ON s.tenant_id=a.tenant_id AND s.approval_request_id=a.id "
        "WHERE p.tenant_id=%s AND p.case_id=%s AND p.store_id IS NOT DISTINCT FROM %s "
        "AND a.status='approved' AND s.started_at IS NOT NULL LIMIT 1",
        (case.tenant_id, case.case_id, case.store_id),
    )
    return cur.fetchone() is not None
