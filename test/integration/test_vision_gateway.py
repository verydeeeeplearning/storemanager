"""Vision gateway contract.

PLAN: PLAN_02 Phase 2 · PLAN_27 ModelGateway
GREEN: Vision 호출은 ModelGatewayPort를 경유하고(provider 직접 호출 0) 결과에
model_name·prompt_version·token_cost·trace_id 메타를 남긴다.
"""

import json

import pytest
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelRequest,
    ModelResult,
    PolicySnapshot,
    TokenBudget,
)
from src.infrastructure.drivers.vision import VisionDriver
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_identity, make_model_usage, make_policy
from test.fakes import InMemoryPhotoStorage, PassthroughImageSanitizer

pytestmark = [pytest.mark.integration]


def test_vision_call_goes_through_model_gateway_with_versions_and_cost():
    provider_calls: list = []

    def provider(payload: dict) -> str:
        provider_calls.append(payload)
        return (
            json.dumps({"status": "pass", "confidence": 0.9}),
            make_model_usage(model_name="claude-vision"),
        )

    gateway = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude-vision",
        vision_capable=True,  # 이 fake 는 사진을 본다
    )
    driver = VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=gateway,
        policy=make_policy(allowed_models=("claude-vision",)),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
    )
    identity = make_identity(trace_id="trace-xyz", model_name="claude-vision")

    judgment = driver.evaluate(
        identity=identity,
        checklist=["청소"],
        photo_ref="p.jpg",
        data_class="public",
    )

    # gateway를 경유했는지 — gateway audit + provider는 gateway 통해 1회만.
    assert len(gateway.audit) >= 1
    assert len(provider_calls) == 1
    # 버전/비용/trace 메타 기록.
    assert judgment.model_name == "claude-vision"
    assert judgment.prompt_version == "vision:checklist:v1"
    assert judgment.trace_id == "trace-xyz"
    assert isinstance(judgment.token_cost_krw, int)


class _BlockingGateway:
    """privacy 등으로 BLOCK을 반환하는 gateway — VisionDriver의 BLOCK→invalid 처리 검증용."""

    def classify(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return ModelResult(
            request_id=request.request_id,
            decision=ModelDecision.BLOCK,
            output_ref=None,
            reason="privacy blocked",
        )

    def complete(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:  # pragma: no cover - VisionDriver는 classify만 사용
        return self.classify(request, policy, budget)


def test_vision_blocked_by_gateway_returns_invalid_without_provider_call():
    driver = VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=_BlockingGateway(),
        policy=make_policy(),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
    )
    judgment = driver.evaluate(identity=make_identity(), checklist=["x"], photo_ref="p.jpg")
    assert judgment.status == "invalid"  # BLOCK → invalid(사람 검토)
    assert judgment.reason == "privacy blocked"
