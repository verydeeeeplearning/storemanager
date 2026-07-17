"""RunContextResolver — ClaimedRun을 구동 가능한 RunContext로 하이드레이션 (PLAN_38 F-D-2).

`/tick` 실경로(F-D-1 CapabilityTickService)가 claim한 run_id를 받아 RunStateStore에서
run 생성 시 고정한 RuntimeIdentity와 full PolicySnapshot을 함께 복원한다. 기존 run의 load/resume은
live policy를 재조회하지 않는다. snapshot이 없는 legacy row는 version_unavailable로 fail-closed한다.
"""

from __future__ import annotations

from collections.abc import Callable

from src.domain.errors import InvalidValue, RunStopRequested
from src.domain.interfaces.ports import (
    HITL_APPROVAL_TIMEOUT_KEY,
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
    PolicySnapshot,
    RunContext,
    RunStateStore,
    RuntimeControlKnobs,
    RuntimeIdentity,
    TenantScope,
    TimeoutPolicy,
    TokenBudget,
)
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.capability_catalog import require_agent_run_capability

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
    """RunStateStore의 frozen identity/policy로 RunContext를 복원한다 (F-D-2)."""

    def __init__(
        self,
        *,
        run_store: RunStateStore,
        artifact_available: Callable[[str, RuntimeIdentity], bool] | None = None,
    ) -> None:
        self._run_store = run_store
        self._artifact_available = artifact_available

    def resolve(
        self,
        run_id: str,
        scope: TenantScope,
        *,
        lease_owner: str | None = None,
        run_version: int | None = None,
        model_call_id: str | None = None,
    ) -> RunContext:
        """run_id(claim된 run)를 durable frozen state로 RunContext로 환원한다."""
        state = self._run_store.load(run_id, scope)
        if state.stop_requested_at is not None and state.stop_consumed_at is None:
            raise RunStopRequested(f"run {run_id} has a durable stop request")
        if run_version is not None and (
            type(run_version) is not int or state.run_version != run_version
        ):
            raise VersionUnavailable(
                f"stale run claim for {run_id}: expected version {run_version}, "
                f"found {state.run_version}"
            )
        if self._artifact_available is not None and not self._artifact_available(
            state.capability, state.identity
        ):
            raise VersionUnavailable(
                f"run {run_id} references an artifact absent from this deployment"
            )
        policy = state.policy
        if policy is None:
            raise VersionUnavailable(f"run {run_id} has no frozen PolicySnapshot")
        control = self._control_from_policy(policy, state.capability)
        return RunContext(
            identity=state.identity,
            policy=policy,
            control=control,
            capability=state.capability,
            lease_owner=lease_owner,
            run_version=run_version,
            model_call_id=model_call_id,
        )

    @staticmethod
    def _control_from_policy(
        policy: PolicySnapshot, capability: str
    ) -> RuntimeControlKnobs:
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
        raw_timeout = policy.approval_thresholds.get(HITL_APPROVAL_TIMEOUT_KEY)
        try:
            hitl_timeout_ms = int(raw_timeout or "")
        except (TypeError, ValueError) as exc:
            raise InvalidValue(
                "PolicySnapshot.approval_thresholds.hitl_approval_timeout_ms must be an integer"
            ) from exc
        if (
            str(hitl_timeout_ms) != raw_timeout
            or not MIN_HITL_APPROVAL_TIMEOUT_MS
            <= hitl_timeout_ms
            <= MAX_HITL_APPROVAL_TIMEOUT_MS
        ):
            raise InvalidValue(
                "PolicySnapshot.approval_thresholds.hitl_approval_timeout_ms is out of bounds"
            )
        definition = require_agent_run_capability(capability)
        defaults = definition.default_runtime_controls
        return RuntimeControlKnobs(
            max_turns=caps["max_turns"],
            step_budget=caps["step_budget"],
            max_no_progress_turns=caps["max_no_progress_turns"],
            max_repeated_tool_calls=caps["max_repeated_tool_calls"],
            retry_policy=defaults.retry_policy,
            concurrent_input_policy=defaults.concurrent_input_policy,
            hitl_checkpoint=defaults.hitl_checkpoint,
            max_subagents=policy.autonomy_limits.get(
                "max_subagents", defaults.max_subagents
            ),
            max_tool_calls=policy.autonomy_limits.get(
                "max_tool_calls", defaults.max_tool_calls
            ),
            max_runtime_ms=defaults.max_runtime_ms,
            max_action_risk_tier=definition.max_risk_tier,
            token_budget=TokenBudget(
                max_input_tokens=caps["max_input_tokens"],
                max_output_tokens=caps["max_output_tokens"],
                max_cost_krw=caps["max_cost_krw"],
            ),
            timeout_policy=TimeoutPolicy(hitl_approval_timeout_ms=hitl_timeout_ms),
        )
