"""`PaymentGatewayPort` 실 어댑터 — **벤더 중립** 빌링키 경로 (PLAN_60 P1.4 · A1).

## 🔴 무엇이 막혀 있었나

`PaymentGatewayPort` 를 구현하는 것은 `MockPaymentGatewayAdapter` 하나뿐이고, 그 모의는
`APP_ENV=prod` 에서 **생성 자체가 거부된다**. 그런데 `build_onboarding_service()` 가
그것을 무조건 조립하므로, prod 에서는 "결제가 안 된다" 가 아니라 **API 전체가 안 뜬다**
(실측: prod 조립 탐침이 `MockAdapterInProduction` 에서 멈춘다). 지도 어댑터가 정확히 같은
모양이었고 `NaverLocalSearchAdapter` 가 그것을 풀었다 — 이 파일은 그 선례를 따른다.

## ✅ 벤더 결정 (B1 · 2026-09-04) · 토스페이먼츠

벤더가 정해지기 전에 **벤더가 채우는 자리를 하나로 좁혀 두었다**: `BillingKeyTransport`.
국내 PG 의 정기결제는 구조가 같다 — 클라이언트가 카드로 받은 일회용 인증값을 서버가
**빌링키**로 바꾸고, 이후 청구는 그 키로 한다. 다른 것은 필드 이름·엔드포인트·인증
헤더뿐이다. 토스 구현은 `toss_billing.py` 에 있고 `VENDOR_TRANSPORTS["toss"]` 로 붙는다.
이 파일은 벤더가 바뀌어도 그대로다.

⚠️ **그 구조 판단이 틀릴 수 있는 자리**: 일부 벤더는 빌링키 발급이 서버 호출 없이
클라이언트에서 끝나고 서버는 검증만 한다. 그때는 `issue` 가 "검증"이 되고 계약은 그대로
성립한다 — 어느 쪽이든 *"인증값을 주면 재사용 가능한 키가 나온다"* 는 같다.

## 🥇 여기가 소유하는 것 (벤더가 바뀌어도 안 바뀐다)

| 관심사 | 왜 어댑터가 갖나 |
|---|---|
| 결과 분류 | *"카드 거절"* 과 *"PG 에 못 닿음"* 은 **다른 화면**이다(포트 docstring) |
| 멱등키 | 같은 등록을 두 번 눌러 **두 번 과금**되지 않게 — 벤더가 아니라 우리가 정한다 |
| customer key 파생 | 결정론적이어야 재시도가 같은 고객에 붙는다 |
| 게이트 규칙 | 성공인데 키가 없으면 **성공이 아니다** |

## 🔒 절대 로그에 싣지 않는 것

`payment_method_token`(일회용 인증값) · `billing_key`(재사용 가능한 청구 권한).
후자는 **그 자체로 과금 능력**이다 — 카드번호가 아니라고 해서 덜 민감한 것이 아니다.
그래서 예외 메시지에도 값이 아니라 **종류**만 남긴다.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from src.domain.interfaces.ports import PaymentOutcome, PaymentRegistration, PaymentSetup

#: `customer_key` 파생 네임스페이스. 🔒 **바꾸면 기존 고객과의 연결이 끊긴다** —
#: 재등록이 새 고객으로 붙어 벤더 대시보드에서 한 매장이 둘로 보인다.
CUSTOMER_KEY_NAMESPACE = uuid.UUID("6f1f2f4e-0d5a-4a1e-9b3c-7c4e5f6a8b90")

_ISSUE = "issue"
_REVOKE = "revoke"


@dataclass(frozen=True)
class BillingKeyResult:
    """전송 계층이 돌려주는 것 — **분류는 여기서 끝난다**.

    🔒 `status` 셋이 포트의 `PaymentOutcome` 셋과 1:1 이 **아니다**. `issued` 인데
    `billing_key` 가 없으면 그것은 성공이 아니라 **UNAVAILABLE** 이다(아래 `_registration`).
    벤더가 200 을 주면서 키를 빠뜨리는 일은 실제로 있고, 그때 게이트를 열면 **청구할 수
    없는 유료 구독**이 선다.
    """

    status: Literal["issued", "declined", "unreachable"]
    billing_key: str | None = None
    decline_code: str | None = None


@runtime_checkable
class BillingKeyTransport(Protocol):
    """**벤더가 채우는 유일한 자리.** production 구현은
    `toss_billing.TossBillingKeyTransport` 하나다(B1 결정 2026-09-04).

    구현이 없던 동안 그 부재는 문서가 아니라 테스트로 등재돼 있었다
    (`test_payment_gateway.py::test_no_vendor_transport_is_registered_yet`) — 구현이 생기며
    그 센서는 `test_toss_is_the_only_registered_vendor` 와 토스 계약 테스트
    (`test_toss_billing_transport.py`)로 옮겨 적었다(`[[register-gaps-as-sensors]]`).

    🔒 **예외를 던지지 않는다.** 닿지 못한 것은 `status="unreachable"` 로 **값**으로
    돌려준다. 전송 실패를 예외로 올리면 호출자가 그것을 거절과 같은 `except` 로 받게 되고,
    두 사건이 한 화면으로 합쳐진다 — 이 포트가 존재하는 이유가 바로 그 구별이다.
    """

    #: 감사·로그에 남는 벤더 이름. 값이 아니라 **어디로 갔는지**를 말한다.
    vendor: str

    def issue(
        self, *, customer_key: str, auth_key: str, idempotency_key: str
    ) -> BillingKeyResult: ...

    def revoke(self, *, customer_key: str, billing_key: str, idempotency_key: str) -> bool: ...


def customer_key_for(tenant_id: str) -> str:
    """테넌트 → 벤더 쪽 고객 식별자. **결정론적**이어야 한다.

    재시도·재등록이 같은 고객에 붙어야 벤더 대시보드에서 한 매장이 하나로 보이고,
    빌링키 교체가 *"카드 변경"* 으로 읽힌다.

    ⚠️ **비밀이 아니다.** `tenant_id` 를 아는 사람은 이 값을 계산할 수 있다. 그래도
    `tenant_id` 를 그대로 보내는 것보다 낫다 — 우리 내부 식별자가 외부 대시보드·URL·
    벤더 로그에 그대로 눕지 않는다. 진짜 인가는 벤더 API 키가 하는 것이지 이 값이 아니다.
    """
    cleaned = tenant_id.strip()
    if not cleaned:
        raise ValueError("customer key requires a tenant id")
    return f"storeos-{uuid.uuid5(CUSTOMER_KEY_NAMESPACE, cleaned)}"


def idempotency_key_for(*, tenant_id: str, operation: str, subject: str) -> str:
    """같은 시도를 두 번 보내도 벤더가 한 번으로 세도록.

    🔒 **`subject` 를 섞는다.** 테넌트+연산만으로 만들면 *카드를 바꾸는* 두 번째 등록이
    첫 번째와 같은 키가 되어 벤더가 그것을 중복으로 접는다 — 점주는 카드를 바꿨다고
    믿는데 옛 카드가 그대로 남는다.

    🔒 원문을 싣지 않는다. `subject` 는 일회용 인증값이거나 빌링키이므로 **해시만** 나간다.
    """
    digest = hashlib.sha256(f"{tenant_id}\0{operation}\0{subject}".encode()).hexdigest()
    return f"storeos-{operation}-{digest[:40]}"


def _registration(result: BillingKeyResult) -> PaymentRegistration:
    """전송 결과 → 포트 결과. **여기가 게이트 규칙을 집행한다.**"""
    if result.status == "issued":
        key = (result.billing_key or "").strip()
        if not key:
            # 🔒 200 인데 키가 없다. 성공으로 접으면 **청구할 수 없는 유료 구독**이 선다 —
            #    `PaymentRegistration.opens_the_gate` 가 막긴 하지만, 그 방어에만 기대면
            #    화면에는 "성공" 이 뜨고 상태만 안 넘어가 원인이 사라진다.
            return PaymentRegistration(outcome=PaymentOutcome.UNAVAILABLE)
        return PaymentRegistration(outcome=PaymentOutcome.SUCCEEDED, customer_ref=key)
    if result.status == "declined":
        # 사유는 **코드만** 옮긴다. 벤더 원문 메시지에는 카드 정보 조각이 섞일 수 있다.
        return PaymentRegistration(
            outcome=PaymentOutcome.DECLINED,
            decline_reason=(result.decline_code or "declined").strip() or "declined",
        )
    return PaymentRegistration(outcome=PaymentOutcome.UNAVAILABLE)


@dataclass(frozen=True)
class BillingKeyPaymentGateway:
    """`PaymentGatewayPort` 실 구현 — 벤더 전송 하나만 주입받는다."""

    transport: BillingKeyTransport

    def setup(self, *, tenant_id: str) -> PaymentSetup:
        """벤더 이름 + 서버가 파생한 customer key. 🔒 벤더를 부르지 않는다."""
        return PaymentSetup(vendor=self.transport.vendor, customer_key=customer_key_for(tenant_id))

    def register(
        self, *, tenant_id: str, payment_method_token: str, plan_ref: str
    ) -> PaymentRegistration:
        """구독 개시 — 결제수단을 빌링키로 바꾼다.

        ⚠️ **요금 수치는 여기 없다.** `plan_ref` 는 참조일 뿐이고 금액은 B1(사람) 소관이다
        (포트 docstring). 첫 청구는 구독 상태가 선 **뒤** 별도 경로가 한다 — 등록과 청구를
        한 호출에 묶으면 "등록은 됐는데 청구가 실패" 를 표현할 수 없다.
        """
        if not plan_ref.strip():
            # 🔒 빈 플랜을 "플랜 없음" 으로 통과시키지 않는다 — 그건 누락된 필드다
            #    (포트 `register_method` docstring 이 같은 말을 한다).
            return PaymentRegistration(
                outcome=PaymentOutcome.DECLINED, decline_reason="missing_plan_ref"
            )
        return self._issue(tenant_id=tenant_id, payment_method_token=payment_method_token)

    def register_method(self, *, tenant_id: str, payment_method_token: str) -> PaymentRegistration:
        """결제수단만 교체 — **구독을 만들지 않는다.**"""
        return self._issue(tenant_id=tenant_id, payment_method_token=payment_method_token)

    def cancel(self, *, tenant_id: str, customer_ref: str) -> bool:
        """빌링키를 폐기한다.

        ⚠️ **구독 상태를 여기서 바꾸지 않는다.** 그것은 호출자(제품 상태머신)의 일이고,
        여기서 함께 하면 폐기는 성공했는데 상태만 안 바뀐 경우를 되돌릴 수 없다.
        """
        cleaned_tenant = tenant_id.strip()
        cleaned_ref = customer_ref.strip()
        if not cleaned_tenant or not cleaned_ref:
            return False
        customer_key = customer_key_for(cleaned_tenant)
        return bool(
            self.transport.revoke(
                customer_key=customer_key,
                billing_key=cleaned_ref,
                idempotency_key=idempotency_key_for(
                    tenant_id=cleaned_tenant, operation=_REVOKE, subject=cleaned_ref
                ),
            )
        )

    def _issue(self, *, tenant_id: str, payment_method_token: str) -> PaymentRegistration:
        cleaned_tenant = tenant_id.strip()
        cleaned_token = payment_method_token.strip()
        if not cleaned_tenant or not cleaned_token:
            # 🔒 **나가지 않는다.** 빈 값으로 호출하면 벤더 한도만 쓰고 거절을 받는데,
            #    그 거절은 "카드 문제" 로 읽혀 점주에게 카드를 바꾸라고 말한다.
            return PaymentRegistration(
                outcome=PaymentOutcome.DECLINED, decline_reason="missing_field"
            )
        result = self.transport.issue(
            customer_key=customer_key_for(cleaned_tenant),
            auth_key=cleaned_token,
            idempotency_key=idempotency_key_for(
                tenant_id=cleaned_tenant, operation=_ISSUE, subject=cleaned_token
            ),
        )
        return _registration(result)


class UnknownPaymentVendor(RuntimeError):
    """설정된 벤더에 대응하는 전송 구현이 이 배포판에 없다."""


def _toss_transport(credentials: Mapping[str, str]) -> Any:
    """토스페이먼츠 전송 (B1 결정 2026-09-04). 🔒 지연 import — 등록부는 이 파일이 소유하고,
    벤더 모듈이 이 파일을 import 하므로 위에서 바로 import 하면 순환이 된다."""
    from src.infrastructure.drivers.toss_billing import TossBillingKeyTransport

    return TossBillingKeyTransport.from_credentials(credentials)


#: 벤더 이름 → 전송 팩토리. ✅ **B1 결정(2026-09-04): 토스페이먼츠** —
#: `toss_billing.TossBillingKeyTransport`. 종전에는 비어 있었고 그 공백을
#: `test_no_vendor_transport_is_registered_yet` 가 등재하고 있었다.
#:
#: 🔒 모르는 벤더명에 기본값을 주지 않는 규칙은 그대로다 — 오타 난 벤더명은
#:    `build_payment_gateway_adapter` 가 prod 에서 **무엇이 없는지 말하며** 죽는다
#:    (`build_map_search_adapter` 와 같은 규칙).
VENDOR_TRANSPORTS: dict[str, Any] = {"toss": _toss_transport}


def build_billing_key_transport(vendor: str, *, credentials: dict[str, str]) -> Any:
    """벤더 이름으로 전송을 만든다.

    ⚠️ 모르는 벤더에 **기본값을 주지 않는다.** 오타 난 벤더명이 조용히 어딘가로 붙는 것이
    이 자리에서 가능한 최악이다(`[[hard-fail-default-needs-a-supplier]]`).
    """
    factory = VENDOR_TRANSPORTS.get(vendor.strip().lower())
    if factory is None:
        known = ", ".join(sorted(VENDOR_TRANSPORTS)) or "(등록된 벤더 없음 — B1 미결정)"
        raise UnknownPaymentVendor(
            f"결제 벤더 '{vendor}' 의 전송 구현이 이 배포판에 없습니다. 등록된 벤더: {known}"
        )
    return factory(credentials)


def verify_webhook_signature(
    *,
    body: bytes,
    signature: str,
    secret: str,
) -> bool:
    """웹훅 서명 검증 — HMAC-SHA256, **상수 시간 비교**.

    🔒 `hmac.compare_digest` 를 쓴다. `==` 로 비교하면 첫 불일치 바이트에서 빠져나와
    응답 시간이 정답의 접두사 길이를 흘린다 — 서명을 한 바이트씩 맞춰 나갈 수 있다.

    🔒 **검증 실패는 예외가 아니라 `False`** 다. 웹훅 핸들러는 위조를 정상 흐름의 일부로
    다뤄야 하고(공개 엔드포인트다), 예외로 만들면 500 이 나가 공격자에게 "서버가 흔들린다"
    는 신호를 준다.

    ⚠️ **재전송(replay) 은 이 함수가 막지 않는다.** 타임스탬프 헤더 이름과 포맷이
    벤더마다 다르므로 호출자가 벤더 프로필과 함께 판정한다 — 여기서 짐작하면 틀린
    창(window)을 강제하게 되고, 그 실패는 "웹훅이 가끔 안 온다" 로 보인다.
    """
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    candidate = signature.strip()
    # 벤더에 따라 `sha256=` 접두사를 붙인다. 둘 다 받아 준다.
    if candidate.lower().startswith("sha256="):
        candidate = candidate[len("sha256=") :]
    return hmac.compare_digest(expected, candidate.lower())
