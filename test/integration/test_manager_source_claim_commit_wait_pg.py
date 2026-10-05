"""G5-A draft: actual claim commit during source advance's commitment-row wait.

One actual public wakeup pass continues with its original owner/generation. Observers
delegate unchanged; no manual run link, synthetic claim DTO or lease/TTL adjustment.
The old-projection/unchanged path and safe current-projection/defer path are distinct.
This external file has not been imported, collected or executed by its author.
"""

from __future__ import annotations

import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from threading import Event, Lock
from typing import Any

import pytest
from psycopg.rows import dict_row
from src.domain.interfaces.ports.manager_source_events import ROUND_IN_PROGRESS
from src.domain.services.manager_source_read_state import work_context_digest

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import build_worker, monitoring_case
from test.integration.test_manager_source_inbox_pg import (
    _business_date,
    _save_cost,
    _service_principal,
    _stage,
)

pytestmark = pytest.mark.integration

_WAIT_SECONDS = 10


def _rows(env: dict[str, Any], sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    """Admin metadata only; private content/payload and pg_stat_activity.query are excluded."""
    with env["admin"].cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def _wait_event(event: Event, future: Future[Any], label: str) -> None:
    deadline = time.monotonic() + _WAIT_SECONDS
    while not event.wait(0.02):
        if future.done():
            result = future.result()  # Startup exceptions must surface before a timeout.
            pytest.fail(f"{label}: actual pass ended before its barrier: {result!r}")
        assert time.monotonic() < deadline, f"{label}: barrier was not observed"


def _permit(event: Event, label: str) -> None:
    assert event.wait(_WAIT_SECONDS * 3), f"{label}: bounded observer gate timed out"


def _app_metadata(cur: Any, tenant_id: str) -> dict[str, Any]:
    cur.execute(
        "SELECT pg_backend_pid() AS pid,current_user AS role,r.rolsuper,r.rolbypassrls,"
        "current_setting('transaction_isolation') AS isolation,"
        "current_setting('app.tenant_id',true) AS tenant_id "
        "FROM pg_roles r WHERE r.rolname=current_user"
    )
    row = cur.fetchone()
    assert row["role"] == "app" and not row["rolsuper"] and not row["rolbypassrls"]
    assert (row["isolation"], row["tenant_id"]) == ("read committed", tenant_id)
    return row


def _case(env: dict[str, Any], tenant: str, case_id: str) -> dict[str, Any]:
    [row] = _rows(
        env,
        "SELECT case_id,lifecycle,version,owner_kind,next_check_at,updated_at "
        "FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
        (tenant, case_id),
    )
    return row


def _commitments(env: dict[str, Any], tenant: str, case_id: str) -> list[dict[str, Any]]:
    return _rows(
        env,
        "SELECT commitment_id,status,source_ref,due_at,supersedes_id "
        "FROM agent_wakeup_commitments WHERE tenant_id=%s AND subject_id=%s "
        "ORDER BY commitment_id",
        (tenant, case_id),
    )


def _claims(env: dict[str, Any], tenant: str, commitment_id: str) -> list[dict[str, Any]]:
    return _rows(
        env,
        "SELECT status,claim_generation,attempts,lease_owner,lease_until,run_id,version "
        "FROM agent_wakeup_claims WHERE tenant_id=%s AND commitment_id=%s",
        (tenant, commitment_id),
    )


def _receipt(env: dict[str, Any], tenant: str, source_row_id: str) -> dict[str, Any]:
    [row] = _rows(
        env,
        "SELECT receipt_id,source_row_id,status,claim_generation,attempts,lease_owner,"
        "lease_until,available_at,outcome,error_code FROM agent_source_event_receipts "
        "WHERE tenant_id=%s AND source_row_id=%s",
        (tenant, source_row_id),
    )
    return row


def _events(env: dict[str, Any], tenant: str, receipt_id: str) -> list[dict[str, Any]]:
    return _rows(
        env,
        "SELECT event_id,source,aggregate_ref,causation_id,payload_ref,payload_hash "
        "FROM agent_manager_events WHERE tenant_id=%s AND event_type='source.fact_changed' "
        "AND causation_id=%s ORDER BY event_id",
        (tenant, f"source-receipt:{receipt_id}"),
    )


def _rounds(env: dict[str, Any], tenant: str, commitment_id: str) -> dict[str, int]:
    [row] = _rows(
        env,
        "SELECT (SELECT count(*) FROM graph_runs WHERE tenant_id=%s AND "
        "runtime_identity->'authority_context'->>'manager_wakeup_commitment_id'=%s) AS runs,"
        "(SELECT count(*) FROM agent_manager_recheck_results "
        "WHERE tenant_id=%s AND commitment_id=%s) AS results",
        (tenant, commitment_id, tenant, commitment_id),
    )
    return row


def _db_now(env: dict[str, Any]) -> Any:
    [row] = _rows(env, "SELECT clock_timestamp() AS now", ())
    return row["now"]


def test_source_waits_for_actual_claim_commit_and_the_original_worker_continues(
    env, start_worker, monkeypatch, admin_conn_factory, record_property
):
    start_worker  # noqa: B018 - existing accepted-work/current-authority fixture only
    monkeypatch.setenv("MANAGER_WAKEUPS_ENABLED", "1")
    runner, gateway, manager = build_worker(
        env["app"], admin_conn_factory, worker_id="g5a-original-worker"
    )
    stage = manager.wakeup_pass.__self__
    # Never use the recovery fixture's 2s lease or change an inherited lease override.
    assert stage._lease == 60, "G5-A requires the actual unchanged default 60s wakeup lease"
    work = monitoring_case(env, runner, monkeypatch)
    tenant, case_id = env["access"].tenant_id, work["case_id"]
    commitment_id = str(work["commitment"]["commitment_id"])
    _service_principal(env)
    row_id = _save_cost(
        env,
        _business_date(env),
        menu_id="m1",
        name="coffee",
        unit_cost_krw=2000,
        sell_price_krw=10000,
    )
    before_case, before_commitments = (
        _case(env, tenant, case_id),
        _commitments(env, tenant, case_id),
    )
    assert len(before_commitments) == 1 and before_commitments[0]["status"] == "active"
    before_receipt = _receipt(env, tenant, row_id)
    receipt_id = str(before_receipt["receipt_id"])
    assert (before_receipt["status"], before_receipt["claim_generation"]) == ("pending", 0)
    assert _events(env, tenant, receipt_id) == []
    assert _rounds(env, tenant, commitment_id) == {"runs": 0, "results": 0}
    assert _claims(env, tenant, commitment_id) == []
    deadline = time.monotonic() + _WAIT_SECONDS
    while _db_now(env) < before_commitments[0]["due_at"]:
        assert time.monotonic() < deadline, "original commitment did not become DB-due"
        time.sleep(0.02)  # Poll cadence, never an interleaving oracle.

    stages_before = list(gateway.stages)
    staged_ready, commit_permit, claim_committed, continuation_permit, lock_entered = (
        Event() for _ in range(5)
    )
    observed: dict[str, Any] = {}
    source_reads: list[dict[str, Any]] = []
    owned_connections: list[Any] = []
    connections_lock = Lock()
    source_stage = _stage(env)
    cases = source_stage._cases
    original_claim = stage._claims._claims.claim_due_in_transaction
    original_resolve = stage._targets.resolve
    original_lock = cases._lock_active_round
    original_advance = cases.advance
    original_read = manager.recheck_for._sources.read

    def owned_connect(*, source: bool) -> Any:
        conn = env["app"]()
        with connections_lock:
            owned_connections.append(conn)
        if source:
            observed["source_pid"] = conn.info.backend_pid
        return conn

    def staged_claim(cur: Any, *args: Any, **kwargs: Any) -> Any:
        result = original_claim(cur, *args, **kwargs)
        assert len(result) == 1 and result[0].commitment.commitment_id == commitment_id
        item = result[0]
        claim = item.stored.claim
        assert (
            claim.status.value,
            claim.claim_generation,
            claim.attempts,
            item.stored.version,
        ) == ("claimed", 1, 1, 1)
        assert claim.lease_owner == stage._owner and claim.run_id is None
        observed["staged"] = item
        observed["claim_metadata"] = _app_metadata(cur, tenant)
        staged_ready.set()
        _permit(commit_permit, "A actual claim transaction commit")
        return result

    def continuation(commitment: Any) -> Any:
        assert commitment.commitment_id == commitment_id
        claim_committed.set()  # Reached only after original claim_due Tx exit/DTO return.
        _permit(continuation_permit, "A actual original-owner continuation")
        return original_resolve(commitment)

    def observed_lock(cur: Any, receipt: Any, target: Any) -> Any:
        assert receipt.receipt_id == receipt_id and target.case_id == case_id
        observed["source_metadata"] = _app_metadata(cur, tenant)
        assert observed["source_metadata"]["pid"] == observed["source_pid"]
        lock_entered.set()
        result = original_lock(cur, receipt, target)
        observed["lock_result"] = result
        return result

    def observed_advance(receipt: Any, target: Any) -> Any:
        result = original_advance(receipt, target)
        observed["advance_result"] = result
        return result

    def observed_read(identity: Any, scope: Any) -> Any:
        data = original_read(identity, scope)
        if identity.authority_context.get("manager_stage") == "recheck":
            source_reads.append(
                {
                    "run_id": identity.run_id,
                    "commitment_id": identity.authority_context["manager_wakeup_commitment_id"],
                    "coverage": data["coverage"],
                    "margin": data["data"]["direct_cost_margin_rate"],
                    "source_refs": tuple(data["data"]["source_refs"]),
                    "watermarks": tuple(
                        item["watermark"] for item in data["data"]["source_evidence"]
                    ),
                    "digest": work_context_digest(data),
                }
            )
        return data

    pool = ThreadPoolExecutor(max_workers=2)
    futures: list[Future[Any]] = []
    try:
        with monkeypatch.context() as gates:
            gates.setattr(stage._claims, "_connect", lambda: owned_connect(source=False))
            gates.setattr(stage._claims._claims, "claim_due_in_transaction", staged_claim)
            gates.setattr(stage._targets, "resolve", continuation)
            gates.setattr(cases, "_connect", lambda: owned_connect(source=True))
            gates.setattr(cases, "_lock_active_round", observed_lock)
            gates.setattr(cases, "advance", observed_advance)
            a = pool.submit(manager.wakeup_pass, tenant)
            futures.append(a)
            _wait_event(staged_ready, a, "A original staged claim")
            assert _claims(env, tenant, commitment_id) == [], "claim is still uncommitted"
            lease_until = observed["staged"].stored.claim.lease_until
            expiries = _rows(
                env,
                "SELECT expires_at FROM agent_conversations WHERE tenant_id=%s "
                "AND conversation_id=%s UNION ALL SELECT expires_at "
                "FROM agent_conversation_contents WHERE tenant_id=%s AND conversation_id=%s "
                "UNION ALL SELECT expires_at FROM agent_manager_work_evidence "
                "WHERE tenant_id=%s AND message_id=%s UNION ALL SELECT expires_at "
                "FROM agent_accepted_intent_snapshots WHERE tenant_id=%s AND case_id=%s",
                (
                    tenant,
                    env["conversation"].conversation_id,
                    tenant,
                    env["conversation"].conversation_id,
                    tenant,
                    env["message"].message_id,
                    tenant,
                    case_id,
                ),
            )
            assert len(expiries) >= 4 and all(
                row["expires_at"] > lease_until for row in expiries
            ), "actual immutable source retention must outlive the untouched default lease"
            record_property("g5a_default_lease_seconds", stage._lease)
            b = pool.submit(source_stage.run, tenant)
            futures.append(b)
            _wait_event(lock_entered, b, "B actual source advance commitment lock")
            assert observed["source_pid"] != observed["claim_metadata"]["pid"]
            deadline = time.monotonic() + _WAIT_SECONDS
            while True:
                if b.done():
                    pytest.fail(f"B ended without the required actual lock wait: {b.result()!r}")
                if a.done():
                    pytest.fail(f"A ended before commit permit: {a.result()!r}")
                [blocking] = _rows(
                    env,
                    "SELECT pg_blocking_pids(pid) AS blockers,wait_event_type "
                    "FROM pg_stat_activity WHERE pid=%s",
                    (observed["source_pid"],),
                )
                if (
                    observed["claim_metadata"]["pid"] in blocking["blockers"]
                    and blocking["wait_event_type"] == "Lock"
                ):
                    break
                assert time.monotonic() < deadline, "B was not actually blocked by A"
                time.sleep(0.02)
            # Publication committed before source advance; keep its separate basis effect.
            [fact] = _events(env, tenant, receipt_id)
            assert fact["aggregate_ref"] == f"finance.menu_costs:{row_id}"
            assert fact["source"] == "finance.menu_costs"
            assert fact["payload_ref"] == f"source-receipt:{receipt_id}"
            after_publication = _case(env, tenant, case_id)
            assert after_publication == before_case
            record_property("g5a_actual_blocking_relation", "B source advance waits on A claim")
            commit_permit.set()
            _wait_event(claim_committed, a, "A actual commit before target resolve")
            source_report = b.result(timeout=_WAIT_SECONDS)
            assert source_report.errors == (), source_report
            assert _case(env, tenant, case_id) == after_publication
            assert _commitments(env, tenant, case_id) == before_commitments
            assert _rounds(env, tenant, commitment_id) == {"runs": 0, "results": 0}
            [live] = _claims(env, tenant, commitment_id)
            assert (
                live["status"],
                live["claim_generation"],
                live["attempts"],
                live["version"],
            ) == ("claimed", 1, 1, 1)
            assert live["lease_owner"] == stage._owner and live["run_id"] is None
            assert live["lease_until"] == lease_until and _db_now(env) < lease_until
            receipt = _receipt(env, tenant, row_id)
            assert receipt["receipt_id"] == before_receipt["receipt_id"]
            assert receipt["claim_generation"] == 1
            if observed["lock_result"] is None:
                assert observed["advance_result"] == "unchanged"
                assert source_report.outcomes == ((receipt_id, "applied"),)
                assert (receipt["status"], receipt["outcome"], receipt["attempts"]) == (
                    "done",
                    "applied",
                    1,
                )
                assert receipt["error_code"] is None
                record_property("g5a_exact_post_lock_due_guard", "observed")
            else:
                assert observed["lock_result"] == observed["advance_result"] == ROUND_IN_PROGRESS
                assert source_report.outcomes == ((receipt_id, ROUND_IN_PROGRESS),)
                assert (receipt["status"], receipt["outcome"], receipt["attempts"]) == (
                    "pending",
                    None,
                    0,
                )
                assert receipt["error_code"] == ROUND_IN_PROGRESS
                assert receipt["available_at"] > _db_now(env)
                record_property("g5a_exact_post_lock_due_guard", "not observed; safe defer")
            assert receipt["lease_owner"] is None and receipt["lease_until"] is None
            assert _events(env, tenant, receipt_id) == [fact]
            # A done receipt or not-yet-due defer is not redelivered. This is not a claim
            # that a pending receipt completed, nor event-repository exact replay proof.
            no_redelivery = source_stage.run(tenant)
            assert no_redelivery.errors == () and no_redelivery.outcomes == (), no_redelivery
            assert _receipt(env, tenant, row_id) == receipt
            assert _events(env, tenant, receipt_id) == [fact]
            continuation_permit.set()
            wakeup_report = a.result(timeout=_WAIT_SECONDS)
            assert wakeup_report.errors == (), wakeup_report
            assert wakeup_report.outcomes == ((commitment_id, "linked"),)
        # Gates are gone. The real tick drives the run linked by the original public pass.
        [linked] = _claims(env, tenant, commitment_id)
        assert (linked["status"], linked["claim_generation"], linked["attempts"]) == (
            "linked",
            1,
            1,
        )
        run_id = str(linked["run_id"])
        monkeypatch.setattr(manager.recheck_for._sources, "read", observed_read)
        for _ in range(4):
            tick_report = runner()
            assert tick_report["manager_wakeup_errors"] == [], tick_report
            if _rounds(env, tenant, commitment_id)["results"] == 1:
                break
        assert _rounds(env, tenant, commitment_id) == {"runs": 1, "results": 1}
        [done] = _claims(env, tenant, commitment_id)
        assert (
            done["status"],
            done["claim_generation"],
            done["attempts"],
            str(done["run_id"]),
        ) == ("done", 1, 1, run_id)
        [run] = _rows(
            env, "SELECT status FROM graph_runs WHERE tenant_id=%s AND run_id=%s", (tenant, run_id)
        )
        assert run["status"] == "completed"
        [read] = source_reads
        assert (read["run_id"], read["commitment_id"], read["coverage"]) == (
            run_id,
            commitment_id,
            "complete",
        )
        assert read["margin"] == pytest.approx(0.8)
        # Finance source_ref groups by mode/store/day; the immutable row ID belongs
        # to its watermark, which the canonical work-context digest actually hashes.
        assert any(ref.startswith("menu_costs:") for ref in read["source_refs"])
        assert f"menu_costs:{row_id}" in read["watermarks"]
        [result] = _rows(
            env,
            "SELECT run_id,case_id,source_coverage,source_digest,outcome,reason_code,"
            "unmet,next_commitment_id FROM agent_manager_recheck_results "
            "WHERE tenant_id=%s AND commitment_id=%s",
            (tenant, commitment_id),
        )
        assert (str(result["run_id"]), str(result["case_id"]), result["source_coverage"]) == (
            run_id,
            case_id,
            "complete",
        )
        assert result["source_digest"] == read["digest"]
        assert (result["outcome"], result["reason_code"], result["unmet"]) == (
            "keep_monitoring",
            "completion_unmet",
            ["human_attestation"],
        )
        old, new = sorted(_commitments(env, tenant, case_id), key=lambda c: c["status"] == "active")
        assert str(old["commitment_id"]) == commitment_id and old["status"] == "superseded"
        assert new["status"] == "active" and new["supersedes_id"] == old["commitment_id"]
        assert new["source_ref"] == f"wakeup-recheck:{commitment_id}"
        assert result["next_commitment_id"] == new["commitment_id"]
        assert _events(env, tenant, receipt_id) == [fact]
        assert gateway.stages == stages_before, "the original recheck must not call a model"
        record_property("g5a_original_occurrence", "generation1; actual linked run1/result1")
    finally:
        commit_permit.set()
        continuation_permit.set()
        _, pending = wait(futures, timeout=_WAIT_SECONDS)
        if pending:
            # Only this test's tracked application connections may be cancelled/closed.
            with connections_lock:
                own = tuple(owned_connections)
            for conn in own:
                if not conn.closed:
                    conn.cancel()
                    conn.close()
            _, pending = wait(pending, timeout=_WAIT_SECONDS)
        pool.shutdown(wait=False, cancel_futures=True)
        assert not pending, "owned actual worker threads did not finish bounded cleanup"
