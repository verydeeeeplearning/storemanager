"""LAB-01 영속 루프 — 법정값(labor_rate_set, 전역) 로드 → 결정론 계산 → payslips 영속.

실 PostgresStateRepository + RLS. 법정값은 RULE-DATA 전역 행에서 로드(하드코딩 아님).
DB 미가용 시 graceful skip. PLAN_36 LAB-01 영속 계층. ⚠️ 파일럿 노출은 W0.5 게이트(코드만).
"""

import json
from datetime import date, datetime
from uuid import uuid4

import pytest
from src.application.use_cases.run_payroll import load_rate_set, run_payroll
from src.domain.entities.payroll import PayItem, PayrollInput
from src.domain.entities.shift import Shift
from src.domain.errors import InsufficientInputError

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration

_EFF = "2026-01-01"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    # 전역 법정값(tenant_id NULL) 적재 — 사람 승인분을 RULE-DATA로 시뮬레이션.
    pg_admin.execute(
        "INSERT INTO labor_rate_set(id, tenant_id, effective_from, pension_rate, "
        "health_rate, employment_rate, long_term_care_rate, minimum_wage_hourly, "
        "effective_to, source_url, source_sha256, approval_file_sha256, "
        "review_target_sha256, reviewer_credential_ref, reviewer_key_id, review_status, "
        "reviewed_by, "
        "reviewed_at) "
        "VALUES (%s, NULL, %s, 0.05, 0.03, 0.01, 0.005, 9000, '2026-12-31', "
        "'https://example.test/lab01-review', repeat('a', 64), repeat('b', 64), "
        "repeat('c', 64), 'firm:123', 'labor-reviewer-test', 'approved', "
        "'test-reviewer', now())",
        (str(uuid4()), _EFF),
    )
    # 전역 휴일 캘린더 — run_payroll이 로드(미적재 시 fail-closed). 계산 대상 6월엔 공휴일 없음.
    pg_admin.execute(
        "INSERT INTO holiday_calendar(id, tenant_id, calendar_date, kind, source_url, "
        "source_sha256, approval_file_sha256, review_target_sha256, "
        "reviewer_credential_ref, reviewer_key_id, review_status, reviewed_by, reviewed_at) "
        "VALUES (%s, NULL, %s, 'laborers_day', 'https://example.test/lab01-review', "
        "repeat('a', 64), repeat('b', 64), repeat('c', 64), 'firm:123', "
        "'labor-reviewer-test', "
        "'approved', 'test-reviewer', now())",
        (str(uuid4()), date(2026, 5, 1)),
    )


def _shift(sh: int, eh: int) -> Shift:
    return Shift(
        shift_id=str(uuid4()),
        staff_id="staff-1",
        start_at=datetime(2026, 6, 25, sh, 0),
        end_at=datetime(2026, 6, 25, eh, 0),
    )


def _input() -> PayrollInput:
    # 10:00-18:00 = 8h(연장 0), 야간 0
    return PayrollInput(
        staff_id="staff-1",
        month="2026-06",
        hourly_wage=10000,
        rate_set_ref=_EFF,
        worked_shifts=(_shift(10, 18),),
        regular_headcount=5,
    )


def test_load_rate_set_from_global_rule_data(_seed, pg_repo, scope_a):
    rate_set = load_rate_set(effective_from=_EFF, repo=pg_repo, scope=scope_a)
    assert rate_set.pension_rate == 0.05
    assert rate_set.effective_from == _EFF


def test_load_rate_set_prefers_tenant_override_over_global(_seed, pg_admin, pg_repo, scope_a):
    pg_admin.execute(
        "INSERT INTO labor_rate_set(id, tenant_id, effective_from, pension_rate, "
        "health_rate, employment_rate, effective_to, source_url, source_sha256, "
        "approval_file_sha256, review_target_sha256, reviewer_credential_ref, reviewer_key_id, "
        "review_status, reviewed_by, reviewed_at) VALUES "
        "(%s, %s, %s, 0.07, 0.04, 0.02, '2026-12-31', "
        "'https://example.test/lab01-review', repeat('b', 64), repeat('c', 64), "
        "repeat('d', 64), 'firm:123', 'labor-reviewer-test', 'approved', "
        "'test-reviewer', now())",
        (str(uuid4()), DB_TENANT_A, _EFF),
    )
    rate_set = load_rate_set(effective_from=_EFF, repo=pg_repo, scope=scope_a)
    assert rate_set.pension_rate == 0.07
    assert rate_set.health_rate == 0.04
    assert rate_set.employment_rate == 0.02


def test_load_rate_set_missing_raises(_seed, pg_repo, scope_a):
    with pytest.raises(InsufficientInputError):
        load_rate_set(effective_from="1999-01-01", repo=pg_repo, scope=scope_a)


def test_run_payroll_computes_and_persists_on_real_pg(_seed, pg_repo, scope_a):
    slip = run_payroll(inp=_input(), repo=pg_repo, scope=scope_a)
    assert slip.items[PayItem.BASE] == 80000
    assert slip.gross == 80000
    # pension/health/employment/long_term_care (0.05/0.03/0.01/0.005 × 80000)
    assert slip.net == 80000 - (4000 + 2400 + 800 + 400)

    # 영속 확인 — payslips 행 1건, JSON 라운드트립.
    rows = pg_repo.query("payslips", {"staff_id": "staff-1"}, scope_a)
    assert len(rows) == 1
    items = json.loads(rows[0]["items"])
    assert items["base"] == 80000
    assert rows[0]["rule_ref"].endswith("rate_set=2026-01-01)")
