"""운영 조립이 실행 확인을 그래프에 실제로 싣는다. PLAN_70 Phase 4 (4.4, 4.9).

`test/integration/agents/test_run_authority_middleware.py` 는 middleware 클래스를 직접 조립해
잰다. 이 파일은 그 클래스가 **운영 조립에 연결됐는지**를 잰다. 클래스가 있어도 driver 가
그래프에 싣지 않으면 중지는 여전히 그래프가 끝난 뒤에만 반영된다.

확인 질의는 driver 가 이미 받는 `resolve_context`(`RunContextResolver.resolve`)를 다시 부르는
것이다. 새 필수 인자를 만들지 않으므로 이 함수를 조립하는 시험 18곳이 그대로 유지된다.

시나리오: 모델이 첫 응답에서 `retrieve_criteria` 도구를 부르고, 그 뒤 최종 문장을 낸다.
모델이 한 번이라도 불린 뒤의 `resolve_context` 호출은 중지 요청을 던진다. 몇 번째 호출에서
던지는지는 단언하지 않는다(확인 위치가 바뀌어도 이 시험이 깨지지 않게 한다).
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable

from test.support.tick_driver_kit import (
    Scope,
    ScriptedGateway,
    build_driver,
    claimed_run,
    make_ctx,
)

pytestmark = pytest.mark.security


class _CountingResolver:
    """`RunContextResolver.resolve` 자리. 모델이 불린 뒤의 호출부터 `error` 를 던진다."""

    def __init__(self, gateway: ScriptedGateway, error: Exception | None = None) -> None:
        self.ctx = make_ctx()
        self.calls = 0
        self._gateway = gateway
        self._error = error

    def __call__(self, run_id: str, scope: Any, **kw: Any) -> Any:
        self.calls += 1
        if self._error is not None and self._gateway.calls:
            raise self._error
        return self.ctx


def _gateway() -> ScriptedGateway:
    return ScriptedGateway(tool_call_script=(("retrieve_criteria", {"store_id": "ignored"}),))


def test_a_stop_requested_after_the_first_model_call_stops_the_graph() -> None:
    gateway = _gateway()
    resolver = _CountingResolver(gateway, RunStopRequested("run has a durable stop request"))
    driver = build_driver(resolve_context=resolver, gateway=gateway)

    with pytest.raises(RunStopRequested):
        driver(claimed_run(), Scope())

    assert len(gateway.calls) == 1, "중지 요청 뒤에 모델이 다시 호출됐다"
    assert resolver.calls >= 2, "driver 시작 뒤에 실행 확인이 다시 일어나지 않았다"


def test_a_changed_run_version_after_the_first_model_call_stops_the_graph() -> None:
    gateway = _gateway()
    resolver = _CountingResolver(gateway, VersionUnavailable("stale run claim for run"))
    driver = build_driver(resolve_context=resolver, gateway=gateway)

    with pytest.raises(VersionUnavailable):
        driver(claimed_run(), Scope())

    assert len(gateway.calls) == 1


def test_without_a_stop_request_the_same_script_completes() -> None:
    """대조군: 확인이 통과하면 모델이 두 번 불리고 정상 종료한다."""
    gateway = _gateway()
    driver = build_driver(resolve_context=_CountingResolver(gateway), gateway=gateway)

    outcome = driver(claimed_run(), Scope())

    assert outcome.done is True
    assert outcome.termination_reason == "completed"
    assert len(gateway.calls) == 2


def test_the_driver_rechecks_run_authority_while_the_graph_runs() -> None:
    """통과하는 경우에도 driver 시작 뒤에 확인이 더 일어난다(모델 호출 전, 도구 호출 전)."""
    gateway = _gateway()
    resolver = _CountingResolver(gateway)

    build_driver(resolve_context=resolver, gateway=gateway)(claimed_run(), Scope())

    assert resolver.calls >= 3, f"실행 확인이 {resolver.calls}번뿐이다"
