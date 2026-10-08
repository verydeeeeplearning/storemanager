"""Unevaluated declared gates cannot be promoted to successful execution."""

from dataclasses import replace
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.entities.work_plan import WorkGate
from src.domain.errors import InvalidValue
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.domain.services.work_plan_expansion import blocking_gates, expand
from src.infrastructure.agents.work_engine import build_work_engine
from src.infrastructure.agents.work_engine_cutover import drive_work_engine
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.builders import make_identity, make_policy
from test.e2e.test_work_engine_three_patterns import (
    _ACTION,
    _CAPABILITY,
    _NOW,
    _ApprovedOutbox,
    _item,
    _judge,
    _plan,
    _Policy,
    _Sensor,
    _sum_tool,
)
from test.fakes import FakeModelGateway, FakeTenantScope

pytestmark = pytest.mark.e2e_loop


def gated_plan(maturity: int = 2, *, on_violation: str = "block") -> Any:
    item = _item(standard_text="confirmed condition" if maturity == 2 else None)
    if maturity == 1:
        item = replace(item, provisional=True, default_source="test-only:unconfirmed")
    return _plan(
        items=(item,), gates=(WorkGate("gate-1", "human supplied condition", on_violation),)
    )


def engine_and_context(plan: Any, *, violated: Any = None, evidence: Any = None) -> Any:
    sensor, policy, outbox = _Sensor(), _Policy(), _ApprovedOutbox()
    calls: list[str] = []

    def compute(observation: Any) -> Any:
        calls.append("compute")
        return _sum_tool(observation)

    def judge(job: Any) -> Any:
        calls.append("judge")
        return _judge(job)

    engine = build_work_engine(
        model_gateway=FakeModelGateway(),
        policy=policy,
        sensors={_CAPABILITY: sensor},
        compute_tools={"sum": compute},
        judges={_CAPABILITY: judge},
        approved_outbox=outbox,
        checkpointer=InMemorySaver(),
        action=_ACTION,
    )
    identity = make_identity(
        tenant_id=plan.tenant_id,
        store_id=plan.store_id,
        run_id="dddddddd-1111-4111-8111-111111111111",
    )
    scope = FakeTenantScope(plan.tenant_id)
    context = dict(
        plan=plan,
        identity=identity,
        policy=make_policy(),
        scope=scope,
        capability=_CAPABILITY,
        at=_NOW,
        target_date=None,
        violated=violated,
        gate_evaluation_sha256=evidence,
        confirmed_items=frozenset(),
        approval_ref="approved-old",
    )
    config = {"configurable": {"thread_id": checkpoint_thread_id(plan.tenant_id, identity.run_id)}}
    return engine, context, config, sensor, policy, outbox, calls


@pytest.mark.parametrize("maturity", [0, 1, 2])
@pytest.mark.parametrize("on_violation", ["block", "warn"])
def test_default_expansion_never_interprets_unevaluated_as_clear(
    maturity: int, on_violation: str
) -> None:
    plan = gated_plan(maturity, on_violation=on_violation)
    for operation in (lambda: expand(plan, at=_NOW), lambda: blocking_gates(plan)):
        with pytest.raises(InvalidValue, match="gate evaluation unavailable"):
            operation()


@pytest.mark.parametrize("maturity", [0, 1, 2])
@pytest.mark.parametrize("legacy", [None, (), []])
def test_graph_unknown_has_no_observation_verdict_or_effect(maturity: int, legacy: Any) -> None:
    engine, context, config, sensor, policy, outbox, calls = engine_and_context(
        gated_plan(maturity), violated=legacy
    )
    state = engine.invoke({}, config, context=context)
    assert state["node_trace"] == ["plan", "gate", "record"]
    assert state["decision"] == "GATE_EVALUATION_UNAVAILABLE"
    assert state["gate_evaluation"] == "unavailable"
    assert state["unevaluated_gates"] == ["gate-1"]
    assert state["blocked"] is False  # unavailable is not an evaluated M2 business violation
    assert state["occurrences"] == state["verdicts"] == state["effects"] == []
    assert state["gate_warnings"] == state["demoted_gates"] == []
    assert sensor.calls == 0 and calls == [] and not policy.authorized and not outbox.lookups


@pytest.mark.parametrize("resume_before", ["observe", "judge", "act", "complete"])
@pytest.mark.parametrize("legacy", [None, (), []])
def test_product_drive_stops_old_checkpoint_before_any_resumed_node(
    resume_before: str, legacy: Any
) -> None:
    plan = gated_plan()
    engine, context, config, sensor, policy, outbox, calls = engine_and_context(
        plan, violated=(), evidence=plan.content_sha256
    )
    if resume_before == "complete":
        engine.invoke({}, config, context=context)
        assert engine.get_state(config).next == ()
    else:
        engine.invoke({}, config, context=context, interrupt_before=[resume_before])
        assert engine.get_state(config).next == (resume_before,)
        if resume_before == "act":
            # A legacy checkpoint can already carry an approved side-effect decision.
            # The pre-entry guard must prevent act itself, not relabel after enqueue.
            engine.update_state(
                config,
                {"decision": "ENQUEUE_OUTBOX_AFTER_APPROVAL", "route": "act"},
                as_node="decide",
            )
            assert engine.get_state(config).next == ("act",)
    sensor.calls = 0
    calls.clear()
    policy.authorized.clear()
    outbox.lookups.clear()
    old_snapshot = engine.get_state(config)
    # Context is supplied on each invoke; an old checkpoint is never evaluation evidence.
    context.update(violated=legacy, gate_evaluation_sha256=None)
    outcome = drive_work_engine(
        engine,
        context,
        claimed=ClaimedRun(run_id=context["identity"].run_id, run_version=0, status="running"),
        scope=context["scope"],
        resume_for=lambda *_a: None,
    )
    assert outcome.done and outcome.termination_reason == "failed"
    assert outcome.event_name == "work.gate_evaluation_unavailable"
    assert engine.get_state(config).config == old_snapshot.config
    assert sensor.calls == 0 and calls == [] and not policy.authorized and not outbox.lookups


def test_evaluation_of_another_declaration_does_not_cover_this_pin() -> None:
    plan = gated_plan()
    different = replace(plan, gates=(WorkGate("gate-1", "changed condition", "block"),))
    engine, context, config, *_ = engine_and_context(
        different, violated=(), evidence=plan.content_sha256
    )
    assert engine.invoke({}, config, context=context)["decision"] == "GATE_EVALUATION_UNAVAILABLE"


@pytest.mark.parametrize("maturity", [0, 1, 2])
def test_explicit_evaluated_results_keep_maturity_semantics(maturity: int) -> None:
    plan = gated_plan(maturity)
    engine, context, config, *_ = engine_and_context(
        plan, violated=("gate-1",), evidence=plan.content_sha256
    )
    state = engine.invoke({}, config, context=context)
    assert state["blocked"] is (maturity == 2)
    if maturity < 2:
        assert state["demoted_gates"] == ["gate-1"]
        assert all(not verdict["asserted"] for verdict in state["verdicts"])
        assert state["decision"] == "NEEDS_HUMAN"


def test_ungated_default_runs_normally() -> None:
    engine, context, config, sensor, *_ = engine_and_context(_plan())
    state = engine.invoke({}, config, context=context)
    assert state["decision"] == "NO_ACTION" and sensor.calls == 1
    assert state["verdicts"][0]["status"] == "PASS"


def test_writer_roundtrip_does_not_claim_evaluation(
    seed_tenants: Any, admin_conn_factory: Any
) -> None:
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
    from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

    from test.conftest import DB_TENANT_A

    plan = replace(gated_plan(), tenant_id=DB_TENANT_A, store_id=None)
    PostgresStandardsWriter(admin_conn_factory).plant(plan)
    stored = PostgresWorkPlanRepository(admin_conn_factory).find_pinned(
        tenant_id=DB_TENANT_A, declaration_ref=f"template:{plan.template_id}@{plan.version}"
    )
    assert stored is not None and stored.gates == plan.gates
    assert stored.content_sha256 == plan.content_sha256
    engine, context, _, sensor, *_ = engine_and_context(stored)
    outcome = drive_work_engine(
        engine,
        context,
        claimed=ClaimedRun(run_id=context["identity"].run_id, run_version=0, status="created"),
        scope=context["scope"],
        resume_for=lambda *_a: None,
    )
    assert outcome.termination_reason == "failed"
    assert outcome.event_name == "work.gate_evaluation_unavailable" and sensor.calls == 0


def test_explicit_new_evaluation_does_not_inherit_stale_unavailable_decision() -> None:
    plan = gated_plan()
    engine, context, config, sensor, *_ = engine_and_context(plan)
    assert engine.invoke({}, config, context=context)["decision"] == "GATE_EVALUATION_UNAVAILABLE"
    context.update(violated=(), gate_evaluation_sha256=plan.content_sha256)
    state = engine.invoke({}, config, context=context)
    assert state["decision"] == "NO_ACTION" and sensor.calls == 1
    assert state["unevaluated_gates"] == [] and state["gate_evaluation"] == "evaluated"
