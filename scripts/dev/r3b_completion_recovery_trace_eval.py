"""Actual generation with one synthetic post-write quota failure, then the real due recovery."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev import r3b_apportion_trace_eval as apportionment  # noqa: E402
from src.infrastructure.kernel.policy_hook import ANSWER_TOOLS  # noqa: E402
from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer  # noqa: E402


class CompletionQuotaFault:
    """Deny only the first fulfilled worker's remaining business tools; never grant a call."""

    def __init__(self, admin_dsn: str, original: Any) -> None:
        self.admin_dsn, self.original = admin_dsn, original
        self.blocked_run: str | None = None
        self.case_id: str | None = None
        self.denied: list[dict[str, str]] = []

    def _committed_native_result(self, call: Any) -> bool:
        import psycopg

        case_id = call.identity.authority_context.get("manager_case_id")
        if not case_id:
            return False
        with psycopg.connect(self.admin_dsn, connect_timeout=5) as conn:
            row = conn.execute(
                "SELECT EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t "
                "JOIN inventory_supply_apportionments a ON a.tenant_id=t.tenant_id "
                "AND a.store_id=t.store_id AND a.case_id=t.case_id "
                "AND a.created_by_run_id=t.run_id WHERE t.tenant_id=%s AND t.run_id=%s "
                "AND t.case_id=%s AND t.action='record_result' "
                "AND EXISTS(SELECT 1 FROM manager_demands d WHERE d.tenant_id=a.tenant_id "
                "AND d.demand_id=a.demand_id AND coalesce((SELECT sum(received) "
                "FROM manager_demand_allocations x WHERE x.tenant_id=d.tenant_id "
                "AND x.demand_id=d.demand_id),0)>=d.quantity))",
                (call.identity.tenant_id, call.identity.run_id, case_id),
            ).fetchone()
            assert row is not None
            return bool(row[0])

    def admit(self, enforcer: Any, call: Any, **limits: int) -> bool:
        if self.blocked_run is None and call.tool_name == "complete_case":
            if self._committed_native_result(call):
                self.blocked_run = call.identity.run_id
                self.case_id = call.identity.authority_context["manager_case_id"]
        if call.identity.run_id == self.blocked_run and call.tool_name not in ANSWER_TOOLS:
            self.denied.append(
                {
                    "run_id": call.identity.run_id,
                    "tool_name": call.tool_name,
                    "tool_call_id": call.tool_call_id,
                }
            )
            return False
        return bool(self.original(enforcer, call, **limits))


def main() -> int:
    previous = evaluation.run_case
    original_admit = PostgresToolQuotaEnforcer.admit

    def run(**kwargs: Any) -> Any:
        fault = CompletionQuotaFault(kwargs["admin_dsn"], original_admit)

        def admit(enforcer: Any, call: Any, **limits: int) -> bool:
            return fault.admit(enforcer, call, **limits)

        with patch.object(PostgresToolQuotaEnforcer, "admit", admit):
            result = previous(**kwargs)
        result["completion_quota_fault"] = {
            "boundary": "evaluation_only_post_write_quota_denial",
            "blocked_run": fault.blocked_run,
            "case_id": fault.case_id,
            "denied_calls": fault.denied,
            "recovery": "existing_product_scheduler_and_worker",
        }
        return result

    evaluation.RM05_FILES += ("scripts/dev/r3b_completion_recovery_trace_eval.py",)
    with patch.object(evaluation, "run_case", run):
        return apportionment.main()


if __name__ == "__main__":
    raise SystemExit(main())
