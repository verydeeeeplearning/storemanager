"""사진+체크리스트 → 판정 status+confidence (PLAN_03 Phase 3).

GREEN: evaluate_manual_check가 Vision(confidence/photo유효) + 도메인 judge(결정적 status)로
ManualCheckEvalResult를 만든다. 흐림→INVALID, 필수 미완료→FAIL. autonomy<L3→escalated.
rendered_result/workpaper persist. Vision은 StaticModelGateway(fake provider)로 검증.
"""

import json

import pytest
from src.application.use_cases.evaluate_manual_check import evaluate_manual_check
from src.domain.entities.manual import ChecklistItem, Manual
from src.domain.interfaces.ports import TokenBudget
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.manual_eval import ItemResult
from src.infrastructure.drivers.vision import VisionDriver
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_identity, make_model_usage, make_policy
from test.fakes import (
    FakeTenantScope,
    InMemoryPhotoStorage,
    InMemoryRenderedResultStore,
    PassthroughImageSanitizer,
)

pytestmark = [pytest.mark.integration]

_RESPONSES = {
    "good.jpg": {"status": "pass", "confidence": 0.9},
    "blur.jpg": {"status": "invalid", "confidence": 0.2},
}


def _provider(payload: dict) -> str:
    return json.dumps(_RESPONSES[payload["photo_ref"]]), make_model_usage()


def _vision() -> VisionDriver:
    return VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=StaticModelGateway(
            provider=_provider,
            provider_name="anthropic",
            model_name="claude",
            vision_capable=True,  # 이 fake 는 사진을 본다
        ),
        policy=make_policy(tenant_id="t1"),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
        data_class="public",
    )


def _manual() -> Manual:
    return Manual(
        id="m1",
        tenant_id="t1",
        space="주방",
        slot="마감",
        items=(
            ChecklistItem("i1", "가스 잠금", required=True),
            ChecklistItem("i2", "바닥 청소", required=True),
        ),
    )


_DONE = (ItemResult("i1", True), ItemResult("i2", True))


def _eval(
    *,
    item_results,
    photo_ref,
    autonomy=AutonomyLevel.L3,
    run_id="r-eval",
    store=None,
    workpaper_sink=None,
):
    store = store or InMemoryRenderedResultStore()
    return evaluate_manual_check(
        check_id="c1",
        manual=_manual(),
        item_results=item_results,
        photo_ref=photo_ref,
        identity=make_identity(tenant_id="t1", run_id=run_id),
        vision=_vision(),
        autonomy_level=autonomy,
        rendered_store=store,
        scope=FakeTenantScope("t1"),
        workpaper_sink=workpaper_sink,
    ), store


def test_manual_eval_status_confidence():
    res, store = _eval(item_results=_DONE, photo_ref="good.jpg", run_id="r-pass")
    assert res.status == "PASS"
    assert res.confidence == 0.9
    assert res.escalated is False
    # rendered_result persist 확인.
    assert store.get(run_id="r-pass", scope=FakeTenantScope("t1")) == res

    # 필수 미완료 → FAIL.
    fail, _ = _eval(item_results=(ItemResult("i1", True),), photo_ref="good.jpg", run_id="r-fail")
    assert fail.status == "FAIL"

    # 흐림 → INVALID(항목 완료여도).
    invalid, _ = _eval(item_results=_DONE, photo_ref="blur.jpg", run_id="r-inv")
    assert invalid.status == "INVALID"


def test_manual_eval_autonomy_below_l3_escalates():
    res, _ = _eval(item_results=_DONE, photo_ref="good.jpg", autonomy=AutonomyLevel.L2)
    assert res.escalated is True  # L3 미달 → 사람 검토로 강등


def test_manual_eval_persists_workpaper_for_audit():
    captured: list = []
    res, _ = _eval(item_results=_DONE, photo_ref="good.jpg", workpaper_sink=captured.append)
    assert len(captured) == 1
    assert captured[0]["check_id"] == "c1"
    assert captured[0]["eval_result"] == res  # audit/OKF proposal 진입점
