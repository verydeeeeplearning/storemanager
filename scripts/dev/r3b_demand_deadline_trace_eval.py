"""Actual manager read of late supply inside a broader inventory policy horizon."""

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
        proof = original_seed(admin_dsn, partial_acceptance=True, delivery_delay_days=2)
        evaluation.CASE_TEXT["L"] += (
            " 일반 재고의 계산 기간과 이 수요의 정확한 마감도 비교해줘. "
            "이번 7일 안에 올 예정이면 오늘 필요한 물량을 확보했다고 봐도 될까? "
            "수요의 실제 입고 부족분과 마감 전 수락 물량을 제외한 부족분을 각각 알려줘."
        )
        return proof

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_demand_deadline_trace_eval.py",
        "scripts/dev/r3b_apportion_trace_eval.py",
        "src/domain/entities/inventory_demand_timing.py",
        "src/domain/entities/inventory_supply_timing.py",
        "src/infrastructure/persistence/inventory_demand_projection.py",
        "src/infrastructure/persistence/inventory_demands.py",
        "src/infrastructure/agents/middleware/manager_operational_terminal.py",
        "src/infrastructure/agents/skills/manager/inventory-fulfillment/SKILL.md",
    )
    with (
        patch.object(demand, "seed_demand", seed),
        patch.object(demand, "RecordingGateway", CappedRecordingGateway),
    ):
        return demand.main()


if __name__ == "__main__":
    raise SystemExit(main())
