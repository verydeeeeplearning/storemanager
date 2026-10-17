"""data.go.kr 공통 transport 계약 - 오류 분류, 재시도, 캐시, 키 처리 (연동 백로그 L6).

K-Startup 드라이버를 통해 공통 경로를 검증한다. 원천별 필드 매핑은 원천별 시험이 맡는다.
"""

from __future__ import annotations

import httpx
import pytest
from src.domain.errors import DriverError
from src.domain.errors.open_data import OpenDataBlockedError, OpenDataTransientError
from src.infrastructure.drivers.base import BaseDriver, DriverRequest, DriverResponse
from src.infrastructure.drivers.data_go_kr import (
    DATA_GO_KR_HOST,
    DATA_GO_KR_KEY_PARAM,
    DataGoKrClassifyingTransport,
    normalize_service_key,
)
from src.infrastructure.drivers.kstartup import KStartupDriver

from test.builders import make_policy
from test.support.data_go_kr_fakes import (
    CRED,
    POLICY,
    Recorder,
    gateway_error_xml,
    json_response,
    make_base,
    xml_response,
)


def _ok_body() -> dict:
    return {
        "currentCount": 1,
        "data": [{"pbanc_sn": 1, "biz_pbanc_nm": "공고", "pbanc_rcpt_end_dt": "20261231"}],
        "matchCount": 1,
        "page": 1,
        "perPage": 10,
        "totalCount": 1,
    }


def _fetch(driver: KStartupDriver):
    return driver.fetch_page(credential_ref=CRED, page=1, rows=10, policy=POLICY)


def _driver(handler, rec: Recorder | None = None, **kw) -> tuple[KStartupDriver, Recorder]:
    recorder = rec or Recorder()
    return KStartupDriver(base=make_base(handler, recorder), **kw), recorder


def test_permanent_key_errors_are_blocked_without_retry_or_cache() -> None:
    driver, rec = _driver(
        lambda _r: xml_response(gateway_error_xml("30", "SERVICE_KEY_IS_NOT_REGISTERED_ERROR"))
    )
    with pytest.raises(OpenDataBlockedError) as caught:
        _fetch(driver)
    assert caught.value.code == "30"
    assert caught.value.reason == "key_not_registered"
    assert rec.calls == 1  # 영구 차단은 재시도하지 않는다
    assert driver.base.cache == {}  # 오류 본문이 캐시에 남지 않는다


def test_json_envelope_errors_are_classified_too() -> None:
    body = {"response": {"header": {"resultCode": "12", "resultMsg": "NO_OPENAPI_SERVICE_ERROR"}}}
    driver, _ = _driver(lambda _r: json_response(body))
    with pytest.raises(OpenDataBlockedError) as caught:
        _fetch(driver)
    assert caught.value.reason == "service_gone"


def test_flat_result_code_errors_are_classified() -> None:
    driver, _ = _driver(lambda _r: json_response({"resultCode": "30", "errMsg": "NOT_REGISTERED"}))
    with pytest.raises(OpenDataBlockedError):
        _fetch(driver)


def test_daily_quota_is_transient_with_next_day_scope_and_one_call() -> None:
    driver, rec = _driver(
        lambda _r: xml_response(
            gateway_error_xml("22", "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR")
        )
    )
    with pytest.raises(OpenDataTransientError) as caught:
        _fetch(driver)
    assert caught.value.retry_scope == "next_day"
    assert caught.value.reason == "daily_quota_exceeded"
    assert rec.calls == 1  # 같은 날 재시도는 거절만 되풀이한다


def test_per_second_limit_recovers_after_backoff() -> None:
    answers = iter(
        [
            xml_response(
                gateway_error_xml(
                    "23", "LIMITED_NUMBER_OF_SERVICE_REQUESTS_PER_SECOND_EXCEEDS_ERROR"
                )
            ),
            json_response(_ok_body()),
        ]
    )
    driver, rec = _driver(lambda _r: next(answers))
    page = _fetch(driver)
    assert page.total_count == 1
    assert rec.calls == 2
    assert rec.sleeps  # 백오프를 실제로 거쳤다


def test_persistent_service_error_surfaces_as_a_typed_transient_error() -> None:
    driver, rec = _driver(lambda _r: xml_response(gateway_error_xml("05", "SERVICETIMEOUT_ERROR")))
    with pytest.raises(OpenDataTransientError) as caught:
        _fetch(driver)
    assert caught.value.code == "05"
    assert caught.value.reason == "service_error"
    assert rec.calls == 3  # 기본 재시도 2회


@pytest.mark.parametrize("status", [500, 502, 503, 429])
def test_http_failures_are_transient_after_retries(status: int) -> None:
    driver, rec = _driver(lambda _r: httpx.Response(status, text="down"))
    with pytest.raises(OpenDataTransientError) as caught:
        _fetch(driver)
    assert caught.value.code == f"HTTP_{status}"
    assert rec.calls == 3


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_http_client_errors_are_blocked(status: int) -> None:
    driver, rec = _driver(lambda _r: httpx.Response(status, text="no"))
    with pytest.raises(OpenDataBlockedError) as caught:
        _fetch(driver)
    assert caught.value.code == f"HTTP_{status}"
    assert rec.calls == 1


def test_client_error_with_a_gateway_envelope_keeps_the_gateway_reason() -> None:
    driver, _ = _driver(
        lambda _r: xml_response(gateway_error_xml("31", "DEADLINE_HAS_EXPIRED_ERROR"), status=401)
    )
    with pytest.raises(OpenDataBlockedError) as caught:
        _fetch(driver)
    assert caught.value.reason == "key_expired"


def test_timeout_is_transient() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    driver, rec = _driver(boom)
    with pytest.raises(OpenDataTransientError) as caught:
        _fetch(driver)
    assert caught.value.code == "TIMEOUT"
    assert rec.calls == 3


def test_html_maintenance_page_is_transient_invalid_response() -> None:
    driver, _ = _driver(lambda _r: httpx.Response(200, text="<html><body>점검 중</body></html>"))
    with pytest.raises(OpenDataTransientError) as caught:
        _fetch(driver)
    assert caught.value.code == "INVALID_RESPONSE"


def test_doctype_in_xml_is_refused_as_unsafe() -> None:
    hostile = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><response>&a;</response>'
    driver, _ = _driver(lambda _r: xml_response(hostile))
    with pytest.raises(OpenDataBlockedError) as caught:
        _fetch(driver)
    assert caught.value.reason == "unsafe_xml"


def test_stale_cache_degrades_instead_of_failing() -> None:
    state = {"up": True}

    def handler(_r: httpx.Request) -> httpx.Response:
        return json_response(_ok_body()) if state["up"] else httpx.Response(503, text="down")

    driver, _ = _driver(handler)
    fresh = _fetch(driver)
    assert fresh.degraded is False
    state["up"] = False
    stale = _fetch(driver)
    assert stale.degraded is True  # 낡은 데이터를 신선한 것처럼 내보내지 않는다
    assert stale.items == fresh.items


def test_quota_error_after_success_does_not_overwrite_the_cache() -> None:
    answers = iter(
        [
            json_response(_ok_body()),
            xml_response(
                gateway_error_xml("22", "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR")
            ),
        ]
    )
    driver, _ = _driver(lambda _r: next(answers))
    _fetch(driver)
    cached = dict(driver.base.cache)
    with pytest.raises(OpenDataTransientError):
        _fetch(driver)
    assert driver.base.cache == cached


def test_local_daily_quota_guard_blocks_before_the_network() -> None:
    driver, rec = _driver(lambda _r: json_response(_ok_body()), daily_quota=1)
    _fetch(driver)
    with pytest.raises(OpenDataTransientError) as caught:
        _fetch(driver)
    assert caught.value.code == "LOCAL_QUOTA"
    assert caught.value.retry_scope == "next_day"
    assert rec.calls == 1


def test_egress_without_the_host_is_refused_as_a_plain_driver_error() -> None:
    driver, rec = _driver(lambda _r: json_response(_ok_body()))
    other = make_policy(provider_allowlist=("www.bizinfo.go.kr",))
    with pytest.raises(DriverError) as caught:
        driver.fetch_page(credential_ref=CRED, page=1, rows=10, policy=other)
    assert not isinstance(caught.value, OpenDataTransientError)
    assert rec.calls == 0


def test_missing_policy_is_fail_closed() -> None:
    driver, rec = _driver(lambda _r: json_response(_ok_body()))
    with pytest.raises(DriverError):
        driver.fetch_page(credential_ref=CRED, page=1, rows=10, policy=None)
    assert rec.calls == 0


def test_raw_key_is_refused_by_the_credential_invariant() -> None:
    driver, rec = _driver(lambda _r: json_response(_ok_body()))
    with pytest.raises(DriverError):
        driver.fetch_page(credential_ref="RAW-KEY-VALUE", page=1, rows=10, policy=POLICY)
    assert rec.calls == 0


def test_driver_requires_the_classifying_transport() -> None:
    plain = BaseDriver(transport=lambda _r: DriverResponse(200, {}))
    with pytest.raises(TypeError):
        KStartupDriver(base=plain)


def test_classifying_transport_passes_the_decoded_body_downstream() -> None:
    def inner(_request: DriverRequest) -> DriverResponse:
        return DriverResponse(200, '{"data": []}')

    transport = DataGoKrClassifyingTransport(inner)
    response = transport(DriverRequest(target_host=DATA_GO_KR_HOST))
    assert response.body == {"data": []}  # 문자열로 온 JSON 도 한 번만 해석한다


def test_a_body_without_any_known_envelope_is_an_invalid_response() -> None:
    # 모르는 모양을 빈 결과로 읽으면 '데이터 없음'이라는 거짓 정상이 된다.
    driver, _ = _driver(lambda _r: json_response({"unexpected": True}))
    with pytest.raises(OpenDataTransientError) as caught:
        _fetch(driver)
    assert caught.value.code == "INVALID_RESPONSE"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("abc+def/ghi==", "abc+def/ghi=="),  # 디코딩 키는 그대로 둔다
        (" abc%2Bdef%2Fghi%3D%3D ", "abc+def/ghi=="),  # 인코딩 키는 풀어 이중 인코딩을 막는다
    ],
)
def test_service_key_normalization(raw: str | None, expected: str | None) -> None:
    assert normalize_service_key(raw) == expected


def test_key_param_name_is_a_single_constant() -> None:
    assert DATA_GO_KR_KEY_PARAM == "serviceKey"
