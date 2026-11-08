from src.infrastructure.governance.manager_data import (
    MANAGER_TABLE_DISPOSITION,
    _enumeration_sql,
    execute_item,
)
from src.infrastructure.governance.return_artifact import RETURN_SOURCES


def test_remote_receipts_are_returned_and_enumerated_for_retention_review():
    tables = {"agent_remote_executions", "agent_remote_operations", "agent_remote_calls"}
    assert tables <= {source.table for source in RETURN_SOURCES["manager_cases"]}
    query = _enumeration_sql("manager_case", store=True)
    assert all(table in query for table in tables)
    assert "source->>'store_id'=%(store_text)s" in query
    for table in tables:
        disposition = MANAGER_TABLE_DISPOSITION[table]
        assert disposition.returned_as == ("manager_cases",)
        assert disposition.purged_as == ("manager_case",)


def test_remote_operation_tombstones_cannot_be_automatically_purged():
    class NoDelete:
        def execute(self, *args, **kwargs):
            raise AssertionError("a held operation receipt must never reach DELETE")

    status, reason, _ = execute_item(
        NoDelete(),
        {"tenant_id": "synthetic-tenant", "store_id": None},
        {"resource_kind": "manager_case", "resource_ref": "remote_operation/synthetic"},
    )
    assert status == "held" and reason == "retention_review"


def test_remote_call_payloads_are_returned_and_deletable_but_nonces_are_held():
    source = next(
        s for s in RETURN_SOURCES["manager_cases"] if s.table == "agent_remote_call_payloads"
    )
    assert "expires_at>clock_timestamp()" in source.scope_sql
    query = _enumeration_sql("manager_operational_output", store=True)
    assert "remote_call_payload/" in query
    assert MANAGER_TABLE_DISPOSITION[source.table].purged_as == ("manager_operational_output",)

    class NoDelete:
        def execute(self, *args, **kwargs):
            raise AssertionError("consumed calls must remain held")

    status, reason, _ = execute_item(
        NoDelete(),
        {"tenant_id": "synthetic", "store_id": None},
        {"resource_kind": "manager_case", "resource_ref": "remote_call/synthetic"},
    )
    assert (status, reason) == ("held", "retention_review")
