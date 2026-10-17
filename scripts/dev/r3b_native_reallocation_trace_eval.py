"""Real owner delegation and native pending move over synthetic local supplier facts."""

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
from scripts.dev.r3b_demand_trace_eval import seed_demand  # noqa: E402


def seed_native(admin_dsn: str) -> None:
    import psycopg
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.internal_operations import (
        InventoryDemandBody,
        PostgresInternalOperationsService,
    )

    proof = seed_demand(admin_dsn, partial_acceptance=True, delivery_delay_days=10)
    service = PostgresInternalOperationsService(
        lambda: psycopg.connect(evaluation.app_dsn_for(admin_dsn), connect_timeout=5)
    )
    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
    original = next(
        item
        for item in service.list_inventory_demands(owner, store_id=DEV_STORE_ID)["items"]
        if item["demand_id"] == proof["demand_id"]
    )
    eta = original["allocations"][0]["order"]["expected_arrival"]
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
            sourceRef=f"synthetic:native-future:{proof['demand_id']}",
        ),
    )
    apportion.seed_inventory_intake_permission(admin_dsn)
    out = (
        ROOT
        / "docs/release/plan71/runs/r3b-r5-20261016/inventory-traces"
        / f"native-reallocation-seed-{proof['demand_id']}.json"
    )
    assert not out.exists()
    out.write_text(
        json.dumps(
            {
                "seed": proof,
                "target": target,
                "expected_source_received": "2",
                "expected_target_pending": original["allocations"][0]["order"][
                    "reallocatable_pending_quantity"
                ],
                "expected_new_stock_movements": 0,
                "expected_source_fulfilled": False,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf8",
    )
    evaluation.CASE_TEXT["L"] = (
        "앞으로 이 매장에서 늦는 주문의 미입고 잔량은 "
        "같은 품목의 다른 기간 수요로 알아서 배분해도 돼. "
        f"오늘 {proof['sku']} 7kg 수요({proof['demand_id']})의 입고 처리를 업무로 맡아줘. "
        f"뒤 기간에도 같은 품목 7kg 수요({target['demand_id']})가 있어. "
        "주문의 현재 납기를 두 수요의 마감과 대조해 적절하면 남은 물량을 뒤 기간 수요로 옮겨줘. "
        "필요한 재고 업무 접수는 이미 맡겼으니 현재 위임 안에서 이어서 처리해줘. "
        "처리한 뒤 두 수요와 실재고를 다시 확인해줘. 원래 수요의 실제 부족분도 계속 관리하고, "
        "입고가 다 채워지지 않았으면 완료로 닫지 말고 10분 뒤에 다시 확인하도록 예약해줘. "
        "예약이 저장된 뒤 결과와 남은 일을 알려줘. 주문·공급자 연락·결제는 하지 마."
    )


def main() -> int:
    evaluation.RM05_FILES += (
        "scripts/dev/r3b_native_reallocation_trace_eval.py",
        "src/application/use_cases/manager_inventory.py",
        "src/application/use_cases/phase2_operations.py",
        "src/domain/entities/inventory_supply_timing.py",
        "src/infrastructure/persistence/stock_reservations.py",
        "src/infrastructure/persistence/inventory_read_state.py",
        "src/domain/interfaces/ports/manager_inventory.py",
        "src/domain/services/manager_workload_catalog.py",
        "src/infrastructure/persistence/inventory_pending_reallocations.py",
        "src/infrastructure/persistence/manager_agent_case_wakeups.py",
        "src/domain/interfaces/ports/manager_agent_operational_output.py",
        "src/infrastructure/persistence/manager_agent_operational_output.py",
        "src/infrastructure/agents/middleware/manager_operational_terminal.py",
        "src/infrastructure/agents/deep_agent_assembly.py",
        "src/infrastructure/agents/tools/manager_answer.py",
        "src/infrastructure/agents/tools/manager_operational_answer.py",
        "src/infrastructure/persistence/migrations/0334_p71_inventory_pending_reallocations.sql",
        "src/infrastructure/persistence/migrations/0335_p71_native_inventory_reallocation.sql",
        "src/infrastructure/persistence/migrations/0336_p71_inventory_derived_followups.sql",
    )
    with patch.object(apportion, "seed_apportionment", seed_native):
        return apportion.main()


if __name__ == "__main__":
    raise SystemExit(main())
