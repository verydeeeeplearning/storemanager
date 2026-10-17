"""원천 사건 영수증 쓰기 쪽이 미지원 출처를 거절한다 (PLAN68 K07에서 남은 시험).

K07의 옛 inbox 단계(`ConsumeManagerSourceEvents`와 사건 대상 조회)는 PLAN70 8.4에서 지웠다.
영수증을 읽어 처리하는 현재 경로는 native 원천 소비(`consume_manager_agent_sources`) 시험이
확인한다. 이 파일에는 옛 단계와 무관한 쓰기 함수(`insert_source_receipt`)의 출처 검사 시험만
남겼다.
"""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.integration


@pytest.mark.security
def test_the_writer_refuses_an_unsupported_source_and_stores_nothing(
    seed_tenants, pg_admin, app_conn_factory
):
    """🔒 쓰기 쪽 `insert_source_receipt` 가 미지원 출처를 거절하고 영수증 행을 남기지 않는다.

    DB 는 `<영역>.<표>` 모양만 검사하므로(알 수 없는 출처를 읽기 실패 대신 격리하려는 설계)
    미지원 출처를 막는 곳은 쓰기 함수의 `is_supported_receipt_source` 검사 하나다.
    읽기 쪽 격리(`unsupported_source`)는 쓰기 경로를 거치지 않고 들어온 행에 대한 두 번째
    방어이며 다른 시험이 잰다.
    """
    from src.domain.errors import InvalidValue
    from src.infrastructure.persistence.source_event_receipts import insert_source_receipt

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    def write(source: str) -> str:
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant).apply(conn)
            with conn.cursor() as cur:
                return insert_source_receipt(
                    cur,
                    tenant_id=tenant,
                    store_id=store,
                    source=source,
                    source_row_id=str(uuid4()),
                    business_date=date(2026, 10, 5),
                    actor_ref="actor-1",
                    payload={"menu_id": "m-1", "units_sold": 3},
                )

    def stored() -> list[str]:
        return [
            row["source"]
            for row in pg_admin.execute(
                "SELECT source FROM agent_source_event_receipts WHERE tenant_id=%s", (tenant,)
            ).fetchall()
        ]

    # 대조: 지원 출처는 같은 호출 구성으로 저장된다. 이 줄이 없으면 호출이 잘못 구성돼서
    # 실패한 것과 출처 검사가 거절한 것을 구별하지 못한다.
    write("finance.sales")
    assert stored() == ["finance.sales"]

    for source in ("pos.sales", "finance.unknown_table"):
        with pytest.raises(InvalidValue, match="does not publish manager receipts"):
            write(source)

    assert stored() == ["finance.sales"]
