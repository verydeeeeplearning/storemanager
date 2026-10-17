# ruff: noqa: E501
"""목표 성공 기준의 SQL 함수와 제약을 응용 계층 없이 직접 확인한다 (PLAN71 R2, DEC-R03).

## 무엇을 확인하나

- 기준 충족 함수는 네 방향 모두에서 기준값 아래, 같음, 위를 정확히 가른다.
- 지표 목록 검사는 모양이 어긋난 목록을 거절하고, 올바른 목록만 받는다.
- 성공을 정하는 핵심은 이름과 서술을 빼고 주 지표와 방어 지표만 키 순서로 남긴다.
- 표 제약은 기간 길이, 판 번호와 직전 판, 판정 종류와 근거 칸의 일치를 직접 막는다.
"""

from __future__ import annotations

import json
from copy import deepcopy
from uuid import uuid4

import psycopg.errors
import pytest

pytestmark = pytest.mark.integration


def fn(admin, sql, *params):
    return admin.execute(sql, params).fetchone()["v"]


# ── 기준 충족 ──────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("direction", "below", "equal", "above"),
    [
        ("decrease_from_baseline", True, False, False),
        ("not_increase_from_baseline", True, True, False),
        ("at_least", False, True, True),
        ("at_most", True, True, False),
    ],
)
def test_each_direction_compares_the_value_with_its_reference(
    pg_admin, direction, below, equal, above
):
    def met(value):
        return fn(pg_admin, "SELECT app.goal_metric_satisfied(%s,10,%s) AS v", direction, value)

    assert (met(9), met(10), met(11)) == (below, equal, above)


def test_an_unknown_direction_is_never_satisfied(pg_admin):
    assert fn(pg_admin, "SELECT app.goal_metric_satisfied('sideways',10,1) AS v") is False


# ── 지표 목록 검사 ─────────────────────────────────────────────────────────────────────


def metric(**changes):
    values = {
        "key": "stockout_days",
        "label": "품절 일수",
        "role": "primary",
        "origin": "owner_stated",
        "direction": "decrease_from_baseline",
        "reference": "6",
        "definition": "재고 원장에서 재고 0이 하루 종일 이어진 날 수",
    }
    values.update(changes)
    return values


def guard(**changes):
    values = {
        "key": "waste_cost_krw",
        "label": "폐기 비용",
        "role": "guard",
        "direction": "not_increase_from_baseline",
        "reference": "120000",
        "definition": "폐기 기록의 원가 합계",
    }
    return metric(**(values | changes))


def helper(**changes):
    values = {
        "key": "order_lead_days",
        "label": "발주 소요일",
        "role": "auxiliary",
        "origin": "agent_defined",
        "direction": "at_most",
        "reference": "2",
        "definition": "발주부터 입고까지 평균 일수",
    }
    return metric(**(values | changes))


def valid(admin, metrics):
    return fn(admin, "SELECT app.goal_metrics_valid(%s::jsonb) AS v", json.dumps(metrics))


def test_a_well_formed_metric_list_is_accepted(pg_admin):
    assert valid(pg_admin, [metric()])
    assert valid(pg_admin, [metric(), guard(), helper()])
    assert valid(pg_admin, [metric(reference="-3.5")])
    assert valid(pg_admin, [metric(key=f"k{i}") for i in range(8)])


@pytest.mark.parametrize(
    ("what", "metrics"),
    [
        ("빈 목록", []),
        ("아홉 개", [metric(key=f"k{i}") for i in range(9)]),
        ("객체가 아님", ["stockout_days"]),
        ("배열이 아님", {"key": "stockout_days"}),
        ("주 지표 없음", [guard(), helper()]),
        ("키 중복", [metric(), metric()]),
        ("키 모양", [metric(key="Stockout")]),
        ("키가 숫자로 시작", [metric(key="1stockout")]),
        ("키가 너무 긺", [metric(key="a" * 65)]),
        ("역할 모름", [metric(role="boss")]),
        ("방향 모름", [metric(direction="sideways")]),
        ("출처 모름", [metric(origin="someone")]),
        ("보조인데 점주 출처", [metric(), helper(origin="owner_stated")]),
        ("주 지표인데 에이전트 출처", [metric(origin="agent_defined")]),
        ("기준값이 숫자 아님", [metric(reference="six")]),
        ("기준값이 지수 표기", [metric(reference="1e3")]),
        ("이름 비어 있음", [metric(label="   ")]),
        ("이름이 너무 긺", [metric(label="가" * 81)]),
        ("서술 비어 있음", [metric(definition="   ")]),
        ("서술이 너무 긺", [metric(definition="가" * 201)]),
    ],
)
def test_a_malformed_metric_list_is_refused(pg_admin, what, metrics):
    assert valid(pg_admin, metrics) is False, what


def test_a_metric_missing_a_required_field_is_refused(pg_admin):
    for field in ("key", "label", "role", "origin", "direction", "reference", "definition"):
        broken = metric()
        del broken[field]
        assert valid(pg_admin, [broken]) is False, field


def test_the_length_limits_are_inclusive(pg_admin):
    assert valid(pg_admin, [metric(label="가" * 80, definition="나" * 200, key="a" * 64)])


# ── 성공을 정하는 핵심 ─────────────────────────────────────────────────────────────────


def test_the_deciding_core_drops_wording_keeps_primaries_and_guards_and_sorts_by_key(pg_admin):
    metrics = [guard(), helper(), metric()]
    core = fn(pg_admin, "SELECT app.goal_deciding_core(%s::jsonb) AS v", json.dumps(metrics))
    assert [m["key"] for m in core] == ["stockout_days", "waste_cost_krw"]
    assert all("label" not in m and "definition" not in m for m in core)
    assert {m["role"] for m in core} == {"primary", "guard"}
    reworded = [
        guard(),
        helper(label="바뀐 이름"),
        metric(label="바뀐 이름", definition="바뀐 서술"),
    ]
    assert (
        fn(pg_admin, "SELECT app.goal_deciding_core(%s::jsonb) AS v", json.dumps(reworded)) == core
    )
    relaxed = deepcopy(metrics)
    relaxed[2]["reference"] = "9"
    assert (
        fn(pg_admin, "SELECT app.goal_deciding_core(%s::jsonb) AS v", json.dumps(relaxed)) != core
    )


# ── 표 제약: 트리거를 끄고 직접 넣어 제약만 본다 ─────────────────────────────────────────


def raw_version(admin, **changes):
    values = {
        "tenant_id": str(uuid4()),
        "goal_id": str(uuid4()),
        "version": 1,
        "store_id": str(uuid4()),
        "statement": "품절을 줄여 주세요",
        "metrics": json.dumps([metric()]),
        "window_start": "2026-10-01",
        "window_end": "2026-10-31",
        "effective_from": "2026-10-01T00:00:00+00",
        "supersedes_version": None,
        "revision_kind": None,
        "proposer": "owner",
        "acting_for_actor_id": str(uuid4()),
        "tool_call_ref": f"call-{uuid4()}",
        "reason": "점주의 말씀",
        "recorded_at": "2026-10-01T00:00:00+00",
    }
    values.update(changes)
    columns = ",".join(values)
    marks = ",".join("%s::jsonb" if key == "metrics" else "%s" for key in values)
    admin.execute("SET session_replication_role = replica")
    try:
        admin.execute(
            f"INSERT INTO manager_goal_criteria_versions({columns}) VALUES ({marks})",
            tuple(values.values()),
        )
    finally:
        admin.execute("SET session_replication_role = DEFAULT")


def test_a_well_formed_version_row_is_accepted_by_the_table(pg_admin):
    raw_version(pg_admin)
    raw_version(
        pg_admin,
        version=2,
        supersedes_version=1,
        revision_kind="measurement_definition",
        proposer="agent",
    )


@pytest.mark.parametrize(
    ("what", "changes"),
    [
        ("기간이 366일", {"window_end": "2027-10-02"}),
        ("기간 끝이 시작보다 앞", {"window_end": "2026-09-30"}),
        ("첫 판이 이전 판을 가리킴", {"supersedes_version": 1}),
        ("첫 판에 개정 종류", {"revision_kind": "owner_goal_correction"}),
        (
            "둘째 판이 직전 판이 아님",
            {"version": 3, "supersedes_version": 1, "revision_kind": "owner_goal_correction"},
        ),
        ("둘째 판에 개정 종류 없음", {"version": 2, "supersedes_version": 1}),
        ("판 번호 0", {"version": 0}),
        (
            "에이전트가 점주 정정",
            {
                "version": 2,
                "supersedes_version": 1,
                "revision_kind": "owner_goal_correction",
                "proposer": "agent",
            },
        ),
        ("제안자 모름", {"proposer": "robot"}),
        ("개정 종류 모름", {"version": 2, "supersedes_version": 1, "revision_kind": "whatever"}),
        ("문장 비어 있음", {"statement": "   "}),
        ("문장이 301자", {"statement": "가" * 301}),
        ("사유 비어 있음", {"reason": "   "}),
        ("호출 참조 비어 있음", {"tool_call_ref": "   "}),
    ],
)
def test_the_table_refuses_a_malformed_version_row(pg_admin, what, changes):
    with pytest.raises(psycopg.errors.CheckViolation):
        raw_version(pg_admin, **changes)


def test_the_year_long_window_is_the_longest_the_table_accepts(pg_admin):
    raw_version(pg_admin, window_start="2026-10-01", window_end="2027-10-01")


def test_a_goal_has_one_row_per_call_reference_and_per_version(pg_admin):
    goal, tenant, call = str(uuid4()), str(uuid4()), "call-fixed"
    raw_version(pg_admin, goal_id=goal, tenant_id=tenant, tool_call_ref=call)
    with pytest.raises(psycopg.errors.UniqueViolation):
        raw_version(
            pg_admin,
            goal_id=goal,
            tenant_id=tenant,
            tool_call_ref=call,
            version=2,
            supersedes_version=1,
            revision_kind="owner_goal_correction",
        )
    with pytest.raises(psycopg.errors.UniqueViolation):
        raw_version(pg_admin, goal_id=goal, tenant_id=tenant)


def raw_observation(admin, **changes):
    values = {
        "tenant_id": str(uuid4()),
        "observation_id": str(uuid4()),
        "goal_id": str(uuid4()),
        "store_id": str(uuid4()),
        "metric_key": "stockout_days",
        "value": 3,
        "observed_on": "2026-10-10",
        "source_ref": "ledger:1",
        "recorded_by": "tester",
        "recorded_at": "2026-10-11T00:00:00+00",
    }
    values.update(changes)
    columns = ",".join(values)
    marks = ",".join("%s" for _ in values)
    admin.execute("SET session_replication_role = replica")
    try:
        admin.execute(
            f"INSERT INTO manager_goal_outcome_observations({columns}) VALUES ({marks})",
            tuple(values.values()),
        )
    finally:
        admin.execute("SET session_replication_role = DEFAULT")


def test_one_source_records_one_value_per_metric_and_day(pg_admin):
    goal, tenant = str(uuid4()), str(uuid4())
    raw_observation(pg_admin, goal_id=goal, tenant_id=tenant)
    with pytest.raises(psycopg.errors.UniqueViolation):
        raw_observation(pg_admin, goal_id=goal, tenant_id=tenant, value=4)
    raw_observation(pg_admin, goal_id=goal, tenant_id=tenant, source_ref="ledger:2")
    raw_observation(pg_admin, goal_id=goal, tenant_id=tenant, observed_on="2026-10-11")
    raw_observation(pg_admin, goal_id=goal, tenant_id=tenant, metric_key="waste_cost_krw")


def raw_evaluation(admin, **changes):
    values = {
        "tenant_id": str(uuid4()),
        "evaluation_id": str(uuid4()),
        "goal_id": str(uuid4()),
        "store_id": str(uuid4()),
        "criteria_version": 1,
        "verdict": "achieved",
        "unobserved": [],
        "failed": [],
        "evaluated_by": "tester",
        "evaluated_at": "2026-10-11T00:00:00+00",
    }
    values.update(changes)
    columns = ",".join(values)
    marks = ",".join("%s" for _ in values)
    admin.execute("SET session_replication_role = replica")
    try:
        admin.execute(
            f"INSERT INTO manager_goal_outcome_evaluations({columns}) VALUES ({marks})",
            tuple(values.values()),
        )
    finally:
        admin.execute("SET session_replication_role = DEFAULT")


@pytest.mark.parametrize(
    ("what", "changes"),
    [
        ("미관측인데 지표 목록 없음", {"verdict": "not_observed"}),
        (
            "미관측이 아닌데 지표 목록 있음",
            {"verdict": "achieved", "unobserved": ["stockout_days"]},
        ),
        ("미달인데 실패 목록 없음", {"verdict": "not_achieved"}),
        ("미달이 아닌데 실패 목록 있음", {"verdict": "achieved", "failed": ["stockout_days"]}),
        ("판정 모름", {"verdict": "maybe"}),
        ("판정자 비어 있음", {"evaluated_by": "   "}),
    ],
)
def test_the_table_refuses_a_verdict_that_contradicts_its_reasons(pg_admin, what, changes):
    with pytest.raises(psycopg.errors.CheckViolation):
        raw_evaluation(pg_admin, **changes)


def test_consistent_verdict_rows_are_accepted(pg_admin):
    raw_evaluation(pg_admin, verdict="not_observed", unobserved=["stockout_days"])
    raw_evaluation(pg_admin, verdict="not_achieved", failed=["stockout_days"])
    raw_evaluation(pg_admin, verdict="achieved")
    raw_evaluation(pg_admin, verdict="needs_owner_confirmation")
