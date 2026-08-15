"""StaticPolicyProvider — PolicyProviderPort Phase 1 구현 (PLAN_38 F-D-2).

identity(tenant)별 PolicySnapshot을 정적 레지스트리로 구성한다(Phase 2는 control plane backing
store로 교체). 신규 run 생성 시 한 번 조회해 full snapshot과 selected model을 영속한다.
budget_caps·provider_allowlist·allowed_models를 채워 runtime이 실 budget과 정책 게이트를 파생한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from src.domain.interfaces.ports import (
    DEFAULT_HITL_APPROVAL_TIMEOUT_MS,
    HITL_APPROVAL_TIMEOUT_KEY,
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
    PolicySnapshot,
    RuntimeIdentity,
)
from src.domain.services.delegation_policy import (
    SafetyDenyOverlay,
    compile_delegation_policy,
)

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
_DEFAULT_MODEL = "deepseek-chat"
_DEFAULT_REVIEW_MODEL = "deepseek-reasoner"
"""근거 대조 슬롯. **판정 모델과 달라야 한다** — 같은 모델이 자기 판정을 검토하면
통과율만 오른다(도너 설계서 7.1). 게이트웨이가 런타임에 동일성을 거부한다."""


class StaticPolicyProvider:
    """PolicyProviderPort 정적 구현 — tenant별 일관 스냅샷."""

    def __init__(
        self,
        *,
        provider_allowlist: tuple[str, ...] = ("deepseek",),
        budget_caps: Mapping[str, int] | None = None,
        embedding_provider: str | None = None,
        embedding_model: str | None = None,
        review_model: str | None = _DEFAULT_REVIEW_MODEL,
        hitl_approval_timeout_ms: int = DEFAULT_HITL_APPROVAL_TIMEOUT_MS,
        delegation_feature_id: str = "F06",
        revocation_epoch: int = 0,
    ) -> None:
        if (embedding_provider is None) != (embedding_model is None):
            raise ValueError("embedding provider and model must be configured together")
        if embedding_provider is not None and embedding_provider not in provider_allowlist:
            raise ValueError("embedding provider must be in provider_allowlist")
        if review_model is not None and review_model == _DEFAULT_MODEL:
            raise ValueError("review model must differ from the identity model")
        if (
            type(hitl_approval_timeout_ms) is not int
            or not MIN_HITL_APPROVAL_TIMEOUT_MS
            <= hitl_approval_timeout_ms
            <= MAX_HITL_APPROVAL_TIMEOUT_MS
        ):
            raise ValueError("hitl_approval_timeout_ms is out of bounds")
        self._provider_allowlist = tuple(provider_allowlist)
        self._budget_caps: dict[str, int] = dict(budget_caps or _DEFAULT_BUDGET_CAPS)
        self._embedding_provider = embedding_provider
        self._embedding_model = embedding_model
        self._review_model = review_model
        # 텍스트 생성과 같은 provider를 쓴다 — 다른 provider가 필요해지면 인자로 연다.
        self._review_provider = provider_allowlist[0] if review_model else None
        self._hitl_approval_timeout_ms = hitl_approval_timeout_ms
        self._delegation_feature_id = delegation_feature_id
        self._revocation_epoch = revocation_epoch

    def snapshot_for(self, identity: RuntimeIdentity) -> PolicySnapshot:
        model = identity.model_name or _DEFAULT_MODEL
        delegation = compile_delegation_policy(
            tenant_id=identity.tenant_id,
            store_id=identity.store_id,
            feature_id=self._delegation_feature_id,
            policies=(),
            platform_hard_denies=frozenset(),
            safety_overlay=SafetyDenyOverlay((), self._revocation_epoch),
            now=datetime.now(UTC),
        )
        return PolicySnapshot(
            tenant_id=identity.tenant_id,
            snapshot_hash=(
                f"static:{identity.tenant_id}:hitl-{self._hitl_approval_timeout_ms}:"
                f"{delegation.compiled_authorization_digest}"
            ),
            policy_version="static-v1",
            tool_registry_version="static-v1",
            model_policy_version="static-v1",
            tool_policy_version="static-v1",
            budget_policy_version="static-v1",
            approval_policy_version="static-v1",
            data_classification_policy_ref="static-dc",
            redaction_policy_ref="static-rd",
            trace_policy_ref="static-tp",
            delegation_policy_ref=delegation.delegation_policy_ref,
            delegation_policy_version=delegation.delegation_policy_version,
            delegation_policy_hash=delegation.delegation_policy_hash,
            compiled_authorization_digest=delegation.compiled_authorization_digest,
            revocation_epoch=delegation.revocation_epoch,
            allowed_tools={},
            allowed_models=(model, self._review_model) if self._review_model else (model,),
            approval_thresholds={HITL_APPROVAL_TIMEOUT_KEY: str(self._hitl_approval_timeout_ms)},
            provider_allowlist=self._provider_allowlist,
            embedding_provider=self._embedding_provider,
            embedding_model=self._embedding_model,
            review_provider=self._review_provider,
            review_model=self._review_model,
            budget_caps=dict(self._budget_caps),
            autonomy_limits={
                "max_tool_calls": 8,
                "max_tool_calls_per_day": 1_000,
                "max_subagents": 3,
            },
        )
