"""Manual real-clock PG/framework proof; no provider calls and no shortened protection windows."""

import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import (
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_inventory_reallocation_graph_pg import run_pending_graph

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[6]
FILES = (
    "src/infrastructure/persistence/migrations/0335_p71_native_inventory_reallocation.sql",
    "src/infrastructure/persistence/migrations/0336_p71_inventory_derived_followups.sql",
    "src/infrastructure/persistence/manager_agent_case_wakeups.py",
    "src/infrastructure/persistence/manager_agent_followups.py",
    "src/domain/entities/manager_agent_followup.py",
)


def test_real_clock_inventory_derived_recheck_reuses_one_objective_and_one_effect(production):
    hashes = {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in FILES}
    first = run_pending_graph(production, wait_seconds=390)
    services, _, scope, resolver, tracer, _, value = first.child
    queue = PostgresRunQueue(value["app"], lease_seconds=900)
    assert queue.settle(
        first.child[1].run_id,
        scope,
        worker_id=first.child[1].lease_owner,
        run_version=first.child[1].run_version,
        done=first.outcome.done,
        termination_reason=first.outcome.termination_reason,
        event_name=first.outcome.event_name,
    )
    admin = value["admin"]
    [before] = admin.execute("SELECT * FROM inventory_pending_reallocations").fetchall()
    case_id = str(before["case_id"])
    [promise] = admin.execute(
        "SELECT commitment_id,due_at FROM agent_wakeup_commitments "
        "WHERE subject_id=%s AND status='active'",
        (case_id,),
    ).fetchall()
    print(
        json.dumps(
            {
                "phase": "await_real_clock",
                "case_id": case_id,
                "due_at": promise["due_at"].isoformat(),
            }
        ),
        flush=True,
    )
    deadline = time.monotonic() + 480
    while datetime.now(UTC) <= promise["due_at"]:
        assert time.monotonic() < deadline, "real-clock wait exceeded its bounded window"
        time.sleep(min(30, max(0.1, (promise["due_at"] - datetime.now(UTC)).total_seconds())))
        print(
            json.dumps({"phase": "clock_progress", "now": datetime.now(UTC).isoformat()}),
            flush=True,
        )
    claims = PostgresManagerWakeupClaims(value["app"], purpose=CASE_AGENT_FOLLOWUP)
    [due] = claims.claim_due(
        scope.tenant_id, owner="inventory-clock-worker", lease_seconds=120, limit=10, max_attempts=3
    )
    assert due.commitment.subject_id == case_id
    allocated = PostgresManagerAgentCaseWakeups(
        services.operational_sources,
        services.derived_tasks._runs,
        ledger=PostgresWakeupLedger(value["app"]),
    ).ensure_due(due, owner="inventory-clock-worker", salt_version="manager-routing-v1")
    assert allocated.status == "created" and allocated.run_id != first.child[1].run_id
    [claimed] = PostgresRunQueue(value["app"], lease_seconds=900).claim_due(
        "inventory-clock-graph", scope
    )
    assert claimed.run_id == allocated.run_id
    admin.execute("UPDATE graph_runs SET status='running' WHERE run_id=%s", (claimed.run_id,))
    context = resolver.resolve(
        claimed.run_id, scope, lease_owner=claimed.lease_owner, run_version=claimed.run_version
    )
    rendered = services.operational_sources.load_input(context)
    assert first.item.request.demand_id in rendered
    assert context.identity.authority_context["manager_wakeup_kind"] == "derived_task"
    second = (services, claimed, scope, resolver, tracer, context, value)
    later = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    steps = [
        (
            "manager_inventory_context",
            {"demand_id": first.item.request.demand_id},
            "recheck-original",
        ),
        (
            "record_result",
            {
                "summary": "원래 입고 2kg·부족 5kg이며 재배분은 이미 기록돼 있어 "
                "반복하지 않았습니다."
            },
            "recheck-result",
        ),
        ("schedule_check", {"due_at": later}, "recheck-next"),
        (
            "manager_answer",
            {
                "text": "기록된 재배분은 유지했습니다. 원래 수요는 5kg 부족하며 "
                "다음 확인을 예약했습니다."
            },
            "recheck-answer",
        ),
    ]
    gateway, _ = gateway_for(
        second,
        [
            *(("", (ModelToolCall(name, args, call_id),)) for name, args, call_id in steps),
            ("부족분을 계속 확인합니다.", ()),
        ],
    )
    finished = drive(second, gateway)
    assert finished.done
    assert queue.settle(
        claimed.run_id,
        scope,
        worker_id=claimed.lease_owner,
        run_version=claimed.run_version,
        done=finished.done,
        termination_reason=finished.termination_reason,
        event_name=finished.event_name,
    )
    bindings = admin.execute(
        "SELECT run_id,derived_task_id,derived_occurrence_key FROM agent_manager_case_run_bindings "
        "WHERE case_id=%s ORDER BY derived_occurrence_key NULLS FIRST",
        (case_id,),
    ).fetchall()
    assert len(bindings) == 2
    assert bindings[0]["derived_task_id"] == bindings[1]["derived_task_id"]
    assert {row["derived_occurrence_key"] for row in bindings} == {
        None,
        "followup:" + str(promise["commitment_id"]),
    }
    assert (
        admin.execute("SELECT count(*) n FROM inventory_pending_reallocations").fetchone()["n"] == 1
    )
    assert admin.execute("SELECT sum(quantity) n FROM inventory_movements").fetchone()["n"] == 2
    case = admin.execute(
        "SELECT lifecycle,next_check_at FROM manager_cases WHERE case_id=%s", (case_id,)
    ).fetchone()
    assert case["lifecycle"] == "monitoring" and case["next_check_at"] > datetime.now(UTC)
    assert (
        claims.claim_due(
            scope.tenant_id,
            owner="inventory-clock-duplicate",
            lease_seconds=120,
            limit=10,
            max_attempts=3,
        )
        == []
    )
    assert hashes == {
        path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in FILES
    }
    proof = {
        "boundary": "real PG/framework/clock and current scheduler; deterministic model gateway",
        "case_id": case_id,
        "first_run_id": first.child[1].run_id,
        "recheck_run_id": claimed.run_id,
        "due_at": promise["due_at"].isoformat(),
        "bindings": bindings,
        "pending_moves": 1,
        "physical_stock": "2",
        "case": case,
        "source_sha256": hashes,
    }
    destination = (
        ROOT / "docs/release/plan71/runs/r3b-r5-20261016/inventory-derived-followup-realclock.json"
    )
    assert not destination.exists()
    destination.write_text(json.dumps(proof, indent=2, default=str), encoding="utf8")
