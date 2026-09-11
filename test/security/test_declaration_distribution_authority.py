"""배포는 **admin 권한**이다 (PLAN_61 Phase 7.4).

## 🔴 왜 이것이 보안 경계인가

브랜드 선언은 **테넌트의 모든 매장**에 상속된다. 그러니 배포 한 번이 전 매장의 운영
기준을 바꾼다 — 직원 하나가 그 문을 열 수 있으면 그것은 UX 문제가 아니라 권한 상승이다.

🔒 `distribute_manual`(PLAN_03)이 이미 `authorize_tool_for_role(role, "commit")` 로 그
규율을 세웠다. 승격판은 그것을 **승계**한다 — 새 규칙을 만들면 두 문이 갈리고, 갈린
날부터 어느 쪽이 진짜인지 코드만 봐서는 알 수 없다.

## ⚠️ 두 겹이다

    ① use case  `authorize_tool_for_role(actor.role, "commit")`
    ② DB        `0105` 의 RLS — use case 를 우회한 SQL 도 막는다

한 겹만 두면 다른 쪽이 조용히 열려도 초록이다.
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
from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import PermissionDenied

pytestmark = [pytest.mark.security, pytest.mark.integration]


def _repo(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

    return PostgresWorkPlanRepository(conn_factory)


def _sessions(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.operation_session_versions import PostgresInFlightSessions

    return PostgresInFlightSessions(conn_factory)


_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_KIND = "open"


class _Actor:
    def __init__(self, role: str, actor_id: str = "hq-1") -> None:
        self.role = role
        self.actor_id = actor_id


def _plan(tenant: str) -> WorkPlan:
    return WorkPlan(
        template_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{tenant}:brand:{_KIND}")),
        tenant_id=tenant,
        store_id=None,
        operation_kind=_KIND,
        version=1,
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


def _call(conn_factory: Any, *, actor: _Actor, plan: WorkPlan, targets: list[str]) -> Any:
    from src.application.use_cases.distribute_declaration import distribute_declaration
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresDeclarationDistributions,
    )
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    return distribute_declaration(
        actor=actor,
        plan=plan,
        target_store_ids=targets,
        effective_from=_NOW,
        writer=PostgresStandardsWriter(conn_factory),
        repo=_repo(conn_factory),
        distributions=PostgresDeclarationDistributions(conn_factory),
        sessions=_sessions(conn_factory),
        at=_NOW,
    )


@pytest.mark.parametrize("role", ["staff", "agent"])
def test_non_admin_cannot_distribute(
    role: str, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 직원도 agent 도 전 매장의 기준을 바꿀 수 없다.

    🔒 `agent` 가 특히 중요하다 — Q3(권한은 사람이다)이 여기서도 성립해야 한다.
    """
    tenant = seed_tenants["tenant_a"]

    with pytest.raises(PermissionDenied):
        _call(
            admin_conn_factory,
            actor=_Actor(role, actor_id=f"{role}-1"),
            plan=_plan(tenant),
            targets=[seed_tenants["store_a"]],
        )


def test_nothing_is_written_when_the_role_is_refused(
    admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 거절이 **쓰기 뒤에** 오면 그것은 거절이 아니다 — 절반이 남는다."""
    tenant = seed_tenants["tenant_a"]

    with pytest.raises(PermissionDenied):
        _call(
            admin_conn_factory,
            actor=_Actor("staff", actor_id="staff-1"),
            plan=_plan(tenant),
            targets=[seed_tenants["store_a"]],
        )

    with admin_conn_factory() as conn:
        plans = conn.execute(
            "SELECT count(*) FROM operation_templates WHERE tenant_id = %s", (tenant,)
        ).fetchone()
        rollouts = conn.execute(
            "SELECT count(*) FROM declaration_distributions WHERE tenant_id = %s", (tenant,)
        ).fetchone()
    assert plans is not None and plans[0] == 0, "거절했는데 선언이 심겼다"
    assert rollouts is not None and rollouts[0] == 0, "거절했는데 배포 행이 남았다"


def test_cannot_distribute_into_another_tenant(
    admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 A 의 본사가 B 의 매장을 대상으로 넣을 수 없다.

    ⚠️ 여기서 막는 것은 **선언의 테넌트와 대상 매장의 테넌트가 다른 것**이다. DB 의 FK
    가 마지막 겹이지만 use case 가 먼저 물어야 한다 — FK 오류는 `PermissionDenied` 와
    구별되지 않는 모양으로 화면에 닿는다.
    """
    from src.domain.errors import InvalidValue

    tenant_a, store_b = seed_tenants["tenant_a"], seed_tenants["store_b"]

    with pytest.raises((PermissionDenied, InvalidValue)):
        _call(
            admin_conn_factory,
            actor=_Actor("tenant"),
            plan=_plan(tenant_a),
            targets=[store_b],
        )


def test_the_app_role_cannot_write_a_rollout_directly(
    app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 두 번째 겹 — use case 를 우회한 SQL 도 RLS 가 막는다.

    범위(GUC)를 걸지 않은 `app` 연결은 fail-closed 라 INSERT 가 막혀야 한다.
    """
    import psycopg

    tenant = seed_tenants["tenant_a"]
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        with app_conn_factory() as conn:
            conn.execute(
                "INSERT INTO declaration_distributions("
                "tenant_id, distribution_id, template_id, template_version, "
                "effective_from, in_flight_policy, distributed_by) "
                "VALUES (%s,%s,%s,1,%s,'keep','forged')",
                (tenant, str(uuid.uuid4()), str(uuid.uuid4()), _NOW),
            )


def test_a_store_manager_passes_commit_but_still_cannot_distribute(
    admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 **두 번째 겹이 여기서만 발화한다.**

    `store_mgr` 는 `rbac.ADMIN_ROLES` 에 있어 `commit` 게이트를 **통과한다** — 그것은
    옳다, 점장은 자기 매장을 운영한다. 하지만 브랜드 선언은 테넌트의 **모든** 매장에
    상속되므로 점장이 그 문을 열면 남의 매장 기준을 바꾸는 것이 된다.

    ⚠️ 이 테스트가 없으면 `commit` 만으로 충분해 보인다 — staff·agent 는 첫 겹에서
    걸리므로 둘째 겹을 지워도 초록이다.
    """
    from src.application.rbac import ADMIN_ROLES
    from src.domain.value_objects.enums import Role

    assert Role.STORE_MGR in ADMIN_ROLES, "전제가 바뀌었다 — 이 테스트의 의미가 사라진다"

    with pytest.raises(PermissionDenied, match="상속"):
        _call(
            admin_conn_factory,
            actor=_Actor("store_mgr", actor_id="mgr-1"),
            plan=_plan(seed_tenants["tenant_a"]),
            targets=[seed_tenants["store_a"]],
        )


def test_the_distribution_ledger_cannot_be_updated_at_all(
    admin_conn_factory: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 **배포 이력은 append-only 다** — 고칠 수 있으면 증거가 아니다.

    ⚠️ 여기서 막는 것은 RLS 가 아니라 **GRANT** 다. Postgres 는 권한을 먼저 보고 정책을
    나중에 보므로, 이 실패는 정책을 어떻게 쓰든 남는다 — 그 순서가 이 단언의 근거다.
    """
    import psycopg

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    template, distribution = str(uuid.uuid4()), str(uuid.uuid4())
    with admin_conn_factory() as conn:
        conn.execute(
            "INSERT INTO operation_templates("
            "tenant_id, store_id, template_id, version, operation_kind, effective_from, "
            "timezone, calendar_rule, content_sha256, created_by) "
            "VALUES (%s,NULL,%s,1,'open',%s,'Asia/Seoul','daily',%s,'hq-1')",
            (tenant, template, _NOW, "e" * 64),
        )
        conn.execute(
            "INSERT INTO declaration_distributions("
            "tenant_id, distribution_id, template_id, template_version, "
            "effective_from, in_flight_policy, distributed_by,notification_store_ids) "
            "VALUES (%s,%s,%s,1,%s,'keep','hq-1',%s::uuid[])",
            (tenant, distribution, template, _NOW, [store]),
        )
        conn.execute(
            "INSERT INTO declaration_distribution_targets("
            "tenant_id, distribution_id, store_id) VALUES (%s,%s,%s)",
            (tenant, distribution, store),
        )

    with pytest.raises(psycopg.errors.InsufficientPrivilege) as caught:
        with app_conn_factory() as conn:
            conn.execute(
                "UPDATE declaration_distributions SET in_flight_policy = 'switch' "
                "WHERE tenant_id = %s",
                (tenant,),
            )
    assert "row-level security" not in str(caught.value), (
        "정책이 먼저 막았다 — GRANT 가 열려 있으면 정책 한 줄이 바뀔 때 이력이 가변이 된다"
    )


def test_only_reached_at_is_writable_on_the_targets_table(
    app_conn_factory: Any,
) -> None:
    """🔒 열 단위 GRANT 가 **하나만** 열려 있다.

    도달은 나중에 확정되는 사실이라 append-only 로 표현할 수 없다. 그래서 딱 그 열만
    연다 — 표 전체에 UPDATE 를 주면 수신인 명부가 사후에 고쳐질 수 있다.
    """
    with app_conn_factory() as conn:
        row = conn.execute(
            "SELECT "
            "has_column_privilege('app','declaration_distribution_targets','reached_at','UPDATE'),"
            "has_column_privilege('app','declaration_distribution_targets','store_id','UPDATE'),"
            "has_table_privilege('app','declaration_distributions','UPDATE'),"
            "has_column_privilege('app','standard_revision_reviews','state','UPDATE'),"
            "has_column_privilege('app','standard_revision_reviews','new_excerpt_hash','UPDATE')"
        ).fetchone()

    assert row is not None
    reached, store_col, ledger, state_col, hash_col = row
    assert reached is True, "도달을 찍을 수 없다 — 그러면 도달 확인이라는 개념이 없다"
    assert store_col is False, "수신인을 사후에 바꿀 수 있다 — 명부가 증거가 아니게 된다"
    assert ledger is False, "배포 이력이 가변이다"
    assert state_col is True, "재승인 판정을 남길 수 없다"
    assert hash_col is False, "재승인 대상 자체를 고칠 수 있다 — 무엇을 승인했는지 사라진다"
