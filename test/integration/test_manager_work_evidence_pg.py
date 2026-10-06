"""Real private classification and actual workload reads, not model-invented evidence."""

import json
from dataclasses import replace
from datetime import date
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation
from psycopg.types.json import Jsonb
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_work_evidence import (
    PostgresManagerWorkEvidence,
    _payload,
)
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_manager_interpretation_checkpoint_pg import checkpoint as checkpoint
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


def setup_work(
    checkpoint, *, business_date=date(2026, 7, 14), workload="margin", target=True, kind=None
):
    env, source, context, _, _, interpretations, original = checkpoint
    item = replace(
        original[0],
        workload=workload,
        business_date=business_date,
        target_refs=(source.targets[0].reference,) if target else (),
        **({"kind": kind} if kind else {}),
    )
    interpretations.save(source, (item,), context, env["access"])
    env["admin"].execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), source.scope.tenant_id),
    )
    adapter = PostgresManagerWorkEvidence(
        interpretations, PostgresManagerWorkSources(env["app"], expected_grant_sources=("bizinfo",))
    )
    return env, source, context, adapter, item


def seed_margin(env):
    tenant, store = env["access"].tenant_id, env["conversation"].store_ids[0]
    env["admin"].execute(
        "INSERT INTO "
        "menu_costs(id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price"
        "_krw,priced,basis_kind,source,source_ref,effective_from,created_at) VA"
        "LUES (%s,%s,%s,'m1','coffee',3000,10000,true,'recipe','user_input','re"
        "f','2026-07-14',now())",
        (str(uuid4()), tenant, store),
    )
    env["admin"].execute(
        "INSERT INTO "
        "sales(id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,sour"
        "ce,business_date,ingested_at) VALUES (%s,%s,%s,'2026-07-14T09:00:00Z',"
        "'m1',10,100000,10,'pos','2026-07-14',now())",
        (str(uuid4()), tenant, store),
    )


def test_actual_margin_projection_is_versioned_private_evidence_and_bounded_plan_input(checkpoint):
    env, source, context, adapter, item = setup_work(checkpoint)
    seed_margin(env)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    assert evidence.business_date == item.business_date
    assert json.loads(evidence.projection_json)["data"]["direct_cost_margin_rate"] == pytest.approx(
        0.7
    )
    assert adapter.prepare(source, context, env["access"], item_index=0) == evidence
    planning = adapter.planning_input(evidence, source, context, env["access"])
    assert planning.basis[-1] == evidence.basis
    assert planning.now == evidence.observed_at
    assert planning.scope.store_id == env["conversation"].store_ids[0]
    assert {tool.name for tool in planning.tools} == {
        "manager_margin_evidence",
        "manager_margin_compute",
    }
    assert "100000" in planning.model_payload()
    assert env["admin"].execute("SELECT count(*) n FROM margin_snapshots").fetchone()["n"] == 0
    for table in ("agent_intent_drafts", "agent_action_decisions", "outbox"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


def test_completed_interpretation_can_handoff_current_evidence_without_reopening_its_lease(
    checkpoint,
):
    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason='completed',"
        "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
        (context.identity.run_id,),
    )
    value = adapter.planning_input(evidence, source, context, env["access"])
    assert value.basis[-1] == evidence.basis
    with pytest.raises(PermissionDenied):
        adapter._interpretations.get(source, context, env["access"])
    run = env["admin"].execute("SELECT status,lease_owner FROM graph_runs").fetchone()
    assert run["status"] == "completed" and run["lease_owner"] is None


def test_first_evidence_preparation_after_completed_interpretation_is_recoverable(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason='completed',"
        "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
        (context.identity.run_id,),
    )
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    restarted = PostgresManagerWorkEvidence(adapter._interpretations, adapter._sources)
    assert restarted.prepare(source, context, env["access"], item_index=0) == evidence
    value = restarted.planning_input(evidence, source, context, env["access"])
    assert value.basis[-1] == evidence.basis
    run = env["admin"].execute("SELECT status,lease_owner FROM graph_runs").fetchone()
    assert run["status"] == "completed" and run["lease_owner"] is None
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_work_evidence").fetchone()["n"]
        == 1
    )
    assert (
        env["admin"].execute("SELECT status FROM agent_message_processing").fetchone()["status"]
        == "processing"
    )
    for table in ("agent_intent_drafts", "agent_action_decisions", "manager_cases", "outbox"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


@pytest.mark.security
@pytest.mark.parametrize("change", ["failed", "policy_denied", "cancelled", "stop", "version"])
def test_first_evidence_after_invalid_terminal_interpretation_rejects_before_source_read(
    checkpoint, change, monkeypatch
):
    env, source, context, adapter, _ = setup_work(checkpoint)
    reason = change if change in {"failed", "policy_denied", "cancelled"} else "completed"
    if change == "stop":
        env["admin"].execute(
            "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='user_request',"
            "stop_requested_by='synthetic-owner',stop_requested_run_version=run_version"
        )
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason=%s,"
        "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
        (reason, context.identity.run_id),
    )
    if change == "version":
        env["admin"].execute("UPDATE graph_runs SET run_version=0")
    monkeypatch.setattr(
        adapter._sources,
        "read",
        lambda *args: (_ for _ in ()).throw(AssertionError("invalid producer read work data")),
    )
    with pytest.raises(PermissionDenied):
        adapter.prepare(source, context, env["access"], item_index=0)
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_work_evidence").fetchone()["n"]
        == 0
    )


@pytest.mark.security
def test_revocation_during_first_completed_interpretation_source_read_prevents_commit(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason='completed',"
        "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
        (context.identity.run_id,),
    )
    actual_read = adapter._sources.read
    reads = []

    def revoke_after_read(identity, scope):
        result = actual_read(identity, scope)
        reads.append(identity)
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
        return result

    adapter._sources.read = revoke_after_read
    with pytest.raises(PermissionDenied):
        adapter.prepare(source, context, env["access"], item_index=0)
    assert len(reads) == 1
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_work_evidence").fetchone()["n"]
        == 0
    )


@pytest.mark.security
@pytest.mark.parametrize("reason", ["failed", "policy_denied", "cancelled"])
def test_unsuccessful_interpretation_cannot_handoff_work_evidence(checkpoint, reason):
    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason=%s,"
        "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
        (reason, context.identity.run_id),
    )
    with pytest.raises(PermissionDenied):
        adapter.planning_input(evidence, source, context, env["access"])


def test_actual_evidence_reaches_bounded_planner_with_current_source_validation(checkpoint):
    from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence

    from test.unit.agents.test_manager_intelligence import Gateway, plan

    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    value = adapter.planning_input(evidence, source, context, env["access"])
    # Controlled component context, not canonical plan-run admission. Writer/factory stays closed.
    planning_context = replace(
        context,
        identity=replace(
            context.identity,
            store_id=value.scope.store_id,
            authority_context={
                **context.identity.authority_context,
                "manager_stage": "plan",
                "manager_feature_id": "F05",
                "manager_instruction_ref": "manager.margin.v1",
                "manager_input_sha256": value.digest,
            },
        ),
        policy=replace(
            context.policy,
            allowed_tools={"manager_margin_evidence": "R0", "manager_margin_compute": "R2"},
        ),
    )
    provider = Gateway(
        [
            plan(
                action_kind="compute",
                basis_refs=[evidence.reference],
                tool_name="manager_margin_compute",
                confidence_basis="observed",
            )
        ]
    )

    def validate(candidate, stage):
        assert stage == "plan"
        assert candidate == adapter.planning_input(evidence, source, context, env["access"])
        with adapter._interpretations._processing._session(env["access"]) as cur:
            return adapter._validate_current_source(cur, source, context, env["access"])

    candidate = GatewayManagerIntelligence(
        planning_context, provider, source_validator=validate
    ).plan(value)
    assert candidate.basis_refs == (evidence.reference,) and candidate.arguments == {}
    assert len(provider.calls) == 1
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_action_decisions").fetchone()["n"] == 0
    )


@pytest.mark.security
def test_revocation_after_work_source_read_prevents_evidence_commit(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    actual_read = adapter._sources.read

    def revoke_after_read(identity, scope):
        value = actual_read(identity, scope)
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (source.owner_actor_id,),
        )
        return value

    adapter._sources.read = revoke_after_read
    with pytest.raises(PermissionDenied):
        adapter.prepare(source, context, env["access"], item_index=0)
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_work_evidence").fetchone()["n"]
        == 0
    )


def test_source_change_fences_old_input_and_prepares_a_new_evidence_version(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    old = adapter.prepare(source, context, env["access"], item_index=0)
    env["admin"].execute("UPDATE menu_costs SET unit_cost_krw=5000,created_at=now()")
    with pytest.raises(ManagerContractConflict, match="work source changed"):
        adapter.planning_input(old, source, context, env["access"])
    new = adapter.prepare(source, context, env["access"], item_index=0)
    assert new.version == old.version + 1 and new.source_sha256 != old.source_sha256
    assert json.loads(new.projection_json)["data"]["direct_cost_margin_rate"] == pytest.approx(0.5)


@pytest.mark.parametrize("workload", ["margin", "staffing"])
def test_missing_date_stays_unknown_without_assuming_today(checkpoint, workload):
    env, source, context, adapter, _ = setup_work(checkpoint, business_date=None, workload=workload)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    body = json.loads(evidence.projection_json)
    assert body["coverage"] == "unknown" and body["missing_inputs"] == ["input:date"]
    assert adapter.planning_input(evidence, source, context, env["access"]).tools == ()


def test_valid_date_with_no_sales_is_unknown_and_can_reach_the_planner(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    body = json.loads(evidence.projection_json)
    assert body["coverage"] == "unknown"
    assert body["data"]["direct_cost_margin_rate"] is None
    value = adapter.planning_input(evidence, source, context, env["access"])
    assert value.now == evidence.observed_at


def test_missing_target_has_no_business_source_or_tools(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint, target=False)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    assert evidence.scope.store_id is None
    assert json.loads(evidence.projection_json)["missing_inputs"] == ["input:target"]
    assert adapter.planning_input(evidence, source, context, env["access"]).tools == ()


def test_grants_source_gap_remains_unknown_and_not_evaluated(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint, workload="grants", business_date=None)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    body = json.loads(evidence.projection_json)
    assert body["coverage"] == "unknown" and body["data"]["eligibility_status"] == "not_evaluated"


def test_unsupported_and_responsibility_are_not_assigned_a_fake_business_plan(checkpoint):
    from src.domain.entities.manager_intent import ManagerIntentKind

    env, source, context, adapter, _ = setup_work(checkpoint, kind=ManagerIntentKind.RESPONSIBILITY)
    assert adapter.prepare(source, context, env["access"], item_index=0) is None
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_work_evidence").fetchone()["n"]
        == 0
    )


@pytest.mark.security
def test_current_access_revocation_fences_stored_work_evidence(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (source.owner_actor_id,)
    )
    with pytest.raises(PermissionDenied):
        adapter.planning_input(evidence, source, context, env["access"])


@pytest.mark.security
def test_raw_work_evidence_cannot_rebind_to_another_store(checkpoint):
    env, source, context, adapter, _ = setup_work(checkpoint)
    seed_margin(env)
    evidence = adapter.prepare(source, context, env["access"], item_index=0)
    payload = _payload(evidence)
    payload["scope"]["store_id"] = str(uuid4())
    env["admin"].execute("DELETE FROM agent_manager_work_evidence")
    with adapter._interpretations._processing._session(env["access"]) as cur:
        with pytest.raises(ForeignKeyViolation):
            cur.execute(
                "INSERT INTO "
                "agent_manager_work_evidence(tenant_id,conversation_id,message_id,owner"
                "_actor_id,claim_generation,item_index,evidence_id,evidence_version,sou"
                "rce_sha256,payload,observed_at,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%"
                "s,%s,%s,%s,%s,%s)",
                (
                    source.scope.tenant_id,
                    source.conversation_id,
                    source.message_id,
                    source.owner_actor_id,
                    source.claim_generation,
                    0,
                    evidence.evidence_id,
                    evidence.version,
                    evidence.source_sha256,
                    Jsonb(payload),
                    evidence.observed_at,
                    evidence.expires_at,
                ),
            )
