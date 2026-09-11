"""Versioned WorkPlan execution snapshots; legacy array snapshots remain readable."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.declaration_inbox import _snapshot
from src.infrastructure.persistence.work_plan_repository import _plan


def plan_snapshot(plan: WorkPlan) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "canonical_body": plan.canonical_payload(),
        "tenant_id": plan.tenant_id,
        "effective_from": plan.effective_from.isoformat(),
        "created_by": plan.created_by,
    }


def frozen_plan(parent: dict[str, Any]) -> WorkPlan | None:
    snapshot = parent["template_snapshot"]
    if isinstance(snapshot, list):
        return None
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 1:
        raise InvalidValue("unknown operation declaration snapshot version")
    body = snapshot["canonical_body"]
    items = [
        {
            **item,
            "allowed_evidence_kinds": item["allowed_kinds"],
            "minimum_evidence_count": item["minimum_count"],
            "depends_on": item.get("depends_on", []),
        }
        for item in body["items"]
    ]
    plan = _plan(
        {
            **body,
            "store_id": body.get("store_id"),
            "tenant_id": snapshot["tenant_id"],
            "effective_from": datetime.fromisoformat(snapshot["effective_from"]),
            "created_by": snapshot["created_by"],
        },
        items,
        body,
        body.get("gates", []),
    )
    if (
        plan.tenant_id != str(parent["tenant_id"])
        or plan.template_id != str(parent["template_id"])
        or plan.version != parent["template_version"]
        or plan.operation_kind != parent["operation_kind"]
        or (plan.store_id is not None and plan.store_id != str(parent["store_id"]))
        or plan.content_sha256 != parent["template_sha256"]
        or plan.canonical_payload() != body
    ):
        raise InvalidValue("operation snapshot does not match its immutable declaration pin")
    return plan


def plan_view(plan: WorkPlan) -> dict[str, Any]:
    return _snapshot(plan)
