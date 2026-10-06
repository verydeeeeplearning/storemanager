"""PLAN68 rounds: create the model-free mgr01 round run for one due parent occurrence."""

from __future__ import annotations

from src.domain.entities.wakeup_commitment import RESPONSIBILITY_ROUND, WakeupCommitment
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.manager_wakeups import ResponsibilityRoundTarget
from src.infrastructure.runtime.manager_instructions import manager_instruction
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory


def round_idempotency_key(commitment_id: str) -> str:
    """One key per occurrence, so a worker that dies before linking gets the same run back."""
    return f"manager-wakeup:{commitment_id}:round"


class PostgresManagerRoundRuns:
    """`ManagerWakeupRunPort` for rounds: the run acts for the parent's current acceptor."""

    def __init__(self, runs: PostgresAgentRunFactory, *, salt_version: str) -> None:
        if not salt_version.strip():
            raise InvalidValue("round runs require an explicit routing salt version")
        self._runs, self._salt = runs, salt_version

    def create(self, target: ResponsibilityRoundTarget, commitment: WakeupCommitment) -> str:
        if (
            commitment.purpose != RESPONSIBILITY_ROUND
            or target.tenant_id != commitment.tenant_id
            or target.responsibility_id != commitment.subject_id
            or target.store_id != commitment.store_id
        ):
            raise InvalidValue("round target differs from its parent wakeup")
        authority: dict[str, str | int] = {
            "manager_stage": "round",
            "manager_instruction_ref": manager_instruction("round", target.feature_id).reference,
            "manager_feature_id": target.feature_id,
            "manager_subject_kind": "responsibility",
            "manager_subject_id": target.responsibility_id,
            "manager_snapshot_id": target.snapshot_id,
            "manager_wakeup_commitment_id": commitment.commitment_id,
        }
        return self._runs.create(
            tenant_id=target.tenant_id,
            store_id=target.store_id,
            actor_id=target.owner_actor_id,
            actor_role=target.owner_role,
            session_id=f"manager-responsibility:{target.responsibility_id}",
            capability="mgr01",
            idempotency_key=round_idempotency_key(commitment.commitment_id),
            salt_version=self._salt,
            authority_context=authority,
        ).run_id
