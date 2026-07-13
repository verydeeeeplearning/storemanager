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
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'labor_rate_set'"
    ).fetchall()
    cols = {r["column_name"] for r in rows}
    assert "long_term_care_rate" in cols
    assert "minimum_wage_hourly" in cols
    assert "annual_leave_min_attendance_rate" in cols
    assert "severance_min_service_days" in cols
    assert {
        "effective_to",
        "source_url",
        "source_sha256",
        "approval_file_sha256",
        "review_target_sha256",
        "reviewer_credential_ref",
        "reviewer_key_id",
        "review_status",
        "reviewed_by",
        "reviewed_at",
    } <= cols
    holiday_rows = pg_admin.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'holiday_calendar'"
    ).fetchall()
    holiday_cols = {row["column_name"] for row in holiday_rows}
    assert {
        "approval_file_sha256",
        "review_target_sha256",
        "reviewer_credential_ref",
        "reviewer_key_id",
    } <= holiday_cols


def test_approved_labor_rate_set_requires_complete_review_provenance(pg_admin):
    with pytest.raises(psycopg.Error):
        pg_admin.execute(
            "INSERT INTO labor_rate_set(id, tenant_id, effective_from, pension_rate, "
            "health_rate, employment_rate, review_status) "
            "VALUES (%s, NULL, '2026-01-01', 0.0475, 0.03595, 0.009, 'approved')",
            (str(uuid4()),),
        )


@pytest.mark.parametrize(
    ("approval_sha", "target_sha", "credential"),
    ((None, "b" * 64, "firm:123"), ("a" * 64, None, "firm:123"), ("a" * 64, "b" * 64, "")),
)
def test_approved_labor_rate_set_requires_exact_approval_provenance(
    pg_admin, approval_sha, target_sha, credential
):
    with pytest.raises(psycopg.Error):
        pg_admin.execute(
            "INSERT INTO labor_rate_set(id, tenant_id, effective_from, effective_to, "
            "pension_rate, health_rate, employment_rate, source_url, source_sha256, "
            "approval_file_sha256, review_target_sha256, reviewer_credential_ref, reviewer_key_id, "
            "review_status, reviewed_by, reviewed_at) VALUES "
            "(%s, NULL, '2026-01-01', '2026-12-31', 0.0475, 0.03595, 0.009, "
            "'https://example.test/review', repeat('c', 64), %s, %s, %s, "
            "'labor-reviewer-test', "
            "'approved', 'reviewer', now())",
            (str(uuid4()), approval_sha, target_sha, credential),
        )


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
        "INSERT INTO holiday_calendar(id, tenant_id, calendar_date, kind, source_url, "
        "source_sha256, approval_file_sha256, review_target_sha256, "
        "reviewer_credential_ref, reviewer_key_id, review_status, reviewed_by, reviewed_at) VALUES "
        "(%s, NULL, %s, 'public', 'https://example.test/lab01-review', repeat('a', 64), "
        "repeat('b', 64), repeat('c', 64), 'firm:123', 'labor-reviewer-test', 'approved', "
        "'test-reviewer', now()), "
        "(%s, NULL, %s, 'laborers_day', 'https://example.test/lab01-review', "
        "repeat('a', 64), repeat('b', 64), repeat('c', 64), 'firm:123', "
        "'labor-reviewer-test', 'approved', 'test-reviewer', now())",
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
            {
                "id": str(uuid4()),
                "tenant_id": None,
                "calendar_date": date(2026, 5, 5),
                "kind": "public",
            },
            scope_a,
        )


def test_app_role_cannot_self_approve_tenant_labor_rate(pg_admin, pg_repo, scope_a):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    with pytest.raises(psycopg.Error):
        pg_repo.insert(
            "labor_rate_set",
            {
                "id": str(uuid4()),
                "tenant_id": DB_TENANT_A,
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
                "pension_rate": 0.0475,
                "health_rate": 0.03595,
                "employment_rate": 0.009,
                "source_url": "https://example.test/review",
                "source_sha256": "a" * 64,
                "approval_file_sha256": "b" * 64,
                "review_target_sha256": "c" * 64,
                "reviewer_credential_ref": "firm:123",
                "reviewer_key_id": "labor-reviewer-test",
                "review_status": "approved",
                "reviewed_by": "self-approved",
                "reviewed_at": "2026-07-13T00:00:00+09:00",
            },
            scope_a,
        )
