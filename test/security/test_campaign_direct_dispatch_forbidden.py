"""F10 stays preview/manual-only until the separate connector rollout."""

from pathlib import Path

from src.infrastructure.api.main import create_app

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _ROOT / "src/infrastructure/persistence/migrations/0061_f10_campaign_opportunities.sql"


def test_f10_schema_is_force_rls_append_only_and_non_causal() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    for table in (
        "campaign_opportunities",
        "campaign_plan_versions",
        "manual_campaign_result_attestations",
        "campaign_observations",
    ):
        assert f"CREATE TABLE {table}" in sql
        assert table in sql
    assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in sql
    assert "f10_append_only" in sql
    assert "REVOKE UPDATE,DELETE,TRUNCATE" in sql
    assert "effect_capability = 'PROPOSAL_ONLY'" in sql
    assert "provider_receipt boolean NOT NULL DEFAULT false" in sql
    assert "causal_claim_allowed boolean NOT NULL DEFAULT false" in sql
    assert "incremental_sales" not in sql


def test_f10_exposes_preview_and_manual_routes_but_no_effect_route() -> None:
    paths = {route.path for route in create_app().routes}
    assert "/v1/growth/campaign-opportunities" in paths
    assert "/v1/growth/campaign-opportunities/{opportunity_id}/plans" in paths
    assert "/v1/growth/campaigns/{campaign_id}/manual-result-attestations" in paths
    assert "/v1/growth/campaigns/{campaign_id}/observations" in paths
    assert "/v1/growth/campaigns/{campaign_id}/dispatch-preview" in paths
    for forbidden in (
        "/v1/growth/campaigns/{campaign_id}/dispatch",
        "/v1/growth/campaigns/{campaign_id}/auto-dispatch",
        "/v1/growth/campaigns/{campaign_id}/approval-request",
        "/v1/growth/campaigns/{campaign_id}/stop",
        "/v1/growth/campaigns/{campaign_id}/vendor",
    ):
        assert forbidden not in paths

