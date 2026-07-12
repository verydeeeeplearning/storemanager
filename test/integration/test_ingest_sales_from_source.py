"""POS 소스 매출 수집 use case — FakeSalesSource → sales RLS 적재 (§5.3 · PLAN_05B).

ingest_sales_from_source가 SalesSourcePort(포트)에서 SalesSnapshot을 받아 기존 ingest_sales
(source='pos')로 위임·테넌트 스코프 적재함을 검증. 포트에만 의존(Clean Arch — 드라이버 미주입).
"""

import pytest
from src.application.use_cases.ingest_sales import ingest_sales_from_source
from src.domain.value_objects.driver_data import SalesLine

from test.fakes import FakeSalesSource, FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.integration]

_TENANT = "11111111-1111-1111-1111-111111111111"


def _scope() -> FakeTenantScope:
    return FakeTenantScope(_TENANT)


def test_ingest_from_source_persists_pos_lines_scoped():
    repo = InMemoryStateRepository()
    source = FakeSalesSource(
        lines=(
            SalesLine(menu_id="m1", units_sold=10, amount_krw=45000),
            SalesLine(menu_id="m2", units_sold=4, amount_krw=20000),
        )
    )
    report = ingest_sales_from_source(
        source=source,
        repo=repo,
        scope=_scope(),
        period_start="20260601",
        period_end="20260607",
        credential_ref="cred://tossplace/access_token",
    )
    assert report.inserted == 2
    assert report.sales_from_pos is True
    sales_rows = [r for r in repo.rows if r["_entity"] == "sales"]
    assert len(sales_rows) == 2
    assert all(r["tenant_id"] == _TENANT for r in sales_rows)  # 테넌트 스코프
    assert all(r["source"] == "pos" for r in sales_rows)
    assert {r["menu_id"] for r in sales_rows} == {"m1", "m2"}
    assert {r["amount"] for r in sales_rows} == {45000, 20000}
    assert report.snapshot_row is not None
    assert report.snapshot_row["total_sales_krw"] == 65000


def test_use_case_passes_scope_and_period_to_port():
    source = FakeSalesSource()
    ingest_sales_from_source(
        source=source,
        repo=InMemoryStateRepository(),
        scope=_scope(),
        period_start="20260601",
        period_end="20260607",
        credential_ref="cred://tossplace/access_token",
    )
    assert source.calls == 1
    assert source.last_kwargs["tenant_id"] == _TENANT  # scope.tenant_id 전달
    assert source.last_kwargs["period_start"] == "20260601"
    assert source.last_kwargs["credential_ref"] == "cred://tossplace/access_token"


def test_aggregate_snapshot_without_lines_preserves_total_snapshot():
    """CODEF aggregate(라인 없음)는 메뉴행을 만들지 않고 총액 스냅샷을 보존한다."""
    source = FakeSalesSource(lines=(), total_sales_krw=1_500_000)  # ()=명시적 aggregate
    report = ingest_sales_from_source(
        source=source,
        repo=InMemoryStateRepository(),
        scope=_scope(),
        period_start="20260601",
        period_end="20260607",
        credential_ref="cred://codef/access_token",
    )
    assert report.inserted == 0
    assert report.sales_from_pos is True
    assert report.snapshot_row is not None
    assert report.snapshot_row["total_sales_krw"] == 1_500_000
