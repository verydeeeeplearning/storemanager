"""PLAN68 K07: an owner's margin entry reaches the same case through the real /tick.

Path: accepted F05 work (detected) -> the owner saves a missing sales count -> /tick records a
per-case event and switches the case to data-waiting monitoring -> the K06 round reads partial
coverage and keeps waiting -> the owner saves the missing cost -> /tick moves the round earlier
-> the next round reads complete coverage on the same Case ID. No model call is made after the
work was accepted, and no completion projection is written by the test.
"""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.wakeup_commitment import CASE_MONITORING_RECHECK, CASE_REASSESSMENT
from src.domain.services.manager_reassessment import reassessment_source_ref
from src.infrastructure.api.finance import (
    MenuCostEntryBody,
    PostgresFinanceService,
    SalesEntryBody,
)
from src.infrastructure.persistence.manager_wakeup_store import PostgresManagerRecheckTargets
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import (
    accepted_case,
    build_worker,
    case_row,
    monitoring_case,
    rows,
    wait_until_due,
)
from test.integration.test_manager_recheck_tick_e2e_pg import recheck_worker as recheck_worker

pytestmark = pytest.mark.integration

_DAY = date(2026, 7, 14)


@pytest.fixture
def source_worker(recheck_worker, monkeypatch, env):
    monkeypatch.setenv("MANAGER_SOURCE_EVENTS_ENABLED", "1")
    env["admin"].execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,change_reason_ref) VALUES (%s,%s,'source-v1',0,'operator:synthetic')",
        (env["access"].tenant_id, str(uuid4())),
    )
    return recheck_worker


def _owner(env) -> tuple[PostgresFinanceService, ProductIdentity]:
    access = env["access"]
    return (
        PostgresFinanceService(env["app"], stale_after=timedelta(hours=24)),
        ProductIdentity(access.tenant_id, access.actor_id, "owner", env["seeds"]["store_a"]),
    )


def _save_sale(env, menu_id: str = "m2", units: int = 4, key: str = "k07-e2e-sale-m2") -> str:
    service, owner = _owner(env)
    dto, _ = service.record_sales_entry(
        owner,
        SalesEntryBody(
            store_id=owner.store_id,
            business_date=_DAY,
            menu_id=menu_id,
            units_sold=units,
            idempotency_key=key,
        ),
    )
    return dto.id


def _save_cost(env, menu_id: str = "m2") -> str:
    service, owner = _owner(env)
    return service.record_menu_cost(
        owner,
        MenuCostEntryBody(
            store_id=owner.store_id,
            menu_id=menu_id,
            name="latte",
            unit_cost_krw=2000,
            sell_price_krw=8000,
            effective_from=_DAY,
        ),
    ).id


def _results(env, case_id: str) -> list[dict[str, Any]]:
    return sorted(
        rows(env, "agent_manager_recheck_results", "case_id=%s", case_id),
        key=lambda row: row["decided_at"],
    )


def _active(env, case_id: str) -> dict[str, Any]:
    [active] = [
        row
        for row in rows(env, "agent_wakeup_commitments", "subject_id=%s", case_id)
        if row["status"] == "active"
    ]
    return active


def _reservations(env, case_id: str) -> list[dict[str, Any]]:
    return rows(
        env, "agent_wakeup_commitments", "subject_id=%s AND purpose=%s", case_id, CASE_REASSESSMENT
    )


def _without_attestation(monkeypatch) -> None:
    """Same seam as the K06 resolve test: only the owner-confirmation requirement is removed."""
    original = PostgresManagerRecheckTargets.completion_contract

    def contract(self, *args, **kwargs):
        return replace(original(self, *args, **kwargs), human_attestation_required=False)

    monkeypatch.setattr(PostgresManagerRecheckTargets, "completion_contract", contract)


def _force_due(env, case_id: str) -> None:
    """Make the case's active round due now without waiting for its interval (test only)."""
    admin = env["admin"]
    admin.execute("SET session_replication_role=replica")
    try:
        admin.execute(
            "UPDATE agent_wakeup_commitments SET due_at=created_at+interval '1 millisecond' "
            "WHERE subject_id=%s AND status='active'",
            (case_id,),
        )
        admin.execute(
            "UPDATE manager_cases mc SET next_check_at=w.due_at FROM agent_wakeup_commitments w "
            "WHERE mc.case_id=%s AND w.subject_id=mc.case_id AND w.status='active'",
            (case_id,),
        )
    finally:
        admin.execute("SET session_replication_role=DEFAULT")


def _next_round(env, runner, case_id: str, before: int | None = None) -> None:
    """Run ticks until the case's due round has a result. The round may already have run in
    the tick that moved it, when that tick took longer than the one second advance delay; a
    caller that wants to accept that case passes the result count taken before that tick."""
    if before is None:
        before = len(_results(env, case_id))
    for _ in range(3):
        if len(_results(env, case_id)) > before:
            return
        due = _active(env, case_id)["due_at"]
        assert due - datetime.now(UTC) < timedelta(seconds=10), "only a moved round is awaited"
        wait_until_due(due)
        runner()
    assert len(_results(env, case_id)) > before, "the due round was not consumed"


def test_missing_data_entered_later_completes_the_same_case(
    env, source_worker, monkeypatch, admin_conn_factory
):
    _without_attestation(monkeypatch)
    # K08-A: with reassessment on, neither a first round nor a resolving round reserves one.
    monkeypatch.setenv("MANAGER_REASSESSMENT_ENABLED", "1")
    runner, gateway, _ = source_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    stages = list(gateway.stages)
    tenant = env["access"].tenant_id
    assert case_row(env, case_id)["lifecycle"] == "detected"

    # 1. Only the sales count arrives. A new process (no in-memory state) picks it up.
    sale = _save_sale(env)
    runner, _, _ = build_worker(env["app"], admin_conn_factory, gateway)
    report = runner()
    assert report["manager_source_events_configured"] is True
    assert report["manager_source_event_errors"] == [], report
    [receipt] = rows(env, "agent_source_event_receipts", "source_row_id=%s", sale)
    assert report["manager_source_event_outcomes"] == [
        [tenant, str(receipt["receipt_id"]), "applied"]
    ]
    assert case_row(env, case_id)["lifecycle"] == "monitoring"
    _next_round(env, runner, case_id)
    [first] = _results(env, case_id)
    assert (first["outcome"], first["reason_code"]) == ("keep_monitoring", "evidence_required")
    assert first["source_coverage"] == "partial"
    assert first["source_read_state"] == "no_baseline"
    assert case_row(env, case_id)["lifecycle"] == "monitoring"
    waiting = _active(env, case_id)
    # The data-waiting case has no person-set interval, so it waits the default hour.
    assert waiting["due_at"] - waiting["created_at"] == timedelta(hours=1)

    # 2. The missing cost arrives. The round moves earlier and reads complete coverage.
    _save_cost(env)
    runner()
    advanced = rows(env, "agent_wakeup_commitments", "supersedes_id=%s", waiting["commitment_id"])
    assert [row["source_ref"][:13] for row in advanced] == ["source-event:"]
    _next_round(env, runner, case_id)
    case = case_row(env, case_id)
    assert case["lifecycle"] == "resolved", case
    last = _results(env, case_id)[-1]
    assert (last["outcome"], last["reason_code"]) == ("resolve", "completion_met")
    assert (last["source_coverage"], last["source_read_state"]) == ("complete", "read_changed")
    events = rows(env, "agent_manager_events", "event_type='source.fact_changed'")
    assert {row["aggregate_ref"].split(":")[0] for row in events} == {
        "finance.sales",
        "finance.menu_costs",
    }
    assert gateway.stages == stages, "neither the inbox nor the recheck calls the model"
    assert _reservations(env, case_id) == []


def test_each_round_records_how_it_read_the_source(env, source_worker, monkeypatch):
    runner, gateway, _ = source_worker()
    work = monitoring_case(env, runner, monkeypatch)
    case_id = work["case_id"]
    wait_until_due(work["due"])

    runner()
    _force_due(env, case_id)
    runner()
    assert [row["source_read_state"] for row in _results(env, case_id)] == [
        "no_baseline",
        "read_unchanged",
    ]

    def broken(self, *args, **kwargs):
        raise RuntimeError("source temporarily unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(PostgresManagerWorkSources, "read", broken)
        _force_due(env, case_id)
        report = runner()
    assert report["manager_wakeup_errors"] == [], report
    failed = _results(env, case_id)[-1]
    assert (failed["outcome"], failed["reason_code"]) == ("keep_monitoring", "source_read_failed")
    assert (failed["source_read_state"], failed["source_digest"]) == ("read_failed", None)
    assert failed["source_coverage"] is None
    assert case_row(env, case_id)["lifecycle"] == "monitoring"

    _save_sale(env)
    runner()
    _next_round(env, runner, case_id)
    changed = _results(env, case_id)[-1]
    # The comparison skips the failed round and uses the last digest that was read.
    assert changed["source_read_state"] == "read_changed"
    assert (
        len({row["source_digest"] for row in _results(env, case_id) if row["source_digest"]}) == 2
    )


def test_a_disabled_inbox_keeps_receipts_pending_for_later(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    sale = _save_sale(env)

    report = runner()

    assert report["manager_source_events_configured"] is False
    [receipt] = rows(env, "agent_source_event_receipts", "source_row_id=%s", sale)
    assert (receipt["status"], receipt["attempts"]) == ("pending", 0)
    assert case_row(env, case_id)["lifecycle"] == "detected"


def test_a_contract_lookup_failure_is_not_recorded_as_a_failed_source_read(
    env, source_worker, monkeypatch
):
    """Only the source read is recorded as read_failed. A broken completion contract lookup
    still fails the run, so K06 hands the occurrence to a person instead of looping."""
    runner, _, _ = source_worker()
    work = monitoring_case(env, runner, monkeypatch)
    wait_until_due(work["due"])

    def broken(self, *args, **kwargs):
        raise RuntimeError("contract store unavailable")

    monkeypatch.setattr(PostgresManagerRecheckTargets, "completion_contract", broken)
    runner()

    assert _results(env, work["case_id"]) == []
    [run] = rows(
        env, "graph_runs", "runtime_identity->'authority_context'->>'manager_stage'='recheck'"
    )
    assert run["status"] != "completed"


def test_a_changed_source_reserves_one_reassessment_when_enabled(env, source_worker, monkeypatch):
    """PLAN68 K08-A: only a round that read a changed source and kept monitoring reserves the
    model reassessment; unchanged or first rounds do not (user decision 2026-10-05)."""
    monkeypatch.setenv("MANAGER_REASSESSMENT_ENABLED", "1")
    runner, _, _ = source_worker()
    work = monitoring_case(env, runner, monkeypatch)
    case_id = work["case_id"]
    wait_until_due(work["due"])
    runner()
    _force_due(env, case_id)
    runner()

    assert [row["source_read_state"] for row in _results(env, case_id)] == [
        "no_baseline",
        "read_unchanged",
    ]
    assert _reservations(env, case_id) == []

    _save_sale(env)
    runner()
    _next_round(env, runner, case_id)
    changed = _results(env, case_id)[-1]
    assert (changed["source_read_state"], changed["outcome"]) == ("read_changed", "keep_monitoring")
    [reserved] = _reservations(env, case_id)
    assert reserved["status"] == "active"
    assert reserved["source_ref"] == reassessment_source_ref(
        case_id, str(changed["commitment_id"]), changed["source_digest"]
    )
    assert case_row(env, case_id)["next_check_at"] != reserved["due_at"]


def test_no_reassessment_is_reserved_while_the_flag_is_off(env, source_worker, monkeypatch):
    monkeypatch.delenv("MANAGER_REASSESSMENT_ENABLED", raising=False)
    runner, _, _ = source_worker()
    work = monitoring_case(env, runner, monkeypatch)
    case_id = work["case_id"]
    wait_until_due(work["due"])
    runner()
    _save_sale(env)
    runner()
    _next_round(env, runner, case_id)
    assert _results(env, case_id)[-1]["source_read_state"] == "read_changed"
    purposes = {
        row["purpose"] for row in rows(env, "agent_wakeup_commitments", "subject_id=%s", case_id)
    }
    assert purposes == {CASE_MONITORING_RECHECK}


def test_a_failed_reservation_rolls_the_whole_round_back(env, source_worker, monkeypatch):
    """K08-A: a changed round and its reservation commit together. When the reservation fails,
    the round leaves no result, and K06 hands the occurrence to a person instead of losing the
    new fact (a recorded `read_changed` without a reservation would never be judged)."""
    monkeypatch.setenv("MANAGER_REASSESSMENT_ENABLED", "1")
    runner, _, _ = source_worker()
    work = monitoring_case(env, runner, monkeypatch)
    case_id = work["case_id"]
    wait_until_due(work["due"])
    runner()
    assert [row["source_read_state"] for row in _results(env, case_id)] == ["no_baseline"]

    def broken(self, *args, **kwargs):
        raise RuntimeError("ledger unavailable")

    monkeypatch.setattr(PostgresWakeupLedger, "schedule_case_reassessment_in_transaction", broken)
    _save_sale(env)
    runner()
    wait_until_due(_active(env, case_id)["due_at"])
    runner()

    assert [row["source_read_state"] for row in _results(env, case_id)] == ["no_baseline"]
    assert _reservations(env, case_id) == []
    for _ in range(4):
        if case_row(env, case_id)["lifecycle"] == "needs_takeover":
            break
        time.sleep(2.5)
        runner()
    assert case_row(env, case_id)["lifecycle"] == "needs_takeover"
    handed = _results(env, case_id)[-1]
    assert (handed["outcome"], handed["source_read_state"]) == ("needs_takeover", None)
