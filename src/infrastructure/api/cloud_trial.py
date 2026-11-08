"""Real Cloud component trial with an explicit small HTTP surface and no Agent runs.

This is not full application readiness. Missing payment/map integrations reject
work; they never return simulated provider results or open a business effect.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from typing import Any, NoReturn

import jwt
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from src.domain.errors import PermissionDenied
from src.infrastructure.api.auth import resolve_product_identity
from src.infrastructure.api.internal_surface import (
    install_drain_handler,
    install_health_routes,
    install_request_hardening,
    make_internal_authorizer,
)
from src.infrastructure.api.onboarding import PostgresOnboardingService, create_onboarding_router
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.batch_env import ServiceConnFactory
from src.infrastructure.composition import parts
from src.infrastructure.deploy.contracts import DependencyStatus
from src.infrastructure.deployment_scope import TRIAL_SCOPE, deployment_scope, trial_deadline
from src.infrastructure.onboarding_config import grace_policy_from_env
from src.infrastructure.workspace_env import WorkspaceProvisioningConnFactory

_log = logging.getLogger(__name__)
_OPERATIONS = frozenset(
    {
        ("POST", "/v1/onboarding/workspaces/provisional"),
        ("POST", "/v1/onboarding/stores"),
        ("GET", "/v1/onboarding/status"),
        ("GET", "/v1/onboarding/stores"),
        ("GET", "/v1/onboarding/industries"),
        ("GET", "/v1/onboarding/stores/history"),
        ("GET", "/v1/stores"),
        ("GET", "/healthz"),
        ("GET", "/readyz"),
        ("GET", "/v1/deployment-scope"),
    }
)


class DisabledExternalFeatures:
    """Unavailable ports for features deliberately absent from this trial scope."""

    def _reject(self, **_kwargs: Any) -> NoReturn:
        raise RuntimeError("external feature is disabled in this Cloud component trial")

    search = setup = register = register_method = cancel = _reject


def create_cloud_trial_app() -> FastAPI:
    if deployment_scope() != TRIAL_SCOPE:
        raise RuntimeError("Cloud trial entrypoint requires its explicit deployment scope")
    deadline = trial_deadline(os.environ)
    dsn = os.environ.get("DATABASE_URL", "")
    pepper = os.environ.get("STOREOS_PHONE_HASH_PEPPER", "")
    token = os.environ.get("STOREOS_AGENT_INTERNAL_TOKEN", "")
    if not dsn or len(pepper) < 16 or len(token) < 32:
        raise RuntimeError("Cloud trial requires DB, phone pepper and internal authentication")
    if not os.environ.get("IDENTITY_PLATFORM_PROJECT_ID"):
        raise RuntimeError("Cloud trial requires its real Identity Platform project")
    connect = ServiceConnFactory(dsn)
    signup_connect = WorkspaceProvisioningConnFactory(
        os.environ.get("STOREOS_WORKSPACE_PROVISIONING_DSN", "")
    )
    identity = parts.build_product_identity_resolver()
    user_scope = parts.build_user_scope_resolver()
    provisioning = parts.build_workspace_provisioning_service()
    if identity is None or user_scope is None or provisioning is None:
        raise RuntimeError("Cloud trial identity and workspace assembly is incomplete")
    unavailable = DisabledExternalFeatures()
    onboarding = PostgresOnboardingService(
        connect,
        billing_conn_factory=connect,
        payment_gateway=unavailable,
        map_search=unavailable,
        grace_policy=grace_policy_from_env(),
        phone_pepper=pepper,
    )
    stores = PostgresProductApprovalService(connect)
    app = FastAPI(
        title="Store OS nonlabor Cloud component trial",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.accepting_traffic = True
    exporter = parts.build_trace_exporter()
    app.state.trace_exporter = exporter
    install_drain_handler(app, exporter)
    install_request_hardening(app, logger=_log)
    authorized = make_internal_authorizer(token, None)

    def ready() -> tuple[DependencyStatus, ...]:
        signup_ready = False
        try:
            with signup_connect() as conn:
                signup_ready = provisioning._require_service(conn)
        except Exception:
            _log.warning("Cloud trial workspace DB check failed")
        return (
            DependencyStatus("state_db", parts._postgres_reachable(dsn)),
            DependencyStatus("workspace_bootstrap", signup_ready),
            DependencyStatus("trial_window", datetime.now(UTC) < deadline),
        )

    install_health_routes(app, readiness_probe=ready, authorized=authorized)
    router = create_onboarding_router(
        identity_resolver=identity,
        user_scope_resolver=user_scope,
        provisioning=provisioning,
        service=onboarding,
    )
    for route in router.routes:
        if isinstance(route, APIRoute) and any(
            (method, route.path) in _OPERATIONS for method in route.methods or set()
        ):
            app.router.routes.append(route)

    @app.get("/v1/stores")
    def store_options(request: Request, response: Response) -> dict[str, Any]:
        try:
            actor = resolve_product_identity(request, identity)
            items = stores.list_stores(actor)
        except jwt.InvalidTokenError:
            response.status_code = 401
            return {"status": "unauthorized"}
        except PermissionDenied:
            response.status_code = 403
            return {"status": "forbidden"}
        accessible = {item["id"] for item in items}
        return {
            "status": "ok",
            "items": items,
            "default_store_id": actor.store_id if actor.store_id in accessible else None,
        }

    @app.get("/v1/deployment-scope")
    def scope_status(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse(status_code=401, content={"status": "unauthorized"})
        return {
            "scope": TRIAL_SCOPE,
            "labor_enabled": False,
            "agent_execution_enabled": False,
            "payments_enabled": False,
            "map_search_enabled": False,
            "full_application_qualified": False,
            "expires_at": deadline.isoformat(),
        }

    @app.middleware("http")
    async def scope_gate(request: Request, call_next: Any) -> Any:
        if (request.method, request.url.path) not in _OPERATIONS:
            return JSONResponse(status_code=503, content={"detail": "outside_trial_scope"})
        if request.url.path != "/healthz" and datetime.now(UTC) >= deadline:
            return JSONResponse(status_code=503, content={"detail": "trial_expired"})
        response = await call_next(request)
        response.headers["X-StoreOS-Deployment-Scope"] = TRIAL_SCOPE
        return response

    return app
