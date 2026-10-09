from dataclasses import fields, replace

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.capability_catalog import (
    AGENT_RUN_CAPABILITY_IDS,
    CAPABILITY_CATALOG,
    CapabilityDefinition,
    require_agent_run_capability,
    require_capability,
    risk_tier_exceeds,
)


def test_capability_definition_exact_shape_and_no_routing_authority():
    field_names = tuple(field.name for field in fields(CapabilityDefinition))
    assert field_names == (
        "capability_id",
        "feature_ids",
        "purpose",
        "default_data_class",
        "sensor_key",
        "decision_modes",
        "tool_names",
        "required_artifact_kinds",
        "default_runtime_controls",
        "max_risk_tier",
        "async_job_kind",
        "projector_key",
        "readiness_requirements",
    )
    assert not {"version", "artifact_ref", "traffic_percent", "route"}.intersection(field_names)


def test_runtime_and_staged_capabilities_have_one_catalog():
    assert set(CAPABILITY_CATALOG) == {
        "mgr01",
        "mon03",
        "exe01",
        "peo01",
        "peo02",
        "lab01",
        "mon02",
        "exe02",
        "int01",
        "int02",
        "inc01",
        "gro01",
        "gro03",
    }
    assert AGENT_RUN_CAPABILITY_IDS == {"mon03", "exe01", "peo01", "peo02", "lab01"}
    assert require_capability("mon02").decision_modes == ("deterministic",)
    assert "mon02_runtime_sensor_pending" in require_capability("mon02").readiness_requirements
    with pytest.raises(InvalidValue, match="not enabled"):
        require_agent_run_capability("mon02")
    with pytest.raises(InvalidValue, match="not enabled"):
        require_agent_run_capability("mgr01")


def test_adopted_phase2_capabilities_are_catalogued_but_not_falsely_runnable():
    expected = {"exe02", "int01", "int02", "inc01", "gro01", "gro03"}

    assert expected.issubset(CAPABILITY_CATALOG)
    assert expected.isdisjoint(AGENT_RUN_CAPABILITY_IDS)
    assert all(
        any(
            requirement.endswith("runtime_sensor_pending")
            for requirement in item.readiness_requirements
        )
        for item in (CAPABILITY_CATALOG[capability] for capability in expected)
    )


def test_only_mon03_can_declare_async_deep_agent():
    async_items = [item for item in CAPABILITY_CATALOG.values() if item.async_job_kind]
    assert [item.capability_id for item in async_items] == ["mon03"]
    assert async_items[0].async_job_kind == "mon03_dossier"


def test_definition_rejects_duplicate_metadata_and_async_mismatch():
    base = require_capability("exe01")
    with pytest.raises(InvalidValue, match="tool_names"):
        replace(base, tool_names=("state_query", "state_query"))
    with pytest.raises(InvalidValue, match="async_job_kind"):
        replace(base, async_job_kind="not-allowed")


def test_unknown_capability_is_fail_closed():
    with pytest.raises(InvalidValue, match="no fallback"):
        require_capability("unknown")


def test_catalog_max_risk_is_typed_and_bounded():
    assert all(
        isinstance(item.max_risk_tier, ActionRiskTier) for item in CAPABILITY_CATALOG.values()
    )
    assert require_capability("mon02").max_risk_tier is ActionRiskTier.R1


def test_catalog_runtime_controls_share_the_same_risk_ceiling():
    assert all(
        item.default_runtime_controls.max_action_risk_tier is item.max_risk_tier
        for item in CAPABILITY_CATALOG.values()
    )


def test_readiness_gaps_and_risk_order_fail_closed():
    assert require_capability("mon03").readiness_requirements == (
        "runtime_artifact",
        "active_sensor",
        "mon03_dossier_manifest",
    )
    assert risk_tier_exceeds(ActionRiskTier.R3, ActionRiskTier.R2)
    assert not risk_tier_exceeds(ActionRiskTier.R2, ActionRiskTier.R2)


def test_staged_manager_uses_its_worker_probe_without_unused_catalog_requirements():
    assert require_capability("mgr01").readiness_requirements == ("runtime_artifact",)
    assert "mgr01" not in AGENT_RUN_CAPABILITY_IDS


# PLAN_68 개발·검증 한정 실행 허가: 카탈로그는 바꾸지 않고 composition 이 허가 집합을 준다.
def test_runtime_admission_is_closed_for_staged_manager_by_default():
    from src.domain.services.capability_catalog import require_runtime_capability

    with pytest.raises(InvalidValue, match="not enabled"):
        require_runtime_capability("mgr01")
    assert require_runtime_capability("mgr01", staged_admission=frozenset({"mgr01"})) is (
        require_capability("mgr01")
    )


def test_staged_admission_cannot_open_an_unknown_or_unlisted_capability():
    from src.domain.services.capability_catalog import (
        STAGED_ADMISSION_CANDIDATES,
        require_runtime_capability,
    )

    assert STAGED_ADMISSION_CANDIDATES == frozenset({"mgr01"})
    with pytest.raises(InvalidValue):
        require_runtime_capability("unknown", staged_admission=frozenset({"unknown"}))
    staged_other = next(
        cap
        for cap in CAPABILITY_CATALOG
        if cap != "mgr01" and not require_capability(cap).agent_run_enabled
    )
    with pytest.raises(InvalidValue, match="not enabled"):
        require_runtime_capability(staged_other, staged_admission=frozenset({staged_other}))
