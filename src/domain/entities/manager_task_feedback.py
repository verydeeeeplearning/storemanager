"""Optional artifact feedback is distinct from missing facts and effect approvals."""

import re
from dataclasses import dataclass
from datetime import datetime

from src.domain.entities.manager_responsibility import _aware, _integer, _uuid
from src.domain.errors import InvalidValue


def require_feedback_artifact(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(
        r"manager-agent-case-result:[0-9a-f-]{36}", value
    ):
        raise InvalidValue("feedback must bind a retained versioned Case result")
    _uuid(value.split(":", 1)[1], "feedback artifact note")


@dataclass(frozen=True)
class TaskFeedbackBinding:
    tenant_id: str
    owner_actor_id: str
    store_id: str
    case_id: str
    note_id: str
    artifact_ref: str
    interaction_version: int
    expires_at: datetime

    def __post_init__(self) -> None:
        for key in ("tenant_id", "owner_actor_id", "store_id", "case_id", "note_id"):
            _uuid(getattr(self, key), key)
        _integer(self.interaction_version, "feedback interaction version")
        _aware(self.expires_at, "feedback expires_at")
        require_feedback_artifact(self.artifact_ref)


@dataclass(frozen=True)
class ManagerTaskFeedback:
    binding: TaskFeedbackBinding
    body: str
    created_at: datetime
    artifact_body: str
    artifact_created_at: datetime

    def __post_init__(self) -> None:
        _aware(self.created_at, "feedback created_at")
        _aware(self.artifact_created_at, "feedback artifact created_at")
        if not self.body.strip() or len(self.body.encode()) > 8000:
            raise InvalidValue("feedback request must contain bounded retained text")
        if not self.artifact_body.strip() or len(self.artifact_body.encode()) > 8000:
            raise InvalidValue("feedback artifact must contain its actual retained result")
