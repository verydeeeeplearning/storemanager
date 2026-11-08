"""토스페이먼츠 빌링키 전송 — `BillingKeyTransport` 의 첫 production 구현.

## B1 결정 (2026-09-04) · 토스페이먼츠

PLAN_60 P1.4 가 벤더 중립 어댑터(`payment_gateway.py`)를 세우고 **벤더가 채울 자리를
`BillingKeyTransport` 하나로 좁혀** 두었다. 이 파일이 그 자리를 채운다. 어댑터가 소유하는
것(결과 분류 규칙·멱등키·customer key 파생·게이트 규칙)은 그대로이고, 여기에는 토스의
엔드포인트·인증 헤더·응답 모양만 있다.

## 토스 API 사실 (docs.tosspayments.com/reference · 2026-09-04 확인)

- 빌링키 발급: `POST /v1/billing/authorizations/issue`, 본문 `{authKey, customerKey}`,
  200 → `{billingKey, customerKey, card{…}, …}`
- 빌링키 삭제: `DELETE /v1/billing/{billingKey}`, 200 빈 본문
- 인증: `Authorization: Basic base64(시크릿키 + ":")`. 콜론을 빠뜨리면 401 이다.
- 멱등: `Idempotency-Key` 헤더, 300자 이하, POST 에만 적용, 15일 보관
- 오류: `{code, message}`. 카드 거절은 400(`INVALID_CARD_NUMBER` 등) **또는 403**
  (`REJECT_CARD_COMPANY`·`EXCEED_MAX_AUTH_COUNT`)으로 온다.
- `customerKey`: 영문·숫자·`-_=.@` 로 2~50자, 특수문자 1개 이상
- 키 종류: API 개별 연동 **시크릿 키**(`test_sk_`·`live_sk_`)만 빌링 API 를 부른다.
  클라이언트 키(`ck`)·위젯 키(`gck`/`gsk`)는 부르지 못한다.
- 웹훅: 서명 헤더가 **없다**. `BILLING_DELETED`·`PAYMENT_STATUS_CHANGED` 이벤트는 API
  재조회로 검증해야 한다.

## 🔒 분류 규칙 — 상태 코드만으로 가르지 않는다

토스는 카드사 거절을 403 으로도 준다. 따라서 *"4xx 는 거절, 5xx 는 장애"* 로 접으면
`REJECT_CARD_COMPANY` 가 장애로 보인다. 반대로 401(`UNAUTHORIZED_KEY`)은 **우리 키가
틀린 것**인데 거절로 접으면 점주에게 카드를 바꾸라고 말하게 된다. 그래서:

- 2xx + `billingKey` → `issued` (키가 없으면 `issued`+`None`, 게이트웨이가 UNAVAILABLE 로 접는다)
- 401 · 404 · 429 · 5xx · 3xx · JSON 아님 · 4xx 인데 `code` 없음 → `unreachable`
- 그 밖의 4xx + `code` → `declined` + 그 코드

## 🔒 값이 아니라 종류만 남긴다

`auth_key`(일회용 인증값)·`billing_key`(재사용 가능한 청구 권한)·시크릿 키는 로그·예외
문장 어디에도 싣지 않는다. httpx 예외 문장에는 URL 이 들어가고, 삭제 URL 에는 빌링키가
들어간다 — 그래서 예외는 **종류 이름만** 옮기고 문장은 버린다.

🔴 **httpx 자신이 URL 을 INFO 로 찍는다** (`HTTP Request: DELETE https://…/v1/billing/<키>`,
실측 2026-09-04 — 로그 센서가 잡았다). 그 줄은 우리 코드가 아니라 라이브러리가 남기므로,
`httpx` 로거에 빌링키 자리를 지우는 필터를 단다(`_RedactBillingKeyFilter`). 줄을 없애지
않고 값만 지운다 — 없애면 "요청이 나갔는가" 를 로그로 볼 수 없게 된다.
"""

from __future__ import annotations

import base64
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from src.infrastructure.drivers.payment_gateway import BillingKeyResult

_log = logging.getLogger(__name__)

TOSS_API_BASE_URL = "https://api.tosspayments.com"
ISSUE_PATH = "/v1/billing/authorizations/issue"
REVOKE_PATH = "/v1/billing/{billing_key}"

#: 빌링 API 를 부를 수 있는 키의 모양. `ck`(클라이언트)·`gck`/`gsk`(위젯)는 여기 걸린다.
SECRET_KEY_PATTERN = re.compile(r"^(test|live)_sk_[A-Za-z0-9_-]{8,}$")

#: 토스 `customerKey` 규칙. `customer_key_for` 의 출력이 이것을 만족해야 한다
#: (`test_toss_billing_transport.py` 가 고정한다).
CUSTOMER_KEY_PATTERN = re.compile(r"^[A-Za-z0-9\-_=.@]{2,50}$")

#: 4xx 중에서도 **카드 답이 아닌 것** — 우리 키·경로·한도 문제라 점주가 고칠 수 없다.
_NOT_A_CARD_ANSWER = frozenset({401, 404, 429})

_VENDOR = "toss"


class TossCredentialError(ValueError):
    """`PAYMENT_GATEWAY_API_KEY` 가 빌링 API 를 부를 수 있는 시크릿 키가 아니다.

    🔒 메시지에 값을 싣지 않는다 — 조립 오류는 Cloud Run 로그에 그대로 남는다.
    """


#: `/v1/billing/<빌링키>` 의 키 자리. `/v1/billing/authorizations/…` 는 키가 아니라 건드리지 않는다.
_BILLING_KEY_IN_URL = re.compile(r"(/v1/billing/)(?!authorizations/)[^\s\"'?#]+")
_REDACTED = "[billing-key-redacted]"


class _RedactBillingKeyFilter(logging.Filter):
    """`httpx` 로거의 `HTTP Request: DELETE <url>` 줄에서 빌링키를 지운다.

    필터는 레코드를 **통과시키되** `msg`·`args` 안의 URL 문자열만 바꾼다. httpx 는 URL 을
    `httpx.URL` 객체로 args 에 싣기 때문에 문자열로 바꿔 지운다.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_redact_arg(arg) for arg in record.args)
        return True


def _redact(text: str) -> str:
    return _BILLING_KEY_IN_URL.sub(rf"\g<1>{_REDACTED}", text)


def _redact_arg(arg: Any) -> Any:
    if isinstance(arg, (int, float, bool)) or arg is None:
        return arg
    text = str(arg)
    return _redact(text) if "/v1/billing/" in text else arg


def _install_httpx_redaction() -> None:
    """한 번만 단다 — 전송을 여러 개 만들어도 필터는 하나다."""
    logger = logging.getLogger("httpx")
    if not any(isinstance(existing, _RedactBillingKeyFilter) for existing in logger.filters):
        logger.addFilter(_RedactBillingKeyFilter())


def _basic_token(secret_key: str) -> str:
    """토스 규칙: 시크릿 키 뒤에 `:` 를 붙여 base64. 비밀번호 자리는 비어 있다."""
    return base64.b64encode(f"{secret_key}:".encode("ascii")).decode("ascii")


def _json_object(response: Any) -> dict[str, Any] | None:
    try:
        body = response.json()
    except Exception:  # noqa: BLE001 - JSON 이 아닌 본문은 전부 같은 뜻이다
        return None
    return body if isinstance(body, dict) else None


def _status_of(response: Any) -> int:
    try:
        return int(getattr(response, "status_code", 0))
    except (TypeError, ValueError):
        return 0


@dataclass
class TossBillingKeyTransport:
    """토스페이먼츠 `BillingKeyTransport`.

    `client` 는 `httpx.Client` 호환이면 된다 — 테스트는 `httpx.MockTransport` 를 꽂는다.
    비워 두면 `base_url`·`timeout_s` 로 직접 만든다.
    """

    secret_key: str = field(repr=False)
    client: Any = None
    timeout_s: float = 10.0
    base_url: str = TOSS_API_BASE_URL
    vendor: str = field(default=_VENDOR, init=False)

    def __post_init__(self) -> None:
        cleaned = (self.secret_key or "").strip()
        if not SECRET_KEY_PATTERN.match(cleaned):
            raise TossCredentialError(
                "PAYMENT_GATEWAY_API_KEY 가 토스 API 개별 연동 시크릿 키 모양"
                "(test_sk_… / live_sk_…)이 아닙니다 — 클라이언트 키(ck)·위젯 키(gck/gsk)는 "
                "빌링 API 를 부를 수 없습니다"
            )
        self.secret_key = cleaned
        _install_httpx_redaction()
        if self.client is None:
            import httpx

            self.client = httpx.Client(base_url=self.base_url, timeout=self.timeout_s)

    @classmethod
    def from_credentials(cls, credentials: Mapping[str, str]) -> TossBillingKeyTransport:
        """composition 의 `credentials` dict 에서 만든다.

        토스 웹훅에는 서명이 없어 `api_key` 만 읽는다.
        """
        return cls(secret_key=credentials.get("api_key", ""))

    # ── 계약 ─────────────────────────────────────────────────────────────────

    def issue(self, *, customer_key: str, auth_key: str, idempotency_key: str) -> BillingKeyResult:
        try:
            response = self.client.post(
                ISSUE_PATH,
                json={"authKey": auth_key, "customerKey": customer_key},
                headers=self._headers(idempotency_key),
            )
        except Exception as exc:  # noqa: BLE001 - 닿지 못한 것은 전부 같은 값이다
            # 🔒 `str(exc)` 를 옮기지 않는다 — URL·본문 조각에 키가 섞일 수 있다.
            _log.warning("toss billing issue: transport failure (%s)", type(exc).__name__)
            return BillingKeyResult(status="unreachable")
        return self._classify_issue(response)

    def revoke(self, *, customer_key: str, billing_key: str, idempotency_key: str) -> bool:
        try:
            response = self.client.delete(
                REVOKE_PATH.format(billing_key=quote(billing_key, safe="")),
                headers=self._headers(idempotency_key),
            )
        except Exception as exc:  # noqa: BLE001
            _log.warning("toss billing revoke: transport failure (%s)", type(exc).__name__)
            return False
        status = _status_of(response)
        # 🔒 404 는 "이미 없다" — 목표 상태(그 키로 더는 청구할 수 없다)가 성립해 있다.
        revoked = 200 <= status < 300 or status == 404
        _log.info("toss billing revoke: http=%s revoked=%s", status, revoked)
        return revoked

    # ── 내부 ─────────────────────────────────────────────────────────────────

    def _headers(self, idempotency_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Basic {_basic_token(self.secret_key)}",
            "Content-Type": "application/json",
            "Idempotency-Key": idempotency_key,
        }

    @staticmethod
    def _classify_issue(response: Any) -> BillingKeyResult:
        status = _status_of(response)
        body = _json_object(response)

        if 200 <= status < 300:
            if body is None:
                _log.warning("toss billing issue: http=%s body is not json", status)
                return BillingKeyResult(status="unreachable")
            raw_key = body.get("billingKey")
            billing_key = raw_key.strip() if isinstance(raw_key, str) else ""
            _log.info("toss billing issue: http=%s issued=%s", status, bool(billing_key))
            return BillingKeyResult(status="issued", billing_key=billing_key or None)

        code = body.get("code") if body is not None else None
        code = code.strip() if isinstance(code, str) else ""

        if status < 400 or status in _NOT_A_CARD_ANSWER or status >= 500 or not code:
            _log.warning("toss billing issue: http=%s code=%s -> unreachable", status, code)
            return BillingKeyResult(status="unreachable")

        # 🔒 사유는 **코드만** 옮긴다. `message` 에는 카드사 안내 문구가 섞인다.
        _log.info("toss billing issue: http=%s code=%s -> declined", status, code)
        return BillingKeyResult(status="declined", decline_code=code)
