"""P71-F040b: 단위가 섞인 재고는 점주 확인이 있을 때만 캠페인 계획을 연다 (실제 PG 상태).

사용자 결정(2026-10-10): 재고 단위가 섞인 매장은 점주가 '재고 비교가 정확하지 않을 수 있음'을
확인한 기록이 있으면 계획을 허용한다. 확인이 없으면 f040의 보수적 거절을 그대로 유지한다.

이 파일이 고정하는 사실은 다섯 가지다.

1. 확인이 없으면 거절하고, 응답이 확인이 필요하다는 이유 코드를 준다.
2. 확인은 owner, hq_admin만 남길 수 있고 누가, 언제, 어떤 구성에 대해 했는지 남는다.
3. 확인은 재고 단위 구성에 묶인다. 구성이 바뀌거나, 다른 매장, 다른 테넌트면 쓰지 않는다.
4. 허용된 계획에는 '재고 비교는 참고용' 표시가 남는다.
5. 쿠폰 상한과 재고 수량을 비교하는 규칙, 계획 멱등 재생, 단위가 하나인 매장은 바뀌지 않는다.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.growth import PostgresGrowthService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_campaign_opportunity_api_pg import (
    _DAY,
    _NOW,
    _SEGMENT,
    _plan_body,
)
from test.integration.test_campaign_opportunity_api_pg import (
    client as client,
)

pytestmark = pytest.mark.integration

_STATEMENT = "mixed_unit_inventory_reference_only"
_STORE_A2 = "aaaaaaaa-2222-4222-8222-aaaaaaaaaaa2"
_CAMPAIGN_A2 = "61000000-0000-4000-8000-0000000000a2"

_IDENTITIES = {
    "owner": ProductIdentity(DB_TENANT_A, "f10-owner", "owner", DB_STORE_A),
    "hq": ProductIdentity(DB_TENANT_A, "f10-hq", "hq_admin", None),
    "manager": ProductIdentity(DB_TENANT_A, "f10-manager", "store_manager", DB_STORE_A),
    "auditor": ProductIdentity(DB_TENANT_A, "f10-auditor", "auditor", DB_STORE_A),
    "staff": ProductIdentity(DB_TENANT_A, "f10-staff", "staff", DB_STORE_A),
    "owner_a2": ProductIdentity(DB_TENANT_A, "f10-owner-a2", "owner", _STORE_A2),
    "owner_b": ProductIdentity(DB_TENANT_B, "f10-owner-b", "owner", DB_STORE_B),
}


class _Env:
    def __init__(self, http: TestClient, pg_admin) -> None:
        self.http = http
        self.pg = pg_admin

    @staticmethod
    def auth(who: str = "owner") -> dict[str, str]:
        return {"Authorization": f"Bearer {who}"}

    def opportunity(self, who: str = "owner") -> dict:
        response = self.http.get(
            "/v1/growth/campaign-opportunities",
            headers=self.auth(who),
            params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
        )
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def acknowledge(
        self, opportunity_id: str, *, who: str = "owner", fingerprint: str | None = None
    ):
        if fingerprint is None:
            fingerprint = self.pg.execute(
                "SELECT facts->>'inventory_unit_fingerprint' AS fp FROM campaign_opportunities "
                "WHERE id=%s",
                (opportunity_id,),
            ).fetchone()["fp"]
        return self.http.post(
            f"/v1/growth/campaign-opportunities/{opportunity_id}/inventory-unit-acknowledgements",
            headers=self.auth(who),
            json={"unit_fingerprint": fingerprint, "statement": _STATEMENT},
        )

    def plan(
        self,
        opportunity_id: str,
        key: str,
        *,
        who: str = "owner",
        inventory_cap: int | None = None,
        campaign_id: str | None = None,
    ):
        body = _plan_body(key)
        if inventory_cap is not None:
            body["offer"]["inventory_cap"] = inventory_cap  # type: ignore[index]
        if campaign_id is not None:
            body["campaign_id"] = campaign_id
        return self.http.post(
            f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
            headers=self.auth(who),
            json=body,
        )

    def count(self, table: str) -> int:
        return self.pg.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]  # noqa: S608


def _seed_policy(pg_admin, *, key: str, sku: str, unit: str) -> None:
    pg_admin.execute(
        "INSERT INTO inventory_policies("
        "id,tenant_id,store_id,sku,version,unit,target_cover_days,safety_stock_units,"
        "lead_time_days,pack_size,min_order_qty,supplier_id,freshness_max_hours,"
        "idempotency_key,created_by,created_at) "
        "VALUES (%s,%s,%s,%s,1,%s,3,1,2,1,1,'manual',24,%s,'seed',%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, sku, unit, f"{key}:policy:{sku}", _NOW),
    )


def _seed_snapshot(pg_admin, *, key: str, minutes_ago: int, lines) -> None:
    observed = _NOW - timedelta(minutes=minutes_ago)
    pg_admin.execute(
        "INSERT INTO inventory_snapshots("
        "id,tenant_id,store_id,observed_at,source_mode,source_watermark,lines,"
        "idempotency_key,created_by,created_at) "
        "VALUES (%s,%s,%s,%s,'USER_INPUT',%s,%s,%s,'seed',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            observed,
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
            observed,
        ),
    )


def _make_mixed(pg_admin) -> None:
    """beans 100 kg + cups 500 ea. 두 줄 모두 정책 단위와 일치하므로 판단은 추천이다."""
    _seed_policy(pg_admin, key="f040b:mixed", sku="cups", unit="ea")
    _seed_snapshot(
        pg_admin,
        key="f040b:mixed",
        minutes_ago=30,
        lines=[("beans", "kg", 100), ("cups", "ea", 500)],
    )


@pytest.fixture
def env(client, pg_admin, app_conn_factory) -> _Env:
    """`client` fixture 가 시딩한 DB 위에 역할별 신원을 가진 앱을 하나 더 만든다."""
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'B')",
        (DB_TENANT_B,),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,'B1','STORE_ACTIVE')",
        (DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,'A2','STORE_ACTIVE')",
        (_STORE_A2, DB_TENANT_A),
    )
    memberships = [
        (DB_TENANT_A, "f10-hq", None, "hq_admin"),
        (DB_TENANT_A, "f10-manager", DB_STORE_A, "store_manager"),
        (DB_TENANT_A, "f10-auditor", DB_STORE_A, "auditor"),
        (DB_TENANT_A, "f10-staff", DB_STORE_A, "staff"),
        (DB_TENANT_A, "f10-owner-a2", _STORE_A2, "owner"),
        (DB_TENANT_B, "f10-owner-b", DB_STORE_B, "owner"),
    ]
    for tenant, user, store, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant, user, store, role),
        )

    def resolve(token: str) -> ProductIdentity:
        return _IDENTITIES[token]

    http = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=resolve,
            growth_service=PostgresGrowthService(
                app_conn_factory,
                clock=lambda: _NOW,
                stale_after=timedelta(hours=24),
            ),
        )
    )
    return _Env(http, pg_admin)


def _mixed_opportunity(env: _Env) -> dict:
    _make_mixed(env.pg)
    data = env.opportunity()
    assert data["outcome"] == "recommend_campaign", data
    assert data["facts"]["inventory_summable"] is False, data["facts"]
    return data


# --- 1. 확인이 없으면 거절하고 이유 코드를 준다 ---------------------------------------


def test_mixed_unit_facts_expose_the_composition_the_owner_would_confirm(env) -> None:
    facts = _mixed_opportunity(env)["facts"]

    assert facts["inventory_unit_composition"] == [
        {"sku": "beans", "unit": "kg", "unit_verified": True},
        {"sku": "cups", "unit": "ea", "unit_verified": True},
    ]
    assert len(facts["inventory_unit_fingerprint"]) == 64
    # 단위를 무시한 합계는 비교 참고값으로만 따로 싣고, 정확한 총량은 여전히 없다.
    assert facts["inventory_reference_total_units"] == 600
    assert facts["inventory_total_units"] is None


def test_plan_without_acknowledgement_is_still_rejected_and_names_the_reason(env) -> None:
    data = _mixed_opportunity(env)

    plan = env.plan(data["id"], "f040b:noack:plan")

    assert plan.status_code == 422, plan.text
    assert plan.json()["detail"] == "inventory_unit_acknowledgement_required"
    assert env.count("campaign_plan_versions") == 0


# --- 2. owner, hq_admin 확인과 감사 기록, 허용된 계획의 표시 ------------------------------


def test_owner_acknowledgement_opens_the_plan_and_marks_it_reference_only(env) -> None:
    data = _mixed_opportunity(env)

    ack = env.acknowledge(data["id"])

    assert ack.status_code == 201, ack.text
    record = ack.json()
    assert record["opportunity_id"] == data["id"]
    assert record["store_id"] == DB_STORE_A
    assert record["unit_fingerprint"] == data["facts"]["inventory_unit_fingerprint"]
    assert record["unit_composition"] == data["facts"]["inventory_unit_composition"]
    assert record["statement"] == _STATEMENT
    assert record["acknowledged_by"] == "f10-owner"
    assert record["acknowledged_role"] == "owner"
    assert datetime.fromisoformat(record["acknowledged_at"]) == _NOW
    stored = env.pg.execute(
        "SELECT tenant_id::text, store_id::text, acknowledged_by, acknowledged_role "
        "FROM campaign_inventory_unit_acknowledgements WHERE id=%s",
        (record["id"],),
    ).fetchone()
    assert stored == {
        "tenant_id": DB_TENANT_A,
        "store_id": DB_STORE_A,
        "acknowledged_by": "f10-owner",
        "acknowledged_role": "owner",
    }

    plan = env.plan(data["id"], "f040b:ack:plan")

    assert plan.status_code == 201, plan.text
    body = plan.json()
    assert body["inventory_reference_only"] is True
    assert body["inventory_unit_acknowledgement_id"] == record["id"]
    row = env.pg.execute(
        "SELECT inventory_unit_acknowledgement_id::text AS ack FROM campaign_plan_versions "
        "WHERE id=%s",
        (body["id"],),
    ).fetchone()
    assert row["ack"] == record["id"]


def test_hq_admin_may_acknowledge_for_a_store(env) -> None:
    data = _mixed_opportunity(env)

    ack = env.acknowledge(data["id"], who="hq")

    assert ack.status_code == 201, ack.text
    assert ack.json()["acknowledged_role"] == "hq_admin"
    assert env.plan(data["id"], "f040b:hq:plan", who="owner").status_code == 201


def test_a_store_manager_may_create_the_plan_once_the_owner_has_acknowledged(env) -> None:
    """확인은 owner, hq_admin 이 남기지만 계획은 기존처럼 쓰기 역할이 만든다."""
    data = _mixed_opportunity(env)
    assert env.plan(data["id"], "f040b:manager:before", who="manager").status_code == 422
    assert env.acknowledge(data["id"]).status_code == 201

    plan = env.plan(data["id"], "f040b:manager:after", who="manager")

    assert plan.status_code == 201, plan.text
    assert plan.json()["inventory_reference_only"] is True


@pytest.mark.parametrize("who", ["manager", "auditor", "staff"])
def test_other_roles_cannot_acknowledge_and_the_plan_stays_closed(env, who) -> None:
    data = _mixed_opportunity(env)

    ack = env.acknowledge(data["id"], who=who)

    assert ack.status_code == 403, ack.text
    assert env.count("campaign_inventory_unit_acknowledgements") == 0
    plan = env.plan(data["id"], f"f040b:{who}:plan")
    assert plan.status_code == 422
    assert plan.json()["detail"] == "inventory_unit_acknowledgement_required"


def test_acknowledgement_is_idempotent_for_the_same_composition(env) -> None:
    data = _mixed_opportunity(env)

    first = env.acknowledge(data["id"])
    second = env.acknowledge(data["id"], who="hq")

    assert first.status_code == second.status_code == 201
    # 같은 구성에는 기록이 하나이고, 처음 확인한 사람이 그대로 남는다.
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["acknowledged_by"] == "f10-owner"
    assert env.count("campaign_inventory_unit_acknowledgements") == 1


def test_acknowledgement_must_name_the_composition_the_opportunity_shows(env) -> None:
    data = _mixed_opportunity(env)

    ack = env.acknowledge(data["id"], fingerprint="0" * 64)

    assert ack.status_code == 422, ack.text
    assert env.count("campaign_inventory_unit_acknowledgements") == 0
    assert env.plan(data["id"], "f040b:wrongfp:plan").status_code == 422


# --- 3. 구성에 묶인다: 단위가 하나면 확인이 필요 없고, 구성이 바뀌면 쓰지 않는다 -------------


def test_single_unit_stock_needs_no_acknowledgement_and_is_not_marked(env) -> None:
    data = env.opportunity()
    assert data["facts"]["inventory_summable"] is True

    ack = env.acknowledge(data["id"], fingerprint="0" * 64)
    plan = env.plan(data["id"], "f040b:single:plan")

    assert ack.status_code == 422, ack.text
    assert plan.status_code == 201, plan.text
    assert plan.json()["inventory_reference_only"] is False
    assert plan.json()["inventory_unit_acknowledgement_id"] is None


def test_unit_mismatch_opportunity_is_not_acknowledgeable(env) -> None:
    """정책 단위와 어긋난 줄은 환산 규칙이 없다. 확인으로 열리지 않고 판단도 추천이 아니다."""
    _seed_policy(env.pg, key="f040b:mismatch", sku="cups", unit="ea")
    _seed_snapshot(
        env.pg,
        key="f040b:mismatch",
        minutes_ago=30,
        lines=[("beans", "kg", 100), ("cups", "box", 7)],
    )
    data = env.opportunity()
    assert data["outcome"] == "do_not_campaign"

    ack = env.acknowledge(data["id"], fingerprint="0" * 64)

    assert ack.status_code == 422, ack.text
    assert env.count("campaign_inventory_unit_acknowledgements") == 0


def test_a_changed_unit_composition_does_not_reuse_the_earlier_acknowledgement(env) -> None:
    old = _mixed_opportunity(env)
    assert env.acknowledge(old["id"]).status_code == 201

    # 새 품목(milk, l)이 늘어 단위 구성이 바뀐다.
    _seed_policy(env.pg, key="f040b:changed", sku="milk", unit="l")
    _seed_snapshot(
        env.pg,
        key="f040b:changed",
        minutes_ago=10,
        lines=[("beans", "kg", 100), ("cups", "ea", 500), ("milk", "l", 30)],
    )

    # 1) 이미 있던 기회 행으로 계획을 만들면, 지금 구성이 확인한 구성과 다르다고 거절한다.
    stale = env.plan(old["id"], "f040b:changed:stale-plan")
    assert stale.status_code == 409, stale.text
    assert stale.json()["detail"] == "inventory_unit_composition_changed"

    # 2) 새로 조회한 기회는 새 구성이므로 이전 확인을 쓰지 않고 다시 확인을 요구한다.
    fresh = env.opportunity()
    assert fresh["id"] != old["id"]
    assert (
        fresh["facts"]["inventory_unit_fingerprint"] != old["facts"]["inventory_unit_fingerprint"]
    )
    renewed = env.plan(fresh["id"], "f040b:changed:fresh-plan")
    assert renewed.status_code == 422, renewed.text
    assert renewed.json()["detail"] == "inventory_unit_acknowledgement_required"
    assert env.count("campaign_plan_versions") == 0

    # 3) 새 구성을 확인하면 열린다. 기록은 구성마다 하나씩이다.
    assert env.acknowledge(fresh["id"]).status_code == 201
    assert env.plan(fresh["id"], "f040b:changed:fresh-plan-2").status_code == 201
    assert env.count("campaign_inventory_unit_acknowledgements") == 2


def test_acknowledgement_cannot_be_created_for_a_composition_that_already_changed(env) -> None:
    old = _mixed_opportunity(env)
    _seed_policy(env.pg, key="f040b:late", sku="milk", unit="l")
    _seed_snapshot(
        env.pg,
        key="f040b:late",
        minutes_ago=10,
        lines=[("beans", "kg", 100), ("cups", "ea", 500), ("milk", "l", 30)],
    )

    ack = env.acknowledge(old["id"])

    assert ack.status_code == 409, ack.text
    assert ack.json()["detail"] == "inventory_unit_composition_changed"
    assert env.count("campaign_inventory_unit_acknowledgements") == 0


# --- 4. 상한 비교 규칙과 멱등 재생은 바뀌지 않는다 ---------------------------------------


def test_the_reference_total_still_bounds_the_offer_cap_after_acknowledgement(env) -> None:
    data = _mixed_opportunity(env)
    assert env.acknowledge(data["id"]).status_code == 201

    over = env.plan(data["id"], "f040b:cap:over", inventory_cap=601)
    within = env.plan(data["id"], "f040b:cap:within", inventory_cap=600)

    assert over.status_code == 422, over.text
    assert over.json()["detail"] == "invalid_growth_input"
    assert within.status_code == 201, within.text


def test_plan_replay_returns_the_stored_plan_unchanged(env) -> None:
    data = _mixed_opportunity(env)
    assert env.acknowledge(data["id"]).status_code == 201
    first = env.plan(data["id"], "f040b:replay:plan")
    assert first.status_code == 201, first.text

    replay = env.plan(data["id"], "f040b:replay:plan")

    assert replay.status_code == 201
    assert replay.json() == first.json()
    assert replay.json()["inventory_reference_only"] is True
    assert env.count("campaign_plan_versions") == 1


# --- 5. 다른 매장, 다른 테넌트, 직원 역할의 확인은 쓰지 않는다 -----------------------------


def _copy_opportunity_to_store_a2(env: _Env, source_id: str) -> str:
    """같은 단위 구성을 가진 다른 매장의 추천 기회를 만든다(superuser 시딩)."""
    env.pg.execute(
        "INSERT INTO campaigns("
        "id,tenant_id,store_id,name,kind,status,channel,segment_ref,"
        "template_id,message,frequency_cap,template_approved,idempotency_key) "
        "VALUES (%s,%s,%s,'a2','kakao_friendtalk','draft','kakao_friendtalk',%s,"
        "'kakao-template-v1','10%% benefit',1,true,'seed:f10:a2')",
        (_CAMPAIGN_A2, DB_TENANT_A, _STORE_A2, f"segment:{_SEGMENT}"),
    )
    copied = str(uuid4())
    env.pg.execute(
        "INSERT INTO campaign_opportunities("
        "id,tenant_id,store_id,business_date,outcome,reasons,demand_gap_units,confidence,"
        "facts,excluded_counts_by_reason,source_watermarks,source_freshness,projection_hash,"
        "created_by) "
        "SELECT %s,tenant_id,%s,business_date,outcome,reasons,demand_gap_units,confidence,"
        "facts,excluded_counts_by_reason,source_watermarks,source_freshness,%s,'seed' "
        "FROM campaign_opportunities WHERE id=%s",
        (copied, _STORE_A2, "1" * 64, source_id),
    )
    return copied


def test_acknowledgement_for_one_store_is_not_used_for_another_store(env) -> None:
    data = _mixed_opportunity(env)
    assert env.acknowledge(data["id"]).status_code == 201
    other = _copy_opportunity_to_store_a2(env, data["id"])

    # 같은 단위 구성이어도 다른 매장 기회는 자기 매장의 확인이 있어야 열린다.
    plan = env.plan(other, "f040b:a2:plan", who="owner_a2", campaign_id=_CAMPAIGN_A2)
    assert plan.status_code == 422, plan.text
    assert plan.json()["detail"] == "inventory_unit_acknowledgement_required"
    assert env.count("campaign_plan_versions") == 0


def test_another_tenant_can_neither_acknowledge_nor_plan_with_this_tenants_records(env) -> None:
    data = _mixed_opportunity(env)
    assert env.acknowledge(data["id"]).status_code == 201

    ack = env.acknowledge(data["id"], who="owner_b")
    plan = env.plan(data["id"], "f040b:tenant-b:plan", who="owner_b")

    assert ack.status_code == 404, ack.text
    assert plan.status_code == 404, plan.text
    assert env.count("campaign_plan_versions") == 0
    assert env.count("campaign_inventory_unit_acknowledgements") == 1


def test_unpaid_tenant_cannot_acknowledge(env) -> None:
    data = _mixed_opportunity(env)
    env.pg.execute("DELETE FROM billing_subscriptions WHERE tenant_id=%s", (DB_TENANT_A,))

    ack = env.acknowledge(data["id"])

    assert ack.status_code == 403, ack.text
    assert env.count("campaign_inventory_unit_acknowledgements") == 0


# --- 6. 저장소 수준 보증: 확인 기록은 추가만 가능하고 owner, hq_admin 역할만 담는다 ---------


def test_acknowledgement_rows_are_append_only_and_limited_to_owner_roles(env) -> None:
    data = _mixed_opportunity(env)
    record = env.acknowledge(data["id"]).json()

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        env.pg.execute(
            "UPDATE campaign_inventory_unit_acknowledgements SET acknowledged_by='x' WHERE id=%s",
            (record["id"],),
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        env.pg.execute(
            "DELETE FROM campaign_inventory_unit_acknowledgements WHERE id=%s", (record["id"],)
        )
    with pytest.raises(psycopg.errors.CheckViolation):
        env.pg.execute(
            "INSERT INTO campaign_inventory_unit_acknowledgements("
            "id,tenant_id,store_id,opportunity_id,unit_fingerprint,unit_composition,"
            "statement_code,acknowledged_by,acknowledged_role,acknowledged_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'f10-staff','staff',%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                data["id"],
                "f" * 64,
                Jsonb(data["facts"]["inventory_unit_composition"]),
                _STATEMENT,
                _NOW,
            ),
        )
