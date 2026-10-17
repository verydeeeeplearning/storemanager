"""Actual manager splits a single synthetic pending source across two later needs."""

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


def seed_split(admin_dsn: str) -> None:
    import psycopg
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.internal_operations import (
        InventoryDemandBody,
        PostgresInternalOperationsService,
    )

    proof = native.seed_demand(admin_dsn, partial_acceptance=True, delivery_delay_days=10)
    service = PostgresInternalOperationsService(
        lambda: psycopg.connect(evaluation.app_dsn_for(admin_dsn), connect_timeout=5)
    )
    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
    original = service.list_inventory_demands(owner, store_id=DEV_STORE_ID, sku=proof["sku"])[
        "items"
    ][0]
    eta = original["allocations"][0]["order"]["expected_arrival"]
    assert eta is not None
    targets = []
    for index, quantity in enumerate((3, 2)):
        targets.append(
            service.create_inventory_demand(
                owner,
                body=InventoryDemandBody(
                    storeId=UUID(DEV_STORE_ID),
                    sku=proof["sku"],
                    unit="kg",
                    quantity=Decimal(quantity),
                    neededFrom=eta + timedelta(days=index, hours=-1),
                    neededUntil=eta + timedelta(days=index, hours=6),
                    sourceRef=f"synthetic:split-future:{proof['demand_id']}:{index}",
                ),
            )
        )
    apportion.seed_inventory_intake_permission(admin_dsn)
    destination = (
        ROOT
        / "docs/release/plan71/runs/r3b-r5-20261016/inventory-traces"
        / (f"split-reallocation-seed-{proof['demand_id']}.json")
    )
    assert not destination.exists()
    destination.write_text(
        json.dumps(
            {
                "seed": proof,
                "targets": targets,
                "expected_source_received": "2",
                "expected_target_pending": ["3", "2"],
                "expected_total_confirmed_pending": "1",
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
        "앞으로 이 매장에서 늦는 주문의 미입고 잔량은 같은 품목의 다른 기간 수요로 "
        "알아서 나눠 배분해도 돼. "
        f"오늘 {proof['sku']} 7kg 수요({proof['demand_id']})의 입고 처리를 업무로 맡아줘. "
        f"뒤 기간 같은 품목의 첫 수요({targets[0]['demand_id']})는 3kg이고 "
        f"그 다음 수요({targets[1]['demand_id']})는 2kg이야. "
        "현재 주문의 잔량과 납기를 세 수요의 마감과 대조해서 가능하면 각각 필요한 양을 "
        "나눠 배분해줘. 필요한 재고 업무 접수는 이미 맡겼으니 현재 위임 안에서 처리해줘. "
        "처리한 뒤 세 수요와 실재고를 다시 확인해줘. 원래 수요의 실제 부족분도 계속 관리하고 "
        "입고가 다 채워지지 않았으면 완료로 닫지 말고 10분 뒤에 다시 확인하도록 예약해줘. "
        "예약이 저장된 뒤 결과와 남은 일을 알려줘. 주문·공급자 연락·결제는 하지 마."
    )


def main() -> int:
    evaluation.RM05_FILES += (
        "scripts/dev/r3b_split_reallocation_trace_eval.py",
        "scripts/dev/r3b_demand_trace_eval.py",
        "src/domain/entities/manager_inventory.py",
        "src/domain/interfaces/ports/__init__.py",
        "src/infrastructure/agents/subagent_authority.py",
        "src/infrastructure/agents/tools/manager_plan.py",
        "src/infrastructure/api/feature_flags.py",
        "src/infrastructure/persistence/manager_inventory.py",
        "src/infrastructure/persistence/inventory_demand_projection.py",
        "src/infrastructure/persistence/inventory_demands.py",
        "src/infrastructure/persistence/migrations/0342_p71_split_pending_inventory.sql",
    )
    with patch.object(native, "seed_native", seed_split):
        return native.main()


if __name__ == "__main__":
    raise SystemExit(main())
