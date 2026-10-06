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
