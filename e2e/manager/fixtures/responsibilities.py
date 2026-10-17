"""Read-only oracle for a native repeating responsibility, exclusively in the plan70 E2E database.

PLAN_70 7.1~7.3, 7.6, 7.7. The responsibility itself is never created here: the owner accepts it
through the product path (conversation -> reviewed draft -> accept), the acceptance transaction
adopts the parent, and the tick opens rounds. This file only reads what that path produced.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from psycopg.rows import dict_row  # noqa: E402
from scripts.dev.manager_plan70_demo import guard_plan70_dsn  # noqa: E402
from scripts.dev.run_local_dev_api import DEV_TENANT_ID  # noqa: E402
from scripts.e2e.manager_test_profile import connect  # noqa: E402


def probe(conn: Any, origin_case_id: str, tenant: str = DEV_TENANT_ID) -> dict[str, Any]:
    """Parent, promises, rounds, round runs and receipts of one accepted responsibility."""
    parent = conn.execute(
        "SELECT responsibility_id,state,version,stop_epoch,recurrence_seconds,feature_id,"
        "starts_at,ends_at,stopped_at FROM agent_manager_native_responsibilities "
        "WHERE tenant_id=%s AND origin_case_id=%s",
        (tenant, origin_case_id),
    ).fetchone()
    if parent is None:
        return {"adopted": False}
    responsibility = parent["responsibility_id"]
    promises = conn.execute(
        "SELECT status,due_at,reason_code FROM agent_wakeup_commitments "
        "WHERE tenant_id=%s AND subject_kind='responsibility' AND subject_id=%s "
        "AND purpose='responsibility_round' ORDER BY created_at,commitment_id",
        (tenant, str(responsibility)),
    ).fetchall()
    rounds = conn.execute(
        "SELECT r.round_id,r.ordinal,r.business_date,r.slot_at,r.child_case_id,"
        "c.lifecycle AS child_lifecycle FROM agent_manager_native_rounds r "
        "JOIN manager_cases c ON c.tenant_id=r.tenant_id AND c.case_id=r.child_case_id "
        "WHERE r.tenant_id=%s AND r.responsibility_id=%s ORDER BY r.ordinal",
        (tenant, responsibility),
    ).fetchall()
    children = [row["child_case_id"] for row in rounds]
    runs = conn.execute(
        "SELECT b.case_id,w.kind,g.status FROM agent_manager_case_run_bindings b "
        "JOIN graph_runs g ON g.tenant_id=b.tenant_id AND g.run_id=b.run_id "
        "JOIN agent_manager_wakeups w ON w.tenant_id=b.tenant_id AND w.run_id=b.run_id "
        "WHERE b.tenant_id=%s AND b.case_id=ANY(%s::uuid[]) ORDER BY g.created_at,g.run_id",
        (tenant, children),
    ).fetchall()
    receipts = conn.execute(
        "SELECT case_id,action,terminal FROM agent_manager_case_tool_receipts "
        "WHERE tenant_id=%s AND case_id=ANY(%s::uuid[]) ORDER BY created_at,receipt_id",
        (tenant, children),
    ).fetchall()
    origin = conn.execute(
        "SELECT lifecycle,version FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
        (tenant, origin_case_id),
    ).fetchone()
    return {
        "adopted": True,
        "parent": parent,
        "promises": promises,
        "active_promises": sum(1 for row in promises if row["status"] == "active"),
        "rounds": rounds,
        "round_runs": runs,
        "round_receipts": receipts,
        "origin_case": origin,
    }


def main(argv: list[str] | None = None) -> None:
    command, dsn, *rest = argv if argv is not None else sys.argv[1:]
    guard_plan70_dsn(dsn)
    if command != "probe":
        raise SystemExit("Unknown responsibility fixture command")
    case_id = str(UUID(rest[0]))
    with connect(dsn, row_factory=dict_row) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        print(json.dumps(probe(conn, case_id, DEV_TENANT_ID), default=str))


if __name__ == "__main__":
    main()
