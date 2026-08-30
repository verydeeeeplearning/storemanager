"""리뷰 웹훅 라우트의 fail-close 와 **정보 누출** (PLAN_60 P6.3 · A13).

인입 라우트는 인증 없이 인터넷에 열린다. 그래서 라우트가 답하는 **모든 문장**이
정보다 — 거부 사유를 그대로 흘리면 *"이 연결은 존재하는가"*·*"어느 매장인가"* 를
바깥에서 물어볼 수 있다.

🔒 어댑터 없이 잰다. 라우터는 `ReviewWebhookService` 라는 좁은 표면만 알기 때문에
   페이크로 전 계약을 시험할 수 있다 — 이 기계에는 테스트 Postgres 가 없다.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.phase2_growth import ReviewWebhookResult
from src.domain.entities.phase2_growth import Review, ReviewBatch
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)
from src.infrastructure.api.review_webhooks import (
    UnknownReviewConnection,
    create_review_webhook_router,
)

pytestmark = [pytest.mark.security]

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "22222222-2222-2222-2222-222222222222"
_CONN = "55555555-5555-5555-5555-555555555555"
_PATH = f"/v1/growth/reviews/webhooks/{_TENANT}/{_CONN}"
_HEADERS = {
    "X-Review-Event-Id": "evt-1",
    "X-Review-Occurred-At": "2026-08-29T03:00:00Z",
    "X-Review-Signature": "sha256=" + "a" * 64,
    "Content-Type": "application/json",
}


def _batch() -> ReviewBatch:
    return ReviewBatch(
        _TENANT,
        _STORE,
        "google",
        "evt-1",
        "payload://review/evt-1",
        (Review(_TENANT, _STORE, "g-1", "google", 5, "good"),),
    )


class _Service:
    """페이크 경계. `raises` 를 주면 그 예외를 던진다."""

    def __init__(self, *, raises: Exception | None = None, duplicate: bool = False) -> None:
        self.raises = raises
        self.duplicate = duplicate
        self.calls: list[dict[str, Any]] = []

    def receive(
        self,
        *,
        tenant_id: str,
        connection_id: str,
        event_id: str,
        occurred_at: datetime,
        signature: str,
        raw_body: bytes,
        payload: Mapping[str, Any],
    ) -> ReviewWebhookResult:
        self.calls.append(
            {
                "tenant_id": tenant_id,
                "connection_id": connection_id,
                "event_id": event_id,
                "occurred_at": occurred_at,
                "signature": signature,
                "raw_body": raw_body,
                "payload": dict(payload),
            }
        )
        if self.raises is not None:
            raise self.raises
        if self.duplicate:
            return ReviewWebhookResult("duplicate", None)
        return ReviewWebhookResult("accepted", _batch())


def _client(service: Any) -> TestClient:
    app = FastAPI()
    app.include_router(create_review_webhook_router(service=service))
    return TestClient(app)


def test_an_accepted_webhook_reports_no_external_effect() -> None:
    """🔒 양성 대조 — 라우트가 실제로 도는지 먼저 확인한다."""
    service = _Service()
    response = _client(service).post(_PATH, headers=_HEADERS, content=b'{"reviews":[]}')

    assert response.status_code == 202
    assert response.json() == {
        "status": "accepted",
        "review_count": 1,
        "external_effect": False,
    }
    # 스코프는 **URL** 에서 나온다 — 본문이 아니라.
    assert service.calls[0]["tenant_id"] == _TENANT
    assert service.calls[0]["connection_id"] == _CONN


def test_the_service_receives_the_exact_bytes_it_must_sign_over() -> None:
    """🔒 서명은 **원문 바이트**에 대해 계산된다.

    라우터가 파싱한 dict 를 다시 직렬화해 넘기면 공백·키 순서가 달라져 서명이 영원히
    어긋난다 — 그리고 그 증상은 *"플랫폼이 서명을 잘못 보낸다"* 로 보인다.
    """
    service = _Service()
    body = b'{"reviews":[{"id":"g-1"}],  "spacing":"matters"}'
    _client(service).post(_PATH, headers=_HEADERS, content=body)

    assert service.calls[0]["raw_body"] == body


def test_an_unconfigured_adapter_fails_closed_with_503() -> None:
    """🔴 지금이 이 상태다 — 어댑터가 없다.

    🔒 404 가 아니다. 404 면 *"연결이 없다"* 와 구별되지 않아 상대 플랫폼이 재시도할지
    포기할지 정할 수 없고, 우리도 **기능 부재**와 **설정 오류**를 구별할 수 없다.
    """
    response = _client(None).post(_PATH, headers=_HEADERS, content=b"{}")

    assert response.status_code == 503
    assert response.json()["detail"] == "review_webhook_not_configured"


@pytest.mark.parametrize(
    "missing", ["X-Review-Event-Id", "X-Review-Occurred-At", "X-Review-Signature"]
)
def test_missing_headers_are_refused_before_the_service_is_touched(missing: str) -> None:
    headers = {k: v for k, v in _HEADERS.items() if k != missing}
    service = _Service()
    response = _client(service).post(_PATH, headers=headers, content=b"{}")

    assert response.status_code == 422
    assert service.calls == [], "헤더가 모자란데 경계까지 갔다"


def test_a_non_object_body_is_refused() -> None:
    service = _Service()
    response = _client(service).post(_PATH, headers=_HEADERS, content=b"[1,2,3]")

    assert response.status_code == 422
    assert service.calls == []


def test_an_oversized_body_is_refused_before_the_service() -> None:
    """서명 검증 **전에** 자른다 — 큰 본문은 검증 자체가 비용이다."""
    service = _Service()
    response = _client(service).post(
        _PATH, headers=_HEADERS, content=b'{"x":"' + b"a" * 1_000_001 + b'"}'
    )

    assert response.status_code == 413
    assert service.calls == []


def test_a_duplicate_event_answers_200_so_the_platform_stops_retrying() -> None:
    response = _client(_Service(duplicate=True)).post(_PATH, headers=_HEADERS, content=b"{}")

    assert response.status_code == 200
    assert response.json() == {"status": "duplicate"}


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (PermissionDenied("signature mismatch for store 광안점"), 401, "invalid_signature"),
        (CrossTenantAccess("connection owns store 22222222"), 403, "connection_scope_mismatch"),
        (ConsentRequired("tenant 1111 has not consented"), 403, "connection_consent_required"),
        (UnknownReviewConnection("connection 5555 not found"), 404, "unknown_connection"),
        (InvalidValue("stale webhook, occurred_at=2026-08-29"), 422, "rejected_webhook"),
    ],
)
def test_domain_refusals_do_not_leak_their_reasons(
    error: Exception, status: int, detail: str
) -> None:
    """🔒 상태코드는 구별하되 **문장은 흘리지 않는다**.

    도메인 메시지에는 매장 이름·테넌트 id·시각이 들어 있다. 인증 없이 열린 표면에서
    그것을 그대로 돌려주면, 아무나 URL 을 훑어 **어떤 연결이 실재하는지** 알아낼 수 있다
    (존재 오라클). 위 파라미터의 메시지들이 전부 그런 값을 품고 있다.
    """
    response = _client(_Service(raises=error)).post(_PATH, headers=_HEADERS, content=b"{}")

    assert response.status_code == status
    assert response.json()["detail"] == detail

    body = response.text
    for secret in ("광안점", "22222222", "1111", "5555", "2026-08-29"):
        assert secret not in body, f"거부 응답이 {secret!r} 를 흘렸다"


def test_occurred_at_is_parsed_as_an_aware_datetime() -> None:
    """`Z` 접미사를 못 읽으면 naive datetime 이 되고, 재생 창 계산이 조용히 틀어진다."""
    service = _Service()
    _client(service).post(_PATH, headers=_HEADERS, content=b"{}")

    occurred = service.calls[0]["occurred_at"]
    assert occurred.tzinfo is not None
    assert occurred == datetime(2026, 8, 29, 3, 0, tzinfo=UTC)


def test_a_stray_key_error_is_not_dressed_up_as_a_missing_connection() -> None:
    """🔒 어댑터 **내부 버그**를 404 로 포장하지 않는다.

    처음엔 `except KeyError` 로 잡았다. 그러면 어댑터의 사전 접근 실수까지 깔끔한 404 가
    되고, *"연결이 없다"* 와 *"우리가 깨졌다"* 가 같은 응답이 된다 — 이 라우트가 자기
    결함을 스스로 숨기는 모양이다. 전용 예외만 옮기고 나머지는 그대로 터뜨린다.
    """
    client = _client(_Service(raises=KeyError("some_internal_dict_key")))
    with pytest.raises(KeyError):
        client.post(_PATH, headers=_HEADERS, content=b"{}")
