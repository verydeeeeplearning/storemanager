"""StaticPolicyProvider — PolicyProviderPort Phase 1 구현 (PLAN_38 F-D-2).

identity(tenant)별 PolicySnapshot을 정적 레지스트리로 구성한다(Phase 2는 control plane backing
store로 교체). budget_caps·provider_allowlist·allowed_models를 채워 RunContextResolver가 실
budget(RuntimeControlKnobs)과 정책 게이트를 파생할 수 있게 한다. composition root에서 주입한다.
"""

from __future__ import annotations

from collections.abc import Mapping

from src.domain.interfaces.ports import PolicySnapshot, RuntimeIdentity

# Phase 1 잠정 budget(PLAN_00 C4 cost 게이트 확정 전). runaway 방지 상한 — 운영 중 조정.
_DEFAULT_BUDGET_CAPS: Mapping[str, int] = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 200_000,
    "max_output_tokens": 40_000,
    "max_cost_krw": 5_000,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}
_DEFAULT_MODEL = "gpt-4o-mini"


class StaticPolicyProvider:
    """PolicyProviderPort 정적 구현 — tenant별 일관 스냅샷."""

    def __init__(
        self,
        *,
        provider_allowlist: tuple[str, ...] = ("openai",),
        budget_caps: Mapping[str, int] | None = None,
    ) -> None:
        self._provider_allowlist = tuple(provider_allowlist)
        self._budget_caps: dict[str, int] = dict(budget_caps or _DEFAULT_BUDGET_CAPS)

    def snapshot_for(self, identity: RuntimeIdentity) -> PolicySnapshot:
        model = identity.model_name or _DEFAULT_MODEL
        return PolicySnapshot(
            tenant_id=identity.tenant_id,
            snapshot_hash=f"static:{identity.tenant_id}",
            policy_version="static-v1",
            tool_registry_version="static-v1",
            model_policy_version="static-v1",
            tool_policy_version="static-v1",
            budget_policy_version="static-v1",
            approval_policy_version="static-v1",
            data_classification_policy_ref="static-dc",
            redaction_policy_ref="static-rd",
            trace_policy_ref="static-tp",
            allowed_tools={},
            allowed_models=(model,),
            provider_allowlist=self._provider_allowlist,
            budget_caps=dict(self._budget_caps),
        )
