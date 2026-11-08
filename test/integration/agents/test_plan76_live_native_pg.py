"""Paid synthetic acceptance, explicitly gated; never enabled by the normal suite."""

import json
import os
import sqlite3
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import jwt
import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.infrastructure.agents.dossier_producer import PostgresResearchReadyCases
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

import test.integration.agents.test_plan76_global_native_pg as baseline
from test.integration.test_automation_to_graph_run_pg import (
    automation_runtime as automation_runtime,
)
from test.integration.test_dossier_entry_context_pg import open_web_case
from test.integration.test_dossier_transition_currency_pg import _AUTH, _OPPORTUNITY
from test.integration.test_remote_dossier_owner_pg import (
    ACTOR,
)
from test.integration.test_remote_dossier_owner_pg import (
    canonical_parent_actor as canonical_parent_actor,
)
from test.integration.test_remote_dossier_owner_pg import (
    env as env,
)
from test.support.plan76_p6c_artifacts import MODEL, bundle, resolver

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("STOREOS_P6C_LIVE") != "1",
        reason="requires explicit synthetic live qualification and user cost approval",
    ),
]
ROOT = Path(__file__).resolve().parents[3]
SCRATCH = ROOT / "tmp/plan76-p6c-live-20261104"


def worker():
    result = subprocess.run(
        ["uv", "run", "--frozen", "--no-sync", "python", "-m", "test.support.plan76_p6c_pass"],
        cwd=ROOT,
        env=os.environ.copy(),
        capture_output=True,
        encoding="utf-8",
        timeout=240,
    )
    with (SCRATCH / "worker-passes.log").open("a", encoding="utf-8") as stream:
        stream.write(result.stdout + result.stderr + f"\nEXIT={result.returncode}\n")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture(autouse=True)
def explicit_profile(monkeypatch):
    if os.environ.get("STOREOS_P6C_LIVE") == "1" and not os.environ.get("STOREOS_P6C_APPROVAL_REF"):
        pytest.fail("live model requests require their actual user approval reference")
    monkeypatch.setattr(baseline, "SCRATCH", SCRATCH)
    monkeypatch.setattr(baseline, "worker", worker)


def test_real_model_scheduled_source(automation_runtime, pg_admin, app_conn_factory):
    tenant = automation_runtime[0]
    pg_admin.execute(
        "UPDATE tenant_policies SET allowed_models=%s WHERE tenant_id=%s",
        (Jsonb([MODEL]), tenant),
    )
    pg_admin.execute(
        "UPDATE model_versions SET model_name=%s,version_bundle=%s WHERE tenant_id=%s",
        (MODEL, Jsonb(bundle()), tenant),
    )
    factory = PostgresAgentRunFactory(
        app_conn_factory,
        policy_provider=PostgresPolicyProvider(app_conn_factory, registry=StaticToolRegistry()),
        artifact_resolver=resolver(),
    )
    actual = (*automation_runtime[:4], factory, automation_runtime[5])
    baseline.test_actual_schedule_enters_global_dispatch_and_completes_once(
        actual, pg_admin, app_conn_factory
    )


@pytest.mark.parametrize("mode", ["normal", "stop_after_model"])
def test_real_model_dossier_reaches_actual_fact_preview(env, mode, monkeypatch):
    facts, citations = {}, {}
    enqueue = baseline.enqueue_actual_service_parent

    def case_with_known_value(current, _idem, **_kwargs):
        current.admin.execute(
            "UPDATE stores SET employee_count=NULL WHERE id=%s", (current.identity.store_id,)
        )
        current.admin.execute(
            "UPDATE grants_catalog SET max_employee_count=5,apply_end=%s WHERE id=%s",
            ((datetime.now(UTC) + timedelta(days=60)).strftime("%Y%m%d"), _OPPORTUNITY),
        )
        case_id = open_web_case(current)
        answer = current.client.post(
            f"/v1/grants/dossiers/{case_id}/answers",
            headers=_AUTH,
            json={
                "expected_version": current.case(case_id)["version"],
                "idempotency_key": "live-synthetic-value",
                "answers": [{"field": "employee_count", "value": 4}],
            },
        )
        assert answer.status_code == 200, answer.text
        selected = PostgresResearchReadyCases(current.factory, clock=current.clock)(
            current.identity.store_id, GucTenantScope(current.identity.tenant_id)
        )
        facts[case_id] = selected[0].facts
        citations[case_id] = selected[0].citation_refs
        assert citations[case_id] and all(
            value.startswith("https://") for value in citations[case_id]
        )
        assert (
            sum(fact.fact_ref.startswith("safe-fact:dossier-answer:") for fact in facts[case_id])
            == 1
        )
        return case_id

    monkeypatch.setattr(baseline.producer, "_open_case", case_with_known_value)
    monkeypatch.setattr(
        baseline,
        "enqueue_actual_service_parent",
        lambda current, case_id: enqueue(
            current,
            case_id,
            model_name=MODEL,
            version_bundle=bundle(),
            artifact_resolver=resolver(),
            facts=facts[case_id],
            citation_refs=citations[case_id],
        ),
    )
    baseline.test_real_dossier_global_native_result_reaches_the_existing_case(env, mode)
    if mode == "normal":
        result = json.loads((SCRATCH / "dossier-normal-result.json").read_text("utf-8"))
        previews = result["visible"]["data"]["artifacts"][0]["field_previews"]
        assert any(
            row["field"] == "employee_count"
            and row["value"] == "4"
            and row["status"] == "available"
            for row in previews
        ), previews


@pytest.mark.skipif(
    os.environ.get("STOREOS_P6C_RECONCILE") != "1", reason="read existing live result only"
)
def test_existing_live_result_matches_pg_and_api_without_another_model_request():
    result = json.loads((SCRATCH / "dossier-normal-result.json").read_text("utf-8"))
    with sqlite3.connect(SCRATCH / "live-model-attempts.sqlite") as journal:
        before = journal.execute("SELECT count(*) FROM attempts").fetchone()[0]
    with psycopg.connect(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        row_factory=dict_row,
    ) as conn:
        row = conn.execute(
            "SELECT * FROM deep_agent_jobs WHERE job_id=%s", (result["run_id"],)
        ).fetchone()
        receipt = conn.execute(
            "SELECT * FROM agent_remote_executions WHERE run_id=%s", (result["run_id"],)
        ).fetchone()
        assert row["status"] == "completed" and str(receipt["result_ref"]) == result["result_ref"]
    token = jwt.encode(
        {
            "sub": ACTOR,
            "tenant_id": "11111111-1111-1111-1111-111111111111",
            "role": "owner",
            "exp": int(datetime.now(UTC).timestamp()) + 300,
        },
        "p6b2-synthetic-jwt-signing-key-at-least-32-bytes",
        algorithm="HS256",
    )
    with httpx.Client(base_url="http://127.0.0.1:20390", trust_env=False, timeout=60) as client:
        response = client.get(
            "/v1/grants/dossiers/" + result["case_id"], headers={"authorization": "Bearer " + token}
        )
        assert response.status_code == 200, response.text
    visible = response.json()
    previews = visible["data"]["artifacts"][0]["field_previews"]
    assert visible["data"]["state"] == "draft_ready"
    assert any(
        item["field"] == "employee_count" and item["value"] == "4" and item["status"] == "available"
        for item in previews
    )
    worker()
    with sqlite3.connect(SCRATCH / "live-model-attempts.sqlite") as journal:
        after = journal.execute("SELECT count(*) FROM attempts").fetchone()[0]
    assert before == after
    (SCRATCH / "normal-reconciliation.json").write_text(
        json.dumps(
            {
                "source_run_id": result["run_id"],
                "native_run_id": result["native_run_id"],
                "pg_status": row["status"],
                "result_ref": result["result_ref"],
                "visible": visible,
                "provider_requests_before": before,
                "provider_requests_after": after,
                "boundary": (
                    "DTO preview value is a string. Reconciled original result; "
                    "no model re-execution."
                ),
            },
            ensure_ascii=False,
            indent=2,
        ),
        "utf-8",
    )
