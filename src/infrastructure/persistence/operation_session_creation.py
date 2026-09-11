"""Shared transaction-local creation for normal scheduling and reviewed replacement."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from psycopg.types.json import Jsonb

from src.domain.entities.operation_session import OperationSession
from src.domain.entities.work_plan import WorkPlan
from src.infrastructure.persistence.operation_session_snapshot import plan_snapshot


def insert_scheduled_session(
    cur: Any,
    *,
    plan: WorkPlan,
    session_id: str,
    store_id: str,
    business_date: date,
    due_at: datetime,
    now: datetime,
    assignments: tuple[tuple[str, str], ...],
    predecessor_session_id: str | None = None,
) -> OperationSession:
    entity = OperationSession.schedule(
        session_id=session_id,
        template=plan,
        execution_store_id=store_id,
        business_date=business_date,
        due_at=due_at,
        now=now,
        assignments=assignments,
        predecessor_session_id=predecessor_session_id,
    )
    cur.execute(
        "INSERT INTO operation_sessions(tenant_id,store_id,session_id,operation_kind,"
        "business_date,template_id,template_version,template_sha256,template_snapshot,"
        "lifecycle,opened_at,due_at,closed_at,version,created_at,updated_at,"
        "predecessor_session_id) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            entity.tenant_id,
            entity.store_id,
            entity.session_id,
            entity.operation_kind.value,
            entity.business_date,
            entity.template_id,
            entity.template_version,
            entity.template_sha256,
            Jsonb(plan_snapshot(plan)),
            entity.lifecycle.value,
            entity.opened_at,
            entity.due_at,
            entity.closed_at,
            entity.version,
            entity.created_at,
            entity.updated_at,
            predecessor_session_id,
        ),
    )
    definitions = {item.item_id: item for item in plan.items}
    for result in entity.item_results:
        item = definitions[result.item_id]
        cur.execute(
            "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,label,"
            "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
            "minimum_evidence_count,acknowledgment_required,privacy_class,assignee_id,status) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'missing')",
            (
                entity.tenant_id,
                entity.store_id,
                entity.session_id,
                item.item_id,
                item.label,
                item.required_role,
                item.due_offset_minutes,
                item.severity_on_miss,
                [kind.value for kind in item.evidence_rule.allowed_kinds],
                item.evidence_rule.minimum_count,
                item.evidence_rule.acknowledgment_required,
                item.privacy_class,
                result.assignee_id,
            ),
        )
    return entity
