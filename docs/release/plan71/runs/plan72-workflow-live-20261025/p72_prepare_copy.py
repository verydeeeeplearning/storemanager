"""PLAN_72 Phase 7: migrate only the 55578 copy of the evidence DB.

Also applies the approved 300 KRW to the copy.
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path("C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저")
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import psycopg  # noqa: E402
from scripts.db.migrate_storeos import apply_migrations  # noqa: E402
from scripts.dev.run_local_dev_api import DEV_TENANT_ID  # noqa: E402

DSN = "postgresql://postgres:postgres@127.0.0.1:55578/storeos_dev"
assert not (OUT / "database-prepared.json").exists(), "Never replay a successful preparation"


def financial(db):
    cap = db.execute(
        "SELECT monthly_model_budget_krw FROM tenant_policies WHERE tenant_id=%s", (DEV_TENANT_ID,)
    ).fetchone()[0]
    reserved, actual = db.execute(
        "SELECT coalesce(sum(reserved_cost_krw),0), coalesce(sum(actual_cost_krw),0) "
        "FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s",
        (DEV_TENANT_ID,),
    ).fetchone()
    return {"cap": int(cap), "reserved": int(reserved), "actual": int(actual)}


with psycopg.connect(DSN) as db:
    assert db.execute("SELECT current_database()").fetchone()[0] == "storeos_dev"
    assert (
        db.execute(
            "SELECT count(*) FROM agent_message_processing "
            "WHERE status NOT IN ('completed','failed')"
        ).fetchone()[0]
        == 0
    )
    before = financial(db)
    assert before == {"cap": 1400, "reserved": 1321, "actual": 313}, before
applied, skipped = apply_migrations(DSN)
assert applied == [
    "0377_store_workflow_change_sets.sql",
    "0378_store_workflow_step_timeline.sql",
    "0379_store_workflow_decision_steps.sql",
], applied
with psycopg.connect(DSN) as db:
    updated = db.execute(
        "UPDATE tenant_policies SET monthly_model_budget_krw=1700 "
        "WHERE tenant_id=%s AND monthly_model_budget_krw=1400 RETURNING tenant_id",
        (DEV_TENANT_ID,),
    ).fetchall()
    assert len(updated) == 1
    after = financial(db)
(OUT / "database-prepared.json").write_text(
    json.dumps(
        {
            "at": datetime.now(UTC).isoformat(),
            "database": "127.0.0.1:55578/storeos_dev (container storeos-plan72-live-20261025)",
            "source": "pg_dump of 127.0.0.1:55574/storeos_dev; source table hashes unchanged",
            "applied": applied,
            "financial_before": before,
            "financial_after": after,
            "approval": "2026-10-25 user: 지금 300원 추가 (1,400원 -> 1,700원)",
            "prior_reservations_preserved": True,
            "boundary": "Copy only. 55574 receives no migration, reset, reseed or provider call.",
        },
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf-8",
)
print(json.dumps({"applied": applied, "financial": after}, ensure_ascii=False))
