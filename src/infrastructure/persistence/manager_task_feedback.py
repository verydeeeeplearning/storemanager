"""Typed bindings share the Case note lifetime; only optional feedback uses this namespace."""

from dataclasses import asdict
from datetime import datetime
from typing import Any

from src.domain.entities.manager_task_feedback import TaskFeedbackBinding
from src.infrastructure.persistence.manager_interaction import _put

FEEDBACK_NAMESPACE = "manager_task_feedback"


def save_feedback_binding(cur: Any, binding: TaskFeedbackBinding) -> None:
    value = asdict(binding)
    value["expires_at"] = binding.expires_at.isoformat()
    _put(
        cur, binding.tenant_id, [FEEDBACK_NAMESPACE, binding.owner_actor_id], binding.note_id, value
    )


def feedback_binding(value: dict[str, Any]) -> TaskFeedbackBinding:
    fields = dict(value)
    fields["expires_at"] = datetime.fromisoformat(fields["expires_at"])
    return TaskFeedbackBinding(**fields)


def load_feedback_binding(
    cur: Any, tenant_id: str, actor_id: str, note_id: str
) -> TaskFeedbackBinding | None:
    cur.execute(
        "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
        (tenant_id, [FEEDBACK_NAMESPACE, actor_id], note_id),
    )
    row = cur.fetchone()
    return feedback_binding(row["value"]) if row else None
