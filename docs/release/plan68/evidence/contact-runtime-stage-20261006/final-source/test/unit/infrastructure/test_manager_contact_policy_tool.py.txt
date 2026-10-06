"""The bounded inquiry parent uses the shared static tool-policy contract."""

from src.infrastructure.kernel.policy_hook import TOOL_SCHEMAS, StaticToolRegistry


def test_inquiry_parent_is_distinct_r3_peo01_with_exact_preparation_arguments():
    registry = StaticToolRegistry()
    spec = registry.resolve("schedule_vacancy_inquire", "peo01")
    assert spec is not None
    assert spec.name == "schedule_vacancy_inquire" and str(spec.action_risk_tier) == "R3"
    assert spec.allowed_capabilities == ("peo01",)
    schema = TOOL_SCHEMAS[spec.args_schema_ref]
    assert schema.properties == {"preparation_ref": "string", "aggregate_payload_hash": "string"}
    assert schema.required == frozenset(schema.properties)
    assert registry.resolve("schedule_vacancy_inquire", "mgr01") is None
