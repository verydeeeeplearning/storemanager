"""PLAN_70 Phase 3 D-03: 마감 점검은 다른 테넌트의 공고, 매장, 수신자를 보지 못한다.

점검은 테넌트마다 따로 돌고 `app` 역할(RLS 우회 불가)로 읽고 쓴다. 이 파일은 세 가지를 확인한다.

1. 테넌트 A 의 점검은 테넌트 B 전용 공고와 B 의 매장을 보지 못하고, B 의 점주에게 알림을
   만들지 않는다. 반대 방향도 같다.
2. 기록 표(`grant_deadline_alerts`, `grant_deadline_sweeps`)는 FORCE RLS 라서 A 의 연결은 B 의 행을
   읽지도 만들지도 못한다.
3. 한 테넌트의 점검이 만든 알림은 다른 테넌트의 알림 수를 바꾸지 않는다.
"""

from __future__ import annotations

from typing import Any

import pytest
from psycopg.errors import InsufficientPrivilege
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_grant_deadline_sweep_pg import (
    G7,
    G7_MFG,
    OWNER_A,
    OWNER_B,
    TA7,
    TB7,
    TODAY,
    DeadlineEnv,
    seed_deadline_env,
)

pytestmark = pytest.mark.security


@pytest.fixture
def env(pg_admin: Any, app_conn_factory: Any) -> DeadlineEnv:
    return seed_deadline_env(pg_admin, app_conn_factory)


def _grants_alerted(env: DeadlineEnv, tenant_id: str) -> set[str]:
    return {row["grant_id"] for row in env.alerts(tenant_id)}


def test_a_tenant_sweep_never_sees_another_tenants_private_grants_or_stores(
    env: DeadlineEnv,
) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)

    assert TB7 not in _grants_alerted(env, DB_TENANT_A)
    assert {row["store_id"] for row in env.alerts(DB_TENANT_A)}.isdisjoint({DB_STORE_B})
    # 테넌트 B 의 행은 A 의 점검으로 하나도 생기지 않았다.
    assert env.count("grant_deadline_alerts", DB_TENANT_B) == 0
    assert env.count("grant_deadline_sweeps", DB_TENANT_B) == 0
    assert env.count("notification_deliveries", DB_TENANT_B) == 0


def test_the_other_tenant_sweep_is_equally_blind_to_the_first_tenants_private_grants(
    env: DeadlineEnv,
) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)

    env.sweeper().sweep_tenant(DB_TENANT_B)

    # B 의 매장(제조업, 부산)은 전역 공고 G7_MFG 와 B 전용 공고 TB7 만 받는다.
    assert _grants_alerted(env, DB_TENANT_B) == {G7_MFG, TB7}
    assert TA7 not in _grants_alerted(env, DB_TENANT_B)
    assert G7 not in _grants_alerted(env, DB_TENANT_B)
    recipients = {row["target_ref"] for row in env.notifications(DB_TENANT_B)}
    assert recipients == {OWNER_B}
    assert OWNER_A not in recipients
    # A 의 알림은 B 의 점검으로 늘거나 줄지 않았다.
    assert env.count("notification_deliveries", DB_TENANT_A) == 8


def test_one_tenants_connection_cannot_read_the_other_tenants_records(env: DeadlineEnv) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)
    env.sweeper().sweep_tenant(DB_TENANT_B)

    for table in ("grant_deadline_alerts", "grant_deadline_sweeps"):
        for mine, other in ((DB_TENANT_A, DB_TENANT_B), (DB_TENANT_B, DB_TENANT_A)):
            with env.factory() as conn, conn.transaction():
                GucTenantScope(mine).apply(conn)
                seen = {
                    str(row[0])
                    for row in conn.execute(f"SELECT DISTINCT tenant_id FROM {table}").fetchall()
                }
            assert seen == {mine}, f"{table}: {mine} 의 연결이 {other} 의 행을 보았다"


def test_one_tenants_connection_cannot_write_the_other_tenants_records(env: DeadlineEnv) -> None:
    with env.factory() as conn:
        with pytest.raises(InsufficientPrivilege):
            with conn.transaction():
                GucTenantScope(DB_TENANT_A).apply(conn)
                conn.execute(
                    "INSERT INTO grant_deadline_sweeps(tenant_id,sweep_date,alerts) "
                    "VALUES (%s,%s,0)",
                    (DB_TENANT_B, TODAY),
                )
        with pytest.raises(InsufficientPrivilege):
            with conn.transaction():
                GucTenantScope(DB_TENANT_A).apply(conn)
                conn.execute(
                    "INSERT INTO grant_deadline_alerts(tenant_id,store_id,grant_id,alert_date,"
                    "days_left,deadline,recipients) VALUES (%s,%s,%s,%s,7,%s,0)",
                    (DB_TENANT_B, DB_STORE_B, TB7, TODAY, TODAY),
                )
    assert env.count("grant_deadline_alerts") == 0
    assert env.count("grant_deadline_sweeps") == 0


def test_a_connection_without_a_tenant_sees_nothing(env: DeadlineEnv) -> None:
    env.sweeper().sweep_tenant(DB_TENANT_A)

    with env.factory() as conn, conn.transaction():
        for table in ("grant_deadline_alerts", "grant_deadline_sweeps"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
