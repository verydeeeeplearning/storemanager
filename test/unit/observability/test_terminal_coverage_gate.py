"""커버리지 판정이 실제로 도는가 (PLAN_51 Phase 6 · G4).

## 왜 지금인가

`validate_terminal` 은 **정의만 있고 호출자가 0건**이었다. 즉 `ACTIVE_TRACE_BASELINE` 이
요구를 갖고 있는데 그 요구를 확인하는 코드가 실행되지 않았다.

🔒 **Phase 5 뒤에 붙이는 이유**: 이벤트가 3종이던 시절에 붙이면 terminal path 가
`no_action` 으로 추론되고 `no_action` 의 요구가 정확히 그 3종이라 **통과한다**(false green).
그 상태를 코드로 고정하면 결함이 규약이 된다.

## 🚨 미달이 run 을 죽이면 안 된다

`validate_terminal` 은 미달 시 `TracePublishError` 를 **raise** 한다. tick 이 그것을 잡지 않으면
`tick.py:196-206` 이 lease 를 반납하고 다시 raise 하므로 **결정론적 무한 재시도**다. 즉 관측
미달 하나가 제품을 멈춘다 — SC-7 과 같은 형태다.

그래서 판정은 **경고 + 카운터**로 끝난다. 이것은 관측 게이트이고 제품 게이트가 아니다.

## 도달 불가 경로는 요구하지 않는다

`ACTIVE_TRACE_BASELINE["interrupt"]` 는 `trace.persist` 를 요구하지만 interrupt 는
`done=False` 이므로 종결 이벤트를 내지 않는다 — **구조적으로 도달 불가**다(검토 M-1).
Phase 4에서 `approval.gate` 를 채웠어도 그 사실은 바뀌지 않는다. 그래서 판정 대상은
**도달 가능한 종료**뿐이다.
"""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from src.infrastructure.observability.runtime_trace import (
    ACTIVE_TRACE_BASELINE,
    TrajectoryCoverage,
    trajectory_coverage,
)

from test.builders import make_run_context

MODEL_RUN = ACTIVE_TRACE_BASELINE["model_no_action"]


class _Trajectory:
    """`coverage_for_run` 자리 — 실제로는 DB 를 읽는다."""

    def __init__(self, names: tuple[str, ...]) -> None:
        self.names = names
        self.asked: list[tuple[str, str]] = []

    def register_baseline(self, **_v: object) -> None:
        return None

    def coverage_for_run(self, *, tenant_id: str, run_id: str, terminal_status=None):  # type: ignore[no-untyped-def]
        self.asked.append((tenant_id, run_id))
        return trajectory_coverage(
            self.names, ACTIVE_TRACE_BASELINE, terminal_status=terminal_status
        )


def test_a_complete_model_run_matches_model_no_action() -> None:
    """🔑 Phase 5a+1 이 내는 것이 이 경로의 요구와 정확히 일치한다.

    원안이 `driver.call` 을 억지로 넣은 이유(=`sync_success` 만족)가 불필요했음을 고정한다.
    """
    coverage = trajectory_coverage(MODEL_RUN, ACTIVE_TRACE_BASELINE, terminal_status="completed")

    assert coverage.terminal_path == "model_no_action"
    assert coverage.complete, f"미달: {coverage.missing}"


def test_a_tool_run_is_not_penalised_for_the_extra_span() -> None:
    """도구를 쓴 완료 run 은 여분 `tool.call` 을 갖는다 — 부분수열 매칭이라 깨지지 않는다."""
    with_tool = (*MODEL_RUN[:-1], "tool.call", "trace.persist")

    coverage = trajectory_coverage(with_tool, ACTIVE_TRACE_BASELINE, terminal_status="completed")

    assert coverage.complete, f"미달: {coverage.missing}"


def test_a_shortfall_inside_the_inferred_path_is_detected() -> None:
    """센서 자기점검 — 경로 **안쪽**의 누락은 잡힌다."""
    missing_redaction = tuple(name for name in MODEL_RUN if name != "redaction.apply")

    coverage = trajectory_coverage(
        missing_redaction, ACTIVE_TRACE_BASELINE, terminal_status="completed"
    )

    assert coverage.terminal_path == "model_no_action"
    assert not coverage.complete
    assert coverage.missing == ("redaction.apply",)


def test_the_gate_cannot_see_a_span_whose_absence_reclassifies_the_run() -> None:
    """🔒 **이 메커니즘의 한계를 사실로 고정한다.**

    경로는 **관측된 이름으로 추론**된다(`runtime_trace.py:196-237`). 그래서 `model.turn` 이
    빠지면 "model 경로에서 model.turn 이 없다" 가 아니라 **경로 자체가 `no_action` 으로 얕아진다.**
    그 결과 누락 보고가 `('agent.step',)` 이 되어 *실제로 빠진 것*을 가리키지 않는다.

    즉 이 게이트가 답하는 질문은 *"추론된 경로의 요구를 채웠는가"* 이고
    *"내야 할 span 을 다 냈는가"* 가 **아니다**. 후자를 원하면 run 이 무엇을 했는지에 대한
    독립 근거(예: 모델 호출 유무)가 필요하다 — 지금은 없다.

    이것을 적어 두는 이유: 이 차이를 모르면 초록 커버리지를 "관측 완비" 로 읽는다.
    """
    missing_model = tuple(name for name in MODEL_RUN if name != "model.turn")

    coverage = trajectory_coverage(
        missing_model, ACTIVE_TRACE_BASELINE, terminal_status="completed"
    )

    assert coverage.terminal_path == "no_action", "경로가 얕아지지 않았다면 이 한계가 사라진 것이다"
    assert coverage.missing == ("agent.step",)
    assert "model.turn" not in coverage.missing


def test_the_interrupt_path_is_structurally_unreachable() -> None:
    """🔒 도달 불가를 **사실로 고정**한다 — 판정 대상에서 빼는 근거다(M-1).

    `interrupt` 는 `trace.persist` 를 요구하지만 승인 대기는 `done=False` 라 종결 이벤트를
    내지 않는다. 이걸 요구 목록에 넣으면 대기 run 이 영구 미달로 보인다.
    """
    assert "trace.persist" in ACTIVE_TRACE_BASELINE["interrupt"]
    waiting = tuple(name for name in ACTIVE_TRACE_BASELINE["interrupt"] if name != "trace.persist")

    coverage = trajectory_coverage(
        waiting, ACTIVE_TRACE_BASELINE, terminal_status="waiting_approval"
    )

    assert coverage.terminal_path == "interrupt"
    assert not coverage.complete
    assert coverage.missing == ("trace.persist",)


def test_the_gate_warns_and_counts_but_never_raises(caplog: pytest.LogCaptureFixture) -> None:
    """🚨 미달이 run 을 죽이지 않는다 — 관측 게이트는 제품 게이트가 아니다."""
    from src.infrastructure.observability.runtime_trace import ActiveRuntimeTracer

    trajectory = _Trajectory(("agent.run", "trace.persist"))
    tracer = ActiveRuntimeTracer(
        publisher=object(),
        trajectory_store=trajectory,
        run_store=object(),
        conn_factory=lambda: None,
    )
    ctx = make_run_context(run_id="run-coverage")
    ctx = replace(ctx, identity=replace(ctx.identity, run_id="run-coverage"))

    with caplog.at_level(logging.WARNING):
        result = tracer.check_terminal_coverage(ctx, terminal_status="completed")

    assert isinstance(result, TrajectoryCoverage)
    assert not result.complete
    assert tracer.coverage_shortfalls == 1, "미달 건수를 세지 않으면 readiness 가 알 수 없다"
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "run-coverage" in messages and "agent.step" in messages, messages


def test_a_complete_run_does_not_count_as_a_shortfall() -> None:
    from src.infrastructure.observability.runtime_trace import ActiveRuntimeTracer

    tracer = ActiveRuntimeTracer(
        publisher=object(),
        trajectory_store=_Trajectory(MODEL_RUN),
        run_store=object(),
        conn_factory=lambda: None,
    )

    result = tracer.check_terminal_coverage(
        make_run_context(run_id="run-ok"), terminal_status="completed"
    )

    assert result.complete
    assert tracer.coverage_shortfalls == 0


def test_a_broken_coverage_lookup_is_contained() -> None:
    """판정 자체가 터져도 run 은 살아 있어야 한다."""
    from src.infrastructure.observability.runtime_trace import ActiveRuntimeTracer

    class _Broken(_Trajectory):
        def coverage_for_run(self, **_kw):  # type: ignore[no-untyped-def]
            raise RuntimeError("db down")

    tracer = ActiveRuntimeTracer(
        publisher=object(),
        trajectory_store=_Broken(()),
        run_store=object(),
        conn_factory=lambda: None,
    )

    assert tracer.check_terminal_coverage(make_run_context(), terminal_status="completed") is None
