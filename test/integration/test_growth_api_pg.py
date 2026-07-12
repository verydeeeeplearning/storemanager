"""Real-PG local draft/read flows for PLAN_12~14 and PLAN_17.

The suite intentionally proves that the API stops at durable drafts, previews, and
scenarios: it has no vendor publish/send route.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.growth import PostgresGrowthService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-4444-4444-4444-444444444444"
_OWNER = "growth-owner"
_HQ = "growth-hq"
_MANAGER = "growth-manager"
_STAFF = "growth-staff"
_AUDITOR = "growth-auditor"
_MANAGER_B = "growth-manager-b"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'), (%s,%s,'A2'), (%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, _STORE_A2, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    )
    for tenant_id, user_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin"),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            growth_service=PostgresGrowthService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _review_payload() -> dict[str, object]:
    return {
        "reviews": [
            {
                "storeId": DB_STORE_A,
                "sourceReviewId": "google-review-1",
                "platform": "google",
                "rating": 5,
                "text": "커피가 맛있어요",
                "capturedAt": "2026-07-13T09:00:00+09:00",
            }
        ]
    }


def test_growth_drafts_are_durable_and_never_publish_or_send(client, pg_admin):
    ingested = client.post("/v1/growth/reviews", headers=_auth("manager"), json=_review_payload())
    assert ingested.status_code == 201
    review_id = ingested.json()["items"][0]["id"]
    assert ingested.json()["items"][0]["external_effect"] is False

    reply = client.post(
        f"/v1/growth/reviews/{review_id}/draft-reply",
        headers=_auth("manager"),
        json={"tone": "따뜻하고 간결하게", "signature": "내 가게 드림"},
    )
    assert reply.status_code == 201
    assert reply.json()["item"]["status"] == "draft"
    assert reply.json()["item"]["published_at"] is None
    assert "따뜻하고 간결하게" in reply.json()["item"]["draft"]
    assert (
        client.get(
            "/v1/growth/review-replies",
            headers=_auth("auditor"),
            params={"storeId": DB_STORE_A},
        ).json()["items"][0]["id"]
        == reply.json()["item"]["id"]
    )

    sns = client.post(
        "/v1/growth/social-posts/drafts",
        headers=_auth("manager"),
        json={
            "storeId": DB_STORE_A,
            "tone": "친근하게",
            "signature": "내 가게",
            "subject": "여름 신메뉴",
            "hashtags": ["신메뉴", "성수"],
            "suggestedHour": 18,
            "idempotencyKey": "sns:a:summer",
        },
    )
    assert sns.status_code == 201
    post_id = sns.json()["item"]["id"]
    assert sns.json()["item"]["status"] == "draft"
    scheduled = client.post(
        f"/v1/growth/social-posts/{post_id}/schedule",
        headers=_auth("manager"),
        json={
            "accountId": "instagram-business-a",
            "consentRef": "consent:instagram-a",
            "scheduledAt": "2026-07-15T18:00:00+09:00",
        },
    )
    assert scheduled.status_code == 200
    assert scheduled.json()["item"]["status"] == "scheduled"
    assert scheduled.json()["item"]["published_at"] is None
    assert (
        client.get(
            "/v1/growth/social-posts",
            headers=_auth("auditor"),
            params={"storeId": DB_STORE_A},
        ).json()["items"][0]["execution_performed"]
        is False
    )

    consent_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO consent_records(id, tenant_id, subject_id, purpose, channel, status, version) "
        "VALUES (%s,%s,'customer-ok','marketing','kakao_friendtalk','granted','2026-07')",
        (consent_id, DB_TENANT_A),
    )
    for customer in (
        {
            "customerRef": "customer-ok",
            "visits": 5,
            "consentId": consent_id,
            "optedOut": False,
            "sendsInPeriod": 0,
        },
        {
            "customerRef": "customer-opted-out",
            "visits": 9,
            "optedOut": True,
            "sendsInPeriod": 0,
        },
        {
            "customerRef": "customer-no-consent",
            "visits": 9,
            "optedOut": False,
            "sendsInPeriod": 0,
        },
    ):
        response = client.put(
            "/v1/growth/customers",
            headers=_auth("manager"),
            json={"storeId": DB_STORE_A, **customer},
        )
        assert response.status_code == 200

    segment = client.post(
        "/v1/growth/customer-segments",
        headers=_auth("manager"),
        json={
            "storeId": DB_STORE_A,
            "name": "재방문 단골",
            "purpose": "marketing",
            "minVisits": 3,
            "frequencyCap": 2,
        },
    )
    assert segment.status_code == 201
    assert segment.json()["item"]["member_count"] == 1
    segment_id = segment.json()["item"]["id"]

    campaign = client.post(
        "/v1/growth/campaigns",
        headers=_auth("manager"),
        json={
            "storeId": DB_STORE_A,
            "segmentId": segment_id,
            "name": "7월 혜택",
            "templateId": "template-pending",
            "message": "이번 주 단골 혜택을 확인하세요.",
            "frequencyCap": 2,
            "templateApproved": False,
            "idempotencyKey": "campaign:a:july",
        },
    )
    assert campaign.status_code == 201
    campaign_id = campaign.json()["item"]["id"]
    preview = client.get(
        f"/v1/growth/campaigns/{campaign_id}/dispatch-preview",
        headers=_auth("manager"),
    )
    assert preview.status_code == 200
    assert preview.json()["candidate_count"] == 1
    assert preview.json()["dispatch_performed"] is False
    assert preview.json()["external_effect"] is False
    assert (
        client.get(
            "/v1/growth/campaigns",
            headers=_auth("auditor"),
            params={"storeId": DB_STORE_A},
        ).json()["items"][0]["id"]
        == campaign_id
    )

    pg_admin.execute("UPDATE consent_records SET status='revoked' WHERE id=%s", (consent_id,))
    revoked_preview = client.get(
        f"/v1/growth/campaigns/{campaign_id}/dispatch-preview",
        headers=_auth("manager"),
    )
    assert revoked_preview.json()["candidate_count"] == 0
    assert (
        client.get(
            "/v1/growth/customer-segments",
            headers=_auth("auditor"),
            params={"storeId": DB_STORE_A},
        ).json()["items"][0]["id"]
        == segment_id
    )

    brief = client.post(
        "/v1/growth/location-briefs",
        headers=_auth("manager"),
        json={
            "storeId": DB_STORE_A,
            "facts": [
                {
                    "address": "서울시 성동구 성수동",
                    "competitorCount": 8,
                    "footfallPerDay": 400,
                    "households": 1200,
                    "avgRentKrw": 3_000_000,
                    "source": "supplied:semas",
                },
                {
                    "address": "서울시 성동구 성수동",
                    "competitorCount": 4,
                    "footfallPerDay": 200,
                    "households": 800,
                    "avgRentKrw": 3_000_000,
                    "source": "supplied:molit",
                },
            ],
        },
    )
    assert brief.status_code == 201
    assert brief.json()["item"]["payload"]["footfall_per_day"] == 600
    assert brief.json()["item"]["payload"]["source_mode"] == "supplied_facts"
    location_id = brief.json()["item"]["id"]
    assert (
        client.get(
            "/v1/growth/location-briefs",
            headers=_auth("auditor"),
            params={"storeId": DB_STORE_A},
        ).json()["items"][0]["id"]
        == location_id
    )
    scenario = client.post(
        f"/v1/growth/location-briefs/{location_id}/scenarios",
        headers=_auth("manager"),
        json={
            "conversionRate": 0.1,
            "averageTicketKrw": 10_000,
            "openDays": 30,
            "variableCostRate": 0.4,
        },
    )
    assert scenario.status_code == 201
    assert scenario.json()["item"]["payload"]["monthly_sales_krw"] == 18_000_000
    assert (
        client.get(
            "/v1/growth/location-scenarios",
            headers=_auth("auditor"),
            params={"storeId": DB_STORE_A},
        ).json()["items"][0]["location_id"]
        == location_id
    )

    assert (
        client.post(f"/v1/growth/reviews/{review_id}/publish", headers=_auth("manager")).status_code
        == 404
    )
    assert (
        client.post(
            f"/v1/growth/social-posts/{post_id}/publish", headers=_auth("manager")
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/v1/growth/campaigns/{campaign_id}/dispatch", headers=_auth("manager")
        ).status_code
        == 404
    )


@pytest.mark.security
def test_growth_enforces_active_membership_store_and_tenant_scope(client, pg_admin):
    assert (
        client.post(
            "/v1/growth/reviews", headers=_auth("staff"), json=_review_payload()
        ).status_code
        == 403
    )
    assert (
        client.put(
            "/v1/growth/customers",
            headers=_auth("manager"),
            json={
                "storeId": DB_STORE_A,
                "customerRef": "unverified-consent",
                "visits": 3,
                "consentId": str(uuid4()),
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/growth/location-briefs",
            headers=_auth("manager"),
            json={
                "storeId": _STORE_A2,
                "facts": [
                    {
                        "address": "서울",
                        "competitorCount": 1,
                        "footfallPerDay": 1,
                        "households": 1,
                        "avgRentKrw": 1,
                        "source": "supplied:test",
                    }
                ],
            },
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/growth/reviews",
            headers=_auth("tenant-b"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='inactive' "
        "WHERE tenant_id=%s AND user_id=%s AND role='store_manager'",
        (DB_TENANT_A, _MANAGER),
    )
    assert (
        client.get(
            "/v1/growth/reviews",
            headers=_auth("manager"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
