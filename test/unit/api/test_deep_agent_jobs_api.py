from __future__ import annotations

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.deep_agent_jobs import create_deep_agent_job_router

_JOB_ID = "11111111-1111-4111-8111-111111111111"


class _Service:
    def get(self, identity, job_id):
        if identity.role == "staff":
            raise PermissionDenied("manager only")
        if identity.tenant_id != "tenant-a":
            raise KeyError(job_id)
        return {"job_id": job_id, "status": "queued"}

    def cancel(self, identity, job_id):
        if identity.role == "staff":
            raise PermissionDenied("manager only")
        if identity.tenant_id != "tenant-a":
            raise KeyError(job_id)
        if identity.actor_id == "terminal":
            raise InvalidValue("terminal")
        return {"job_id": job_id, "status": "cancelled", "cancelled": True}


def _client() -> TestClient:
    identities = {
        "owner": ProductIdentity("tenant-a", "owner-a", "owner"),
        "staff": ProductIdentity("tenant-a", "staff-a", "staff"),
        "other": ProductIdentity("tenant-b", "owner-b", "owner"),
        "terminal": ProductIdentity("tenant-a", "terminal", "owner"),
    }

    def resolve(token: str):
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown token") from exc

    app = FastAPI()
    app.include_router(
        create_deep_agent_job_router(identity_resolver=resolve, service=_Service())  # type: ignore[arg-type]
    )
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_deep_agent_job_router_auth_rbac_and_tenant_isolation():
    client = _client()
    path = f"/v1/deep-agent-jobs/{_JOB_ID}"

    assert client.get(path).status_code == 401
    assert client.get(path, headers=_auth("unknown")).status_code == 401
    assert client.get(path, headers=_auth("staff")).status_code == 403
    assert client.get(path, headers=_auth("other")).status_code == 404
    read = client.get(path, headers=_auth("owner"))
    assert read.status_code == 200
    assert read.json() == {"job_id": _JOB_ID, "status": "queued"}


def test_deep_agent_job_router_cancel_and_terminal_conflict():
    client = _client()
    path = f"/v1/deep-agent-jobs/{_JOB_ID}/cancel"

    cancelled = client.post(path, headers=_auth("owner"))
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert client.post(path, headers=_auth("terminal")).status_code == 409


def test_deep_agent_job_router_preserves_boundary_error_details():
    path = f"/v1/deep-agent-jobs/{_JOB_ID}"
    unconfigured = FastAPI()
    unconfigured.include_router(
        create_deep_agent_job_router(
            identity_resolver=lambda _token: object(), service=None
        )
    )
    response = TestClient(unconfigured).get(path)
    assert response.status_code == 503
    assert response.json()["detail"] == "Deep Agent jobs are not configured"

    app = FastAPI()
    app.include_router(
        create_deep_agent_job_router(
            identity_resolver=lambda _token: object(), service=_Service()  # type: ignore[arg-type]
        )
    )
    client = TestClient(app)

    assert client.get(path).json()["detail"] == "bearer token required"
    assert (
        client.get(path, headers=_auth("wrong-type")).json()["detail"]
        == "verified identity required"
    )
