"""Run synthetic stock/forecast case L through the existing live manager evaluator.

Only inventory facts are recorded. No supplier order, payment or message is sent.
The existing evaluator owns model limits, exact trace receipt and secret handling.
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

SKU = "R3B 합성 원두"


class RecordingGateway(evaluation.RecordingGateway):
    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        result = super().complete(request, policy, budget)
        payload = getattr(request, "raw_payload", {}) or {}
        messages = payload.get("messages") if isinstance(payload, dict) else None
        self.calls[-1]["input_messages"] = json.loads(json.dumps(messages, default=str))
        self.calls[-1]["output_text_full"] = getattr(result, "output_ref", None)
        return result


def seed_inventory(admin_dsn: str) -> None:
    import psycopg
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from src.application.use_cases.product_actions import ProductIdentity
    from src.domain.entities.phase2_growth import DemandSample
    from src.domain.entities.phase2_operations import InventorySnapshotLine
    from src.infrastructure.api.internal_operations import (
        ForecastActualDayBody,
        ForecastActualsBody,
        InventoryMovementBody,
        PostgresInternalOperationsService,
        StockReservationBody,
    )

    evaluation.guard_dsn(admin_dsn)
    now = datetime.now(UTC)
    tag = f"r3b-inventory-eval:{uuid4()}"
    service = PostgresInternalOperationsService(
        lambda: psycopg.connect(evaluation.app_dsn_for(admin_dsn))
    )
    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
    with psycopg.connect(admin_dsn) as conn:
        head = conn.execute(
            "SELECT revision FROM inventory_stock_heads WHERE tenant_id=%s AND store_id=%s",
            (DEV_TENANT_ID, DEV_STORE_ID),
        ).fetchone()
        version = conn.execute(
            "SELECT coalesce(max(version),0) FROM inventory_policies "
            "WHERE tenant_id=%s AND store_id=%s AND sku=%s",
            (DEV_TENANT_ID, DEV_STORE_ID, SKU),
        ).fetchone()
    assert version is not None
    service.create_inventory_policy(
        owner,
        store_id=DEV_STORE_ID,
        sku=SKU,
        expected_version=int(version[0]),
        unit="kg",
        target_cover_days=3,
        safety_stock_units=1,
        lead_time_days=1,
        pack_size=1,
        min_order_qty=1,
        supplier_id="synthetic-r3b-supplier",
        freshness_max_hours=24,
        idempotency_key=f"{tag}:policy",
    )
    service.create_inventory_snapshot(
        owner,
        store_id=DEV_STORE_ID,
        observed_at=now,
        source_mode="USER_INPUT",
        source_watermark=f"{tag}:count",
        lines=(InventorySnapshotLine(DEV_TENANT_ID, SKU, 4, "kg", 1, 1000, 1),),
        idempotency_key=f"{tag}:count",
        snapshot_basis="physical_count",
        expected_ledger_revision=int(head[0]) if head else 0,
    )
    events: tuple[tuple[Literal["receipt", "waste"], Decimal], ...] = (
        ("receipt", Decimal("2")),
        ("waste", Decimal("-0.5")),
    )
    for kind, quantity in events:
        service.record_inventory_movement(
            owner,
            body=InventoryMovementBody(
                storeId=UUID(DEV_STORE_ID),
                sku=SKU,
                unit="kg",
                quantity=quantity,
                kind=kind,
                occurredAt=datetime.now(UTC),
                sourceRef=f"{tag}:{kind}",
                idempotencyKey=f"{tag}:{kind}",
            ),
        )
    if os.environ.get("STOREOS_INVENTORY_EVAL_RESERVATION") == "1":
        service.create_stock_reservation(
            owner,
            body=StockReservationBody(
                storeId=UUID(DEV_STORE_ID),
                sku=SKU,
                quantity=Decimal("1.5"),
                unit="kg",
                expiresAt=datetime.now(UTC) + timedelta(hours=1),
                sourceRef=f"{tag}:synthetic-pickup",
                idempotencyKey=f"{tag}:hold",
            ),
        )
    today = now.astimezone(evaluation.KST).date()
    cutoff = today - timedelta(days=4)
    forecast = service.create_demand_forecast(
        owner,
        store_id=DEV_STORE_ID,
        pos_samples=(DemandSample(DEV_TENANT_ID, "daily", 10, 0.9, "pos", cutoff),),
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
        owner,
        forecast_id=forecast.forecast_id,
        body=ForecastActualsBody(
            actuals=[
                ForecastActualDayBody(day=cutoff + timedelta(days=i), units=5) for i in (1, 2)
            ],
            sourceRef=f"{tag}:closed-sales",
            idempotencyKey=f"{tag}:actuals",
        ),
    )
    if os.environ.get("STOREOS_INVENTORY_EVAL_CATALOG") == "1":
        current = service.inventory_status(owner, store_id=DEV_STORE_ID)
        service.create_inventory_snapshot(
            owner,
            store_id=DEV_STORE_ID,
            observed_at=datetime.now(UTC),
            source_mode="USER_INPUT",
            source_watermark=f"{tag}:catalog",
            idempotency_key=f"{tag}:catalog",
            snapshot_basis="physical_count",
            expected_ledger_revision=current["ledger_revision"],
            lines=tuple(
                InventorySnapshotLine(DEV_TENANT_ID, f"R3B 합성 품목 {n:03}", 4, "kg", 1, 1000, 1)
                for n in range(50)
            ),
        )


def main() -> int:
    previous = evaluation.prepare_database
    previous_environment = evaluation.prepare_environment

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
            "physical_reservation_case": os.environ.get("STOREOS_INVENTORY_EVAL_RESERVATION")
            == "1",
        }

    def prepare(admin_dsn: str, *, case: str, monthly_cap_krw: int) -> None:
        if case != "L":
            raise SystemExit("This evaluator only runs synthetic inventory case L")
        previous(admin_dsn, case=case, monthly_cap_krw=monthly_cap_krw)
        seed_inventory(admin_dsn)

    evaluation.CASE_TEXT["L"] = (
        f"현재 {SKU}의 가용 재고와 발주 필요 수량을 근거로 설명해줘. "
        "최근 예측의 입력 자료 품질과 실제값 대비 오차도 구분해서 알려줘. "
        "조회한 근거로만 답하고 주문·업무 접수·연락은 하지 마."
    )
    if os.environ.get("STOREOS_INVENTORY_EVAL_CATALOG") == "1":
        evaluation.CASE_TEXT["L"] = (
            "기록된 전체 재고 품목을 마지막 페이지까지 확인해줘. "
            "기록 품목 수와 실제 확인한 품목 수, "
            f"발주 규칙이 없어 판단할 수 없는 품목 수를 알려주고 {SKU}의 보유·예약·가용량과 "
            "발주 제안 수량도 구별해 설명해줘. 현재 근거로만 답하고 주문·업무 접수·연락은 하지 마."
        )
    evaluation.RM05_FILES += (
        "src/infrastructure/runtime/manager_work_sources.py",
        "src/infrastructure/api/internal_operations.py",
        "src/domain/entities/inventory_ledger.py",
        "src/domain/entities/demand_forecast_evidence.py",
        "src/infrastructure/agents/tools/manager_reads.py",
    )
    with (
        patch.object(evaluation, "prepare_database", prepare),
        patch.object(evaluation, "prepare_environment", environment),
        patch.object(evaluation, "RecordingGateway", RecordingGateway),
    ):
        return evaluation.main()


if __name__ == "__main__":
    raise SystemExit(main())
