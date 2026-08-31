"""PLAN_61 Phase 6.2 — **기준이 0인 매장이 첫날 켜진다.**

🥇 **이것이 S8 이다.** 이 파일이 초록이면 *"기준 없는 고객도 제품을 켤 수 있다"* 가
증명된다. 그것이 Q4 의 전부다 — 소규모 자영업에는 명문 매뉴얼도 임계값도 없고, 그 상태를
**정상**으로 다루지 못하면 제품이 첫 화면에서 빈 폼을 내민다.

## 세 문장이 함께 참이어야 한다

    ① 아무것도 안 넣었는데 **선언이 있다**       (업종 기본값이 심겼다)
    ② 첫 실행이 **단정하지 않는다**              (M1 — "평소와 다른데 맞나요")
    ③ 첫날은 **아무것도 못 막는다**              (Q5 — 차단은 사람 확인 M2 부터)

🔴 셋 중 하나만 빠져도 제품이 다르게 망가진다:
  · ① 없으면 → 빈 화면. 그리고 그것이 *"아직 데이터가 없습니다"* 로 정상처럼 보인다
    ([[readers-without-a-writer]])
  · ② 없으면 → 우리가 깐 숫자가 그 매장의 확정 기준으로 굳는다
  · ③ 없으면 → 우리가 깐 기준으로 **남의 영업을 막는다**

## 🔒 판정은 화면이 아니라 **행과 성숙도**로 한다

*"선언이 보인다"* 는 fixture 로도 참이 된다. 여기서는 실제 테이블을 되읽고, 근거의
`kind` 가 `default` 인지, 그 성숙도가 차단 권한이 없는지를 각각 확인한다
([[graceful-degradation-hides-a-500]]).
"""

from __future__ import annotations

from typing import Any

import pytest

#: 🔒 6.9 가 GREEN 으로 바꿨다(2026-08-31). `awaiting_impl` 을 지운 자리다 —
#:    마커를 남기면 `pytest -m awaiting_impl` 인벤토리에 *"아직 안 된 일"* 로 계속 세어진다.
pytestmark = [pytest.mark.e2e_loop]

_INDUSTRY = "cafe"


def _bootstrap(*, tenant_id: str, store_id: str, conn_factory: Any) -> tuple[str, ...]:
    from src.application.use_cases.bootstrap_standards import bootstrap_standards

    return bootstrap_standards(
        tenant_id=tenant_id,
        store_id=store_id,
        industry=_INDUSTRY,
        catalog=_catalog(),
        writer=_writer(conn_factory),
    )


def _catalog() -> Any:
    from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults

    return JsonIndustryDefaults()


def _writer(conn_factory: Any) -> Any:
    """⚠️ **팩토리는 매번 새 커넥션을 준다** — 어댑터가 `with` 로 닫기 때문이다(레포 관례).

    한 커넥션을 재사용하는 람다를 주면 첫 `plant()` 가 그것을 닫고, 두 번째 호출이
    *"connection is closed"* 로 죽는다. 그 증상은 멱등성 결함처럼 보인다.
    """
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    return PostgresStandardsWriter(conn_factory)


def test_a_brand_new_store_gets_provisional_standards(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """① 아무것도 안 넣었는데 선언이 있다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    planted = _bootstrap(tenant_id=tenant, store_id=store, conn_factory=admin_conn_factory)

    assert planted, "기본값이 하나도 안 심겼다 — 신규 매장이 M0 로 시작한다"
    rows = pg_admin.execute(
        "SELECT item_id FROM operation_template_items WHERE tenant_id = %s AND store_id = %s",
        (tenant, store),
    ).fetchall()
    assert {r["item_id"] for r in rows} == set(planted)


def test_every_planted_standard_is_grounded_as_a_default(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 심은 항목마다 `default` 근거가 함께 생긴다 — 근거 없는 기준은 판정에 못 쓴다.

    🔴 그리고 이것이 Phase 5.16 이 등재한 공백을 닫는 **쓰는 쪽**이다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    planted = _bootstrap(tenant_id=tenant, store_id=store, conn_factory=admin_conn_factory)

    rows = pg_admin.execute(
        "SELECT item_id, kind, default_source FROM work_item_groundings WHERE tenant_id = %s",
        (tenant,),
    ).fetchall()
    assert {r["item_id"] for r in rows} == set(planted)
    assert {r["kind"] for r in rows} == {"default"}
    assert {r["default_source"] for r in rows} == {f"industry:{_INDUSTRY}"}


def test_the_first_judgment_is_a_signal_not_a_verdict(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """② 첫 실행이 *"평소와 다른데 맞나요"* 까지다 — `PASS`/`FAIL` 로 단정하지 않는다."""
    from src.domain.entities.grounding import Grounding, GroundingKind
    from src.domain.services.grounding_scope import AdmittedGrounds

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(tenant_id=tenant, store_id=store, conn_factory=admin_conn_factory)

    admitted = AdmittedGrounds(default_sources=frozenset({f"industry:{_INDUSTRY}"}))
    grounding = Grounding(kind=GroundingKind.DEFAULT, default_source=f"industry:{_INDUSTRY}")

    assert not admitted.is_empty
    assert not grounding.maturity.may_assert_a_verdict()


def test_nothing_can_block_on_day_one(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """③ 🔒 **Q5.** 우리가 깐 기준으로 남의 영업을 막지 않는다.

    🥇 `severity_on_miss='critical'` 인 항목이 실제로 심겼는지도 함께 본다 — 안 그러면
    이 단언이 *"막을 만한 항목이 애초에 없어서"* 로도 통과한다.
    """
    from src.domain.entities.grounding import Grounding, GroundingKind

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(tenant_id=tenant, store_id=store, conn_factory=admin_conn_factory)

    severities = pg_admin.execute(
        "SELECT DISTINCT severity_on_miss FROM operation_template_items"
        " WHERE tenant_id = %s AND store_id = %s",
        (tenant, store),
    ).fetchall()
    assert "critical" in {r["severity_on_miss"] for r in severities}, "막을 만한 항목이 없다"

    grounding = Grounding(kind=GroundingKind.DEFAULT, default_source=f"industry:{_INDUSTRY}")
    assert not grounding.maturity.can_block()


def test_bootstrapping_twice_does_not_duplicate(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 **수렴**이지 삽입이 아니다.

    `AutomationProvisioner` 와 같은 자리에서 주기적으로 돌 것이므로, 두 번째 실행이
    행을 늘리면 매일 늘어난다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    first = _bootstrap(tenant_id=tenant, store_id=store, conn_factory=admin_conn_factory)
    second = _bootstrap(tenant_id=tenant, store_id=store, conn_factory=admin_conn_factory)

    assert set(second) == set(first)
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM work_item_groundings WHERE tenant_id = %s", (tenant,)
    ).fetchone()
    assert count["n"] == len(first)


def test_an_unknown_industry_leaves_the_store_at_m0(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 카탈로그가 없는 업종은 **M0 로 시작한다 — 그리고 그것이 실패가 아니다.**

    예외를 던지면 그 업종의 매장 등록이 통째로 막힌다. 조용히 아무것도 안 심고 빈 목록을
    돌려주는 것이 옳다 — 관측이 쌓이면 `OBSERVED` 가 자란다(6.3).
    """
    from src.application.use_cases.bootstrap_standards import bootstrap_standards

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    planted = bootstrap_standards(
        tenant_id=tenant,
        store_id=store,
        industry="점집",
        catalog=_catalog(),
        writer=_writer(admin_conn_factory),
    )

    assert planted == ()
    rows = pg_admin.execute(
        "SELECT count(*) AS n FROM work_item_groundings WHERE tenant_id = %s", (tenant,)
    ).fetchone()
    assert rows["n"] == 0
