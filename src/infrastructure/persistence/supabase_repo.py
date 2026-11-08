"""StateRepository 포트 구현 (Postgres/Supabase) — PLAN_01 Phase 2 · SPEC §7.

항상 TenantScope를 트랜잭션에 적용해 RLS를 강제한다. 식별자는 allowlist + psycopg.sql로
안전하게 합성하고(값은 파라미터 바인딩) SQL injection을 차단한다.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

from psycopg import Connection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .tenant_scope import ServiceRoleScope

# 알려진 테넌트 데이터 테이블만 허용 (entity 화이트리스트 — 식별자 주입 차단).
_ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "tenants",
        "stores",
        "users",
        "staff",
        "manual_checks",
        # 판정은 증빙과 **다른 표**다 — 증빙은 append-only 로 남는다(PLAN_57 Phase 2).
        "manual_check_judgments",
        "shifts",
        "sales",
        "menu_costs",
        "pending_writes",
        "autonomy_state",
        "telemetry",
        "grants_catalog",
        "labor_calcs",
        "grant_applications",
        "reviews",
        "review_replies",
        "campaigns",
        "orders",
        "forecasts",
        "locations",
        "audit_log",
        "work_sessions",
        "attendance_records",
        "labor_rate_set",
        "holiday_calendar",
        "payslips",
        "tenant_memberships",
        "tenant_policies",
        "consent_records",
        "notification_deliveries",
        "pos_connections",
        "pos_webhook_events",
        "eval_datasets",
        "eval_runs",
        "model_versions",
        "promotion_decisions",
        "automation_inbox",
        "social_posts",
        "customer_segments",
        "store_metrics",
        "inventory_items",
        "franchise_roadmaps",
        "staff_tasks",
        "inquiry_threads",
    }
)

ConnFactory = Callable[[], Connection]


def _check_entity(entity: str) -> None:
    if entity not in _ALLOWED_TABLES:
        raise ValueError(f"허용되지 않은 entity: {entity!r}")


def _adapt(row: dict[str, Any]) -> dict[str, Any]:
    """dict/list 값을 jsonb로 어댑트 — psycopg3는 기본 어댑터가 없다(jsonb 컬럼 적재)."""
    return {k: Jsonb(v) if isinstance(v, dict | list) else v for k, v in row.items()}


def _guard_service_role_insert(row: dict[str, Any], scope: Any) -> None:
    if not isinstance(scope, ServiceRoleScope):
        return
    tenant_id = row.get("tenant_id")
    if tenant_id is None or str(tenant_id) != scope.tenant_id:
        raise PermissionError("service-role insert tenant_id must match explicit scope")


class PostgresStateRepository:
    """StateRepository — TenantScope로 RLS 강제. conn_factory는 `app` role 커넥션을 준다."""

    def __init__(self, conn_factory: ConnFactory, *, connection: Connection | None = None) -> None:
        self._connect = conn_factory
        self._connection = connection

    def query(self, entity: str, filter: dict[str, Any], scope: Any) -> list[dict[str, Any]]:
        _check_entity(entity)
        conds = [
            sql.SQL("{col} = {ph}").format(col=sql.Identifier(k), ph=sql.Placeholder(k))
            for k in filter
        ]
        params = dict(filter)
        # service_role은 RLS 우회 → explicit tenant 술어를 반드시 덧붙인다(SPEC §7.2).
        if isinstance(scope, ServiceRoleScope):
            conds.append(sql.SQL("tenant_id = {ph}").format(ph=sql.Placeholder("__tenant")))
            params["__tenant"] = scope.tenant_id
        where = sql.SQL(" AND ").join(conds) if conds else sql.SQL("TRUE")
        stmt = sql.SQL("SELECT * FROM {tbl} WHERE {where}").format(
            tbl=sql.Identifier(entity), where=where
        )
        with (
            self._connect() if self._connection is None else nullcontext(self._connection) as conn,
            conn.transaction(),
        ):
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(stmt, params)
                return list(cur.fetchall())

    def insert(self, entity: str, row: dict[str, Any], scope: Any) -> dict[str, Any]:
        _check_entity(entity)
        _guard_service_role_insert(row, scope)
        cols = sql.SQL(", ").join(sql.Identifier(k) for k in row)
        phs = sql.SQL(", ").join(sql.Placeholder(k) for k in row)
        stmt = sql.SQL("INSERT INTO {tbl} ({cols}) VALUES ({phs}) RETURNING *").format(
            tbl=sql.Identifier(entity), cols=cols, phs=phs
        )
        with (
            self._connect() if self._connection is None else nullcontext(self._connection) as conn,
            conn.transaction(),
        ):
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(stmt, _adapt(dict(row)))
                result = cur.fetchone()
                assert result is not None  # RETURNING * 는 항상 1행
                return result
