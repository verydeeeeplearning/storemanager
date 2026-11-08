"""토스페이먼츠 빌링키 전송 — `BillingKeyTransport` 의 첫 production 구현 계약 (B1 결정 2026-09-04).

`test_payment_gateway.py::test_no_vendor_transport_is_registered_yet` 가 공백을 등재하며
요구했던 네 항목을 여기서 **실 전송에 대해** 확인한다:

① 타임아웃·5xx·연결 실패가 전부 `unreachable` (예외가 아니라 **값**)
② 카드 거절이 `declined` + 벤더 코드
③ 멱등키가 실제 요청 헤더에 실린다
④ 어떤 경로로도 `auth_key`·`billing_key` 가 로그·예외 메시지에 나가지 않는다

네트워크는 쓰지 않는다 — `httpx.MockTransport` 로 토스가 문서에 적어 둔 응답 모양을
그대로 돌려준다(`docs.tosspayments.com/reference`, 2026-09-04 확인).
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from src.domain.interfaces.ports import PaymentOutcome
from src.infrastructure.drivers.payment_gateway import (
    VENDOR_TRANSPORTS,
    BillingKeyPaymentGateway,
    BillingKeyTransport,
    build_billing_key_transport,
    customer_key_for,
    idempotency_key_for,
)
from src.infrastructure.drivers.toss_billing import (
    CUSTOMER_KEY_PATTERN,
    ISSUE_PATH,
    TOSS_API_BASE_URL,
    TossBillingKeyTransport,
    TossCredentialError,
)

_TENANT = "00000000-0000-4000-8000-000000000001"
_SECRET = "test_sk_probe0000000000000000000000000"
_AUTH_KEY = "bln_probe_auth_key_value_000001"
_BILLING_KEY = "bk_probe_billing_key_value_000001"
_IDEMPOTENCY = idempotency_key_for(tenant_id=_TENANT, operation="issue", subject=_AUTH_KEY)
_CUSTOMER = customer_key_for(_TENANT)

Handler = Callable[[httpx.Request], httpx.Response]


def _transport(handler: Handler) -> tuple[TossBillingKeyTransport, list[httpx.Request]]:
    """토스 자리에 대역 서버를 세운다. 보낸 요청은 전부 기록한다."""
    seen: list[httpx.Request] = []

    def _record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(_record), base_url=TOSS_API_BASE_URL)
    return TossBillingKeyTransport(secret_key=_SECRET, client=client), seen


def _json(status: int, body: dict[str, Any]) -> Handler:
    return lambda _request: httpx.Response(status, json=body)


def _text(status: int, body: str) -> Handler:
    return lambda _request: httpx.Response(status, text=body)


def _raising(exc: Exception) -> Handler:
    def _raise(_request: httpx.Request) -> httpx.Response:
        raise exc

    return _raise


def _issue(transport: TossBillingKeyTransport) -> Any:
    return transport.issue(customer_key=_CUSTOMER, auth_key=_AUTH_KEY, idempotency_key=_IDEMPOTENCY)


_ISSUED_BODY = {
    "mId": "tosspayments",
    "customerKey": _CUSTOMER,
    "authenticatedAt": "2026-09-04T10:00:00+09:00",
    "method": "카드",
    "billingKey": _BILLING_KEY,
    "card": {"issuerCode": "61", "number": "12345678****789*", "cardType": "신용"},
}


# ── 등록부 ────────────────────────────────────────────────────────────────────


def test_the_transport_satisfies_the_protocol() -> None:
    transport, _ = _transport(_json(200, _ISSUED_BODY))
    assert isinstance(transport, BillingKeyTransport)
    assert transport.vendor == "toss"


def test_toss_is_the_registered_vendor() -> None:
    """✅ B1 해소 — `build_billing_key_transport` 가 대소문자 무관하게 토스를 만든다."""
    assert set(VENDOR_TRANSPORTS) == {"toss"}
    built = build_billing_key_transport("Toss", credentials={"api_key": _SECRET})
    assert isinstance(built, TossBillingKeyTransport)
    assert built.vendor == "toss"


def test_from_credentials_reads_the_api_key_only() -> None:
    """composition 이 넘기는 dict 모양(`api_key` 하나)을 그대로 받는다."""
    built = TossBillingKeyTransport.from_credentials({"api_key": f"  {_SECRET}  "})
    assert built.secret_key == _SECRET


def test_composition_hands_the_transport_the_api_key_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """토스는 웹훅 서명을 쓰지 않으므로 조립이 웹훅 비밀을 전송에 넘기지 않는다.

    `PAYMENT_GATEWAY_WEBHOOK_SECRET` 은 서명 검증 함수의 입력이었고, 그 함수는 호출처가
    없어 지웠다(PLAN_70 D-22). 환경에 그 값이 남아 있어도 전송 자격증명에 실리지 않아야 한다.
    """
    from src.infrastructure.composition.parts import build_payment_gateway_adapter

    seen: list[dict[str, str]] = []

    def spy(credentials: dict[str, str]) -> TossBillingKeyTransport:
        seen.append(dict(credentials))
        return TossBillingKeyTransport.from_credentials(credentials)

    monkeypatch.setitem(VENDOR_TRANSPORTS, "toss", spy)
    build_payment_gateway_adapter(
        {
            "PAYMENT_GATEWAY_VENDOR": "toss",
            "PAYMENT_GATEWAY_API_KEY": _SECRET,
            "PAYMENT_GATEWAY_WEBHOOK_SECRET": "whsec_left_over_in_the_environment",
        }
    )
    assert seen == [{"api_key": _SECRET}]


# ── 자격증명 종류 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "wrong_kind",
    [
        "",
        "   ",
        "test_ck_clientkey00000000000000000",
        "live_ck_clientkey00000000000000000",
        "test_gsk_widgetsecret00000000000000",
        "live_gck_widgetclient00000000000000",
        "sk_live_notatosskey000000000000000",
    ],
)
def test_a_key_that_cannot_call_the_billing_api_is_refused_at_construction(
    wrong_kind: str,
) -> None:
    """🔒 클라이언트 키(`ck`)·위젯 키(`gck`/`gsk`)는 빌링 API 를 부를 수 없다(토스 문서).

    그 키를 시크릿에 넣으면 모든 등록이 401 → `unreachable` 로 보여 **장애로 오진**된다.
    조립 시점에 종류만 보고 거부하며, 오류 문장에 값을 싣지 않는다.
    """
    with pytest.raises(TossCredentialError) as caught:
        TossBillingKeyTransport(secret_key=wrong_kind, client=object())
    assert wrong_kind.strip() not in str(caught.value) or not wrong_kind.strip()


def test_a_live_secret_key_is_accepted_without_a_network_call() -> None:
    transport, seen = _transport(_json(200, _ISSUED_BODY))
    assert transport.secret_key == _SECRET
    live = TossBillingKeyTransport(secret_key="live_sk_abcdefghijklmnop0123456789", client=object())
    assert live.vendor == "toss"
    assert seen == []


# ── ③ 요청 모양 ───────────────────────────────────────────────────────────────


def test_issue_sends_the_documented_request() -> None:
    """토스 문서 그대로: `POST /v1/billing/authorizations/issue`, Basic `base64(sk:)`,
    `Idempotency-Key`, 본문 `{authKey, customerKey}`."""
    transport, seen = _transport(_json(200, _ISSUED_BODY))
    _issue(transport)

    assert len(seen) == 1
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == f"{TOSS_API_BASE_URL}{ISSUE_PATH}"
    expected_token = base64.b64encode(f"{_SECRET}:".encode()).decode()
    assert request.headers["Authorization"] == f"Basic {expected_token}"
    assert request.headers["Idempotency-Key"] == _IDEMPOTENCY
    assert request.headers["Content-Type"].startswith("application/json")
    assert json.loads(request.content) == {"authKey": _AUTH_KEY, "customerKey": _CUSTOMER}


def test_the_idempotency_key_fits_the_toss_limit() -> None:
    """토스는 300자까지 받는다. 우리 키는 `storeos-<op>-<40hex>` 라 한참 아래다."""
    assert len(_IDEMPOTENCY) <= 300


def test_the_derived_customer_key_fits_the_toss_rule() -> None:
    """🔒 토스 `customerKey`: 영문·숫자·`-_=.@` 로 2~50자, 특수문자 1개 이상.

    `customer_key_for` 의 모양(`storeos-<uuid5>`)을 바꾸는 사람이 이 규칙을 모르면 첫
    등록이 400 `INVALID_REQUEST` 로 거절되고, 그것은 화면에서 *카드 문제*로 읽힌다.
    """
    for tenant in (_TENANT, "00000000-0000-4000-8000-000000000002", "tenant-with-text-id"):
        key = customer_key_for(tenant)
        assert CUSTOMER_KEY_PATTERN.match(key), key
        assert 2 <= len(key) <= 50
        assert any(ch in "-_=.@" for ch in key)


# ── 결과 분류 ─────────────────────────────────────────────────────────────────


def test_a_200_with_a_billing_key_is_issued() -> None:
    transport, _ = _transport(_json(200, _ISSUED_BODY))
    result = _issue(transport)
    assert result.status == "issued"
    assert result.billing_key == _BILLING_KEY
    assert result.decline_code is None


def test_a_200_without_a_billing_key_does_not_open_the_gate() -> None:
    """🔒 200 인데 키가 없다 — 전송은 `issued`+`None` 으로 넘기고 게이트웨이가
    UNAVAILABLE 로 접는다(`_registration`). 성공으로 접으면 청구할 수 없는 유료 구독이 선다."""
    body = {key: value for key, value in _ISSUED_BODY.items() if key != "billingKey"}
    transport, _ = _transport(_json(200, body))
    result = _issue(transport)
    assert result.status == "issued"
    assert result.billing_key is None

    gateway = BillingKeyPaymentGateway(transport=transport)
    registration = gateway.register(
        tenant_id=_TENANT, payment_method_token=_AUTH_KEY, plan_ref="plan:basic"
    )
    assert registration.outcome is PaymentOutcome.UNAVAILABLE


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, "INVALID_CARD_NUMBER"),
        (400, "INVALID_STOPPED_CARD"),
        (400, "NOT_SUPPORTED_CARD_TYPE"),
        (400, "INVALID_REQUEST"),
        # 🔒 토스는 카드사 거절을 403 으로 준다 — 상태 코드만 보고 "우리 설정 문제" 로
        #    접으면 점주가 고칠 수 있는 거절이 장애로 보인다.
        (403, "REJECT_CARD_COMPANY"),
        (403, "EXCEED_MAX_AUTH_COUNT"),
    ],
)
def test_a_card_rejection_is_declined_with_the_vendor_code(status: int, code: str) -> None:
    """② 거절은 **사용자가 고칠 수 있는 것**이다 — 코드가 화면까지 가야 한다."""
    transport, _ = _transport(_json(status, {"code": code, "message": "카드사 안내 문구"}))
    result = _issue(transport)
    assert result.status == "declined"
    assert result.decline_code == code
    assert result.billing_key is None


@pytest.mark.parametrize(
    "handler",
    [
        pytest.param(_json(500, {"code": "COMMON_ERROR", "message": "일시 오류"}), id="500"),
        pytest.param(_text(502, "<html>bad gateway</html>"), id="502-html"),
        pytest.param(_json(503, {"code": "SERVICE_UNAVAILABLE", "message": "점검"}), id="503"),
        pytest.param(_json(429, {"code": "TOO_MANY_REQUESTS", "message": "한도"}), id="429"),
        # 🔒 401 은 **우리 키가 틀린 것**이다. 거절로 접으면 점주에게 카드를 바꾸라고 한다.
        pytest.param(_json(401, {"code": "UNAUTHORIZED_KEY", "message": "인증"}), id="401"),
        # 404 는 경로가 틀린 것 — 통합이 깨진 것이지 카드 문제가 아니다.
        pytest.param(_json(404, {"code": "NOT_FOUND", "message": "없음"}), id="404"),
        # 4xx 인데 코드가 없다 — 카드 거절은 항상 코드를 싣는다. 우리 요청이 깨진 것이다.
        pytest.param(_text(400, "Bad Request"), id="400-no-code"),
        pytest.param(_json(400, {"message": "코드 없음"}), id="400-empty-code"),
        pytest.param(_text(200, "OK"), id="200-not-json"),
        pytest.param(_json(302, {}), id="302"),
    ],
)
def test_anything_that_is_not_a_card_answer_is_unreachable(handler: Handler) -> None:
    """① 닿지 못한 것·우리 쪽이 깨진 것은 전부 `unreachable` — 값이지 예외가 아니다."""
    transport, _ = _transport(handler)
    result = _issue(transport)
    assert result.status == "unreachable"
    assert result.billing_key is None
    assert result.decline_code is None


@pytest.mark.parametrize(
    "exc",
    [
        httpx.ConnectError("connection refused"),
        httpx.ReadTimeout("read timed out"),
        httpx.RemoteProtocolError("server disconnected"),
        RuntimeError("something unexpected inside the client"),
    ],
)
def test_transport_failures_are_values_not_exceptions(exc: Exception) -> None:
    """① 전송 실패를 예외로 올리면 호출자가 그것을 거절과 같은 `except` 로 받는다."""
    transport, _ = _transport(_raising(exc))
    result = _issue(transport)
    assert result.status == "unreachable"


# ── ④ 로그 ────────────────────────────────────────────────────────────────────


def test_no_secret_ever_reaches_the_log(caplog: pytest.LogCaptureFixture) -> None:
    """④ `auth_key`·`billing_key`·시크릿 키·Basic 토큰 — 성공·거절·장애·예외 어느 경로에서도
    로그에 나가지 않는다. 예외 문장에 값이 섞여 있어도(URL 에 빌링키가 들어가는 DELETE 가
    그렇다) 그것을 그대로 옮기지 않는다."""
    caplog.set_level(logging.DEBUG)
    leaky = httpx.ConnectError(f"refused for {_AUTH_KEY} / {_BILLING_KEY} / {_SECRET}")
    handlers: list[Handler] = [
        _json(200, _ISSUED_BODY),
        _json(400, {"code": "INVALID_CARD_NUMBER", "message": _AUTH_KEY}),
        _json(500, {"code": "COMMON_ERROR", "message": _BILLING_KEY}),
        _raising(leaky),
    ]
    for handler in handlers:
        transport, _ = _transport(handler)
        _issue(transport)
        transport.revoke(
            customer_key=_CUSTOMER,
            billing_key=_BILLING_KEY,
            idempotency_key=idempotency_key_for(
                tenant_id=_TENANT, operation="revoke", subject=_BILLING_KEY
            ),
        )

    token = base64.b64encode(f"{_SECRET}:".encode()).decode()
    for secret in (_AUTH_KEY, _BILLING_KEY, _SECRET, token):
        assert secret not in caplog.text, f"로그에 {secret[:6]}… 이 나갔다"
    # 양성 대조 — 로그가 아예 없으면 위 단언이 공허하다. 결과 분류는 남긴다.
    assert "toss" in caplog.text


def test_httpx_request_lines_are_redacted_not_silenced(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """🔴 실측(2026-09-04): httpx 가 `HTTP Request: DELETE https://…/v1/billing/<빌링키>` 를
    INFO 로 찍는다 — 위 센서가 잡았다. 고치는 방법은 줄을 없애는 것이 아니라 **값만 지우는
    것**이다. 줄이 사라지면 요청이 나갔는지 로그로 볼 수 없다."""
    caplog.set_level(logging.INFO, logger="httpx")
    transport, _ = _transport(_text(200, ""))
    _revoke(transport)

    request_lines = [line for line in caplog.text.splitlines() if "HTTP Request: DELETE" in line]
    assert len(request_lines) == 1, caplog.text
    assert _BILLING_KEY not in request_lines[0]
    assert "/v1/billing/[billing-key-redacted]" in request_lines[0]


def test_the_redaction_leaves_the_issue_path_alone(caplog: pytest.LogCaptureFixture) -> None:
    """`/v1/billing/authorizations/issue` 는 키가 아니다 — 지우면 어떤 API 를 불렀는지 사라진다."""
    caplog.set_level(logging.INFO, logger="httpx")
    transport, _ = _transport(_json(200, _ISSUED_BODY))
    _issue(transport)
    assert f"POST {TOSS_API_BASE_URL}{ISSUE_PATH}" in caplog.text


# ── 폐기 ──────────────────────────────────────────────────────────────────────


def _revoke(transport: TossBillingKeyTransport) -> bool:
    return transport.revoke(
        customer_key=_CUSTOMER,
        billing_key=_BILLING_KEY,
        idempotency_key=idempotency_key_for(
            tenant_id=_TENANT, operation="revoke", subject=_BILLING_KEY
        ),
    )


def test_revoke_deletes_the_billing_key_as_documented() -> None:
    """`DELETE /v1/billing/{billingKey}` → 200 빈 본문."""
    transport, seen = _transport(_text(200, ""))
    assert _revoke(transport) is True
    request = seen[0]
    assert request.method == "DELETE"
    assert str(request.url) == f"{TOSS_API_BASE_URL}/v1/billing/{_BILLING_KEY}"
    assert request.headers["Authorization"].startswith("Basic ")


def test_revoke_treats_an_already_gone_key_as_revoked() -> None:
    """🔒 404 는 "이미 없다" 다 — 재시도의 목표 상태(그 키로 더는 청구할 수 없다)가 이미
    성립해 있다. 이것을 거부로 접으면 성공한 폐기의 재시도가 영원히 실패로 보인다."""
    transport, _ = _transport(_json(404, {"code": "NOT_FOUND_BILLING_KEY", "message": "없음"}))
    assert _revoke(transport) is True


@pytest.mark.parametrize(
    "handler",
    [
        pytest.param(_json(400, {"code": "INVALID_REQUEST", "message": "잘못됨"}), id="400"),
        pytest.param(_json(401, {"code": "UNAUTHORIZED_KEY", "message": "인증"}), id="401"),
        pytest.param(_json(500, {"code": "COMMON_ERROR", "message": "오류"}), id="500"),
        pytest.param(_raising(httpx.ConnectError("refused")), id="connect-error"),
    ],
)
def test_revoke_reports_refusals_and_outages_as_false(handler: Handler) -> None:
    transport, _ = _transport(handler)
    assert _revoke(transport) is False


# ── 게이트웨이 관통 ───────────────────────────────────────────────────────────


def test_a_registration_goes_through_the_gateway_end_to_end() -> None:
    """어댑터 → 전송 → 대역 토스 → 포트 결과. customer key 는 서버가 파생한 값 그대로다."""
    transport, seen = _transport(_json(200, _ISSUED_BODY))
    gateway = BillingKeyPaymentGateway(transport=transport)

    registration = gateway.register(
        tenant_id=_TENANT, payment_method_token=_AUTH_KEY, plan_ref="plan:basic"
    )

    assert registration.outcome is PaymentOutcome.SUCCEEDED
    assert registration.customer_ref == _BILLING_KEY
    assert registration.opens_the_gate
    assert json.loads(seen[0].content)["customerKey"] == customer_key_for(_TENANT)


@pytest.mark.parametrize(
    ("billing_key", "expected_path"),
    [
        ("key/other", b"/v1/billing/key%2Fother"),
        ("key?query=synthetic", b"/v1/billing/key%3Fquery%3Dsynthetic"),
        ("key%2Fpart", b"/v1/billing/key%252Fpart"),
    ],
)
def test_revocation_keeps_the_entire_key_in_one_path_segment(billing_key, expected_path):
    transport, requests = _transport(_text(200, ""))
    assert transport.revoke(
        customer_key=_CUSTOMER, billing_key=billing_key, idempotency_key="synthetic-path-delete"
    )
    assert len(requests) == 1
    assert requests[0].url.raw_path == expected_path
    assert requests[0].url.query == b""
