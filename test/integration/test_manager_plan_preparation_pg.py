"""Current workload input and policy -> immutable review material, no work/run admission."""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_intent import ManagerIntentKind, intent_preview_hash
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.manager_plan_preparation import PostgresManagerPlanPreparer
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

from test.integration.test_manager_interpretation_checkpoint_pg import checkpoint as checkpoint
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_work_evidence_pg import seed_margin, setup_work

pytestmark = pytest.mark.integration


def test_actual_task_preview_keeps_original_goal_and_current_policy(checkpoint):
    env, source, context, work, item = setup_work(checkpoint, kind=ManagerIntentKind.TASK)
    seed_margin(env)
    evidence = work.prepare(source, context, env["access"], item_index=0)
    preparer = PostgresManagerPlanPreparer(work)
    prepared = preparer.prepare(evidence, source, context, env["access"])
    assert preparer.prepare(evidence, source, context, env["access"]) == prepared
    assert prepared.draft.payload.kind is ManagerIntentKind.TASK
    assert prepared.draft.payload.work_summary == item.work_summary
    assert prepared.draft.payload.capability_ref == "mon02"
    assert prepared.draft.payload.scope == evidence.scope
    assert prepared.draft.payload.objective_ref.startswith("private-conversation:")
    assert prepared.draft.payload.completion_contract.human_attestation_required
    assert prepared.draft.payload.basis == prepared.input.basis
    assert prepared.preview_hash == intent_preview_hash(prepared.draft)
    assert prepared.draft.created_at <= datetime.now(UTC) < prepared.draft.expires_at
    for table in ("agent_intent_drafts", "agent_action_decisions", "outbox"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


def test_actual_plan_producer_keeps_admission_closed_but_freezes_correct_request(checkpoint):
    env, source, context, work, _ = setup_work(checkpoint, kind=ManagerIntentKind.TASK)
    seed_margin(env)
    evidence = work.prepare(source, context, env["access"], item_index=0)
    prepared = PostgresManagerPlanPreparer(work).prepare(evidence, source, context, env["access"])
    seen = []
    inputs = work._interpretations._inputs
    producer = PostgresManagerRunProducer(
        inputs, SimpleNamespace(create=lambda **kw: seen.append(kw))
    )
    producer.create_plan(
        prepared, evidence, source, context, env["access"], work=work, salt_version="synthetic-v1"
    )
    authority = seen[0]["authority_context"]
    assert authority["manager_subject_id"] == prepared.draft.intent_id
    assert authority["manager_draft_preview_hash"] == prepared.preview_hash
    assert authority["manager_input_sha256"] == prepared.input.digest
    assert authority["manager_feature_id"] == "F05" and authority["manager_stage"] == "plan"
    assert "private-conversation:" not in str(authority) and prepared.input.text not in str(
        authority
    )
    actual = PostgresManagerRunProducer(
        inputs,
        PostgresAgentRunFactory(env["app"], policy_provider=PostgresPolicyProvider(env["app"])),
    )
    with pytest.raises(InvalidValue, match="not enabled"):
        actual.create_plan(
            prepared,
            evidence,
            source,
            context,
            env["access"],
            work=work,
            salt_version="synthetic-v1",
        )


@pytest.mark.security
@pytest.mark.parametrize(
    "field", ["item_index", "objective_ref", "intent_id", "version", "created_at"]
)
def test_forged_preview_is_rejected_before_the_factory(checkpoint, field):
    from datetime import timedelta

    env, source, context, work, _ = setup_work(checkpoint, kind=ManagerIntentKind.TASK)
    seed_margin(env)
    evidence = work.prepare(source, context, env["access"], item_index=0)
    prepared = PostgresManagerPlanPreparer(work).prepare(evidence, source, context, env["access"])
    if field == "objective_ref":
        draft = replace(
            prepared.draft,
            payload=replace(
                prepared.draft.payload, objective_ref=f"private-conversation:{uuid4()}"
            ),
        )
    else:
        value = {
            "item_index": 1,
            "intent_id": str(uuid4()),
            "version": 2,
            "created_at": prepared.draft.created_at + timedelta(microseconds=1),
        }[field]
        draft = replace(prepared.draft, **{field: value})
    forged = replace(prepared, draft=draft)
    calls = []
    producer = PostgresManagerRunProducer(
        work._interpretations._inputs, SimpleNamespace(create=lambda **kw: calls.append(kw))
    )
    with pytest.raises(PermissionDenied, match="preview"):
        producer.create_plan(
            forged, evidence, source, context, env["access"], work=work, salt_version="synthetic-v1"
        )
    assert calls == []


def test_question_preparation_never_creates_a_task_draft(checkpoint):
    env, source, context, work, _ = setup_work(checkpoint)
    seed_margin(env)
    evidence = work.prepare(source, context, env["access"], item_index=0)
    assert (
        PostgresManagerPlanPreparer(work).prepare(evidence, source, context, env["access"]) is None
    )


@pytest.mark.security
def test_preparation_rejects_changed_source_before_preview(checkpoint):
    env, source, context, work, _ = setup_work(checkpoint, kind=ManagerIntentKind.TASK)
    seed_margin(env)
    evidence = work.prepare(source, context, env["access"], item_index=0)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (source.owner_actor_id,)
    )
    with pytest.raises(PermissionDenied):
        PostgresManagerPlanPreparer(work).prepare(evidence, source, context, env["access"])
