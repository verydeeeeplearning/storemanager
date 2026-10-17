"""Actual internal assignment includes a current physical stock hold; no provider effect."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev import r3b_apportion_trace_eval as apportion  # noqa: E402


def main() -> int:
    evaluation.RM05_FILES += (
        "scripts/dev/r3b_apportion_stock_trace_eval.py",
        "scripts/dev/r3b_demand_trace_eval.py",
        "src/domain/entities/inventory_demand_timing.py",
        "src/domain/entities/inventory_supply_timing.py",
        "src/infrastructure/api/internal_operations.py",
        "src/infrastructure/persistence/stock_reservations.py",
        "src/infrastructure/persistence/inventory_read_state.py",
        "src/infrastructure/agents/middleware/manager_operational_terminal.py",
        "src/infrastructure/agents/tick_driver.py",
        "src/infrastructure/agents/manager_operational_runner.py",
        "src/infrastructure/agents/deep_agent_assembly.py",
        "src/infrastructure/agents/tools/manager_answer.py",
        "src/infrastructure/agents/tools/manager_operational_answer.py",
        "src/domain/interfaces/ports/manager_agent_operational_output.py",
        "src/infrastructure/persistence/manager_agent_operational_output.py",
        "src/infrastructure/persistence/manager_agent_case_wakeups.py",
        "src/infrastructure/persistence/migrations/0337_p71_reduced_order_pending_reallocation.sql",
        "src/infrastructure/persistence/migrations/0338_p71_apportioned_physical_stock.sql",
        "src/infrastructure/persistence/migrations/0339_p71_inventory_demand_supply_read.sql",
    )
    return apportion.main()


if __name__ == "__main__":
    raise SystemExit(main())
