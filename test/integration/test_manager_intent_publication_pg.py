"""Live claim -> private draft + initial decision + result commit, with no accepted work."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    ManagerIntentPayload,
    intent_preview_hash,
)
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionSubjectKind
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.persistence.manager_intent_repository import PostgresManagerIntentRepository

from test.builders import make_identity
from test.integration.test_manager_decisions_pg import audit, decision
from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_message_processing_pg import claim, result
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


@pytest.fixture
def interpretation(env, decision_env):
    value = env
    assert claim(value).claim_generation == 1
    now = datetime.now(UTC)
    tenant, store = value["conversation"].tenant_id, value["conversation"].store_ids[0]
    source = value["repo"].messages(
        value["conversation"].conversation_id,
        value["access"],
        now=now,
        after_sequence=0,
        high_watermark=value["message"].sequence,
        limit=20,
    )[0]
    policy = decision_env["policy"]
    draft = ManagerIntentDraft(
        str(uuid4()),
        value["conversation"].conversation_id,
        value["message"].message_id,
        value["access"].actor_id,
        0,
        1,
        1,
        ManagerIntentPayload(
            ManagerIntentKind.TASK,
            ManagerWorkScope(tenant, store),
            "F06",
            "mon03",
            source.content.body_ref,
            (f"store:{store}",),
            (
                ManagerActionBasis(
                    f"manager-message:{source.message_id}",
                    1,
                    source.created_at,
                    now + timedelta(minutes=10),
                ),
            ),
            (),
            None,
            ResponsibilityPolicyBinding(
                policy.delegation_policy_ref,
                policy.delegation_policy_version,
                policy.delegation_policy_hash,
            ),
            policy.compiled_authorization_digest,
            "공고 조건과 누락된 자료를 검토합니다.",
            CompletionContract(required_facts=frozenset({"result:reviewed_assessment"})),
            f"manager-observation:{store}:F06",
            tool_arguments={},
        ),
        now,
        now + timedelta(minutes=10),
    )
    identity = make_identity(
        tenant_id=tenant,
        store_id=store,
        actor_id=value["access"].actor_id,
        actor_role="owner",
        run_id=str(uuid4()),
        model_name="deepseek-v4-flash",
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
        (identity.run_id, tenant, store, Jsonb(asdict(identity)), Jsonb(asdict(policy))),
    )
    action = decision(
        decision_env,
        scope=draft.payload.scope,
        subject_kind=NextActionSubjectKind.INTENT_DRAFT,
        subject_id=draft.intent_id,
        producer_run_id=identity.run_id,
        basis=draft.payload.basis,
        arguments_hash=sha256(b"{}").hexdigest(),
    )
    event = audit(
        decision_env,
        action,
        actor_ref=value["access"].actor_id,
        correlation_ref=f"intent_draft:{draft.intent_id}",
    )
    value.update(
        draft=draft,
        initial=action,
        event=event,
        result=result(value),
        intents=PostgresManagerIntentRepository(value["processing"], decision_env["decision_repo"]),
        identity=identity,
        decision_env=decision_env,
    )
    return value


def publish(value, **changes):
    args = dict(
        drafts=(value["draft"],),
        decisions=(value["initial"],),
        events=(value["event"],),
        result=value["result"],
        access=value["access"],
        processor_owner="worker-one",
        expected_generation=1,
        now=datetime.now(UTC),
    )
    args.update(changes)
    return value["intents"].publish(**args)


def test_atomic_publication_and_restart_restore_original_ids_without_accepted_work(interpretation):
    value = interpretation
    before = value["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"]
    assert publish(value) == (value["draft"],)
    assert publish(value) == (value["draft"],)
    fresh = PostgresManagerIntentRepository(value["processing"], value["intents"]._decisions)
    assert fresh.for_message(
        value["message"].message_id, value["access"], now=datetime.now(UTC)
    ) == (value["draft"],)
    assert value["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == before


def test_publication_failure_rolls_back_draft_decision_and_result(interpretation):
    value = interpretation
    wrong = replace(value["result"], sequence=value["result"].sequence + 1)
    with pytest.raises(InvalidValue):
        publish(value, result=wrong)
    for table in ("agent_intent_drafts", "agent_intent_publications", "agent_action_decisions"):
        assert value["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


def test_other_tenant_owner_cannot_read_private_draft(interpretation):
    value = interpretation
    publish(value)
    assert (
        value["intents"].get(value["draft"].intent_id, value["other"], now=datetime.now(UTC))
        is None
    )


def test_rebound_publication_payload_conflicts(interpretation):
    value = interpretation
    publish(value)
    with pytest.raises(ManagerContractConflict):
        publish(
            value,
            drafts=(
                replace(
                    value["draft"],
                    payload=replace(
                        value["draft"].payload, due_at=datetime.now(UTC) + timedelta(days=1)
                    ),
                ),
            ),
        )


def test_stale_claim_cannot_publish_any_partial_interpretation(interpretation):
    value = interpretation
    with pytest.raises(IllegalTransition):
        publish(value, expected_generation=2)
    assert value["admin"].execute("SELECT count(*) n FROM agent_intent_drafts").fetchone()["n"] == 0


def test_two_publishers_commit_one_original_interpretation(interpretation):
    value = interpretation
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: publish(value), range(2))) == [(value["draft"],)] * 2
    assert (
        value["admin"].execute("SELECT count(*) n FROM agent_intent_publications").fetchone()["n"]
        == 1
    )


def test_current_membership_revocation_blocks_get_and_replay(interpretation):
    value = interpretation
    publish(value)
    value["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (value["access"].actor_id,),
    )
    with pytest.raises(PermissionDenied):
        value["intents"].get(value["draft"].intent_id, value["access"], now=datetime.now(UTC))
    with pytest.raises(PermissionDenied):
        publish(value)


def test_initial_producer_binds_original_review_hash(interpretation):
    value = interpretation
    changed = replace(
        value["draft"],
        payload=replace(value["draft"].payload, due_at=datetime.now(UTC) + timedelta(days=1)),
    )
    with pytest.raises(ManagerContractConflict):
        publish(value, drafts=(changed,))
    assert value["admin"].execute("SELECT count(*) n FROM agent_intent_drafts").fetchone()["n"] == 0


def test_initial_decision_is_private_and_cannot_be_selected_for_dispatch(interpretation):
    value = interpretation
    publish(value)
    decisions = value["intents"]._decisions
    scope = value["draft"].payload.scope
    other = value["other"]
    other_actor = decisions._access.resolve_human(
        ProductIdentity(other.tenant_id, other.actor_id, other.role), scope=scope
    )
    assert decisions.get(value["initial"].decision_id, scope=scope, actor=other_actor) is None
    actor = decisions._access.resolve_human(
        ProductIdentity(value["access"].tenant_id, value["access"].actor_id, value["access"].role),
        scope=scope,
    )
    with pytest.raises(PermissionDenied):
        decisions.select(
            value["initial"],
            actor=actor,
            expected_head_version=0,
            expected_subject_version=1,
            expected_stop_epoch=0,
            event=audit(
                value["decision_env"],
                value["initial"],
                selection=True,
                actor_ref=value["access"].actor_id,
            ),
        )
    assert value["admin"].execute("SELECT count(*) n FROM agent_action_heads").fetchone()["n"] == 0


def test_task_and_question_items_publish_independently_identifiable_drafts(interpretation):
    value = interpretation
    second = replace(
        value["draft"],
        intent_id=str(uuid4()),
        item_index=1,
        payload=replace(value["draft"].payload, kind=ManagerIntentKind.QUESTION),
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
    event = audit(value["decision_env"], action, actor_ref=value["access"].actor_id)
    assert publish(
        value,
        drafts=(value["draft"], second),
        decisions=(value["initial"], action),
        events=(value["event"], event),
    ) == (value["draft"], second)
    assert value["intents"].for_message(
        value["message"].message_id, value["access"], now=datetime.now(UTC)
    ) == (value["draft"], second)


@pytest.mark.parametrize("completed", [False, True])
def test_raw_publication_marker_cannot_poison_original_source(interpretation, completed):
    value = interpretation
    result_id = value["message"].message_id
    if completed:
        value["processing"].complete(
            value["message"].message_id,
            value["access"],
            value["result"],
            owner="worker-one",
            expected_generation=1,
            now=datetime.now(UTC),
        )
        result_id = value["result"].message_id
    with pytest.raises(ForeignKeyViolation), value["processing"]._session(value["access"]) as cur:
        cur.execute(
            "INSERT INTO agent_intent_publications(tenant_id,source_message_id,conversation_id,"
            "owner_actor_id,result_message_id,claim_generation,processor_owner,request_hash) "
            "VALUES (%s,%s,%s,%s,%s,1,'worker-one',%s)",
            (
                value["access"].tenant_id,
                value["message"].message_id,
                value["conversation"].conversation_id,
                value["access"].actor_id,
                result_id,
                "f" * 64,
            ),
        )
    assert (
        value["admin"].execute("SELECT count(*) n FROM agent_intent_publications").fetchone()["n"]
        == 0
    )
    if not completed:
        assert publish(value) == (value["draft"],)


def test_expired_publication_replay_requires_fresh_review(interpretation):
    from time import monotonic, sleep

    value = interpretation
    draft = replace(value["draft"], expires_at=datetime.now(UTC) + timedelta(seconds=1))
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
    action = replace(value["initial"], producer_run_id=identity.run_id)
    event = audit(value["decision_env"], action, actor_ref=value["access"].actor_id)
    value.update(draft=draft, initial=action, event=event)
    publish(value)
    until = monotonic() + 5
    while monotonic() < until:
        expired = (
            value["admin"]
            .execute(
                "SELECT expires_at<=statement_timestamp() expired FROM agent_intent_drafts "
                "WHERE intent_id=%s",
                (draft.intent_id,),
            )
            .fetchone()["expired"]
        )
        if expired:
            break
        sleep(0.02)
    assert expired
    assert value["intents"].get(draft.intent_id, value["access"], now=datetime.now(UTC)) is None
    with pytest.raises(ManagerContractConflict, match="expired"):
        publish(value)
