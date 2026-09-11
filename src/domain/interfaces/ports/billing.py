"""Recurring billing provider boundary (PLAN_66 BIL-03).

Card registration and recurring collection are different facts.  The existing
``PaymentGatewayPort`` owns the former; this port owns only a charge attempt and
an idempotent provider lookup for that attempt.

The amount is deliberately an opaque reference.  Product/finance policy (price,
tax, credits and refunds) belongs to BIL-04 and must not be invented in this
technical boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable


class ChargeOutcome(StrEnum):
    """Provider outcome for a recurring charge."""

    SUCCEEDED = "SUCCEEDED"
    DECLINED = "DECLINED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class PaymentChargeResult:
    """Safe provider result.

    ``provider_ref`` is an opaque provider transaction reference.  Raw provider
    responses, card data and provider prose are deliberately outside this DTO.
    """

    outcome: ChargeOutcome
    provider_ref: str | None = None
    decline_reason: str | None = None

    @property
    def is_terminal(self) -> bool:
        """Whether the result can be settled without another provider call."""

        return self.outcome in {ChargeOutcome.SUCCEEDED, ChargeOutcome.DECLINED}


@runtime_checkable
class RecurringChargeGatewayPort(Protocol):
    """Provider seam for one recurring charge and its safe reconciliation query.

    ``idempotency_key`` is stable for ``tenant + billing_period + revision`` and
    must be forwarded unchanged by an adapter.  A transport timeout is
    represented as ``UNKNOWN``; callers must query before attempting another
    charge.
    """

    def charge(
        self,
        *,
        tenant_id: str,
        customer_ref: str,
        amount_ref: str,
        plan_ref: str,
        billing_period: str,
        idempotency_key: str,
    ) -> PaymentChargeResult: ...

    def query_charge(
        self,
        *,
        tenant_id: str,
        customer_ref: str,
        billing_period: str,
        idempotency_key: str,
        provider_ref: str | None = None,
    ) -> PaymentChargeResult: ...


# Descriptive aliases keep the port discoverable for adapters that call this a
# payment charge rather than a recurring charge.  They are aliases, not a
# second contract surface.
PaymentChargeOutcome = ChargeOutcome
PaymentChargeGatewayPort = RecurringChargeGatewayPort
