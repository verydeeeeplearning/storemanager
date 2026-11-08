"""Opt-in image/real PG proof; no real JWT issuer, vendor or Agent is simulated."""

import json
import os
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from psycopg.conninfo import make_conninfo
from src.infrastructure.runtime.executable_digest import current_executable_digest

from test.integration.test_managed_postgres_bootstrap import managed_dsn as managed_dsn
from test.integration.test_managed_postgres_bootstrap import managed_schema as managed_schema

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("STOREOS_MANAGED_PG_DSN"), reason="isolated PG opt-in required"
    ),
]

_PROBE = """
import json,os
from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app
from src.infrastructure.runtime.executable_digest import current_executable_digest
with TestClient(create_app()) as c:
    assert c.get('/healthz').status_code==200
    assert c.get('/readyz').status_code==401
    headers={'Authorization':'Bearer '+os.environ['STOREOS_AGENT_INTERNAL_TOKEN']}
    ready=c.get('/readyz',headers=headers)
    assert ready.status_code==200,ready.text
    assert set(ready.json()['checked'])=={'state_db','workspace_bootstrap','trial_window'}
    closed=['/v1/labor/payslips','/v1/attendance/sessions','/v1/schedules',
            '/v1/agent-runtime/catalog','/v1/billing/payment-method']
    for path in closed:
        assert c.post(path,json={}).status_code==503,path
    assert c.get('/v1/stores').status_code==401
    print(json.dumps({'real_db_ready':True,'labor_and_business_execution_closed':True,
        'executable_digest':current_executable_digest(),'identity_acceptance_qualified':False}))
"""


def test_nonlabor_production_image_reads_real_pg_and_rejects_closed_routes(managed_schema):
    image = "codex/storeos-plan76-api:20261105-nonlabor1"
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "prod",
            "STOREOS_DEPLOYMENT_SCOPE": "nonlabor-cloud-trial",
            "STOREOS_TRIAL_EXPIRES_AT": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "DATABASE_URL": make_conninfo(
                os.environ["STOREOS_MANAGED_PG_APP_DSN"], host="host.docker.internal"
            ),
            "STOREOS_WORKSPACE_PROVISIONING_DSN": make_conninfo(
                os.environ["STOREOS_MANAGED_PG_WORKSPACE_DSN"], host="host.docker.internal"
            ),
            "STOREOS_PHONE_HASH_PEPPER": "synthetic-public-test-pepper",
            "STOREOS_AGENT_INTERNAL_TOKEN": "synthetic-public-test-token-at-least-32-characters",
            "IDENTITY_PLATFORM_PROJECT_ID": "synthetic-local-issuer-not-a-real-cloud-project",
            "STOREOS_TRACE_SINK": "none",
        }
    )
    keys = (
        "APP_ENV",
        "STOREOS_DEPLOYMENT_SCOPE",
        "STOREOS_TRIAL_EXPIRES_AT",
        "DATABASE_URL",
        "STOREOS_WORKSPACE_PROVISIONING_DSN",
        "STOREOS_PHONE_HASH_PEPPER",
        "STOREOS_AGENT_INTERNAL_TOKEN",
        "IDENTITY_PLATFORM_PROJECT_ID",
        "STOREOS_TRACE_SINK",
    )
    args = ["docker", "run", "--rm", "--label", "codex.task=plan76-nonlabor-20261105"]
    for key in keys:
        args.extend(["-e", key])
    result = subprocess.run(
        [*args, "--entrypoint", "python", image, "-c", _PROBE],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=90,
    )
    assert result.returncode == 0, result.stderr
    proof = json.loads(result.stdout.splitlines()[-1])
    assert proof["executable_digest"] == current_executable_digest()
    assert proof["real_db_ready"] is True
    assert proof["identity_acceptance_qualified"] is False
