"""PLAN_70 합성 브라우저 지원. 새 loopback DB만 쓰며 기존 시연 DB는 건드리지 않습니다."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid4, uuid5

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.dev.manager_demo_gateway import DEMO_SUMMARY_PREFIX, refuse_in_production  # noqa: E402
from scripts.dev.run_local_dev_api import (  # noqa: E402
    DEV_ACTOR_ID,
    DEV_STORE_ID,
    DEV_TENANT_ID,
    LOCAL_MODEL_NAME,
    local_runtime_artifacts,
    refresh_runtime_routes,
)
from src.domain.errors import PermissionDenied  # noqa: E402
from src.domain.interfaces.ports import ModelDecision, ModelResult, ModelToolCall  # noqa: E402
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES  # noqa: E402
from src.infrastructure.persistence.tenant_scope import GucTenantScope  # noqa: E402
from src.infrastructure.runtime.automation_provisioning import service_principal_id  # noqa: E402
from src.infrastructure.runtime.automation_worker import (  # noqa: E402
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.executable_digest import current_executable_digest  # noqa: E402

PLAN70_DATABASE = "storeos_dev_plan70_e2e"
SECOND_STORE_ID = str(uuid5(NAMESPACE_URL, "store-os:plan70-demo:second-store"))


def guard_plan70_dsn(dsn: str, *, env: MutableMapping[str, str] | None = None) -> None:
    refuse_in_production(env)
    parts = urlsplit(dsn)
    if (
        parts.scheme not in {"postgres", "postgresql"}
        or parts.hostname != "127.0.0.1"
        or parts.path != f"/{PLAN70_DATABASE}"
        or parts.query
        or parts.fragment
    ):
        raise SystemExit("PLAN70 demo requires the exact new loopback database")


def _endpoint(dsn: str) -> tuple[str | None, int, str]:
    parts = urlsplit(dsn)
    return parts.hostname, parts.port or 5432, parts.path


def configure_plan70_demo(target: MutableMapping[str, str]) -> None:
    """Validate every source first; inherited libpq profiles cannot redirect the child."""
    app = (target.get("DATABASE_URL") or target.get("STOREOS_APP_DSN") or "").strip()
    guard_plan70_dsn(app, env=target)
    from scripts.dev.run_manager_demo import maintenance_dsn_for

    admin = target.get("STOREOS_SERVICE_DSN", "").strip() or maintenance_dsn_for(app)
    guard_plan70_dsn(admin, env=target)
    if _endpoint(app) != _endpoint(admin):
        raise SystemExit("PLAN70 app and service database targets must match")
    for name in ("PGSERVICE", "PGSERVICEFILE", "PGOPTIONS", "PGSYSCONFDIR"):
        target.pop(name, None)
    target.update(
        DATABASE_URL=app,
        STOREOS_APP_DSN=app,
        STOREOS_SERVICE_DSN=admin,
        MANAGER_MESSAGE_MAINTENANCE_DSN=admin,
        PGHOSTADDR="127.0.0.1",
        MANAGER_AGENT_ENABLED="1",
        OTEL_EXPORTER_OTLP_ENDPOINT="",
    )


def connect_plan70(dsn: str, **kwargs: Any) -> Any:
    guard_plan70_dsn(dsn)
    return psycopg.connect(
        dsn, hostaddr="127.0.0.1", dbname=PLAN70_DATABASE, options="", connect_timeout=5, **kwargs
    )


class Plan70DemoGateway:
    """Native tool calls through the real gateway seam; always marked as synthetic."""

    def __init__(self, env: MutableMapping[str, str] | None = None) -> None:
        refuse_in_production(env)
        self.stages: list[str] = []

    def complete(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        del policy, budget
        messages = request.raw_payload["messages"]
        names = {item["function"]["name"] for item in request.tool_schemas}
        result_ids = {item.get("tool_call_id") for item in messages if item.get("role") == "tool"}
        finished = {
            call.get("tool")
            for item in messages
            if item.get("role") == "assistant"
            for call in item.get("tool_calls", ())
            if call.get("id") in result_ids
        }
        user = next(
            (
                str(item.get("content", ""))
                for item in reversed(messages)
                if item.get("role") == "user"
            ),
            "",
        )
        calls: tuple[ModelToolCall, ...] = ()
        text: str | None = None
        if "manager_answer" in finished or "manager_answer" not in names:
            stage = "complete"
            text = (
                f"{DEMO_SUMMARY_PREFIX} 대화와 저장 경로를 확인했습니다. 실제 모델 답변은 아닙니다."
            )
        elif "마진" in user and "manager_propose_intents" not in finished:
            if "manager_propose_intents" not in names:
                raise RuntimeError("PLAN70 demo needs the bound manager_propose_intents tool")
            stage = "propose"
            calls = (
                ModelToolCall(
                    name="manager_propose_intents",
                    call_id=str(uuid4()),
                    arguments={
                        "items": [
                            {
                                "kind": "task",
                                "feature_id": "F05",
                                "work_summary": f"{DEMO_SUMMARY_PREFIX} 상품별 마진을 확인합니다.",
                                "due_at": None,
                                "schedule": None,
                                "completion_conditions": ["상품별 마진과 확인한 근거를 설명합니다"],
                            }
                        ]
                    },
                ),
            )
            if "묶음 목표" in user:
                original = calls[0]
                first = original.arguments["items"][0]
                second = {
                    **first,
                    "work_summary": f"{DEMO_SUMMARY_PREFIX} 확인한 원가 근거를 정리합니다.",
                    "completion_conditions": ["점주가 정리한 원가 근거를 확인합니다"],
                }
                calls = (
                    ModelToolCall(
                        name=original.name,
                        call_id=original.call_id,
                        arguments={
                            "goal_title": f"{DEMO_SUMMARY_PREFIX} 상품별 마진 준비 목표",
                            "items": [dict(first), second],
                        },
                    ),
                )
        else:
            stage = "answer"
            answer = (
                "초안 도구의 결과를 화면에서 확인해 주세요. 접수·실행·완료한 업무는 없습니다."
                if "manager_propose_intents" in finished
                else "매장 정보를 확인하는 대화 경로를 검증합니다. 맡기거나 실행한 업무는 없습니다."
            )
            calls = (
                ModelToolCall(
                    name="manager_answer",
                    call_id=str(uuid4()),
                    arguments={"text": f"{DEMO_SUMMARY_PREFIX} {answer}"},
                ),
            )
        self.stages.append(stage)
        return ModelResult(
            request_id=request.request_id,
            decision=ModelDecision.EXECUTE,
            output_ref=text,
            tool_calls=calls,
            usage={
                "input_tokens": 100,
                "output_tokens": 50,
                "model_name": LOCAL_MODEL_NAME,
                "latency_ms": 0,
                "estimated_cost_krw": 1,
                "usage_provenance": "estimated",
                "usage_estimator_version": "plan70-synthetic-demo-v1",
            },
        )

    def classify(self, *_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("PLAN70 demo has no classifier")

    def embed(self, *_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("PLAN70 demo has no embedding provider")


def build_plan70_demo_app() -> Any:
    configure_plan70_demo(os.environ)
    from scripts.dev import run_local_dev_api
    from src.infrastructure.api.main import create_app
    from src.infrastructure.api.product_approvals import PostgresProductApprovalService
    from src.infrastructure.composition import parts
    from src.infrastructure.observability.otel_exporter import OtelTraceExporter

    app_dsn = os.environ["DATABASE_URL"]

    def app_factory() -> Any:
        return connect_plan70(app_dsn)

    memory = parts.build_manager_memory_service(app_factory)
    if memory is None:
        raise RuntimeError("PLAN70 memory needs the explicit manager retention settings")
    run_local_dev_api.enable_local_photo_storage()
    return create_app(
        product_identity_resolver=run_local_dev_api.build_local_dev_identity_resolver(),
        user_scope_resolver=run_local_dev_api.build_local_dev_user_scope_resolver(),
        invitation_acceptance=run_local_dev_api.build_local_dev_invitation_acceptance(),
        plan40_feature_flags=run_local_dev_api.build_local_dev_feature_flags(),
        product_approval_service=PostgresProductApprovalService(app_factory),
        manager_memory_service=memory,
        trace_exporter=OtelTraceExporter(tracer=None),
    )


def _ensure_plan70_principal(conn: Any) -> str:
    """Absent-only canonical identity; operator state and trigger audit remain authoritative."""
    canonical = service_principal_id(DEV_TENANT_ID)
    GucTenantScope(DEV_TENANT_ID).apply(conn)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s LIMIT 1",
            (DEV_TENANT_ID, canonical),
        )
        if cur.fetchone() is not None:
            raise PermissionDenied("synthetic service principal collides with a human membership")
        cur.execute(
            "INSERT INTO proactive_service_principals"
            "(tenant_id,principal_id,credential_version,revocation_epoch,active,change_reason_ref) "
            "VALUES (%s,%s,'plan70-local-synthetic-v1',0,true,'plan70-synthetic:seed') "
            "ON CONFLICT (tenant_id) DO NOTHING",
            (DEV_TENANT_ID, canonical),
        )
        # Existing active principals keep their real identity and credential.
        # The DB trigger creates the audit; never synthesize or repair it here.
        principal = resolve_platform_service_principal_from_cursor(cur, DEV_TENANT_ID)
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s LIMIT 1",
            (DEV_TENANT_ID, principal.principal_id),
        )
        if cur.fetchone() is not None:
            raise PermissionDenied("existing service principal collides with a human membership")
        return principal.principal_id


def seed_plan70_demo(dsn: str) -> dict[str, object]:
    """Idempotent synthetic data; no reset, legacy signing key or protected DB writes."""
    guard_plan70_dsn(dsn)
    from scripts.dev.manager_demo_gateway import demo_business_date

    day = demo_business_date()
    with connect_plan70(dsn) as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "SELECT EXISTS(SELECT 1 FROM tenants t JOIN stores s ON s.tenant_id=t.id "
            "JOIN tenant_memberships m ON m.tenant_id=t.id "
            "AND (m.store_id IS NULL OR m.store_id=s.id) "
            "WHERE t.id=%s AND s.id=%s AND m.user_id=%s "
            "AND m.role='owner' AND m.status='active') "
            "AND NOT EXISTS(SELECT 1 FROM users WHERE id=%s AND "
            "(tenant_id<>%s OR role<>'owner'))",
            (DEV_TENANT_ID, DEV_STORE_ID, DEV_ACTOR_ID, DEV_ACTOR_ID, DEV_TENANT_ID),
        )
        baseline = cur.fetchone()
        if not baseline or not baseline[0]:
            raise SystemExit("표준 개발 tenant·매장·점주 멤버십을 먼저 부트스트랩해야 합니다.")
        principal_id = _ensure_plan70_principal(conn)
        cur.execute(
            "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner') ON CONFLICT DO NOTHING",
            (DEV_ACTOR_ID, DEV_TENANT_ID),
        )
        for store_id, name in ((DEV_STORE_ID, "성수점"), (SECOND_STORE_ID, "PLAN70 두 번째 매장")):
            cur.execute(
                "INSERT INTO stores(id,tenant_id,name,biz_type,address,onboarding_state,map_state,"
                "map_place_ref,map_search_attempted_at) "
                "VALUES (%s,%s,%s,'카페','합성 시연 주소','STORE_ACTIVE',"
                "'MATCH_CONFIRMED',%s,now()) "
                "ON CONFLICT(id) DO UPDATE SET name=EXCLUDED.name,"
                "onboarding_state='STORE_ACTIVE',map_state='MATCH_CONFIRMED',"
                "map_place_ref=EXCLUDED.map_place_ref,map_search_attempted_at=now() "
                "WHERE stores.tenant_id=EXCLUDED.tenant_id",
                (store_id, DEV_TENANT_ID, name, f"plan70-synthetic:{store_id}"),
            )
            membership_id = str(uuid5(NAMESPACE_URL, f"plan70-owner:{store_id}"))
            cur.execute(
                "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
                "VALUES (%s,%s,%s,%s,'owner','active') ON CONFLICT(id) DO NOTHING",
                (membership_id, DEV_TENANT_ID, DEV_ACTOR_ID, store_id),
            )
            menu = f"plan70-americano:{store_id}"
            cur.execute(
                "INSERT INTO menu_costs(id,tenant_id,store_id,menu_id,name,unit_cost_krw,"
                "sell_price_krw,priced,basis_kind,source,source_ref,effective_from,created_at) "
                "VALUES (%s,%s,%s,%s,'합성 아메리카노',3000,10000,true,'recipe','user_input',"
                "'plan70-synthetic:recipe',%s,now()) ON CONFLICT(id) DO NOTHING",
                (
                    str(uuid5(NAMESPACE_URL, f"plan70-cost:{store_id}:{day}")),
                    DEV_TENANT_ID,
                    store_id,
                    menu,
                    day,
                ),
            )
            cur.execute(
                "INSERT INTO sales(id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,"
                "source,business_date,ingested_at) "
                "VALUES (%s,%s,%s,%s,%s,10,100000,10,'pos',%s,now()) "
                "ON CONFLICT(id) DO NOTHING",
                (
                    str(uuid5(NAMESPACE_URL, f"plan70-sales:{store_id}:{day}")),
                    DEV_TENANT_ID,
                    store_id,
                    f"{day}T09:00:00Z",
                    menu,
                    day,
                ),
            )
        cur.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state,billable_stores) "
            "VALUES (%s,%s,'PAYMENT_ACTIVE',2) ON CONFLICT(tenant_id) DO NOTHING",
            (str(uuid5(NAMESPACE_URL, "plan70-synthetic:billing")), DEV_TENANT_ID),
        )
        cur.execute(
            "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
            "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s) "
            "ON CONFLICT(tenant_id) DO UPDATE SET allowed_tools=EXCLUDED.allowed_tools",
            (DEV_TENANT_ID, Jsonb([LOCAL_MODEL_NAME]), Jsonb(sorted(MANAGER_AGENT_TOOL_NAMES))),
        )
        for artifact in local_runtime_artifacts(include_manager=True):
            bundle = {
                key: value
                for key, value in artifact.items()
                if key not in {"artifact_ref", "capability", "model_name"}
            }
            bundle["executable_digest"] = current_executable_digest()
            route_id = str(uuid5(NAMESPACE_URL, f"plan70-route:{artifact['capability']}"))
            cur.execute(
                "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
                "version_bundle,model_name) VALUES (%s,%s,%s,%s,'known_good',100,%s,%s) "
                "ON CONFLICT(id) DO NOTHING",
                (
                    route_id,
                    DEV_TENANT_ID,
                    artifact["capability"],
                    artifact["artifact_ref"],
                    Jsonb(bundle),
                    artifact["model_name"],
                ),
            )
        refresh_runtime_routes(cur)
    return {
        "database": PLAN70_DATABASE,
        "tenant_id": DEV_TENANT_ID,
        "actor_id": DEV_ACTOR_ID,
        "service_principal_id": principal_id,
        "store_ids": [DEV_STORE_ID, SECOND_STORE_ID],
        "business_date": day,
    }


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 3 or sys.argv[1] != "seed":
        raise SystemExit("usage: python -m scripts.dev.manager_plan70_demo seed <new-db-admin-dsn>")
    print(json.dumps(seed_plan70_demo(sys.argv[2]), ensure_ascii=False))
