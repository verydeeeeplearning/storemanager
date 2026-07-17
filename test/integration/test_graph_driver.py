"""GraphRunDriver — 실 LangGraph StateGraph 구동 + interrupt/resume (PLAN_27 T6 · TRAJECTORY B1).

InMemorySaver 기반(프로세스 내) — DB 불요. 완결 그래프 구동·HITL interrupt→Command(resume) 재개·
/tick driver 콜러블 시그니처를 검증한다.
"""

from types import SimpleNamespace
from typing import TypedDict

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from src.application.run_context import RunContextResolver
from src.domain.interfaces.ports import RuntimeControlKnobs, RuntimeState
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.graph_driver import (
    GraphRunDriver,
    build_hitl_graph,
    build_ooda_graph,
)
from src.infrastructure.runtime.node_safety import GraphNodeExecutionError
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity, make_policy
from test.fakes import FakeTenantScope

pytestmark = pytest.mark.integration


def test_drives_ooda_to_completion():
    driver = GraphRunDriver(build_ooda_graph())
    outcome = driver.drive("run-1")
    assert outcome.done is True
    assert outcome.event_name == "graph.completed"
    assert outcome.termination_reason == "completed"


def test_callable_signature_for_tick():
    """run_tick이 호출하는 (claimed, scope)→DriveOutcome 시그니처."""
    driver = GraphRunDriver(build_ooda_graph())
    outcome = driver(ClaimedRun(run_id="run-2", run_version=1, status="created"), scope=object())
    assert outcome.done is True


def test_hitl_interrupt_then_resume():
    """HITL 그래프: interrupt에서 멈춤(미완료) → Command(resume)로 완료."""
    driver = GraphRunDriver(build_hitl_graph())
    first = driver.drive("run-3")
    assert first.done is False  # interrupt에서 일시정지
    assert first.event_name == "graph.interrupted"
    assert first.termination_reason == "waiting_approval"

    resumed = driver.drive("run-3", resume="yes")
    assert resumed.done is True  # 승인 resume 후 완료
    assert resumed.termination_reason == "completed"


def test_checkpoint_isolated_by_run_id():
    """thread_id=run_id로 체크포인트 격리 — 서로 다른 run은 독립 진행."""
    driver = GraphRunDriver(build_hitl_graph())
    assert driver.drive("run-A").done is False  # A는 gate에서 대기
    assert driver.drive("run-B").done is False  # B도 독립적으로 대기
    assert driver.drive("run-A", resume="yes").done is True  # A만 재개·완료
    assert driver.drive("run-B").done is False  # B는 여전히 대기(격리)


def test_thread_id_tenant_prefix_isolates_same_run_id():
    """동일 run_id라도 테넌트가 다르면 독립 checkpoint thread (PLAN_34 D34-8)."""
    driver = GraphRunDriver(build_hitl_graph())
    assert driver.drive("shared", tenant_id="tA").done is False  # tA 대기
    assert driver.drive("shared", tenant_id="tB").done is False  # tB 독립 대기
    assert driver.drive("shared", tenant_id="tA", resume="yes").done is True  # tA만 완료
    assert driver.drive("shared", tenant_id="tB", resume="yes").done is True  # tB 독립 완료


def test_thread_id_derivation():
    """tenant 제공 시 '{tenant}:{run_id}', 없으면 run_id 그대로(하위호환)."""
    assert GraphRunDriver._thread_id("r1", "t1") == "t1:r1"
    assert GraphRunDriver._thread_id("r1", None) == "r1"


def test_call_uses_scope_tenant_id():
    """__call__(claimed, scope)가 scope.tenant_id로 thread를 격리한다."""

    class _Scope:
        tenant_id = "tenant-X"

    driver = GraphRunDriver(build_hitl_graph())
    claimed = ClaimedRun(run_id="r", run_version=1, status="created")
    assert driver(claimed, _Scope()).done is False  # 테넌트 prefix thread에서 interrupt
    # scope에 tenant_id 없으면(object) run_id 그대로 — 하위호환
    assert driver(ClaimedRun(run_id="r2", run_version=1, status="created"), object()).done is False


def test_drive_waits_without_decision_does_not_reinvoke():
    """interrupt 대기 중 결정 없으면 재invoke 없이 대기 유지(graph.waiting)."""
    driver = GraphRunDriver(build_hitl_graph())
    assert driver.drive("run-w").done is False  # 1차 interrupt
    out = driver.drive("run-w")  # 결정 없이 재구동
    assert out.done is False
    assert out.event_name == "graph.waiting"  # 재invoke 안 함(durable interrupt 보존)


def test_paused_old_graph_version_is_rejected_before_new_graph_state_lookup():
    """A removed interrupt node must not make an old paused run look completed."""

    class _State(TypedDict, total=False):
        completed: bool

    saver = InMemorySaver()
    config = {"configurable": {"thread_id": "tenant-1:run-old"}}

    def old_approval(_state: _State):
        interrupt({"ask": "approve?"})
        return {"completed": True}

    old_graph = (
        StateGraph(_State)
        .add_node("old_approval", old_approval)
        .add_edge(START, "old_approval")
        .add_edge("old_approval", END)
        .compile(checkpointer=saver)
    )
    old_graph.invoke({}, config)

    calls = {"model": 0, "tool": 0}

    def current_node(_state: _State):
        calls["model"] += 1
        calls["tool"] += 1
        return {"completed": True}

    current_graph = (
        StateGraph(_State)
        .add_node("current_node", current_node)
        .add_edge(START, "current_node")
        .add_edge("current_node", END)
        .compile(checkpointer=saver)
    )
    # LangGraph cannot map the old pending node into the new graph and exposes a
    # completed-looking snapshot. Runtime artifact authority must run first.
    stale = current_graph.get_state(config)
    assert stale.created_at is not None
    assert stale.next == ()

    old_digest = "sha256:" + ("1" * 64)
    image_digest = "sha256:" + ("2" * 64)
    frozen = RuntimeState(
        run_id="run-old",
        run_version=7,
        status="running",
        identity=make_identity(
            tenant_id="tenant-1",
            run_id="run-old",
            graph_version="g1",
            executable_digest=old_digest,
        ),
        control=RuntimeControlKnobs(),
        policy=make_policy(tenant_id="tenant-1"),
        capability="mon03",
    )

    class _FrozenStore:
        def load(self, run_id, scope):
            assert run_id == "run-old"
            assert scope.tenant_id == "tenant-1"
            return frozen

    checked = []
    resolver = RunContextResolver(
        run_store=_FrozenStore(),
        artifact_available=lambda capability, identity: (
            checked.append(
                (capability, identity.graph_version, identity.executable_digest)
            )
            or identity.executable_digest == image_digest
        ),
    )
    state_reads = 0

    class _ObservedGraph:
        def get_state(self, graph_config):
            nonlocal state_reads
            state_reads += 1
            return current_graph.get_state(graph_config)

        def invoke(self, payload, graph_config, **kwargs):
            return current_graph.invoke(payload, graph_config, **kwargs)

    def preflight(run_id, tenant_id, lease_owner, run_version):
        resolver.resolve(
            run_id,
            FakeTenantScope(tenant_id),
            lease_owner=lease_owner,
            run_version=run_version,
        )

    outcome = GraphRunDriver(
        _ObservedGraph(), runtime_preflight=preflight
    ).drive(
        "run-old",
        tenant_id="tenant-1",
        lease_owner="worker-1",
        run_version=7,
    )

    assert outcome.done is True
    assert outcome.event_name == "runtime.version_unavailable"
    assert outcome.termination_reason == "version_unavailable"
    assert outcome.payload_ref == "error:runtime-version-unavailable"
    assert state_reads == 0
    assert calls == {"model": 0, "tool": 0}
    assert checked == [("mon03", "g1", old_digest)]


def test_call_resolves_resume_decision():
    """__call__이 resume_resolver로 승인 결정을 조회해 재개한다(durable HITL seam)."""
    decisions: dict[str, str] = {}
    driver = GraphRunDriver(
        build_hitl_graph(), resume_resolver=lambda rid, scope: decisions.get(rid)
    )
    claimed = ClaimedRun(run_id="run-r", run_version=1, status="running")
    assert driver(claimed, object()).done is False  # 결정 없음 → interrupt
    decisions["run-r"] = "yes"
    assert driver(claimed, object()).done is True  # 결정 주입 → 완료


def test_pending_next_without_interrupt_is_not_treated_as_waiting():
    class _Graph:
        def __init__(self):
            self.payloads = []
            self._states = [
                SimpleNamespace(
                    next=("work",), created_at="ts", values={}, interrupts=(), tasks=()
                ),
                SimpleNamespace(
                    next=(), created_at="ts", values={"termination_reason": "completed"},
                    interrupts=(), tasks=()
                ),
            ]

        def get_state(self, config):
            return self._states.pop(0)

        def invoke(self, payload, config):
            self.payloads.append(payload)

    graph = _Graph()
    out = GraphRunDriver(graph).drive("run-pending")

    assert out.done is True
    assert out.termination_reason == "completed"
    assert graph.payloads == [None]


def test_pending_task_error_is_failed_not_waiting():
    secret = "sensitive-task-error-detail"

    class _Graph:
        def get_state(self, config):
            return SimpleNamespace(
                next=("work",),
                created_at="ts",
                values={},
                interrupts=(),
                tasks=(
                    SimpleNamespace(
                        error=GraphNodeExecutionError("durable graph node test failed"),
                        interrupts=(),
                    ),
                ),
            )

        def invoke(self, payload, config):
            raise AssertionError("task errors must not be reinvoked as waiting interrupts")

    out = GraphRunDriver(_Graph()).drive("run-error")

    assert out.done is True
    assert out.event_name == "graph.failed"
    assert out.termination_reason == "failed"
    assert out.payload_ref == "error:graph-task-failed"
    assert secret not in repr(out)


def test_pending_task_error_trace_uses_only_sanitized_ref():
    secret = "tenant-secret-in-checkpoint-error"

    class _Graph:
        def get_state(self, config):
            return SimpleNamespace(
                next=("work",),
                created_at="ts",
                values={},
                interrupts=(),
                tasks=(
                    SimpleNamespace(
                        error=GraphNodeExecutionError("durable graph node test failed"),
                        interrupts=(),
                    ),
                ),
            )

        def invoke(self, payload, config):
            raise AssertionError("task errors must not be reinvoked")

    class _Tracer:
        def __init__(self):
            self.records = []

        def record_run(self, *args, **kwargs):
            self.records.append((args, kwargs))

        def validate_terminal(self, *args):
            return None

    tracer = _Tracer()
    driver = GraphRunDriver(_Graph(), runtime_tracer=tracer)
    claimed = ClaimedRun(run_id="run-error-trace", run_version=1, status="running")

    out = driver(claimed, SimpleNamespace(tenant_id="tenant-1"))

    assert out.payload_ref == "error:graph-task-failed"
    assert any(
        args[2] == "trace.persist"
        and kwargs.get("payload_ref") == "error:graph-task-failed"
        for args, kwargs in tracer.records
    )
    assert secret not in repr(tracer.records)


def test_invoke_safe_checkpoint_failure_is_terminal_in_same_tick() -> None:
    safe = GraphNodeExecutionError("durable graph node test failed")

    class _Graph:
        def __init__(self):
            self.reads = 0
            self.invocations = 0

        def get_state(self, config):
            self.reads += 1
            if self.reads == 1:
                return SimpleNamespace(
                    next=(), created_at=None, values={}, interrupts=(), tasks=()
                )
            return SimpleNamespace(
                next=("work",),
                created_at="ts",
                values={},
                interrupts=(),
                tasks=(SimpleNamespace(error=safe, interrupts=()),),
            )

        def invoke(self, payload, config):
            self.invocations += 1
            raise safe

    graph = _Graph()
    outcome = GraphRunDriver(graph).drive("run-safe")

    assert outcome.done is True
    assert outcome.termination_reason == "failed"
    assert graph.invocations == 1


def test_same_tick_safe_failure_completes_claimed_queue_run() -> None:
    safe = GraphNodeExecutionError("durable graph node test failed")

    class _Graph:
        def __init__(self):
            self.reads = 0

        def get_state(self, config):
            self.reads += 1
            if self.reads == 1:
                return SimpleNamespace(
                    next=(), created_at=None, values={}, interrupts=(), tasks=()
                )
            return SimpleNamespace(
                next=("work",),
                created_at="ts",
                values={},
                interrupts=(),
                tasks=(SimpleNamespace(error=safe, interrupts=()),),
            )

        def invoke(self, payload, config):
            raise safe

    class _Queue:
        def __init__(self):
            self.claimed = False
            self.completed = []

        def claim_due(self, worker_id, scope, **kwargs):
            if self.claimed:
                return ()
            self.claimed = True
            return (ClaimedRun("run-safe-queue", 4, "running"),)

        def complete(self, run_id, scope, **kwargs):
            self.completed.append(run_id)
            return True

        def renew(self, *args, **kwargs):
            return True

    class _RunStore:
        def __init__(self):
            self.checkpoints = []

        def checkpoint(self, *args):
            self.checkpoints.append(args)

    class _Outbox:
        def dispatch(self, scope, dispatcher, **kwargs):
            return 0

    queue = _Queue()
    run_store = _RunStore()
    scope = object()
    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=_Outbox(),
        driver=GraphRunDriver(_Graph()),
        dispatcher=lambda ref: ref,
        scope=scope,
        worker_id="worker-a",
        limit=1,
    )

    assert report.completed == ("run-safe-queue",)
    assert queue.completed == ["run-safe-queue"]
    assert run_store.checkpoints == [
        ("run-safe-queue", "graph.failed", "error:graph-task-failed", scope)
    ]


@pytest.mark.parametrize("persisted_raw_error", [False, True])
def test_invoke_raw_or_nonpersisted_error_is_repropagated(
    persisted_raw_error: bool,
) -> None:
    raw = RuntimeError("raw driver failure")

    class _Graph:
        def __init__(self):
            self.reads = 0

        def get_state(self, config):
            self.reads += 1
            if self.reads == 1:
                return SimpleNamespace(
                    next=(), created_at=None, values={}, interrupts=(), tasks=()
                )
            tasks = (
                (SimpleNamespace(error=raw, interrupts=()),)
                if persisted_raw_error
                else ()
            )
            return SimpleNamespace(
                next=("work",), created_at="ts", values={}, interrupts=(), tasks=tasks
            )

        def invoke(self, payload, config):
            raise raw

    with pytest.raises(RuntimeError) as exc:
        GraphRunDriver(_Graph()).drive("run-raw")

    assert exc.value is raw
