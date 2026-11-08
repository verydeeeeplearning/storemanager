"""위임 근거로 접수한 제안은 사람 검토 없이 같은 트랜잭션에서 업무가 된다 (PLAN71 R2.1, RM-01).

## 무엇을 확인하나

- 점주가 그 기능의 접수를 위임했으면, 제안과 접수가 한 트랜잭션에서 끝난다. 사례는 사람이 확인할
  초안이 아니라 접수된 업무(snapshot, Case, 목표)이고, 접수 근거가 `standing_delegation`으로 남는다.
- 위임이 없거나, 금지되었거나, 묶음의 일부만 위임되었으면 옛 경로 그대로 검토 초안으로 남는다.
- 같은 제안 호출을 다시 보내도 접수가 두 번 쌓이지 않는다.
- 사람이 검토해 접수한 업무는 `human_review`로 남고 위임 근거 열이 비어 있다.
- 데이터베이스는 근거가 되는 정책 판이 없는 위임 접수를 거부한다. 애플리케이션의 판단이 틀려도
  접수가 남지 않는다.
"""

import threading
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
    delegation_policy_stream_id,
)
from src.domain.services.standing_acceptance import (
    ACCEPT_ACTION_BY_FEATURE,
    FeatureDelegation,
    StandingAcceptanceDecision,
)
from src.infrastructure.persistence.autonomous_manager_intents import (
    PostgresAutonomousManagerIntents,
)
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import (
    count,
    propose,
    proposed_env,  # noqa: F401 - 같은 시험 환경을 쓴다
    reviews,
)
from test.integration.test_manager_agent_wakeup_pg import env as env  # noqa: F401
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups  # noqa: F401

pytestmark = pytest.mark.integration

GRANT = ACCEPT_ACTION_BY_FEATURE["F06"]
MARGIN = ACCEPT_ACTION_BY_FEATURE["F05"]


@pytest.fixture
def delegating_env(proposed_env, wakeups):  # noqa: F811
    """같은 환경에 위임 읽기를 단 저장소를 얹는다. 위임이 없으면 옛 경로와 같아야 한다."""

    repository, ctx, env, state, cases = proposed_env
    delegating = PostgresAutonomousManagerIntents(
        wakeups,
        sources=repository._sources,
        cases=cases,
        current_policy=repository._policy,
        retention_policy_ref="retention:accepted-manager-work-v1",
        retention_seconds=14 * 86400,
        standing_delegation=PostgresStandingDelegation(),
    )
    return delegating, ctx, env, state, cases


def write_policy(env, feature, *, version=1, allowed=(), forbidden=()):
    tenant, store = env["access"].tenant_id, env["seeds"]["store_a"]
    policy = create_delegation_policy_version(
        policy_id=delegation_policy_stream_id(
            tenant, DelegationScope.STORE_FEATURE, store, feature
        ),
        tenant_id=tenant,
        scope_kind=DelegationScope.STORE_FEATURE,
        store_id=store,
        feature_id=feature,
        version=version,
        goal="접수 위임",
        thresholds=None,
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=tuple(allowed),
        a1_bundle_limits=None,
        forbidden_actions=tuple(forbidden),
        retention_days=None,
        effective_from=datetime.now(UTC) - timedelta(minutes=1),
        expires_at=None,
        created_by=env["access"].actor_id,
        approved_by=env["access"].actor_id,
        supersedes_version=version - 1 or None,
    )
    PostgresDelegationPolicyRepository(env["app"]).create_version(
        policy,
        expected_version=version - 1,
        idempotency_key=f"standing-{feature}-{version}-{uuid4()}",
        request_hash="a" * 64,
        scope=GucTenantScope(tenant),
    )


def propose_through(value, **kw):
    repository, ctx, env, _, _ = value
    return propose((repository, ctx, env, None, None), **kw)


def snapshot_rows(env):
    return (
        env["admin"]
        .execute(
            "SELECT acceptance_basis, delegation_action, delegation_policy_refs, "
            "delegation_compiled_digest, payload FROM agent_accepted_intent_snapshots "
            "ORDER BY item_index"
        )
        .fetchall()
    )


def grant_item(summary="지원사업 확인"):
    return AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", summary)


def margin_item(summary="마진 확인"):
    return AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F05", summary)


# ── 위임이 있으면 같은 트랜잭션에서 접수된다 ────────────────────────────────────────────


def test_a_delegated_proposal_is_accepted_in_the_same_transaction(delegating_env):
    _, ctx, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))

    proposal = propose_through(delegating_env)

    assert proposal.acceptance is not None and proposal.acceptance_refusal is None
    [outcome] = proposal.acceptance.outcomes
    assert outcome.decision_id is None and outcome.producer_run_id == ctx.identity.run_id
    assert count(env, "manager_cases") == count(env, "agent_accepted_intent_snapshots") == 1
    assert count(env, "agent_intent_commands") == 1
    [row] = snapshot_rows(env)
    assert row["acceptance_basis"] == "standing_delegation"
    assert row["delegation_action"] == GRANT
    assert len(row["delegation_policy_refs"]) == 1
    assert row["delegation_policy_refs"][0].startswith("delegation-policy:")
    assert row["delegation_compiled_digest"].startswith("sha256:")
    assert len(row["delegation_compiled_digest"]) == len("sha256:") + 64
    snapshot = decode_accepted_snapshot(row["payload"])
    assert snapshot.acceptance_basis == "standing_delegation"
    assert snapshot.delegation_action == GRANT


def test_a_delegated_goal_accepts_every_item_together(delegating_env):
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))
    write_policy(env, "F05", allowed=(MARGIN,))

    proposal = propose_through(
        delegating_env, items=(grant_item(), margin_item()), title="이번 주 점검"
    )

    assert proposal.acceptance is not None and len(proposal.acceptance.outcomes) == 2
    assert count(env, "manager_goals") == 1 and count(env, "manager_cases") == 2
    assert {row["delegation_action"] for row in snapshot_rows(env)} == {GRANT, MARGIN}


# ── 위임이 없으면 옛 경로 그대로 검토 초안 ─────────────────────────────────────────────


def test_without_a_delegation_the_proposal_stays_a_review_draft(delegating_env):
    _, _, env, _, _ = delegating_env

    proposal = propose_through(delegating_env)

    assert proposal.acceptance is None and proposal.acceptance_refusal == "not_delegated"
    assert count(env, "manager_cases") == count(env, "agent_accepted_intent_snapshots") == 0
    assert count(env, "agent_intent_drafts") == 1


def test_a_prohibition_keeps_the_proposal_a_draft_even_with_an_allow_elsewhere(delegating_env):
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(), forbidden=(GRANT,))

    proposal = propose_through(delegating_env)

    assert proposal.acceptance is None and proposal.acceptance_refusal == "prohibited"
    assert count(env, "manager_cases") == 0


def test_one_undelegated_item_keeps_the_whole_goal_as_drafts(delegating_env):
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))

    proposal = propose_through(delegating_env, items=(grant_item(), margin_item()), title="묶음")

    assert proposal.acceptance is None and len(proposal.drafts) == 2
    assert count(env, "manager_cases") == count(env, "manager_goals") == 0


def test_a_revoked_delegation_no_longer_accepts(delegating_env):
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))
    write_policy(env, "F06", version=2, allowed=(), forbidden=(GRANT,))

    proposal = propose_through(delegating_env)

    assert proposal.acceptance is None and proposal.acceptance_refusal == "prohibited"


def test_the_repository_without_a_delegation_reader_behaves_as_before(
    proposed_env,  # noqa: F811
):
    _, _, env, _, _ = proposed_env
    write_policy(env, "F06", allowed=(GRANT,))

    proposal = propose(proposed_env)

    assert proposal.acceptance is None and proposal.acceptance_refusal is None
    assert count(env, "manager_cases") == 0


# ── 같은 호출은 두 번 접수하지 않는다 ───────────────────────────────────────────────────


def test_the_same_proposal_call_replays_without_a_second_acceptance(delegating_env):
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))

    first = propose_through(delegating_env)
    again = propose_through(delegating_env)

    assert again == first and again.acceptance is not None
    assert count(env, "manager_cases") == count(env, "agent_accepted_intent_snapshots") == 1
    assert count(env, "agent_intent_commands") == 1


# ── 사람이 검토해 접수한 업무는 그 근거로 남는다 ────────────────────────────────────────


def test_human_review_still_records_its_own_basis(delegating_env):
    repository, _, env, _, _ = delegating_env

    proposal = propose_through(delegating_env)
    assert proposal.acceptance is None
    repository.confirm(reviews(proposal), env["access"], idempotency_key="human-accept")

    [row] = snapshot_rows(env)
    assert row["acceptance_basis"] == "human_review"
    assert row["delegation_action"] is None and row["delegation_policy_refs"] is None
    assert decode_accepted_snapshot(row["payload"]).acceptance_basis == "human_review"


# ── 접수된 업무는 사람이 검토해 접수한 업무와 같은 연결을 탄다 ───────────────────────────────


def test_the_review_list_shows_a_delegated_item_as_already_accepted(delegating_env):
    """접수 화면은 접수된 항목을 따로 알린다. 위임으로 접수한 항목도 그렇게 보인다."""
    repository, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))

    proposal = propose_through(delegating_env)

    items = repository.review_drafts(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    accepted = repository.accepted_reviews(items, env["access"])
    [outcome] = proposal.acceptance.outcomes
    assert [item.outcome.snapshot_id for item in accepted] == [outcome.snapshot_id]
    assert accepted[0].command_receipt_id == proposal.acceptance.command_receipt_id


def test_a_delegated_check_is_activated_in_the_same_transaction(delegating_env):
    """확인(check)은 접수와 함께 예약되어야 실행된다. 위임 접수도 같은 활성화 연결을 쓴다."""
    _, ctx, env, state, cases = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))
    activated = []
    repository = PostgresAutonomousManagerIntents(
        delegating_env[0]._wakeups,
        sources=delegating_env[0]._sources,
        cases=cases,
        current_policy=delegating_env[0]._policy,
        retention_policy_ref="retention:accepted-manager-work-v1",
        retention_seconds=14 * 86400,
        accepted_check_activation=lambda _cur, snapshot_id, _access: activated.append(snapshot_id),
        standing_delegation=PostgresStandingDelegation(),
    )
    check = AutonomousIntentDeclaration(
        AutonomousIntentKind.CHECK,
        "F06",
        "마감 확인",
        due_at=datetime.now(UTC) + timedelta(hours=2),
    )

    proposal = propose_through((repository, ctx, env, state, cases), items=(check,))

    [outcome] = proposal.acceptance.outcomes
    assert activated == [outcome.snapshot_id]


# ── 데이터베이스가 근거 없는 위임 접수를 거부한다 ───────────────────────────────────────


def test_the_database_rejects_a_standing_basis_without_a_granting_policy(
    delegating_env, monkeypatch
):
    """애플리케이션이 잘못 접수하겠다고 판단해도, 근거 정책 판이 없으면 접수가 남지 않는다."""
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=())  # 접수를 허용하지 않는 판만 있다.
    from src.infrastructure.persistence import autonomous_manager_intents as module

    monkeypatch.setattr(
        module,
        "decide_standing_acceptance",
        lambda *_a, **_k: StandingAcceptanceDecision(True, None, (GRANT,)),
    )

    with pytest.raises(Exception, match="standing acceptance"):
        propose_through(delegating_env)

    assert count(env, "agent_accepted_intent_snapshots") == 0 and count(env, "manager_cases") == 0
    assert count(env, "agent_intent_drafts") == 0, "한 트랜잭션이므로 제안도 남지 않는다"


def _stale_reading(env, ref_version, *, allowed=(GRANT,)):
    """읽은 뒤에 정책이 바뀐 상황을 만든다. 낡은 판을 근거로 든 읽기 결과를 돌려준다."""

    tenant, store = env["access"].tenant_id, env["seeds"]["store_a"]
    policy_id = delegation_policy_stream_id(tenant, DelegationScope.STORE_FEATURE, store, "F06")
    return {
        "F06": FeatureDelegation(
            "F06",
            tuple(allowed),
            (),
            (f"delegation-policy:{policy_id}:v{ref_version}",),
            "sha256:" + "a" * 64,
        )
    }


def test_the_database_rejects_a_standing_basis_that_relies_on_a_superseded_policy(
    delegating_env, monkeypatch
):
    """근거로 든 정책 판보다 같은 흐름에 더 새 판이 있으면 낡은 근거이므로 접수가 남지 않는다."""
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))
    write_policy(env, "F06", version=2, allowed=(), forbidden=(GRANT,))
    reading = _stale_reading(env, 1)
    monkeypatch.setattr(PostgresStandingDelegation, "read", lambda *_a, **_k: reading)

    with pytest.raises(Exception, match="superseded policy"):
        propose_through(delegating_env)

    assert count(env, "agent_accepted_intent_snapshots") == 0 and count(env, "manager_cases") == 0


def test_the_database_rejects_a_standing_basis_whose_policy_forbids_the_action(
    delegating_env, monkeypatch
):
    """근거로 든 판이 그 행동을 금지하면 허용 판이 함께 있어도 접수가 남지 않는다."""
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,), forbidden=(GRANT,))
    reading = _stale_reading(env, 1)
    monkeypatch.setattr(PostgresStandingDelegation, "read", lambda *_a, **_k: reading)

    with pytest.raises(Exception, match="prohibited"):
        propose_through(delegating_env)

    assert count(env, "agent_accepted_intent_snapshots") == 0


def test_the_database_rejects_a_delegation_action_that_belongs_to_another_feature(
    delegating_env, monkeypatch
):
    """마진 접수 행동으로 지원사업 업무를 접수할 수 없다. 기능과 행동의 짝을 DB가 확인한다."""
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT, MARGIN))
    from src.infrastructure.persistence import autonomous_manager_intents as module

    monkeypatch.setattr(module, "ACCEPT_ACTION_BY_FEATURE", {"F06": MARGIN})

    with pytest.raises(Exception, match="differs from its feature"):
        propose_through(delegating_env)

    assert count(env, "agent_accepted_intent_snapshots") == 0


# ── 접수가 읽은 위임의 철회는 접수가 끝난 뒤에 확정된다 (SEC-01) ──────────────────────────────

WAIT = 10.0
#: 철회가 끝나지 않고 기다리는지 확인하는 시간이다. 이 안에 끝나면 잠금이 없는 것이다.
BLOCKED_FOR = 1.5


def test_a_revocation_waits_for_the_acceptance_that_read_the_delegation(delegating_env):
    """위임을 읽은 접수 트랜잭션이 열려 있는 동안 철회는 확정되지 않는다.

    읽은 뒤 쓰기 전에 철회가 끼어들면, 점주가 거둔 뒤에 업무가 접수된다. 접수가 끝나야 철회가
    확정되므로 접수는 철회 이전의 위임으로 정당하고, 그 뒤 철회는 이미 접수한 업무를 거두지 않는다.
    """
    _, _, env, _, _ = delegating_env
    write_policy(env, "F06", allowed=(GRANT,))
    tenant, store = env["access"].tenant_id, env["seeds"]["store_a"]
    reading, release, revoked = threading.Event(), threading.Event(), threading.Event()
    failures = []

    def accept_side():
        try:
            with env["app"]() as conn, conn.transaction():
                GucTenantScope(tenant).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    PostgresStandingDelegation().read(
                        cur,
                        tenant_id=tenant,
                        store_id=store,
                        feature_ids=["F06"],
                        now=datetime.now(UTC),
                    )
                    reading.set()
                    release.wait(WAIT)
        except Exception as exc:  # noqa: BLE001 - 시험이 결과를 표로 읽는다
            failures.append(exc)

    def revoke_side():
        try:
            write_policy(env, "F06", version=2, allowed=(), forbidden=(GRANT,))
        except Exception as exc:  # noqa: BLE001
            failures.append(exc)
        finally:
            revoked.set()

    first = threading.Thread(target=accept_side, daemon=True)
    first.start()
    assert reading.wait(WAIT), "접수 쪽이 위임을 읽지 못했다"
    second = threading.Thread(target=revoke_side, daemon=True)
    second.start()
    still_waiting = not revoked.wait(BLOCKED_FOR)
    release.set()
    first.join(WAIT)
    second.join(WAIT)

    assert not failures, failures
    assert still_waiting, "접수가 위임을 읽은 채 열려 있는데 철회가 확정되었다"
    assert revoked.is_set(), "접수가 끝난 뒤에는 철회가 확정되어야 한다"


def test_first_task_mode_choice_does_not_silently_infer_from_delegation(delegating_env):
    _, _, env, _, _ = delegating_env
    access = env["access"]
    write_policy(env, "F06", allowed=(GRANT,))
    env["admin"].execute(
        "INSERT INTO agent_store(tenant_id,namespace,key,value) VALUES(%s,%s,%s,%s)",
        (
            access.tenant_id,
            ["manager_message_interaction", access.actor_id],
            env["message"].message_id,
            Jsonb(
                {
                    "owner_actor_id": access.actor_id,
                    "mode": None,
                    "choice_required": True,
                    "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                }
            ),
        ),
    )
    proposal = propose_through(delegating_env)
    assert (
        proposal.acceptance is None and proposal.acceptance_refusal == "interaction_choice_required"
    )
    assert not snapshot_rows(env)
