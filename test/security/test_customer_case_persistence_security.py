from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.customer_cases import intake_manual_customer_case
from src.domain.entities.customer_case import CustomerCaseType
from src.domain.value_objects.manager import CaseOwnerKind
from src.infrastructure.api.customer_cases import (
    CustomerCaseDTO,
    DraftBody,
    FactRequestBody,
    FactResponseBody,
)
from src.infrastructure.persistence.customer_case_repository import (
    PostgresCustomerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.security

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _ROOT / "src/infrastructure/persistence/migrations/0055_customer_cases.sql"
_REPOSITORY = _ROOT / "src/infrastructure/persistence/customer_case_repository.py"


def _case(tenant_id: str, store_id: str):
    now = datetime(2026, 7, 14, tzinfo=UTC)
    return intake_manual_customer_case(
        case_id=str(uuid4()),
        tenant_id=tenant_id,
        store_id=store_id,
        case_type=CustomerCaseType.INQUIRY,
        source_ref="manual:customer:1",
        channel_ref="signed-link",
        interaction_ref=str(uuid4()),
        redacted_body_ref="redacted:customer:1",
        occurred_at=now,
        sla_due_at=now + timedelta(days=1),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="manager:1",
        external_message_id="signed-message-1",
    )


def test_customer_case_schema_forces_rls_cas_append_only_and_exact_dedupe():
    sql = _MIGRATION.read_text(encoding="utf-8")
    for table in (
        "customer_cases",
        "customer_case_interactions",
        "customer_case_drafts",
        "customer_case_manual_attestations",
        "customer_case_provider_receipts",
        "customer_case_resolutions",
        "customer_case_quarantine_refs",
    ):
        assert table in sql
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in sql
    assert "FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)" in sql
    assert "customer case update requires version CAS" in sql
    assert "customer case evidence is append-only" in sql
    assert "customer_case_external_message_exact_unique" in sql
    assert "(tenant_id, channel, external_message_id)" in sql
    assert sql.count("SECURITY INVOKER") == 2
    assert sql.count("SET search_path = pg_catalog, public, app") == 2


def test_raw_quarantine_is_write_only_and_absent_from_product_or_draft_projection():
    sql = _MIGRATION.read_text(encoding="utf-8")
    repository = _REPOSITORY.read_text(encoding="utf-8")
    output_schema = str(CustomerCaseDTO.model_json_schema()).lower()
    draft_schema = str(DraftBody.model_json_schema()).lower()

    assert "grant insert on customer_case_quarantine_refs to app" in sql.lower()
    assert "revoke select on customer_case_quarantine_refs from app" in sql.lower()
    assert "select * from customer_case_quarantine_refs" not in repository.lower()
    assert "rawquarantineref" not in output_schema
    assert "rawbody" not in output_schema
    assert "rawquarantineref" not in draft_schema
    assert "rawbody" not in draft_schema


def test_fact_request_accepts_only_a_redacted_ref_and_reuses_append_only_rls_history():
    sql = _MIGRATION.read_text(encoding="utf-8").lower()
    schema = str(FactRequestBody.model_json_schema(by_alias=True)).lower()

    assert "questionbundleref" in schema
    assert "rawbody" not in schema
    assert "questions" not in schema
    assert "customer_case_interactions" in sql
    assert "customer case evidence is append-only" in sql
    assert "alter table %i force row level security" in sql


def test_fact_response_contract_exposes_only_redacted_refs_and_existing_rls_history():
    sql = _MIGRATION.read_text(encoding="utf-8").lower()
    schema = str(FactResponseBody.model_json_schema(by_alias=True)).lower()

    assert "factrequestref" in schema
    assert "redactedvalueref" in schema
    assert "redactedevidencerefs" in schema
    assert "rawvalue" not in schema
    assert "actorid" not in schema
    assert "tenantid" not in schema
    assert "customer_case_interactions" in sql
    assert "alter table %i force row level security" in sql


def test_customer_case_rls_and_quarantine_privilege_fail_closed(seed_tenants, app_conn_factory):
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    repo = PostgresCustomerCaseRepository(app_conn_factory)
    case = repo.create(
        _case(tenant_id, store_id),
        GucTenantScope(tenant_id),
        store_id=store_id,
        raw_quarantine_ref="quarantine:customer:1",
    )

    with app_conn_factory() as conn, conn.transaction():
        assert conn.execute("SELECT count(*) FROM customer_cases").fetchone()[0] == 0

    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            conn.execute(
                "SELECT quarantine_ref FROM customer_case_quarantine_refs WHERE case_id=%s",
                (case.case_id,),
            ).fetchall()

    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            conn.execute(
                "DELETE FROM customer_case_interactions WHERE case_id=%s",
                (case.case_id,),
            )
