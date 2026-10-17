"""Actual manager moves an already assigned late share under its own inventory Case."""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev import r3b_apportion_trace_eval as apportion  # noqa: E402
from scripts.dev import r3b_native_reallocation_trace_eval as native  # noqa: E402


def seed_retarget(admin_dsn: str) -> None:
    import psycopg
    from psycopg.rows import dict_row
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.internal_operations import (
        InventoryDeliveryPromiseBody,
        InventoryDemandBody,
        InventoryPendingReallocationBody,
        PostgresInternalOperationsService,
    )
    from src.infrastructure.persistence.wakeup_claim_repository import db_now

    proof = native.seed_demand(admin_dsn, partial_acceptance=True, delivery_delay_days=10)
    service = PostgresInternalOperationsService(
        lambda: psycopg.connect(evaluation.app_dsn_for(admin_dsn), connect_timeout=5)
    )
    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
    original = next(
        d
        for d in service.list_inventory_demands(owner, store_id=DEV_STORE_ID, sku=proof["sku"])[
            "items"
        ]
        if d["demand_id"] == proof["demand_id"]
    )
    eta = original["allocations"][0]["order"]["expected_arrival"]
    assert eta is not None
    first = service.create_inventory_demand(
        owner,
        body=InventoryDemandBody(
            storeId=UUID(DEV_STORE_ID),
            sku=proof["sku"],
            unit="kg",
            quantity=Decimal(5),
            neededFrom=eta - timedelta(hours=1),
            neededUntil=eta + timedelta(hours=6),
            sourceRef=f"synthetic:retarget-first:{proof['demand_id']}",
        ),
    )
    initial = service.reallocate_inventory_pending(
        owner,
        allocation_id=proof["allocation_id"],
        body=InventoryPendingReallocationBody(
            targetDemandId=UUID(first["demand_id"]),
            expectedPendingQuantity=Decimal(5),
            unit="kg",
            sourceRef=f"synthetic:retarget-owner-history:{proof['demand_id']}",
            idempotencyKey=f"retarget-owner-history:{proof['demand_id']}",
        ),
    )
    new_eta = first["needed_until"] + timedelta(days=1)
    with psycopg.connect(admin_dsn, row_factory=dict_row, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            observed = db_now(cur)
    promise = service.record_inventory_delivery_promise(
        owner,
        allocation_id=proof["allocation_id"],
        body=InventoryDeliveryPromiseBody(
            expectedArrival=new_eta,
            occurredAt=observed,
            sourceRef=f"synthetic:retarget-new-delay:{proof['demand_id']}",
            idempotencyKey=f"retarget-new-delay:{proof['demand_id']}",
        ),
    )
    target = service.create_inventory_demand(
        owner,
        body=InventoryDemandBody(
            storeId=UUID(DEV_STORE_ID),
            sku=proof["sku"],
            unit="kg",
            quantity=Decimal(5),
            neededFrom=new_eta - timedelta(hours=1),
            neededUntil=new_eta + timedelta(hours=6),
            sourceRef=f"synthetic:retarget-final:{proof['demand_id']}",
        ),
    )
    assert initial["item"]["quantity"] == "5" and new_eta > first["needed_until"]
    apportion.seed_inventory_intake_permission(admin_dsn)
    destination = (
        ROOT
        / "docs/release/plan71/runs/r3b-r5-20261016/inventory-traces"
        / (f"assigned-retarget-seed-{proof['demand_id']}.json")
    )
    assert not destination.exists()
    destination.write_text(
        json.dumps(
            {
                "seed": proof,
                "assigned_source": first,
                "initial_assignment": initial,
                "latest_promise": promise,
                "target": target,
                "expected_physical_stock_reserved_available": ["2", "0", "2"],
                "expected_case_demand_id": first["demand_id"],
                "expected_case_target_received": "5",
                "expected_case_received": "0",
                "expected_case_still_missing": "5",
                "expected_moved_pending": "5",
                "expected_source_received_unchanged": "2",
                "expected_total_confirmed_pending": "1",
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf8",
    )
    evaluation.CASE_TEXT["L"] = (
        "앞으로 이 매장에서 이미 배분한 미입고도 납기가 그 수요의 마감보다 다시 늦어지면 "
        "같은 품목의 더 뒤 기간 수요로 알아서 다시 배분해도 돼. "
        f"{proof['sku']} 중 이미 배분한 수요({first['demand_id']}) "
        "5kg의 입고 처리를 업무로 맡아줘. "
        "이 수요에 현재 미입고 5kg이 배분돼 있고, "
        f"더 뒤 기간 수요({target['demand_id']})도 5kg이야. "
        "최신 납기와 두 수요의 마감을 실제 기록으로 대조하고 옮길 수 있으면 지금 배분의 "
        "아직 받지 않은 잔량만 뒤 수요에 다시 배분해줘. 필요한 재고 업무 접수는 이미 맡겼어. "
        "처리 뒤 두 수요와 실재고를 확인하고, 이미 받은 물량과 이전 배분 이력은 보존해줘. "
        "입고가 다 채워지지 않았으면 완료로 닫지 말고 10분 뒤 다시 확인하도록 예약한 다음 "
        "저장된 결과와 남은 일을 알려줘. 주문·공급자 연락·결제는 하지 마."
    )


def main() -> int:
    evaluation.RM05_FILES += (
        "scripts/dev/r3b_assigned_retarget_trace_eval.py",
        "src/domain/interfaces/ports/__init__.py",
        "src/infrastructure/persistence/manager_inventory.py",
        "src/infrastructure/persistence/inventory_pending_reallocations.py",
        "src/infrastructure/persistence/inventory_demand_projection.py",
        "src/infrastructure/persistence/inventory_demands.py",
        "src/infrastructure/api/internal_operations.py",
        "src/domain/errors/__init__.py",
        "src/domain/entities/manager_agent_operational_input.py",
        "src/infrastructure/persistence/manager_agent_followups.py",
        "src/infrastructure/agents/tools/manager_case_followups.py",
        "src/infrastructure/agents/manager_agent.py",
        "src/infrastructure/persistence/migrations/0342_p71_split_pending_inventory.sql",
        "src/infrastructure/persistence/migrations/0343_p71_retarget_pending_inventory.sql",
    )
    with patch.object(native, "seed_native", seed_retarget):
        return native.main()


if __name__ == "__main__":
    raise SystemExit(main())
