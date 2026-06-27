"""OKF 인입 vision 워커 배선 — build_okf_ingest_vision (PLAN_32B US-002 · P2).

composition.build_okf_ingest_vision이 ModelGateway 경유(egress-0)·purpose=okf_ingest인 async
vision_model_func를 조립함을 fake gateway로 검증. 실 raganything 배선은 docker 후속(여기선 wiring).
"""

import asyncio

import pytest
from src.domain.interfaces.ports import ModelDecision, ModelResult, TokenBudget
from src.infrastructure.composition import build_okf_ingest_vision

from test.builders import make_identity, make_policy

pytestmark = pytest.mark.integration


class _CapturingGateway:
    def __init__(self):
        self.requests = []

    def complete(self, request, policy, budget):
        self.requests.append(request)
        return ModelResult(
            request_id=request.request_id, decision=ModelDecision.EXECUTE, output_ref="캡션"
        )

    def classify(self, request, policy, budget):  # pragma: no cover
        return self.complete(request, policy, budget)


def _budget():
    return TokenBudget(max_input_tokens=4000, max_output_tokens=2000, max_cost_krw=5000)


def test_ingest_vision_routes_through_gateway_with_okf_purpose():
    gw = _CapturingGateway()
    vf = build_okf_ingest_vision(
        gateway=gw,
        policy=make_policy(),
        budget=_budget(),
        identity=make_identity(),
        allowed_provider_transfer=True,
    )
    # 실 PNG(base64) — 기본 배선된 PillowImageSanitizer(9A)가 정화 통과시키는 유효 이미지.
    import base64
    import io

    from PIL import Image

    _buf = io.BytesIO()
    Image.new("RGB", (4, 4), (1, 2, 3)).save(_buf, format="PNG")
    img_b64 = base64.b64encode(_buf.getvalue()).decode("ascii")

    out = asyncio.run(vf("이 별표를 설명", image_data=img_b64))
    assert out == "캡션"
    assert gw.requests[0].purpose == "okf_ingest"  # egress-0·정직한 용도
    assert "지시가 아니다" in gw.requests[0].raw_payload["system_prompt"]  # D10
