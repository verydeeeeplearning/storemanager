"""Factual capability sensors never choose a tool or authority."""

from dataclasses import replace
from typing import Any, cast

import pytest
from src.domain.interfaces.ports import Observation, SensorPort
from src.infrastructure.kernel.capability_sensors import (
    CONTEXT_SENSOR_TOOL_NAMES,
    CapabilitySensorRegistry,
)
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway, StaticToolRegistry
from test.builders import make_identity, make_run_context
from test.fakes import FakeTenantScope, InMemoryStateRepository


def _repo() -> InMemoryStateRepository:
    repo = InMemoryStateRepository()
    repo.rows.extend(
        [
            {
                "_entity": "grants_catalog",
                "id": "g-row",
                "tenant_id": None,
                "external_id": "g1",
                "title": "공개 지원사업",
                "apply_end": "20260731",
                "source_url": "https://example.test/g1",
                "trust_level": "official",
                "injection_policy": "allow",
                "confidence": 0.9,
            },
            {
                "_entity": "manual_checks",
                "id": "m1",
                "tenant_id": "t1",
                "store_id": "s1",
                "manual_id": "opening",
                "submitted_by": "pii-user",
                "photo_object_path": "secret/path",
                "status": "received",
                "captured_at": "2026-07-13T00:00:00Z",
            },
            {
                "_entity": "labor_calcs",
                "id": "lc1",
                "tenant_id": "t1",
                "store_id": "s1",
                "gross": 2500000,
                "allowances": {"night": 120000},
                "insurance": {"health": 80000},
            },
        ]
    )
    return repo


def test_registry_maps_known_capabilities_to_factual_sensors():
    identity = make_identity(tenant_id="t1", store_id="s1")
    reg = CapabilitySensorRegistry(_repo())
    for cap in ("mon03", "exe01", "peo01", "peo02", "lab01"):
        sensor = reg.resolve(cap)
        assert isinstance(sensor, SensorPort)
        obs = sensor.observe(identity, FakeTenantScope("t1"))
        assert isinstance(obs, Observation)
        assert obs.capability == cap
        assert not {"tool_name", "category", "tier", "risk", "action"}.intersection(obs.signals)


def test_sensor_projects_minimal_facts_without_pii_or_storage_paths():
    identity = make_identity(tenant_id="t1", store_id="s1")
    reg = CapabilitySensorRegistry(_repo())
    grant = reg.resolve("mon03").observe(identity, FakeTenantScope("t1"))
    manual = reg.resolve("exe01").observe(identity, FakeTenantScope("t1"))
    assert grant.facts[0].citation_ref == "https://example.test/g1"
    serialized = repr(manual)
    assert "pii-user" not in serialized
    assert "secret/path" not in serialized


def test_sensor_rejects_cross_tenant_scope():
    sensor = CapabilitySensorRegistry(_repo()).resolve("mon03")
    with pytest.raises(PermissionError, match="tenant"):
        sensor.observe(make_identity(tenant_id="t1"), FakeTenantScope("t2"))


def test_lab01_sensor_projects_provider_safe_store_scoped_facts_without_wage_amounts():
    identity = make_identity(tenant_id="t1", store_id="s1")
    sensor = CapabilitySensorRegistry(_repo()).resolve("lab01")

    assert sensor is not None
    observation = sensor.observe(identity, FakeTenantScope("t1"))

    assert observation.signals == {"source": "state:labor_calcs", "row_count": "1"}
    assert observation.facts[0].data_class == "internal"
    assert observation.facts[0].citation_ref == "state:labor_calcs:lc1"
    assert "2500000" not in observation.facts[0].text


def test_unmapped_capability_and_custom_mapping():
    class _S:
        def observe(self, identity, scope):
            return Observation(capability="x", summary_ref="custom", signals={})

    assert CapabilitySensorRegistry().resolve("unknown_cap") is None
    reg = CapabilitySensorRegistry(sensors={"x": _S()})
    assert reg.resolve("x").observe(make_identity(), object()).summary_ref == "custom"
    assert reg.resolve("mon03") is None


def test_active_sensor_read_is_authorized_and_records_one_result():
    registry = StaticToolRegistry().bind_executables(CONTEXT_SENSOR_TOOL_NAMES)
    gateway = StaticToolPolicyGateway(registry=registry, receipt_key=b"s" * 32)
    sensor = CapabilitySensorRegistry(_repo(), tool_policy=gateway, tool_registry=registry).resolve(
        "mon03"
    )
    ctx = make_run_context(
        capability="mon03",
        allowed_tools={"grant_api_fetch": "R1"},
        tenant_id="t1",
        store_id="s1",
    )
    ctx = replace(ctx, policy=replace(ctx.policy, tenant_id="t1"))

    assert sensor is not None
    observation = cast(Any, sensor).observe_context(ctx, FakeTenantScope("t1"))

    assert observation.facts[0].fact_ref == "grant:g1"
    assert [entry["event"] for entry in gateway.audit] == [
        "authorize",
        "record_result",
    ]


def test_policy_bound_sensor_cannot_bypass_denial_with_direct_repository_read():
    class ForbiddenRepository:
        def query(self, *_args, **_kwargs):
            raise AssertionError("repository must not be read after policy denial")

    registry = StaticToolRegistry().bind_executables(CONTEXT_SENSOR_TOOL_NAMES)
    gateway = StaticToolPolicyGateway(registry=registry, receipt_key=b"s" * 32)
    sensor = CapabilitySensorRegistry(
        ForbiddenRepository(),  # type: ignore[arg-type]
        tool_policy=gateway,
        tool_registry=registry,
    ).resolve("mon03")
    ctx = make_run_context(capability="mon03", tenant_id="t1", store_id="s1")
    ctx = replace(ctx, policy=replace(ctx.policy, tenant_id="t1"))

    assert sensor is not None
    with pytest.raises(PermissionError, match="ToolPolicyGateway"):
        cast(Any, sensor).observe_context(ctx, FakeTenantScope("t1"))
    with pytest.raises(RuntimeError, match="frozen RunContext"):
        sensor.observe(ctx.identity, FakeTenantScope("t1"))
    assert [entry["event"] for entry in gateway.audit] == ["deny"]
