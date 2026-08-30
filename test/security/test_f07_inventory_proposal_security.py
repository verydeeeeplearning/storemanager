"""Static fail-closed sensors for F07 proposal-only product wiring."""

from __future__ import annotations

from pathlib import Path

import pytest
from src.infrastructure.api.main import create_app

pytestmark = [pytest.mark.security]

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _ROOT / "src/infrastructure/persistence/migrations/0056_f07_inventory_proposals.sql"
_API = _ROOT / "src/infrastructure/api/internal_operations.py"


def test_f07_schema_is_force_rls_append_only_and_proposal_only() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    for table in (
        "inventory_policies",
        "inventory_snapshots",
        "order_proposal_versions",
        "order_proposal_exports",
        "manual_order_attestations",
        "order_arrival_events",
    ):
        assert f"CREATE TABLE {table}" in sql
        assert table in sql
    assert "FORCE ROW LEVEL SECURITY" in sql
    assert "effect_capability = 'PROPOSAL_ONLY'" in sql
    assert "actual_order_contract = 'A2'" in sql
    assert "manual = true" in sql
    assert "provider_receipt = false" in sql
    assert "REVOKE UPDATE,DELETE,TRUNCATE" in sql


def test_f07_api_has_no_supplier_dispatch_or_auto_submit_route() -> None:
    source = _API.read_text(encoding="utf-8")
    assert "execute_approved_order" not in source
    assert "execute_auto_order" not in source
    assert "supplier_order_write" not in source.lower()
    # fastapi>=0.138 lazy include 호환 — OpenAPI paths가 공개 표면 열거의 정본.
    paths = set(create_app().openapi()["paths"].keys())
    order_paths = {path for path in paths if "order" in path or "inventory" in path}
    assert not any("auto-submit" in path or "dispatch" in path for path in order_paths)
    assert "/v1/order-proposals/{proposal_id}/manual-order-attestations" in paths
