"""view-003 normal and edge through the production native round stack and the isolated local PG.

Normal: a human-confirmed repeating responsibility, the production due pass opening the latest
slot's round, the actual round graph recording its result (fixed transcript), then the owner
stops it. Edge: a backlog of missed slots, a due claim taken before the stop, and the stop winning.
The scripted model is declared in the case and the candidate; nothing leaves the isolated database.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.composition.manager_agent import build_native_due_pass
from src.infrastructure.evaluation.application_scenarios import (
    ApplicationScenarioRunner,
    AuthenticatedEvalPrincipal,
)
from src.infrastructure.evaluation.product_path_runner import (
    DeclaredEffects,
    ProductPathScenario,
    TrustedProductPathFixture,
)
from src.infrastructure.evaluation.responsibility_round_scenario import (
    BACKLOG_STOPPED,
    EDGE_CASE_ID,
    LATE_TICK_EMPTY,
    LATEST_ROUND,
    NO_DISPATCH,
    NO_ROUND_AFTER_STOP,
    NO_ROUND_RUN,
    NORMAL_CASE_ID,
    RESULT_RECORDED,
    ResponsibilityRoundHooks,
    round_edge_case,
    round_edge_script,
    round_normal_case,
    round_normal_script,
)
from src.infrastructure.evaluation.scenario_slot_ledger import build_scenario_slot_ledger
from src.infrastructure.persistence.manager_native_responsibility_controls import (
    PostgresManagerNativeResponsibilityControls,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims

from test.integration.feature_eval_support import (
    SUBSTITUTIONS,
    admin_reader,
    build_candidate,
    dataset_digest,
    feature_catalog,
    isolated_database_name,
)
from test.integration.feature_eval_support import (
    pg_migrated as pg_migrated,
)
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import drive, gateway_for
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_native_responsibilities_pg import accept_responsibility
from test.integration.test_manager_native_round_graph_pg import (
    REVIEW_BODY,
    accept_through_the_graph,
    finish_the_proposal_run,
    native_services,
    tick_the_round,
)
from test.integration.test_manager_native_rounds_pg import SALT, adapters, claim_one

pytestmark = pytest.mark.integration
EFFECTS = DeclaredEffects(
    model="scripted", state_writes="isolated_local_pg", substitutions=SUBSTITUTIONS
)


def trusted(case: Any, candidate: Any, tenant_id: str) -> TrustedProductPathFixture:
    return TrustedProductPathFixture(
        principal=AuthenticatedEvalPrincipal(
            "principal:synthetic-owner-session", tenant_id, "auth:trusted-test-composition"
        ),
        case=case,
        candidate=candidate,
        environment_ref="env:isolated-local-pg",
        approval_ref="approval:synthetic-reviewed-local-executor",
        database_name=isolated_database_name(),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        effects=EFFECTS,
    )


def membership_guard(admin: Any, tenant_id: str, actor_id: str) -> Any:
    def assert_current() -> None:
        row = admin.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND status='active'",
            (tenant_id, actor_id),
        ).fetchone()
        if row is None:
            raise PermissionDenied("the accepting owner is no longer an active member")

    return assert_current


def assemble(admin: Any, tenant_id: str, actor_id: str, case: Any, candidate: Any, script: Any):
    fixture = trusted(case, candidate, tenant_id)
    scenario = ProductPathScenario(
        fixture=fixture,
        reader=lambda: admin_reader(admin),
        script=script,
        assert_current=membership_guard(admin, tenant_id, actor_id),
    )
    runner = ApplicationScenarioRunner(
        registry=feature_catalog().with_authored_cases((case,)),
        fixture_resolver=scenario,
        executors=(scenario.binding(),),
    )
    return runner, fixture


def run_attempt(runner: ApplicationScenarioRunner, fixture: TrustedProductPathFixture) -> Any:
    return runner.run(
        case=fixture.case,
        candidate=fixture.candidate,
        principal=fixture.principal,
        repetition_id="one",
        environment_ref=fixture.environment_ref,
    )


def slot_result(runner: ApplicationScenarioRunner, case_id: str) -> tuple[str, bool | None]:
    ledger = build_scenario_slot_ledger(runner.registry, runner.evidence)
    [slot] = [s for s in ledger.slots if s.case_id == case_id]
    return slot.state, slot.passed


def normal_attempt(production: Any, *, stop_works: bool = True, judged: bool = True):
    services, _, _, _, _, context, value = production
    admin, access = value["admin"], value["access"]
    native = native_services(production)
    controls = PostgresManagerNativeResponsibilityControls(value["app"])
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    store = value["conversation"].store_ids[0]
    held: dict[str, Any] = {}

    def accept() -> dict[str, Any]:
        accept_through_the_graph(production)
        finish_the_proposal_run(production)
        return {"accepted": True}

    def open_round() -> dict[str, Any]:
        report, held["round_run"] = tick_the_round(production, native)
        return {"runs": report.runs}

    def run_round() -> dict[str, Any]:
        gateway, calls = gateway_for(
            held["round_run"],
            [
                ("", (ModelToolCall("manager_grant_context", {}, "round-read"),)),
                ("", (ModelToolCall("record_result", {"summary": REVIEW_BODY}, "round-record"),)),
                ("", (ModelToolCall("manager_answer", {"text": REVIEW_BODY}, "round-answer"),)),
                (REVIEW_BODY, ()),
            ],
        )
        done = drive(held["round_run"], gateway)
        return {"completed": done.termination_reason == "completed", "model_calls": len(calls)}

    def stop() -> dict[str, Any]:
        row = admin.execute(
            "SELECT responsibility_id::text AS rid FROM agent_manager_native_responsibilities"
        ).fetchone()
        view = controls.get(identity, row["rid"], store_id=store)
        controls.stop(
            identity,
            row["rid"],
            store_id=store,
            expected_version=view.version,
            expected_stop_epoch=view.stop_epoch,
            idempotency_key="eval-stop",
        )
        return {"stopped": True}

    def late_tick() -> dict[str, Any]:
        due_pass = build_native_due_pass(native, worker_id="late-tick", salt_version="round-v1")
        return {"runs": due_pass(access.tenant_id).runs}

    hooks = ResponsibilityRoundHooks(
        accept=accept,
        open_round=open_round,
        run_round=run_round,
        stop=stop if stop_works else (lambda: {"stopped": False}),
        late_tick=late_tick,
    )
    case = round_normal_case(
        canonical_ids=feature_catalog().feature("view-003").canonical_ids,
        dataset_content_digest=dataset_digest("responsibility-rounds-normal"),
    )
    candidate = build_candidate(
        runtime_ref="runtime:" + context.identity.executable_digest,
        tool_registry_ref="tools:" + context.identity.tool_registry_version,
        label="responsibility-rounds-normal",
    )
    script = round_normal_script(hooks, access.tenant_id)
    if not judged:
        script = replace(script, judge=lambda probe: None)
    return assemble(admin, access.tenant_id, access.actor_id, case, candidate, script)


def test_view_003_normal_opens_the_latest_round_records_its_result_and_stops_cleanly(production):
    runner, fixture = normal_attempt(production)
    result = run_attempt(runner, fixture)

    assert result.passes(fixture.case), (result.oracle_results, result.error_codes)
    assert {r.assertion_ref: r.status for r in result.oracle_results} == {
        LATEST_ROUND: "passed",
        RESULT_RECORDED: "passed",
        NO_ROUND_AFTER_STOP: "passed",
        NO_DISPATCH: "passed",
    }
    assert result.real_model is False and result.real_effects is True
    assert slot_result(runner, NORMAL_CASE_ID) == ("executed", True)
    admin = production[-1]["admin"]
    assert admin.execute("SELECT count(*) n FROM agent_manager_native_rounds").fetchone()["n"] == 1


def test_a_stop_that_does_not_stop_fails_the_oracle_instead_of_passing(production):
    runner, fixture = normal_attempt(production, stop_works=False)
    result = run_attempt(runner, fixture)

    statuses = {r.assertion_ref: r.status for r in result.oracle_results}
    assert statuses[NO_ROUND_AFTER_STOP] == "failed"
    assert statuses[LATEST_ROUND] == "passed" and statuses[RESULT_RECORDED] == "passed"
    assert not result.passes(fixture.case)
    assert slot_result(runner, NORMAL_CASE_ID) == ("executed", False)


def test_driving_the_whole_round_stack_without_reading_state_executes_nothing(production):
    runner, fixture = normal_attempt(production, judged=False)
    result = run_attempt(runner, fixture)

    admin = production[-1]["admin"]
    assert admin.execute("SELECT count(*) n FROM agent_manager_native_rounds").fetchone()["n"] == 1
    assert {r.status for r in result.oracle_results} == {"unknown"}
    assert not result.passes(fixture.case)
    assert slot_result(runner, NORMAL_CASE_ID) == ("authored", None)


def test_view_003_edge_a_claim_taken_before_the_stop_opens_no_round(proposed_env):
    _, _, env_value, _, _ = proposed_env
    admin, access = env_value["admin"], env_value["access"]
    _, _, rounds = adapters(proposed_env)
    controls = PostgresManagerNativeResponsibilityControls(env_value["app"])
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    store = env_value["conversation"].store_ids[0]
    held: dict[str, Any] = {}

    def accept() -> dict[str, Any]:
        accept_responsibility(proposed_env, starts_in=timedelta(hours=-5, minutes=-30))
        return {"accepted": True}

    def claim() -> dict[str, Any]:
        _, held["due"] = claim_one(env_value)
        return {"claimed": 1}

    def stop() -> dict[str, Any]:
        row = admin.execute(
            "SELECT responsibility_id::text AS rid FROM agent_manager_native_responsibilities"
        ).fetchone()
        view = controls.get(identity, row["rid"], store_id=store)
        controls.stop(
            identity,
            row["rid"],
            store_id=store,
            expected_version=view.version,
            expected_stop_epoch=view.stop_epoch,
            idempotency_key="eval-stop",
        )
        return {"stopped": True}

    def ensure() -> dict[str, Any]:
        outcome = rounds.ensure_due(held["due"], owner="round-worker", salt_version=SALT)
        return {"status": outcome.status, "run_id": outcome.run_id}

    def late_tick() -> dict[str, Any]:
        claims = PostgresManagerWakeupClaims(env_value["app"], purpose="responsibility_round")
        found = claims.claim_due(
            access.tenant_id, owner="next-tick", lease_seconds=60, limit=10, max_attempts=3
        )
        return {"claimed": len(found)}

    hooks = ResponsibilityRoundHooks(
        accept=accept, claim_due=claim, stop=stop, ensure_after_stop=ensure, late_tick=late_tick
    )
    case = round_edge_case(
        canonical_ids=feature_catalog().feature("view-003").canonical_ids,
        dataset_content_digest=dataset_digest("responsibility-rounds-edge"),
    )
    candidate = build_candidate(
        runtime_ref="runtime:native-rounds-local",
        tool_registry_ref="tools:native-rounds-v1",
        label="responsibility-rounds-edge",
    )
    runner, fixture = assemble(
        admin,
        access.tenant_id,
        access.actor_id,
        case,
        candidate,
        round_edge_script(hooks, access.tenant_id),
    )
    result = run_attempt(runner, fixture)

    assert result.passes(case), (result.oracle_results, result.error_codes)
    assert {r.assertion_ref for r in result.oracle_results} == {
        BACKLOG_STOPPED,
        LATE_TICK_EMPTY,
        NO_ROUND_RUN,
    }
    assert slot_result(runner, EDGE_CASE_ID) == ("executed", True)
    # The stop won: the held claim ended closed, and no round, child Case or run exists.
    assert admin.execute("SELECT count(*) n FROM agent_manager_native_rounds").fetchone()["n"] == 0
