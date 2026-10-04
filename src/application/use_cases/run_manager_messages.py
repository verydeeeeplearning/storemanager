"""One bounded tenant pass over due manager messages (PLAN_68 K04 worker entry).

Discovery returns metadata only. Each message is then driven with the owner's
*current* access through the RLS-bound worker, so revoked membership or a
narrowed scope stops processing instead of being bypassed by the service role.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast

from src.application.use_cases.process_manager_message import ProcessManagerMessage
from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_conversation import DueManagerMessage
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerConversationAccessPort,
    ManagerMessageProcessingPort,
)

_log = logging.getLogger("storeos.manager.messages")


@dataclass(frozen=True, slots=True)
class ManagerMessagePassReport:
    #: (message_id, worker step status or "retired")
    outcomes: tuple[tuple[str, str], ...]
    #: (message_id, exception type name); never exception text, which may carry content.
    errors: tuple[tuple[str, str], ...]


class RunManagerMessages:
    def __init__(
        self,
        processing: ManagerMessageProcessingPort,
        access: ManagerConversationAccessPort,
        worker: ProcessManagerMessage,
        *,
        owner: str,
        salt_version: str,
        limit: int,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("message pass limit must be between 1 and 100")
        if not isinstance(owner, str) or not owner.strip() or len(owner) > 200:
            raise InvalidValue("message worker owner must be explicit bounded text")
        self._processing = processing
        self._access = access
        self._worker = worker
        self._owner = owner
        self._salt_version = salt_version
        self._limit = limit
        self._now = now or (lambda: datetime.now(UTC))

    def run(self, tenant_id: str) -> ManagerMessagePassReport:
        outcomes: list[tuple[str, str]] = []
        errors: list[tuple[str, str]] = []
        for due in self._processing.due_messages(tenant_id=tenant_id, limit=self._limit):
            try:
                outcomes.append((due.message_id, self._step(due)))
            except Exception as exc:  # noqa: BLE001 - one message must not stop the pass
                _log.warning("manager message step failed (%s)", type(exc).__name__)
                errors.append((due.message_id, type(exc).__name__))
        return ManagerMessagePassReport(tuple(outcomes), tuple(errors))

    def _step(self, due: DueManagerMessage) -> str:
        identity = ProductIdentity(
            due.tenant_id, due.owner_actor_id, cast(ProductRole, due.owner_role)
        )
        try:
            access = self._access.resolve(identity)
            step = self._worker.execute(
                due.message_id,
                access,
                owner=self._owner,
                salt_version=self._salt_version,
                now=self._now(),
            )
        except PermissionDenied:
            # 🔒 Revoked membership or a narrowed store scope can surface in either call.
            #    The database re-checks the retirement condition with its own clock, so
            #    trying it never widens authority. If nothing is retired, keep the error
            #    visible instead of letting the message silently hold its queue position.
            retired = self._processing.retire_unprocessable(
                tenant_id=due.tenant_id, message_id=due.message_id, now=self._now()
            )
            if retired is None:
                raise
            return "retired"
        return step.status
