"""Human confirm of an actual published manager plan and current private work evidence."""

from datetime import UTC, datetime
from time import sleep

import pytest
from psycopg.errors import CheckViolation
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerIntentReview,
)
from src.domain.entities.manager_next_action import NextActionSubjectKind
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_intent_acceptance_repository import (
    PostgresManagerIntentAcceptanceRepository,
)
from src.infrastructure.persistence.manager_plan_publication import PostgresManagerPlanPublication
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_interpretation_checkpoint_pg import checkpoint as checkpoint
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_processing_pg import result
from test.integration.test_manager_plan_publication_pg import publication as publication
from test.integration.test_manager_plan_source_pg import plan_source as plan_source

pytestmark = pytest.mark.integration


@pytest.fixture
def published(publication, request):
    env, prepared, context, loader, results, intents = publication
    lease = (
        env["admin"]
        .execute("SELECT lease_until FROM agent_message_processing")
        .fetchone()["lease_until"]
    )
    live = getattr(request, "param", None) == "live"
    if not live:
        env["admin"].execute(
            "UPDATE graph_runs SET status='completed',termination_reason='completed',"
            "lease_owner=NULL,"
            "lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
            (context.identity.run_id,),
        )
    reference = (
        context
        if live
        else loader._references.resolve_reference(
            context.identity.run_id,
            GucTenantScope(
                context.identity.tenant_id,
                env["access"].actor_id,
                env["access"].role,
            ),
        )
    )
    PostgresManagerPlanPublication(results, intents).publish(
        (reference,),
        env["access"],
        result(env),
        now=datetime.now(UTC),
    )
    if live:
        env["admin"].execute(
            "UPDATE graph_runs SET status='completed',termination_reason='completed',"
            "lease_owner=NULL,"
            "lease_expires_at=NULL,run_version=run_version+1 WHERE run_id=%s",
            (context.identity.run_id,),
        )
    acceptance = PostgresManagerIntentAcceptanceRepository(
        intents,
        PostgresManagerCaseRepository(env["app"]),
        retention_policy_ref="retention:synthetic-operational-acceptance",
        retention_seconds=86400,
        manager_sources=loader._preparer._work._sources,
    )
    return env, prepared.draft, acceptance, lease, loader


def confirm(env, draft, acceptance):
    return acceptance.confirm(
        (
            ManagerIntentReview(
                draft.intent_id,
                draft.version,
                draft.version,
                intent_preview_hash(draft),
                draft.payload.target_refs,
            ),
        ),
        env["access"],
        idempotency_key="confirm:actual-manager-plan",
    )


def test_actual_work_evidence_confirms_and_replays_one_canonical_case(published, monkeypatch):
    env, draft, acceptance, _, _ = published
    original = acceptance._accept_item

    def trace_rejection(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        except Exception as exc:
            pytest.fail(f"actual published plan was rejected: {type(exc).__name__}: {exc}")

    monkeypatch.setattr(acceptance, "_accept_item", trace_rejection)
    receipt = confirm(env, draft, acceptance)
    assert receipt.outcomes[0].status is IntentAcceptanceStatus.ACCEPTED
    assert confirm(env, draft, acceptance) == receipt
    assert env["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == 1
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_private_review_lifetime_is_independent_of_closed_processing_lease(published):
    env, draft, _, lease, _ = published
    assert draft.expires_at > lease
    row = env["admin"].execute("SELECT status,lease_until FROM agent_message_processing").fetchone()
    assert row["status"] == "completed" and row["lease_until"] is None


@pytest.mark.parametrize("published", ["live"], indirect=True)
def test_terminal_version_advance_does_not_invalidate_published_plan_review(published):
    env, draft, acceptance, _, _ = published
    assert confirm(env, draft, acceptance).outcomes[0].status is IntentAcceptanceStatus.ACCEPTED


@pytest.mark.security
@pytest.mark.parametrize(
    "change", ["source", "reader", "reason", "owner", "stop", "future_version", "retention"]
)
def test_changed_current_proof_never_accepts_a_manager_plan(published, change):
    env, draft, acceptance, _, _ = published
    if change == "source":
        env["admin"].execute("UPDATE menu_costs SET unit_cost_krw=5000,created_at=now()")
    elif change == "reader":
        acceptance._manager_sources = None
    elif change == "retention":
        env["admin"].execute(
            "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 microsecond'"
        )
    else:
        changes = {
            "reason": "termination_reason='failed'",
            "owner": "lease_owner='stale-worker'",
            "future_version": "run_version=run_version-1",
            "stop": "stop_requested_at=now(),stop_reason='user_request',"
            "stop_requested_by='synthetic-owner',stop_requested_run_version=run_version",
        }[change]
        query = (
            "UPDATE graph_runs SET " + changes + " WHERE capability='mgr01' "
            "AND runtime_identity->'authority_context'->>'manager_stage'='plan'"
        )
        if change == "stop":
            with pytest.raises(CheckViolation, match="terminal graph run stop audit is immutable"):
                env["admin"].execute(query)
        else:
            env["admin"].execute(query)
    if change == "reader":
        with pytest.raises(PermissionDenied):
            confirm(env, draft, acceptance)
    elif change != "stop":
        receipt = confirm(env, draft, acceptance)
        assert receipt.outcomes[0].status is IntentAcceptanceStatus.NEEDS_REVIEW
    for table in ("manager_cases", "agent_accepted_intent_snapshots", "outbox"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


def test_accepted_snapshot_survives_private_source_expiry_with_longer_own_retention(published):
    from src.application.use_cases.product_actions import ProductIdentity

    env, draft, acceptance, _, _ = published
    receipt = confirm(env, draft, acceptance)
    assert receipt.outcomes[0].status is IntentAcceptanceStatus.ACCEPTED
    env["admin"].execute(
        "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 microsecond'"
    )
    assert confirm(env, draft, acceptance) == receipt
    actor = acceptance._decisions._access.resolve_human(
        ProductIdentity(
            env["access"].tenant_id,
            env["access"].actor_id,
            env["access"].role,
        ),
        scope=draft.payload.scope,
    )
    snapshot = acceptance.snapshot(
        receipt.outcomes[0].snapshot_id, scope=draft.payload.scope, actor=actor
    )
    assert (
        snapshot is not None
        and snapshot.reviewed_payload.work_summary == draft.payload.work_summary
    )
    assert snapshot.expires_at > draft.expires_at


@pytest.fixture
def short_published(request, monkeypatch):
    from test.integration import test_manager_run_producer_pg as producer_tests

    source = producer_tests.PostgresManagerMessageInputSource

    def configured(processing, *, input_ttl_seconds):
        return source(processing, input_ttl_seconds=12)

    monkeypatch.setattr(producer_tests, "PostgresManagerMessageInputSource", configured)
    return request.getfixturevalue("published")


def test_actual_review_expiry_preserves_accepted_case_selected_head_and_receipt(short_published):
    from src.application.use_cases.product_actions import ProductIdentity

    env, draft, acceptance, _, _ = short_published
    receipt = confirm(env, draft, acceptance)
    assert receipt.outcomes[0].status is IntentAcceptanceStatus.ACCEPTED
    wait = (draft.expires_at - datetime.now(UTC)).total_seconds()
    assert wait < 12
    if wait > 0:
        sleep(wait + 0.02)
    assert acceptance._intents.get(draft.intent_id, env["access"], now=datetime.now(UTC)) is None
    assert confirm(env, draft, acceptance) == receipt
    actor = acceptance._decisions._access.resolve_human(
        ProductIdentity(
            env["access"].tenant_id,
            env["access"].actor_id,
            env["access"].role,
        ),
        scope=draft.payload.scope,
    )
    selected = acceptance._decisions.selected(
        scope=draft.payload.scope,
        actor=actor,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=receipt.outcomes[0].case_id,
    )
    assert selected is not None and selected[1].decision_id == receipt.outcomes[0].decision_id
