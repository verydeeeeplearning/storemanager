"""쓰면서 기준이 자란다 — 관측이 `OBSERVED` 근거가 된다 (PLAN_61 Phase 6.3).

🔴 **이것이 M1 의 두 번째 원천이다.** 6.9 가 심은 `DEFAULT` 는 *우리가* 깐 것이고, 여기서
자라는 `OBSERVED` 는 *이 매장이* 실제로 한 것이다. 둘 다 M1 이지만 말이 다르다 —
*"임시 기준"* 과 *"평소와 다른데 맞나요"*.

## 🔒 무엇을 재는가 — **시각이지 값이 아니다** (2026-08-31 실측)

`operation_item_evidence` 에는 값 컬럼이 없다. 제품이 실제로 쌓는 항목별 수치 계열은
`operation_session_items.submitted_at` × `operation_sessions.due_at` 에서 나오는
**기한 대비 분** 하나뿐이다. 온도 같은 값 계열의 공백은
`test/harness/test_numeric_readings_have_nowhere_to_land.py` 가 등재한다.

## 🔴 표가 **append-only 다** (`0101` 의 `REVOKE UPDATE, DELETE`)

그래서 *"분포는 갱신된다"* 를 `UPDATE` 로 할 수 없다. 갱신은 **새 행**이고, 그러면
*"무한히 쌓이면 어느 것이 지금 값인지 모른다"* 가 진짜 위험이 된다. 답은 둘이다 —
같은 값이면 **안 쓰고**(수렴), 읽는 쪽은 **가장 새것**만 인정한다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytestmark = [pytest.mark.integration]

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_WINDOW = 30
_ITEM = "close_clean"
_ACTOR = "staff-1"


def _writer(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    return PostgresStandardsWriter(conn_factory)


def _series(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.observation_series import PostgresObservationSeries

    return PostgresObservationSeries(conn_factory)


def _derive(conn_factory: Any, tenant: str, store: str) -> tuple[str, ...]:
    from src.application.use_cases.derive_observed_grounding import derive_with_report

    return derive_with_report(
        tenant_id=tenant,
        store_id=store,
        series=_series(conn_factory),
        writer=_writer(conn_factory),
        window_days=_WINDOW,
        now=_NOW,
    ).groundings_written


def _bootstrap(conn_factory: Any, tenant: str, store: str) -> None:
    """선언이 먼저 있어야 한다 — 근거는 항목에 **FK 로** 붙는다."""
    from src.application.use_cases.bootstrap_standards import bootstrap_standards
    from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults

    bootstrap_standards(
        tenant_id=tenant,
        store_id=store,
        industry="cafe",
        catalog=JsonIndustryDefaults(),
        writer=_writer(conn_factory),
        at=_NOW - timedelta(days=90),
    )


def _record_sessions(
    conn: Any,
    tenant: str,
    store: str,
    *,
    offsets: list[float],
    first_day: int = 1,
    item_id: str = _ITEM,
) -> None:
    """Seed historical samples under a real scoped grant; keep dependency guards active."""
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    with conn.transaction():
        conn.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active') ON CONFLICT (id) DO NOTHING",
            (
                uuid.uuid5(uuid.NAMESPACE_URL, f"observation-test:{tenant}:{store}"),
                tenant,
                _ACTOR,
                store,
            ),
        )
        GucTenantScope(tenant, actor_id=_ACTOR, actor_role="staff").apply(conn)
        _record_scoped_samples(
            conn, tenant, store, offsets=offsets, first_day=first_day, item_id=item_id
        )


def _record_scoped_samples(
    conn: Any,
    tenant: str,
    store: str,
    *,
    offsets: list[float],
    first_day: int = 1,
    item_id: str = _ITEM,
) -> None:
    """`offsets` 분만큼 기한에서 벗어난 회차를 하루씩 뒤로 심는다.

    ⚠️ 회차 하나에 항목 하나만 넣는다 — 이 테스트가 재는 것은 한 항목의 분포다.
    🔒 `first_day` 를 갈라 두는 이유: `operation_sessions` 에
    `UNIQUE (tenant, store, kind, business_date, version)` 가 있어 날짜가 겹치면
    두 번째 삽입이 죽는다. 그 죽음은 *"창 밖 표본"* 테스트에서 특히 헷갈린다.
    """
    row = conn.execute(
        "SELECT template_id::text AS t, version FROM operation_templates "
        "WHERE tenant_id=%s AND store_id=%s AND operation_kind='close'",
        (tenant, store),
    ).fetchone()
    sha = conn.execute(
        "SELECT content_sha256 FROM operation_templates WHERE tenant_id=%s AND template_id=%s",
        (tenant, row["t"]),
    ).fetchone()["content_sha256"]

    for day, offset in enumerate(offsets):
        due = _NOW - timedelta(days=first_day + day)
        session_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO operation_sessions(tenant_id,store_id,session_id,operation_kind,"
            "business_date,template_id,template_version,template_sha256,template_snapshot,"
            "lifecycle,opened_at,due_at,closed_at,created_at,updated_at) VALUES "
            "(%s,%s,%s,'close',%s,%s,%s,%s,'[]','closed',%s,%s,%s,%s,%s)",
            (
                tenant,
                store,
                session_id,
                due.date(),
                row["t"],
                row["version"],
                sha,
                due - timedelta(hours=2),
                due,
                due,
                due,
                due,
            ),
        )
        conn.execute(
            "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,label,"
            "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
            "minimum_evidence_count,acknowledgment_required,privacy_class,assignee_id,status,"
            "submitted_at) VALUES "
            "(%s,%s,%s,%s,'마감 청소','staff',0,'warning',ARRAY['check'],1,false,'internal',"
            "%s,'done',%s)",
            (tenant, store, session_id, item_id, _ACTOR, due + timedelta(minutes=offset)),
        )


def test_enough_samples_produce_an_observed_grounding(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """표본이 충분하면 `(lo, hi, n, window)` 행이 생긴다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    _record_sessions(pg_admin, tenant, store, offsets=[-10.0, -9.0, -11.0] * 5)

    derived = _derive(admin_conn_factory, tenant, store)

    assert _ITEM in derived
    row = pg_admin.execute(
        "SELECT observed_lo, observed_hi, observed_n, observed_window_days, observed_metric "
        "FROM work_item_groundings WHERE tenant_id=%s AND kind='observed' AND item_id=%s",
        (tenant, _ITEM),
    ).fetchone()
    assert row["observed_n"] == 15
    assert row["observed_window_days"] == _WINDOW
    assert float(row["observed_lo"]) <= -9.0 <= float(row["observed_hi"])
    assert row["observed_metric"] == "minutes_from_due", "무엇을 쟀는지 행이 말하지 않는다"


def test_too_few_samples_do_not(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 3건으로 만든 *"평소"* 는 평소가 아니다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    _record_sessions(pg_admin, tenant, store, offsets=[-10.0, -9.0, -11.0])

    derived = _derive(admin_conn_factory, tenant, store)

    assert derived == ()
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM work_item_groundings WHERE tenant_id=%s AND kind='observed'",
        (tenant,),
    ).fetchone()
    assert count["n"] == 0


def test_samples_outside_the_window_do_not_count(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 창 밖의 회차가 섞이면 *"지난 30일"* 이라는 말이 거짓이 된다.

    🥇 그리고 그 거짓은 **표본 수가 많아 보이게** 만들어 하한 게이트를 통과시킨다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    # 창 안 15건 + 창 **밖**(40~44일 전) 5건 — 밖의 값은 아주 커서 섞이면 범위가 벌어진다.
    _record_sessions(pg_admin, tenant, store, offsets=[-10.0] * 15)
    _record_sessions(pg_admin, tenant, store, offsets=[900.0] * 5, first_day=40)

    _derive(admin_conn_factory, tenant, store)

    row = pg_admin.execute(
        "SELECT observed_n, observed_hi FROM work_item_groundings "
        "WHERE tenant_id=%s AND kind='observed' AND item_id=%s",
        (tenant, _ITEM),
    ).fetchone()
    assert row["observed_n"] == 15, "창 밖 회차가 표본에 섞였다"
    assert float(row["observed_hi"]) < 100.0


def test_recomputing_the_same_range_does_not_append(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 표가 append-only 라 갱신은 새 행이다 — 같은 값이면 **안 쓴다.**

    안 그러면 매일 도는 Job 이 매일 한 줄씩 남기고, 몇 달이면 어느 것이 지금 값인지
    아무도 모른다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    _record_sessions(pg_admin, tenant, store, offsets=[-10.0, -9.0, -11.0] * 5)

    first = _derive(admin_conn_factory, tenant, store)
    second = _derive(admin_conn_factory, tenant, store)

    assert first and second == (), "같은 분포인데 또 썼다"
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM work_item_groundings WHERE tenant_id=%s AND kind='observed'",
        (tenant,),
    ).fetchone()
    assert count["n"] == 1


def test_a_changed_range_is_a_new_row_and_the_old_one_stays(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 분포가 **정말** 바뀌면 새 행을 쓰고 **옛 행은 남는다.**

    지우면 *"언제부터 이 매장이 늦어졌나"* 를 되짚을 수 없다 — 그리고 DB 가 지우게 해
    주지도 않는다(`REVOKE DELETE`).

    ⚠️ 분포를 바꾸려고 지난 회차를 `UPDATE` 하지 않는다. `done` 은 종결 상태라
    `validate_operation_session_item_update` 트리거가 거부한다 — 옳은 가드다. 실제로
    분포가 바뀌는 방식대로 **새 회차를 더한다.**
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    _record_sessions(pg_admin, tenant, store, offsets=[-10.0] * 15)
    _derive(admin_conn_factory, tenant, store)

    # 창 안쪽 뒷부분에 늦어진 회차가 쌓인다 — 이상치 하나가 아니라 **분포째** 이동이다.
    _record_sessions(pg_admin, tenant, store, offsets=[50.0] * 14, first_day=16)
    again = _derive(admin_conn_factory, tenant, store)

    assert _ITEM in again
    rows = pg_admin.execute(
        "SELECT observed_hi FROM work_item_groundings WHERE tenant_id=%s AND kind='observed'"
        " ORDER BY created_at",
        (tenant,),
    ).fetchall()
    assert len(rows) == 2, "갱신이 옛 행을 지웠거나 새 행을 안 썼다"
    assert float(rows[0]["observed_hi"]) < float(rows[1]["observed_hi"])


def test_one_store_cannot_observe_another(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 매장 A 의 회차가 매장 B 의 *"평소"* 가 되면 안 된다.

    ⚠️ 이 어댑터는 service-role 이라 **RLS 가 지켜 주지 않는다** — 질의가 직접 걸러야 한다.
    """
    tenant_a, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    tenant_b, store_b = seed_tenants["tenant_b"], seed_tenants["store_b"]
    _bootstrap(admin_conn_factory, tenant_a, store_a)
    _bootstrap(admin_conn_factory, tenant_b, store_b)
    _record_sessions(pg_admin, tenant_a, store_a, offsets=[-10.0] * 15)

    derived_b = _derive(admin_conn_factory, tenant_b, store_b)

    assert derived_b == ()
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM work_item_groundings WHERE tenant_id=%s", (tenant_b,)
    ).fetchone()
    assert count["n"] == 8, "B 에는 기본값 8건만 있어야 한다"


# ── 정기 Job 이 실제로 이 경로를 도는가 ─────────────────────────────────────


def _worker(conn_factory: Any, tenant: str) -> Any:
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.standard_observations import StandardObservationWorker

    return StandardObservationWorker(
        tenant_ids=lambda: [tenant],
        app_factory=conn_factory,
        series=_series(conn_factory),
        writer=_writer(conn_factory),
        scope_for=GucTenantScope,
        window_days=_WINDOW,
        now=lambda: _NOW,
    )


def test_the_periodic_job_actually_walks_this_path(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 **조립만 되고 안 도는 것**이 이 레포의 반복 실수다([[wiring-exists-vs-wiring-runs]]).

    use case 를 직접 부르는 위 테스트들은 *"계산이 맞는가"* 만 답한다. 여기서는 15분마다
    도는 Job 이 쓰는 그 워커를 통째로 돌려 **활성 매장 열거 → 파생 → 기록**이 이어지는지
    본다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    # 🔒 기본값이 이미 `STORE_ACTIVE` 지만(`0074`) 전제를 명시한다 — 기본값이 바뀌는 날
    #    이 테스트가 조용히 다른 것을 재게 된다.
    pg_admin.execute("UPDATE stores SET onboarding_state='STORE_ACTIVE' WHERE id=%s", (store,))
    _bootstrap(admin_conn_factory, tenant, store)
    _record_sessions(pg_admin, tenant, store, offsets=[-10.0, -9.0, -11.0] * 5)

    report = _worker(admin_conn_factory, tenant).run_once()

    assert report["stores"] == 1, "활성 매장을 못 셌다"
    assert report["groundings_written"] == 1
    # 🥇 나머지 7항목은 표본이 없다 — *"기준이 다 자랐다"* 와 구별되게 따로 센다.
    assert report["items_with_samples"] == 1
    assert report["errors"] == []


def test_a_store_still_in_onboarding_is_not_observed(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 등록 중인 매장의 몇 건으로 *"평소"* 를 만들지 않는다 — 그 매장은 아직 영업 전이다.

    ⚠️ 상태를 **명시적으로** 내린다. `stores.onboarding_state` 의 컬럼 기본값이
    `STORE_ACTIVE` 라(`0074`), 시드가 만든 매장은 이미 활성이다 — 그 사실을 모르면
    이 테스트가 *"열거가 아무것도 안 센다"* 로도 통과한다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    pg_admin.execute("UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE id=%s", (store,))
    _record_sessions(pg_admin, tenant, store, offsets=[-10.0] * 15)

    report = _worker(admin_conn_factory, tenant).run_once()

    assert report["stores"] == 0
    assert report["groundings_written"] == 0
