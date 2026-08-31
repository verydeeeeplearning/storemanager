"""아무것도 없는 테넌트에서 **/tick 이 집을 수 있는 run** 까지 (PLAN_60 P2.1 · 진단 A3).

## 🔴 이 앞 절반이 통째로 비어 있었다

`/tick` · 드라이버 · 도구 · 예산 · 승인 · outbox 가 전부 서 있었고, *"승인 → outbox 적재"*
는 `test_executor_seam_pg.py` 가 이미 건다. 그런데 **그 사슬의 첫 칸이 없었다** —
`graph_runs` 에 자율 run 을 넣는 production 경로가 0건이었다(시연 시드뿐).

⚠️ 그 부재의 얼굴은 오류가 아니라 **침묵**이다. 스케줄러가 매분 *"발화 0건"* 을 보고하고,
그것은 한가한 분과 구별되지 않는다.

## 🔒 production 객체만 쓴다 — 페이크로 잇지 않는다

`AutomationProvisioner` → `automation_registry` → `AutomationScheduler` →
`AutomationEventWorker` → `PostgresAgentRunFactory` → `graph_runs` → `PostgresRunQueue`.
페이크는 **시계 하나뿐**이다(cron 이 걸리는 분을 골라야 하므로).

🔴 시계를 페이크로 두는 것이 이 테스트의 유일한 타협이고, 그것은 안전하다 — 스케줄러가
`now` 를 주입받도록 설계된 이유가 정확히 [[timezone-boundary-defects]] 였다.

## 🔒 양쪽을 각각 되읽는다

이 레포는 *"run 은 `waiting_approval` 인데 `approval_requests` 는 0행"* 을 겪었다
([[two-guards-cancel-each-other]]). 그래서 *"행이 생겼다"* 로 끝내지 않고 **실제 소비자**
(`PostgresRunQueue.claim_due`)가 그것을 집어 오는지까지 확인한다 — 행은 있는데 claim
조건에 걸려 영원히 안 나오는 상태가 실재하기 때문이다(`product_preparation` 링크 가드).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from psycopg.types.json import Jsonb
from src.application.automations.create_automation_run import AutomationEventWorker
from src.domain.services.default_automations import DEFAULT_AUTOMATIONS, default_automation_id
from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.automation_provisioning import AutomationProvisioner
from src.infrastructure.runtime.automation_scheduler import (
    AutomationScheduler,
    ScheduledAutomation,
)
from src.infrastructure.runtime.automation_worker import (
    PostgresPlatformServicePrincipalResolver,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

pytestmark = [pytest.mark.e2e_loop, pytest.mark.integration]

_SALT = "routing-v1"
#: 표의 첫 줄(`exe01`)이 걸리는 분. 🔒 cron 을 여기 다시 적지 않는다 — 표가 바뀌면
#: `_due_moment` 가 함께 따라간다([[sync-list-cannot-count-itself]]).
_TARGET = DEFAULT_AUTOMATIONS[0]


def _bundle() -> dict[str, str]:
    return {
        "graph_version": "graph-v1",
        "executable_digest": "sha256:" + ("1" * 64),
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


def _due_moment() -> datetime:
    """`_TARGET.cron_expr` 가 실제로 걸리는 첫 분을 **찾아서** 돌려준다.

    ⚠️ 손으로 `datetime(..., 9, 30)` 을 적으면 표의 cron 을 바꾼 순간 이 테스트가
    *"발화 0건"* 으로 초록이 된다 — 실패가 아니라 **아무것도 검증하지 않는 통과**다.
    """

    from src.domain.services.cron_schedule import cron_matches

    moment = datetime(2026, 9, 1, 0, 0)
    for _ in range(366 * 24 * 60):
        if cron_matches(_TARGET.cron_expr, moment):
            return moment
        moment += timedelta(minutes=1)
    raise AssertionError(f"{_TARGET.cron_expr} 는 1년 동안 한 번도 안 걸린다")


@pytest.fixture
def runtime(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant_id, '["deepseek-chat"]', '["state_query"]'),
    )
    pg_admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,%s,'known-v1',"
        "'known_good',100,%s,'deepseek-chat')",
        (tenant_id, _TARGET.capability, Jsonb(_bundle())),
    )
    return tenant_id, store_id


def _provision(tenant_id: str, app_conn_factory: Any, admin_conn_factory: Any) -> dict[str, object]:
    return AutomationProvisioner(
        tenant_ids=lambda: [tenant_id],
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        scope_for=GucTenantScope,
        credential_version="provisioned-v1",
        catalog=JsonIndustryDefaults(),
        standards_writer=PostgresStandardsWriter(admin_conn_factory),
    ).provision_once()


def _scheduler(tenant_id: str, app_conn_factory: Any, moment: datetime) -> AutomationScheduler:
    """production 스케줄러 — 조립만 여기서 하고 로직은 손대지 않는다."""

    worker = AutomationEventWorker(
        resolve_principal=PostgresPlatformServicePrincipalResolver(app_conn_factory),
        gateway=PostgresAgentRunFactory(
            app_conn_factory,
            policy_provider=PostgresPolicyProvider(app_conn_factory, registry=StaticToolRegistry()),
        ),
        salt_version=_SALT,
        max_event_age=timedelta(minutes=5),
    )

    def _schedules(tenant: str, scope: Any) -> tuple[ScheduledAutomation, ...]:
        with app_conn_factory() as conn:
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, cron_expr, store_id FROM automation_registry "
                    "WHERE tenant_id=%s AND trigger_kind='schedule' AND enabled "
                    "ORDER BY created_at",
                    (tenant,),
                )
                rows = cur.fetchall()
        return tuple(
            ScheduledAutomation(
                automation_id=str(row[0]),
                cron_expr=str(row[1] or ""),
                store_id=str(row[2]) if row[2] is not None else None,
            )
            for row in rows
        )

    return AutomationScheduler(
        tenant_ids=lambda: [tenant_id],
        scope_for=GucTenantScope,
        schedules_for=_schedules,
        handle=worker.handle,
        now=lambda: moment,
    )


def test_a_fresh_tenant_reaches_a_claimable_run_with_production_objects_only(
    runtime, pg_admin, app_conn_factory, admin_conn_factory
):
    tenant_id, store_id = runtime

    provisioned = _provision(tenant_id, app_conn_factory, admin_conn_factory)
    assert provisioned["automations"] == len(DEFAULT_AUTOMATIONS)

    report = _scheduler(tenant_id, app_conn_factory, _due_moment()).run_once()
    assert report["errors"] == [], report
    assert report["fired"] == 1, (
        f"{_TARGET.capability} 하나만 걸려야 한다 — {report} "
        "(둘 이상이면 표의 cron 이 같은 분에 겹친다)"
    )

    rows = pg_admin.execute(
        # ⚠️ `graph_runs` 에 `actor_role` 컬럼은 없다 — 주체는 `runtime_identity` 안에 있다.
        "SELECT run_id::text AS run_id, status, capability, store_id::text AS store_id, "
        "runtime_identity FROM graph_runs WHERE tenant_id=%s",
        (tenant_id,),
    ).fetchall()
    assert len(rows) == 1, "자율 run 이 정확히 하나 서야 한다"
    run = dict(rows[0])
    assert run["capability"] == _TARGET.capability
    assert run["store_id"] == store_id
    # 🔒 **요청자가 사람이 아니어야 한다.** 점주면 그 run 의 승인 요청이 검토함에서
    #    제외된다(직무분리) — 증상은 *"승인할 것이 없다"* 하나뿐이다.
    assert run["runtime_identity"]["actor_role"] == "platform_service_account"
    assert run["runtime_identity"]["auth_type"] == "platform_service_account"

    # 🔒 **소비자로 되읽는다.** 행이 있는데 claim 조건에 걸려 영원히 안 나오는 상태가
    #    실재한다(`product_preparation` 링크 가드) — 그것과 구별한다.
    claimed = PostgresRunQueue(app_conn_factory).claim_due(
        "walkthrough-worker", GucTenantScope(tenant_id), limit=10
    )
    assert [item.run_id for item in claimed] == [run["run_id"]], (
        "run 은 생겼는데 /tick 이 집지 못한다 — 큐 조건을 확인하라"
    )


def test_the_same_minute_twice_does_not_duplicate_the_run(
    runtime, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 Cloud Scheduler 는 재시도한다. `event_id` 가 분에 결속돼 있어야 run 이 하나다.

    ⚠️ 복제되면 **승인 요청이 두 배**가 되고, 점주는 같은 일을 두 번 승인하게 된다.
    """

    tenant_id, _store_id = runtime
    _provision(tenant_id, app_conn_factory, admin_conn_factory)
    moment = _due_moment()

    first = _scheduler(tenant_id, app_conn_factory, moment).run_once()
    second = _scheduler(tenant_id, app_conn_factory, moment).run_once()

    assert first["fired"] == 1
    assert second["fired"] == 1, "재시도는 성공해야 한다 — 실패로 세면 Job 이 빨개진다"
    total = pg_admin.execute(
        "SELECT count(*) AS total FROM graph_runs WHERE tenant_id=%s", (tenant_id,)
    ).fetchone()
    assert total["total"] == 1, "같은 분의 재시도가 run 을 복제했다"


def test_nothing_fires_before_the_store_is_active(
    runtime, pg_admin, app_conn_factory, admin_conn_factory
):
    """⚠️ 양성 대조 — 등록 중인 매장이면 사슬의 **첫 칸부터** 비어야 한다.

    이것이 없으면 위 두 테스트가 *"항상 발화한다"* 와 구별되지 않는다.
    """

    tenant_id, _store_id = runtime
    pg_admin.execute(
        "UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE tenant_id=%s", (tenant_id,)
    )

    _provision(tenant_id, app_conn_factory, admin_conn_factory)
    report = _scheduler(tenant_id, app_conn_factory, _due_moment()).run_once()

    assert report["fired"] == 0
    assert report["errors"] == []
    total = pg_admin.execute(
        "SELECT count(*) AS total FROM graph_runs WHERE tenant_id=%s", (tenant_id,)
    ).fetchone()
    assert total["total"] == 0


def test_a_registered_automation_that_is_switched_off_stops_firing(
    runtime, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 점주의 끄기가 **실제로** 발화를 멈추는가 — 등록부의 `enabled` 가 사슬을 끊는다."""

    tenant_id, store_id = runtime
    _provision(tenant_id, app_conn_factory, admin_conn_factory)
    pg_admin.execute(
        "UPDATE automation_registry SET enabled=false WHERE tenant_id=%s AND id=%s",
        (tenant_id, default_automation_id(tenant_id, store_id, _TARGET.capability)),
    )

    report = _scheduler(tenant_id, app_conn_factory, _due_moment()).run_once()

    assert report["fired"] == 0
    total = pg_admin.execute(
        "SELECT count(*) AS total FROM graph_runs WHERE tenant_id=%s", (tenant_id,)
    ).fetchone()
    assert total["total"] == 0
