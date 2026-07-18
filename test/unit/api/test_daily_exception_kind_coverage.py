"""근태 예외 어휘 커버리지 센서 (진단 #21 발산 조사).

api에 근태 상태 → 예외 어휘 매핑이 **두 개** 있다:
- `_ATTENDANCE_EXCEPTION_TYPE` — 근태 예외 목록 표면(6개)
- `_DAILY_ATTENDANCE_EXCEPTION_KIND` — 일일 운영 요약(과거 4개)

둘 다 "어떤 상태가 예외인가"라는 같은 질문에 답하는데 답이 달랐다. 일일 요약이
sick_leave·unscheduled를 빼는 바람에 병가 직원이 있는 날 점주 화면은 "예외 없음"을
띄웠고, 그 행은 정상 요약(`on_time`만 셈)에도 안 들어가 **양쪽에서 동시에 사라졌다**.

정본은 도메인 `EXCEPTION_STATUSES`다. 두 매핑 모두 그것을 정확히 덮어야 한다.
"""

from __future__ import annotations

from src.domain.services.attendance_exception import EXCEPTION_STATUSES
from src.domain.value_objects.attendance import AttendanceStatus
from src.infrastructure.api.operations import (
    _ATTENDANCE_EXCEPTION_TYPE,
    _DAILY_ATTENDANCE_EXCEPTION_KIND,
)


class TestDailyExceptionKindCoverage:
    def test_daily_kinds_cover_every_exception_status(self) -> None:
        """회귀 고정: 4개만 덮어 sick_leave·unscheduled를 탈락시키던 사건."""
        assert set(_DAILY_ATTENDANCE_EXCEPTION_KIND) == EXCEPTION_STATUSES

    def test_daily_kinds_never_claim_on_time_is_an_exception(self) -> None:
        assert AttendanceStatus.ON_TIME not in _DAILY_ATTENDANCE_EXCEPTION_KIND

    def test_daily_kind_names_are_unique(self) -> None:
        values = list(_DAILY_ATTENDANCE_EXCEPTION_KIND.values())
        assert len(set(values)) == len(values)


class TestTwoVocabulariesAgreeOnMembership:
    def test_the_exception_list_covers_the_same_statuses(self) -> None:
        """두 표면이 서로 다른 집합을 예외로 보면 같은 날에 다른 것을 보고한다."""
        assert {AttendanceStatus(k) for k in _ATTENDANCE_EXCEPTION_TYPE} == EXCEPTION_STATUSES

    def test_both_mappings_have_the_same_domain(self) -> None:
        assert {AttendanceStatus(k) for k in _ATTENDANCE_EXCEPTION_TYPE} == set(
            _DAILY_ATTENDANCE_EXCEPTION_KIND
        )
