"""K08-C actual app-role contracts. Written during source freeze; not executed yet.

Controlled mon03 producers exercise SQL ownership, not mgr01 model quality or
the correction UI. Every candidate has its own live private claim and run/hash.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from hashlib import sha256
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerIntentDismissRequest,
    ManagerIntentReview,
)
from src.domain.entities.manager_intent_family import (
    ManagerIntentCorrectionRequest,
    ManagerIntentFamilyAdoption,
    family_preview_hash,
)
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionSubjectKind
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, PermissionDenied
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_intent_acceptance_repository import (
    PostgresManagerIntentAcceptanceRepository,
)
from src.infrastructure.persistence.manager_intent_family_repository import (
    PostgresManagerIntentFamilyRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_decisions_pg import audit, decision
from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_intent_publication_pg import interpretation as interpretation
from test.integration.test_manager_intent_publication_pg import publish
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_processing_pg import result

pytestmark = pytest.mark.integration


@pytest.fixture
def families(interpretation):
    value = interpretation
    publish(value)
    value["accept"] = PostgresManagerIntentAcceptanceRepository(
        value["intents"],
        PostgresManagerCaseRepository(value["app"]),
        retention_policy_ref="retention:synthetic-operational",
        retention_seconds=86400,
    )
    value["families"] = PostgresManagerIntentFamilyRepository(
        value["intents"], acceptance=value["accept"]
    )
    return value


def correction(value, *, key="correction:one", request=None):
    original = value["draft"]
    convo = value["repo"].load(original.conversation_id, value["access"], now=datetime.now(UTC))
    family = value["families"].get(original.intent_id, value["access"], now=datetime.now(UTC))
    request = request or ManagerIntentCorrectionRequest(
        original.intent_id,
        family.logical_version if family else 1,
        family.head_intent_id if family else original.intent_id,
        family.head_preview_hash if family else intent_preview_hash(original),
        convo.version,
        str(uuid4()),
        original.payload.scope.store_id,
        date(2026, 10, 4),
        original.payload.target_refs,
        "해당 영업일 공고 조건과 누락된 자료를 검토합니다.",
    )
    receipt = value["families"].prepare_correction(
        request, value["access"], idempotency_key=key, now=datetime.now(UTC)
    )
    return receipt, request


def candidate(value, receipt):
    source = value["repo"].messages(
        value["draft"].conversation_id,
        value["access"],
        now=datetime.now(UTC),
        after_sequence=receipt.source.sequence - 1,
        high_watermark=receipt.source.sequence,
        limit=1,
    )[0]
    claim = value["processing"].claim(
        source.message_id,
        value["access"],
        owner="correction-worker",
        now=datetime.now(UTC),
        lease_seconds=30,
        max_attempts=3,
    )
    now = datetime.now(UTC)
    draft = replace(
        value["draft"],
        intent_id=str(uuid4()),
        source_message_id=source.message_id,
        source_claim_generation=claim.claim_generation,
        created_at=now,
        expires_at=receipt.family.expires_at,
        payload=replace(
            value["draft"].payload,
            objective_ref=source.content.body_ref,
            work_summary="정정한 영업일의 공고 자료를 검토합니다.",
            basis=(
                ManagerActionBasis(
                    f"manager-message:{source.message_id}",
                    source.sequence,
                    source.created_at,
                    receipt.source.expires_at,
                ),
            ),
        ),
    )
    identity = replace(
        value["identity"],
        run_id=str(uuid4()),
        authority_context={
            "manager_subject_kind": "intent_draft",
            "manager_subject_id": draft.intent_id,
            "manager_draft_preview_hash": intent_preview_hash(draft),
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
    action = decision(
        value["decision_env"],
        scope=draft.payload.scope,
        subject_kind=NextActionSubjectKind.INTENT_DRAFT,
        subject_id=draft.intent_id,
        producer_run_id=identity.run_id,
        basis=draft.payload.basis,
        arguments_hash=sha256(b"{}").hexdigest(),
    )
    event = audit(
        value["decision_env"],
        action,
        actor_ref=value["access"].actor_id,
        correlation_ref=f"intent_draft:{draft.intent_id}",
    )
    return draft, action, event


def publish_candidate(value, proposal, **changes):
    draft, action, event = proposal
    args = dict(
        drafts=(draft,),
        decisions=(action,),
        events=(event,),
        result=result(value),
        access=value["access"],
        processor_owner="correction-worker",
        expected_generation=draft.source_claim_generation,
        now=datetime.now(UTC),
    )
    args.update(changes)
    return value["intents"].publish(**args)


def adoption(value, receipt, draft):
    family = value["families"].get(draft.intent_id, value["access"], now=datetime.now(UTC))
    return ManagerIntentFamilyAdoption(
        family.family_id,
        family.logical_version,
        family.head_intent_id,
        family.head_preview_hash,
        family_preview_hash(family),
        draft.intent_id,
        intent_preview_hash(draft),
    )


def confirm(value, draft, *, key):
    return value["accept"].confirm(
        (
            ManagerIntentReview(
                draft.intent_id, 1, 1, intent_preview_hash(draft), draft.payload.target_refs
            ),
        ),
        value["access"],
        idempotency_key=key,
    )


def test_pending_source_reservation_and_preparation_replay_are_one_atomic_intake(families):
    value = families
    receipt, request = correction(value)
    replay = value["families"].prepare_correction(
        request, value["access"], idempotency_key="correction:one", now=datetime.now(UTC)
    )
    assert replay == receipt
    row = (
        value["admin"]
        .execute(
            "SELECT p.status,r.source_witness FROM agent_message_processing p "
            "JOIN agent_intent_correction_reservations r ON r.tenant_id=p.tenant_id "
            "AND r.source_message_id=p.message_id "
            "WHERE p.message_id=%s",
            (receipt.source.message_id,),
        )
        .fetchone()
    )
    assert (
        row["status"] == "pending"
        and row["source_witness"]["content_sha256"] == receipt.source.content_sha256
    )
    assert receipt.source.expires_at <= value["draft"].expires_at
    assert (
        value["families"]
        .get(value["draft"].intent_id, value["access"], now=datetime.now(UTC))
        .logical_version
        == 1
    )


def test_own_v1_run_and_atomic_link_then_human_adopt_then_existing_confirm(families):
    value = families
    receipt, _ = correction(value)
    proposal = candidate(value, receipt)
    draft = publish_candidate(value, proposal)[0]
    assert draft.version == 1 and proposal[1].producer_run_id != value["initial"].producer_run_id
    before = confirm(value, draft, key="candidate:before-adoption")
    assert before.outcomes[0].status is IntentAcceptanceStatus.NEEDS_REVIEW
    request = adoption(value, receipt, draft)
    selected = value["families"].adopt(
        request, value["access"], idempotency_key="adopt:one", now=datetime.now(UTC)
    )
    assert selected.logical_version == 2
    assert (
        confirm(value, value["draft"], key="old:direct").outcomes[0].status
        is IntentAcceptanceStatus.NEEDS_REVIEW
    )
    accepted = confirm(value, draft, key="current:confirm")
    assert accepted.outcomes[0].status is IntentAcceptanceStatus.ACCEPTED
    assert confirm(value, draft, key="current:confirm") == accepted
    assert (
        confirm(value, draft, key="current:new-alias").outcomes[0].snapshot_id
        == accepted.outcomes[0].snapshot_id
    )
    provenance = (
        value["admin"]
        .execute(
            "SELECT * FROM agent_accepted_intent_family_provenance WHERE snapshot_id=%s",
            (accepted.outcomes[0].snapshot_id,),
        )
        .fetchone()
    )
    assert (
        provenance["logical_version"] == 2
        and str(provenance["candidate_intent_id"]) == draft.intent_id
    )
    assert provenance["actual_draft_version"] == 1 and provenance[
        "candidate_preview_hash"
    ] == intent_preview_hash(draft)
    with pytest.raises(IllegalTransition):
        value["families"].adopt(
            replace(request, expected_logical_version=2),
            value["access"],
            idempotency_key="terminal:reopen",
            now=datetime.now(UTC),
        )


def test_publication_exact_replay_still_checks_link_but_never_adopts(families):
    value = families
    receipt, _ = correction(value)
    proposal = candidate(value, receipt)
    answer = result(value)
    first = publish_candidate(value, proposal, result=answer)
    assert (
        publish_candidate(
            value,
            proposal,
            result=answer,
            before_publish=lambda cur: pytest.fail("live-only callback on replay"),
        )
        == first
    )
    assert (
        value["families"]
        .get(first[0].intent_id, value["access"], now=datetime.now(UTC))
        .logical_version
        == 1
    )


def test_candidate_link_failure_rolls_back_publication_and_keeps_live_claim(families, monkeypatch):
    value = families
    receipt, _ = correction(value)
    proposal = candidate(value, receipt)
    import src.infrastructure.persistence.manager_intent_repository as module

    def fail(*args):
        raise ManagerContractConflict("injected link storage failure")

    monkeypatch.setattr(module, "link_family_publication", fail)
    with pytest.raises(ManagerContractConflict):
        publish_candidate(value, proposal)
    assert (
        value["admin"]
        .execute(
            "SELECT count(*) n FROM agent_intent_drafts WHERE intent_id=%s",
            (proposal[0].intent_id,),
        )
        .fetchone()["n"]
        == 0
    )
    assert (
        value["admin"]
        .execute(
            "SELECT status FROM agent_message_processing WHERE message_id=%s",
            (receipt.source.message_id,),
        )
        .fetchone()["status"]
        == "processing"
    )


def test_original_terminal_wins_before_late_correction_publication(families):
    value = families
    receipt, _ = correction(value)
    proposal = candidate(value, receipt)
    assert (
        confirm(value, value["draft"], key="original:first").outcomes[0].status
        is IntentAcceptanceStatus.ACCEPTED
    )
    with pytest.raises(IllegalTransition):
        publish_candidate(value, proposal)
    assert (
        value["admin"]
        .execute(
            "SELECT count(*) n FROM agent_intent_drafts WHERE intent_id=%s",
            (proposal[0].intent_id,),
        )
        .fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("change", ["owner", "store", "hash", "version"])
def test_current_authority_and_exact_head_cas_reject_changed_commands(families, change):
    value = families
    receipt, _ = correction(value)
    draft = publish_candidate(value, candidate(value, receipt))[0]
    request = adoption(value, receipt, draft)
    access = value["access"]
    if change == "owner":
        access = value["other"]
    elif change == "store":
        access = replace(access, authorized_store_ids=frozenset())
    elif change == "hash":
        request = replace(request, candidate_preview_hash="f" * 64)
    else:
        request = replace(request, expected_logical_version=2)
    with pytest.raises((PermissionDenied, ManagerContractConflict)):
        value["families"].adopt(request, access, idempotency_key="invalid", now=datetime.now(UTC))


def test_two_human_tabs_have_one_cas_winner(families):
    value = families
    receipt, _ = correction(value)
    draft = publish_candidate(value, candidate(value, receipt))[0]
    request = adoption(value, receipt, draft)

    def attempt(key):
        try:
            return value["families"].adopt(
                request, value["access"], idempotency_key=key, now=datetime.now(UTC)
            )
        except ManagerContractConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(attempt, ["tab:a", "tab:b"]))
    assert sum(answer is not None for answer in answers) == 1
    assert (
        value["admin"]
        .execute("SELECT count(*) n FROM agent_intent_family_adoptions")
        .fetchone()["n"]
        == 1
    )


def test_superseded_direct_dismiss_is_blocked_and_current_dismiss_is_terminal(families):
    value = families
    receipt, _ = correction(value)
    draft = publish_candidate(value, candidate(value, receipt))[0]
    value["families"].adopt(
        adoption(value, receipt, draft),
        value["access"],
        idempotency_key="adopt",
        now=datetime.now(UTC),
    )
    with pytest.raises(ManagerContractConflict):
        value["accept"].dismiss(
            ManagerIntentDismissRequest(
                value["draft"].intent_id, 1, 1, intent_preview_hash(value["draft"])
            ),
            value["access"],
            idempotency_key="old:dismiss",
        )
    request = ManagerIntentDismissRequest(draft.intent_id, 1, 1, intent_preview_hash(draft))
    first = value["accept"].dismiss(request, value["access"], idempotency_key="current:dismiss")
    assert (
        value["accept"].dismiss(request, value["access"], idempotency_key="current:second-press")
        == first
    )
    assert (
        value["families"].get(draft.intent_id, value["access"], now=datetime.now(UTC)).state.value
        == "dismissed"
    )


@pytest.mark.parametrize("operation", ["update", "delete", "unsigned_writer"])
def test_app_has_no_general_family_mutation_or_guc_only_writer_authority(families, operation):
    value = families
    receipt, _ = correction(value)
    with value["app"]() as conn, conn.transaction():
        GucTenantScope(value["access"].tenant_id, value["access"].actor_id, "owner").apply(conn)
        with pytest.raises(InsufficientPrivilege), conn.transaction():
            if operation == "update":
                conn.execute(
                    "UPDATE agent_intent_families SET logical_version=99 WHERE family_id=%s",
                    (receipt.family.family_id,),
                )
            elif operation == "delete":
                conn.execute(
                    "DELETE FROM agent_intent_families WHERE family_id=%s",
                    (receipt.family.family_id,),
                )
            else:
                conn.execute(
                    "SELECT app.adopt_manager_intent_candidate(%s,%s)",
                    (Jsonb({"payload": {"scope": asdict(value["draft"].payload.scope)}}), "0" * 64),
                )


def test_operational_provenance_has_no_fk_to_private_family_source_or_adoption(families):
    references = (
        families["admin"]
        .execute(
            "SELECT confrelid::regclass::text target FROM pg_constraint "
            "WHERE conrelid='agent_accepted_intent_family_provenance'::regclass AND contype='f'"
        )
        .fetchall()
    )
    assert [row["target"] for row in references] == ["agent_accepted_intent_snapshots"]


def test_mixed_or_multiple_correction_items_publish_nothing(families):
    value = families
    receipt, _ = correction(value)
    proposal = candidate(value, receipt)
    first, action, event = proposal
    second = replace(first, intent_id=str(uuid4()), item_index=1)
    with pytest.raises(ManagerContractConflict):
        publish_candidate(
            value,
            proposal,
            drafts=(first, second),
            decisions=(action, action),
            events=(event, event),
        )
    assert (
        value["admin"]
        .execute(
            "SELECT count(*) n FROM agent_intent_drafts WHERE source_message_id=%s",
            (receipt.source.message_id,),
        )
        .fetchone()["n"]
        == 0
    )


def test_acceptance_later_failure_rolls_back_family_terminal_and_operational_provenance(
    families, monkeypatch
):
    value = families
    before_cases = (
        value["admin"]
        .execute("SELECT tenant_id,case_id FROM manager_cases ORDER BY tenant_id,case_id")
        .fetchall()
    )
    assert before_cases, "the producer fixture already owns its canonical source Case"
    receipt, _ = correction(value)
    draft = publish_candidate(value, candidate(value, receipt))[0]
    value["families"].adopt(
        adoption(value, receipt, draft),
        value["access"],
        idempotency_key="adopt",
        now=datetime.now(UTC),
    )

    def fail(*args, **kwargs):
        raise ManagerContractConflict("injected failure after accepted snapshot/terminal")

    monkeypatch.setattr(value["intents"]._decisions, "select_in_transaction", fail)
    outcome = confirm(value, draft, key="failed:later")
    assert outcome.outcomes[0].status is IntentAcceptanceStatus.NEEDS_REVIEW
    assert (
        value["families"].get(draft.intent_id, value["access"], now=datetime.now(UTC)).state.value
        == "open"
    )
    assert (
        value["admin"]
        .execute("SELECT tenant_id,case_id FROM manager_cases ORDER BY tenant_id,case_id")
        .fetchall()
        == before_cases
    )
    for table in ("agent_accepted_intent_snapshots", "agent_accepted_intent_family_provenance"):
        assert value["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


def test_adoption_racing_original_confirm_never_creates_two_work_items(families):
    from threading import Barrier

    value = families
    before_case_ids = {
        row["case_id"]
        for row in value["admin"].execute("SELECT case_id FROM manager_cases").fetchall()
    }
    assert before_case_ids, "the producer fixture already owns its canonical source Case"
    receipt, _ = correction(value)
    draft = publish_candidate(value, candidate(value, receipt))[0]
    request = adoption(value, receipt, draft)
    barrier = Barrier(2)

    def choose():
        barrier.wait(timeout=5)
        try:
            return value["families"].adopt(
                request, value["access"], idempotency_key="racing:adopt", now=datetime.now(UTC)
            )
        except (ManagerContractConflict, IllegalTransition):
            return None

    def accept_original():
        barrier.wait(timeout=5)
        return confirm(value, value["draft"], key="racing:original")

    with ThreadPoolExecutor(max_workers=2) as pool:
        selected_future = pool.submit(choose)
        accepted_future = pool.submit(accept_original)
        selected, accepted = selected_future.result(timeout=15), accepted_future.result(timeout=15)
    if selected:
        assert accepted.outcomes[0].status is IntentAcceptanceStatus.NEEDS_REVIEW
        assert (
            confirm(value, draft, key="racing:current").outcomes[0].status
            is IntentAcceptanceStatus.ACCEPTED
        )
    else:
        assert accepted.outcomes[0].status is IntentAcceptanceStatus.ACCEPTED
    after_case_ids = {
        row["case_id"]
        for row in value["admin"].execute("SELECT case_id FROM manager_cases").fetchall()
    }
    assert before_case_ids <= after_case_ids
    new_case_ids = after_case_ids - before_case_ids
    assert len(new_case_ids) == 1
    snapshots = (
        value["admin"]
        .execute("SELECT case_id,intent_id FROM agent_accepted_intent_snapshots")
        .fetchall()
    )
    assert len(snapshots) == 1
    assert snapshots[0]["case_id"] in new_case_ids
    assert str(snapshots[0]["intent_id"]) == (
        draft.intent_id if selected else value["draft"].intent_id
    )


def test_candidate_prepared_for_superseded_head_requires_new_preparation(families):
    value = families
    first, _ = correction(value, key="correction:first")
    second, _ = correction(value, key="correction:second")
    first_proposal, second_proposal = candidate(value, first), candidate(value, second)
    chosen = publish_candidate(value, first_proposal)[0]
    stale = publish_candidate(value, second_proposal)[0]
    value["families"].adopt(
        adoption(value, first, chosen),
        value["access"],
        idempotency_key="adopt:first",
        now=datetime.now(UTC),
    )
    with pytest.raises(ManagerContractConflict):
        value["families"].adopt(
            adoption(value, second, stale),
            value["access"],
            idempotency_key="adopt:stale-with-refreshed-cas",
            now=datetime.now(UTC),
        )
