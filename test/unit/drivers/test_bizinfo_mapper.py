"""Bizinfo API mapper contract.

PLAN: PLAN_02 Phase 3 · PLAN_04 MON-03
GREEN: bizinfoApi.do item → GrantCatalog 정규화(전역 tenant_id=None, 신청기간 분리, 상세URL 절대화).
"""

from src.infrastructure.drivers.bizinfo import map_bizinfo_item


def test_bizinfo_response_maps_to_grant_catalog_fields():
    raw = {
        "pblancId": "PBLN_000000000099999",
        "pblancNm": "2026 소상공인 디지털 전환 지원",
        "polyBizSecd": "금융",
        "jrsdInsttNm": "중소벤처기업부",
        "excInsttNm": "소상공인시장진흥공단",
        "rceptInstNm": "지역센터",
        "reqstBeginEndDe": "20260101 ~ 20260215",
        "creatPnttm": "2025-12-20 09:00:00",
        "pblancUrl": "/uss/rss/bizinfoApi.do?pblancId=PBLN_000000000099999",
    }
    g = map_bizinfo_item(raw)
    assert g.external_id == "PBLN_000000000099999"
    assert g.title == "2026 소상공인 디지털 전환 지원"
    assert g.field == "금융"
    assert g.apply_start == "20260101"
    assert g.apply_end == "20260215"
    assert g.supervising_inst == "중소벤처기업부"
    assert g.operating_inst == "소상공인시장진흥공단"
    assert g.receiving_inst == "지역센터"
    assert g.registered_at == "2025-12-20 09:00:00"
    assert g.detail_url == (
        "https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do?pblancId=PBLN_000000000099999"
    )
    assert g.tenant_id is None  # 전역 카탈로그
    assert g.source_url  # 출처 기록


def test_bizinfo_period_edge_cases_and_missing_fields():
    # 기간 미기재 → (None, None), 누락 필드 → None/빈값, 안전 매핑.
    g = map_bizinfo_item({"pblancNm": "상시 모집"})
    assert g.apply_start is None
    assert g.apply_end is None
    assert g.external_id == ""
    assert g.detail_url is None
    assert g.supervising_inst is None

    # 종료일 없는 기간("시작 ~") → 시작만.
    g2 = map_bizinfo_item({"reqstBeginEndDe": "20260101 ~ "})
    assert g2.apply_start == "20260101"
    assert g2.apply_end is None
