"""PLAN68 K06: a resumed case's due commitment is rechecked by the tick without a model call.

Path: accepted TASK work -> takeover -> resume monitoring (K05 commitment) -> due -> /tick
claims it and creates one mgr01 recheck run -> the same tick drives the run -> the run re-reads
F05 as the acceptor and applies one of three outcomes in one transaction.

🔒 **Fixed-model evidence.** The model gateway only serves the intake and planning steps that
build the accepted work. The recheck itself must not reach it; every test asserts that.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import src.infrastructure.composition as composition
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from src.application.run_context import RunContextResolver
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.capability_catalog import AGENT_RUN_CAPABILITY_IDS
from src.infrastructure.api.main import create_app
from src.infrastructure.composition import build_tick_runtime
from src.infrastructure.composition.runtime import build_agent_tick_driver
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_wakeup_store import PostgresManagerRecheckTargets
from src.infrastructure.runtime.artifact_manifest import compose_runtime_artifact_manifest
from src.infrastructure.runtime.executable_digest import current_executable_digest

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import (
    BUNDLE,
    MODEL,
    FixedModelGateway,
    _artifacts,
    _forbidden,
    _tick_until_completed,
    manager_runtime,
)
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker

pytestmark = pytest.mark.integration

_DUE_IN = timedelta(seconds=2)


@pytest.fixture
def recheck_worker(start_worker, monkeypatch, admin_conn_factory, env):
    start_worker  # noqa: B018 - applies the manager tick environment
    monkeypatch.setenv("MANAGER_WAKEUPS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_WAKEUP_LEASE_SECONDS", "2")
    return lambda gateway=None: build_worker(env["app"], admin_conn_factory, gateway)


def build_worker(
    app_factory: Any, admin_factory: Any, gateway: Any = None, *, worker_id: str = "recheck-e2e"
) -> tuple[Any, Any, Any]:
    gateway = gateway or FixedModelGateway()
    manager = manager_runtime(app_factory, gateway, worker_id=worker_id)
    assert manager.wakeup_pass is not None and manager.recheck_for is not None
    driver = build_agent_tick_driver(
        resolve_context=RunContextResolver(
            run_store=PostgresRunStateStore(app_factory),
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
    )
    runner = build_tick_runtime(
        app_factory=app_factory,
        admin_factory=admin_factory,
        driver=driver,
        dispatcher=lambda ref: ref,
        artifact_resolver=_artifacts(),
        manager_messages=manager,
    )
    assert runner is not None
    return runner, gateway, manager


def _api(env, monkeypatch) -> TestClient:
    monkeypatch.setenv(
        "MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "retention:synthetic-acceptance"
    )
    monkeypatch.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", "86400")
    monkeypatch.setenv(
        "RUNTIME_ARTIFACT_MANIFEST_JSON",
        compose_runtime_artifact_manifest(
            [
                {"artifact_ref": "mgr01-v1", "capability": capability, "model_name": MODEL}
                | {key: value for key, value in BUNDLE.items() if key != "executable_digest"}
                for capability in sorted({*AGENT_RUN_CAPABILITY_IDS, "mgr01"})
            ],
            deployment_id="synthetic-m1",
            executable_digest=current_executable_digest(),
        ),
    )
    monkeypatch.setenv("SERVICE_VERSION", "synthetic-m1")
    monkeypatch.setattr(
        composition.parts, "build_runtime_artifact_resolver", lambda **_kwargs: _artifacts()
    )
    access = env["access"]
    owner = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    return TestClient(create_app(product_identity_resolver=lambda _token: owner))


def accepted_case(env, runner, monkeypatch) -> tuple[TestClient, str]:
    """Accept the tick's draft through the product API. The case starts detected."""
    report = _tick_until_completed(env, runner, attempts=4)
    receipt = (
        env["admin"]
        .execute(
            "SELECT * FROM agent_message_processing WHERE message_id=%s",
            (env["message"].message_id,),
        )
        .fetchone()
    )
    if receipt["status"] != "completed":
        runs = (
            env["admin"]
            .execute(
                "SELECT capability,status,termination_reason,retry_not_before,lease_owner,"
                "lease_expires_at FROM graph_runs ORDER BY created_at"
            )
            .fetchall()
        )
        print(
            json.dumps(
                {"source_receipt": dict(receipt), "report": report, "runs": runs}, default=str
            )
        )
    assert receipt["status"] == "completed", (receipt, report)
    client = _api(env, monkeypatch)
    headers = {"Authorization": "Bearer owner", "Idempotency-Key": "synthetic:k06-confirm"}
    [draft] = client.get(
        "/v1/manager/intents", params={"message_id": env["message"].message_id}, headers=headers
    ).json()["items"]
    confirmed = client.post(
        "/v1/manager/intents/confirm",
        headers=headers,
        json={
            "items": [
                {
                    "intent_id": draft["intent_id"],
                    "draft_version": draft["draft_version"],
                    "expected_version": draft["draft_version"],
                    "preview_hash": draft["preview_hash"],
                    "resolved_target_refs": draft["target_refs"],
                }
            ]
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    [case_id] = confirmed.json()["outcomes"][0]["case_ids"]
    return client, case_id


def monitoring_case(env, runner, monkeypatch, due_in: timedelta = _DUE_IN) -> dict[str, Any]:
    """Accept the tick's draft, take the case over, and resume monitoring due after `due_in`."""
    client, case_id = accepted_case(env, runner, monkeypatch)
    auth = {"Authorization": "Bearer owner"}
    version = client.get(f"/v1/manager/cases/{case_id}", headers=auth).json()["case"]["version"]
    # An accepted case starts detected; acknowledge it before a person takes it over.
    for command, key in (("acknowledge", "k06-ack"), ("takeover", "k06-takeover")):
        response = client.post(
            f"/v1/manager/cases/{case_id}/{command}",
            headers=auth,
            json={
                "expected_case_version": version,
                "idempotency_key": f"synthetic:{key}",
                "actor_intent": "check it myself first",
                "client_observed_at": datetime.now(UTC).isoformat(),
            },
        )
        assert response.status_code == 200, (command, response.text)
        version = response.json()["version"]
    due = datetime.now(UTC) + due_in
    resumed = client.post(
        f"/v1/manager/cases/{case_id}/resume-monitoring",
        headers=auth,
        json={
            "expected_case_version": version,
            "idempotency_key": "synthetic:k06-resume",
            "actor_intent": "watch the margin again",
            "client_observed_at": datetime.now(UTC).isoformat(),
            "monitoring_ref": "monitoring:case:k06",
            "next_check_at": due.isoformat(),
            "evidence_refs": ["evidence:k06"],
        },
    )
    assert resumed.status_code == 200, resumed.text
    [commitment] = rows(env, "agent_wakeup_commitments", "subject_id=%s", case_id)
    assert commitment["status"] == "active"
    return {"client": client, "case_id": case_id, "commitment": commitment, "due": due}


def rows(env, table: str, where: str, *params: Any) -> list[dict[str, Any]]:
    with env["admin"].cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT * FROM {table} WHERE {where} ORDER BY 1,2", params)
        return cur.fetchall()


def wait_until_due(due: datetime) -> None:
    time.sleep(max(0.0, (due - datetime.now(UTC)).total_seconds()) + 0.5)


def case_row(env, case_id: str) -> dict[str, Any]:
    [row] = rows(env, "manager_cases", "case_id=%s", case_id)
    return row


def test_an_unmet_completion_keeps_monitoring_and_registers_the_next_round(
    env, recheck_worker, monkeypatch
):
    runner, gateway, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    stages = list(gateway.stages)
    before = case_row(env, work["case_id"])
    wait_until_due(work["due"])

    report = runner()

    assert report["manager_wakeups_configured"] is True
    assert report["manager_wakeup_errors"] == [], report
    commitment_id = str(work["commitment"]["commitment_id"])
    assert [row[1:] for row in report["manager_wakeup_outcomes"]] == [[commitment_id, "linked"]]
    [claim] = rows(env, "agent_wakeup_claims", "commitment_id=%s", commitment_id)
    assert claim["status"] == "done" and claim["claim_generation"] == 1
    [run] = rows(env, "graph_runs", "run_id=%s", claim["run_id"])
    assert run["status"] == "completed"
    authority = run["runtime_identity"]["authority_context"]
    assert authority["manager_stage"] == "recheck"
    assert authority["manager_business_date"] == "2026-07-14"
    # The case keeps monitoring; only its next round moves, by the 5 minute minimum.
    after = case_row(env, work["case_id"])
    assert after["lifecycle"] == "monitoring"
    assert after["version"] == before["version"] + 1
    assert after["next_check_at"] >= after["updated_at"] + timedelta(minutes=5)
    old, new = _old_new(env, work["case_id"], commitment_id)
    assert old["status"] == "superseded"
    assert (new["status"], new["supersedes_id"]) == ("active", old["commitment_id"])
    assert new["source_ref"] == f"wakeup-recheck:{commitment_id}"
    assert new["reason_code"] == "recheck_scheduled"
    assert new["due_at"] == after["next_check_at"]
    [result] = rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id)
    # The accepted contract asks the owner to confirm the result, so it is not completed.
    assert (result["outcome"], result["reason_code"]) == ("keep_monitoring", "completion_unmet")
    assert result["unmet"] == ["human_attestation"]
    assert result["source_coverage"] == "complete"
    assert result["next_commitment_id"] == new["commitment_id"]
    detail = (
        work["client"]
        .get(f"/v1/manager/cases/{work['case_id']}", headers={"Authorization": "Bearer owner"})
        .json()
    )
    assert detail["next_check_state"] == "scheduled"
    assert detail["next_check_commitment_id"] == str(new["commitment_id"])
    assert gateway.stages == stages, "a recheck must not call the model"

    replay = runner()
    assert replay["manager_wakeup_outcomes"] == []
    assert len(rows(env, "graph_runs", "capability='mgr01' AND status<>'completed'")) == 0


def _old_new(env, case_id: str, commitment_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    found = {
        str(row["commitment_id"]): row
        for row in rows(env, "agent_wakeup_commitments", "subject_id=%s", case_id)
    }
    old = found.pop(commitment_id)
    [new] = found.values()
    return old, new


def test_a_lost_acceptor_hands_the_case_over_without_reading_the_source(
    env, recheck_worker, monkeypatch
):
    runner, gateway, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    stages = list(gateway.stages)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND user_id=%s",
        (env["access"].tenant_id, env["access"].actor_id),
    )
    wait_until_due(work["due"])

    report = runner()

    commitment_id = str(work["commitment"]["commitment_id"])
    assert [row[1:] for row in report["manager_wakeup_outcomes"]] == [
        [commitment_id, "owner_access_lost"]
    ]
    assert case_row(env, work["case_id"])["lifecycle"] == "needs_takeover"
    [claim] = rows(env, "agent_wakeup_claims", "commitment_id=%s", commitment_id)
    assert (claim["status"], claim["error_code"], claim["run_id"]) == (
        "attention",
        "owner_access_lost",
        None,
    )
    [commitment] = rows(env, "agent_wakeup_commitments", "subject_id=%s", work["case_id"])
    assert commitment["status"] == "cancelled"
    [result] = rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id)
    assert (result["outcome"], result["reason_code"]) == ("needs_takeover", "owner_access_lost")
    assert result["source_coverage"] is None, "the source was never read"
    assert (
        rows(env, "graph_runs", "runtime_identity->'authority_context'->>'manager_stage'='recheck'")
        == []
    )
    assert gateway.stages == stages


def test_a_met_contract_without_owner_confirmation_resolves_the_case(
    env, recheck_worker, monkeypatch
):
    """Seam: every accepted contract today requires owner confirmation (K11 guard), so this
    test removes only that requirement to reach the resolve branch through the real tick."""
    original = PostgresManagerRecheckTargets.completion_contract

    def without_attestation(self, *args, **kwargs):
        return replace(original(self, *args, **kwargs), human_attestation_required=False)

    monkeypatch.setattr(PostgresManagerRecheckTargets, "completion_contract", without_attestation)
    runner, gateway, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    stages = list(gateway.stages)
    wait_until_due(work["due"])

    report = runner()

    assert report["manager_wakeup_errors"] == [], report
    commitment_id = str(work["commitment"]["commitment_id"])
    case = case_row(env, work["case_id"])
    assert case["lifecycle"] == "resolved" and case["resolved_at"] is not None
    [commitment] = rows(env, "agent_wakeup_commitments", "subject_id=%s", work["case_id"])
    assert commitment["status"] == "consumed"
    [result] = rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id)
    assert (result["outcome"], result["reason_code"]) == ("resolve", "completion_met")
    [claim] = rows(env, "agent_wakeup_claims", "commitment_id=%s", commitment_id)
    assert claim["status"] == "done"
    assert gateway.stages == stages
