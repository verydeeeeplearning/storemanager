"""data.go.kr 게이트웨이 오류 코드 분류 계약 (연동 백로그 L6).

일시 장애와 영구 차단을 가르는 규칙의 정본이다. 호출자가 할 일이 정반대이기 때문이다.
일시 장애는 기다리면 풀리고, 영구 차단은 운영자가 키나 신청이나 요청을 고쳐야 풀린다.
코드표는 data.go.kr 오픈API 에러코드 안내(2026-10-10 조회)를 따른다.
"""

from __future__ import annotations

import pytest
from src.domain.errors import DriverError
from src.domain.errors.open_data import (
    OpenDataApiError,
    OpenDataBlockedError,
    OpenDataTransientError,
)
from src.domain.services.open_data_codes import (
    classify_gateway_error,
    is_no_data_code,
    is_ok_code,
)


def test_error_types_are_driver_errors_so_existing_handlers_keep_working() -> None:
    assert issubclass(OpenDataApiError, DriverError)
    assert issubclass(OpenDataTransientError, OpenDataApiError)
    assert issubclass(OpenDataBlockedError, OpenDataApiError)
    # 두 종류는 서로의 하위 형이 아니다. 하나를 잡는 호출자가 다른 하나를 삼키면 안 된다.
    assert not issubclass(OpenDataTransientError, OpenDataBlockedError)
    assert not issubclass(OpenDataBlockedError, OpenDataTransientError)


def test_errors_carry_code_reason_and_retry_scope_without_the_key() -> None:
    transient = OpenDataTransientError(
        "일일 한도", code="22", reason="daily_quota_exceeded", retry_scope="next_day"
    )
    assert transient.code == "22"
    assert transient.reason == "daily_quota_exceeded"
    assert transient.retry_scope == "next_day"
    blocked = OpenDataBlockedError("키 미등록", code="30", reason="key_not_registered")
    assert blocked.code == "30"
    assert blocked.reason == "key_not_registered"


@pytest.mark.parametrize("code", ["00", "0", "000"])
def test_ok_codes(code: str) -> None:
    assert is_ok_code(code)
    assert not is_no_data_code(code)


def test_no_data_code_is_not_an_error() -> None:
    # 기상청은 결과가 없을 때 03 NODATA_ERROR 를 준다. 이것은 빈 결과이지 장애가 아니다.
    assert is_no_data_code("03")
    assert not is_ok_code("03")


@pytest.mark.parametrize(
    ("code", "message", "reason"),
    [
        ("30", "SERVICE_KEY_IS_NOT_REGISTERED_ERROR", "key_not_registered"),
        ("31", "DEADLINE_HAS_EXPIRED_ERROR", "key_expired"),
        ("32", "UNREGISTERED_IP_ERROR", "ip_not_registered"),
        ("20", "SERVICE_KEY_IS_NULL", "key_missing"),
        ("20", "SERVICE ACCESS DENIED ERROR", "access_denied"),
        ("20", "SERVICE_ACCESS_DENIED_ERROR", "access_denied"),
        ("29", "BLACKLIST_IP_ACCESS_ERROR", "ip_blocked"),
        ("12", "NO_OPENAPI_SERVICE_ERROR", "service_gone"),
        ("10", "INVALID_REQUEST_PARAMETER_ERROR", "invalid_request"),
        ("11", "NO_MANDATORY_REQUEST_PARAMETERS_ERROR", "invalid_request"),
    ],
)
def test_permanent_blocks(code: str, message: str, reason: str) -> None:
    verdict = classify_gateway_error(code, message)
    assert verdict.kind == "blocked"
    assert verdict.reason == reason
    assert not verdict.retry_now


def test_daily_quota_is_transient_but_not_retried_now() -> None:
    verdict = classify_gateway_error("22", "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR")
    assert verdict.kind == "transient"
    assert verdict.reason == "daily_quota_exceeded"
    assert verdict.retry_scope == "next_day"
    # 같은 날 다시 호출해도 같은 거절이 돌아온다. 재시도는 호출 수만 늘린다.
    assert not verdict.retry_now


def test_per_second_limit_is_transient_and_retried_with_backoff() -> None:
    verdict = classify_gateway_error(
        "23", "LIMITED_NUMBER_OF_SERVICE_REQUESTS_PER_SECOND_EXCEEDS_ERROR"
    )
    assert verdict.kind == "transient"
    assert verdict.retry_scope == "seconds"
    assert verdict.retry_now


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("01", "APPLICATION_ERROR"),
        ("02", "DB_ERROR"),
        ("04", "HTTP_ERROR"),
        ("05", "SERVICETIMEOUT_ERROR"),
    ],
)
def test_service_errors_are_transient_and_retried(code: str, message: str) -> None:
    verdict = classify_gateway_error(code, message)
    assert verdict.kind == "transient"
    assert verdict.reason == "service_error"
    assert verdict.retry_now


def test_name_wins_over_a_shared_code() -> None:
    # 코드 20 은 세 가지 뜻이 있다. 이름이 있으면 이름으로 가른다.
    assert classify_gateway_error("20", "SERVICE_KEY_IS_NULL").reason == "key_missing"
    assert classify_gateway_error("20", None).reason == "access_denied"
    # 코드가 비어 있어도 이름만으로 분류된다.
    assert classify_gateway_error(None, "SERVICE_KEY_IS_NOT_REGISTERED_ERROR").kind == "blocked"
    assert (
        classify_gateway_error(None, "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR").kind
        == "transient"
    )


def test_unknown_code_fails_closed_as_blocked_and_says_so() -> None:
    verdict = classify_gateway_error("97", "SOMETHING_NEW")
    assert verdict.kind == "blocked"
    assert verdict.reason == "unknown_code"
    assert not verdict.retry_now
