"""통합 capability HITL 그래프 — sense→decide→gate→[consume_resume→]act (PLAN_38 F-D-3).

InMemorySaver로 그래프 로직(interrupt/resume/routing·INV-2/3/5)을 검증한다(PG 불요). PG durable
크로스-프로세스는 별도 test(test_default_graph_driver_hitl·F-D-4 e2e).
"""

import uuid
from dataclasses import replace

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from src.application.capability_tick import CapabilityTickService
from src.application.mon03_dossier import DossierJobStatus
from src.domain.interfaces.ports import (
    AgentDecision,
    ContextFact,
    ModelDecision,
    ModelResult,
    Observation,
)
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.checkpoint_safety import checkpoint_observation
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.graph_driver import (
    GraphRunDriver,
    build_capability_graph,
)

from test.builders import make_run_context
from test.fakes import FakeModelGateway, FakeSensor, FakeTenantScope

pytestmark = [pytest.mark.integration]


class _Resolver:
    """ctx_resolver 페이크 — run_id로 RunContext(실 budget knobs) 해결."""

    def __init__(self, allowed_tools, max_turns):
        self._allowed = allowed_tools
        self._max_turns = max_turns
        self.seen: list[dict[str, object]] = []

    def resolve(self, run_id, scope, **claim):
        self.seen.append(claim)
        return make_run_context(
            allowed_tools=self._allowed,
            max_turns=self._max_turns,
            run_id=run_id,
            actor_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            actor_role="agent",
            auth_type="platform_service_account",
            **claim,
        )


class _Nonce:
    """nonce_consumer 페이크 — approval당 1회만 True(이후 False=이미소비, graph_resumes UNIQUE)."""

    def __init__(self):
        self.consumed: set[str] = set()

    def __call__(self, run_id, approval_request_id, scope) -> bool:
        if approval_request_id in self.consumed:
            return False
        self.consumed.add(approval_request_id)
        return True


def _build(
    *,
    signals,
    allowed_tools,
    max_turns=8,
    nonce=None,
    action_exists=None,
    approval_stager=None,
    resolver=None,
    runtime_tracer=None,
    facts=(),
    dossier_dispatcher=None,
    model_gateway=None,
):
    calls: list[str] = []
    sensor = FakeSensor(
        Observation(capability="mon03", summary_ref="s:1", signals=signals, facts=facts)
    )
    service = CapabilityTickService(
        sensor=sensor,
        model_gateway=model_gateway or FakeModelGateway(),
        tool_policy=StaticToolPolicyGateway(),
    )

    def executor_factory(run_id, scope, intent):
        def _exec() -> str:
            calls.append(run_id)
            return f"ref:{run_id}"

        return _exec

    graph = build_capability_graph(
        service=service,
        ctx_resolver=resolver or _Resolver(allowed_tools, max_turns),
        scope_factory=FakeTenantScope,
        approval_stager=approval_stager or (lambda run_id, scope, intent: f"appr:{run_id}"),
        nonce_consumer=nonce or _Nonce(),
        executor_factory=executor_factory,
        action_exists=action_exists,
        runtime_tracer=runtime_tracer,
        dossier_dispatcher=dossier_dispatcher,
    )
    return (
        GraphRunDriver(
            graph,
            initial_state={"steps": []},
            seed_identity=True,
            runtime_tracer=runtime_tracer,
            async_job_resolver=(
                lambda job_ref, tenant_id: dossier_dispatcher.job_status(
                    job_ref=job_ref,
                    scope=FakeTenantScope(tenant_id),
                )
            )
            if dossier_dispatcher is not None
            else None,
        ),
        calls,
    )


_READ = {"source": "state:knowledge", "row_count": "1"}
_WRITE = {"source": "state:proposal_inputs", "row_count": "1"}


def test_sensor_capability_must_match_frozen_runtime():
    gateway = FakeModelGateway()
    service = CapabilityTickService(
        sensor=FakeSensor(
            Observation(
                capability="exe01",
                summary_ref="summary:wrong-capability",
                signals=_READ,
            )
        ),
        model_gateway=gateway,
        tool_policy=StaticToolPolicyGateway(),
    )
    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver({"okf_search": "R1"}, 8),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=lambda run_id, scope, intent: lambda: f"ref:{run_id}",
    )

    outcome = GraphRunDriver(
        graph,
        initial_state={"steps": []},
        seed_identity=True,
    ).drive("run-wrong-capability", tenant_id="t1")

    assert outcome.termination_reason == "failed"
    assert gateway.calls == 0


def test_system_run_carries_stable_requester_and_tool_ids_to_approval_stage():
    captured: list[dict[str, str]] = []

    def capture(run_id, scope, intent):
        captured.append(intent)
        return f"appr:{run_id}"

    driver, _ = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        approval_stager=capture,
    )
    driver.drive("run-system", tenant_id="t1")

    intent = captured[0]
    assert intent["auth_type"] == "platform_service_account"
    assert intent["required_approval_role"] == "tenant"
    assert uuid.UUID(intent["requester_actor_id"])
    assert str(uuid.UUID(intent["tool_call_id"])) == intent["tool_call_id"]
    assert intent["preview_ref"].startswith("payload:sha256:")


def test_read_capability_completes_without_interrupt():
    driver, calls = _build(signals=_READ, allowed_tools={"okf_search": "R1"})
    out = driver.drive("run-read", tenant_id="t1")
    assert out.done is True
    assert out.termination_reason == "completed"
    assert calls == ["run-read"]  # read=EXECUTE_SYNC → act 1회, park 0


def test_act_transient_retry_records_only_one_terminal_result():
    attempts: list[int] = []
    policy = StaticToolPolicyGateway()
    service = CapabilityTickService(
        sensor=FakeSensor(
            Observation(
                capability="mon03",
                summary_ref="s:retry",
                signals=_READ,
            )
        ),
        model_gateway=FakeModelGateway(),
        tool_policy=policy,
    )

    def executor_factory(run_id, scope, intent):
        def _exec() -> str:
            attempts.append(len(attempts) + 1)
            if len(attempts) == 1:
                raise TimeoutError("transient adapter timeout")
            return f"ref:{run_id}"

        return _exec

    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver({"okf_search": "R1"}, 8),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=executor_factory,
    )
    driver = GraphRunDriver(
        graph,
        initial_state={"steps": []},
        seed_identity=True,
    )
    outcome = driver.drive("run-retry", tenant_id="t1")

    assert outcome.done is True
    assert attempts == [1, 2]
    results = [event for event in policy.audit if event["event"] == "record_result"]
    assert len(results) == 1
    assert results[0]["success"] == "True"
    assert driver.drive("run-retry", tenant_id="t1").done is True
    assert attempts == [1, 2]
    assert len([event for event in policy.audit if event["event"] == "record_result"]) == 1


def test_act_transient_retry_exhaustion_is_one_non_retryable_failure_audit():
    attempts: list[int] = []
    policy = StaticToolPolicyGateway()
    service = CapabilityTickService(
        sensor=FakeSensor(
            Observation(
                capability="mon03",
                summary_ref="s:retry-exhausted",
                signals=_READ,
            )
        ),
        model_gateway=FakeModelGateway(),
        tool_policy=policy,
    )

    def executor_factory(run_id, scope, intent):
        def _exec() -> str:
            attempts.append(len(attempts) + 1)
            raise TimeoutError("secret adapter detail")

        return _exec

    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver({"okf_search": "R1"}, 8),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=executor_factory,
    )

    outcome = GraphRunDriver(
        graph,
        initial_state={"steps": []},
        seed_identity=True,
    ).drive("run-retry-exhausted", tenant_id="t1")

    assert outcome.termination_reason == "failed"
    assert "secret adapter detail" not in repr(outcome)
    assert attempts == [1, 2, 3]
    results = [event for event in policy.audit if event["event"] == "record_result"]
    assert len(results) == 1
    assert results[0]["success"] == "False"


def test_stage_retries_sanitized_transient_with_one_durable_approval() -> None:
    attempts = 0
    approvals: dict[str, str] = {}

    def stage(run_id, _scope, _intent):
        nonlocal attempts
        attempts += 1
        approval_id = approvals.setdefault(run_id, f"appr:{run_id}")
        if attempts == 1:
            # Simulate a lost response after the idempotent approval row was created.
            raise ConnectionError("secret database response detail")
        return approval_id

    driver, calls = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        approval_stager=stage,
    )

    outcome = driver.drive("run-stage-retry", tenant_id="t1")

    assert outcome.termination_reason == "waiting_approval"
    assert attempts == 2
    assert approvals == {"run-stage-retry": "appr:run-stage-retry"}
    assert calls == []


def test_stage_does_not_retry_deterministic_failure() -> None:
    attempts = 0

    def stage(_run_id, _scope, _intent):
        nonlocal attempts
        attempts += 1
        raise ValueError("invalid approval envelope")

    driver, _ = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        approval_stager=stage,
    )

    outcome = driver.drive("run-stage-invalid", tenant_id="t1")

    assert outcome.termination_reason == "failed"
    assert attempts == 1


def test_model_node_does_not_reenter_logical_call_after_transport_failure() -> None:
    class _FailingGateway(FakeModelGateway):
        def complete(self, request, policy, budget):
            self.calls += 1
            raise TimeoutError("secret provider transport detail")

    gateway = _FailingGateway()
    driver, calls = _build(
        signals=_READ,
        allowed_tools={"okf_search": "R1"},
        model_gateway=gateway,
    )

    outcome = driver.drive("run-model-no-reentry", tenant_id="t1")

    # Provider retries live below ModelGateway. Re-entering the decide node could
    # create a second logical call when a non-production gateway lacks replay storage.
    assert outcome.termination_reason == "failed"
    assert gateway.calls == 1
    assert calls == []


def test_resume_retry_recovers_after_nonce_commit_without_reexecuting_act() -> None:
    class _LostNonceResponse(_Nonce):
        def __init__(self):
            super().__init__()
            self.attempts = 0

        def __call__(self, run_id, approval_request_id, scope):
            self.attempts += 1
            consumed = super().__call__(run_id, approval_request_id, scope)
            if self.attempts == 1:
                raise ConnectionError("secret nonce response detail")
            return consumed

    nonce = _LostNonceResponse()
    driver, calls = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        nonce=nonce,
        action_exists=lambda _run_id, _scope, _intent: True,
    )
    assert driver.drive("run-nonce-retry", tenant_id="t1").termination_reason == (
        "waiting_approval"
    )

    outcome = driver.drive("run-nonce-retry", resume="yes", tenant_id="t1")

    assert outcome.termination_reason == "completed"
    assert nonce.attempts == 2
    assert calls == []


def test_pending_step_rehydrates_fact_text_outside_checkpoint_state():
    observation = Observation(
        capability="mon03",
        summary_ref="s:rehydrate",
        signals=_READ,
        facts=(
            ContextFact(
                fact_ref="fact:grant:rehydrate",
                text="reviewed grant fact",
                citation_ref="source:grant:rehydrate",
                data_class="public",
                trust_level="reviewed",
            ),
        ),
    )
    sensor = FakeSensor(observation)
    service = CapabilityTickService(
        sensor=sensor,
        model_gateway=FakeModelGateway(),
        tool_policy=StaticToolPolicyGateway(),
    )
    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver({"okf_search": "R1"}, 8),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=lambda run_id, scope, intent: lambda: f"ref:{run_id}",
    )
    config = {"configurable": {"thread_id": "t1:run-rehydrate"}}
    graph.update_state(
        config,
        {
            "run_id": "run-rehydrate",
            "tenant_id": "t1",
            "steps": ["sense"],
            "observation": checkpoint_observation(observation),
        },
        as_node="sense",
    )

    outcome = GraphRunDriver(
        graph,
        initial_state={"steps": []},
        seed_identity=True,
    ).drive("run-rehydrate", tenant_id="t1")

    assert outcome.done is True
    assert sensor.calls == 1
    persisted = graph.get_state(config).values["observation"]
    assert "reviewed grant fact" not in str(persisted)


def test_pending_step_fails_closed_when_rehydrated_fact_content_drifted():
    frozen = Observation(
        capability="mon03",
        summary_ref="s:drift",
        signals=_READ,
        facts=(
            ContextFact(
                fact_ref="fact:grant:drift",
                text="original reviewed fact",
                citation_ref="source:grant:drift",
                data_class="public",
                trust_level="reviewed",
            ),
        ),
    )
    changed = replace(
        frozen,
        facts=(replace(frozen.facts[0], text="changed secret fact"),),
    )
    service = CapabilityTickService(
        sensor=FakeSensor(changed),
        model_gateway=FakeModelGateway(),
        tool_policy=StaticToolPolicyGateway(),
    )
    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver({"okf_search": "R1"}, 8),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=lambda run_id, scope, intent: lambda: f"ref:{run_id}",
    )
    config = {"configurable": {"thread_id": "t1:run-drifted-observation"}}
    graph.update_state(
        config,
        {
            "run_id": "run-drifted-observation",
            "tenant_id": "t1",
            "steps": ["sense"],
            "observation": checkpoint_observation(frozen),
        },
        as_node="sense",
    )

    outcome = GraphRunDriver(
        graph,
        initial_state={"steps": []},
        seed_identity=True,
    ).drive("run-drifted-observation", tenant_id="t1")

    assert outcome.termination_reason == "failed"
    assert "changed secret fact" not in repr(outcome)
    assert "original reviewed fact" not in str(graph.get_state(config).values)


def test_pending_step_does_not_rehydrate_sensitive_fact_from_digest():
    sensitive = Observation(
        capability="mon03",
        summary_ref="s:sensitive-rehydrate",
        signals=_READ,
        facts=(
            ContextFact(
                fact_ref="fact:owner-contact",
                text="owner phone 010-9876-5432",
                citation_ref="source:owner-contact",
                data_class="confidential",
                trust_level="reviewed",
                contains_pii=False,
            ),
        ),
    )
    sensor = FakeSensor(sensitive)
    service = CapabilityTickService(
        sensor=sensor,
        model_gateway=FakeModelGateway(),
        tool_policy=StaticToolPolicyGateway(),
    )
    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver({"okf_search": "R1"}, 8),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=lambda run_id, scope, intent: lambda: f"ref:{run_id}",
    )
    config = {"configurable": {"thread_id": "t1:run-sensitive-rehydrate"}}
    graph.update_state(
        config,
        {
            "run_id": "run-sensitive-rehydrate",
            "tenant_id": "t1",
            "steps": ["sense"],
            "observation": checkpoint_observation(sensitive),
        },
        as_node="sense",
    )

    outcome = GraphRunDriver(
        graph,
        initial_state={"steps": []},
        seed_identity=True,
    ).drive("run-sensitive-rehydrate", tenant_id="t1")

    assert outcome.termination_reason == "failed"
    assert sensor.calls == 0


def test_active_claim_and_graph_step_reach_context_resolver():
    resolver = _Resolver({"okf_search": "R1"}, 8)
    driver, _ = _build(
        signals=_READ,
        allowed_tools={"okf_search": "R1"},
        resolver=resolver,
    )

    out = driver(
        ClaimedRun(
            run_id="run-claim",
            run_version=7,
            status="running",
            lease_owner="worker-a",
        ),
        FakeTenantScope("t1"),
    )

    assert out.done is True
    assert all(item["lease_owner"] == "worker-a" for item in resolver.seen)
    assert all(item["run_version"] == 7 for item in resolver.seen)
    call_ids = [item["model_call_id"] for item in resolver.seen]
    assert len(call_ids) == len(set(call_ids))
    assert "run-claim:sense" in call_ids
    assert "run-claim:decide" in call_ids
    assert "run-claim:act" in call_ids


class _DossierDispatcher:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.status = "queued"

    def enqueue(self, **kwargs):
        self.calls.append(kwargs)
        return "deep-agent-job:11111111-1111-4111-8111-111111111111"

    def job_status(self, *, job_ref, scope):
        assert job_ref == "deep-agent-job:11111111-1111-4111-8111-111111111111"
        assert scope.tenant_id == "t1"
        return DossierJobStatus(
            job_id="11111111-1111-4111-8111-111111111111",
            status=self.status,
        )


def test_dossier_enqueue_retry_reuses_one_logical_child_job() -> None:
    class _LostResponseDispatcher(_DossierDispatcher):
        def __init__(self) -> None:
            super().__init__()
            self.jobs: set[str] = set()

        def enqueue(self, **kwargs):
            self.calls.append(kwargs)
            self.jobs.add(kwargs["ctx"].identity.run_id)
            if len(self.calls) == 1:
                raise ConnectionError("secret queue response detail")
            return "deep-agent-job:11111111-1111-4111-8111-111111111111"

    fact = ContextFact(
        fact_ref="grant:retry",
        text="Reviewed public grant fact.",
        citation_ref="source:bizinfo:retry",
        data_class="public",
        trust_level="reviewed",
    )
    dispatcher = _LostResponseDispatcher()
    driver, calls = _build(
        signals=_READ,
        allowed_tools={},
        facts=(fact,),
        dossier_dispatcher=dispatcher,
    )

    outcome = driver(
        ClaimedRun("run-dossier-retry", 1, "running", "worker-dossier"),
        FakeTenantScope("t1"),
    )

    assert outcome.event_name == "deep_agent.pending"
    assert len(dispatcher.calls) == 2
    assert dispatcher.jobs == {"run-dossier-retry"}
    request_ids = {call["request"].request_id for call in dispatcher.calls}
    assert len(request_ids) == 1
    assert next(iter(request_ids)).startswith("mr:run-dossier-retry:")
    assert calls == []


def test_mon03_dossier_enqueue_uses_live_claim_and_returns_durable_parent_ref():
    fact = ContextFact(
        fact_ref="grant:2026-1",
        text="Reviewed public grant closes on 2026-08-01.",
        citation_ref="source:bizinfo:2026-1",
        data_class="public",
        trust_level="reviewed",
    )
    resolver = _Resolver({}, 8)
    dispatcher = _DossierDispatcher()
    driver, executor_calls = _build(
        signals=_READ,
        allowed_tools={},
        facts=(fact,),
        resolver=resolver,
        dossier_dispatcher=dispatcher,
    )

    outcome = driver(
        ClaimedRun(
            run_id="run-deep-agent",
            run_version=9,
            status="running",
            lease_owner="worker-deep-parent",
        ),
        FakeTenantScope("t1"),
    )

    assert outcome.done is False
    assert outcome.event_name == "deep_agent.pending"
    assert outcome.payload_ref == "deep-agent-job:11111111-1111-4111-8111-111111111111"
    assert executor_calls == []
    assert len(dispatcher.calls) == 1
    ctx = dispatcher.calls[0]["ctx"]
    assert ctx.lease_owner == "worker-deep-parent"
    assert ctx.run_version == 9
    assert all(item["lease_owner"] == "worker-deep-parent" for item in resolver.seen)

    dispatcher.status = "completed"
    terminal = driver(
        ClaimedRun(
            run_id="run-deep-agent",
            run_version=10,
            status="running",
            lease_owner="worker-deep-parent-2",
        ),
        FakeTenantScope("t1"),
    )
    assert terminal.done is True
    assert terminal.event_name == "deep_agent.completed"
    assert terminal.termination_reason == "completed"
    assert terminal.payload_ref == outcome.payload_ref


@pytest.mark.parametrize(
    ("child_status", "termination_reason"),
    [
        ("failed", "failed"),
        ("timed_out", "timed_out"),
        ("budget_exhausted", "budget_exhausted"),
        ("cancelled", "cancelled"),
    ],
)
def test_mon03_dossier_child_failure_rolls_up_exactly(child_status, termination_reason):
    fact = ContextFact(
        fact_ref="grant:rollup",
        text="Reviewed public grant fact.",
        citation_ref="source:bizinfo:rollup",
        data_class="public",
        trust_level="reviewed",
    )
    dispatcher = _DossierDispatcher()
    driver, _ = _build(
        signals=_READ,
        allowed_tools={},
        facts=(fact,),
        dossier_dispatcher=dispatcher,
    )
    claimed = ClaimedRun("run-deep-rollup", 1, "running", "worker-rollup")
    pending = driver(claimed, FakeTenantScope("t1"))
    assert pending.done is False

    dispatcher.status = child_status
    terminal = driver(
        ClaimedRun("run-deep-rollup", 2, "running", "worker-rollup-2"),
        FakeTenantScope("t1"),
    )
    assert terminal.done is True
    assert terminal.event_name == f"deep_agent.{child_status}"
    assert terminal.termination_reason == termination_reason
    assert terminal.payload_ref == pending.payload_ref


def test_async_job_ref_without_status_resolver_fails_closed():
    graph = StateGraph(dict)
    graph.add_node(
        "enqueue",
        lambda _state: {"async_job_ref": "deep-agent-job:11111111-1111-4111-8111-111111111111"},
    )
    graph.add_edge(START, "enqueue")
    graph.add_edge("enqueue", END)
    driver = GraphRunDriver(graph.compile(checkpointer=InMemorySaver()), initial_state={})

    outcome = driver.drive("run-missing-child-resolver", tenant_id="t1")

    assert outcome.done is True
    assert outcome.event_name == "deep_agent.status_unavailable"
    assert outcome.termination_reason == "failed"


class _Trace:
    def __init__(self):
        self.events: list[str] = []
        self.validated: list[tuple[str, str, str]] = []

    def record(self, _ctx, event_name, _logical_key, **_refs):
        self.events.append(event_name)

    def record_run(self, _run_id, _tenant_id, event_name, _logical_key, **_refs):
        self.events.append(event_name)

    def validate_terminal(self, run_id, tenant_id, terminal_status):
        self.validated.append((run_id, tenant_id, terminal_status))


def test_node_exception_is_sanitized_before_langgraph_checkpoint_write():
    secret = "nvapi-secret-must-never-reach-checkpoint"
    saver = InMemorySaver()

    class _SecretSensor:
        def __init__(self):
            self.calls = 0

        def observe(self, identity, scope):
            self.calls += 1
            raise ValueError(secret)

    class _CaptureTrace:
        def __init__(self):
            self.records = []

        def record(self, *args, **kwargs):
            self.records.append((args, kwargs))

        def record_run(self, *args, **kwargs):
            self.records.append((args, kwargs))

    trace = _CaptureTrace()
    sensor = _SecretSensor()
    gateway = FakeModelGateway()
    service = CapabilityTickService(
        sensor=sensor,
        model_gateway=gateway,
        tool_policy=StaticToolPolicyGateway(),
    )
    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver({"okf_search": "R1"}, 8),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=lambda run_id, scope, intent: lambda: f"ref:{run_id}",
        checkpointer=saver,
        runtime_tracer=trace,
    )
    driver = GraphRunDriver(
        graph,
        initial_state={"steps": []},
        seed_identity=True,
        runtime_tracer=trace,
    )
    claimed = ClaimedRun(
        run_id="run-secret-node",
        run_version=1,
        status="running",
        lease_owner="worker-a",
    )

    outcome = driver(claimed, FakeTenantScope("t1"))

    config = {"configurable": {"thread_id": "t1:run-secret-node"}}
    snapshot = graph.get_state(config)
    replay = driver.drive("run-secret-node", tenant_id="t1")

    assert outcome.done is True
    assert outcome.payload_ref == "error:graph-task-failed"
    assert replay == outcome
    assert sensor.calls == 1
    assert gateway.calls == 0
    assert secret not in repr(snapshot)
    assert secret not in repr(saver.storage)
    assert secret not in repr(saver.writes)
    assert secret not in repr(saver.blobs)
    assert secret not in repr(trace.records)


def test_version_unavailable_is_sanitized_and_remains_terminally_classified():
    secret = "artifact registry leaked credential detail"
    saver = InMemorySaver()

    class _UnavailableResolver:
        def __init__(self):
            self.calls = 0

        def resolve(self, run_id, scope, **claim):
            self.calls += 1
            raise VersionUnavailable(secret)

    resolver = _UnavailableResolver()
    gateway = FakeModelGateway()
    service = CapabilityTickService(
        sensor=FakeSensor(Observation(capability="mon03", summary_ref="s:1")),
        model_gateway=gateway,
        tool_policy=StaticToolPolicyGateway(),
    )
    graph = build_capability_graph(
        service=service,
        ctx_resolver=resolver,
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=lambda run_id, scope, intent: lambda: f"ref:{run_id}",
        checkpointer=saver,
    )
    driver = GraphRunDriver(graph, initial_state={"steps": []}, seed_identity=True)

    outcome = driver.drive("run-missing-artifact", tenant_id="t1")

    config = {"configurable": {"thread_id": "t1:run-missing-artifact"}}
    snapshot = graph.get_state(config)
    replay = driver.drive("run-missing-artifact", tenant_id="t1")

    assert outcome.event_name == "runtime.version_unavailable"
    assert outcome.termination_reason == "version_unavailable"
    assert outcome.payload_ref == "error:runtime-version-unavailable"
    assert replay == outcome
    assert resolver.calls == 1
    assert gateway.calls == 0
    assert secret not in repr(snapshot)
    assert secret not in repr(saver.storage)
    assert secret not in repr(saver.writes)


def test_active_read_path_emits_ordered_runtime_trace():
    trace = _Trace()
    driver, _ = _build(
        signals=_READ,
        allowed_tools={"okf_search": "R1"},
        runtime_tracer=trace,
    )

    outcome = driver(
        ClaimedRun(
            run_id="run-trace",
            run_version=3,
            status="running",
            lease_owner="worker-a",
        ),
        FakeTenantScope("t1"),
    )

    assert outcome.done
    assert trace.events == [
        "agent.run",
        "agent.step",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "driver.call",
        "trace.persist",
    ]
    assert trace.validated == [("run-trace", "t1", "completed")]


def test_model_turn_without_durable_cost_evidence_fails_closed():
    class MissingCostTrace(_Trace):
        def model_cost_ref(self, _ctx, _request_id):
            return None

    trace = MissingCostTrace()
    driver, _ = _build(
        signals=_READ,
        allowed_tools={"okf_search": "R1"},
        runtime_tracer=trace,
    )

    outcome = driver(
        ClaimedRun(
            run_id="run-missing-cost",
            run_version=3,
            status="running",
            lease_owner="worker-a",
        ),
        FakeTenantScope("t1"),
    )

    assert outcome.termination_reason == "failed"
    assert "model.turn" not in trace.events


def test_pre_model_block_completes_without_fabricating_cost_evidence():
    class MissingCostTrace(_Trace):
        def model_cost_ref(self, _ctx, _request_id):
            return None

    trace = MissingCostTrace()
    driver, _ = _build(
        signals=_READ,
        allowed_tools={"okf_search": "R1"},
        runtime_tracer=trace,
        model_gateway=FakeModelGateway(forced=ModelDecision.BLOCK),
    )

    outcome = driver(
        ClaimedRun(
            run_id="run-admission-block",
            run_version=3,
            status="running",
            lease_owner="worker-a",
        ),
        FakeTenantScope("t1"),
    )

    assert outcome.done
    assert outcome.termination_reason == "model_blocked"
    assert "model.turn" not in trace.events
    assert "guardrail.block" in trace.events
    assert trace.validated == [("run-admission-block", "t1", "model_blocked")]


def test_inner_agent_trace_resolves_every_actual_model_request_identity():
    class MultiCallGateway:
        def complete(self, request, _policy, _budget):
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.EXECUTE,
                output_ref="artifact:inner/final",
                structured_output=AgentDecision(
                    "NO_ACTION", None, {}, (), "bounded reads complete"
                ),
                model_request_ids=("inner:model:1", "inner:model:2"),
            )

    class CostTrace(_Trace):
        def __init__(self):
            super().__init__()
            self.cost_requests = []

        def model_cost_ref(self, _ctx, request_id):
            self.cost_requests.append(request_id)
            return f"model-budget:{request_id}"

    trace = CostTrace()
    driver, _ = _build(
        signals=_READ,
        allowed_tools={"okf_search": "R1"},
        runtime_tracer=trace,
        model_gateway=MultiCallGateway(),
    )

    outcome = driver(
        ClaimedRun(
            run_id="run-inner-costs",
            run_version=3,
            status="running",
            lease_owner="worker-a",
        ),
        FakeTenantScope("t1"),
    )

    assert outcome.done
    assert trace.cost_requests == ["inner:model:1", "inner:model:2"]
    assert trace.events.count("model.turn") == 2


def test_write_parks_then_resume_yes_acts_once():
    driver, calls = _build(signals=_WRITE, allowed_tools={"propose_x": "R2"})
    out1 = driver.drive("run-w", tenant_id="t1")
    assert out1.done is False
    assert out1.termination_reason == "waiting_approval"
    assert calls == []  # 승인 전 executor 0 (INV-5)

    out2 = driver.drive("run-w", resume="yes", tenant_id="t1")
    assert out2.done is True
    assert out2.termination_reason == "completed"
    assert calls == ["run-w"]  # 승인 후 act 정확히 1회


def test_write_resume_no_terminates_rejected_without_act():
    driver, calls = _build(signals=_WRITE, allowed_tools={"propose_x": "R2"})
    driver.drive("run-r", tenant_id="t1")  # park
    out = driver.drive("run-r", resume="no", tenant_id="t1")
    assert out.done is True
    assert out.termination_reason == "approval_rejected"  # INV-3 terminal
    assert calls == []  # 거부 → act 0


def test_budget_exhausted_reaches_no_act():
    driver, calls = _build(signals=_READ, allowed_tools={"okf_search": "R1"}, max_turns=1)
    out = driver.drive("run-b", tenant_id="t1")
    assert out.done is True
    assert calls == []  # budget 소진 → act 미도달(executor 0)


def test_already_consumed_nonce_bypasses_act():
    nonce = _Nonce()
    nonce.consumed.add("appr:run-x")  # 승인 nonce 선소비(크래시 후 재개 시뮬)
    driver, calls = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        nonce=nonce,
        action_exists=lambda _run_id, _scope, _intent: True,
    )
    driver.drive("run-x", tenant_id="t1")  # park
    out = driver.drive("run-x", resume="yes", tenant_id="t1")
    assert out.done is True
    assert calls == []  # 이미 소비 → consume_resume가 act 우회(INV-2 exactly-once)


def test_consumed_nonce_without_action_record_retries_act():
    nonce = _Nonce()
    nonce.consumed.add("appr:run-y")  # nonce는 소비됐지만 action/outbox 기록은 없음
    driver, calls = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        nonce=nonce,
        action_exists=lambda _run_id, _scope, _intent: False,
    )
    driver.drive("run-y", tenant_id="t1")  # park
    out = driver.drive("run-y", resume="yes", tenant_id="t1")
    assert out.done is True
    assert calls == ["run-y"]  # crash-window 보정: action 기록 없으면 act 재시도


def test_consumed_nonce_without_action_checker_defaults_to_retry():
    nonce = _Nonce()
    nonce.consumed.add("appr:run-z")
    driver, calls = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        nonce=nonce,
    )
    driver.drive("run-z", tenant_id="t1")
    out = driver.drive("run-z", resume="yes", tenant_id="t1")
    assert out.done is True
    assert calls == ["run-z"]


# ── 정책 드리프트 pin (deferrable ①, INV-4 sub-clause) ──


class _DriftResolver:
    """resolve 호출 순서대로 policy snapshot_hash를 바꿔 preview↔execution 드리프트를 모사."""

    def __init__(self, allowed_tools, hashes):
        self._allowed = allowed_tools
        self._hashes = iter(hashes)

    def resolve(self, run_id, scope, **claim):
        h = next(self._hashes, "H2")
        ctx = make_run_context(
            allowed_tools=self._allowed,
            run_id=run_id,
            actor_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            actor_role="agent",
            auth_type="platform_service_account",
            **claim,
        )
        return replace(ctx, policy=replace(ctx.policy, snapshot_hash=h))


def _build_drift(*, hashes):
    calls: list[str] = []
    service = CapabilityTickService(
        sensor=FakeSensor(Observation(capability="mon03", summary_ref="s:1", signals=_WRITE)),
        model_gateway=FakeModelGateway(),
        tool_policy=StaticToolPolicyGateway(),
    )

    def executor_factory(run_id, scope, intent):
        def _exec() -> str:
            calls.append(run_id)
            return f"ref:{run_id}"

        return _exec

    graph = build_capability_graph(
        service=service,
        ctx_resolver=_DriftResolver({"propose_x": "R2"}, hashes),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=executor_factory,
    )
    return GraphRunDriver(graph, initial_state={"steps": []}, seed_identity=True), calls


def test_policy_drift_between_preview_and_execution_blocks_act():
    # Every safe boundary restores the fenced context. Keep the pinned hash through
    # sense/dossier/decide/stage/gate/re-entered-gate/resume-consume and drift only
    # at the effect boundary.
    driver, calls = _build_drift(hashes=["H1", "H1", "H1", "H1", "H1", "H1", "H1", "H2"])
    driver.drive("run-d", tenant_id="t1")  # park(decide가 H1 pin)
    out = driver.drive("run-d", resume="yes", tenant_id="t1")  # act resolve→H2
    assert out.done is True
    assert out.termination_reason == "policy_drift"  # terminal(거짓 completed 아님)
    assert calls == []  # 드리프트 → executor 0


def test_no_policy_drift_executes_normally():
    # 정책 불변(H1 내내) → 드리프트 없음 → 승인 후 정상 집행 1회.
    driver, calls = _build_drift(hashes=["H1"] * 8)
    driver.drive("run-n", tenant_id="t1")
    out = driver.drive("run-n", resume="yes", tenant_id="t1")
    assert out.done is True
    assert out.termination_reason == "completed"
    assert calls == ["run-n"]  # 드리프트 없음 → 집행 1회
