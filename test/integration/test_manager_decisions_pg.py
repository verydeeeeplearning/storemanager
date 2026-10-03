"""Real run/source/policy provenance and durable decision-head selection."""

import hmac
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Event
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation, InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.domain.entities.manager_case import transition_manager_case
from src.domain.entities.manager_events import ManagerEventType
from src.domain.entities.manager_next_action import (
    ManagerActionBasis,
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
)
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ResponsibilityPolicyBinding,
)
from src.domain.errors import PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
    _payload,
    decision_digest,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.manager_decision_runtime import ManagerDecisionRuntimeResolver

from test.builders import make_identity
from test.integration.test_manager_events_pg import event
from test.integration.test_manager_events_pg import event_env as event_env
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration


@pytest.fixture
def decision_env(event_env):
    env = event_env
    now = datetime.now(UTC) - timedelta(seconds=1)
    case = PostgresManagerCaseRepository(env["app"]).create(
        make_case_change(env["tenant"], env["store"], opened_at=now),
        GucTenantScope(env["tenant"]),
        store_id=env["store"],
    )
    registry = StaticToolRegistry().bind_executables(("state_query",))
    identity = make_identity(
        tenant_id=env["tenant"],
        store_id=env["store"],
        actor_id=env["actors"]["owner"].principal_id,
        actor_role="owner",
        run_id=str(uuid4()),
        model_name="deepseek-v4-flash",
        authority_context={"manager_subject_kind": "case", "manager_subject_id": case.case_id},
    )
    env["admin"].execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (env["tenant"], Jsonb([identity.model_name]), Jsonb(["state_query"])),
    )
    provider = PostgresPolicyProvider(env["app"], registry=registry)
    with env["access"].session(env["scope"], env["actors"]["owner"]) as cur:
        policy = provider.snapshot_from_cursor(cur, identity, capability="mon03")
        cur.execute(
            "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,run_version,"
            "runtime_identity,policy_snapshot,snapshot_schema_version) VALUES (%s,%s,%s,'mon03',"
            "'completed',0,%s,%s,4)",
            (
                identity.run_id,
                env["tenant"],
                env["store"],
                Jsonb(asdict(identity)),
                Jsonb(asdict(policy)),
            ),
        )
    artifact = {
        key: getattr(identity, key)
        for key in (
            "graph_version",
            "executable_digest",
            "prompt_version",
            "agent_version",
            "model_name",
            "tool_registry_version",
            "model_policy_version",
            "policy_version",
            "okf_commit_sha",
            "ruleset_version",
        )
    }
    artifact.update(artifact_ref="mon03-local", capability="mon03")
    manifest = parse_runtime_artifact_manifest(
        {"schema_version": 2, "deployment_id": "synthetic-local", "artifacts": [artifact]},
        expected_deployment_id="synthetic-local",
        expected_executable_digest=identity.executable_digest,
    )
    runtime = ManagerDecisionRuntimeResolver(RuntimeArtifactResolver(manifest), registry)
    key = b"synthetic-manager-validation-key!"
    env["admin"].execute(
        "INSERT INTO manager_decision_signing_keys(tenant_id,key_material) VALUES (%s,%s)",
        (env["tenant"], key),
    )
    env.update(
        case=case,
        identity=identity,
        policy=policy,
        runtime=runtime,
        provider=provider,
        validation_key=key,
        decision_repo=PostgresManagerDecisionRepository(
            env["access"],
            env["repo"],
            runtime,
            provider,
            retention_policy_ref="retention:synthetic-decisions",
            retention_seconds=3600,
            source_freshness_seconds=3600,
            validation_keys={env["tenant"]: key},
        ),
    )
    return env


def decision(env, **changes):
    case, policy, identity = env["case"], env["policy"], env["identity"]
    binding = env["runtime"].resolve(identity, policy, capability="mon03")
    values = dict(
        decision_id=str(uuid4()),
        scope=env["scope"],
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=case.case_id,
        subject_version=case.version,
        decision_version=1,
        stop_epoch=0,
        action_kind=NextActionKind.READ,
        capability_ref="mon03",
        basis=(
            ManagerActionBasis(
                f"manager-case:{case.case_id}",
                case.version,
                case.freshness.observed_at,
                case.freshness.stale_after,
            ),
        ),
        policy=ResponsibilityPolicyBinding(
            policy.delegation_policy_ref,
            policy.delegation_policy_version,
            policy.delegation_policy_hash,
        ),
        compiled_authorization_digest=policy.compiled_authorization_digest,
        toolset_digest=binding.toolset_digest,
        runtime_artifact_ref=binding.runtime_artifact_ref,
        producer_run_id=identity.run_id,
        producer_run_version=0,
        model_ref=binding.model_ref,
        prompt_ref=binding.prompt_ref,
        executable_digest=binding.executable_digest,
        created_at=datetime.now(UTC),
        expected_result_ref="expected:source-coverage",
        reason_code="coverage_check",
        confidence_basis="case metadata source",
        tool_name="state_query",
        arguments_ref="args:synthetic-read",
        arguments_hash="d" * 64,
    )
    values.update(changes)
    return ManagerNextAction(**values)


def audit(env, action, *, selection=False, **changes):
    values = dict(
        source="manager.decisions",
        source_event_id=f"{action.decision_id}:{'select' if selection else 'append'}",
        event_type=ManagerEventType.DECISION_ACCEPTED,
        aggregate_ref=f"decision:{action.decision_id}",
        aggregate_version=action.decision_version,
        actor_kind="product_user",
        actor_ref=env["actors"]["owner"].principal_id,
        payload_ref=f"decision:{action.decision_id}",
        payload_hash=decision_digest(action),
        policy_ref=action.policy.policy_ref,
        occurred_at=action.created_at,
        correlation_ref=f"case:{action.subject_id}",
    )
    values.update(changes)
    return event(env, **values)


def append(env, action):
    return env["decision_repo"].append(
        action, actor=env["actors"]["owner"], event=audit(env, action)
    )


def select(env, action, **changes):
    values = dict(
        actor=env["actors"]["owner"],
        expected_head_version=0,
        expected_subject_version=action.subject_version,
        expected_stop_epoch=action.stop_epoch,
        event=audit(env, action, selection=True),
    )
    values.update(changes)
    return env["decision_repo"].select(action, **values)


def test_durable_append_and_selected_head_survive_fresh_repository(decision_env):
    env = decision_env
    action = decision(env)
    assert append(env, action) == action
    assert select(env, action) == 1
    assert select(env, action) == 1
    fresh = PostgresManagerDecisionRepository(
        env["access"],
        env["repo"],
        env["runtime"],
        env["provider"],
        retention_policy_ref="retention:synthetic-decisions",
        retention_seconds=3600,
        source_freshness_seconds=3600,
        validation_keys={env["tenant"]: env["validation_key"]},
    )
    assert fresh.get(action.decision_id, scope=action.scope, actor=env["actors"]["owner"]) == action
    assert fresh.selected(
        scope=action.scope,
        actor=env["actors"]["owner"],
        subject_kind=action.subject_kind,
        subject_id=action.subject_id,
    ) == (1, action)


def test_head_advances_and_old_selection_replay_does_not_roll_back_current_head(decision_env):
    env = decision_env
    first = decision(env)
    append(env, first)
    assert select(env, first) == 1
    newer = replace(
        first,
        decision_id=str(uuid4()),
        decision_version=2,
        supersedes_decision_id=first.decision_id,
        created_at=datetime.now(UTC),
    )
    append(env, newer)
    assert select(env, newer, expected_head_version=1) == 2
    assert select(env, first) == 1
    assert env["decision_repo"].selected(
        scope=env["scope"],
        actor=env["actors"]["owner"],
        subject_kind=first.subject_kind,
        subject_id=first.subject_id,
    ) == (2, newer)


def test_forged_producer_or_runtime_binding_cannot_append(decision_env):
    env = decision_env
    action = decision(env)
    for changes in (
        {"producer_run_id": str(uuid4())},
        {"producer_run_version": 7},
        {"runtime_artifact_ref": "invented"},
        {"toolset_digest": "f" * 64},
    ):
        with pytest.raises((ManagerContractConflict, PermissionDenied)):
            append(env, replace(action, **changes))
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_action_decisions").fetchone()["n"] == 0
    )


def test_new_correlated_fact_rejects_old_head_selection(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    newer = event(env, source_event_id="new:fact", correlation_ref=f"case:{action.subject_id}")
    env["repo"].append(newer, actor=env["actors"]["owner"])
    with pytest.raises(ManagerContractConflict):
        select(env, action)
    assert env["admin"].execute("SELECT count(*) n FROM agent_action_heads").fetchone()["n"] == 0


def test_policy_model_allowlist_change_blocks_selection(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    env["admin"].execute(
        "UPDATE tenant_policies SET allowed_models='[]' WHERE tenant_id=%s", (env["tenant"],)
    )
    with pytest.raises((ManagerContractConflict, PermissionDenied)):
        select(env, action)


def test_current_membership_revocation_blocks_read_and_replay(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["actors"]["owner"].principal_id,),
    )
    with pytest.raises(PermissionDenied):
        append(env, action)
    with pytest.raises(PermissionDenied):
        env["decision_repo"].get(
            action.decision_id, scope=action.scope, actor=env["actors"]["owner"]
        )


def test_two_selection_workers_commit_one_replayable_head(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda _: select(env, action), range(2)))
    assert result == [1, 1]
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_decision_selections").fetchone()["n"]
        == 1
    )


def test_saved_decision_payload_is_immutable_and_append_rebinding_conflicts(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    with pytest.raises(ManagerContractConflict):
        append(env, replace(action, reason_code="rebound"))


def test_cancelled_subject_blocks_selected_reader_and_replayed_selection(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    select(env, action)
    case = env["case"]
    change = transition_manager_case(
        case=case,
        expected_tenant_id=env["tenant"],
        expected_store_id=env["store"],
        target=CaseLifecycle.CANCELLED,
        event_id=str(uuid4()),
        idempotency_key="case:cancel-decision",
        actor_type="owner",
        actor_ref=env["actors"]["owner"].principal_id,
        occurred_at=datetime.now(UTC),
    )
    PostgresManagerCaseRepository(env["app"]).compare_and_set(
        change,
        case.version,
        GucTenantScope(env["tenant"]),
        store_id=env["store"],
    )
    with pytest.raises((PermissionDenied, ManagerContractConflict)):
        env["decision_repo"].selected(
            scope=action.scope,
            actor=env["actors"]["owner"],
            subject_kind=action.subject_kind,
            subject_id=action.subject_id,
        )
    with pytest.raises((PermissionDenied, ManagerContractConflict)):
        select(env, action)


def test_actual_producer_membership_is_rechecked_even_for_service_selector(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["actors"]["owner"].principal_id,),
    )
    service = env["actors"]["service"]
    with pytest.raises(PermissionDenied):
        env["decision_repo"].select(
            action,
            actor=service,
            expected_head_version=0,
            expected_subject_version=1,
            expected_stop_epoch=0,
            event=audit(
                env,
                action,
                selection=True,
                actor_ref=service.principal_id,
                actor_kind="platform_service",
            ),
        )


def test_raw_app_head_without_selection_and_audit_fails_at_commit(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    with (
        pytest.raises(InsufficientPrivilege),
        env["access"].session(action.scope, env["actors"]["owner"]) as cur,
    ):
        cur.execute(
            "INSERT INTO agent_action_heads(tenant_id,store_id,subject_kind,subject_id,"
            "decision_id,head_version,subject_version,stop_epoch) "
            "VALUES (%s,%s,'case',%s,%s,1,1,0)",
            (env["tenant"], env["store"], action.subject_id, action.decision_id),
        )
    assert env["admin"].execute("SELECT count(*) n FROM agent_action_heads").fetchone()["n"] == 0


def test_raw_app_cannot_mutate_decision_payload(decision_env):
    env = decision_env
    action = decision(env)
    append(env, action)
    with (
        pytest.raises(InsufficientPrivilege),
        env["access"].session(action.scope, env["actors"]["owner"]) as cur,
    ):
        cur.execute(
            "UPDATE agent_action_decisions SET payload_hash=%s WHERE decision_id=%s",
            ("f" * 64, action.decision_id),
        )


def test_replanned_decision_with_new_fact_uses_next_immutable_version(decision_env):
    env = decision_env
    old = decision(env)
    append(env, old)
    fact = event(env, source_event_id="new:replan", correlation_ref=f"case:{old.subject_id}")
    env["repo"].append(fact, actor=env["actors"]["owner"])
    fact_row = (
        env["admin"]
        .execute("SELECT expires_at FROM agent_manager_events WHERE event_id=%s", (fact.event_id,))
        .fetchone()
    )
    new_basis = ManagerActionBasis(
        f"manager-event:{fact.event_id}",
        fact.aggregate_version,
        fact.observed_at,
        min(fact_row["expires_at"], fact.observed_at + timedelta(seconds=3600)),
    )
    revised = decision(
        env,
        decision_version=2,
        basis=old.basis + (new_basis,),
        supersedes_decision_id=old.decision_id,
    )
    append(env, revised)
    assert select(env, revised) == 1


def proof(cur, env, operation, body):
    cur.execute("SELECT app.manager_decision_envelope(%s,%s) e", (operation, Jsonb(body)))
    return hmac.new(env["validation_key"], cur.fetchone()["e"].encode(), sha256).hexdigest()


def append_body(env, action, event_id=None):
    return dict(
        payload=_payload(action),
        payload_hash=decision_digest(action),
        event_id=event_id or str(uuid4()),
        retention_policy_ref="retention:synthetic-decisions",
        retention_seconds=3600,
    )


@pytest.mark.parametrize(
    "table", ["agent_action_decisions", "agent_action_heads", "agent_decision_selections"]
)
def test_raw_app_insert_is_unavailable_for_every_decision_table(decision_env, table):
    env = decision_env
    with (
        pytest.raises(InsufficientPrivilege),
        env["access"].session(env["scope"], env["actors"]["owner"]) as cur,
    ):
        cur.execute(f"INSERT INTO {table}(tenant_id) VALUES (%s)", (env["tenant"],))


@pytest.mark.parametrize("function", ["append_manager_decision", "select_manager_decision"])
def test_db_write_functions_require_server_validation_proof(decision_env, function):
    env = decision_env
    body = append_body(env, decision(env))
    with (
        pytest.raises(InsufficientPrivilege),
        env["access"].session(env["scope"], env["actors"]["owner"]) as cur,
    ):
        cur.execute(f"SELECT app.{function}(%s,%s)", (Jsonb(body), "0" * 64))


def test_proof_cannot_be_reused_in_another_transaction(decision_env):
    env = decision_env
    body = append_body(env, decision(env))
    with env["access"].session(env["scope"], env["actors"]["owner"]) as cur:
        signature = proof(cur, env, "append", body)
    with (
        pytest.raises(InsufficientPrivilege),
        env["access"].session(env["scope"], env["actors"]["owner"]) as cur,
    ):
        cur.execute("SELECT app.append_manager_decision(%s,%s)", (Jsonb(body), signature))


def test_proof_binds_exact_body_and_current_principal(decision_env):
    env = decision_env
    body = append_body(env, decision(env))
    with env["access"].session(env["scope"], env["actors"]["owner"]) as cur:
        signature = proof(cur, env, "append", body)
        # Same transaction, altered body.
        with pytest.raises(InsufficientPrivilege), cur.connection.transaction():
            cur.execute(
                "SELECT app.append_manager_decision(%s,%s)",
                (Jsonb({**body, "retention_seconds": 3601}), signature),
            )
        # Same transaction, a different currently authorized principal.
        manager = env["actors"]["store_manager"]
        GucTenantScope(env["tenant"], manager.principal_id, "store_manager").apply(cur.connection)
        cur.execute(
            "SELECT set_config('app.manager_membership_ref',%s,true)",
            (manager.authorization_ref.removeprefix("membership:"),),
        )
        with pytest.raises(InsufficientPrivilege), cur.connection.transaction():
            cur.execute("SELECT app.append_manager_decision(%s,%s)", (Jsonb(body), signature))


def test_app_cannot_read_or_provision_private_key_or_assume_writer_role(decision_env):
    env = decision_env
    for sql in (
        "SELECT * FROM manager_decision_signing_keys",
        "INSERT INTO manager_decision_signing_keys(tenant_id,key_material) VALUES (NULL,NULL)",
        "SET LOCAL ROLE manager_decision_writer",
    ):
        with (
            pytest.raises(InsufficientPrivilege),
            env["access"].session(env["scope"], env["actors"]["owner"]) as cur,
        ):
            cur.execute(sql)


@pytest.mark.parametrize("change", ["missing", "mismatched"])
def test_missing_or_mismatched_operator_key_fails_closed(decision_env, change):
    env = decision_env
    if change == "missing":
        env["admin"].execute(
            "DELETE FROM manager_decision_signing_keys WHERE tenant_id=%s", (env["tenant"],)
        )
    else:
        env["admin"].execute(
            "UPDATE manager_decision_signing_keys SET key_material=%s WHERE tenant_id=%s",
            (b"another-synthetic-validation-key!", env["tenant"]),
        )
    with pytest.raises(InsufficientPrivilege):
        append(env, decision(env))
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_action_decisions").fetchone()["n"] == 0
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"event_type": ManagerEventType.SOURCE_FACT_CHANGED},
        {"payload_ref": "decision:incorrect"},
        {"policy_ref": "policy:incorrect"},
        {"actor_ref": "actor:incorrect"},
        {"occurred_at": datetime(2020, 1, 1, tzinfo=UTC)},
    ],
)
def test_db_append_checks_audit_even_with_valid_repository_proof(decision_env, changes):
    env = decision_env
    action = decision(env)
    wrong = audit(env, action, **changes)
    with (
        pytest.raises(ForeignKeyViolation),
        env["access"].session(env["scope"], env["actors"]["owner"]) as cur,
    ):
        env["repo"].append_in_transaction(cur, wrong)
        body = append_body(env, action, wrong.event_id)
        cur.execute(
            "SELECT app.append_manager_decision(%s,%s)",
            (Jsonb(body), proof(cur, env, "append", body)),
        )


def test_source_publication_waits_until_selection_transaction_commits(decision_env, monkeypatch):
    env = decision_env
    action = decision(env)
    append(env, action)
    validated, release = Event(), Event()
    original = env["decision_repo"]._current

    def hold_after_validation(cur, candidate, subject):
        original(cur, candidate, subject)
        validated.set()
        assert release.wait(10)

    monkeypatch.setattr(env["decision_repo"], "_current", hold_after_validation)
    fact = event(env, source_event_id="concurrent:new", correlation_ref=f"case:{action.subject_id}")
    with ThreadPoolExecutor(max_workers=2) as pool:
        selecting = pool.submit(select, env, action)
        assert validated.wait(10)
        publishing = pool.submit(env["repo"].append, fact, actor=env["actors"]["owner"])
        try:
            # Confirm the publisher reached a DB advisory wait, not merely an idle future.
            from time import monotonic, sleep

            until = monotonic() + 5
            while monotonic() < until:
                waiting = (
                    env["admin"]
                    .execute(
                        "SELECT count(*) n FROM pg_stat_activity WHERE wait_event='advisory' "
                        "AND query LIKE 'SELECT app.lock_manager_correlation%'"
                    )
                    .fetchone()["n"]
                )
                if waiting:
                    break
                sleep(0.02)
            assert waiting
            assert not publishing.done()
        finally:
            release.set()
        assert selecting.result(timeout=10) == 1
        assert publishing.result(timeout=10) == fact
    monkeypatch.setattr(env["decision_repo"], "_current", original)
    with pytest.raises(ManagerContractConflict):
        env["decision_repo"].selected(
            scope=action.scope,
            actor=env["actors"]["owner"],
            subject_kind=action.subject_kind,
            subject_id=action.subject_id,
        )


def test_expired_latest_source_never_revives_old_source_generation(decision_env):
    env = decision_env
    baseline = decision(env)
    fact = event(env, source_event_id="source:v1", correlation_ref=f"case:{baseline.subject_id}")
    env["repo"].append(fact, actor=env["actors"]["owner"])
    row = (
        env["admin"]
        .execute("SELECT expires_at FROM agent_manager_events WHERE event_id=%s", (fact.event_id,))
        .fetchone()
    )
    candidate = replace(
        baseline,
        created_at=datetime.now(UTC),
        basis=baseline.basis
        + (
            ManagerActionBasis(
                f"manager-event:{fact.event_id}",
                1,
                fact.observed_at,
                min(row["expires_at"], fact.observed_at + timedelta(seconds=3600)),
            ),
        ),
    )
    append(env, candidate)
    expired_id = str(uuid4())
    # Historical fixture: latest version is already expired when the reader starts.
    env["admin"].execute(
        "INSERT INTO agent_manager_events(tenant_id,store_id,event_id,source,source_event_id,"
        "event_type,schema_version,aggregate_ref,aggregate_version,causation_id,correlation_ref,"
        "actor_kind,actor_ref,payload_ref,payload_hash,evidence_refs,occurred_at,observed_at,"
        "policy_ref,recorded_by,recorded_by_kind,recorded_at,retention_policy_ref,expires_at) "
        "SELECT tenant_id,store_id,%s,source,'source:v2',event_type,schema_version,aggregate_ref,2,"
        "causation_id,correlation_ref,actor_kind,actor_ref,payload_ref,payload_hash,evidence_refs,"
        "statement_timestamp()-interval '2 minutes',statement_timestamp()-interval '2 minutes',"
        "policy_ref,recorded_by,recorded_by_kind,"
        "statement_timestamp()-interval '2 seconds',retention_policy_ref,"
        "statement_timestamp()-interval '1 second' FROM agent_manager_events WHERE event_id=%s",
        (expired_id, fact.event_id),
    )
    with env["access"].session(env["scope"], env["actors"]["owner"]) as cur:
        cur.execute("SELECT event_id FROM agent_manager_events WHERE event_id=%s", (expired_id,))
        assert cur.fetchone() is None
        cur.execute(
            "SELECT * FROM app.manager_current_source_basis(%s,%s,%s)",
            (env["tenant"], env["store"], f"case:{baseline.subject_id}"),
        )
        assert str(cur.fetchone()["event_id"]) == expired_id
    with pytest.raises(ManagerContractConflict):
        select(env, candidate)


def test_expired_selected_decision_is_unavailable_and_never_dispatchable(decision_env):
    from time import monotonic, sleep

    env = decision_env
    short = PostgresManagerDecisionRepository(
        env["access"],
        env["repo"],
        env["runtime"],
        env["provider"],
        retention_policy_ref="retention:synthetic-short",
        retention_seconds=1,
        source_freshness_seconds=3600,
        validation_keys={env["tenant"]: env["validation_key"]},
    )
    env["decision_repo"] = short
    action = decision(env)
    append(env, action)
    select(env, action)
    until = monotonic() + 5
    while monotonic() < until:
        expired = (
            env["admin"]
            .execute(
                "SELECT expires_at<=statement_timestamp() expired FROM agent_action_decisions "
                "WHERE decision_id=%s",
                (action.decision_id,),
            )
            .fetchone()["expired"]
        )
        if expired:
            break
        sleep(0.02)
    assert expired
    assert short.get(action.decision_id, scope=action.scope, actor=env["actors"]["owner"]) is None
    with pytest.raises(ManagerContractConflict):
        short.selected(
            scope=action.scope,
            actor=env["actors"]["owner"],
            subject_kind=action.subject_kind,
            subject_id=action.subject_id,
        )


def test_writer_has_no_login_bypass_or_key_update_privilege(decision_env):
    env = decision_env
    role = (
        env["admin"]
        .execute(
            "SELECT rolcanlogin,rolsuper,rolbypassrls,"
            "has_table_privilege(rolname,'manager_decision_signing_keys','UPDATE') key_update "
            "FROM pg_roles WHERE rolname='manager_decision_writer'"
        )
        .fetchone()
    )
    assert role == dict(rolcanlogin=False, rolsuper=False, rolbypassrls=False, key_update=False)


def test_decisions_do_not_cross_store_or_tenant_even_for_owner(decision_env):
    from src.domain.entities.manager_responsibility import ManagerWorkScope
    from src.domain.errors import CrossTenantAccess

    env = decision_env
    action = decision(env)
    append(env, action)
    select(env, action)
    other_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'synthetic other')",
        (other_store, env["tenant"]),
    )
    other_scope = ManagerWorkScope(env["tenant"], other_store)
    assert (
        env["decision_repo"].get(
            action.decision_id, scope=other_scope, actor=env["actors"]["owner"]
        )
        is None
    )
    with pytest.raises(ManagerContractConflict):
        env["decision_repo"].selected(
            scope=other_scope,
            actor=env["actors"]["owner"],
            subject_kind=action.subject_kind,
            subject_id=action.subject_id,
        )
    foreign = ManagerWorkScope(env["seeds"]["tenant_b"], env["seeds"]["store_b"])
    with pytest.raises(CrossTenantAccess):
        env["decision_repo"].get(action.decision_id, scope=foreign, actor=env["actors"]["owner"])
