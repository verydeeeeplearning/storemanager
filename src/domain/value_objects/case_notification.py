"""A Case alert's publication is separate from its business result and recipient read."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from src.domain.errors import InvalidValue
from src.domain.value_objects.delivery_stage import DeliveryStage

SUPPRESSION_REASONS = frozenset(
    {
        "cooldown",
        "repeat_limit",
        "pending_outcome",
        "legacy_outcome",
        "publication_failed",
        "opt_out",
    }
)
CaseNotificationReason = Literal[
    "cooldown",
    "repeat_limit",
    "pending_outcome",
    "legacy_outcome",
    "publication_failed",
    "opt_out",
]


@dataclass(frozen=True, slots=True)
class CaseNotification:
    status: str
    delivery_stage: DeliveryStage | None = None
    reason: CaseNotificationReason | None = None
    retry_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.status == "suppressed":
            if self.reason not in SUPPRESSION_REASONS or self.delivery_stage is not None:
                raise InvalidValue("suppressed notification requires its exact reason")
        elif (
            not isinstance(self.delivery_stage, DeliveryStage)
            or self.status != self.delivery_stage.value
            or self.reason is not None
            or self.retry_at is not None
        ):
            raise InvalidValue("notification status must match its actual delivery evidence")
        if self.retry_at is not None and (
            self.retry_at.tzinfo is None or self.retry_at.utcoffset() is None
        ):
            raise InvalidValue("notification retry time must include its timezone")
