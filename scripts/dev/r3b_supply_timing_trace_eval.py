"""Actual generation comparing a held supplier order with a different delivery period."""

from __future__ import annotations

import sys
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
        proof = original_seed(admin_dsn, partial_acceptance=True, delivery_delay_days=10)
        evaluation.CASE_TEXT["L"] += (
            " 재고 계산 기간과 실제 주문 기록의 입고 예정일도 대조해줘. "
            "제안 수량이 0이면 이번 기간에 쓸 물량을 모두 확보했다는 뜻일까? "
            "수량 수락·기간 내 예정·실제 도착을 구분해줘. "
            "늦는 물량을 취소한 것으로 지우거나 새 주문하지 말고 조회한 사실만 설명해줘."
        )
        return proof

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_supply_timing_trace_eval.py",
        "scripts/dev/r3b_apportion_trace_eval.py",
        "src/domain/entities/inventory_supply_timing.py",
        "src/infrastructure/persistence/inventory_read_state.py",
        "src/application/use_cases/phase2_operations.py",
        "src/infrastructure/persistence/migrations/0332_p71_inventory_inbound_certainty.sql",
        "src/infrastructure/agents/skills/manager/inventory-fulfillment/SKILL.md",
    )
    with (
        patch.object(demand, "seed_demand", seed),
        patch.object(demand, "RecordingGateway", CappedRecordingGateway),
    ):
        return demand.main()


if __name__ == "__main__":
    raise SystemExit(main())
