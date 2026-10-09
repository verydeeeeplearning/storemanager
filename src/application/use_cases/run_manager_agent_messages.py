"""A bounded current-authority pass over metadata-only manager message discovery."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast

from src.application.use_cases.process_manager_agent_message import ProcessManagerAgentMessage
from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_conversation import DueManagerMessage
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerConversationAccessPort, ManagerMessageProcessingPort

_log = logging.getLogger("storeos.manager.agent.messages")


@dataclass(frozen=True, slots=True)
class ManagerAgentMessagePassReport:
    outcomes: tuple[tuple[str, str], ...]
    errors: tuple[tuple[str, str], ...]


class RunManagerAgentMessages:
    def __init__(
        self,
        processing: ManagerMessageProcessingPort,
        access: ManagerConversationAccessPort,
        worker: ProcessManagerAgentMessage,
        *,
        owner: str,
        salt_version: str,
        limit: int,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("manager message pass limit must be between 1 and 100")
        if not isinstance(owner, str) or not owner.strip() or len(owner) > 200:
            raise InvalidValue("manager message worker owner is required and bounded")
        if not isinstance(salt_version, str) or not salt_version.strip():
            raise InvalidValue("manager message routing salt is required")
        self._processing, self._access, self._worker = processing, access, worker
        self._owner, self._salt_version, self._limit = owner, salt_version, limit
        self._now = now or (lambda: datetime.now(UTC))

    def run(self, tenant_id: str) -> ManagerAgentMessagePassReport:
        outcomes, errors = [], []
        for due in self._processing.due_messages(tenant_id=tenant_id, limit=self._limit):
            try:
                outcomes.append((due.message_id, self._step(due)))
            except Exception as exc:  # noqa: BLE001 - private error text is not logged
                _log.warning("manager agent message failed (%s)", type(exc).__name__)
                errors.append((due.message_id, type(exc).__name__))
        return ManagerAgentMessagePassReport(tuple(outcomes), tuple(errors))

    def _step(self, due: DueManagerMessage) -> str:
        identity = ProductIdentity(
            due.tenant_id, due.owner_actor_id, cast(ProductRole, due.owner_role)
        )
        try:
            access = self._access.resolve(identity)
            return self._worker.execute(
                due.message_id,
                access,
                owner=self._owner,
                salt_version=self._salt_version,
                now=self._now(),
            ).status
        except PermissionDenied:
            retired = self._processing.retire_unprocessable(
                tenant_id=due.tenant_id, message_id=due.message_id, now=self._now()
            )
            if retired is None:
                raise
            return "retired"
