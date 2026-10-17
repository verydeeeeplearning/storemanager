"""기존 매니저 사용 정책만 목표 성공 기준 도구를 보강하고 다른 도구·비활성 정책은 보존합니다."""

from pathlib import Path

import pytest
from psycopg.types.json import Jsonb

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration
MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0311_p71_goal_plan_decision_tools_policy.sql"
)
ADDED = [
    "manager_evaluate_decision",
    "manager_read_plan",
    "manager_refine_goal_outcome",
    "manager_revise_plan",
    "manager_set_goal_outcome",
]


def test_backfill_is_selective_and_idempotent(seed_tenants, pg_admin):
    initial = ["manager_margin_evidence", "existing_tool"]
    for tenant, tools in [(DB_TENANT_A, initial), (DB_TENANT_B, ["existing_tool"])]:
        pg_admin.execute(
            "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
            "allowed_models,allowed_tools) VALUES (%s,10000,10,'[]',%s)",
            (tenant, Jsonb(tools)),
        )
    assert MIGRATION.exists()
    for _ in range(2):
        pg_admin.execute(MIGRATION.read_text(encoding="utf-8"))
    policies = {
        str(r["tenant_id"]): r["allowed_tools"]
        for r in pg_admin.execute("SELECT tenant_id,allowed_tools FROM tenant_policies").fetchall()
    }
    assert policies[DB_TENANT_A] == sorted(initial + ADDED)
    assert policies[DB_TENANT_B] == ["existing_tool"]
