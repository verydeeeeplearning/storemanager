"""P71-F038: 수신거부·동의 철회가 대상 산출, 초안, 계획에 반영되는지 실제 PG 상태로 확인한다.

발송 경로가 없는 지금, 철회·수신거부 이후에도 옛 대상 목록이 살아남을 수 있는 자리는
세 곳이다.

1. 기회(opportunity)에 저장된 옛 판단을 계획 생성이 그대로 신뢰한다.
2. 같은 멱등 키로 계획을 다시 요청하면 저장된 옛 대상 스냅숏이 정상 응답으로 나간다.
3. 고객 프로필 저장이 수신거부를 기본값으로 덮어써 조용히 해제한다.

앞의 두 개는 이 파일의 계획 시험이, 세 번째는 프로필 시험이 재현한다. 이미 막혀 있던
자리(세그먼트 생성, 이벤트 경로의 철회, 대상 0명)는 특성화 시험으로 고정한다.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.governance.consent import PostgresConsentStore

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_campaign_opportunity_api_pg import (
    _CONSENT_1,
    _CONSENT_2,
    _DAY,
    _NOW,
    _PROFILE_1,
    _PROFILE_2,
    _SEGMENT,
    _auth,
    _plan_body,
    _seed_eligible_crowd,
)
from test.integration.test_campaign_opportunity_api_pg import (
    client as client,
)

pytestmark = pytest.mark.integration

_PLANS = "/v1/growth/campaign-opportunities/{}/plans"


def _opportunity_id(client) -> str:
    response = client.get(
        "/v1/growth/campaign-opportunities",
        headers=_auth(),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["outcome"] == "recommend_campaign", data
    return str(data["id"])


def _post_plan(client, opportunity_id: str, key: str, *, expected_version: int = 0):
    body = _plan_body(key)
    body["expected_version"] = expected_version
    return client.post(_PLANS.format(opportunity_id), headers=_auth(), json=body)


def _plan_count(pg_admin) -> int:
    return pg_admin.execute("SELECT count(*) AS n FROM campaign_plan_versions").fetchone()["n"]


def _withdraw(pg_admin, kind: str) -> None:
    """PROFILE_2 의 고객이 동의를 철회하거나 거부하거나 수신거부한 상태를 만든다."""
    if kind == "opted_out":
        pg_admin.execute(
            "UPDATE customer_profiles SET opted_out=true WHERE tenant_id=%s AND id=%s",
            (DB_TENANT_A, _PROFILE_2),
        )
        return
    pg_admin.execute(
        "UPDATE consent_records SET status=%s WHERE tenant_id=%s AND id=%s",
        (kind, DB_TENANT_A, _CONSENT_2),
    )


# --- 대상 산출과 초안 단계: 이미 막혀 있는 자리를 고정한다 -------------------------------


def test_segment_creation_omits_withdrawn_and_opted_out_customers(client, pg_admin) -> None:
    """세그먼트 초안은 만드는 시점의 철회·수신거부를 반영한다."""
    _seed_eligible_crowd(pg_admin, 40)
    _withdraw(pg_admin, "revoked")
    pg_admin.execute(
        "UPDATE customer_profiles SET opted_out=true WHERE tenant_id=%s "
        "AND customer_ref='customer:crowd-0'",
        (DB_TENANT_A,),
    )
    response = client.post(
        "/v1/growth/customer-segments",
        headers=_auth(),
        json={
            "storeId": DB_STORE_A,
            "name": "after-withdrawal",
            "purpose": "marketing",
            "minVisits": 1,
            "frequencyCap": 1,
        },
    )
    assert response.status_code == 201, response.text
    segment_id = response.json()["item"]["id"]
    members = {
        str(row["customer_id"])
        for row in pg_admin.execute(
            "SELECT customer_id FROM customer_segment_members WHERE segment_id=%s",
            (segment_id,),
        ).fetchall()
    }
    opted_out_profile = pg_admin.execute(
        "SELECT id FROM customer_profiles WHERE customer_ref='customer:crowd-0'"
    ).fetchone()["id"]
    assert _PROFILE_2 not in members
    assert str(opted_out_profile) not in members
    assert _PROFILE_1 in members
    assert response.json()["item"]["member_count"] == 40


def test_all_consent_withdrawn_after_the_opportunity_leaves_no_plan(client, pg_admin) -> None:
    """대상이 0명이 되면 옛 기회 id로도 계획이 만들어지지 않는다."""
    opportunity_id = _opportunity_id(client)
    for consent_id in (_CONSENT_1, _CONSENT_2):
        pg_admin.execute(
            "UPDATE consent_records SET status='revoked' WHERE tenant_id=%s AND id=%s",
            (DB_TENANT_A, consent_id),
        )
    response = _post_plan(client, opportunity_id, "f038:none-left")
    assert response.status_code == 422, response.text
    assert _plan_count(pg_admin) == 0


def test_consent_revoked_through_the_event_writer_drops_out_of_the_next_plan(
    client, pg_admin, app_conn_factory
) -> None:
    """상품의 동의 기록 경로(이벤트)로 철회해도 다음 계획 대상에서 빠진다."""
    subject = "customer:event-path"
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (str(uuid4()), DB_TENANT_A, subject, DB_STORE_A),
    )
    pg_admin.execute(
        "INSERT INTO consent_term_revisions(id,tenant_id,purpose,channel,version,"
        "content_digest,source_ref,approval_ref,approval_state,approved_by,approved_at) "
        "VALUES (%s,%s,'marketing','kakao_friendtalk','v1',%s,'terms://synthetic',"
        "'approval://synthetic','approved','operator',clock_timestamp() - interval '2 day')",
        (str(uuid4()), DB_TENANT_A, "a" * 64),
    )
    identity = ProductIdentity(DB_TENANT_A, subject, "staff", DB_STORE_A)
    store = PostgresConsentStore(app_conn_factory)
    granted = store.append_event(
        identity,
        subject_id=subject,
        purpose="marketing",
        channel="kakao_friendtalk",
        terms_version="v1",
        event_type="granted",
        idempotency_key="f038:grant",
        content_digest="a" * 64,
        expected_event_id=None,
    )
    consent_item = store.product_item(identity, granted)
    saved = client.put(
        "/v1/growth/customers",
        headers=_auth(),
        json={
            "storeId": DB_STORE_A,
            "customerRef": subject,
            "visits": 5,
            "consentId": consent_item["id"],
        },
    )
    assert saved.status_code == 200, saved.text
    profile_id = saved.json()["item"]["id"]
    pg_admin.execute(
        "INSERT INTO customer_segment_members(tenant_id,segment_id,customer_id) VALUES (%s,%s,%s)",
        (DB_TENANT_A, _SEGMENT, profile_id),
    )
    opportunity_id = _opportunity_id(client)
    first = _post_plan(client, opportunity_id, "f038:event:v1")
    assert first.status_code == 201, first.text
    assert profile_id in first.json()["audience_snapshot"]["eligible_subject_refs"]

    store.revoke_record(
        identity,
        consent_item["id"],
        idempotency_key="f038:revoke",
        expected_event_id=granted["eventId"],
    )
    second = _post_plan(client, opportunity_id, "f038:event:v2", expected_version=1)
    assert second.status_code == 201, second.text
    snapshot = second.json()["audience_snapshot"]
    assert profile_id not in snapshot["eligible_subject_refs"]
    assert snapshot["excluded_counts_by_reason"]["consent_missing_or_revoked"] == 1


# --- 계획 단계: 기회 시점의 옛 판단 ----------------------------------------------------


def test_opt_out_surge_after_the_opportunity_blocks_plan_creation(client, pg_admin) -> None:
    """기회 뒤에 수신거부가 상한을 넘으면 옛 기회 id로 계획을 만들 수 없다.

    기회 시점에는 수신거부율 0%여서 `recommend_campaign`이었지만, 지금 상태로 다시
    계산하면 42명 중 3명(약 7%)이 거부해 `opt_out_rate_too_high`로 막힌다.
    """
    _seed_eligible_crowd(pg_admin, 40)
    opportunity_id = _opportunity_id(client)
    pg_admin.execute(
        "UPDATE customer_profiles SET opted_out=true WHERE tenant_id=%s "
        "AND customer_ref IN ('customer:crowd-0','customer:crowd-1','customer:crowd-2')",
        (DB_TENANT_A,),
    )
    response = _post_plan(client, opportunity_id, "f038:surge")
    assert response.status_code == 409, response.text
    assert _plan_count(pg_admin) == 0


def test_single_opt_out_under_the_cap_still_plans_without_that_customer(client, pg_admin) -> None:
    """상한 아래의 수신거부는 계획을 막지 않고 그 고객만 대상에서 뺀다(대조군)."""
    _seed_eligible_crowd(pg_admin, 40)
    opportunity_id = _opportunity_id(client)
    _withdraw(pg_admin, "opted_out")
    response = _post_plan(client, opportunity_id, "f038:single")
    assert response.status_code == 201, response.text
    snapshot = response.json()["audience_snapshot"]
    assert snapshot["eligible_subject_refs"] == [_PROFILE_1]
    assert snapshot["excluded_counts_by_reason"]["opted_out"] == 1


# --- 계획 단계: 같은 멱등 키의 재생 ---------------------------------------------------


@pytest.mark.parametrize("kind", ["revoked", "objected", "opted_out"])
def test_replaying_a_plan_after_withdrawal_does_not_return_the_old_audience(
    client, pg_admin, kind
) -> None:
    """계획 뒤에 철회·거부·수신거부한 고객이 있으면 같은 키의 재요청은 옛 대상을 돌려주지 않는다.

    복구 경로도 함께 확인한다. 새 버전은 현재 대상으로 다시 계산해 만들어진다.
    """
    _seed_eligible_crowd(pg_admin, 40)
    opportunity_id = _opportunity_id(client)
    first = _post_plan(client, opportunity_id, "f038:replay")
    assert first.status_code == 201, first.text
    assert _PROFILE_2 in first.json()["audience_snapshot"]["eligible_subject_refs"]
    unchanged = _post_plan(client, opportunity_id, "f038:replay")
    assert unchanged.status_code == 201
    assert unchanged.json()["id"] == first.json()["id"]

    _withdraw(pg_admin, kind)
    replay = _post_plan(client, opportunity_id, "f038:replay")
    assert replay.status_code == 409, replay.text
    assert _plan_count(pg_admin) == 1

    renewed = _post_plan(client, opportunity_id, "f038:replay:v2", expected_version=1)
    assert renewed.status_code == 201, renewed.text
    assert renewed.json()["version"] == 2
    assert _PROFILE_2 not in renewed.json()["audience_snapshot"]["eligible_subject_refs"]


# --- 프로필 저장: 수신거부는 되돌려지지 않는다 -----------------------------------------


def _put_customer(client, **overrides):
    body = {
        "storeId": DB_STORE_A,
        "customerRef": "customer:one",
        "visits": 6,
        "consentId": _CONSENT_1,
        "optedOut": False,
    }
    body.update(overrides)
    return client.put("/v1/growth/customers", headers=_auth(), json=body)


def _profile_row(pg_admin):
    return pg_admin.execute(
        "SELECT opted_out, opted_out_at, visits FROM customer_profiles WHERE id=%s",
        (_PROFILE_1,),
    ).fetchone()


def test_a_later_profile_sync_does_not_silently_clear_an_opt_out(client, pg_admin) -> None:
    """수신거부 뒤 방문 수만 갱신하는 저장 요청이 수신거부를 해제하지 못한다."""
    opted = _put_customer(client, optedOut=True)
    assert opted.status_code == 200, opted.text
    assert opted.json()["item"]["opted_out"] is True

    synced = _put_customer(client, visits=7)
    assert synced.status_code == 200, synced.text
    assert synced.json()["item"]["opted_out"] is True
    row = _profile_row(pg_admin)
    assert row["opted_out"] is True
    assert row["visits"] == 7
    assert row["opted_out_at"] == _NOW


def test_an_opt_out_is_cleared_only_by_a_consent_newer_than_the_opt_out(client, pg_admin) -> None:
    """수신거부 이후에 기록된 현재 동의가 있어야 해제할 수 있다."""
    assert _put_customer(client, optedOut=True).status_code == 200
    new_consent = str(uuid4())
    pg_admin.execute(
        "INSERT INTO consent_records("
        "id,tenant_id,subject_id,purpose,channel,status,version,recorded_at) "
        "VALUES (%s,%s,'customer:one','marketing','kakao_friendtalk','granted','v2',%s)",
        (new_consent, DB_TENANT_A, _NOW + timedelta(hours=1)),
    )
    cleared = _put_customer(client, optedOut=False, consentId=new_consent)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["item"]["opted_out"] is False
    row = _profile_row(pg_admin)
    assert row["opted_out"] is False
    assert row["opted_out_at"] is None


def test_a_legacy_opt_out_without_a_timestamp_needs_a_consent_after_its_last_update(
    client, pg_admin
) -> None:
    """수신거부 시각이 없는 옛 행은 마지막 갱신 시각을 기준으로 삼는다."""
    pg_admin.execute("UPDATE customer_profiles SET opted_out=true WHERE id=%s", (_PROFILE_1,))
    stale = _put_customer(client, optedOut=False)
    assert stale.status_code == 200, stale.text
    assert stale.json()["item"]["opted_out"] is True
    assert _profile_row(pg_admin)["opted_out"] is True
