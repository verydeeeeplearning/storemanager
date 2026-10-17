"""PLAN_23 redacted server-backed dashboard overview API."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, NoReturn
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.domain.services.korea_time import KST
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import active_membership_store_ids, is_tenant_wide
from src.infrastructure.api.store_metric_period import read_period_metrics
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.dashboard")

ConnFactory = Callable[[], Connection]
_DASHBOARD_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})


def _month_start_kst() -> datetime:
    """이번 달의 시작 — **서울 기준**.

    🔒 UTC 로 자르면 매월 1일 KST 00~09시에만 지난달 지출이 이번 달로 넘어온다.
       그 창은 하루 9시간뿐이라 **낮에 확인하면 영원히 정상**으로 보인다
       ([[timezone-boundary-defects]]).
    """

    now = datetime.now(KST)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@dataclass(frozen=True)
class _DashboardAccess:
    accessible_stores: tuple[dict[str, Any], ...]
    selected_store_ids: tuple[str, ...]
    include_tenant_wide: bool


class PostgresDashboardService:
    """Read-only dashboard aggregation over one membership-locked transaction."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _access(
        cur: Any, identity: ProductIdentity, requested_store_id: str | None
    ) -> _DashboardAccess:
        if identity.role not in _DASHBOARD_ROLES:
            raise PermissionDenied("dashboard is restricted to operations roles")
        member_store_ids = active_membership_store_ids(cur, identity)
        tenant_wide = is_tenant_wide(identity)
        if not tenant_wide and not member_store_ids:
            raise PermissionDenied("active store membership is required")
        if tenant_wide:
            cur.execute(
                "SELECT id::text, name, biz_type, region FROM stores "
                "WHERE tenant_id=%s ORDER BY name, id FOR SHARE",
                (identity.tenant_id,),
            )
        else:
            cur.execute(
                "SELECT id::text, name, biz_type, region FROM stores "
                "WHERE tenant_id=%s AND id=ANY(%s::uuid[]) ORDER BY name, id FOR SHARE",
                (identity.tenant_id, list(member_store_ids)),
            )
        accessible = tuple(dict(row) for row in cur.fetchall())
        accessible_ids = {row["id"] for row in accessible}
        if requested_store_id is not None and requested_store_id not in accessible_ids:
            raise PermissionDenied("store is outside the active membership scope")
        selected = (
            (requested_store_id,)
            if requested_store_id is not None
            else tuple(row["id"] for row in accessible)
        )
        return _DashboardAccess(
            accessible,
            selected,
            include_tenant_wide=tenant_wide and requested_store_id is None,
        )

    def overview(
        self,
        identity: ProductIdentity,
        *,
        store_id: str | None,
        run_limit: int,
    ) -> dict[str, Any]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                access = self._access(cur, identity, store_id)
                stores = list(access.selected_store_ids)
                include_tenant = access.include_tenant_wide

                cur.execute(
                    "SELECT run_id::text, store_id::text, capability, status, "
                    "(termination_reason IS NOT NULL) AS termination_reason_recorded, "
                    "created_at, updated_at FROM graph_runs WHERE tenant_id=%s AND "
                    "(store_id=ANY(%s::uuid[]) OR (%s AND store_id IS NULL)) "
                    "ORDER BY created_at DESC, run_id DESC LIMIT %s",
                    (identity.tenant_id, stores, include_tenant, run_limit),
                )
                recent_runs = [dict(row) for row in cur.fetchall()]

                runtime_by_risk = self._count_by_risk(
                    cur,
                    table="approval_requests",
                    identity=identity,
                    stores=stores,
                    include_tenant=include_tenant,
                )
                proposal_by_risk = self._count_by_risk(
                    cur,
                    table="pending_writes",
                    identity=identity,
                    stores=stores,
                    include_tenant=include_tenant,
                )

                cur.execute(
                    "SELECT o.status, count(*)::int AS count FROM outbox o "
                    "LEFT JOIN approval_requests a ON a.tenant_id=o.tenant_id "
                    "AND a.id=o.approval_request_id WHERE o.tenant_id=%s AND "
                    "(a.store_id=ANY(%s::uuid[]) OR "
                    "(%s AND (a.store_id IS NULL OR o.approval_request_id IS NULL))) "
                    "GROUP BY o.status ORDER BY o.status",
                    (identity.tenant_id, stores, include_tenant),
                )
                outbox_counts = {row["status"]: row["count"] for row in cur.fetchall()}

                # P71 fixops: F044 지점 비교와 같은 기간 하나에서만 읽는다. 매장·지표별 최신
                # 행을 따로 고르면 기간이 다른 값이 한 매장에 섞인다.
                metric_period, metric_rows = read_period_metrics(
                    cur, tenant_id=identity.tenant_id, store_ids=stores
                )
                latest_metrics = self._metrics(metric_rows)

                cur.execute(
                    "SELECT DISTINCT ON (capability) capability, candidate_version, passed, "
                    "total, lower_bound, verdict, created_at FROM eval_runs "
                    "WHERE tenant_id=%s ORDER BY capability, created_at DESC, id DESC",
                    (identity.tenant_id,),
                )
                latest_evals = [
                    {
                        **dict(row),
                        "lower_bound": float(row["lower_bound"]),
                    }
                    for row in cur.fetchall()
                ]
                cur.execute(
                    "SELECT capability, version, status, traffic_percent, created_at "
                    "FROM model_versions WHERE tenant_id=%s "
                    "AND status IN ('canary','active','known_good') "
                    "ORDER BY capability, status, created_at DESC",
                    (identity.tenant_id,),
                )
                model_states = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT count(*)::int AS count FROM promotion_proposals "
                    "WHERE tenant_id=%s AND status='pending'",
                    (identity.tenant_id,),
                )
                promotion_count_row = cur.fetchone()
                assert promotion_count_row is not None
                pending_promotions = promotion_count_row["count"]

                cur.execute(
                    "SELECT monthly_model_budget_krw, max_runs_per_day, "
                    "CASE WHEN jsonb_typeof(allowed_models)='array' "
                    "THEN jsonb_array_length(allowed_models) ELSE 0 END AS allowed_model_count, "
                    "CASE WHEN jsonb_typeof(allowed_tools)='array' "
                    "THEN jsonb_array_length(allowed_tools) ELSE 0 END AS allowed_tool_count, "
                    "updated_at FROM tenant_policies WHERE tenant_id=%s",
                    (identity.tenant_id,),
                )
                policy_row = cur.fetchone()
                cur.execute(
                    "SELECT runs_started FROM tenant_daily_run_usage "
                    "WHERE tenant_id=%s "
                    "AND usage_date=timezone('Asia/Seoul', now())::date",
                    (identity.tenant_id,),
                )
                runs_today_row = cur.fetchone()
                runs_today = int(runs_today_row["runs_started"]) if runs_today_row else 0
                # 🔴 **이 칸은 오래 `None` 이었다** (PLAN_60 P5.3). 대시보드가 *"이번 달
                #    사용액"* 을 물으면서 답을 하드코딩된 `None` 으로 두면, *"아직 안 썼다"*
                #    와 *"아무도 세지 않는다"* 가 같은 화면이 된다.
                # 🔒 원천이 **둘**이다 — run 이 있는 호출(`model_budget_reservations`)과
                #    run 이 없는 호출(`model_spend_events`). 하나만 세면 조용히 적게 나온다.
                # 🔒 달의 경계는 **서울**이다. UTC 로 자르면 매월 1일 00~09시(KST)에만
                #    지난달 지출이 이번 달로 넘어온다 — 낮에 확인하면 영원히 정상이다.
                # 경계는 **한 번만** 계산한다 — 두 번 부르면 두 원천이 서로 다른 달을
                # 볼 수 있는 창이 생긴다(월말 자정 한 순간).
                month_start = _month_start_kst()
                cur.execute(
                    "SELECT (COALESCE((SELECT sum(b.actual_cost_krw) "
                    "FROM model_budget_reservations AS b WHERE b.tenant_id=%s "
                    "AND b.status='settled' AND b.settled_at >= %s),0) "
                    "+ COALESCE((SELECT sum(e.cost_krw) FROM model_spend_events AS e "
                    "WHERE e.tenant_id=%s AND e.occurred_at >= %s),0))::bigint AS spent",
                    (identity.tenant_id, month_start, identity.tenant_id, month_start),
                )
                spend_row = cur.fetchone()
                spent_krw = int(spend_row["spent"]) if spend_row else 0
                policy = self._policy_summary(policy_row, runs_today, spent_krw)

                cur.execute(
                    "SELECT store_id::text, count(*)::int AS count FROM automation_inbox "
                    "WHERE tenant_id=%s AND status='pending' AND "
                    "(store_id=ANY(%s::uuid[]) OR (%s AND store_id IS NULL)) "
                    "GROUP BY store_id ORDER BY store_id NULLS FIRST",
                    (identity.tenant_id, stores, include_tenant),
                )
                automation_by_store = {
                    (row["store_id"] or "tenant_wide"): row["count"] for row in cur.fetchall()
                }

        combined_risk = dict(runtime_by_risk)
        for risk, count in proposal_by_risk.items():
            combined_risk[risk] = combined_risk.get(risk, 0) + count
        return {
            "tenant_id": identity.tenant_id,
            "accessible_stores": list(access.accessible_stores),
            "selected_store_ids": list(access.selected_store_ids),
            "recent_runs": recent_runs,
            "pending_approvals": {
                "runtime": sum(runtime_by_risk.values()),
                "proposals": sum(proposal_by_risk.values()),
                "by_risk": combined_risk,
            },
            "outbox_state_counts": outbox_counts,
            "latest_store_metrics": latest_metrics,
            "latest_store_metrics_period": (
                {"start": metric_period.start, "end": metric_period.end}
                if metric_period is not None
                else None
            ),
            "eval_canary": {
                "latest_evals": latest_evals,
                "model_states": model_states,
                "pending_promotion_count": pending_promotions,
            },
            "tenant_policy_quota": policy,
            "pending_automation": {
                "total": sum(automation_by_store.values()),
                "by_store": automation_by_store,
            },
            "redacted": True,
        }

    @staticmethod
    def _count_by_risk(
        cur: Any,
        *,
        table: str,
        identity: ProductIdentity,
        stores: list[str],
        include_tenant: bool,
    ) -> dict[str, int]:
        if table == "approval_requests":
            cur.execute(
                "SELECT action_risk_tier AS risk, count(*)::int AS count "
                "FROM approval_requests WHERE tenant_id=%s AND status='pending' AND "
                "(store_id=ANY(%s::uuid[]) OR (%s AND store_id IS NULL)) "
                "GROUP BY action_risk_tier ORDER BY action_risk_tier",
                (identity.tenant_id, stores, include_tenant),
            )
        elif table == "pending_writes":
            cur.execute(
                "SELECT risk_tier AS risk, count(*)::int AS count FROM pending_writes "
                "WHERE tenant_id=%s AND kind='product_proposal' AND status='pending' AND "
                "(store_id=ANY(%s::uuid[]) OR (%s AND store_id IS NULL)) "
                "GROUP BY risk_tier ORDER BY risk_tier",
                (identity.tenant_id, stores, include_tenant),
            )
        else:  # identifiers never come from request data
            raise ValueError(f"unsupported approval summary table: {table}")
        return {row["risk"]: row["count"] for row in cur.fetchall()}

    @staticmethod
    def _metrics(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = grouped.setdefault(
                row["store_id"],
                {"store_id": row["store_id"], "metrics": {}, "measured_at": None},
            )
            item["metrics"][row["metric"]] = float(row["value"])
            if item["measured_at"] is None or row["measured_at"] > item["measured_at"]:
                item["measured_at"] = row["measured_at"]
        return [grouped[key] for key in sorted(grouped)]

    @staticmethod
    def _policy_summary(
        row: dict[str, Any] | None, runs_today: int, spent_krw: int
    ) -> dict[str, Any]:
        if row is None:
            # ⚠️ 정책이 없어도 **지출은 있을 수 있다**(정책을 지운 뒤의 잔여 기록).
            #    그때 사용액을 `None` 으로 되돌리면 그 지출이 화면에서 사라진다.
            return {
                "configured": False,
                "runs_today": runs_today,
                "remaining_runs_today": None,
                "model_budget_usage_krw": spent_krw,
            }
        max_runs = int(row["max_runs_per_day"])
        return {
            "configured": True,
            "monthly_model_budget_krw": int(row["monthly_model_budget_krw"]),
            "model_budget_usage_krw": spent_krw,
            "max_runs_per_day": max_runs,
            "runs_today": runs_today,
            "remaining_runs_today": (None if max_runs == 0 else max(max_runs - runs_today, 0)),
            "allowed_model_count": int(row["allowed_model_count"]),
            "allowed_tool_count": int(row["allowed_tool_count"]),
            "updated_at": row["updated_at"],
        }


def create_dashboard_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresDashboardService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "dashboard identity verification unavailable"
        )

    def configured() -> PostgresDashboardService:
        if service is None:
            raise HTTPException(status_code=503, detail="dashboard_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        raise exc

    @router.get("/v1/dashboard/overview")
    def overview(
        request: Request,
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
        run_limit: Annotated[int, Query(alias="runLimit", ge=1, le=100)] = 20,
    ) -> dict[str, Any]:
        try:
            item = configured().overview(
                identity(request),
                store_id=str(store_id) if store_id else None,
                run_limit=run_limit,
            )
        except Exception as exc:
            translate(exc)
        return {"status": "ok", "overview": item}

    return router
