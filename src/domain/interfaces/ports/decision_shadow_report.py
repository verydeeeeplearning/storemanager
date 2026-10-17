"""그림자 기록 읽기 포트 - `audit_log`의 그림자 행을 묶음별 건수로 읽는다 (P71-DSHADOW).

그림자 모드(`STOREOS_DECISION_MODE=shadow`)는 요청마다 `(확률, Decision이 고른 판단, 기존 판단)`을
모델 감사 행(`model_gateway.decision.shadow`)으로 남깁니다. 이 포트는 그 행을 읽어 같은 값끼리 묶은
건수만 돌려줍니다. 요청 식별자, 행위자, 질문과 근거 원문은 묶음 키에 없으므로 이 포트를 통해서는
읽을 수 없습니다.

## 읽기 전용이고 한 테넌트만 읽습니다

구현은 호출자가 넘긴 `tenant_id`의 행만 읽어야 합니다. 여러 테넌트를 합치는 질의는 이 포트에
없습니다.

## 접기는 도메인 서비스가 합니다

묶음을 소비자별 일치율과 확률 구간별 건수로 접는 규칙은
`domain/services/decision_shadow_report.py`에 있습니다. 구현이 SQL로 묶고, 서비스가 접습니다.
구간 개수(`bins`)는 서비스의 상수를 호출자가 넘겨서 구현과 서비스가 같은 값을 쓰게 합니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol, runtime_checkable

from src.domain.errors import InvalidValue

__all__ = ["ShadowGroup", "ShadowPeriod", "ShadowRecordReader"]

ShadowPeriod = Literal["all", "day", "week", "month"]
"""기간 묶음 단위. 날짜는 한국 시간(Asia/Seoul) 기준이고 주는 월요일에 시작합니다."""


@dataclass(frozen=True, slots=True)
class ShadowGroup:
    """같은 값을 가진 그림자 행의 묶음 하나와 그 건수."""

    consumer: str
    """`grounding` 또는 `intent`."""
    period_start: date | None
    """기간 묶음의 시작 날짜. 기간을 나누지 않으면 `None`."""
    decision: str
    existing: str
    agree: str
    """기록 시점에 계산한 값. `true`, `false`, `none`."""
    bin: int | None
    """확률 구간 번호(0부터). 확률이 없거나 읽을 수 없으면 `None`."""
    count: int

    def __post_init__(self) -> None:
        if type(self.count) is not int or self.count < 0:
            raise InvalidValue("shadow group count must be a non-negative integer")


@runtime_checkable
class ShadowRecordReader(Protocol):
    """한 테넌트의 그림자 행을 `[since, until)` 범위에서 묶음별 건수로 읽는다."""

    def groups(
        self,
        *,
        tenant_id: str,
        since: datetime,
        until: datetime,
        period: ShadowPeriod,
        bins: int,
    ) -> tuple[ShadowGroup, ...]: ...
