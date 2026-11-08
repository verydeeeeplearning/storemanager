"""PLAN_39 M1 real Postgres proof for replay-safe MON-03 execution."""

from datetime import date

import psycopg
import pytest
from src.application.use_cases.ingest_grants import ingest_grants
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects.driver_data import GrantCatalog, GrantRequirements
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry

from test.builders import make_identity, make_sync_decision, make_tool_call
from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration


@pytest.fixture
def _seed(pg_admin, platform_repo, platform_scope):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name, biz_type, region, annual_revenue_krw, "
        "employee_count) VALUES (%s, %s, 'A1', '음식점', '서울', 50000000, 3)",
        (DB_STORE_A, DB_TENANT_A),
    )
    catalog = GrantCatalog(
        external_id="agent-g1",
        title="소상공인 지원",
        field="음식점",
        apply_start="20260701",
        apply_end="20260731",
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://example.test/agent-g1",
        tenant_id=None,
        # All four axes were read from the notice and none restricts this store.
        requirements=GrantRequirements(
            extracted_axes=("biz_type", "region", "annual_revenue_krw", "employee_count")
        ),
    )
    ingest_grants(
        catalogs=[catalog],
        source="bizinfo",
        repo=platform_repo,
        scope=platform_scope,
        extracted_at="2026-07-12T00:00:00Z",
    )


def _call():
    return make_tool_call(
        "draft_grant_match",
        category="domain",
        tier=ActionRiskTier.R2,
        identity=make_identity(
            tenant_id=DB_TENANT_A,
            store_id=DB_STORE_A,
            run_id="run-agent-tool-pg",
        ),
        arguments={
            "grant_external_id": "agent-g1",
            "draft_fields": {
                "summary": "지원 가능성 검토 초안",
                "eligibility_basis": "공개 공고와 매장 프로필 일치",
                "next_steps": "점주가 원문 확인",
            },
        },
        evidence_refs=("grant:agent-g1",),
    )


def test_retry_across_executor_instances_persists_one_immutable_draft(
    _seed, pg_repo, scope_a, pg_admin
):
    first = ToolExecutionRegistry(pg_repo, today=lambda: date(2026, 7, 13)).execute(
        _call(), scope_a, decision=make_sync_decision()
    )
    second = ToolExecutionRegistry(pg_repo, today=lambda: date(2026, 7, 13)).execute(
        _call(), scope_a, decision=make_sync_decision()
    )
    assert first.success and first.payload_ref == second.payload_ref
    rows = pg_repo.query("grant_applications", {}, scope_a)
    assert len(rows) == 1 and rows[0]["status"] == "draft"
    assert rows[0]["input_hash"] and rows[0]["preview_hash"]

    with pytest.raises(psycopg.errors.RaiseException, match="immutable"):
        pg_admin.execute(
            "UPDATE grant_applications SET draft='{}'::jsonb WHERE id=%s", (rows[0]["id"],)
        )
