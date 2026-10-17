"""Human completion confirmation never accepts authority or evidence from a model."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_agent_attestation import (
        ManagerAgentHumanAttestation,
        ManagerCompletionReview,
    )
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class ManagerCompletionConfirmationPort(Protocol):
    def review(
        self, identity: AuthoringIdentity, *, store_id: str, case_id: str
    ) -> ManagerCompletionReview:
        """Only the current original human acceptor may read retained reviewed conditions."""
        ...

    def confirm(
        self,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        case_id: str,
        accepted_snapshot_id: str,
        contract_hash: str,
        expected_case_version: int,
        confirmed: bool,
        idempotency_key: str,
    ) -> ManagerAgentHumanAttestation:
        """Atomically recheck current Case/snapshot/role and store server-owned evidence/time."""
        ...
