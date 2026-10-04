"""PLAN68 K06: one due occurrence gets one recheck run across crashes and racing workers.

Each step of the tick stage commits on its own (claim, run creation, link). A worker that dies
between two steps therefore leaves exactly the rows the earlier steps committed. These tests
stop the real tick with a `BaseException` at the chosen step, which nothing in the tick
catches, so the database is left as a killed process would leave it.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import pytest
from src.infrastructure.persistence.manager_wakeup_store import (
    PostgresManagerRecheckTargets,
    PostgresManagerWakeupClaims,
)

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import (
    case_row,
    monitoring_case,
    rows,
    wait_until_due,
)
from test.integration.test_manager_recheck_tick_e2e_pg import recheck_worker as recheck_worker

pytestmark = pytest.mark.integration

#: The `recheck_worker` fixture sets MANAGER_WAKEUP_LEASE_SECONDS to this value.
_LEASE_SECONDS = 2


class WorkerDied(BaseException):
    """Stands for a killed process: the tick's `except Exception` guards do not catch it."""


def _die(*_args: Any, **_kwargs: Any) -> None:
    raise WorkerDied


def _recheck_runs(env) -> list[dict[str, Any]]:
    return rows(
        env, "graph_runs", "runtime_identity->'authority_context'->>'manager_stage'=%s", "recheck"
    )


def _claim(env, commitment_id: str) -> dict[str, Any]:
    [claim] = rows(env, "agent_wakeup_claims", "commitment_id=%s", commitment_id)
    return claim


def test_a_worker_that_died_after_claiming_is_reclaimed_after_its_lease(
    env, recheck_worker, monkeypatch
):
    runner, _, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    commitment_id = str(work["commitment"]["commitment_id"])
    wait_until_due(work["due"])
    with monkeypatch.context() as patch:
        patch.setattr(PostgresManagerRecheckTargets, "resolve", _die)
        with pytest.raises(WorkerDied):
            runner()
    assert _claim(env, commitment_id)["status"] == "claimed"

    held = runner()
    assert held["manager_wakeup_outcomes"] == [], "a live lease still belongs to its owner"
    assert _recheck_runs(env) == []

    time.sleep(_LEASE_SECONDS + 0.5)
    report = runner()

    assert report["manager_wakeup_errors"] == [], report
    claim = _claim(env, commitment_id)
    assert (claim["status"], claim["claim_generation"], claim["attempts"]) == ("done", 2, 2)
    assert len(_recheck_runs(env)) == 1
    assert case_row(env, work["case_id"])["lifecycle"] == "monitoring"


def test_a_worker_that_died_after_creating_the_run_links_that_same_run(
    env, recheck_worker, monkeypatch
):
    runner, _, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    commitment_id = str(work["commitment"]["commitment_id"])
    wait_until_due(work["due"])
    with monkeypatch.context() as patch:
        patch.setattr(PostgresManagerWakeupClaims, "link", _die)
        with pytest.raises(WorkerDied):
            runner()
    [orphan] = _recheck_runs(env)
    assert _claim(env, commitment_id)["run_id"] is None
    # The orphan run is due in the queue; driving it before the link must not fail it.
    early = runner()
    assert early["manager_wakeup_outcomes"] == []
    [waiting] = _recheck_runs(env)
    assert waiting["status"] not in {"failed", "completed"}, waiting["status"]
    assert _claim(env, commitment_id)["status"] == "claimed"

    time.sleep(_LEASE_SECONDS + 0.5)
    report = runner()

    assert report["manager_wakeup_errors"] == [], report
    [run] = _recheck_runs(env)
    assert run["run_id"] == orphan["run_id"] and run["status"] == "completed"
    claim = _claim(env, commitment_id)
    assert (claim["status"], claim["run_id"], claim["claim_generation"]) == (
        "done",
        orphan["run_id"],
        2,
    )


def test_two_workers_racing_on_one_occurrence_create_one_run(env, recheck_worker, monkeypatch):
    runner, _, first = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    _, _, second = recheck_worker()
    wait_until_due(work["due"])
    tenant = env["access"].tenant_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = list(pool.map(lambda manager: manager.wakeup_pass(tenant), (first, second)))

    outcomes = [status for report in reports for _, status in report.outcomes]
    assert outcomes == ["linked"]
    assert [error for report in reports for error in report.errors] == []
    assert len(_recheck_runs(env)) == 1


def test_an_occurrence_out_of_attempts_is_handed_to_a_person(env, recheck_worker, monkeypatch):
    monkeypatch.setenv("MANAGER_WAKEUP_MAX_ATTEMPTS", "1")
    runner, _, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    commitment_id = str(work["commitment"]["commitment_id"])
    wait_until_due(work["due"])
    with monkeypatch.context() as patch:
        patch.setattr(PostgresManagerRecheckTargets, "resolve", _die)
        with pytest.raises(WorkerDied):
            runner()

    time.sleep(_LEASE_SECONDS + 0.5)
    report = runner()

    assert [row[1:] for row in report["manager_wakeup_outcomes"]] == [
        [commitment_id, "attempt_limit"]
    ]
    assert case_row(env, work["case_id"])["lifecycle"] == "needs_takeover"
    assert _claim(env, commitment_id)["status"] == "attention"
    [result] = rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id)
    assert (result["outcome"], result["reason_code"]) == ("needs_takeover", "attempt_limit")
    assert _recheck_runs(env) == []


def test_a_run_left_unlinked_after_the_owner_took_the_case_over_ends_without_effect(
    env, recheck_worker, monkeypatch
):
    runner, _, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    commitment_id = str(work["commitment"]["commitment_id"])
    wait_until_due(work["due"])
    with monkeypatch.context() as patch:
        patch.setattr(PostgresManagerWakeupClaims, "link", _die)
        with pytest.raises(WorkerDied):
            runner()
    version = case_row(env, work["case_id"])["version"]
    takeover = work["client"].post(
        f"/v1/manager/cases/{work['case_id']}/takeover",
        headers={"Authorization": "Bearer owner"},
        json={
            "expected_case_version": version,
            "idempotency_key": "synthetic:k06-takeover-before-link",
            "actor_intent": "handle it myself",
            "client_observed_at": datetime.now(UTC).isoformat(),
        },
    )
    assert takeover.status_code == 200, takeover.text

    report = runner()

    assert report["manager_wakeup_errors"] == [], report
    [run] = _recheck_runs(env)
    assert run["status"] == "completed", "the orphan run must end instead of waiting forever"
    claim = _claim(env, commitment_id)
    assert (claim["status"], claim["error_code"]) == ("attention", "commitment_closed")
    assert case_row(env, work["case_id"])["lifecycle"] == "needs_takeover"
    assert rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id) == []
