from typing import get_args

from src.domain.services.capability_catalog import (
    AGENT_RUN_CAPABILITY_IDS,
    CAPABILITY_CATALOG,
)
from src.domain.value_objects.model import ModelDataClass, ModelPurpose
from src.infrastructure.kernel.capability_sensors import (
    CONTEXT_SENSOR_TOOL_BY_CAPABILITY,
    CapabilitySensorRegistry,
)
from src.infrastructure.kernel.policy_hook import StaticToolRegistry


def test_agent_run_catalog_has_one_sensor_and_resolvable_tool_set():
    sensors = CapabilitySensorRegistry()
    tools = StaticToolRegistry()

    assert set(CONTEXT_SENSOR_TOOL_BY_CAPABILITY) == AGENT_RUN_CAPABILITY_IDS
    for capability_id in AGENT_RUN_CAPABILITY_IDS:
        definition = CAPABILITY_CATALOG[capability_id]
        assert sensors.resolve(definition.sensor_key) is not None
        assert all(tools.resolve(name, capability_id) is not None for name in definition.tool_names)
        assert (
            tools.resolve(CONTEXT_SENSOR_TOOL_BY_CAPABILITY[capability_id], capability_id)
            is not None
        )


def test_non_runtime_mon02_is_registered_without_fake_sensor_or_model_route():
    mon02 = CAPABILITY_CATALOG["mon02"]

    assert not mon02.agent_run_enabled
    assert CapabilitySensorRegistry().resolve(mon02.sensor_key) is None
    assert mon02.tool_names == ()


def test_catalog_model_boundary_values_are_shared_typed_contracts():
    purposes = set(get_args(ModelPurpose))
    data_classes = set(get_args(ModelDataClass))

    assert {item.purpose for item in CAPABILITY_CATALOG.values()} <= purposes
    assert {item.default_data_class for item in CAPABILITY_CATALOG.values()} <= data_classes


def test_catalog_projectors_and_readiness_are_closed_for_runnable_capabilities():
    sensors = CapabilitySensorRegistry()

    for capability_id in AGENT_RUN_CAPABILITY_IDS:
        definition = CAPABILITY_CATALOG[capability_id]
        assert definition.projector_key == definition.sensor_key
        assert sensors.resolve(definition.projector_key) is not None
        assert {"runtime_artifact", "active_sensor"} <= set(
            definition.readiness_requirements
        )
