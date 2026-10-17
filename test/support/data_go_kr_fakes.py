"""data.go.kr 드라이버 시험 공용 대역 - 네트워크 없이 고정 응답으로 드라이버를 돌린다.

`httpx.MockTransport` 위에 실제 `HttpxTransport` 와 실제 분류 transport 를 올린다. 그래서 상태
코드 처리, JSON/XML 판독, 재시도, stale 캐시가 운영 조립과 같은 경로로 실행된다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from src.domain.interfaces.ports import PolicySnapshot
from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
from src.infrastructure.drivers.data_go_kr import DATA_GO_KR_HOST, build_data_go_kr_base

from test.builders import make_policy

POLICY: PolicySnapshot = make_policy(provider_allowlist=(DATA_GO_KR_HOST,))
CRED = "cred://datagokr/serviceKey"

Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    """호출 기록 - 요청 URL 과 호출 수, 대기 시간."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []

    @property
    def calls(self) -> int:
        return len(self.requests)

    def params(self, index: int = -1) -> dict[str, str]:
        return dict(self.requests[index].url.params)


def make_base(handler: Handler, recorder: Recorder | None = None, **kw: Any) -> BaseDriver:
    rec = recorder or Recorder()

    def wrapped(request: httpx.Request) -> httpx.Response:
        rec.requests.append(request)
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(wrapped))
    return build_data_go_kr_base(
        HttpxTransport(client=client), sleeper=rec.sleeps.append, backoff_ms=1, **kw
    )


def json_response(body: Any, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body)


def xml_response(text: str, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status, content=text.encode("utf-8"), headers={"content-type": "application/xml"}
    )


def gateway_error_xml(code: str, message: str) -> str:
    """게이트웨이 공통 오류 봉투. 키나 한도 문제는 JSON 을 요청해도 이 XML 로 온다."""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        "<OpenAPI_ServiceResponse><cmmMsgHeader>"
        "<errMsg>SERVICE ERROR</errMsg>"
        f"<returnAuthMsg>{message}</returnAuthMsg>"
        f"<returnReasonCode>{code}</returnReasonCode>"
        "</cmmMsgHeader></OpenAPI_ServiceResponse>"
    )


def envelope_json(items: Any, *, total: int, page: int = 1, rows: int = 10) -> dict[str, Any]:
    """소진공, 기상청, 국토부가 쓰는 `response.header/body` 봉투."""
    return {
        "response": {
            "header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
            "body": {"items": items, "numOfRows": rows, "pageNo": page, "totalCount": total},
        }
    }
