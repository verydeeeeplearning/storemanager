"""PLAN_70 current private source -> one actual canonical service run transaction."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.application.run_context import RunContextResolver
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

from test.builders import make_policy
from test.integration.test_manager_message_processing_pg import claim
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


@pytest.fixture
def wakeups(env):
    from test.builders import make_identity

    identity = make_identity()
    bundle = {
        field: getattr(identity, field)
        for field in (
            "graph_version",
            "executable_digest",
            "prompt_version",
            "agent_version",
            "tool_registry_version",
            "model_policy_version",
            "policy_version",
            "okf_commit_sha",
            "ruleset_version",
        )
    }
    env["admin"].execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,'mgr01','manager-v1',"
        "'known_good',100,%s,'claude')",
        (env["access"].tenant_id, Jsonb(bundle)),
    )
    env["admin"].execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,active,change_reason_ref) VALUES (%s,%s,'manager-2026-10',1,true,"
        "'audit://plan70/manager')",
        (env["access"].tenant_id, str(uuid4())),
    )
    # Only policy contents are deterministic. Actual factory allocation freezes
    # identity, canary assignment, graph run and policy inside the source transaction.
    policy = make_policy(
        tenant_id=env["access"].tenant_id,
        budget_caps={
            "max_turns": 40,
            "step_budget": 400,
            "max_input_tokens": 20_000,
            "max_output_tokens": 20_000,
            "max_cost_krw": 10_000,
            "max_no_progress_turns": 20,
            "max_repeated_tool_calls": 30,
        },
    )
    factory = PostgresAgentRunFactory(
        env["app"],
        policy_provider=SimpleNamespace(snapshot_from_cursor=lambda *_args, **_kwargs: policy),
        staged_admission=frozenset({"mgr01"}),
    )
    repository = PostgresManagerAgentWakeups(
        PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=300),
        factory,
        access_resolver=PostgresManagerConversationAccess(env["app"]),
    )
    claim(env)
    return repository


def ensure(wakeups, env, **changes):
    options = dict(owner="worker-one", generation=1, salt_version="manager-routing-v1")
    options.update(changes)
    return wakeups.ensure_message(env["message"].message_id, env["access"], **options)


def context(env, result):
    access = env["access"]
    return RunContextResolver(
        run_store=PostgresRunStateStore(env["app"]), staged_admission=frozenset({"mgr01"})
    ).resolve(result.run_id, GucTenantScope(access.tenant_id, access.actor_id, access.role))


def test_canonical_run_is_service_owned_and_replayed_once_across_claim_generation(wakeups, env):
    first = ensure(wakeups, env)
    assert first.status == "created"
    ctx = context(env, first)
    principal = (
        env["admin"].execute("SELECT principal_id FROM proactive_service_principals").fetchone()
    )
    assert ctx.identity.actor_id == str(principal["principal_id"])
    assert ctx.identity.actor_role == ctx.identity.auth_type == "platform_service_account"
    assert ctx.identity.caller_actor_id == env["access"].actor_id
    assert ctx.identity.store_id == env["conversation"].store_ids[0]
    assert ctx.identity.thread_id.endswith(f"manager-agent:{env['message'].message_id}")
    second = ensure(wakeups, env)
    assert second.status == "existing" and second.run_id == first.run_id
    env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=1,
        now=datetime.now(UTC),
        error_code="worker_restarted",
        max_attempts=3,
        retry_at=datetime.now(UTC) + timedelta(milliseconds=30),
    )
    sleep(0.05)
    restarted = claim(env, owner="worker-two")
    third = ensure(wakeups, env, owner="worker-two", generation=restarted.claim_generation)
    assert third.run_id == first.run_id
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 1
    assert env["admin"].execute("SELECT count(*) n FROM agent_manager_wakeups").fetchone()["n"] == 1
    assert wakeups.load_input(ctx) == "오늘 메뉴 원가를 확인해 주세요."


@pytest.mark.security
@pytest.mark.parametrize("change", ["membership", "role", "retention", "service", "forged_actor"])
def test_each_call_rechecks_current_actor_service_and_retention(wakeups, env, change):
    ctx = context(env, ensure(wakeups, env))
    assert wakeups.assert_current(ctx) is None
    if change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "role":
        env["admin"].execute(
            "UPDATE tenant_memberships SET role='hq_admin' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "retention":
        env["admin"].execute(
            "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 millisecond'"
        )
    elif change == "service":
        env["admin"].execute(
            "UPDATE proactive_service_principals SET credential_version='manager-rotated',"
            "revocation_epoch=revocation_epoch+1,change_reason_ref='audit://rotation'"
        )
    else:
        ctx = replace(ctx, identity=replace(ctx.identity, caller_actor_id=env["other"].actor_id))
    with pytest.raises(PermissionDenied):
        wakeups.assert_current(ctx)
    with pytest.raises(PermissionDenied):
        wakeups.load_input(ctx)


def test_authority_failure_before_or_inside_allocation_rolls_back_everything(
    wakeups, env, monkeypatch
):
    def reject(*_args, **_kwargs):
        raise InvalidValue("policy unavailable")

    monkeypatch.setattr(wakeups._runs._policy_provider, "snapshot_from_cursor", reject)
    with pytest.raises(InvalidValue, match="policy unavailable"):
        ensure(wakeups, env)
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 0
    assert env["admin"].execute("SELECT count(*) n FROM agent_manager_wakeups").fetchone()["n"] == 0


def test_another_live_conversation_run_keeps_next_message_waiting(wakeups, env):
    first = ensure(wakeups, env)
    conversation = env["repo"].load(
        env["conversation"].conversation_id, env["access"], now=datetime.now(UTC)
    )
    second = env["repo"].append_text(
        conversation.conversation_id,
        env["access"],
        "다음 업무도 확인해 주세요.",
        client_message_id=str(uuid4()),
        expected_version=conversation.version,
        idempotency_key="second-message",
        request_hash="c" * 64,
        now=datetime.now(UTC),
    )
    env["processing"].claim(
        second.message_id,
        env["access"],
        owner="worker-one",
        now=datetime.now(UTC),
        lease_seconds=30,
        max_attempts=3,
    )
    waiting = wakeups.ensure_message(
        second.message_id,
        env["access"],
        owner="worker-one",
        generation=1,
        salt_version="manager-routing-v1",
    )
    assert waiting.status == "waiting" and waiting.run_id is None
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 1
    # Only the terminal original run releases conversation admission.
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (first.run_id,)
    )
    next_run = wakeups.ensure_message(
        second.message_id,
        env["access"],
        owner="worker-one",
        generation=1,
        salt_version="manager-routing-v1",
    )
    assert next_run.status == "created" and next_run.run_id != first.run_id


def test_competing_workers_replay_the_same_message_run(wakeups, env):
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = tuple(workers.map(lambda _: ensure(wakeups, env), range(2)))
    assert {result.status for result in results} == {"created", "existing"}
    assert len({result.run_id for result in results}) == 1
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 1


@pytest.mark.parametrize("selected", [False, True])
def test_multi_store_selection_is_loaded_from_accepted_source(wakeups, env, selected):
    second_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'분점')",
        (second_store, env["access"].tenant_id),
    )
    access = replace(
        env["access"],
        authorized_store_ids=frozenset({*env["access"].authorized_store_ids, second_store}),
    )
    item = replace(
        env["conversation"],
        conversation_id=str(uuid4()),
        store_ids=tuple(sorted(access.authorized_store_ids)),
    )
    env["repo"].create(
        item, access, idempotency_key="multi-store", request_hash="d" * 64, now=datetime.now(UTC)
    )
    source = env["repo"].append_text(
        item.conversation_id,
        access,
        "선택한 매장을 확인해 주세요.",
        client_message_id=str(uuid4()),
        expected_version=1,
        idempotency_key="multi-message",
        request_hash="e" * 64,
        now=datetime.now(UTC),
        selected_store_id=second_store if selected else None,
    )
    env["processing"].claim(
        source.message_id,
        access,
        owner="worker-one",
        now=datetime.now(UTC),
        lease_seconds=30,
        max_attempts=3,
    )
    result = wakeups.ensure_message(
        source.message_id,
        access,
        owner="worker-one",
        generation=1,
        salt_version="manager-routing-v1",
    )
    if selected:
        assert result.status == "created" and result.wakeup.store_id == second_store
    else:
        assert result.status == "selection_required" and result.run_id is None
        assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 0
    with pytest.raises(PermissionDenied, match="accepted message selection"):
        wakeups.ensure_message(
            source.message_id,
            access,
            owner="worker-one",
            generation=1,
            salt_version="manager-routing-v1",
            selected_store_id=env["conversation"].store_ids[0],
        )
