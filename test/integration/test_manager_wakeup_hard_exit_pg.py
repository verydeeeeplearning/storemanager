"""Q03: real worker exits at wake commit boundaries, then another process recovers.

Only the subprocess created by this test exits. The fixed model covers intake wiring;
the wake/recheck path uses real authority, leases and PostgreSQL without a model call.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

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
_ROOT = Path(__file__).resolve().parents[2]
_WORKER = """
import json, os, sys
import src.infrastructure.composition as composition
from src.infrastructure.composition import config
from src.infrastructure.persistence.manager_wakeup_store import (
    PostgresManagerWakeupClaims, PostgresManagerRecheckTargets,
)
from test.integration.test_manager_recheck_tick_e2e_pg import build_worker

tenant, point = sys.argv[1:3]
print(json.dumps({"pid": os.getpid(), "point": point}), flush=True)
composition.config._list_tenant_ids = lambda _factory: [tenant]

def die(*args, **kwargs):
    os._exit(137)

if point == "before_claim":
    PostgresManagerWakeupClaims.claim_due = die
elif point == "after_claim":
    PostgresManagerRecheckTargets.resolve = die
elif point == "after_run_commit":
    PostgresManagerWakeupClaims.link = die
elif point == "after_link_commit":
    original = PostgresManagerWakeupClaims.link
    def linked(self, *args, **kwargs):
        original(self, *args, **kwargs)
        os._exit(137)
    PostgresManagerWakeupClaims.link = linked

runner, gateway, _ = build_worker(
    config._conn_factory(os.environ["STOREOS_APP_DSN"]),
    config._conn_factory(os.environ["MANAGER_MESSAGE_MAINTENANCE_DSN"]),
    worker_id=f"q03-{point}-{os.getpid()}",
)
reports = [runner() for _ in range(3)]
if point != "recover":
    sys.exit(3)  # designated cut point was not reached
print(json.dumps({"pid": os.getpid(), "reports": reports, "model_stages": gateway.stages}))
"""


def _worker(tenant: str, point: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", _WORKER, tenant, point],
        cwd=_ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=180,
    )


@pytest.mark.parametrize(
    "point", ["before_claim", "after_claim", "after_run_commit", "after_link_commit"]
)
def test_a_real_dead_wakeup_worker_recovers_one_round_in_another_process(
    env, recheck_worker, monkeypatch, point
):
    runner, _, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    tenant, case_id = env["access"].tenant_id, work["case_id"]
    commitment_id = str(work["commitment"]["commitment_id"])
    wait_until_due(work["due"])
    started = time.perf_counter()
    died = _worker(tenant, point)
    assert died.returncode == 137, died.stderr[-6000:]
    dead_pid = json.loads(died.stdout.splitlines()[0])["pid"]
    claims = rows(env, "agent_wakeup_claims", "commitment_id=%s", commitment_id)
    runs = rows(
        env,
        "graph_runs",
        "runtime_identity->'authority_context'->>'manager_stage'='recheck'",
    )
    assert len(claims) == (0 if point == "before_claim" else 1)
    assert len(runs) == (1 if point in {"after_run_commit", "after_link_commit"} else 0)
    original_run = str(runs[0]["run_id"]) if runs else None
    if claims:
        claim = claims[0]
        assert claim["status"] == ("linked" if point == "after_link_commit" else "claimed")
        assert (claim["run_id"] is not None) == (point == "after_link_commit")
        if claim["status"] == "claimed":
            # Use the durable lease boundary; never make it expire by rewriting DB state.
            wait_until_due(claim["lease_until"])
            assert datetime.now(UTC) > claim["lease_until"]
    assert rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id) == []

    recovery_started = time.perf_counter()
    recovered = _worker(tenant, "recover")
    recovery_ms = round((time.perf_counter() - recovery_started) * 1000)
    assert recovered.returncode == 0, recovered.stderr[-6000:]
    report = json.loads(recovered.stdout.splitlines()[-1])
    assert report["pid"] not in {os.getpid(), dead_pid}
    assert report["model_stages"] == [], "wake recovery must not call the model"
    assert all(tick["manager_wakeup_errors"] == [] for tick in report["reports"])
    [claim] = rows(env, "agent_wakeup_claims", "commitment_id=%s", commitment_id)
    assert claim["status"] == "done"
    assert claim["claim_generation"] == (2 if point in {"after_claim", "after_run_commit"} else 1)
    [result] = rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id)
    assert result["outcome"] == "keep_monitoring"
    assert result["reason_code"] == "completion_unmet"
    [run] = rows(
        env,
        "graph_runs",
        "runtime_identity->'authority_context'->>'manager_stage'='recheck'",
    )
    assert run["status"] == "completed" and run["run_id"] == claim["run_id"]
    if original_run is not None:
        assert str(run["run_id"]) == original_run
    assert case_row(env, case_id)["lifecycle"] == "monitoring"
    [active] = rows(env, "agent_wakeup_commitments", "subject_id=%s AND status='active'", case_id)
    assert str(active["supersedes_id"]) == commitment_id

    replay = _worker(tenant, "recover")
    assert replay.returncode == 0, replay.stderr[-6000:]
    replay_report = json.loads(replay.stdout.splitlines()[-1])
    assert replay_report["model_stages"] == []
    assert len(rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id)) == 1
    assert (
        len(
            rows(
                env,
                "graph_runs",
                "runtime_identity->'authority_context'->>'manager_stage'='recheck'",
            )
        )
        == 1
    )
    assert (
        len(rows(env, "agent_wakeup_commitments", "subject_id=%s AND status='active'", case_id))
        == 1
    )
    print(
        "Q03_HARD_EXIT_EVIDENCE "
        + json.dumps(
            {
                "cut_point": point,
                "observed_at": datetime.now(UTC).isoformat(),
                "dead_pid": dead_pid,
                "exit_code": died.returncode,
                "recover_pid": report["pid"],
                "recovery_ms": recovery_ms,
                "scenario_elapsed_ms": round((time.perf_counter() - started) * 1000),
                "snapshot_phase": "after_recovery_before_replay",
                "case_id": case_id,
                "commitment_id": commitment_id,
                "run_id": str(run["run_id"]),
                "original_run_id": original_run,
                "claim_generation": claim["claim_generation"],
                "run_count": 1,
                "result_count": 1,
                "active_commitment_count": 1,
                "source_coverage": result["source_coverage"],
                "outcome": result["outcome"],
                "model_stages": report["model_stages"],
            }
        )
    )
