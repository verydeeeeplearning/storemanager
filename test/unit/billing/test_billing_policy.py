"""BIL-04 pure policy and period snapshot contracts."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from src.domain.services.billing_policy import (
    BillingLifecycleError,
    BillingPeriodWindow,
    BillingPolicy,
    BillingPolicyError,
    BillingPolicyIncomplete,
    BillingStoreEvent,
    BillingStoreInterval,
    LifecycleEffect,
    StoreCountBasis,
    StoreEventKind,
    calculate_period_charge_input,
    intervals_from_events,
)

UTC = UTC
TENANT = "tenant-franchise-a"


def _at(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=UTC)


def _policy(
    *,
    basis: StoreCountBasis = StoreCountBasis.ACTIVE_AT_PERIOD_START,
    closure: LifecycleEffect = LifecycleEffect.BILL_THROUGH_PERIOD,
    termination: LifecycleEffect = LifecycleEffect.STOP_AT_EFFECTIVE,
    unit_price_minor: int | None = 100,
    currency: str | None = "KRW",
) -> BillingPolicy:
    return BillingPolicy(
        tenant_id=TENANT,
        policy_ref="hq-contract-2026",
        policy_revision=7,
        effective_from=_at(2026, 1, 1),
        effective_to=None,
        plan_ref="franchise-standard",
        price_ref="fin-price-list-pending-approval",
        tax_policy_ref="tax-policy-pending-approval",
        invoice_policy_ref="invoice-policy-pending-approval",
        grace_policy_ref="grace-policy-pending-approval",
        refund_policy_ref="refund-policy-pending-approval",
        credit_policy_ref="credit-policy-pending-approval",
        store_count_basis=basis,
        closure_effect=closure,
        termination_effect=termination,
        billing_cycle="monthly",
        unit_price_minor=unit_price_minor,
        currency=currency,
    )


def _intervals() -> tuple[BillingStoreInterval, ...]:
    return (
        BillingStoreInterval("store-a", _at(2026, 8, 1), _at(2026, 12, 1), "terminated"),
        BillingStoreInterval("store-b", _at(2026, 8, 1), _at(2026, 12, 1), "terminated"),
        BillingStoreInterval("store-c", _at(2026, 8, 1), _at(2026, 11, 1), "closed"),
        BillingStoreInterval("store-d", _at(2026, 10, 1), _at(2026, 12, 1), "terminated"),
        BillingStoreInterval("store-e", _at(2026, 10, 1), _at(2026, 12, 1), "terminated"),
    )


def test_franchise_roster_changes_are_frozen_per_period() -> None:
    policy = _policy()
    sep = calculate_period_charge_input(
        policy,
        BillingPeriodWindow.monthly("2026-09"),
        _intervals(),
        billing_revision=10,
    )
    oct_ = calculate_period_charge_input(
        policy,
        BillingPeriodWindow.monthly("2026-10"),
        _intervals(),
        billing_revision=11,
    )
    nov = calculate_period_charge_input(
        policy,
        BillingPeriodWindow.monthly("2026-11"),
        _intervals(),
        billing_revision=12,
    )
    dec = calculate_period_charge_input(
        policy,
        BillingPeriodWindow.monthly("2026-12"),
        _intervals(),
        billing_revision=13,
    )

    assert [
        sep.billable_stores,
        oct_.billable_stores,
        nov.billable_stores,
        dec.billable_stores,
    ] == [
        3,
        5,
        4,
        0,
    ]
    assert sep.subtotal_minor == 300
    assert oct_.subtotal_minor == 500
    assert nov.subtotal_minor == 400
    assert dec.subtotal_minor == 0
    assert sep.amount_ref != oct_.amount_ref != nov.amount_ref
    assert sep.policy_revision == nov.policy_revision == 7


def test_snapshot_contains_opaque_finance_policy_references_and_bil03_fields() -> None:
    snapshot = calculate_period_charge_input(
        _policy(unit_price_minor=None, currency=None),
        BillingPeriodWindow.monthly("2026-09"),
        _intervals(),
        billing_revision=10,
    )

    assert snapshot.subtotal_minor is None
    assert snapshot.price_ref == "fin-price-list-pending-approval"
    assert snapshot.tax_policy_ref == "tax-policy-pending-approval"
    assert snapshot.refund_policy_ref == "refund-policy-pending-approval"
    assert snapshot.credit_policy_ref == "credit-policy-pending-approval"
    # BIL-03 청구 요청이 받는 필드(tenant, 기간, 개정, 금액 참조, 플랜 참조, 과금 매장 수).
    assert snapshot.tenant_id == TENANT
    assert snapshot.billing_period == "2026-09"
    assert snapshot.billing_revision == 10
    assert snapshot.amount_ref
    assert snapshot.plan_ref == "franchise-standard"
    assert snapshot.billable_stores == 3


def test_same_inputs_are_reproducible_even_when_intervals_are_reordered() -> None:
    window = BillingPeriodWindow.monthly("2026-10")
    first = calculate_period_charge_input(_policy(), window, _intervals(), billing_revision=11)
    second = calculate_period_charge_input(
        _policy(), window, tuple(reversed(_intervals())), billing_revision=11
    )

    assert first.amount_ref == second.amount_ref
    assert first.snapshot_hash == second.snapshot_hash
    assert first.billable_store_ids == ("store-a", "store-b", "store-c", "store-d", "store-e")


def test_effective_date_must_cover_the_whole_period() -> None:
    policy = _policy()
    policy = BillingPolicy(
        **{
            **policy.__dict__,
            "effective_to": _at(2026, 9, 15),
        }
    )

    with pytest.raises(BillingPolicyIncomplete, match="complete billing period"):
        calculate_period_charge_input(
            policy,
            BillingPeriodWindow.monthly("2026-09"),
            _intervals(),
            billing_revision=10,
        )


def test_explicit_numeric_price_requires_currency_and_no_default_is_invented() -> None:
    with pytest.raises(BillingPolicyIncomplete, match="currency"):
        _policy(currency=None)
    assert _policy(unit_price_minor=None, currency=None).price_configured is False


def test_store_events_are_append_only_facts_and_malformed_sequences_fail_closed() -> None:
    events = (BillingStoreEvent("store-a", StoreEventKind.CLOSED, _at(2026, 2, 1), "close-a"),)
    with pytest.raises(BillingLifecycleError, match="ended before it opened"):
        intervals_from_events(events)

    with pytest.raises(BillingLifecycleError, match="same-time"):
        intervals_from_events(
            (
                BillingStoreEvent("store-a", "opened", _at(2026, 1, 1), "a-open"),
                BillingStoreEvent("store-a", "closed", _at(2026, 1, 1), "b-close"),
            )
        )


def test_proration_is_exposed_without_choosing_a_rounding_or_tax_rule() -> None:
    policy = _policy(
        basis=StoreCountBasis.ACTIVE_ANYTIME,
        closure=LifecycleEffect.PRORATE_FROM_EFFECTIVE,
        unit_price_minor=100,
    )
    snapshot = calculate_period_charge_input(
        policy,
        BillingPeriodWindow("2026-09", _at(2026, 9, 1), _at(2026, 10, 1)),
        (BillingStoreInterval("store-a", _at(2026, 9, 10), _at(2026, 9, 20), "closed"),),
        billing_revision=10,
    )

    assert snapshot.billable_stores == 1
    assert snapshot.prorated_store_days == Decimal("10")
    assert snapshot.subtotal_minor is None
    assert snapshot.tax_policy_ref.startswith("tax-policy-")


def test_period_window_requires_explicit_timezone_aware_boundaries() -> None:
    with pytest.raises(BillingPolicyError, match="timezone-aware"):
        BillingPeriodWindow("2026-09", datetime(2026, 9, 1), _at(2026, 10, 1))
