"""Actual worker -> completed private plans -> atomic review answer and receipt."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from src.application.use_cases.process_manager_message import ProcessManagerMessage
from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_next_action import NextActionKind
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_plan_publication import PostgresManagerPlanPublication
from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults
from src.infrastructure.persistence.manager_plan_source import PostgresManagerPlanSource
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_message_continuation_pg import (
    checkpoint as checkpoint,
)
from test.integration.test_manager_message_continuation_pg import (
    continuation as continuation,
)
from test.integration.test_manager_message_continuation_pg import (
    env as env,
)
from test.integration.test_manager_message_continuation_pg import (
    finish,
    step,
)
from test.integration.test_manager_plan_publication_pg import publication_owners

pytestmark = pytest.mark.integration


@pytest.fixture
def settlement(continuation):
    env, source, parent, handoff, _, _, producer = continuation
    finish(env, parent)
    progress = step(env, handoff())
    adapter = handoff()
    loader = PostgresManagerPlanSource(adapter._preparer, producer, adapter._references)
    results = PostgresManagerPlanResults(loader)
    contexts = []
    for _index, run_id in progress.planning_runs:
        env["admin"].execute(
            "UPDATE graph_runs SET status='running',run_version=1,lease_owner='plan-worker',"
            "lease_expires_at=now()+interval '1 minute' WHERE run_id=%s",
            (run_id,),
        )
        state = adapter._references._run_store.load(
            run_id,
            GucTenantScope(source.scope.tenant_id, env["access"].actor_id, env["access"].role),
        )
        context = replace(
            parent,
            identity=state.identity,
            policy=state.policy,
            lease_owner="plan-worker",
            run_version=1,
        )
        prepared = loader.restore(context, env["access"])
        results.save(
            prepared,
            ManagerNextActionCandidate(
                NextActionKind.PROPOSE_ACTION,
                (prepared.input.basis[-1].evidence_ref,),
                None,
                {},
                prepared.input.expected_result_refs[0],
                "review_needed",
                "observed",
                (),
                None,
                None,
            ),
            context,
            env["access"],
        )
        contexts.append(context)
    intents = publication_owners(env, source.scope.tenant_id, contexts[0], env["processing"])
    publisher = PostgresManagerPlanPublication(results, intents)

    def worker(*, item_results=None):
        from src.infrastructure.persistence.manager_message_settlement import (
            PostgresManagerMessageSettlement,
        )

        return ProcessManagerMessage(
            env["processing"],
            env["processing"],
            handoff(),
            settlement=PostgresManagerMessageSettlement(
                adapter, results, publisher, max_attempts=3, item_results=item_results
            ),
            lease_seconds=60,
            max_attempts=3,
        )

    return env, contexts, publisher, worker, progress, results, adapter


def execute(env, worker):
    return worker.execute(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        salt_version="synthetic-v1",
        now=datetime.now(UTC),
    )


@pytest.mark.parametrize("continuation", [True], indirect=True)
def test_worker_waits_for_all_plans_then_atomically_publishes_and_restarts(settlement):
    env, contexts, _, worker, _, _, _ = settlement
    waiting = execute(env, worker())
    assert waiting.status == "plans_requested"
    finish(env, contexts[0])
    assert execute(env, worker()).status == "plans_requested"
    assert env["admin"].execute("SELECT count(*) n FROM agent_intent_drafts").fetchone()["n"] == 0
    finish(env, contexts[1])
    completed = execute(env, worker())
    assert completed.status == "completed" and completed.result_message_id is not None
    assert execute(env, worker()) == completed
    for table in (
        "agent_intent_drafts",
        "agent_action_decisions",
        "agent_intent_publication_items",
    ):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 2
    answer = (
        env["admin"]
        .execute(
            "SELECT c.body FROM agent_conversation_messages m JOIN agent_conversation_contents c "
            "USING(tenant_id,content_id) WHERE m.role='assistant'"
        )
        .fetchone()["body"]
    )
    assert "2개" in answer and "검토" in answer
    assert "완료했" not in answer and "접수했" not in answer
    assert env["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == 0
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize("continuation", [True], indirect=True)
def test_commit_then_response_loss_is_recovered_from_receipt_without_second_publication(
    settlement, monkeypatch
):
    env, contexts, publisher, worker, _, _, _ = settlement
    for context in contexts:
        finish(env, context)
    original = publisher.publish_text
    calls = []

    def lose_after_commit(*args, **kwargs):
        value = original(*args, **kwargs)
        calls.append(value)
        raise ConnectionError("controlled response loss after commit")

    monkeypatch.setattr(publisher, "publish_text", lose_after_commit)
    with pytest.raises(ConnectionError):
        execute(env, worker())
    recovered = execute(env, worker())
    assert recovered.status == "completed" and len(calls) == 1
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_intent_publications").fetchone()["n"]
        == 1
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_conversation_messages WHERE role='assistant'")
        .fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("continuation", [True], indirect=True)
def test_failed_child_marks_message_failed_without_partial_reviews_or_answer(settlement):
    env, contexts, _, worker, _, _, _ = settlement
    finish(env, contexts[0])
    finish(env, contexts[1], "failed")
    outcome = execute(env, worker())
    assert outcome.status == "failed"
    receipt = (
        env["admin"].execute("SELECT status,error_code FROM agent_message_processing").fetchone()
    )
    assert receipt["status"] == "failed" and receipt["error_code"] == "manager_plan_failed"
    assert env["admin"].execute("SELECT count(*) n FROM agent_intent_drafts").fetchone()["n"] == 0
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_conversation_messages WHERE role='assistant'")
        .fetchone()["n"]
        == 0
    )


def test_mixed_pending_item_prevents_partial_done_or_review_publication(settlement):
    env, contexts, _, worker, _, _, _ = settlement
    for context in contexts:
        finish(env, context)
    outcome = execute(env, worker())
    assert outcome.status == "items_pending" and outcome.pending_items == (2,)
    assert (
        env["admin"].execute("SELECT status FROM agent_message_processing").fetchone()["status"]
        == "processing"
    )
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_intent_publications").fetchone()["n"]
        == 0
    )


@pytest.mark.security
@pytest.mark.parametrize("continuation", [True], indirect=True)
@pytest.mark.parametrize("change", ["source", "membership", "policy"])
def test_change_at_publication_boundary_rolls_back_answer_content_and_all_effects(
    settlement, monkeypatch, change
):
    env, contexts, publisher, worker, _, _, _ = settlement
    for context in contexts:
        finish(env, context)
    before = (
        env["admin"].execute("SELECT count(*) n FROM agent_conversation_contents").fetchone()["n"]
    )
    original = publisher._intents.publish_text

    def change_before_atomic_write(*args, **kwargs):
        if change == "source":
            env["admin"].execute("UPDATE sales SET amount=amount+1000")
        elif change == "membership":
            env["admin"].execute("UPDATE tenant_memberships SET status='revoked'")
        else:
            env["admin"].execute("UPDATE tenant_policies SET allowed_tools='[]'::jsonb")
        return original(*args, **kwargs)

    monkeypatch.setattr(publisher._intents, "publish_text", change_before_atomic_write)
    with pytest.raises((PermissionDenied, ManagerContractConflict)):
        execute(env, worker())
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_conversation_contents").fetchone()["n"]
        == before
    )
    for table in ("agent_intent_drafts", "agent_action_decisions", "agent_intent_publications"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


@pytest.mark.security
@pytest.mark.parametrize("continuation", [True], indirect=True)
@pytest.mark.parametrize("change", ["missing", "order", "cross_item"])
def test_settlement_rejects_incomplete_or_rebound_child_manifest_without_publication(
    settlement, change
):
    from src.infrastructure.persistence.manager_message_settlement import (
        PostgresManagerMessageSettlement,
    )

    env, _, publisher, _, progress, results, adapter = settlement
    runs = progress.planning_runs
    if change == "missing":
        runs = runs[:1]
    elif change == "order":
        runs = tuple(reversed(runs))
    else:
        runs = ((0, runs[1][1]), (1, runs[0][1]))
    resolver = PostgresManagerMessageSettlement(adapter, results, publisher, max_attempts=3)
    with pytest.raises((PermissionDenied, ManagerContractConflict)):
        resolver.settle(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            generation=1,
            planning_runs=runs,
            pending_items=(),
            now=datetime.now(UTC),
        )
    assert (
        env["admin"].execute("SELECT status FROM agent_message_processing").fetchone()["status"]
        == "processing"
    )
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_intent_publications").fetchone()["n"]
        == 0
    )


def test_supported_tasks_and_unsupported_item_publish_one_complete_mixed_result(settlement):
    from src.infrastructure.persistence.manager_message_item_results import (
        PostgresManagerMessageItemResults,
    )

    env, contexts, _, worker, _, _, adapter = settlement
    for context in contexts:
        finish(env, context)
    owner = PostgresManagerMessageItemResults(adapter._preparer._work)
    completed = execute(env, worker(item_results=owner))
    assert completed.status == "completed"
    assert execute(env, worker(item_results=owner)) == completed
    assert env["admin"].execute("SELECT count(*) n FROM agent_intent_drafts").fetchone()["n"] == 2
    rows = env["admin"].execute("SELECT * FROM agent_manager_message_item_results").fetchall()
    assert len(rows) == 1 and rows[0]["item_index"] == 2 and rows[0]["disposition"] == "unsupported"
    body = (
        env["admin"]
        .execute(
            "SELECT c.body FROM agent_conversation_messages m "
            "JOIN agent_conversation_contents c USING(tenant_id,content_id) "
            "WHERE m.role='assistant'"
        )
        .fetchone()["body"]
    )
    assert "3." in body and "지원 범위 밖" in body and "검토" in body
    assert env["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == 0
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def _insert_item_result(env, result):
    """The production insert, so the trigger tests see exactly the rows publication writes."""
    from src.infrastructure.persistence.manager_intent_repository import insert_item_result

    with env["processing"]._session(env["access"]) as cur:
        insert_item_result(cur, result)


@pytest.fixture
def pending_item(settlement, continuation):
    """Plans still running, so the claim is live; resolve the unsupported third item."""
    from src.infrastructure.persistence.manager_message_item_results import (
        PostgresManagerMessageItemResults,
    )

    env, _, _, worker, _, _, adapter = settlement
    _, source, parent, *_ = continuation
    owner = PostgresManagerMessageItemResults(adapter._preparer._work)
    assert execute(env, worker(item_results=owner)).status == "items_pending"
    receipt = env["processing"].processing_receipt(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    value = adapter.prepare(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        generation=receipt.claim_generation,
        now=datetime.now(UTC),
    )
    scope = GucTenantScope(source.scope.tenant_id, env["access"].actor_id, env["access"].role)
    parent_context = adapter._references.resolve_reference(parent.identity.run_id, scope)
    resolved = owner.resolve(value, parent_context, env["access"], item_index=2)
    assert resolved is not None and resolved.disposition == "unsupported"
    return env, resolved


def test_item_result_cannot_be_rebound_to_another_classified_item(pending_item):
    from psycopg.errors import SerializationFailure

    env, resolved = pending_item
    with pytest.raises(SerializationFailure, match="current private completed classification"):
        _insert_item_result(env, replace(resolved, item_index=0))
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_item_results")
        .fetchone()["n"]
        == 0
    )


def test_item_result_without_its_publication_does_not_commit(pending_item):
    from psycopg.errors import ForeignKeyViolation

    env, resolved = pending_item
    with pytest.raises(ForeignKeyViolation, match="completed user/assistant claim result"):
        _insert_item_result(env, resolved)
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_item_results")
        .fetchone()["n"]
        == 0
    )


def test_db_rejects_owner_not_wired_for_an_out_of_scope_item(pending_item):
    """0146: 'owner not wired' is only for a confident in-scope non-task item. A forged row that
    relabels an out-of-scope item is refused by the trigger even if the domain check is skipped."""
    from copy import copy

    from psycopg.errors import ForeignKeyViolation

    env, resolved = pending_item
    assert resolved.workload == "unsupported"
    forged = copy(resolved)
    object.__setattr__(forged, "reason_code", "owner_not_wired")
    with pytest.raises(ForeignKeyViolation, match="actual owner reason"):
        _insert_item_result(env, forged)
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_item_results")
        .fetchone()["n"]
        == 0
    )
