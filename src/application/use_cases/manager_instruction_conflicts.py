"""Submit a closed human command; the repository owns atomic current authority."""

from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import (
    AuthoringIdentity,
    CaseReassignCommand,
    ManagerInstructionConflictPort,
    ReassignHead,
)


class RecordManagerReassignment:
    def __init__(self, repository: ManagerInstructionConflictPort) -> None:
        self._repository = repository

    def execute(self, identity: AuthoringIdentity, command: CaseReassignCommand) -> ReassignHead:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("reassignment proposals require current Case write authority")
        return self._repository.record(identity, command)
