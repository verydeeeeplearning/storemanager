"""Non-mock PLAN_40B BFF proof: route handler -> Uvicorn HTTP -> real PG.

Set STOREOS_REQUIRE_PG=1 and STOREOS_REQUIRE_BFF_PG=1 for a fail-loud gate.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import uvicorn
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_TENANT_A
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"
_NODE_SPEC = "test-support/manager-briefing.pg.integration.test.ts"
_OWNER = "bff-live-owner"
_STORE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


@contextmanager
def _serve(app: Any) -> Iterator[str]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    port = int(sock.getsockname()[1])
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", lifespan="off", access_log=False)
    )
    thread = threading.Thread(
        target=server.run,
        kwargs={"sockets": [sock]},
        name="plan40-bff-fastapi",
        daemon=True,
    )
    thread.start()
    for _ in range(100):
        if server.started:
            break
        if not thread.is_alive():
            raise RuntimeError("temporary FastAPI server stopped during startup")
        time.sleep(0.05)
    else:
        raise RuntimeError("temporary FastAPI server did not start")
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        sock.close()
        if thread.is_alive():
            raise RuntimeError("temporary FastAPI server did not stop")


def test_manager_briefing_crosses_real_bff_http_and_pg(
    app_conn_factory: Any, pg_admin: Any
) -> None:
    pnpm = shutil.which("pnpm")
    if pnpm is None or not (_WEB / "node_modules" / "vitest").exists():
        if os.environ.get("STOREOS_REQUIRE_BFF_PG", "").lower() in {"1", "true", "on"}:
            pytest.fail("STOREOS_REQUIRE_BFF_PG=1 but pnpm/web dependencies are unavailable")
        pytest.skip("web dependencies unavailable; run pnpm install before the BFF+PG gate")

    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'BFF proof')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'BFF store')",
        (_STORE, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, _STORE),
    )
    case_id = str(uuid4())
    change = make_case_change(
        DB_TENANT_A,
        _STORE,
        case_id=case_id,
        source_fingerprint="b" * 64,
        source_ref="bff-pg-proof:1",
    )
    PostgresManagerCaseRepository(app_conn_factory).create(
        replace(change, case=replace(change.case, run_refs=())),
        GucTenantScope(DB_TENANT_A),
        store_id=_STORE,
    )
    identities = {
        "bff-owner-token": ProductIdentity(DB_TENANT_A, _OWNER, "owner", _STORE)
    }
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        manager_service=PostgresManagerService(app_conn_factory),
        plan40_feature_flags=Plan40FeatureFlags({"MANAGER_BRIEFING_READ": True}),
    )

    with _serve(app) as api_url:
        env = {
            **os.environ,
            "STOREOS_BFF_PG_INTEGRATION": "1",
            "STOREOS_BFF_LIVE_API_URL": api_url,
            "STOREOS_BFF_LIVE_STORE_ID": _STORE,
            "STOREOS_BFF_LIVE_CASE_ID": case_id,
        }
        completed = subprocess.run(
            [
                pnpm,
                "--dir",
                str(_WEB),
                "exec",
                "vitest",
                "run",
                _NODE_SPEC,
                "--reporter=verbose",
            ],
            cwd=_ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "returns the exact durable ManagerCase" in completed.stdout
