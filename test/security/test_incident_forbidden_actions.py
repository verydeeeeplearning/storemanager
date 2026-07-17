from __future__ import annotations

from pathlib import Path

import pytest
from src.infrastructure.api.incidents import IncidentDTO, IncidentSignalIntakeDTO

pytestmark = pytest.mark.security

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _ROOT / "src/infrastructure/persistence/migrations/0058_f09_incident_lifecycle.sql"
_API = _ROOT / "src/infrastructure/api/incidents.py"


def test_incident_schema_forces_rls_cas_and_append_only_manual_evidence():
    sql = _MIGRATION.read_text(encoding="utf-8")

    for table in (
        "incident_runbook_versions",
        "incidents",
        "incident_facts",
        "incident_step_attestations",
        "incident_closure_attestations",
        "incident_events",
    ):
        assert table in sql
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in sql
    assert "FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)" in sql
    assert "incident update requires version CAS" in sql
    assert "incident facts, attestations, and events are append-only" in sql
    assert "external_effect_performed boolean NOT NULL DEFAULT false" in sql
    assert "CHECK (NOT external_effect_performed)" in sql
    assert "REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON incident_runbook_versions FROM app" in sql
    assert sql.count("SECURITY INVOKER") == 2
    assert sql.count("SET search_path = pg_catalog, public, app") == 2


def test_incident_api_has_no_external_emergency_or_physical_execution_adapter():
    source = _API.read_text(encoding="utf-8").lower()
    schema = str(IncidentDTO.model_json_schema(by_alias=True)).lower()

    for dependency in (
        "requests.",
        "httpx.",
        "from src.infrastructure.outbox",
        "import src.infrastructure.outbox",
        "toolpolicygateway",
    ):
        assert dependency not in source
    for exposed in ("raw_body", "phone_number", "insurance_decision", "legal_decision"):
        assert exposed not in schema
    assert "externaleffectperformed" in schema
    assert "executionperformed" in schema


def test_internal_signal_projection_contains_only_refs_and_zero_effect_claims():
    source = _API.read_text(encoding="utf-8").lower()
    schema = str(IncidentSignalIntakeDTO.model_json_schema(by_alias=True)).lower()

    assert "correlate_incident_signals" in source
    assert 'authority="manage"' in source
    for field in ("contributingsourcerefs", "dedupekey", "externaleffectperformed"):
        assert field in schema
    for forbidden in ("rawsummary", "phonenumber", "contactreceipt", "providerreceipt"):
        assert forbidden not in schema
