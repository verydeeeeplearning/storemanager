"""배포가 **진행 중 세션**을 어떻게 다루는가 (PLAN_61 Phase 7.2).

## 🥇 둘 다 옳은 답이 있는 상황이다

위생 점검은 유지가 맞고(오늘 아침 점검을 새 표준으로 갈아끼우면 사람이 이미 한 일이
어긋난다) 법령 변경은 전환이 맞다(옛 기준으로 오늘을 마감하면 그것이 곧 위반이다).
그래서 **코드가 정하지 않고 배포가 정한다**.

## 🔴 그런데 "전환" 은 고쳐 쓰기가 될 수 없다 — 스키마가 막는다

`0062` 의 트리거가 `template_version`·`template_sha256`·`template_snapshot` 을 **동결**한다:

    operation session identity is frozen and updates require CAS   (ERRCODE 42501)

그것이 옳다. 세션이 든 판이 실행 도중 바뀌면 사람이 보고 시작한 것과 **다른 것이
집행되고**, 화면에는 아무 차이도 안 보인다.

🔒 그래서 `switch` 는 **취소**다. 옛 세션은 무효가 되고 다음 편성이 새 판으로 연다.
취소는 삭제가 아니라 상태 전이라(`open → cancelled` 는 `0062` 가 허용하는 전이다) 모은
증빙도 그대로 남는다.

⚠️ 아래 `test_switch_cannot_rewrite_a_frozen_session` 이 그 제약을 **직접** 재현한다 —
없으면 "왜 취소인가" 가 산문으로만 남고, 다음 사람이 고쳐 쓰기로 되돌린다.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan

pytestmark = [pytest.mark.integration]


def _repo(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

    return PostgresWorkPlanRepository(conn_factory)


_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_KIND = "open"


class _Actor:
    def __init__(self, role: str = "tenant", actor_id: str = "hq-1") -> None:
        self.role = role
        self.actor_id = actor_id


def _plan(tenant: str, *, version: int = 1, template_id: str | None = None) -> WorkPlan:
    return WorkPlan(
        template_id=template_id or str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{tenant}:brand:{_KIND}")),
        tenant_id=tenant,
        store_id=None,
        operation_kind=_KIND,
        version=version,
        effective_from=_NOW - timedelta(days=30),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=(
            OperationItemDefinition(
                item_id="brand_open",
                label="브랜드 표준 확인",
                required_role="staff",
                due_offset_minutes=30,
                severity_on_miss="warning",
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=(EvidenceKind.CHECK,), minimum_count=1
                ),
                privacy_class="internal",
            ),
        ),
        created_by="hq-1",
    )


def _open_session(conn: Any, plan: WorkPlan, store_id: str) -> str:
    """열려 있는 세션 한 건. 🔒 `template_sha256` 은 **선언이 계산한 값**이어야 한다 —
    지어내면 FK 가 거부하고, 그 실패는 이 테스트의 의도와 안 닮는다."""
    session_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO operation_sessions("
        "tenant_id, store_id, session_id, operation_kind, business_date, "
        "template_id, template_version, template_sha256, template_snapshot, "
        "lifecycle, opened_at, due_at, created_at, updated_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,'open',%s,%s,%s,%s)",
        (
            plan.tenant_id,
            store_id,
            session_id,
            _KIND,
            date(2026, 8, 31),
            plan.template_id,
            plan.version,
            plan.content_sha256,
            json.dumps([{"item_id": item.item_id} for item in plan.items]),
            _NOW,
            _NOW + timedelta(hours=1),
            _NOW,
            _NOW,
        ),
    )
    return session_id


def _distribute(conn_factory: Any, *, plan: WorkPlan, targets: list[str], policy: str) -> Any:
    from src.application.use_cases.distribute_declaration import distribute_declaration
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresDeclarationDistributions,
    )
    from src.infrastructure.persistence.operation_session_versions import (
        PostgresInFlightSessions,
    )
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    return distribute_declaration(
        actor=_Actor(),
        plan=plan,
        target_store_ids=targets,
        effective_from=_NOW,
        in_flight_policy=policy,
        writer=PostgresStandardsWriter(conn_factory),
        repo=_repo(conn_factory),
        distributions=PostgresDeclarationDistributions(conn_factory),
        sessions=PostgresInFlightSessions(conn_factory),
        at=_NOW,
    )


@pytest.fixture
def _seeded(pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]) -> dict[str, str]:
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    plan = _plan(tenant)
    PostgresStandardsWriter(admin_conn_factory).plant(plan)
    with admin_conn_factory() as conn:
        session_id = _open_session(conn, plan, store)
    return {"tenant": tenant, "store": store, "session": session_id}


def _session_row(conn_factory: Any, tenant: str, session_id: str) -> tuple[str, int]:
    with conn_factory() as conn:
        row = conn.execute(
            "SELECT lifecycle, template_version FROM operation_sessions "
            "WHERE tenant_id = %s AND session_id = %s",
            (tenant, session_id),
        ).fetchone()
    assert row is not None, "세션이 사라졌다 — 취소는 삭제가 아니다"
    return (row[0], int(row[1]))


def test_in_flight_sessions_keep_the_old_version_when_policy_is_keep(
    _seeded: dict[str, str], admin_conn_factory: Any
) -> None:
    """🔒 `keep` 은 **아무것도 하지 않는다** — 오늘 아침 점검이 그대로 끝난다."""
    tenant = _seeded["tenant"]

    _distribute(admin_conn_factory, plan=_plan(tenant), targets=[_seeded["store"]], policy="keep")

    lifecycle, version = _session_row(admin_conn_factory, tenant, _seeded["session"])
    assert lifecycle == "open", "keep 인데 진행 중 세션이 바뀌었다"
    assert version == 1, "keep 인데 세션이 새 판을 들었다"


def test_in_flight_sessions_switch_when_policy_is_switch(
    _seeded: dict[str, str], admin_conn_factory: Any
) -> None:
    """🔴 `switch` 는 옛 세션을 **무효로** 만든다 — 새 판으로 다시 열려야 한다.

    ⚠️ `template_version` 은 그대로 `1` 이다. 그것이 동결의 요점이다 — 취소된 세션은
    자기가 무엇으로 열렸는지 계속 말할 수 있어야 한다.
    """
    tenant = _seeded["tenant"]

    _distribute(admin_conn_factory, plan=_plan(tenant), targets=[_seeded["store"]], policy="switch")

    lifecycle, version = _session_row(admin_conn_factory, tenant, _seeded["session"])
    assert lifecycle == "cancelled", "switch 인데 옛 판의 세션이 살아 있다"
    assert version == 1, "취소된 세션이 자기가 든 판을 잊었다"


def test_switch_cannot_rewrite_a_frozen_session(
    _seeded: dict[str, str], admin_conn_factory: Any
) -> None:
    """⚠️ **왜 취소인가를 재현한다.** 이 제약이 없으면 다음 사람이 고쳐 쓰기로 되돌린다.

    🔒 트리거는 `SECURITY INVOKER` 라 superuser 로도 우회되지 않는다 — 그래서 이 단언이
    *"우리가 안 한다"* 가 아니라 *"할 수 없다"* 를 말한다.
    """
    import psycopg

    tenant = _seeded["tenant"]
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="frozen"):
        with admin_conn_factory() as conn:
            conn.execute(
                "UPDATE operation_sessions SET template_version = 2, version = version + 1, "
                "updated_at = %s WHERE tenant_id = %s AND session_id = %s",
                (_NOW, tenant, _seeded["session"]),
            )


def test_switch_leaves_other_tenants_sessions_alone(
    _seeded: dict[str, str], admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 취소는 **그 판으로 열린 세션**만 건드린다.

    ⚠️ `admin_conn_factory` 는 RLS 를 우회하므로 여기서 범위를 좁히는 것은 SQL 의
    `WHERE` 뿐이다 — 그것이 빠지면 배포 한 번이 남의 테넌트 세션을 취소한다.
    """
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    tenant_b, store_b = seed_tenants["tenant_b"], seed_tenants["store_b"]
    # 🔴 **같은 `template_id` 를 준다.** 처음에 이 테스트는 테넌트에서 파생한 id 를 썼는데,
    #    그러면 `template_id` 절 하나로 이미 갈라져 **질의에서 `tenant_id` 를 통째로 빼도
    #    초록**이었다(뮤테이션으로 확인). 픽스처가 보장하는 성질을 코드의 성질로 착각한
    #    것이다. 스키마는 PK 가 `(tenant_id, template_id, version)` 이라 두 테넌트가 같은
    #    `template_id` 를 갖는 것을 **허용한다** — 그 경우가 이 단언의 진짜 대상이다.
    plan_b = _plan(tenant_b, template_id=_plan(_seeded["tenant"]).template_id)
    PostgresStandardsWriter(admin_conn_factory).plant(plan_b)
    with admin_conn_factory() as conn:
        session_b = _open_session(conn, plan_b, store_b)

    _distribute(
        admin_conn_factory,
        plan=_plan(_seeded["tenant"]),
        targets=[_seeded["store"]],
        policy="switch",
    )

    assert _session_row(admin_conn_factory, tenant_b, session_b)[0] == "open"
