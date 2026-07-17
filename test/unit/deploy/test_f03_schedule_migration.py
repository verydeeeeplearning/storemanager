from pathlib import Path


def test_f03_schedule_schema_is_rls_scoped_append_only_and_proposal_only() -> None:
    source = Path(
        "src/infrastructure/persistence/migrations/0059_f03_schedule_versions.sql"
    ).read_text(encoding="utf-8")

    assert "CREATE TABLE schedule_cycles" in source
    assert "CREATE TABLE schedule_draft_versions" in source
    assert "CREATE TABLE schedule_vacancies" in source
    assert "effect_capability = 'PROPOSAL_ONLY'" in source
    assert "approval_contract = 'A1'" in source
    assert "execution_status = 'approval_required'" in source
    assert "absence_evidence_ref text NOT NULL" in source
    assert "BEFORE UPDATE OR DELETE ON schedule_draft_versions" in source
    assert "BEFORE UPDATE OR DELETE ON schedule_vacancies" in source
    assert "CREATE TRIGGER schedule_cycle_cas_only" in source
    assert "BEFORE INSERT OR UPDATE ON schedule_cycles" in source
    assert "NEW.confirmed_version IS NOT NULL" in source
    assert "NEW.current_draft_version <> OLD.current_draft_version + 1" in source
    assert "NEW.status <> 'draft_ready'" in source
    assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in source
    assert "attendance.status='confirmed_absence'" not in source
    assert "notify" not in source.lower()
    assert "provider_receipt" not in source


def test_f03_coordination_schema_is_self_scoped_immutable_and_effect_free() -> None:
    source = Path(
        "src/infrastructure/persistence/migrations/0063_f03_coordination_contracts.sql"
    ).read_text(encoding="utf-8")

    assert "CREATE TABLE schedule_availability_versions" in source
    assert "created_by = staff_id" in source
    assert "schedule_availability_self_access" in source
    assert "staff_id = app.current_actor_id()" in source
    assert "CREATE TABLE schedule_vacancy_artifacts" in source
    assert "'candidate_response','withdrawal','employee_objection'" in source
    assert "actor_id = subject_staff_id AND actor_role = 'staff'" in source
    assert "artifact_kind = 'contact_bundle'" in source
    assert "approval_contract = 'A1' AND risk_tier = 'R3'" in source
    assert "CREATE TABLE schedule_approval_preparations" in source
    assert "runtime_linkage_status = 'unavailable'" in source
    assert "effect_capability = 'PROPOSAL_ONLY'" in source
    assert "external_effect_count = 0" in source
    assert source.count("FORCE ROW LEVEL SECURITY") >= 1
    assert source.count("BEFORE UPDATE OR DELETE") == 3
    assert "notification_deliveries" not in source
    assert "INSERT INTO outbox" not in source
