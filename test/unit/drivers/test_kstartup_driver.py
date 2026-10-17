"""K-Startup 사업 공고 드라이버 계약 (연동 백로그 L6 / F030).

응답 필드 이름은 제3자 문서(NomaDamas/k-skill)와 공식 서비스 페이지의 부분 정보에서 가져온
것이며, 공식 명세 전체는 확인하지 못했다. 라이브 시험(`test_data_go_kr_live.py`)이 확정한다.
"""

from __future__ import annotations

import httpx
from src.domain.value_objects.open_data import KStartupAnnouncement
from src.infrastructure.drivers.kstartup import (
    KSTARTUP_API_URL,
    KSTARTUP_PATH,
    KStartupDriver,
    map_kstartup_item,
)

from test.support.data_go_kr_fakes import (
    CRED,
    POLICY,
    Recorder,
    json_response,
    make_base,
)

_FULL = {
    "pbanc_sn": 174000,
    "biz_pbanc_nm": "2026년 예비창업패키지 모집",
    "intg_pbanc_biz_nm": "예비창업패키지",
    "supt_biz_clsfc": "사업화",
    "supt_regin": "서울",
    "aply_trgt": "예비창업자",
    "pbanc_rcpt_bgng_dt": "20261001",
    "pbanc_rcpt_end_dt": "20261031",
    "detl_pg_url": "https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do?pbancSn=174000",
    "rcrt_prgs_yn": "Y",
    "pbanc_ntrp_nm": "창업진흥원",
}


def _page(rows: list, *, total: int, page: int = 1, per_page: int = 10) -> dict:
    return {
        "currentCount": len(rows),
        "data": rows,
        "matchCount": total,
        "page": page,
        "perPage": per_page,
        "totalCount": total,
    }


def _driver(handler, rec: Recorder | None = None, **kw) -> KStartupDriver:
    return KStartupDriver(base=make_base(handler, rec or Recorder()), **kw)


def test_full_item_maps_without_review_flags() -> None:
    item = map_kstartup_item(_FULL)
    assert item.announcement_id == "174000"  # 숫자로 와도 문자열로 통일한다
    assert item.title == "2026년 예비창업패키지 모집"
    assert item.apply_start == "20261001"
    assert item.apply_end == "20261031"
    assert item.region == "서울"
    assert item.support_category == "사업화"
    assert item.target == "예비창업자"
    assert item.recruiting is True
    assert item.organization == "창업진흥원"
    assert item.needs_review == ()


def test_title_falls_back_to_the_integrated_business_name() -> None:
    raw = {k: v for k, v in _FULL.items() if k != "biz_pbanc_nm"}
    assert map_kstartup_item(raw).title == "예비창업패키지"


def test_blank_strings_count_as_missing_and_row_is_kept() -> None:
    item = map_kstartup_item({"pbanc_sn": "  ", "biz_pbanc_nm": "공고", "pbanc_rcpt_end_dt": ""})
    assert item.title == "공고"
    assert item.announcement_id is None
    assert item.apply_end is None
    assert set(item.needs_review) == {"announcement_id", "apply_end", "detail_url"}


def test_recruiting_flag_values() -> None:
    assert map_kstartup_item({**_FULL, "rcrt_prgs_yn": "N"}).recruiting is False
    assert map_kstartup_item({**_FULL, "rcrt_prgs_yn": "?"}).recruiting is None
    without = {k: v for k, v in _FULL.items() if k != "rcrt_prgs_yn"}
    assert map_kstartup_item(without).recruiting is None


def test_catalog_source_url_points_at_the_api_not_the_key() -> None:
    catalog = map_kstartup_item(_FULL).to_grant_catalog(source_url=KSTARTUP_API_URL)
    assert catalog.source_url == KSTARTUP_API_URL
    assert "serviceKey" not in catalog.source_url
    assert catalog.operating_inst == "창업진흥원"
    assert catalog.tenant_id is None


def test_fetch_page_builds_the_documented_request() -> None:
    rec = Recorder()
    driver = _driver(lambda _r: json_response(_page([_FULL], total=1)), rec)
    page = driver.fetch_page(credential_ref=CRED, page=2, rows=50, policy=POLICY)
    request = rec.requests[0]
    assert request.url.host == "apis.data.go.kr"
    assert request.url.path == KSTARTUP_PATH
    assert rec.params() == {"page": "2", "perPage": "50", "returnType": "json"}
    assert page.page_no == 2
    assert page.num_of_rows == 50
    assert [i.announcement_id for i in page.items] == ["174000"]


def test_empty_result_is_a_valid_empty_page() -> None:
    driver = _driver(lambda _r: json_response(_page([], total=0)))
    page = driver.fetch_page(credential_ref=CRED, page=1, rows=10, policy=POLICY)
    assert page.items == ()
    assert page.total_count == 0
    assert not page.has_more
    assert page.degraded is False


def test_total_count_falls_back_to_match_count_then_row_count() -> None:
    body = {"data": [_FULL], "matchCount": 7}
    driver = _driver(lambda _r: json_response(body))
    assert driver.fetch_page(credential_ref=CRED, page=1, rows=10, policy=POLICY).total_count == 7
    body2 = {"data": [_FULL]}
    driver2 = _driver(lambda _r: json_response(body2))
    assert driver2.fetch_page(credential_ref=CRED, page=1, rows=10, policy=POLICY).total_count == 1


def test_gateway_style_envelope_is_also_accepted() -> None:
    body = {
        "response": {
            "header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
            "body": {"items": [_FULL], "totalCount": 1, "pageNo": 1, "numOfRows": 10},
        }
    }
    driver = _driver(lambda _r: json_response(body))
    page = driver.fetch_page(credential_ref=CRED, page=1, rows=10, policy=POLICY)
    assert len(page.items) == 1


def test_unreadable_rows_are_counted_not_silently_dropped() -> None:
    driver = _driver(lambda _r: json_response(_page([_FULL, None, "garbage", 7], total=4)))
    page = driver.fetch_page(credential_ref=CRED, page=1, rows=10, policy=POLICY)
    assert len(page.items) == 1
    assert page.unreadable_rows == 3


def test_rows_with_missing_fields_stay_in_the_page() -> None:
    sparse = {"biz_pbanc_nm": "제목만"}
    driver = _driver(lambda _r: json_response(_page([sparse], total=1)))
    page = driver.fetch_page(credential_ref=CRED, page=1, rows=10, policy=POLICY)
    assert len(page.items) == 1
    assert page.items[0].needs_review == ("announcement_id", "apply_end", "detail_url")


def test_fetch_all_walks_pages_until_the_total_is_covered() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        rows = {
            1: [{**_FULL, "pbanc_sn": 1}, {**_FULL, "pbanc_sn": 2}],
            2: [{**_FULL, "pbanc_sn": 3}],
        }[page]
        return json_response(_page(rows, total=3, page=page, per_page=2))

    rec = Recorder()
    driver = _driver(handler, rec)
    result = driver.fetch_all(credential_ref=CRED, rows=2, policy=POLICY)
    assert [i.announcement_id for i in result.items] == ["1", "2", "3"]
    assert result.total_count == 3
    assert rec.calls == 2
    assert driver.calls_today == 2


def test_fetch_all_stops_on_an_empty_page_even_if_total_claims_more() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        rows = [_FULL] if page == 1 else []
        return json_response(_page(rows, total=99, page=page))

    rec = Recorder()
    result = _driver(handler, rec).fetch_all(credential_ref=CRED, rows=1, policy=POLICY)
    assert len(result.items) == 1
    assert rec.calls == 2


def test_fetch_all_respects_max_pages() -> None:
    rec = Recorder()
    driver = _driver(lambda _r: json_response(_page([_FULL], total=100)), rec)
    result = driver.fetch_all(credential_ref=CRED, rows=1, max_pages=3, policy=POLICY)
    assert rec.calls == 3
    assert len(result.items) == 3


def test_a_stale_page_is_marked_degraded() -> None:
    state = {"calls": 0}

    def handler(_r: httpx.Request) -> httpx.Response:
        state["calls"] += 1
        if state["calls"] == 1:
            return json_response(_page([_FULL], total=2, per_page=1))
        return httpx.Response(503, text="down")

    driver = _driver(handler)
    # 첫 호출이 캐시를 채우고, 같은 쪽을 다시 받을 때 상류가 죽어 있으면 캐시로 대신한다.
    first = driver.fetch_page(credential_ref=CRED, page=1, rows=1, policy=POLICY)
    assert first.degraded is False
    stale = driver.fetch_page(credential_ref=CRED, page=1, rows=1, policy=POLICY)
    assert stale.degraded is True


def test_announcement_type_is_exported() -> None:
    assert isinstance(map_kstartup_item(_FULL), KStartupAnnouncement)
