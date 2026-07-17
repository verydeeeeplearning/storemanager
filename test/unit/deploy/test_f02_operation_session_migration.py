from pathlib import Path

MIGRATION = Path(
    "src/infrastructure/persistence/migrations/0062_f02_operation_sessions.sql"
)


def test_f02_schema_freezes_versions_refs_and_subject_scopes() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")

    for table in (
        "operation_templates",
        "operation_template_items",
        "operation_sessions",
        "operation_session_items",
        "operation_item_evidence",
        "operation_session_audit_events",
        "operation_notification_previews",
    ):
        assert f"CREATE TABLE {table}" in sql
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in sql
    assert "UNIQUE (tenant_id, store_id, operation_kind, business_date, template_version)" in sql
    assert "template_sha256" in sql and "template_snapshot jsonb NOT NULL" in sql
    assert (
        "FOREIGN KEY (tenant_id, store_id, template_id, template_version, template_sha256)"
        in sql
    )
    assert "operation_templates_append_only" in sql
    assert "operation_item_evidence_append_only" in sql
    assert "operation_session_audit_append_only" in sql
    assert "operation_notification_previews_append_only" in sql
    assert "unavailable or low-confidence vision cannot complete a photo item" in sql
    assert "privacy_class NOT IN ('personal','restricted') OR consent_ref IS NOT NULL" in sql
    assert "app.current_actor_id()" in sql
    assert "assignee_id=app.current_actor_id()" in sql


def test_f02_notification_contract_is_preview_only_and_has_no_raw_payload() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")
    preview = sql.split("CREATE TABLE operation_notification_previews", 1)[1].split(
        ");", 1
    )[0]
    evidence = sql.split("CREATE TABLE operation_item_evidence", 1)[1].split(");", 1)[0]

    assert "risk_tier text NOT NULL DEFAULT 'R3'" in preview
    assert "approval_contract text NOT NULL DEFAULT 'A1'" in preview
    assert "execution_status text NOT NULL DEFAULT 'approval_required'" in preview
    assert "internal_task_id uuid NOT NULL" in preview
    assert "message_ref text NOT NULL" in preview
    assert "message_body" not in preview
    assert "raw" not in evidence
    assert "content_sha256" in evidence
    assert "evidence_ref" in evidence
    assert "notification_deliveries" not in sql
    assert "provider_message_ref" not in sql
