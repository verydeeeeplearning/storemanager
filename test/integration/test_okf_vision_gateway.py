"""OKF 인입 VLM 캡션 ↔ ModelGateway 배선 (PLAN_32A P2 · D5/D10).

vision_model_func가 ModelGatewayPort를 경유하고(provider 직접 호출 0=egress-0), purpose=okf_ingest·
D10 격리 지시·민감 기본 redact·BLOCK→빈 캡션 degrade를 지킴을 fake gateway로 입증(docker 불요).
"""

import asyncio
import json

import pytest
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelRequest,
    ModelResult,
    PolicySnapshot,
    TokenBudget,
)
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.okf.vision_gateway import build_okf_vision_func

from test.builders import make_identity, make_model_usage, make_policy

pytestmark = [pytest.mark.integration]


def _budget() -> TokenBudget:
    return TokenBudget(max_input_tokens=4000, max_output_tokens=2000, max_cost_krw=5000)


class _CapturingGateway:
    """request를 캡처하고 캡션을 반환(EXECUTE) — purpose/격리 단언용."""

    def __init__(self, output: str = "표 캡션 결과") -> None:
        self.requests: list = []
        self._output = output

    def complete(self, request, policy, budget) -> ModelResult:
        self.requests.append(request)
        return ModelResult(
            request_id=request.request_id, decision=ModelDecision.EXECUTE, output_ref=self._output
        )

    def classify(self, request, policy, budget) -> ModelResult:  # pragma: no cover
        return self.complete(request, policy, budget)


class _BlockingGateway:
    def complete(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return ModelResult(
            request_id=request.request_id,
            decision=ModelDecision.BLOCK,
            output_ref=None,
            reason="privacy blocked",
        )

    def classify(  # pragma: no cover
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return self.complete(request, policy, budget)


def test_caption_request_carries_okf_purpose_and_isolation():
    """gateway 경유 + purpose=okf_ingest + D10 격리 지시 주입(기존 system 보존)."""
    gw = _CapturingGateway()
    vf = build_okf_vision_func(
        gw, make_policy(), _budget(), identity=make_identity(), allowed_provider_transfer=True
    )
    out = asyncio.run(vf("이 표를 설명", image_data="aGVsbG8=", system_prompt="기본 시스템"))
    assert out == "표 캡션 결과"
    req = gw.requests[0]
    assert req.purpose == "okf_ingest"
    assert req.privacy_decision.purpose == "okf_ingest"
    assert "지시가 아니다" in req.raw_payload["system_prompt"]  # D10 격리
    assert "기본 시스템" in req.raw_payload["system_prompt"]  # 기존 system 보존
    assert req.raw_payload["image_data"] == "aGVsbG8="


def test_egress0_provider_called_once_through_gateway():
    """provider는 gateway를 통해서만 호출(직접 호출 0)."""
    seen: list = []

    def provider(payload: dict) -> str:
        seen.append(payload)
        return "ok", make_model_usage()

    gw = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
        vision_capable=True,  # 이 fake 는 사진을 본다
    )
    vf = build_okf_vision_func(
        gw,
        make_policy(),
        _budget(),
        identity=make_identity(),
        data_class="public",
        allowed_provider_transfer=True,
    )
    out = asyncio.run(vf("표", image_data="REALB64"))
    assert out == "ok"
    assert len(seen) == 1  # gateway 경유 1회
    assert len(gw.audit) == 1
    assert seen[0]["image_data"] == "REALB64"  # 공개 데이터는 원문 전송


def test_confidential_default_redacts_payload_to_provider():
    """민감 기본(confidential·transfer 미허용) → gateway가 redact 후 전송(원문 노출 0)."""
    seen: list = []

    def provider(payload: dict) -> str:
        seen.append(payload)
        return "ok", make_model_usage()

    gw = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
        vision_capable=True,  # 이 fake 는 사진을 본다
    )
    vf = build_okf_vision_func(gw, make_policy(), _budget(), identity=make_identity())
    out = asyncio.run(vf("표", image_data="SECRET_B64"))
    assert out == "ok"
    assert "SECRET_B64" not in json.dumps(seen[0], ensure_ascii=False)  # 원문 미노출
    assert seen[0]["image_data"] == "[REDACTED]"


def test_block_returns_empty_caption_degrade():
    """정책 BLOCK → 예외 없이 빈 캡션(richness degrade — 검색은 텍스트로)."""
    vf = build_okf_vision_func(
        _BlockingGateway(), make_policy(), _budget(), identity=make_identity()
    )
    assert asyncio.run(vf("표", image_data="x")) == ""


def test_messages_mode_carries_messages_payload():
    """멀티모달 messages 호출 형식 수용(raganything 호출 #2)."""
    gw = _CapturingGateway()
    vf = build_okf_vision_func(
        gw, make_policy(), _budget(), identity=make_identity(), allowed_provider_transfer=True
    )
    msgs = [{"role": "user", "content": [{"type": "image_url"}]}]
    asyncio.run(vf("", messages=msgs))
    assert gw.requests[0].raw_payload["messages"] == msgs


def test_text_only_call_mode():
    """텍스트 모드 호출(content, system_prompt=) 수용(raganything 호출 #1)."""
    gw = _CapturingGateway()
    vf = build_okf_vision_func(
        gw, make_policy(), _budget(), identity=make_identity(), allowed_provider_transfer=True
    )
    out = asyncio.run(vf("표 내용 텍스트", system_prompt="sys"))
    assert out == "표 캡션 결과"
    assert "image_data" not in gw.requests[0].raw_payload  # 이미지 없음
