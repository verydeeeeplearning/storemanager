"""data.go.kr 게이트웨이 오류 코드 분류 - 순수 도메인 (연동 백로그 L6).

코드표 출처는 공공데이터포털 오픈API 에러코드 안내(2026-10-10 조회)다. 기상청 계열의 `02`(DB
오류), `03`(NODATA), `21`은 포털 표에 없어 기상청 공개 설명을 따랐고 추정이다.

## 분류 원칙

- 키 미승인, 만료, 허용되지 않은 IP, 잘못된 요청은 영구 차단이다. 같은 요청을 다시 보내도 같은
  거절이 돌아온다.
- 서비스 오류, 시간 초과, 호출 한도는 일시 장애다. 다만 일 한도(`22`)는 같은 날 재시도하면 거절만
  되풀이하므로 `retry_now=False` 로 두고, 초당 한도(`23`)는 잠시 뒤 풀리므로 `retry_now=True` 다.
- 코드 `20` 은 세 가지 뜻(키 없음, 접근 거부, 권한 거부)에 공통으로 쓰인다. 이름이 있으면 이름으로
  가른다.
- 모르는 코드는 영구 차단으로 닫고 `unknown_code` 라고 밝힌다. 일시 장애로 추정해 재시도를
  권하는 것보다, 사람이 코드를 보게 하는 편이 안전하다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from src.domain.errors.open_data import RetryScope

OK_CODES: frozenset[str] = frozenset({"00", "0", "000"})
NO_DATA_CODES: frozenset[str] = frozenset({"03"})


@dataclass(frozen=True)
class GatewayErrorClass:
    kind: Literal["transient", "blocked"]
    reason: str
    retry_scope: RetryScope = "unknown"
    retry_now: bool = False


def is_ok_code(code: str | None) -> bool:
    return code is not None and code.strip() in OK_CODES


def is_no_data_code(code: str | None) -> bool:
    return code is not None and code.strip() in NO_DATA_CODES


def _blocked(reason: str) -> GatewayErrorClass:
    return GatewayErrorClass(kind="blocked", reason=reason)


_SERVICE_ERROR = GatewayErrorClass(
    kind="transient", reason="service_error", retry_scope="seconds", retry_now=True
)

_BY_NAME: dict[str, GatewayErrorClass] = {
    "SERVICE_KEY_IS_NOT_REGISTERED_ERROR": _blocked("key_not_registered"),
    "DEADLINE_HAS_EXPIRED_ERROR": _blocked("key_expired"),
    "UNREGISTERED_IP_ERROR": _blocked("ip_not_registered"),
    "SERVICE_KEY_IS_NULL": _blocked("key_missing"),
    "SERVICE_ACCESS_DENIED_ERROR": _blocked("access_denied"),
    "PERMISSION_DENIED": _blocked("access_denied"),
    "BLACKLIST_IP_ACCESS_ERROR": _blocked("ip_blocked"),
    "NO_OPENAPI_SERVICE_ERROR": _blocked("service_gone"),
    "INVALID_REQUEST_PARAMETER_ERROR": _blocked("invalid_request"),
    "NO_MANDATORY_REQUEST_PARAMETERS_ERROR": _blocked("invalid_request"),
    "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR": GatewayErrorClass(
        kind="transient", reason="daily_quota_exceeded", retry_scope="next_day", retry_now=False
    ),
    "LIMITED_NUMBER_OF_SERVICE_REQUESTS_PER_SECOND_EXCEEDS_ERROR": GatewayErrorClass(
        kind="transient", reason="per_second_limit", retry_scope="seconds", retry_now=True
    ),
    "APPLICATION_ERROR": _SERVICE_ERROR,
    "DB_ERROR": _SERVICE_ERROR,
    "HTTP_ERROR": _SERVICE_ERROR,
    "SERVICETIMEOUT_ERROR": _SERVICE_ERROR,
}

_BY_CODE: dict[str, GatewayErrorClass] = {
    "01": _SERVICE_ERROR,
    "02": _SERVICE_ERROR,
    "04": _SERVICE_ERROR,
    "05": _SERVICE_ERROR,
    "10": _blocked("invalid_request"),
    "11": _blocked("invalid_request"),
    "12": _blocked("service_gone"),
    "20": _blocked("access_denied"),
    "21": GatewayErrorClass(
        kind="transient", reason="key_temporarily_disabled", retry_scope="unknown", retry_now=False
    ),
    "22": _BY_NAME["LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR"],
    "23": _BY_NAME["LIMITED_NUMBER_OF_SERVICE_REQUESTS_PER_SECOND_EXCEEDS_ERROR"],
    "29": _blocked("ip_blocked"),
    "30": _blocked("key_not_registered"),
    "31": _blocked("key_expired"),
    "32": _blocked("ip_not_registered"),
    "33": _blocked("access_denied"),
}


def _normalize_name(message: str | None) -> str:
    return (message or "").strip().upper().replace(" ", "_")


def classify_gateway_error(code: str | None, message: str | None = None) -> GatewayErrorClass:
    """게이트웨이 오류를 일시 장애와 영구 차단으로 가른다. 이름이 코드보다 먼저다."""
    by_name = _BY_NAME.get(_normalize_name(message))
    if by_name is not None:
        return by_name
    by_code = _BY_CODE.get((code or "").strip())
    if by_code is not None:
        return by_code
    return _blocked("unknown_code")
