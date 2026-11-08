"""확정 근무가 지났는데 출퇴근 기록이 없는 날을 '기록 없음' 후보로 보인다 - 실 Postgres (P71-F020).

## 무엇을 확인하나

근태 이상 후보(`GET /v1/attendance/exceptions`)는 `attendance_records` 에 행이 있는 경우만
다뤘다. 직원이 한 번도 출근하지 않은 날은 행이 없어서 후보 목록에도 나타나지 않았다.
이 파일은 다음을 확인한다.

1. 끝난 확정 근무에 출퇴근 기록(`work_sessions`, `attendance_records`)이 전혀 없으면 후보가 된다.
2. 후보는 기존 중립 어휘(`record_missing`, `employee_fault_confirmed: False`)만 쓰고 결근으로
   단정하지 않는다.
3. 진행 중인 근무, 이미 출근한 근무, 이미 기록 행이 있는 근무, 확정되지 않은 근무는 후보가
   아니다. 기록 행이 이미 있는 날은 한 번만 보인다.
4. 후보를 만드는 읽기는 아무것도 쓰지 않는다. 특히 `attendance_records` 에 행을 만들지 않으므로
   F019 결원 감지(사람이 확정한 결근 행만 읽는다)와 정의가 겹치지 않는다.
5. 매장 범위, 역할, 한국 시간 기준 근무일 경계를 지킨다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import PostgresOperationsService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-4444-4444-4444-444444444444"
_OWNER = "mc-owner"
_MANAGER = "mc-manager"
_MANAGER_A2 = "mc-manager-a2"
_STAFF = "mc-staff"
_STAFF_2 = "mc-staff-2"
_AUDITOR = "mc-auditor"
_TENANT_B_MANAGER = "mc-manager-b"

#: 서울 2026-06-24 10:00~18:00 근무.
_SHIFT_START = datetime(2026, 6, 24, 1, 0, tzinfo=UTC)
_SHIFT_END = datetime(2026, 6, 24, 9, 0, tzinfo=UTC)
_AFTER_SHIFT = datetime(2026, 6, 24, 12, 0, tzinfo=UTC)
_DURING_SHIFT = datetime(2026, 6, 24, 5, 0, tzinfo=UTC)


class _Clock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current


@pytest.fixture
def _seed(seed_tenants: Any, pg_admin: Any) -> None:
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A2')", (_STORE_A2, DB_TENANT_A)
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _MANAGER_A2, _STORE_A2, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _STAFF_2, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, _TENANT_B_MANAGER, DB_STORE_B, "store_manager"),
    )
    for tenant_id, user_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )


@pytest.fixture
def api(_seed: None, app_conn_factory: Any) -> tuple[TestClient, _Clock]:
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "manager-a2": ProductIdentity(DB_TENANT_A, _MANAGER_A2, "store_manager", _STORE_A2),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _TENANT_B_MANAGER, "store_manager", DB_STORE_B),
    }
    clock = _Clock(_AFTER_SHIFT)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        operations_service=PostgresOperationsService(app_conn_factory, now=clock),
    )
    return TestClient(app), clock


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _shift(
    pg_admin: Any,
    *,
    staff_id: str | None = _STAFF,
    store_id: str = DB_STORE_A,
    start_at: datetime = _SHIFT_START,
    end_at: datetime = _SHIFT_END,
    status: str = "committed",
) -> str:
    shift_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO shifts("
        "id, tenant_id, store_id, shift_id, staff_id, start_at, end_at, status) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            shift_id,
            DB_TENANT_A,
            store_id,
            f"shift-{shift_id[:8]}",
            staff_id,
            start_at,
            end_at,
            status,
        ),
    )
    return shift_id


def _exceptions(
    client: TestClient,
    token: str,
    *,
    date_from: str = "2026-06-24",
    date_to: str = "2026-06-24",
    store_id: str = DB_STORE_A,
) -> Any:
    return client.get(
        "/v1/attendance/exceptions",
        headers=_auth(token),
        params={"store_id": store_id, "date_from": date_from, "date_to": date_to},
    )


def _items(response: Any) -> list[dict[str, Any]]:
    assert response.status_code == 200, response.text
    return list(response.json()["data"]["exceptions"])


def _count(pg_admin: Any, table: str) -> int:
    return int(pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"])  # noqa: S608


def test_a_finished_shift_without_any_record_is_a_neutral_candidate(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    shift_id = _shift(pg_admin)

    response = _exceptions(client, "manager")

    (item,) = _items(response)
    assert item["type"] == "missing_in_or_record"
    assert item["status"] == "record_missing"
    assert item["staff_id"] == _STAFF
    assert item["work_date"] == "2026-06-24"
    assert item["record_ref"] == f"state:shifts:{shift_id}"
    assert item["candidate_basis"] == "committed_shift_without_record"
    assert item["shift_ref"] == f"state:shifts:{shift_id}"
    # 결근으로 단정하지 않는다. 기존 중립 어휘 그대로다.
    assert item["employee_fault_confirmed"] is False
    assert response.json()["data"]["employee_fault_inference"] is False
    assert item["deterministic_basis"]["planned_hours"] == 8.0
    assert item["deterministic_basis"]["worked_hours"] == 0.0
    # 이 후보에서 바로 이어질 정정 요청은 없다. 원본 기록 행이 없기 때문이다.
    assert item["correction"] is None
    assert item["payroll_impact"] is True
    assert response.json()["data"]["exception_counts"] == {"missing_in_or_record": 1}


def test_the_candidate_read_writes_nothing_and_never_makes_a_confirmed_absence(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    """F019 결원 감지는 사람이 확정한 결근 행(`attendance_records`)만 읽는다.

    후보를 읽는 동안 그런 행이나 근무 세션을 만들지 않으므로 결원으로 번지지 않는다.
    """
    client, _ = api
    _shift(pg_admin)
    before = (
        _count(pg_admin, "attendance_records"),
        _count(pg_admin, "work_sessions"),
        _count(pg_admin, "attendance_corrections"),
    )

    first = _items(_exceptions(client, "manager"))
    second = _items(_exceptions(client, "manager"))

    assert len(first) == 1
    assert first == second
    assert before == (
        _count(pg_admin, "attendance_records"),
        _count(pg_admin, "work_sessions"),
        _count(pg_admin, "attendance_corrections"),
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM attendance_records WHERE status='confirmed_absence'"
        ).fetchone()["n"]
        == 0
    )


def test_a_shift_still_in_progress_is_not_a_candidate_until_it_ends(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    _shift(pg_admin)

    clock.current = _DURING_SHIFT
    during = _items(_exceptions(client, "manager"))
    clock.current = _AFTER_SHIFT
    after = _items(_exceptions(client, "manager"))

    assert during == []
    assert len(after) == 1


def test_a_shift_with_a_clock_session_is_not_a_candidate(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    """출근해서 아직 퇴근하지 않은 직원은 기록이 있는 것이다.

    `attendance_records` 는 퇴근 때 생기므로 `work_sessions` 도 함께 본다. 계획 퇴근 3시간 뒤인
    21:00(한국 시간)이 지나면 같은 세션이 '퇴근 누락' 후보로 읽힌다. 그 경우는
    `test_attendance_forgotten_clock_out_pg.py` 가 확인한다.
    """
    client, clock = api
    clock.current = datetime(2026, 6, 24, 11, 59, tzinfo=UTC)
    _shift(pg_admin, staff_id=_STAFF)
    _shift(pg_admin, staff_id=_STAFF_2)
    pg_admin.execute(
        "INSERT INTO work_sessions(id, tenant_id, store_id, session_id, staff_id, work_date, "
        "planned_start, planned_end, actual_in, break_minutes, source) "
        "VALUES (%s,%s,%s,'clock:x',%s,'2026-06-24',%s,%s,%s,0,'clock')",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _STAFF,
            _SHIFT_START,
            _SHIFT_END,
            _SHIFT_START,
        ),
    )

    items = _items(_exceptions(client, "manager"))

    assert [item["staff_id"] for item in items] == [_STAFF_2]


def test_a_day_with_an_attendance_record_is_shown_once_through_that_record(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    _shift(pg_admin, staff_id=_STAFF)
    _shift(pg_admin, staff_id=_STAFF_2)
    record_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO attendance_records(id, tenant_id, store_id, work_date, staff_id, status) "
        "VALUES (%s,%s,%s,'2026-06-24',%s,'record_missing')",
        (record_id, DB_TENANT_A, DB_STORE_A, _STAFF),
    )

    items = _items(_exceptions(client, "manager"))

    by_staff = {item["staff_id"]: item for item in items}
    assert set(by_staff) == {_STAFF, _STAFF_2}
    assert len(items) == 2, "기록 행이 있는 날이 후보로 한 번 더 나왔다"
    assert by_staff[_STAFF]["record_ref"] == f"state:attendance_records:{record_id}"
    assert "candidate_basis" not in by_staff[_STAFF]
    assert by_staff[_STAFF_2]["candidate_basis"] == "committed_shift_without_record"


def test_a_normal_record_hides_its_day_and_keeps_the_folded_count(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    _shift(pg_admin, staff_id=_STAFF)
    pg_admin.execute(
        "INSERT INTO attendance_records(id, tenant_id, store_id, work_date, staff_id, status) "
        "VALUES (%s,%s,%s,'2026-06-24',%s,'on_time')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, _STAFF),
    )

    response = _exceptions(client, "manager")

    assert _items(response) == []
    assert response.json()["data"]["normal_hidden_count"] == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"status": "draft"},
        {"status": "cancelled"},
        {"staff_id": None},
    ],
)
def test_an_uncommitted_or_unassigned_shift_is_not_a_candidate(
    api: tuple[TestClient, _Clock], pg_admin: Any, kwargs: dict[str, Any]
) -> None:
    client, _ = api
    control = _shift(pg_admin, staff_id=_STAFF_2)
    _shift(pg_admin, **kwargs)

    items = _items(_exceptions(client, "manager"))

    assert [item["record_ref"] for item in items] == [f"state:shifts:{control}"]


def test_the_candidate_follows_the_seoul_work_date_not_the_utc_date(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    """2026-06-24 15:30 UTC 는 서울 2026-06-25 00:30 이다. 근무일은 서울 날짜로 센다."""
    client, clock = api
    clock.current = datetime(2026, 6, 25, 12, 0, tzinfo=UTC)
    _shift(
        pg_admin,
        start_at=datetime(2026, 6, 24, 15, 30, tzinfo=UTC),
        end_at=datetime(2026, 6, 24, 23, 30, tzinfo=UTC),
    )

    on_utc_date = _items(
        _exceptions(client, "manager", date_from="2026-06-24", date_to="2026-06-24")
    )
    on_seoul_date = _items(
        _exceptions(client, "manager", date_from="2026-06-25", date_to="2026-06-25")
    )

    assert on_utc_date == []
    assert [item["work_date"] for item in on_seoul_date] == ["2026-06-25"]


def test_the_range_filters_the_candidates(api: tuple[TestClient, _Clock], pg_admin: Any) -> None:
    client, _ = api
    _shift(pg_admin)
    inside = _items(_exceptions(client, "manager", date_from="2026-06-20", date_to="2026-06-30"))
    outside = _items(_exceptions(client, "manager", date_from="2026-06-25", date_to="2026-06-30"))
    assert len(inside) == 1
    assert outside == []


def test_another_stores_shift_is_not_a_candidate_for_this_store(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    _shift(pg_admin, store_id=_STORE_A2)
    own = _shift(pg_admin, store_id=DB_STORE_A)

    items = _items(_exceptions(client, "manager"))
    other_store = _items(_exceptions(client, "manager-a2", store_id=_STORE_A2))

    assert [item["record_ref"] for item in items] == [f"state:shifts:{own}"]
    assert len(other_store) == 1
    assert other_store[0]["record_ref"] != items[0]["record_ref"]


def test_role_and_store_scope_still_apply(api: tuple[TestClient, _Clock], pg_admin: Any) -> None:
    client, _ = api
    _shift(pg_admin)
    allowed = _exceptions(client, "owner")
    assert allowed.status_code == 200
    for token in ("staff", "auditor"):
        refused = _exceptions(client, token)
        assert refused.status_code == 403, (token, refused.text)
    outside_store = _exceptions(client, "manager-a2")
    assert outside_store.status_code == 403, outside_store.text
    other_tenant = _exceptions(client, "tenant-b")
    assert other_tenant.status_code in {403, 404, 422}, other_tenant.text
    assert "state:shifts:" not in other_tenant.text
