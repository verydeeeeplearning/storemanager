"""Real-PG F10 opportunity -> preview -> manual observation vertical."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.growth import PostgresGrowthService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_DAY = date(2026, 7, 14)
_NOW = datetime(2026, 7, 14, 3, tzinfo=UTC)
_OWNER = "f10-owner"
_SEGMENT = "61000000-0000-4000-8000-000000000001"
_CAMPAIGN = "61000000-0000-4000-8000-000000000002"
_CONSENT_1 = "61000000-0000-4000-8000-000000000003"
_CONSENT_2 = "61000000-0000-4000-8000-000000000004"
_PROFILE_1 = "61000000-0000-4000-8000-000000000005"
_PROFILE_2 = "61000000-0000-4000-8000-000000000006"


@pytest.fixture
def client(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,'A1','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )
    for consent_id, subject in (
        (_CONSENT_1, "customer:one"),
        (_CONSENT_2, "customer:two"),
    ):
        pg_admin.execute(
            "INSERT INTO consent_records("
            "id,tenant_id,subject_id,purpose,channel,status,version,recorded_at) "
            "VALUES (%s,%s,%s,'marketing','kakao_friendtalk','granted','v1',%s)",
            (consent_id, DB_TENANT_A, subject, _NOW - timedelta(hours=1)),
        )
    for profile_id, subject, consent_id in (
        (_PROFILE_1, "customer:one", _CONSENT_1),
        (_PROFILE_2, "customer:two", _CONSENT_2),
    ):
        pg_admin.execute(
            "INSERT INTO customer_profiles("
            "id,tenant_id,store_id,customer_ref,visits,consent_record_id,"
            "opted_out,sends_in_period,created_at,updated_at) "
            "VALUES (%s,%s,%s,%s,5,%s,false,0,%s,%s)",
            (
                profile_id,
                DB_TENANT_A,
                DB_STORE_A,
                subject,
                consent_id,
                _NOW - timedelta(hours=1),
                _NOW - timedelta(hours=1),
            ),
        )
    pg_admin.execute(
        "INSERT INTO customer_segments("
        "id,tenant_id,store_id,name,purpose,rule,member_count,created_at) "
        "VALUES (%s,%s,%s,'frequent','marketing',%s,2,%s)",
        (
            _SEGMENT,
            DB_TENANT_A,
            DB_STORE_A,
            Jsonb({"min_visits": 1, "frequency_cap": 1}),
            _NOW - timedelta(hours=1),
        ),
    )
    for profile_id in (_PROFILE_1, _PROFILE_2):
        pg_admin.execute(
            "INSERT INTO customer_segment_members(tenant_id,segment_id,customer_id) "
            "VALUES (%s,%s,%s)",
            (DB_TENANT_A, _SEGMENT, profile_id),
        )
    pg_admin.execute(
        "INSERT INTO campaigns("
        "id,tenant_id,store_id,name,kind,status,channel,segment_ref,segment_id,"
        "template_id,message,frequency_cap,template_approved,idempotency_key) "
        "VALUES (%s,%s,%s,'quiet-hours','kakao_friendtalk','draft',"
        "'kakao_friendtalk',%s,%s,'kakao-template-v1','10%% benefit',1,true,'seed:f10')",
        (_CAMPAIGN, DB_TENANT_A, DB_STORE_A, f"segment:{_SEGMENT}", _SEGMENT),
    )
    pg_admin.execute(
        "INSERT INTO forecasts("
        "id,tenant_id,store_id,type,horizon,value,quality_score,data_source,created_at,payload) "
        "VALUES (%s,%s,%s,'demand','1d',20,0.9,'pos',%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW - timedelta(hours=1),
            Jsonb(
                {
                    "active": True,
                    "source": "pos",
                    "peak_units": 50,
                    "expected_units": 20,
                    "staffing_headcount": 5,
                    "order_units": 140,
                    "seasonal_units": 20,
                    "confidence": 0.9,
                    "degraded": False,
                    "reason": "",
                }
            ),
        ),
    )
    pg_admin.execute(
        "INSERT INTO inventory_policies("
        "id,tenant_id,store_id,sku,version,unit,target_cover_days,safety_stock_units,"
        "lead_time_days,pack_size,min_order_qty,supplier_id,freshness_max_hours,"
        "idempotency_key,created_by,created_at) "
        "VALUES (%s,%s,%s,'beans',1,'kg',3,1,2,1,1,'manual',24,'seed:policy','seed',%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, _NOW - timedelta(hours=1)),
    )
    pg_admin.execute(
        "INSERT INTO inventory_snapshots("
        "id,tenant_id,store_id,observed_at,source_mode,source_watermark,lines,"
        "idempotency_key,created_by,created_at) "
        "VALUES (%s,%s,%s,%s,'USER_INPUT','opening-20260714',%s,"
        "'seed:snapshot','seed',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW - timedelta(hours=1),
            Jsonb(
                [
                    {
                        "sku": "beans",
                        "quantity": 100,
                        "unit": "kg",
                        "daily_usage_units": 2,
                        "unit_cost_krw": 1000,
                        "confidence": 0.9,
                    }
                ]
            ),
            _NOW - timedelta(hours=1),
        ),
    )
    pg_admin.execute(
        "INSERT INTO menu_costs("
        "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
        "basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,'coffee','coffee',2000,10000,true,'recipe','user_input',"
        "'recipe:coffee',%s,%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, _DAY, _NOW - timedelta(hours=1)),
    )
    pg_admin.execute(
        "INSERT INTO sales("
        "id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
        "source_row_id,business_date,raw_payload_ref,ingested_at) "
        "VALUES (%s,%s,%s,%s,'coffee',10,100000,10,'pos','f10-sale',%s,"
        "'payload://f10-sale',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW - timedelta(hours=2),
            _DAY,
            _NOW - timedelta(hours=1),
        ),
    )
    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: identity,
            growth_service=PostgresGrowthService(
                app_conn_factory,
                clock=lambda: _NOW,
                stale_after=timedelta(hours=24),
            ),
        )
    )


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer owner"}


def test_campaign_preview_manual_result_loop_rechecks_consent(client, pg_admin) -> None:
    opportunity = client.get(
        "/v1/growth/campaign-opportunities",
        headers=_auth(),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert opportunity.status_code == 200, opportunity.text
    body = opportunity.json()
    assert body["primary_capability_id"] == "gro03"
    assert body["effect_capability"] == "PROPOSAL_ONLY"
    assert body["data"]["outcome"] == "recommend_campaign"
    assert body["data"]["causal_claim_allowed"] is False
    opportunity_id = body["data"]["id"]
    manager_case = pg_admin.execute(
        "SELECT feature_id,source_ref,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND source_ref=%s",
        (DB_TENANT_A, DB_STORE_A, f"campaign-opportunity:{opportunity_id}"),
    ).fetchone()
    assert manager_case == {
        "feature_id": "F10",
        "source_ref": f"campaign-opportunity:{opportunity_id}",
        "lifecycle": "detected",
        "approval_refs": [],
        "outbox_refs": [],
        "receipt_refs": [],
    }

    pg_admin.execute(
        "UPDATE consent_records SET status='revoked' WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, _CONSENT_2),
    )
    plan_body = {
        "campaign_id": _CAMPAIGN,
        "expected_version": 0,
        "template_version": "kakao-template-v1",
        "message_body": "오늘 10% 혜택을 확인하세요.",
        "offer": {
            "benefit_type": "percent_discount",
            "benefit_value": 10,
            "message_fact_token": "10%",
            "menu_scope": ["menu:coffee"],
            "inventory_cap": 20,
            "valid_from": "2026-07-14T08:00:00+09:00",
            "valid_until": "2026-07-15T08:00:00+09:00",
            "budget_cap_krw": 50000,
            "margin_floor_rate": 0.2,
        },
        "scheduled_at": "2026-07-14T14:00:00+09:00",
        "expected_cost_krw": 10000,
        "status": "preview",
        "idempotency_key": "f10:plan:campaign:v1",
    }
    plan = client.post(
        f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
        headers=_auth(),
        json=plan_body,
    )
    assert plan.status_code == 201, plan.text
    plan_json = plan.json()
    assert plan_json["audience_snapshot"]["eligible_subject_refs"] == [_PROFILE_1]
    assert (
        plan_json["audience_snapshot"]["excluded_counts_by_reason"]["consent_missing_or_revoked"]
        == 1
    )
    assert plan_json["message_body"] == "오늘 10% 혜택을 확인하세요."
    assert plan_json["offer"]["benefit_value"] == 10
    assert plan_json["template_approved"] is True
    assert plan_json["effect_capability"] == "PROPOSAL_ONLY"
    assert (
        client.post(
            f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
            headers=_auth(),
            json=plan_body,
        ).json()["id"]
        == plan_json["id"]
    )
    stale_plan = {
        **plan_body,
        "idempotency_key": "f10:plan:campaign:stale",
    }
    assert (
        client.post(
            f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
            headers=_auth(),
            json=stale_plan,
        ).status_code
        == 409
    )

    manual_body = {
        "plan_version_id": plan_json["id"],
        "performed_at": "2026-07-14T18:00:00+09:00",
        "observation_start": "2026-07-14",
        "observation_end": "2026-07-14",
        "sends": 1,
        "deliveries": 1,
        "opt_outs": 0,
        "complaints": 0,
        "observed_sales_krw": 120000,
        "measurement_design": "manual_observation",
        "evidence_refs": ["manual:closing-pos-20260714"],
        "limitations": ["no_control_group"],
        "idempotency_key": "f10:manual-result:campaign:v1",
    }
    manual = client.post(
        f"/v1/growth/campaigns/{_CAMPAIGN}/manual-result-attestations",
        headers=_auth(),
        json=manual_body,
    )
    assert manual.status_code == 201, manual.text
    assert manual.json()["provider_receipt"] is False
    assert manual.json()["causal_claim_allowed"] is False
    assert "incremental_sales" not in manual.text
    assert (
        client.post(
            f"/v1/growth/campaigns/{_CAMPAIGN}/manual-result-attestations",
            headers=_auth(),
            json=manual_body,
        ).json()["id"]
        == manual.json()["id"]
    )

    observations = client.get(f"/v1/growth/campaigns/{_CAMPAIGN}/observations", headers=_auth())
    assert observations.status_code == 200
    assert observations.json()["items"][0]["observed_sales_krw"] == 120000
    assert observations.json()["causal_claim_allowed"] is False
    assert "incremental_sales" not in observations.text


def test_c7_segment_and_campaign_created_via_api_still_reach_a_real_opportunity_plan(
    client, pg_admin
) -> None:
    """세그먼트→캠페인을 raw INSERT 가 아니라 API 로 만들어도 발송안 사슬이 끊기지 않는다.

    다른 테스트는 전부 fixture 가 raw INSERT 한 `_SEGMENT`/`_CAMPAIGN` 을 쓴다. 그 사슬을
    화면(C7-7)이 실제로 만드는 경로 — `POST /customer-segments` → `POST /campaigns` —
    로 다시 밟아, API 가 만든 캠페인도 fixture 캠페인과 똑같이 발송안 문을 연다는 것을
    확인한다. `campaign-opportunities` 는 메뉴·매출 패턴에서 **계산**되므로(fixture 의
    coffee 부진 패턴) 세그먼트·캠페인과는 독립이다 — 어떤 유효한 캠페인이든 발송안에
    쓸 수 있다는 것이 이 테스트의 핵심 전제다.
    """
    segment = client.post(
        "/v1/growth/customer-segments",
        headers=_auth(),
        json={
            "storeId": DB_STORE_A,
            "name": "c7-chain-segment",
            "purpose": "marketing",
            "minVisits": 1,
            "frequencyCap": 1,
        },
    )
    assert segment.status_code == 201, segment.text
    segment_item = segment.json()["item"]
    assert segment_item["member_count"] >= 1, "fixture 고객 둘 다 min_visits=1 을 만족해야 한다"

    campaign = client.post(
        "/v1/growth/campaigns",
        headers=_auth(),
        json={
            "storeId": DB_STORE_A,
            "segmentId": segment_item["id"],
            "name": "c7-chain-campaign",
            "templateId": "kakao-template-v1",
            "message": "체인 테스트 메시지",
            "frequencyCap": 1,
            "templateApproved": True,
            "idempotencyKey": "c7-chain:campaign:v1",
        },
    )
    assert campaign.status_code == 201, campaign.text
    campaign_id = campaign.json()["item"]["id"]
    assert campaign_id != _CAMPAIGN, "raw INSERT 캠페인이 아니라 API 로 만든 새 캠페인이어야 한다"

    opportunity = client.get(
        "/v1/growth/campaign-opportunities",
        headers=_auth(),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert opportunity.status_code == 200, opportunity.text
    opportunity_id = opportunity.json()["data"]["id"]

    plan_body = _plan_body("c7-chain:plan:v1")
    plan_body["campaign_id"] = campaign_id
    plan = client.post(
        f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
        headers=_auth(),
        json=plan_body,
    )
    assert plan.status_code == 201, plan.text
    assert plan.json()["audience_snapshot"], "API 로 만든 캠페인은 청중 스냅샷을 못 얻었다"


def _plan_body(idempotency_key: str) -> dict[str, object]:
    return {
        "campaign_id": _CAMPAIGN,
        "expected_version": 0,
        "template_version": "kakao-template-v1",
        "message_body": "오늘 10% 혜택을 확인하세요.",
        "offer": {
            "benefit_type": "percent_discount",
            "benefit_value": 10,
            "message_fact_token": "10%",
            "menu_scope": ["menu:coffee"],
            "inventory_cap": 20,
            "valid_from": "2026-07-14T08:00:00+09:00",
            "valid_until": "2026-07-15T08:00:00+09:00",
            "budget_cap_krw": 50000,
            "margin_floor_rate": 0.2,
        },
        "scheduled_at": "2026-07-14T14:00:00+09:00",
        "expected_cost_krw": 10000,
        "status": "preview",
        "idempotency_key": idempotency_key,
    }


def _audience_snapshot(client, pg_admin, *, idempotency_key: str) -> dict[str, object]:
    """기회 → 계획 경로를 태우고 audience_snapshot을 돌려준다."""
    opportunity = client.get(
        "/v1/growth/campaign-opportunities",
        headers=_auth(),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert opportunity.status_code == 200, opportunity.text
    opportunity_id = opportunity.json()["data"]["id"]
    plan = client.post(
        f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
        headers=_auth(),
        json=_plan_body(idempotency_key),
    )
    assert plan.status_code == 201, plan.text
    return plan.json()["audience_snapshot"]


# --- 수신동의 배제 taxonomy 행동 검증 (진단 #21 위생 항목) -----------------------------
# 이 규칙(개인정보·수신동의)은 test/security/test_campaign_consent_recheck.py가 지킨다고
# 되어 있었으나 그것은 `inspect.getsource` + substring assert라 **동작을 전혀 검증하지
# 않는다**. 게다가 4개 사유 중 consent_missing_or_revoked만 행동 커버리지가 있었다.
# 아래는 나머지 셋과 우선순위 배타성을 실제 응답으로 고정한다.


def _seed_eligible_crowd(pg_admin, count: int) -> None:
    """배제 규칙을 임계 아래에서 검증하기 위한 적격 고객 다수.

    F10은 `maximum_opt_out_rate=0.05`로 이탈률이 높으면 캠페인 자체를 차단한다
    (`opt_out_rate_too_high`). 기본 픽스처는 2명이라 1명만 opt-out시켜도 50%가 되어
    **배제 분류에 닿기 전에** 기회가 차단된다. 개별 배제 사유를 보려면 모수가 필요하다.
    """
    for index in range(count):
        consent_id = str(uuid4())
        subject = f"customer:crowd-{index}"
        pg_admin.execute(
            "INSERT INTO consent_records("
            "id,tenant_id,subject_id,purpose,channel,status,version,recorded_at) "
            "VALUES (%s,%s,%s,'marketing','kakao_friendtalk','granted','v1',%s)",
            (consent_id, DB_TENANT_A, subject, _NOW - timedelta(hours=1)),
        )
        pg_admin.execute(
            "INSERT INTO customer_profiles("
            "id,tenant_id,store_id,customer_ref,visits,consent_record_id,"
            "opted_out,sends_in_period,created_at,updated_at) "
            "VALUES (%s,%s,%s,%s,5,%s,false,0,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                subject,
                consent_id,
                _NOW - timedelta(hours=1),
                _NOW - timedelta(hours=1),
            ),
        )


def test_a_high_opt_out_rate_blocks_the_campaign_before_exclusions_matter(client, pg_admin) -> None:
    """이탈률 상한이 배제 분류보다 앞선다 — 모수가 작으면 한 명의 opt-out이 전체를 막는다.

    개별 배제(계획 시점)와 캠페인 가부(기회 시점)는 서로 다른 관문이며, 뒤 관문에
    닿기 전에 앞 관문이 먼저 닫힐 수 있다. 발송 비용과 평판이 걸린 방향이라 이것이 옳다.
    """
    pg_admin.execute(
        "UPDATE customer_profiles SET opted_out=true WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, _PROFILE_2),
    )
    opportunity = client.get(
        "/v1/growth/campaign-opportunities",
        headers=_auth(),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert opportunity.status_code == 200, opportunity.text
    data = opportunity.json()["data"]
    assert data["outcome"] == "do_not_campaign"
    assert "opt_out_rate_too_high" in data["reasons"]


def test_opted_out_subject_is_excluded_when_the_rate_stays_under_the_cap(client, pg_admin) -> None:
    """이탈률이 상한 아래일 때, opt-out 개인은 대상에서 빠진다."""
    _seed_eligible_crowd(pg_admin, 40)
    pg_admin.execute(
        "UPDATE customer_profiles SET opted_out=true WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, _PROFILE_2),
    )
    snapshot = _audience_snapshot(client, pg_admin, idempotency_key="f10:plan:opted-out")
    assert snapshot["excluded_counts_by_reason"]["opted_out"] == 1
    assert _PROFILE_2 not in snapshot["eligible_subject_refs"]
    assert _PROFILE_1 in snapshot["eligible_subject_refs"]


def test_exclusion_reasons_are_exclusive_and_consent_outranks_the_rest(client, pg_admin) -> None:
    """한 사람이 여러 사유에 걸려도 **가장 앞선 사유 하나로만** 집계된다.

    규제 보고에서 같은 사람이 두 번 세어지면 배제 근거가 부풀려진다. 동의 철회가
    가장 앞서야 하는 이유는, 동의가 없으면 나머지를 따질 자격 자체가 없기 때문이다.
    """
    _seed_eligible_crowd(pg_admin, 40)
    pg_admin.execute(
        "UPDATE consent_records SET status='revoked' WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, _CONSENT_2),
    )
    pg_admin.execute(
        "UPDATE customer_profiles SET opted_out=true, visits=0, sends_in_period=9 "
        "WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, _PROFILE_2),
    )
    counts = _audience_snapshot(client, pg_admin, idempotency_key="f10:plan:exclusive")[
        "excluded_counts_by_reason"
    ]

    assert counts["consent_missing_or_revoked"] == 1
    assert counts["opted_out"] == 0
    assert counts["minimum_visits_not_met"] == 0
    assert counts["frequency_cap_reached"] == 0
    assert sum(int(value) for value in counts.values()) == 1


def test_subject_below_minimum_visits_is_excluded(client, pg_admin) -> None:
    """세그먼트 규칙의 최소 방문 미달은 계획 시점에서 걸러진다.

    (기회 시점 사본에는 이 사유가 아예 없다 — 두 관문의 사유 집합이 다르다.)
    """
    pg_admin.execute(
        "UPDATE customer_profiles SET visits=0 WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, _PROFILE_2),
    )
    snapshot = _audience_snapshot(client, pg_admin, idempotency_key="f10:plan:min-visits")
    assert snapshot["excluded_counts_by_reason"]["minimum_visits_not_met"] == 1
    assert snapshot["eligible_subject_refs"] == [_PROFILE_1]


def test_subject_at_the_frequency_cap_is_excluded(client, pg_admin) -> None:
    """빈도 상한은 '도달하면' 배제다(>= cap) — 상한 직전까지만 보낼 수 있다."""
    pg_admin.execute(
        "UPDATE customer_profiles SET sends_in_period=1 WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, _PROFILE_2),
    )
    snapshot = _audience_snapshot(client, pg_admin, idempotency_key="f10:plan:freq-cap")
    assert snapshot["excluded_counts_by_reason"]["frequency_cap_reached"] == 1
    assert snapshot["eligible_subject_refs"] == [_PROFILE_1]


def _manual_result_body(plan_version_id: str, idempotency_key: str) -> dict[str, object]:
    return {
        "plan_version_id": plan_version_id,
        "performed_at": "2026-07-14T18:00:00+09:00",
        "observation_start": "2026-07-14",
        "observation_end": "2026-07-14",
        "sends": 1,
        "deliveries": 1,
        "opt_outs": 0,
        "complaints": 0,
        "observed_sales_krw": 120000,
        "measurement_design": "manual_observation",
        "evidence_refs": ["manual:closing-pos-20260714"],
        "limitations": ["no_control_group"],
        "idempotency_key": idempotency_key,
    }


@pytest.mark.parametrize(
    "state",
    [None, "PAYMENT_PENDING", "PAYMENT_DECLINED", "PAST_DUE", "CANCELLED"],
)
def test_f10_unpaid_tenant_cannot_plan_or_attest_directly(client, pg_admin, state) -> None:
    """P71-F056 B1: 해지·미결제 테넌트가 F10 쓰기 API를 직접 호출하면 거부된다.

    같은 시험 안에서 자격이 있을 때 계획·결과 기록이 성공함을 먼저 확인한다(대조).
    기회 조회(`campaign-opportunities`)는 F05 마진 계산을 지나므로 이미 막혀 있었고,
    계획 생성과 결과 기록은 F10 가드가 없어 열려 있었다. 멱등 재생도 닫혀야 한다.
    """
    opportunity = client.get(
        "/v1/growth/campaign-opportunities",
        headers=_auth(),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert opportunity.status_code == 200, opportunity.text
    opportunity_id = opportunity.json()["data"]["id"]
    plan_url = f"/v1/growth/campaign-opportunities/{opportunity_id}/plans"
    result_url = f"/v1/growth/campaigns/{_CAMPAIGN}/manual-result-attestations"
    plan = client.post(plan_url, headers=_auth(), json=_plan_body("f10:gate:plan:1"))
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]
    paid_result = client.post(
        result_url, headers=_auth(), json=_manual_result_body(plan_id, "f10:gate:result:1")
    )
    assert paid_result.status_code == 201, paid_result.text

    pg_admin.execute("DELETE FROM billing_subscriptions WHERE tenant_id=%s", (DB_TENANT_A,))
    if state is not None:
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,%s)",
            (str(uuid4()), DB_TENANT_A, state),
        )
    tables = ("campaign_plan_versions", "manual_campaign_result_attestations")
    before = {
        table: pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]  # noqa: S608
        for table in tables
    }

    attempts = {
        "opportunity_read": client.get(
            "/v1/growth/campaign-opportunities",
            headers=_auth(),
            params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
        ),
        "plan_new": client.post(
            plan_url,
            headers=_auth(),
            json={**_plan_body("f10:gate:plan:2"), "expected_version": 1},
        ),
        "plan_replay": client.post(plan_url, headers=_auth(), json=_plan_body("f10:gate:plan:1")),
        "result_new": client.post(
            result_url, headers=_auth(), json=_manual_result_body(plan_id, "f10:gate:result:2")
        ),
        "result_replay": client.post(
            result_url, headers=_auth(), json=_manual_result_body(plan_id, "f10:gate:result:1")
        ),
    }

    assert {name: r.status_code for name, r in attempts.items()} == {
        name: 403 for name in attempts
    }, {name: (r.status_code, r.text) for name, r in attempts.items()}
    after = {
        table: pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]  # noqa: S608
        for table in tables
    }
    assert after == before
    # 보관된 관찰 기록은 해지 뒤에도 읽힌다.
    observations = client.get(f"/v1/growth/campaigns/{_CAMPAIGN}/observations", headers=_auth())
    assert observations.status_code == 200
    assert observations.json()["items"][0]["observed_sales_krw"] == 120000


# --- P71-F040: 재고 총량은 단위가 같은 품목끼리만 합산한다 --------------------------------
# fixture 의 기본 재고는 beans 100 kg 한 줄이다. 아래 시험은 더 늦은 스냅샷을 추가해
# 단위가 섞인 상태를 만든다. 단위 규칙은 F032(재고·발주)와 같다: 재고 줄의 단위가 발주
# 정책의 단위와 정확히 같아야 하고, 서버에는 환산 규칙이 없다.


def _seed_later_inventory(pg_admin, *, key: str, policies, lines) -> None:
    for sku, unit in policies:
        pg_admin.execute(
            "INSERT INTO inventory_policies("
            "id,tenant_id,store_id,sku,version,unit,target_cover_days,safety_stock_units,"
            "lead_time_days,pack_size,min_order_qty,supplier_id,freshness_max_hours,"
            "idempotency_key,created_by,created_at) "
            "VALUES (%s,%s,%s,%s,1,%s,3,1,2,1,1,'manual',24,%s,'seed',%s)",
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, sku, unit, f"{key}:policy:{sku}", _NOW),
        )
    pg_admin.execute(
        "INSERT INTO inventory_snapshots("
        "id,tenant_id,store_id,observed_at,source_mode,source_watermark,lines,"
        "idempotency_key,created_by,created_at) "
        "VALUES (%s,%s,%s,%s,'USER_INPUT',%s,%s,%s,'seed',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW - timedelta(minutes=30),
            f"{key}-watermark",
            Jsonb(
                [
                    {
                        "sku": sku,
                        "quantity": quantity,
                        "unit": unit,
                        "daily_usage_units": 2,
                        "unit_cost_krw": 1000,
                        "confidence": 0.9,
                    }
                    for sku, unit, quantity in lines
                ]
            ),
            f"{key}:snapshot",
            _NOW - timedelta(minutes=30),
        ),
    )


def _opportunity_data(client) -> dict[str, object]:
    opportunity = client.get(
        "/v1/growth/campaign-opportunities",
        headers=_auth(),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert opportunity.status_code == 200, opportunity.text
    return opportunity.json()["data"]


def test_single_unit_inventory_keeps_its_total_and_names_the_unit(client) -> None:
    facts = _opportunity_data(client)["facts"]

    assert facts["inventory_total_units"] == 100
    assert facts["inventory_unit"] == "kg"
    assert facts["inventory_summable"] is True
    assert facts["inventory_totals_by_unit"] == {"kg": 100}
    assert facts["inventory_unsummable_skus"] == []


def test_mixed_unit_inventory_is_not_added_into_one_total_and_blocks_the_plan_cap(
    client, pg_admin
) -> None:
    _seed_later_inventory(
        pg_admin,
        key="f040:mixed",
        policies=[("cups", "ea")],
        lines=[("beans", "kg", 100), ("cups", "ea", 500)],
    )

    data = _opportunity_data(client)
    facts = data["facts"]

    # 두 줄 모두 정책 단위와 일치하므로 판단은 그대로 추천이다. 합계만 합산 불가다.
    assert data["outcome"] == "recommend_campaign", data
    assert facts["inventory_total_units"] is None
    assert facts["inventory_summable"] is False
    assert facts["inventory_unit"] is None
    assert facts["inventory_totals_by_unit"] == {"ea": 500, "kg": 100}
    assert facts["inventory_unsummable_skus"] == []

    # 합산 불가 재고로는 발행 상한을 검증할 수 없으므로 계획을 거절한다(보수적 처리).
    plan = client.post(
        f"/v1/growth/campaign-opportunities/{data['id']}/plans",
        headers=_auth(),
        json=_plan_body("f040:mixed:plan"),
    )
    assert plan.status_code == 422, plan.text
    stored = pg_admin.execute(
        "SELECT count(*) AS n FROM campaign_plan_versions WHERE tenant_id=%s",
        (DB_TENANT_A,),
    ).fetchone()["n"]
    assert stored == 0


def test_unit_mismatch_line_is_reported_and_its_quantity_is_not_summed(client, pg_admin) -> None:
    _seed_later_inventory(
        pg_admin,
        key="f040:mismatch",
        policies=[("cups", "ea")],
        lines=[("beans", "kg", 100), ("cups", "box", 7)],
    )

    data = _opportunity_data(client)
    facts = data["facts"]

    assert data["outcome"] == "do_not_campaign"
    assert "inventory_constraint" in data["reasons"]
    assert facts["inventory_available"] is False
    assert facts["inventory_total_units"] is None
    assert facts["inventory_summable"] is False
    assert facts["inventory_unsummable_skus"] == ["cups"]
    # 단위가 맞지 않는 줄의 수량은 어느 합계에도 들어가지 않는다.
    assert facts["inventory_totals_by_unit"] == {"kg": 100}


def test_opportunity_stored_before_unit_facts_cannot_open_a_plan(client, pg_admin) -> None:
    """단위 사실이 없는 옛 기회 행은 총량을 믿을 수 없으므로 계획을 열지 못한다.

    기회 행은 추가만 가능(append-only)하므로, 응답에서 새 사실 키를 뺀 사본을 새 행으로 넣는다.
    """
    data = _opportunity_data(client)
    legacy_facts = {
        key: value
        for key, value in data["facts"].items()
        if not key.startswith("inventory_")
        or key in {"inventory_available", "inventory_total_units"}
    }
    legacy_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO campaign_opportunities("
        "id,tenant_id,store_id,business_date,outcome,reasons,demand_gap_units,"
        "confidence,facts,excluded_counts_by_reason,source_watermarks,"
        "source_freshness,projection_hash,created_by) "
        "VALUES (%s,%s,%s,%s,'recommend_campaign',%s,30,0.9,%s,%s,%s,%s,%s,'seed')",
        (
            legacy_id,
            DB_TENANT_A,
            DB_STORE_A,
            _DAY,
            ["deterministic_gates_passed"],
            Jsonb(legacy_facts),
            Jsonb(data["excluded_counts_by_reason"]),
            Jsonb(data["source_watermarks"]),
            Jsonb(data["source_freshness"]),
            "0" * 64,
        ),
    )

    plan = client.post(
        f"/v1/growth/campaign-opportunities/{legacy_id}/plans",
        headers=_auth(),
        json=_plan_body("f040:legacy:plan"),
    )

    assert legacy_facts["inventory_total_units"] == 100
    assert "inventory_summable" not in legacy_facts
    assert plan.status_code == 422, plan.text
