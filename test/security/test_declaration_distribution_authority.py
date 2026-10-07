"""배포 이력 표의 **DB 권한**은 앱 롤이 우회할 수 없다 (PLAN_61 Phase 7.4).

## 🔴 왜 이것이 보안 경계인가

브랜드 선언은 **테넌트의 모든 매장**에 상속된다. 배포 이력(`declaration_distributions`)과 수신인
명부(`declaration_distribution_targets`)는 *"언제 누구에게 닿았나"* 를 답하는 증거이므로,
앱 롤이 사후에 고치거나 SQL 로 직접 심을 수 있으면 증거가 아니다.

## ⚠️ 이 파일에 남은 것

2026-10-07 PLAN_70 Phase 2 에서 호출자가 없던 use case `distribute_declaration` 과 그 권한 시험
4개를 지웠다(`test_non_admin_cannot_distribute`, `test_nothing_is_written_when_the_role_is_refused`,
`test_cannot_distribute_into_another_tenant`,
`test_a_store_manager_passes_commit_but_still_cannot_distribute`). 이 파일은 use case 를 거치지
않고 `0105` 의 RLS 와 GRANT 를 SQL 로 직접 재는 시험 셋만 남긴다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

pytestmark = [pytest.mark.security, pytest.mark.integration]

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)


def test_the_app_role_cannot_write_a_rollout_directly(
    app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 앱 롤이 SQL 로 직접 심는 행도 RLS 가 막는다.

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
