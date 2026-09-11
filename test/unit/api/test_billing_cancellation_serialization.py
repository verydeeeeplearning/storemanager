"""BIL-02 billing mutation response contract.

Operation identity and provider references stay service-only values.  The
public response keeps the existing entitlement contract while the durable
operation ledger records provider outcomes.  An UNKNOWN provider result must
not become a fabricated PAYMENT_DECLINED state.
"""

from __future__ import annotations

from src.domain.entities.onboarding import BillingState
from src.infrastructure.api.onboarding import (
    PaymentMethodDTO,
    SubscriptionDTO,
)


def test_cancelled_subscription_keeps_the_existing_response_contract() -> None:
    payload = SubscriptionDTO(
        state=BillingState.CANCELLED,
        billableStores=3,
    ).model_dump(by_alias=True, mode="json")

    assert payload == {
        "state": "CANCELLED",
        "billableStores": 3,
        "declineReason": None,
        "billingRevision": 0,
        "operationKind": None,
        "operationState": "IDLE",
    }


def test_provider_unknown_keeps_entitlement_state_and_is_not_a_decline() -> None:
    payload = SubscriptionDTO(
        state=BillingState.PENDING,
        billableStores=0,
    ).model_dump(by_alias=True, mode="json")

    assert payload["state"] == "PAYMENT_PENDING"
    assert payload["declineReason"] is None


def test_payment_method_response_preserves_cancelled_entitlement() -> None:
    payload = PaymentMethodDTO(
        state=BillingState.CANCELLED,
        hasPaymentMethod=True,
    ).model_dump(by_alias=True, mode="json")

    assert payload["state"] == "CANCELLED"
    assert payload["hasPaymentMethod"] is True
    assert "customerRef" not in payload
    assert "pgCustomerRef" not in payload
    assert "paymentMethodToken" not in payload
