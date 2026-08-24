"""점검 세션 **목록** — 오늘 무엇이 있는지 찾을 수 있는가 (PLAN_54 C5 Phase 2).

## 무엇이 있었나 (실측 2026-08-23)

세션을 **하나** 읽는 길은 있다(`GET /v1/operations/sessions/{id}`). 그런데 목록이 없어서
화면은 그 id 를 **이미 알고 있어야** 한다 — 오늘의 점검이 무엇인지 물을 방법이 없다.
서비스에도 목록 메서드가 없었다(`get_session` 하나뿐).

즉 C5 Phase 1 이 세션을 만드는 문을 열었지만, 만든 뒤 **다시 찾아갈 길**이 없다.

## 이 파일이 고정하는 것

🔒 **요약은 상세와 같은 말을 해야 한다.** 목록이 `attentionRequired` 를 자기 방식으로
   계산하면, 같은 세션이 목록에서는 정상이고 상세에서는 예외일 수 있다. 화면 둘이 한
   사실에 대해 다른 말을 하는 것이고, 그 어긋남은 **오류가 아니라 조용한 불일치**다
   ([[upsert-tests-half-the-code]] — 한 값을 만드는 코드가 둘이면 테스트는 대개 한쪽만 탄다).

🔒 **목록은 가볍다.** 상세 DTO 는 항목·감사 타임라인·알림 미리보기를 전부 싣는다. 30일치를
   그렇게 주면 화면 한 장이 수 MB 다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)
OWNER = "f02-list-owner"
STAFF = "f02-list-staff"
MANAGER_B = "f02-list-manager-b"
#: 🔒 같은 **테넌트 A** 의 두 번째 매장. `DB_STORE_B` 는 테넌트 B 라 RLS 가 먼저 막으므로
#: 다점포 분리는 그것으로 확인되지 않는다 — 질의의 `AND store_id=%s` 만이 가른다.
STORE_A2 = "aaaaaaaa-9999-4999-8999-999999999999"
MANAGER_A2 = "f02-list-manager-a2"
STAFF_A2 = "f02-list-staff-a2"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _template_payload(store_id: str, operation_kind: str = "open") -> dict[str, Any]:
    return {
        "storeId": store_id,
        "operationKind": operation_kind,
        "effectiveFrom": NOW.isoformat(),
        "timezone": "Asia/Seoul",
        "calendarRule": "business-day",
        "items": [
            {
                "itemId": "fridge-temperature",
                "label": "냉장고 온도 확인",
                "requiredRole": "staff",
                "dueOffsetMinutes": 30,
                "severityOnMiss": "critical",
                "evidenceRule": {
                    "allowedKinds": ["photo", "acknowledgment"],
                    "minimumCount": 2,
                    "acknowledgmentRequired": True,
                },
                "privacyClass": "internal",
            }
        ],
    }


def _schedule_payload(
    store_id: str = DB_STORE_A,
    *,
    business_date: str = "2026-07-14",
    operation_kind: str = "open",
    assignee: str = STAFF,
) -> dict[str, Any]:
    return {
        "storeId": store_id,
        "operationKind": operation_kind,
        "businessDate": business_date,
        "templateVersion": 1,
        "dueAt": (NOW + timedelta(hours=1)).isoformat(),
        "assignments": [{"itemId": "fridge-temperature", "assigneeId": assignee}],
    }


@pytest.fixture
def f02_list(seed_tenants, pg_admin, app_conn_factory):
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, MANAGER_B, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, STAFF, "staff", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, MANAGER_B, "store_manager", DB_STORE_B),
        # 매장 전환기가 두 번째 매장을 고른 **같은** 점주. 서비스가 identity 의 매장으로
        # 요청을 고정하므로(`_require_store`) 토큰이 따로 있어야 한다.
        "owner-a2": ProductIdentity(DB_TENANT_A, OWNER, "owner", STORE_A2),
        # 두 번째 매장에만 소속된 점장. `owner` 와 달리 tenant-wide 가 아니다.
        "manager-a2": ProductIdentity(DB_TENANT_A, MANAGER_A2, "store_manager", STORE_A2),
    }
    app = FastAPI()
    app.include_router(
        create_operation_session_router(
            identity_resolver=lambda token: identities[token],
            service=PostgresOperationSessionService(app_conn_factory, clock=lambda: NOW),
        )
    )
    client = TestClient(app)
    for store_id in (DB_STORE_A, DB_STORE_B):
        token = "owner" if store_id == DB_STORE_A else "tenant-b"
        created = client.post(
            "/v1/operations/templates", headers=_auth(token), json=_template_payload(store_id)
        )
        assert created.status_code == 201, created.text
    return client


def _sessions(client: TestClient, token: str, *, store_id: str = DB_STORE_A, query: str = ""):
    response = client.get(
        f"/v1/operations/sessions?storeId={store_id}{query}", headers=_auth(token)
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["sessions"]


def test_a_store_can_list_the_sessions_it_has(f02_list):
    """🔴 목록이 없어서 화면은 세션 id 를 **이미 알고 있어야** 했다."""

    created = f02_list.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    )
    assert created.status_code == 201, created.text

    sessions = _sessions(f02_list, "owner")

    assert [item["sessionId"] for item in sessions] == [created.json()["data"]["sessionId"]]
    assert sessions[0]["businessDate"] == "2026-07-14"
    assert sessions[0]["operationKind"] == "open"


def test_the_summary_says_the_same_thing_as_the_detail(f02_list):
    """🔒 **한 사실에 두 말이 나오면 안 된다.**

    목록이 `attentionRequired`·`briefingProjection` 을 자기 방식으로 계산하면 같은 세션이
    목록에서는 정상이고 상세에서는 예외일 수 있다. 그 어긋남은 오류가 아니라 조용한
    불일치라 아무도 알아채지 못한다.
    """

    session_id = f02_list.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    ).json()["data"]["sessionId"]

    summary = next(item for item in _sessions(f02_list, "owner") if item["sessionId"] == session_id)
    detail = f02_list.get(
        f"/v1/operations/sessions/{session_id}?storeId={DB_STORE_A}", headers=_auth("owner")
    ).json()["data"]

    assert summary["lifecycle"] == detail["lifecycle"]
    assert summary["attentionRequired"] == detail["attentionRequired"]
    assert summary["briefingProjection"] == detail["briefingProjection"]


def test_the_summary_and_detail_agree_when_something_actually_went_wrong(f02_list):
    """🔒 위 대조의 **양성 대조**.

    정상 세션끼리는 둘 다 `False` 라 우연히 같을 수 있다. 예외가 실제로 있는 세션에서도
    같아야 그 검사가 무언가를 잰다.
    """

    session_id = f02_list.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    ).json()["data"]["sessionId"]
    f02_list.post(
        f"/v1/operations/sessions/{session_id}/open?storeId={DB_STORE_A}", headers=_auth("owner")
    )
    # 🔒 **상태를 손으로 심지 않는다.** `operation_sessions` 는 CAS 트리거가 지키고 있어
    #    직접 UPDATE 가 거부된다(실측) — 그리고 그게 옳다. 예외는 제품이 실제로 만드는
    #    방식으로 만든다: 판정이 불확실한 증빙.
    graded = f02_list.post(
        f"/v1/operations/sessions/{session_id}/items/fridge-temperature/evidence"
        f"?storeId={DB_STORE_A}",
        headers=_auth("staff"),
        json={
            "expectedVersion": 2,
            "evidenceRef": "object:operation-photo-1",
            "kind": "photo",
            "observedAt": (NOW - timedelta(minutes=2)).isoformat(),
            "contentSha256": "a" * 64,
            "targetStatus": "uncertain",
            "deterministicCheckRefs": ["check:file-integrity:ok"],
            "retentionUntil": (NOW + timedelta(days=30)).isoformat(),
        },
    )
    assert graded.status_code == 200, graded.text

    summary = next(item for item in _sessions(f02_list, "owner") if item["sessionId"] == session_id)
    detail = f02_list.get(
        f"/v1/operations/sessions/{session_id}?storeId={DB_STORE_A}", headers=_auth("owner")
    ).json()["data"]

    assert detail["attentionRequired"] is True, "전제 위반: 예외 세션을 만들지 못했다"
    assert summary["attentionRequired"] == detail["attentionRequired"]
    assert summary["briefingProjection"] == detail["briefingProjection"] == "exception"


def test_the_summary_counts_the_items_without_shipping_them(f02_list, pg_admin):
    """🔒 목록은 **가볍다.** 항목 배열·감사 타임라인을 실으면 30일치가 수 MB 다.

    그런데 개수는 있어야 한다 — 없으면 화면이 "무엇이 남았나" 를 알려고 세션마다 상세를
    부르고, 결국 같은 무게가 요청 수로 옮겨갈 뿐이다.
    """

    session_id = f02_list.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    ).json()["data"]["sessionId"]
    pg_admin.execute(
        "UPDATE operation_session_items SET status='missing' WHERE session_id=%s", (session_id,)
    )

    summary = next(item for item in _sessions(f02_list, "owner") if item["sessionId"] == session_id)

    assert summary["itemCounts"] == {"total": 1, "missing": 1}
    assert "items" not in summary
    assert "auditTimeline" not in summary


def test_the_list_stops_at_the_store_and_tenant_boundary(f02_list):
    """🔒 목록은 매장 운영 상태를 담는다 — 새면 남의 가게가 무엇을 놓쳤는지가 넘어간다."""

    f02_list.post("/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload())
    f02_list.post(
        "/v1/operations/sessions",
        headers=_auth("tenant-b"),
        json=_schedule_payload(store_id=DB_STORE_B),
    )

    mine = _sessions(f02_list, "owner")
    theirs = _sessions(f02_list, "tenant-b", store_id=DB_STORE_B)

    assert len(mine) == 1 and len(theirs) == 1
    assert mine[0]["sessionId"] != theirs[0]["sessionId"]

    # 🔒 남의 매장을 **지목해도** 열리지 않는다.
    denied = f02_list.get(
        f"/v1/operations/sessions?storeId={DB_STORE_A}", headers=_auth("tenant-b")
    )
    assert denied.status_code == 403, denied.text


def test_the_business_date_range_narrows_the_list(f02_list):
    """30일치를 한 번에 주지 않으려면 범위가 있어야 한다."""

    f02_list.post(
        "/v1/operations/sessions",
        headers=_auth("owner"),
        json=_schedule_payload(business_date="2026-07-14"),
    )
    f02_list.post(
        "/v1/operations/sessions",
        headers=_auth("owner"),
        json=_schedule_payload(business_date="2026-07-15"),
    )

    assert len(_sessions(f02_list, "owner")) == 2
    narrowed = _sessions(f02_list, "owner", query="&from=2026-07-15&to=2026-07-15")
    assert [item["businessDate"] for item in narrowed] == ["2026-07-15"]


def test_staff_can_read_the_list(f02_list):
    """🔒 읽기 권한은 `get_session` 과 **같은 집합**이다 — 직원도 자기 점검을 봐야 한다.

    목록만 더 좁히면 직원은 상세를 열 수는 있는데 찾아갈 수는 없는 상태가 된다.
    """

    f02_list.post("/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload())

    assert len(_sessions(f02_list, "staff")) == 1


class TestTwoStoresOfOneTenantStayApart:
    """🔴 점검 세션 모듈에 다점포 분리를 확인하는 테스트가 **하나도 없었다** (2026-08-24).

    실측: `operation_sessions.py` 의 `store_id=%s` **17곳을 하나씩** 항상 참인 절로 바꿔
    관련 스위트를 돌렸더니 **17번 모두 128건 전부 초록**이었다. 한 곳도 빠짐없이 무검증이다.

    이 파일의 두 번째 매장이 `DB_STORE_B` = **테넌트 B** 였기 때문이다. 교차테넌트는
    RLS 가 먼저 막으므로, 매장 절이 통째로 빠져도 그 테스트들은 초록이다.

    🔒 **그런데 F02 의 RLS 는 매장을 안다** — 다른 테이블들과 달리 정책이
    `app.f02_has_store_role(store_id, …)` 다. 즉 점장·직원 경로에서는 RLS 가 매장을 한 번
    더 자른다. 다만 그 함수 안에서 **`owner`·`hq_admin` 은 매장 조건을 건너뛴다**
    (`migrations/0062_f02_operation_sessions.sql`):

        AND (app.current_actor_role() IN ('owner','hq_admin')
             OR membership.store_id = p_store_id)

    ⚠️ 그러므로 이 무검증의 정확한 표면은 *"모든 역할"* 이 아니라 **tenant-wide 역할의
       경로**다. 점주에게는 질의의 `AND store_id=%s` 가 두 매장을 가르는 **유일한** 것이고,
       바로 그 점주가 `StoreSwitcher` 로 매장을 오가는 사람이다.

    ⚠️ 무력화 형태에 함정이 있다 — `%s IS NOT NULL` 로 바꾸면 매장 id 가 파이썬 `str` 이라
       psycopg 가 타입 없이 보내고 Postgres 가 질의를 **거절**한다. 그러면 파일 전체가
       빨개져 *"다들 잡고 있다"* 로 읽힌다(마진 쪽에서 실제로 한 번 오독했다).
       `(store_id=%s OR TRUE)` 로 비교를 남겨야 진짜 답을 얻는다.
    """

    def _open_second_store(self, client: TestClient, pg_admin: Any) -> None:
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
            (STORE_A2, DB_TENANT_A),
        )
        for actor, role in ((MANAGER_A2, "store_manager"), (STAFF_A2, "staff")):
            pg_admin.execute(
                "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
                "VALUES (%s,%s,%s,%s,%s,'active')",
                (str(uuid4()), DB_TENANT_A, actor, STORE_A2, role),
            )
        created = client.post(
            "/v1/operations/templates",
            headers=_auth("owner-a2"),
            json=_template_payload(STORE_A2),
        )
        assert created.status_code == 201, created.text

    @staticmethod
    def _schedule(client: TestClient, token: str, payload: dict[str, Any]) -> str:
        created = client.post("/v1/operations/sessions", headers=_auth(token), json=payload)
        assert created.status_code == 201, created.text
        return str(created.json()["data"]["sessionId"])

    def test_the_list_shows_only_the_store_that_was_asked_for(self, f02_list, pg_admin):
        """점주가 매장을 바꾸면 목록도 바뀌어야 한다."""

        self._open_second_store(f02_list, pg_admin)
        at_a = self._schedule(f02_list, "owner", _schedule_payload())
        at_a2 = self._schedule(f02_list, "owner-a2", _schedule_payload(STORE_A2, assignee=STAFF_A2))

        first = [item["sessionId"] for item in _sessions(f02_list, "owner")]
        second = [item["sessionId"] for item in _sessions(f02_list, "owner-a2", store_id=STORE_A2)]

        assert first == [at_a], (
            "다른 매장의 점검이 이 매장 목록에 섞였다 — 목록 질의의 매장 절이 무시되고 있다. "
            "화면은 정상으로 렌더되고 항목 수만 조용히 늘어난다."
        )
        # 🔒 반대 방향도 본다. 한쪽만 보면 *"항상 A 만 돌려준다"* 는 구현도 통과한다.
        assert second == [at_a2]

    @pytest.mark.security
    def test_neither_layer_hands_over_another_stores_session_by_id(self, f02_list, pg_admin):
        """🔒 **두 층이 같은 답을 내는가.**

        A2 의 사람이 `storeId=A2` 로 매장 가드를 **통과한 뒤** A 의 세션 id 를 집는다.

        * 점장은 RLS 가 막는다 — `f02_has_store_role` 이 `membership.store_id` 를 본다.
        * 점주는 **RLS 가 막지 않는다**(위 docstring 의 예외 절). 질의의 매장 절이
          유일한 방어이고, 그것이 없으면 다른 매장의 세션이 **정상 200 응답**으로 나온다 —
          403 이 아니므로 로그에도 흔적이 남지 않는다.

        둘을 한 테스트에서 보는 이유: 한 층만 확인하면 *"다른 층이 하고 있겠지"* 가 되고,
        이 레포는 그 가정이 틀렸던 자리를 이미 여러 번 겪었다.
        """

        self._open_second_store(f02_list, pg_admin)
        at_a = self._schedule(f02_list, "owner", _schedule_payload())
        detail = f"/v1/operations/sessions/{at_a}?storeId={STORE_A2}"

        as_owner = f02_list.get(detail, headers=_auth("owner-a2"))
        as_manager = f02_list.get(detail, headers=_auth("manager-a2"))

        assert as_owner.status_code == 404, as_owner.text
        assert as_owner.json()["detail"] == "operation_resource_not_found"
        assert as_manager.status_code == 404, as_manager.text
