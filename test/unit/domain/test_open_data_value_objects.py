"""data.go.kr 계열 DTO 계약 - 확인 필요 표시, 데이터 분류, 매장 데이터와의 분리 (연동 백로그 L6).

분류 정본은 `docs/specs/data-classification.md` 의 DCM-000(공공 데이터)이다. 공고, 상권,
실거래가, 예보는 모두 공공 데이터이며 어느 테넌트의 것도 아니다.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from src.domain.value_objects.driver_data import GrantCatalog
from src.domain.value_objects.open_data import (
    OPEN_DATA_CLASSIFICATION_ROW,
    CommercialStore,
    CommercialTrade,
    ForecastSlot,
    KStartupAnnouncement,
    OpenDataPage,
    ShortForecast,
)

_ROOT = Path(__file__).resolve().parents[3]
_TENANT_BOUND_FIELDS = {"tenant_id", "store_id", "owner_id", "actor_id", "user_id"}
_PUBLIC_VOS = (
    KStartupAnnouncement,
    CommercialStore,
    CommercialTrade,
    ForecastSlot,
    ShortForecast,
    OpenDataPage,
)


def _kstartup(**overrides: object) -> KStartupAnnouncement:
    base: dict[str, object] = {
        "announcement_id": "174000",
        "title": "예비창업패키지",
        "apply_start": "20261001",
        "apply_end": "20261031",
        "region": "서울",
        "support_category": "사업화",
        "target": "예비창업자",
        "detail_url": "https://www.k-startup.go.kr/x",
        "recruiting": True,
    }
    base.update(overrides)
    return KStartupAnnouncement(**base)  # type: ignore[arg-type]


def test_classification_row_is_public_data() -> None:
    assert OPEN_DATA_CLASSIFICATION_ROW == "DCM-000"
    spec = (_ROOT / "docs" / "specs" / "data-classification.md").read_text(encoding="utf-8")
    row = next(line for line in spec.splitlines() if line.startswith("| DCM-000 "))
    assert "| public |" in row


@pytest.mark.parametrize("vo", _PUBLIC_VOS)
def test_public_data_objects_have_no_tenant_or_store_binding(vo: type) -> None:
    names = {f.name for f in dataclasses.fields(vo)}
    assert not (names & _TENANT_BOUND_FIELDS), f"{vo.__name__} 가 매장 식별 열을 가진다"
    assert vo.__dataclass_params__.frozen  # type: ignore[attr-defined]


def test_kstartup_with_every_field_needs_no_review() -> None:
    assert _kstartup().needs_review == ()


def test_kstartup_converts_to_a_global_catalog_row() -> None:
    catalog = _kstartup().to_grant_catalog(source_url="https://apis.data.go.kr/x")
    assert isinstance(catalog, GrantCatalog)
    assert catalog.tenant_id is None
    assert catalog.external_id == "kstartup-174000"  # 원천 접두로 번호 공간을 나눈다
    assert catalog.title == "예비창업패키지"
    assert catalog.field == "사업화"
    assert catalog.apply_end == "20261031"
    assert catalog.detail_url == "https://www.k-startup.go.kr/x"
    assert catalog.requirements is None  # 자격 요건은 읽지 않았다. 지어내지 않는다.


def test_kstartup_missing_fields_are_flagged_not_dropped() -> None:
    item = _kstartup(
        announcement_id=None,
        title=None,
        apply_start=None,
        apply_end=None,
        region=None,
        support_category=None,
        target=None,
        detail_url=None,
        recruiting=None,
    )
    assert item.needs_review == ("announcement_id", "title", "apply_end", "detail_url")
    catalog = item.to_grant_catalog(source_url="https://apis.data.go.kr/x")
    # 행은 남고, 비어 있는 값은 빈 문자열이나 None 으로 둔다. 값을 지어내지 않는다.
    assert catalog.external_id.startswith("kstartup-unkeyed-")
    assert catalog.title == ""
    assert catalog.apply_end is None


def test_unkeyed_catalog_id_is_stable_for_the_same_content() -> None:
    def make(title: str = "제목만 있는 공고") -> KStartupAnnouncement:
        return _kstartup(announcement_id=None, title=title, detail_url=None)

    first = make().to_grant_catalog(source_url="u")
    second = make().to_grant_catalog(source_url="u")
    assert first.external_id == second.external_id  # 재수집해도 중복 적재가 생기지 않는다
    other = make("다른 공고").to_grant_catalog(source_url="u")
    assert other.external_id != first.external_id


def test_commercial_store_flags_missing_location_and_industry() -> None:
    complete = CommercialStore(
        business_id="MA1",
        name="가게",
        industry_large="음식",
        industry_medium="한식",
        industry_small="백반",
        longitude=127.0,
        latitude=37.5,
        sigungu_code="11680",
        road_address="서울 강남구",
    )
    assert complete.needs_review == ()
    partial = CommercialStore(
        business_id=None,
        name="가게",
        industry_large=None,
        industry_medium=None,
        industry_small=None,
        longitude=None,
        latitude=None,
        sigungu_code=None,
        road_address=None,
    )
    assert set(partial.needs_review) == {"business_id", "industry_large", "longitude", "latitude"}


def _trade(**overrides: object) -> CommercialTrade:
    base: dict[str, object] = {
        "lawd_code": "11680",
        "legal_dong": "역삼동",
        "jibun": "123",
        "land_use": None,
        "building_use": None,
        "building_type": None,
        "build_year": 2001,
        "deal_date": "2026-09-15",
        "floor": 3,
        "land_area_m2": 100.0,
        "building_area_m2": 250.5,
        "deal_amount_man_won": 120_000,
        "canceled": False,
    }
    base.update(overrides)
    return CommercialTrade(**base)  # type: ignore[arg-type]


def test_commercial_trade_flags_missing_amount_area_and_date() -> None:
    trade = _trade(deal_date=None, building_area_m2=None, deal_amount_man_won=None, build_year=None)
    assert set(trade.needs_review) == {"deal_date", "building_area_m2", "deal_amount_man_won"}
    assert trade.deal_amount_krw is None


def test_commercial_trade_converts_man_won_to_krw() -> None:
    trade = _trade()
    assert trade.deal_amount_krw == 1_200_000_000
    assert trade.needs_review == ()


def test_forecast_slot_flags_missing_core_categories() -> None:
    slot = ForecastSlot(
        fcst_date="20261010",
        fcst_time="1200",
        temperature_c=None,
        precipitation_prob_pct=30,
        sky=None,
        precipitation_type=None,
    )
    assert set(slot.needs_review) == {"temperature_c", "sky"}


def test_page_reports_whether_more_pages_remain() -> None:
    page: OpenDataPage[int] = OpenDataPage(items=(1, 2), total_count=5, page_no=1, num_of_rows=2)
    assert page.degraded is False
    assert page.has_more
    last: OpenDataPage[int] = OpenDataPage(items=(5,), total_count=5, page_no=3, num_of_rows=2)
    assert not last.has_more
