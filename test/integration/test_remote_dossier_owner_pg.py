"""Actual Case producer, parent, job lease, remote receipt and user-visible draft."""

from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID, uuid4, uuid5

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.composition.dossier_execution import build_dossier_execution
from src.infrastructure.persistence.tenant_scope import GucTenantScope

import test.integration.test_dossier_transition_currency_pg as producer
from test.integration.test_dossier_transition_currency_pg import env as env

pytestmark = pytest.mark.integration
ACTOR = "e6b20000-0000-0000-0000-000000000001"


@pytest.fixture(autouse=True)
def canonical_parent_actor(monkeypatch):
    monkeypatch.setattr(producer, "_OWNER", ACTOR)
    original = producer.make_run_context

    def context(**kwargs):
        ctx = original(**kwargs)
        return replace(
            ctx,
            identity=replace(
                ctx.identity, actor_id=ACTOR, actor_role="owner", auth_type="on_behalf_of"
            ),
        )

    monkeypatch.setattr(producer, "make_run_context", context)


@pytest.fixture
def bound(env):
    case = producer._open_case(env, "remote-dossier", fields=[])
    job = producer._enqueue_job(env, case, link=True)
    objects = {}
    storage = SimpleNamespace(
        put=lambda key, data, **kw: objects.__setitem__(key, data), get=lambda key: objects[key]
    )
    bundle = build_dossier_execution(
        connect=env.factory,
        scope=GucTenantScope(env.identity.tenant_id, ACTOR, "owner"),
        storage=storage,
        client_for=lambda *_: pytest.fail("Native is not used by the PG transaction test"),
        signing_key=b"p6b2-synthetic-execution-signing-key",
        clock=env.clock,
        flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"}),
    )
    return bundle, job, case, objects


def admitted(bound):
    bundle, job, _, _ = bound
    identity = ProductIdentity(job.scope.tenant_id, ACTOR, "owner")
    record = bundle.owner.source.freeze(identity, job.job_id)
    bundle.service.ledger.admit(record, "dossier:" + job.job_id)
    authority = bundle.service.authority
    op = authority.issue(record, "start", {"input": bundle.owner.source.payload(record)})
    bundle.service.ledger.begin_send(op.operation_id)
    native = str(uuid4())
    authority.consume(
        op.token,
        action="start",
        thread_id=record.thread_id,
        graph="dossier",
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
        "structured_response": {
            "field_evidence_map": [{"field": "revenue", "evidence_ref": "safe-fact:a"}],
            "citations": ["https://x/1"],
            "unresolved_conflicts": [],
        },
    }
    key = str(uuid5(UUID(record.run_id), f"result:{record.run_version}:{native}"))
    return identity, record, result, key


def test_real_job_is_claimed_without_a_fabricated_graph_run_and_local_worker_cannot_take_it(
    bound, env
):
    bundle, job, _, _ = bound
    identity, record, _, _ = admitted(bound)
    assert record.run_id == job.job_id and record.context_run_id != record.run_id
    assert bundle.owner.source.freeze(identity, job.job_id) == record
    assert job.store.claim_next(worker_id="legacy-worker", scope=job.scope) is None
    assert (
        env.admin.execute(
            "SELECT count(*) n FROM graph_runs WHERE run_id=%s", (job.job_id,)
        ).fetchone()["n"]
        == 0
    )


def test_result_commits_job_receipt_and_reaches_real_case_once(bound, env):
    bundle, job, case, objects = bound
    identity, record, result, key = admitted(bound)
    ref = bundle.owner.apply(record, result, key)
    assert bundle.owner.receipt(record, key) == ref
    assert bundle.owner.apply(record, result, key) == ref
    assert job.store.load(job_id=job.job_id, scope=job.scope)["status"] == "completed"
    assert env.case(case)["state"] == "draft_ready"
    assert len(objects) == 1
    assert bundle.owner.completed(identity, job.job_id)["result_ref"] == ref


@pytest.mark.security
def test_current_membership_revocation_blocks_remote_job_completion(bound, env):
    bundle, _, _, objects = bound
    _, record, result, key = admitted(bound)
    env.admin.execute("UPDATE tenant_memberships SET status='inactive' WHERE user_id=%s", (ACTOR,))
    with pytest.raises(PermissionDenied):
        bundle.owner.apply(record, result, key)
    assert not objects


def test_global_directory_routes_real_job_and_rejects_another_actor(bound, env):
    from src.infrastructure.composition.remote_execution_runtime import (
        RemoteExecutionDependencies,
        build_remote_execution_runtime,
    )

    bundle, job, case, _ = bound
    runtime = build_remote_execution_runtime(
        dependencies=RemoteExecutionDependencies(
            connect=env.factory,
            tenant_ids=lambda: (env.identity.tenant_id,),
            client_for=lambda *_: None,
            signing_key=b"p6b2-synthetic-execution-signing-key",
            service_secret="synthetic-service-secret-32-bytes",
            identity=lambda _: env.identity,
            storage=bundle.owner.storage,
            business_clock=env.clock,
        ),
        flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"}),
    )
    selected = runtime.binding(env.identity.tenant_id, ACTOR, job.job_id)
    assert selected.owner is not None
    assert runtime.registry().service(env.identity, job.job_id) is selected.service
    with pytest.raises(PermissionDenied):
        runtime.binding(env.identity.tenant_id, str(uuid4()), job.job_id)


def test_actual_stop_then_native_result_has_no_draft(bound, env):
    bundle, job, case, objects = bound
    identity, record, result, key = admitted(bound)
    bundle.owner.source.stop(record, identity)
    assert bundle.owner.apply(record, result, key)
    assert job.store.load(job_id=job.job_id, scope=job.scope)["status"] == "cancelled"
    assert not objects and env.case(case)["state"] == "dossier_researching"


def test_dossier_failure_with_pending_node_is_failed_without_draft(bound):
    bundle, job, _, objects = bound
    identity, record, result, key = admitted(bound)
    result.update(native_status="error", next=["model"])
    bundle.owner.apply(record, result, key)
    assert bundle.owner.completed(identity, job.job_id)["business_status"] == "failed"
    assert not objects


def test_job_completion_and_remote_receipt_rollback_together(bound, env, monkeypatch):
    bundle, job, case, _ = bound
    _, record, result, key = admitted(bound)
    original = bundle.owner.jobs.complete

    def interrupted(**kwargs):
        original(**kwargs)
        raise RuntimeError("synthetic lost result transaction")

    monkeypatch.setattr(
        type(bundle.owner.jobs), "complete", lambda _self, **kwargs: interrupted(**kwargs)
    )
    with pytest.raises(RuntimeError):
        bundle.owner.apply(record, result, key)
    assert job.store.load(job_id=job.job_id, scope=job.scope)["status"] == "running"
    assert env.case(case)["state"] == "dossier_researching"
    assert env.admin.execute("SELECT count(*) n FROM deep_agent_results").fetchone()["n"] == 0
    monkeypatch.undo()
    assert bundle.owner.apply(record, result, key)
    assert job.store.load(job_id=job.job_id, scope=job.scope)["status"] == "completed"


@pytest.mark.security
def test_service_can_read_only_settlement_metadata_for_a_human_owned_job(bound, env):
    from src.infrastructure.agent_execution.service_scope import ServiceExecutionScope

    bundle, job, _, _ = bound
    _, record, result, key = admitted(bound)
    bundle.owner.apply(record, result, key)
    principal = str(uuid4())
    env.admin.execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,active,change_reason_ref) VALUES (%s,%s,'privacy-eval',0,true,"
        "'audit://p6b2/privacy-provision')",
        (job.scope.tenant_id, principal),
    )
    with env.factory() as conn, conn.transaction():
        ServiceExecutionScope(env.factory, job.scope.tenant_id, principal).apply(conn)
        assert (
            conn.execute(
                "SELECT app.remote_execution_is_settled(%s,%s)",
                (job.scope.tenant_id, job.job_id),
            ).fetchone()[0]
            is True
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM agent_remote_executions WHERE run_id=%s", (job.job_id,)
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT app.remote_execution_is_settled(%s,%s)",
                (str(uuid4()), job.job_id),
            ).fetchone()[0]
            is False
        )
    with env.factory() as conn, conn.transaction():
        GucTenantScope(job.scope.tenant_id, principal, "platform_service_account").apply(conn)
        assert (
            conn.execute(
                "SELECT app.remote_execution_is_settled(%s,%s)",
                (job.scope.tenant_id, job.job_id),
            ).fetchone()[0]
            is False
        )
