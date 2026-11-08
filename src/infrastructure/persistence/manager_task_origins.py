"""Private ancestry is shared by settings and original-conversation projections."""

from typing import Any

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied


def retained_task_origin(
    cur: Any, access: ConversationAccess, *, store_id: str, case_id: str
) -> Any | None:
    cur.execute(
        "SELECT * FROM app.manager_task_origin(%s,%s,%s,%s)",
        (access.tenant_id, store_id, case_id, access.actor_id),
    )
    rows = cur.fetchall()
    if len(rows) > 1:
        raise PermissionDenied("Task has ambiguous private origins")
    return rows[0] if rows else None
