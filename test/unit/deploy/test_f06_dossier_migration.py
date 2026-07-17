from __future__ import annotations

from pathlib import Path

from scripts.migrate_storeos import migration_files

_MIGRATION = Path(
    "src/infrastructure/persistence/migrations/0060_f06_dossier_cases.sql"
)


def test_f06_dossier_migration_is_discovered_in_ordered_bundle() -> None:
    assert _MIGRATION.name in {path.name for path in migration_files()}


def test_f06_dossier_schema_is_ref_only_rls_cas_and_append_only() -> None:
    source = _MIGRATION.read_text(encoding="utf-8")
    sql = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("--")
    ).lower()

    for table in (
        "grant_dossier_cases",
        "grant_dossier_answers",
        "grant_dossier_document_selections",
        "grant_dossier_artifacts",
        "grant_dossier_manual_attestations",
        "grant_dossier_supplements",
        "grant_dossier_results",
    ):
        assert table in sql
    assert "alter table %i force row level security" in sql
    assert "new.version <> old.version + 1" in sql
    assert "grant dossier evidence is append-only" in sql
    assert "references deep_agent_jobs(tenant_id, job_id)" in sql
    assert "references deep_agent_results(tenant_id, job_id)" in sql
    assert "grant_application_preparation" in sql
    assert "consent.status='granted'" in sql
    assert "user_manual_only" not in sql  # API claim, not a database execution mode.
    for prohibited in (
        "raw_payload",
        "raw_document",
        "prompt_text",
        "application_body",
        "portal_credential",
        "submit_command",
    ):
        assert prohibited not in sql


def test_f06_dossier_migration_has_no_provider_submit_or_mutable_evidence_grant() -> None:
    source = _MIGRATION.read_text(encoding="utf-8").lower()

    assert "provider_submit" not in source
    assert "execute_submit" not in source
    assert "revoke update on grant_dossier_questions" in source
    assert "revoke delete,truncate on grant_dossier_cases" in source
    assert source.count("security invoker") == 4
    assert source.count("set search_path = pg_catalog, public, app") == 4
