"""Private linked interpretation -> real work preparation -> controlled canonical requests."""

from dataclasses import asdict, replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.application.run_context import RunContextResolver
from src.application.use_cases.process_manager_message import ProcessManagerMessage
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_message_run_handoff import (
    PostgresManagerMessageRunHandoff,
)
from src.infrastructure.persistence.manager_plan_preparation import PostgresManagerPlanPreparer
from src.infrastructure.persistence.manager_work_evidence import PostgresManagerWorkEvidence
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_manager_interpretation_checkpoint_pg import checkpoint as checkpoint
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_work_evidence_pg import seed_margin

pytestmark = pytest.mark.integration


@pytest.fixture
def continuation(checkpoint, request):
    env, source, context, inputs, _, interpretations, originals = checkpoint
    policies = PostgresPolicyProvider(env["app"])
    env["admin"].execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (
            source.scope.tenant_id,
            Jsonb([context.identity.model_name]),
            Jsonb(["manager_margin_evidence", "manager_margin_compute"]),
        ),
    )
    context = replace(
        context,
        identity=replace(context.identity, run_id=str(uuid4()), session_id=source.conversation_id),
    )
    context = replace(context, policy=policies.snapshot_for(context.identity, capability="mgr01"))
    env["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,capability,status,run_version,lease_owner,"
        "lease_expires_at,runtime_identity,policy_snapshot,snapshot_schema_version) "
        "VALUES (%s,%s,'mgr01','running',1,%s,now()+interval '1 minute',%s,%s,4)",
        (
            context.identity.run_id,
            source.scope.tenant_id,
            context.lease_owner,
            Jsonb(asdict(context.identity)),
            Jsonb(asdict(context.policy)),
        ),
    )
    from datetime import date

    task = replace(
        originals[0],
        kind=ManagerIntentKind.TASK,
        target_refs=(source.targets[0].reference,),
        business_date=date(2026, 7, 14),
    )
    items = (task, replace(task, work_summary="두 번째 원가 검토"))
    if not getattr(request, "param", False):
        items += (originals[1],)
    interpretations.save(source, items, context, env["access"])
    env["admin"].execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), source.scope.tenant_id),
    )
    seed_margin(env)
    # Faithful frozen request metadata for this controlled interpretation run.
    with inputs._processing._session(env["access"]) as cur:
        cur.execute(
            "INSERT INTO agent_manager_message_run_requests(tenant_id,message_id,conversation_id,"
            "owner_actor_id,actor_role,processor_owner,claim_generation,store_id,input_sha256,"
            "prepared_at,expires_at,run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,NULL,%s,%s,%s,%s)",
            (
                source.scope.tenant_id,
                source.message_id,
                source.conversation_id,
                source.owner_actor_id,
                env["access"].role,
                "worker-one",
                source.claim_generation,
                source.digest,
                source.now,
                source.expires_at,
                context.identity.run_id,
            ),
        )
    work = PostgresManagerWorkEvidence(
        interpretations, PostgresManagerWorkSources(env["app"], expected_grant_sources=("bizinfo",))
    )
    preparer = PostgresManagerPlanPreparer(work)
    requests, saved = [], {}

    def allocate(**kwargs):
        requests.append(kwargs)
        key = kwargs["idempotency_key"]
        if key in saved:
            assert saved[key][0] == kwargs
            return SimpleNamespace(run_id=saved[key][1])
        run_id = str(uuid4())
        identity = replace(
            context.identity,
            run_id=run_id,
            store_id=kwargs["store_id"],
            idempotency_key=key,
            authority_context=kwargs["authority_context"],
        )
        policy = policies.snapshot_for(identity, capability="mgr01")
        env["admin"].execute(
            "INSERT INTO graph_runs(tenant_id,run_id,store_id,capability,status,run_version,"
            "runtime_identity,policy_snapshot,snapshot_schema_version) "
            "VALUES (%s,%s,%s,'mgr01','planning',0,%s,%s,4)",
            (
                source.scope.tenant_id,
                run_id,
                identity.store_id,
                Jsonb(asdict(identity)),
                Jsonb(asdict(policy)),
            ),
        )
        saved[key] = (kwargs, run_id)
        return SimpleNamespace(run_id=run_id)

    producer = PostgresManagerRunProducer(inputs, SimpleNamespace(create=allocate))

    def adapter():
        return PostgresManagerMessageRunHandoff(
            inputs,
            producer,
            references=RunContextResolver(run_store=PostgresRunStateStore(env["app"])),
            preparer=preparer,
        )

    return env, source, context, adapter, requests, saved, producer


def finish(env, context, reason="completed"):
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason=%s,lease_owner=NULL,"
        "lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
        (reason, context.identity.run_id),
    )


def step(env, adapter):
    return ProcessManagerMessage(
        env["processing"], env["processing"], adapter, lease_seconds=60, max_attempts=3
    ).execute(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        salt_version="synthetic-v1",
        now=datetime.now(UTC),
    )


def test_worker_waits_then_requests_each_task_and_keeps_unhandled_item_visible(continuation):
    env, source, context, adapter, requests, saved, _ = continuation
    assert step(env, adapter()).status == "interpretation_requested"
    assert requests == []
    finish(env, context)
    first = step(env, adapter())
    assert first.status == "items_pending" and first.pending_items == (2,)
    assert tuple(index for index, _ in first.planning_runs) == (0, 1)
    assert step(env, adapter()) == first
    assert len(saved) == 2 and len(requests) == 4
    assert requests[0] == requests[2] and requests[1] == requests[3]
    assert all(
        r["authority_context"]["manager_interpretation_run_id"] == context.identity.run_id
        for r in requests
    )
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_work_evidence").fetchone()["n"]
        == 2
    )
    assert (
        env["admin"].execute("SELECT status FROM agent_message_processing").fetchone()["status"]
        == "processing"
    )
    for table in ("agent_intent_drafts", "agent_action_decisions", "manager_cases", "outbox"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


@pytest.mark.parametrize("reason", ["failed", "policy_denied", "cancelled"])
def test_unsuccessful_linked_interpretation_never_allocates_item_plans(continuation, reason):
    env, _, context, adapter, requests, _, _ = continuation
    finish(env, context, reason)
    assert step(env, adapter()).status == "interpretation_failed"
    assert requests == []


@pytest.mark.security
@pytest.mark.parametrize("change", ["membership", "alias", "generation", "link"])
def test_stale_private_source_or_link_never_allocates_item_plans(continuation, change):
    env, _, context, adapter, requests, _, _ = continuation
    finish(env, context)
    if change == "membership":
        env["admin"].execute("UPDATE tenant_memberships SET status='revoked'")
    elif change == "alias":
        env["admin"].execute("UPDATE stores SET name='changed'")
    elif change == "link":
        env["admin"].execute("DELETE FROM agent_manager_message_run_requests")
    with pytest.raises(
        (PermissionDenied, InvalidValue, ManagerContractConflict, IllegalTransition)
    ):
        adapter().advance(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            generation=1 + (change == "generation"),
            salt_version="synthetic-v1",
        )
    assert requests == []


def test_completed_continuation_requires_explicit_dependencies(continuation):
    env, _, context, _, requests, _, producer = continuation
    finish(env, context)
    incomplete = PostgresManagerMessageRunHandoff(producer._inputs, producer)
    with pytest.raises(InvalidValue):
        incomplete.advance(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            generation=1,
            salt_version="synthetic-v1",
        )
    assert requests == []


def test_lost_first_plan_response_reuses_item_key_and_evidence_after_restart(continuation):
    env, _, context, adapter, requests, saved, producer = continuation
    finish(env, context)
    original = producer._runs.create
    lost = []

    def lose_once(**kwargs):
        result = original(**kwargs)
        if not lost:
            lost.append(result.run_id)
            raise ConnectionError("controlled loss after allocation")
        return result

    producer._runs.create = lose_once
    with pytest.raises(ConnectionError):
        step(env, adapter())
    recovered = step(env, adapter())
    assert recovered.planning_runs[0][1] == lost[0]
    assert recovered.pending_items == (2,) and len(saved) == 2
    assert requests[0] == requests[1]
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_work_evidence").fetchone()["n"]
        == 2
    )


@pytest.mark.security
def test_revocation_during_last_allocation_prevents_returning_a_successful_batch(continuation):
    env, _, context, adapter, requests, _, producer = continuation
    finish(env, context)
    original = producer._runs.create

    def revoke_last(**kwargs):
        result = original(**kwargs)
        if len(requests) == 2:
            env["admin"].execute("UPDATE tenant_memberships SET status='revoked'")
        return result

    producer._runs.create = revoke_last
    with pytest.raises(PermissionDenied):
        step(env, adapter())
    assert len(requests) == 2
    assert env["admin"].execute("SELECT count(*) n FROM agent_intent_drafts").fetchone()["n"] == 0


def test_actual_plan_factory_keeps_mgr01_admission_closed(continuation):
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    env, _, context, adapter, requests, _, producer = continuation
    finish(env, context)
    producer._runs = PostgresAgentRunFactory(
        env["app"], policy_provider=PostgresPolicyProvider(env["app"])
    )
    before = env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"]
    with pytest.raises(InvalidValue, match="not enabled"):
        step(env, adapter())
    assert requests == []
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == before
