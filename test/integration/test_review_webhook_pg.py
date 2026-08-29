"""외부 리뷰 플랫폼 웹훅 인입 — 실 Postgres 관통 (진단 A13 · PLAN_60 P6.3).

## 무엇이 없었나

계약(`ingest_review_webhook`)·라우터·시험은 **전부 있었고** Postgres 어댑터와
마이그레이션만 없었다. 그래서 `main.py` 가 `service=None` 으로 조립하고 라우트가 503 으로
fail-close 했다 — 조립은 성립하고 인입만 닫혀 있었다.

⚠️ 그 공백을 등재하던 센서는 차단 사유를 *"이 기계에 테스트 Postgres 가 없다"* 로 적어
두었는데 그것은 더 이상 사실이 아니었다([[missing-dependency-is-not-a-blocker]]).

## 🔒 왜 fake 가 아닌가

이 경로의 위험은 전부 **경계**다 — 스코프 · 서명 · 멱등 · 테넌트 격리. 넷 다 SQL 제약과
RLS 가 실제로 강제해야 하고, fake 는 그것을 흉내 낼 뿐이다.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app
from src.infrastructure.api.review_webhooks import PostgresReviewWebhookService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_SECRET_REF = "cred://review/naver/a"
_SECRET = "naver-webhook-secret"
_CONNECTION = "61000000-0000-0000-0000-000000000001"
_CONNECTION_OTHER_TENANT = "61000000-0000-0000-0000-000000000002"
_CONNECTION_NO_CONSENT = "61000000-0000-0000-0000-000000000003"
_CONNECTION_GOOGLE = "61000000-0000-0000-0000-000000000004"
_CONNECTION_INACTIVE = "61000000-0000-0000-0000-000000000005"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A store'),(%s,%s,'B store')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for connection_id, tenant_id, store_id, platform, consent, status in (
        (_CONNECTION, DB_TENANT_A, DB_STORE_A, "naver", True, "active"),
        (_CONNECTION_OTHER_TENANT, DB_TENANT_B, DB_STORE_B, "naver", True, "active"),
        (_CONNECTION_NO_CONSENT, DB_TENANT_A, DB_STORE_A, "kakao", False, "active"),
        (_CONNECTION_GOOGLE, DB_TENANT_A, DB_STORE_A, "google", True, "active"),
        (_CONNECTION_INACTIVE, DB_TENANT_A, DB_STORE_A, "baemin", True, "revoked"),
    ):
        pg_admin.execute(
            "INSERT INTO review_connections("
            "id,tenant_id,store_id,platform,webhook_secret_ref,consent_granted,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (connection_id, tenant_id, store_id, platform, _SECRET_REF, consent, status),
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    service = PostgresReviewWebhookService(
        app_conn_factory,
        secret_resolver=lambda ref: _SECRET if ref == _SECRET_REF else None,
    )
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            review_webhook_service=service,
        )
    )


def _post(
    client,
    *,
    connection_id: str = _CONNECTION,
    tenant_id: str = DB_TENANT_A,
    event_id: str = "evt-1",
    reviews: list[dict] | None = None,
    occurred_at: datetime | None = None,
    signature: str | None = None,
):
    body = json.dumps(
        {
            "reviews": reviews
            if reviews is not None
            else [{"id": "r-1", "rating": 5, "text": "좋아요"}]
        }
    ).encode()
    moment = occurred_at or datetime.now(UTC)
    digest = hmac.new(_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        f"/v1/growth/reviews/webhooks/{tenant_id}/{connection_id}",
        content=body,
        headers={
            "X-Review-Event-Id": event_id,
            "X-Review-Occurred-At": moment.isoformat(),
            "X-Review-Signature": signature or digest,
            "Content-Type": "application/json",
        },
    )


def _count(pg_admin, sql: str, params: tuple) -> int:
    # ⚠️ `pg_admin` 은 `dict_row` 다 — 위치 인덱스는 KeyError 를 낸다(실측).
    return int(pg_admin.execute(sql, params).fetchone()["count"])


def test_a_signed_webhook_lands_reviews_and_an_event_row(client, pg_admin) -> None:
    """🚨 본문 — 서명된 인입 한 번이 리뷰와 멱등 원장을 함께 만든다.

    🔒 **판정은 화면이 아니라 컬럼으로 한다.** 202 는 우리가 만든 응답이고, 실제로 남은
    것은 표에 있다 — 둘이 어긋나는 것이 바로 잡으려는 결함이다.
    """
    response = _post(client, reviews=[{"id": "r-1", "rating": 5, "text": "좋아요"}])
    assert response.status_code == 202, response.text
    assert response.json() == {"status": "accepted", "review_count": 1, "external_effect": False}

    assert (
        _count(
            pg_admin,
            "SELECT count(*) FROM reviews WHERE tenant_id=%s AND source_row_id=%s",
            (DB_TENANT_A, "r-1"),
        )
        == 1
    )
    row = pg_admin.execute(
        "SELECT store_id::text AS store_id, platform, review_count, payload_ref "
        "FROM review_webhook_events WHERE tenant_id=%s AND event_id=%s",
        (DB_TENANT_A, "evt-1"),
    ).fetchone()
    assert row is not None
    assert row["store_id"] == DB_STORE_A
    assert row["platform"] == "naver"
    assert row["review_count"] == 1
    # 🔒 원문 본문이 아니라 **참조**만 남는다.
    assert row["payload_ref"].startswith("review-webhook:sha256:")
    assert "좋아요" not in row["payload_ref"]


def test_the_same_event_twice_is_a_success_not_a_duplicate_row(client, pg_admin) -> None:
    """🔒 재전송은 **정상**이다 — 플랫폼은 그렇게 동작한다.

    🔴 4xx 로 답하면 상대가 영원히 재시도하거나 연결을 끊는다. 그리고 리뷰가 두 벌
    쌓여서도 안 된다.
    """
    assert _post(client).status_code == 202
    replay = _post(client)
    assert replay.status_code == 200
    assert replay.json() == {"status": "duplicate"}

    assert (
        _count(
            pg_admin,
            "SELECT count(*) FROM review_webhook_events WHERE tenant_id=%s AND event_id=%s",
            (DB_TENANT_A, "evt-1"),
        )
        == 1
    )


def test_the_same_event_id_on_another_platform_is_not_a_duplicate(client, pg_admin) -> None:
    """🥇 멱등을 **플랫폼별로** 잡는 이유.

    🔴 `(tenant_id, event_id)` 로 전역 유일을 걸면 네이버의 `evt-1` 이 구글의 `evt-1` 을
    막는다 — 그리고 그 거부는 200 `duplicate` 로 나가서 **조용하다**(상대는 성공으로
    읽고 재전송하지 않는다). 좁히는 쪽이 안전해 보이지만 여기서는 좁힘이 손실이다.
    """
    assert _post(client).status_code == 202
    other = _post(client, connection_id=_CONNECTION_GOOGLE, event_id="evt-1")
    assert other.status_code == 202, other.text

    assert (
        _count(
            pg_admin,
            "SELECT count(*) FROM review_webhook_events WHERE tenant_id=%s AND event_id=%s",
            (DB_TENANT_A, "evt-1"),
        )
        == 2
    )


@pytest.mark.security
def test_a_bad_signature_is_refused_and_writes_nothing(client, pg_admin) -> None:
    """🚨 서명 실패는 401 이고 **아무것도 남지 않는다**."""
    response = _post(client, signature="0" * 64)
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_signature"
    assert (
        _count(
            pg_admin,
            "SELECT count(*) FROM review_webhook_events WHERE tenant_id=%s",
            (DB_TENANT_A,),
        )
        == 0
    )
    assert _count(pg_admin, "SELECT count(*) FROM reviews WHERE tenant_id=%s", (DB_TENANT_A,)) == 0


@pytest.mark.security
def test_another_tenants_connection_is_not_reachable(client, pg_admin) -> None:
    """🚨 **URL 의 tenant 를 바꿔도 남의 연결에 닿지 못한다.**

    🔒 RLS(`tenant_isolation`)가 조회 자체를 0행으로 만든다. 그 결과가 404 인 것이
    중요하다 — 403 이면 *"있긴 있다"* 를 흘린다(존재 오라클).
    """
    response = _post(client, tenant_id=DB_TENANT_A, connection_id=_CONNECTION_OTHER_TENANT)
    assert response.status_code == 404
    assert response.json()["detail"] == "unknown_connection"
    assert _count(pg_admin, "SELECT count(*) FROM reviews WHERE tenant_id=%s", (DB_TENANT_B,)) == 0


def test_a_revoked_connection_looks_like_no_connection(client) -> None:
    """🔒 비활성과 부재를 **같은 404** 로 답한다 — 차이를 말하면 그것이 정보다."""
    assert _post(client, connection_id=_CONNECTION_INACTIVE).status_code == 404


def test_a_connection_without_consent_is_refused(client, pg_admin) -> None:
    """🔒 연결이 있다는 것이 동의를 뜻하지 않는다 — 컬럼 기본값이 거짓인 이유."""
    response = _post(client, connection_id=_CONNECTION_NO_CONSENT)
    assert response.status_code == 403
    assert response.json()["detail"] == "connection_consent_required"
    assert _count(pg_admin, "SELECT count(*) FROM reviews WHERE tenant_id=%s", (DB_TENANT_A,)) == 0


def test_a_stale_event_is_rejected(client) -> None:
    """🔒 재생 창 — 오래된 이벤트는 422."""
    old = datetime.now(UTC) - timedelta(hours=2)
    assert _post(client, occurred_at=old).status_code == 422


def test_a_payload_without_reviews_is_rejected(client, pg_admin) -> None:
    """⚠️ 빈 배치를 **성공으로 접지 않는다.**

    🔴 접으면 멱등 행만 남고 리뷰가 0건인 이벤트가 생기며, 재전송해도 200 `duplicate`
    라 영원히 복구되지 않는다.
    """
    assert _post(client, reviews=[]).status_code == 422
    assert (
        _count(
            pg_admin,
            "SELECT count(*) FROM review_webhook_events WHERE tenant_id=%s",
            (DB_TENANT_A,),
        )
        == 0
    )


def test_the_secret_is_never_stored_in_plain_text(pg_admin) -> None:
    """🔒 표에는 **참조**만 있다. 원문 키가 들어오면 CHECK 가 막는다."""
    with pytest.raises(Exception, match="review_connections_webhook_secret_ref_check"):
        pg_admin.execute(
            "INSERT INTO review_connections("
            "id,tenant_id,store_id,platform,webhook_secret_ref,consent_granted) "
            "VALUES (%s,%s,%s,'google',%s,true)",
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, "raw-secret-value"),
        )
