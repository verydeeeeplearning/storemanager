# ruff: noqa: E501
"""목표 성공 기준의 DB 방어선을 응용 계층 없이 하나씩 확인한다 (PLAN71 R2, DEC-R03, REV-01/02).

변이 점검에서 살아남은 SQL 규칙마다 한 시험을 둔다. 모든 시험은 응용 어댑터의 판단을 거치지 않고
점주 세션이나 서비스 세션으로 표에 직접 쓴다.

## 무엇을 확인하나

- 판정은 현재 판, 같은 매장, 기간 안의 가장 나중 관측에만 근거한다.
- 달성은 성공 지표마다 실제 관측이 있고, 그 관측을 사용했다고 적었으며, 기준을 채울 때만 적힌다.
- 보조 지표는 달성을 막지도 이루지도 못한다.
- 실패 뒤 측정 방법이 바뀐 경우에만 점주 확인이 필요하다. 점주만 그 확인을 적을 수 있다.
- 만료된 목표와 다른 매장에는 기준도 관측도 쓰이지 않는다.
- 에이전트는 기준의 기간 시작도 바꾸지 못한다.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import psycopg.errors
import pytest
from src.domain.entities.manager_goal_criteria import ObservationWindow, Proposer, RevisionKind

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_goal_criteria_pg import (
    END,
    START,
    TODAY,
    direct_version,
    evaluate,
    helper,
    owner_session,
    record,
    state,
    stockout,
    waste,
    watch,
)
from test.integration.test_manager_goal_criteria_pg import owner_side as owner_side
from test.integration.test_manager_goal_progress_pg import goal_env as goal_env

pytestmark = [pytest.mark.integration, pytest.mark.security]


def verdicts(side):
    return (
        side["env"]["admin"]
        .execute("SELECT verdict FROM manager_goal_outcome_evaluations ORDER BY evaluated_at")
        .fetchall()
    )


def both_observed(side, *, stockout_value=4, waste_value=100000):
    record(side, watch("stockout_days", stockout_value))
    record(side, watch("waste_cost_krw", waste_value, source="ledger:waste:1"))


def observation_ids(side, *sources):
    rows = (
        side["env"]["admin"]
        .execute(
            "SELECT observation_id FROM manager_goal_outcome_observations WHERE source_ref=ANY(%s)",
            (list(sources),),
        )
        .fetchall()
    )
    return [row["observation_id"] for row in rows]


def insert_verdict(
    cur, side, *, version=1, verdict="achieved", used=(), confirmed=False, store=None
):
    cur.execute(
        "INSERT INTO manager_goal_outcome_evaluations(tenant_id,evaluation_id,goal_id,store_id,"
        "criteria_version,verdict,used_observation_ids,owner_confirmed_measurement,evaluated_by,"
        "evaluated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'forger',clock_timestamp())",
        (
            side["env"]["access"].tenant_id,
            str(uuid4()),
            side["goal_id"],
            store or side["store"],
            version,
            verdict,
            list(used),
            confirmed,
        ),
    )


def service(side, store=None):
    return side["adapter"]._service_session(side["env"]["access"].tenant_id, store or side["store"])


def expire_the_goal(side):
    admin = side["env"]["admin"]
    admin.execute("ALTER TABLE manager_goals DISABLE TRIGGER accepted_manager_goal_immutable")
    try:
        admin.execute(
            "UPDATE manager_goals SET accepted_at=now()-interval '2 hours',"
            "expires_at=now()-interval '1 second' WHERE goal_id=%s",
            (side["goal_id"],),
        )
    finally:
        admin.execute("ALTER TABLE manager_goals ENABLE TRIGGER accepted_manager_goal_immutable")


# ── 달성의 조건 ────────────────────────────────────────────────────────────────────────


def test_achieved_is_refused_when_a_deciding_metric_has_no_observation_at_all(owner_side):
    state(owner_side)
    record(owner_side, watch("stockout_days", 4))
    with pytest.raises(psycopg.errors.CheckViolation, match="latest real observation"):
        with service(owner_side) as cur:
            insert_verdict(cur, owner_side, used=observation_ids(owner_side, "ledger:1"))
    assert verdicts(owner_side) == []


def test_achieved_is_refused_when_the_latest_observation_does_not_satisfy_even_if_it_is_listed(
    owner_side,
):
    state(owner_side)
    both_observed(owner_side, waste_value=130000)
    used = observation_ids(owner_side, "ledger:1", "ledger:waste:1")
    with pytest.raises(psycopg.errors.CheckViolation, match="latest real observation"):
        with service(owner_side) as cur:
            insert_verdict(cur, owner_side, used=used)
    assert verdicts(owner_side) == []


def test_achieved_is_refused_when_the_satisfying_observations_are_not_the_ones_listed_as_used(
    owner_side,
):
    state(owner_side)
    both_observed(owner_side)
    with pytest.raises(psycopg.errors.CheckViolation, match="latest real observation"):
        with service(owner_side) as cur:
            insert_verdict(cur, owner_side, used=[])
    with pytest.raises(psycopg.errors.CheckViolation, match="latest real observation"):
        with service(owner_side) as cur:
            insert_verdict(cur, owner_side, used=observation_ids(owner_side, "ledger:1"))
    assert verdicts(owner_side) == []


def test_achieved_is_accepted_with_the_satisfying_latest_observations_listed(owner_side):
    state(owner_side)
    both_observed(owner_side)
    with service(owner_side) as cur:
        insert_verdict(
            cur, owner_side, used=observation_ids(owner_side, "ledger:1", "ledger:waste:1")
        )
    assert [row["verdict"] for row in verdicts(owner_side)] == ["achieved"]


def test_an_observation_outside_the_window_does_not_support_achieved(owner_side):
    state(owner_side)
    record(
        owner_side, watch("stockout_days", 4, on=START - timedelta(days=30), source="ledger:old")
    )
    record(owner_side, watch("waste_cost_krw", 100000, source="ledger:waste:1"))
    used = observation_ids(owner_side, "ledger:old", "ledger:waste:1")
    with pytest.raises(psycopg.errors.CheckViolation, match="latest real observation"):
        with service(owner_side) as cur:
            insert_verdict(cur, owner_side, used=used)
    assert verdicts(owner_side) == []


def test_an_auxiliary_metric_without_any_observation_does_not_block_achieved(owner_side):
    state(owner_side)
    with owner_session(owner_side) as cur:
        direct_version(
            owner_side,
            cur,
            2,
            metrics=(stockout(), waste(), helper()),
            proposer=Proposer.AGENT,
            kind=RevisionKind.AUXILIARY_GOAL,
        )
    both_observed(owner_side)
    used = observation_ids(owner_side, "ledger:1", "ledger:waste:1")
    with service(owner_side) as cur:
        insert_verdict(cur, owner_side, version=2, used=used)
    assert [row["verdict"] for row in verdicts(owner_side)] == ["achieved"]


# ── 판정이 가리키는 기준 ───────────────────────────────────────────────────────────────


def test_a_verdict_must_name_the_current_criteria_version(owner_side):
    state(owner_side)
    with owner_session(owner_side) as cur:
        direct_version(
            owner_side,
            cur,
            2,
            metrics=(stockout(), waste(), helper()),
            proposer=Proposer.AGENT,
            kind=RevisionKind.AUXILIARY_GOAL,
        )
    with pytest.raises(psycopg.errors.ForeignKeyViolation, match="current criteria version"):
        with service(owner_side) as cur:
            insert_verdict(cur, owner_side, version=1, verdict="needs_owner_confirmation")
    with service(owner_side) as cur:
        insert_verdict(cur, owner_side, version=2, verdict="needs_owner_confirmation")
    assert len(verdicts(owner_side)) == 1


def test_a_verdict_in_another_store_cannot_name_this_goals_criteria(owner_side):
    side = owner_side
    admin = side["env"]["admin"]
    other_store = str(uuid4())
    admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'다른 매장')",
        (other_store, side["env"]["access"].tenant_id),
    )
    state(side)
    with pytest.raises(psycopg.errors.Error):
        with service(side, store=other_store) as cur:
            insert_verdict(cur, side, verdict="needs_owner_confirmation", store=other_store)
    assert verdicts(side) == []


def test_an_observation_in_another_store_cannot_name_this_goals_metric(owner_side):
    side = owner_side
    admin = side["env"]["admin"]
    other_store = str(uuid4())
    admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'다른 매장')",
        (other_store, side["env"]["access"].tenant_id),
    )
    state(side)
    with pytest.raises(psycopg.errors.Error):
        with service(side, store=other_store) as cur:
            cur.execute(
                "INSERT INTO manager_goal_outcome_observations(tenant_id,observation_id,goal_id,"
                "store_id,metric_key,value,observed_on,source_ref,recorded_by,recorded_at) "
                "VALUES (%s,%s,%s,%s,'stockout_days',3,%s,'ledger:other',"
                "'forger',clock_timestamp())",
                (
                    side["env"]["access"].tenant_id,
                    str(uuid4()),
                    side["goal_id"],
                    other_store,
                    TODAY,
                ),
            )
    assert (
        admin.execute("SELECT count(*) n FROM manager_goal_outcome_observations").fetchone()["n"]
        == 0
    )


# ── 만료된 목표 ────────────────────────────────────────────────────────────────────────


def test_an_expired_goal_takes_no_new_criteria_version(owner_side):
    state(owner_side)
    expire_the_goal(owner_side)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="acceptor of an active goal"):
        with owner_session(owner_side) as cur:
            direct_version(
                owner_side,
                cur,
                2,
                metrics=(stockout(), waste(), helper()),
                proposer=Proposer.AGENT,
                kind=RevisionKind.AUXILIARY_GOAL,
            )


def test_an_expired_goal_takes_no_new_observation(owner_side):
    state(owner_side)
    expire_the_goal(owner_side)
    with pytest.raises(psycopg.errors.ForeignKeyViolation, match="metric of this goal"):
        record(owner_side, watch("stockout_days", 4))
    assert (
        owner_side["env"]["admin"]
        .execute("SELECT count(*) n FROM manager_goal_outcome_observations")
        .fetchone()["n"]
        == 0
    )


# ── 에이전트가 바꾸지 못하는 것 ────────────────────────────────────────────────────────


def test_an_agent_cannot_move_the_start_of_the_window(owner_side):
    state(owner_side)
    with pytest.raises(
        psycopg.errors.InsufficientPrivilege, match="cannot change what the owner asked"
    ):
        with owner_session(owner_side) as cur:
            direct_version(
                owner_side,
                cur,
                2,
                metrics=(stockout(), waste()),
                proposer=Proposer.AGENT,
                kind=RevisionKind.MEASUREMENT_DEFINITION,
                window=ObservationWindow(START + timedelta(days=1), END),
            )


# ── 실패 뒤 바뀐 측정 방법 ─────────────────────────────────────────────────────────────


def fail_once(side):
    both_observed(side, waste_value=130000)
    assert evaluate(side).verdict.value == "not_achieved"


def reword_the_measurement(side, version=2):
    with owner_session(side) as cur:
        direct_version(
            side,
            cur,
            version,
            metrics=(stockout(), waste(definition="폐기 기록 중 유통기한 경과분만의 원가 합계")),
            proposer=Proposer.AGENT,
            kind=RevisionKind.MEASUREMENT_DEFINITION,
        )


def test_a_changed_measurement_after_a_failure_is_achieved_only_with_the_owners_confirmation(
    owner_side,
):
    state(owner_side)
    fail_once(owner_side)
    reword_the_measurement(owner_side)
    record(owner_side, watch("waste_cost_krw", 90000, source="ledger:waste:new"))
    used = observation_ids(owner_side, "ledger:1", "ledger:waste:new")
    with pytest.raises(psycopg.errors.CheckViolation, match="needs the owner confirmation"):
        with service(owner_side) as cur:
            insert_verdict(cur, owner_side, version=2, used=used)
    with owner_session(owner_side) as cur:
        insert_verdict(cur, owner_side, version=2, used=used, confirmed=True)
    assert [row["verdict"] for row in verdicts(owner_side)][-1] == "achieved"


def test_only_an_owner_can_write_the_confirmation_of_a_changed_measurement(owner_side):
    state(owner_side)
    fail_once(owner_side)
    reword_the_measurement(owner_side)
    record(owner_side, watch("waste_cost_krw", 90000, source="ledger:waste:new"))
    used = observation_ids(owner_side, "ledger:1", "ledger:waste:new")
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="only an owner confirms"):
        with service(owner_side) as cur:
            insert_verdict(cur, owner_side, version=2, used=used, confirmed=True)
    assert [row["verdict"] for row in verdicts(owner_side)] == ["not_achieved"]


def test_a_confirmation_does_not_make_an_unsatisfied_goal_achieved(owner_side):
    state(owner_side)
    fail_once(owner_side)
    reword_the_measurement(owner_side)
    record(owner_side, watch("waste_cost_krw", 130001, source="ledger:waste:still-bad"))
    used = observation_ids(owner_side, "ledger:1", "ledger:waste:still-bad")
    with pytest.raises(psycopg.errors.CheckViolation, match="latest real observation"):
        with owner_session(owner_side) as cur:
            insert_verdict(cur, owner_side, version=2, used=used, confirmed=True)


def test_a_non_measurement_revision_after_a_failure_needs_no_confirmation(owner_side):
    state(owner_side)
    fail_once(owner_side)
    with owner_session(owner_side) as cur:
        direct_version(
            owner_side,
            cur,
            2,
            metrics=(stockout(), waste(), helper()),
            proposer=Proposer.AGENT,
            kind=RevisionKind.AUXILIARY_GOAL,
        )
    record(owner_side, watch("waste_cost_krw", 90000, source="ledger:waste:fixed"))
    used = observation_ids(owner_side, "ledger:1", "ledger:waste:fixed")
    with service(owner_side) as cur:
        insert_verdict(cur, owner_side, version=2, used=used)
    assert [row["verdict"] for row in verdicts(owner_side)][-1] == "achieved"


def test_a_measurement_change_made_before_the_failure_needs_no_confirmation(owner_side):
    state(owner_side)
    reword_the_measurement(owner_side)
    both_observed(owner_side, waste_value=130000)
    assert evaluate(owner_side).verdict.value == "not_achieved"
    record(owner_side, watch("waste_cost_krw", 90000, source="ledger:waste:fixed"))
    used = observation_ids(owner_side, "ledger:1", "ledger:waste:fixed")
    with service(owner_side) as cur:
        insert_verdict(cur, owner_side, version=2, used=used)
    assert [row["verdict"] for row in verdicts(owner_side)][-1] == "achieved"
