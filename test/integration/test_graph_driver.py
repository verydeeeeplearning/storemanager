"""GraphRunDriver — 실 LangGraph StateGraph 구동 + interrupt/resume (PLAN_27 T6 · TRAJECTORY B1).

InMemorySaver 기반(프로세스 내) — DB 불요. 완결 그래프 구동·HITL interrupt→Command(resume) 재개·
/tick driver 콜러블 시그니처를 검증한다.
"""

from types import SimpleNamespace

import pytest
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.graph_driver import (
    GraphRunDriver,
    build_hitl_graph,
    build_ooda_graph,
)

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
    class _Graph:
        def get_state(self, config):
            return SimpleNamespace(
                next=("work",),
                created_at="ts",
                values={},
                interrupts=(),
                tasks=(SimpleNamespace(error=RuntimeError("boom"), interrupts=()),),
            )

        def invoke(self, payload, config):
            raise AssertionError("task errors must not be reinvoked as waiting interrupts")

    out = GraphRunDriver(_Graph()).drive("run-error")

    assert out.done is True
    assert out.event_name == "graph.failed"
    assert out.termination_reason == "failed"
