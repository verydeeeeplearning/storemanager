"""Real async child sources must keep the canonical parent model-callable."""

from uuid import UUID, uuid4, uuid5

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.dispatch import ResultPending
from src.infrastructure.agent_execution.service_scope import ServiceExecutionScope, ServiceIdentity
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.composition.automation_execution import build_automation_execution
from src.infrastructure.composition.dossier_execution import build_dossier_execution
from src.infrastructure.composition.remote_execution_runtime import (
    RemoteExecutionDependencies,
    build_remote_execution_runtime,
)
from src.infrastructure.storage.local_file_storage import LocalFileStorage

import test.integration.test_dossier_transition_currency_pg as producer
from test.integration.agents.test_plan76_global_native_pg import enqueue_actual_service_parent
from test.integration.test_remote_dossier_owner_pg import (
    canonical_parent_actor as canonical_parent_actor,
)
from test.integration.test_remote_dossier_owner_pg import (
    env as env,
)

pytestmark = pytest.mark.integration


def runtime_for(env, tmp_path):
    return build_remote_execution_runtime(
        dependencies=RemoteExecutionDependencies(
            connect=env.factory,
            tenant_ids=lambda: (env.identity.tenant_id,),
            client_for=lambda *_: None,
            signing_key=b"p6b2-synthetic-execution-signing-key",
            service_secret="synthetic-service-secret-32-bytes",
            identity=lambda _: env.identity,
            storage=LocalFileStorage(tmp_path),
            business_clock=env.clock,
        ),
        flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"}),
    )


def test_parent_that_already_delegated_locally_is_not_readopted(env, tmp_path):
    case = producer._open_case(env, "local-parent", fields=[])
    job = enqueue_actual_service_parent(env, case)
    row = env.admin.execute(
        "SELECT runtime_identity FROM graph_runs WHERE run_id=%s", (job.parent_id,)
    ).fetchone()
    identity = ServiceIdentity(env.identity.tenant_id, row["runtime_identity"]["actor_id"])
    bundle = build_automation_execution(
        connect=env.factory,
        scope=ServiceExecutionScope(env.factory, identity.tenant_id, identity.actor_id),
        client_for=lambda *_: None,
        signing_key=b"p6b2-synthetic-execution-signing-key",
        flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"}),
    )
    with pytest.raises(PermissionDenied, match="already delegated"):
        bundle.owner.source.freeze(identity, job.parent_id)
    runtime = runtime_for(env, tmp_path)
    candidates = runtime.dispatch().queues()[0].pending(25)
    assert [item.run_id for item in candidates] == [job.job_id]


def admit_parent(job):
    bundle, record = job.parent_bundle, job.parent_record
    return admit_bundle(bundle, record)


def admit_bundle(bundle, record):
    bundle.service.ledger.admit(record, "automation:" + record.run_id)
    op = bundle.service.authority.issue(
        record, "start", {"input": bundle.owner.source.payload(record)}
    )
    bundle.service.ledger.begin_send(op.operation_id)
    native = str(uuid4())
    bundle.service.authority.consume(
        op.token,
        action="start",
        thread_id=record.thread_id,
        graph=record.graph,
        payload_hash=op.payload_hash,
        native_run_id=native,
    )
    bundle.service.ledger.observe(op.operation_id, native)
    result = {
        "run_id": record.run_id,
        "thread_id": record.thread_id,
        "native_run_id": native,
        "native_status": "success",
        "next": [],
        "tasks": [],
        "messages": [],
    }
    key = str(uuid5(UUID(record.run_id), f"result:{record.run_version}:{native}"))
    return record, result, key


def test_parent_receipt_waits_for_the_real_child_and_rejects_child_failure(env):
    case = producer._open_case(env, "remote-parent", fields=[])
    job = enqueue_actual_service_parent(env, case, remote_parent=True)
    record, result, key = admit_parent(job)
    with pytest.raises(ResultPending):
        job.parent_bundle.owner.apply(record, result, key)
    assert job.parent_bundle.owner.receipt(record, key) is None
    assert (
        env.admin.execute(
            "SELECT status FROM graph_runs WHERE run_id=%s", (job.parent_id,)
        ).fetchone()["status"]
        == "created"
    )
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore

    assert PostgresDeepAgentJobStore(env.factory).cancel(job_id=job.job_id, scope=job.scope)
    receipt = job.parent_bundle.owner.apply(record, result, key)
    assert job.parent_bundle.owner.receipt(record, key) == receipt
    assert (
        env.admin.execute(
            "SELECT status FROM graph_runs WHERE run_id=%s", (job.parent_id,)
        ).fetchone()["status"]
        == "failed"
    )
    assert env.case(case)["state"] == "dossier_researching"


def test_parent_completes_only_after_child_storage_and_case_projection_recover(
    env, tmp_path, monkeypatch
):
    case = producer._open_case(env, "recover-parent", fields=[])
    job = enqueue_actual_service_parent(env, case, remote_parent=True)
    record, result, key = admit_parent(job)
    child = build_dossier_execution(
        connect=env.factory,
        scope=job.scope,
        storage=LocalFileStorage(tmp_path),
        client_for=lambda *_: None,
        signing_key=b"p6b2-synthetic-execution-signing-key",
        clock=env.clock,
        flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"}),
    )
    child_record = child.owner.source.freeze(job.identity, job.job_id)
    child_record, child_result, child_key = admit_bundle(child, child_record)
    child_result["structured_response"] = {
        "field_evidence_map": [{"field": "revenue", "evidence_ref": "safe-fact:a"}],
        "citations": ["https://x/1"],
        "unresolved_conflicts": [],
    }
    monkeypatch.setattr(child.owner, "publish_case", lambda _: None)
    child.owner.apply(child_record, child_result, child_key)
    assert env.case(case)["state"] == "dossier_researching"
    with pytest.raises(ResultPending):
        job.parent_bundle.owner.apply(record, result, key)
    monkeypatch.undo()
    assert child.owner.completed(job.identity, job.job_id)["result_ref"]
    assert env.case(case)["state"] == "draft_ready"
    assert job.parent_bundle.owner.apply(record, result, key)
    assert (
        env.admin.execute(
            "SELECT status FROM graph_runs WHERE run_id=%s", (job.parent_id,)
        ).fetchone()["status"]
        == "completed"
    )


def test_stopped_parent_cancels_its_actual_pending_child_in_the_same_settlement(env):
    case = producer._open_case(env, "stop-parent", fields=[])
    job = enqueue_actual_service_parent(env, case, remote_parent=True)
    record, result, key = admit_parent(job)
    job.parent_bundle.owner.source.stop(record, job.identity)
    assert job.parent_bundle.owner.apply(record, result, key)
    assert (
        env.admin.execute(
            "SELECT status FROM graph_runs WHERE run_id=%s", (job.parent_id,)
        ).fetchone()["status"]
        == "cancelled"
    )
    assert (
        env.admin.execute(
            "SELECT status FROM deep_agent_jobs WHERE job_id=%s", (job.job_id,)
        ).fetchone()["status"]
        == "cancelled"
    )
    assert env.admin.execute("SELECT count(*) n FROM deep_agent_results").fetchone()["n"] == 0
    assert env.case(case)["state"] == "dossier_researching"
