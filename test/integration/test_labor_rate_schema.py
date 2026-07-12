"""LAB-01 계산정확도 스키마 — long_term_care_rate·minimum_wage_hourly 컬럼 + holiday_calendar.

0009 마이그레이션 검증: labor_rate_set 신규 컬럼 + holiday_calendar 테이블(전역 read/tenant write
RLS, labor_rate_set 정책 미러) + 전역 법정 캘린더 적재/로드. DB 미가용 시 graceful skip
(test_lab01_persistence 패턴).
"""

from datetime import date
from uuid import uuid4

import psycopg
import pytest
from src.application.use_cases.run_payroll import load_holiday_dates
from src.domain.errors import InsufficientInputError

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration


def test_labor_rate_set_has_calc_accuracy_columns(pg_admin):
    rows = pg_admin.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'labor_rate_set'"
    ).fetchall()
    cols = {r["column_name"] for r in rows}
    assert "long_term_care_rate" in cols
    assert "minimum_wage_hourly" in cols
    assert "annual_leave_min_attendance_rate" in cols
    assert "severance_min_service_days" in cols


def test_holiday_calendar_table_has_forced_rls(pg_admin):
    rows = pg_admin.execute(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE relname = 'holiday_calendar'"
    ).fetchall()
    assert rows, "holiday_calendar 테이블이 없음"
    assert rows[0]["relrowsecurity"] is True
    assert rows[0]["relforcerowsecurity"] is True


def test_global_calendar_loads_and_separates_kinds(pg_admin, pg_repo, scope_a):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    # 전역 법정 캘린더(tenant_id NULL) — 사람 승인분을 RULE-DATA로 시뮬레이션.
    pg_admin.execute(
        "INSERT INTO holiday_calendar(id, tenant_id, calendar_date, kind) "
        "VALUES (%s, NULL, %s, 'public'), (%s, NULL, %s, 'laborers_day')",
        (str(uuid4()), date(2026, 5, 5), str(uuid4()), date(2026, 5, 1)),
    )
    public, laborers = load_holiday_dates(repo=pg_repo, scope=scope_a)
    assert date(2026, 5, 5) in public
    assert date(2026, 5, 1) in laborers
    assert date(2026, 5, 1) not in public


def test_missing_calendar_fails_closed(pg_admin, pg_repo, scope_a):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    with pytest.raises(InsufficientInputError):
        load_holiday_dates(repo=pg_repo, scope=scope_a)


def test_app_role_cannot_write_global_calendar_row(pg_admin, pg_repo, scope_a):
    # 전역(tenant_id NULL) 행 쓰기는 app role(WITH CHECK tenant_id = GUC)에 막힌다 —
    # 임의 테넌트가 전역 법정 캘린더를 오염시키지 못하게(0008 labor_rate_set 정책 미러).
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    with pytest.raises(psycopg.Error):  # RLS WITH CHECK 위반(전역 행 쓰기 차단)
        pg_repo.insert(
            "holiday_calendar",
            {"id": str(uuid4()), "tenant_id": None, "calendar_date": date(2026, 5, 5),
             "kind": "public"},
            scope_a,
        )
