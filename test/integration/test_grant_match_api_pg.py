"""PLAN_40 F06 local official-catalog match read model on PostgreSQL/RLS."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_OWNER = "grant-owner"
_MANAGER = "grant-manager"
_STAFF = "grant-staff"
_FORGED = "grant-forged"
_PASS = "61000000-0000-0000-0000-000000000001"
_FAIL = "61000000-0000-0000-0000-000000000002"
_STALE = "61000000-0000-0000-0000-000000000003"
_LOW = "61000000-0000-0000-0000-000000000004"
_EXPIRED = "61000000-0000-0000-0000-000000000005"


@pytest.fixture
def grant_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw,"
        "employee_count,onboarding_state) "
        "VALUES (%s,%s,'A','음식점','서울',50000000,4,'STORE_ACTIVE'),"
        "(%s,%s,'B','제조업','부산',1000000,1,'STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE','grant-match-test-contract',1)",
        (str(uuid4()), DB_TENANT_A),
    )
    for actor, role in ((_OWNER, "owner"), (_MANAGER, "store_manager"), (_STAFF, "staff")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    rows = (
        (_PASS, "fresh-pass", "서울", 0.95, 2, _NOW, "20260720"),
        (_FAIL, "wrong-region", "부산", 0.95, 2, _NOW, "20260721"),
        (
            _STALE,
            "stale-pass",
            "서울",
            0.95,
            2,
            datetime(2026, 7, 1, tzinfo=UTC),
            "20260722",
        ),
        (_LOW, "low-confidence", "서울", 0.4, 2, _NOW, "20260723"),
        (_EXPIRED, "expired", "서울", 0.95, 2, _NOW, "20260701"),
    )
    for row_id, external_id, region, confidence, ttl, extracted_at, apply_end in rows:
        pg_admin.execute(
            "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
            "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
            "biz_type,region,apply_end,requirement_axes_extracted) VALUES "
            "(%s,NULL,%s,%s,'bizinfo',%s,"
            "'official_api','official','allow',%s,%s,%s,'음식점',%s,%s,jsonb_build_array('biz_type','region','annual_revenue_krw','employee_count'))",
            (
                row_id,
                external_id,
                external_id,
                f"https://official.example/{external_id}",
                confidence,
                ttl,
                extracted_at,
                region,
                apply_end,
            ),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "forged": ProductIdentity(DB_TENANT_A, _FORGED, "store_manager", DB_STORE_A),
    }
    service = PostgresGrantService(app_conn_factory, clock=lambda: _NOW)
    return (
        TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: identities[token],
                grant_service=service,
            )
        ),
        pg_admin,
    )


def _matches(client: TestClient, token: str, **params: str):
    return client.get(
        "/v1/grants/matches",
        headers={"Authorization": f"Bearer {token}"},
        params={"store_id": DB_STORE_A, **params},
    )


def test_grant_matches_distinguish_pass_fail_and_block_unsafe_drafts(grant_client):
    client, _ = grant_client

    response = _matches(client, "manager")

    assert response.status_code == 200
    envelope = response.json()
    assert envelope["primary_capability_id"] == "mon03"
    assert envelope["delivery_evidence_level"] == "LOCAL_INTEGRATED"
    assert envelope["data_source_mode"] == "LIVE"
    assert envelope["effect_capability"] == "PROPOSAL_ONLY"
    assert envelope["available_actions"] == []
    items = {item["external_id"]: item for item in envelope["data"]["items"]}
    assert set(items) == {"fresh-pass", "wrong-region", "stale-pass", "low-confidence"}
    assert items["fresh-pass"]["eligibility_status"] == "pass"
    assert items["fresh-pass"]["draft_allowed"] is True
    assert items["wrong-region"]["eligibility_status"] == "fail"
    assert items["wrong-region"]["draft_allowed"] is False
    assert "source_stale_or_unversioned" in items["stale-pass"]["draft_block_reasons"]
    assert "confidence_below_draft_threshold" in items["low-confidence"]["draft_block_reasons"]
    assert envelope["data"]["excluded_expired_count"] == 1
    assert envelope["data"]["external_effect_count"] == 0


def test_grant_match_keeps_missing_profile_fact_unknown(grant_client):
    client, admin = grant_client
    admin.execute(
        "UPDATE stores SET region=NULL WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, DB_STORE_A),
    )

    response = _matches(client, "owner", status="unknown")

    assert response.status_code == 200
    data = response.json()["data"]
    assert "region" in data["missing_profile_facts"]
    assert data["items"]
    assert all(item["eligibility_status"] == "unknown" for item in data["items"])
    assert all("region" in item["unknown_rules"] for item in data["items"])


def test_grant_opportunity_exposes_versioned_official_facts_without_submit(grant_client):
    client, _ = grant_client

    response = client.get(
        f"/v1/grants/opportunities/{_PASS}",
        headers={"Authorization": "Bearer owner"},
        # 🔒 상세는 자격까지 판정하므로 매장이 필수다(2026-08-27 리메디에이션).
        params={"storeId": DB_STORE_A},
    )

    assert response.status_code == 200
    envelope = response.json()
    assert envelope["data"]["source"] == "bizinfo"
    assert envelope["data"]["citations"] == ["https://official.example/fresh-pass"]
    assert len(envelope["data"]["source_version"]) == 64
    assert envelope["data"]["submission_capability"] == "USER_MANUAL_ONLY"
    assert envelope["data"]["external_effect_count"] == 0


@pytest.mark.security
def test_grant_matches_enforce_role_membership_and_store_scope(grant_client):
    client, _ = grant_client

    assert _matches(client, "staff").status_code == 403
    assert _matches(client, "forged").status_code == 403
    other_store = client.get(
        "/v1/grants/matches",
        headers={"Authorization": "Bearer manager"},
        params={"store_id": DB_STORE_B},
    )
    assert other_store.status_code == 403


#: KST 2026-07-21 00:30 — **한국은 이미 21일인데 UTC 는 아직 20일**이다.
#: 이 9시간이 이 레포가 세 번 앓은 자리다(시연 시드·초대 수락 폼·`grace_period`).
_JUST_AFTER_KOREAN_MIDNIGHT = datetime(2026, 7, 20, 15, 30, tzinfo=UTC)
#: 같은 날 KST 12:00 — UTC 와 한국 날짜가 **일치하는** 15시간 구간.
_MIDDAY = datetime(2026, 7, 20, 3, 0, tzinfo=UTC)


def _client_at(app_conn_factory, moment):
    """씨앗은 그대로 두고 **시계만** 바꿔 끼운다."""

    identities = {"owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)}
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            grant_service=PostgresGrantService(app_conn_factory, clock=lambda: moment),
        )
    )


def _block_reasons(client, opportunity_id):
    response = client.get(
        f"/v1/grants/opportunities/{opportunity_id}",
        headers={"Authorization": "Bearer owner"},
        params={"storeId": DB_STORE_A},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["preparation_block_reasons"]


def test_a_grant_that_closed_yesterday_in_korea_is_expired_at_00_30_kst(
    grant_client, app_conn_factory
):
    """🔴 공고 마감일은 **한국 달력** 날짜다 (2026-08-23).

    `_PASS` 의 `apply_end` 는 `20260720` 이다. KST 2026-07-21 00:30 이면 한국에서는 이미
    지난 공고인데, 서버 시계를 UTC 로 읽으면 그날은 아직 7/20 이라 **아직 열려 있다**고
    보고했다. 그 판정은 화면 문구로 끝나지 않고 **준비실 개설 게이트**까지 통과시킨다 —
    점주가 이미 닫힌 공고의 서류를 준비하게 된다.

    🔒 하루 중 9시간만 틀리고 15시간은 맞으므로 낮에 확인하면 영원히 정상으로 보인다.
    """

    client = _client_at(app_conn_factory, _JUST_AFTER_KOREAN_MIDNIGHT)

    assert "deadline_passed" in _block_reasons(client, _PASS), (
        "한국에서 어제 마감된 공고가 아직 열려 있다고 보고된다 — 서버가 UTC 날짜로 "
        "마감을 판정하고 있다."
    )


def test_the_same_grant_is_still_open_at_midday_kst(grant_client, app_conn_factory):
    """🔒 양성 대조 — 정규화가 *일치하는 구간*까지 밀어 버리면 그건 반대 방향의 결함이다.

    이 단언이 없으면 *"항상 마감됨"* 으로 바꿔도 위 테스트가 통과한다.
    """

    client = _client_at(app_conn_factory, _MIDDAY)

    assert "deadline_passed" not in _block_reasons(client, _PASS), (
        "마감일 **당일**은 아직 열려 있어야 한다 — 하루를 통째로 잃으면 안 된다."
    )


def test_a_grant_that_closed_long_ago_is_expired_in_both_windows(grant_client, app_conn_factory):
    """🔒 공허 방지 — 경계와 무관하게 마감된 것은 두 구간 모두에서 마감이다."""

    for moment in (_JUST_AFTER_KOREAN_MIDNIGHT, _MIDDAY):
        client = _client_at(app_conn_factory, moment)
        assert "deadline_passed" in _block_reasons(client, _EXPIRED)


# ─────────────────────────────────────────────────────────────────────────────
# 상세도 자격을 본다 (2026-08-27 리메디에이션)
# ─────────────────────────────────────────────────────────────────────────────
#
# 🔴 **목록과 상세가 같은 공고를 두고 반대로 말했다** (라이브 실측 2026-08-27).
#    수성점(대구)으로 연 목록은 부산 공고를 *"조건에 맞지 않음 · 서류 초안 아직 만들 수
#    없습니다"* 로 판정했는데, 그 공고 상세는 *"서류 초안을 만들 수 있습니다"* 와 함께
#    **활성화된 「서류 준비 시작」** 버튼을 줬다.
#
#    원인은 화면이 아니라 계약이다 — 상세(`/v1/grants/opportunities/{id}`)는 **매장을 받지
#    않았고**, 그래서 `preparation_allowed` 를 신선도·마감·신뢰도만 보고 계산했다.
#    자격은 목록(`/v1/grants/matches`)에만 있었다. 같은 사실을 두 곳이 각자 세면 언젠가
#    갈리는데, 여기서는 **한쪽이 아예 세지 않고 있었다.**
#
# 🔒 조치할 수 있다고 말하는 쪽이 상세이므로, 자격 판정은 **버튼이 있는 쪽**에 있어야 한다.


def _opportunity(
    client: TestClient, opportunity_id: str, token: str = "owner", store: str = DB_STORE_A
):
    # 🔴 **질의명은 `storeId` 다** (2026-08-27 실측). 처음엔 `store_id` 로 열었는데, 이 화면을
    #    실제로 부르는 것은 `loadStoreScopedRead` 이고 그것은 `?storeId=` 를 **하드코딩**해
    #    보낸다 — 상세 라우트가 `store_id` 를 요구하면 인가에 닿기도 전에 **422** 다.
    #    `[[4xx-without-reaching-authz]]`: 그 422 는 *"식별자가 이상하다"* 처럼 읽혀 원인을 가린다.
    # 🔒 `**params` 를 쓰지 않는다 — 파이썬 키워드 이름이 곧 질의명이 되면, 질의명이 바뀌는
    #    날 **호출부까지 조용히 낡는다**([[sync-list-cannot-count-itself]]).
    return client.get(
        f"/v1/grants/opportunities/{opportunity_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"storeId": store},
    )


def test_grant_opportunity_detail_refuses_preparation_when_the_store_does_not_qualify(
    grant_client,
):
    """부산 공고를 서울 매장으로 열면 상세도 '만들 수 없다' 고 말해야 한다."""

    client, _ = grant_client

    response = _opportunity(client, _FAIL)

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["preparation_allowed"] is False, (
        "자격이 맞지 않는 공고에 상세가 준비 시작을 열어 줬다 — 점주는 목록에서 "
        "'조건에 맞지 않음' 을 보고 들어와 여기서 반대 안내를 받는다."
    )
    assert "eligibility_fail" in data["preparation_block_reasons"], (
        f"막힌 사유에 자격이 없다: {data['preparation_block_reasons']}"
    )


def test_grant_opportunity_detail_still_opens_for_a_qualifying_store(grant_client):
    """🔒 양성 대조 — 자격을 보기 시작했다고 전부 막으면 그것도 결함이다."""

    client, _ = grant_client

    data = _opportunity(client, _PASS).json()["data"]

    assert data["preparation_allowed"] is True, data["preparation_block_reasons"]
    assert data["preparation_block_reasons"] == []


def test_grant_opportunity_detail_agrees_with_the_match_list(grant_client):
    """같은 공고에 대해 목록과 상세가 **같은 답**을 한다.

    🔒 개별 사유 이름을 여기서 다시 적지 않는다 — 그러면 검사가 아니라 정의가 된다.
       두 표면의 답을 맞대어 보는 것이 이 결함이 다시 생기는 것을 막는 유일한 형태다.
    """
    client, _ = grant_client

    listed = _matches(client, "owner").json()["data"]["items"]
    items = {item["opportunity_id"]: item for item in listed}
    assert items, "목록이 0건이면 이 대조는 공허하다."

    for opportunity_id, item in items.items():
        data = _opportunity(client, opportunity_id).json()["data"]
        assert data["preparation_allowed"] == item["draft_allowed"], (
            f"{item['external_id']}: 목록은 draft_allowed={item['draft_allowed']} 인데 "
            f"상세는 preparation_allowed={data['preparation_allowed']} 다."
        )
        assert set(data["preparation_block_reasons"]) == set(item["draft_block_reasons"]), (
            f"{item['external_id']}: 막힌 사유가 다르다 — "
            f"목록 {sorted(item['draft_block_reasons'])} · "
            f"상세 {sorted(data['preparation_block_reasons'])}"
        )


@pytest.mark.security
def test_grant_opportunity_detail_refuses_a_store_outside_the_membership(grant_client):
    """🔒 매장을 받기 시작했으므로 **그 매장에 대한 권한**도 여기서 확인해야 한다.

    ⚠️ 받기만 하고 검사하지 않으면, 요청 본문이 곧 조회 범위가 되는 통로가 열린다.
    """
    client, _ = grant_client

    assert _opportunity(client, _PASS, store=DB_STORE_B).status_code == 403
    assert _opportunity(client, _PASS, token="staff").status_code == 403


# ─────────────────────────────────────────────────────────────────────────────
# 공고 쪽 자격 요건을 읽지 못한 공고 (P71-F030)
# ─────────────────────────────────────────────────────────────────────────────
#
# 🔴 수집 행에는 지역·매출 상한·직원 수 요건 필드가 없다. 예전에는 그 빈칸을 '제한 없음'으로
#    읽어서 4축이 모두 `pass` 였고, 목록은 '후보', 상세는 '준비 시작 가능'이라고 말했다.
#    매장 정보가 충분해도 **공고 쪽을 읽지 못했다면** 맞는지 모른다.

_UNREAD = "61000000-0000-0000-0000-000000000006"
_PARTIAL = "61000000-0000-0000-0000-000000000007"
_ALL_AXES = ["biz_type", "region", "annual_revenue_krw", "employee_count"]


def _insert_unread_grant(admin, row_id: str = _UNREAD, external_id: str = "unread-requirements"):
    """`ingest_grants` 가 만드는 모양 그대로 - 업종·지역·요건 필드가 비어 있다."""
    admin.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
        "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
        "apply_end) VALUES (%s,NULL,%s,%s,'bizinfo',%s,'official_api','official','allow',"
        "0.95,2,%s,'20260720')",
        (row_id, external_id, external_id, f"https://official.example/{external_id}", _NOW),
    )


def _item(client, external_id: str, **params: str) -> dict:
    items = _matches(client, "owner", **params).json()["data"]["items"]
    return next((item for item in items if item["external_id"] == external_id), {})


def test_a_notice_without_requirement_information_is_unknown_not_a_candidate(grant_client):
    client, admin = grant_client
    _insert_unread_grant(admin)

    item = _item(client, "unread-requirements")

    assert item["eligibility_status"] == "unknown", item
    assert item["likelihood_label"] == "uncertain"
    assert item["matched_rules"] == []
    assert sorted(item["unknown_rules"]) == sorted(_ALL_AXES)
    assert [rule["requirement_known"] for rule in item["rules"]] == [False] * 4
    assert item["draft_allowed"] is False
    assert "grant_requirements_unconfirmed" in item["draft_block_reasons"]
    assert "eligibility_unknown" in item["draft_block_reasons"]


def test_the_status_filter_keeps_unread_notices_out_of_the_pass_list(grant_client):
    client, admin = grant_client
    _insert_unread_grant(admin)

    passed = {
        i["external_id"] for i in _matches(client, "owner", status="pass").json()["data"]["items"]
    }
    unknown = {
        i["external_id"]
        for i in _matches(client, "owner", status="unknown").json()["data"]["items"]
    }

    assert "unread-requirements" not in passed
    assert "unread-requirements" in unknown


def test_a_partially_read_notice_judges_only_the_axes_it_declares(grant_client):
    client, admin = grant_client
    _insert_unread_grant(admin, _PARTIAL, "partial-requirements")
    admin.execute(
        "UPDATE grants_catalog SET region='서울', requirement_axes_extracted=%s WHERE id=%s",
        (Jsonb(["region"]), _PARTIAL),
    )

    item = _item(client, "partial-requirements")

    by_field = {rule["field"]: rule for rule in item["rules"]}
    assert by_field["region"]["status"] == "pass"
    assert by_field["region"]["requirement_known"] is True
    for field in ("biz_type", "annual_revenue_krw", "employee_count"):
        assert by_field[field]["status"] == "unknown"
        assert by_field[field]["requirement_known"] is False
    assert item["eligibility_status"] == "unknown"
    assert item["draft_allowed"] is False


def test_a_notice_declared_read_with_no_limits_is_still_a_candidate(grant_client):
    """🔒 양성 대조 - 읽었고 제한이 없다고 확인된 공고까지 막으면 반대쪽 결함이다."""
    client, admin = grant_client
    _insert_unread_grant(admin)
    admin.execute(
        "UPDATE grants_catalog SET requirement_axes_extracted=%s WHERE id=%s",
        (Jsonb(_ALL_AXES), _UNREAD),
    )

    item = _item(client, "unread-requirements")

    assert item["eligibility_status"] == "pass"
    assert item["draft_allowed"] is True
    assert "grant_requirements_unconfirmed" not in item["draft_block_reasons"]


def test_the_detail_refuses_preparation_and_names_the_unconfirmed_conditions(grant_client):
    client, admin = grant_client
    _insert_unread_grant(admin)

    data = _opportunity(client, _UNREAD).json()["data"]

    assert data["preparation_allowed"] is False
    assert "grant_requirements_unconfirmed" in data["preparation_block_reasons"]
    assert sorted(data["unconfirmed_requirement_fields"]) == sorted(_ALL_AXES)
    listed = _item(client, "unread-requirements")
    assert listed["draft_block_reasons"] == data["preparation_block_reasons"]


def test_the_detail_lists_no_unconfirmed_condition_for_a_read_notice(grant_client):
    client, _ = grant_client  # 기본 공고는 모든 축을 읽었다고 표시한 행이다

    data = _opportunity(client, _PASS).json()["data"]

    assert data["unconfirmed_requirement_fields"] == []
