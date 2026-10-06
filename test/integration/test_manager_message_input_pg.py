"""Actual claimed private message -> frozen model input, fenced again before use."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource

from test.integration.test_manager_conversations_pg import (
    append_text,
    build_conversation_env,
    create,
)
from test.integration.test_manager_message_processing_pg import claim
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


def source_input(env, *, lease_seconds=30):
    claim(env, lease_seconds=lease_seconds)
    source = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300)
    snapshot = source.load_claimed(
        env["message"].message_id,
        env["access"],
        processor_owner="worker-one",
        generation=1,
        now=datetime.now(UTC),
    )
    value = snapshot.interpretation_input(
        scope=ManagerWorkScope(env["access"].tenant_id, env["conversation"].store_ids[0])
    )
    return source, snapshot, value


def validate(source, env, value):
    return source.validate_interpretation(
        value, env["access"], processor_owner="worker-one", now=datetime.now(UTC)
    )


def test_real_claim_freezes_text_source_version_and_store_names_without_private_refs(env):
    source, snapshot, value = source_input(env)
    assert value.text == "오늘 메뉴 원가를 확인해 주세요."
    assert value.basis[0].evidence_ref == f"manager-message:{env['message'].message_id}"
    assert value.basis[0].version == env["message"].sequence
    assert value.expires_at == snapshot.message.created_at + timedelta(seconds=300)
    assert value.expires_at > snapshot.processing.lease_until
    assert value.targets[0].label
    assert "private-conversation:" not in value.model_payload()
    assert env["access"].actor_id not in value.model_payload()
    assert value.text not in repr(snapshot)
    with pytest.raises(InvalidValue):
        replace(snapshot, body="원문과 다른 지시입니다.")
    checked_at = validate(source, env, value)
    assert (
        snapshot.loaded_at
        <= checked_at
        <= env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    )
    assert (
        env["processing"]
        .processing_receipt(value.message_id, env["access"], now=datetime.now(UTC))
        .status.value
        == "processing"
    )


@pytest.mark.security
@pytest.mark.parametrize("mismatch", ["owner", "generation", "other_actor", "expired"])
def test_no_private_input_can_be_loaded_through_an_invalid_claim(env, mismatch):
    claim(env, lease_seconds=1 if mismatch == "expired" else 30)
    args = dict(processor_owner="worker-one", generation=1, now=datetime.now(UTC))
    access = env["access"]
    if mismatch == "owner":
        args["processor_owner"] = "another-worker"
    elif mismatch == "generation":
        args["generation"] = 2
    elif mismatch == "other_actor":
        access = env["other"]
    else:
        sleep(1.1)
        args["now"] -= timedelta(days=1)
    with pytest.raises((IllegalTransition, PermissionDenied)):
        PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300).load_claimed(
            env["message"].message_id, access, **args
        )


@pytest.mark.security
@pytest.mark.parametrize("change", ["membership", "store_name", "text", "evidence"])
def test_current_change_fences_prepared_model_input(env, change):
    source, _, value = source_input(env)
    if change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "store_name":
        env["admin"].execute(
            "UPDATE stores SET name='새 이름' WHERE id=%s", (value.scope.store_id,)
        )
    elif change == "text":
        value = replace(value, text="다른 일을 요청합니다.")
    else:
        value = replace(value, basis=(replace(value.basis[0], version=99),))
    with pytest.raises((PermissionDenied, InvalidValue)):
        validate(source, env, value)


def test_declared_out_of_scope_store_is_never_added_to_target_options(env):
    _, snapshot, _ = source_input(env)
    with pytest.raises(PermissionDenied):
        snapshot.interpretation_input(
            scope=ManagerWorkScope(env["access"].tenant_id, env["seeds"]["store_b"])
        )


@pytest.mark.security
def test_longer_retained_input_cannot_be_used_after_processing_lease_expiry(env):
    source, snapshot, value = source_input(env, lease_seconds=1)
    assert value.expires_at > snapshot.processing.lease_until
    sleep(1.1)
    with pytest.raises((IllegalTransition, PermissionDenied)):
        source.validate_interpretation(
            value,
            env["access"],
            processor_owner="worker-one",
            now=snapshot.processing.lease_until - timedelta(days=1),
        )


def test_input_ttl_expires_on_the_database_clock_even_with_a_slow_worker(env):
    claim(env)
    source = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=1)
    snapshot = source.load_claimed(
        env["message"].message_id,
        env["access"],
        processor_owner="worker-one",
        generation=1,
        now=datetime.now(UTC) - timedelta(days=1),
    )
    assert snapshot.expires_at < snapshot.processing.lease_until
    sleep(1.1)
    with pytest.raises(PermissionDenied, match="current private source"):
        source.load_claimed(
            env["message"].message_id,
            env["access"],
            processor_owner="worker-one",
            generation=1,
            now=snapshot.loaded_at - timedelta(days=1),
        )


@pytest.mark.parametrize("duration", [0, -1, True, 31536001])
def test_input_requires_explicit_bounded_lifetime(env, duration):
    with pytest.raises(InvalidValue):
        PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=duration)


def test_multiple_stores_have_distinguishable_aliases_and_canonical_token_mapping(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    import json

    from src.infrastructure.persistence.manager_message_processing import (
        PostgresManagerMessageProcessingRepository,
    )

    value = build_conversation_env(seed_tenants, pg_admin, app_conn_factory)
    second = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'분점')",
        (second, value["access"].tenant_id),
    )
    value["access"] = replace(
        value["access"], authorized_store_ids=value["access"].authorized_store_ids | {second}
    )
    value["conversation"] = replace(
        value["conversation"], store_ids=(*value["conversation"].store_ids, second)
    )
    value["processing"] = PostgresManagerMessageProcessingRepository(
        app_conn_factory, maintenance_conn_factory=admin_conn_factory
    )
    create(value)
    value["message"] = append_text(
        value, now=datetime.now(UTC), body="분점의 원가를 확인해 주세요."
    )
    source, snapshot, _ = source_input(value)
    wide = snapshot.interpretation_input(scope=ManagerWorkScope(value["access"].tenant_id, None))
    options = json.loads(wide.model_payload())["target_options"]
    assert len(options) == 2 and len({item["label"] for item in options}) == 2
    token = next(item["option_ref"] for item in options if item["label"] == "분점")
    assert next(t.reference for t in wide.targets if t.token == token) == f"store:{second}"
    assert second not in wide.model_payload()
    checked_at = validate(source, value, wide)
    assert (
        snapshot.loaded_at
        <= checked_at
        <= value["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    )


@pytest.mark.security
def test_revocation_between_framework_model_turns_prevents_the_next_provider_call(env):
    from types import SimpleNamespace

    from test.unit.agents.test_manager_intelligence import context

    source, _, value = source_input(env)

    class Provider:
        calls = 0

        def complete(self, request, policy, budget):
            self.calls += 1
            env["admin"].execute(
                "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
                (env["access"].actor_id,),
            )
            return SimpleNamespace(
                decision="EXECUTE", output_ref="자료를 확인하겠습니다.", tool_calls=()
            )

    def current(candidate, stage):
        assert stage == "interpret"
        return validate(source, env, candidate)

    from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence

    provider = Provider()
    interpreter = GatewayManagerIntelligence(context(value), provider, source_validator=current)
    with pytest.raises(PermissionDenied):
        interpreter.interpret(value)
    assert provider.calls == 1


@pytest.mark.security
def test_revocation_after_input_load_prevents_even_the_first_provider_call(env):
    from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence

    from test.unit.agents.test_manager_intelligence import Gateway, classification, context

    source, _, value = source_input(env)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["access"].actor_id,),
    )
    provider = Gateway([classification()])
    interpreter = GatewayManagerIntelligence(
        context(value),
        provider,
        source_validator=lambda candidate, stage: validate(source, env, candidate),
    )
    with pytest.raises(PermissionDenied):
        interpreter.interpret(value)
    assert provider.calls == []
