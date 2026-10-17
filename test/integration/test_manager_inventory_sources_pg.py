"""R3-B: native manager reads the same inventory reconciliation as the API."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.phase2_growth import DemandSample
from src.domain.entities.phase2_operations import InventorySnapshotLine
from src.domain.errors import PermissionDenied
from src.domain.services.korea_time import KST
from src.infrastructure.api.internal_operations import (
    ForecastActualDayBody,
    ForecastActualsBody,
    InventoryMovementBody,
)
from src.infrastructure.runtime.tool_execution import _projected_result

from test.integration.test_manager_work_sources_pg import work_sources as work_sources
from test.support.removed_ledger_objects import REMOVED_LEDGER_FUNCTIONS
from test.support.removed_stage_objects import REMOVED_FUNCTIONS
from test.support.removed_work_evidence_objects import REMOVED_WORK_EVIDENCE_FUNCTION

pytestmark = pytest.mark.integration


def test_native_catalog_continues_beyond_fifty_without_claiming_a_page_is_the_whole_store(
    work_sources,
):
    reader, identity, scope, _, _ = work_sources
    identity = replace(identity, authority_context={"manager_feature_id": "F07"})
    assert identity.store_id is not None
    human = ProductIdentity(identity.tenant_id, identity.actor_id, "owner", identity.store_id)
    reader._operations.create_inventory_snapshot(
        human,
        store_id=identity.store_id,
        observed_at=datetime.now(UTC),
        source_mode="USER_INPUT",
        source_watermark="synthetic:catalog-51",
        idempotency_key="catalog-51",
        snapshot_basis="physical_count",
        expected_ledger_revision=0,
        lines=tuple(
            InventorySnapshotLine(identity.tenant_id, f"sku-{n:03}", 1, "kg", 1, 1000, 1)
            for n in range(51)
        ),
    )
    first = reader.read(identity, scope)
    _projected_result(
        SimpleNamespace(tool_call_id="inventory-page"),
        payload_ref="state:inventory-page",
        projection=first,
        provenance_refs=("state:inventory-page",),
    )
    page = first["data"]["inventory"]
    assert 0 < len(page["items"]) < 50 and page["recorded_sku_count"] == 51
    assert first["coverage"] == "partial" and page["truncated"] is True
    assert "input:inventory_policy" in first["missing_inputs"]
    assert "input:inventory_reconciliation" not in first["missing_inputs"]
    assert page["items"][0]["warnings"] == ["policy_missing"]
    seen = [item["sku"] for item in page["items"]]
    state = page["state_ref"]
    while page["next_after_sku"] is not None:
        next_identity = replace(
            identity,
            authority_context={
                **identity.authority_context,
                "manager_inventory_after_sku": page["next_after_sku"],
                "manager_inventory_expected_state_ref": state,
            },
        )
        following = reader.read(next_identity, scope)
        _projected_result(
            SimpleNamespace(tool_call_id="inventory-next-page"),
            payload_ref="state:inventory-page",
            projection=following,
            provenance_refs=("state:inventory-page",),
        )
        page = following["data"]["inventory"]
        assert page["state_ref"] == state
        names = [item["sku"] for item in page["items"]]
        assert names and not set(names).intersection(seen)
        seen.extend(names)
        assert len(seen) <= 51
    assert seen == [f"sku-{n:03}" for n in range(51)]
    assert page["truncated"] is False and page["catalog_complete"] is False


def test_inventory_manager_reads_exact_current_stock_and_invalidates_old_observation(work_sources):
    reader, identity, scope, _, _ = work_sources
    identity = replace(identity, authority_context={"manager_feature_id": "F07"})
    assert identity.store_id is not None
    human = ProductIdentity(identity.tenant_id, identity.actor_id, "owner", identity.store_id)
    service = reader._operations
    empty = reader.read(identity, scope)
    assert empty["coverage"] == "unknown" and empty["data"]["inventory"]["snapshot"] is None
    service.create_inventory_policy(
        human,
        store_id=identity.store_id,
        sku="beans",
        expected_version=0,
        unit="kg",
        target_cover_days=3,
        safety_stock_units=1,
        lead_time_days=1,
        pack_size=1,
        min_order_qty=1,
        supplier_id="synthetic-supplier",
        freshness_max_hours=24,
        idempotency_key="native-inventory:policy",
    )
    service.create_inventory_snapshot(
        human,
        store_id=identity.store_id,
        observed_at=datetime.now(UTC) - timedelta(minutes=5),
        source_mode="USER_INPUT",
        source_watermark="native:count",
        idempotency_key="native-inventory:count",
        snapshot_basis="physical_count",
        expected_ledger_revision=0,
        lines=(InventorySnapshotLine(identity.tenant_id, "beans", 4, "kg", 1, 1000, 1),),
    )
    before = reader.observe(identity, scope)
    assert reader.observe(identity, scope).summary_ref == before.summary_ref
    service.record_inventory_movement(
        human,
        body=InventoryMovementBody(
            storeId=identity.store_id,
            sku="beans",
            quantity="1.000000001",
            unit="kg",
            kind="receipt",
            occurredAt=datetime.now(UTC) - timedelta(minutes=1),
            sourceRef="native:physical:1",
            idempotencyKey="native:physical:1",
        ),
    )
    result = reader.read(identity, scope)
    after = reader.observe(identity, scope)
    assert result["coverage"] == "complete" and result["business_capability_ref"] == "exe02"
    assert result["data"]["inventory"]["items"][0]["available_quantity"] == "5.000000001"
    assert result["data"]["inventory"]["ledger_revision"] == 1
    assert result["data"]["forecast"] is None
    assert "stockout_reduced" in result["data"]["forbidden_claims"]
    assert before.summary_ref != after.summary_ref
    json.dumps(result, allow_nan=False)
    assert (
        result["data"]["inventory"]["projection_business_date"]
        == datetime.now(KST).date().isoformat()
    )
    item = result["data"]["inventory"]["items"][0]
    assert (
        item["snapshot_quantity"],
        item["movement_net_quantity"],
        item["available_quantity"],
    ) == ("4", "1.000000001", "5.000000001")
    assert item["order_calculation"]["available_stock_to_use"] == "5.000000001"
    cutoff = datetime.now(KST).date() - timedelta(days=4)
    forecast = service.create_demand_forecast(
        human,
        store_id=identity.store_id,
        pos_samples=(DemandSample(identity.tenant_id, "daily", 10, 0.9, "pos", cutoff),),
        user_samples=(),
        quality_threshold=0.8,
        units_per_staff=10,
        order_days=2,
        season_multiplier=1,
        horizon="2d",
        training_cutoff=cutoff,
        target_start=cutoff + timedelta(days=1),
    )
    assert forecast.forecast_id is not None
    service.record_forecast_actuals(
        human,
        forecast_id=forecast.forecast_id,
        body=ForecastActualsBody(
            actuals=[
                ForecastActualDayBody(day=cutoff + timedelta(days=i), units=5) for i in (1, 2)
            ],
            sourceRef="closed:synthetic:sales",
            idempotencyKey="closed:synthetic:sales",
        ),
    )
    evidence = reader.read(identity, scope)["data"]["forecast"]
    assert evidence["daily_expected_units"] == 10
    assert evidence["period_expected_units"] == 20
    assert evidence["period_actual_units"] == 10
    assert evidence["period_absolute_error_units"] == 10
    assert evidence["period_relative_error"] == 1.0 and evidence["input_quality"] == 0.9
    assert evidence["scope"] == "whole_store_sales_units_not_sku_purchase_quantity"


def test_inventory_manager_refuses_current_revocation(work_sources, pg_admin):
    reader, identity, scope, membership, _ = work_sources
    identity = replace(identity, authority_context={"manager_feature_id": "F07"})
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE id=%s", (membership,))
    with pytest.raises(PermissionDenied):
        reader.read(identity, scope)


def test_inventory_observation_does_not_restore_retired_typed_pipeline(pg_admin):
    rows = pg_admin.execute(
        "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname='app' AND p.proname=ANY(%s)",
        (
            sorted(
                set(REMOVED_FUNCTIONS)
                | set(REMOVED_LEDGER_FUNCTIONS)
                | {REMOVED_WORK_EVIDENCE_FUNCTION}
            ),
        ),
    ).fetchall()
    assert rows == []
