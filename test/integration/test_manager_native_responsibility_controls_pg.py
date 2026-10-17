"""PLAN_70 Phase 7.3: query and stop a native repeating responsibility (real PG, real RLS).

Every store-management role may stop; only the original acceptor sees the reviewed work text. A
stop is a version/epoch CAS (409), cancels the repeating promise with `responsibility_stopped`
in the same transaction, stops in-flight round runs, and a later tick opens no round.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from time import sleep
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.persistence.manager_native_responsibility_controls import (
    PostgresManagerNativeResponsibilityControls,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_native_responsibilities_pg import accept_responsibility, rows
from test.integration.test_manager_native_rounds_pg import SALT, adapters, claim_one

pytestmark = pytest.mark.integration

ORIGINAL_TEXT = "원래 검토한 반복 원가 확인"


def identity_of(access):
    return ProductIdentity(access.tenant_id, access.actor_id, access.role)


def add_member(env, role, *, store_id):
    actor = str(uuid4())
    env["admin"].execute(
        "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,%s)",
        (actor, env["access"].tenant_id, role),
    )
    env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,%s,'active')",
        (
            str(uuid4()),
            env["access"].tenant_id,
            actor,
            None if role != "store_manager" else store_id,
            role,
        ),
    )
    return ProductIdentity(env["access"].tenant_id, actor, role)


def setup(proposed_env, **terms):
    _, _, rounds = adapters(proposed_env)
    env = proposed_env[2]
    accept_responsibility(proposed_env, **terms)
    controls = PostgresManagerNativeResponsibilityControls(env["app"])
    store = env["conversation"].store_ids[0]
    [parent] = rows(env, "SELECT * FROM agent_manager_native_responsibilities")
    return rounds, controls, env, store, str(parent["responsibility_id"])


def stop_args(parent_view, key="stop-one"):
    return dict(
        expected_version=parent_view.version,
        expected_stop_epoch=parent_view.stop_epoch,
        idempotency_key=key,
    )


def test_the_acceptor_sees_the_review_and_other_managers_see_only_shared_metadata(proposed_env):
    _, controls, env, store, rid = setup(proposed_env)
    mine = controls.get(identity_of(env["access"]), rid, store_id=store)
    assert mine.can_view_review and mine.review is not None
    assert mine.review.work_summary
    other_manager = add_member(env, "store_manager", store_id=store)
    theirs = controls.get(other_manager, rid, store_id=store)
    assert not theirs.can_view_review and theirs.review is None
    assert theirs.responsibility_id == mine.responsibility_id
    assert (theirs.state, theirs.phase, theirs.version) == ("active", "running", 1)
    other_owner = controls.get(identity_of(env["other"]), rid, store_id=store)
    assert other_owner.review is None and not other_owner.can_view_review
    listed = controls.list(other_manager, store_id=store)
    assert [item.responsibility_id for item in listed] == [rid]
    assert all(item.review is None for item in listed)
    assert listed[0].next_round_at is not None, "the registered repeating promise is shown"
    assert "acceptor" not in repr(theirs).lower()


def test_a_manager_of_another_store_cannot_read_or_stop(proposed_env):
    _, controls, env, store, rid = setup(proposed_env)
    second_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
        (second_store, env["access"].tenant_id),
    )
    outsider = add_member(env, "store_manager", store_id=second_store)
    with pytest.raises(PermissionDenied):
        controls.get(outsider, rid, store_id=store)
    with pytest.raises(PermissionDenied):
        controls.stop(
            outsider,
            rid,
            store_id=store,
            expected_version=1,
            expected_stop_epoch=0,
            idempotency_key="outsider",
        )
    with pytest.raises(PermissionDenied):
        controls.get(outsider, rid, store_id=second_store)  # right scope, wrong store
    [parent] = rows(env, "SELECT state FROM agent_manager_native_responsibilities")
    assert parent["state"] == "active"


@pytest.mark.parametrize("role", ["acceptor", "other_owner", "hq_admin", "store_manager"])
def test_every_store_management_role_can_stop(proposed_env, role):
    _, controls, env, store, rid = setup(proposed_env)
    actor = {
        "acceptor": lambda: identity_of(env["access"]),
        "other_owner": lambda: identity_of(env["other"]),
        "hq_admin": lambda: add_member(env, "hq_admin", store_id=store),
        "store_manager": lambda: add_member(env, "store_manager", store_id=store),
    }[role]()
    before = controls.get(actor, rid, store_id=store)
    after = controls.stop(actor, rid, store_id=store, **stop_args(before))
    assert (after.state, after.phase) == ("stopped", "stopped")
    assert (after.version, after.stop_epoch) == (before.version + 1, before.stop_epoch + 1)
    assert after.next_round_at is None
    [parent] = rows(env, "SELECT * FROM agent_manager_native_responsibilities")
    assert str(parent["stopped_by"]) == actor.actor_id and parent["stopped_at"] is not None
    [audit] = rows(env, "SELECT actor_id FROM audit_log WHERE action='manager.responsibility.stop'")
    assert str(audit["actor_id"]) == actor.actor_id


def test_stop_cas_conflicts_replays_and_never_resumes(proposed_env):
    _, controls, env, store, rid = setup(proposed_env)
    me = identity_of(env["access"])
    view = controls.get(me, rid, store_id=store)
    with pytest.raises(ManagerContractConflict):
        controls.stop(me, rid, store_id=store, **{**stop_args(view), "expected_version": 7})
    with pytest.raises(ManagerContractConflict):
        controls.stop(me, rid, store_id=store, **{**stop_args(view), "expected_stop_epoch": 3})
    with pytest.raises(InvalidValue):
        controls.stop(me, rid, store_id=store, **{**stop_args(view), "idempotency_key": " "})
    stopped = controls.stop(me, rid, store_id=store, **stop_args(view))
    again = controls.stop(me, rid, store_id=store, **stop_args(view))
    assert again == stopped, "the same key replays the same result"
    with pytest.raises(ManagerContractConflict):
        controls.stop(me, rid, store_id=store, **stop_args(view, key="another-key"))
    with pytest.raises(IllegalTransition):
        controls.resume(me, rid, store_id=store)
    [parent] = rows(
        env, "SELECT state,version,stop_epoch FROM agent_manager_native_responsibilities"
    )
    assert (parent["state"], parent["version"], parent["stop_epoch"]) == ("stopped", 2, 1)
    assert len(rows(env, "SELECT * FROM audit_log WHERE action='manager.responsibility.stop'")) == 1


def test_stop_closes_the_promise_in_the_same_transaction_and_a_tick_opens_no_round(proposed_env):
    _, controls, env, store, rid = setup(proposed_env)
    me = identity_of(env["access"])
    controls.stop(me, rid, store_id=store, **stop_args(controls.get(me, rid, store_id=store)))
    assert rows(env, "SELECT * FROM agent_wakeup_commitments WHERE status='active'") == []
    [promise] = rows(env, "SELECT status,reason_code,closed_at FROM agent_wakeup_commitments")
    assert (promise["status"], promise["reason_code"]) == ("cancelled", "responsibility_stopped")
    sleep(1.5)  # the first promise would be due by now
    claims = PostgresManagerWakeupClaims(env["app"], purpose="responsibility_round")
    assert (
        claims.claim_due(
            env["access"].tenant_id, owner="late-tick", lease_seconds=60, limit=10, max_attempts=3
        )
        == []
    )
    assert rows(env, "SELECT * FROM agent_manager_native_rounds") == []
    assert rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_native_round'") == []
    [origin] = rows(env, "SELECT lifecycle FROM manager_cases")
    assert origin["lifecycle"] == "cancelled", "the acceptance Case no longer waits on its owner"


def test_a_claim_taken_before_the_stop_opens_no_round_afterwards(proposed_env):
    rounds, controls, env, store, rid = setup(proposed_env)
    _, due = claim_one(env)
    me = identity_of(env["access"])
    controls.stop(me, rid, store_id=store, **stop_args(controls.get(me, rid, store_id=store)))
    result = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    assert result.status == "closed" and result.run_id is None
    assert rows(env, "SELECT * FROM agent_manager_native_rounds") == []
    assert rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_native_round'") == []
    assert rows(env, "SELECT * FROM agent_manager_wakeups WHERE kind='responsibility_round'") == []
    [claim] = rows(
        env, "SELECT error_code,lease_until<=clock_timestamp() AS ended FROM agent_wakeup_claims"
    )
    assert (claim["error_code"], claim["ended"]) == ("responsibility_stopped", True)
    claims = PostgresManagerWakeupClaims(env["app"], purpose="responsibility_round")
    assert (
        claims.claim_due(
            env["access"].tenant_id, owner="next-tick", lease_seconds=60, limit=10, max_attempts=3
        )
        == []
    ), "a cancelled promise is never claimed again"


def test_a_stop_cancels_the_in_flight_round_run_and_its_child_case(proposed_env):
    rounds, controls, env, store, rid = setup(proposed_env, starts_in=timedelta(hours=-2))
    _, due = claim_one(env)
    created = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    assert created.status == "created"
    me = identity_of(env["access"])
    view = controls.get(me, rid, store_id=store)
    assert view.version == 2 and len(view.rounds) == 1
    with pytest.raises(ManagerContractConflict):
        controls.stop(me, rid, store_id=store, **{**stop_args(view), "expected_version": 1})
    stopped = controls.stop(me, rid, store_id=store, **stop_args(view))
    assert stopped.state == "stopped" and stopped.rounds[0].round_id == view.rounds[0].round_id
    [run] = rows(env, "SELECT status FROM graph_runs WHERE run_id=%s", created.run_id)
    assert run["status"] in {"cancelled", "cancelling"}
    [child] = rows(
        env,
        "SELECT lifecycle FROM manager_cases WHERE case_id=%s",
        str(view.rounds[0].child_case_id),
    )
    assert child["lifecycle"] in {"cancelled", "needs_takeover"}
    assert rows(env, "SELECT * FROM agent_wakeup_commitments WHERE status='active'") == []
    assert len(rows(env, "SELECT * FROM agent_manager_native_rounds")) == 1, "history is kept"


def test_a_stop_and_a_round_race_has_exactly_one_winner(proposed_env):
    rounds, controls, env, store, rid = setup(proposed_env)
    _, due = claim_one(env)
    me = identity_of(env["access"])
    view = controls.get(me, rid, store_id=store)
    gate = Barrier(2)

    def stop():
        gate.wait()
        try:
            controls.stop(me, rid, store_id=store, **stop_args(view))
            return "stopped"
        except ManagerContractConflict:
            return "conflict"

    def tick():
        gate.wait()
        return rounds.ensure_due(due, owner="round-worker", salt_version=SALT).status

    with ThreadPoolExecutor(max_workers=2) as pool:
        stop_future, tick_future = pool.submit(stop), pool.submit(tick)
        stop_outcome, tick_outcome = stop_future.result(30), tick_future.result(30)
    [parent] = rows(env, "SELECT state,version FROM agent_manager_native_responsibilities")
    made = len(rows(env, "SELECT * FROM agent_manager_native_rounds"))
    if stop_outcome == "stopped":
        assert (tick_outcome, made, parent["state"]) == ("closed", 0, "stopped")
    else:
        assert (stop_outcome, tick_outcome, made, parent["state"]) == (
            "conflict",
            "created",
            1,
            "active",
        )
    assert rows(env, "SELECT count(*) AS n FROM agent_wakeup_commitments WHERE status='active'")[0][
        "n"
    ] == (0 if stop_outcome == "stopped" else 1)
