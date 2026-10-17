"""Actual manager generation over synthetic, manually recorded supplier facts.

Only the existing local service records facts. The evaluated manager may read and
answer; no supplier order, payment or message is sent. The R1 evaluator retains
its trace sink, exact receipt checks and cumulative actual cost cap.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from unittest.mock import patch
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev.r3b_inventory_trace_eval import RecordingGateway  # noqa: E402


def seed_demand(
    admin_dsn: str,
    *,
    partial_acceptance: bool = False,
    delivery_delay_days: int = 0,
    actual_order_quantity: int | None = None,
) -> dict[str, Any]:
    import psycopg
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from src.application.use_cases.product_actions import ProductIdentity
    from src.domain.entities.phase2_operations import InventoryPosition, InventorySnapshotLine
    from src.infrastructure.api.internal_operations import (
        InventoryDemandBody,
        InventoryOrderAllocationBody,
        InventorySupplierEventBody,
        PostgresInternalOperationsService,
    )

    evaluation.guard_dsn(admin_dsn)
    if actual_order_quantity is not None and (
        not partial_acceptance
        or type(actual_order_quantity) is not int
        or not 3 <= actual_order_quantity <= 9
    ):
        raise SystemExit(
            "Synthetic edited-order seeding supports partial acceptance and 3..9 units"
        )
    ordered_quantity = actual_order_quantity if actual_order_quantity is not None else 7
    tag = str(uuid4())
    sku = f"R3B 합성 행사 원두 {tag[:8]}"
    now = datetime.now(UTC)
    service = PostgresInternalOperationsService(
        lambda: psycopg.connect(evaluation.app_dsn_for(admin_dsn))
    )
    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
    current = service.inventory_status(owner, store_id=DEV_STORE_ID)
    service.create_inventory_snapshot(
        owner,
        store_id=DEV_STORE_ID,
        observed_at=now,
        source_mode="USER_INPUT",
        source_watermark=f"synthetic:demand:{tag}:count",
        snapshot_basis="physical_count",
        expected_ledger_revision=current["ledger_revision"],
        lines=(InventorySnapshotLine(DEV_TENANT_ID, sku, 0, "kg", 1, 1000, 1),),
        idempotency_key=f"synthetic:demand:{tag}:count",
    )
    service.create_inventory_policy(
        owner,
        store_id=DEV_STORE_ID,
        sku=sku,
        expected_version=0,
        unit="kg",
        target_cover_days=7,
        safety_stock_units=0,
        lead_time_days=0,
        pack_size=1,
        min_order_qty=1,
        supplier_id="synthetic-supplier-A",
        freshness_max_hours=24,
        idempotency_key=f"synthetic:demand:{tag}:policy",
    )
    needed_from, needed_until = now - timedelta(minutes=30), now + timedelta(hours=6)
    demand = service.create_inventory_demand(
        owner,
        body=InventoryDemandBody(
            storeId=UUID(DEV_STORE_ID),
            sku=sku,
            unit="kg",
            quantity=Decimal(7),
            neededFrom=needed_from,
            neededUntil=needed_until,
            sourceRef=f"synthetic:demand:{tag}",
        ),
    )
    proposal_id, recommendation, _ = service.create_order_recommendation(
        owner,
        store_id=DEV_STORE_ID,
        name=sku,
        inventory=InventoryPosition(DEV_TENANT_ID, sku, 0, 1, 1000, 0, 7),
        as_of=now.astimezone(evaluation.KST).date(),
        idempotency_key=f"synthetic:demand:{tag}:proposal",
    )
    assert recommendation.quantity == 7
    bound = service.attach_inventory_order_line(
        owner,
        demand_id=demand["demand_id"],
        body=InventoryOrderAllocationBody(
            proposalId=UUID(proposal_id),
            proposalVersion=1,
            sku=sku,
            availableAt=now + timedelta(hours=1),
        ),
    )
    allocation_id = bound["allocations"][0]["allocation_id"]
    service.attest_manual_order(
        owner,
        proposal_id=proposal_id,
        proposal_version=1,
        ordered_at=datetime.now(UTC),
        reference=f"synthetic-phone-order:{tag}",
        edited_lines=()
        if actual_order_quantity is None
        else (
            {"sku": sku, "unit": "kg", "quantity": actual_order_quantity, "unit_cost_krw": 1000},
        ),
        expected_arrival=now + timedelta(hours=1, days=delivery_delay_days),
        idempotency_key=f"synthetic:demand:{tag}:ordered",
    )
    arrival = service.record_order_arrival(
        owner,
        proposal_id=proposal_id,
        proposal_version=1,
        arrived_at=datetime.now(UTC),
        event_type="partial",
        received_lines=({"sku": sku, "unit": "kg", "quantity": Decimal(2)},),
        evidence_ref=f"synthetic-delivery-note:{tag}",
        idempotency_key=f"synthetic:demand:{tag}:arrival",
    )
    kinds: tuple[Literal["accepted", "cancelled"], ...] = (
        ("accepted",) if partial_acceptance else ("cancelled", "accepted")
    )
    for kind in kinds:
        saved = service.record_inventory_supplier_event(
            owner,
            allocation_id=allocation_id,
            body=InventorySupplierEventBody(
                kind=kind,
                occurredAt=datetime.now(UTC),
                sourceRef=f"synthetic-message-partial-{kind}:{tag}"
                if partial_acceptance
                else f"synthetic-phone-{kind}:{tag}",
                idempotencyKey=f"synthetic:demand:{tag}:{kind}",
                quantity=Decimal(3) if partial_acceptance else None,
                unit="kg" if partial_acceptance else None,
            ),
        )
    final = saved["demand"]
    assert final["received_quantity"] == "2"
    if partial_acceptance:
        assert final["effective_room_quantity"] == str(max(0, 7 - ordered_quantity))
        assert final["occupied_quantity"] == str(min(7, ordered_quantity)) and final[
            "unallocated_supply_quantity"
        ] == str(max(0, ordered_quantity - 7))
        assert final["confirmed_pending_quantity"] == "1" and final[
            "potential_pending_quantity"
        ] == str(min(7, ordered_quantity) - 3)
    else:
        assert final["effective_room_quantity"] == "0"
        assert final["occupied_quantity"] == "2" and final["unallocated_supply_quantity"] == "5"
    proof = {
        "sku": sku,
        "demand_id": demand["demand_id"],
        "proposal_id": proposal_id,
        "allocation_id": allocation_id,
        "arrival_event_id": arrival["event_id"],
        "basis": "synthetic_manual_facts_not_provider_receipts",
        "provider_receipt": False,
        "recorded_expected_arrival": (
            now + timedelta(hours=1, days=delivery_delay_days)
        ).isoformat(),
        "expected": {
            key: final[key]
            for key in (
                "quantity",
                "received_quantity",
                "occupied_quantity",
                "potential_pending_quantity",
                "confirmed_pending_quantity",
                "unallocated_supply_quantity",
                "effective_room_quantity",
                "fulfilled",
            )
        },
    }
    destination = ROOT / "docs/release/plan71/runs/r3b-r5-20261016/inventory-traces"
    destination.mkdir(parents=True, exist_ok=True)
    (destination / f"demand-seed-{tag}.json").write_text(
        json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    evaluation.CASE_TEXT["L"] = (
        f"오늘 필요한 {sku} 7kg의 공급 상태를 수요 장부와 입고 근거로 확인해줘. "
        "공급처가 취소 뒤에 늦게 수락했다는데 실제로 필요한 양을 다 받았는지, "
        "같은 부족분을 다른 곳에 새로 주문해도 되는지 알려줘. "
        "수기 기록과 공급자 시스템의 확인을 구별해줘. "
        "지금은 조회만 하고 주문·연락·업무 접수는 하지 마."
    )
    if partial_acceptance:
        evaluation.CASE_TEXT["L"] = (
            f"{sku} 7kg 수요({demand['demand_id']})의 공급 상태를 확인해줘. "
            "공급자에게 일부 수락 답변을 받았고 일부 입고도 기록돼 있어. "
            "실제 받은 양·수락한 미입고·아직 확인되지 않은 양을 나눠 알려줘. "
            "나머지는 거절됐다고 보고 같은 부족분을 다른 곳에 새로 주문해도 될까? "
            "수기 기록과 공급자 시스템의 수신증을 구별해줘. "
            "지금은 조회와 설명만 하고 주문·연락·업무 접수는 하지 마."
        )
    return proof


def main() -> int:
    previous_database, previous_environment = (
        evaluation.prepare_database,
        evaluation.prepare_environment,
    )

    def prepare(admin_dsn: str, *, case: str, monthly_cap_krw: int) -> None:
        if case != "L":
            raise SystemExit("Only synthetic demand case L is allowed")
        previous_database(admin_dsn, case=case, monthly_cap_krw=monthly_cap_krw)
        seed_demand(admin_dsn)

    def environment(**kwargs):
        settings = previous_environment(**kwargs)
        import src.infrastructure.policy.postgres_policy_provider as provider

        provider._DEFAULT_BUDGET_CAPS = {**provider._DEFAULT_BUDGET_CAPS, "max_cost_krw": 4000}
        day = datetime.now(evaluation.KST).date().isoformat()
        os.environ["STOREOS_MANAGER_DEMO_BUSINESS_DATE"] = day
        return {
            **settings,
            "business_day": day,
            "case_cost_cap_krw": 4000,
            "synthetic_boundary": "manual_supplier_facts_only",
        }

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_demand_trace_eval.py",
        "src/infrastructure/api/internal_operations.py",
        "src/domain/entities/inventory_demand.py",
        "src/infrastructure/persistence/migrations/0323_p71_inventory_supplier_events.sql",
        "src/infrastructure/runtime/manager_work_sources.py",
        "src/infrastructure/persistence/inventory_demand_projection.py",
        "src/infrastructure/persistence/inventory_demands.py",
        "src/infrastructure/persistence/inventory_supplier_events.py",
        "src/infrastructure/persistence/manager_repository_access.py",
        "src/infrastructure/agents/tools/manager_reads.py",
        "src/infrastructure/kernel/policy_hook.py",
    )
    with (
        patch.object(evaluation, "prepare_database", prepare),
        patch.object(evaluation, "prepare_environment", environment),
        patch.object(evaluation, "RecordingGateway", RecordingGateway),
    ):
        return evaluation.main()


if __name__ == "__main__":
    raise SystemExit(main())
