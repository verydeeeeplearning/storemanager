"""K-Startup 을 공고 수집(F030)의 두 번째 원천으로 연결한다 (연동 백로그 L6).

드라이버는 고정 응답 대역이고 저장소는 메모리 대역이다. 확인하는 것은 조립 규칙이다.
읽지 못한 필드가 있는 공고는 버리지 않고 낮은 신뢰도로 적재해 초안 생성을 막는다.
"""

from __future__ import annotations

import httpx
import pytest
from src.domain.errors.open_data import OpenDataBlockedError
from src.domain.value_objects.grant_source import GRANT_SOURCES, can_generate_draft
from src.infrastructure.composition.open_data import (
    build_data_go_kr_egress_policy,
    build_kstartup_driver,
    ingest_kstartup_grants,
)
from src.infrastructure.drivers.kstartup import KStartupDriver

from test.fakes import FakeTenantScope, InMemoryStateRepository
from test.support.data_go_kr_fakes import json_response, make_base

_AT = "2026-10-10T00:00:00Z"
_SCOPE = FakeTenantScope("11111111-1111-1111-1111-111111111111")

_FULL = {
    "pbanc_sn": 1,
    "biz_pbanc_nm": "완전한 공고",
    "pbanc_rcpt_bgng_dt": "20261001",
    "pbanc_rcpt_end_dt": "20261031",
    "detl_pg_url": "https://www.k-startup.go.kr/1",
    "supt_biz_clsfc": "사업화",
}
_SPARSE = {"pbanc_sn": 2, "biz_pbanc_nm": "마감일 없는 공고", "detl_pg_url": "https://x/2"}


def _driver(rows: list, *, total: int | None = None) -> KStartupDriver:
    body = {"data": rows, "totalCount": len(rows) if total is None else total}
    return KStartupDriver(base=make_base(lambda _r: json_response(body)))


def _ingest(repo: InMemoryStateRepository, driver: KStartupDriver, **kw):
    return ingest_kstartup_grants(
        repo=repo, scope=_SCOPE, extracted_at=_AT, driver=driver, max_pages=1, **kw
    )


def test_complete_and_flagged_rows_are_both_ingested_with_different_confidence() -> None:
    repo = InMemoryStateRepository()
    report = _ingest(repo, _driver([_FULL, _SPARSE]))
    assert report.complete.inserted == 1
    assert report.flagged.inserted == 1
    assert report.flagged_ids == ("kstartup-2",)

    rows = {r["external_id"]: r for r in repo.query("grants_catalog", {}, _SCOPE)}
    assert set(rows) == {"kstartup-1", "kstartup-2"}
    spec = GRANT_SOURCES["kstartup"]
    assert rows["kstartup-1"]["confidence"] == pytest.approx(spec.base_confidence)
    assert rows["kstartup-2"]["confidence"] < spec.base_confidence
    assert all(r["source"] == "kstartup" and r["tenant_id"] is None for r in rows.values())


def test_flagged_rows_cannot_drive_a_draft() -> None:
    repo = InMemoryStateRepository()
    _ingest(repo, _driver([_FULL, _SPARSE]))
    rows = {r["external_id"]: r for r in repo.query("grants_catalog", {}, _SCOPE)}
    assert can_generate_draft(confidence=rows["kstartup-1"]["confidence"], stale=False)
    assert not can_generate_draft(confidence=rows["kstartup-2"]["confidence"], stale=False)


def test_a_second_run_inserts_nothing() -> None:
    repo = InMemoryStateRepository()
    driver = _driver([_FULL, _SPARSE])
    _ingest(repo, driver)
    again = _ingest(repo, driver)
    assert again.complete.inserted == 0
    assert again.flagged.inserted == 0
    assert len(repo.query("grants_catalog", {}, _SCOPE)) == 2


def test_report_carries_collection_health() -> None:
    repo = InMemoryStateRepository()
    report = _ingest(repo, _driver([_FULL, None, "junk"], total=3))
    assert report.unreadable_rows == 2
    assert report.degraded is False
    assert report.total_count == 3


def test_stale_collection_is_reported_as_degraded() -> None:
    state = {"up": True}

    def handler(_r: httpx.Request) -> httpx.Response:
        if state["up"]:
            return json_response({"data": [_FULL], "totalCount": 1})
        return httpx.Response(503, text="down")

    driver = KStartupDriver(base=make_base(handler))
    repo = InMemoryStateRepository()
    _ingest(repo, driver)
    state["up"] = False
    report = _ingest(repo, driver)
    assert report.degraded is True


def test_missing_key_fails_before_any_network_call() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return json_response({"data": [], "totalCount": 0})

    inner = _inner_transport(handler)
    driver = build_kstartup_driver(environ={}, inner=inner)
    with pytest.raises(OpenDataBlockedError) as caught:
        driver.fetch_page(
            credential_ref="cred://datagokr/serviceKey",
            page=1,
            rows=1,
            policy=build_data_go_kr_egress_policy(),
        )
    assert caught.value.reason == "key_missing"
    assert calls == []


def test_key_is_injected_as_the_decoded_service_key_parameter() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return json_response({"data": [], "totalCount": 0})

    driver = build_kstartup_driver(
        environ={"DATA_GO_KR_API_KEY": "abc%2Bdef%3D"}, inner=_inner_transport(handler)
    )
    driver.fetch_page(
        credential_ref="cred://datagokr/serviceKey",
        page=1,
        rows=1,
        policy=build_data_go_kr_egress_policy(),
    )
    assert seen[0].url.params["serviceKey"] == "abc+def="
    # 인코딩된 채로 한 번 더 인코딩되지 않았다.
    assert "%252B" not in str(seen[0].url)


def test_egress_policy_allows_only_the_gateway_host() -> None:
    policy = build_data_go_kr_egress_policy()
    assert policy.provider_allowlist == ("apis.data.go.kr",)


def _inner_transport(handler):
    from src.infrastructure.drivers.base import HttpxTransport

    return HttpxTransport(client=httpx.Client(transport=httpx.MockTransport(handler)))
