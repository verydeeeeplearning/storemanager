"""Responsibility metadata cannot invent acceptance, wakeup, or completion authority."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation, InsufficientPrivilege, SerializationFailure
from psycopg.types.json import Jsonb
from src.domain.entities.manager_events import ManagerEventType
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerResponsibility,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
    ResponsibilityState,
    transition_manager_responsibility,
)
from src.domain.errors import CrossTenantAccess, IllegalTransition, PermissionDenied
from src.domain.services.delegation_policy import DelegationScope, create_delegation_policy_version
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_responsibility_repository import (
    PostgresManagerResponsibilityRepository,
    responsibility_digest,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_events_pg import event
from test.integration.test_manager_events_pg import event_env as event_env

pytestmark = pytest.mark.integration


@pytest.fixture
def responsibility_env(event_env):
    env = event_env
    now = datetime.now(UTC) - timedelta(seconds=1)
    policy = create_delegation_policy_version(
        policy_id=str(uuid4()),
        tenant_id=env["tenant"],
        scope_kind=DelegationScope.STORE,
        store_id=env["store"],
        feature_id=None,
        version=1,
        goal="goal:synthetic-margin",
        thresholds={},
        digest_schedule=(),
        escalation_chain=(),
        allowed_a0_actions=(),
        a1_bundle_limits={},
        forbidden_actions=(),
        retention_days=1,
        effective_from=now,
        expires_at=None,
        created_by=env["actors"]["owner"].principal_id,
        approved_by=env["actors"]["owner"].principal_id,
        supersedes_version=None,
    )
    scope = GucTenantScope(
        env["tenant"], actor_id=env["actors"]["owner"].principal_id, actor_role="owner"
    )
    PostgresDelegationPolicyRepository(env["app"]).create_version(
        policy,
        expected_version=0,
        idempotency_key="policy:responsibility-test",
        request_hash=sha256(b"synthetic-policy").hexdigest(),
        scope=scope,
    )
    env["policy"] = policy
    env["work_repo"] = PostgresManagerResponsibilityRepository(
        env["access"],
        env["repo"],
        retention_policy_ref="retention:synthetic-work",
        retention_seconds=3600,
    )
    return env


def responsibility(env, **changes):
    now = datetime.now(UTC) - timedelta(milliseconds=100)
    values = dict(
        responsibility_id=str(uuid4()),
        scope=env["scope"],
        objective_ref="goal:synthetic-margin",
        success_contract_ref="success:margin-investigation",
        observation_scope_ref="sources:margin",
        policy=ResponsibilityPolicyBinding(
            f"delegation-policy:{env['policy'].policy_id}",
            1,
            env["policy"].canonical_hash,
        ),
        recurring=True,
        state=ResponsibilityState.PROPOSED,
        version=1,
        stop_epoch=0,
        starts_at=now,
        ends_at=None,
        created_at=now,
        updated_at=now,
    )
    values.update(changes)
    return ManagerResponsibility(**values)


def audit(env, work, **changes):
    values = dict(
        scope=work.scope,
        source="manager.responsibility",
        source_event_id=f"{work.responsibility_id}:v{work.version}",
        event_type=(
            ManagerEventType.RESPONSIBILITY_STOP_REQUESTED
            if work.state is ResponsibilityState.STOP_REQUESTED
            else ManagerEventType.RESPONSIBILITY_REVISED
        ),
        aggregate_ref=f"responsibility:{work.responsibility_id}",
        aggregate_version=work.version,
        actor_kind="product_user",
        actor_ref=env["actors"]["owner"].principal_id,
        payload_ref=f"responsibility:{work.responsibility_id}:v{work.version}",
        payload_hash=responsibility_digest(work),
        policy_ref=work.policy.policy_ref,
        occurred_at=work.updated_at,
    )
    values.update(changes)
    return event(env, **values)


def create(env, work=None, **changes):
    work = work or responsibility(env)
    caller = changes.get("actor", env["actors"]["owner"])
    values = dict(
        actor=caller,
        event=audit(
            env,
            work,
            actor_ref=caller.principal_id,
            actor_kind="product_user" if caller.principal_kind == "human" else "platform_service",
        ),
        idempotency_key="create:one",
    )
    values.update(changes)
    return env["work_repo"].create(work, **values)


def stop(env, work, **changes):
    candidate = transition_manager_responsibility(
        responsibility=work,
        scope=work.scope,
        expected_version=work.version,
        expected_stop_epoch=work.stop_epoch,
        target=ResponsibilityState.STOP_REQUESTED,
        at=datetime.now(UTC),
    )
    values = dict(
        actor=env["actors"]["owner"],
        expected_version=work.version,
        expected_stop_epoch=work.stop_epoch,
        event=audit(env, candidate),
        idempotency_key="stop:one",
    )
    values.update(changes)
    return env["work_repo"].compare_and_set(candidate, **values)


def test_proposed_work_and_original_command_survive_fresh_repository(responsibility_env):
    env = responsibility_env
    work = responsibility(env)
    receipt = audit(env, work)
    assert create(env, work, event=receipt) == work
    fresh = PostgresManagerResponsibilityRepository(
        env["access"],
        env["repo"],
        retention_policy_ref="retention:synthetic-work",
        retention_seconds=3600,
    )
    assert fresh.get(work.responsibility_id, scope=work.scope, actor=env["actors"]["owner"]) == work
    stopped = stop(env, work)
    assert stopped.version == 2 and stopped.stop_epoch == 1
    assert (
        fresh.create(
            work,
            actor=env["actors"]["owner"],
            event=replace(receipt, event_id=str(uuid4())),
            idempotency_key="create:one",
        )
        == work
    )
    assert (
        fresh.get(work.responsibility_id, scope=work.scope, actor=env["actors"]["owner"]) == stopped
    )


@pytest.mark.parametrize(
    "change",
    [
        {"objective_ref": "goal:changed"},
        {"observation_scope_ref": "sources:changed"},
    ],
)
def test_command_key_rebinding_is_rejected(responsibility_env, change):
    env = responsibility_env
    original = create(env)
    with pytest.raises(ManagerContractConflict):
        create(env, replace(original, **change))
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_responsibility_commands").fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize(
    "change",
    [
        {"payload_hash": "e" * 64},
        {"aggregate_version": 2},
        {"aggregate_ref": f"responsibility:{uuid4()}"},
        {"actor_ref": "forged:other-user"},
        {"event_type": ManagerEventType.RESPONSIBILITY_ACCEPTED},
    ],
)
def test_audit_binding_failure_rolls_back_work_and_receipt(responsibility_env, change):
    env = responsibility_env
    work = responsibility(env)
    with pytest.raises((ManagerContractConflict, PermissionDenied)):
        create(env, work, event=audit(env, work, **change))
    for table in (
        "agent_responsibilities",
        "agent_responsibility_commands",
        "agent_manager_events",
    ):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


def test_two_identical_commands_create_one_work_and_one_audit(responsibility_env):
    env = responsibility_env
    work, receipt = responsibility(env), None
    receipt = audit(env, work)
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda _: create(env, work, event=receipt), range(2)))
    assert result == [work, work]
    for table in (
        "agent_responsibilities",
        "agent_responsibility_commands",
        "agent_manager_events",
    ):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 1


def test_concurrent_stop_commands_have_one_cas_winner(responsibility_env):
    env = responsibility_env
    work = create(env)

    def attempt(index):
        try:
            return stop(env, work, idempotency_key=f"stop:{index}")
        except ManagerContractConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(attempt, range(2)))
    assert sum(item is not None for item in result) == 1
    assert env["admin"].execute("SELECT count(*) n FROM agent_manager_events").fetchone()["n"] == 2


def test_stop_stale_epoch_and_forged_transition_do_not_write(responsibility_env):
    env = responsibility_env
    work = create(env)
    with pytest.raises(ManagerContractConflict):
        stop(env, work, expected_stop_epoch=2)
    forged = replace(
        work,
        version=2,
        state=ResponsibilityState.STOP_REQUESTED,
        stop_epoch=1,
        objective_ref="goal:rebound",
        updated_at=datetime.now(UTC),
    )
    with pytest.raises(ManagerContractConflict):
        env["work_repo"].compare_and_set(
            forged,
            actor=env["actors"]["owner"],
            expected_version=1,
            expected_stop_epoch=0,
            event=audit(env, forged),
            idempotency_key="forged:change",
        )


@pytest.mark.parametrize(
    "policy_change",
    [
        {"policy_ref": f"delegation-policy:{uuid4()}"},
        {"content_hash": "b" * 64},
        {"version": 2},
    ],
)
def test_policy_reference_must_resolve_to_current_canonical_version(
    responsibility_env, policy_change
):
    env = responsibility_env
    work = responsibility(env)
    work = replace(work, policy=replace(work.policy, **policy_change))
    with pytest.raises(ManagerContractConflict):
        create(env, work)


def rotate_policy(env, *, expired=False):
    # A new current version is written through the actual policy owner.
    old = env["policy"]
    values = {
        name: getattr(old, name)
        for name in (
            "policy_id",
            "tenant_id",
            "scope_kind",
            "store_id",
            "feature_id",
            "goal",
            "thresholds",
            "digest_schedule",
            "escalation_chain",
            "allowed_a0_actions",
            "a1_bundle_limits",
            "forbidden_actions",
            "retention_days",
            "created_by",
            "approved_by",
        )
    }
    new = create_delegation_policy_version(
        **values,
        version=2,
        supersedes_version=1,
        effective_from=datetime.now(UTC) - timedelta(seconds=2),
        expires_at=datetime.now(UTC) - timedelta(seconds=1) if expired else None,
    )
    PostgresDelegationPolicyRepository(env["app"]).create_version(
        new,
        expected_version=1,
        idempotency_key="policy:responsibility-v2",
        request_hash="f" * 64,
        scope=GucTenantScope(
            env["tenant"], actor_id=env["actors"]["owner"].principal_id, actor_role="owner"
        ),
    )
    return new


def test_current_policy_change_does_not_prevent_stop_barrier(responsibility_env):
    env = responsibility_env
    work = create(env)
    rotate_policy(env)
    with pytest.raises(ManagerContractConflict):
        create(env, responsibility(env), idempotency_key="create:stale-policy")
    assert stop(env, work).state is ResponsibilityState.STOP_REQUESTED


def test_latest_policy_expiry_never_revives_the_older_policy(responsibility_env):
    env = responsibility_env
    original = create(env)
    rotate_policy(env, expired=True)
    with pytest.raises(ManagerContractConflict):
        create(env, responsibility(env), idempotency_key="create:no-policy-revival")
    assert stop(env, original).state is ResponsibilityState.STOP_REQUESTED


def test_activation_and_claimed_completion_cannot_be_created_from_opaque_refs(responsibility_env):
    env = responsibility_env
    work = responsibility(env)
    active = replace(
        work,
        state=ResponsibilityState.ACTIVE,
        acceptance_ref="acceptance:invented",
        wakeup_ref="wakeup:invented",
    )
    with pytest.raises((PermissionDenied, IllegalTransition)):
        create(env, active)
    completed = replace(
        work,
        recurring=False,
        state=ResponsibilityState.COMPLETED,
        completion_ref="completion:invented",
    )
    with pytest.raises((PermissionDenied, IllegalTransition)):
        create(env, completed)
    create(env, work)
    active = replace(active, version=2, updated_at=datetime.now(UTC))
    with pytest.raises((PermissionDenied, IllegalTransition)):
        env["work_repo"].compare_and_set(
            active,
            actor=env["actors"]["owner"],
            expected_version=1,
            expected_stop_epoch=0,
            event=audit(env, active),
            idempotency_key="activate:fake",
        )


def test_revocation_is_checked_before_read_and_identical_replay(responsibility_env):
    env = responsibility_env
    work, receipt = responsibility(env), None
    receipt = audit(env, work)
    create(env, work, event=receipt)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["actors"]["owner"].principal_id,),
    )
    with pytest.raises(PermissionDenied):
        create(env, work, event=receipt)
    with pytest.raises(PermissionDenied):
        env["work_repo"].get(work.responsibility_id, scope=work.scope, actor=env["actors"]["owner"])


def test_other_store_and_tenant_cannot_read_or_rebind_work(responsibility_env):
    env = responsibility_env
    work = create(env)
    other_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'synthetic-other')",
        (other_store, env["tenant"]),
    )
    other_scope = ManagerWorkScope(env["tenant"], other_store)
    assert (
        env["work_repo"].get(
            work.responsibility_id, scope=other_scope, actor=env["actors"]["owner"]
        )
        is None
    )
    with pytest.raises(CrossTenantAccess):
        env["work_repo"].get(
            work.responsibility_id,
            scope=ManagerWorkScope(env["seeds"]["tenant_b"], env["seeds"]["store_b"]),
            actor=env["actors"]["owner"],
        )
    with pytest.raises(PermissionDenied):
        create(env, responsibility(env, scope=other_scope), actor=env["actors"]["store_manager"])


def test_raw_tenant_guc_cannot_read_or_mutate_responsibility(responsibility_env):
    env = responsibility_env
    work = create(env)
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(env["tenant"]).apply(conn)
        assert conn.execute("SELECT * FROM agent_responsibilities").fetchall() == []
    with (
        pytest.raises(InsufficientPrivilege),
        env["access"].session(work.scope, env["actors"]["owner"]) as cur,
    ):
        cur.execute(
            "DELETE FROM agent_responsibilities WHERE responsibility_id=%s",
            (work.responsibility_id,),
        )


def test_raw_app_update_without_command_and_audit_fails_at_commit(responsibility_env):
    env = responsibility_env
    work = create(env)
    row = env["admin"].execute("SELECT * FROM agent_responsibilities").fetchone()
    payload = dict(row["payload"])
    timestamp = datetime.now(UTC)
    payload.update(
        state="STOP_REQUESTED", version=2, stop_epoch=1, updated_at=timestamp.isoformat()
    )
    with (
        pytest.raises(ForeignKeyViolation),
        env["access"].session(work.scope, env["actors"]["owner"]) as cur,
    ):
        cur.execute(
            "UPDATE agent_responsibilities SET state='STOP_REQUESTED',version=2,stop_epoch=1,"
            "payload=%s,updated_at=%s WHERE responsibility_id=%s",
            (Jsonb(payload), timestamp, work.responsibility_id),
        )
    assert (
        env["work_repo"].get(work.responsibility_id, scope=work.scope, actor=env["actors"]["owner"])
        == work
    )
    assert env["admin"].execute("SELECT count(*) n FROM agent_manager_events").fetchone()["n"] == 1


def test_raw_app_insert_without_command_and_audit_fails_at_commit(responsibility_env):
    env = responsibility_env
    work = create(env)
    another = str(uuid4())
    with (
        pytest.raises(ForeignKeyViolation),
        env["access"].session(work.scope, env["actors"]["owner"]) as cur,
    ):
        cur.execute(
            "INSERT INTO agent_responsibilities(tenant_id,store_id,responsibility_id,state,version,"
            "stop_epoch,policy_id,policy_version,policy_hash,payload,created_at,updated_at,"
            "retention_policy_ref,expires_at) SELECT tenant_id,store_id,%s,'PROPOSED',1,0,"
            "policy_id,policy_version,policy_hash,"
            "jsonb_set(payload,'{responsibility_id}',to_jsonb(%s::text)),created_at,updated_at,"
            "retention_policy_ref,expires_at FROM agent_responsibilities "
            "WHERE responsibility_id=%s",
            (another, another, work.responsibility_id),
        )
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_responsibilities").fetchone()["n"] == 1
    )


@pytest.mark.parametrize("policy_change", ["stale_version", "wrong_hash", "expired_latest"])
def test_raw_app_triplet_cannot_bypass_current_policy(responsibility_env, policy_change):
    env = responsibility_env
    original = create(env)
    previous = env["admin"].execute("SELECT * FROM agent_responsibilities").fetchone()
    if policy_change == "stale_version":
        rotate_policy(env)
    if policy_change == "expired_latest":
        rotate_policy(env, expired=True)
    binding = (
        replace(original.policy, content_hash="b" * 64)
        if policy_change == "wrong_hash"
        else original.policy
    )
    forged = replace(original, responsibility_id=str(uuid4()), policy=binding)
    payload = dict(previous["payload"])
    payload["responsibility_id"] = forged.responsibility_id
    payload["policy"] = {**payload["policy"], "content_hash": binding.content_hash}
    receipt = audit(env, forged)
    caller = env["actors"]["owner"]
    with pytest.raises(SerializationFailure), env["access"].session(forged.scope, caller) as cur:
        env["repo"].append_in_transaction(cur, receipt)
        cur.execute(
            "INSERT INTO agent_responsibilities(tenant_id,store_id,responsibility_id,state,version,"
            "stop_epoch,policy_id,policy_version,policy_hash,payload,created_at,updated_at,"
            "retention_policy_ref,expires_at) SELECT tenant_id,store_id,%s,'PROPOSED',1,0,"
            "policy_id,policy_version,%s,%s,created_at,updated_at,retention_policy_ref,expires_at "
            "FROM agent_responsibilities WHERE responsibility_id=%s",
            (
                forged.responsibility_id,
                binding.content_hash,
                Jsonb(payload),
                original.responsibility_id,
            ),
        )
        cur.execute(
            "INSERT INTO agent_responsibility_commands(tenant_id,store_id,principal_kind,"
            "principal_id,operation,idempotency_key,request_hash,responsibility_id,"
            "result_version,event_id,snapshot,expires_at) VALUES (%s,%s,'human',%s,'create',"
            "%s,%s,%s,1,%s,%s,%s)",
            (
                env["tenant"],
                env["store"],
                caller.principal_id,
                f"raw:{forged.responsibility_id}",
                "c" * 64,
                forged.responsibility_id,
                receipt.event_id,
                Jsonb(payload),
                previous["expires_at"],
            ),
        )
    for table in (
        "agent_responsibilities",
        "agent_responsibility_commands",
        "agent_manager_events",
    ):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 1


def test_finite_retention_cannot_be_extended_by_stop_or_replay(responsibility_env):
    env = responsibility_env
    work, receipt = responsibility(env), None
    receipt = audit(env, work)
    create(env, work, event=receipt)
    before = (
        env["admin"]
        .execute("SELECT expires_at FROM agent_responsibilities")
        .fetchone()["expires_at"]
    )
    stop(env, work)
    assert (
        env["admin"]
        .execute("SELECT expires_at FROM agent_responsibilities")
        .fetchone()["expires_at"]
        == before
    )
    # Test-only admin bypasses the immutability trigger to age metadata.
    env["admin"].execute("ALTER TABLE agent_responsibilities DISABLE TRIGGER USER")
    try:
        env["admin"].execute(
            "UPDATE agent_responsibilities SET expires_at=recorded_at+interval '1 microsecond'"
        )
    finally:
        env["admin"].execute("ALTER TABLE agent_responsibilities ENABLE TRIGGER USER")
    assert (
        env["work_repo"].get(work.responsibility_id, scope=work.scope, actor=env["actors"]["owner"])
        is None
    )
    with pytest.raises(ManagerContractConflict):
        create(env, work, event=receipt)
