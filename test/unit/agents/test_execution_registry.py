from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.registry import ExecutionRegistry
from src.infrastructure.api.agent_executions import create_agent_execution_router
from src.infrastructure.evaluation.replay_auth import decode_grant, encode_grant

from test.unit.agents.test_execution_authority import setup as setup
from test.unit.agents.test_execution_service import service

pytestmark = pytest.mark.security


def registry(setup):
    svc, native, record = service(setup)
    who = ProductIdentity(record.tenant_id, record.actor_id, "owner")
    reg = ExecutionRegistry(
        key=b"synthetic-p3-key-32-bytes-only!!",
        services=lambda tenant, actor: svc,
        identity=lambda text: who if text == "verified" else None,
        service_token=lambda text: text == "internal-only",
        clock=svc.authority.clock,
    )
    return reg, svc, native, record


def test_forged_signature_is_rejected_before_consume(setup):
    authority, ledger, record, _ = setup
    op = authority.issue(record, "start", {"input": {}})
    forged = encode_grant(replace(decode_grant(op.token), actor_id=str(uuid4())))
    with pytest.raises(PermissionDenied):
        authority.verify(forged)
    assert not ledger.operation(op.operation_id).consumed


def test_persistent_consumption_has_one_winner_under_concurrency(setup):
    authority, ledger, record, _ = setup
    op = authority.issue(record, "start", {"input": {}})
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: ledger.consume(op.operation_id, None), range(12)))
    assert sum(results) == 1


def test_resume_cannot_replace_authority_fingerprint(setup):
    _, ledger, record, _ = setup
    with pytest.raises(PermissionDenied):
        ledger.advance(replace(record, authority_sha256="changed", run_version=2))


def test_read_identity_is_separate_from_operation_and_internal_service(setup):
    reg, svc, native, record = registry(setup)
    app = FastAPI()
    app.include_router(create_agent_execution_router(registry=reg))
    client = TestClient(app)
    path = "/v1/manager/agent-executions"
    assert (
        client.post(
            path + "/internal/authority",
            json={
                "mode": "current",
                "run_id": record.run_id,
                "tenant_id": record.tenant_id,
                "actor_id": record.actor_id,
            },
        ).status_code
        == 401
    )
    assert (
        client.post(
            path,
            headers={"authorization": "Bearer verified", "idempotency-key": "client-key"},
            json={"source_run_id": record.run_id, "input": {}},
        ).status_code
        == 422
    )
    read = reg.authenticate(record.run_id, ticket=None, bearer="verified")
    assert read["operation_ref"] is None and read["action"] == "read"
    with pytest.raises(PermissionDenied):
        reg.authenticate(record.run_id, ticket=None, bearer="forged")
    assert not native.created


def test_unconfigured_api_is_closed(setup):
    _, _, record, _ = setup
    app = FastAPI()
    app.include_router(create_agent_execution_router(registry=None))
    client = TestClient(app)
    assert client.get("/v1/manager/agent-executions/" + record.run_id).status_code == 503


@pytest.mark.parametrize("enabled", [False, True])
def test_actual_api_uses_its_own_default_off_execution_flag(setup, enabled):
    from src.infrastructure.api.feature_flags import Plan40FeatureFlags
    from src.infrastructure.api.main import create_app

    reg, svc, native, record = registry(setup)
    app = create_app(
        readiness_probe=lambda: [],
        agent_execution_registry=reg,
        plan40_feature_flags=Plan40FeatureFlags({"AGENT_REMOTE_EXECUTION": enabled}),
    )
    result = TestClient(app).get(
        "/v1/manager/agent-executions/" + record.run_id,
        headers={"authorization": "Bearer verified"},
    )
    assert result.status_code == (200 if enabled else 503), result.text
    if not enabled:
        assert result.json()["featureFlag"] == "AGENT_REMOTE_EXECUTION"
