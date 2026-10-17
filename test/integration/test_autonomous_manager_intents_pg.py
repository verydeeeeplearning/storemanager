"""Real producer -> private review -> one atomic goal/Case acceptance, without decisions."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import (
    ManagerAgentAcceptedIntentSnapshot,
    ManagerIntentDismissRequest,
    ManagerIntentReview,
)
from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied, RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.manager_agent_policy import compile_manager_internal_authority
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.infrastructure.kernel.policy_hook import TOOL_SPECS
from src.infrastructure.persistence.autonomous_manager_intents import (
    PostgresAutonomousManagerIntents,
)
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.builders import make_policy
from test.integration.test_manager_agent_publication_pg import live_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = pytest.mark.integration


@pytest.fixture
def proposed_env(wakeups, env, monkeypatch):
    specs = [TOOL_SPECS[name] for name in MANAGER_AGENT_TOOL_NAMES]
    state = {"specs": specs}

    def policy(_cursor, identity, **_kwargs):
        authority = compile_manager_internal_authority(identity, state["specs"])
        return make_policy(
            tenant_id=env["access"].tenant_id,
            allowed_tools={spec.name: spec.action_risk_tier.value for spec in state["specs"]},
            budget_caps={
                "max_turns": 40,
                "step_budget": 400,
                "max_input_tokens": 20_000,
                "max_output_tokens": 20_000,
                "max_cost_krw": 10_000,
                "max_no_progress_turns": 20,
                "max_repeated_tool_calls": 30,
            },
            **asdict(authority),
        )

    monkeypatch.setattr(wakeups._runs._policy_provider, "snapshot_from_cursor", policy)
    ctx = live_context(wakeups, env)
    env["admin"].execute("UPDATE stores SET onboarding_state='STORE_ACTIVE'")
    env["admin"].execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), env["access"].tenant_id),
    )
    env["admin"].execute(
        "INSERT INTO watch_source_health(source_id,last_success_at) VALUES ('bizinfo',now())"
    )
    cases = PostgresManagerCaseRepository(env["app"])
    repository = PostgresAutonomousManagerIntents(
        wakeups,
        sources=PostgresManagerWorkSources(env["app"], expected_grant_sources=("bizinfo",)),
        cases=cases,
        current_policy=lambda cur, context: policy(cur, context.identity),
        retention_policy_ref="retention:accepted-manager-work-v1",
        retention_seconds=14 * 86400,
    )
    return repository, ctx, env, state, cases


def propose(value, *, items=None, title=None, call_id="draft-one"):
    repository, ctx, env, _, _ = value
    return repository.propose(
        ctx,
        env["access"],
        declarations=items
        or (AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", "지원사업 확인"),),
        goal_title=title,
        tool_call_id=call_id,
    )


def reviews(proposal):
    return tuple(
        ManagerIntentReview(
            draft.intent_id,
            draft.version,
            draft.version,
            intent_preview_hash(draft),
            draft.payload.target_refs,
        )
        for draft in proposal.drafts
    )


def test_korean_source_is_stored_once_with_exact_canonical_bytes_and_survives_acceptance(
    proposed_env, monkeypatch
):
    repository, _, env, _, _ = proposed_env
    original = repository._sources.read_from_cursor

    def observed(*args, **kwargs):
        projection = original(*args, **kwargs)
        projection["data"]["synthetic_evidence"] = "원천" * 1300
        return projection

    monkeypatch.setattr(repository._sources, "read_from_cursor", observed)
    result = propose(proposed_env)
    arguments = result.drafts[0].payload.tool_arguments
    assert "source_projection" not in arguments
    assert (
        json.loads(arguments["source_projection_json"])["data"]["synthetic_evidence"]
        == "원천" * 1300
    )
    assert len(json.dumps(arguments, ensure_ascii=False, separators=(",", ":")).encode()) <= 16384
    receipt = repository.confirm(reviews(result), env["access"], idempotency_key="source-once")
    assert len(receipt.outcomes) == 1


def test_historical_dual_source_representation_still_requires_equal_content(
    proposed_env, monkeypatch
):
    repository, _, env, _, _ = proposed_env
    original = repository._draft

    def legacy(*args, **kwargs):
        draft = original(*args, **kwargs)
        arguments = dict(draft.payload.tool_arguments)
        arguments["source_projection"] = json.loads(arguments["source_projection_json"])
        return replace(draft, payload=replace(draft.payload, tool_arguments=arguments))

    monkeypatch.setattr(repository, "_draft", legacy)
    proposal = propose(proposed_env)
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key="legacy-source")
    assert len(receipt.outcomes) == 1


def count(env, table):
    # Tables are test-owned constant identifiers, never model or request values.
    return env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"]


def test_proposal_replays_exact_source_run_call_and_never_creates_case_or_decision(proposed_env):
    repository, ctx, env, _, _ = proposed_env
    first = propose(proposed_env)
    assert propose(proposed_env) == first
    draft = first.drafts[0]
    assert draft.producer_run_id == ctx.identity.run_id and draft.producer_run_version == 1
    assert repository.get(draft.intent_id, env["access"], now=datetime.now(UTC)) == draft
    assert (
        repository.review_drafts(env["message"].message_id, env["access"], now=datetime.now(UTC))[
            0
        ].draft
        == draft
    )
    assert (
        json.loads(draft.payload.tool_arguments["source_projection_json"])["coverage"] == "complete"
    )
    assert count(env, "manager_cases") == 0
    assert_decision_ledger_absent(env["admin"])
    assert count(env, "agent_intent_drafts") == count(env, "agent_manager_intent_proposals") == 1
    with pytest.raises(ManagerContractConflict):
        propose(
            proposed_env,
            items=(AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", "바뀐 업무"),),
        )


def test_multiple_calls_and_proposals_after_answer_keep_same_live_producer_authority(proposed_env):
    _, ctx, env, _, _ = proposed_env
    propose(proposed_env)
    PostgresManagerAgentMessages(proposed_env[0]._wakeups).publish_answer(
        ctx, "검토 초안입니다.", "answer"
    )
    second = propose(proposed_env, call_id="draft-two")
    assert second.drafts[0].item_index == 1
    assert count(env, "agent_intent_drafts") == 2
    assert count(env, "audit_log") >= 3


def test_one_human_command_atomically_accepts_all_goal_declarations_and_real_cases(proposed_env):
    repository, ctx, env, _, _ = proposed_env
    now = datetime.now(UTC) + timedelta(hours=1)
    schedule = ManagerResponsibilitySchedule(
        now, now + timedelta(days=7), 86400, ResponsibilityRestartMode.LATEST_ONLY
    )
    items = (
        AutonomousIntentDeclaration(
            AutonomousIntentKind.TASK, "F06", "신청 준비", completion_conditions=("서류 확인",)
        ),
        AutonomousIntentDeclaration(
            AutonomousIntentKind.RESPONSIBILITY, "F06", "매일 공고 확인", schedule=schedule
        ),
        AutonomousIntentDeclaration(
            AutonomousIntentKind.CHECK, "F06", "신청 응답 확인", due_at=now
        ),
    )
    proposal = propose(proposed_env, items=items, title="이번 지원사업 준비")
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key="accept-one")
    assert (
        repository.confirm(reviews(proposal), env["access"], idempotency_key="accept-one")
        == receipt
    )
    assert len(receipt.outcomes) == 3
    assert all(
        item.decision_id is None
        and item.producer_run_id == ctx.identity.run_id
        and item.goal_id == proposal.goal_id
        for item in receipt.outcomes
    )
    assert count(env, "manager_cases") == count(env, "agent_accepted_intent_snapshots") == 3
    assert count(env, "manager_goals") == count(env, "agent_intent_commands") == 1
    assert_decision_ledger_absent(env["admin"])
    rows = (
        env["admin"]
        .execute("SELECT payload FROM agent_accepted_intent_snapshots ORDER BY item_index")
        .fetchall()
    )
    snapshots = [decode_accepted_snapshot(row["payload"]) for row in rows]
    assert all(isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot) for snapshot in snapshots)
    assert snapshots[1].reviewed_payload.schedule == schedule
    assert snapshots[2].reviewed_payload.due_at == now
    assert snapshots[0].reviewed_payload.tool_arguments["autonomous_declaration"][
        "completion_conditions"
    ] == ["서류 확인"]
    assert all(
        "responsibility_id" not in row["payload"] and "commitment_id" not in row["payload"]
        for row in rows
    )
    listed = repository.review_drafts(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    assert len(repository.accepted_reviews(listed, env["access"])) == 3


@pytest.mark.parametrize("bad_review", ["partial_goal", "hash", "version", "target"])
def test_stale_or_partial_review_never_creates_operational_work(proposed_env, bad_review):
    repository, _, env, _, _ = proposed_env
    proposal = propose(
        proposed_env,
        items=(
            AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", "준비"),
            AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", "확인"),
        ),
        title="목표",
    )
    reviewed = reviews(proposal)
    if bad_review == "partial_goal":
        reviewed = reviewed[:1]
    elif bad_review == "hash":
        reviewed = (replace(reviewed[0], preview_hash="a" * 64), reviewed[1])
    elif bad_review == "version":
        reviewed = (replace(reviewed[0], expected_version=2), reviewed[1])
    else:
        reviewed = (replace(reviewed[0], resolved_target_refs=(f"store:{uuid4()}",)), reviewed[1])
    with pytest.raises((ManagerContractConflict, PermissionDenied)):
        repository.confirm(reviewed, env["access"], idempotency_key="bad-accept")
    assert (
        count(env, "manager_cases")
        == count(env, "manager_goals")
        == count(env, "agent_intent_commands")
        == 0
    )


def test_dismissed_declaration_cannot_be_accepted_and_is_visible_in_existing_review_api(
    proposed_env,
):
    repository, _, env, _, _ = proposed_env
    proposal = propose(proposed_env)
    review = reviews(proposal)[0]
    request = ManagerIntentDismissRequest(review.intent_id, 1, 1, review.preview_hash)
    dismissal = repository.dismiss(request, env["access"], idempotency_key="dismiss-one")
    assert repository.dismiss(request, env["access"], idempotency_key="dismiss-one") == dismissal
    listed = repository.review_drafts(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    assert listed[0].state.value == "dismissed"
    with pytest.raises(ManagerContractConflict):
        repository.confirm((review,), env["access"], idempotency_key="accept-dismissed")
    assert count(env, "manager_cases") == 0


@pytest.mark.security
@pytest.mark.parametrize("change", ["membership", "lease", "version", "stop", "retention"])
def test_current_producer_and_private_source_changes_block_new_proposals(proposed_env, change):
    _, ctx, env, _, _ = proposed_env
    if change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "lease":
        env["admin"].execute(
            "UPDATE graph_runs SET lease_owner='other-worker' WHERE run_id=%s",
            (ctx.identity.run_id,),
        )
    elif change == "version":
        env["admin"].execute(
            "UPDATE graph_runs SET run_version=run_version+1 WHERE run_id=%s",
            (ctx.identity.run_id,),
        )
    elif change == "stop":
        env["admin"].execute(
            "UPDATE graph_runs SET stop_requested_at=now(),"
            "stop_requested_run_version=run_version,stop_reason='owner_request',"
            "stop_requested_by=%s WHERE run_id=%s",
            (env["access"].actor_id, ctx.identity.run_id),
        )
    else:
        env["admin"].execute(
            "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 millisecond'"
        )
    with pytest.raises((PermissionDenied, RunStopRequested, VersionUnavailable)):
        propose(proposed_env)
    assert count(env, "agent_intent_drafts") == count(env, "manager_cases") == 0


@pytest.mark.security
def test_another_private_owner_cannot_read_or_accept_the_drafts(proposed_env):
    repository, _, env, _, _ = proposed_env
    proposal = propose(proposed_env)
    assert repository.get(proposal.drafts[0].intent_id, env["other"], now=datetime.now(UTC)) is None
    with pytest.raises(PermissionDenied):
        repository.confirm(reviews(proposal), env["other"], idempotency_key="stolen-review")
    assert count(env, "manager_cases") == 0


@pytest.mark.parametrize("change", ["policy", "source"])
def test_current_policy_and_source_hash_are_rechecked_before_human_acceptance(proposed_env, change):
    repository, _, env, state, _ = proposed_env
    proposal = propose(proposed_env)
    if change == "policy":
        state["specs"] = [spec for spec in state["specs"] if spec.name != "manager_grant_context"]
    else:
        env["admin"].execute("DELETE FROM watch_source_health WHERE source_id='bizinfo'")
    with pytest.raises(ManagerContractConflict):
        repository.confirm(reviews(proposal), env["access"], idempotency_key="changed-review")
    assert count(env, "manager_cases") == count(env, "agent_intent_commands") == 0


def test_case_failure_rolls_back_snapshot_goal_command_and_every_case(proposed_env, monkeypatch):
    repository, _, env, _, cases = proposed_env
    proposal = propose(proposed_env, title="원자 목표")

    def reject(*_args, **_kwargs):
        raise RuntimeError("actual Case persistence unavailable")

    monkeypatch.setattr(cases, "create_in_transaction", reject)
    with pytest.raises(RuntimeError, match="actual Case"):
        repository.confirm(reviews(proposal), env["access"], idempotency_key="rollback")
    for table in (
        "manager_cases",
        "manager_goals",
        "agent_accepted_intent_snapshots",
        "agent_intent_commands",
    ):
        assert count(env, table) == 0


@pytest.mark.parametrize("kind", ["responsibility", "check"])
def test_declaration_beyond_operational_retention_is_not_accepted(proposed_env, kind):
    repository, _, env, _, _ = proposed_env
    now = datetime.now(UTC) + timedelta(hours=1)
    schedule = ManagerResponsibilitySchedule(
        now, now + timedelta(days=20), 86400, ResponsibilityRestartMode.LATEST_ONLY
    )
    declaration = AutonomousIntentDeclaration(
        AutonomousIntentKind(kind),
        "F06",
        "보존 기한을 넘는 일정",
        due_at=now + timedelta(days=20) if kind == "check" else None,
        schedule=schedule if kind == "responsibility" else None,
    )
    proposal = propose(proposed_env, items=(declaration,))
    with pytest.raises(ManagerContractConflict, match="retention"):
        repository.confirm(reviews(proposal), env["access"], idempotency_key="too-late")
    assert count(env, "manager_cases") == count(env, "agent_intent_commands") == 0


@pytest.mark.security
@pytest.mark.parametrize(
    "change", ["hash", "projection_json", "projection", "schedule", "producer"]
)
def test_database_rejects_poisoned_native_revision_bundle(proposed_env, monkeypatch, change):
    repository, _, env, _, _ = proposed_env
    now = datetime.now(UTC) + timedelta(hours=1)
    schedule = ManagerResponsibilitySchedule(
        now, now + timedelta(days=7), 86400, ResponsibilityRestartMode.LATEST_ONLY
    )
    declaration = AutonomousIntentDeclaration(
        AutonomousIntentKind.RESPONSIBILITY, "F06", "매일 확인", schedule=schedule
    )
    original = repository._draft

    def poisoned(*args, **kwargs):
        draft = original(*args, **kwargs)
        arguments = dict(draft.payload.tool_arguments)
        if change == "hash":
            arguments["source_hash"] = "0" * 64
        elif change == "projection_json":
            arguments["source_projection_json"] = "{}"
        elif change == "projection":
            arguments["source_projection"] = json.loads(arguments["source_projection_json"])
            arguments["source_projection"]["data"]["tampered"] = True
        elif change == "schedule":
            return replace(
                draft,
                payload=replace(draft.payload, schedule=replace(schedule, recurrence_seconds=3600)),
            )
        else:
            return replace(draft, producer_run_id=str(uuid4()))
        return replace(draft, payload=replace(draft.payload, tool_arguments=arguments))

    monkeypatch.setattr(repository, "_draft", poisoned)
    with pytest.raises(ForeignKeyViolation):
        propose(proposed_env, items=(declaration,))
    assert count(env, "agent_intent_drafts") == count(env, "agent_intent_revisions") == 0
    assert count(env, "agent_manager_intent_proposals") == count(env, "manager_cases") == 0


def test_concurrent_human_commands_accept_exactly_once_and_replay_survives_private_ttl(
    proposed_env,
):
    repository, _, env, _, _ = proposed_env
    proposal = propose(proposed_env)

    def accept(key):
        try:
            return repository.confirm(reviews(proposal), env["access"], idempotency_key=key)
        except ManagerContractConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(accept, ("concurrent-a", "concurrent-b")))
    receipt = next(item for item in results if item is not None)
    assert sum(item is not None for item in results) == 1
    env["admin"].execute(
        "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 millisecond'"
    )
    assert (
        repository.confirm(
            reviews(proposal), env["access"], idempotency_key=receipt.idempotency_key
        )
        == receipt
    )
    assert count(env, "manager_cases") == count(env, "agent_intent_commands") == 1
