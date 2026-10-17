"""아침 점검 설정의 허용 범위는 도메인 상수와 migration이 같은 값을 써야 한다 (사용자 결정 D2-10).

화면이 고르는 시각과 한도는 도메인이 검증하고, 같은 범위를 DB 제약과 trigger가 다시 확인한다.
두 곳 중 하나만 바뀌면 점주가 저장할 수 있다고 믿은 값이 DB에서 거절되거나, 반대로 DB가 허용하지
않아야 할 값이 통과한다. 그래서 숫자를 SQL 본문에서 읽어 도메인 상수와 대조한다.
"""

import re
from pathlib import Path

from src.domain.entities.manager_morning_check import (
    MORNING_BUDGET_SYSTEM_CEILING_KRW,
    MORNING_CHECK_FIRST_MINUTE,
    MORNING_CHECK_LAST_MINUTE,
    MORNING_CHECK_STEP_MINUTES,
)

MIGRATIONS = Path(__file__).resolve().parents[3] / "src/infrastructure/persistence/migrations"
SETTINGS = (MIGRATIONS / "0252_p71_mset_morning_owner_settings.sql").read_text(encoding="utf-8")
GUARDS = (MIGRATIONS / "0253_p71_mset_morning_owner_guards.sql").read_text(encoding="utf-8")


def test_the_budget_ceiling_in_the_table_check_is_the_domain_ceiling():
    [ceiling] = re.findall(r"monthly_budget_krw<=(\d+)", SETTINGS)
    assert int(ceiling) == MORNING_BUDGET_SYSTEM_CEILING_KRW


def test_the_value_function_uses_the_domain_time_range_step_and_ceiling():
    [first, last, step] = re.findall(
        r"p_minute BETWEEN (\d+) AND (\d+) AND p_minute % (\d+) = 0", GUARDS
    )[0]
    assert (int(first), int(last), int(step)) == (
        MORNING_CHECK_FIRST_MINUTE,
        MORNING_CHECK_LAST_MINUTE,
        MORNING_CHECK_STEP_MINUTES,
    )
    [low, high] = re.findall(r"p_budget BETWEEN (\d+) AND (\d+)", GUARDS)[0]
    assert (int(low), int(high)) == (1, MORNING_BUDGET_SYSTEM_CEILING_KRW)
