"""벤더 중립 결제 어댑터 (PLAN_60 P1.4 · A1).

여기서 지키는 것 넷:

1. **결과 분류** — *"카드 거절"* 과 *"PG 에 못 닿음"* 이 갈라진 채로 화면까지 간다.
2. **게이트 규칙** — 성공인데 키가 없으면 성공이 아니다.
3. **멱등** — 같은 등록은 한 번, **다른 카드는 다른 키**.
4. **웹훅 서명** — 상수 시간 비교, 실패는 예외가 아니라 `False`.

그리고 아직 **벤더 전송이 0건**이라는 사실을 등재한다.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

import pytest
from src.domain.interfaces.ports import PaymentGatewayPort, PaymentOutcome
from src.infrastructure.drivers.payment_gateway import (
    VENDOR_TRANSPORTS,
    BillingKeyPaymentGateway,
    BillingKeyResult,
    BillingKeyTransport,
    UnknownPaymentVendor,
    build_billing_key_transport,
    customer_key_for,
    idempotency_key_for,
    verify_webhook_signature,
)

_TENANT = "00000000-0000-4000-8000-000000000001"


class _Transport:
    """호출을 기록하는 전송 대역. 🔒 예외를 던지지 않는다 — 계약이 그렇다."""

    vendor = "fake"

    def __init__(self, result: BillingKeyResult | None = None, *, revoked: bool = True) -> None:
        self._result = result or BillingKeyResult(status="issued", billing_key="bk_live_1")
        self._revoked = revoked
        self.issued: list[dict[str, Any]] = []
        self.revocations: list[dict[str, Any]] = []

    def issue(self, **kwargs: Any) -> BillingKeyResult:
        self.issued.append(kwargs)
        return self._result

    def revoke(self, **kwargs: Any) -> bool:
        self.revocations.append(kwargs)
        return self._revoked


def _gateway(result: BillingKeyResult | None = None, **kw: Any) -> tuple[Any, _Transport]:
    transport = _Transport(result, **kw)
    return BillingKeyPaymentGateway(transport=transport), transport


# ── 포트 계약 ─────────────────────────────────────────────────────────────────


def test_the_adapter_satisfies_the_port() -> None:
    """🔒 프로토콜 대조 — 메서드 이름이 하나만 어긋나도 조립 시점이 아니라 **첫 결제**에서
    발화한다(덕 타이핑)."""
    gateway, _ = _gateway()
    assert isinstance(gateway, PaymentGatewayPort)


def test_the_fake_transport_satisfies_the_transport_protocol() -> None:
    """양성 대조 — 대역이 계약을 만족하지 않으면 위 테스트들이 헛것을 검사한다."""
    assert isinstance(_Transport(), BillingKeyTransport)


def test_setup_gives_the_vendor_and_the_derived_customer_key_without_calling_the_vendor() -> None:
    """결제창을 열기 전에 클라이언트가 받는 것 — 벤더 이름과 **서버가 파생한** customer key.

    🔒 벤더를 부르지 않는다. 결제 화면을 열어 보기만 한 사용자가 벤더 한도를 쓰면 안 된다.
    """
    gateway, transport = _gateway()
    setup = gateway.setup(tenant_id=_TENANT)
    assert setup.vendor == "fake"
    assert setup.customer_key == customer_key_for(_TENANT)
    assert transport.issued == [] and transport.revocations == []


# ── 결과 분류 ─────────────────────────────────────────────────────────────────


def test_a_successful_issue_opens_the_gate() -> None:
    gateway, _ = _gateway()
    registration = gateway.register(
        tenant_id=_TENANT, payment_method_token="authkey_1", plan_ref="plan:basic"
    )
    assert registration.outcome is PaymentOutcome.SUCCEEDED
    assert registration.customer_ref == "bk_live_1"
    assert registration.opens_the_gate


def test_a_decline_is_not_an_outage() -> None:
    """🔒 거절은 **사용자가 고칠 수 있는 것**이다 — 사유 코드가 화면까지 가야 한다."""
    gateway, _ = _gateway(BillingKeyResult(status="declined", decline_code="INSUFFICIENT_FUNDS"))
    registration = gateway.register(
        tenant_id=_TENANT, payment_method_token="authkey_1", plan_ref="plan:basic"
    )
    assert registration.outcome is PaymentOutcome.DECLINED
    assert registration.decline_reason == "INSUFFICIENT_FUNDS"
    assert not registration.opens_the_gate


def test_an_outage_is_not_a_decline() -> None:
    """🔴 둘을 합치면 **장애 중에 점주에게 "카드를 확인하세요"** 를 띄운다."""
    gateway, _ = _gateway(BillingKeyResult(status="unreachable"))
    registration = gateway.register(
        tenant_id=_TENANT, payment_method_token="authkey_1", plan_ref="plan:basic"
    )
    assert registration.outcome is PaymentOutcome.UNAVAILABLE
    assert registration.decline_reason is None


def test_issued_without_a_key_is_an_outage_not_a_success() -> None:
    """🔒 200 인데 키가 없다 — 성공으로 접으면 **청구할 수 없는 유료 구독**이 선다.

    ⚠️ `opens_the_gate` 가 어차피 막지만, 거기에만 기대면 화면에는 "성공" 이 뜨고
    상태만 안 넘어가 원인이 사라진다. 어댑터가 먼저 분류한다.
    """
    for empty in (None, "", "   "):
        gateway, _ = _gateway(BillingKeyResult(status="issued", billing_key=empty))
        registration = gateway.register(
            tenant_id=_TENANT, payment_method_token="authkey_1", plan_ref="plan:basic"
        )
        assert registration.outcome is PaymentOutcome.UNAVAILABLE, f"billing_key={empty!r}"


def test_a_decline_without_a_code_still_carries_a_reason() -> None:
    """사유가 비어도 `None` 으로 두지 않는다 — 화면이 이유를 못 쓴다."""
    gateway, _ = _gateway(BillingKeyResult(status="declined", decline_code="  "))
    registration = gateway.register_method(tenant_id=_TENANT, payment_method_token="authkey_1")
    assert registration.decline_reason == "declined"


# ── 나가지 않는 경우 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("tenant", "token"), [("", "authkey_1"), ("   ", "authkey_1"), (_TENANT, ""), (_TENANT, "  ")]
)
def test_empty_input_never_reaches_the_vendor(tenant: str, token: str) -> None:
    """🔒 빈 값으로 나가면 벤더 한도만 쓰고 거절을 받는데, 그 거절은 *"카드 문제"* 로
    읽혀 점주에게 카드를 바꾸라고 말한다."""
    gateway, transport = _gateway()
    registration = gateway.register(tenant_id=tenant, payment_method_token=token, plan_ref="p:1")
    assert registration.outcome is PaymentOutcome.DECLINED
    assert registration.decline_reason == "missing_field"
    assert transport.issued == [], "빈 입력이 벤더까지 나갔다"


def test_a_missing_plan_ref_is_a_missing_field_not_an_empty_plan() -> None:
    """🔒 포트가 `register_method` 를 따로 둔 이유 — 빈 `plan_ref` 로 구독을 만들지 않는다."""
    gateway, transport = _gateway()
    registration = gateway.register(
        tenant_id=_TENANT, payment_method_token="authkey_1", plan_ref="  "
    )
    assert registration.decline_reason == "missing_plan_ref"
    assert transport.issued == []


def test_register_method_does_not_require_a_plan() -> None:
    """카드 교체는 구독 생성이 아니다 — 플랜을 묻지 않는다."""
    gateway, transport = _gateway()
    registration = gateway.register_method(tenant_id=_TENANT, payment_method_token="authkey_2")
    assert registration.outcome is PaymentOutcome.SUCCEEDED
    assert len(transport.issued) == 1


# ── 멱등 ──────────────────────────────────────────────────────────────────────


def test_the_same_registration_carries_the_same_idempotency_key() -> None:
    gateway, transport = _gateway()
    for _ in range(2):
        gateway.register(tenant_id=_TENANT, payment_method_token="authkey_1", plan_ref="p:1")
    keys = {call["idempotency_key"] for call in transport.issued}
    assert len(keys) == 1, "같은 등록이 두 개의 멱등키로 나갔다 — 두 번 과금될 수 있다"


def test_a_different_card_gets_a_different_idempotency_key() -> None:
    """🔴 테넌트+연산만으로 키를 만들면 **카드 교체가 중복으로 접힌다** — 점주는 카드를
    바꿨다고 믿는데 옛 카드가 그대로 남는다."""
    gateway, transport = _gateway()
    gateway.register_method(tenant_id=_TENANT, payment_method_token="authkey_old")
    gateway.register_method(tenant_id=_TENANT, payment_method_token="authkey_new")
    keys = {call["idempotency_key"] for call in transport.issued}
    assert len(keys) == 2


def test_issue_and_revoke_do_not_share_a_key() -> None:
    """연산이 다르면 키도 다르다 — 아니면 폐기가 발급의 중복으로 접힌다."""
    subject = "same-subject"
    assert idempotency_key_for(
        tenant_id=_TENANT, operation="issue", subject=subject
    ) != idempotency_key_for(tenant_id=_TENANT, operation="revoke", subject=subject)


def test_the_idempotency_key_never_carries_the_raw_token() -> None:
    """🔒 멱등키는 헤더로 나가고 벤더 로그에 남는다 — 원문을 실으면 안 된다."""
    token = "authkey_super_secret_value"
    key = idempotency_key_for(tenant_id=_TENANT, operation="issue", subject=token)
    assert token not in key


# ── customer key 파생 ─────────────────────────────────────────────────────────


def test_the_customer_key_is_deterministic_and_not_the_tenant_id() -> None:
    """재시도가 같은 고객에 붙어야 한다. 그리고 내부 식별자가 그대로 나가지 않는다."""
    first = customer_key_for(_TENANT)
    assert first == customer_key_for(f"  {_TENANT}  ")
    assert _TENANT not in first


def test_different_tenants_get_different_customer_keys() -> None:
    other = "00000000-0000-4000-8000-000000000002"
    assert customer_key_for(_TENANT) != customer_key_for(other)


def test_an_empty_tenant_has_no_customer_key() -> None:
    with pytest.raises(ValueError):
        customer_key_for("   ")


# ── 폐기 ──────────────────────────────────────────────────────────────────────


def test_cancel_revokes_the_billing_key() -> None:
    gateway, transport = _gateway()
    assert gateway.cancel(tenant_id=_TENANT, customer_ref="bk_live_1") is True
    assert transport.revocations[0]["billing_key"] == "bk_live_1"
    assert transport.revocations[0]["customer_key"] == customer_key_for(_TENANT)


def test_cancel_reports_the_vendors_refusal() -> None:
    gateway, _ = _gateway(revoked=False)
    assert gateway.cancel(tenant_id=_TENANT, customer_ref="bk_live_1") is False


@pytest.mark.parametrize(("tenant", "ref"), [("", "bk_1"), (_TENANT, "  ")])
def test_cancel_with_empty_input_never_reaches_the_vendor(tenant: str, ref: str) -> None:
    gateway, transport = _gateway()
    assert gateway.cancel(tenant_id=tenant, customer_ref=ref) is False
    assert transport.revocations == []


# ── 웹훅 서명 ─────────────────────────────────────────────────────────────────


def _sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_a_valid_signature_verifies() -> None:
    body, secret = b'{"event":"BILLING_KEY_ISSUED"}', "whsec_1"
    assert verify_webhook_signature(body=body, signature=_sign(body, secret), secret=secret)


def test_the_sha256_prefix_form_verifies_too() -> None:
    body, secret = b"{}", "whsec_1"
    assert verify_webhook_signature(
        body=body, signature=f"sha256={_sign(body, secret)}", secret=secret
    )


@pytest.mark.parametrize(
    ("body", "signature", "secret"),
    [
        (b"{}", _sign(b"{}", "whsec_1"), "whsec_other"),
        (b'{"tampered":1}', _sign(b"{}", "whsec_1"), "whsec_1"),
        (b"{}", "", "whsec_1"),
        (b"{}", _sign(b"{}", "whsec_1"), ""),
        (b"{}", "not-hex", "whsec_1"),
    ],
)
def test_forged_or_unconfigured_signatures_are_refused(
    body: bytes, signature: str, secret: str
) -> None:
    """🔒 **`False` 이지 예외가 아니다.** 공개 엔드포인트라 위조는 정상 흐름의 일부이고,
    예외로 만들면 500 이 나가 공격자에게 "서버가 흔들린다" 는 신호를 준다."""
    assert verify_webhook_signature(body=body, signature=signature, secret=secret) is False


def test_signature_comparison_is_constant_time() -> None:
    """🔒 `==` 로 비교하면 첫 불일치 바이트에서 빠져나와 응답 시간이 정답의 접두사 길이를
    흘린다. 소스에서 `compare_digest` 사용을 고정한다 — 타이밍을 직접 재면 플래키하다."""
    from pathlib import Path

    source = Path("src/infrastructure/drivers/payment_gateway.py").read_text(encoding="utf-8")
    assert "hmac.compare_digest" in source
    assert "expected == candidate" not in source


# ── ✅ 벤더 등록부 ────────────────────────────────────────────────────────────


def test_toss_is_the_only_registered_vendor() -> None:
    """✅ **B1(PG 벤더 선정) 결정 — 토스페이먼츠 (2026-09-04).**

    종전 이 자리는 `VENDOR_TRANSPORTS == {}` 로 **공백을 등재**하던 센서였다
    (`[[register-gaps-as-sensors]]`). 전송이 생겼으므로 지우지 않고 옮겨 적는다 — 그 센서가
    요구한 네 항목(① 전송 실패는 값 `unreachable` ② 거절은 `declined`+코드 ③ 멱등키가
    헤더에 실린다 ④ 키가 로그에 나가지 않는다)은 `test_toss_billing_transport.py` 가
    실 전송에 대해 확인한다.

    ⚠️ 여기서 고정하는 것은 **등록부에 토스 하나뿐**이라는 사실이다. 벤더가 늘면 이
    단언을 넓히기 전에 그 벤더의 계약 테스트부터 같은 네 항목으로 써야 한다.
    """
    assert set(VENDOR_TRANSPORTS) == {"toss"}, (
        f"등록된 벤더가 {sorted(VENDOR_TRANSPORTS)} 다 — 새 벤더는 계약 테스트 4항목과 함께 "
        "등록하고 이 단언을 넓혀라"
    )


def test_an_unknown_vendor_has_no_default() -> None:
    """⚠️ 오타 난 벤더명이 조용히 어딘가로 붙는 것이 이 자리에서 가능한 최악이다."""
    with pytest.raises(UnknownPaymentVendor) as caught:
        build_billing_key_transport("tosspaymnets", credentials={"api_key": "k"})
    assert "tosspaymnets" in str(caught.value), "오류가 무엇을 못 찾았는지 말하지 않는다"
