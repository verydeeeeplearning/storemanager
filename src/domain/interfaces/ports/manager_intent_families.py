"""Private correction preparation and explicit human CAS, never effect approval."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intent_family import (
        ManagerIntentCorrectionReceipt,
        ManagerIntentCorrectionRequest,
        ManagerIntentFamily,
        ManagerIntentFamilyAdoption,
        ManagerIntentFamilyAdoptionReceipt,
    )


class ManagerIntentFamilyRepositoryPort(Protocol):
    def prepare_correction(
        self,
        request: ManagerIntentCorrectionRequest,
        access: ConversationAccess,
        *,
        idempotency_key: str,
        now: datetime,
    ) -> ManagerIntentCorrectionReceipt:
        """Current owner/full stores + two-source witnesses; message/pending/reservation atomic.

        PG adapters use DB time after locks; `now` belongs to domain/fakes. Server
        derives private content/message/family IDs and fixed minimum TTL. Model
        calls occur later outside this transaction. Intake creates no new candidate,
        replacement head, or operational work. Exact replay cannot create another input.
        """
        ...

    def get(
        self, intent_id: str, access: ConversationAccess, *, now: datetime
    ) -> ManagerIntentFamily | None:
        """Read family without silently replacing the requested immutable intent ID."""
        ...

    def adopt(
        self,
        request: ManagerIntentFamilyAdoption,
        access: ConversationAccess,
        *,
        idempotency_key: str,
        now: datetime,
    ) -> ManagerIntentFamilyAdoptionReceipt:
        """Human-only exact head/hash CAS + immutable history, one transaction.

        Recheck original/correction sources and policy/target scope after locks.
        Same command returns its historical receipt without rewinding current head;
        changed command conflicts. Terminal families cannot adopt or reopen.
        Operational acceptance replay remains owned by the existing acceptance port.
        """
        ...
