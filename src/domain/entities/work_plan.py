"""실행 선언 — 브랜드 층위이거나 매장 층위다 (PLAN_61 Phase 1).

`OperationTemplate`(매장 단위, `PLAN_40 F02`)을 승격한 것이다. `Manual`(본사 층위,
`PLAN_03`)이 옳게 잡았던 **층위**와 `OperationTemplate` 이 쌓아 온 **두께**(timezone·
calendar_rule·evidence_rule·content_sha256)를 합쳤다.

🔴 **신설이 아니라 복원이다.** 본사 층위 선언과 그 배포(`distribute_manual`)는 이미
도메인에 있었고 테이블·API·production 호출자만 0건이었다.

🔒 **매장 선언의 `content_sha256` 은 한 비트도 바뀌지 않는다.** DB 의 CHECK·UNIQUE 가 그
값을 보고 `operation_sessions.template_sha256` 이 FK 로 참조한다 — 규칙이 흔들리면 기존
세션이 통째로 끊긴다. 브랜드 선언만 `store_id` 키를 **뺀다**(`null` 을 넣으면 *"매장이
없다"* 와 *"매장을 아직 모른다"* 가 같은 해시가 된다).

외부 무의존(Clean Arch). 검증 헬퍼는 `operation_session` 의 것을 **재사용**한다 — 두 벌이
되면 한쪽만 고쳐지고 둘 다 맞아 보인다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from json import dumps
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.domain.entities.operation_session import (
    OperationItemDefinition,
    _aware,
    _text,
    _uuid,
)
from src.domain.errors import InvalidValue


class WorkScope(StrEnum):
    """선언이 누구 것인가. `store_id` 에서 파생된다 — 손으로 정하지 않는다."""

    BRAND = "brand"
    STORE = "store"


@dataclass(frozen=True)
class WorkPlan:
    """실행 선언 한 벌. `store_id=None` 이면 브랜드 층위이고 매장이 상속한다."""

    template_id: str
    tenant_id: str
    store_id: str | None
    operation_kind: str
    version: int
    effective_from: datetime
    timezone: str
    calendar_rule: str
    items: tuple[OperationItemDefinition, ...]
    created_by: str

    def __post_init__(self) -> None:
        _uuid(self.template_id, "template_id")
        _uuid(self.tenant_id, "tenant_id")
        if self.store_id is not None:
            _uuid(self.store_id, "store_id")
        _text(self.operation_kind, "operation_kind", maximum=100)
        if self.version < 1:
            raise InvalidValue("plan version must be positive")
        _aware(self.effective_from, "effective_from")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise InvalidValue("plan timezone is invalid") from exc
        _text(self.calendar_rule, "calendar_rule", maximum=1_000)
        _text(self.created_by, "created_by", maximum=200)
        if not self.items or len(self.items) > 100:
            raise InvalidValue("plan must contain 1..100 items")
        item_ids = [item.item_id for item in self.items]
        if len(set(item_ids)) != len(item_ids):
            raise InvalidValue("plan item ids must be unique")

    @property
    def scope(self) -> WorkScope:
        return WorkScope.STORE if self.store_id is not None else WorkScope.BRAND

    def canonical_payload(self) -> dict[str, Any]:
        """해시 대상. 🔒 매장 선언의 키 집합은 `OperationTemplate` 과 **동일**하다."""
        payload: dict[str, Any] = {
            "calendar_rule": self.calendar_rule,
            "items": [
                {
                    "allowed_kinds": sorted(
                        kind.value for kind in item.evidence_rule.allowed_kinds
                    ),
                    "acknowledgment_required": item.evidence_rule.acknowledgment_required,
                    "due_offset_minutes": item.due_offset_minutes,
                    "item_id": item.item_id,
                    "label": item.label,
                    "minimum_count": item.evidence_rule.minimum_count,
                    "privacy_class": item.privacy_class,
                    "required_role": item.required_role,
                    "severity_on_miss": item.severity_on_miss,
                }
                for item in self.items
            ],
            "operation_kind": self.operation_kind,
            "template_id": self.template_id,
            "timezone": self.timezone,
            "version": self.version,
        }
        if self.store_id is not None:
            payload["store_id"] = self.store_id
        return payload

    @property
    def content_sha256(self) -> str:
        return sha256(
            dumps(
                self.canonical_payload(),
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            ).encode()
        ).hexdigest()
