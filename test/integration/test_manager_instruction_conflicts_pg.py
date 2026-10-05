"""Real app-role REASSIGN/HOLD/CAS regressions. Parent owns PG execution.

These tests exercise production repositories and Case service, not a SQL mirror.
No model, provider or coordinator authority is involved.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege, SerializationFailure
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import assign_manager_case
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.manager_instruction_conflicts import (
    CaseReassignCommand,
    ReassignHeadState,
    reassignment_value_hash,
)
from src.domain.value_objects.manager import CaseOwnerKind
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.api.manager_contracts import CaseAssignMutationDTO, CaseMutationDTO
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_instruction_conflict_repository import (
    PostgresManagerInstructionConflictRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_events_pg import event_env as event_env
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration


@pytest.fixture
def reassign_env(event_env):
    env = event_env
    key = b"synthetic-reassign-validation-key!"
    env["admin"].execute(
        "INSERT INTO manager_decision_signing_keys(tenant_id,key_material) VALUES (%s,%s)",
        (env["tenant"], key),
    )
    cases = PostgresManagerCaseRepository(env["app"])
    case = cases.create(
        make_case_change(
            env["tenant"], env["store"], opened_at=datetime.now(UTC) - timedelta(seconds=1)
        ),
        GucTenantScope(env["tenant"]),
        store_id=env["store"],
    )

    def repository(factory=None, *, retention_seconds=900):
        return PostgresManagerInstructionConflictRepository(
            factory or env["app"],
            validation_keys={env["tenant"]: key},
            retention_seconds=retention_seconds,
            retention_policy_ref="retention:synthetic-reassign",
        )

    store_two = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'synthetic second store')",
        (store_two, env["tenant"]),
    )
    env["store_two"] = store_two
    repo = repository()
    env.update(
        case=case,
        cases=cases,
        repo=repo,
        repository=repository,
        service=PostgresManagerService(env["app"], instruction_conflicts=repo),
        identities={
            role: ProductIdentity(env["tenant"], actor.principal_id, role)
            for role, actor in env["actors"].items()
            if role != "service"
        },
    )
    return env


def command(env, *, head=0, assignee="owner", key="reassign:synthetic-one", case=None):
    case = case or env["case"]
    return CaseReassignCommand(
        case.case_id, case.version, head, env["actors"][assignee].principal_id, key
    )


def assignment(env, *, assignee="owner", key="assign:synthetic-one"):
    return CaseAssignMutationDTO(
        expected_case_version=env["case"].version,
        idempotency_key=key,
        actor_intent="synthetic assignment",
        client_observed_at=datetime.now(UTC),
        assignee_ref=env["actors"][assignee].principal_id,
    )


def assert_unchanged(env, request_count):
    assert (
        env["cases"]
        .load(env["case"].case_id, GucTenantScope(env["tenant"]), store_id=env["store"])
        .version
        == env["case"].version
    )
    assert (
        env["admin"].execute("SELECT count(*) n FROM manager_reassign_requests").fetchone()["n"]
        == request_count
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM manager_case_events WHERE event_type='case.assigned'")
        .fetchone()["n"]
        == 0
    )


def test_server_current_case_provenance_hash_and_source_are_immutable(reassign_env):
    env = reassign_env
    original = env["repo"].record(env["identities"]["owner"], command(env))
    assert original.revision == 1 and original.state is ReassignHeadState.COMPATIBLE
    request = original.requests[0]
    assert request.goal_ref == env["case"].goal_ref
    assert request.canonical_refs == env["case"].canonical_refs
    assert request.approval_refs == env["case"].approval_refs
    assert request.target.stop_epoch == 0 and request.actor.revocation_epoch == 0
    sql_hash = (
        env["admin"]
        .execute("SELECT app.manager_reassign_value_hash('owner',%s::uuid) h", (request.owner_ref,))
        .fetchone()["h"]
    )
    assert (
        sql_hash
        == request.value_hash
        == reassignment_value_hash(CaseOwnerKind.OWNER, request.owner_ref)
    )
    fresh = env["repository"]()
    assert fresh.record(env["identities"]["owner"], command(env)) == original
    assert fresh.head(env["identities"]["hq_admin"], env["case"].case_id) == original
    assert_unchanged(env, 1)


def test_equal_desired_values_preserve_both_human_requests_without_case_mutation(reassign_env):
    env = reassign_env
    first = env["repo"].record(env["identities"]["owner"], command(env))
    result = env["repo"].record(
        env["identities"]["hq_admin"], command(env, head=1, key="reassign:synthetic-two")
    )
    assert result.revision == 2 and result.state is ReassignHeadState.COMPATIBLE
    assert len(result.requests) == 2 and {r.value_hash for r in result.requests} == {
        first.requests[0].value_hash
    }
    assert {r.actor.authorization_ref for r in result.requests} == {
        env["actors"][r].authorization_ref for r in ("owner", "hq_admin")
    }
    assert_unchanged(env, 2)


def test_different_desired_values_hold_assignment_and_keep_case_reads_and_other_action(
    reassign_env,
):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    held = env["repo"].record(
        env["identities"]["hq_admin"],
        command(env, head=1, assignee="hq_admin", key="reassign:synthetic-two"),
    )
    assert held.state is ReassignHeadState.HOLD and len(held.requests) == 2
    with pytest.raises(ManagerContractConflict):
        env["service"].assign_case(env["identities"]["owner"], env["case"].case_id, assignment(env))
    assert (
        env["service"].case_detail(env["identities"]["owner"], env["case"].case_id).case.case_id
        == env["case"].case_id
    )
    env["service"].acknowledge_case(
        env["identities"]["owner"],
        env["case"].case_id,
        CaseMutationDTO(
            expected_case_version=1,
            idempotency_key="acknowledge:other-action",
            actor_intent="synthetic",
            client_observed_at=datetime.now(UTC),
        ),
    )
    assert (
        env["admin"].execute("SELECT state FROM manager_reassign_heads").fetchone()["state"]
        == "hold"
    )


def test_compatible_apply_commits_case_event_receipt_and_never_resurrects_old_target(reassign_env):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    mutation = assignment(env)
    result = env["service"].assign_case(env["identities"]["owner"], env["case"].case_id, mutation)
    h = env["admin"].execute("SELECT * FROM manager_reassign_heads").fetchone()
    event = (
        env["admin"]
        .execute("SELECT * FROM manager_case_events WHERE event_type='case.assigned'")
        .fetchone()
    )
    assert h["state"] == "applied" and h["head_version"] == 2 and h["applied_case_version"] == 2
    assert (
        h["apply_event_id"] == event["event_id"]
        and h["apply_command_hash"] == event["payload_hash"]
    )
    assert h["apply_command_ref"] in event["evidence_refs"]
    assert [
        r["operation"]
        for r in env["admin"]
        .execute("SELECT operation FROM manager_reassign_audit ORDER BY audit_id")
        .fetchall()
    ] == ["record", "prepare", "applied"]
    assert (
        env["service"].assign_case(env["identities"]["owner"], env["case"].case_id, mutation)
        == result
    )
    with pytest.raises(ManagerContractConflict):
        env["repo"].record(env["identities"]["owner"], command(env))
    assert (
        env["admin"].execute("SELECT count(*) n FROM manager_reassign_requests").fetchone()["n"]
        == 1
    )


def test_double_writer_same_head_commits_exactly_one_request_and_no_partial_head(reassign_env):
    env = reassign_env

    def write(role):
        try:
            return env["repository"]().record(
                env["identities"][role], command(env, key=f"reassign:concurrent-{role}")
            )
        except ManagerContractConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, ("owner", "hq_admin")))
    assert sum(r is not None for r in results) == 1
    assert_unchanged(env, 1)
    assert (
        env["admin"]
        .execute("SELECT head_version FROM manager_reassign_heads")
        .fetchone()["head_version"]
        == 1
    )


@pytest.mark.parametrize("change", ["inactive", "store", "staff"])
def test_prior_participant_current_authority_is_checked_before_append_and_apply(
    reassign_env, change
):
    env = reassign_env
    env["repo"].record(
        env["identities"]["store_manager"], command(env, key="reassign:prior-manager")
    )
    member = env["actors"]["store_manager"].authorization_ref.removeprefix("membership:")
    if change == "inactive":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE id=%s", (member,)
        )
    elif change == "store":
        env["admin"].execute(
            "UPDATE tenant_memberships SET store_id=%s WHERE id=%s", (env["store_two"], member)
        )
    else:
        env["admin"].execute("UPDATE tenant_memberships SET role='staff' WHERE id=%s", (member,))
    with pytest.raises(PermissionDenied):
        env["repo"].record(
            env["identities"]["owner"], command(env, head=1, key="reassign:later-owner")
        )
    with pytest.raises(PermissionDenied):
        env["service"].assign_case(env["identities"]["owner"], env["case"].case_id, assignment(env))
    assert_unchanged(env, 1)


def test_current_caller_revocation_blocks_exact_request_and_case_command_replay(reassign_env):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    mutation = assignment(env)
    env["service"].assign_case(env["identities"]["owner"], env["case"].case_id, mutation)
    member = env["actors"]["owner"].authorization_ref.removeprefix("membership:")
    env["admin"].execute("UPDATE tenant_memberships SET status='revoked' WHERE id=%s", (member,))
    with pytest.raises(PermissionDenied):
        env["service"].assign_case(env["identities"]["owner"], env["case"].case_id, mutation)
    with pytest.raises(PermissionDenied):
        env["repo"].head(env["identities"]["owner"], env["case"].case_id)


def test_same_key_rebound_and_new_case_rebound_leave_original_immutable(reassign_env):
    env = reassign_env
    original = env["repo"].record(env["identities"]["owner"], command(env))
    with pytest.raises(ManagerContractConflict):
        env["repo"].record(env["identities"]["owner"], command(env, assignee="hq_admin"))
    other = env["cases"].create(
        make_case_change(env["tenant"], env["store"], source_fingerprint="b" * 64),
        GucTenantScope(env["tenant"]),
        store_id=env["store"],
    )
    with pytest.raises(ManagerContractConflict):
        env["repo"].record(env["identities"]["owner"], command(env, case=other))
    assert env["repo"].head(env["identities"]["owner"], env["case"].case_id) == original
    assert (
        env["admin"].execute("SELECT count(*) n FROM manager_reassign_heads").fetchone()["n"] == 1
    )


def test_unrelated_version_advance_stale_fails_closed_without_rebase(reassign_env):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    env["service"].acknowledge_case(
        env["identities"]["owner"],
        env["case"].case_id,
        CaseMutationDTO(
            expected_case_version=1,
            idempotency_key="acknowledge:advance",
            actor_intent="synthetic",
            client_observed_at=datetime.now(UTC),
        ),
    )
    current = env["cases"].load(
        env["case"].case_id, GucTenantScope(env["tenant"]), store_id=env["store"]
    )
    with pytest.raises(ManagerContractConflict):
        env["repo"].record(
            env["identities"]["owner"],
            command(env, case=current, head=1, key="reassign:stale-advance"),
        )
    with pytest.raises(ManagerContractConflict):
        env["service"].assign_case(
            env["identities"]["owner"],
            env["case"].case_id,
            assignment(env).model_copy(update={"expected_case_version": 2}),
        )
    assert (
        env["admin"]
        .execute("SELECT target_version FROM manager_reassign_heads")
        .fetchone()["target_version"]
        == 1
    )


@pytest.mark.parametrize(
    "table", ["manager_reassign_requests", "manager_reassign_heads", "manager_reassign_audit"]
)
@pytest.mark.parametrize("verb", ["UPDATE", "DELETE"])
def test_app_has_no_ledger_mutation_or_delete_authority(reassign_env, table, verb):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    with pytest.raises(InsufficientPrivilege), env["app"]() as conn, conn.transaction():
        GucTenantScope(env["tenant"]).apply(conn)
        statement = (
            f"UPDATE {table} SET tenant_id=tenant_id"
            if verb == "UPDATE"
            else f"DELETE FROM {table}"
        )
        conn.execute(statement)


@pytest.mark.parametrize("caller", ["app_empty_manager_context", "admin_empty_context"])
def test_direct_sql_assignment_cannot_hide_hold_by_clearing_gucs(reassign_env, caller):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    env["repo"].record(
        env["identities"]["hq_admin"],
        command(env, head=1, assignee="hq_admin", key="reassign:synthetic-two"),
    )
    if caller == "app_empty_manager_context":
        with pytest.raises(SerializationFailure), env["app"]() as conn, conn.transaction():
            GucTenantScope(env["tenant"]).apply(conn)
            conn.execute("SELECT set_config('app.manager_principal_kind','',true)")
            conn.execute(
                "UPDATE manager_cases SET owner_kind='owner',owner_ref=%s,version=version+1,"
                "lifecycle='assessing' WHERE tenant_id=%s AND case_id=%s",
                (env["actors"]["owner"].principal_id, env["tenant"], env["case"].case_id),
            )
    else:
        with pytest.raises(SerializationFailure), env["admin"].transaction():
            env["admin"].execute("SELECT set_config('app.tenant_id','',true)")
            env["admin"].execute(
                "UPDATE manager_cases SET owner_kind='owner',owner_ref=%s,version=version+1,"
                "lifecycle='assessing' WHERE tenant_id=%s AND case_id=%s",
                (env["actors"]["owner"].principal_id, env["tenant"], env["case"].case_id),
            )
    assert_unchanged(env, 2)


def test_same_owner_case_assigned_event_and_case_delete_are_guarded(reassign_env):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    with pytest.raises(SerializationFailure), env["admin"].transaction():
        env["admin"].execute(
            "DELETE FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
            (env["tenant"], env["case"].case_id),
        )
    change = assign_manager_case(
        case=env["case"],
        expected_tenant_id=env["tenant"],
        expected_store_id=env["store"],
        owner_kind=CaseOwnerKind.OWNER,
        owner_ref=env["actors"]["owner"].principal_id,
        event_id=str(uuid4()),
        idempotency_key="assign:unfenced-event",
        actor_ref=env["actors"]["owner"].principal_id,
        occurred_at=datetime.now(UTC),
    )
    with pytest.raises(SerializationFailure), env["app"]() as conn, conn.transaction():
        GucTenantScope(env["tenant"]).apply(conn)
        with conn.cursor() as cur:
            env["cases"]._insert_event(cur, change.event)
    assert_unchanged(env, 1)


@pytest.mark.parametrize("boundary", ["after_prepare", "after_case_event", "wrong_receipt"])
def test_helper_failure_rolls_back_case_head_audit_and_preserves_pending_request(
    reassign_env, boundary
):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    identity = env["identities"]["owner"]
    event_id = str(uuid4())
    reference = "case-mutation:synthetic-binding"
    change = assign_manager_case(
        case=env["case"],
        expected_tenant_id=env["tenant"],
        expected_store_id=env["store"],
        owner_kind=CaseOwnerKind.OWNER,
        owner_ref=identity.actor_id,
        event_id=event_id,
        idempotency_key="assign:partial-helper",
        actor_ref=identity.actor_id,
        occurred_at=datetime.now(UTC),
        evidence_refs=(reference,),
    )
    with pytest.raises((SerializationFailure, ManagerContractConflict)):
        with env["repo"]._access._tenant_session(env["tenant"]) as (_, cur):
            current = env["cases"].lock_in_transaction(
                cur, env["case"].case_id, GucTenantScope(env["tenant"]), store_id=env["store"]
            )
            env["repo"].prepare_assignment(
                cur,
                current,
                identity=identity,
                owner_kind=change.case.owner_kind,
                owner_ref=change.case.owner_ref,
                event_id=event_id,
                command_ref=reference,
                command_hash=change.event.payload_hash,
            )
            if boundary != "after_prepare":
                updated = env["cases"].compare_and_set_in_transaction(
                    cur, change, 1, GucTenantScope(env["tenant"]), store_id=env["store"]
                )
                if boundary == "wrong_receipt":
                    env["repo"].finish_assignment(
                        cur,
                        updated,
                        event_id=event_id,
                        command_ref="wrong:command",
                        command_hash=change.event.payload_hash,
                    )
    assert_unchanged(env, 1)
    row = env["admin"].execute("SELECT * FROM manager_reassign_heads").fetchone()
    assert row["state"] == "compatible" and row["apply_txid"] is None and row["head_version"] == 1
    assert (
        env["admin"].execute("SELECT count(*) n FROM manager_reassign_audit").fetchone()["n"] == 1
    )


def test_waiting_on_case_rechecks_revocation_without_membership_before_case_lock(reassign_env):
    env = reassign_env
    started = Event()

    def factory():
        conn = env["app"]()
        conn.execute("SET application_name='k08b-case-wait'")
        return conn

    def write():
        started.set()
        return env["repository"](factory).record(env["identities"]["store_manager"], command(env))

    with ThreadPoolExecutor(max_workers=1) as pool:
        with env["app"]() as blocker, blocker.transaction():
            GucTenantScope(env["tenant"]).apply(blocker)
            blocker.execute(
                "SELECT 1 FROM manager_cases WHERE tenant_id=%s AND case_id=%s FOR UPDATE",
                (env["tenant"], env["case"].case_id),
            )
            future = pool.submit(write)
            assert started.wait(2)
            deadline = monotonic() + 3
            while monotonic() < deadline:
                if (
                    env["admin"]
                    .execute(
                        "SELECT 1 FROM pg_stat_activity "
                        "WHERE application_name='k08b-case-wait' AND wait_event_type='Lock'"
                    )
                    .fetchone()
                ):
                    break
                sleep(0.01)
            else:
                pytest.fail("record did not reach the Case lock")
            # A membership-before-Case writer would hold SHARE here and deadlock
            # this revocation behind the still-held Case lock.
            env["admin"].execute("SET lock_timeout='2s'")
            try:
                env["admin"].execute(
                    "UPDATE tenant_memberships SET status='revoked' WHERE id=%s",
                    (env["actors"]["store_manager"].authorization_ref.removeprefix("membership:"),),
                )
            finally:
                env["admin"].execute("SET lock_timeout=DEFAULT")

        with pytest.raises(PermissionDenied):
            future.result(timeout=3)
    assert_unchanged(env, 0)


@pytest.mark.parametrize("denied", [[], ["reassign_case"], ["assign"]])
def test_current_policy_and_compiled_digest_are_not_borrowed_from_old_request(reassign_env, denied):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env))
    env["admin"].execute(
        "INSERT INTO delegation_policy_revocations(id,tenant_id,revocation_epoch,"
        "forbidden_actions,reason_ref,created_by) "
        "VALUES (%s,%s,1,%s,'safety:synthetic','operator')",
        (str(uuid4()), env["tenant"], denied),
    )
    with pytest.raises((ManagerContractConflict, PermissionDenied)):
        env["repo"].record(
            env["identities"]["hq_admin"], command(env, head=1, key="reassign:after-policy")
        )
    with pytest.raises((ManagerContractConflict, PermissionDenied)):
        env["service"].assign_case(env["identities"]["owner"], env["case"].case_id, assignment(env))
    assert (
        env["repo"].head(env["identities"]["owner"], env["case"].case_id).state
        is ReassignHeadState.COMPATIBLE
    )
    assert_unchanged(env, 1)


def test_changed_assignee_role_rejects_apply_without_rewriting_original_desired_value(reassign_env):
    env = reassign_env
    env["repo"].record(env["identities"]["owner"], command(env, assignee="hq_admin"))
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='staff' WHERE id=%s",
        (env["actors"]["hq_admin"].authorization_ref.removeprefix("membership:"),),
    )
    with pytest.raises(PermissionDenied):
        env["service"].assign_case(
            env["identities"]["owner"], env["case"].case_id, assignment(env, assignee="hq_admin")
        )
    assert_unchanged(env, 1)


def test_expired_pending_request_is_hidden_but_hold_is_never_silently_cleared(reassign_env):
    env = reassign_env
    short = env["repository"](retention_seconds=1)
    short.record(env["identities"]["owner"], command(env))
    sleep(1.1)
    with env["access"].session(env["scope"], env["actors"]["owner"]) as cur:
        cur.execute("SELECT payload FROM manager_reassign_requests")
        assert cur.fetchall() == []
    with pytest.raises(ManagerContractConflict):
        short.record(env["identities"]["owner"], command(env))
    with pytest.raises(ManagerContractConflict):
        env["service"].assign_case(env["identities"]["owner"], env["case"].case_id, assignment(env))
    assert_unchanged(env, 1)
    assert (
        env["admin"].execute("SELECT state FROM manager_reassign_heads").fetchone()["state"]
        == "compatible"
    )


def test_participant_revalidation_restores_actual_caller_for_proof_and_audit(reassign_env):
    env = reassign_env
    roles = sorted(("owner", "hq_admin"), key=lambda role: env["actors"][role].principal_id)
    caller, other = roles
    env["repo"].record(env["identities"][other], command(env, key="reassign:other-first"))
    env["repo"].record(
        env["identities"][caller], command(env, head=1, key="reassign:caller-second")
    )
    row = (
        env["admin"]
        .execute("SELECT recorded_by FROM manager_reassign_audit ORDER BY audit_id DESC LIMIT 1")
        .fetchone()
    )
    assert row["recorded_by"] == env["actors"][caller].principal_id
    assert_unchanged(env, 2)


def test_staff_and_role_forged_identity_dto_never_create_a_current_write_grant(reassign_env):
    env = reassign_env
    with pytest.raises(PermissionDenied):
        env["repo"].record(env["identities"]["staff"], command(env))
    forged = ProductIdentity(env["tenant"], env["actors"]["staff"].principal_id, "owner")
    with pytest.raises(PermissionDenied):
        env["repo"].record(forged, command(env))
    assert_unchanged(env, 0)
