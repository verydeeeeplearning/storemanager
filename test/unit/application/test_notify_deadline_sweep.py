"""PLAN_70 Phase 3 D-03: 하루 1회 마감 점검 use case 를 가짜 포트로 확인한다.

DB 가 없는 단위 시험이다. 같은 규칙을 실제 PG 와 RLS 위에서 확인하는 시험은
`test/integration/test_grant_deadline_sweep_pg.py` 에 있다.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime

import pytest
from src.application.use_cases.notify_deadline import (
    AlertOutcome,
    DeadlineAlert,
    DeadlineCandidate,
    sweep_grant_deadlines,
)
from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST

_TENANT = "11111111-1111-1111-1111-111111111111"
_MORNING = datetime(2026, 6, 24, 10, 0, tzinfo=KST)
_TODAY = date(2026, 6, 24)


class _Candidates:
    def __init__(self, rows: Sequence[DeadlineCandidate]) -> None:
        self._rows = tuple(rows)
        self.reads: list[tuple[str, date]] = []

    def candidates(self, tenant_id: str, *, today: date) -> Sequence[DeadlineCandidate]:
        self.reads.append((tenant_id, today))
        return self._rows


class _Log:
    def __init__(self, *, done: bool = False, fail_on: str | None = None) -> None:
        self.done = done
        self.fail_on = fail_on
        self.delivered: list[DeadlineAlert] = []
        self.marked: list[tuple[str, date, int]] = []
        self._seen: set[tuple[str, str, date]] = set()

    def sweep_done(self, tenant_id: str, *, sweep_date: date) -> bool:
        return self.done

    def deliver_once(self, tenant_id: str, alert: DeadlineAlert) -> AlertOutcome:
        if alert.grant_id == self.fail_on:
            raise RuntimeError("notification store unavailable")
        key = (alert.store_id, alert.grant_id, alert.alert_date)
        if key in self._seen:
            return AlertOutcome(recorded=False, recipients=0)
        self._seen.add(key)
        self.delivered.append(alert)
        return AlertOutcome(recorded=True, recipients=1)

    def mark_sweep_done(self, tenant_id: str, *, sweep_date: date, alerts: int) -> None:
        self.done = True
        self.marked.append((tenant_id, sweep_date, alerts))


def _candidate(
    grant_id: str, apply_end: str | None, *, store: str = "s1", eligibility: str = "pass"
) -> DeadlineCandidate:
    return DeadlineCandidate(
        store_id=store,
        grant_id=grant_id,
        title=f"공고 {grant_id}",
        apply_end=apply_end,
        eligibility=eligibility,  # type: ignore[arg-type]
    )


def _run(candidates: _Candidates, log: _Log, *, now: datetime = _MORNING):
    return sweep_grant_deadlines(tenant_id=_TENANT, now=now, candidates=candidates, log=log)


def test_only_the_seventh_and_third_day_before_the_deadline_alert() -> None:
    candidates = _Candidates(
        [
            _candidate("d7", "20260701"),
            _candidate("d3", "20260627"),
            _candidate("d5", "20260629"),
            _candidate("past", "20260620"),
            _candidate("today", "20260624"),
            _candidate("none", None),
        ]
    )
    log = _Log()

    result = _run(candidates, log)

    assert {(a.grant_id, a.days_left) for a in log.delivered} == {("d7", 7), ("d3", 3)}
    assert result.skipped_reason is None
    assert result.candidates == 6
    assert result.alerts == 2
    assert result.deduplicated == 0
    assert log.marked == [(_TENANT, _TODAY, 2)]


def test_an_alert_carries_the_store_the_deadline_and_the_base_date() -> None:
    log = _Log()

    _run(_Candidates([_candidate("d7", "2026-07-01", store="s9", eligibility="unknown")]), log)

    (alert,) = log.delivered
    assert alert.store_id == "s9"
    assert alert.apply_end == date(2026, 7, 1)
    assert alert.alert_date == _TODAY
    assert alert.eligibility == "unknown"
    assert alert.title == "공고 d7"


def test_nothing_is_read_before_the_start_hour() -> None:
    candidates = _Candidates([_candidate("d7", "20260701")])
    log = _Log()

    result = _run(candidates, log, now=datetime(2026, 6, 24, 8, 59, tzinfo=KST))

    assert result.skipped_reason == "before_start_hour"
    assert candidates.reads == []
    assert log.delivered == []
    assert log.marked == []


def test_a_day_that_was_already_swept_is_not_swept_again() -> None:
    candidates = _Candidates([_candidate("d7", "20260701")])
    log = _Log(done=True)

    result = _run(candidates, log)

    assert result.skipped_reason == "already_swept"
    assert candidates.reads == []
    assert log.delivered == []


def test_the_second_run_of_the_same_day_does_nothing() -> None:
    candidates = _Candidates([_candidate("d7", "20260701")])
    log = _Log()

    first = _run(candidates, log)
    # UTC 08:00 은 같은 한국 날짜의 오후 5시다.
    second = _run(candidates, log, now=datetime(2026, 6, 24, 8, 0, tzinfo=UTC))

    assert first.alerts == 1
    assert second.skipped_reason == "already_swept"
    assert len(candidates.reads) == 1
    assert len(log.delivered) == 1


def test_the_next_korean_day_is_swept_again() -> None:
    candidates = _Candidates([_candidate("g", "20260701")])
    log = _Log()
    _run(candidates, log)
    # 하루가 지났다는 사실은 기록 쪽이 날짜별로 판단한다. 가짜 기록을 비워 그 상황을 만든다.
    log.done = False

    result = _run(candidates, log, now=datetime(2026, 6, 25, 10, 0, tzinfo=KST))

    assert result.skipped_reason is None
    # 6월 25일에는 7월 1일 마감이 6일 남았으므로 새 알림이 없다.
    assert result.alerts == 0
    assert log.marked[-1] == (_TENANT, date(2026, 6, 25), 0)


def test_an_alert_that_was_already_recorded_is_counted_as_deduplicated() -> None:
    candidates = _Candidates([_candidate("d7", "20260701"), _candidate("d7", "20260701")])
    log = _Log()

    result = _run(candidates, log)

    assert result.alerts == 1
    assert result.deduplicated == 1
    assert log.marked == [(_TENANT, _TODAY, 1)]


def test_a_failed_delivery_does_not_close_the_day() -> None:
    candidates = _Candidates([_candidate("ok", "20260701"), _candidate("bad", "20260627")])
    log = _Log(fail_on="bad")

    with pytest.raises(RuntimeError, match="notification store unavailable"):
        _run(candidates, log)

    # 이미 전달한 알림은 남고, 점검은 끝난 것으로 기록되지 않아 다음 /tick 이 다시 시도한다.
    assert [a.grant_id for a in log.delivered] == ["ok"]
    assert log.marked == []
    assert log.done is False


def test_a_naive_clock_is_refused_before_anything_is_read() -> None:
    candidates = _Candidates([_candidate("d7", "20260701")])

    with pytest.raises(InvalidValue):
        _run(candidates, _Log(), now=datetime(2026, 6, 24, 10, 0))

    assert candidates.reads == []
