"""PLAN_70 Phase 7.8 + 사용자 결정 D2-10: 아침 점검은 점주가 정한 설정이며 사람 접수가 아닙니다.

순수 규칙만 확인합니다. 어느 한국 날짜에 점검이 열리는지, 점주가 켜고 끄고 값을 바꾸는 방식,
켤 때 필요한 입력(시각, 월 비용 한도, 근거·동의 확인), 시각 변경이 적용되는 날짜, 매장 월
비용 한도가 모델 호출 전에 점검을 멈추는 조건을 다룹니다.
"""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_morning_check import (
    MORNING_BASIS_REF,
    MORNING_BUDGET_SYSTEM_CEILING_KRW,
    MORNING_CHECK_FIRST_MINUTE,
    MORNING_CHECK_LAST_MINUTE,
    MORNING_CHECK_STEP_MINUTES,
    MORNING_POLICY_REF,
    MorningCheckInvalid,
    MorningCheckSetting,
    MorningCheckState,
    MorningDayOutcome,
    change_morning_check,
    decide_morning_budget,
    format_check_time,
    morning_case_id,
    morning_day_id,
    morning_setting_id,
    morning_slot_at,
    morning_source_ref,
    parse_check_time,
    plan_morning_day,
    validate_monthly_budget,
)
from src.domain.errors import (
    IllegalTransition,
    InvalidValue,
    ManagerContractConflict,
    PermissionDenied,
)

TENANT, STORE, OWNER = str(uuid4()), str(uuid4()), str(uuid4())
NOW = datetime(2026, 10, 10, 1, 0, tzinfo=UTC)  # 2026-10-10 10:00 KST
TODAY = date(2026, 10, 10)
NINE_THIRTY = 9 * 60 + 30


def setting(**changes):
    values = dict(
        tenant_id=TENANT,
        store_id=STORE,
        state=MorningCheckState.ON,
        version=2,
        epoch=1,
        check_minute=NINE_THIRTY,
        monthly_budget_krw=3000,
        created_at=NOW - timedelta(days=3),
        changed_at=NOW - timedelta(days=3),
        changed_by=OWNER,
        changed_by_role="owner",
        active_from=date(2026, 10, 8),
        basis_confirmed_by=OWNER,
        basis_confirmed_at=NOW - timedelta(days=3),
        basis_confirmed_role="owner",
        basis_ref=MORNING_BASIS_REF,
    )
    values.update(changes)
    return MorningCheckSetting(**values)


def off_setting(**changes):
    return setting(state=MorningCheckState.OFF, active_from=None, epoch=2, version=3, **changes)


def change(current, **kwargs):
    """점주가 보낸 요청 하나. 기본은 '현재 값 그대로' 이므로 바꿀 값만 넘깁니다."""
    request = dict(
        tenant_id=TENANT,
        store_id=STORE,
        actor_id=OWNER,
        actor_role="owner",
        enabled=current.state is MorningCheckState.ON if current else False,
        check_minute=None,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=current.version if current else 0,
        expected_epoch=current.epoch if current else 0,
        now=NOW,
    )
    request.update(kwargs)
    return change_morning_check(current, **request)


# --- 식별자 --------------------------------------------------------------------------------


def test_ids_are_stable_per_store_and_day_and_never_collide_across_them():
    day = date(2026, 10, 10)
    assert morning_setting_id(TENANT, STORE) == morning_setting_id(TENANT, STORE)
    assert morning_setting_id(TENANT, STORE) != morning_setting_id(TENANT, str(uuid4()))
    a, b = morning_day_id(TENANT, STORE, day), morning_day_id(TENANT, STORE, date(2026, 10, 11))
    assert a == morning_day_id(TENANT, STORE, day) and a != b
    assert morning_case_id(a) != morning_case_id(b) and morning_case_id(a) != a
    assert morning_source_ref(morning_setting_id(TENANT, STORE), day).endswith(":2026-10-10")


def test_policy_ref_and_slot_are_korean_time():
    slot = morning_slot_at(date(2026, 10, 10), NINE_THIRTY)
    assert slot == datetime(2026, 10, 10, 0, 30, tzinfo=UTC)  # 09:30 KST
    assert MORNING_POLICY_REF.startswith("manager.morning_check.")
    assert MORNING_BASIS_REF.startswith("manager.morning_check.basis.")


# --- 점검 시각: 허용 범위와 분 단위 정밀도 ----------------------------------------------------


def test_the_allowed_check_times_are_half_hours_from_0500_to_1130():
    assert (MORNING_CHECK_FIRST_MINUTE, MORNING_CHECK_LAST_MINUTE, MORNING_CHECK_STEP_MINUTES) == (
        300,
        690,
        30,
    )
    assert parse_check_time("05:00") == 300
    assert parse_check_time("09:30") == 570
    assert parse_check_time("11:30") == 690
    assert format_check_time(570) == "09:30" and format_check_time(300) == "05:00"


@pytest.mark.parametrize(
    "value",
    ["04:30", "04:59", "12:00", "11:31", "09:15", "09:45", "9:30", "09:30:00", "0930", "", "ab:cd"],
)
def test_a_check_time_outside_the_range_or_the_step_is_refused(value):
    with pytest.raises(MorningCheckInvalid) as error:
        parse_check_time(value)
    assert error.value.code == "morning_check_time_invalid"
    assert isinstance(error.value, InvalidValue)


@pytest.mark.parametrize("value", [570, None, True, 9.5, ["09:30"]])
def test_a_check_time_must_be_a_text_in_hh_mm_form(value):
    with pytest.raises(MorningCheckInvalid):
        parse_check_time(value)


# --- 월 비용 한도: 0 초과 정수와 시스템 안전 상한 ----------------------------------------------


def test_the_system_ceiling_is_a_fixed_constant_that_overrides_the_users_value():
    assert MORNING_BUDGET_SYSTEM_CEILING_KRW == 300_000
    assert validate_monthly_budget(1) == 1
    assert validate_monthly_budget(MORNING_BUDGET_SYSTEM_CEILING_KRW) == 300_000
    with pytest.raises(MorningCheckInvalid) as error:
        validate_monthly_budget(MORNING_BUDGET_SYSTEM_CEILING_KRW + 1)
    assert error.value.code == "morning_check_budget_invalid"


@pytest.mark.parametrize("value", [0, -1, 1.5, True, False, "3000", None, 300_001])
def test_a_store_limit_must_be_a_whole_amount_above_zero_and_within_the_ceiling(value):
    with pytest.raises(MorningCheckInvalid) as error:
        validate_monthly_budget(value)
    assert error.value.code == "morning_check_budget_invalid"


# --- 점검이 열리는 날 ---------------------------------------------------------------------------


def test_a_check_waits_for_its_time_and_then_opens_only_that_korean_day():
    before = datetime(2026, 10, 10, 0, 29, tzinfo=UTC)  # 09:29 KST
    assert plan_morning_day(setting(), now=before) is None
    plan = plan_morning_day(setting(), now=datetime(2026, 10, 10, 0, 30, tzinfo=UTC))
    assert plan is not None and plan.business_date == TODAY
    assert plan.slot_at == datetime(2026, 10, 10, 0, 30, tzinfo=UTC)


def test_days_missed_while_nothing_ran_never_come_back_only_today_can_open():
    plan = plan_morning_day(setting(), now=NOW)
    assert plan is not None and plan.business_date == TODAY
    older = setting(active_from=date(2026, 9, 1), created_at=NOW - timedelta(days=30))
    assert plan_morning_day(older, now=NOW) == plan


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 10, 9, 14, 59, tzinfo=UTC), date(2026, 10, 9)),  # 23:59 KST
        (datetime(2026, 10, 9, 15, 0, tzinfo=UTC), date(2026, 10, 10)),  # 00:00 KST
    ],
)
def test_the_day_is_the_korean_day_not_the_utc_day(now, expected):
    # 05:00 이전은 저장할 수 없는 시각이므로, 이 시험은 값 검증 없이 날짜 계산만 봅니다.
    early = replace(setting(active_from=date(2026, 10, 1)), check_minute=0)
    plan = plan_morning_day(early, now=now)
    assert plan is not None and plan.business_date == expected


def test_an_off_setting_plans_nothing_at_any_time():
    for hours in (0, 1, 5, 13, 23):
        assert plan_morning_day(off_setting(), now=NOW.replace(hour=hours)) is None


def test_a_check_never_opens_before_the_day_the_owner_started_it():
    started_tomorrow = setting(active_from=date(2026, 10, 11))
    assert plan_morning_day(started_tomorrow, now=NOW) is None
    tomorrow = datetime(2026, 10, 11, 1, 0, tzinfo=UTC)
    plan = plan_morning_day(started_tomorrow, now=tomorrow)
    assert plan is not None and plan.business_date == date(2026, 10, 11)


def test_a_new_check_time_applies_from_the_next_korean_day_and_never_today():
    pending = setting(
        check_minute=11 * 60,
        previous_check_minute=NINE_THIRTY,
        check_minute_effective_from=date(2026, 10, 11),
    )
    assert pending.check_minute_on(TODAY) == NINE_THIRTY
    assert pending.check_minute_on(date(2026, 10, 11)) == 11 * 60
    # 오늘은 이전 시각(09:30)으로 열립니다. 새 시각(11:00)은 내일부터입니다.
    assert plan_morning_day(pending, now=NOW) is not None
    next_morning = datetime(2026, 10, 11, 1, 30, tzinfo=UTC)  # 10:30 KST, 새 시각 11:00 전
    assert plan_morning_day(pending, now=next_morning) is None
    assert plan_morning_day(pending, now=datetime(2026, 10, 11, 2, 0, tzinfo=UTC)) is not None


# --- 켜기: 필수 입력과 근거·동의 확인 ---------------------------------------------------------


def test_the_first_save_creates_a_row_from_nothing_and_off_is_the_default():
    saved = change(None, enabled=False, check_minute=NINE_THIRTY, monthly_budget_krw=3000)
    assert (saved.state, saved.version, saved.epoch) == (MorningCheckState.OFF, 1, 0)
    assert (saved.check_minute, saved.monthly_budget_krw) == (NINE_THIRTY, 3000)
    assert saved.basis_confirmed_by is None and saved.active_from is None
    assert (saved.changed_by, saved.changed_by_role, saved.changed_at) == (OWNER, "owner", NOW)


def test_turning_on_without_a_limit_is_refused():
    with pytest.raises(MorningCheckInvalid) as error:
        change(None, enabled=True, check_minute=NINE_THIRTY, basis_confirmed=True)
    assert error.value.code == "morning_check_budget_required"
    with pytest.raises(MorningCheckInvalid) as error:
        change(off_setting(monthly_budget_krw=None), enabled=True, basis_confirmed=True)
    assert error.value.code == "morning_check_budget_required"


def test_turning_on_without_a_time_is_refused():
    with pytest.raises(MorningCheckInvalid) as error:
        change(None, enabled=True, monthly_budget_krw=3000, basis_confirmed=True)
    assert error.value.code == "morning_check_time_required"


@pytest.mark.parametrize("confirmed", [False, None, "true", 1])
def test_turning_on_without_the_basis_and_consent_confirmation_is_refused(confirmed):
    with pytest.raises(MorningCheckInvalid) as error:
        change(
            None,
            enabled=True,
            check_minute=NINE_THIRTY,
            monthly_budget_krw=3000,
            basis_confirmed=confirmed,
        )
    assert error.value.code == "morning_check_basis_required"


def test_turning_on_records_who_confirmed_the_basis_and_when():
    on = change(
        None,
        enabled=True,
        check_minute=NINE_THIRTY,
        monthly_budget_krw=3000,
        basis_confirmed=True,
    )
    assert (on.state, on.version, on.epoch) == (MorningCheckState.ON, 1, 1)
    assert on.basis_confirmed_by == OWNER and on.basis_confirmed_at == NOW
    assert on.basis_confirmed_role == "owner" and on.basis_ref == MORNING_BASIS_REF


def test_turning_on_an_existing_off_setting_confirms_again_and_keeps_stored_values():
    on = change(off_setting(), enabled=True, basis_confirmed=True)
    assert (on.state, on.version, on.epoch) == (MorningCheckState.ON, 4, 3)
    assert (on.check_minute, on.monthly_budget_krw) == (NINE_THIRTY, 3000)
    assert on.basis_confirmed_at == NOW
    with pytest.raises(MorningCheckInvalid):
        change(off_setting(), enabled=True)


def test_a_head_office_admin_may_turn_it_on_and_is_recorded_with_that_role():
    admin = str(uuid4())
    on = change(
        off_setting(),
        enabled=True,
        basis_confirmed=True,
        actor_id=admin,
        actor_role="hq_admin",
    )
    assert on.basis_confirmed_by == admin and on.basis_confirmed_role == "hq_admin"
    assert on.changed_by_role == "hq_admin"


@pytest.mark.parametrize("role", ["store_manager", "staff", "customer", ""])
def test_only_an_owner_or_head_office_can_change_the_setting(role):
    with pytest.raises(PermissionDenied):
        change(off_setting(), enabled=True, basis_confirmed=True, actor_role=role)


# --- 켠 날의 시작: 오늘 시각 전이면 오늘, 지났으면 내일 --------------------------------------


def test_turning_on_before_todays_time_starts_today():
    before_slot = datetime(2026, 10, 10, 0, 0, tzinfo=UTC)  # 09:00 KST, 시각 09:30 전
    on = change(off_setting(), enabled=True, basis_confirmed=True, now=before_slot)
    assert on.active_from == TODAY
    assert plan_morning_day(on, now=datetime(2026, 10, 10, 0, 30, tzinfo=UTC)) is not None


def test_turning_on_after_todays_time_starts_tomorrow_so_no_surprise_run_happens():
    on = change(off_setting(), enabled=True, basis_confirmed=True)  # 10:00 KST, 시각 09:30 후
    assert on.active_from == date(2026, 10, 11)
    assert plan_morning_day(on, now=NOW) is None
    assert plan_morning_day(on, now=datetime(2026, 10, 11, 0, 30, tzinfo=UTC)) is not None


def test_turning_on_exactly_at_the_time_waits_for_tomorrow():
    exactly = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)
    on = change(off_setting(), enabled=True, basis_confirmed=True, now=exactly)
    assert on.active_from == date(2026, 10, 11)


def test_the_start_day_follows_the_korean_calendar_at_midnight():
    # 2026-10-10 23:50 KST 에 켜면, 이미 시각이 지났으므로 시작일은 11일입니다.
    late = datetime(2026, 10, 10, 14, 50, tzinfo=UTC)
    on = change(off_setting(), enabled=True, basis_confirmed=True, now=late)
    assert on.active_from == date(2026, 10, 11)
    # 2026-10-11 00:10 KST 에 켜면 한국 날짜는 11일이고 09:30 전이므로 같은 날부터입니다.
    just_after = datetime(2026, 10, 10, 15, 10, tzinfo=UTC)
    assert change(
        off_setting(), enabled=True, basis_confirmed=True, now=just_after
    ).active_from == date(2026, 10, 11)


# --- 끄기 ------------------------------------------------------------------------------------


def test_turning_off_is_a_version_and_epoch_compare_and_set_and_keeps_the_confirmation_record():
    off = change(setting(), enabled=False)
    assert (off.state, off.version, off.epoch, off.changed_at) == (
        MorningCheckState.OFF,
        3,
        2,
        NOW,
    )
    assert off.active_from is None
    assert off.basis_confirmed_by == OWNER, "끈 뒤에도 마지막 확인 기록은 남습니다"
    with pytest.raises(ManagerContractConflict):
        change(setting(), enabled=False, expected_version=7)
    with pytest.raises(ManagerContractConflict):
        change(setting(), enabled=False, expected_epoch=9)


def test_an_off_setting_is_not_reset_by_saving_the_same_values():
    with pytest.raises(IllegalTransition):
        change(off_setting(), enabled=False)


# --- 켜진 채로 값만 바꾸기 --------------------------------------------------------------------


def test_changing_the_limit_while_on_keeps_the_epoch_and_needs_no_new_confirmation():
    changed = change(setting(), enabled=True, monthly_budget_krw=5000)
    assert (changed.state, changed.version, changed.epoch) == (MorningCheckState.ON, 3, 1)
    assert changed.monthly_budget_krw == 5000
    assert changed.basis_confirmed_at == setting().basis_confirmed_at, "확인은 켤 때 한 번입니다"
    assert changed.active_from == setting().active_from


def test_changing_the_time_while_on_applies_from_tomorrow_and_keeps_todays_time():
    changed = change(setting(), enabled=True, check_minute=11 * 60)
    assert changed.check_minute == 11 * 60
    assert changed.previous_check_minute == NINE_THIRTY
    assert changed.check_minute_effective_from == date(2026, 10, 11)
    assert changed.check_minute_on(TODAY) == NINE_THIRTY
    assert changed.check_minute_on(date(2026, 10, 11)) == 11 * 60
    assert (changed.version, changed.epoch) == (3, 1)


def test_changing_the_time_twice_in_one_day_keeps_the_time_that_is_in_force_today():
    first = change(setting(), enabled=True, check_minute=11 * 60)
    second = change(first, enabled=True, check_minute=10 * 60)
    assert second.previous_check_minute == NINE_THIRTY
    assert second.check_minute == 10 * 60
    assert second.check_minute_effective_from == date(2026, 10, 11)


def test_a_time_change_made_after_the_effective_day_started_uses_that_days_time():
    applied = setting(
        check_minute=11 * 60,
        previous_check_minute=NINE_THIRTY,
        check_minute_effective_from=date(2026, 10, 9),
    )
    changed = change(applied, enabled=True, check_minute=10 * 60)
    assert changed.previous_check_minute == 11 * 60, "오늘 적용 중인 시각은 11:00 입니다"
    assert changed.check_minute_effective_from == date(2026, 10, 11)


def test_saving_values_while_off_applies_the_time_at_once_because_nothing_runs():
    changed = change(off_setting(), enabled=False, check_minute=7 * 60)
    assert changed.check_minute == 7 * 60
    assert changed.previous_check_minute is None and changed.check_minute_effective_from is None
    assert (changed.version, changed.epoch) == (4, 2)


def test_turning_on_with_a_new_time_in_the_same_request_applies_that_time_to_the_start_day():
    on = change(
        off_setting(),
        enabled=True,
        check_minute=6 * 60 + 30,
        basis_confirmed=True,
        now=datetime(2026, 10, 9, 20, 0, tzinfo=UTC),  # 05:00 KST 10일, 06:30 전
    )
    assert on.check_minute == 6 * 60 + 30 and on.previous_check_minute is None
    assert on.active_from == TODAY


def test_saving_nothing_new_is_not_a_change():
    with pytest.raises(IllegalTransition):
        change(setting(), enabled=True)
    with pytest.raises(IllegalTransition):
        change(setting(), enabled=True, check_minute=NINE_THIRTY, monthly_budget_krw=3000)
    with pytest.raises(IllegalTransition):
        change(None, enabled=False)


def test_a_stale_request_conflicts_and_a_missing_row_expects_version_zero():
    with pytest.raises(ManagerContractConflict):
        change(None, enabled=False, check_minute=NINE_THIRTY, expected_version=1)
    with pytest.raises(ManagerContractConflict):
        change(None, enabled=False, check_minute=NINE_THIRTY, expected_epoch=1)
    with pytest.raises(ManagerContractConflict):
        change(setting(), enabled=True, monthly_budget_krw=5000, expected_version=0)


def test_values_in_a_request_are_validated_even_when_the_setting_stays_off():
    with pytest.raises(MorningCheckInvalid):
        change(None, enabled=False, check_minute=4 * 60)
    with pytest.raises(MorningCheckInvalid):
        change(None, enabled=False, monthly_budget_krw=MORNING_BUDGET_SYSTEM_CEILING_KRW + 1)


def test_an_explicit_on_or_off_is_required():
    with pytest.raises(InvalidValue):
        change(setting(), enabled="yes")


# --- 비용 한도 판단 ---------------------------------------------------------------------------


def test_the_store_limit_stops_a_check_at_the_limit_not_after_it():
    assert decide_morning_budget(spent_krw=0, cap_krw=3000) is MorningDayOutcome.OPENED
    assert decide_morning_budget(spent_krw=2999, cap_krw=3000) is MorningDayOutcome.OPENED
    assert decide_morning_budget(spent_krw=3000, cap_krw=3000) is MorningDayOutcome.BUDGET_EXHAUSTED
    assert decide_morning_budget(spent_krw=9999, cap_krw=3000) is MorningDayOutcome.BUDGET_EXHAUSTED
    assert decide_morning_budget(spent_krw=0, cap_krw=0) is MorningDayOutcome.BUDGET_EXHAUSTED


# --- 잘못된 설정 객체 -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"check_minute": -1},
        {"check_minute": 1440},
        {"monthly_budget_krw": -1},
        {"version": 0},
        {"epoch": -1},
        {"state": "on"},
        {"store_id": "not-a-uuid"},
        {"created_at": datetime(2026, 10, 10, 1, 0)},
        # 켜진 설정은 시각, 한도, 시작일, 근거 확인을 모두 가져야 합니다.
        {"monthly_budget_krw": None},
        {"monthly_budget_krw": 0},
        {"check_minute": None},
        {"active_from": None},
        {"basis_confirmed_by": None},
        {"basis_confirmed_at": None},
        {"basis_confirmed_role": "staff"},
        {"basis_ref": None},
        # 이전 시각과 적용 시작일은 함께 있거나 함께 없어야 합니다.
        {"previous_check_minute": 570},
        {"check_minute_effective_from": date(2026, 10, 11)},
    ],
)
def test_a_malformed_setting_is_refused(changes):
    with pytest.raises(InvalidValue):
        setting(**changes)


def test_an_off_setting_may_have_no_time_and_no_limit():
    blank = off_setting(check_minute=None, monthly_budget_krw=None)
    assert blank.check_minute is None and blank.monthly_budget_krw is None


@pytest.mark.parametrize(("spent", "cap"), [(-1, 10), (1, -1), (1.5, 10), (True, 10)])
def test_budget_inputs_are_whole_non_negative_amounts(spent, cap):
    with pytest.raises(InvalidValue):
        decide_morning_budget(spent_krw=spent, cap_krw=cap)


def test_the_clock_must_be_timezone_aware():
    with pytest.raises(InvalidValue):
        plan_morning_day(replace(setting()), now=datetime(2026, 10, 10, 1, 0))
