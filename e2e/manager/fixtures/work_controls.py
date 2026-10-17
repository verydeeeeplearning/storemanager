"""Synthetic U05 authority rows, exclusively in the named local E2E database."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.dev.manager_plan70_demo import guard_plan70_dsn  # noqa: E402
from scripts.dev.run_local_dev_api import DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from scripts.e2e.manager_native_oracle import native_work  # noqa: E402
from scripts.e2e.manager_test_profile import connect, guard  # noqa: E402
from src.domain.entities.manager_case import CaseChange  # noqa: E402
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability  # noqa: E402
from src.infrastructure.kernel.run_queue import PostgresRunQueue  # noqa: E402
from src.infrastructure.persistence.manager_case_repository import (  # noqa: E402
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope  # noqa: E402
from test.manager_case_support import make_case_change  # noqa: E402


def seed(dsn: str) -> dict[str, str]:
    now = datetime.now(UTC)

    repo = PostgresManagerCaseRepository(lambda: connect(dsn))
    scope = GucTenantScope(DEV_TENANT_ID)
    run_id = str(uuid4())
    with connect(dsn) as conn:
        conn.execute(
            "INSERT INTO graph_runs(run_id,tenant_id,store_id,status,run_version,lease_owner,"
            "lease_expires_at) VALUES (%s,%s,%s,'running',1,'u05-e2e',%s)",
            (run_id, DEV_TENANT_ID, DEV_STORE_ID, now + timedelta(minutes=10)),
        )
    ids = {"run_id": run_id}
    for key, state, refs in (
        ("stop_case", CaseLifecycle.PLANNED, (f"run:{run_id}",)),
        ("monitor_case", CaseLifecycle.NEEDS_TAKEOVER, ()),
    ):
        opened = make_case_change(
            DEV_TENANT_ID,
            DEV_STORE_ID,
            source_fingerprint=uuid4().hex * 2,
            opened_at=now,
        )
        case = repo.create(
            CaseChange(
                case=replace(
                    opened.case,
                    title=f"U05 {key} {opened.case.case_id}",
                    lifecycle=state,
                    feature_id="F05",
                    primary_capability_id="mgr01",
                    effect_capability=EffectCapability.PROPOSAL_ONLY,
                    run_refs=refs,
                    next_check_at=None,
                ),
                event=opened.event,
            ),
            scope,
            store_id=DEV_STORE_ID,
        )
        ids[key] = case.case_id
    return ids


def main() -> None:
    command, dsn = sys.argv[1:3]
    guard(dsn)
    if command == "seed":
        print(json.dumps(seed(dsn)))
    elif command == "native-probe":
        from psycopg.rows import dict_row

        guard_plan70_dsn(dsn)
        from uuid import UUID

        case_id = str(UUID(sys.argv[3]))
        with connect(dsn, row_factory=dict_row) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            print(json.dumps(native_work(conn, case_id), default=str))
    elif command in {"heartbeat-live", "heartbeat-missing"}:
        with connect(dsn) as conn:
            if command == "heartbeat-live":
                conn.execute("SELECT app.record_manager_worker_heartbeat(true)")
            else:
                conn.execute("DELETE FROM agent_manager_worker_heartbeats")
    elif command == "finish-stop":
        assert PostgresRunQueue(lambda: connect(dsn)).consume_stop_request(
            sys.argv[3], GucTenantScope(DEV_TENANT_ID), worker_id="u05-e2e", run_version=1
        )
    elif command == "cleanup-runs":
        # 합성 lease만 정리한다. 다른 테스트가 tick할 때 미완성 합성 run을 집지 않게 한다.
        with connect(dsn) as conn:
            rows = conn.execute(
                "UPDATE graph_runs SET stop_requested_at=COALESCE(stop_requested_at,now()),"
                "stop_requested_run_version=COALESCE(stop_requested_run_version,run_version),"
                "stop_requested_by=COALESCE(stop_requested_by,'fixture:u05-cleanup'),"
                "stop_reason=COALESCE(stop_reason,'manager.stop_after_step') "
                "WHERE tenant_id=%s AND store_id=%s AND lease_owner='u05-e2e' "
                "AND status='running' RETURNING run_id,stop_requested_run_version",
                (DEV_TENANT_ID, DEV_STORE_ID),
            ).fetchall()
        queue = PostgresRunQueue(lambda: connect(dsn))
        for run_id, version in rows:
            assert queue.consume_stop_request(
                str(run_id), GucTenantScope(DEV_TENANT_ID), worker_id="u05-e2e", run_version=version
            )
    else:
        raise SystemExit("Unknown fixture command")


if __name__ == "__main__":
    main()
