from __future__ import annotations

import logging
from types import SimpleNamespace

import jwt
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.auth import resolve_product_identity
from src.infrastructure.api.dashboard import create_dashboard_router


def _request(authorization: str | None) -> Request:
    headers = [] if authorization is None else [(b"authorization", authorization.encode())]
    return Request({"type": "http", "headers": headers})


def test_resolve_product_identity_keeps_the_bearer_boundary_fail_closed() -> None:
    identity = ProductIdentity("tenant-a", "actor-a", "owner")
    tokens: list[str] = []

    def resolve(token: str) -> object:
        tokens.append(token)
        return identity

    assert resolve_product_identity(_request("Bearer verified"), resolve) is identity
    assert tokens == ["verified"]

    for authorization in (None, "", "Basic verified", "Bearer "):
        with pytest.raises(jwt.InvalidTokenError):
            resolve_product_identity(_request(authorization), resolve)
    assert tokens == ["verified"]

    with pytest.raises(jwt.InvalidTokenError):
        resolve_product_identity(_request("Bearer wrong-type"), lambda _token: object())

    for error in (jwt.InvalidTokenError("invalid"), RuntimeError("unavailable")):

        def fail(_token: str, error: Exception = error) -> object:
            raise error

        with pytest.raises(type(error)) as raised:
            resolve_product_identity(_request("Bearer failing"), fail)
        assert raised.value is error


def test_dashboard_keeps_identity_outages_unavailable_and_tokens_out_of_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def unavailable(_token: str) -> object:
        raise RuntimeError("identity backend unavailable")

    app = FastAPI()
    app.include_router(
        create_dashboard_router(
            identity_resolver=unavailable,
            service=SimpleNamespace(overview=lambda *_args, **_kwargs: {}),  # type: ignore[arg-type]
        )
    )
    client = TestClient(app)
    unauthorized = client.get("/v1/dashboard/overview")
    assert (unauthorized.status_code, unauthorized.json()["detail"]) == (401, "unauthorized")

    token = "never-log-this-token"
    with caplog.at_level(logging.ERROR, logger="storeos.api.dashboard"):
        response = client.get(
            "/v1/dashboard/overview", headers={"Authorization": f"Bearer {token}"}
        )

    assert response.status_code == 503
    assert response.json()["detail"] == "identity_verification_unavailable"
    assert "dashboard identity verification unavailable" in caplog.text
    assert token not in caplog.text
