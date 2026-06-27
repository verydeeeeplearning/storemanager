"""RunContextResolver — load+policy로 RunContext 합성 (PLAN_38 F-D-2 US-18). DB 불요 단위."""
from dataclasses import replace

import pytest
from src.application.run_context import RunContextResolver
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RuntimeControlKnobs, RuntimeState
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider

from test.builders import make_identity
from test.fakes import FakeTenantScope

_TENANT = "11111111-1111-1111-1111-111111111111"


class _FakeStore:
    def __init__(self, state: RuntimeState) -> None:
        self._state = state

    def load(self, run_id: str, scope: object) -> RuntimeState:
        return replace(self._state, run_id=run_id)


def _state(capability: str) -> RuntimeState:
    return RuntimeState(
        run_id="r1", run_version=0, status="CREATED",
        identity=make_identity(tenant_id=_TENANT, model_name=None),
        control=RuntimeControlKnobs(), capability=capability,
    )


def test_resolve_composes_policy_budget_and_capability():
    resolver = RunContextResolver(
        run_store=_FakeStore(_state("mon03")), policy_provider=StaticPolicyProvider()
    )
    ctx = resolver.resolve("run-1", FakeTenantScope(_TENANT))

    assert ctx.capability == "mon03"
    assert ctx.policy.tenant_id == _TENANT  # PolicyProvider가 tenant로 조회됨
    assert ctx.control.token_budget is not None
    assert ctx.control.token_budget.max_input_tokens > 0  # 실 budget(default 0 아님)
    assert ctx.control.max_turns > 0
    assert ctx.control.max_no_progress_turns > 0
    assert ctx.control.max_repeated_tool_calls > 0
    assert ctx.identity.tenant_id == _TENANT
    assert ctx.identity.model_name  # policy.allowed_models로 합성됨


def test_resolve_fails_closed_on_missing_budget_cap():
    # 부분 정책(일부 cap 누락)은 예산 게이트를 조용히 끄므로 fail-closed(raise)여야 한다.
    partial = StaticPolicyProvider(budget_caps={"max_turns": 8})  # 나머지 4개 cap 누락
    resolver = RunContextResolver(
        run_store=_FakeStore(_state("mon03")), policy_provider=partial
    )
    with pytest.raises(InvalidValue):
        resolver.resolve("run-1", FakeTenantScope(_TENANT))
