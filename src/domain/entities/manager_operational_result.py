"""A private recorded result is retained text, independent of business completion."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.domain.errors import InvalidValue


@dataclass(frozen=True, slots=True)
class ManagerOperationalResult:
    result_ref: str
    body: str
    created_at: datetime

    def __post_init__(self) -> None:
        prefix = "manager-operational-output:"
        if not isinstance(self.result_ref, str) or not self.result_ref.startswith(prefix):
            raise InvalidValue("recorded result needs its typed server reference")
        try:
            UUID(self.result_ref.removeprefix(prefix))
        except (TypeError, ValueError, AttributeError) as exc:
            raise InvalidValue("recorded result reference needs an actual UUID") from exc
        if (
            not isinstance(self.body, str)
            or not self.body.strip()
            or len(self.body.encode()) > 8000
        ):
            raise InvalidValue("recorded result text must be retained and bounded")
        if (
            not isinstance(self.created_at, datetime)
            or self.created_at.tzinfo is None
            or self.created_at.utcoffset() is None
        ):
            raise InvalidValue("recorded result time must include a timezone")
