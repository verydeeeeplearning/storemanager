"""P71 loop: 테넌트 정책이 일일 run 수를 정하지 않아도 시스템 천장이 있다.

## 결함

`tenant_policies.max_runs_per_day` 의 0 은 '제한 없음'으로 읽혔다. 스스로를 다시 예약하는 고리가
있으면 하루에 run 이 끝없이 만들어지는데, 이 값이 0 인 테넌트는 마지막 방어선이 없었다.

## 이 파일이 재는 것

- 정책이 비어 있어도(행이 없거나 0) 하루 run 수가 천장에 닿으면 다음 run 은 구동 전에 거부된다.
- 거부된 run 은 닫히지 않고 그대로 남아 다음 한국 날짜에 구동된다(보류).
- 정책이 0 보다 큰 값을 명시하면 그 값을 따른다. 천장은 정책이 비어 있을 때의 안전망이다.
- 이미 요금을 낸 run 의 재시도는 천장에 걸리지 않는다.

하루치 사용량은 관리자 연결로 천장 직전까지 채운다. run 2000개를 실제로 만들 필요는 없다.
"""

from __future__ import annotations

import pytest
from src.domain.services.loop_limits import SYSTEM_TENANT_DAILY_RUN_CEILING
from src.infrastructure.runtime.tenant_quota import PostgresTenantRunQuota
from src.infrastructure.runtime.tick import DriveOutcome, run_tick

from test.conftest import DB_TENANT_A
from test.integration.test_tenant_quota import _runtime, _seed_run, _set_cap
from test.integration.test_tenant_quota import _seed as _seed

pytestmark = [pytest.mark.integration, pytest.mark.security]

CEILING = SYSTEM_TENANT_DAILY_RUN_CEILING


def _fill_today(pg_admin, tenant_id: str, used: int) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_daily_run_usage(tenant_id, usage_date, runs_started) "
        "VALUES (%s, timezone('Asia/Seoul', now())::date, %s) "
        "ON CONFLICT (tenant_id, usage_date) DO UPDATE SET runs_started=EXCLUDED.runs_started",
        (tenant_id, used),
    )


def _scope(tenant_id: str):
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    return GucTenantScope(tenant_id)


def test_an_unset_policy_still_stops_runs_at_the_system_ceiling(_seed, pg_admin, app_conn_factory):
    _fill_today(pg_admin, DB_TENANT_A, CEILING - 1)
    quota = PostgresTenantRunQuota(app_conn_factory)
    last_allowed = _seed_run(pg_admin, DB_TENANT_A)
    over = _seed_run(pg_admin, DB_TENANT_A)

    assert quota.reserve(last_allowed, _scope(DB_TENANT_A)).allowed
    denied = quota.reserve(over, _scope(DB_TENANT_A))

    assert not denied.allowed
    assert denied.max_runs_per_day == CEILING


def test_a_policy_of_zero_is_not_unlimited(_seed, pg_admin, app_conn_factory):
    _set_cap(pg_admin, DB_TENANT_A, 0)
    _fill_today(pg_admin, DB_TENANT_A, CEILING)
    quota = PostgresTenantRunQuota(app_conn_factory)

    assert not quota.reserve(_seed_run(pg_admin, DB_TENANT_A), _scope(DB_TENANT_A)).allowed


def test_an_explicit_policy_cap_above_the_ceiling_is_followed(_seed, pg_admin, app_conn_factory):
    _set_cap(pg_admin, DB_TENANT_A, CEILING + 500)
    _fill_today(pg_admin, DB_TENANT_A, CEILING + 10)
    quota = PostgresTenantRunQuota(app_conn_factory)

    assert quota.reserve(_seed_run(pg_admin, DB_TENANT_A), _scope(DB_TENANT_A)).allowed


def test_a_run_already_charged_today_is_not_stopped_by_the_ceiling(
    _seed, pg_admin, app_conn_factory
):
    _fill_today(pg_admin, DB_TENANT_A, CEILING - 1)
    quota = PostgresTenantRunQuota(app_conn_factory)
    run_id = _seed_run(pg_admin, DB_TENANT_A)
    assert quota.reserve(run_id, _scope(DB_TENANT_A)).allowed
    _fill_today(pg_admin, DB_TENANT_A, CEILING)

    again = quota.reserve(run_id, _scope(DB_TENANT_A))

    assert again.allowed and again.already_charged


def test_the_tick_leaves_the_denied_run_queued_for_the_next_day(_seed, pg_admin, app_conn_factory):
    _fill_today(pg_admin, DB_TENANT_A, CEILING)
    run_id = _seed_run(pg_admin, DB_TENANT_A)
    queue, run_store, outbox, quota = _runtime(app_conn_factory)
    driven: list[str] = []

    def driver(claimed, _scope):
        driven.append(claimed.run_id)
        return DriveOutcome(done=True, event_name="ceiling_test")

    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        quota=quota,
        driver=driver,
        dispatcher=lambda _ref: pytest.fail("no outbox job is expected"),
        scope=_scope(DB_TENANT_A),
        worker_id="ceiling-tick",
    )

    assert report.quota_denied == (run_id,) and driven == []
    assert pg_admin.execute(
        "SELECT status, lease_owner FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone() == {"status": "created", "lease_owner": None}
