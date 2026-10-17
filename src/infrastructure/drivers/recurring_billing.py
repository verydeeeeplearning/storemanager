"""Recurring charge gateway adapter for the Toss billing API (PLAN_66 BIL-03).

2026-10-07 PLAN_70 B6d: the vendor-neutral layer that used to sit above this adapter
(`TransportRecurringChargeGateway`, `classify_charge_result` and their transport types) was
only built by its own tests and was removed. The adapter below is the one the recurring billing
worker (`scripts/workers/run_recurring_billing.py`) constructs.
"""

from __future__ import annotations

from urllib.parse import quote

from src.domain.interfaces.ports import ChargeOutcome, PaymentChargeResult


class TossRecurringChargeGateway:
    """Toss collection and order query, verified against official docs 2026-09-10.

    POST /v1/billing/{billingKey}; GET /v1/payments/orders/{orderId}.
    API guide requires at least 60s approval timeout. Query never needs a card
    key and a 404 never authorizes another POST (provider dedup expires at 15d).
    """

    def __init__(
        self,
        *,
        secret_key: str,
        authorizations: object,
        client: object = None,
        base_url: str | None = None,
    ) -> None:
        from src.infrastructure.billing.collection_worker import (
            PostgresCollectionAuthorizationStore,
        )
        from src.infrastructure.drivers.toss_billing import TossBillingKeyTransport

        if not isinstance(authorizations, PostgresCollectionAuthorizationStore):
            raise TypeError("durable collection authorization store is required")
        self._authorizations = authorizations
        transport_options = {} if base_url is None else {"base_url": base_url}
        self._transport = TossBillingKeyTransport(
            secret_key=secret_key,
            client=client,
            timeout_s=65.0,
            **transport_options,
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
        from src.infrastructure.billing.recurring import PROVIDER_PAYMENT_CANCELED_REASON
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
        # The ledger keeps UNKNOWN and flags a refund/settlement review.
        return self._unknown(PROVIDER_PAYMENT_CANCELED_REASON)
