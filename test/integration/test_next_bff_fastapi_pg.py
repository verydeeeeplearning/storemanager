"""Non-mock PLAN_40B BFF proof: web server loader -> Uvicorn HTTP -> real PG.

p8e2(2026-10-11): BFF route `GET /api/manager/briefing` was removed by user decision, so the two
vitest specs now drive the server loader `loadManagerBriefing` (and the shared `proxyManagerGet`
that raises the three degraded signals) instead of the route handler.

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

import jwt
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
_DEGRADED_SPEC = "test-support/manager-degraded.pg.integration.test.ts"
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


def _require_pnpm() -> str:
    pnpm = shutil.which("pnpm")
    if pnpm is None or not (_WEB / "node_modules" / "vitest").exists():
        if os.environ.get("STOREOS_REQUIRE_BFF_PG", "").lower() in {"1", "true", "on"}:
            pytest.fail("STOREOS_REQUIRE_BFF_PG=1 but pnpm/web dependencies are unavailable")
        pytest.skip("web dependencies unavailable; run pnpm install before the BFF+PG gate")
    return pnpm


def _seed_owner(pg_admin: Any) -> None:
    """Tenant/store/membership only; a missing membership answers 403, not an empty page."""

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


def _run_node_spec(pnpm: str, spec: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [pnpm, "--dir", str(_WEB), "exec", "vitest", "run", spec, "--reporter=verbose"],
        cwd=_ROOT,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )


def _closed_port_url() -> str:
    """Bind then release a port so nothing is listening — connection refused, not a timeout."""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{int(probe.getsockname()[1])}"


def test_manager_briefing_crosses_real_bff_http_and_pg(
    app_conn_factory: Any, pg_admin: Any
) -> None:
    pnpm = _require_pnpm()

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
    identities = {"bff-owner-token": ProductIdentity(DB_TENANT_A, _OWNER, "owner", _STORE)}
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


def test_degraded_paths_stay_three_distinct_signals(app_conn_factory: Any, pg_admin: Any) -> None:
    """플래그 off(503) · 위조 토큰(401) · 연결 실패(502) 가 서로 구분되는가 (M6.2 · D-7).

    🔒 셋을 한 덩어리로 접으면 **영구 차단에 재시도를 권하게 된다.** 502 가 나머지 둘과
       섞이면 배선이 끊긴 것과 살아 있는 것을 구별할 수 없다 — `AGENTS.md` §C 의 표가
       바로 그 구분을 요구한다.

    인접한 happy-path 테스트가 `getVerifiedIdentity` 를 스텁하므로, 브라우저→BFF 구간의
    인증은 여기서도 대상이 아니다. 여기서 실제로 도는 것은 **BFF→FastAPI** 구간이다.
    """

    pnpm = _require_pnpm()
    _seed_owner(pg_admin)

    identities = {"bff-owner-token": ProductIdentity(DB_TENANT_A, _OWNER, "owner", _STORE)}

    def resolver(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            # 실 배포에서 위조 토큰이 밟는 경로와 같은 예외여야 401 로 번역된다.
            raise jwt.InvalidTokenError("forged token") from exc

    def build(flags: Plan40FeatureFlags) -> Any:
        return create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=resolver,
            manager_service=PostgresManagerService(app_conn_factory),
            plan40_feature_flags=flags,
        )

    live = build(Plan40FeatureFlags({"MANAGER_BRIEFING_READ": True}))
    gated = build(Plan40FeatureFlags({}))

    with _serve(live) as live_url, _serve(gated) as gated_url:
        completed = _run_node_spec(
            pnpm,
            _DEGRADED_SPEC,
            {
                "STOREOS_BFF_DEGRADED_INTEGRATION": "1",
                "STOREOS_BFF_LIVE_API_URL": live_url,
                "STOREOS_BFF_GATED_API_URL": gated_url,
                "STOREOS_BFF_DEAD_API_URL": _closed_port_url(),
                "STOREOS_BFF_LIVE_STORE_ID": _STORE,
            },
        )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    for signal in ("플래그 off", "위조 토큰", "연결 실패"):
        assert signal in completed.stdout, completed.stdout
