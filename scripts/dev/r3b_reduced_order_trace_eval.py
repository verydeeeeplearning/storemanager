"""Real delegation and pending move after a smaller synthetic manual order."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev import r3b_native_reallocation_trace_eval as native  # noqa: E402


def main() -> int:
    original_seed = native.seed_demand

    def seed(admin_dsn: str, **kwargs):
        return original_seed(admin_dsn, **kwargs, actual_order_quantity=5)

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_reduced_order_trace_eval.py",
        "scripts/dev/r3b_demand_trace_eval.py",
        "src/domain/entities/inventory_demand_timing.py",
        "src/infrastructure/persistence/inventory_demand_projection.py",
        "src/infrastructure/persistence/inventory_demands.py",
        "src/infrastructure/persistence/migrations/0337_p71_reduced_order_pending_reallocation.sql",
    )
    with patch.object(native, "seed_demand", seed):
        return native.main()


if __name__ == "__main__":
    raise SystemExit(main())
