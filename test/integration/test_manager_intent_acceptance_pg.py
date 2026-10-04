"""Actual human confirm -> receipt/snapshot/Case/decision, never model-text acceptance."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import sleep
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation, InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import ManagerIntentKind, intent_preview_hash
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerIntentReview,
)
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionSubjectKind
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_intent_acceptance_repository import (
    PostgresManagerIntentAcceptanceRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_decisions_pg import audit
from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event as source_event
from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_intent_publication_pg import interpretation as interpretation
from test.integration.test_manager_intent_publication_pg import publish
from test.integration.test_manager_message_processing_pg import env as env
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration


@pytest.fixture
def acceptance(interpretation):
    value = interpretation
    publish(value)
    value["accept"] = PostgresManagerIntentAcceptanceRepository(
        value["intents"],
        PostgresManagerCaseRepository(value["app"]),
        retention_policy_ref="retention:synthetic-operational-acceptance",
        retention_seconds=86400,
    )
    return value


def confirm(value, **changes):
    d = value["draft"]
    args = dict(
        reviews=(
            ManagerIntentReview(
                d.intent_id, d.version, d.version, intent_preview_hash(d), d.payload.target_refs
            ),
        ),
        access=value["access"],
        idempotency_key="confirm:synthetic-one",
    )
    args.update(changes)
    return value["accept"].confirm(**args)


def test_confirm_creates_real_work_and_replays_original_ids(acceptance):
    value = acceptance
    before = value["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"]
    receipt = confirm(value)
    assert receipt.outcomes[0].status is IntentAcceptanceStatus.ACCEPTED
    assert confirm(value) == receipt
    assert (
        value["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == before + 1
    )
    case = (
        value["admin"]
        .execute("SELECT * FROM manager_cases WHERE case_id=%s", (receipt.outcomes[0].case_id,))
        .fetchone()
    )
    assert case["goal_ref"] == f"accepted-intent:{receipt.outcomes[0].snapshot_id}"
    assert case["lifecycle"] == "detected" and case["next_check_at"] is None


def test_other_private_owner_cannot_confirm(acceptance):
    value = acceptance
    with pytest.raises(PermissionDenied):
        confirm(value, access=value["other"])


def bind_review(value, **payload_changes):
    """Prepare a genuinely bound immutable draft before publication, not a forged DB row."""
    value["draft"] = replace(
        value["draft"],
        payload=replace(value["draft"].payload, **payload_changes),
        created_at=datetime.now(UTC),
    )
    value["initial"] = replace(
        value["initial"], basis=value["draft"].payload.basis, created_at=datetime.now(UTC)
    )
    identity = replace(
        value["identity"],
        run_id=str(uuid4()),
        authority_context={
            **value["identity"].authority_context,
            "manager_draft_preview_hash": intent_preview_hash(value["draft"]),
        },
    )
    value["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,run_version,"
        "runtime_identity,policy_snapshot,snapshot_schema_version) "
        "VALUES (%s,%s,%s,'mon03','completed',0,%s,%s,4)",
        (
            identity.run_id,
            identity.tenant_id,
            identity.store_id,
            Jsonb(asdict(identity)),
            Jsonb(asdict(value["decision_env"]["policy"])),
        ),
    )
    value["initial"] = replace(
        value["initial"], producer_run_id=identity.run_id, created_at=datetime.now(UTC)
    )
    value["event"] = audit(
        value["decision_env"],
        value["initial"],
        actor_ref=value["access"].actor_id,
        correlation_ref=f"intent_draft:{value['draft'].intent_id}",
    )


def acceptance_repository(value):
    value["accept"] = PostgresManagerIntentAcceptanceRepository(
        value["intents"],
        PostgresManagerCaseRepository(value["app"]),
        retention_policy_ref="retention:synthetic-operational-acceptance",
        retention_seconds=86400,
    )


def actual_actor(value):
    return value["intents"]._decisions._access.resolve_human(
        ProductIdentity(value["access"].tenant_id, value["access"].actor_id, value["access"].role),
        scope=value["draft"].payload.scope,
    )


def test_source_basis_survives_case_handoff_and_new_source_requires_reassessment(interpretation):
    value = interpretation
    env = value["decision_env"]
    event = source_event(env, correlation_ref=f"intent_draft:{value['draft'].intent_id}")
    env["repo"].append(event, actor=env["actors"]["owner"])
    expiry = (
        value["admin"]
        .execute(
            "SELECT expires_at FROM agent_manager_events WHERE event_id=%s",
            (event.event_id,),
        )
        .fetchone()["expires_at"]
    )
    basis = ManagerActionBasis(
        f"manager-event:{event.event_id}",
        1,
        event.observed_at,
        min(expiry, event.observed_at + timedelta(seconds=3600)),
    )
    bind_review(value, basis=value["draft"].payload.basis + (basis,))
    publish(value)
    acceptance_repository(value)
    outcome = confirm(value).outcomes[0]
    assert outcome.status is IntentAcceptanceStatus.ACCEPTED
    repo, scope, actor = (
        value["intents"]._decisions,
        value["draft"].payload.scope,
        actual_actor(value),
    )
    selected = repo.selected(
        scope=scope,
        actor=actor,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=outcome.case_id,
    )
    assert basis in selected[1].basis
    env["repo"].append(
        replace(
            event,
            event_id=str(uuid4()),
            source_event_id="cost:synthetic:v2",
            aggregate_version=2,
            observed_at=datetime.now(UTC),
        ),
        actor=env["actors"]["owner"],
    )
    with pytest.raises(ManagerContractConflict):
        repo.selected(
            scope=scope,
            actor=actor,
            subject_kind=NextActionSubjectKind.CASE,
            subject_id=outcome.case_id,
        )


def test_invalid_reviewed_tool_arguments_need_review_without_creating_work(interpretation):
    value = interpretation
    bind_review(value, tool_arguments={"unregistered": "synthetic"})
    publish(value)
    acceptance_repository(value)
    receipt = confirm(value)
    assert receipt.outcomes[0].status is IntentAcceptanceStatus.NEEDS_REVIEW
    assert (
        value["admin"]
        .execute("SELECT count(*) n FROM agent_accepted_intent_snapshots")
        .fetchone()["n"]
        == 0
    )


def test_confirm_replay_outlives_private_conversation_retention(acceptance):
    value = acceptance
    original = confirm(value)
    value["admin"].execute(
        "UPDATE agent_conversations SET expires_at=statement_timestamp()-interval '1 millisecond' "
        "WHERE conversation_id=%s",
        (value["conversation"].conversation_id,),
    )
    assert confirm(value) == original
    snapshot = value["accept"].snapshot(
        original.outcomes[0].snapshot_id,
        scope=value["draft"].payload.scope,
        actor=actual_actor(value),
    )
    assert snapshot.reviewed_payload.work_summary == value["draft"].payload.work_summary


def test_expired_accepted_provenance_requires_fresh_review_for_original_command(acceptance):
    value = acceptance
    value["accept"] = PostgresManagerIntentAcceptanceRepository(
        value["intents"],
        PostgresManagerCaseRepository(value["app"]),
        retention_policy_ref="retention:synthetic-short-work",
        retention_seconds=1,
    )
    confirm(value)
    sleep(1.05)
    with pytest.raises(ManagerContractConflict):
        confirm(value)


def test_raw_extra_link_cannot_rebind_immutable_command_response(acceptance):
    value = acceptance
    receipt = confirm(value)
    item = receipt.outcomes[0]
    with (
        pytest.raises(ForeignKeyViolation),
        value["intents"]._decisions._access.session(
            value["draft"].payload.scope, actual_actor(value)
        ) as cur,
    ):
        cur.execute(
            "INSERT INTO agent_accepted_intent_links(tenant_id,command_receipt_id,"
            "outcome_index,snapshot_id,case_id,decision_id) VALUES (%s,%s,19,%s,%s,%s)",
            (
                receipt.tenant_id,
                receipt.command_receipt_id,
                item.snapshot_id,
                item.case_id,
                item.decision_id,
            ),
        )


def test_raw_app_cannot_rebind_accepted_case_goal(acceptance):
    value = acceptance
    item = confirm(value).outcomes[0]
    with (
        pytest.raises(InsufficientPrivilege),
        value["intents"]._decisions._access.session(
            value["draft"].payload.scope, actual_actor(value)
        ) as cur,
    ):
        cur.execute(
            "UPDATE manager_cases SET goal_ref=%s WHERE case_id=%s",
            (f"accepted-intent:{uuid4()}", item.case_id),
        )


def test_other_scope_owner_cannot_read_private_handoff_metadata(acceptance):
    value = acceptance
    item = confirm(value).outcomes[0]
    env = value["decision_env"]
    with env["access"].session(env["scope"], env["actors"]["owner"]) as cur:
        cur.execute(
            "SELECT * FROM app.manager_intent_handoff_metadata(%s,%s,%s)",
            (env["tenant"], item.snapshot_id, item.case_id),
        )
        assert cur.fetchone() is None


def test_concurrent_different_command_keys_accept_same_work_once(acceptance):
    value = acceptance
    with ThreadPoolExecutor(max_workers=2) as pool:
        receipts = list(
            pool.map(lambda n: confirm(value, idempotency_key=f"confirm:parallel:{n}"), range(2))
        )
    assert receipts[0].outcomes == receipts[1].outcomes
    assert (
        value["admin"]
        .execute("SELECT count(*) n FROM agent_accepted_intent_snapshots")
        .fetchone()["n"]
        == 1
    )


def test_raw_manager_intent_case_requires_actual_accepted_snapshot(acceptance):
    value = acceptance
    ref = f"accepted-intent:{uuid4()}"
    original = make_case_change(
        value["access"].tenant_id,
        value["draft"].payload.scope.store_id,
        source_ref=ref,
        source_fingerprint=sha256(ref.encode()).hexdigest(),
    )
    change = replace(
        original,
        case=replace(original.case, source_type="manager_intent", goal_ref=ref),
        event=replace(original.event, source_type="manager_intent"),
    )
    with pytest.raises(ForeignKeyViolation):
        PostgresManagerCaseRepository(value["app"]).create(
            change,
            GucTenantScope(value["access"].tenant_id),
            store_id=value["draft"].payload.scope.store_id,
        )


def test_policy_change_requires_new_review_without_creating_work(acceptance):
    value = acceptance
    value["admin"].execute(
        "UPDATE tenant_policies SET allowed_tools='[]'::jsonb WHERE tenant_id=%s",
        (value["access"].tenant_id,),
    )
    assert confirm(value).outcomes[0].status is IntentAcceptanceStatus.NEEDS_REVIEW


def test_revoked_membership_blocks_original_command_replay(acceptance):
    value = acceptance
    confirm(value)
    value["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (value["access"].actor_id,),
    )
    with pytest.raises(PermissionDenied):
        confirm(value)


def test_new_command_after_head_advances_preserves_acceptance_without_head_rollback(acceptance):
    value = acceptance
    first = confirm(value)
    outcome = first.outcomes[0]
    repo, actor, scope = (
        value["intents"]._decisions,
        actual_actor(value),
        value["draft"].payload.scope,
    )
    _, original = repo.selected(
        scope=scope,
        actor=actor,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=outcome.case_id,
    )
    identity = replace(
        value["identity"],
        run_id=str(uuid4()),
        authority_context={
            "manager_subject_kind": "case",
            "manager_subject_id": outcome.case_id,
        },
    )
    value["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,run_version,"
        "runtime_identity,policy_snapshot,snapshot_schema_version) "
        "VALUES (%s,%s,%s,'mon03','completed',0,%s,%s,4)",
        (
            identity.run_id,
            identity.tenant_id,
            identity.store_id,
            Jsonb(asdict(identity)),
            Jsonb(asdict(value["decision_env"]["policy"])),
        ),
    )
    newer = replace(
        original,
        decision_id=str(uuid4()),
        decision_version=2,
        producer_run_id=identity.run_id,
        producer_handoff_ref=None,
        supersedes_decision_id=original.decision_id,
        created_at=datetime.now(UTC),
    )
    env = value["decision_env"]
    repo.append(newer, actor=actor, event=audit(env, newer, actor_ref=value["access"].actor_id))
    repo.select(
        newer,
        actor=actor,
        expected_head_version=1,
        expected_subject_version=1,
        expected_stop_epoch=0,
        event=audit(env, newer, selection=True, actor_ref=value["access"].actor_id),
    )
    alias = confirm(value, idempotency_key="confirm:after-progress")
    assert alias.outcomes == first.outcomes
    assert alias.command_receipt_id != first.command_receipt_id
    assert repo.selected(
        scope=scope,
        actor=actor,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=outcome.case_id,
    ) == (2, newer)


def _add_item(value, item_index, **payload_changes):
    """Bind one more draft of the same message to its own run, plan and audit event."""
    second = replace(
        value["draft"],
        intent_id=str(uuid4()),
        item_index=item_index,
        payload=replace(value["draft"].payload, **payload_changes),
    )
    identity = replace(
        value["identity"],
        run_id=str(uuid4()),
        authority_context={
            "manager_subject_kind": "intent_draft",
            "manager_subject_id": second.intent_id,
            "manager_draft_preview_hash": intent_preview_hash(second),
        },
    )
    value["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,run_version,"
        "runtime_identity,policy_snapshot,snapshot_schema_version) "
        "VALUES (%s,%s,%s,'mon03','completed',0,%s,%s,4)",
        (
            identity.run_id,
            identity.tenant_id,
            identity.store_id,
            Jsonb(asdict(identity)),
            Jsonb(asdict(value["decision_env"]["policy"])),
        ),
    )
    action = replace(
        value["initial"],
        decision_id=str(uuid4()),
        subject_id=second.intent_id,
        producer_run_id=identity.run_id,
    )
    return second, action, audit(value["decision_env"], action, actor_ref=value["access"].actor_id)


def _publish_with(value, items):
    publish(
        value,
        drafts=(value["draft"], *(draft for draft, _, _ in items)),
        decisions=(value["initial"], *(action for _, action, _ in items)),
        events=(value["event"], *(event for _, _, event in items)),
    )
    acceptance_repository(value)
    return tuple(
        ManagerIntentReview(
            d.intent_id, d.version, d.version, intent_preview_hash(d), d.payload.target_refs
        )
        for d in (value["draft"], *(draft for draft, _, _ in items))
    )


def _count(value, table):
    return value["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"]


def test_batch_accepts_task_and_preserves_question_as_unaccepted(interpretation):
    value = interpretation
    reviews = _publish_with(value, [_add_item(value, 1, kind=ManagerIntentKind.QUESTION)])
    receipt = confirm(value, reviews=reviews)
    assert [o.status for o in receipt.outcomes] == [
        IntentAcceptanceStatus.ACCEPTED,
        IntentAcceptanceStatus.NEEDS_REVIEW,
    ]
    assert confirm(value, reviews=reviews) == receipt
    assert (
        value["admin"].execute("SELECT count(*) n FROM agent_accepted_intent_links").fetchone()["n"]
        == 1
    )


def _three_task_reviews(value):
    items = [
        _add_item(value, index, work_summary=summary)
        for index, summary in (
            (1, "재고 부족 품목을 확인합니다."),
            (2, "이번 주 근무표를 확인합니다."),
        )
    ]
    return _publish_with(value, items)


def test_three_task_batch_accepts_three_cases_once(interpretation):
    value = interpretation
    reviews = _three_task_reviews(value)
    before = _count(value, "manager_cases")
    receipt = confirm(value, reviews=reviews)
    assert [o.status for o in receipt.outcomes] == [IntentAcceptanceStatus.ACCEPTED] * 3
    assert len({o.case_id for o in receipt.outcomes}) == 3
    assert confirm(value, reviews=reviews) == receipt
    assert _count(value, "manager_cases") == before + 3
    assert _count(value, "agent_accepted_intent_snapshots") == 3
    assert _count(value, "agent_accepted_intent_links") == 3


def test_one_stale_item_does_not_block_the_other_two(interpretation):
    value = interpretation
    reviews = list(_three_task_reviews(value))
    reviews[1] = replace(reviews[1], preview_hash=sha256(b"stale review").hexdigest())
    before = _count(value, "manager_cases")
    receipt = confirm(value, reviews=tuple(reviews))
    assert [o.status for o in receipt.outcomes] == [
        IntentAcceptanceStatus.ACCEPTED,
        IntentAcceptanceStatus.NEEDS_REVIEW,
        IntentAcceptanceStatus.ACCEPTED,
    ]
    assert receipt.outcomes[1].case_id is None
    assert _count(value, "manager_cases") == before + 2
    assert _count(value, "agent_accepted_intent_snapshots") == 2
