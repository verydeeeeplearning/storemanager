"""Durable, tenant-scoped tool audit sink backed by the existing audit_log table."""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from psycopg.errors import UniqueViolation

from src.domain.interfaces.ports import StateRepository, TenantScope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_EVENT_NAMESPACE = uuid.UUID("b108f65f-6429-5db8-822a-88ee539c58da")
_DURABLE_FIELDS = frozenset(
    {
        "actor_id",
        "actor_role",
        "audit_event_id",
        "category",
        "decision",
        "error_digest",
        "event",
        "payload_hash",
        "policy_version",
        "reason_code",
        "result_ref",
        "risk_tier",
        "run_id",
        "store_id",
        "success",
        "tenant_id",
        "tool_call_id",
        "tool_name",
        "tool_registry_version",
        "trace_id",
    }
)


@dataclass(frozen=True)
class RepositoryToolAuditSink:
    """Insert one immutable row per deterministic tool event; duplicate replay is idempotent."""

    repository: StateRepository

    def record(self, entry: Mapping[str, str]) -> None:
        safe = {key: str(entry[key]) for key in _DURABLE_FIELDS if key in entry}
        tenant_id = safe.get("tenant_id", "")
        event_id = safe.get("audit_event_id", "")
        tool_call_id = safe.get("tool_call_id", "")
        event = safe.get("event", "")
        if not all((tenant_id, event_id, tool_call_id, event)):
            raise ValueError("tool audit requires tenant/event/tool authority fields")
        audit_id = str(uuid.uuid5(_EVENT_NAMESPACE, event_id))
        diff_ref = json.dumps(safe, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        scope = cast(TenantScope, GucTenantScope(tenant_id))
        row: dict[str, Any] = {
            "id": audit_id,
            "tenant_id": tenant_id,
            "actor_id": _uuid_or_none(safe.get("actor_id")),
            "action": f"tool_policy.{event}",
            "target": tool_call_id,
            "diff_ref": diff_ref,
        }
        try:
            self.repository.insert("audit_log", row, scope)
        except UniqueViolation:
            existing = self.repository.query("audit_log", {"id": audit_id}, scope)
            if len(existing) != 1 or existing[0].get("diff_ref") != diff_ref:
                raise ValueError("tool audit event id collided with different payload") from None


def _uuid_or_none(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None
