"""공공데이터포털(data.go.kr) 계열 드라이버 공통부 (연동 백로그 L6).

K-Startup, 소진공 상가정보, 국토부 실거래가, 기상청 단기예보는 모두 `apis.data.go.kr` 게이트웨이
뒤에 있고, 같은 서비스 키와 같은 오류 규약을 쓴다. 이 모듈이 그 공통부를 소유한다. 원천별 요청
파라미터와 필드 매핑은 원천별 모듈이 맡는다.

## 오류가 도착하는 모양

게이트웨이는 키나 한도 오류를 HTTP 200 과 XML(`OpenAPI_ServiceResponse`)로 돌려주는 일이 많고,
JSON 을 요청해도 그렇다. 원천이 직접 내는 오류는 `response.header.resultCode` 또는 최상위
`resultCode` 로 온다. `BaseDriver` 는 상태 코드만 보므로 이런 오류를 성공으로 읽고 캐시에 저장한 뒤
정규화기에 넘긴다. 그러면 오류 본문이 캐시에 남고, 빈 결과로 읽히거나 낡은 캐시로 되살아난다.
그래서 `DataGoKrClassifyingTransport` 가 `BaseDriver` 안쪽에서 본문을 먼저 판독해, 오류는 캐시에
닿기 전에 분류한다.

## 분류와 재시도

분류 규칙의 정본은 `domain/services/open_data_codes` 다. 영구 차단은 즉시
`OpenDataBlockedError` 로 올린다. 바로 재시도할 가치가 있는 일시 장애(서비스 오류, 초당 한도,
시간 초과, 5xx)는 `BaseDriver` 의 백오프 재시도에 맡기고, 재시도가 끝나도 실패하면 마지막
원인을 `OpenDataTransientError` 로 올린다. 일 한도처럼 같은 날 재시도해도 소용없는 일시 장애는
재시도 없이 바로 올린다. 낡은 캐시가 있으면 `BaseDriver` 가 오류 대신 캐시로 대신하고 결과의
`degraded` 가 참이 된다.

## 서비스 키

키는 `credential_ref` 로만 드라이버를 지난다. 실제 값은 composition 이
`CredentialInjectingTransport` 로 주입한다. 이 모듈의 오류 메시지와 속성에는 키 값을 싣지 않는다.
"""

from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import unquote

from src.domain.errors import DriverError, InvalidValue
from src.domain.errors.open_data import (
    OpenDataApiError,
    OpenDataBlockedError,
    OpenDataTransientError,
)
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.services.open_data_codes import (
    classify_gateway_error,
    is_no_data_code,
    is_ok_code,
)
from src.domain.value_objects.driver_data import DriverResult
from src.domain.value_objects.open_data import OpenDataPage
from src.infrastructure.drivers.base import (
    BaseDriver,
    DriverRequest,
    DriverResponse,
    Transport,
    TransportServerError,
    TransportTimeout,
)

DATA_GO_KR_HOST = "apis.data.go.kr"
"""egress allowlist 에 넣을 호스트. 조립과 드라이버가 같은 값을 쓰도록 공개한다."""
DATA_GO_KR_KEY_ENV = "DATA_GO_KR_API_KEY"
DATA_GO_KR_CRED_REF = "cred://datagokr/serviceKey"
DATA_GO_KR_ARG_KEY = "service_key"
"""`DriverRequest.arguments` 에서 credential_ref 를 담는 키."""
DATA_GO_KR_KEY_PARAM = "serviceKey"
"""게이트웨이가 읽는 서비스 키 쿼리 파라미터 이름(추정: 공식 예시는 `serviceKey`, 일부 제3자 코드는
`ServiceKey`). 라이브 시험이 확정한다. 이름은 이 상수 하나에만 둔다."""
DEFAULT_DAILY_QUOTA = 10_000
"""개발계정의 일 호출 한도. 운영계정 전환 후에는 조립이 값을 올린다."""
MAX_FORECAST_PAGES = 20

_ENVELOPE_MARKERS = frozenset(
    {
        "response",
        "data",
        "items",
        "body",
        "header",
        "resultCode",
        "currentCount",
        "totalCount",
        "OpenAPI_ServiceResponse",
        "cmmMsgHeader",
    }
)
_HTML_START = re.compile(r"^\s*(<!doctype\s+html|<html)", re.IGNORECASE)
_DTD = re.compile(r"<!(doctype|entity)", re.IGNORECASE)


def normalize_service_key(raw: str | None) -> str | None:
    """환경 변수의 서비스 키를 쿼리 값으로 쓸 수 있는 형태로 만든다. 비어 있으면 `None`.

    포털은 같은 키를 두 형태로 보여 준다. 디코딩 키(`+`, `/`, `=` 포함)와 인코딩 키(`%2B` 등)다.
    HTTP 클라이언트가 값을 한 번 인코딩하므로 인코딩 키를 그대로 넣으면 이중 인코딩되어 `미등록 키`
    오류가 난다. `%` 가 있으면 인코딩 키로 보고 풀어서 디코딩 키로 통일한다.
    """
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    return unquote(text) if "%" in text else text


# ---------------------------------------------------------------------------
# 본문 판독
# ---------------------------------------------------------------------------


def _invalid(detail: str) -> OpenDataTransientError:
    return OpenDataTransientError(
        f"data.go.kr 응답을 해석할 수 없습니다: {detail}",
        code="INVALID_RESPONSE",
        reason="invalid_response",
        retry_scope="unknown",
    )


def _xml_to_obj(element: ET.Element) -> Any:
    children = list(element)
    if not children:
        return (element.text or "").strip()
    result: dict[str, Any] = {}
    for child in children:
        value = _xml_to_obj(child)
        if child.tag in result:
            existing = result[child.tag]
            if isinstance(existing, list):
                existing.append(value)
            else:
                result[child.tag] = [existing, value]
        else:
            result[child.tag] = value
    return result


def _parse_xml(text: str) -> dict[str, Any]:
    if _HTML_START.match(text):
        raise _invalid("HTML 응답")
    if _DTD.search(text):
        raise OpenDataBlockedError(
            "data.go.kr 응답에 DTD 가 있어 거부했습니다",
            code="UNSAFE_XML",
            reason="unsafe_xml",
        )
    try:
        root = ET.fromstring(text.encode("utf-8"))  # noqa: S314 - DTD 는 위에서 거부했다
    except ET.ParseError as exc:
        raise _invalid("XML 구문 오류") from exc
    return {root.tag: _xml_to_obj(root)}


def decode_body(body: Any) -> Any:
    """응답 본문을 한 번만 판독한다. JSON 문자열과 XML 문자열은 사전으로 바꾼다."""
    if isinstance(body, Mapping | list):
        return body
    if not isinstance(body, str) or not body.strip():
        raise _invalid("빈 응답")
    text = body.strip()
    if text[0] in "{[":
        try:
            return json.loads(text)
        except ValueError as exc:
            raise _invalid("JSON 구문 오류") from exc
    if text[0] == "<":
        return _parse_xml(text)
    raise _invalid("알 수 없는 형식")


@dataclass(frozen=True)
class GatewayStatus:
    code: str | None
    message: str | None


def _text(value: Any) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return str(value)
    return None


def read_gateway_status(decoded: Any) -> GatewayStatus:
    """판독한 본문에서 결과 코드와 메시지를 찾는다. 봉투가 없으면 둘 다 `None` 이다."""
    if not isinstance(decoded, Mapping):
        return GatewayStatus(None, None)
    outer = decoded.get("OpenAPI_ServiceResponse")
    node: Any = outer if isinstance(outer, Mapping) else decoded
    header = node.get("cmmMsgHeader")
    if isinstance(header, Mapping):
        return GatewayStatus(
            _text(header.get("returnReasonCode")),
            _text(header.get("returnAuthMsg")) or _text(header.get("errMsg")),
        )
    response = node.get("response")
    if isinstance(response, Mapping):
        node = response
    header = node.get("header")
    if isinstance(header, Mapping):
        return GatewayStatus(_text(header.get("resultCode")), _text(header.get("resultMsg")))
    return GatewayStatus(
        _text(node.get("resultCode")), _text(node.get("errMsg")) or _text(node.get("resultMsg"))
    )


# ---------------------------------------------------------------------------
# 분류 transport
# ---------------------------------------------------------------------------


class DataGoKrClassifyingTransport:
    """`BaseDriver` 안쪽에서 응답을 판독하고 오류를 분류하는 transport 래퍼.

    성공하면 판독한 본문(사전)을 돌려주므로 `BaseDriver` 의 캐시에는 항상 판독이 끝난 본문이
    들어간다. 재시도할 가치가 있는 일시 장애는 `last_transient` 에 원인을 남기고
    `TransportServerError` 로 바꿔 `BaseDriver` 의 백오프 재시도에 넘긴다. 드라이버는 재시도가
    끝난 뒤 이 값을 읽어 타입이 있는 오류로 올린다.
    """

    def __init__(self, inner: Transport) -> None:
        self._inner = inner
        self.last_transient: OpenDataTransientError | None = None

    def __call__(self, request: DriverRequest) -> DriverResponse:
        try:
            response = self._inner(request)
        except TransportTimeout:
            self._retryable("TIMEOUT", "timeout")
            raise
        except TransportServerError as exc:
            self._retryable(f"HTTP_{exc.status}", "http_server_error")
            raise
        if not 200 <= response.status_code < 300:
            self._raise_for_http_client_error(response)
        decoded = self._decode(response.body)
        status = read_gateway_status(decoded)
        if (
            status.code is not None
            and not is_ok_code(status.code)
            and not is_no_data_code(status.code)
        ):
            self._raise_for_gateway(status)
        return DriverResponse(status_code=response.status_code, body=decoded)

    def _decode(self, body: Any) -> Any:
        try:
            decoded = decode_body(body)
        except OpenDataTransientError as exc:
            self.last_transient = exc
            raise TransportServerError(502) from exc
        if not isinstance(decoded, Mapping) or not (_ENVELOPE_MARKERS & set(decoded)):
            error = _invalid("알려진 응답 봉투가 없음")
            self.last_transient = error
            raise TransportServerError(502) from error
        return decoded

    def _retryable(self, code: str, reason: str) -> None:
        self.last_transient = OpenDataTransientError(
            f"data.go.kr 호출이 일시적으로 실패했습니다 ({code})",
            code=code,
            reason=reason,
            retry_scope="seconds",
        )

    def _raise_for_http_client_error(self, response: DriverResponse) -> None:
        try:
            status = read_gateway_status(decode_body(response.body))
        except OpenDataApiError:
            status = GatewayStatus(None, None)
        if status.code is not None and not is_ok_code(status.code):
            self._raise_for_gateway(status)
        raise OpenDataBlockedError(
            f"data.go.kr 가 요청을 거절했습니다 (HTTP {response.status_code})",
            code=f"HTTP_{response.status_code}",
            reason="http_client_error",
        )

    def _raise_for_gateway(self, status: GatewayStatus) -> None:
        verdict = classify_gateway_error(status.code, status.message)
        code = status.code or (status.message or "UNKNOWN")
        if verdict.kind == "blocked":
            raise OpenDataBlockedError(
                f"data.go.kr 가 호출을 차단했습니다 ({code}, {verdict.reason})",
                code=code,
                reason=verdict.reason,
            )
        error = OpenDataTransientError(
            f"data.go.kr 호출이 일시적으로 실패했습니다 ({code}, {verdict.reason})",
            code=code,
            reason=verdict.reason,
            retry_scope=verdict.retry_scope,
        )
        if verdict.retry_now:
            self.last_transient = error
            raise TransportServerError(503)
        raise error


def build_data_go_kr_base(
    inner: Transport,
    *,
    sleeper: Callable[[float], None] = time.sleep,
    max_retries: int = 2,
    backoff_ms: int = 50,
) -> BaseDriver:
    """분류 transport 를 단 `BaseDriver`. 모든 data.go.kr 드라이버는 이 조립만 쓴다."""
    return BaseDriver(
        transport=DataGoKrClassifyingTransport(inner),
        sleeper=sleeper,
        max_retries=max_retries,
        backoff_ms=backoff_ms,
    )


# ---------------------------------------------------------------------------
# 값 읽기 도우미
# ---------------------------------------------------------------------------


def clean_text(value: Any) -> str | None:
    """문자열은 앞뒤 공백을 지우고 비면 `None`, 숫자는 문자열로 바꾼다. 그 밖의 형은 `None`."""
    return _text(value)


def to_int(value: Any) -> int | None:
    """`1,234`, 공백, 정수형 실수를 정수로 읽는다. 읽을 수 없으면 `None`."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    text = clean_text(value)
    if text is None:
        return None
    try:
        return int(text.replace(",", ""))
    except ValueError:
        return None


def to_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    text = clean_text(value)
    if text is None:
        return None
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def find_items(decoded: Mapping[str, Any]) -> Any:
    """봉투 안의 행 컨테이너를 찾는다. 없으면 `None`."""
    for path in (("response", "body", "items"), ("body", "items"), ("data",), ("items",)):
        node: Any = decoded
        for key in path:
            if isinstance(node, Mapping) and key in node:
                node = node[key]
            else:
                break
        else:
            return node
    return None


def rows_from(container: Any) -> list[Any]:
    """행 컨테이너를 목록으로 평탄화한다. 단건 객체와 `item` 래퍼를 모두 받는다."""
    if container is None or container == "" or container == [] or container == {}:
        return []
    if isinstance(container, list | tuple):
        return list(container)
    if isinstance(container, Mapping):
        if "item" in container:
            return rows_from(container["item"])
        return [container]
    return [container]


def find_total(decoded: Mapping[str, Any]) -> int | None:
    for path in (
        ("response", "body", "totalCount"),
        ("body", "totalCount"),
        ("totalCount",),
        ("matchCount",),
    ):
        node: Any = decoded
        for key in path:
            node = node.get(key) if isinstance(node, Mapping) else None
        total = to_int(node)
        if total is not None:
            return total
    return None


def require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidValue(f"{name} must be a positive integer")
    return value


def require_date(name: str, value: str) -> str:
    if not re.fullmatch(r"\d{8}", value):
        raise InvalidValue(f"{name} must be YYYYMMDD")
    try:
        date(int(value[:4]), int(value[4:6]), int(value[6:]))
    except ValueError as exc:
        raise InvalidValue(f"{name} is not a real date") from exc
    return value


# ---------------------------------------------------------------------------
# 드라이버 공통 기반
# ---------------------------------------------------------------------------


@dataclass
class DataGoKrDriverBase:
    """원천 드라이버의 공통 기반 - 일 한도 가드, 오류 타입 복원, 쪽 모으기."""

    base: BaseDriver
    daily_quota: int = DEFAULT_DAILY_QUOTA
    calls_today: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.base.transport, DataGoKrClassifyingTransport):
            raise TypeError(
                "data.go.kr 드라이버는 build_data_go_kr_base 로 만든 BaseDriver 가 필요합니다"
            )

    def _request(self, path: str, params: dict[str, str], credential_ref: str) -> DriverRequest:
        return DriverRequest(
            target_host=DATA_GO_KR_HOST,
            path=path,
            params=params,
            arguments={DATA_GO_KR_ARG_KEY: credential_ref},
        )

    def _call(
        self,
        request: DriverRequest,
        *,
        cache_key: str,
        normalizer: Callable[[Any], Any],
        policy: PolicySnapshot | None,
        trace_id: str = "",
        span_id: str = "",
    ) -> DriverResult:
        if self.calls_today >= self.daily_quota:
            raise OpenDataTransientError(
                f"data.go.kr 일 호출 한도를 로컬에서 막았습니다 (quota={self.daily_quota})",
                code="LOCAL_QUOTA",
                reason="daily_quota_exceeded",
                retry_scope="next_day",
            )
        transport = self.base.transport
        assert isinstance(transport, DataGoKrClassifyingTransport)
        transport.last_transient = None
        self.calls_today += 1
        try:
            return self.base.call(
                request,
                cache_key=cache_key,
                idempotency_key=cache_key,
                normalizer=normalizer,
                policy=policy,
                trace_id=trace_id,
                span_id=span_id,
            )
        except OpenDataApiError:
            raise
        except DriverError as exc:
            # 재시도가 모두 실패하면 BaseDriver 는 원인을 잃은 일반 오류를 올린다. 분류 transport 가
            # 남긴 마지막 원인이 있으면 그것으로 바꿔 올린다. 없으면 정책 거부 같은 구성 오류다.
            if transport.last_transient is not None:
                raise transport.last_transient from exc
            raise

    @staticmethod
    def _collect_pages[T](
        fetch_one: Callable[[int], OpenDataPage[T]], *, rows: int, max_pages: int
    ) -> OpenDataPage[T]:
        """쪽을 순서대로 받아 한 결과로 합친다. 빈 쪽이 오면 합계가 더 있다고 해도 멈춘다."""
        items: list[T] = []
        total = 0
        degraded = False
        unreadable = 0
        last_page = 0
        for page_no in range(1, max_pages + 1):
            page = fetch_one(page_no)
            last_page = page_no
            items.extend(page.items)
            total = page.total_count
            degraded = degraded or page.degraded
            unreadable += page.unreadable_rows
            if not page.items or not page.has_more:
                break
        return OpenDataPage(
            items=tuple(items),
            total_count=total,
            page_no=last_page,
            num_of_rows=rows,
            degraded=degraded,
            unreadable_rows=unreadable,
        )
