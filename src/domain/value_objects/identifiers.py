"""식별자 VO — UUID 형식 검증 + 불변(frozen). PLAN_01 Phase 1 · SPEC §2.2."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..errors import InvalidValue


def _validate_uuid(value: str, label: str) -> None:
    try:
        UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise InvalidValue(f"{label}는 UUID 형식이어야 한다: {value!r}") from exc


@dataclass(frozen=True)
class TenantId:
    """본사/사업자 식별자 (모든 tenant 테이블의 RLS 키)."""

    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "TenantId")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class StoreId:
    """매장(지점) 식별자."""

    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "StoreId")

    def __str__(self) -> str:
        return self.value
