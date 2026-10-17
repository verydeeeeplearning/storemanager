"""PLAN_70 Phase 7.2: a due repeating promise opens one round Case and one scoped service run.

Real claim -> child Case -> witness -> next promise -> mgr01 run (service principal, acting_for the
original acceptor). The old PLAN68 round stack is not used; the original acceptance is only read.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

import pytest
from src.domain.errors import PermissionDenied
from src.domain.services.korea_time import kst_date
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_native_responsibilities import (
    PostgresManagerNativeResponsibilities,
)
from src.infrastructure.persistence.manager_native_rounds import PostgresManagerNativeRounds
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_native_responsibilities_pg import (
    accept_responsibility,
    install_hook,
    rows,
)

pytestmark = pytest.mark.integration

SALT = "native-round-v1"
ROUND_WAKES = "SELECT * FROM agent_manager_wakeups WHERE kind='responsibility_round'"


def adapters(value):
    repository, _, env, _, _ = value
    sources = PostgresManagerAgentOperationalSources(
        env["app"], access_resolver=PostgresManagerConversationAccess(env["app"])
    )
    ledger = PostgresWakeupLedger(env["app"])
    responsibilities = PostgresManagerNativeResponsibilities(
        env["app"], operational_sources=sources, ledger=ledger
    )
    rounds = PostgresManagerNativeRounds(
        sources, repository._wakeups._runs, ledger=ledger, claims=None
    )
    install_hook(value, responsibilities)
    return sources, responsibilities, rounds


def claim_one(env, *, attempts=3):
    claims = PostgresManagerWakeupClaims(env["app"], purpose="responsibility_round")
    deadline, dues = monotonic() + 15, []
    while not dues and monotonic() < deadline:
        dues = claims.claim_due(
            env["access"].tenant_id,
            owner="round-worker",
            lease_seconds=60,
            limit=10,
            max_attempts=attempts,
        )
        if not dues:
            sleep(0.1)
    assert len(dues) == 1, "the adopted parent's first promise must become due"
    return claims, dues[0]


def test_due_round_opens_one_child_case_and_one_service_run_for_the_acceptor(proposed_env):
    sources, _, rounds = adapters(proposed_env)
    env = proposed_env[2]
    outcome = accept_responsibility(proposed_env, starts_in=timedelta(hours=-2, minutes=-5))
    origin_before = rows(env, "SELECT * FROM manager_cases WHERE case_id=%s", outcome.case_id)
    _, due = claim_one(env)
    result = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    assert result.status == "created" and result.run_id is not None
    [round_row] = rows(env, "SELECT * FROM agent_manager_native_rounds")
    assert round_row["ordinal"] == 2, "the latest reviewed slot, not the first"
    assert round_row["stop_epoch"] == 0
    assert round_row["business_date"] == kst_date(round_row["slot_at"])
    [child] = rows(
        env, "SELECT * FROM manager_cases WHERE case_id=%s", str(round_row["child_case_id"])
    )
    assert str(child["case_id"]) != outcome.case_id, "the origin Case is never a round"
    assert (child["source_type"], child["owner_kind"], child["effect_capability"]) == (
        "manager_native_round",
        "agent",
        "READ_ONLY",
    )
    assert (
        rows(env, "SELECT * FROM manager_cases WHERE case_id=%s", outcome.case_id) == origin_before
    )
    ctx = context(env, result)
    assert ctx.identity.actor_role == "platform_service_account"
    assert ctx.identity.caller_actor_id == env["access"].actor_id
    assert ctx.identity.authority_context["manager_wakeup_kind"] == "responsibility_round"
    assert ctx.identity.authority_context["manager_case_id"] == str(round_row["child_case_id"])
    assert ctx.identity.authority_context["manager_business_date"] == str(
        round_row["business_date"]
    )
    view = json.loads(sources.load_input(ctx))
    assert view["input_kind"] == "responsibility_round"
    assert view["case_id"] == str(round_row["child_case_id"])
    assert view["business_date"] == str(round_row["business_date"])
    assert sources.assert_current(ctx) is None
    [parent] = rows(env, "SELECT * FROM agent_manager_native_responsibilities")
    assert (parent["state"], parent["version"]) == ("active", 2), "an admitted round moves the head"
    promises = rows(
        env,
        "SELECT status,source_ref,due_at,supersedes_id FROM agent_wakeup_commitments "
        "WHERE purpose='responsibility_round' ORDER BY created_at,status",
    )
    active = [p for p in promises if p["status"] == "active"]
    assert len(active) == 1 and len(promises) == 2
    assert active[0]["due_at"] == round_row["slot_at"] + timedelta(hours=1)
    assert active[0]["source_ref"].endswith(":e0:r3")
    [claim] = rows(env, "SELECT status,run_id FROM agent_wakeup_claims")
    assert claim["status"] == "done" and str(claim["run_id"]) == result.run_id
    assert len(rows(env, ROUND_WAKES)) == 1


def test_missed_slots_merge_into_the_latest_round_and_nothing_older(proposed_env):
    _, _, rounds = adapters(proposed_env)
    env = proposed_env[2]
    accept_responsibility(proposed_env, starts_in=timedelta(hours=-5, minutes=-30))
    _, due = claim_one(env)
    assert rounds.ensure_due(due, owner="round-worker", salt_version=SALT).status == "created"
    assert [r["ordinal"] for r in rows(env, "SELECT ordinal FROM agent_manager_native_rounds")] == [
        5
    ]
    assert (
        len(rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_native_round'")) == 1
    )


def test_a_replayed_claim_cannot_open_a_second_round_case_or_run(proposed_env):
    _, _, rounds = adapters(proposed_env)
    env = proposed_env[2]
    accept_responsibility(proposed_env)
    claims, due = claim_one(env)
    first = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    assert first.status == "created"
    with pytest.raises(PermissionDenied):
        rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    assert (
        claims.claim_due(
            env["access"].tenant_id,
            owner="other-worker",
            lease_seconds=60,
            limit=10,
            max_attempts=3,
        )
        == []
    )
    assert len(rows(env, "SELECT * FROM agent_manager_native_rounds")) == 1
    assert len(rows(env, ROUND_WAKES)) == 1
    assert (
        len(rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_native_round'")) == 1
    )


@pytest.mark.parametrize("change", ["membership", "service"])
def test_lost_original_authority_opens_no_case_round_or_run(proposed_env, change):
    _, _, rounds = adapters(proposed_env)
    env = proposed_env[2]
    accept_responsibility(proposed_env)
    _, due = claim_one(env)
    if change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    else:
        env["admin"].execute(
            "UPDATE proactive_service_principals SET active=false,"
            "revocation_epoch=revocation_epoch+1,change_reason_ref='audit://revocation'"
        )
    with pytest.raises(PermissionDenied):
        rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    assert rows(env, "SELECT * FROM agent_manager_native_rounds") == []
    assert rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_native_round'") == []
    assert rows(env, ROUND_WAKES) == []
    [claim] = rows(env, "SELECT status FROM agent_wakeup_claims")
    assert claim["status"] == "claimed"


def test_a_window_that_ended_before_the_wake_consumes_the_promise_without_a_round(proposed_env):
    _, _, rounds = adapters(proposed_env)
    env = proposed_env[2]
    accept_responsibility(
        proposed_env, starts_in=timedelta(seconds=-1), length=timedelta(seconds=2)
    )
    sleep(2.2)
    _, due = claim_one(env)
    result = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    assert result.status == "closed" and result.run_id is None
    assert rows(env, "SELECT * FROM agent_manager_native_rounds") == []
    assert rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_native_round'") == []
    assert rows(env, "SELECT * FROM agent_wakeup_commitments WHERE status='active'") == []
    [claim] = rows(env, "SELECT status,error_code FROM agent_wakeup_claims")
    assert (claim["status"], claim["error_code"]) == ("claimed", "round_window_ended")
    assert rows(env, "SELECT * FROM agent_wakeup_commitments WHERE status='consumed'") != []


@pytest.mark.parametrize("change", ["membership", "service", "forged_case", "parent_stop"])
def test_round_run_current_guard_keeps_exact_child_acceptor_service_and_parent(
    proposed_env, change
):
    sources, _, rounds = adapters(proposed_env)
    env = proposed_env[2]
    accept_responsibility(proposed_env)
    _, due = claim_one(env)
    result = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    ctx = context(env, result)
    if change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "service":
        env["admin"].execute(
            "UPDATE proactive_service_principals SET credential_version='rotated',"
            "revocation_epoch=revocation_epoch+1,change_reason_ref='audit://rotation'"
        )
    elif change == "forged_case":
        ctx = replace(
            ctx,
            identity=replace(
                ctx.identity,
                authority_context={
                    **ctx.identity.authority_context,
                    "manager_case_id": str(uuid4()),
                },
            ),
        )
    else:
        env["admin"].execute(
            "ALTER TABLE agent_manager_native_responsibilities DISABLE TRIGGER USER"
        )
        env["admin"].execute(
            "UPDATE agent_manager_native_responsibilities SET state='stopped',stop_epoch=1,"
            "stopped_at=now(),stopped_by=accepted_by,stop_idempotency_key='forced-by-test'"
        )
        env["admin"].execute(
            "ALTER TABLE agent_manager_native_responsibilities ENABLE TRIGGER USER"
        )
    with pytest.raises(PermissionDenied):
        sources.assert_current(ctx)


def test_the_round_input_is_the_slot_day_not_the_day_the_review_named(proposed_env):
    sources, _, rounds = adapters(proposed_env)
    env = proposed_env[2]
    accept_responsibility(proposed_env, starts_in=timedelta(hours=-2))
    _, due = claim_one(env)
    result = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    view = json.loads(sources.load_input(context(env, result)))
    [round_row] = rows(env, "SELECT slot_at FROM agent_manager_native_rounds")
    assert view["business_date"] == kst_date(round_row["slot_at"]).isoformat()
    declaration_day = rows(
        env,
        "SELECT payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>"
        "'business_date' AS day FROM agent_accepted_intent_snapshots",
    )[0]["day"]
    assert declaration_day == datetime.now(UTC).date().isoformat()
