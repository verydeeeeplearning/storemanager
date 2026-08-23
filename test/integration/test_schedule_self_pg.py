"""`F3` 직원 근무표 읽기 — 실 PostgreSQL (`SPEC_화면_배선` §0.1 · 결정 D-E).

## 🔴 왜 새 엔드포인트인가 — 그리고 이 파일이 지키는 것

스케줄 읽기 5종이 전부 `_DASHBOARD_ROLES` 를 지나고 거기에 `staff` 가 없다. 권한을 넓히면
직원이 **매장 전원의 초안·후보 순위·공정성 심사**를 보게 된다. 그래서 좁은 창을 새로 냈고,
이 파일이 그 창의 **폭**을 고정한다:

- 직원은 부를 수 있다 (기존 5종은 403)
- **본인 시프트만** 보인다 — 동료 시프트는 나오지 않는다
- **초안은 안 보인다** — 대신 `cycle_state='in_progress'`
- 공석은 **자기 관련된 것만** — `vacancy_self_status` 와 같은 규칙
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import PostgresScheduleService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_WEEK = date(2026, 7, 13)
_FROM = date(2026, 7, 13)
_TO = date(2026, 7, 19)
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_MANAGER = "self-manager"
_ME = "self-staff-me"
_PEER = "self-staff-peer"


@pytest.fixture
def client(pg_admin, app_conn_factory) -> TestClient:
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A'),(%s,%s,'B')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'store_manager','active')",
        (str(uuid4()), DB_TENANT_A, _MANAGER, DB_STORE_A),
    )
    for staff_id in (_ME, _PEER):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
            "self_consent_ref,is_minor) VALUES (%s,%s,%s,%s,'employed','consent:test',false)",
            (str(uuid4()), DB_TENANT_A, staff_id, staff_id),
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), DB_TENANT_A, staff_id, DB_STORE_A),
        )
    identities = {
        "me": ProductIdentity(DB_TENANT_A, _ME, "staff", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "me-cross-store": ProductIdentity(DB_TENANT_A, _ME, "staff", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            schedule_service=PostgresScheduleService(app_conn_factory, clock=lambda: _NOW),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _params(**overrides: object) -> dict[str, object]:
    return {
        "store_id": DB_STORE_A,
        "date_from": _FROM.isoformat(),
        "date_to": _TO.isoformat(),
        **overrides,
    }


def _get(client: TestClient, token: str = "me", **overrides: object):
    return client.get("/v1/schedules/me", headers=_auth(token), params=_params(**overrides))


def _commit_shift(pg_admin, staff_id: str, *, hour: int = 9, store_id: str = DB_STORE_A) -> None:
    start = datetime(2026, 7, 14, hour, tzinfo=UTC)
    pg_admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,shift_id,staff_id,start_at,end_at,"
        "break_minutes,status,role) VALUES (%s,%s,%s,%s,%s,%s,%s,60,'committed','hall')",
        (
            str(uuid4()),
            DB_TENANT_A,
            store_id,
            f"shift-{staff_id}-{hour}",
            staff_id,
            start,
            start + timedelta(hours=8),
        ),
    )


def _cycle(pg_admin, status: str) -> str:
    """⚠️ **상태를 손으로 꽂을 수 없다.** `schedule_cycle_cas_only` 트리거
    (`0068:60-96`)가 허용하는 것은 딱 셋이다:

    | 전이 | 조건 |
    |---|---|
    | INSERT | `planning` · `current_draft_version=0` · `confirmed_version IS NULL` |
    | → `draft_ready` | `current_draft_version = OLD+1`, `confirmed_version` 불변 |
    | → `confirmed` | `OLD ∈ {draft_ready, approval_required}` · `confirmed_version=OLD.draft` |

    즉 `approval_required` 는 **UPDATE 로 도달할 수 없다**(런타임 승인 경로가 만든다).
    좋은 설계다 — 상태 기계를 우회한 행이 생기지 않는다. 테스트도 그 경로를 따른다.
    """
    cycle_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO schedule_cycles(id,tenant_id,store_id,week_start,timezone,"
        "idempotency_key,created_by) VALUES (%s,%s,%s,%s,'Asia/Seoul',%s,'manager')",
        (cycle_id, DB_TENANT_A, DB_STORE_A, _WEEK, f"cycle-{status}-{uuid4()}"),
    )
    if status == "planning":
        return cycle_id
    pg_admin.execute(
        "UPDATE schedule_cycles SET status='draft_ready',current_draft_version=1,"
        "updated_at=now() WHERE id=%s",
        (cycle_id,),
    )
    if status == "confirmed":
        pg_admin.execute(
            "UPDATE schedule_cycles SET status='confirmed',confirmed_version=1,"
            "updated_at=now() WHERE id=%s",
            (cycle_id,),
        )
    return cycle_id


def _vacancy(pg_admin, absent_staff: str) -> None:
    """공석 1건 — 결근자만 지정한다(후보 스냅샷 없음)."""
    shift_id = str(uuid4())
    start = datetime(2026, 7, 15, 9, tzinfo=UTC)
    end = datetime(2026, 7, 15, 17, tzinfo=UTC)
    pg_admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,shift_id,staff_id,start_at,end_at,"
        "break_minutes,status) VALUES (%s,%s,%s,%s,%s,%s,%s,0,'committed')",
        (shift_id, DB_TENANT_A, DB_STORE_A, f"shift-{absent_staff}", absent_staff, start, end),
    )
    attendance_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'confirmed_absence')",
        (attendance_id, DB_TENANT_A, DB_STORE_A, date(2026, 7, 15), absent_staff),
    )
    pg_admin.execute(
        "INSERT INTO schedule_vacancies(id,tenant_id,store_id,affected_shift_id,"
        "attendance_record_id,absence_evidence_ref,staff_id,shift_start_at,shift_end_at,"
        "payload_hash,idempotency_key,detected_by,detected_at) "
        "VALUES (%s,%s,%s,%s,%s,'evidence:1',%s,%s,%s,%s,%s,'manager',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            shift_id,
            attendance_id,
            absent_staff,
            start,
            end,
            "a" * 64,
            f"vacancy-{absent_staff}-{uuid4()}",
            _NOW,
        ),
    )


class TestTheStaffCanFinallyRead:
    """🔴 **정본 RED.** 이 200 하나가 `F3` 를 연다."""

    def test_a_staff_member_may_read_their_own_schedule(self, client: TestClient) -> None:
        response = _get(client)
        assert response.status_code == 200, response.text
        assert response.json()["data"]["store_id"] == DB_STORE_A

    def test_the_older_reads_are_still_closed_to_staff(self, client: TestClient) -> None:
        """🔒 **양성 대조.** 새 창을 낸 것이지 기존 문을 연 것이 아니다.

        이것이 없으면 누가 `_DASHBOARD_ROLES` 에 `staff` 를 넣어도 위 테스트만 초록이고
        직원이 매장 전원의 초안을 보게 된다.
        """
        for path in ("/v1/schedules", "/v1/vacancies"):
            response = client.get(path, headers=_auth("me"), params=_params())
            assert response.status_code == 403, f"{path}: {response.text}"

    def test_a_manager_cannot_use_the_self_endpoint(self, client: TestClient) -> None:
        """🔒 `/me` 는 **직원 전용**이다. 매니저가 부르면 자기 시프트가 나올 텐데, 그것은
        이 엔드포인트의 계약이 아니다 — 매니저에게는 이미 넓은 읽기가 있다.
        """
        assert _get(client, "manager").status_code == 403

    def test_a_staff_token_claiming_another_store_is_denied(self, client: TestClient) -> None:
        response = client.get(
            "/v1/schedules/me",
            headers=_auth("me-cross-store"),
            params=_params(store_id=DB_STORE_A),
        )
        assert response.status_code == 403, response.text


class TestOnlyMyShiftsComeBack:
    def test_my_committed_shift_is_returned(self, client: TestClient, pg_admin) -> None:
        _commit_shift(pg_admin, _ME)

        data = _get(client).json()["data"]

        assert len(data["shifts"]) == 1
        assert data["shifts"][0]["break_minutes"] == 60
        assert data["shifts"][0]["role"] == "hall"

    def test_a_peers_shift_is_not_returned(self, client: TestClient, pg_admin) -> None:
        """🔒 동료의 근무 시간은 개인정보다. 같은 매장이라도 주지 않는다."""
        _commit_shift(pg_admin, _ME, hour=9)
        _commit_shift(pg_admin, _PEER, hour=14)

        shifts = _get(client).json()["data"]["shifts"]

        assert len(shifts) == 1, shifts
        assert "14" in shifts[0]["start_at"] or "09" in shifts[0]["start_at"]
        # 두 시프트가 다 나오면 위 길이 단언이 깨진다 — 그것이 이 테스트의 요점이다.

    def test_a_shift_outside_the_window_is_not_returned(self, client: TestClient, pg_admin) -> None:
        _commit_shift(pg_admin, _ME)
        response = client.get(
            "/v1/schedules/me",
            headers=_auth("me"),
            params=_params(date_from="2026-08-01", date_to="2026-08-07"),
        )
        assert response.json()["data"]["shifts"] == []

    def test_an_over_long_range_is_refused(self, client: TestClient) -> None:
        """🔒 넓은 조회는 비싸다 — 기존 읽기와 **같은 31일 한도**를 쓴다."""
        response = client.get(
            "/v1/schedules/me",
            headers=_auth("me"),
            params=_params(date_from="2026-07-01", date_to="2026-09-30"),
        )
        assert response.status_code == 422, response.text


class TestTheDraftStaysHidden:
    """🔴 **결정 D-E.** 초안을 보여주지 않고 "구성 중" 만 말한다."""

    def test_no_cycle_reads_as_none(self, client: TestClient) -> None:
        assert _get(client).json()["data"]["cycle_state"] == "none"

    @pytest.mark.parametrize("status", ["planning", "draft_ready"])
    def test_an_unconfirmed_cycle_reads_as_in_progress(
        self, client: TestClient, pg_admin, status: str
    ) -> None:
        _cycle(pg_admin, status)
        assert _get(client).json()["data"]["cycle_state"] == "in_progress"

    def test_a_confirmed_cycle_reads_as_published(self, client: TestClient, pg_admin) -> None:
        _cycle(pg_admin, "confirmed")
        assert _get(client).json()["data"]["cycle_state"] == "published"

    def test_the_response_never_carries_draft_content(self, client: TestClient, pg_admin) -> None:
        """🔒 **모양으로 고정한다.** 나중에 누가 편의를 위해 초안을 얹어도 여기서 걸린다 —
        초안에는 타인 `staff_id`·후보 순위·공정성 심사가 섞여 있다.
        """
        _cycle(pg_admin, "draft_ready")
        data = _get(client).json()["data"]

        assert set(data) == {
            "store_id",
            "date_from",
            "date_to",
            "cycle_state",
            "shifts",
            "vacancies",
            # 🔒 2026-08-23 (C6 Phase 3) 추가. 이 모양 단언이 **제대로 걸었다** — 필드를
            #    더하니 바로 빨개졌다. 담기는 것은 **본인 제출뿐**이고 그 폭은
            #    `test_a_peers_submission_is_not_returned` 가 따로 지킨다.
            "availability",
        }
        body = str(data)
        for leaked in ("candidate_order", "fairness", "assignments", "draft"):
            assert leaked not in body, f"{leaked} 가 새어 나왔다"


class TestVacanciesAreRelatedOnly:
    def test_an_unrelated_vacancy_is_not_listed(self, client: TestClient, pg_admin) -> None:
        """🔒 `vacancy_self_status` 는 *"staff may read only related schedule vacancies"* 로
        막는다. 목록이 그보다 넓으면 **목록 자체가 게이트 우회**가 된다.
        """
        _vacancy(pg_admin, _PEER)

        assert _get(client).json()["data"]["vacancies"] == []

    def test_my_own_absence_vacancy_is_listed(self, client: TestClient, pg_admin) -> None:
        """공허한 통과 방지 — 관련된 공석은 실제로 나온다."""
        _vacancy(pg_admin, _ME)

        vacancies = _get(client).json()["data"]["vacancies"]

        assert len(vacancies) == 1
        # 🔒 결근자·후보 순위를 싣지 않는다.
        assert set(vacancies[0]) == {"vacancy_id", "shift_start_at", "shift_end_at"}


class TestTheStaffCanActuallySubmitAvailability:
    """🔴 **쓰기 문은 있는데 그 열쇠를 주는 읽기가 없었다** (PLAN_54 C6 Phase 3).

    `PUT /v1/schedules/cycles/{cycle_id}/availability/me` 는 `_self_access` 를 지나므로
    **직원 전용**이다 — 설계상 직원이 부르라고 만든 문이다. 그런데 그 문을 열려면 두
    값이 필요하다: 경로의 `cycle_id` 와 본문의 CAS `expected_version`.

    둘 다 직원이 얻을 수 없었다. 스케줄 읽기 5종은 `_DASHBOARD_ROLES` 라 403 이고,
    직원 전용 창(`/v1/schedules/me`)은 `schedule_cycles` 를 읽으면서도 **id 를 버리고**
    `cycle_state` 3-상태 라벨만 남겼다. 그 사이 점주의 초안은
    `blocking_inputs: "…근무가능 미제출"` 로 막혀 있다 — **아무도 제출할 수 없는 입력**을
    기다리면서.

    🔒 그래서 이 클래스의 머리 테스트는 응답이 알려 준 값을 **그대로 PUT 에 넣는다.**
       모양만 맞는 id 를 돌려주는 것으로는 통과하지 못한다.
    """

    def test_the_open_cycle_names_itself_so_the_staff_can_submit(
        self, client: TestClient, pg_admin
    ) -> None:
        cycle_id = _cycle(pg_admin, "planning")
        data = _get(client).json()["data"]
        assert [item["cycle_id"] for item in data["availability"]] == [cycle_id]
        window = data["availability"][0]
        assert window["week_start"] == _WEEK.isoformat()
        assert window["timezone"] == "Asia/Seoul"
        # 아직 낸 적이 없으면 0 이다 — 그 값이 곧 첫 제출의 `expected_version` 이다.
        assert window["version"] == 0

    def test_the_id_it_names_actually_accepts_a_submission(
        self, client: TestClient, pg_admin
    ) -> None:
        """🥇 **모양이 아니라 동작으로** 확인한다 — 알려 준 값을 그대로 문에 넣는다."""

        _cycle(pg_admin, "planning")
        window = _get(client).json()["data"]["availability"][0]
        start = datetime.combine(_WEEK, datetime.min.time(), UTC) + timedelta(days=1, hours=9)
        response = client.put(
            f"/v1/schedules/cycles/{window['cycle_id']}/availability/me",
            headers=_auth("me"),
            json={
                "expected_version": window["version"],
                "available_windows": [
                    {
                        "start_at": start.isoformat(),
                        "end_at": (start + timedelta(hours=8)).isoformat(),
                    }
                ],
                "idempotency_key": f"availability-{uuid4()}",
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["version"] == 1

    def test_what_i_already_submitted_comes_back(self, client: TestClient, pg_admin) -> None:
        """🔒 낸 것을 다시 못 보면 직원은 **덮어쓸 수밖에** 없다 — 그러면 CAS 가 무의미하다."""

        _cycle(pg_admin, "planning")
        window = _get(client).json()["data"]["availability"][0]
        start = datetime.combine(_WEEK, datetime.min.time(), UTC) + timedelta(days=2, hours=10)
        client.put(
            f"/v1/schedules/cycles/{window['cycle_id']}/availability/me",
            headers=_auth("me"),
            json={
                "expected_version": 0,
                "available_windows": [
                    {
                        "start_at": start.isoformat(),
                        "end_at": (start + timedelta(hours=4)).isoformat(),
                    }
                ],
                "unavailable_windows": [
                    {
                        "start_at": (start + timedelta(hours=6)).isoformat(),
                        "end_at": (start + timedelta(hours=9)).isoformat(),
                    }
                ],
                "idempotency_key": f"availability-{uuid4()}",
            },
        )
        again = _get(client).json()["data"]["availability"][0]
        assert again["version"] == 1
        assert len(again["available_windows"]) == 1
        assert len(again["unavailable_windows"]) == 1

    def test_a_cycle_that_already_has_a_draft_is_not_offered(
        self, client: TestClient, pg_admin
    ) -> None:
        """🔒 입력 단계는 `planning` 뿐이다(`schedule_cycle_cas_only` 가 그 순서를 강제한다).

        초안이 이미 만들어진 뒤의 제출은 **어디에도 반영되지 않는데** 화면은 성공으로
        보인다 — 그 침묵을 만들지 않으려면 입구를 주지 않는 것이 맞다.
        """

        _cycle(pg_admin, "draft_ready")
        assert _get(client).json()["data"]["availability"] == []

    def test_no_cycle_means_nothing_to_submit(self, client: TestClient) -> None:
        body = _get(client).json()
        assert body["data"]["availability"] == []
        # 🔒 낼 곳이 없으면 **행동도 없다.** 있다고 말하면 화면이 누를 수 없는 버튼을 만든다.
        assert body["available_actions"] == []

    def test_the_action_is_announced_when_a_window_is_open(
        self, client: TestClient, pg_admin
    ) -> None:
        _cycle(pg_admin, "planning")
        assert _get(client).json()["available_actions"] == ["submit_availability"]

    def test_a_peers_submission_is_not_returned(self, client: TestClient, pg_admin) -> None:
        """🔒 이 창의 폭은 **본인**이다 — 동료가 언제 되는지는 근무표 짜는 사람의 정보다."""

        cycle_id = _cycle(pg_admin, "planning")
        start = datetime.combine(_WEEK, datetime.min.time(), UTC) + timedelta(days=3, hours=9)
        pg_admin.execute(
            "INSERT INTO schedule_availability_versions(id,tenant_id,store_id,cycle_id,"
            "staff_id,version,available_windows,unavailable_windows,preferences,source,"
            "payload_hash,idempotency_key,created_by) VALUES "
            "(%s,%s,%s,%s,%s,1,%s,'[]'::jsonb,'{}'::jsonb,'employee_self',%s,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                cycle_id,
                _PEER,
                json.dumps(
                    [
                        {
                            "start_at": start.isoformat(),
                            "end_at": (start + timedelta(hours=8)).isoformat(),
                        }
                    ]
                ),
                "b" * 64,
                f"peer-{uuid4()}",
                _PEER,
            ),
        )
        window = _get(client).json()["data"]["availability"][0]
        assert window["version"] == 0
        assert window["available_windows"] == []
