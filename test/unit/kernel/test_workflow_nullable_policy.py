"""The workflow tool policy accepts intent arguments only; version values are not arguments."""

import pytest
from src.infrastructure.kernel.policy_hook import (
    TOOL_SCHEMAS,
    TOOL_SPECS,
    StaticToolPolicyGateway,
)

SCHEMA = TOOL_SCHEMAS["schema:manager_workflow"]


def test_edit_operations_and_change_ids_validate():
    StaticToolPolicyGateway._validate_arguments(
        {"action": "edit", "source_quote": "조건 추가", "operations": [{"op": "set_title"}]},
        SCHEMA,
    )
    StaticToolPolicyGateway._validate_arguments(
        {"action": "undo", "source_quote": "되돌려", "change_id": "abc"}, SCHEMA
    )


@pytest.mark.parametrize(
    "field", ["expected_revision", "expected_active_revision", "expected_control_version"]
)
def test_model_supplied_version_values_are_rejected(field):
    with pytest.raises(ValueError, match=f"additional properties are forbidden: {field}"):
        StaticToolPolicyGateway._validate_arguments({"action": "activate", field: 1}, SCHEMA)


@pytest.mark.parametrize("operations", [{"op": "set_title"}, "add", 1])
def test_operations_must_be_a_list(operations):
    with pytest.raises(TypeError, match="operations"):
        StaticToolPolicyGateway._validate_arguments(
            {"action": "edit", "operations": operations}, SCHEMA
        )


def test_display_schema_has_no_version_fields():
    display = TOOL_SPECS["manager_workflow"].arguments_schema
    assert not any("revision" in name or "version" in name for name in display["properties"])
