"""본사 선언이 대상 매장에 **내려간다** (PLAN_61 Phase 7.1/7.5).

## 🔴 배포는 "복사"가 아니다

매장은 브랜드 선언을 **상속**한다(Phase 1 `resolve_work_plan`). 그러니 배포가 하는 일은
행을 매장마다 복사하는 것이 아니라 셋이다:

    ① 버전을 올린다        append-only — 고치는 것이 아니라 **새 버전**을 넣는다
    ② 발효를 예약한다      `effective_from` 이 미래면 아직 적용되지 않는다
    ③ 대상과 도달을 남긴다  분쟁 시 *"언제 누구에게 닿았나"* 를 답할 행

## ⚠️ 대상 목록은 **상속을 거르지 않는다** — 수신인 명부다

계획서가 이 의미를 못박지 않아 두 읽기가 가능했다.

  (a) 대상만 새 버전을 받는다(상속을 거른다)
  (b) 대상은 **수신인 명부 + 도달 증거**이고 상속은 그대로다

🔒 **(b) 로 정했다.** 근거 셋 — ① 계획서가 *"`P4` 도달 확인은 **인앱 알림함**으로 한다"*
라고 적었다(§2.2 P5 행): 도달은 통지이지 인가가 아니다. ② `reached_at` 주석이
*"분쟁 시 증거"* 다. ③ (a) 는 `resolve_work_plan` 과 Phase 1 의 RLS 술어를 함께 고쳐야
하는데, 계획서 Key Decision 이 *"가장 좁게 만들고 센서를 두껍게"* 를 못박았다.

⚠️ 이것은 **결정이지 누락이 아니다.** 아래 `test_a_store_outside_the_target_list_still_inherits`
가 그 선택을 고정한다 — 뒤집으려면 그 테스트를 먼저 고쳐야 한다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan, WorkScope

pytestmark = [pytest.mark.integration]


def _sessions(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.operation_session_versions import PostgresInFlightSessions

    return PostgresInFlightSessions(conn_factory)


_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_KIND = "open"


def _item(item_id: str = "brand_open") -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label=f"{item_id} 확인",
        required_role="staff",
        due_offset_minutes=30,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.CHECK,), minimum_count=1),
        privacy_class="internal",
    )


def _brand_plan(
    tenant: str, *, version: int = 1, effective_from: datetime | None = None
) -> WorkPlan:
    """🔒 `store_id=None` 이 곧 브랜드 층위다 — 손으로 정하는 값이 아니다."""
    return WorkPlan(
        template_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{tenant}:brand:{_KIND}")),
        tenant_id=tenant,
        store_id=None,
        operation_kind=_KIND,
        version=version,
        effective_from=effective_from or (_NOW - timedelta(days=30)),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=(_item(),),
        created_by="hq-1",
    )


def _writer(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    return PostgresStandardsWriter(conn_factory)


def _distributions(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresDeclarationDistributions,
    )

    return PostgresDeclarationDistributions(conn_factory)


def _repo(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.work_plan_repository import (
        PostgresWorkPlanRepository,
    )

    return PostgresWorkPlanRepository(conn_factory)


def _distribute(
    conn_factory: Any,
    *,
    plan: WorkPlan,
    targets: list[str],
    effective_from: datetime,
    actor_role: str = "tenant",
    in_flight_policy: str = "keep",
) -> Any:
    from src.application.use_cases.distribute_declaration import distribute_declaration

    return distribute_declaration(
        actor=_Actor(actor_role, "hq-1"),
        plan=plan,
        target_store_ids=targets,
        effective_from=effective_from,
        in_flight_policy=in_flight_policy,
        writer=_writer(conn_factory),
        repo=_repo(conn_factory),
        distributions=_distributions(conn_factory),
        sessions=_sessions(conn_factory),
        at=_NOW,
    )


class _Actor:
    def __init__(self, role: str, actor_id: str) -> None:
        self.role = role
        self.actor_id = actor_id


@pytest.fixture
def _seeded(pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]) -> dict[str, str]:
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _writer(admin_conn_factory).plant(_brand_plan(tenant))
    return {"tenant": tenant, "store": store}


# ── 7.1 버전 증가 + 대상 선정 + 발효 예약이 한 벌로 돈다 ───────────────────────


def test_distribution_bumps_version_and_pins_targets(
    _seeded: dict[str, str], admin_conn_factory: Any
) -> None:
    """🔒 append-only — 기존 행을 고치지 않고 **새 버전**을 넣는다."""
    tenant = _seeded["tenant"]
    plan = _brand_plan(tenant)

    result = _distribute(
        admin_conn_factory,
        plan=plan,
        targets=[_seeded["store"]],
        effective_from=_NOW,
    )

    assert result.new_version == plan.version + 1
    assert result.targets == (_seeded["store"],)
    stored = _repo(admin_conn_factory).find(
        tenant_id=tenant, store_id=None, operation_kind=_KIND, at=_NOW
    )
    assert stored is not None and stored.version == plan.version + 1
    # 🔒 옛 버전이 사라지지 않았다 — 진행 중 run 이 그것을 핀으로 들고 있다.
    old = _repo(admin_conn_factory).find_pinned(
        tenant_id=tenant, declaration_ref=f"template:{plan.template_id}@{plan.version}"
    )
    assert old is not None and old.version == plan.version


def test_effective_from_in_the_future_does_not_apply_yet(
    _seeded: dict[str, str], admin_conn_factory: Any
) -> None:
    """🔴 예약은 **예약**이다. 지금 조회하면 아직 옛 버전이어야 한다.

    이것이 없으면 *"내일부터"* 로 내린 표준이 오늘 밤 마감을 바꾼다.
    """
    tenant = _seeded["tenant"]

    _distribute(
        admin_conn_factory,
        plan=_brand_plan(tenant),
        targets=[_seeded["store"]],
        effective_from=_NOW + timedelta(days=7),
    )

    now_view = _repo(admin_conn_factory).find(
        tenant_id=tenant, store_id=None, operation_kind=_KIND, at=_NOW
    )
    later = _repo(admin_conn_factory).find(
        tenant_id=tenant, store_id=None, operation_kind=_KIND, at=_NOW + timedelta(days=8)
    )

    assert now_view is not None and now_view.version == 1
    assert later is not None and later.version == 2


def test_a_store_outside_the_target_list_still_inherits(
    _seeded: dict[str, str], admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """⚠️ **선택을 고정한다** — 대상 목록은 수신인 명부이지 상속 필터가 아니다.

    뒤집으려면 이 테스트를 먼저 고쳐야 한다. 그것이 이 파일 머리말의 요점이다.
    """
    from src.application.use_cases.resolve_work_plan import resolve_work_plan

    tenant = _seeded["tenant"]
    other_store = str(uuid.uuid4())
    with admin_conn_factory() as conn:
        conn.execute(
            "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A2')",
            (other_store, tenant),
        )

    _distribute(
        admin_conn_factory,
        plan=_brand_plan(tenant),
        targets=[_seeded["store"]],  # 🔴 `other_store` 는 대상이 아니다
        effective_from=_NOW,
    )

    resolved = resolve_work_plan(
        repo=_repo(admin_conn_factory),
        tenant_id=tenant,
        store_id=other_store,
        operation_kind=_KIND,
        at=_NOW,
    )
    assert resolved is not None
    assert resolved.layer is WorkScope.BRAND
    assert resolved.plan.version == 2


def test_distributing_twice_converges(_seeded: dict[str, str], admin_conn_factory: Any) -> None:
    """🔒 같은 배포를 두 번 눌러도 버전이 둘 늘지 않는다 — 결정론적 id 가 수렴시킨다."""
    tenant = _seeded["tenant"]
    plan = _brand_plan(tenant)

    first = _distribute(
        admin_conn_factory, plan=plan, targets=[_seeded["store"]], effective_from=_NOW
    )
    second = _distribute(
        admin_conn_factory, plan=plan, targets=[_seeded["store"]], effective_from=_NOW
    )

    assert first.distribution_id == second.distribution_id
    with admin_conn_factory() as conn:
        rows = conn.execute(
            "SELECT count(*) FROM declaration_distributions WHERE tenant_id = %s", (tenant,)
        ).fetchone()
    assert rows is not None and rows[0] == 1


# ── 7.5 도달 확인이 남는다 ─────────────────────────────────────────────────


def test_distribution_records_reach_per_store(
    _seeded: dict[str, str], admin_conn_factory: Any
) -> None:
    """🔴 분쟁 시 *"언제 누구에게 닿았나"* 를 답할 행이 생긴다.

    🔒 처음에는 `reached_at IS NULL` 이다 — *"보냈다"* 와 *"닿았다"* 는 다른 사실이고,
    둘을 같은 순간에 적으면 도달 확인이라는 개념이 사라진다.
    """
    tenant, store = _seeded["tenant"], _seeded["store"]

    result = _distribute(
        admin_conn_factory, plan=_brand_plan(tenant), targets=[store], effective_from=_NOW
    )
    with admin_conn_factory() as conn:
        before = conn.execute(
            "SELECT store_id::text, reached_at FROM declaration_distribution_targets "
            "WHERE tenant_id = %s AND distribution_id = %s",
            (tenant, result.distribution_id),
        ).fetchall()

    assert [(row[0], row[1]) for row in before] == [(store, None)]

    _distributions(admin_conn_factory).mark_reached(
        tenant_id=tenant, distribution_id=result.distribution_id, store_id=store, at=_NOW
    )
    with admin_conn_factory() as conn:
        after = conn.execute(
            "SELECT reached_at FROM declaration_distribution_targets "
            "WHERE tenant_id = %s AND distribution_id = %s",
            (tenant, result.distribution_id),
        ).fetchone()

    assert after is not None and after[0] is not None


def test_redistributing_the_same_version_with_a_new_date_is_refused(
    _seeded: dict[str, str], admin_conn_factory: Any
) -> None:
    """🔴 **원장이 일어나지 않은 날짜를 말하게 두지 않는다.**

    선언은 append-only 라 `plant` 가 같은 버전에 `ON CONFLICT DO NOTHING` 한다. 그래서
    같은 계획을 다른 `effective_from` 으로 다시 내리면 **선언은 안 바뀌는데** 배포 원장에는
    새 날짜가 적힌 행이 하나 더 생긴다 — `0105` 주석이 *"여기 값은 그 사본이다"* 라고
    적어 둔 바로 그 관계가 깨진다.

    ⚠️ 그 어긋남은 **조용하다**: 두 호출 다 성공하고, 화면은 새 날짜를 보여 주는데
    실제 발효는 옛 날짜다. 분쟁에서 원장을 펴 보는 순간에야 드러난다.

    🔒 여기서 하는 일은 **거절**이지 재예약이 아니다. 예약을 옮기는 것이 제품 기능이어야
    하는지는 범위 밖이고, 지어내면 그것이 곧 정책이 된다.
    """
    from src.domain.errors import InvalidValue

    tenant = _seeded["tenant"]
    plan = _brand_plan(tenant)

    _distribute(admin_conn_factory, plan=plan, targets=[_seeded["store"]], effective_from=_NOW)

    with pytest.raises(InvalidValue, match="이미"):
        _distribute(
            admin_conn_factory,
            plan=plan,
            targets=[_seeded["store"]],
            effective_from=_NOW + timedelta(days=3),
        )

    with admin_conn_factory() as conn:
        rows = conn.execute(
            "SELECT count(*) FROM declaration_distributions WHERE tenant_id = %s", (tenant,)
        ).fetchone()
    assert rows is not None and rows[0] == 1, "거절했는데 원장에 행이 남았다"
