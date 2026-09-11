"""BIL-03 provider result classification and safe transport adapter."""

from src.domain.interfaces.ports import ChargeOutcome, PaymentChargeResult
from src.infrastructure.drivers.recurring_billing import (
    ChargeTransportResult,
    TransportRecurringChargeGateway,
    classify_charge_result,
)


def test_success_requires_an_opaque_provider_reference() -> None:
    result = classify_charge_result(
        ChargeTransportResult(status="succeeded", provider_ref="charge-1")
    )
    assert result == PaymentChargeResult(outcome=ChargeOutcome.SUCCEEDED, provider_ref="charge-1")

    missing = classify_charge_result(ChargeTransportResult(status="succeeded"))
    assert missing.outcome is ChargeOutcome.UNKNOWN
    assert missing.decline_reason == "missing_provider_ref"


def test_decline_keeps_only_a_stable_code() -> None:
    result = classify_charge_result({"status": "declined", "decline_code": "  card_declined  "})
    assert result.outcome is ChargeOutcome.DECLINED
    assert result.decline_reason == "card_declined"
    assert result.provider_ref is None


def test_unknown_and_unrecognised_provider_statuses_are_reconcilable() -> None:
    for raw in (
        ChargeTransportResult(status="unknown", provider_ref="maybe-1"),
        {"status": "transport_error"},
        {"status": None},
    ):
        result = classify_charge_result(raw)
        assert result.outcome is ChargeOutcome.UNKNOWN


def test_transport_adapter_forwards_charge_and_query_without_reclassification_at_ledger() -> None:
    class Transport:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, str]]] = []

        def charge(self, **kwargs: str) -> ChargeTransportResult:
            self.calls.append(("charge", kwargs))
            return ChargeTransportResult(status="succeeded", provider_ref="provider-1")

        def query_charge(self, **kwargs: str) -> ChargeTransportResult:
            self.calls.append(("query", kwargs))
            return ChargeTransportResult(status="succeeded", provider_ref="provider-1")

    transport = Transport()
    gateway = TransportRecurringChargeGateway(transport)
    charge = gateway.charge(
        tenant_id="tenant-a",
        customer_ref="customer-a",
        amount_ref="price-ref",
        plan_ref="plan-ref",
        billing_period="2026-09",
        idempotency_key="idem-1",
    )
    query = gateway.query_charge(
        tenant_id="tenant-a",
        customer_ref="customer-a",
        billing_period="2026-09",
        idempotency_key="idem-1",
        provider_ref="provider-1",
    )

    assert charge.outcome is query.outcome is ChargeOutcome.SUCCEEDED
    assert [kind for kind, _ in transport.calls] == ["charge", "query"]
    assert transport.calls[0][1]["idempotency_key"] == "idem-1"
