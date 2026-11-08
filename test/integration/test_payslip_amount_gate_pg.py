"""급여 금액은 마감 게이트가 허용할 때만 관리 역할에 나간다 (P71-F021 · LAB-01).

`GET /v1/labor/close` 만 독립 전문가 검수 게이트를 지켰고, 형제인 `POST/GET /v1/labor/payslips` 는
같은 금액을 조건 없이 돌려줬다. 두 경로가 같은 게이트를 쓰는지 실제 PostgreSQL 로 확인한다.
직원 본인의 명세서 열람은 다른 질문(본인 정보 열람권)이므로 이 게이트의 대상이 아니다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import PostgresOperationsService

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_employee_operations_api_pg import (
    _AUDITOR,
    _MANAGER,
    _OWNER,
    _STAFF,
    _attendance_payload,
    _auth,
)
from test.integration.test_employee_operations_api_pg import _seed as _seed  # noqa: F401

pytestmark = pytest.mark.integration

# 시드의 요율·공휴일 행이 가진 검수 지문과 같은 값. 이 값이어야 게이트가 '일치'로 본다.
_MATCHING_BUNDLE = SimpleNamespace(
    review_target_sha256="c" * 64,
    approval_file_sha256="b" * 64,
    reviewer_key_id="labor-reviewer-test",
    reviewed_by="test-reviewer",
)
_OTHER_BUNDLE = SimpleNamespace(
    review_target_sha256="d" * 64,
    approval_file_sha256="b" * 64,
    reviewer_key_id="labor-reviewer-test",
    reviewed_by="test-reviewer",
)
_HIDDEN = ("items", "deductions", "gross", "net", "rule_ref")


def _client(app_conn_factory, loader):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
    }
    service = PostgresOperationsService(
        app_conn_factory,
        now=lambda: datetime(2026, 6, 25, 10, 0, tzinfo=UTC),
        lab01_bundle_loader=loader,
    )
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            operations_service=service,
        )
    )


def _unreviewed():
    raise RuntimeError("no signed expert review bundle")


def _create_payslip(client):
    attendance = client.post(
        "/v1/attendance/sessions", headers=_auth("owner"), json=_attendance_payload()
    )
    assert attendance.status_code == 201, attendance.text
    return client.post(
        "/v1/labor/payslips",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _STAFF,
            "month": "2026-06",
            "hourlyWage": 10000,
            "rateSetRef": "2026-01-01",
        },
    )


def _list(client, who: str):
    return client.get(
        "/v1/labor/payslips",
        headers=_auth(who),
        params={"storeId": DB_STORE_A, "month": "2026-06"},
    )


def test_without_an_expert_review_the_created_draft_carries_no_amounts(
    _seed, app_conn_factory, pg_admin
):
    client = _client(app_conn_factory, _unreviewed)
    created = _create_payslip(client)
    assert created.status_code == 201, created.text
    item = created.json()["item"]
    assert all(item[key] is None for key in _HIDDEN)
    assert item["amounts_hidden"] is True
    assert item["amounts_hidden_reason"] == "expert_review_pending"
    # The draft is still saved, so hiding the amounts loses no work.
    saved = pg_admin.execute("SELECT gross FROM payslips WHERE staff_id=%s", (_STAFF,)).fetchone()
    assert saved["gross"] == 80000


@pytest.mark.parametrize("who", ["owner", "manager", "auditor"])
def test_without_an_expert_review_no_management_role_can_list_amounts(_seed, app_conn_factory, who):
    client = _client(app_conn_factory, _unreviewed)
    assert _create_payslip(client).status_code == 201
    listed = _list(client, who)
    assert listed.status_code == 200, listed.text
    [row] = listed.json()["items"]
    assert row["staff_id"] == _STAFF
    assert all(row[key] is None for key in _HIDDEN)
    assert row["amounts_hidden"] is True


def test_with_a_matching_expert_review_the_amounts_are_shown_on_both_routes(
    _seed, app_conn_factory
):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    created = _create_payslip(client)
    assert created.status_code == 201, created.text
    assert created.json()["item"]["gross"] == 80000
    assert "amounts_hidden" not in created.json()["item"]
    [row] = _list(client, "owner").json()["items"]
    assert row["gross"] == 80000 and row["net"] == 72400


def test_a_review_that_does_not_match_the_stored_rules_keeps_amounts_hidden(
    _seed, app_conn_factory
):
    client = _client(app_conn_factory, lambda: _OTHER_BUNDLE)
    created = _create_payslip(client)
    assert created.json()["item"]["amounts_hidden"] is True
    [row] = _list(client, "owner").json()["items"]
    assert row["gross"] is None


def test_a_staff_member_still_reads_their_own_payslip(_seed, app_conn_factory):
    """직원 본인 열람은 이 게이트의 대상이 아니다. 노무·개인정보 판단은 별도로 남아 있다."""
    client = _client(app_conn_factory, _unreviewed)
    assert _create_payslip(client).status_code == 201
    [row] = _list(client, "staff").json()["items"]
    assert row["staff_id"] == _STAFF and row["gross"] == 80000


def test_a_rate_set_that_does_not_cover_the_payslip_month_is_refused(_seed, app_conn_factory):
    """The rate set is requested by reference, so the server has to check it covers the month.
    The seeded set is effective from 2026-01-01; December 2025 is outside it."""
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    attendance = client.post(
        "/v1/attendance/sessions",
        headers=_auth("owner"),
        json=_attendance_payload(work_date="2025-12-10", session_id="session-before"),
    )
    assert attendance.status_code == 201, attendance.text

    def create(month: str):
        return client.post(
            "/v1/labor/payslips",
            headers=_auth("owner"),
            json={
                "storeId": DB_STORE_A,
                "staffId": _STAFF,
                "month": month,
                "hourlyWage": 10000,
                "rateSetRef": "2026-01-01",
            },
        )

    outside = create("2025-12")
    assert outside.status_code == 422, outside.text
    # Control: the same reference is accepted for a month it does cover, so the refusal above
    # is about the month and not about the reference or the wage.
    assert _create_payslip(client).status_code == 201


def test_a_rate_set_that_ended_before_the_payslip_month_is_refused(
    _seed, app_conn_factory, pg_admin
):
    pg_admin.execute("UPDATE labor_rate_set SET effective_to='2026-05-31'")
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    attendance = client.post(
        "/v1/attendance/sessions", headers=_auth("owner"), json=_attendance_payload()
    )
    assert attendance.status_code == 201, attendance.text
    ended = client.post(
        "/v1/labor/payslips",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _STAFF,
            "month": "2026-06",
            "hourlyWage": 10000,
            "rateSetRef": "2026-01-01",
        },
    )
    assert ended.status_code == 422, ended.text
