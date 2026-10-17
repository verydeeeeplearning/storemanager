"""Synthetic F03 vacancy, DB-clock control and read-only oracle for the native staff contact flow.

PLAN_70 7.4, 7.5 and decision 7 (hold 22:00-08:00 KST). Exclusively in `storeos_dev_plan70_e2e`.

What this file creates and what it never creates:

- It creates the staffing facts that exist before any manager work: staff, memberships, a
  committed shift, a confirmed absence, the vacancy, and the weekly cycle and availability (the
  last two through the real `PostgresScheduleService`). The same shape as
  `test/integration/test_manager_staff_contact_native_pg.py`.
- It never creates the owner's acceptance, the Case, the run, the preparation, the approval, the
  grant, the step or the notification. Those come only from the product path the browser drives.
- The only replaced object is the DB clock function `app.staff_contact_dispatch_now()` (schema
  owner only), exactly as the PG test does. Restore it after every test.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from psycopg.rows import dict_row  # noqa: E402
from scripts.dev.manager_plan70_demo import guard_plan70_dsn  # noqa: E402
from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from scripts.e2e.manager_test_profile import connect  # noqa: E402
from src.application.use_cases.product_actions import ProductIdentity  # noqa: E402
from src.domain.services.korea_time import KST  # noqa: E402
from src.infrastructure.api.schedules import (  # noqa: E402
    AvailabilityWindowDTO,
    CreateScheduleCycleBody,
    PostgresScheduleService,
    PutAvailabilityBody,
)

#: 야간 보류 시험 시각(한국 시간). 22:00~08:00 안이고 해제는 08:00 직후다.
NIGHT_HOUR, NIGHT_MINUTE = 23, 30
RELEASE_HOUR, RELEASE_MINUTE = 8, 1
#: 낮 시험 시각. 22:00~08:00 밖이다.
DAY_HOUR, DAY_MINUTE = 12, 0
RECIPIENT_COUNT = 2
#: 결원 근무는 3일 뒤 09:00 KST 에 시작한다. 연락 기간(36시간)은 그 전에 끝난다.
SHIFT_DAYS_AHEAD = 3


def at_or_after(moment: datetime, hour: int, minute: int) -> datetime:
    """`moment` 이후(같은 시각 포함) 첫 한국 시간 hour:minute."""
    start = moment.astimezone(KST)
    candidate = start.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate >= start else candidate + timedelta(days=1)


def strictly_after(moment: datetime, hour: int, minute: int) -> datetime:
    """`moment` 보다 뒤인 첫 한국 시간 hour:minute."""
    candidate = moment.astimezone(KST).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate > moment else candidate + timedelta(days=1)


def night_instant(window_start: datetime) -> datetime:
    return at_or_after(window_start, NIGHT_HOUR, NIGHT_MINUTE)


def day_instant(window_start: datetime) -> datetime:
    return at_or_after(window_start, DAY_HOUR, DAY_MINUTE)


def release_instant(night: datetime) -> datetime:
    return strictly_after(night, RELEASE_HOUR, RELEASE_MINUTE)


def clock_sql(instant: datetime | None) -> str:
    """고정 시각 또는 DB 시계로 되돌리는 정의. 시각 값은 이 파일이 계산한 `datetime` 뿐이다."""
    body = "clock_timestamp()" if instant is None else f"'{instant.isoformat()}'::timestamptz"
    return (
        "CREATE OR REPLACE FUNCTION app.staff_contact_dispatch_now() RETURNS timestamptz "
        f"LANGUAGE sql VOLATILE SET search_path = pg_catalog, public, app AS $$ SELECT {body} $$"
    )


def seed_vacancy(
    admin: Any,
    schedules: PostgresScheduleService,
    *,
    tenant: str,
    store: str,
    owner_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """New staff, one committed shift with a confirmed absence, and its vacancy. Re-runnable."""
    moment = (now or datetime.now(UTC)).astimezone(KST)
    day = (moment + timedelta(days=SHIFT_DAYS_AHEAD)).date()
    start = datetime(day.year, day.month, day.day, 9, tzinfo=KST)
    end = start + timedelta(hours=4)
    week = day - timedelta(days=day.weekday())
    owner = ProductIdentity(tenant, owner_id, "owner", store)
    recipients = tuple(sorted(str(uuid4()) for _ in range(RECIPIENT_COUNT)))
    absent = str(uuid4())
    for staff in (*recipients, absent):
        admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
            "self_consent_ref,is_minor) VALUES (%s,%s,%s,'합성 직원','employed','synthetic',false)",
            (str(uuid4()), tenant, staff),
        )
        admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), tenant, staff, store),
        )
    # 한 주에 사이클은 하나다. 같은 주에 다시 실행하면 기존 사이클을 그대로 쓴다.
    cycle = schedules.create_cycle(
        owner,
        CreateScheduleCycleBody(
            store_id=UUID(store),
            week_start=week,
            timezone="Asia/Seoul",
            idempotency_key=f"p7g:cycle:{week}",
        ),
    )
    for staff in recipients:
        schedules.put_availability(
            ProductIdentity(tenant, staff, "staff", store),
            cycle_id=cycle.id,
            body=PutAvailabilityBody(
                expected_version=0,
                available_windows=(AvailabilityWindowDTO(start_at=start, end_at=end),),
                idempotency_key=f"p7g:availability:{staff}",
            ),
        )
    shift, attendance, vacancy = str(uuid4()), str(uuid4()), str(uuid4())
    admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,break_minutes,status) "
        "VALUES (%s,%s,%s,%s,%s,%s,30,'committed')",
        (shift, tenant, store, absent, start, end),
    )
    admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'confirmed_absence')",
        (attendance, tenant, store, day, absent),
    )
    admin.execute(
        "INSERT INTO schedule_vacancies(id,tenant_id,store_id,affected_shift_id,"
        "attendance_record_id,absence_evidence_ref,staff_id,shift_start_at,shift_end_at,"
        "payload_hash,idempotency_key,detected_by) "
        "VALUES (%s,%s,%s,%s,%s,'synthetic:absence',%s,%s,%s,%s,%s,%s)",
        (
            vacancy,
            tenant,
            store,
            shift,
            attendance,
            absent,
            start,
            end,
            "a" * 64,
            f"p7g:vacancy:{vacancy}",
            owner_id,
        ),
    )
    return {
        "vacancy_id": vacancy,
        "recipient_ids": list(recipients),
        "day": day.isoformat(),
        "shift_start_at": start.isoformat(),
    }


def latest_preparation(conn: Any, case_id: str, tenant: str = DEV_TENANT_ID) -> Any:
    return conn.execute(
        "SELECT id,run_id,case_version,vacancy_id,execute_before,"
        "manager_contact_preview->'contact'->>'window_start' AS window_start,"
        "manager_contact_preview->'contact'->>'window_end' AS window_end,"
        "manager_contact_preview->'contact'->>'message' AS message,"
        "manager_contact_preview->'contact'->'recipient_ids' AS recipient_ids "
        "FROM manager_staff_contact_preparations WHERE tenant_id=%s AND case_id=%s "
        "ORDER BY created_at DESC LIMIT 1",
        (tenant, case_id),
    ).fetchone()


def probe(conn: Any, case_id: str, tenant: str = DEV_TENANT_ID) -> dict[str, Any]:
    """Read-only state of one Case's staff contact. Nothing here writes or fabricates."""
    prep = latest_preparation(conn, case_id, tenant)
    if prep is None:
        return {"prepared": False}
    run = prep["run_id"]
    approval = conn.execute(
        "SELECT id,status FROM approval_requests WHERE tenant_id=%s AND run_id=%s "
        "ORDER BY created_at DESC LIMIT 1",
        (tenant, run),
    ).fetchone()
    steps = conn.execute(
        "SELECT s.status,s.attempt_count,s.not_before,s.started_at FROM approved_action_steps s "
        "WHERE s.tenant_id=%s AND s.approval_request_id=%s ORDER BY s.step_index",
        (tenant, approval["id"] if approval else None),
    ).fetchall()
    return {
        "prepared": True,
        "preparation": dict(prep),
        "run_status": conn.execute(
            "SELECT status FROM graph_runs WHERE tenant_id=%s AND run_id=%s", (tenant, run)
        ).fetchone()["status"],
        "approval": dict(approval) if approval else None,
        "grants": _count(
            conn, tenant, "manager_staff_contact_grants", "approval_request_id", approval
        ),
        "steps": steps,
        "deferrals": conn.execute(
            "SELECT release_at,will_expire FROM manager_staff_contact_deferrals "
            "WHERE tenant_id=%s AND approval_request_id=%s ORDER BY deferred_at",
            (tenant, approval["id"] if approval else None),
        ).fetchall(),
        "receipts": conn.execute(
            "SELECT count(*) AS n FROM manager_staff_contact_receipts "
            "WHERE tenant_id=%s AND preparation_id=%s",
            (tenant, prep["id"]),
        ).fetchone()["n"],
        "deliveries": conn.execute(
            "SELECT channel,target_ref,status FROM notification_deliveries "
            "WHERE tenant_id=%s AND run_id=%s ORDER BY target_ref",
            (tenant, run),
        ).fetchall(),
        # 외부 채널(kakao 등)로 나간 흔적. 앱 채널만 있어야 한다.
        "deliveries_by_channel": {
            row["channel"]: row["n"]
            for row in conn.execute(
                "SELECT channel,count(*) AS n FROM notification_deliveries "
                "WHERE tenant_id=%s AND run_id=%s GROUP BY channel",
                (tenant, run),
            ).fetchall()
        },
        "non_saga_outbox": conn.execute(
            "SELECT count(*) AS n FROM outbox WHERE tenant_id=%s AND approval_request_id=%s "
            "AND job_type <> 'aggregate_saga'",
            (tenant, approval["id"] if approval else None),
        ).fetchone()["n"],
    }


def _count(conn: Any, tenant: str, table: str, column: str, approval: Any) -> int:
    # `table`/`column` are constants in this file, never request values.
    return conn.execute(
        f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s AND {column}=%s",  # noqa: S608
        (tenant, approval["id"] if approval else None),
    ).fetchone()["n"]


def _admin(dsn: str) -> Any:
    conn = connect(dsn, row_factory=dict_row)
    conn.autocommit = True
    return conn


def main(argv: list[str] | None = None) -> None:
    command, dsn, *rest = argv if argv is not None else sys.argv[1:]
    guard_plan70_dsn(dsn)
    if command == "seed":
        app_dsn = rest[0]
        guard_plan70_dsn(app_dsn)
        factory: Callable[[], Any] = lambda: connect(app_dsn)  # noqa: E731
        with _admin(dsn) as admin:
            seeded = seed_vacancy(
                admin,
                PostgresScheduleService(factory),
                tenant=DEV_TENANT_ID,
                store=DEV_STORE_ID,
                owner_id=DEV_ACTOR_ID,
            )
        print(json.dumps(seeded))
    elif command == "clock":
        action = rest[0]
        if action not in {"night", "day", "release", "restore"}:
            raise SystemExit("clock: unknown action")
        with _admin(dsn) as admin:
            if action == "restore":
                admin.execute(clock_sql(None))
                print(json.dumps({"clock": "database"}))
                return
            prep = latest_preparation(admin, str(UUID(rest[1])), DEV_TENANT_ID)
            if prep is None:
                raise SystemExit("clock: this Case has no staff contact preparation")
            start = datetime.fromisoformat(prep["window_start"])
            instant = {
                "night": lambda: night_instant(start),
                "day": lambda: day_instant(start),
                "release": lambda: release_instant(night_instant(start)),
            }[action]()
            if instant >= datetime.fromisoformat(prep["window_end"]):
                raise SystemExit("clock: the instant lies outside the reviewed contact window")
            admin.execute(clock_sql(instant))
            print(json.dumps({"clock": instant.isoformat()}))
    elif command == "probe":
        case_id = str(UUID(rest[0]))
        with connect(dsn, row_factory=dict_row) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            print(json.dumps(probe(conn, case_id, DEV_TENANT_ID), default=str))
    else:
        raise SystemExit("Unknown staff contact fixture command")


if __name__ == "__main__":
    main()
