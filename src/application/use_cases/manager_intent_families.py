"""Human private correction commands; authentication is resolved on every call."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.application.use_cases.manager_conversations import _command_key
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent_family import (
    ManagerIntentCorrectionReceipt,
    ManagerIntentCorrectionRequest,
    ManagerIntentFamily,
    ManagerIntentFamilyAdoption,
    ManagerIntentFamilyAdoptionReceipt,
)
from src.domain.interfaces.ports import ManagerConversationAccessPort

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerIntentFamilyRepositoryPort


class ManagerIntentFamilies:
    def __init__(
        self,
        repository: ManagerIntentFamilyRepositoryPort,
        access: ManagerConversationAccessPort,
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository, self._access = repository, access
        self._now = now or (lambda: datetime.now(UTC))

    def get(self, identity: ProductIdentity, intent_id: str) -> ManagerIntentFamily | None:
        return self._repository.get(intent_id, self._access.resolve(identity), now=self._now())

    def prepare_correction(
        self,
        identity: ProductIdentity,
        request: ManagerIntentCorrectionRequest,
        *,
        idempotency_key: str,
    ) -> ManagerIntentCorrectionReceipt:
        _command_key(idempotency_key)
        return self._repository.prepare_correction(
            request,
            self._access.resolve(identity),
            idempotency_key=idempotency_key,
            now=self._now(),
        )

    def adopt(
        self,
        identity: ProductIdentity,
        request: ManagerIntentFamilyAdoption,
        *,
        idempotency_key: str,
    ) -> ManagerIntentFamilyAdoptionReceipt:
        _command_key(idempotency_key)
        return self._repository.adopt(
            request,
            self._access.resolve(identity),
            idempotency_key=idempotency_key,
            now=self._now(),
        )
