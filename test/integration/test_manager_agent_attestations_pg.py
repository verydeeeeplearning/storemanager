"""Actual human confirmation binds a retained native snapshot and current Case version."""

from datetime import UTC, datetime
from time import sleep
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_agent_attestations import (
    PostgresManagerAgentAttestations,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_case_control import PostgresManagerCaseControlCoordinator

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


@pytest.fixture
def confirmation_env(proposed_env):
    repository, _, env, _, _ = proposed_env
    proposal = propose(proposed_env)
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key="accept-proof")
    access = env["access"]
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    service = PostgresManagerAgentAttestations(env["app"])
    case_id = receipt.outcomes[0].case_id
    view = service.review(identity, store_id=env["conversation"].store_ids[0], case_id=case_id)
    return service, identity, view, env


def save(value, *, confirmed=True, key="human-proof-one", **changes):
    service, identity, view, _ = value
    values = dict(
        store_id=view.store_id,
        case_id=view.case_id,
        accepted_snapshot_id=view.accepted_snapshot_id,
        contract_hash=view.contract_hash,
        expected_case_version=view.case_version,
        confirmed=confirmed,
        idempotency_key=key,
    )
    values.update(changes)
    return service.confirm(identity, **values)


def read(value):
    service, identity, view, env = value
    metadata = PostgresManagerRepositoryAccess(env["app"])
    scope = ManagerWorkScope(identity.tenant_id, view.store_id)
    try:
        actor = metadata.resolve_human(identity, scope=scope)
        with metadata.session(scope, actor) as cur:
            return service.read_in_transaction(
                cur,
                tenant_id=identity.tenant_id,
                store_id=view.store_id,
                case_id=view.case_id,
                accepted_snapshot_id=view.accepted_snapshot_id,
                contract_hash=view.contract_hash,
                now=datetime.now(UTC),
            )
    except PermissionDenied:
        return None


def test_positive_human_record_replays_once_and_negative_latest_is_not_completion_proof(
    confirmation_env,
):
    first = save(confirmation_env)
    assert save(confirmation_env) == first == read(confirmation_env)
    negative = save(confirmation_env, confirmed=False, key="human-proof-two")
    assert not negative.confirmed and read(confirmation_env) is None
    service, identity, view, env = confirmation_env
    assert (
        service.review(identity, store_id=view.store_id, case_id=view.case_id).latest_confirmation
        == negative
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_human_attestations")
        .fetchone()["n"]
        == 2
    )
    with pytest.raises(ManagerContractConflict):
        save(confirmation_env, confirmed=False)


@pytest.mark.security
@pytest.mark.parametrize(
    "change", ["contract_hash", "accepted_snapshot_id", "expected_case_version"]
)
def test_another_contract_snapshot_or_case_version_cannot_borrow_human_confirmation(
    confirmation_env, change
):
    replacement = {
        "contract_hash": "b" * 64,
        "accepted_snapshot_id": str(uuid4()),
        "expected_case_version": 999,
    }[change]
    with pytest.raises(ManagerContractConflict):
        save(confirmation_env, **{change: replacement})
    assert read(confirmation_env) is None


@pytest.mark.security
def test_another_current_owner_cannot_read_the_original_acceptors_conditions(confirmation_env):
    service, _, view, env = confirmation_env
    other = env["other"]
    with pytest.raises(PermissionDenied):
        service.review(
            ProductIdentity(other.tenant_id, other.actor_id, other.role),
            store_id=view.store_id,
            case_id=view.case_id,
        )


@pytest.mark.security
def test_current_membership_revocation_rejects_retained_confirmation(confirmation_env):
    save(confirmation_env)
    _, identity, _, env = confirmation_env
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (identity.tenant_id, identity.actor_id),
    )
    assert read(confirmation_env) is None
    with pytest.raises(PermissionDenied):
        save(confirmation_env, key="human-proof-after-revocation")


def test_canonical_stop_changes_case_version_and_invalidates_prior_confirmation(confirmation_env):
    first = save(confirmation_env)
    _, identity, view, env = confirmation_env
    token = str(uuid4())
    case = PostgresManagerCaseControlCoordinator(env["app"]).control(
        case_id=view.case_id,
        store_id=view.store_id,
        scope=GucTenantScope(identity.tenant_id, identity.actor_id, identity.role),
        command="stop",
        expected_version=view.case_version,
        event_id=token,
        idempotency_key="stop-confirmed-work",
        actor_ref=identity.actor_id,
        occurred_at=datetime.now(UTC),
        evidence_refs=("human:explicit-stop",),
    )
    assert case.version > first.case_version and read(confirmation_env) is None
    with pytest.raises(ManagerContractConflict):
        save(confirmation_env, key="human-proof-after-stop")


@pytest.mark.security
def test_database_confirmation_history_is_immutable_for_app(confirmation_env):
    first = save(confirmation_env)
    _, identity, _, env = confirmation_env
    for command in (
        "UPDATE agent_manager_human_attestations SET confirmed=false",
        "DELETE FROM agent_manager_human_attestations",
    ):
        with pytest.raises(InsufficientPrivilege), env["app"]() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            conn.execute(command + " WHERE attestation_id=%s", (first.attestation_id,))


@pytest.mark.security
def test_role_cycle_never_restores_a_positive_record_before_the_latest_negative(confirmation_env):
    service, identity, view, env = confirmation_env
    save(confirmation_env)
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='hq_admin' WHERE user_id=%s", (identity.actor_id,)
    )
    hq = ProductIdentity(identity.tenant_id, identity.actor_id, "hq_admin")
    service.confirm(
        hq,
        store_id=view.store_id,
        case_id=view.case_id,
        accepted_snapshot_id=view.accepted_snapshot_id,
        contract_hash=view.contract_hash,
        expected_case_version=view.case_version,
        confirmed=False,
        idempotency_key="hq-negative-proof",
    )
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='owner' WHERE user_id=%s", (identity.actor_id,)
    )
    assert read(confirmation_env) is None
    fresh = save(confirmation_env, key="owner-fresh-positive")
    assert read(confirmation_env) == fresh


@pytest.mark.security
def test_expired_confirmation_is_hidden_and_only_expired_rows_can_be_purged(proposed_env):
    repository, _, env, _, _ = proposed_env
    repository._retention_seconds = 3
    proposal = propose(proposed_env)
    receipt = repository.confirm(
        reviews(proposal), env["access"], idempotency_key="short-lived-proof"
    )
    access = env["access"]
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    service = PostgresManagerAgentAttestations(env["app"])
    view = service.review(
        identity, store_id=env["conversation"].store_ids[0], case_id=receipt.outcomes[0].case_id
    )
    values = (service, identity, view, env)
    proof = save(values)
    assert service.purge_expired(tenant_id=identity.tenant_id, limit=1) == 0
    sleep(max(0, (proof.expires_at - datetime.now(UTC)).total_seconds()) + 0.05)
    assert read(values) is None
    with env["app"]() as conn:
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
        assert (
            conn.execute("SELECT count(*) FROM agent_manager_human_attestations").fetchone()[0] == 0
        )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_human_attestations")
        .fetchone()["n"]
        == 1
    )
    assert service.purge_expired(tenant_id=identity.tenant_id, limit=1) == 1
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_human_attestations")
        .fetchone()["n"]
        == 0
    )
