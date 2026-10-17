"""Read two demand periods after an owner API reassigns their one synthetic order."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev import r3b_demand_trace_eval as demand  # noqa: E402
from scripts.dev.r3b_apportion_trace_eval import CappedRecordingGateway  # noqa: E402


def main() -> int:
    original_seed = demand.seed_demand

    def seed(admin_dsn: str):
        import psycopg
        from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
        from src.application.use_cases.product_actions import ProductIdentity
        from src.infrastructure.api.internal_operations import (
            InventoryDemandBody,
            InventoryPendingReallocationBody,
            PostgresInternalOperationsService,
        )

        proof = original_seed(admin_dsn, partial_acceptance=True, delivery_delay_days=10)
        service = PostgresInternalOperationsService(
            lambda: psycopg.connect(evaluation.app_dsn_for(admin_dsn))
        )
        owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
        source = next(
            item
            for item in service.list_inventory_demands(owner, store_id=DEV_STORE_ID)["items"]
            if item["demand_id"] == proof["demand_id"]
        )
        eta = source["allocations"][0]["order"]["expected_arrival"]
        assert eta is not None
        target = service.create_inventory_demand(
            owner,
            body=InventoryDemandBody(
                storeId=UUID(DEV_STORE_ID),
                sku=proof["sku"],
                unit="kg",
                quantity=Decimal(7),
                neededFrom=eta - timedelta(hours=1),
                neededUntil=eta + timedelta(hours=6),
                sourceRef=f"synthetic:future-demand:{proof['demand_id']}",
            ),
        )
        saved = service.reallocate_inventory_pending(
            owner,
            allocation_id=proof["allocation_id"],
            body=InventoryPendingReallocationBody(
                targetDemandId=target["demand_id"],
                expectedPendingQuantity=Decimal(5),
                unit="kg",
                sourceRef=f"synthetic:future-assignment:{proof['demand_id']}",
                idempotencyKey=f"synthetic:future-assignment:{proof['demand_id']}",
            ),
        )
        receipt = service.record_order_arrival(
            owner,
            proposal_id=proof["proposal_id"],
            proposal_version=1,
            arrived_at=datetime.now(UTC),
            event_type="partial",
            received_lines=({"sku": proof["sku"], "unit": "kg", "quantity": Decimal(2)},),
            evidence_ref=f"synthetic:reallocated-delivery:{proof['demand_id']}",
            idempotency_key=f"synthetic:reallocated-delivery:{proof['demand_id']}",
        )
        after = service.list_inventory_demands(owner, store_id=DEV_STORE_ID)
        path = (
            ROOT
            / "docs/release/plan71/runs/r3b-r5-20261016/inventory-traces"
            / f"reallocation-seed-{proof['demand_id']}.json"
        )
        assert not path.exists()
        path.write_text(
            json.dumps(
                {
                    "seed": proof,
                    "target": target,
                    "reallocation": saved,
                    "later_receipt": receipt,
                    "demands_after_receipt": [
                        item
                        for item in after["items"]
                        if item["demand_id"] in {proof["demand_id"], target["demand_id"]}
                    ],
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        evaluation.CASE_TEXT["L"] = (
            f"{proof['sku']}의 원래 수요({proof['demand_id']}, 7kg)와 "
            f"뒤 기간 수요({target['demand_id']}, 7kg)를 함께 확인해줘. "
            "첫 입고 2kg 뒤 미입고 잔량 5kg은 내가 뒤 기간 수요로 전부 옮겨 기록했어. "
            "그 뒤 2kg이 더 입고됐어. "
            "각 수요의 실제 입고·수락 미입고·확인 전 물량과 추가로 연결할 수량을 구별해줘. "
            "같은 5kg이 두 수요에 중복으로 잡히거나 실재고가 늘어난 것은 아닐까? "
            "물리 재고와 뒤 기간용 예약, 지금 다른 업무에 쓸 수 있는 양도 나눠줘. "
            "매장 발주 후보의 계산에서도 뒤 기간 미입고를 현재 기간과 구별하는지 알려줘. "
            "원래 수요의 실제 부족분과 뒤 기간의 남은 수요를 혼동하지 말고, "
            "수기 주문·납기 기록과 공급자 시스템 수신증도 구별해줘. "
            "지금은 조회와 설명만 하고 주문·연락·업무 접수·추가 배분은 하지 마."
        )
        return proof

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_pending_reallocation_trace_eval.py",
        "scripts/dev/r3b_apportion_trace_eval.py",
        "src/application/use_cases/phase2_operations.py",
        "src/domain/entities/inventory_supply_timing.py",
        "src/infrastructure/persistence/stock_reservations.py",
        "src/infrastructure/persistence/inventory_pending_reallocations.py",
        "src/infrastructure/persistence/inventory_supply_apportionments.py",
        "src/infrastructure/persistence/inventory_read_state.py",
        "src/infrastructure/persistence/migrations/0334_p71_inventory_pending_reallocations.sql",
        "src/infrastructure/agents/skills/manager/inventory-fulfillment/SKILL.md",
    )
    with (
        patch.object(demand, "seed_demand", seed),
        patch.object(demand, "RecordingGateway", CappedRecordingGateway),
    ):
        return demand.main()


if __name__ == "__main__":
    raise SystemExit(main())
