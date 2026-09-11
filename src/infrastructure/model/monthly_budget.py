"""Tenant-wide monthly model budget admission (PLAN_66 BUD-01).

The run budget ledger and the runless assistant ledger have different source
tables and different identity requirements.  This module owns only the
cross-source monthly cost reservation.  It deliberately does not replace the
run-local token/capacity checks in :mod:`budget_ledger`.

The database clock is authoritative.  A transaction advisory lock keyed by
``tenant_id`` and the KST month serializes reservations from every store and
from both source ledgers, while the reservation rows keep retry identity and
the original reservation month durable.  Reserved amounts remain counted
until settlement (or an explicit future reconciliation policy); an unknown
provider outcome must not silently release capacity for another call.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.domain.interfaces.ports import PolicySnapshot

MONTHLY_BUDGET_EXHAUSTED_REASON = "tenant monthly model budget exhausted"
MONTHLY_BUDGET_DISABLED_REASON = "tenant monthly model budget is disabled"

_SOURCES = frozenset({"run", "runless"})


@dataclass(frozen=True)
class MonthlyBudgetDecision:
    """One durable tenant-month reservation decision."""

    allowed: bool
    month_start: Any | None = None
    reason: str | None = None
    duplicate: bool = False


def reserve_monthly_budget_from_cursor(
    cur: Any,
    *,
    tenant_id: str,
    source: str,
    reservation_key: str,
    request_id: str,
    purpose: str,
    run_id: str | None,
    store_id: str | None,
    model_name: str,
    policy: PolicySnapshot,
    reserved_input_tokens: int,
    reserved_output_tokens: int,
    reserved_cost_krw: int,
) -> MonthlyBudgetDecision:
    """Reserve one cost slice in the current KST month.

    The helper is called inside the caller's transaction.  A missing policy
    row preserves legacy direct unit/integration callers that bypass policy
    snapshot creation; production policy creation already fails closed in that
    case.  Once a policy row exists, a zero cap is a hard stop.
    """

    if source not in _SOURCES:
        raise ValueError("monthly budget source is invalid")
    if not isinstance(reservation_key, str) or not reservation_key.strip():
        raise ValueError("monthly budget reservation key is required")
    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError("monthly budget request id is required")
    if not isinstance(purpose, str) or not purpose.strip():
        raise ValueError("monthly budget purpose is required")
    if not isinstance(model_name, str) or not model_name.strip():
        raise ValueError("monthly budget model name is required")
    amounts = (reserved_input_tokens, reserved_output_tokens, reserved_cost_krw)
    if any(type(value) is not int or value < 0 for value in amounts):
        raise ValueError("monthly budget reservation amounts are invalid")

    cur.execute(
        "SELECT monthly_model_budget_krw FROM tenant_policies WHERE tenant_id=%s FOR SHARE",
        (tenant_id,),
    )
    policy_row = cur.fetchone()
    if policy_row is None:
        return MonthlyBudgetDecision(True)
    monthly_cap = int(policy_row["monthly_model_budget_krw"])
    if monthly_cap <= 0:
        return MonthlyBudgetDecision(False, reason=MONTHLY_BUDGET_DISABLED_REASON)

    # Calculate once from the database clock.  A Python host timezone or a
    # caller-provided month must never choose the accounting period.
    cur.execute("SELECT date_trunc('month', timezone('Asia/Seoul', now()))::date AS month_start")
    clock = cur.fetchone()
    if clock is None:
        raise RuntimeError("monthly budget clock unavailable")
    month_start = clock["month_start"]

    # This is the single serialization point shared by run and runless calls.
    # The source row is inserted only after the locked sum passes the cap.
    lock_key = f"storeos:monthly-model-budget:{tenant_id}:{month_start.isoformat()}"
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (lock_key,))
    cur.execute(
        "SELECT reserved_input_tokens,reserved_output_tokens,reserved_cost_krw,"
        "policy_snapshot_hash,budget_policy_version,model_name,purpose,run_id,store_id,status "
        "FROM tenant_monthly_model_budget_reservations "
        "WHERE tenant_id=%s AND month_start=%s AND source=%s AND reservation_key=%s "
        "FOR UPDATE",
        (tenant_id, month_start, source, reservation_key),
    )
    existing = cur.fetchone()
    if existing is not None:
        same = (
            int(existing["reserved_input_tokens"]) == reserved_input_tokens
            and int(existing["reserved_output_tokens"]) == reserved_output_tokens
            and int(existing["reserved_cost_krw"]) == reserved_cost_krw
            and existing["policy_snapshot_hash"] == policy.snapshot_hash
            and existing["budget_policy_version"] == policy.budget_policy_version
            and existing["model_name"] == model_name
            and existing["purpose"] == purpose
            and (str(existing["run_id"]) if existing["run_id"] is not None else None) == run_id
            and (str(existing["store_id"]) if existing["store_id"] is not None else None)
            == store_id
        )
        return MonthlyBudgetDecision(
            False,
            month_start=month_start,
            reason=(
                "tenant monthly model budget request already reserved"
                if same
                else "tenant monthly model budget reservation conflict"
            ),
            duplicate=same,
        )

    cur.execute(
        "SELECT COALESCE(sum(reserved_cost_krw),0)::bigint AS reserved_cost_krw "
        "FROM tenant_monthly_model_budget_reservations "
        "WHERE tenant_id=%s AND month_start=%s AND status IN ('reserved','settled')",
        (tenant_id, month_start),
    )
    total_row = cur.fetchone()
    total = int(total_row["reserved_cost_krw"]) if total_row is not None else 0
    if total + reserved_cost_krw > monthly_cap:
        return MonthlyBudgetDecision(
            False,
            month_start=month_start,
            reason=MONTHLY_BUDGET_EXHAUSTED_REASON,
        )

    cur.execute(
        "INSERT INTO tenant_monthly_model_budget_reservations("
        "tenant_id,month_start,source,reservation_key,request_id,run_id,store_id,"
        "policy_snapshot_hash,budget_policy_version,model_name,purpose,"
        "reserved_input_tokens,reserved_output_tokens,reserved_cost_krw,status) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'reserved')",
        (
            tenant_id,
            month_start,
            source,
            reservation_key,
            request_id,
            run_id,
            store_id,
            policy.snapshot_hash,
            policy.budget_policy_version,
            model_name,
            purpose,
            reserved_input_tokens,
            reserved_output_tokens,
            reserved_cost_krw,
        ),
    )
    return MonthlyBudgetDecision(True, month_start=month_start)


def settle_monthly_budget_from_cursor(
    cur: Any,
    *,
    tenant_id: str,
    source: str,
    reservation_key: str,
    actual_input_tokens: int,
    actual_output_tokens: int,
    actual_cost_krw: int,
) -> None:
    """Mark a monthly reservation settled using its original KST month.

    The row remains part of the monthly reservation sum after settlement.  It
    is therefore safe across a month boundary and keeps a conservative cap
    when the provider result was uncertain before recovery.
    """

    cur.execute(
        "SELECT month_start,status,actual_input_tokens,actual_output_tokens,actual_cost_krw "
        "FROM tenant_monthly_model_budget_reservations "
        "WHERE tenant_id=%s AND source=%s AND reservation_key=%s "
        "ORDER BY month_start DESC LIMIT 1 FOR UPDATE",
        (tenant_id, source, reservation_key),
    )
    row = cur.fetchone()
    if row is None or row["status"] == "settled":
        if row is not None and (
            int(row["actual_input_tokens"]) != actual_input_tokens
            or int(row["actual_output_tokens"]) != actual_output_tokens
            or int(row["actual_cost_krw"]) != actual_cost_krw
        ):
            raise ValueError("tenant monthly model budget already settled with different usage")
        return
    cur.execute(
        "UPDATE tenant_monthly_model_budget_reservations SET status='settled',"
        "actual_input_tokens=%s,actual_output_tokens=%s,actual_cost_krw=%s,settled_at=now() "
        "WHERE tenant_id=%s AND month_start=%s AND source=%s AND reservation_key=%s",
        (
            actual_input_tokens,
            actual_output_tokens,
            actual_cost_krw,
            tenant_id,
            row["month_start"],
            source,
            reservation_key,
        ),
    )
