"""Actual app-role policy clocks and private TTL waits; parent owns PG execution.

Only host clocks drift. Policies, source timestamps, input digests and run pins
come from their existing writers. Barriers observe real SQL waits and natural
DB expiry; they never edit the source clock or loosen a database guard.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest
import src.infrastructure.persistence.manager_plan_preparation as preparation_module
import src.infrastructure.persistence.manager_work_evidence as work_module
import src.infrastructure.policy.postgres_policy_provider as provider_module
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.domain.entities.manager_intelligence import ManagerInterpretationItem
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.delegation_policy import (
    NO_DELEGATION_POLICY_REF,
    DelegationScope,
    create_delegation_policy_version,
)
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
)
from src.infrastructure.persistence.manager_event_repository import PostgresManagerEventRepository
from src.infrastructure.persistence.manager_interpretation_repository import (
    PostgresManagerInterpretationRepository,
)
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.persistence.manager_plan_preparation import PostgresManagerPlanPreparer
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.manager_decision_runtime import ManagerDecisionRuntimeResolver
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

from test.builders import make_identity, make_run_context
from test.integration.test_manager_interpretation_checkpoint_pg import checkpoint as checkpoint
from test.integration.test_manager_message_processing_pg import claim
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import BUNDLE, MODEL, _artifacts
from test.integration.test_manager_work_evidence_pg import seed_margin, setup_work

pytestmark = pytest.mark.integration


def database_now(env):
    return env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def freeze_host(monkeypatch, module, value):
    class HostDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)

    monkeypatch.setattr(module, "datetime", HostDatetime)


def assert_app(cur):
    cur.execute(
        "SELECT current_user AS role,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
    )
    role = cur.fetchone()
    assert role["role"] == "app" and not role["rolsuper"] and not role["rolbypassrls"]


def seed_policy(env, *, effective_from=None, expires_at=None):
    now = database_now(env)
    access = env["access"]
    policy = create_delegation_policy_version(
        policy_id=str(uuid4()),
        tenant_id=access.tenant_id,
        scope_kind=DelegationScope.FEATURE,
        store_id=None,
        feature_id="F05",
        version=1,
        goal="Review bounded margin facts.",
        thresholds={},
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=("compute_margin",),
        a1_bundle_limits={},
        forbidden_actions=(),
        retention_days=30,
        effective_from=effective_from or now - timedelta(minutes=1),
        expires_at=expires_at or now + timedelta(minutes=1),
        created_by=access.actor_id,
        approved_by=access.actor_id,
        supersedes_version=None,
    )
    stored, replay = PostgresDelegationPolicyRepository(env["app"]).create_version(
        policy,
        expected_version=0,
        idempotency_key=f"clock-policy-{uuid4()}",
        request_hash=policy.canonical_hash,
        scope=GucTenantScope(access.tenant_id, access.actor_id, access.role),
    )
    assert stored == policy and not replay
    return policy


@pytest.fixture
def policy_env(env):
    tenant = env["access"].tenant_id
    env["admin"].execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant, Jsonb([MODEL]), Jsonb(["manager_margin_evidence", "manager_margin_compute"])),
    )
    env["admin"].execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,'mgr01','mgr01-v1',"
        "'known_good',100,%s,%s)",
        (tenant, Jsonb(BUNDLE), MODEL),
    )
    registry = StaticToolRegistry()
    env["provider"] = PostgresPolicyProvider(env["app"], registry=registry)
    env["registry"] = registry
    return env


def planning_identity(env):
    access = env["access"]
    return make_identity(
        tenant_id=access.tenant_id,
        store_id=env["conversation"].store_ids[0],
        actor_id=access.actor_id,
        actor_role=access.role,
        auth_type="on_behalf_of",
        caller_actor_id=access.actor_id,
        model_name=MODEL,
        **BUNDLE,
        authority_context={
            "manager_stage": "plan",
            "manager_feature_id": "F05",
            "manager_instruction_ref": "manager.margin.v1",
            "manager_subject_kind": "intent_draft",
            "manager_subject_id": str(uuid4()),
        },
    )


def snapshot(env, identity, *, observer=db_now):
    with env["processing"]._session(env["access"]) as cur:
        assert_app(cur)
        return env["provider"].snapshot_from_cursor(
            cur, identity, capability="mgr01", observe_now=observer
        )


def with_preview(identity, policy):
    return replace(
        identity,
        authority_context={
            **identity.authority_context,
            "manager_draft_policy_ref": policy.delegation_policy_ref,
            "manager_draft_policy_version": policy.delegation_policy_version,
            "manager_draft_policy_hash": policy.delegation_policy_hash,
            "manager_draft_authorization_digest": policy.compiled_authorization_digest,
        },
    )


def factory(env):
    return PostgresAgentRunFactory(
        env["app"],
        policy_provider=env["provider"],
        artifact_resolver=_artifacts(),
        staged_admission=frozenset({"mgr01"}),
    )


def create_run(runs, identity, key):
    return runs.create(
        tenant_id=identity.tenant_id,
        store_id=identity.store_id,
        actor_id=identity.actor_id,
        actor_role=identity.actor_role,
        session_id=identity.session_id,
        capability="mgr01",
        idempotency_key=key,
        salt_version="synthetic-clock-v1",
        authority_context=identity.authority_context,
    )


def counts(env):
    return tuple(
        env["admin"].execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        for table in ("graph_runs", "runtime_canary_assignments", "agent_manager_work_evidence")
    )


@pytest.mark.parametrize("minutes", [-15, 15])
def test_app_provider_selects_db_effective_policy_with_skewed_host(
    policy_env, monkeypatch, minutes
):
    env = policy_env
    policy = seed_policy(env)
    identity = planning_identity(env)
    freeze_host(monkeypatch, provider_module, database_now(env) + timedelta(minutes=minutes))
    current = snapshot(env, identity)
    assert current.delegation_policy_ref == f"delegation-policy:{policy.policy_id}"
    # Compatibility: opt-in absent still has the original host-clock semantics.
    with env["processing"]._session(env["access"]) as cur:
        legacy = env["provider"].snapshot_from_cursor(cur, identity, capability="mgr01")
    assert legacy.delegation_policy_ref != current.delegation_policy_ref


@pytest.mark.parametrize("minutes", [-15, 15])
def test_current_mgr01_review_keeps_db_policy_and_real_runtime_pins(
    policy_env, monkeypatch, minutes
):
    env = policy_env
    policy = seed_policy(env)
    identity = planning_identity(env)
    initial = snapshot(env, identity)
    identity = with_preview(identity, initial)
    access = PostgresManagerRepositoryAccess(env["app"])
    repository = PostgresManagerDecisionRepository(
        access,
        PostgresManagerEventRepository(
            access,
            retention_policy_ref="retention:synthetic-policy-clock",
            retention_seconds=3600,
        ),
        ManagerDecisionRuntimeResolver(_artifacts(), env["registry"]),
        env["provider"],
        retention_policy_ref="retention:synthetic-policy-clock",
        retention_seconds=3600,
        source_freshness_seconds=3600,
        validation_keys={identity.tenant_id: b"synthetic-clock-validation-key!!!"},
    )
    freeze_host(monkeypatch, provider_module, database_now(env) + timedelta(minutes=minutes))
    with env["processing"]._session(env["access"]) as cur:
        assert_app(cur)
        current, binding = repository.review_binding(
            cur,
            identity,
            ManagerWorkScope(identity.tenant_id, identity.store_id),
            "F05",
            "mgr01",
        )
    assert current == initial
    assert current.delegation_policy_ref == f"delegation-policy:{policy.policy_id}"
    assert binding.runtime_artifact_ref == "mgr01-v1"
    assert binding.executable_digest == identity.executable_digest
    assert counts(env) == (0, 0, 0)


@pytest.mark.parametrize("minutes", [-15, 15])
def test_new_live_mgr01_run_freezes_db_policy_without_rewriting_preview(
    policy_env, monkeypatch, minutes
):
    env = policy_env
    policy = seed_policy(env)
    initial = snapshot(env, planning_identity(env))
    identity = with_preview(planning_identity(env), initial)
    original = dict(identity.authority_context)
    freeze_host(monkeypatch, provider_module, database_now(env) + timedelta(minutes=minutes))
    created = create_run(factory(env), identity, "phase3-new-live")
    row = (
        env["admin"]
        .execute(
            "SELECT runtime_identity,policy_snapshot FROM graph_runs WHERE run_id=%s",
            (created.run_id,),
        )
        .fetchone()
    )
    assert created.created and counts(env) == (1, 1, 0)
    assert row["runtime_identity"]["authority_context"] == original
    assert row["policy_snapshot"] == json.loads(json.dumps(asdict(initial)))
    assert (
        row["policy_snapshot"]["delegation_policy_ref"] == f"delegation-policy:{policy.policy_id}"
    )
    assert identity.authority_context == original


def wait_until_db(env, boundary, *, seconds=5):
    deadline = monotonic() + seconds
    while database_now(env) < boundary:
        assert monotonic() < deadline, "actual database boundary did not arrive"
        sleep(0.01)


def test_existing_run_replay_preserves_frozen_policy_after_real_expiry(policy_env):
    env = policy_env
    policy = seed_policy(env, expires_at=database_now(env) + timedelta(seconds=2))
    initial = snapshot(env, planning_identity(env))
    identity = with_preview(planning_identity(env), initial)
    runs = factory(env)
    first = create_run(runs, identity, "phase3-existing-replay")
    row = (
        env["admin"].execute("SELECT * FROM graph_runs WHERE run_id=%s", (first.run_id,)).fetchone()
    )
    before = counts(env)
    wait_until_db(env, policy.expires_at)
    assert snapshot(env, identity).delegation_policy_ref != initial.delegation_policy_ref
    replay = create_run(runs, identity, "phase3-existing-replay")
    assert replay.run_id == first.run_id and not replay.created
    assert counts(env) == before
    assert (
        env["admin"].execute("SELECT * FROM graph_runs WHERE run_id=%s", (first.run_id,)).fetchone()
        == row
    )


def test_expired_preview_policy_refuses_new_run_and_rolls_back_assignment(policy_env):
    env = policy_env
    policy = seed_policy(env, expires_at=database_now(env) + timedelta(seconds=2))
    initial = snapshot(env, planning_identity(env))
    identity = with_preview(planning_identity(env), initial)
    original = dict(identity.authority_context)
    wait_until_db(env, policy.expires_at)
    with pytest.raises(InvalidValue, match="preview policy changed"):
        create_run(factory(env), identity, "phase3-expired-preview")
    assert counts(env) == (0, 0, 0) and identity.authority_context == original


def wait_for_block(env, future, blocker_pid, worker_pid):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        blocked = (
            env["admin"]
            .execute("SELECT %s=ANY(pg_blocking_pids(%s)) AS blocked", (blocker_pid, worker_pid))
            .fetchone()["blocked"]
        )
        if blocked:
            return
        if future.done():
            future.result()
            pytest.fail("worker returned before the real SQL lock wait")
        sleep(0.01)
    pytest.fail("actual SQL lock wait was not observed")


def test_policy_observer_is_after_actual_tenant_share_wait_and_effective_boundary(
    policy_env, monkeypatch
):
    env = policy_env
    old_host = database_now(env)
    policy = seed_policy(env, effective_from=old_host + timedelta(seconds=2))
    identity = planning_identity(env)
    freeze_host(monkeypatch, provider_module, old_host)
    connected = Event()
    pids, observed = [], []

    def run():
        with env["app"]() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.actor_role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                assert_app(cur)
                cur.execute("SELECT pg_backend_pid() AS pid")
                pids.append(cur.fetchone()["pid"])
                connected.set()

                def observe(same_cur):
                    assert same_cur is cur
                    value = db_now(cur)
                    observed.append(value)
                    return value

                return env["provider"].snapshot_from_cursor(
                    cur, identity, capability="mgr01", observe_now=observe
                )

    with ThreadPoolExecutor(max_workers=1) as pool:
        with env["admin"].transaction():
            blocker = env["admin"].execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
            env["admin"].execute(
                "SELECT tenant_id FROM tenant_policies WHERE tenant_id=%s FOR UPDATE",
                (identity.tenant_id,),
            )
            future = pool.submit(run)
            assert connected.wait(5), "app worker did not start"
            wait_for_block(env, future, blocker, pids[0])
            assert observed == []
            wait_until_db(env, policy.effective_from)
        current = future.result(timeout=5)
    assert len(observed) == 1 and observed[0] >= policy.effective_from
    assert current.delegation_policy_ref == f"delegation-policy:{policy.policy_id}"


def test_current_review_after_real_scope_wait_refuses_old_preview_pins(policy_env):
    env = policy_env
    policy = seed_policy(env, effective_from=database_now(env) + timedelta(seconds=2))
    identity = planning_identity(env)
    initial = snapshot(env, identity)
    identity = with_preview(identity, initial)
    original = dict(identity.authority_context)
    access = PostgresManagerRepositoryAccess(env["app"])
    repository = PostgresManagerDecisionRepository(
        access,
        PostgresManagerEventRepository(
            access,
            retention_policy_ref="retention:synthetic-policy-clock",
            retention_seconds=3600,
        ),
        ManagerDecisionRuntimeResolver(_artifacts(), env["registry"]),
        env["provider"],
        retention_policy_ref="retention:synthetic-policy-clock",
        retention_seconds=3600,
        source_freshness_seconds=3600,
        validation_keys={identity.tenant_id: b"synthetic-clock-validation-key!!!"},
    )
    connected = Event()
    pids = []

    def review():
        with env["processing"]._session(env["access"]) as cur:
            assert_app(cur)
            cur.execute("SELECT pg_backend_pid() AS pid")
            pids.append(cur.fetchone()["pid"])
            connected.set()
            return repository.review_binding(
                cur,
                identity,
                ManagerWorkScope(identity.tenant_id, identity.store_id),
                "F05",
                "mgr01",
            )

    with ThreadPoolExecutor(max_workers=1) as pool:
        with env["admin"].transaction():
            blocker = env["admin"].execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
            env["admin"].execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"{identity.tenant_id}:FEATURE:*:F05",),
            )
            future = pool.submit(review)
            assert connected.wait(5), "review app worker did not start"
            wait_for_block(env, future, blocker, pids[0])
            wait_until_db(env, policy.effective_from)
        with pytest.raises(InvalidValue, match="preview policy changed"):
            future.result(timeout=5)
    assert snapshot(env, identity).delegation_policy_ref == f"delegation-policy:{policy.policy_id}"
    assert identity.authority_context == original and counts(env) == (0, 0, 0)


@pytest.mark.parametrize("minutes", [-15, 15])
def test_new_work_evidence_db_stamp_and_immutable_replay(checkpoint, monkeypatch, minutes):
    env, source, context, work, _ = setup_work(checkpoint, kind=ManagerIntentKind.TASK)
    seed_margin(env)
    freeze_host(monkeypatch, work_module, database_now(env) + timedelta(minutes=minutes))
    before = database_now(env)
    evidence = work.prepare(source, context, env["access"], item_index=0)
    after = database_now(env)
    assert before <= evidence.observed_at <= after
    assert evidence.input_sha256 == source.digest and evidence.expires_at == source.expires_at
    assert work.prepare(source, context, env["access"], item_index=0) == evidence
    value = work.planning_input(evidence, source, context, env["access"])
    assert value.now == evidence.observed_at and value.basis[-1] == evidence.basis
    assert counts(env) == (1, 0, 1)


@pytest.mark.parametrize("minutes", [-15, 15])
def test_preparation_uses_current_db_policy_and_original_evidence_time(
    checkpoint, monkeypatch, minutes
):
    env, source, context, work, _ = setup_work(checkpoint, kind=ManagerIntentKind.TASK)
    seed_margin(env)
    policy = seed_policy(env)
    evidence = work.prepare(source, context, env["access"], item_index=0)
    preparer = PostgresManagerPlanPreparer(work)
    expected = preparer.prepare(evidence, source, context, env["access"])
    freeze_host(monkeypatch, preparation_module, database_now(env) + timedelta(minutes=minutes))
    prepared = preparer.prepare(evidence, source, context, env["access"])
    assert prepared == expected
    assert prepared.draft.payload.policy.policy_ref == f"delegation-policy:{policy.policy_id}"
    assert prepared.input.now == prepared.draft.created_at == evidence.observed_at
    assert (
        prepared.input.digest == expected.input.digest
        and prepared.preview_hash == expected.preview_hash
    )
    assert counts(env) == (1, 0, 1)


def short_work(env, *, lease_seconds, input_ttl_seconds):
    """Real short lease/TTL established before source loading; no DTO or clock edits."""
    receipt = claim(env, lease_seconds=lease_seconds)
    assert receipt is not None
    inputs = PostgresManagerMessageInputSource(
        env["processing"], input_ttl_seconds=input_ttl_seconds
    )
    loaded = inputs.load_claimed(
        env["message"].message_id,
        env["access"],
        processor_owner="worker-one",
        generation=receipt.claim_generation,
        now=database_now(env),
    )
    source = loaded.interpretation_input(scope=ManagerWorkScope(env["access"].tenant_id, None))
    captured = []
    producer = PostgresManagerRunProducer(
        inputs, SimpleNamespace(create=lambda **kwargs: captured.append(kwargs))
    )
    producer.create_interpretation(
        source, env["access"], processor_owner="worker-one", salt_version="synthetic-clock-v1"
    )
    context = make_run_context(
        capability="mgr01",
        tenant_id=source.scope.tenant_id,
        store_id=None,
        actor_id=source.owner_actor_id,
        caller_actor_id=source.owner_actor_id,
        actor_role=env["access"].role,
        run_id=str(uuid4()),
        authority_context=captured[0]["authority_context"],
        lease_owner="tick-worker",
        run_version=1,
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
    env["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,run_version,"
        "lease_owner,lease_expires_at,runtime_identity,policy_snapshot,snapshot_schema_version) "
        "VALUES (%s,%s,NULL,'mgr01','running',1,'tick-worker',"
        "clock_timestamp()+interval '1 minute',%s,%s,4)",
        (
            context.identity.run_id,
            source.scope.tenant_id,
            Jsonb(asdict(context.identity)),
            Jsonb(asdict(context.policy)),
        ),
    )
    repo = PostgresManagerInterpretationRepository(env["processing"], inputs)
    item = ManagerInterpretationItem(
        ManagerIntentKind.QUESTION, "margin", "원가 자료에 대한 질문", (), (), None
    )
    env, source, context, work, _ = setup_work(
        (env, source, context, inputs, producer, repo, (item,)), kind=ManagerIntentKind.TASK
    )
    seed_margin(env)
    return source, context, work, receipt


@pytest.mark.security
@pytest.mark.parametrize("mode", ["new", "prior", "input", "preview"])
def test_last_run_share_wait_cannot_return_expired_private_material(env, mode):
    # Input case crosses the real worker lease; other cases cross original input TTL.
    source, context, work, receipt = short_work(
        env,
        lease_seconds=3 if mode == "input" else 10,
        input_ttl_seconds=60 if mode == "input" else 3,
    )
    evidence = None if mode == "new" else work.prepare(source, context, env["access"], item_index=0)
    before = counts(env)
    ready, proceed = Event(), Event()
    pids = []
    original_connect = env["processing"]._connect

    @contextmanager
    def tracked_connect():
        with original_connect() as conn:
            pid, role, superuser, bypass = conn.execute(
                "SELECT pg_backend_pid(),current_user,rolsuper,rolbypassrls "
                "FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            assert role == "app" and not superuser and not bypass
            pids.append(pid)
            conn.commit()
            yield conn

    env["processing"]._connect = tracked_connect
    if mode == "preview":
        original = work.planning_input

        def input_barrier(*args, **kwargs):
            value = original(*args, **kwargs)
            ready.set()
            assert proceed.wait(5), "preview source barrier was not released"
            return value

        work.planning_input = input_barrier
    else:
        original = work._sources.read

        def read_barrier(*args, **kwargs):
            value = original(*args, **kwargs)
            ready.set()
            assert proceed.wait(5), "work source barrier was not released"
            return value

        work._sources.read = read_barrier

    def operation():
        if mode in {"new", "prior"}:
            return work.prepare(source, context, env["access"], item_index=0)
        if mode == "input":
            return work.planning_input(evidence, source, context, env["access"])
        return PostgresManagerPlanPreparer(work).prepare(evidence, source, context, env["access"])

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(operation)
        assert ready.wait(5), "real source projection/input did not reach the barrier"
        with env["admin"].transaction():
            blocker = env["admin"].execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
            env["admin"].execute(
                "SELECT run_id FROM graph_runs WHERE run_id=%s FOR UPDATE",
                (context.identity.run_id,),
            )
            old_pid_count = len(pids)
            proceed.set()
            deadline = monotonic() + 5
            while len(pids) == old_pid_count:
                if future.done():
                    future.result()
                    pytest.fail("worker returned before final source/run transaction")
                assert monotonic() < deadline, "final app transaction did not start"
                sleep(0.01)
            wait_for_block(env, future, blocker, pids[-1])
            boundary = receipt.lease_until if mode == "input" else source.expires_at
            wait_until_db(env, boundary)
        if mode in {"new", "prior"}:
            with pytest.raises(
                ManagerContractConflict,
                match="work classification changed during source preparation",
            ):
                future.result(timeout=5)
        elif mode == "input":
            with pytest.raises(IllegalTransition, match="message processing claim is stale"):
                future.result(timeout=5)
        else:
            with pytest.raises(PermissionDenied):
                future.result(timeout=5)
    assert counts(env) == before
    if evidence is not None:
        saved = (
            env["admin"]
            .execute(
                "SELECT payload FROM agent_manager_work_evidence WHERE evidence_id=%s",
                (evidence.evidence_id,),
            )
            .fetchone()["payload"]
        )
        assert saved["observed_at"] == evidence.observed_at.isoformat()
        assert (
            saved["version"] == evidence.version
            and saved["source_sha256"] == evidence.source_sha256
        )
    for table in ("agent_intent_drafts", "agent_action_decisions", "outbox"):
        assert env["admin"].execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0
