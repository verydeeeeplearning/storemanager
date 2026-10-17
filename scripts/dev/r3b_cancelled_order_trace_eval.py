"""Actual manager handling of an increased synthetic order after partial cancellation."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev import r3b_native_reallocation_trace_eval as native  # noqa: E402


def main() -> int:
    original_seed = native.seed_demand

    def seed(admin_dsn: str, **kwargs):
        import psycopg
        from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
        from src.application.use_cases.product_actions import ProductIdentity
        from src.infrastructure.api.internal_operations import (
            InventorySupplierEventBody,
            PostgresInternalOperationsService,
        )

        proof = original_seed(admin_dsn, **kwargs, actual_order_quantity=9)
        service = PostgresInternalOperationsService(
            lambda: psycopg.connect(evaluation.app_dsn_for(admin_dsn), connect_timeout=5)
        )
        owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
        result = service.record_inventory_supplier_event(
            owner,
            allocation_id=proof["allocation_id"],
            body=InventorySupplierEventBody(
                kind="cancelled",
                quantity=Decimal(1),
                unit="kg",
                occurredAt=datetime.now(UTC),
                sourceRef=f"synthetic:partial-cancellation:{proof['demand_id']}",
                idempotencyKey=f"synthetic:partial-cancellation:{proof['demand_id']}",
            ),
        )
        assert result["demand"]["received_quantity"] == "2"
        assert result["demand"]["confirmed_pending_quantity"] == "0"
        assert result["demand"]["potential_pending_quantity"] == "4"
        assert result["demand"]["allocations"][0]["released"] == "1"
        assert result["demand"]["allocations"][0]["order"]["reallocatable_pending_quantity"] == "6"
        out = (
            ROOT
            / "docs/release/plan71/runs/r3b-r5-20261016/inventory-traces"
            / (f"cancelled-order-seed-{proof['demand_id']}.json")
        )
        assert not out.exists()
        out.write_text(
            json.dumps(
                {
                    "seed": proof,
                    "cancellation": result,
                    "expected_moved": "6",
                    "expected_original_pending": "4",
                    "expected_unallocated": "2",
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf8",
        )
        return proof

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_cancelled_order_trace_eval.py",
        "scripts/dev/r3b_demand_trace_eval.py",
        "src/domain/entities/inventory_demand_timing.py",
        "src/infrastructure/persistence/inventory_demand_projection.py",
        "src/infrastructure/persistence/inventory_demands.py",
        "src/infrastructure/agents/manager_operational_runner.py",
        "src/infrastructure/agents/tick_driver.py",
        "src/infrastructure/persistence/migrations/0337_p71_reduced_order_pending_reallocation.sql",
        "src/infrastructure/persistence/migrations/0338_p71_apportioned_physical_stock.sql",
        "src/infrastructure/persistence/migrations/0339_p71_inventory_demand_supply_read.sql",
        "src/infrastructure/persistence/migrations/0340_p71_increased_order_pending_reallocation.sql",
        "src/infrastructure/persistence/migrations/0341_p71_cancelled_order_pending_reallocation.sql",
    )
    with patch.object(native, "seed_demand", seed):
        return native.main()


if __name__ == "__main__":
    raise SystemExit(main())
