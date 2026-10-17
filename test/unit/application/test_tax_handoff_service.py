"""P71-F027 세무 담당자 전달 파일 유스케이스: 기간 검증, 파일 본문, 내용 해시.

저장소는 가짜다. 권한 판정은 저장소가 하므로 유스케이스는 `PermissionDenied`를 그대로 전달한다.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime

import pytest
from src.application.use_cases.tax_handoff import TaxHandoffService
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.tax_handoff import TaxHandoffActor
from src.domain.services.tax_handoff import (
    DayFigures,
    HandoffInput,
    MenuFigure,
)

STORE = "11111111-1111-4111-8111-111111111111"
ACTOR = TaxHandoffActor(tenant_id="t1", actor_id="owner-1", role="owner", store_id=STORE)


class FakeSource:
    def __init__(self, *, deny: bool = False) -> None:
        self.deny = deny
        self.calls: list[tuple[str, date, date]] = []

    def load(self, actor, *, store_id, period_start, period_end) -> HandoffInput:
        self.calls.append((store_id, period_start, period_end))
        if self.deny:
            raise PermissionDenied("denied")
        menu = MenuFigure("americano", "아메리카노", 2, 9000, 2000, None, ("sales:1",))
        day = DayFigures(period_start, "complete", (menu,), (), None, 0)
        return HandoffInput(store_id, period_start, period_end, (day,), (), None)


def _service(source: FakeSource) -> TaxHandoffService:
    return TaxHandoffService(source, clock=lambda: datetime(2026, 10, 10, 3, 0, tzinfo=UTC))


def test_file_is_utf8_with_bom_and_hash_matches_the_bytes():
    source = FakeSource()
    result = _service(source).build(
        ACTOR, store_id=STORE, period_start=date(2026, 9, 1), period_end=date(2026, 9, 1)
    )
    assert result.content_bytes.startswith(b"\xef\xbb\xbf")
    assert result.content_sha256 == hashlib.sha256(result.content_bytes).hexdigest()
    assert result.byte_size == len(result.content_bytes)
    assert result.file_name == "tax-handoff-2026-09-01_2026-09-01.csv"
    assert "아메리카노" in result.content_bytes.decode("utf-8-sig")
    assert result.handoff.totals.sales_krw == 9000


def test_same_request_gives_the_same_hash():
    source = FakeSource()
    args = {"store_id": STORE, "period_start": date(2026, 9, 1), "period_end": date(2026, 9, 1)}
    first = _service(source).build(ACTOR, **args)
    second = _service(source).build(ACTOR, **args)
    assert first.content_sha256 == second.content_sha256


def test_invalid_period_never_reaches_the_source():
    source = FakeSource()
    with pytest.raises(InvalidValue):
        _service(source).build(
            ACTOR, store_id=STORE, period_start=date(2026, 9, 5), period_end=date(2026, 9, 1)
        )
    assert source.calls == []


def test_future_days_are_rejected_because_nothing_has_happened_yet():
    source = FakeSource()
    with pytest.raises(InvalidValue):
        _service(source).build(
            ACTOR, store_id=STORE, period_start=date(2026, 10, 9), period_end=date(2026, 10, 12)
        )
    assert source.calls == []


def test_permission_denied_is_passed_through():
    with pytest.raises(PermissionDenied):
        _service(FakeSource(deny=True)).build(
            ACTOR, store_id=STORE, period_start=date(2026, 9, 1), period_end=date(2026, 9, 2)
        )
