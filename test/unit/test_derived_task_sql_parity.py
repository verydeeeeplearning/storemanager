"""파생 업무의 한도와 짝은 코드와 데이터베이스 검사가 같은 값을 쓴다 (PLAN71 R2, RM-02).

파생 업무를 막는 마지막 확인은 migration 0308의 제약과 trigger다. 이 SQL은 한도, 기능, 위임 행동의
짝을 따로 적어 두므로, 코드의 값이 바뀌었는데 SQL이 그대로면 정상 업무가 거부되고 반대로 SQL만
바뀌면 한도를 넘은 업무가 통과한다. 두 곳이 어긋나면 이 시험이 발화한다.
"""

import re
from pathlib import Path

from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeupKind
from src.domain.entities.manager_derived_task import (
    CONDITION_MAX_COUNT,
    MAX_TASKS_PER_RUN,
    MAX_TASKS_PER_STORE_DAY,
    SUMMARY_MAX_LENGTH,
)
from src.domain.services.standing_acceptance import ACCEPT_ACTION_BY_FEATURE

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0308_p71_derived_task_source.sql"
)
PAIR = re.compile(r"WHEN '(F\d{2})' THEN '([a-z_]+)'")


def sql_text():
    return (
        MIGRATION.read_text(encoding="utf-8")
        + "\n"
        + MIGRATION.with_name("0317_p71_manager_inventory_observation.sql").read_text(
            encoding="utf-8"
        )
    )


def sql_pairs(text):
    case = text[text.rindex("expected := CASE p_feature") :]
    case = case[: case.index("END IF;")]
    return dict(PAIR.findall(case))


def quoted_list(text, anchor):
    """The quoted words of the first `IN (...)` list after the anchor, wherever it wraps."""
    match = re.compile(r"IN\s*\(([^)]*)\)").search(text, text.index(anchor))
    assert match is not None
    return re.findall(r"'([A-Za-z_0-9]+)'", match.group(1))


def test_the_run_limit_in_the_table_is_the_domain_limit():
    pattern = r"ordinal smallint NOT NULL CHECK\(ordinal BETWEEN (\d+) AND (\d+)\)"
    [(low, high)] = re.findall(pattern, sql_text())
    assert (int(low), int(high)) == (1, MAX_TASKS_PER_RUN)


def test_the_store_day_limit_in_the_trigger_is_the_domain_limit():
    [limit] = re.findall(r"opened_today>=(\d+)", sql_text())
    assert int(limit) == MAX_TASKS_PER_STORE_DAY


def test_the_summary_and_condition_bounds_are_the_domain_bounds():
    text = sql_text()
    [(low, high)] = re.findall(r"length\(btrim\(work_summary\)\) BETWEEN (\d+) AND (\d+)", text)
    assert (int(low), int(high)) == (1, SUMMARY_MAX_LENGTH)
    [count] = re.findall(r"jsonb_array_length\(completion_conditions\)<=(\d+)", text)
    assert int(count) == CONDITION_MAX_COUNT


def test_the_table_accepts_exactly_the_features_and_actions_the_code_delegates():
    text = sql_text().split("ALTER TABLE agent_manager_derived_tasks", 1)[1]
    assert set(quoted_list(text, "CHECK(feature_id")) == set(ACCEPT_ACTION_BY_FEATURE)
    assert set(quoted_list(text, "CHECK(delegation_action")) == set(
        ACCEPT_ACTION_BY_FEATURE.values()
    )


def test_the_database_uses_the_same_feature_action_pairs_as_the_code():
    assert sql_pairs(sql_text()) == dict(ACCEPT_ACTION_BY_FEATURE)


def test_the_wake_kind_is_the_one_the_code_enumerates():
    assert ManagerAgentWakeupKind.DERIVED_TASK.value == "derived_task"
    kinds = quoted_list(sql_text(), "CHECK(kind IN ('message'")
    assert set(kinds) == {kind.value for kind in ManagerAgentWakeupKind}


def test_the_sensor_fires_when_the_database_drifts():
    """통제: SQL의 값 하나를 바꾸면 위 비교가 달라진다. 비교가 아무것도 지키지 않는 일을 막는다."""
    text = sql_text()
    pair = text.replace("'F05' THEN 'accept_margin_work'", "'F05' THEN 'accept_schedule_work'")
    assert pair != text and sql_pairs(pair) != dict(ACCEPT_ACTION_BY_FEATURE)
    day = text.replace("opened_today>=10", "opened_today>=11")
    assert day != text and re.findall(r"opened_today>=(\d+)", day) != [str(MAX_TASKS_PER_STORE_DAY)]
    run = text.replace("ordinal BETWEEN 1 AND 3", "ordinal BETWEEN 1 AND 4")
    assert run != text and "BETWEEN 1 AND 4" in run
