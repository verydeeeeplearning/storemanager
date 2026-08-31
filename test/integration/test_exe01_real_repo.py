"""EXE-01 판정결과 공유상태 — 실 PostgresRenderedResultStore(로컬 storeos-db)로 persist·재조회.

evaluate_manual_check가 산출한 ManualCheckEvalResult를 실 어댑터(rendered_results, RLS)에 적재하고,
state_query(사장 후속질문 재조회)로 동일 결과를 돌려받음을 검증한다. fake가 가렸던 실 영속·RLS
격리를 보장. DB 미가용 시 graceful skip. PLAN_03 T12-F5.
"""

import json

import pytest
from src.application.use_cases.evaluate_manual_check import (
    evaluate_manual_check,
    state_query,
)
from src.domain.entities.manual import ChecklistItem, Manual
from src.domain.entities.manual_check_eval_result import ManualCheckEvalResult
from src.domain.interfaces.ports import TokenBudget
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.manual_eval import ItemResult
from src.infrastructure.drivers.vision import VisionDriver
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_identity, make_model_usage, make_policy
from test.conftest import DB_TENANT_A, DB_TENANT_B
from test.fakes import InMemoryPhotoStorage, PassthroughImageSanitizer

pytestmark = pytest.mark.integration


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
        policy=make_policy(),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
        data_class="public",
    )


def _manual() -> Manual:
    return Manual(
        id="m1",
        tenant_id=DB_TENANT_A,
        space="주방",
        slot="마감",
        items=(ChecklistItem("i1", "가스", True), ChecklistItem("i2", "청소", True)),
    )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )


@pytest.fixture
def rendered_store(app_conn_factory):
    from src.infrastructure.persistence.rendered_result_store import (
        PostgresRenderedResultStore,
    )

    return PostgresRenderedResultStore(app_conn_factory)


def test_exe01_eval_persists_and_requeries_on_real_pg(_seed, rendered_store, scope_a):
    identity = make_identity(tenant_id=DB_TENANT_A, run_id="run-exe-1")
    # i2(필수) 미완료 → judge FAIL.
    result = evaluate_manual_check(
        check_id="c1",
        manual=_manual(),
        item_results=(ItemResult("i1", True),),
        photo_ref="good.jpg",
        identity=identity,
        vision=_vision(),
        autonomy_level=AutonomyLevel.L3,
        rendered_store=rendered_store,
        scope=scope_a,
    )
    assert result.status == "FAIL"

    # 사장 후속질문 재조회 — 실 PG에서 동일 결과 복원(구조화 계약 유지).
    requeried = state_query(
        rendered_store, entity="rendered_result", run_id="run-exe-1", scope=scope_a
    )
    assert requeried is not None
    assert requeried.status == "FAIL"
    assert requeried.confidence == 0.9
    assert requeried.check_id == "c1"
    assert requeried.checklist_results == (ItemResult("i1", True),)


def test_put_is_idempotent_upsert(_seed, rendered_store, scope_a):
    identity = make_identity(tenant_id=DB_TENANT_A, run_id="run-exe-2")
    for _ in range(2):  # 동일 run_id 재적재 → upsert(PK 충돌 없음)
        evaluate_manual_check(
            check_id="c2",
            manual=_manual(),
            item_results=(ItemResult("i1", True),),
            photo_ref="good.jpg",
            identity=identity,
            vision=_vision(),
            autonomy_level=AutonomyLevel.L3,
            rendered_store=rendered_store,
            scope=scope_a,
        )
    requeried = state_query(
        rendered_store, entity="rendered_result", run_id="run-exe-2", scope=scope_a
    )
    assert requeried.status == "FAIL"


def test_rendered_result_is_tenant_isolated(_seed, rendered_store, scope_a):
    """다른 테넌트(B)는 A가 적재한 결과를 재조회할 수 없다(RLS 격리)."""
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    identity = make_identity(tenant_id=DB_TENANT_A, run_id="run-exe-3")
    evaluate_manual_check(
        check_id="c3",
        manual=_manual(),
        item_results=(ItemResult("i1", True),),
        photo_ref="good.jpg",
        identity=identity,
        vision=_vision(),
        autonomy_level=AutonomyLevel.L3,
        rendered_store=rendered_store,
        scope=scope_a,
    )
    scope_b = GucTenantScope(DB_TENANT_B)
    leaked = state_query(
        rendered_store, entity="rendered_result", run_id="run-exe-3", scope=scope_b
    )
    assert leaked is None  # cross-tenant 누출 0


def test_rendered_result_service_role_get_is_tenant_scoped(_seed, admin_conn_factory):
    from src.infrastructure.persistence.rendered_result_store import PostgresRenderedResultStore
    from src.infrastructure.persistence.tenant_scope import ServiceRoleScope

    store = PostgresRenderedResultStore(admin_conn_factory)
    run_id = "same-run-id"
    store.put(
        run_id=run_id,
        scope=ServiceRoleScope(DB_TENANT_A),
        result=ManualCheckEvalResult("a-check", "PASS", 0.9, ()),
    )
    store.put(
        run_id=run_id,
        scope=ServiceRoleScope(DB_TENANT_B),
        result=ManualCheckEvalResult("b-check", "FAIL", 0.7, ()),
    )

    assert store.get(run_id=run_id, scope=ServiceRoleScope(DB_TENANT_A)).check_id == "a-check"
    assert store.get(run_id=run_id, scope=ServiceRoleScope(DB_TENANT_B)).check_id == "b-check"
