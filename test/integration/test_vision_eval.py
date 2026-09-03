"""Vision evaluation driver contract.

PLAN: PLAN_02 Phase 2 · PLAN_03 EXE-01
GREEN: 사진+체크리스트 → status/confidence. 흐림/누락/낮은 confidence는 invalid로 강등.
ModelGatewayPort 경유(provider 직접 호출 0).
"""

import json

import pytest
from src.domain.interfaces.ports import TokenBudget
from src.infrastructure.drivers.vision import VisionDriver
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_identity, make_model_usage, make_policy
from test.fakes import InMemoryPhotoStorage, PassthroughImageSanitizer

pytestmark = [pytest.mark.integration]

_RESPONSES = {
    "good.jpg": {"status": "pass", "confidence": 0.92},
    "dirty.jpg": {"status": "fail", "confidence": 0.81, "reason": "바닥 먼지"},
    "blur.jpg": {"status": "invalid", "confidence": 0.2, "reason": "흐림"},
    "lowconf.jpg": {"status": "pass", "confidence": 0.4},
}


def _provider(payload: dict) -> str:
    return json.dumps(_RESPONSES[payload["photo_ref"]]), make_model_usage()


def _driver() -> VisionDriver:
    return VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=StaticModelGateway(
            provider=_provider,
            provider_name="anthropic",
            model_name="claude",
            vision_capable=True,  # 이 fake 는 사진을 본다
        ),
        policy=make_policy(),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
    )


def test_photo_and_checklist_produce_status_confidence_or_invalid():
    driver = _driver()
    identity = make_identity(run_id="r-vis", trace_id="trace-1")
    checklist = ["바닥 청소", "테이블 정리"]

    ok = driver.evaluate(
        identity=identity, checklist=checklist, photo_ref="good.jpg", data_class="public"
    )
    assert ok.status == "pass"
    assert ok.confidence == 0.92

    fail = driver.evaluate(
        identity=identity, checklist=checklist, photo_ref="dirty.jpg", data_class="public"
    )
    assert fail.status == "fail"
    assert fail.reason == "바닥 먼지"

    # 흐림 → invalid.
    blur = driver.evaluate(
        identity=identity, checklist=checklist, photo_ref="blur.jpg", data_class="public"
    )
    assert blur.status == "invalid"

    # 낮은 confidence의 pass → invalid로 강등(사람 검토).
    low = driver.evaluate(
        identity=identity, checklist=checklist, photo_ref="lowconf.jpg", data_class="public"
    )
    assert low.status == "invalid"
