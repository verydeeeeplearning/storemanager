"""Actual saved candidate -> private draft/initial Decision/result atomic publication."""

from dataclasses import asdict
from datetime import UTC, datetime

import pytest
from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_next_action import NextActionKind
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
)
from src.infrastructure.persistence.manager_event_repository import PostgresManagerEventRepository
from src.infrastructure.persistence.manager_intent_repository import PostgresManagerIntentRepository
from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.manager_decision_runtime import ManagerDecisionRuntimeResolver

from test.integration.test_manager_interpretation_checkpoint_pg import checkpoint as checkpoint
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_processing_pg import result
from test.integration.test_manager_plan_source_pg import plan_source as plan_source

pytestmark = pytest.mark.integration


@pytest.fixture
def publication(plan_source):
    env, source, prepared, context, loader = plan_source
    results = PostgresManagerPlanResults(loader)
    candidate = ManagerNextActionCandidate(
        NextActionKind.PROPOSE_ACTION,
        (prepared.input.basis[-1].evidence_ref,),
        None,
        {},
        "result:margin_assessment",
        "review_needed",
        "observed",
        (),
        None,
        None,
    )
    results.save(prepared, candidate, context, env["access"])
    intents = publication_owners(
        env, source.scope.tenant_id, context, loader._preparer._work._interpretations._processing
    )
    return env, prepared, context, loader, results, intents


def publication_owners(env, tenant_id, context, processing):
    registry = StaticToolRegistry().bind_executables(tuple(context.policy.allowed_tools))
    fields = asdict(context.identity)
    artifact = {
        k: fields[k]
        for k in (
            "graph_version",
            "executable_digest",
            "prompt_version",
            "agent_version",
            "model_name",
            "tool_registry_version",
            "model_policy_version",
            "policy_version",
            "okf_commit_sha",
            "ruleset_version",
        )
    }
    artifact.update(capability="mgr01", artifact_ref="mgr01-synthetic-private")
    runtime = ManagerDecisionRuntimeResolver(
        RuntimeArtifactResolver(
            parse_runtime_artifact_manifest(
                dict(schema_version=2, deployment_id="synthetic-local", artifacts=[artifact]),
                expected_executable_digest=context.identity.executable_digest,
            )
        ),
        registry,
    )
    access = PostgresManagerRepositoryAccess(env["app"])
    key = b"synthetic-manager-validation-key!"
    env["admin"].execute(
        "INSERT INTO manager_decision_signing_keys(tenant_id,key_material) VALUES (%s,%s)",
        (tenant_id, key),
    )
    events = PostgresManagerEventRepository(
        access, retention_policy_ref="retention:synthetic-events", retention_seconds=3600
    )
    decisions = PostgresManagerDecisionRepository(
        access,
        events,
        runtime,
        PostgresPolicyProvider(env["app"], registry=registry),
        retention_policy_ref="retention:synthetic-decisions",
        retention_seconds=3600,
        source_freshness_seconds=3600,
        validation_keys={tenant_id: key},
    )
    return PostgresManagerIntentRepository(processing, decisions)


def test_completed_plan_is_readonly_publication_provenance(publication):
    env, prepared, context, loader, results, _ = publication
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason='completed',"
        "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
        (context.identity.run_id,),
    )
    reference = loader._references.resolve_reference(
        context.identity.run_id,
        GucTenantScope(
            context.identity.tenant_id,
            env["access"].actor_id,
            env["access"].role,
        ),
    )
    value, candidate, created_at = results.for_publication(reference, env["access"])
    assert value == prepared and candidate.action_kind is NextActionKind.PROPOSE_ACTION
    assert created_at >= prepared.input.now and reference.lease_owner is None
    with pytest.raises(PermissionDenied):
        loader.restore(reference, env["access"])


def test_actual_saved_candidate_publishes_initial_decision_draft_answer_and_done(publication):
    from src.infrastructure.persistence.manager_plan_publication import (
        PostgresManagerPlanPublication,
    )

    env, prepared, context, _, results, intents = publication
    publisher = PostgresManagerPlanPublication(results, intents)
    answer = result(env)
    drafts = publisher.publish((context,), env["access"], answer, now=datetime.now(UTC))
    assert drafts == (prepared.draft,)
    for table in ("agent_intent_drafts", "agent_action_decisions", "agent_intent_publications"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 1
    assert (
        env["admin"].execute("SELECT status FROM agent_message_processing").fetchone()["status"]
        == "completed"
    )
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_text_answer_is_prepared_with_drafts_and_done_in_the_publication_transaction(publication):
    from src.infrastructure.persistence.manager_plan_publication import (
        PostgresManagerPlanPublication,
    )

    env, prepared, context, _, results, intents = publication
    body = "검토할 마진 계획을 준비했어요. 대상과 자료를 확인해 주세요."
    drafts = PostgresManagerPlanPublication(results, intents).publish_text(
        (context,), env["access"], body, now=datetime.now(UTC)
    )
    assert drafts == (prepared.draft,)
    answer = (
        env["admin"]
        .execute(
            "SELECT m.message_id,c.body FROM agent_conversation_messages m "
            "JOIN agent_conversation_contents c USING(tenant_id,content_id) "
            "WHERE m.role='assistant'"
        )
        .fetchone()
    )
    assert answer["body"] == body
    receipt = env["admin"].execute("SELECT * FROM agent_message_processing").fetchone()
    assert receipt["status"] == "completed" and receipt["result_message_id"] == answer["message_id"]


def test_text_publication_rollback_leaves_no_orphan_answer_content(publication, monkeypatch):
    from src.infrastructure.persistence.manager_plan_publication import (
        PostgresManagerPlanPublication,
    )

    env, _, context, _, results, intents = publication
    before = (
        env["admin"].execute("SELECT count(*) n FROM agent_conversation_contents").fetchone()["n"]
    )

    def lose_before_commit(*args, **kwargs):
        raise ConnectionError("controlled failure before processing settlement")

    monkeypatch.setattr(intents._processing, "complete_in_transaction", lose_before_commit)
    with pytest.raises(ConnectionError):
        PostgresManagerPlanPublication(results, intents).publish_text(
            (context,), env["access"], "검토할 계획을 준비했어요.", now=datetime.now(UTC)
        )
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_conversation_contents").fetchone()["n"]
        == before
    )
    for table in ("agent_intent_drafts", "agent_action_decisions", "agent_intent_publications"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0
    assert (
        env["admin"].execute("SELECT status FROM agent_message_processing").fetchone()["status"]
        == "processing"
    )


@pytest.mark.security
@pytest.mark.parametrize(
    "change", ["source", "membership", "tools", "stop", "lease", "version", "unplanned_item"]
)
def test_change_after_preparation_rolls_back_entire_publication(publication, monkeypatch, change):
    from src.infrastructure.persistence.manager_plan_publication import (
        PostgresManagerPlanPublication,
    )

    env, _, context, _, results, intents = publication
    original = intents.publish

    def changed(*args, **kwargs):
        if change == "source":
            env["admin"].execute("UPDATE menu_costs SET unit_cost_krw=5000,created_at=now()")
        elif change == "membership":
            env["admin"].execute(
                "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
                (env["access"].actor_id,),
            )
        elif change == "tools":
            env["admin"].execute("UPDATE tenant_policies SET allowed_tools='[]'::jsonb")
        elif change == "unplanned_item":
            env["admin"].execute(
                "UPDATE agent_message_interpretations SET payload=jsonb_set(payload,'{items}',"
                "payload->'items'||jsonb_build_array(payload->'items'->0))"
            )
        else:
            query = {
                "lease": "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' "
                "WHERE run_id=%s",
                "version": "UPDATE graph_runs SET run_version=run_version+1 WHERE run_id=%s",
                "stop": "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='user_request',"
                "stop_requested_by='synthetic-owner',stop_requested_run_version=run_version "
                "WHERE run_id=%s",
            }[change]
            env["admin"].execute(query, (context.identity.run_id,))
        return original(*args, **kwargs)

    monkeypatch.setattr(intents, "publish", changed)
    with pytest.raises((PermissionDenied, ManagerContractConflict, InvalidValue)):
        PostgresManagerPlanPublication(results, intents).publish(
            (context,),
            env["access"],
            result(env),
            now=datetime.now(UTC),
        )
    for table in (
        "agent_intent_drafts",
        "agent_action_decisions",
        "agent_intent_publications",
        "outbox",
    ):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0
    assert (
        env["admin"].execute("SELECT status FROM agent_message_processing").fetchone()["status"]
        == "processing"
    )


def test_closed_successful_plan_can_publish_without_reopening_its_run(publication):
    from src.infrastructure.persistence.manager_plan_publication import (
        PostgresManagerPlanPublication,
    )

    env, prepared, context, loader, results, intents = publication
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',termination_reason='completed',lease_owner=NULL,"
        "lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
        (context.identity.run_id,),
    )
    reference = loader._references.resolve_reference(
        context.identity.run_id,
        GucTenantScope(
            context.identity.tenant_id,
            env["access"].actor_id,
            env["access"].role,
        ),
    )
    assert PostgresManagerPlanPublication(results, intents).publish(
        (reference,),
        env["access"],
        result(env),
        now=datetime.now(UTC),
    ) == (prepared.draft,)
    row = (
        env["admin"]
        .execute(
            "SELECT status,lease_owner FROM graph_runs WHERE run_id=%s",
            (reference.identity.run_id,),
        )
        .fetchone()
    )
    assert row["status"] == "completed" and row["lease_owner"] is None
