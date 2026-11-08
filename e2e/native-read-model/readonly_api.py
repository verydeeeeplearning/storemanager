"""Read an existing synthetic DEV Case through real API/RLS; never run a worker or model.

Authentication and onboarding bootstrap are synthetic. Case/events use the production router
and repository through a GET-only allowlist. Production membership reads acquire row locks.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from uuid import UUID

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))


def main() -> None:
    import psycopg
    import uvicorn
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from scripts.dev.run_manager_demo import enable_manager_demo
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.manager import PostgresManagerService, create_manager_router
    from src.infrastructure.composition.parts import manager_next_check_consumer
    from src.infrastructure.persistence.manager_operational_results import (
        PostgresManagerOperationalResults,
    )

    case_id = str(UUID(os.environ["STOREOS_NATIVE_READ_CASE_ID"]))
    dsn = "postgresql://app:app@127.0.0.1:55570/storeos_dev"
    os.environ.update(
        {
            "APP_ENV": "dev",
            "STOREOS_TRACE_SINK": "none",
            "STOREOS_DECISION_MODE": "off",
            "DATABASE_URL": dsn,
        }
    )
    enable_manager_demo()

    def connect():
        return psycopg.connect(dsn)

    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
    service = PostgresManagerService(
        connect,
        next_check_consumer=manager_next_check_consumer,
        operational_results=PostgresManagerOperationalResults(connect),
    )
    assert service.case_detail(owner, case_id).case.store_id == DEV_STORE_ID
    app = FastAPI()
    app.include_router(create_manager_router(identity_resolver=lambda _: owner, service=service))

    @app.middleware("http")
    async def read_only_scope(request: Request, call_next):
        if request.method not in {"GET", "HEAD"}:
            return JSONResponse({"detail": "read_only_evaluation"}, status_code=405)
        path = request.url.path
        if path == "/health":
            return JSONResponse(
                {
                    "ready": True,
                    "worker": False,
                    "models": False,
                    "case_id": case_id,
                    "case_source": "actual_dev_read_only_api",
                    "auth_and_onboarding_bootstrap": "synthetic",
                }
            )
        if path == "/v1/onboarding/status":
            return JSONResponse(
                {
                    "workspaceState": "ONBOARDING_ACTIVE",
                    "ddayAt": "2026-10-01T00:00:00+09:00",
                    "daysRemaining": 0,
                    "billing": {"state": "PAYMENT_ACTIVE", "billableStores": 1},
                    "stores": [
                        {
                            "id": DEV_STORE_ID,
                            "name": "L45 합성 매장",
                            "address": "합성 주소",
                            "mapState": "MATCH_CONFIRMED",
                            "onboardingState": "STORE_ACTIVE",
                            "mapPlaceRef": "synthetic-place",
                            "candidates": [],
                        }
                    ],
                }
            )
        if path not in {f"/v1/manager/cases/{case_id}", f"/v1/manager/cases/{case_id}/events"}:
            return JSONResponse({"detail": "outside_evaluation_scope"}, status_code=404)
        return await call_next(request)

    uvicorn.run(app, host="127.0.0.1", port=33282, lifespan="off", log_level="warning")


if __name__ == "__main__":
    main()
