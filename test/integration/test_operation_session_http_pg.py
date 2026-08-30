"""점검 세션을 **제품에서 시작할 수 있는가** (PLAN_54 C5 Phase 1).

## 무엇이 있었나 (실측 2026-08-23)

`PostgresOperationSessionService` 는 세션 수명주기를 전부 갖고 있다 —
`schedule_session`·`open_session`·`close_session`. 그런데 라우터가 노출하는 것은
**읽기와 항목 조작뿐**이었다:

    GET  /v1/operations/sessions/{id}
    POST /v1/operations/sessions/{id}/items/{item}/evidence
    POST /v1/operations/sessions/{id}/items/{item}/waive
    POST /v1/operations/sessions/{id}/reassign
    POST /v1/operations/sessions/{id}/notification-previews

즉 **세션을 만드는 문이 없었다.** 증빙을 낼 수는 있는데 낼 세션이 생기지 않는다.
`schedule_session` 의 production 호출자는 **0건**이고, 부르는 것은 테스트뿐이다 —
테스트가 서비스를 직접 조립하므로 이음매(HTTP)는 한 번도 실행되지 않았다
([[seam-verification-both-sides]] · [[readers-without-a-writer]]).

🔴 기존 통합 테스트가 그 모양을 그대로 보여 준다: 템플릿·증빙은 `client.post`, 세션 생성은
   `service.schedule_session(...)`. 한 파일 안에서 절반만 HTTP 를 탄다.

⚠️ 그 메서드의 docstring 은 *"intentionally not exposed as a public HTTP route"* 라고
   적고 있었다. 근거를 찾아보니 **설계 결정이 아니라 대규모 WIP 스냅샷 커밋**(2026-07-17)
   에서 온 문장이고, 그때는 제품 표면이 아예 없었다. PLAN_54 C5 Phase 1 이 이것을 뒤집는다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.operation_session import OperationSessionState
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)
BUSINESS_DATE = "2026-07-14"
OWNER = "f02-http-owner"
STAFF = "f02-http-staff"
AUDITOR = "f02-http-auditor"
MANAGER_B = "f02-http-manager-b"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _template_payload(store_id: str = DB_STORE_A) -> dict[str, Any]:
    return {
        "storeId": store_id,
        "operationKind": "open",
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


def _schedule_payload(store_id: str = DB_STORE_A, assignee: str = STAFF) -> dict[str, Any]:
    return {
        "storeId": store_id,
        "operationKind": "open",
        "businessDate": BUSINESS_DATE,
        "templateVersion": 1,
        "dueAt": (NOW + timedelta(hours=1)).isoformat(),
        "assignments": [{"itemId": "fridge-temperature", "assigneeId": assignee}],
    }


@pytest.fixture
def f02_http(seed_tenants, pg_admin, app_conn_factory):
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, AUDITOR, DB_STORE_A, "auditor"),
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
        "auditor": ProductIdentity(DB_TENANT_A, AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, MANAGER_B, "store_manager", DB_STORE_B),
    }
    app = FastAPI()
    app.include_router(
        create_operation_session_router(
            identity_resolver=lambda token: identities[token],
            service=PostgresOperationSessionService(app_conn_factory, clock=lambda: NOW),
        )
    )
    client = TestClient(app)
    created = client.post(
        "/v1/operations/templates", headers=_auth("owner"), json=_template_payload()
    )
    assert created.status_code == 201, created.text
    return client


def test_a_manager_can_start_a_session_over_http(f02_http):
    """🔴 이 문이 없어서 점검은 제품에서 **시작될 수 없었다.**"""

    response = f02_http.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    )

    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["sessionId"]
    assert data["lifecycle"] == OperationSessionState.SCHEDULED


def test_scheduling_twice_returns_the_same_session(f02_http):
    """🔒 **멱등이 HTTP 를 건너와야 한다.**

    서비스는 이미 (매장·종류·영업일·템플릿버전)으로 중복을 접는다. 그 성질이 라우트에서
    깨지면 새로고침·중복 클릭 한 번이 같은 날 점검을 **둘**로 만들고, 그러면 어느 쪽에
    증빙을 냈는지가 갈린다.
    """

    first = f02_http.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    )
    second = f02_http.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    )

    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["data"]["sessionId"] == second.json()["data"]["sessionId"]


def test_opening_a_session_moves_it_to_in_progress(f02_http):
    """개시가 없으면 세션은 만들어진 채로 영원히 `scheduled` 다."""

    session_id = f02_http.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    ).json()["data"]["sessionId"]

    opened = f02_http.post(
        f"/v1/operations/sessions/{session_id}/open?storeId={DB_STORE_A}",
        headers=_auth("owner"),
    )

    assert opened.status_code == 200, opened.text
    # 🔒 계약 enum 을 인용한다 — 손으로 적었다가 `in_progress` 라고 지어냈고, 계약은
    #    `open` 이었다. 문자열을 복제하면 테스트가 계약이 아니라 내 기억을 검사한다.
    assert opened.json()["data"]["lifecycle"] == OperationSessionState.OPEN


def test_closing_before_the_work_is_done_is_refused(f02_http):
    """🔒 완료 계약을 만족하지 않은 채 닫히면 *"점검했다"* 가 거짓이 된다.

    ⚠️ 거절은 **500 이 아니라** 갈래가 있는 응답이어야 한다 — 화면이 "왜 못 닫는지" 를
       말할 수 있어야 점주가 다음 행동을 안다.
    """

    session_id = f02_http.post(
        "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
    ).json()["data"]["sessionId"]
    f02_http.post(
        f"/v1/operations/sessions/{session_id}/open?storeId={DB_STORE_A}", headers=_auth("owner")
    )

    closed = f02_http.post(
        f"/v1/operations/sessions/{session_id}/close?storeId={DB_STORE_A}",
        headers=_auth("owner"),
    )

    assert closed.status_code in {409, 422}, closed.text
    assert closed.status_code != 500


def test_staff_and_auditors_cannot_start_or_open_a_session(f02_http):
    """🔒 세션을 **여는 것**은 관리 행위다(`_MANAGE_ROLES`). 증빙 제출과는 다른 권한이다."""

    for token in ("staff", "auditor"):
        started = f02_http.post(
            "/v1/operations/sessions", headers=_auth(token), json=_schedule_payload()
        )
        assert started.status_code == 403, f"{token}: {started.text}"

    # 🔒 양성 대조 — 같은 요청이 점주에게는 통한다(요청 자체가 잘못된 게 아니다).
    assert (
        f02_http.post(
            "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
        ).status_code
        == 201
    )


def test_a_session_never_crosses_the_tenant_boundary(f02_http):
    """🔒 다른 사업자의 매장에 점검을 꽂을 수 없다."""

    response = f02_http.post(
        "/v1/operations/sessions",
        headers=_auth("tenant-b"),
        json=_schedule_payload(store_id=DB_STORE_A),
    )

    # 🔒 **정확한 코드를 못박는다.** `{403, 404}` 로 느슨하게 두면 라우트가 아예 없을 때도
    #    통과한다 — 실제로 이 파일의 RED 단계에서 이 테스트만 홀로 초록이었다(공허한 통과).
    assert response.status_code == 403, response.text

    # 🔒 양성 대조 — 라우트는 살아 있다. 위 403 이 "없어서" 가 아니라 "막아서" 임을 보인다.
    assert (
        f02_http.post(
            "/v1/operations/sessions", headers=_auth("owner"), json=_schedule_payload()
        ).status_code
        == 201
    )
