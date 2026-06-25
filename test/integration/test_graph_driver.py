"""GraphRunDriver — 실 LangGraph StateGraph 구동 + interrupt/resume (PLAN_27 T6 · TRAJECTORY B1).

InMemorySaver 기반(프로세스 내) — DB 불요. 완결 그래프 구동·HITL interrupt→Command(resume) 재개·
/tick driver 콜러블 시그니처를 검증한다.
"""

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
