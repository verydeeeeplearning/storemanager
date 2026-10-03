"""Actual source validation feeds the canonical factory; staged admission stays closed."""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.delegation_policy import NO_DELEGATION_POLICY_REF
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

from test.builders import make_run_context
from test.integration.test_manager_message_processing_pg import claim
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


def input_for(env):
    claim(env)
    source = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300)
    snap = source.load_claimed(
        env["message"].message_id,
        env["access"],
        processor_owner="worker-one",
        generation=1,
        now=datetime.now(UTC),
    )
    return source, snap.interpretation_input(scope=ManagerWorkScope(env["access"].tenant_id, None))


def test_source_bound_producer_does_not_bypass_actual_runtime_admission(env):
    source, value = input_for(env)
    runs = PostgresAgentRunFactory(env["app"], policy_provider=PostgresPolicyProvider(env["app"]))
    with pytest.raises(InvalidValue, match="not enabled"):
        PostgresManagerRunProducer(source, runs).create_interpretation(
            value, env["access"], processor_owner="worker-one", salt_version="synthetic-v1"
        )
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 0


@pytest.mark.security
def test_current_source_revocation_prevents_even_a_factory_attempt(env):
    source, value = input_for(env)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (env["access"].actor_id,)
    )
    runs = SimpleNamespace(create=lambda **kwargs: (_ for _ in ()).throw(AssertionError()))
    with pytest.raises(PermissionDenied):
        PostgresManagerRunProducer(source, runs).create_interpretation(
            value, env["access"], processor_owner="worker-one", salt_version="synthetic-v1"
        )


def test_run_request_has_stable_generation_key_and_no_private_body_or_storage_ref(env):
    source, value = input_for(env)
    seen = []
    runs = SimpleNamespace(create=lambda **kwargs: seen.append(kwargs) or "captured-request")
    producer = PostgresManagerRunProducer(source, runs)
    for _ in range(2):
        assert (
            producer.create_interpretation(
                value, env["access"], processor_owner="worker-one", salt_version="synthetic-v1"
            )
            == "captured-request"
        )
    assert seen[0] == seen[1]
    assert seen[0]["store_id"] is None
    authority = seen[0]["authority_context"]
    assert authority["manager_input_sha256"] == value.digest
    assert authority["manager_instruction_ref"] == "manager.intake.v1"
    assert value.text not in str(authority) and "private-conversation:" not in str(authority)
    context = make_run_context(
        capability="mgr01",
        tenant_id=value.scope.tenant_id,
        store_id=None,
        actor_id=value.owner_actor_id,
        caller_actor_id=value.owner_actor_id,
        actor_role=env["access"].role,
        authority_context=authority,
    )
    context = replace(
        context,
        policy=replace(
            context.policy,
            data_classification_policy_ref="manager-dc-v1",
            trace_policy_ref="metrics-only-v1",
            delegation_policy_ref=NO_DELEGATION_POLICY_REF,
        ),
    )
    assert producer.restore_interpretation(context, env["access"]) == value
    env["admin"].execute(
        "UPDATE stores SET name='이름 변경' WHERE id=%s", (env["conversation"].store_ids[0],)
    )
    with pytest.raises(PermissionDenied, match="source changed"):
        producer.restore_interpretation(context, env["access"])
