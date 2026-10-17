"""공고를 보고 **준비실까지 완주**한다 — 화면이 실제로 밟는 순서 그대로 (C9 Phase 7).

## 🔴 왜 이 테스트인가 (실측 2026-08-23)

C9 Phase 2–6 이 F06 의 화면을 다 세웠다. 그런데 그 화면들이 밟는 **순서 전체**를 한 번에
지나가 본 적이 없다. 조각마다 초록이었지만 걸음 전체를 걸어 본 적이 없는 상태는 이 레포가
이미 여러 번 겪었다 — 그리고 그 사이에 끊긴 자리는 언제나 *"빈 화면"* 으로만 보였다.

여기서 지나가는 순서는 화면이 실제로 부르는 순서다:

    목록(matches) → 상세(opportunity) → 동의 → 준비 시작(create) → 준비실(read)
      → 조치(cancel) → **조사 대상 선택**

## 🔒 마지막 걸음이 이 테스트의 핵심이다

`PostgresResearchReadyCases` 는 tick 안에서 **결정론적 조회**로 조사 대상을 고른다. 웹이
만드는 준비실의 모양(`missing_fact_fields: []`)이 그 조회 조건과 어긋나면, 준비는
만들어지는데 **영원히 조사되지 않는다.** 그 어긋남은 화면에서 *"자료 수집 없음"* 으로만
보이고 실패로는 보이지 않는다. 그래서 grep 이 아니라 **데이터로** 확인한다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.agents.dossier_producer import PostgresResearchReadyCases
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 8, 23, 3, tzinfo=UTC)
_OWNER = "c9-owner"
_OPPORTUNITY = "62000000-0000-0000-0000-0000000000c9"
_CONSENT = "72000000-0000-0000-0000-0000000000c9"
#: 🔒 **하이픈 마감일**로 심는다 — 실 기업마당이 쓰는 모양이다(C9 Phase 1). 압축형으로만
#:    심으면 읽기 경로의 형식 결함이 이 완주에서 영원히 안 드러난다.
_APPLY_END = "2026-09-30"


@pytest.fixture
def grant_client(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw,"
        "employee_count,onboarding_state) "
        "VALUES (%s,%s,'A','음식점','서울',50000000,4,'STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE','grant-completion-test-contract',1)",
        (str(uuid4()), DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )
    # 🔒 화면이 기록하는 것과 **같은 모양**의 동의다(`DOSSIER_CONSENT`).
    #    `channel` 하나만 달라도 준비 시작이 100% 거부된다.
    pg_admin.execute(
        "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,status,version) "
        "VALUES (%s,%s,%s,'grant_application_preparation','product','granted','2026-08-23')",
        (_CONSENT, DB_TENANT_A, _OWNER),
    )
    pg_admin.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
        "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
        "biz_type,region,apply_end,requirement_axes_extracted) VALUES "
        "(%s,NULL,'c9-completion','소상공인 경영개선 지원',"
        "'bizinfo','https://www.bizinfo.go.kr/c9','official_api','official',"
        "'allow',0.95,30,%s,'음식점','서울',%s,jsonb_build_array('biz_type','region','annual_revenue_krw','employee_count'))",
        (_OPPORTUNITY, _NOW, _APPLY_END),
    )
    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            grant_service=PostgresGrantService(app_conn_factory, clock=lambda: _NOW),
        )
    )
    return client, app_conn_factory


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer owner"}


def test_the_walk_from_the_list_to_a_research_ready_dossier(grant_client) -> None:
    client, app_conn_factory = grant_client

    # ── ① 목록 — 화면이 여는 첫 문 ────────────────────────────────────────────
    # ⚠️ **`store_id` 다 — `storeId` 가 아니다.** 이 백엔드는 두 표기를 섞어 쓰고
    #    (`/v1/incidents` 는 `storeId`), 틀리면 422 다. 화면 쪽 정본은
    #    `feature-screens.ts` 의 `storeParam` 이고 `test_feature_screen_param_parity`
    #    가 그것을 OpenAPI 와 대조한다. 이 테스트도 같은 사실을 밟는다.
    listed = client.get("/v1/grants/matches", params={"store_id": DB_STORE_A}, headers=_auth())
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]["items"]
    assert len(items) == 1, "심은 공고가 목록에 없다 — 뒤 걸음이 전부 무의미하다."
    row = items[0]

    # 🔴 C9 Phase 1 이 고친 자리 — 하이픈 마감일이 읽기 경로를 지나간다.
    assert row["deadline"] == "2026-09-30"
    assert row["days_to_deadline"] == 38
    # 🔴 C9 Phase 2 가 고친 자리 — 목록의 id 로 상세에 갈 수 있어야 한다.
    opportunity_id = row["opportunity_id"]
    assert opportunity_id, "목록이 상세로 가는 재료를 주지 않는다."
    assert row["draft_allowed"] is True, row["draft_block_reasons"]

    # ── ② 상세 — 목록이 준 id 가 실제로 착지한다 ─────────────────────────────
    detail = client.get(
        f"/v1/grants/opportunities/{opportunity_id}",
        headers=_auth(),
        # 🔒 상세도 매장 자격을 판정한다(2026-08-27) — 목록과 같은 답을 해야 한다.
        params={"storeId": DB_STORE_A},
    )
    assert detail.status_code == 200, detail.text
    opportunity = detail.json()["data"]
    assert opportunity["preparation_allowed"] is True, opportunity["preparation_block_reasons"]
    # 🔒 화면은 이 값을 그리지 않지만 생성 본문이 요구한다(C9 Phase 4 의 `grantStart`).
    source_version = opportunity["source_version"]
    assert opportunity["apply_end"] == _APPLY_END

    # ── ③ 준비 시작 — 화면이 만드는 것과 **같은 본문** ───────────────────────
    created = client.post(
        f"/v1/grants/{opportunity_id}/dossiers",
        headers=_auth(),
        json={
            "store_id": DB_STORE_A,
            "expected_source_version": source_version,
            # 🔒 웹이 만드는 유일한 목표(`DOSSIER_GOAL_REF`).
            "goal_ref": "goal:grant-application-preparation",
            "consent_ref": f"consent:{_CONSENT}",
            "retention_until": (_NOW + timedelta(days=210)).isoformat(),
            # 🔴 **비워서 보낸다.** 질문을 만들면 `answer_safe_facts` 없이는 못 넘고,
            #    그 준비실은 아래 ⑥에서 조사 대상으로 선택되지 못한다.
            "missing_fact_fields": [],
            "document_candidates": [],
            "idempotency_key": "c9-completion-1",
        },
    )
    assert created.status_code == 201, created.text
    case_id = created.json()["data"]["case_id"]
    assert created.json()["data"]["state"] == "matched_candidate"

    # ── ④ 준비실 — 화면이 읽는 것 ────────────────────────────────────────────
    room = client.get(f"/v1/grants/dossiers/{case_id}", headers=_auth())
    assert room.status_code == 200, room.text
    envelope = room.json()
    assert envelope["data"]["version"] == 1
    assert envelope["data"]["source_changed"] is False
    # 🔒 "지금 할 수 있는 일" 은 **봉투**가 준다(C9 Phase 5·6).
    assert "cancel" in envelope["available_actions"]
    assert envelope["data"]["submission_capability"] == "USER_MANUAL_ONLY"
    assert envelope["data"]["external_effect_count"] == 0

    # ── ⑤ 조사 대상 — **데이터로** 확인한다 ──────────────────────────────────
    scope = GucTenantScope(DB_TENANT_A)
    ready = PostgresResearchReadyCases(app_conn_factory, clock=lambda: _NOW)(DB_STORE_A, scope)
    assert [item.case_id for item in ready] == [case_id], (
        "웹이 만든 준비실이 조사 대상으로 선택되지 않는다. 준비는 만들어지는데 영원히 "
        "조사되지 않는 상태이고, 화면에는 '자료 수집 없음' 으로만 보인다."
    )

    # ── ⑥ 중단 — 화면이 부르는 조치가 실제로 통과한다 ───────────────────────
    cancelled = client.post(
        f"/v1/grants/dossiers/{case_id}/cancel",
        headers=_auth(),
        json={"expected_version": envelope["data"]["version"]},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["state"] == "cancelled"

    # 🔒 중단한 준비실은 **조사 대상에서 빠진다.** 안 빠지면 tick 이 죽은 케이스에
    #    에이전트 예산을 쓴다.
    after = PostgresResearchReadyCases(app_conn_factory, clock=lambda: _NOW)(DB_STORE_A, scope)
    assert [item.case_id for item in after] == []


def test_a_dossier_with_open_questions_is_never_picked_up(grant_client) -> None:
    """🔴 화면이 질문을 만들면 그 준비실은 **멈춘다** — 그 사실을 데이터로 고정한다.

    이 레포에 `safe-fact:` 참조를 만드는 production 코드가 없으므로, 질문이 하나라도 있으면
    아무도 그것을 지울 수 없다.

    ⚠️ **이 테스트가 증명하는 것을 정확히 적는다**(뮤테이션으로 확인, 2026-08-23).
       빠지는 이유는 `state='matched_candidate'` 필터다 — 질문이 있으면 생성 직후 상태가
       `facts_needed` 이기 때문이다. 조회의 *미답변 질문 0건* 조건(`a.safe_fact_ref IS
       NULL`)을 뒤집어도 이 테스트는 **초록이었다.** 상태가 이미 같은 사실을 담고 있어서다
       (`FACTS_NEEDED if remaining else MATCHED_CANDIDATE`).
       즉 그 SQL 조건은 두 번째 벨트이고, 그 독립성은 여기서 증명되지 않는다.

    🔒 그래도 이 테스트는 필요하다. 막는 것은 *"화면이 `missing_fact_fields` 를 채우기
       시작하면 그 준비실이 조사 단계에 도달하지 못한다"* 는 사실이고, 그것은 어느 조건이
       막든 참이다. `answer_safe_facts` 를 부를 수 있게 되면 전제가 바뀐다.
    """
    client, app_conn_factory = grant_client
    detail = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_auth(),
        params={"storeId": DB_STORE_A},
    )
    source_version = detail.json()["data"]["source_version"]

    created = client.post(
        f"/v1/grants/{_OPPORTUNITY}/dossiers",
        headers=_auth(),
        json={
            "store_id": DB_STORE_A,
            "expected_source_version": source_version,
            "goal_ref": "goal:grant-application-preparation",
            "consent_ref": f"consent:{_CONSENT}",
            "retention_until": (_NOW + timedelta(days=210)).isoformat(),
            # 화면이 이렇게 보내기 시작하면 ↓ 가 참이 된다.
            "missing_fact_fields": ["employee_count"],
            "document_candidates": [],
            "idempotency_key": "c9-completion-2",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["data"]["state"] == "facts_needed"

    ready = PostgresResearchReadyCases(app_conn_factory)(DB_STORE_A, GucTenantScope(DB_TENANT_A))
    assert ready == (), (
        "미답변 질문이 있는 준비실이 조사 대상으로 잡혔다 — 조건이 바뀌었다면 화면의 "
        "`missing_fact_fields: []` 결정을 다시 판단하라."
    )
