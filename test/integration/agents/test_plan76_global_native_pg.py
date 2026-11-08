"""Real scheduler/Case producers -> global CLI -> Native -> real PG/user result."""

import json
import os
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
import pytest
from src.application.automations.create_automation_run import AutomationEventWorker
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.automation_scheduler import AutomationScheduler, ScheduledAutomation
from src.infrastructure.runtime.automation_worker import PostgresPlatformServicePrincipalResolver

import test.integration.test_dossier_transition_currency_pg as producer
from test.integration.test_automation_to_graph_run_pg import (
    automation_runtime as automation_runtime,
)
from test.integration.test_remote_dossier_owner_pg import (
    canonical_parent_actor as canonical_parent_actor,
)
from test.integration.test_remote_dossier_owner_pg import env as env

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("STOREOS_P6B2_EVAL") != "1",
        reason="requires isolated P6-B2 PG/Native/Seoul servers",
    ),
]
ROOT = Path(__file__).resolve().parents[3]
SCRATCH = ROOT / "tmp/plan76-p6b2-assembly-20261104"


def worker():
    settings = os.environ.copy()
    settings.update(
        STOREOS_P6B2_EVAL="1", STOREOS_P6B2_SCRATCH=str(SCRATCH), PYTHONUTF8="1", UV_NO_SYNC="true"
    )
    result = subprocess.run(
        ["uv", "run", "--frozen", "--no-sync", "python", "-m", "test.support.plan76_p6b2_pass"],
        cwd=ROOT,
        env=settings,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=240,
    )
    with (SCRATCH / "worker-passes.log").open("a", encoding="utf-8") as file:
        file.write(result.stdout + result.stderr + f"\nEXIT={result.returncode}\n")
    assert result.returncode == 0, result.stdout + result.stderr


def test_actual_schedule_enters_global_dispatch_and_completes_once(
    automation_runtime, pg_admin, app_conn_factory
):
    tenant, store, _, service, factory, principal = automation_runtime
    schedule = service.create(
        ProductIdentity(tenant, "automation-owner", "owner", store),
        capability="mon03",
        trigger_kind="schedule",
        cron_expr="* * * * *",
        event_name=None,
        max_action_risk_tier="R3",
        store_id=store,
    )
    handler = AutomationEventWorker(
        resolve_principal=PostgresPlatformServicePrincipalResolver(app_conn_factory),
        gateway=factory,
        salt_version="routing-v1",
        max_event_age=timedelta(minutes=5),
    )
    scheduled_at = datetime.now(UTC)
    scheduler = AutomationScheduler(
        tenant_ids=lambda: (tenant,),
        scope_for=GucTenantScope,
        schedules_for=lambda *_: (ScheduledAutomation(schedule["id"], "* * * * *", store),),
        handle=handler.handle,
        now=lambda: scheduled_at,
    )
    first = scheduler.run_once()
    assert first["fired"] == 1 and not first["errors"]
    run = str(
        pg_admin.execute(
            "SELECT run_id FROM graph_runs WHERE "
            "runtime_identity->'authority_context'->>'automation_id'=%s",
            (schedule["id"],),
        ).fetchone()["run_id"]
    )
    assert scheduler.run_once()["fired"] == 1
    assert (
        pg_admin.execute("SELECT count(*) n FROM graph_runs WHERE run_id=%s", (run,)).fetchone()[
            "n"
        ]
        == 1
    )
    worker()
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        worker()
        row = pg_admin.execute("SELECT * FROM graph_runs WHERE run_id=%s", (run,)).fetchone()
        if row["status"] in {"completed", "failed", "cancelled", "timed_out"}:
            break
        time.sleep(1)
    assert row["status"] == "completed"
    assert row["runtime_identity"]["actor_id"] == principal.principal_id
    assert row["lease_owner"] is None
    receipt = pg_admin.execute(
        "SELECT * FROM agent_remote_executions WHERE run_id=%s", (run,)
    ).fetchone()
    assert receipt["result_ref"] is not None
    worker()
    assert (
        pg_admin.execute(
            "SELECT count(*) n FROM agent_remote_operations "
            "WHERE run_id=%s AND value->>'action'='start'",
            (run,),
        ).fetchone()["n"]
        == 1
    )
    (SCRATCH / "scheduled-result.json").write_text(
        json.dumps(
            {
                "run_id": run,
                "actor_id": principal.principal_id,
                "store_id": store,
                "status": row["status"],
                "run_version": row["run_version"],
                "result_ref": str(receipt["result_ref"]),
                "native_run_id": str(receipt["result_native_run_id"]),
                "source_kind": "actual AutomationScheduler",
            },
            indent=2,
        ),
        "utf-8",
    )


@pytest.mark.parametrize("mode", ["normal", "stop_after_model"])
def test_real_dossier_global_native_result_reaches_the_existing_case(env, mode):
    case = producer._open_case(env, "native-global-" + mode, fields=[])
    job = enqueue_actual_service_parent(env, case)
    path = SCRATCH / "modes.json"
    modes = json.loads(path.read_text("utf-8")) if path.exists() else {}
    modes[job.job_id] = mode
    path.write_text(json.dumps(modes), "utf-8")
    worker()
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        worker()
        row = env.admin.execute(
            "SELECT * FROM deep_agent_jobs WHERE job_id=%s", (job.job_id,)
        ).fetchone()
        receipt = env.admin.execute(
            "SELECT * FROM agent_remote_executions WHERE run_id=%s", (job.job_id,)
        ).fetchone()
        if receipt is not None and receipt["result_ref"] is not None:
            break
        time.sleep(1)
    expected = "completed" if mode == "normal" else "cancelled"
    assert row["status"] == expected
    assert receipt["job_id"] == row["job_id"] and receipt["graph_run_id"] is None
    assert row["lease_owner"] is None
    token = jwt.encode(
        {
            "sub": env.identity.actor_id,
            "tenant_id": env.identity.tenant_id,
            "role": "owner",
            "exp": int(datetime.now(UTC).timestamp()) + 900,
        },
        "p6b2-synthetic-jwt-signing-key-at-least-32-bytes",
        algorithm="HS256",
    )
    with httpx.Client(
        base_url="http://127.0.0.1:20390",
        headers={"authorization": "Bearer " + token},
        timeout=120,
        trust_env=False,
    ) as client:
        response = client.get("/v1/grants/dossiers/" + case)
        assert response.status_code == 200, response.text
        visible = response.json()
    assert env.case(case)["state"] == ("draft_ready" if mode == "normal" else "dossier_researching")
    worker()
    assert (
        env.admin.execute(
            "SELECT count(*) n FROM agent_remote_operations "
            "WHERE run_id=%s AND value->>'action'='start'",
            (job.job_id,),
        ).fetchone()["n"]
        == 1
    )
    assert env.admin.execute(
        "SELECT count(*) n FROM deep_agent_results WHERE job_id=%s", (job.job_id,)
    ).fetchone()["n"] == (1 if mode == "normal" else 0)
    (SCRATCH / ("dossier-" + mode + "-result.json")).write_text(
        json.dumps(
            {
                "run_id": job.job_id,
                "parent_run_id": str(row["parent_run_id"]),
                "status": row["status"],
                "case_id": case,
                "visible": visible,
                "native_run_id": str(receipt["result_native_run_id"]),
                "result_ref": str(receipt["result_ref"]),
            },
            ensure_ascii=False,
            indent=2,
        ),
        "utf-8",
    )


def enqueue_actual_service_parent(
    env,
    case_id,
    *,
    remote_parent=False,
    model_name="deepseek-chat",
    version_bundle=None,
    artifact_resolver=None,
    facts=None,
    citation_refs=(),
):
    from hashlib import sha256
    from types import SimpleNamespace

    from psycopg.types.json import Jsonb
    from src.application.automations.create_automation_run import AutomationTriggerEvent
    from src.application.run_context import RunContextResolver
    from src.domain.interfaces.ports import ContextFact
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
    from src.infrastructure.agents.dossier_producer import DossierResearchProducer
    from src.infrastructure.api.automation import PostgresAutomationService
    from src.infrastructure.kernel.policy_hook import StaticToolRegistry
    from src.infrastructure.kernel.run_queue import PostgresRunQueue
    from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    from test.integration.test_automation_to_graph_run_pg import _bundle

    tenant, store = env.identity.tenant_id, env.identity.store_id
    env.admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant, Jsonb([model_name]), '["draft_grant_match"]'),
    )
    env.admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,'mon03','known-v1',"
        "'known_good',100,%s,%s)",
        (tenant, Jsonb(version_bundle or _bundle()), model_name),
    )
    principal = str(uuid4())
    env.admin.execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,active,change_reason_ref) VALUES "
        "(%s,%s,'p6b2-worker',0,true,'audit://p6b2/provision')",
        (tenant, principal),
    )
    automation = PostgresAutomationService(env.factory).create(
        env.identity,
        capability="mon03",
        trigger_kind="event",
        cron_expr=None,
        event_name="p6b2.dossier",
        max_action_risk_tier="R3",
        store_id=store,
    )
    factory = PostgresAgentRunFactory(
        env.factory,
        policy_provider=PostgresPolicyProvider(env.factory, registry=StaticToolRegistry()),
        artifact_resolver=artifact_resolver,
    )
    worker = AutomationEventWorker(
        resolve_principal=PostgresPlatformServicePrincipalResolver(env.factory),
        gateway=factory,
        salt_version="routing-v1",
        max_event_age=timedelta(minutes=5),
    )
    now = datetime.now(UTC)
    parent = worker.handle(
        AutomationTriggerEvent(
            tenant,
            automation["id"],
            "event",
            "dossier:" + case_id,
            "p6b2.dossier",
            now,
            now,
            "case:dossier:" + case_id,
            "sha256:" + sha256(case_id.encode()).hexdigest(),
        )
    )
    scope = GucTenantScope(tenant, principal, "platform_service_account")
    queue = PostgresRunQueue(env.factory)
    bundle = record = service_identity = None
    if remote_parent:
        from src.infrastructure.agent_execution.service_scope import (
            ServiceExecutionScope,
            ServiceIdentity,
        )
        from src.infrastructure.api.feature_flags import Plan40FeatureFlags
        from src.infrastructure.composition.automation_execution import build_automation_execution

        service_identity = ServiceIdentity(tenant, principal)
        scope = ServiceExecutionScope(env.factory, tenant, principal)
        bundle = build_automation_execution(
            connect=env.factory,
            scope=scope,
            client_for=lambda *_: None,
            signing_key=b"p6b2-synthetic-execution-signing-key",
            flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"}),
        )
        record = bundle.owner.source.freeze(service_identity, parent.run_id)
        ctx = bundle.owner.context(record)
    else:
        claim = queue.claim_due(
            "p6b2-enqueue-parent", scope, include_run_ids=(parent.run_id,), limit=1
        )[0]
        ctx = RunContextResolver(run_store=env.run_store).resolve(
            parent.run_id, scope, lease_owner="p6b2-enqueue-parent", run_version=claim.run_version
        )
    jobs = PostgresDeepAgentJobStore(env.factory)
    producer_instance = DossierResearchProducer(
        ctx=ctx,
        scope=scope,
        store=jobs,
        link_job=PostgresDossierJobLink(env.factory, scope, env.clock),
    )
    ref = producer_instance.request(
        case_id=case_id,
        facts=facts
        or (ContextFact("safe-fact:a", "연매출 1억", "https://x/1", "internal", "trusted"),),
        citation_refs=citation_refs,
    )
    if not remote_parent:
        assert queue.release(
            parent.run_id, scope, worker_id="p6b2-enqueue-parent", run_version=claim.run_version
        )
    return SimpleNamespace(
        job_id=ref.removeprefix("deep-agent-job:"),
        parent_id=parent.run_id,
        parent_bundle=bundle,
        parent_record=record,
        identity=service_identity,
        scope=scope,
    )
