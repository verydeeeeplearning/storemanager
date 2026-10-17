"""P71-F027 세무 담당자 전달 파일 자료 포트.

권한 판정(역할, 매장 범위, 유료 기능)은 구현이 같은 트랜잭션 안에서 한다. 이 포트를 쓰는
유스케이스는 권한을 다시 판단하지 않고 `PermissionDenied`를 그대로 전달한다.

`ports/__init__.py`에서 다시 내보내지 않는다. 필요한 곳에서 이 모듈을 직접 import한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from src.domain.services.tax_handoff import HandoffInput


@dataclass(frozen=True)
class TaxHandoffActor:
    tenant_id: str
    actor_id: str
    role: str
    store_id: str | None = None


class TaxHandoffSource(Protocol):
    def load(
        self, actor: TaxHandoffActor, *, store_id: str, period_start: date, period_end: date
    ) -> HandoffInput:
        """한 매장의 기간 자료를 읽는다. 마진 화면과 같은 함수로 일별 숫자를 만든다."""
        ...
