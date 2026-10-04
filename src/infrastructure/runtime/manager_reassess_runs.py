"""PLAN68 K08-A: create the mgr01 reassessment run for one due reassessment occurrence."""

from __future__ import annotations

from src.domain.entities.wakeup_commitment import CASE_REASSESSMENT, WakeupCommitment
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.manager_wakeups import RecheckTarget
from src.infrastructure.runtime.manager_instructions import manager_instruction
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory


def reassess_idempotency_key(commitment_id: str) -> str:
    """One key per occurrence, so a worker that dies before linking gets the same run back."""
    return f"manager-wakeup:{commitment_id}:reassess"


class PostgresManagerReassessRuns:
    """`ManagerRecheckRunPort` for reassessments: the run acts for the acceptor (D68-18)."""

    def __init__(self, runs: PostgresAgentRunFactory, *, salt_version: str) -> None:
        if not salt_version.strip():
            raise InvalidValue("reassessment runs require an explicit routing salt version")
        self._runs, self._salt = runs, salt_version

    def create(self, target: RecheckTarget, commitment: WakeupCommitment) -> str:
        if (
            commitment.purpose != CASE_REASSESSMENT
            or target.tenant_id != commitment.tenant_id
            or target.case_id != commitment.subject_id
            or target.store_id != commitment.store_id
        ):
            raise InvalidValue("reassessment target differs from its wakeup commitment")
        authority: dict[str, str | int] = {
            "manager_stage": "reassess",
            "manager_instruction_ref": manager_instruction("reassess", target.feature_id).reference,
            "manager_feature_id": target.feature_id,
            "manager_case_id": target.case_id,
            "manager_subject_kind": "case",
            "manager_subject_id": target.case_id,
            "manager_wakeup_commitment_id": commitment.commitment_id,
        }
        if target.business_date is not None:
            authority["manager_business_date"] = target.business_date
        return self._runs.create(
            tenant_id=target.tenant_id,
            store_id=target.store_id,
            actor_id=target.owner_actor_id,
            actor_role=target.owner_role,
            session_id=f"manager-reassess:{target.case_id}",
            capability="mgr01",
            idempotency_key=reassess_idempotency_key(commitment.commitment_id),
            salt_version=self._salt,
            authority_context=authority,
        ).run_id
