"""Frozen private run request survives allocation/link gaps without copying the raw prompt."""

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation, SerializationFailure
from psycopg.types.json import Jsonb
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.delegation_policy import NO_DELEGATION_POLICY_REF
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer

from test.builders import make_identity, make_policy
from test.integration.test_manager_message_processing_pg import claim
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("worker_clock_offset", [-1, 1])
def test_preparation_uses_current_database_time_despite_worker_clock_skew(env, worker_clock_offset):
    from src.infrastructure.persistence.manager_message_run_handoff import (
        PostgresManagerMessageRunHandoff,
    )

    receipt = claim(env)
    source = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300)
    handoff = PostgresManagerMessageRunHandoff(
        source, PostgresManagerRunProducer(source, SimpleNamespace())
    )
    db_before = env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    worker_now = datetime.now(UTC) + timedelta(seconds=worker_clock_offset)
    prepared = handoff.prepare(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        generation=receipt.claim_generation,
        now=worker_now,
    )
    db_after = env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    row = env["admin"].execute("SELECT * FROM agent_manager_message_run_requests").fetchone()
    assert db_before <= prepared.now <= db_after
    assert prepared.now == row["prepared_at"]
    assert prepared.digest == row["input_sha256"]
    assert prepared.now != worker_now
    # Restart preserves the exact frozen request, with the DB's current claim/source checks.
    assert (
        handoff.prepare(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            generation=receipt.claim_generation,
            now=worker_now,
        )
        == prepared
    )


def test_restart_reuses_frozen_request_and_one_actual_link(env):
    from src.infrastructure.persistence.manager_message_run_handoff import (
        PostgresManagerMessageRunHandoff,
    )

    receipt = claim(env)
    source = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300)
    requests = []
    run_id = str(uuid4())

    def allocate(**kwargs):
        requests.append(kwargs)
        if len(requests) == 1:
            identity = make_identity(
                tenant_id=env["access"].tenant_id,
                actor_id=env["access"].actor_id,
                actor_role="owner",
                store_id=kwargs["store_id"],
                run_id=run_id,
                session_id=kwargs["session_id"],
                authority_context=kwargs["authority_context"],
                caller_actor_id=env["access"].actor_id,
                auth_type="on_behalf_of",
            )
            policy = make_policy(
                tenant_id=env["access"].tenant_id,
                data_classification_policy_ref="manager-dc-v1",
                trace_policy_ref="metrics-only-v1",
                delegation_policy_ref=NO_DELEGATION_POLICY_REF,
                allowed_a0_actions=(),
                allowed_tools={},
            )
            env["admin"].execute(
                "INSERT INTO graph_runs(tenant_id,run_id,store_id,capability,status,run_version,"
                "runtime_identity,policy_snapshot,snapshot_schema_version) "
                "VALUES (%s,%s,%s,'mgr01','planning',0,%s,%s,4)",
                (
                    env["access"].tenant_id,
                    run_id,
                    kwargs["store_id"],
                    Jsonb(asdict(identity)),
                    Jsonb(asdict(policy)),
                ),
            )
        return SimpleNamespace(run_id=run_id)

    producer = PostgresManagerRunProducer(source, SimpleNamespace(create=allocate))
    first = PostgresManagerMessageRunHandoff(source, producer)
    # Simulate process loss after canonical run creation, before linking its id.
    prepared = first.prepare(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        generation=receipt.claim_generation,
        now=datetime.now(UTC),
    )
    producer.create_interpretation(
        prepared, env["access"], processor_owner="worker-one", salt_version="synthetic-v1"
    )
    recovered = PostgresManagerMessageRunHandoff(source, producer)
    linked = recovered.ensure(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        generation=receipt.claim_generation,
        salt_version="synthetic-v1",
    )
    assert linked == run_id
    assert requests[0] == requests[1]
    assert (
        recovered.ensure(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            generation=receipt.claim_generation,
            salt_version="synthetic-v1",
        )
        == run_id
    )
    assert len(requests) == 2
    row = env["admin"].execute("SELECT * FROM agent_manager_message_run_requests").fetchone()
    assert row["input_sha256"] == prepared.digest and str(row["run_id"]) == run_id
    assert "body" not in row and "payload" not in row
    from src.application.use_cases.process_manager_message import ProcessManagerMessage

    worker = ProcessManagerMessage(
        env["processing"], env["processing"], recovered, lease_seconds=60, max_attempts=3
    )
    assert (
        worker.execute(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            salt_version="synthetic-v1",
            now=datetime.now(UTC),
        ).run_id
        == run_id
    )
    assert len(requests) == 2

    with source._processing._session(env["access"]) as cur:
        with pytest.raises(ForeignKeyViolation, match="immutable"):
            cur.execute("UPDATE agent_manager_message_run_requests SET run_id=%s", (str(uuid4()),))


@pytest.mark.security
@pytest.mark.parametrize("change", ["hash", "owner", "generation", "expiry"])
def test_raw_app_cannot_rewrite_a_frozen_request(env, change):
    from src.infrastructure.persistence.manager_message_run_handoff import (
        PostgresManagerMessageRunHandoff,
    )

    receipt = claim(env)
    source = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300)
    handoff = PostgresManagerMessageRunHandoff(
        source, PostgresManagerRunProducer(source, SimpleNamespace())
    )
    handoff.prepare(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        generation=receipt.claim_generation,
        now=datetime.now(UTC),
    )
    clause = {
        "hash": "input_sha256='" + "0" * 64 + "'",
        "owner": "processor_owner='other-worker'",
        "generation": "claim_generation=claim_generation+1",
        "expiry": "expires_at=expires_at+interval '1 minute'",
    }[change]
    with pytest.raises((ForeignKeyViolation, SerializationFailure)):
        with source._processing._session(env["access"]) as cur:
            cur.execute("UPDATE agent_manager_message_run_requests SET " + clause)


@pytest.mark.security
@pytest.mark.parametrize("change", ["name", "membership", "generation"])
def test_rebound_private_source_never_attempts_allocation(env, change):
    from src.infrastructure.persistence.manager_message_run_handoff import (
        PostgresManagerMessageRunHandoff,
    )

    receipt = claim(env)
    source = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300)
    handoff = PostgresManagerMessageRunHandoff(
        source,
        PostgresManagerRunProducer(
            source,
            SimpleNamespace(
                create=lambda **kw: (_ for _ in ()).throw(AssertionError("unexpected allocation"))
            ),
        ),
    )
    handoff.prepare(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        generation=receipt.claim_generation,
        now=datetime.now(UTC),
    )
    if change == "name":
        env["admin"].execute(
            "UPDATE stores SET name='changed' WHERE id=%s", (env["conversation"].store_ids[0],)
        )
    elif change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    from src.domain.errors import IllegalTransition

    with pytest.raises((PermissionDenied, ManagerContractConflict, IllegalTransition)):
        handoff.ensure(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            generation=receipt.claim_generation + (change == "generation"),
            salt_version="synthetic-v1",
        )


def test_actual_run_factory_rejection_does_not_claim_a_link_or_worker_success(env):
    from src.infrastructure.persistence.manager_message_run_handoff import (
        PostgresManagerMessageRunHandoff,
    )
    from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    receipt = claim(env)
    source = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300)
    handoff = PostgresManagerMessageRunHandoff(
        source,
        PostgresManagerRunProducer(
            source,
            PostgresAgentRunFactory(env["app"], policy_provider=PostgresPolicyProvider(env["app"])),
        ),
    )
    with pytest.raises(InvalidValue, match="not enabled"):
        handoff.ensure(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            generation=receipt.claim_generation,
            salt_version="synthetic-v1",
        )
    row = env["admin"].execute("SELECT run_id FROM agent_manager_message_run_requests").fetchone()
    assert row["run_id"] is None
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 0
