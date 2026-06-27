"""RunContextResolver — ClaimedRun을 구동 가능한 RunContext로 하이드레이션 (PLAN_38 F-D-2).

`/tick` 실경로(F-D-1 CapabilityTickService)가 claim한 run_id를 받아 RunStateStore에서
durable RuntimeState를 적재하고, PolicyProviderPort로 tenant 정책 스냅샷을 조회해
identity·policy(게이트)·control(실 budget)·capability(sensor 선택)를 한 묶음(RunContext)으로
조립한다. Clean Arch: 포트(ports.py)에만 의존하며 infrastructure를 import하지 않는다 —
실 store/provider는 composition root에서 주입한다.
"""

from __future__ import annotations

from dataclasses import replace

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    PolicyProviderPort,
    PolicySnapshot,
    RunContext,
    RunStateStore,
    RuntimeControlKnobs,
    RuntimeIdentity,
    TenantScope,
    TokenBudget,
)

# 예산 게이트(SPEC §5.1)를 구동하려면 정책이 이 cap을 모두 명시해야 한다. budget.py는
# 0/None을 '무제한'으로 해석하므로 누락 cap을 0으로 채우면 게이트가 조용히 꺼진다(fail-open).
_REQUIRED_BUDGET_CAPS = (
    "max_turns",
    "step_budget",
    "max_input_tokens",
    "max_output_tokens",
    "max_cost_krw",
    "max_no_progress_turns",
    "max_repeated_tool_calls",
)


class RunContextResolver:
    """RunStateStore + PolicyProviderPort로 RunContext를 합성한다 (F-D-2)."""

    def __init__(
        self,
        *,
        run_store: RunStateStore,
        policy_provider: PolicyProviderPort,
    ) -> None:
        self._run_store = run_store
        self._policy_provider = policy_provider

    def resolve(self, run_id: str, scope: TenantScope) -> RunContext:
        """run_id(claim된 run)를 durable state + 정책으로 RunContext로 환원한다."""
        state = self._run_store.load(run_id, scope)
        policy = self._policy_provider.snapshot_for(state.identity)
        identity = self._bind_identity(state.identity, policy)
        control = self._control_from_policy(policy)
        return RunContext(
            identity=identity,
            policy=policy,
            control=control,
            capability=state.capability,
        )

    @staticmethod
    def _bind_identity(identity: RuntimeIdentity, policy: PolicySnapshot) -> RuntimeIdentity:
        """정책의 allowed_models[0]로 실행 모델을 확정한다(미지정 시 정책이 단일 출처)."""
        if not policy.allowed_models:
            return identity
        return replace(identity, model_name=policy.allowed_models[0])

    @staticmethod
    def _control_from_policy(policy: PolicySnapshot) -> RuntimeControlKnobs:
        """policy.budget_caps에서 실 budget(RuntimeControlKnobs)을 fail-closed로 파생한다.

        필수 cap이 하나라도 누락되면 .get(key, 0)으로 0(=무제한)을 채우는 대신
        InvalidValue를 raise한다 — 부분 정책이 예산 게이트를 조용히 비활성화하지 못하게 한다.
        """
        caps = policy.budget_caps
        missing = [k for k in _REQUIRED_BUDGET_CAPS if k not in caps]
        if missing:
            raise InvalidValue(
                f"PolicySnapshot.budget_caps에 필수 cap 누락: {missing} "
                "— 예산 게이트가 조용히 비활성화됨(fail-closed)"
            )
        return RuntimeControlKnobs(
            max_turns=caps["max_turns"],
            step_budget=caps["step_budget"],
            max_no_progress_turns=caps["max_no_progress_turns"],
            max_repeated_tool_calls=caps["max_repeated_tool_calls"],
            token_budget=TokenBudget(
                max_input_tokens=caps["max_input_tokens"],
                max_output_tokens=caps["max_output_tokens"],
                max_cost_krw=caps["max_cost_krw"],
            ),
        )
