"""점검 증빙의 **보존 기간은 누가 정하는가** (PLAN_54 C5 Phase 4).

## 무엇이 있었나 (실측 2026-08-23)

`EvidenceSubmitBody.retention_until` 은 **필수**였고 값을 정하는 정책이 레포 어디에도
없었다. 계획서·SSOT 는 *"사진 보존 기간과 signed URL 정책"* 을 비용 항목으로만 언급하고
숫자를 정하지 않았다. 그리고 그 컬럼으로 **파기하는 코드도 없다**(`retention_until` 을
읽는 곳은 삽입뿐).

즉 증빙을 내는 쪽이 *"이 기록을 언제까지 보관할지"* 를 스스로 적어 보내고 있었다.

## 🔒 보존 기간은 클라이언트가 정할 값이 아니다

화면이 정하면 그 화면이 **개인정보 보존 정책의 출처**가 된다. 그리고 클라이언트를 믿으면
누구든 `retentionUntil: 2099-01-01` 을 보내 우리가 10년치 사진을 들고 있게 만들 수 있다.
정책은 서버가 소유하고, 클라이언트 값은 **정책 상한으로 깎는다.**

⚠️ 더 **짧은** 값은 그대로 받는다 — 최소보관 원칙에 맞는 방향이라 막을 이유가 없다.

보존 기간 **1년**: 노무·위생 분쟁이 대개 그 안에 제기된다(태환 결정 2026-08-23).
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
    OPERATION_EVIDENCE_RETENTION_DAYS,
    PostgresOperationSessionService,
    create_operation_session_router,
)

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)
OWNER = "f02-ret-owner"
STAFF = "f02-ret-staff"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _evidence_body(**overrides: Any) -> dict[str, Any]:
    body = {
        "expectedVersion": 2,
        "evidenceRef": "ack:session:fridge-temperature",
        "kind": "acknowledgment",
        "observedAt": (NOW - timedelta(minutes=1)).isoformat(),
        "contentSha256": "b" * 64,
        "targetStatus": "done",
        "deterministicCheckRefs": [],
    }
    body.update(overrides)
    return body


@pytest.fixture
def f02_retention(seed_tenants, pg_admin, app_conn_factory):
    for actor, role in ((OWNER, "owner"), (STAFF, "staff")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, STAFF, "staff", DB_STORE_A),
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
        "/v1/operations/templates",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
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
                        "allowedKinds": ["acknowledgment"],
                        "minimumCount": 1,
                        "acknowledgmentRequired": True,
                    },
                    "privacyClass": "internal",
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    session_id = client.post(
        "/v1/operations/sessions",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "operationKind": "open",
            "businessDate": "2026-07-14",
            "templateVersion": 1,
            "dueAt": (NOW + timedelta(hours=1)).isoformat(),
            "assignments": [{"itemId": "fridge-temperature", "assigneeId": STAFF}],
        },
    ).json()["data"]["sessionId"]
    client.post(
        f"/v1/operations/sessions/{session_id}/open?storeId={DB_STORE_A}", headers=_auth("owner")
    )
    return client, session_id


def _submit(client: TestClient, session_id: str, body: dict[str, Any]):
    return client.post(
        f"/v1/operations/sessions/{session_id}/items/fridge-temperature/evidence"
        f"?storeId={DB_STORE_A}",
        headers=_auth("staff"),
        json=body,
    )


def _retention(pg_admin: Any, session_id: str) -> datetime:
    row = pg_admin.execute(
        "SELECT retention_until FROM operation_item_evidence WHERE session_id=%s "
        "ORDER BY received_at DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    assert row is not None, "증빙이 저장되지 않았다"
    return row["retention_until"]


def test_the_server_sets_retention_when_the_client_does_not(f02_retention, pg_admin):
    """🔴 그 전에는 **필수**였다 — 화면이 보존 기간을 적어 보내야 했다.

    그러면 그 화면이 개인정보 보존 정책의 출처가 된다.
    """

    client, session_id = f02_retention

    response = _submit(client, session_id, _evidence_body())

    assert response.status_code == 200, response.text
    assert _retention(pg_admin, session_id) == NOW + timedelta(
        days=OPERATION_EVIDENCE_RETENTION_DAYS
    )


def test_a_client_cannot_make_us_hold_evidence_longer_than_policy(f02_retention, pg_admin):
    """🔒 클라이언트를 믿으면 누구든 10년치 사진을 들고 있게 만들 수 있다."""

    client, session_id = f02_retention

    response = _submit(
        client,
        session_id,
        _evidence_body(retentionUntil=(NOW + timedelta(days=3650)).isoformat()),
    )

    assert response.status_code == 200, response.text
    assert _retention(pg_admin, session_id) == NOW + timedelta(
        days=OPERATION_EVIDENCE_RETENTION_DAYS
    ), "정책 상한으로 깎이지 않았다"


def test_a_shorter_retention_is_kept(f02_retention, pg_admin):
    """⚠️ 더 짧은 값은 그대로 받는다 — 최소보관 원칙에 맞는 방향이라 막을 이유가 없다.

    🔒 이 양성 대조가 없으면 위 검사는 *"항상 정책값으로 덮어쓴다"* 로도 통과한다.
    """

    client, session_id = f02_retention
    shorter = NOW + timedelta(days=7)

    response = _submit(client, session_id, _evidence_body(retentionUntil=shorter.isoformat()))

    assert response.status_code == 200, response.text
    assert _retention(pg_admin, session_id) == shorter


def test_retention_still_has_to_be_in_the_future(f02_retention):
    """이미 지난 보존 기한은 *"내자마자 파기 대상"* 이다 — 받아 두고 지우지 않으면 거짓이 된다."""

    client, session_id = f02_retention

    response = _submit(
        client,
        session_id,
        _evidence_body(retentionUntil=(NOW - timedelta(days=1)).isoformat()),
    )

    assert response.status_code in {400, 422}, response.text


def test_nothing_purges_by_retention_yet_and_that_gap_is_registered() -> None:
    """⬜ **등재된 공백** — 보존 기한을 적기만 하고 **파기하지 않는다.**

    `retention_until` 을 읽는 production 코드는 삽입뿐이다. 즉 지금 이 값은 *약속*이고
    집행자가 없다. 파기 워커가 생기는 순간 이 검사가 빨개져서, 그때 **무엇을 지우는지**
    (증빙 행만인지 저장소 객체까지인지)를 정하게 만든다.

    ⚠️ 사본을 늘리는 보호는 노출을 줄이지 않는다 — 저장을 배선했으면 삭제도 같은 자리에서
       ([[readers-without-a-writer]]).
    """

    import re
    from pathlib import Path

    # ⚠️ 처음엔 `retention_until\s*<` 도 함께 찾았다가 **무관한 파일 둘**이 걸렸다
    #    (`redacted_summary`·`grants` 의 *검증* 비교문). 파기를 찾는다면서 비교 연산자를
    #    찾은 셈이다 — 넓은 grep 은 넓은 만큼 틀린다([[grep-shaped-conclusions]]).
    #    파기는 **삭제문**이다.
    root = Path(__file__).resolve().parents[2] / "src"
    purgers = {
        path.relative_to(root.parent).as_posix()
        for path in root.rglob("*.py")
        if re.search(r"DELETE\s+FROM\s+operation_item_evidence", path.read_text(encoding="utf-8"))
    }

    assert purgers == set(), (
        f"증빙 파기 경로가 생겼다: {sorted(purgers)}. "
        f"무엇을 지우는지(행만인지 저장소 객체까지인지)를 정하고 이 등재를 갱신해라."
    )
