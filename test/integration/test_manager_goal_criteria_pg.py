# ruff: noqa: E501
"""목표의 성공 기준, 실제 관측, 판정이 실제 DB에서 되돌릴 수 없게 저장된다 (PLAN71 R2, DEC-R03, REV-01/02).

## 무엇을 확인하나

- 점주가 자기 말로 처음 정한 기준과 정정은 한 판씩 쌓이고, 이전 판은 그대로 남는다.
- 에이전트의 개정은 측정 방법 서술과 보조 지표 추가뿐이다. 응용 계층의 판단을 우회해도 DB가
  점주가 정한 기준값, 문장, 기간, 지표의 삭제를 거절한다.
- 달성은 모든 성공 지표의 가장 나중 실제 관측이 기준을 채울 때만 DB에 적힌다.
- 실패 뒤 측정 방법이 바뀌면 점주 확인 없이는 달성으로 적히지 않는다.
- 기준·관측·판정은 쓴 뒤 바뀌지 않고, 목표를 받아들인 본인의 세션만 기준을 읽는다.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import psycopg.errors
import pytest
from psycopg.rows import dict_row
from src.domain.entities.manager_goal_criteria import (
    CriterionOrigin,
    GoalCriteria,
    MetricDirection,
    MetricRole,
    ObservationWindow,
    OutcomeMetric,
    OutcomeObservation,
    OutcomeVerdict,
    Proposer,
    RevisionKind,
    RevisionRefusal,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import QuoteNotInSource
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_agent_policy import compile_manager_internal_authority
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.infrastructure.kernel.policy_hook import TOOL_SPECS
from src.infrastructure.persistence import manager_goal_criteria as criteria_module
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
    bind_operational_actor,
)
from src.infrastructure.persistence.manager_goal_criteria import PostgresManagerGoalCriteria
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

from test.builders import make_policy
from test.integration import test_manager_agent_followups_pg as followup_fixtures
from test.integration.test_autonomous_manager_intents_pg import propose
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_publication_pg import live_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_goal_progress_pg import goal_env as goal_env

pytestmark = pytest.mark.integration

#: 시험용 점주 메시지의 본문 일부다(`build_conversation_env`가 정한다).
QUOTE = "메뉴 원가를 확인해 주세요"
TODAY = datetime.now(UTC).date()
START, END = TODAY - timedelta(days=1), TODAY + timedelta(days=29)


def stockout(**changes):
    values = dict(
        key="stockout_days",
        label="품절 일수",
        role=MetricRole.PRIMARY,
        origin=CriterionOrigin.OWNER_STATED,
        direction=MetricDirection.DECREASE_FROM_BASELINE,
        reference=Decimal("6"),
        definition="재고 원장에서 재고 0이 하루 종일 이어진 날 수",
    )
    values.update(changes)
    return OutcomeMetric(**values)


def waste(**changes):
    values = dict(
        key="waste_cost_krw",
        label="폐기 비용",
        role=MetricRole.GUARD,
        origin=CriterionOrigin.OWNER_STATED,
        direction=MetricDirection.NOT_INCREASE_FROM_BASELINE,
        reference=Decimal("120000"),
        definition="폐기 기록의 원가 합계",
    )
    values.update(changes)
    return OutcomeMetric(**values)


def helper(**changes):
    values = dict(
        key="order_lead_days",
        label="발주 소요일",
        role=MetricRole.AUXILIARY,
        origin=CriterionOrigin.AGENT_DEFINED,
        direction=MetricDirection.AT_MOST,
        reference=Decimal("2"),
        definition="발주부터 입고까지 평균 일수",
    )
    values.update(changes)
    return OutcomeMetric(**values)


def watch(key, value, *, source="ledger:1", on=TODAY):
    return OutcomeObservation(key, Decimal(str(value)), on, datetime.now(UTC), source)


def counts(env, table="manager_goal_criteria_versions"):
    # 표 이름은 시험이 정한 상수이며 모델이나 요청 값이 아니다.
    return env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"]


def stored_versions(env):
    return (
        env["admin"]
        .execute(
            "SELECT version,proposer,revision_kind,tool_call_ref,statement,metrics "
            "FROM manager_goal_criteria_versions ORDER BY version"
        )
        .fetchall()
    )


# ── 점주 본인의 말 ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def owner_side(goal_env, wakeups, monkeypatch):
    env = goal_env["env"]
    specs = [TOOL_SPECS[name] for name in MANAGER_AGENT_TOOL_NAMES]

    def policy(_cursor, identity, **_kwargs):
        authority = compile_manager_internal_authority(identity, specs)
        return make_policy(
            tenant_id=env["access"].tenant_id,
            allowed_tools={spec.name: spec.action_risk_tier.value for spec in specs},
            budget_caps={
                "max_turns": 40,
                "step_budget": 400,
                "max_input_tokens": 20_000,
                "max_output_tokens": 20_000,
                "max_cost_krw": 10_000,
                "max_no_progress_turns": 20,
                "max_repeated_tool_calls": 30,
            },
            **asdict(authority),
        )

    monkeypatch.setattr(wakeups._runs._policy_provider, "snapshot_from_cursor", policy)
    ctx = live_context(wakeups, env)
    sources = PostgresManagerAgentOperationalSources(
        env["app"],
        access_resolver=PostgresManagerConversationAccess(env["app"]),
        input_ttl_seconds=30,
    )
    return dict(
        adapter=PostgresManagerGoalCriteria(wakeups, sources),
        ctx=ctx,
        env=env,
        goal_id=goal_env["goal_id"],
        store=goal_env["store"],
        access=env["access"],
    )


def state(side, call="call-1", *, metrics=None, quote=QUOTE, expected=None, **changes):
    return side["adapter"].set_by_owner(
        side["ctx"],
        changes.pop("access", side["access"]),
        goal_id=changes.pop("goal_id", side["goal_id"]),
        statement_quote=quote,
        metrics=tuple(metrics) if metrics is not None else (stockout(), waste()),
        window_start=changes.pop("window_start", START),
        window_end=changes.pop("window_end", END),
        expected_version=expected,
        tool_call_id=call,
    )


def test_the_owner_states_the_first_criteria_with_their_own_words(owner_side):
    result = state(owner_side)
    assert result.applied and not result.replayed and result.criteria.version == 1
    [row] = stored_versions(owner_side["env"])
    assert (row["version"], row["proposer"], row["revision_kind"]) == (1, "owner", None)
    assert row["statement"] == QUOTE and row["tool_call_ref"] == "call-1"
    keys = {item["key"]: item for item in row["metrics"]}
    assert keys["stockout_days"]["role"] == "primary" and keys["stockout_days"]["reference"] == "6"
    assert keys["waste_cost_krw"]["origin"] == "owner_stated"


def test_the_same_call_is_replayed_and_a_changed_request_conflicts(owner_side):
    first = state(owner_side)
    again = state(owner_side)
    assert again.replayed and again.criteria.version == first.criteria.version
    assert counts(owner_side["env"]) == 1
    with pytest.raises(ManagerContractConflict):
        state(owner_side, metrics=(stockout(reference=Decimal("3")), waste()))
    assert counts(owner_side["env"]) == 1


def test_a_sentence_the_owner_did_not_say_defines_nothing(owner_side):
    with pytest.raises(QuoteNotInSource):
        state(owner_side, quote="품절을 반으로 줄여 주세요")
    assert counts(owner_side["env"]) == 0


def test_only_an_owner_states_criteria(owner_side):
    manager = replace(owner_side["access"], role="store_manager")
    with pytest.raises(PermissionDenied):
        state(owner_side, access=manager)
    assert counts(owner_side["env"]) == 0


def test_the_owner_cannot_state_an_agent_defined_metric(owner_side):
    with pytest.raises(InvalidValue):
        state(owner_side, metrics=(stockout(), helper()))
    assert counts(owner_side["env"]) == 0


def test_a_clear_correction_applies_at_once_and_keeps_the_earlier_version(owner_side):
    state(owner_side)
    fixed = state(
        owner_side,
        "call-2",
        metrics=(stockout(reference=Decimal("4")), waste()),
        expected=1,
    )
    assert fixed.applied and fixed.criteria.version == 2
    first, second = stored_versions(owner_side["env"])
    assert first["version"] == 1
    assert {item["key"]: item["reference"] for item in first["metrics"]}["stockout_days"] == "6"
    assert second["revision_kind"] == "owner_goal_correction" and second["proposer"] == "owner"
    assert {item["key"]: item["reference"] for item in second["metrics"]}["stockout_days"] == "4"
    assert first["tool_call_ref"] == "call-1" and second["tool_call_ref"] == "call-2"


def test_a_statement_based_on_a_stale_version_is_refused(owner_side):
    state(owner_side)
    with pytest.raises(ManagerContractConflict):
        state(owner_side, "call-2", expected=5)
    with pytest.raises(ManagerContractConflict):
        state(owner_side, "call-3", expected=None)
    assert counts(owner_side["env"]) == 1


def test_the_first_statement_cannot_claim_an_earlier_version(owner_side):
    with pytest.raises(ManagerContractConflict):
        state(owner_side, expected=1)
    assert counts(owner_side["env"]) == 0


@pytest.mark.security
def test_a_goal_someone_else_accepted_or_one_that_expired_gets_no_criteria(owner_side):
    env = owner_side["env"]
    with pytest.raises(PermissionDenied):
        state(owner_side, goal_id=str(uuid4()))
    env["admin"].execute(
        "ALTER TABLE manager_goals DISABLE TRIGGER accepted_manager_goal_immutable"
    )
    try:
        env["admin"].execute("UPDATE manager_goals SET accepted_by=%s", (env["other"].actor_id,))
        with pytest.raises(PermissionDenied):
            state(owner_side)
        env["admin"].execute(
            "UPDATE manager_goals SET accepted_by=%s,accepted_at=now()-interval '2 hours',"
            "expires_at=now()-interval '1 second'",
            (env["access"].actor_id,),
        )
        with pytest.raises(PermissionDenied):
            state(owner_side)
    finally:
        env["admin"].execute(
            "ALTER TABLE manager_goals ENABLE TRIGGER accepted_manager_goal_immutable"
        )
    assert counts(env) == 0


@pytest.mark.security
def test_the_database_alone_refuses_criteria_for_a_goal_the_speaker_did_not_accept(
    owner_side, monkeypatch
):
    env = owner_side["env"]
    monkeypatch.setattr(
        PostgresManagerGoalCriteria, "_choose_goal", lambda self, cur, access, store, goal: goal
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        state(owner_side, goal_id=str(uuid4()))
    env["admin"].execute(
        "ALTER TABLE manager_goals DISABLE TRIGGER accepted_manager_goal_immutable"
    )
    try:
        env["admin"].execute("UPDATE manager_goals SET accepted_by=%s", (env["other"].actor_id,))
    finally:
        env["admin"].execute(
            "ALTER TABLE manager_goals ENABLE TRIGGER accepted_manager_goal_immutable"
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        state(owner_side)
    assert counts(env) == 0


def test_without_a_goal_id_the_only_active_goal_is_used(owner_side):
    result = state(owner_side, goal_id=None)
    assert result.applied and result.criteria.goal_id == owner_side["goal_id"]


def test_with_several_active_goals_the_choices_are_returned_instead_of_a_guess(owner_side):
    env = owner_side["env"]
    admin = env["admin"]
    admin.execute("ALTER TABLE manager_goals DISABLE TRIGGER autonomous_accepted_goal")
    try:
        admin.execute(
            "INSERT INTO manager_goals SELECT tenant_id,gen_random_uuid(),store_id,accepted_by,"
            "'두 번째 목표',command_receipt_id,producer_run_id,item_count,accepted_at,expires_at "
            "FROM manager_goals"
        )
    finally:
        admin.execute("ALTER TABLE manager_goals ENABLE TRIGGER autonomous_accepted_goal")
    result = state(owner_side, goal_id=None)
    assert not result.applied and result.criteria is None and len(result.choices) == 2
    assert {choice.title for choice in result.choices} >= {"두 번째 목표"}
    assert all(choice.criteria_version is None for choice in result.choices)
    assert counts(env) == 0


# ── DB가 에이전트의 완화를 막는다 (응용 판단을 우회해도) ──────────────────────────────────


@contextmanager
def owner_session(side):
    """응용 계층을 거치지 않고 점주 세션으로 직접 쓰는 커서."""
    access = side["access"]
    with side["env"]["app"]() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            bind_operational_actor(cur, access, side["store"], side["adapter"]._metadata)
            yield cur


def direct_version(side, cur, version, *, metrics, proposer, kind, statement=QUOTE, window=None):
    window = window or ObservationWindow(START, END)
    PostgresManagerGoalCriteria._insert(
        cur,
        side["access"],
        side["store"],
        GoalCriteria(
            goal_id=side["goal_id"],
            version=version,
            statement=statement,
            metrics=tuple(metrics),
            window=window,
            effective_from=db_now(cur),
            supersedes_version=version - 1,
            revision_kind=kind,
            reason="직접 쓴 개정입니다.",
        ),
        proposer,
        f"direct-{version}-{uuid4()}",
        db_now(cur),
    )


@pytest.mark.security
@pytest.mark.parametrize(
    "case",
    [
        "relax_primary_reference",
        "relax_guard_reference",
        "drop_guard",
        "change_primary_direction",
        "change_statement",
        "change_window",
    ],
)
def test_the_database_refuses_an_agent_revision_that_changes_what_the_owner_asked(owner_side, case):
    state(owner_side)
    window = ObservationWindow(START, END + timedelta(days=5)) if case == "change_window" else None
    statement = "품절은 신경 쓰지 마" if case == "change_statement" else QUOTE
    metrics = {
        "relax_primary_reference": (stockout(reference=Decimal("10")), waste()),
        "relax_guard_reference": (stockout(), waste(reference=Decimal("999999"))),
        "drop_guard": (stockout(),),
        "change_primary_direction": (stockout(direction=MetricDirection.AT_LEAST), waste()),
    }.get(case, (stockout(), waste()))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with owner_session(owner_side) as cur:
            direct_version(
                owner_side,
                cur,
                2,
                metrics=metrics,
                proposer=Proposer.AGENT,
                kind=RevisionKind.MEASUREMENT_DEFINITION,
                statement=statement,
                window=window,
            )
    assert counts(owner_side["env"]) == 1


@pytest.mark.security
def test_the_database_accepts_an_agent_revision_that_only_rewords_a_measurement(owner_side):
    state(owner_side)
    with owner_session(owner_side) as cur:
        direct_version(
            owner_side,
            cur,
            2,
            metrics=(stockout(definition="영업일 기준 재고 0 일수"), waste(), helper()),
            proposer=Proposer.AGENT,
            kind=RevisionKind.MEASUREMENT_DEFINITION,
        )
    assert counts(owner_side["env"]) == 2


@pytest.mark.security
def test_an_agent_cannot_record_a_goal_correction_and_versions_cannot_skip(owner_side):
    state(owner_side)
    with pytest.raises(psycopg.errors.CheckViolation):
        with owner_session(owner_side) as cur:
            direct_version(
                owner_side,
                cur,
                2,
                metrics=(stockout(), waste()),
                proposer=Proposer.AGENT,
                kind=RevisionKind.OWNER_GOAL_CORRECTION,
            )
    with pytest.raises(psycopg.errors.CheckViolation):
        with owner_session(owner_side) as cur:
            direct_version(
                owner_side,
                cur,
                3,
                metrics=(stockout(), waste()),
                proposer=Proposer.OWNER,
                kind=RevisionKind.OWNER_GOAL_CORRECTION,
            )
    assert counts(owner_side["env"]) == 1


@pytest.mark.security
def test_versions_cannot_be_changed_or_deleted_after_they_are_written(owner_side):
    state(owner_side)
    admin = owner_side["env"]["admin"]
    with pytest.raises(psycopg.errors.Error):
        admin.execute("UPDATE manager_goal_criteria_versions SET reason='바꿈'")
    with pytest.raises(psycopg.errors.Error):
        admin.execute("DELETE FROM manager_goal_criteria_versions")


@pytest.mark.security
def test_another_manager_cannot_read_the_owners_criteria(owner_side):
    state(owner_side)
    env = owner_side["env"]
    other = env["other"]
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(other.tenant_id, other.actor_id, other.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            bind_operational_actor(cur, other, owner_side["store"], owner_side["adapter"]._metadata)
            cur.execute("SELECT count(*) n FROM manager_goal_criteria_versions")
            assert cur.fetchone()["n"] == 0


# ── 실제 관측과 판정 ────────────────────────────────────────────────────────────────────


def record(side, observation):
    return side["adapter"].record_observation(
        side["env"]["access"].tenant_id,
        side["store"],
        side["goal_id"],
        observation,
        recorded_by="verifier:test",
    )


def evaluate(side):
    return side["adapter"].evaluate(
        side["env"]["access"].tenant_id,
        side["store"],
        side["goal_id"],
        evaluated_by="evaluator:test",
    )


def evaluations(env):
    return (
        env["admin"]
        .execute(
            "SELECT verdict,unobserved,failed,used_observation_ids FROM manager_goal_outcome_evaluations "
            "ORDER BY evaluated_at"
        )
        .fetchall()
    )


def test_without_any_real_observation_the_goal_is_not_observed_and_that_is_recorded(owner_side):
    state(owner_side)
    result = evaluate(owner_side)
    assert result.verdict is OutcomeVerdict.NOT_OBSERVED
    [row] = evaluations(owner_side["env"])
    assert row["verdict"] == "not_observed"
    assert set(row["unobserved"]) == {"stockout_days", "waste_cost_krw"}


def test_achieved_is_written_only_after_every_deciding_metric_is_observed_and_met(owner_side):
    state(owner_side)
    assert record(owner_side, watch("stockout_days", 4)) is True
    assert evaluate(owner_side).verdict is OutcomeVerdict.NOT_OBSERVED
    assert record(owner_side, watch("waste_cost_krw", 100000, source="ledger:waste:1")) is True
    result = evaluate(owner_side)
    assert result.verdict is OutcomeVerdict.ACHIEVED
    last = evaluations(owner_side["env"])[-1]
    assert last["verdict"] == "achieved" and len(last["used_observation_ids"]) == 2


def test_a_failed_guard_is_not_achieved_and_names_the_failed_metric(owner_side):
    state(owner_side)
    record(owner_side, watch("stockout_days", 4))
    record(owner_side, watch("waste_cost_krw", 130000, source="ledger:waste:1"))
    result = evaluate(owner_side)
    assert result.verdict is OutcomeVerdict.NOT_ACHIEVED and result.failed == ("waste_cost_krw",)
    assert evaluations(owner_side["env"])[-1]["failed"] == ["waste_cost_krw"]


def test_a_late_correction_is_a_new_observation_and_the_latest_record_decides(owner_side):
    state(owner_side)
    record(owner_side, watch("stockout_days", 4))
    record(owner_side, watch("waste_cost_krw", 130000, source="ledger:waste:1"))
    assert evaluate(owner_side).verdict is OutcomeVerdict.NOT_ACHIEVED
    record(owner_side, watch("waste_cost_krw", 100000, source="ledger:waste:1-corrected"))
    assert evaluate(owner_side).verdict is OutcomeVerdict.ACHIEVED
    assert counts(owner_side["env"], "manager_goal_outcome_observations") == 3


def test_the_same_source_and_period_is_recorded_once_and_a_changed_value_conflicts(owner_side):
    state(owner_side)
    assert record(owner_side, watch("stockout_days", 4)) is True
    assert record(owner_side, watch("stockout_days", 4)) is False
    with pytest.raises(ManagerContractConflict):
        record(owner_side, watch("stockout_days", 9))
    assert counts(owner_side["env"], "manager_goal_outcome_observations") == 1


@pytest.mark.security
def test_an_observation_must_name_a_metric_of_this_goal(owner_side):
    state(owner_side)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        record(owner_side, watch("customer_smiles", 5))
    assert counts(owner_side["env"], "manager_goal_outcome_observations") == 0


@pytest.mark.security
def test_an_auxiliary_observation_can_never_make_the_goal_achieved(owner_side):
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
    record(owner_side, watch("order_lead_days", 1, source="ledger:orders:1"))
    result = evaluate(owner_side)
    assert result.verdict is OutcomeVerdict.NOT_OBSERVED
    assert set(result.unobserved) == {"stockout_days", "waste_cost_krw"}


@pytest.mark.security
def test_the_database_refuses_achieved_without_a_satisfying_latest_observation(owner_side):
    state(owner_side)
    record(owner_side, watch("stockout_days", 4))
    record(owner_side, watch("waste_cost_krw", 130000, source="ledger:waste:1"))
    with pytest.raises(psycopg.errors.CheckViolation):
        with owner_side["adapter"]._service_session(
            owner_side["env"]["access"].tenant_id, owner_side["store"]
        ) as cur:
            cur.execute(
                "INSERT INTO manager_goal_outcome_evaluations(tenant_id,evaluation_id,goal_id,"
                "store_id,criteria_version,verdict,evaluated_by,evaluated_at) "
                "VALUES (%s,%s,%s,%s,1,'achieved','forger',clock_timestamp())",
                (
                    owner_side["env"]["access"].tenant_id,
                    str(uuid4()),
                    owner_side["goal_id"],
                    owner_side["store"],
                ),
            )
    assert evaluations(owner_side["env"]) == []


@pytest.mark.security
def test_a_measurement_changed_after_a_failure_needs_the_owner_before_it_is_achieved(owner_side):
    state(owner_side)
    record(owner_side, watch("stockout_days", 4))
    record(owner_side, watch("waste_cost_krw", 130000, source="ledger:waste:1"))
    assert evaluate(owner_side).verdict is OutcomeVerdict.NOT_ACHIEVED
    with owner_session(owner_side) as cur:
        direct_version(
            owner_side,
            cur,
            2,
            metrics=(stockout(), waste(definition="폐기 기록 중 유통기한 경과분만의 원가 합계")),
            proposer=Proposer.AGENT,
            kind=RevisionKind.MEASUREMENT_DEFINITION,
        )
    record(owner_side, watch("waste_cost_krw", 90000, source="ledger:waste:1-new-definition"))
    result = evaluate(owner_side)
    assert result.verdict is OutcomeVerdict.NEEDS_OWNER_CONFIRMATION
    assert evaluations(owner_side["env"])[-1]["verdict"] == "needs_owner_confirmation"
    with pytest.raises(psycopg.errors.CheckViolation):
        with owner_side["adapter"]._service_session(
            owner_side["env"]["access"].tenant_id, owner_side["store"]
        ) as cur:
            used = cur.execute(
                "SELECT array_agg(observation_id) ids FROM manager_goal_outcome_observations "
                "WHERE source_ref IN ('ledger:1','ledger:waste:1-new-definition')"
            ).fetchone()["ids"]
            cur.execute(
                "INSERT INTO manager_goal_outcome_evaluations(tenant_id,evaluation_id,goal_id,"
                "store_id,criteria_version,verdict,used_observation_ids,evaluated_by,evaluated_at) "
                "VALUES (%s,%s,%s,%s,2,'achieved',%s,'forger',clock_timestamp())",
                (
                    owner_side["env"]["access"].tenant_id,
                    str(uuid4()),
                    owner_side["goal_id"],
                    owner_side["store"],
                    used or [],
                ),
            )


@pytest.mark.security
def test_observations_and_verdicts_cannot_be_changed_or_deleted(owner_side):
    state(owner_side)
    record(owner_side, watch("stockout_days", 4))
    evaluate(owner_side)
    admin = owner_side["env"]["admin"]
    for table, column in (
        ("manager_goal_outcome_observations", "source_ref"),
        ("manager_goal_outcome_evaluations", "evaluated_by"),
    ):
        with pytest.raises(psycopg.errors.Error):
            admin.execute(f"UPDATE {table} SET {column}='바꿈'")
        with pytest.raises(psycopg.errors.Error):
            admin.execute(f"DELETE FROM {table}")


# ── 에이전트가 맡은 일에서 측정 방법을 다듬는다 ─────────────────────────────────────────


@pytest.fixture
def agent_side(wakeups, monkeypatch, request):
    """목표가 있는 실제 점검 업무와 그 run. 목표가 없으면 기준을 둘 곳이 없다."""

    def titled(value, **kwargs):
        return propose(value, **kwargs, title="매출 목표: 품절을 줄이고 폐기는 늘리지 않기")

    monkeypatch.setattr(followup_fixtures, "propose", titled)
    followup_env = request.getfixturevalue("followup_env")
    env = followup_env["env"]
    goal_id = env["admin"].execute("SELECT goal_id::text AS id FROM manager_goals").fetchone()["id"]
    case = (
        env["admin"]
        .execute("SELECT goal_ref FROM manager_cases WHERE case_id=%s", (followup_env["case_id"],))
        .fetchone()
    )
    assert case["goal_ref"] == f"manager-goal:{goal_id}"
    store = next(iter(env["access"].authorized_store_ids))
    side = dict(
        adapter=PostgresManagerGoalCriteria(wakeups, followup_env["sources"]),
        ctx=followup_env["context"],
        env=env,
        goal_id=goal_id,
        store=store,
        access=env["access"],
    )
    return side


def seed_owner_version(side, *, metrics=None):
    """점주의 첫 판을 직접 둔다. 점주 경로는 위 시험이 따로 확인한다."""
    env = side["env"]
    env["admin"].execute(
        "ALTER TABLE manager_goal_criteria_versions DISABLE TRIGGER goal_criteria_binding"
    )
    try:
        env["admin"].execute(
            "INSERT INTO manager_goal_criteria_versions(tenant_id,goal_id,version,store_id,statement,"
            "metrics,window_start,window_end,effective_from,supersedes_version,revision_kind,proposer,"
            "acting_for_actor_id,tool_call_ref,reason,recorded_at) "
            "VALUES (%s,%s,1,%s,%s,%s::jsonb,%s,%s,clock_timestamp(),NULL,NULL,'owner',%s,"
            "'seed-call','점주가 처음 말한 목표입니다.',clock_timestamp())",
            (
                side["access"].tenant_id,
                side["goal_id"],
                side["store"],
                QUOTE,
                json.dumps(
                    [
                        criteria_module.metric_to_json(item)
                        for item in (metrics or (stockout(), waste()))
                    ]
                ),
                START,
                END,
                side["access"].actor_id,
            ),
        )
    finally:
        env["admin"].execute(
            "ALTER TABLE manager_goal_criteria_versions ENABLE TRIGGER goal_criteria_binding"
        )


def refine(side, build, *, kind=RevisionKind.MEASUREMENT_DEFINITION, call="agent-1"):
    return side["adapter"].refine_by_agent(
        side["ctx"],
        kind=kind,
        build=build,
        reason="측정 방법을 더 분명히 합니다.",
        tool_call_id=call,
    )


def reword(current):
    return replace(
        current,
        metrics=tuple(
            replace(item, definition="영업일 기준 재고 0 일수")
            if item.key == "stockout_days"
            else item
            for item in current.metrics
        ),
    )


def test_an_agent_rewords_a_measurement_and_the_owners_numbers_stay(agent_side):
    seed_owner_version(agent_side)
    result = refine(agent_side, reword)
    assert result.applied and result.criteria.version == 2
    first, second = stored_versions(agent_side["env"])
    assert (second["proposer"], second["revision_kind"]) == ("agent", "measurement_definition")
    by_key = {item["key"]: item for item in second["metrics"]}
    assert by_key["stockout_days"]["definition"] == "영업일 기준 재고 0 일수"
    assert by_key["stockout_days"]["reference"] == first["metrics"][0]["reference"] == "6"
    assert first["statement"] == second["statement"]


def test_an_agent_adds_an_auxiliary_metric_that_cannot_decide_success(agent_side):
    seed_owner_version(agent_side)
    result = refine(
        agent_side,
        lambda current: replace(current, metrics=(*current.metrics, helper())),
        kind=RevisionKind.AUXILIARY_GOAL,
    )
    assert result.applied
    assert [item["role"] for item in stored_versions(agent_side["env"])[-1]["metrics"]][
        -1
    ] == "auxiliary"


def test_an_agent_that_relaxes_the_owners_number_is_refused_and_nothing_is_written(agent_side):
    seed_owner_version(agent_side)
    result = refine(
        agent_side,
        lambda current: replace(
            current,
            metrics=tuple(
                replace(item, reference=Decimal("10")) if item.key == "stockout_days" else item
                for item in current.metrics
            ),
        ),
    )
    assert not result.applied and result.refusal is RevisionRefusal.WEAKENS_GOAL
    assert counts(agent_side["env"]) == 1


@pytest.mark.security
def test_the_database_stops_the_agent_even_when_the_application_decision_is_bypassed(
    agent_side, monkeypatch
):
    seed_owner_version(agent_side)
    monkeypatch.setattr(
        criteria_module,
        "decide_criteria_revision",
        lambda current, proposal, *, proposer, now: type(
            "Approved", (), {"applied": True, "criteria": proposal.proposed, "refusal": None}
        )(),
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        refine(
            agent_side,
            lambda current: replace(
                current,
                metrics=tuple(
                    replace(item, reference=Decimal("10")) if item.key == "stockout_days" else item
                    for item in current.metrics
                ),
            ),
        )
    assert counts(agent_side["env"]) == 1


def test_an_agent_cannot_refine_a_goal_whose_criteria_the_owner_has_not_stated(agent_side):
    with pytest.raises(PermissionDenied):
        refine(agent_side, reword)
    assert counts(agent_side["env"]) == 0


def test_resending_the_same_refinement_returns_it_and_a_changed_one_conflicts(agent_side):
    seed_owner_version(agent_side)
    first = refine(agent_side, reword)
    again = refine(agent_side, reword)
    assert again.replayed and again.criteria.version == first.criteria.version
    assert counts(agent_side["env"]) == 2
    with pytest.raises(ManagerContractConflict):
        refine(
            agent_side,
            lambda current: replace(
                current,
                metrics=tuple(
                    replace(item, definition="다른 서술") if item.key == "stockout_days" else item
                    for item in current.metrics
                ),
            ),
        )
    assert counts(agent_side["env"]) == 2


@pytest.mark.security
def test_a_run_without_a_live_lease_cannot_refine(agent_side):
    seed_owner_version(agent_side)
    agent_side["env"]["admin"].execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 minute' WHERE run_id=%s",
        (agent_side["ctx"].identity.run_id,),
    )
    with pytest.raises(Exception) as error:
        refine(agent_side, reword)
    assert type(error.value).__name__ in {"VersionUnavailable", "PermissionDenied"}
    assert counts(agent_side["env"]) == 1


# ── 응용 계층이 직접 막는 자리와 판정 이력 ──────────────────────────────────────────────
#
# 아래 시험은 변이 점검에서 살아남은 영속 계층의 판단을 하나씩 고정한다. 같은 거절이 DB나
# 앞선 검증에서도 일어나는 자리는 '왜 거절됐는가'(메시지)까지 단언해 어느 층이 막았는지 가른다.


@pytest.mark.security
@pytest.mark.parametrize("role", ["store_manager", "staff", "auditor"])
def test_a_speaker_who_is_not_an_owner_is_refused_for_that_reason(owner_side, role):
    with pytest.raises(PermissionDenied, match="only an owner or hq_admin"):
        state(owner_side, access=replace(owner_side["access"], role=role))
    assert counts(owner_side["env"]) == 0


@pytest.mark.security
@pytest.mark.parametrize("stores", ["none", "another"])
def test_a_speaker_without_this_store_is_refused_for_that_reason(owner_side, stores):
    scope = frozenset() if stores == "none" else frozenset({str(uuid4())})
    with pytest.raises(PermissionDenied, match="cannot state criteria for this store"):
        state(owner_side, access=replace(owner_side["access"], authorized_store_ids=scope))
    assert counts(owner_side["env"]) == 0


@pytest.mark.security
def test_an_expired_owner_message_is_no_source_of_criteria(owner_side):
    adapter, ctx, access = owner_side["adapter"], owner_side["ctx"], owner_side["access"]
    with adapter._processing._session(access) as cur:
        assert QUOTE in criteria_module.owner_message_body(cur, ctx, access)
    owner_side["env"]["admin"].execute(
        "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 millisecond'"
    )
    with adapter._processing._session(access) as cur:
        with pytest.raises(PermissionDenied, match="unavailable"):
            criteria_module.owner_message_body(cur, ctx, access)


@pytest.mark.security
def test_criteria_need_the_runs_actual_internal_policy(owner_side):
    ctx = owner_side["ctx"]
    other_policy = replace(ctx.policy, delegation_policy_ref="delegation-policy:other")
    assert other_policy.delegation_policy_ref != ctx.policy.delegation_policy_ref
    with pytest.raises(PermissionDenied, match="actual internal policy"):
        state(dict(owner_side, ctx=replace(ctx, policy=other_policy)))
    assert counts(owner_side["env"]) == 0


def revise_measurement(
    side, version, *, extra=(), definition="폐기 기록 중 유통기한 경과분만의 원가"
):
    """에이전트가 측정 정의를 바꾼 판을 직접 둔다(점주 확인이 필요한 개정)."""
    with owner_session(side) as cur:
        direct_version(
            side,
            cur,
            version,
            metrics=(stockout(), waste(definition=definition), *extra),
            proposer=Proposer.AGENT,
            kind=RevisionKind.MEASUREMENT_DEFINITION if not extra else RevisionKind.AUXILIARY_GOAL,
        )


def fail_once(side):
    state(side)
    record(side, watch("stockout_days", 4))
    record(side, watch("waste_cost_krw", 130000, source="ledger:waste:1"))
    assert evaluate(side).verdict is OutcomeVerdict.NOT_ACHIEVED


@pytest.mark.security
def test_a_later_revision_of_another_kind_does_not_hide_the_measurement_change(owner_side):
    fail_once(owner_side)
    revise_measurement(owner_side, 2)
    revise_measurement(owner_side, 3, extra=(helper(),))
    record(owner_side, watch("waste_cost_krw", 90000, source="ledger:waste:1-new-definition"))
    result = evaluate(owner_side)
    assert result.verdict is OutcomeVerdict.NEEDS_OWNER_CONFIRMATION
    assert evaluations(owner_side["env"])[-1]["verdict"] == "needs_owner_confirmation"


@pytest.mark.security
def test_only_the_revisions_after_the_latest_failure_need_the_owner(owner_side):
    fail_once(owner_side)
    revise_measurement(owner_side, 2)
    record(owner_side, watch("waste_cost_krw", 125000, source="ledger:waste:1-new-definition"))
    assert evaluate(owner_side).verdict is OutcomeVerdict.NOT_ACHIEVED
    record(owner_side, watch("waste_cost_krw", 90000, source="ledger:waste:1-corrected"))
    assert evaluate(owner_side).verdict is OutcomeVerdict.ACHIEVED


@pytest.mark.security
def test_evaluating_again_keeps_a_pending_owner_confirmation_pending(owner_side):
    fail_once(owner_side)
    revise_measurement(owner_side, 2)
    record(owner_side, watch("waste_cost_krw", 90000, source="ledger:waste:1-new-definition"))
    assert evaluate(owner_side).verdict is OutcomeVerdict.NEEDS_OWNER_CONFIRMATION
    assert evaluate(owner_side).verdict is OutcomeVerdict.NEEDS_OWNER_CONFIRMATION
    assert [row["verdict"] for row in evaluations(owner_side["env"])] == [
        "not_achieved",
        "needs_owner_confirmation",
        "needs_owner_confirmation",
    ]
