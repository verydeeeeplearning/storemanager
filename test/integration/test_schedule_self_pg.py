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
#: 🔴 같은 **테넌트 A** 의 두 번째 매장. `DB_STORE_B` 로는 이 자리를 잴 수 없다 —
#: 그쪽은 테넌트가 달라 RLS 가 먼저 막으므로 질의의 매장 절이 빠져도 초록이다.
_STORE_A2 = "aaaaaaaa-4444-4444-4444-444444444444"
_MANAGER = "self-manager"
_ME = "self-staff-me"
_PEER = "self-staff-peer"
#: 🔴 **전보된 직원** — 세션은 아직 A 를 가리키는데 활성 소속은 A2 하나뿐이다.
#: 소속 조회에서 매장 절이 빠지면 이 사람이 A 의 직원 창을 그대로 연다.
_MOVED = "self-staff-moved"


@pytest.fixture
def client(pg_admin, app_conn_factory) -> TestClient:
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A'),(%s,%s,'A2'),(%s,%s,'B')",
        (DB_STORE_A, DB_TENANT_A, _STORE_A2, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'store_manager','active')",
        (str(uuid4()), DB_TENANT_A, _MANAGER, DB_STORE_A),
    )
    for staff_id in (_ME, _PEER, _MOVED):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
            "self_consent_ref,is_minor) VALUES (%s,%s,%s,%s,'employed','consent:test',false)",
            (str(uuid4()), DB_TENANT_A, staff_id, staff_id),
        )
        # `_MOVED` 는 A 소속을 **받지 않는다** — 그것이 이 사람의 존재 이유다.
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), DB_TENANT_A, staff_id, _STORE_A2 if staff_id == _MOVED else DB_STORE_A),
        )
    # 두 매장을 겸하는 직원은 실제로 흔하다 — 그 사람이 이 파일의 다점포 증인이다.
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (str(uuid4()), DB_TENANT_A, _ME, _STORE_A2),
    )
    identities = {
        "me": ProductIdentity(DB_TENANT_A, _ME, "staff", DB_STORE_A),
        "me-a2": ProductIdentity(DB_TENANT_A, _ME, "staff", _STORE_A2),
        "moved": ProductIdentity(DB_TENANT_A, _MOVED, "staff", DB_STORE_A),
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


def _cycle(pg_admin, status: str, *, store_id: str = DB_STORE_A, week_start: date = _WEEK) -> str:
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
        (cycle_id, DB_TENANT_A, store_id, week_start, f"cycle-{status}-{uuid4()}"),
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


def _vacancy(pg_admin, absent_staff: str, *, store_id: str = DB_STORE_A) -> None:
    """공석 1건 — 결근자만 지정한다(후보 스냅샷 없음).

    ⚠️ `shift_id` 에 매장을 섞는다. 두 매장에 같은 사람의 공석을 하나씩 두는 것이 이
       파일의 다점포 증인인데, 이름이 같으면 두 번째 삽입이 유일성에 걸린다.
    """
    shift_id = str(uuid4())
    start = datetime(2026, 7, 15, 9, tzinfo=UTC)
    end = datetime(2026, 7, 15, 17, tzinfo=UTC)
    pg_admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,shift_id,staff_id,start_at,end_at,"
        "break_minutes,status) VALUES (%s,%s,%s,%s,%s,%s,%s,0,'committed')",
        (
            shift_id,
            DB_TENANT_A,
            store_id,
            f"shift-{absent_staff}-{store_id[:8]}",
            absent_staff,
            start,
            end,
        ),
    )
    attendance_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'confirmed_absence')",
        (attendance_id, DB_TENANT_A, store_id, date(2026, 7, 15), absent_staff),
    )
    pg_admin.execute(
        "INSERT INTO schedule_vacancies(id,tenant_id,store_id,affected_shift_id,"
        "attendance_record_id,absence_evidence_ref,staff_id,shift_start_at,shift_end_at,"
        "payload_hash,idempotency_key,detected_by,detected_at) "
        "VALUES (%s,%s,%s,%s,%s,'evidence:1',%s,%s,%s,%s,%s,'manager',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            store_id,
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


class TestTheInputWindowReachesTheWeekBeingPlanned:
    """🔴 **다음 주 주기가 직원에게 한 번도 보인 적이 없었다** (실측 2026-08-25).

    화면(`StaffSchedule`)은 언제나 **이번 주**를 묻는다(`koreaWeek(new Date())`). 그런데
    근무 가능 입력을 받는 주기는 보통 **다음 주** 것이다 — 이번 주 근무표는 이미
    확정돼 있고, 지금 짜는 것은 다음 주다. 그 둘이 만나지 못하면 직원은 자기 화면에서
    근무 가능을 **낼 수 있는 날이 오지 않는다.**

    ## 왜 코드는 맞아 보였나

    질의는 이렇게 적혀 있었다:

        AND week_start >= (%s::timestamptz - interval '7 days')::date
        AND week_start <= %s::timestamptz::date

    `window_end` 는 `date_to + 1일` 의 **KST 자정**(= 다음 주 월요일 00:00 +09:00)이므로
    `<=` 로 비교하면 다음 주 월요일이 들어올 것처럼 읽힌다. 그런데 `::date` 는 **세션
    TimeZone** 으로 자른다. 세션은 `Etc/UTC` 라(실측) 그 순간은 전날 15:00 UTC 이고,
    잘린 날짜는 **일요일**이다. `nextMonday <= Sunday` 는 거짓 — 시계와 무관하게 **항상**
    하루가 모자랐다(`[[timezone-boundary-defects]]`).

    ⚠️ 아래쪽 절도 같은 하루만큼 밀렸지만 거기서는 아무 일도 없었다 — `week_start` 는
       늘 월요일이라 일요일과 월요일 사이에 고를 것이 없기 때문이다. **한쪽만 증상이
       나오는 것**이 이 결함이 오래 살아남은 이유다.

    ## 왜 테스트가 못 봤나

    이 파일의 모든 주기가 `_WEEK` 에 있었다 — 곧 **묻는 주와 같은 주**다. 그 자리는
    어느 쪽 경계에도 닿지 않으므로, 범위가 하루 좁든 넓든 똑같이 통과한다.
    """

    def test_next_weeks_open_cycle_is_offered_to_the_staff(
        self, client: TestClient, pg_admin
    ) -> None:
        """🥇 **이것이 정상 경로다.** 이번 주는 확정돼 있고 다음 주를 짜는 중이다."""

        next_week = _WEEK + timedelta(days=7)
        cycle_id = _cycle(pg_admin, "planning", week_start=next_week)
        data = _get(client).json()["data"]
        assert [item["cycle_id"] for item in data["availability"]] == [cycle_id]
        assert data["availability"][0]["week_start"] == next_week.isoformat()

    def test_last_weeks_open_cycle_is_still_offered(self, client: TestClient, pg_admin) -> None:
        """양성 대조 — 아래쪽 경계는 원래 열려 있었다(이 절은 고장난 적이 없다)."""

        last_week = _WEEK - timedelta(days=7)
        cycle_id = _cycle(pg_admin, "planning", week_start=last_week)
        data = _get(client).json()["data"]
        assert [item["cycle_id"] for item in data["availability"]] == [cycle_id]

    def test_the_window_does_not_run_on_forever(self, client: TestClient, pg_admin) -> None:
        """🔒 넓히는 것이지 **없애는 것이 아니다.** 두 주 뒤는 이 화면의 이야기가 아니다.

        이 절이 없으면 위 두 테스트는 `week_start` 절을 통째로 지워도 통과한다.
        """

        _cycle(pg_admin, "planning", week_start=_WEEK + timedelta(days=14))
        _cycle(pg_admin, "planning", week_start=_WEEK - timedelta(days=14))
        body = _get(client).json()
        assert body["data"]["availability"] == []
        assert body["available_actions"] == []


class TestTheSelfScreenStaysInTheAskedStore:
    """🔴 직원 창의 매장 절 **넷 다** 아무도 보고 있지 않았다 (2026-08-24).

    `/v1/schedules/me` 는 네 질의를 합쳐 한 화면을 만든다:

        shifts              본인 확정 근무      (`schedules.py` L3029)
        schedule_cycles     주기 상태 라벨      (L3113)
        schedule_cycles     가용성 입력 창      (L3148)
        schedule_vacancies  관련 공석           (L3189)

    넷 다 매장을 가르는 것이 `AND store_id=%s` **하나뿐**이다 — 근무표에는 매장을 아는
    RLS 정책이 없다(`schedule_cycles`·`shifts`·`schedule_vacancies` 의 정책은 전부
    `tenant_id` 만 본다). 그런데 이 파일의 "다른 매장" 은 `DB_STORE_B` = **테넌트 B** 라
    RLS 가 먼저 막아, 네 절을 하나씩 `(store_id=%s OR TRUE)` 로 바꿔도 스위트가 전부
    초록이었다(뮤테이션 실측).

    🔒 **두 매장을 겸하는 직원**이 그 방어를 걷어낸다. 그 사람의 A 화면에 A2 근무와 A2
       공석이 얹히고, A2 가 확정됐다는 이유로 A 근무표가 **"게시됨"** 으로 보인다.
       셋 다 오류가 아니라 **정상 200** 이라 흔적이 없다.

    ⚠️ 네 축을 한 클래스에서 함께 본다 — 하나만 고치고 나머지를 놓치는 것이 이 화면의
       실제 실패 모양이기 때문이다(실측으로 넷 다 비어 있었다).
    """

    def test_my_shift_at_the_other_store_does_not_show_up_here(
        self, client: TestClient, pg_admin
    ) -> None:
        """같은 사람의 근무라도 **물은 매장의 것**만 보여야 한다."""

        _commit_shift(pg_admin, _ME, hour=9)
        _commit_shift(pg_admin, _ME, hour=13, store_id=_STORE_A2)

        def shift_ids(token: str, store_id: str) -> list[str]:
            response = _get(client, token, store_id=store_id)
            assert response.status_code == 200, response.text
            return [str(item["shift_id"]) for item in response.json()["data"]["shifts"]]

        # 🔒 양방향으로 본다 — 한쪽만 보면 *"항상 A 것만 준다"* 는 구현도 통과한다.
        assert shift_ids("me", DB_STORE_A) == [f"shift-{_ME}-9"]
        assert shift_ids("me-a2", _STORE_A2) == [f"shift-{_ME}-13"]

    def test_the_other_stores_confirmed_week_does_not_publish_this_one(
        self, client: TestClient, pg_admin
    ) -> None:
        """A2 가 확정됐다고 A 근무표가 **"게시됨"** 이 되면 안 된다.

        직원에게 `published` 는 *"내 근무가 정해졌다"* 는 뜻이다. 남의 매장이 확정된 것을
        보고 출근하러 오면 그날 그 매장에 그 사람의 자리가 없다.
        """

        _cycle(pg_admin, "planning")
        _cycle(pg_admin, "confirmed", store_id=_STORE_A2)

        def state(token: str, store_id: str) -> str:
            return str(_get(client, token, store_id=store_id).json()["data"]["cycle_state"])

        assert state("me", DB_STORE_A) == "in_progress"
        assert state("me-a2", _STORE_A2) == "published"

    def test_the_input_window_names_only_this_stores_cycle(
        self, client: TestClient, pg_admin
    ) -> None:
        """가용성 창이 남의 매장 주기를 이름 지어 주면, 직원이 **그쪽에** 근무가능을 낸다.

        그 제출은 거절되지 않는다 — `cycle_id` 가 실재하기 때문이다.
        """

        at_a = _cycle(pg_admin, "planning")
        at_a2 = _cycle(pg_admin, "planning", store_id=_STORE_A2)

        def cycle_ids(token: str, store_id: str) -> list[str]:
            data = _get(client, token, store_id=store_id).json()["data"]
            return [str(item["cycle_id"]) for item in data["availability"]]

        assert cycle_ids("me", DB_STORE_A) == [at_a]
        assert cycle_ids("me-a2", _STORE_A2) == [at_a2]

    def test_a_vacancy_at_the_other_store_is_not_listed_here(
        self, client: TestClient, pg_admin
    ) -> None:
        """본인 결근이라 **관련성**은 통과하는 공석이다 — 남는 벽은 매장 절뿐이다."""

        _vacancy(pg_admin, _ME, store_id=_STORE_A2)

        assert _get(client).json()["data"]["vacancies"] == [], (
            "다른 매장의 공석이 이 매장 화면에 떴다 — 직원은 자기가 일하지 않는 매장의 "
            "빈자리를 메우라는 제안을 받는다."
        )
        # 🔒 공허한 통과 방지: 그 공석은 A2 화면에서는 실제로 보인다.
        assert len(_get(client, "me-a2", store_id=_STORE_A2).json()["data"]["vacancies"]) == 1

    @pytest.mark.security
    def test_a_transferred_employee_cannot_open_the_old_stores_screen(
        self, client: TestClient
    ) -> None:
        """🔒 **세션이 가리키는 매장과 실제 소속이 갈릴 수 있다.**

        `_self_access` 는 두 겹이다 — ① 요청한 매장이 **세션의 매장**과 같은가
        ② 그 매장에 **활성 소속**인가. ①만으로는 부족하다. A 에서 A2 로 전보된 직원의
        세션은 갱신 전까지 A 를 가리키므로 ①을 통과하고, 그때 ②의 매장 절이 빠지면
        *"어딘가에 소속돼 있다"* 만으로 옛 매장 화면이 열린다.

        그 화면에는 옛 동료들의 근무 주기와 공석이 들어 있다.
        """

        response = _get(client, "moved")

        assert response.status_code == 403, response.text
        # 🔒 양성 대조: 같은 요청이 실제 소속 직원에게는 열린다 — 403 이 매장 때문임을 고정한다.
        assert _get(client).status_code == 200
