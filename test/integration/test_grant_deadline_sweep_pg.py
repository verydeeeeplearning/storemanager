"""PLAN_70 Phase 3 D-03: 하루 1회 지원사업 마감 점검이 실제 PG 와 RLS 위에서 알림을 한 번만 만든다.

## 무엇을 지키는가

`/tick` 이 매장마다 마감까지 정확히 7일 또는 3일 남은 후보 공고를 찾아 앱 안 알림
(`notification_deliveries`)을 만든다. 이 파일은 다음을 확인한다.

1. 같은 날 점검이 두 번 돌아도 알림은 한 번이다(기록 표 `grant_deadline_alerts`와 점검 표식
   `grant_deadline_sweeps`).
2. 한국 시각 오전 9시 전에는 아무것도 읽거나 쓰지 않는다.
3. 받는 사람은 테넌트 전체 점주와 그 매장의 매장 관리자뿐이다.
4. 점검 후보는 `GET /v1/grants/matches` 목록과 같은 적격 판정을 쓴다(맞대어 확인).
5. 결제가 활성이 아니거나 매장이 활성이 아니면 알림이 없다(F06 접근 판정).

다른 테넌트가 서로의 공고와 매장을 보지 못하는 시험은 보안 표시를 달아
`test/security/test_grant_deadline_isolation_pg.py` 에 있다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.runtime.grant_deadline_sweep import PostgresGrantDeadlineSweeper

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

# 2026-07-14 10:00 KST. 서버 시계는 UTC 라 UTC 01:00 이다.
NOW = datetime(2026, 7, 14, 1, 0, tzinfo=UTC)
TODAY = date(2026, 7, 14)

STORE_A2 = "aaaaaaaa-2222-2222-2222-222222222222"
STORE_A3 = "aaaaaaaa-3333-3333-3333-333333333333"

OWNER_A = "owner-a"
MANAGER_A = "manager-a"
MANAGER_A2 = "manager-a2"
STAFF_A = "staff-a"
OWNER_B = "owner-b"

G7 = "62000000-0000-0000-0000-000000000001"
G3 = "62000000-0000-0000-0000-000000000002"
G5 = "62000000-0000-0000-0000-000000000003"
PAST = "62000000-0000-0000-0000-000000000004"
G7_BUSAN = "62000000-0000-0000-0000-000000000005"
G7_MFG = "62000000-0000-0000-0000-000000000006"
G8 = "62000000-0000-0000-0000-000000000007"
G4 = "62000000-0000-0000-0000-000000000008"
TA7 = "62000000-0000-0000-0000-000000000009"
TB7 = "62000000-0000-0000-0000-00000000000a"


def apply_end(days: int, *, hyphen: bool = False) -> str:
    return (TODAY + timedelta(days=days)).strftime("%Y-%m-%d" if hyphen else "%Y%m%d")


@dataclass
class DeadlineEnv:
    admin: Any
    factory: Any

    def sweeper(self, now: datetime = NOW) -> PostgresGrantDeadlineSweeper:
        return PostgresGrantDeadlineSweeper(self.factory, clock=lambda: now)

    def count(self, table: str, tenant_id: str | None = None) -> int:
        sql = f"SELECT count(*) AS n FROM {table}"
        params: tuple[str, ...] = ()
        if tenant_id is not None:
            sql += " WHERE tenant_id=%s"
            params = (tenant_id,)
        return int(self.admin.execute(sql, params).fetchone()["n"])

    def alerts(self, tenant_id: str) -> list[dict[str, Any]]:
        return list(
            self.admin.execute(
                "SELECT store_id::text AS store_id, grant_id::text AS grant_id, "
                "alert_date, days_left, deadline, recipients FROM grant_deadline_alerts "
                "WHERE tenant_id=%s ORDER BY alert_date, store_id, grant_id",
                (tenant_id,),
            ).fetchall()
        )

    def notifications(self, tenant_id: str) -> list[dict[str, Any]]:
        return list(
            self.admin.execute(
                "SELECT * FROM notification_deliveries WHERE tenant_id=%s ORDER BY idempotency_key",
                (tenant_id,),
            ).fetchall()
        )


def _insert_grant(
    admin: Any,
    grant_id: str,
    *,
    tenant_id: str | None,
    external_id: str,
    biz_type: str,
    region: str,
    days: int,
) -> None:
    admin.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
        "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
        "biz_type,region,apply_end,requirement_axes_extracted) VALUES "
        "(%s,%s,%s,%s,'bizinfo',%s,"
        "'official_api','official','allow',0.95,30,%s,%s,%s,%s,jsonb_build_array('biz_type','region','annual_revenue_krw','employee_count'))",
        (
            grant_id,
            tenant_id,
            external_id,
            f"공고 {external_id}",
            f"https://official.example/{external_id}",
            NOW,
            biz_type,
            region,
            apply_end(days),
        ),
    )


def seed_deadline_env(admin: Any, factory: Any) -> DeadlineEnv:
    admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    admin.execute(
        "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw,"
        "employee_count,onboarding_state) VALUES "
        "(%s,%s,'A1','음식점','서울',50000000,4,'STORE_ACTIVE'),"
        "(%s,%s,'A2','음식점','부산',50000000,4,'STORE_ACTIVE'),"
        "(%s,%s,'B1','제조업','부산',1000000,1,'STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, STORE_A2, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id in (DB_TENANT_A, DB_TENANT_B):
        admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
            "VALUES (%s,%s,'PAYMENT_ACTIVE','grant-deadline-test-contract',1)",
            (str(uuid4()), tenant_id),
        )
    members = (
        (DB_TENANT_A, OWNER_A, None, "owner"),  # 테넌트 전체 점주
        (DB_TENANT_A, MANAGER_A, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, MANAGER_A2, STORE_A2, "store_manager"),
        (DB_TENANT_A, STAFF_A, DB_STORE_A, "staff"),
        (DB_TENANT_B, OWNER_B, None, "owner"),
    )
    for tenant_id, user_id, store_id, role in members:
        admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )
    # 전역 공고(tenant_id NULL). 첫 번째 숫자는 마감까지 남은 날이다.
    _insert_grant(
        admin, G7, tenant_id=None, external_id="g7", biz_type="음식점", region="서울", days=7
    )
    _insert_grant(
        admin, G3, tenant_id=None, external_id="g3", biz_type="음식점", region="서울", days=3
    )
    _insert_grant(
        admin, G5, tenant_id=None, external_id="g5", biz_type="음식점", region="서울", days=5
    )
    _insert_grant(
        admin, PAST, tenant_id=None, external_id="past", biz_type="음식점", region="서울", days=-2
    )
    _insert_grant(
        admin,
        G7_BUSAN,
        tenant_id=None,
        external_id="g7-busan",
        biz_type="음식점",
        region="부산",
        days=7,
    )
    _insert_grant(
        admin,
        G7_MFG,
        tenant_id=None,
        external_id="g7-mfg",
        biz_type="제조업",
        region="부산",
        days=7,
    )
    _insert_grant(
        admin, G8, tenant_id=None, external_id="g8", biz_type="음식점", region="서울", days=8
    )
    _insert_grant(
        admin, G4, tenant_id=None, external_id="g4", biz_type="음식점", region="서울", days=4
    )
    # 테넌트 전용 공고.
    _insert_grant(
        admin,
        TA7,
        tenant_id=DB_TENANT_A,
        external_id="ta7",
        biz_type="음식점",
        region="서울",
        days=7,
    )
    _insert_grant(
        admin,
        TB7,
        tenant_id=DB_TENANT_B,
        external_id="tb7",
        biz_type="제조업",
        region="부산",
        days=7,
    )
    return DeadlineEnv(admin=admin, factory=factory)


@pytest.fixture
def env(pg_admin: Any, app_conn_factory: Any) -> DeadlineEnv:
    return seed_deadline_env(pg_admin, app_conn_factory)


# 오전 점검에서 테넌트 A 가 받아야 하는 알림: 매장 A1(음식점, 서울)은 G7, G3, TA7 이고
# 매장 A2(음식점, 부산)는 G7_BUSAN 이다. 지역이 다른 공고와 업종이 다른 공고는 적격 판정에서
# 빠진다. D-5, D-8, D-4, 마감 경과 공고는 알림 날이 아니다.
_EXPECTED_A = {
    (DB_STORE_A, G7, 7),
    (DB_STORE_A, G3, 3),
    (DB_STORE_A, TA7, 7),
    (STORE_A2, G7_BUSAN, 7),
}


def test_the_morning_sweep_alerts_only_eligible_grants_with_seven_or_three_days_left(
    env: DeadlineEnv,
) -> None:
    result = env.sweeper().sweep_tenant(DB_TENANT_A)

    assert result.skipped_reason is None
    assert result.alerts == 4
    rows = env.alerts(DB_TENANT_A)
    assert {(r["store_id"], r["grant_id"], r["days_left"]) for r in rows} == _EXPECTED_A
    assert all(r["alert_date"] == TODAY for r in rows)
    assert {r["deadline"] for r in rows} == {TODAY + timedelta(days=7), TODAY + timedelta(days=3)}


def test_two_sweeps_on_the_same_day_create_one_set_of_notifications(env: DeadlineEnv) -> None:
    first = env.sweeper().sweep_tenant(DB_TENANT_A)
    after_first = (
        env.count("notification_deliveries", DB_TENANT_A),
        env.count("grant_deadline_alerts", DB_TENANT_A),
        env.count("grant_deadline_sweeps", DB_TENANT_A),
    )
    # 같은 한국 날짜의 오후(UTC 08:00 = KST 17:00)에 한 번 더 돈다.
    second = env.sweeper(datetime(2026, 7, 14, 8, 0, tzinfo=UTC)).sweep_tenant(DB_TENANT_A)
    third = env.sweeper().sweep_tenant(DB_TENANT_A)

    assert first.alerts == 4
    assert second.skipped_reason == "already_swept"
    assert third.skipped_reason == "already_swept"
    assert after_first == (8, 4, 1)
    assert (
        env.count("notification_deliveries", DB_TENANT_A),
        env.count("grant_deadline_alerts", DB_TENANT_A),
        env.count("grant_deadline_sweeps", DB_TENANT_A),
    ) == after_first


def test_a_lost_sweep_marker_does_not_duplicate_notifications(env: DeadlineEnv) -> None:
    """점검 표식이 없어도 알림은 한 번이다(동시 실행이나 표식 기록 전 중단을 가정한다)."""
    env.sweeper().sweep_tenant(DB_TENANT_A)
    env.admin.execute("DELETE FROM grant_deadline_sweeps WHERE tenant_id=%s", (DB_TENANT_A,))

    again = env.sweeper().sweep_tenant(DB_TENANT_A)

    assert again.skipped_reason is None
    assert again.alerts == 0
    assert again.deduplicated == 4
    assert env.count("notification_deliveries", DB_TENANT_A) == 8
    assert env.count("grant_deadline_alerts", DB_TENANT_A) == 4
    assert env.count("grant_deadline_sweeps", DB_TENANT_A) == 1


def test_nothing_is_read_or_written_before_nine_in_the_korean_morning(env: DeadlineEnv) -> None:
    # UTC 6월 13일 23:30 = KST 7월 14일 08:30.
    early = env.sweeper(datetime(2026, 7, 13, 23, 30, tzinfo=UTC)).sweep_tenant(DB_TENANT_A)

    assert early.skipped_reason == "before_start_hour"
    assert env.count("grant_deadline_alerts") == 0
    assert env.count("grant_deadline_sweeps") == 0
    assert env.count("notification_deliveries") == 0

    # 같은 한국 날짜의 오전 9시에는 돈다.
    on_time = env.sweeper(datetime(2026, 7, 14, 0, 0, tzinfo=UTC)).sweep_tenant(DB_TENANT_A)

    assert on_time.alerts == 4


def test_a_sweep_with_no_due_grants_is_still_marked_done(env: DeadlineEnv) -> None:
    env.admin.execute("DELETE FROM grants_catalog")

    result = env.sweeper().sweep_tenant(DB_TENANT_A)

    assert result.skipped_reason is None
    assert result.alerts == 0
    assert env.count("grant_deadline_alerts") == 0
    assert env.count("grant_deadline_sweeps", DB_TENANT_A) == 1
    assert env.sweeper().sweep_tenant(DB_TENANT_A).skipped_reason == "already_swept"


def test_the_next_day_alerts_only_what_became_due(env: DeadlineEnv) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)

    tomorrow = env.sweeper(NOW + timedelta(days=1)).sweep_tenant(DB_TENANT_A)

    # 하루 뒤: G8 은 7일, G4 는 3일이 남는다. 어제 알린 G7, G3, TA7, G7_BUSAN 은 6일, 2일이
    # 남아 알림 날이 아니다.
    assert tomorrow.alerts == 2
    day_two = [r for r in env.alerts(DB_TENANT_A) if r["alert_date"] == TODAY + timedelta(days=1)]
    assert {(r["store_id"], r["grant_id"], r["days_left"]) for r in day_two} == {
        (DB_STORE_A, G8, 7),
        (DB_STORE_A, G4, 3),
    }
    assert env.count("grant_deadline_sweeps", DB_TENANT_A) == 2


def test_the_same_grant_alerts_again_when_three_days_are_left(env: DeadlineEnv) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)

    # 4일 뒤 G7 과 TA7 은 마감까지 3일이 남는다. 7일 전 알림과는 기준일이 달라 새 알림이다.
    env.sweeper(NOW + timedelta(days=4)).sweep_tenant(DB_TENANT_A)

    g7 = [r for r in env.alerts(DB_TENANT_A) if r["grant_id"] == G7]
    assert sorted(r["days_left"] for r in g7) == [3, 7]
    assert sorted(r["alert_date"] for r in g7) == [TODAY, TODAY + timedelta(days=4)]


def test_recipients_are_the_tenant_owner_and_the_managers_of_that_store(env: DeadlineEnv) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)

    by_alert: dict[tuple[str, str], set[str]] = {}
    for row in env.notifications(DB_TENANT_A):
        # 멱등 키: grant-deadline:{store}:{grant}:{date}:{user}
        _, store, grant, _day, user = row["idempotency_key"].split(":")
        by_alert.setdefault((store, grant), set()).add(row["target_ref"])
        assert user == row["target_ref"]
    assert by_alert == {
        (DB_STORE_A, G7): {OWNER_A, MANAGER_A},
        (DB_STORE_A, G3): {OWNER_A, MANAGER_A},
        (DB_STORE_A, TA7): {OWNER_A, MANAGER_A},
        (STORE_A2, G7_BUSAN): {OWNER_A, MANAGER_A2},
    }
    alerts = {(r["store_id"], r["grant_id"]): r["recipients"] for r in env.alerts(DB_TENANT_A)}
    assert set(alerts.values()) == {2}


def test_a_notification_is_an_in_app_row_a_reader_could_show(env: DeadlineEnv) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)

    rows = env.notifications(DB_TENANT_A)

    assert len(rows) == 8
    for row in rows:
        assert row["channel"] == "app"
        assert row["template_id"] == "grant_deadline:v1"
        assert row["status"] == "delivered"
        assert row["run_id"] is None
        assert row["title"].strip() and row["body"].strip()
    g3 = next(r for r in rows if f":{DB_STORE_A}:{G3}:" in f":{r['idempotency_key']}:")
    assert "3일" in g3["title"]
    assert "공고 g3" in g3["body"]
    assert (TODAY + timedelta(days=3)).strftime("%Y-%m-%d") in g3["body"]


def test_a_store_with_unknown_eligibility_is_told_to_check_and_a_failing_one_is_not(
    env: DeadlineEnv,
) -> None:
    # 업종과 지역이 비어 있는 매장은 어느 공고에도 'fail' 이 아니라 'unknown' 이다.
    env.admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,'A3','STORE_ACTIVE')",
        (STORE_A3, DB_TENANT_A),
    )

    env.sweeper().sweep_tenant(DB_TENANT_A)

    a3 = {r["grant_id"] for r in env.alerts(DB_TENANT_A) if r["store_id"] == STORE_A3}
    assert a3 == {G7, G3, TA7, G7_BUSAN, G7_MFG}
    # 매장 A1(음식점, 서울)에는 지역이나 업종이 다른 공고가 오지 않는다.
    a1 = {r["grant_id"] for r in env.alerts(DB_TENANT_A) if r["store_id"] == DB_STORE_A}
    assert a1 == {G7, G3, TA7}
    unknown_body = next(
        r["body"]
        for r in env.notifications(DB_TENANT_A)
        if f":{STORE_A3}:{G7_MFG}:" in f":{r['idempotency_key']}:"
    )
    assert "확인" in unknown_body


@pytest.mark.parametrize(
    ("sql", "params"),
    [
        ("UPDATE billing_subscriptions SET state='PAST_DUE' WHERE tenant_id=%s", (DB_TENANT_A,)),
        (
            "UPDATE billing_subscriptions SET state='PAYMENT_PENDING' WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ),
        ("DELETE FROM billing_subscriptions WHERE tenant_id=%s", (DB_TENANT_A,)),
        (
            "UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ),
    ],
)
def test_a_store_without_the_grant_feature_entitlement_is_not_notified(
    env: DeadlineEnv, sql: str, params: tuple[str, ...]
) -> None:
    env.admin.execute(sql, params)

    result = env.sweeper().sweep_tenant(DB_TENANT_A)

    assert result.alerts == 0
    assert env.count("grant_deadline_alerts", DB_TENANT_A) == 0
    assert env.count("notification_deliveries", DB_TENANT_A) == 0


def test_the_sweep_agrees_with_the_grant_match_list(env: DeadlineEnv) -> None:
    """점검 후보는 목록 화면과 같은 적격 판정을 쓴다(D-7, D-3 이고 fail 이 아닌 항목)."""
    env.sweeper().sweep_tenant(DB_TENANT_A)
    service = PostgresGrantService(env.factory, clock=lambda: NOW)
    owner = ProductIdentity(DB_TENANT_A, OWNER_A, "owner", DB_STORE_A)
    listed = service.matches(owner, store_id=DB_STORE_A, status=None).data.items

    expected = {
        item.opportunity_id
        for item in listed
        if item.days_to_deadline in (7, 3) and item.eligibility_status != "fail"
    }
    swept = {r["grant_id"] for r in env.alerts(DB_TENANT_A) if r["store_id"] == DB_STORE_A}

    assert expected, "목록에서 알림 후보가 하나도 나오지 않으면 이 대조는 아무것도 확인하지 못한다"
    assert swept == expected


def test_an_alert_row_is_unique_per_store_grant_and_base_date(env: DeadlineEnv) -> None:
    from psycopg.errors import UniqueViolation

    env.sweeper().sweep_tenant(DB_TENANT_A)

    with pytest.raises(UniqueViolation):
        env.admin.execute(
            "INSERT INTO grant_deadline_alerts(tenant_id,store_id,grant_id,alert_date,"
            "days_left,deadline,recipients) VALUES (%s,%s,%s,%s,7,%s,0)",
            (DB_TENANT_A, DB_STORE_A, G7, TODAY, TODAY + timedelta(days=7)),
        )


def test_the_app_role_can_only_read_and_append_the_new_tables(env: DeadlineEnv) -> None:
    for table in ("grant_deadline_alerts", "grant_deadline_sweeps"):
        privileges = {
            privilege: env.admin.execute(
                "SELECT has_table_privilege('app', %s, %s) AS granted", (table, privilege)
            ).fetchone()["granted"]
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE")
        }
        assert privileges == {"SELECT": True, "INSERT": True, "UPDATE": False, "DELETE": False}


# ── PLAN_70 6.9: 매니저 없이 보낸 알림이 브리핑에 읽기 전용 카드로 닿는다 ─────────────


def _sweep_at_now(env: DeadlineEnv) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)
    # 발송기는 고정 시계(NOW)로 돌지만 행 시각은 DB 기본값이다. 같은 순간으로 맞춘다.
    env.admin.execute("UPDATE notification_deliveries SET created_at=%s", (NOW,))


def _notices(env: DeadlineEnv, actor: str, role: str, *, store_id: str | None = None):
    from src.infrastructure.api.manager import PostgresManagerService

    service = PostgresManagerService(env.factory, now=lambda: NOW)
    briefing = service.today(ProductIdentity(DB_TENANT_A, actor, role), store_id=store_id)
    return briefing.deadline_notices


def test_a_plain_deadline_alert_reaches_its_recipient_briefing_as_a_read_only_card(
    env: DeadlineEnv,
) -> None:
    _sweep_at_now(env)

    owner = _notices(env, OWNER_A, "owner")
    assert {
        (str(item.read_target.store_id), str(item.read_target.opportunity_id), item.days_left)
        for item in owner
    } == _EXPECTED_A
    for item in owner:
        assert item.case_id is None and item.case_version is None
        assert item.next_user_action is None
        assert item.effect_capability.value == "READ_ONLY"
        # 앱에 게시된 알림이다. 점주가 열어 보았다는 증거는 아직 없다.
        assert item.delivery_stage.value == "app_published"
        # 공고 제목은 외부 원문이다. 카드 문구로 옮기지 않는다.
        assert "공고 g" not in item.model_dump_json() and "공고 ta" not in item.model_dump_json()
    # 매장 A1 관리자는 자기 매장 알림만 받는다. 다른 매장의 관리자 앞 알림은 보이지 않는다.
    assert {
        str(item.read_target.store_id) for item in _notices(env, MANAGER_A, "store_manager")
    } == {DB_STORE_A}
    assert {
        str(item.read_target.store_id) for item in _notices(env, MANAGER_A2, "store_manager")
    } == {STORE_A2}
    # 점주가 한 매장만 고르면 그 매장 알림만 남는다.
    assert {
        str(item.read_target.store_id)
        for item in _notices(env, OWNER_A, "owner", store_id=STORE_A2)
    } == {STORE_A2}


def test_a_changed_grant_deadline_withdraws_the_fallback_card(env: DeadlineEnv) -> None:
    _sweep_at_now(env)
    env.admin.execute("UPDATE grants_catalog SET apply_end=%s WHERE id=%s", (apply_end(9), G7))
    env.admin.execute(
        "UPDATE stores SET onboarding_state='REVIEW_REQUIRED' WHERE id=%s", (STORE_A2,)
    )

    remaining = {
        (str(item.read_target.store_id), str(item.read_target.opportunity_id))
        for item in _notices(env, OWNER_A, "owner")
    }
    assert remaining == {(DB_STORE_A, G3), (DB_STORE_A, TA7)}
