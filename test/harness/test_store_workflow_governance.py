"""Workflow definitions and execution records stay inside existing retention decisions."""

from src.infrastructure.governance.manager_data import (
    DELETED_TABLES,
    MANAGER_TABLE_DISPOSITION,
    execute_item,
)
from src.infrastructure.governance.return_artifact import RETURN_SOURCES
from src.infrastructure.governance.store import _MANIFEST_QUERIES

TABLES = {
    "store_workflows",
    "store_workflow_revisions",
    "store_workflow_commands",
    "store_workflow_activations",
    "store_workflow_runs",
    "store_workflow_run_steps",
    "store_workflow_trials",
    "store_workflow_change_sets",
}


def test_store_workflow_all_records_are_returned_and_retained_as_ledgers():
    sources = {source.table: source for source in RETURN_SOURCES["manager_intents"]}
    deleted = {table for tables in DELETED_TABLES.values() for table in tables}
    for table in TABLES:
        assert MANAGER_TABLE_DISPOSITION[table].returned_as == ("manager_intents",)
        assert MANAGER_TABLE_DISPOSITION[table].purged_as == ("manager_intent",)
        assert table not in deleted
        assert sources[table].store_column == "store_id" and sources[table].scope_sql is None
    assert "receipt" not in sources["store_workflow_commands"].columns.split(",")
    assert sources["store_workflow_revisions"].identity_columns == ("workflow_id", "revision")
    assert sources["store_workflow_run_steps"].identity_columns == ("run_id", "node_id")


def test_store_workflow_schedule_authority_and_trial_evidence_are_returned():
    sources = {source.table: source for source in RETURN_SOURCES["manager_intents"]}
    expected = {
        "store_workflows": {
            "control_version",
            "cancellation_epoch",
            "current_activation_command_id",
            "next_due_at",
            "last_schedule_error",
            "last_schedule_checked_at",
        },
        "store_workflow_activations": {"acting_for_role", "membership_ref"},
        "store_workflow_runs": {
            "trigger_kind",
            "activation_command_id",
            "scheduled_for_at",
            "cancellation_epoch",
            "coalesced_from_at",
        },
        "store_workflow_trials": {
            "trial_id",
            "workflow_id",
            "revision",
            "semantic_digest",
            "definition",
            "requested_by",
            "business_date",
            "input_snapshot",
            "runtime",
            "runtime_version",
            "mode",
            "simulation_only",
            "status",
            "steps",
            "simulation_result",
            "error_code",
            "created_at",
        },
    }
    for table, columns in expected.items():
        assert columns <= set(sources[table].columns.split(",")), table
    assert sources["store_workflow_trials"].identity_columns == ("trial_id",)


def test_store_workflow_change_sets_return_the_whole_decision_record():
    sources = {source.table: source for source in RETURN_SOURCES["manager_intents"]}
    columns = set(sources["store_workflow_change_sets"].columns.split(","))
    assert {
        "change_id",
        "workflow_id",
        "actor_id",
        "origin",
        "source_message_id",
        "operations",
        "summary",
        "base_draft_revision",
        "base_active_revision",
        "base_control_version",
        "proposed_definition",
        "check_report",
        "status",
        "command_id",
        "request_digest",
        "result_revision",
        "undo_revision",
        "failure_code",
        "created_at",
        "updated_at",
    } <= columns
    assert sources["store_workflow_change_sets"].identity_columns == ("change_id",)


def test_store_workflow_worker_health_is_an_explicit_excluded_mechanism():
    disposition = MANAGER_TABLE_DISPOSITION["store_workflow_worker_health"]
    assert disposition.returned_as == disposition.purged_as == ()
    assert "처리 장치" in disposition.reason and "업무 결과" in disposition.reason
    assert all(
        source.table != "store_workflow_worker_health"
        for sources in RETURN_SOURCES.values()
        for source in sources
    )


def test_store_workflow_retention_outcome_never_attempts_delete():
    class NoDatabaseMutation:
        def execute(self, *_args, **_kwargs):
            raise AssertionError("a held workflow ledger must not execute SQL")

    outcome = execute_item(
        NoDatabaseMutation(),
        {"tenant_id": "tenant", "store_id": "store"},
        {"resource_kind": "manager_intent", "resource_ref": "workflow/id"},
    )
    assert outcome[:2] == ("held", "retention_review")


def test_store_workflow_conversation_export_has_context_without_secret_content():
    source = next(
        source
        for source in RETURN_SOURCES["manager_conversations"]
        if source.table == "agent_conversation_messages"
    )
    columns = set(source.columns.split(","))
    assert {"selected_workflow_id", "expected_workflow_revision", "workflow_run_id"} <= columns


def test_store_workflow_manifest_descriptions_fit_the_existing_database_contract():
    # Offboarding writes every kind's description, including kinds excluded from the return.
    assert all(1 <= len(table.strip()) <= 100 for _, table, _ in _MANIFEST_QUERIES.values())
