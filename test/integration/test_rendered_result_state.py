"""렌더결과 공유상태 재조회 + 테넌트 격리.

PLAN: PLAN_03 Phase 3 · PLAN_31 T12-F5
GREEN: 판정 후 state_query(entity='rendered_result', run_id=...)로 ManualCheckEvalResult 재조회.
다른 테넌트 scope로는 0건(격리).
"""

import json

import pytest
from src.application.use_cases.evaluate_manual_check import evaluate_manual_check, state_query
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


def _vision() -> VisionDriver:
    return VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=StaticModelGateway(
            provider=lambda _p: (
                json.dumps({"status": "pass", "confidence": 0.88}),
                make_model_usage(),
            ),
            provider_name="anthropic",
            model_name="claude",
        ),
        policy=make_policy(),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
    )


def test_rendered_result_state_query_and_isolation():
    store = InMemoryRenderedResultStore()
    scope_a = FakeTenantScope("tenant-a")
    scope_b = FakeTenantScope("tenant-b")
    manual = Manual(
        id="m1",
        tenant_id="tenant-a",
        space="홀",
        slot="오픈",
        items=(ChecklistItem("i1", "점등", required=True),),
    )
    result = evaluate_manual_check(
        check_id="c1",
        manual=manual,
        item_results=(ItemResult("i1", True),),
        photo_ref="x.jpg",
        identity=make_identity(tenant_id="tenant-a", run_id="run-1"),
        vision=_vision(),
        autonomy_level=AutonomyLevel.L3,
        rendered_store=store,
        scope=scope_a,
    )

    # 사장 후속질문: 같은 테넌트 scope로 재조회 → 동일 결과.
    got = state_query(store, entity="rendered_result", run_id="run-1", scope=scope_a)
    assert got == result

    # cross-tenant scope → 0건(격리).
    assert state_query(store, entity="rendered_result", run_id="run-1", scope=scope_b) is None

    # 알 수 없는 entity → ValueError.
    with pytest.raises(ValueError):
        state_query(store, entity="unknown", run_id="run-1", scope=scope_a)
