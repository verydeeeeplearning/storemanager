"""PLAN68 U04: explicit non-acceptance of one private draft, under the confirm write fence."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    IntentReviewState,
    ManagerIntentDismissRequest,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_intent_acceptance_pg import acceptance as acceptance
from test.integration.test_manager_intent_acceptance_pg import confirm
from test.integration.test_manager_intent_publication_pg import interpretation as interpretation
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


def request(value, **changes):
    d = value["draft"]
    args = dict(
        intent_id=d.intent_id,
        draft_version=d.version,
        expected_version=d.version,
        preview_hash=intent_preview_hash(d),
    )
    args.update(changes)
    return ManagerIntentDismissRequest(**args)


def dismiss(value, *, key="dismiss:synthetic-one", access=None, **changes):
    return value["accept"].dismiss(
        request(value, **changes), access or value["access"], idempotency_key=key
    )


def count(value, table, intent_id):
    return (
        value["admin"]
        .execute(f"SELECT count(*) n FROM {table} WHERE intent_id=%s", (intent_id,))
        .fetchone()["n"]
    )


def test_dismiss_replays_same_key_with_original_record_and_one_row(acceptance):
    value = acceptance
    first = dismiss(value)
    assert dismiss(value) == first
    assert first.intent_id == value["draft"].intent_id
    assert count(value, "agent_intent_dismissals", first.intent_id) == 1


def test_same_key_with_different_body_conflicts(acceptance):
    value = acceptance
    dismiss(value)
    with pytest.raises(ManagerContractConflict):
        dismiss(value, preview_hash="f" * 64)


def test_a_new_key_for_the_same_draft_converges_on_the_first_dismissal(acceptance):
    value = acceptance
    first = dismiss(value)
    assert dismiss(value, key="dismiss:synthetic-two") == first
    assert count(value, "agent_intent_dismissals", first.intent_id) == 1


@pytest.mark.parametrize("change", [dict(expected_version=2), dict(preview_hash="a" * 64)])
def test_stale_review_cannot_be_dismissed(acceptance, change):
    value = acceptance
    with pytest.raises(ManagerContractConflict):
        dismiss(value, **change)
    assert count(value, "agent_intent_dismissals", value["draft"].intent_id) == 0


def test_dismissed_intent_confirm_reports_dismissed_without_case_or_snapshot(acceptance):
    value = acceptance
    before = value["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"]
    dismiss(value)
    receipt = confirm(value)
    (outcome,) = receipt.outcomes
    assert outcome.status is IntentAcceptanceStatus.NEEDS_REVIEW
    assert outcome.reason_code == "intent_dismissed"
    assert outcome.case_id is None and outcome.snapshot_id is None
    assert count(value, "agent_accepted_intent_snapshots", value["draft"].intent_id) == 0
    after = value["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"]
    assert after == before


def test_accepted_intent_cannot_be_dismissed(acceptance):
    value = acceptance
    assert confirm(value).outcomes[0].status is IntentAcceptanceStatus.ACCEPTED
    with pytest.raises(IllegalTransition):
        dismiss(value)
    assert count(value, "agent_intent_dismissals", value["draft"].intent_id) == 0


def test_other_owner_cannot_dismiss_or_see_the_dismissal(acceptance):
    value = acceptance
    with pytest.raises(PermissionDenied):
        dismiss(value, access=value["other"])
    dismiss(value)

    def visible(access):
        with value["app"]() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            return conn.execute("SELECT count(*) FROM agent_intent_dismissals").fetchone()[0]

    # Positive control: the owner's app session sees the row the other owner cannot.
    assert (visible(value["access"]), visible(value["other"])) == (1, 0)


def test_dismissal_state_is_restored_by_a_fresh_review_read(acceptance):
    value = acceptance
    draft = value["draft"]
    (open_item,) = value["intents"].review_drafts(
        draft.source_message_id, value["access"], now=draft.created_at
    )
    assert open_item.state is IntentReviewState.OPEN and open_item.dismissed_at is None
    # This draft has no work-evidence basis, so no business date is invented for the card.
    assert open_item.business_date is None
    record = dismiss(value)
    (item,) = value["intents"].review_drafts(
        draft.source_message_id, value["access"], now=draft.created_at
    )
    assert item.draft == open_item.draft
    assert item.state is IntentReviewState.DISMISSED
    assert item.dismissed_at == record.dismissed_at


def test_dismissal_rows_are_append_only(acceptance):
    value = acceptance
    record = dismiss(value)
    for statement in (
        "UPDATE agent_intent_dismissals SET idempotency_key='rewritten' WHERE intent_id=%s",
        "DELETE FROM agent_intent_dismissals WHERE intent_id=%s",
    ):
        with pytest.raises(InsufficientPrivilege):
            value["admin"].execute(statement, (record.intent_id,))
    assert count(value, "agent_intent_dismissals", record.intent_id) == 1


def test_concurrent_confirm_and_dismiss_settle_to_exactly_one_state(acceptance):
    value = acceptance

    def run_confirm():
        return confirm(value).outcomes[0].status

    def run_dismiss():
        try:
            return dismiss(value)
        except IllegalTransition:
            return "accepted-first"

    with ThreadPoolExecutor(max_workers=2) as pool:
        confirmed, dismissed = pool.submit(run_confirm), pool.submit(run_dismiss)
        status, outcome = confirmed.result(), dismissed.result()
    intent = value["draft"].intent_id
    snapshots = count(value, "agent_accepted_intent_snapshots", intent)
    dismissals = count(value, "agent_intent_dismissals", intent)
    assert (snapshots, dismissals) in {(1, 0), (0, 1)}
    if snapshots:
        assert status is IntentAcceptanceStatus.ACCEPTED and outcome == "accepted-first"
    else:
        assert status is IntentAcceptanceStatus.NEEDS_REVIEW


def test_writer_cannot_snapshot_a_dismissed_intent_even_bypassing_the_repository(
    acceptance, admin_conn_factory
):
    """0144 DEFINER trigger: the writer role's RLS cannot hide the dismissal from the guard."""
    value = acceptance
    record = dismiss(value)
    tenant = value["access"].tenant_id
    assert count(value, "agent_intent_dismissals", record.intent_id) == 1

    def raw_snapshot(intent_id):
        conn = admin_conn_factory()
        try:
            # Preserve the hidden private row: tenant scope, without an owner JWT.
            GucTenantScope(tenant).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"{tenant}:intent-confirm",),
                )
                cur.execute("SET ROLE manager_decision_writer")
                cur.execute(
                    "SELECT current_user,rolsuper,rolbypassrls,app.current_tenant_id()::text,"
                    "app.current_actor_id(),NULLIF(current_setting('request.jwt.claims',true),'') "
                    "FROM pg_roles WHERE rolname=current_user"
                )
                assert cur.fetchone() == (
                    "manager_decision_writer",
                    False,
                    False,
                    tenant,
                    None,
                    None,
                )
                cur.execute(
                    "SELECT count(*) FROM agent_intent_dismissals "
                    "WHERE tenant_id=%s AND intent_id=%s",
                    (tenant, record.intent_id),
                )
                assert cur.fetchone()[0] == 0
                cur.execute(
                    "INSERT INTO agent_accepted_intent_snapshots(tenant_id,intent_id) "
                    "VALUES (%s,%s)",
                    (tenant, intent_id),
                )
        finally:
            conn.rollback()
            conn.close()

    with pytest.raises(InsufficientPrivilege, match="dismissed intent cannot become accepted"):
        raw_snapshot(record.intent_id)
    # Control: an undismissed intent fails later for another reason, not the dismissal guard.
    with pytest.raises(Exception) as other:
        raw_snapshot(str(uuid4()))
    assert "dismissed intent" not in str(other.value)
    assert "intent writer requires its existing tenant fence" not in str(other.value)


@pytest.mark.parametrize(
    "change",
    [dict(preview_hash="f" * 64), dict(draft_version=2), dict(owner="other")],
)
def test_raw_dismissal_must_bind_the_owners_exact_current_review(acceptance, change):
    value = acceptance
    d = value["draft"]
    access = value["access"]
    row = dict(
        preview_hash=intent_preview_hash(d),
        draft_version=d.version,
        owner=access.actor_id,
    )
    if change.get("owner") == "other":
        change = dict(owner=value["other"].actor_id)
    row.update(change)

    def insert(values):
        with value["app"]() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"{access.tenant_id}:intent-confirm",),
                )
                cur.execute(
                    "INSERT INTO agent_intent_dismissals(tenant_id,intent_id,draft_version,"
                    "preview_hash,owner_actor_id,dismissal_id,idempotency_key,request_hash) "
                    "VALUES (%s,%s,%s,%s,%s,%s,'raw-key',%s)",
                    (
                        access.tenant_id,
                        d.intent_id,
                        values["draft_version"],
                        values["preview_hash"],
                        values["owner"],
                        str(uuid4()),
                        "e" * 64,
                    ),
                )

    with pytest.raises(
        InsufficientPrivilege, match="intent dismissal requires the exact current private review"
    ):
        insert(row)
    assert count(value, "agent_intent_dismissals", d.intent_id) == 0
    # Positive control: the exact current review by its owner is accepted.
    insert(
        dict(preview_hash=intent_preview_hash(d), draft_version=d.version, owner=access.actor_id)
    )
    assert count(value, "agent_intent_dismissals", d.intent_id) == 1


def test_confirm_replay_after_dismissal_returns_the_same_receipt(acceptance):
    value = acceptance
    dismiss(value)
    first = confirm(value)
    assert first.outcomes[0].reason_code == "intent_dismissed"
    assert confirm(value) == first
