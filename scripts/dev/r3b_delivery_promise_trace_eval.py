"""Read a new unknown-delivery fact without reviving the original order's old date."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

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
            InventoryDeliveryPromiseBody,
            PostgresInternalOperationsService,
        )

        proof = original_seed(admin_dsn, partial_acceptance=True, delivery_delay_days=10)
        service = PostgresInternalOperationsService(
            lambda: psycopg.connect(evaluation.app_dsn_for(admin_dsn))
        )
        result = service.record_inventory_delivery_promise(
            ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID),
            allocation_id=proof["allocation_id"],
            body=InventoryDeliveryPromiseBody(
                expectedArrival=None,
                occurredAt=datetime.now(UTC),
                sourceRef=f"synthetic:delivery-unknown:{proof['demand_id']}",
                idempotencyKey=f"synthetic:delivery-unknown:{proof['demand_id']}",
            ),
        )
        destination = ROOT / "docs/release/plan71/runs/r3b-r5-20261016/inventory-traces"
        path = destination / f"delivery-promise-seed-{proof['demand_id']}.json"
        assert not path.exists()
        path.write_text(
            json.dumps(
                {"seed": proof, "promise": result["item"]},
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        evaluation.CASE_TEXT["L"] += (
            " 방금 공급자가 입고일은 다시 확인해야 한다고 해서 가장 최근 납기 확인에 "
            "예정일 미확인을 기록했어. 그래도 예전 주문 기록의 예정일을 현재 확정 일정으로 "
            "써도 될까? 최신 납기와 옛 주문 기록, 수량 수락과 예정일 미확인 물량을 나눠 "
            "설명하고 이번 계산 기간의 부족분과 제안 0의 의미도 알려줘."
        )
        return proof

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_delivery_promise_trace_eval.py",
        "scripts/dev/r3b_apportion_trace_eval.py",
        "src/domain/entities/inventory_supply_timing.py",
        "src/application/use_cases/phase2_operations.py",
        "src/infrastructure/persistence/inventory_read_state.py",
        "src/infrastructure/persistence/inventory_delivery_promises.py",
        "src/infrastructure/persistence/migrations/0333_p71_inventory_delivery_promises.sql",
        "src/infrastructure/agents/skills/manager/inventory-fulfillment/SKILL.md",
    )
    with (
        patch.object(demand, "seed_demand", seed),
        patch.object(demand, "RecordingGateway", CappedRecordingGateway),
    ):
        return demand.main()


if __name__ == "__main__":
    raise SystemExit(main())
