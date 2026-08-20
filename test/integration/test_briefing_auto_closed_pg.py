"""자동 종결 카운트 — 실 Postgres (PLAN_53 Phase 2).

## 이 테스트가 지키는 것 두 가지

1. **SQL 이 도메인 `is_auto_closed` 와 같은 것을 센다.** 정의의 정본은 도메인이고 SQL 은
   그것을 옮긴 것이다. 둘이 갈라지면 화면 숫자가 도메인 테스트를 통과한 채로 틀린다.
2. 🔒 **200건에서 잘리지 않는다.** 브리핑의 케이스 목록은
   `ORDER BY updated_at DESC LIMIT 200` 이라 그 위에서 세면 사건이 많아지는 순간
   **조용히 잘린다.** 잘린 집계는 그냥 작은 숫자여서 실패로 보이지 않는다 —
   그래서 여기서 **250건을 심어** 전용 `COUNT(*)` 를 쓰는지 실증한다.
   (`test_only_the_dedicated_count_survives_past_the_list_limit`)

⚠️ 시딩은 admin 커넥션(RLS 우회)으로 하고 세는 것은 app scope 로 한다 — 그래야
   테넌트 격리가 실제로 걸리는지 본다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from src.domain.entities.manager_case import kst_day_bounds
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.integration

#: KST 2026-08-20 12:00 = UTC 03:00. 🔒 UTC 로 자르면 이 시각은 어제로 떨어진다 —
#: 그 함정을 실제로 밟도록 오전(KST) 시각을 고른다.
NOW = datetime(2026, 8, 20, 3, 0, tzinfo=UTC)

_FRESHNESS = (
    '{"observed_at":"2026-08-20T03:00:00+00:00",'
    '"source_watermark":"w:1","stale_after":"2026-08-20T04:00:00+00:00"}'
)


def _insert(
    pg_admin: Any,
    tenant_id: str,
    store_id: str | None,
    *,
    lifecycle: str = "resolved",
    resolved_at: datetime | None = NOW,
    approval_refs: list[str] | None = None,
    user_attention: str = "none",
    next_user_action: str | None = None,
) -> str:
    """`manager_cases` 행 1개를 직접 심는다.

    도메인 팩토리를 쓰지 않는 이유: 이 테스트는 **COUNT 쿼리**를 검증하고 250행을 심어야
    한다. 도메인 불변식은 `test_auto_closed_predicate.py` 가 따로 지킨다.
    """
    case_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO manager_cases("
        " case_id,tenant_id,store_id,kind,feature_id,primary_capability_id,"
        " source_type,source_ref,source_fingerprint,goal_ref,title,severity,"
        " user_attention,next_user_action,owner_kind,owner_ref,confidence,"
        " confidence_basis,freshness,delivery_evidence_level,data_source_mode,"
        " effect_capability,approval_refs,lifecycle,version,opened_at,updated_at,resolved_at"
        ") VALUES (%s,%s,%s,'task','F06','mon03','grant_event',%s,%s,'goal:g','제목','normal',"
        " %s,%s::jsonb,'agent','agent:manager',0.9,'basis',%s::jsonb,'LOCAL_INTEGRATED','LIVE',"
        " 'INTERNAL_WRITE',%s,%s,1,%s,%s,%s)",
        (
            case_id,
            tenant_id,
            store_id,
            f"src:{case_id}",
            uuid4().hex + uuid4().hex,  # 64자 fingerprint — 유니크 제약 회피
            user_attention,
            next_user_action,
            _FRESHNESS,
            approval_refs or [],
            lifecycle,
            NOW - timedelta(hours=2),
            NOW,
            resolved_at,
        ),
    )
    return case_id


def _count(app_conn_factory: Any, tenant_id: str, store_ids: tuple[str, ...]) -> int:
    start, end = kst_day_bounds(NOW)
    return PostgresManagerCaseRepository(app_conn_factory).count_auto_closed(
        GucTenantScope(tenant_id),
        store_ids=store_ids,
        include_tenant_wide=False,
        resolved_from=start,
        resolved_until=end,
    )


def test_counts_only_cases_nobody_was_asked_about(seed_tenants, app_conn_factory, pg_admin) -> None:
    """도메인 판별식의 4개 조건이 SQL 에서도 그대로 걸린다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    _insert(pg_admin, tenant, store)  # ✅ 자동 종결
    _insert(pg_admin, tenant, store)  # ✅ 자동 종결
    _insert(pg_admin, tenant, store, approval_refs=["approval:1"])  # ❌ 승인을 물었다
    _insert(pg_admin, tenant, store, user_attention="decision")  # ❌ 주목을 요구했다
    _insert(pg_admin, tenant, store, next_user_action='{"kind":"REVIEW"}')  # ❌ 행동을 요구했다
    _insert(pg_admin, tenant, store, lifecycle="cancelled", resolved_at=None)  # ❌ 취소(결정)
    _insert(pg_admin, tenant, store, lifecycle="monitoring", resolved_at=None)  # ❌ 미종결

    assert _count(app_conn_factory, tenant, (store,)) == 2


def test_yesterdays_auto_close_does_not_leak_into_today(
    seed_tenants, app_conn_factory, pg_admin
) -> None:
    """🔒 기간이 실제로 걸리는지 — 어제 것이 오늘 숫자에 들어오면 안 된다.

    KST 기준이 중요하다. `NOW` 는 UTC 03:00 이라 **UTC 로 자르면 오늘 것 일부가 어제로**
    떨어진다. 아래 세 시각이 그 경계를 삼면에서 민다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    start, end = kst_day_bounds(NOW)

    _insert(pg_admin, tenant, store, resolved_at=start - timedelta(seconds=1))  # ❌ 어제 마지막
    _insert(pg_admin, tenant, store, resolved_at=start)  # ✅ 오늘 첫 순간(포함)
    _insert(pg_admin, tenant, store, resolved_at=end - timedelta(seconds=1))  # ✅ 오늘 마지막
    _insert(pg_admin, tenant, store, resolved_at=end)  # ❌ 내일 첫 순간(반열린이라 제외)

    assert _count(app_conn_factory, tenant, (store,)) == 2


def test_another_tenants_auto_close_is_invisible(seed_tenants, app_conn_factory, pg_admin) -> None:
    """테넌트 격리 — 남의 자동 종결이 내 숫자에 섞이지 않는다."""
    tenant_a, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    tenant_b, store_b = seed_tenants["tenant_b"], seed_tenants["store_b"]

    _insert(pg_admin, tenant_a, store_a)
    for _ in range(5):
        _insert(pg_admin, tenant_b, store_b)

    assert _count(app_conn_factory, tenant_a, (store_a,)) == 1


def test_a_store_outside_the_scope_is_not_counted(seed_tenants, app_conn_factory, pg_admin) -> None:
    """같은 테넌트라도 브리핑 `store_scope` 밖 매장은 세지 않는다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    other_store = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')", (other_store, tenant)
    )

    _insert(pg_admin, tenant, store)
    _insert(pg_admin, tenant, other_store)

    assert _count(app_conn_factory, tenant, (store,)) == 1


def test_only_the_dedicated_count_survives_past_the_list_limit(
    seed_tenants, app_conn_factory, pg_admin
) -> None:
    """🔒 250건을 심고 **250** 이 나와야 한다.

    브리핑의 케이스 목록은 `LIMIT 200` 이다. 만약 이 카운트가 그 목록 위에서 계산되면
    여기서 **200** 이 나온다 — 그리고 그 200 은 *예외를 던지지 않는다.* 잘린 집계는
    그냥 작은 숫자이고, 그래서 이 단언이 없으면 절단은 영원히 발견되지 않는다.

    ⚠️ 이 테스트가 200 으로 실패하면 카운트가 리스트 경로로 되돌아간 것이다 —
    `count_auto_closed` 가 `list_accessible` 를 쓰고 있지 않은지 먼저 본다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    for _ in range(250):
        _insert(pg_admin, tenant, store)

    assert _count(app_conn_factory, tenant, (store,)) == 250


def test_the_neighbouring_normal_summary_count_is_still_truncated(
    seed_tenants, app_conn_factory, pg_admin
) -> None:
    """🔴 **알려진 결함을 센서로 등재한다** — 고치지 않고 *등재만* 한다 (PLAN_53 §13).

    `normal_summary.normal_manager_cases_by_feature` 는 위 `auto_closed_count` 와 달리
    아직 **`LIMIT 200` 리스트 위에서** 계산된다. 그래서 사건이 200건을 넘으면 그 숫자는
    조용히 잘린다 — 화면에는 그냥 작은 숫자로 보이고 아무도 실패하지 않는다.

    ## 왜 여기서 고치지 않았나

    그 필드가 **총계인지 최근분인지**를 먼저 정해야 하고, 그건 별도 제품 결정이다
    (`auto_closed_count` 는 "오늘 하루" 로 확정받았지만 이쪽은 받은 적이 없다).
    범위를 넓히면 둘 다 미완으로 끝난다.

    ## 이 테스트가 하는 일

    현재 동작을 **못박는다.** 누군가 이것을 고치면 이 테스트가 빨개지고, 그때
    `PLAN_53 §13` 과 이 docstring 을 함께 갱신하게 된다. 🔒 주의를 문서에만 적으면
    다음 사람은 그 문서를 읽지 않는다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    for _ in range(250):
        _insert(pg_admin, tenant, store)

    repo = PostgresManagerCaseRepository(app_conn_factory)
    rows = repo.list_accessible(
        GucTenantScope(tenant),
        store_ids=(store,),
        include_tenant_wide=False,
        limit=200,
    )
    assert len(rows) == 200, (
        f"250건을 심었는데 {len(rows)}건이 돌아왔다. 리스트 상한이 바뀐 것 같다 — "
        "`normal_manager_cases_by_feature` 의 절단 성질이 달라졌으므로 "
        "`PLAN_53 §13` 과 이 테스트를 함께 갱신하라."
    )

    # 🔒 상한을 올려 우회할 수도 없다 — 200 이 하드 리밋이다.
    with pytest.raises(ValueError):
        repo.list_accessible(
            GucTenantScope(tenant),
            store_ids=(store,),
            include_tenant_wide=False,
            limit=201,
        )
