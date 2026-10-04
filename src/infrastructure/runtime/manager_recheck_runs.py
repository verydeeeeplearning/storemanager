"""PLAN68 K06: create the model-free mgr01 recheck run for one due occurrence (D68-18)."""

from __future__ import annotations

from src.domain.entities.wakeup_commitment import WakeupCommitment
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.manager_wakeups import RecheckTarget
from src.infrastructure.runtime.manager_instructions import manager_instruction
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory


def recheck_idempotency_key(commitment_id: str) -> str:
    """One key per occurrence, without the claim generation.

    A worker that dies after creating the run but before linking it gets the same run back
    on the next claim instead of a second one.
    """
    return f"manager-wakeup:{commitment_id}:recheck"


class PostgresManagerRecheckRuns:
    """`ManagerRecheckRunPort` over the canonical run factory.

    The run acts on behalf of the acceptor with the role `RecheckTarget` just re-verified.
    """

    def __init__(self, runs: PostgresAgentRunFactory, *, salt_version: str) -> None:
        if not salt_version.strip():
            raise InvalidValue("recheck runs require an explicit routing salt version")
        self._runs, self._salt = runs, salt_version

    def create(self, target: RecheckTarget, commitment: WakeupCommitment) -> str:
        if (
            target.tenant_id != commitment.tenant_id
            or target.case_id != commitment.subject_id
            or target.store_id != commitment.store_id
        ):
            raise InvalidValue("recheck target differs from its wakeup commitment")
        authority: dict[str, str | int] = {
            "manager_stage": "recheck",
            "manager_instruction_ref": manager_instruction("recheck", target.feature_id).reference,
            "manager_feature_id": target.feature_id,
            "manager_case_id": target.case_id,
            "manager_wakeup_commitment_id": commitment.commitment_id,
        }
        if target.business_date is not None:
            authority["manager_business_date"] = target.business_date
        return self._runs.create(
            tenant_id=target.tenant_id,
            store_id=target.store_id,
            actor_id=target.owner_actor_id,
            actor_role=target.owner_role,
            session_id=f"manager-recheck:{target.case_id}",
            capability="mgr01",
            idempotency_key=recheck_idempotency_key(commitment.commitment_id),
            salt_version=self._salt,
            authority_context=authority,
        ).run_id
