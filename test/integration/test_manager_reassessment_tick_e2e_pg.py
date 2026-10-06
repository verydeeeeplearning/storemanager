"""PLAN68 K08-A: new facts change the accepted case's next action through the real /tick.

Path: accepted F05 work in monitoring -> the owner saves only the sales count -> the K06 round
reads a changed source and reserves a reassessment -> the next tick claims it, creates one
mgr01 reassessment run and drives it -> the model reads the work through its real tool and
chooses to wait -> the owner saves the missing cost -> the same path runs again -> the model
reads complete coverage and chooses the computation (R68-19 acceptance observation).

🔒 **Controlled model.** The test model chooses only from what the real tool returned. It never
   sees the database; the run's tool call goes through the policy gateway and the execution
   registry. No decision, result or completion projection is written by the test.
"""

from __future__ import annotations

import json
import time
from typing import Any
from uuid import uuid4

import pytest
from src.application.run_context import RunContextResolver
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.composition import build_tick_runtime
from src.infrastructure.composition.runtime import build_agent_tick_driver
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_wakeup_store import PostgresManagerWakeupClaims
from src.infrastructure.runtime.manager_reassess_runs import reassess_idempotency_key

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import (
    FixedModelGateway,
    _artifacts,
    _forbidden,
    manager_runtime,
)
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import (
    case_row,
    monitoring_case,
    rows,
    wait_until_due,
)
from test.integration.test_manager_source_event_tick_e2e_pg import (
    _next_round,
    _reservations,
    _results,
    _save_cost,
    _save_sale,
)

pytestmark = pytest.mark.integration

EVIDENCE, COMPUTE, OUTPUT = (
    "manager_margin_evidence",
    "manager_margin_compute",
    "ManagerNextActionOutput",
)


class ReassessGateway(FixedModelGateway):
    """Test-only model. Intake and planning answer like the K06/K07 tests. A reassessment first
    calls the evidence tool, then chooses from the coverage that tool actually returned."""

    def __init__(self, *, first_tools: tuple[str, ...] = (EVIDENCE,), during=None) -> None:
        super().__init__()
        self.first_tools = first_tools
        self.during = during
        self.reassess_requests: list[Any] = []

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        names = [schema["function"]["name"] for schema in request.tool_schemas]
        if EVIDENCE not in names:
            return super().complete(request, policy, budget)
        self.reassess_requests.append(request)
        messages = request.raw_payload["messages"]
        tool_results = [m for m in messages if m["role"] == "tool"]
        if len(tool_results) < len(self.first_tools):
            self.stages.append("reassess-tool")
            name = self.first_tools[len(tool_results)]
            call = ModelToolCall(name=name, arguments={}, call_id=f"call-{uuid4().hex[:8]}")
            return _respond(call)
        if self.during is not None:
            during, self.during = self.during, None
            during()
        self.stages.append("reassess")
        user = next(m for m in messages if m["role"] == "user")
        case_ref = json.loads(user["content"])["facts"][0]["ref"]
        executed = [json.loads(m["content"]) for m in tool_results if m["content"].startswith("{")]
        coverage = executed[-1]["projection"]["signals"]["coverage"] if executed else "unknown"
        complete = coverage == "complete"
        output = {
            "action_kind": "compute" if complete else "request_missing_input",
            "basis_refs": [case_ref],
            "tool_name": COMPUTE if complete else None,
            "arguments": {},
            "expected_result_ref": "result:margin_assessment",
            "reason_code": "evidence_complete" if complete else "missing_input",
            "confidence_basis": "observed" if complete else "partial",
            "missing_inputs": [] if complete else ["input:cost_coverage"],
            "wait_condition": None,
            "next_check_at": None,
        }
        return _respond(ModelToolCall(name=OUTPUT, arguments=output, call_id="final"))


def _respond(call: ModelToolCall) -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(decision="EXECUTE", output_ref="", tool_calls=(call,))


@pytest.fixture
def reassess_worker(start_worker, monkeypatch, admin_conn_factory, env):
    start_worker  # noqa: B018 - applies the manager tick environment
    monkeypatch.setenv("MANAGER_WAKEUPS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_WAKEUP_LEASE_SECONDS", "2")
    monkeypatch.setenv("MANAGER_SOURCE_EVENTS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_REASSESSMENT_ENABLED", "1")
    env["admin"].execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,change_reason_ref) VALUES (%s,%s,'source-v1',0,'operator:synthetic')",
        (env["access"].tenant_id, str(uuid4())),
    )

    def build(gateway: ReassessGateway | None = None) -> tuple[Any, ReassessGateway, Any]:
        gateway = gateway or ReassessGateway()
        manager = manager_runtime(env["app"], gateway, worker_id="reassess-e2e")
        assert manager.reassessment_pass is not None and manager.reassess_for is not None
        driver = build_agent_tick_driver(
            resolve_context=RunContextResolver(
                run_store=PostgresRunStateStore(env["app"]),
                staged_admission=manager.staged_admission,
            ).resolve,
            approvals=None,
            gateway=gateway,
            instruction_for=_forbidden,
            checkpointer_for=_forbidden,
            prepared_decision_for=_forbidden,
            kernel_tools_for=_forbidden,
            manager_intake_for=manager.intake_for,
            manager_plan_for=manager.plan_for,
            manager_recheck_for=manager.recheck_for,
            manager_reassess_for=manager.reassess_for,
        )
        runner = build_tick_runtime(
            app_factory=env["app"],
            admin_factory=admin_conn_factory,
            driver=driver,
            dispatcher=lambda ref: ref,
            artifact_resolver=_artifacts(),
            manager_messages=manager,
        )
        assert runner is not None
        return runner, gateway, manager

    return build


def _reassessments(env, case_id: str) -> list[dict[str, Any]]:
    return sorted(
        rows(env, "agent_manager_reassessment_results", "case_id=%s", case_id),
        key=lambda row: row["decided_at"],
    )


def _decisions(env, case_id: str) -> list[dict[str, Any]]:
    return sorted(
        rows(env, "agent_action_decisions", "subject_kind='case' AND subject_id=%s", case_id),
        key=lambda row: row["decision_version"],
    )


def _head(env, case_id: str) -> dict[str, Any]:
    [head] = rows(env, "agent_action_heads", "subject_kind='case' AND subject_id=%s", case_id)
    return head


def _changed_round(env, runner, case_id: str, save) -> None:
    """Save one source change and run the K06 round that reads it and reserves a reassessment."""
    before = len(_reservations(env, case_id))
    save(env)
    runner()
    _next_round(env, runner, case_id)
    assert _results(env, case_id)[-1]["source_read_state"] == "read_changed"
    assert len(_reservations(env, case_id)) == before + 1


def _reassess(env, runner, case_id: str) -> dict[str, Any]:
    """Run ticks until the active reassessment has a result, and return that result."""
    before = len(_reassessments(env, case_id))
    for _ in range(4):
        active = [r for r in _reservations(env, case_id) if r["status"] == "active"]
        if active:
            wait_until_due(active[0]["due_at"])
        report = runner()
        assert report["manager_reassessments_configured"] is True
        if len(_reassessments(env, case_id)) > before:
            return _reassessments(env, case_id)[-1]
        time.sleep(0.5)
    raise AssertionError("the reassessment was not consumed")


def _monitoring_with_baseline(env, runner, monkeypatch) -> str:
    work = monitoring_case(env, runner, monkeypatch)
    case_id = work["case_id"]
    wait_until_due(work["due"])
    runner()
    assert [r["source_read_state"] for r in _results(env, case_id)] == ["no_baseline"]
    return case_id


def test_new_facts_change_the_next_action_through_real_tool_use(env, reassess_worker, monkeypatch):
    runner, gateway, _ = reassess_worker()
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    [accepted] = _decisions(env, case_id)
    stages = list(gateway.stages)

    # 1. Only the sales count arrives: the model reads partial coverage and asks for the cost.
    _changed_round(env, runner, case_id, _save_sale)
    first = _reassess(env, runner, case_id)
    assert (first["outcome"], first["reason_code"]) == ("selected", "missing_input")
    assert [c["tool_name"] for c in first["tool_calls"]] == [EVIDENCE]
    assert first["tool_calls"][0]["status"] == "executed"
    assert first["candidate"]["action_kind"] == "request_missing_input"
    assert gateway.stages[len(stages) :] == ["reassess-tool", "reassess"]

    # 2. The missing cost arrives: the same path reads complete coverage and computes.
    _changed_round(env, runner, case_id, _save_cost)
    second = _reassess(env, runner, case_id)
    assert (second["outcome"], second["candidate"]["action_kind"]) == ("selected", "compute")
    assert second["candidate"]["tool_name"] == COMPUTE

    decisions = _decisions(env, case_id)
    assert [d["decision_version"] for d in decisions] == [1, 2, 3]
    assert [d["payload"]["action_kind"] for d in decisions[1:]] == [
        "request_missing_input",
        "compute",
    ]
    assert decisions[1]["payload"]["supersedes_decision_id"] == str(accepted["decision_id"])
    assert decisions[2]["payload"]["supersedes_decision_id"] == str(decisions[1]["decision_id"])
    assert str(_head(env, case_id)["decision_id"]) == str(second["decision_id"])
    # Each decision is traced to the run, the wakeup commitment and the source events.
    for decision, result in zip(decisions[1:], (first, second), strict=True):
        assert str(decision["decision_id"]) == str(result["decision_id"])
        assert str(decision["producer_run_id"]) == str(result["run_id"])
        [run] = rows(env, "graph_runs", "run_id=%s", result["run_id"])
        authority = run["runtime_identity"]["authority_context"]
        assert authority["manager_wakeup_commitment_id"] == str(result["commitment_id"])
        assert run["runtime_identity"]["idempotency_key"] == reassess_idempotency_key(
            str(result["commitment_id"])
        )
    events = rows(env, "agent_manager_events", "event_type='source.fact_changed'")
    event_refs = {f"manager-event:{row['event_id']}" for row in events}
    cited = {b["evidence_ref"] for b in decisions[2]["payload"]["basis"]}
    assert len(cited & event_refs) == 2, "the computation cites both the sales and cost events"
    assert case_row(env, case_id)["lifecycle"] == "monitoring"


def test_new_facts_during_the_judgement_reserve_the_reassessment_again(
    env, reassess_worker, monkeypatch
):
    """The selection re-validates the basis. A cost saved while the model judged refuses the
    selection, and the reassessment is reserved again from this occurrence."""
    runner, gateway, manager = reassess_worker()
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    tenant = env["access"].tenant_id
    _changed_round(env, runner, case_id, _save_sale)

    def new_fact() -> None:
        _save_cost(env)
        manager.source_event_pass(tenant)

    gateway.during = new_fact
    refused = _reassess(env, runner, case_id)
    assert (refused["outcome"], refused["reason_code"]) == (
        "reserved_again",
        "facts_changed_during_judgement",
    )
    assert refused["decision_id"] is None and refused["candidate"] is not None
    [following] = rows(
        env, "agent_wakeup_commitments", "commitment_id=%s", refused["next_commitment_id"]
    )
    assert following["status"] == "active"
    assert following["source_ref"].startswith(f"reassess:{case_id}:{refused['commitment_id']}:")
    assert len(_decisions(env, case_id)) == 1, "the refused judgement selected nothing"

    # The K06 round that reads the same cost may reserve its own reassessment first; the older
    # occurrence then closes without judging. Either way one judgement applies the new fact.
    applied = _reassess(env, runner, case_id)
    if applied["outcome"] == "closed":
        assert applied["reason_code"] == "commitment_closed" and applied["candidate"] is None
        applied = _reassess(env, runner, case_id)
    assert (applied["outcome"], applied["candidate"]["action_kind"]) == ("selected", "compute")
    assert [d["decision_version"] for d in _decisions(env, case_id)] == [1, 2]


def test_a_judgement_reserved_again_counts_toward_the_limit(env, reassess_worker, monkeypatch):
    """Facts that keep changing during the judgement must not reassess the case forever."""
    monkeypatch.setenv("MANAGER_REASSESSMENT_MAX", "1")
    runner, gateway, manager = reassess_worker()
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    tenant = env["access"].tenant_id
    _changed_round(env, runner, case_id, _save_sale)

    def new_fact() -> None:
        _save_cost(env)
        manager.source_event_pass(tenant)

    gateway.during = new_fact
    assert _reassess(env, runner, case_id)["outcome"] == "reserved_again"
    limited = _reassess(env, runner, case_id)
    if limited["outcome"] == "closed":
        limited = _reassess(env, runner, case_id)
    assert (limited["outcome"], limited["reason_code"]) == ("escalated", "reassessment_limit")
    assert case_row(env, case_id)["lifecycle"] == "needs_takeover"
    assert len(_decisions(env, case_id)) == 1


def test_the_reassessment_limit_hands_the_case_to_a_person(env, reassess_worker, monkeypatch):
    monkeypatch.setenv("MANAGER_REASSESSMENT_MAX", "1")
    runner, _, _ = reassess_worker()
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    _changed_round(env, runner, case_id, _save_sale)
    assert _reassess(env, runner, case_id)["outcome"] == "selected"

    _changed_round(env, runner, case_id, _save_cost)
    limited = _reassess(env, runner, case_id)
    assert (limited["outcome"], limited["reason_code"]) == ("escalated", "reassessment_limit")
    assert limited["candidate"]["action_kind"] == "compute"
    assert case_row(env, case_id)["lifecycle"] == "needs_takeover"
    assert len(_decisions(env, case_id)) == 2
    statuses = {
        r["purpose"]: r["status"]
        for r in rows(env, "agent_wakeup_commitments", "subject_id=%s AND status='active'", case_id)
    }
    assert statuses == {}, "leaving monitoring closes every wakeup"


@pytest.mark.security
def test_a_tool_outside_the_catalog_is_rejected_and_recorded(env, reassess_worker, monkeypatch):
    runner, _, _ = reassess_worker(ReassessGateway(first_tools=("delete_menu_costs", EVIDENCE)))
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    _changed_round(env, runner, case_id, _save_sale)
    result = _reassess(env, runner, case_id)

    assert result["outcome"] == "selected"
    assert [(c["tool_name"], c["status"]) for c in result["tool_calls"]] == [
        ("delete_menu_costs", "rejected"),
        (EVIDENCE, "executed"),
    ]


def test_an_exhausted_model_budget_hands_the_case_to_a_person(env, reassess_worker, monkeypatch):
    runner, _, _ = reassess_worker(ReassessGateway(first_tools=(EVIDENCE,) * 6))
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    _changed_round(env, runner, case_id, _save_sale)
    result = _reassess(env, runner, case_id)

    assert (result["outcome"], result["reason_code"]) == ("escalated", "model_budget_exhausted")
    assert result["candidate"] is None and result["tool_calls"]
    assert {c["status"] for c in result["tool_calls"]} == {"executed"}
    assert case_row(env, case_id)["lifecycle"] == "needs_takeover"
    assert len(_decisions(env, case_id)) == 1


def test_a_run_created_before_a_worker_died_is_recovered(env, reassess_worker, monkeypatch):
    """K06 recovery path: the run exists but was never linked. After the claim lease expires a
    new worker reclaims the occurrence, gets the same run by its key and drives it once."""
    runner, _, _ = reassess_worker()
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    _changed_round(env, runner, case_id, _save_sale)
    [reservation] = [r for r in _reservations(env, case_id) if r["status"] == "active"]
    wait_until_due(reservation["due_at"])

    def die(self, *args, **kwargs):
        raise RuntimeError("worker died before linking the run")

    with monkeypatch.context() as patch:
        patch.setattr(PostgresManagerWakeupClaims, "link", die)
        runner()
    key = reassess_idempotency_key(str(reservation["commitment_id"]))
    [created] = rows(env, "graph_runs", "runtime_identity->>'idempotency_key'=%s", key)
    assert _reassessments(env, case_id) == []

    time.sleep(2.5)
    fresh, _, _ = reassess_worker()
    result = _reassess(env, fresh, case_id)
    assert result["outcome"] == "selected"
    assert str(result["run_id"]) == str(created["run_id"])
    assert len(rows(env, "graph_runs", "runtime_identity->>'idempotency_key'=%s", key)) == 1


def test_the_reassessment_stage_is_not_assembled_while_the_flag_is_off(
    env, start_worker, monkeypatch
):
    start_worker  # noqa: B018 - applies the manager tick environment
    monkeypatch.setenv("MANAGER_WAKEUPS_ENABLED", "1")
    monkeypatch.delenv("MANAGER_REASSESSMENT_ENABLED", raising=False)
    manager = manager_runtime(env["app"], ReassessGateway(), worker_id="reassess-off")
    assert manager.wakeup_pass is not None
    assert manager.reassessment_pass is None and manager.reassess_for is None


def test_the_decision_binding_never_reads_a_temporary_relation(pg_admin):
    """0154 pins pg_temp last, so a session's temporary graph_runs cannot shadow the producer
    provenance this binding reads. A later redefinition of the function must keep it."""
    row = pg_admin.execute(
        "SELECT proconfig FROM pg_proc "
        "WHERE oid='app.validate_manager_business_capability_binding()'::regprocedure"
    ).fetchone()
    assert row["proconfig"] == ["search_path=pg_catalog, public, app, pg_temp"]
