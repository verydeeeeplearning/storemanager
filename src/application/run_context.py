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
    PolicySnapshot,
    RunContext,
    RunStateStore,
    RuntimeControlKnobs,
    RuntimeIdentity,
    TenantScope,
    TimeoutPolicy,
    TokenBudget,
)
from src.domain.services.approval_action_policy import parse_frozen_timeout_ms
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.capability_catalog import require_capability, require_runtime_capability

# 예산 게이트(SPEC §5.1)를 구동하려면 정책이 이 cap을 모두 명시해야 한다. 예전 도메인 함수
# `evaluate_budget`(2026-10-07 PLAN_70 에서 삭제)은 0/None을 '무제한'으로 해석했으므로, 누락 cap을
# 0으로 채우는 일은 지금도 하지 않는다(채우면 한도가 조용히 꺼질 수 있다, fail-open).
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
        staged_admission: frozenset[str] = frozenset(),
    ) -> None:
        self._run_store = run_store
        self._artifact_available = artifact_available
        # Composition supplies this only outside production (PLAN_68 dev admission).
        self._staged_admission = staged_admission

    def resolve_reference(self, run_id: str, scope: TenantScope) -> RunContext:
        """Read successful manager provenance; never issue an execution lease/admission."""
        state = self._run_store.load(run_id, scope)
        if (
            state.capability != "mgr01"
            or state.status != "completed"
            or state.termination_reason != "completed"
            or state.stop_requested_at is not None
            or state.workflow is not None
            or state.policy is None
        ):
            raise InvalidValue("manager reference requires successful completed provenance")
        return RunContext(
            identity=state.identity,
            policy=state.policy,
            control=self._control_from_policy(state.policy, state.capability, reference_only=True),
            capability=state.capability,
            run_version=state.run_version,
        )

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
        control = self._control_from_policy(
            policy, state.capability, staged_admission=self._staged_admission
        )
        return RunContext(
            identity=state.identity,
            policy=policy,
            control=control,
            capability=state.capability,
            lease_owner=lease_owner,
            run_version=run_version,
            model_call_id=model_call_id,
            # PLAN_61 Phase 4: run 생성 시점에 얼린 결속을 durable 행에서 그대로 복원한다.
            # 🔴 여기서 등록부를 다시 읽지 않는다 — identity·policy 를 live 재조회하지 않는
            #    것과 같은 이유다. 실행 중 바뀐 선언을 따라가면 사람이 승인한 것과 다른 것이
            #    집행되고, 그 사실을 **알 방법이 없다**.
            workflow=state.workflow,
        )

    @staticmethod
    def _control_from_policy(
        policy: PolicySnapshot,
        capability: str,
        *,
        reference_only: bool = False,
        staged_admission: frozenset[str] = frozenset(),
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
        # 판독 규칙 정본은 도메인이다(진단 #21) — 승인 버튼 노출·만료 청소기와 같은
        # 엄격도를 써야 강제와 노출이 갈라지지 않는다. 실패 정책만 이 계층이 정한다.
        hitl_timeout_ms = parse_frozen_timeout_ms(
            policy.approval_thresholds.get(HITL_APPROVAL_TIMEOUT_KEY)
        )
        if hitl_timeout_ms is None:
            raise InvalidValue(
                "PolicySnapshot.approval_thresholds.hitl_approval_timeout_ms is missing, "
                "not a canonical integer string, or out of bounds"
            )
        definition = (
            require_capability(capability)
            if reference_only
            else require_runtime_capability(capability, staged_admission=staged_admission)
        )
        defaults = definition.default_runtime_controls
        return RuntimeControlKnobs(
            max_turns=caps["max_turns"],
            step_budget=caps["step_budget"],
            max_no_progress_turns=caps["max_no_progress_turns"],
            max_repeated_tool_calls=caps["max_repeated_tool_calls"],
            retry_policy=defaults.retry_policy,
            concurrent_input_policy=defaults.concurrent_input_policy,
            hitl_checkpoint=defaults.hitl_checkpoint,
            max_subagents=policy.autonomy_limits.get("max_subagents", defaults.max_subagents),
            max_tool_calls=policy.autonomy_limits.get("max_tool_calls", defaults.max_tool_calls),
            max_runtime_ms=defaults.max_runtime_ms,
            max_action_risk_tier=definition.max_risk_tier,
            # 🔒 `TokenBudget` 은 **호출당 슬라이스**다(원장 주석: "per-call remaining
            #    slice"). 누적 상한(`max_output_tokens`)을 여기 그대로 넣으면 첫 호출이
            #    런 전체 예산을 예약해 **두 번째 호출이 못 들어간다**(PLAN_52 실측).
            token_budget=TokenBudget(
                max_input_tokens=caps["max_input_tokens"],
                # 🔒 **폴백이 필요하다.** 이 키는 2026-08-19 에 생겼고, `graph_runs` 에
                #    **얼어붙은 옛 스냅샷**에는 없다. `caps[...]` 로 읽으면 그런 run 을
                #    재개할 때 `KeyError` 로 죽는다 — 예전 동작(런당 1회)보다 나쁘다.
                #    없으면 누적 상한을 그대로 쓴다: 옛 스냅샷은 원래 그 상태였다.
                #    ⚠️ 이 폴백으로 떨어지는 것이 **정상인 경우는 레거시 스냅샷뿐**이다.
                #    정책 프로바이더가 항상 이 키를 낸다는 것은
                #    `test_no_self_imposed_token_caps` 가 고정한다.
                max_output_tokens=caps.get("max_output_tokens_per_call", caps["max_output_tokens"]),
                max_cost_krw=caps["max_cost_krw"],
            ),
            timeout_policy=TimeoutPolicy(hitl_approval_timeout_ms=hitl_timeout_ms),
        )
