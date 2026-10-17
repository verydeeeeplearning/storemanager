"""Bounded exhausted due claim -> current accepted Case canonical human control."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from src.domain.entities.manager_agent_followup import CASE_AGENT_FOLLOWUP
from src.domain.entities.manager_case import ManagerCase
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.wakeup_claim import WakeupClaimStatus
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.manager_wakeups import DueWakeup
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_wakeup_claims import tenant_transaction

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_agent_operational_sources import (
        ManagerAgentDueAttentionPort,
    )


class PostgresManagerAgentDueAttention:
    def __init__(
        self,
        wakeups: PostgresManagerAgentCaseWakeups,
        *,
        canonical_handover: Callable[[Any, ConversationAccess, ManagerCase, str], None],
    ) -> None:
        self._wakeups, self._control = wakeups, canonical_handover
        self._sources: PostgresManagerAgentOperationalSources = wakeups._sources

    def handover_due(self, due: DueWakeup, *, reason_code: str) -> None:
        commitment, claim = due.commitment, due.claim
        if (
            commitment.purpose != CASE_AGENT_FOLLOWUP
            or commitment.store_id is None
            or claim.status is not WakeupClaimStatus.ATTENTION
            or reason_code != "attempt_limit"
            or claim.attention_attempts < 1
        ):
            raise PermissionDenied("due handover requires a spent bounded attention admission")
        with tenant_transaction(self._sources._connect, commitment.tenant_id) as cur:
            metadata = self._wakeups._metadata(cur, commitment.tenant_id, commitment.subject_id)
        access = self._wakeups._access(metadata, commitment.tenant_id)
        with self._sources.session(access, commitment.store_id) as cur:
            case = self._wakeups._locked_case(
                cur, access, commitment.subject_id, commitment.store_id
            )
            self._wakeups._accepted(cur, access, case.case_id)
            current = self._wakeups._ledger.get_in_transaction(
                cur, commitment.tenant_id, commitment.commitment_id, lock=True
            )
            cur.execute(
                "SELECT 1 FROM agent_wakeup_claims WHERE tenant_id=%s AND "
                "commitment_id=%s FOR UPDATE",
                (commitment.tenant_id, commitment.commitment_id),
            )
            stored = self._wakeups._claims.get_in_transaction(
                cur, commitment.tenant_id, commitment.commitment_id
            )
            if (
                current != commitment
                or stored is None
                or stored.version != due.version
                or stored.claim != claim
            ):
                raise PermissionDenied("bounded due handover source or claim CAS changed")
            self._control(cur, access, case, reason_code)


if TYPE_CHECKING:

    def _attention_conformance(
        adapter: PostgresManagerAgentDueAttention,
    ) -> ManagerAgentDueAttentionPort:
        return adapter
