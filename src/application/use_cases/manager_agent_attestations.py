"""Explicit human confirmation of the current, retained completion contract."""

from __future__ import annotations

import re

from src.domain.entities.manager_agent_attestation import (
    ManagerAgentHumanAttestation,
    ManagerCompletionReview,
)
from src.domain.entities.manager_memory import memory_key, memory_uuid
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_agent_attestations import ManagerCompletionConfirmationPort
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class ManagerCompletionConfirmationService:
    def __init__(self, repository: ManagerCompletionConfirmationPort) -> None:
        self._repository = repository

    @staticmethod
    def _scope(identity: AuthoringIdentity, store_id: str, case_id: str) -> None:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("completion confirmation needs the original current acceptor")
        memory_uuid(store_id, "store_id")
        memory_uuid(case_id, "case_id")

    def review(
        self, identity: AuthoringIdentity, *, store_id: str, case_id: str
    ) -> ManagerCompletionReview:
        self._scope(identity, store_id, case_id)
        return self._repository.review(identity, store_id=store_id, case_id=case_id)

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
        self._scope(identity, store_id, case_id)
        memory_uuid(accepted_snapshot_id, "accepted_snapshot_id")
        memory_key(idempotency_key)
        if not isinstance(contract_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", contract_hash):
            raise InvalidValue("confirmation needs the exact reviewed contract hash")
        if (
            type(expected_case_version) is not int
            or expected_case_version < 1
            or type(confirmed) is not bool
        ):
            raise InvalidValue("confirmation needs a current Case version and explicit boolean")
        return self._repository.confirm(
            identity,
            store_id=store_id,
            case_id=case_id,
            accepted_snapshot_id=accepted_snapshot_id,
            contract_hash=contract_hash,
            expected_case_version=expected_case_version,
            confirmed=confirmed,
            idempotency_key=idempotency_key,
        )
