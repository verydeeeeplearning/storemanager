from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier, ToolSpec
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from test.builders import make_identity


def _spec(name: str, capability: str) -> ToolSpec:
    return ToolSpec(
        name=name,
        category="read",
        action_risk_tier=ActionRiskTier.R1,
        args_schema_ref=f"schema:{name}",
        input_schema_hash="a" * 64,
        sanitizer_policy_ref="sanitize:default",
        allowed_capabilities=(capability,),
    )


class _Cursor:
    def __init__(self, allowed_tools: list[str]) -> None:
        self._row = {
            "monthly_model_budget_krw": 100_000,
            "max_runs_per_day": 100,
            "allowed_models": ["model-a"],
            "allowed_tools": allowed_tools,
            "updated_at": datetime(2026, 7, 13, tzinfo=UTC),
        }

    def execute(self, _sql: str, _params: object) -> None:
        return None

    def fetchone(self) -> dict[str, object]:
        return self._row


def _provider() -> PostgresPolicyProvider:
    registry = StaticToolRegistry(
        specs={
            "mon_lookup": _spec("mon_lookup", "mon03"),
            "exe_lookup": _spec("exe_lookup", "exe01"),
        }
    )
    return PostgresPolicyProvider(lambda: None, registry=registry)


def test_global_tenant_tools_freeze_the_current_capability_intersection() -> None:
    identity = make_identity(model_name="model-a")
    configured = ["mon_lookup", "exe_lookup"]

    mon = _provider().snapshot_from_cursor(
        _Cursor(configured), identity, capability="mon03"
    )
    exe = _provider().snapshot_from_cursor(
        _Cursor(configured), identity, capability="exe01"
    )

    assert mon.allowed_tools == {"mon_lookup": "R1"}
    assert exe.allowed_tools == {"exe_lookup": "R1"}


def test_global_tenant_policy_still_rejects_an_unknown_tool() -> None:
    with pytest.raises(InvalidValue, match="unknown"):
        _provider().snapshot_from_cursor(
            _Cursor(["not_registered"]),
            make_identity(model_name="model-a"),
            capability="mon03",
        )


def test_postgres_snapshot_hash_and_payload_include_frozen_embedding_route() -> None:
    registry = StaticToolRegistry(specs={"mon_lookup": _spec("mon_lookup", "mon03")})
    provider = PostgresPolicyProvider(
        lambda: None,
        registry=registry,
        provider_allowlist=("nvidia", "openai"),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
    )

    snapshot = provider.snapshot_from_cursor(
        _Cursor(["mon_lookup"]),
        make_identity(model_name="model-a"),
        capability="mon03",
    )

    assert snapshot.embedding_provider == "openai"
    assert snapshot.embedding_model == "text-embedding-3-small"
    assert snapshot.provider_allowlist == ("nvidia", "openai")
    without_route = PostgresPolicyProvider(
        lambda: None,
        registry=registry,
        provider_allowlist=("nvidia", "openai"),
    ).snapshot_from_cursor(
        _Cursor(["mon_lookup"]),
        make_identity(model_name="model-a"),
        capability="mon03",
    )
    assert without_route.snapshot_hash != snapshot.snapshot_hash
