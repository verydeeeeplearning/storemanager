"""확인 카드 표면이 **실 Postgres 에서 `app` 역할로** 돈다 (PLAN_61 Phase 6.13).

## 🔴 이 파일이 없었다면 화면이 조용히 비었을 것이다

`test_criteria_maturity.py` 는 어댑터를 **service-role**(`admin_conn_factory`)로 돌린다 —
RLS 를 우회하는 연결이다. 제품 표면은 반대로 `app` 역할(NOBYPASSRLS)로 열리고, RLS 는
`app.current_tenant_id()` GUC 로 걸린다. 그런데 그 GUC 는 `set_config(..., is_local=true)`
라 **트랜잭션 로컬**이다.

⇒ 인가에서 한 번 GUC 를 걸어 두고 어댑터가 *새 연결*을 열면 그 연결에는 GUC 가 없고,
RLS 가 fail-closed 라 **0행**이 온다. 화면에는 *"지금 확인할 기준이 없습니다"* 로 보인다 —
**정상 상태와 글자 하나 다르지 않다.** 오류도 없고 로그도 없다.

🥇 실제로 그 상태로 배선돼 있었고(2026-08-31), 유닛 10건·계약 테스트 전부가 초록이었다.
대역은 *"돈다"* 를 말하지 못한다([[fakes-cannot-say-it-runs]]).

## 🔒 그래서 여기서는 **양성 대조**부터 건다

*"목록이 비어 있지 않다"* 를 먼저 단언한다. 그것 없이 격리만 단언하면, 전부 0행인
상태에서도 초록이다 — 0행의 이유가 격리인지 GUC 부재인지 구별되지 않는다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.api.standards import CardDecisionBody, StandardCardService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_OWNER_A = "aaaaaaaa-0000-4000-8000-00000000000a"
_STAFF_A = "aaaaaaaa-0000-4000-8000-00000000000b"
_OWNER_B = "bbbbbbbb-0000-4000-8000-00000000000a"


@pytest.fixture
def _seed(pg_admin: Any, admin_conn_factory: Any) -> None:
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'), (%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor_id, store_id, role in (
        (DB_TENANT_A, _OWNER_A, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF_A, DB_STORE_A, "staff"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
    # 🔒 심는 쪽은 프로비저너와 **같은 경로**다 — service-role. 그래야 이 파일이 재는
    #    것이 *"제품 표면이 그것을 읽을 수 있는가"* 로 좁혀진다.
    _bootstrap(admin_conn_factory, DB_TENANT_A, DB_STORE_A)
    _bootstrap(admin_conn_factory, DB_TENANT_B, DB_STORE_B)


def _bootstrap(conn_factory: Any, tenant: str, store: str) -> None:
    from src.application.use_cases.bootstrap_standards import bootstrap_standards
    from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    bootstrap_standards(
        tenant_id=tenant,
        store_id=store,
        industry="cafe",
        catalog=JsonIndustryDefaults(),
        writer=PostgresStandardsWriter(conn_factory),
        at=_NOW - timedelta(days=90),
    )


@pytest.fixture
def service(_seed: None, app_conn_factory: Any) -> StandardCardService:
    """🔴 `app_conn_factory` 다 — 제품이 여는 그 역할이다(NOBYPASSRLS)."""
    return StandardCardService(app_conn_factory, clock=lambda: _NOW)


def _identity(tenant: str, actor: str, role: str, store: str) -> ProductIdentity:
    return ProductIdentity(tenant, actor, role, store)


def _owner_a() -> ProductIdentity:
    return _identity(DB_TENANT_A, _OWNER_A, "owner", DB_STORE_A)


def test_the_owner_actually_sees_the_planted_standards(service: StandardCardService) -> None:
    """🥇 **양성 대조.** 여기가 0건이면 아래 격리 단언은 전부 공허하다."""
    seen = service.overview(_owner_a(), DB_STORE_A)

    assert seen["standards"], (
        "실 `app` 연결에서 기준이 0건이다 — RLS GUC 가 어댑터 연결에 안 걸렸을 가능성이 크다"
    )
    assert seen["card"] is not None, "물을 카드가 없다 — 심긴 기준이 전부 확인됨으로 읽혔다"
    assert seen["card"]["defaultSource"], "업종 기본값 출처가 비었다"


def test_confirming_reaches_the_database_and_comes_back(service: StandardCardService) -> None:
    """🔴 ✓ 는 **권한 발급**이다 — 저장되지 않으면 그 권한이 다음 요청에 사라진다."""
    identity = _owner_a()
    card = service.overview(identity, DB_STORE_A)["card"]
    assert card is not None

    service.decide(identity, _body(card), event="confirm")

    after = service.overview(identity, DB_STORE_A)
    confirmed = [row for row in after["standards"] if row["itemId"] == card["itemId"]]
    assert confirmed and confirmed[0]["confirmed"] is True, "확인이 되읽히지 않는다"
    # 🔒 확인한 항목은 다시 묻지 않는다 — 물으면 점주가 같은 문장을 영원히 본다.
    assert after["card"] is None or after["card"]["itemId"] != card["itemId"]


def test_withdrawing_puts_it_back_in_the_asking_pile(service: StandardCardService) -> None:
    """🔒 철회가 없으면 잘못 누른 ✓ 하나가 되돌릴 수 없는 결정이 된다."""
    identity = _owner_a()
    card = service.overview(identity, DB_STORE_A)["card"]
    assert card is not None
    service.decide(identity, _body(card), event="confirm")

    service.decide(identity, _body(card), event="withdraw")

    after = service.overview(identity, DB_STORE_A)
    row = next(item for item in after["standards"] if item["itemId"] == card["itemId"])
    assert row["confirmed"] is False, "철회했는데 여전히 확인 상태다"


def test_declining_does_not_demote_a_confirmed_standard(service: StandardCardService) -> None:
    """🔴 **거절은 철회가 아니다.** 같은 표를 쓰므로 읽는 쪽이 갈라 보지 않으면
    카드를 한 번 넘긴 것이 확인해 둔 기준을 **조용히 강등**시킨다(`0104`)."""
    identity = _owner_a()
    card = service.overview(identity, DB_STORE_A)["card"]
    assert card is not None
    service.decide(identity, _body(card), event="confirm")

    service.decide(identity, _body(card), event="decline")

    after = service.overview(identity, DB_STORE_A)
    row = next(item for item in after["standards"] if item["itemId"] == card["itemId"])
    assert row["confirmed"] is True, "거절이 확인을 지웠다 — 성숙도가 강등됐다"


def test_a_foreign_tenant_sees_nothing_of_this_store(service: StandardCardService) -> None:
    """🔒 B 테넌트 점주는 A 매장을 열 수 없다 — 인가에서 막힌다."""
    foreign = _identity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B)

    with pytest.raises(PermissionDenied):
        service.overview(foreign, DB_STORE_A)


def test_staff_cannot_open_the_card_surface(service: StandardCardService) -> None:
    """🔒 직원이 ✓ 를 누르면 자기 영업을 막는 기준을 스스로 세우게 된다(Q5)."""
    staff = _identity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A)

    with pytest.raises(PermissionDenied):
        service.overview(staff, DB_STORE_A)


def _body(card: dict[str, Any]) -> CardDecisionBody:
    return CardDecisionBody(
        storeId=DB_STORE_A,
        templateId=card["templateId"],
        templateVersion=card["templateVersion"],
        itemId=card["itemId"],
    )
