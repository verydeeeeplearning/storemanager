"""Autonomous discovery includes revoked/expired sources for explicit retirement."""

from typing import TYPE_CHECKING
from uuid import UUID

from src.domain.entities.manager_conversation import DueManagerMessage
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)


class PostgresManagerAgentMessageProcessingRepository(PostgresManagerMessageProcessingRepository):
    def due_messages(self, *, tenant_id: str, limit: int) -> tuple[DueManagerMessage, ...]:
        try:
            UUID(tenant_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("autonomous discovery tenant must be a UUID") from exc
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("autonomous discovery limit must be between 1 and 100")
        with self._maintenance_cursor() as cur:
            cur.execute("SELECT * FROM app.due_manager_agent_messages(%s,%s)", (tenant_id, limit))
            return tuple(
                DueManagerMessage(
                    tenant_id=tenant_id,
                    message_id=str(row["message_id"]),
                    owner_actor_id=str(row["owner_actor_id"]),
                    owner_role=row["owner_role"],
                )
                for row in cur.fetchall()
            )


if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerAgentMessageProcessingPort

    def _processing_satisfies_the_port(
        adapter: PostgresManagerAgentMessageProcessingRepository,
    ) -> ManagerAgentMessageProcessingPort:
        """Type-check inherited private storage and autonomous discovery as one port."""
        return adapter
