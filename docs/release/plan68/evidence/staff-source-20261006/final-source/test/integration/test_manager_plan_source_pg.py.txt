"""Real frozen rows/current source -> exact restart preview, without actual mgr admission."""

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation, SerializationFailure
from psycopg.types.json import Jsonb
from src.application.run_context import RunContextResolver
from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_next_action import NextActionKind
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_plan_preparation import PostgresManagerPlanPreparer
from src.infrastructure.persistence.manager_plan_source import PostgresManagerPlanSource
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer

from test.integration.test_manager_interpretation_checkpoint_pg import checkpoint as checkpoint
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_work_evidence_pg import seed_margin, setup_work

pytestmark = pytest.mark.integration


@pytest.fixture
def plan_source(checkpoint):
    store_env, source, old, *rest = checkpoint
    store_env["admin"].execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_r"
        "uns_per_day,allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%"
        "s)",
        (
            source.scope.tenant_id,
            Jsonb([old.identity.model_name]),
            Jsonb(["manager_margin_evidence", "manager_margin_compute"]),
        ),
    )
    parent = replace(old, identity=replace(old.identity, run_id=str(uuid4())))
    policies = PostgresPolicyProvider(store_env["app"])
    parent = replace(parent, policy=policies.snapshot_for(parent.identity, capability="mgr01"))
    store_env["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,capability,status,run_versio"
        "n,lease_owner,lease_expires_at,runtime_identity,policy_snapshot,snap"
        "shot_schema_version) VALUES (%s,%s,'mgr01','running',1,%s,now()+inte"
        "rval '1 minute',%s,%s,4)",
        (
            parent.identity.run_id,
            source.scope.tenant_id,
            parent.lease_owner,
            Jsonb(asdict(parent.identity)),
            Jsonb(asdict(parent.policy)),
        ),
    )
    env, source, parent, work, _ = setup_work(
        (store_env, source, parent, *rest), kind=ManagerIntentKind.TASK
    )
    seed_margin(env)
    evidence = work.prepare(source, parent, env["access"], item_index=0)
    preparer = PostgresManagerPlanPreparer(work)
    prepared = preparer.prepare(evidence, source, parent, env["access"])
    seen = []
    producer = PostgresManagerRunProducer(
        work._interpretations._inputs, SimpleNamespace(create=lambda **kw: seen.append(kw))
    )
    producer.create_plan(
        prepared, evidence, source, parent, env["access"], work=work, salt_version="synthetic-v1"
    )
    plan = replace(
        parent,
        identity=replace(
            parent.identity,
            run_id=str(uuid4()),
            store_id=evidence.scope.store_id,
            session_id=source.conversation_id,
            authority_context=seen[0]["authority_context"],
        ),
        lease_owner="plan-worker",
    )
    plan = replace(plan, policy=policies.snapshot_for(plan.identity, capability="mgr01"))
    env["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,r"
        "un_version,lease_owner,lease_expires_at,runtime_identity,policy_snap"
        "shot,snapshot_schema_version) VALUES (%s,%s,%s,'mgr01','running',1,%"
        "s,now()+interval '1 minute',%s,%s,4)",
        (
            plan.identity.run_id,
            source.scope.tenant_id,
            evidence.scope.store_id,
            plan.lease_owner,
            Jsonb(asdict(plan.identity)),
            Jsonb(asdict(plan.policy)),
        ),
    )
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason='complet"
        "ed',lease_owner=NULL,lease_expires_at=NULL,run_version=2 WHERE run_i"
        "d=%s",
        (parent.identity.run_id,),
    )
    loader = PostgresManagerPlanSource(
        preparer, producer, RunContextResolver(run_store=PostgresRunStateStore(env["app"]))
    )
    return env, source, prepared, plan, loader


def test_restart_restores_actual_frozen_source_and_same_private_preview(plan_source):
    env, source, prepared, plan, loader = plan_source
    restored = loader.restore(plan, env["access"])
    assert restored == prepared
    assert restored.preview_hash == plan.identity.authority_context["manager_draft_preview_hash"]
    assert restored.input.digest == plan.identity.authority_context["manager_input_sha256"]


def test_actual_plan_consumer_commits_once_and_restarts_without_model_repeat(plan_source):
    from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence
    from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults
    from src.infrastructure.runtime.manager_plan_consumer import ManagerPlanConsumer

    from test.unit.agents.test_manager_intelligence import Gateway
    from test.unit.agents.test_manager_intelligence import plan as output

    env, source, prepared, context, loader = plan_source
    gateway = Gateway(
        [
            output(
                action_kind="compute",
                basis_refs=[prepared.input.basis[-1].evidence_ref],
                tool_name="manager_margin_compute",
                confidence_basis="observed",
            )
        ]
    )
    results = PostgresManagerPlanResults(loader)

    def intelligence(ctx, current, access):
        def validate(value, stage):
            assert stage == "plan"
            return loader.validate_input(ctx, access, value)

        return GatewayManagerIntelligence(ctx, gateway, source_validator=validate)

    consumer = ManagerPlanConsumer(
        source=loader,
        results=results,
        access_for=lambda ctx: env["access"],
        intelligence_for=intelligence,
    )
    claimed = SimpleNamespace(
        run_id=context.identity.run_id,
        lease_owner=context.lease_owner,
        run_version=context.run_version,
    )
    scope = SimpleNamespace(tenant_id=context.identity.tenant_id)
    first = consumer(context, claimed, scope)
    assert consumer(context, claimed, scope) == first
    assert len(gateway.calls) == 1
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_plan_results").fetchone()["n"]
        == 1
    )
    for table in ("agent_action_decisions", "agent_intent_drafts", "outbox"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


@pytest.mark.security
def test_revocation_during_plan_model_call_never_commits_a_candidate(plan_source):
    from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence
    from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults
    from src.infrastructure.runtime.manager_plan_consumer import ManagerPlanConsumer

    from test.unit.agents.test_manager_intelligence import Gateway
    from test.unit.agents.test_manager_intelligence import plan as output

    env, source, prepared, context, loader = plan_source

    class Provider(Gateway):
        def complete(self, request, policy, budget):
            value = super().complete(request, policy, budget)
            env["admin"].execute(
                "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
                (source.owner_actor_id,),
            )
            return value

    provider = Provider([output(basis_refs=[prepared.input.basis[-1].evidence_ref])])
    consumer = ManagerPlanConsumer(
        source=loader,
        results=PostgresManagerPlanResults(loader),
        access_for=lambda ctx: env["access"],
        intelligence_for=lambda ctx, value, access: GatewayManagerIntelligence(
            ctx, provider, source_validator=lambda v, s: loader.validate_input(ctx, access, v)
        ),
    )
    claimed = SimpleNamespace(
        run_id=context.identity.run_id,
        lease_owner=context.lease_owner,
        run_version=context.run_version,
    )
    with pytest.raises(PermissionDenied):
        consumer(context, claimed, SimpleNamespace(tenant_id=context.identity.tenant_id))
    assert len(provider.calls) == 1
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_plan_results").fetchone()["n"]
        == 0
    )


@pytest.mark.security
@pytest.mark.parametrize(
    "change", ["source", "membership", "lease", "version", "stop", "parent_failure"]
)
def test_changed_current_state_cannot_restore_frozen_plan(plan_source, change):
    env, source, _, plan, loader = plan_source
    if change == "source":
        env["admin"].execute("UPDATE menu_costs SET unit_cost_krw=5000,created_at=now()")
    elif change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (source.owner_actor_id,),
        )
    elif change == "parent_failure":
        env["admin"].execute(
            "UPDATE graph_runs SET termination_reason='failed' WHERE run_id=%s",
            (plan.identity.authority_context["manager_interpretation_run_id"],),
        )
    else:
        query = {
            "lease": "UPDATE graph_runs SET lease_expires_at=now()-interval '1 se"
            "cond' WHERE run_id=%s",
            "version": "UPDATE graph_runs SET run_version=run_version+1 WHERE run_id=%s",
            "stop": "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='u"
            "ser_request',stop_requested_by='synthetic-owner',stop_requested_run_"
            "version=run_version WHERE run_id=%s",
        }[change]
        env["admin"].execute(query, (plan.identity.run_id,))
    with pytest.raises((PermissionDenied, ManagerContractConflict, InvalidValue)):
        loader.restore(plan, env["access"])


def _raw_candidate(prepared):
    return dict(
        action_kind="propose_action",
        basis_refs=[prepared.input.basis[-1].evidence_ref],
        tool_name=None,
        arguments={},
        expected_result_ref="result:margin_assessment",
        reason_code="review_needed",
        confidence_basis="observed",
        missing_inputs=[],
        wait_condition=None,
        next_check_at=None,
    )


def _insert_raw_candidate(env, prepared, context, loader, payload, **changes):
    values = dict(
        tenant_id=env["access"].tenant_id,
        run_id=context.identity.run_id,
        conversation_id=prepared.input.conversation_id,
        message_id=prepared.input.message_id,
        owner_actor_id=env["access"].actor_id,
        claim_generation=prepared.input.claim_generation,
        input_sha256=prepared.input.digest,
        preview_hash=prepared.preview_hash,
        producer_run_version=context.run_version,
        payload=Jsonb(payload),
        expires_at=prepared.input.expires_at,
    )
    values.update(changes)
    with loader._preparer._work._interpretations._processing._session(env["access"]) as cur:
        cur.execute(
            "INSERT INTO agent_manager_plan_results("
            + ",".join(values)
            + ") VALUES ("
            + ",".join(["%s"] * len(values))
            + ")",
            tuple(values.values()),
        )


@pytest.mark.security
@pytest.mark.parametrize(
    "change",
    [
        "missing_tool",
        "extra_key",
        "missing_inputs_type",
        "missing_inputs_value",
        "duplicate_inputs",
        "wait_missing",
        "wait_extra",
        "wait_value",
        "recheck_missing",
        "recheck_naive",
        "recheck_past",
        "recheck_extra",
        "invented_basis",
        "duplicate_basis",
        "wrong_tool",
        "wrong_risk",
        "preview",
        "stale_claim",
    ],
)
def test_raw_app_insert_rejects_malformed_or_rebound_candidate(plan_source, change):
    env, _, prepared, context, loader = plan_source
    payload = _raw_candidate(prepared)
    changes = {}
    if change == "missing_tool":
        payload.pop("tool_name")
    elif change == "extra_key":
        payload["private_text"] = "must not persist"
    elif change == "missing_inputs_type":
        payload["missing_inputs"] = None
    elif change == "missing_inputs_value":
        payload["missing_inputs"] = ["input:invented"]
    elif change == "duplicate_inputs":
        payload["missing_inputs"] = ["input:date", "input:date"]
    elif change.startswith("wait"):
        payload.update(action_kind="wait" if change != "wait_extra" else "propose_action")
        payload["wait_condition"] = {
            "wait_missing": None,
            "wait_extra": "human_reply",
            "wait_value": "forever",
        }[change]
    elif change.startswith("recheck"):
        payload["action_kind"] = "recheck" if change != "recheck_extra" else "propose_action"
        payload["next_check_at"] = {
            "recheck_missing": None,
            "recheck_naive": "2026-10-04T12:00:00",
            "recheck_past": (prepared.input.now - timedelta(seconds=1)).isoformat(),
            "recheck_extra": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
        }[change]
    elif change == "invented_basis":
        payload["basis_refs"] = ["manager-work-evidence:" + str(uuid4())]
    elif change == "duplicate_basis":
        payload["basis_refs"] *= 2
    elif change in {"wrong_tool", "wrong_risk"}:
        payload.update(action_kind="read", tool_name="manager_margin_compute")
        if change == "wrong_tool":
            payload["tool_name"] = "manager_grant_context"
    elif change == "preview":
        changes["preview_hash"] = "0" * 64
    elif change == "stale_claim":
        changes["claim_generation"] = prepared.input.claim_generation + 1
    with pytest.raises((ForeignKeyViolation, SerializationFailure)):
        _insert_raw_candidate(env, prepared, context, loader, payload, **changes)
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_plan_results").fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("kind", ["wait", "recheck", "request_missing_input"])
def test_bounded_non_tool_candidates_round_trip(plan_source, kind):
    from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults

    env, _, prepared, context, loader = plan_source
    candidate = ManagerNextActionCandidate(
        action_kind=NextActionKind(kind),
        basis_refs=(prepared.input.basis[-1].evidence_ref,),
        tool_name=None,
        arguments={},
        expected_result_ref="result:margin_assessment",
        reason_code="review_needed",
        confidence_basis="partial",
        missing_inputs=("input:cost_coverage",) if kind == "request_missing_input" else (),
        wait_condition="human_reply" if kind == "wait" else None,
        next_check_at=prepared.input.now + timedelta(minutes=5) if kind == "recheck" else None,
    )
    results = PostgresManagerPlanResults(loader)
    assert results.save(prepared, candidate, context, env["access"]) == candidate
    assert results.get(prepared, context, env["access"]) == candidate


def test_new_consumer_after_run_reclaim_reuses_saved_candidate(plan_source):
    from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence
    from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults
    from src.infrastructure.runtime.manager_plan_consumer import ManagerPlanConsumer

    from test.unit.agents.test_manager_intelligence import Gateway
    from test.unit.agents.test_manager_intelligence import plan as output

    env, _, prepared, context, loader = plan_source
    gateway = Gateway([output(basis_refs=[prepared.input.basis[-1].evidence_ref])])

    def consumer(source):
        return ManagerPlanConsumer(
            source=source,
            results=PostgresManagerPlanResults(source),
            access_for=lambda ctx: env["access"],
            intelligence_for=lambda ctx, value, access: GatewayManagerIntelligence(
                ctx, gateway, source_validator=lambda v, s: source.validate_input(ctx, access, v)
            ),
        )

    scope = SimpleNamespace(tenant_id=context.identity.tenant_id)
    claimed = SimpleNamespace(
        run_id=context.identity.run_id,
        lease_owner=context.lease_owner,
        run_version=context.run_version,
    )
    first = consumer(loader)(context, claimed, scope)
    env["admin"].execute(
        "UPDATE graph_runs SET run_version=run_version+1,lease_owner='new-worker' WHERE run_id=%s",
        (context.identity.run_id,),
    )
    reclaimed = replace(context, run_version=context.run_version + 1, lease_owner="new-worker")
    new_source = PostgresManagerPlanSource(
        loader._preparer,
        loader._producer,
        RunContextResolver(run_store=PostgresRunStateStore(env["app"])),
    )
    new_claim = SimpleNamespace(
        run_id=reclaimed.identity.run_id,
        lease_owner=reclaimed.lease_owner,
        run_version=reclaimed.run_version,
    )
    assert consumer(new_source)(reclaimed, new_claim, scope) == first
    assert len(gateway.calls) == 1
    assert (
        env["admin"]
        .execute("SELECT producer_run_version FROM agent_manager_plan_results")
        .fetchone()["producer_run_version"]
        == context.run_version
    )
