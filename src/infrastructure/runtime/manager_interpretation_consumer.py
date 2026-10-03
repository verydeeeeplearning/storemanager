"""One canonical tick stage: restore source, classify once, commit a private checkpoint."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    ManagerIntelligencePort,
    ManagerInterpretationRepositoryPort,
    ManagerWorkEvidencePort,
    RunContext,
)
from src.infrastructure.runtime.manager_instructions import require_private_interpretation_context
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer
from src.infrastructure.runtime.tick import DriveOutcome


class ManagerInterpretationConsumer:
    def __init__(
        self,
        *,
        producer: PostgresManagerRunProducer,
        access_for: Callable[[RunContext], ConversationAccess],
        intelligence_for: Callable[
            [RunContext, ManagerIntelligenceInput, ConversationAccess], ManagerIntelligencePort
        ],
        interpretations: ManagerInterpretationRepositoryPort,
        work_evidence: ManagerWorkEvidencePort | None = None,
    ) -> None:
        self._producer, self._access_for = producer, access_for
        self._intelligence_for, self._interpretations = intelligence_for, interpretations
        self._work_evidence = work_evidence

    def __call__(self, context: RunContext, claimed: Any, scope: Any) -> DriveOutcome:
        require_private_interpretation_context(context)
        if (
            context.identity.tenant_id != scope.tenant_id
            or context.identity.run_id != claimed.run_id
            or not context.lease_owner
            or context.lease_owner != claimed.lease_owner
            or context.run_version != claimed.run_version
        ):
            raise InvalidValue("manager consumer claim differs from its resolved run")
        access = self._access_for(context)
        value = self._producer.restore_interpretation(context, access)
        saved = self._interpretations.get(value, context, access)
        if saved is None:
            items = self._intelligence_for(context, value, access).interpret(value)
            saved = self._interpretations.save(value, items, context, access)
        if self._work_evidence is not None:
            for index in range(len(saved.items)):
                self._work_evidence.prepare(value, context, access, item_index=index)
        # This is interpretation-stage completion, never business/message completion.
        # Planning/publication must consume this immutable checkpoint independently.
        return DriveOutcome(
            done=True, event_name="manager_interpreted", payload_ref=saved.reference
        )
