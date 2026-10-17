"""Closed request and result of the native staff contact preparation (PLAN_70 7.4).

The model declares only the vacancy, the recipients, the exact message and the period. Run,
Case, store, sender, service principal, policy and approval identity stay server owned.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.domain.errors import InvalidValue


@dataclass(frozen=True, slots=True)
class StaffContactRequest:
    vacancy_id: str
    recipient_ids: tuple[str, ...]
    message: str
    ends_at: datetime
    starts_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.recipient_ids, tuple) or not self.recipient_ids:
            raise InvalidValue("staff contact needs at least one recipient")
        if len(set(self.recipient_ids)) != len(self.recipient_ids):
            raise InvalidValue("staff contact recipients must be unique")
        if not isinstance(self.message, str) or not self.message.strip():
            raise InvalidValue("staff contact needs the exact nonempty message")


@dataclass(frozen=True, slots=True)
class PreparedStaffContact:
    """A frozen preparation and its pending approval. Nothing has been sent."""

    preparation_id: str
    approval_request_id: str
    run_id: str
    case_id: str
    case_version: int
    prepared_hash: str
    window_start: datetime
    window_end: datetime
    recipient_count: int
