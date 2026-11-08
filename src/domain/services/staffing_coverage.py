"""필요 인원 대비 부족 구간 계산 (P71-F018).

점주가 요일별 시간대에 정한 필요 인원과 초안의 배정 구간만으로 부족 구간을 계산한다. 클라이언트가
보낸 부족 목록과 무관하게 서버가 계산하므로, 부족한 시간대를 숨긴 초안이 승인 준비 상태가 될 수
없다. I/O가 없는 순수 함수이다.

휴게 시간은 빼지 않는다. 배정 구간 전체를 근무로 센다. 휴게를 빼는 규칙은 근무표 법정 제약 쪽
책임이고, 여기서는 배정이 시간대를 덮는지만 본다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo

from src.domain.errors import InvalidValue

_MAX_REQUIRED = 100
_DAY_MINUTES = 1440


@dataclass(frozen=True)
class DemandSlot:
    """한 요일의 시간대와 필요 인원. weekday는 ISO 요일(월=1)이다."""

    weekday: int
    start_minute: int
    end_minute: int
    required: int


@dataclass(frozen=True)
class Shortfall:
    start_at: datetime
    end_at: datetime
    shortfall: int


def validate_demand(slots: Sequence[DemandSlot]) -> None:
    """필요 인원 입력의 범위와 같은 요일 안의 겹침을 확인한다."""
    if not slots:
        raise InvalidValue("필요 인원은 한 시간대 이상 입력해야 한다")
    for slot in slots:
        if not 1 <= slot.weekday <= 7:
            raise InvalidValue("요일은 1(월)부터 7(일)까지이다")
        if not 0 <= slot.start_minute < slot.end_minute <= _DAY_MINUTES:
            raise InvalidValue("시간대는 같은 날 안에서 시작이 종료보다 앞이어야 한다")
        if not 1 <= slot.required <= _MAX_REQUIRED:
            raise InvalidValue(f"필요 인원은 1명 이상 {_MAX_REQUIRED}명 이하이다")
    ordered = sorted(slots, key=lambda slot: (slot.weekday, slot.start_minute))
    for previous, current in zip(ordered, ordered[1:], strict=False):
        if previous.weekday == current.weekday and current.start_minute < previous.end_minute:
            raise InvalidValue("같은 요일의 시간대끼리 겹칠 수 없다")


def find_shortfalls(
    demand: Sequence[DemandSlot],
    spans: Sequence[tuple[datetime, datetime]],
    *,
    week_start: date,
    tz: tzinfo,
) -> list[Shortfall]:
    """주(week_start부터 7일)의 부족 구간을 시간순으로 돌려준다.

    spans는 초안의 배정 구간(시작, 종료)이다. 같은 사람이 겹쳐 배정된 경우도 배정 하나당 한 명으로
    센다. 인접한 조각의 부족 인원이 같으면 하나로 합친다.
    """
    result: list[Shortfall] = []
    for slot in sorted(demand, key=lambda item: (item.weekday, item.start_minute)):
        day = week_start + timedelta(days=slot.weekday - week_start.isoweekday())
        midnight = datetime(day.year, day.month, day.day, tzinfo=tz)
        slot_start = midnight + timedelta(minutes=slot.start_minute)
        slot_end = midnight + timedelta(minutes=slot.end_minute)
        clipped = [
            (max(start, slot_start), min(end, slot_end))
            for start, end in spans
            if start < slot_end and end > slot_start
        ]
        points = sorted({slot_start, slot_end, *(p for pair in clipped for p in pair)})
        pieces: list[Shortfall] = []
        for left, right in zip(points, points[1:], strict=False):
            covered = sum(1 for start, end in clipped if start <= left and end >= right)
            missing = slot.required - covered
            if missing <= 0:
                continue
            if pieces and pieces[-1].end_at == left and pieces[-1].shortfall == missing:
                pieces[-1] = Shortfall(pieces[-1].start_at, right, missing)
            else:
                pieces.append(Shortfall(left, right, missing))
        result.extend(pieces)
    return result
