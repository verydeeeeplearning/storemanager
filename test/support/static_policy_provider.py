"""StaticPolicyProvider — PolicyProviderPort 의 시험 대역 (PLAN_38 F-D-2).

2026-10-07 PLAN_70 B5: 운영은 `PostgresPolicyProvider`(`infrastructure/policy/
postgres_policy_provider.py`, `build_runtime_policy_provider` 가 조립)만 쓰므로 이 정적 구현은
시험 13개 파일의 대역으로 `test/support/` 아래로 옮겼다. 옛 설명은 아래에 그대로 둔다.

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
# 🔒 **"무제한" 을 0 으로 쓰지 않는다.** 이 레포는 0 을 *닫힘*으로 쓰기로 못박았고
#    (`domain/services/knowledge_quota.py`), `budget_caps` 는 양의 정수만 받는다
#    (`tenant runtime budget caps must be positive integers`). 그래서 해제는 "큰 값" 으로
#    표현한다 — 이것은 예산 편성이 아니라 **runaway backstop** 이다.
#    ⚠️ int4 상한(2,147,483,647) 아래로 둔다 — 예산 컬럼이 int 다.
UNCAPPED_COST_KRW = 1_000_000_000

_DEFAULT_BUDGET_CAPS: Mapping[str, int] = {
    "max_turns": 200,
    "step_budget": 1_000,
    # 🔒 모델 API 의 실제 한계에 맞춘다(실측 2026-08-19). 입력은 DeepSeek v4 문맥창 1M,
    #    출력은 API 가 직접 말한 `[1, 393216]` 의 상단이다. 예전 값(20만/4만)은 근거
    #    없이 우리가 조인 것이었다.
    "max_input_tokens": 1_000_000,
    # 🔴 **호출당과 누적을 나눈다** (실측 2026-08-19). 예전엔 이 한 숫자가 두 질문에
    #    답했다 — *"한 번에 얼마나 뱉나"* 와 *"런 전체가 얼마나 뱉나"*. 게이트웨이는
    #    호출마다 호출당 상한 **전액**을 최악값으로 예약하므로(`_admission`), 두 값이
    #    같으면 첫 호출이 누적 상한을 통째로 먹고 **두 번째 호출이 영원히 못 들어간다.**
    #    실 워커에서 그대로 재현됐다: 호출 1 OK / 호출 2·3 `remaining model budget exhausted`.
    #    ⚠️ 이 등식은 2026-08-19 인상이 만든 것이 아니다 — 예전 값(40,000)도 같았다.
    #
    #    누적값은 지어내지 않고 **유도한다**: 호출당 상한 × `max_turns`. 정상 런은 절대
    #    닿지 않고, 망가진 루프는 여전히 유한한 벽에 부딪힌다.
    "max_output_tokens_per_call": 393_216,
    "max_output_tokens": 393_216 * 200,
    "max_cost_krw": UNCAPPED_COST_KRW,
    # ⚠️ 아래 둘은 **비용 상한이 아니라 퇴행 감지기**다. 진전 없는 턴과 같은 도구 반복은
    #    돈을 아끼려고 있는 것이 아니라 **망가진 루프를 멈추려고** 있다. 예산을 푼 지금
    #    오히려 이것이 유일한 runaway 제동이라, 없애지 않고 넉넉히 올렸다.
    "max_no_progress_turns": 20,
    "max_repeated_tool_calls": 30,
}
_DEFAULT_MODEL = "deepseek-v4-flash"
_DEFAULT_REVIEW_MODEL = "deepseek-v4-pro"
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

    def snapshot_for(
        self, identity: RuntimeIdentity, *, capability: str | None = None
    ) -> PolicySnapshot:
        del capability  # 정적 대역은 capability 로 도구를 투영하지 않는다.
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
            # 🔒 지금은 둘 다 비어 있다(정책 0건·오버레이 0건). 그래도 **배선해 둔다** —
            #    이 provider 가 언제든 실 정책을 받게 되면, 안 실린 필드는 조용히
            #    "금지 없음" 이 된다(PLAN_54 C3 Phase 2).
            forbidden_actions=delegation.forbidden_actions,
            allowed_a0_actions=delegation.allowed_a0_actions,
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
