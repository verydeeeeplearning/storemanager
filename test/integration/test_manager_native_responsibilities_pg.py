"""PLAN_70 Phase 7: a human-accepted native responsibility becomes a parent with one promise.

The original snapshot, review hash and Case are never rewritten; the parent is a separate
native record adopted by the acceptance hook or by the bounded adoption pass, exactly once.
"""

from datetime import UTC, datetime, timedelta
from time import sleep

import psycopg
import pytest
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_native_responsibilities import (
    PostgresManagerNativeResponsibilities,
)
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def adapters(value):
    _, _, env, _, _ = value
    sources = PostgresManagerAgentOperationalSources(
        env["app"], access_resolver=PostgresManagerConversationAccess(env["app"])
    )
    responsibilities = PostgresManagerNativeResponsibilities(
        env["app"], operational_sources=sources, ledger=PostgresWakeupLedger(env["app"])
    )
    return sources, responsibilities


def install_hook(value, responsibilities):
    """The composition wires the same adoption call into the acceptance transaction."""
    repository = value[0]
    repository._accepted_check_activation = lambda cur, snapshot_id, access: (
        responsibilities.adopt_in_transaction(cur, snapshot_id=snapshot_id, access=access)
    )


def schedule(*, starts_in=timedelta(hours=-2), length=timedelta(days=3), every=3600):
    now = datetime.now(UTC)
    return ManagerResponsibilitySchedule(
        starts_at=now + starts_in,
        ends_at=now + length,
        recurrence_seconds=every,
        restart_mode=ResponsibilityRestartMode.LATEST_ONLY,
    )


def accept_responsibility(value, *, key="native-responsibility-accept", **terms):
    repository, _, env, _, _ = value
    day = datetime.now(UTC).date()
    proposal = propose(
        value,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.RESPONSIBILITY,
                "F05",
                "원래 검토한 반복 원가 확인",
                schedule=schedule(**terms),
                business_date=day,
            ),
        ),
    )
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key=key)
    return receipt.outcomes[0]


def rows(env, sql, *params):
    return env["admin"].execute(sql, params).fetchall()


def original_acceptance(env):
    return {
        "snapshot": rows(
            env,
            "SELECT snapshot_id,review_hash,payload::text AS payload,case_id,command_receipt_id "
            "FROM agent_accepted_intent_snapshots",
        ),
        "commands": rows(env, "SELECT * FROM agent_intent_commands"),
        "links": rows(env, "SELECT * FROM agent_accepted_intent_links"),
        "case": rows(env, "SELECT * FROM manager_cases"),
    }


def test_acceptance_hook_adopts_the_parent_and_the_first_promise_in_the_same_transaction(
    proposed_env,
):
    _, responsibilities = adapters(proposed_env)
    install_hook(proposed_env, responsibilities)
    env = proposed_env[2]
    outcome = accept_responsibility(proposed_env)
    [parent] = rows(env, "SELECT * FROM agent_manager_native_responsibilities")
    assert str(parent["snapshot_id"]) == outcome.snapshot_id
    assert str(parent["origin_case_id"]) == outcome.case_id
    assert (parent["state"], parent["version"], parent["stop_epoch"]) == ("active", 1, 0)
    assert str(parent["accepted_by"]) == env["access"].actor_id
    assert parent["acting_for_role"] == env["access"].role
    assert parent["recurrence_seconds"] == 3600
    [promise] = rows(env, "SELECT * FROM agent_wakeup_commitments WHERE status='active'")
    assert promise["purpose"] == "responsibility_round"
    assert promise["subject_kind"] == "responsibility"
    assert promise["subject_id"] == parent["responsibility_id"]
    assert promise["recurrence_seconds"] == 3600
    assert promise["source_ref"] == (f"native-responsibility-round:{outcome.snapshot_id}:e0:first")
    assert promise["created_by"] == env["access"].actor_id
    assert promise["due_at"] > promise["created_at"]
    assert rows(env, "SELECT * FROM agent_manager_native_rounds") == []


def test_backlog_adoption_pass_adopts_once_and_never_rewrites_the_original_acceptance(
    proposed_env,
):
    _, responsibilities = adapters(proposed_env)
    env = proposed_env[2]
    outcome = accept_responsibility(proposed_env)  # accepted before any native parent existed
    assert rows(env, "SELECT * FROM agent_manager_native_responsibilities") == []
    before = original_acceptance(env)
    first = responsibilities.adopt_pending(env["access"].tenant_id)
    assert first == ((outcome.snapshot_id, "adopted"),)
    second = responsibilities.adopt_pending(env["access"].tenant_id)
    assert second == ()
    assert len(rows(env, "SELECT * FROM agent_manager_native_responsibilities")) == 1
    assert len(rows(env, "SELECT * FROM agent_wakeup_commitments WHERE status='active'")) == 1
    assert original_acceptance(env) == before, "adoption must not touch the signed acceptance"


def test_the_hook_and_the_backlog_pass_share_one_parent_per_snapshot(proposed_env):
    _, responsibilities = adapters(proposed_env)
    install_hook(proposed_env, responsibilities)
    env = proposed_env[2]
    outcome = accept_responsibility(proposed_env)
    assert responsibilities.adopt_pending(env["access"].tenant_id) == ()
    assert len(rows(env, "SELECT * FROM agent_manager_native_responsibilities")) == 1
    with responsibilities._sources.session(env["access"], env["conversation"].store_ids[0]) as cur:
        again = responsibilities.adopt_in_transaction(
            cur, snapshot_id=outcome.snapshot_id, access=env["access"]
        )
    assert again is not None and again.snapshot_id == outcome.snapshot_id
    assert len(rows(env, "SELECT * FROM agent_manager_native_responsibilities")) == 1
    assert len(rows(env, "SELECT * FROM agent_wakeup_commitments")) == 1


def test_adoption_creates_no_second_acceptance_and_no_fake_round_child(proposed_env):
    _, responsibilities = adapters(proposed_env)
    install_hook(proposed_env, responsibilities)
    env = proposed_env[2]
    outcome = accept_responsibility(proposed_env)
    assert len(rows(env, "SELECT * FROM agent_accepted_intent_snapshots")) == 1
    assert len(rows(env, "SELECT * FROM agent_intent_commands")) == 1
    cases = rows(env, "SELECT case_id,source_type,lifecycle,version FROM manager_cases")
    assert [str(c["case_id"]) for c in cases] == [outcome.case_id]
    assert (cases[0]["source_type"], cases[0]["lifecycle"], cases[0]["version"]) == (
        "manager_intent",
        "detected",
        1,
    )
    assert rows(env, "SELECT * FROM agent_manager_native_rounds") == []


def test_a_task_or_check_acceptance_creates_no_native_parent(proposed_env):
    _, responsibilities = adapters(proposed_env)
    install_hook(proposed_env, responsibilities)
    env = proposed_env[2]
    repository = proposed_env[0]
    proposal = propose(proposed_env)  # one TASK declaration
    repository.confirm(reviews(proposal), env["access"], idempotency_key="task-only")
    assert rows(env, "SELECT * FROM agent_manager_native_responsibilities") == []
    assert rows(env, "SELECT * FROM agent_wakeup_commitments") == []


@pytest.mark.parametrize("change", ["membership", "expired_window"])
def test_adoption_pass_creates_nothing_when_the_original_authority_is_gone(proposed_env, change):
    _, responsibilities = adapters(proposed_env)
    env = proposed_env[2]
    if change == "expired_window":
        accept_responsibility(
            proposed_env, starts_in=timedelta(seconds=-1), length=timedelta(seconds=2)
        )
        sleep(2.5)
    else:
        accept_responsibility(proposed_env)
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    outcomes = responsibilities.adopt_pending(env["access"].tenant_id)
    assert all(status in {"failed", "skipped"} for _, status in outcomes)
    assert rows(env, "SELECT * FROM agent_manager_native_responsibilities") == []
    assert rows(env, "SELECT * FROM agent_wakeup_commitments") == []


def test_database_refuses_a_parent_that_differs_from_the_signed_schedule(proposed_env):
    sources, _ = adapters(proposed_env)
    env = proposed_env[2]
    outcome = accept_responsibility(proposed_env)
    store_id = env["conversation"].store_ids[0]
    with pytest.raises(psycopg.Error, match="differs from its signed acceptance"):  # noqa: PT012
        with sources.session(env["access"], store_id) as cur:
            cur.execute(
                "INSERT INTO agent_manager_native_responsibilities(tenant_id,responsibility_id,"
                "snapshot_id,origin_case_id,store_id,accepted_by,acting_for_role,feature_id,"
                "starts_at,ends_at,recurrence_seconds,restart_mode,expires_at,state,version,"
                "stop_epoch,created_at,updated_at) "
                "SELECT s.tenant_id,gen_random_uuid(),s.snapshot_id,s.case_id,s.store_id,"
                "s.accepted_by,%s,'F05',now()-interval '1 hour',now()+interval '9 days',60*60,"
                "'latest_only',s.expires_at,'active',1,0,now(),now() "
                "FROM agent_accepted_intent_snapshots s WHERE s.snapshot_id=%s",
                (env["access"].role, outcome.snapshot_id),
            )
    assert rows(env, "SELECT * FROM agent_manager_native_responsibilities") == []


def test_a_native_round_promise_needs_a_native_parent(proposed_env):
    sources, _ = adapters(proposed_env)
    env = proposed_env[2]
    accept_responsibility(proposed_env)
    store_id = env["conversation"].store_ids[0]
    with pytest.raises(psycopg.Error, match="requires its active native parent"):  # noqa: PT012
        with sources.session(env["access"], store_id) as cur:
            cur.execute(
                "INSERT INTO agent_wakeup_commitments(tenant_id,commitment_id,subject_kind,"
                "subject_id,store_id,purpose,due_at,recurrence_seconds,status,version,source_ref,"
                "reason_code,created_by,created_at) VALUES (%s,gen_random_uuid(),'responsibility',"
                "gen_random_uuid(),%s,'responsibility_round',now()+interval '1 hour',3600,"
                "'active',1,'forged','forged',%s,now())",
                (env["access"].tenant_id, store_id, env["access"].actor_id),
            )
    assert rows(env, "SELECT * FROM agent_wakeup_commitments") == []
