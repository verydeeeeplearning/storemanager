"""EXE-01 전체 운영 루프 — Sense→Orient→Decide→Act→Learn (PLAN_03 Phase 5 · SPEC §18.1·§6.2).

GREEN: 판정(FAIL) → 미완료 알림 → telemetry → 반복 미이행(3일) → skill 개선 '제안'(propose,
admin 승인 필요, 직접 쓰기 0). use case들을 조립해 루프가 1개 capability에서 닫힘을 검증.
"""

import json

import pytest
from src.application.use_cases.detect_repeat_miss import (
    detect_repeat_miss,
    emit_manual_check_evaluated,
)
from src.application.use_cases.evaluate_manual_check import evaluate_manual_check
from src.application.use_cases.grade_manual_check import run_grader_loop
from src.application.use_cases.notify_missing import notify_missing
from src.domain.entities.manual import ChecklistItem, Manual
from src.domain.events.manual_check_evaluated import ManualCheckEvaluatedEvent
from src.domain.interfaces.ports import TokenBudget
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.manual_eval import ItemResult
from src.infrastructure.drivers.notify import InAppNotifyDriver
from src.infrastructure.drivers.vision import VisionDriver
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_identity, make_model_usage, make_policy
from test.fakes import (
    FakeTenantScope,
    InMemoryPhotoStorage,
    InMemoryRenderedResultStore,
    PassthroughImageSanitizer,
)

pytestmark = [pytest.mark.e2e_loop]


def _vision() -> VisionDriver:
    return VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=StaticModelGateway(
            provider=lambda _p: (
                json.dumps({"status": "pass", "confidence": 0.9}),
                make_model_usage(),
            ),
            provider_name="anthropic",
            model_name="claude",
            vision_capable=True,  # 이 fake 는 사진을 본다
        ),
        policy=make_policy(tenant_id="t1"),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
        data_class="public",
    )


def test_exe01_full_loop():
    manual = Manual(
        id="m1",
        tenant_id="t1",
        space="주방",
        slot="마감",
        items=(ChecklistItem("i1", "가스", True), ChecklistItem("i2", "청소", True)),
    )
    scope = FakeTenantScope("t1")
    store = InMemoryRenderedResultStore()
    vision = _vision()
    notifier = InAppNotifyDriver(deliver=lambda _t, _m, _c: None)
    telemetry: list[ManualCheckEvaluatedEvent] = []
    events: list[ManualCheckEvaluatedEvent] = []
    proposals: list[str | None] = []
    notify_count = 0

    # 3일치 마감: 매번 필수 i2 미완료 → FAIL (반복 미이행).
    for day in range(3):
        identity = make_identity(tenant_id="t1", run_id=f"run-{day}")

        def _eval(_round, _identity=identity, _day=day):
            # Orient/Decide: 사진 판정. i2 누락 → judge FAIL.
            return evaluate_manual_check(
                check_id=f"c{_day}",
                manual=manual,
                item_results=(ItemResult("i1", True),),
                photo_ref="good.jpg",
                identity=_identity,
                vision=vision,
                autonomy_level=AutonomyLevel.L3,
                rendered_store=store,
                scope=scope,
            )

        result = run_grader_loop(evaluate_fn=_eval)  # confidence 0.9 → grader PASS round 1
        assert result.status == "FAIL"

        # Act: 미완료 알림(직원+관리자).
        notify_missing(
            store_id="s1",
            manual_id="m1",
            staff_target={"id": "staff"},
            admin_target={"id": "admin"},
            notifier=notifier,
            link="https://ml/x",
        )
        notify_count += 1

        # Learn: telemetry + 반복 미이행 시 skill 개선 제안.
        ev = ManualCheckEvaluatedEvent(
            event="manual_check.evaluated",
            run_id=f"run-{day}",
            tenant_id="t1",
            status=result.status,
            confidence=result.confidence,
            is_repeat_miss=day >= 2,
        )
        events.append(ev)

        def _on_repeat(_e, _events=events):
            proposals.append(
                detect_repeat_miss(
                    events=_events,
                    store_id="s1",
                    manual_id="m1",
                    propose=lambda _pw: "pw-skill-1",  # propose만(직접 쓰기 0)
                )
            )

        emit_manual_check_evaluated(ev, telemetry_sink=telemetry.append, on_repeat_miss=_on_repeat)

    # 루프가 닫힘: 판정·알림·telemetry 3회, 반복 미이행 → 제안 1건(승인 대기).
    assert notify_count == 3
    assert len(telemetry) == 3
    assert proposals == ["pw-skill-1"]  # propose→approve 경로(자동 적용 아님)
    # 렌더결과 공유상태에 마지막 판정 persist.
    assert store.get(run_id="run-2", scope=scope).status == "FAIL"
