"""Manager opt-in uses actual provider/compiler behavior with independent host and DB time."""

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
import src.infrastructure.policy.postgres_policy_provider as provider_module
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue
from src.domain.services.delegation_policy import (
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
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.canary import RuntimeCanaryAssignment, RuntimeVariant
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory
from test.builders import make_identity

DB_TIME = datetime(2026, 10, 5, 12, tzinfo=UTC)


def freeze_host(monkeypatch, module, value):
    class HostDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)

    monkeypatch.setattr(module, "datetime", HostDatetime)


def delegation(identity):
    return create_delegation_policy_version(
        policy_id=str(uuid4()),
        tenant_id=identity.tenant_id,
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
        effective_from=DB_TIME - timedelta(minutes=1),
        expires_at=DB_TIME + timedelta(minutes=1),
        created_by="synthetic-owner",
        approved_by="synthetic-owner",
        supersedes_version=None,
    )


def manager_identity(stage="plan"):
    authority = {
        "manager_stage": stage,
        "manager_instruction_ref": "manager.margin.v1"
        if stage == "plan"
        else "manager.intake.v1"
        if stage == "interpret"
        else "manager.recheck.v1",
    }
    if stage != "interpret":
        authority["manager_feature_id"] = "F05"
    return make_identity(model_name="model-a", authority_context=authority)


class ClockCursor:
    """SQL selection respects supplied now; this is neither PG isolation nor an ACL fake."""

    def __init__(self, policies=()):
        self.db_time = DB_TIME
        self.policies = policies
        self.events = []
        self.tenant_fetched = False
        self.last_sql = ""
        self.last_params = ()
        self.graph_row = None
        self.writes = []
        self.compiled_at = []

    def execute(self, sql, params=()):
        self.last_sql, self.last_params = sql, params
        if "pg_advisory_xact_lock" in sql:
            self.events.append("advisory")
        elif "clock_timestamp() AS now" in sql:
            self.events.append("db_observed")
        elif "FROM tenant_policies" in sql:
            assert "FOR SHARE" in sql
            self.events.append("tenant_share")
        elif "FROM delegation_policy_versions" in sql:
            assert params[1] == params[2]
            self.compiled_at.append(params[1])
            self.events.append("delegation_read")
        elif sql.startswith("INSERT"):
            self.writes.append((sql, params))
        return self

    def fetchone(self):
        if "clock_timestamp() AS now" in self.last_sql:
            return {"now": self.db_time}
        if "FROM tenant_policies" in self.last_sql:
            self.tenant_fetched = True
            self.events.append("tenant_fetched")
            return {
                "monthly_model_budget_krw": 100000,
                "max_runs_per_day": 100,
                "allowed_models": ["model-a"],
                "allowed_tools": [],
                "hitl_approval_timeout_ms": 86400000,
                "updated_at": DB_TIME - timedelta(days=1),
            }
        if "FROM delegation_policy_revocations" in self.last_sql:
            return None
        if "FROM graph_runs" in self.last_sql:
            return self.graph_row
        if "INSERT INTO graph_runs" in self.last_sql:
            return {"status": "created"}
        raise AssertionError("unexpected clock cursor read")

    def fetchall(self):
        assert "FROM delegation_policy_versions" in self.last_sql
        now = self.last_params[1]
        return [p.__dict__ for p in self.policies if p.active_at(now)]


def provider():
    return PostgresPolicyProvider(lambda: None, registry=StaticToolRegistry(specs={}))


def review(cursor, identity, capability="mgr01"):
    repository = object.__new__(PostgresManagerDecisionRepository)
    repository._policies = provider()
    repository._runtime = SimpleNamespace(resolve=lambda *_args, **_kwargs: "runtime-binding")
    return repository.review_binding(
        cursor,
        identity,
        ManagerWorkScope(identity.tenant_id, identity.store_id),
        "F05",
        capability,
    )[0]


@pytest.mark.parametrize("minutes", [-15, 15])
def test_current_review_selects_db_effective_policy_despite_host_skew(monkeypatch, minutes):
    identity = manager_identity()
    policy = delegation(identity)
    cursor = ClockCursor((policy,))
    freeze_host(monkeypatch, provider_module, DB_TIME + timedelta(minutes=minutes))
    value = review(cursor, identity)
    assert value.delegation_policy_ref == f"delegation-policy:{policy.policy_id}"
    assert cursor.compiled_at == [DB_TIME]
    assert cursor.events.index("tenant_fetched") < cursor.events.index("db_observed")
    assert cursor.events.count("advisory") == 3  # tenant/feature stream + revocation


def live_factory(cursor, identity, policy, capability="mgr01"):
    variant_fields = {
        name: getattr(identity, name)
        for name in RuntimeVariant.__dataclass_fields__
        if name != "variant_ref"
    }
    variant = RuntimeVariant("variant:clock-test", **variant_fields)
    assignment = RuntimeCanaryAssignment(
        identity.tenant_id,
        identity.run_id,
        capability,
        "baseline",
        0,
        0,
        "synthetic-v1",
        variant,
        None,
        variant,
    )
    factory = object.__new__(PostgresAgentRunFactory)
    factory._allocator = SimpleNamespace(plan_from_cursor=Mock(return_value=assignment))
    factory._policy_provider = provider()
    authority = dict(identity.authority_context)
    if capability == "mgr01":
        authority.update(
            manager_draft_policy_ref=policy.delegation_policy_ref,
            manager_draft_policy_version=policy.delegation_policy_version,
            manager_draft_policy_hash=policy.delegation_policy_hash,
            manager_draft_authorization_digest=policy.compiled_authorization_digest,
        )
    arguments = {
        name: getattr(identity, name)
        for name in (
            "tenant_id",
            "run_id",
            "store_id",
            "actor_id",
            "actor_role",
            "session_id",
            "event_id",
            "idempotency_key",
            "auth_type",
            "caller_actor_id",
        )
    }
    arguments.update(
        capability=capability, salt_version="synthetic-v1", authority_context=authority
    )
    return factory, arguments


@pytest.mark.parametrize("minutes", [-15, 15])
def test_live_factory_keeps_db_effective_preview_pins_despite_host_skew(monkeypatch, minutes):
    identity = manager_identity()
    policy = delegation(identity)
    cursor = ClockCursor((policy,))
    compiled = PostgresDelegationPolicyRepository.compile_from_cursor(
        ClockCursor((policy,)),
        tenant_id=identity.tenant_id,
        store_id=identity.store_id,
        feature_id="F05",
        now=DB_TIME,
    )
    factory, arguments = live_factory(cursor, identity, compiled)
    freeze_host(monkeypatch, provider_module, DB_TIME + timedelta(minutes=minutes))
    created = factory._create_live_from_cursor(cursor, **arguments)
    assert created.created and cursor.compiled_at == [DB_TIME]
    graph = next(params for sql, params in cursor.writes if "INSERT INTO graph_runs" in sql)
    frozen = graph[5].obj
    assert frozen["delegation_policy_ref"] == compiled.delegation_policy_ref
    assert frozen["compiled_authorization_digest"] == compiled.compiled_authorization_digest


def test_existing_live_replay_does_not_reobserve_or_recompile():
    identity = manager_identity()
    cursor = ClockCursor()
    cursor.graph_row = {"status": "created"}
    factory, arguments = live_factory(
        cursor,
        identity,
        SimpleNamespace(
            delegation_policy_ref="original",
            delegation_policy_version=1,
            delegation_policy_hash="a" * 64,
            compiled_authorization_digest="sha256:" + "b" * 64,
        ),
    )
    original = object()
    factory._validate_existing_row = Mock(return_value=original)
    assert factory._create_live_from_cursor(cursor, **arguments) is original
    factory._allocator.plan_from_cursor.assert_not_called()
    assert not cursor.compiled_at and not cursor.writes and "db_observed" not in cursor.events


def test_nonmanager_review_keeps_default_host_selection(monkeypatch):
    identity = make_identity(model_name="model-a")
    policy = delegation(identity)
    cursor = ClockCursor((policy,))
    host = DB_TIME + timedelta(minutes=15)
    freeze_host(monkeypatch, provider_module, host)
    value = review(cursor, identity, "mon02")
    assert value.delegation_policy_ref == "delegation-policy:server-conservative-default"
    assert cursor.compiled_at == [host] and "db_observed" not in cursor.events


def test_nonmanager_live_keeps_existing_kwargs_and_host_selection(monkeypatch):
    identity = make_identity(model_name="model-a")
    cursor = ClockCursor((delegation(identity),))
    factory, arguments = live_factory(cursor, identity, None, capability="mon02")
    host = DB_TIME + timedelta(minutes=15)
    freeze_host(monkeypatch, provider_module, host)
    assert factory._create_live_from_cursor(cursor, **arguments).created
    assert cursor.compiled_at == [host] and "db_observed" not in cursor.events


def test_observer_runs_once_on_same_cursor_after_tenant_share_and_preserves_effective_hash(
    monkeypatch,
):
    identity = manager_identity()
    cursor = ClockCursor((delegation(identity),))
    calls = []

    def observed(cur):
        assert cur is cursor and cur.tenant_fetched
        calls.append(cur)
        return cur.db_time

    freeze_host(monkeypatch, provider_module, DB_TIME)
    default = provider().snapshot_from_cursor(cursor, identity, capability="mgr01")
    value = provider().snapshot_from_cursor(
        cursor, identity, capability="mgr01", observe_now=observed
    )
    assert calls == [cursor] and value == default
    assert cursor.compiled_at == [DB_TIME, DB_TIME]
    assert "observe_now" not in asdict(value)


@pytest.mark.parametrize("invalid", [None, "2026-10-05", datetime(2026, 10, 5)])
def test_invalid_observer_result_fails_closed_before_delegation_sql(invalid):
    cursor = ClockCursor()
    with pytest.raises(InvalidValue):
        provider().snapshot_from_cursor(
            cursor, manager_identity(), capability="mgr01", observe_now=lambda _cur: invalid
        )
    assert not cursor.compiled_at


def test_observer_failure_is_not_replaced_with_host_time():
    cursor = ClockCursor()

    def unavailable(_cur):
        raise RuntimeError("synthetic database clock unavailable")

    with pytest.raises(RuntimeError, match="clock unavailable"):
        provider().snapshot_from_cursor(
            cursor, manager_identity(), capability="mgr01", observe_now=unavailable
        )
    assert not cursor.compiled_at


@pytest.mark.parametrize("stage", ["interpret", "recheck", "platform"])
def test_no_delegation_branch_does_not_call_observer(stage):
    observer = Mock(side_effect=AssertionError("no-delegation must not observe"))
    cursor = ClockCursor()
    if stage == "platform":
        value = provider()._snapshot(
            cursor,
            make_identity(model_name="model-a"),
            capability=None,
            purpose="synthetic-batch",
            observe_now=observer,
        )
    else:
        value = provider().snapshot_from_cursor(
            cursor, manager_identity(stage), capability="mgr01", observe_now=observer
        )
    observer.assert_not_called()
    assert not cursor.compiled_at and not value.allowed_tools


def test_policy_change_still_denies_original_preview_without_new_run_rows(monkeypatch):
    identity = manager_identity()
    policy = delegation(identity)
    cursor = ClockCursor((policy,))
    compiled = PostgresDelegationPolicyRepository.compile_from_cursor(
        ClockCursor((policy,)),
        tenant_id=identity.tenant_id,
        store_id=identity.store_id,
        feature_id="F05",
        now=DB_TIME,
    )
    factory, arguments = live_factory(cursor, identity, compiled)
    cursor.db_time = policy.expires_at + timedelta(microseconds=1)
    freeze_host(monkeypatch, provider_module, cursor.db_time)
    with pytest.raises(InvalidValue, match="preview policy changed"):
        factory._create_live_from_cursor(cursor, **arguments)
    assert not cursor.writes
