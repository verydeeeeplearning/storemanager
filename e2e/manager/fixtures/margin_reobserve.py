"""Q03 synthetic source authority and read-only oracle in the isolated E2E database."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from psycopg.rows import dict_row  # noqa: E402
from scripts.dev.run_local_dev_api import DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from scripts.e2e.manager_test_profile import connect  # noqa: E402


def main() -> None:
    command, dsn = sys.argv[1:3]
    with connect(dsn, row_factory=dict_row) as conn:
        if command == "prepare":
            day = date.fromisoformat(sys.argv[3])
            conn.execute(
                "INSERT INTO proactive_service_principals(tenant_id,principal_id,"
                "credential_version,revocation_epoch,change_reason_ref) "
                "VALUES (%s,%s,'q03-source-v1',0,'operator:synthetic-q03-e2e') "
                "ON CONFLICT (tenant_id) DO NOTHING",
                (DEV_TENANT_ID, str(uuid5(NAMESPACE_URL, "store-os:q03:synthetic-principal"))),
            )
            # 앞선 실패가 남긴 이 시험의 합성 판매만 보완할 수 있도록 ID를 돌려준다.
            # 삭제하거나 원가를 직접 심지 않고 브라우저 하네스가 실제 finance API를 사용한다.
            missing = conn.execute(
                "SELECT DISTINCT s.menu_id FROM sales s WHERE s.tenant_id=%s AND s.store_id=%s "
                "AND s.business_date=%s AND s.menu_id LIKE 'q03-%%' AND NOT EXISTS "
                "(SELECT 1 FROM menu_costs c WHERE c.tenant_id=s.tenant_id "
                "AND c.store_id=s.store_id "
                "AND c.menu_id=s.menu_id AND c.effective_from<=s.business_date)",
                (DEV_TENANT_ID, DEV_STORE_ID, day),
            ).fetchall()
            print(json.dumps([row["menu_id"] for row in missing]))
            return
        if command != "probe":
            raise SystemExit("Unknown Q03 fixture command")
        case_id, day, menu = sys.argv[3:6]
        UUID(case_id)
        date.fromisoformat(day)
        conn.execute("SET TRANSACTION READ ONLY")
        scope = (DEV_TENANT_ID, DEV_STORE_ID)
        case = conn.execute(
            "SELECT case_id,lifecycle,version,source_ref FROM manager_cases "
            "WHERE tenant_id=%s AND store_id=%s AND case_id=%s",
            (*scope, case_id),
        ).fetchone()
        sales = conn.execute(
            "SELECT id,units_sold FROM sales WHERE tenant_id=%s AND store_id=%s "
            "AND business_date=%s AND menu_id=%s",
            (*scope, day, menu),
        ).fetchall()
        costs = conn.execute(
            "SELECT id,unit_cost_krw FROM menu_costs WHERE tenant_id=%s AND store_id=%s "
            "AND effective_from=%s AND menu_id=%s",
            (*scope, day, menu),
        ).fetchall()
        receipts = conn.execute(
            "SELECT r.receipt_id,r.source,r.source_row_id,r.status,r.outcome,r.business_date "
            "FROM agent_source_event_receipts r WHERE r.tenant_id=%s AND r.store_id=%s "
            "AND r.source_row_id=ANY(%s::uuid[]) ORDER BY r.created_at",
            (*scope, [row["id"] for row in [*sales, *costs]]),
        ).fetchall()
        rechecks = conn.execute(
            "SELECT commitment_id,run_id,outcome,source_coverage,source_read_state,"
            "source_digest,unmet "
            "FROM agent_manager_recheck_results WHERE tenant_id=%s AND case_id=%s "
            "ORDER BY decided_at",
            (DEV_TENANT_ID, case_id),
        ).fetchall()
        reassessments = conn.execute(
            "SELECT commitment_id,run_id,outcome,candidate FROM agent_manager_reassessment_results "
            "WHERE tenant_id=%s AND case_id=%s ORDER BY decided_at",
            (DEV_TENANT_ID, case_id),
        ).fetchall()
        print(
            json.dumps(
                {
                    "case": case,
                    "sales": sales,
                    "costs": costs,
                    "receipts": receipts,
                    "rechecks": rechecks,
                    "reassessments": reassessments,
                },
                default=str,
            )
        )


if __name__ == "__main__":
    main()
