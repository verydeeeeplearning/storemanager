"""도너 `resolve_chat_model`을 Store OS `ModelGatewayPort` 뒤로 돌리는 접합부.

PLAN: PLAN_45 Phase 2.2 · PLAN_27 ModelGateway 계약

**왜 그대로 못 붙이나.** 도너는 `init_chat_model(model_string)`을 **직접** 호출한다
(`external/models.py`). 그 경로에는 privacy 판정도, redaction도, 토큰 예산도, 감사도 없다.
Store OS는 *모든* LLM 호출이 `ModelGatewayPort` 하나를 지나야 한다 —
"모든 LLM/Vision 호출의 단일 경계: privacy, routing, budget, trace/eval".

도너의 접합점이 **단 하나**(`resolve_chat_model`)라는 게 다행이다. 그 자리에 이 팩토리를
꽂으면 도너 코드는 그대로 두고 모든 모델콜이 게이트웨이를 지난다.

**🚨 `token_budget` 미바인딩은 fail-closed**. 도메인 `evaluate_budget`은 예산 미설정을
"무제한"으로 읽는다. 삭제된 `capability_tick`이 그 앞에서 fail-closed 하던 전제를
여기서 되살린다 — 없으면 예산 없는 run이 무제한 지출로 통과한다.

**🔍 `PrivacyDecision`은 반드시 실어야 한다.** 실 `StaticModelGateway`는 이것이 없으면
`"PrivacyDecision missing; provider call blocked"`로 **전 호출을 차단**한다(2026-08-14 실측).
fake gateway만 통과하는 접합은 접합이 아니다 — 실 게이트웨이에 붙여 확인했다.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ModelRequest, PrivacyDecision, RunContext
from src.domain.value_objects.model import ModelPurpose


@dataclass(frozen=True)
class GatewayBoundModelFactory:
    """`ModelFactory` 자리 — 문자열을 받아 **게이트웨이 경유** 호출자를 돌려준다.

    도너 `resolve_chat_model: Callable[[str], BaseChatModel]`을 대체한다.
    LangChain `BaseChatModel`을 상속하지 않고 **최소 호출 표면**만 제공한다 —
    도너가 쓰는 것은 결국 "프롬프트를 주면 텍스트가 온다"이고, 상속은 게이트웨이가
    보장해야 할 것을 프레임워크 훅으로 흘릴 위험만 만든다.
    """

    ctx: RunContext
    gateway: Any
    purpose: ModelPurpose = "store_monitor"
    data_class: str = "internal"

    def __post_init__(self) -> None:
        # 🚨 예산이 없으면 만들지 않는다 — 생성 시점에 막아야 호출 시점에 새지 않는다.
        if self.ctx.control.token_budget is None:
            raise InvalidValue(
                "model factory requires a bound token_budget — "
                "예산 미설정 run은 모델을 호출할 수 없다(무제한 지출 차단)"
            )

    def __call__(self, model_string: str) -> GatewayBoundModel:
        if not isinstance(model_string, str) or not model_string.strip():
            raise InvalidValue("model_string must be a non-empty string")
        return GatewayBoundModel(factory=self, model_string=model_string)


@dataclass(frozen=True)
class GatewayBoundModel:
    """한 모델 슬롯 — 호출은 전부 `ModelGatewayPort.complete`로 간다."""

    factory: GatewayBoundModelFactory
    model_string: str

    def invoke(self, prompt: Any) -> Any:
        """도너 호출 표면. 게이트웨이 `ModelResult`를 그대로 돌려준다.

        텍스트만 꺼내 반환하지 않는다 — `decision`(BLOCK/REDACT 등)과 usage를 버리면
        호출자가 차단을 성공으로 오해한다.
        """
        ctx = self.factory.ctx
        budget = ctx.control.token_budget
        assert budget is not None  # __post_init__이 보장
        request_id = str(uuid.uuid4())
        privacy = PrivacyDecision(
            decision_id=f"pd:{request_id}",
            request_id=request_id,
            purpose=self.factory.purpose,
            data_class=self.factory.data_class,  # type: ignore[arg-type]
            allowed_provider_transfer=True,
            redaction_profile=_REDACTION_PROFILE,
            trace_policy="redacted_trace",
            legal_basis="legitimate_interest",
            consent_refs=(),
            policy_version=ctx.policy.policy_version,
            data_classification_row_id=_DATA_CLASS_ROW[self.factory.data_class],
            data_classification_policy_ref=ctx.policy.data_classification_policy_ref,
        )
        request = ModelRequest(
            request_id=request_id,
            identity=ctx.identity,
            purpose=self.factory.purpose,
            data_class=self.factory.data_class,  # type: ignore[arg-type]
            pii_categories=(),
            consent_refs=(),
            legal_basis="legitimate_interest",
            redaction_profile=_REDACTION_PROFILE,
            trace_policy="redacted_trace",
            eval_sampling_policy="default",
            retention_class="short",
            provider_allowlist=ctx.policy.provider_allowlist,
            model_policy_version=ctx.identity.model_policy_version,
            prompt_ref=f"agent-prompt:{self.model_string}",
            privacy_decision=privacy,
            raw_payload=_payload(prompt),
        )
        return self.factory.gateway.complete(request, ctx.policy, budget)


_REDACTION_PROFILE = "default"
"""privacy 판정과 요청이 **같은 값**을 써야 한다 — 게이트웨이가 전 필드를 대조한다."""

_DATA_CLASS_ROW = {
    "public": "DCM-000",
    "internal": "DCM-001",
    "confidential": "DCM-005",
    "restricted": "DCM-006",
}


def _payload(prompt: Any) -> dict[str, Any]:
    if isinstance(prompt, str):
        return {"prompt": prompt}
    if isinstance(prompt, dict):
        return dict(prompt)
    return {"prompt": str(prompt)}
