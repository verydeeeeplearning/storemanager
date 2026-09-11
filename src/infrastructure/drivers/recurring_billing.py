"""Vendor-neutral recurring charge result classification (PLAN_66 BIL-03).

The provider-specific transport is intentionally not selected here.  The
adapter accepts only an opaque amount reference until BIL-04 fixes price/tax
policy and a provider contract is approved.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol
from urllib.parse import quote

from src.domain.interfaces.ports import ChargeOutcome, PaymentChargeResult

ChargeTransportStatus = Literal["succeeded", "declined", "unknown"]


@dataclass(frozen=True)
class ChargeTransportResult:
    """Minimal provider transport result; raw response bodies stay at the edge."""

    status: ChargeTransportStatus
    provider_ref: str | None = None
    decline_code: str | None = None


class RecurringChargeTransport(Protocol):
    def charge(self, **kwargs: str) -> ChargeTransportResult: ...

    def query_charge(self, **kwargs: str) -> ChargeTransportResult: ...


def classify_charge_result(
    result: ChargeTransportResult | Mapping[str, object],
) -> PaymentChargeResult:
    """Map provider vocabulary to the three safe Store OS outcomes.

    Success without a transaction reference is UNKNOWN: the local ledger cannot
    claim that a charge happened without a durable provider identity.
    """

    status = result.status if isinstance(result, ChargeTransportResult) else result.get("status")
    provider_ref = (
        result.provider_ref
        if isinstance(result, ChargeTransportResult)
        else result.get("provider_ref")
    )
    decline_code = (
        result.decline_code
        if isinstance(result, ChargeTransportResult)
        else result.get("decline_code")
    )
    normalized = str(status or "").strip().lower()
    ref = provider_ref.strip() if isinstance(provider_ref, str) else None
    if ref == "":
        ref = None
    if normalized == "succeeded" and ref:
        return PaymentChargeResult(outcome=ChargeOutcome.SUCCEEDED, provider_ref=ref)
    if normalized == "declined":
        code = decline_code.strip() if isinstance(decline_code, str) else ""
        return PaymentChargeResult(
            outcome=ChargeOutcome.DECLINED,
            decline_reason=code or "declined",
        )
    return PaymentChargeResult(
        outcome=ChargeOutcome.UNKNOWN,
        provider_ref=ref,
        decline_reason="missing_provider_ref" if normalized == "succeeded" else "provider_unknown",
    )


class TransportRecurringChargeGateway:
    """Small adapter that keeps raw provider transport outside the ledger."""

    def __init__(self, transport: RecurringChargeTransport) -> None:
        self._transport = transport

    def charge(self, **kwargs: str) -> PaymentChargeResult:
        return classify_charge_result(self._transport.charge(**kwargs))

    def query_charge(self, **kwargs: str) -> PaymentChargeResult:
        return classify_charge_result(self._transport.query_charge(**kwargs))


class TossRecurringChargeGateway:
    """Toss collection and order query, verified against official docs 2026-09-10.

    POST /v1/billing/{billingKey}; GET /v1/payments/orders/{orderId}.
    API guide requires at least 60s approval timeout. Query never needs a card
    key and a 404 never authorizes another POST (provider dedup expires at 15d).
    """

    def __init__(self, *, secret_key: str, authorizations: object, client: object = None) -> None:
        from src.infrastructure.billing.collection_worker import (
            PostgresCollectionAuthorizationStore,
        )
        from src.infrastructure.drivers.toss_billing import TossBillingKeyTransport

        if not isinstance(authorizations, PostgresCollectionAuthorizationStore):
            raise TypeError("durable collection authorization store is required")
        self._authorizations = authorizations
        self._transport = TossBillingKeyTransport(
            secret_key=secret_key,
            client=client,
            timeout_s=65.0,
        )

    def close(self) -> None:
        self._transport.client.close()

    @staticmethod
    def _unknown(reason: str) -> PaymentChargeResult:
        return PaymentChargeResult(outcome=ChargeOutcome.UNKNOWN, decline_reason=reason)

    def charge(
        self,
        *,
        tenant_id: str,
        customer_ref: str,
        amount_ref: str,
        plan_ref: str,
        billing_period: str,
        idempotency_key: str,
    ) -> PaymentChargeResult:
        from src.infrastructure.drivers.payment_gateway import customer_key_for

        authorization = self._authorizations.for_intent(
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
            amount_ref=amount_ref,
            plan_ref=plan_ref,
        )
        # for_intent verifies the frozen amount/plan/store count on the ledger.
        # These parameters additionally bind this caller to the same period.
        if authorization.billing_period != billing_period or not amount_ref or not plan_ref:
            return self._unknown("authorization_mismatch")
        if not customer_ref:
            return self._unknown("billing_key_missing")
        try:
            response = self._transport.client.post(
                "/v1/billing/" + quote(customer_ref, safe=""),
                json={
                    "customerKey": customer_key_for(tenant_id),
                    "amount": authorization.amount_minor,
                    "taxFreeAmount": authorization.tax_free_amount_minor,
                    "taxExemptionAmount": authorization.tax_exemption_amount_minor,
                    "orderId": authorization.order_id,
                    "orderName": authorization.order_name,
                },
                headers=self._transport._headers(idempotency_key),
            )
        except Exception:  # noqa: BLE001 - do not log exception URLs containing billing keys
            return self._unknown("transport_lost")
        return self._classify(response, authorization, query=False)

    def query_charge(
        self,
        *,
        tenant_id: str,
        customer_ref: str,
        billing_period: str,
        idempotency_key: str,
        provider_ref: str | None = None,
    ) -> PaymentChargeResult:
        del customer_ref  # May already have been revoked; the order identity survives.
        authorization = self._authorizations.for_intent(
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
        )
        if authorization.billing_period != billing_period:
            return self._unknown("authorization_mismatch")
        try:
            response = self._transport.client.get(
                "/v1/payments/orders/" + authorization.order_id,
                headers=self._transport._headers(idempotency_key),
            )
        except Exception:  # noqa: BLE001
            return self._unknown("query_transport_lost")
        result = self._classify(response, authorization, query=True)
        if provider_ref and result.provider_ref and result.provider_ref != provider_ref:
            return self._unknown("provider_identity_mismatch")
        return result

    def _classify(
        self, response: object, authorization: object, *, query: bool
    ) -> PaymentChargeResult:
        from src.infrastructure.billing.collection_worker import CollectionAuthorization
        from src.infrastructure.drivers.payment_gateway import customer_key_for
        from src.infrastructure.drivers.toss_billing import _json_object, _status_of

        assert isinstance(authorization, CollectionAuthorization)
        status = _status_of(response)
        body = _json_object(response)
        if not body:
            return self._unknown("invalid_provider_response")
        if not 200 <= status < 300:
            # Explicit decline allowlist; configuration errors, 409, timeouts,
            # expired idempotency and missing query results remain unresolved.
            code = body.get("code")
            declines = {
                "REJECT_CARD_COMPANY",
                "EXCEED_MAX_DAILY_PAYMENT_COUNT",
                "EXCEED_MAX_PAYMENT_AMOUNT",
                "EXCEED_MAX_ONE_DAY_AMOUNT",
                "NOT_AVAILABLE_PAYMENT",
                "INVALID_CARD_EXPIRATION",
                "INVALID_STOPPED_CARD",
                "INVALID_CARD_LOST_OR_STOLEN",
            }
            if not query and status in {400, 403} and isinstance(code, str) and code in declines:
                return PaymentChargeResult(outcome=ChargeOutcome.DECLINED, decline_reason=code)
            return self._unknown("query_unresolved" if query else "provider_unresolved")
        if (
            body.get("orderId") != authorization.order_id
            or type(body.get("totalAmount")) is not int
            or body.get("totalAmount") != authorization.amount_minor
            or body.get("currency") != authorization.currency
            or body.get("type") != "BILLING"
            or (
                body.get("customerKey") is not None
                and body.get("customerKey") != customer_key_for(authorization.tenant_id)
            )
        ):
            return self._unknown("provider_identity_or_amount_mismatch")
        ref = body.get("paymentKey")
        if not isinstance(ref, str) or not ref.strip() or len(ref) > 200:
            return self._unknown("missing_provider_ref")
        payment_status = body.get("status")
        if payment_status == "DONE":
            return PaymentChargeResult(outcome=ChargeOutcome.SUCCEEDED, provider_ref=ref)
        if payment_status in {"ABORTED", "EXPIRED"}:
            return PaymentChargeResult(outcome=ChargeOutcome.DECLINED, decline_reason="not_paid")
        # CANCELED/PARTIAL_CANCELED needs refund/credit reconciliation. It is
        # neither a new collection success nor evidence that no payment occurred.
        return self._unknown("provider_payment_requires_reconciliation")
