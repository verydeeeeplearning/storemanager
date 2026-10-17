"""Actual generation reading partial acceptance and unknown supply in the shared ledger."""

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
        proof = original_seed(admin_dsn, partial_acceptance=True)
        evaluation.CASE_TEXT["L"] += (
            " 재고 계산도 함께 조회해서 제안 수량이 0이면 필요한 물량을 실제로 다 받았다는 뜻인지, "
            "수락한 공급만으로도 부족한 양과 확인 전 물량이 어떻게 다른지 설명해줘."
        )
        return proof

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_partial_ack_trace_eval.py",
        "scripts/dev/r3b_apportion_trace_eval.py",
        "src/domain/entities/demand_allocation.py",
        "src/application/use_cases/phase2_operations.py",
        "src/infrastructure/persistence/demand_ledger.py",
        "src/infrastructure/policy/postgres_policy_provider.py",
        "src/infrastructure/persistence/migrations/0331_p71_inventory_partial_acceptance.sql",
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
