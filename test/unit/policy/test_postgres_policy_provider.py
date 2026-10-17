from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier, ExternalEffect, ToolSpec
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
)
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from test.builders import make_identity


def test_manager_agent_freezes_internal_authority_without_borrowing_a_feature_policy():
    owner, service, store = (str(uuid4()) for _ in range(3))
    identity = make_identity(
        model_name="model-a",
        store_id=store,
        actor_id=service,
        actor_role="platform_service_account",
        auth_type="platform_service_account",
        caller_actor_id=owner,
        authority_context={
            "manager_stage": "agent",
            "manager_instruction_ref": "manager.agent.v1",
            "acting_for_actor_id": owner,
            "acting_for_role": "owner",
        },
    )
    registry = StaticToolRegistry(
        specs={
            "memory_query": _spec("memory_query", "mgr01"),
            "memory_write": _spec("memory_write", "mgr01"),
            "grant_api_fetch": _spec("grant_api_fetch", "mon03"),
        }
    )
    cursor = _Cursor(["memory_query", "memory_write", "grant_api_fetch"])
    provider = PostgresPolicyProvider(lambda: None, registry=registry)
    first = provider.snapshot_from_cursor(cursor, identity, capability="mgr01")
    assert first.allowed_tools == {"memory_query": "R1", "memory_write": "R1"}
    assert first.delegation_policy_ref == "manager-internal-v1"
    assert "delegation_policy_versions" not in cursor._last_sql
    changed = make_identity(
        **{**identity.__dict__, "store_id": str(uuid4())},
    )
    second = provider.snapshot_from_cursor(
        _Cursor(["memory_query", "memory_write"]), changed, capability="mgr01"
    )
    assert first.compiled_authorization_digest != second.compiled_authorization_digest


def _spec(name: str, capability: str) -> ToolSpec:
    return ToolSpec(
        name=name,
        category="read",
        action_risk_tier=ActionRiskTier.R1,
        args_schema_ref=f"schema:{name}",
        input_schema_hash="a" * 64,
        sanitizer_policy_ref="sanitize:default",
        external_effect=ExternalEffect.NONE,
        allowed_capabilities=(capability,),
    )


class _Cursor:
    def __init__(
        self,
        allowed_tools: list[str],
        policies: list[dict[str, object]] | None = None,
        revocation: dict[str, object] | None = None,
    ) -> None:
        self._last_sql = ""
        self._policies = policies or []
        self._revocation = revocation
        self._row = {
            "monthly_model_budget_krw": 100_000,
            "max_runs_per_day": 100,
            "hitl_approval_timeout_ms": 86_400_000,
            "allowed_models": ["model-a"],
            "allowed_tools": allowed_tools,
            "updated_at": datetime(2026, 7, 13, tzinfo=UTC),
        }

    def execute(self, sql: str, _params: object) -> None:
        self._last_sql = sql

    def fetchone(self) -> dict[str, object] | None:
        if "delegation_policy_revocations" in self._last_sql:
            return self._revocation
        return self._row

    def fetchall(self) -> list[dict[str, object]]:
        return self._policies if "delegation_policy_versions" in self._last_sql else []


def _provider() -> PostgresPolicyProvider:
    registry = StaticToolRegistry(
        specs={
            "grant_api_fetch": _spec("grant_api_fetch", "mon03"),
            "check_manual_submission": _spec("check_manual_submission", "exe01"),
        }
    )
    return PostgresPolicyProvider(lambda: None, registry=registry)


def test_global_tenant_tools_freeze_the_current_capability_intersection() -> None:
    identity = make_identity(model_name="model-a")
    configured = ["grant_api_fetch", "check_manual_submission"]

    mon = _provider().snapshot_from_cursor(_Cursor(configured), identity, capability="mon03")
    exe = _provider().snapshot_from_cursor(_Cursor(configured), identity, capability="exe01")

    assert mon.allowed_tools == {"grant_api_fetch": "R1"}
    assert exe.allowed_tools == {"check_manual_submission": "R1"}
    assert mon.approval_thresholds["hitl_approval_timeout_ms"] == "86400000"
    assert mon.delegation_policy_ref == "delegation-policy:server-conservative-default"
    assert mon.delegation_policy_version == 1
    assert mon.compiled_authorization_digest.startswith("sha256:")


@pytest.mark.parametrize("eligible,expected", [(True, 12), (False, 8)])
def test_inventory_execution_has_room_to_verify_record_and_complete(eligible, expected):
    class InventoryCursor(_Cursor):
        def fetchone(self):
            if "AS inventory_write_case" in self._last_sql:
                return {"inventory_write_case": eligible}
            return super().fetchone()

    identity = make_identity(
        model_name="model-a",
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        store_id="22222222-2222-4222-8222-222222222222",
        caller_actor_id="owner-1",
        authority_context={
            "manager_stage": "agent",
            "manager_instruction_ref": "manager.agent.v1",
            "manager_case_id": str(uuid4()),
            "acting_for_actor_id": "owner-1",
            "acting_for_role": "owner",
        },
    )
    snapshot = _provider().snapshot_from_cursor(InventoryCursor([]), identity, capability="mgr01")
    assert snapshot.autonomy_limits["max_tool_calls"] == expected
    assert snapshot.autonomy_limits["max_tool_calls_per_day"] == 1000
    assert snapshot.autonomy_limits["max_subagents"] == 3
    other = _provider().snapshot_from_cursor(
        InventoryCursor([]), make_identity(model_name="model-a"), capability="mon03"
    )
    assert other.autonomy_limits["max_tool_calls"] == 8


def test_operational_tool_budget_is_part_of_the_frozen_snapshot_hash():
    class InventoryCursor(_Cursor):
        def fetchone(self):
            if "AS inventory_write_case" in self._last_sql:
                return {"inventory_write_case": True}
            return super().fetchone()

    identity = make_identity(
        model_name="model-a",
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        store_id="22222222-2222-4222-8222-222222222222",
        caller_actor_id="owner-1",
        authority_context={
            "manager_stage": "agent",
            "manager_instruction_ref": "manager.agent.v1",
            "manager_case_id": str(uuid4()),
            "acting_for_actor_id": "owner-1",
            "acting_for_role": "owner",
        },
    )
    ordinary = _provider().snapshot_from_cursor(_Cursor([]), identity, capability="mgr01")
    inventory = _provider().snapshot_from_cursor(InventoryCursor([]), identity, capability="mgr01")
    assert inventory.snapshot_hash != ordinary.snapshot_hash


def test_global_tenant_policy_still_rejects_an_unknown_tool() -> None:
    with pytest.raises(InvalidValue, match="unknown"):
        _provider().snapshot_from_cursor(
            _Cursor(["not_registered"]),
            make_identity(model_name="model-a"),
            capability="mon03",
        )


def test_snapshot_freezes_persisted_delegation_policy_and_revocation() -> None:
    identity = make_identity(model_name="model-a")
    now = datetime.now(UTC)
    policy = create_delegation_policy_version(
        policy_id=str(uuid4()),
        tenant_id=identity.tenant_id,
        scope_kind=DelegationScope.FEATURE,
        store_id=None,
        feature_id="F06",
        version=1,
        goal="Prepare grant drafts only.",
        thresholds={},
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=("draft_dossier", "external_submit"),
        a1_bundle_limits={},
        forbidden_actions=(),
        retention_days=30,
        effective_from=now - timedelta(minutes=1),
        expires_at=None,
        created_by="owner-1",
        approved_by="owner-1",
        supersedes_version=None,
    )
    cursor = _Cursor(
        ["grant_api_fetch"],
        policies=[policy.__dict__],
        revocation={"revocation_epoch": 2, "forbidden_actions": ["external_submit"]},
    )

    snapshot = _provider().snapshot_from_cursor(cursor, identity, capability="mon03")

    assert snapshot.delegation_policy_ref == f"delegation-policy:{policy.policy_id}"
    assert snapshot.delegation_policy_version == 1
    assert snapshot.delegation_policy_hash == policy.canonical_hash
    assert snapshot.revocation_epoch == 2


def test_postgres_snapshot_hash_and_payload_include_frozen_embedding_route() -> None:
    registry = StaticToolRegistry(specs={"grant_api_fetch": _spec("grant_api_fetch", "mon03")})
    provider = PostgresPolicyProvider(
        lambda: None,
        registry=registry,
        provider_allowlist=("deepseek", "openai"),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
    )

    snapshot = provider.snapshot_from_cursor(
        _Cursor(["grant_api_fetch"]),
        make_identity(model_name="model-a"),
        capability="mon03",
    )

    assert snapshot.embedding_provider == "openai"
    assert snapshot.embedding_model == "text-embedding-3-small"
    assert snapshot.provider_allowlist == ("deepseek", "openai")
    without_route = PostgresPolicyProvider(
        lambda: None,
        registry=registry,
        provider_allowlist=("deepseek", "openai"),
    ).snapshot_from_cursor(
        _Cursor(["grant_api_fetch"]),
        make_identity(model_name="model-a"),
        capability="mon03",
    )
    assert without_route.snapshot_hash != snapshot.snapshot_hash


def test_snapshot_carries_the_compiled_forbidden_list_and_hashes_it() -> None:
    """🔴 컴파일된 위임 결정이 **스냅샷까지 오는가** (PLAN_54 C3 Phase 2).

    provider 는 이 값을 손에 들고 있으면서 ref·version·hash·digest 만 옮겨 실었다. 그래서
    실행 게이트웨이는 점주가 적은 "절대 금지" 를 본 적이 없었다.

    🔒 해시에도 들어가야 한다. 금지 목록이 바뀌었는데 `snapshot_hash` 가 그대로면 프리즈된
       정책이 달라진 사실이 어디에도 드러나지 않는다.
    """

    identity = make_identity(model_name="model-a")
    now = datetime.now(UTC)

    def cursor(forbidden: tuple[str, ...]) -> _Cursor:
        policy = create_delegation_policy_version(
            policy_id="11111111-1111-4111-8111-111111111111",
            tenant_id=identity.tenant_id,
            scope_kind=DelegationScope.FEATURE,
            store_id=None,
            feature_id="F06",
            version=1,
            goal="Prepare grant drafts only.",
            thresholds={},
            digest_schedule=(),
            escalation_chain=("owner",),
            allowed_a0_actions=("draft_dossier",),
            a1_bundle_limits={},
            forbidden_actions=forbidden,
            retention_days=30,
            effective_from=now - timedelta(minutes=1),
            expires_at=None,
            created_by="owner-1",
            approved_by="owner-1",
            supersedes_version=None,
        )
        return _Cursor(["grant_api_fetch"], policies=[policy.__dict__])

    banned = _provider().snapshot_from_cursor(
        cursor(("grant_api_fetch",)), identity, capability="mon03"
    )
    open_ = _provider().snapshot_from_cursor(cursor(()), identity, capability="mon03")

    assert banned.forbidden_actions == ("grant_api_fetch",)
    assert banned.allowed_a0_actions == ("draft_dossier",)
    # 🔒 양성 대조 — 금지가 없으면 목록도 비어야 한다. 아니면 위 단언이 상수를 재는 셈이다.
    assert open_.forbidden_actions == ()
    assert banned.snapshot_hash != open_.snapshot_hash, (
        "금지 목록이 달라졌는데 스냅샷 해시가 같다 — 프리즈가 그 변화를 담지 못한다"
    )


@pytest.mark.parametrize(
    "declared,requested",
    [(None, None), ("F06", None), ("F10", "F05"), (None, "F06")],
)
def test_manager_policy_cannot_guess_or_rebind_workload_feature(declared, requested):
    authority = {"manager_subject_kind": "case"}
    if declared is not None:
        authority["manager_feature_id"] = declared
    identity = make_identity(model_name="model-a", authority_context=authority)
    with pytest.raises(InvalidValue):
        _provider().snapshot_from_cursor(
            _Cursor([]), identity, capability="mon02", feature_id=requested
        )


@pytest.mark.parametrize("declared,requested", [("F10", None), (None, "F10"), ("F10", "F10")])
def test_manager_policy_reads_the_selected_feature_policy_instead_of_catalog_first(
    declared, requested
):
    authority = {"manager_subject_kind": "case"}
    if declared is not None:
        authority["manager_feature_id"] = declared
    identity = make_identity(model_name="model-a", authority_context=authority)
    policy = create_delegation_policy_version(
        policy_id=str(uuid4()),
        tenant_id=identity.tenant_id,
        scope_kind=DelegationScope.FEATURE,
        store_id=None,
        feature_id="F10",
        version=1,
        goal="Review campaign candidates only.",
        thresholds={},
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=(),
        a1_bundle_limits={},
        forbidden_actions=("campaign_send",),
        retention_days=30,
        effective_from=datetime.now(UTC) - timedelta(minutes=1),
        expires_at=None,
        created_by="owner-1",
        approved_by="owner-1",
        supersedes_version=None,
    )
    snapshot = _provider().snapshot_from_cursor(
        _Cursor([], policies=[policy.__dict__]),
        identity,
        capability="mon02",
        feature_id=requested,
    )
    assert snapshot.delegation_policy_ref == f"delegation-policy:{policy.policy_id}"
    assert snapshot.forbidden_actions == ("campaign_send",)
    assert snapshot.allowed_tools == {}
