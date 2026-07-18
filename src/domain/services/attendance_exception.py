"""근태 예외 판정 — 무엇이 점주가 봐야 할 예외이고, 무엇이 급여 검토를 요구하는가.

이 규칙이 도메인에 있어야 하는 이유는 api에서 **두 갈래로 갈라져 있었기 때문**이다
(진단 #21 발산 조사):

- `_ATTENDANCE_EXCEPTION_TYPE`(근태 예외 목록)은 on_time을 뺀 6개 상태를 예외로 봤다
- `attendance_exception_kinds`(일일 운영 요약)는 4개만 봐서 **sick_leave·unscheduled를
  조용히 탈락**시켰다 — 병가 직원이 있는 날 점주는 "예외 없음"을 봤고, 그 행은 정상 요약
  (`on_time`만 셈)에도 안 들어가 사영의 양쪽에서 동시에 사라졌다

또 하나의 발산은 급여 라벨이었다. api는 `payroll_impact = status != "unscheduled"`로
**스케줄 없이 일한 시간을 "급여 영향 없음"으로 표시**했다. 사실은 정반대다:

- `AttendanceStatus.UNSCHEDULED` 주석의 "근태평가 제외"는 근태 *평가*에서 빠진다는
  뜻이지 급여에서 빠진다는 뜻이 아니다
- 급여 계산 단위인 `Shift`에는 planned 개념 자체가 없다(`entities/shift.py`) —
  `compute_payslip`은 구조적으로 스케줄 유무를 구분할 수 **없고**, 실근무 시간을
  그대로 BASE에 산입한 뒤 야간·휴일 가산까지 태운다

즉 계획 없이 나와서 일한 시간은 전액 지급된다. 그것을 "영향 없음"이라 표시하는 것은
점주에게 사실과 반대되는 정보를 주는 것이고, 예외 검토를 건너뛰게 만든다.
"""

from __future__ import annotations

from src.domain.value_objects.attendance import AttendanceStatus

#: 점주가 확인해야 할 근태 예외. 정시 출근만 예외가 아니다.
#: (PEO-02 질의의 `status <> 'on_time'`과 같은 정의다 — 두 곳이 갈라지지 않게 여기가 정본)
EXCEPTION_STATUSES = frozenset(AttendanceStatus) - {AttendanceStatus.ON_TIME}


def is_attendance_exception(status: AttendanceStatus) -> bool:
    """이 상태가 점주 확인 대상 예외인가."""
    return status in EXCEPTION_STATUSES


def attendance_exception_affects_payroll(status: AttendanceStatus) -> bool:
    """이 예외가 급여 검토(A2)를 요구하는가.

    모든 예외가 그렇다. 지급을 **늘리거나**(UNSCHEDULED — 계획 없이 일한 시간이 전액
    지급된다), **줄이거나**(LATE·EARLY_LEAVE), **미지급 위험을 만들기**(RECORD_MISSING·
    CONFIRMED_ABSENCE·SICK_LEAVE) 때문이다.

    특히 UNSCHEDULED를 제외하지 마라 — 그 실수가 실제로 있었다(모듈 docstring 참조).
    """
    return is_attendance_exception(status)
