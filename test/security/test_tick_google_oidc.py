from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from src.infrastructure.api.worker_main import create_worker_app
from src.infrastructure.security.google_oidc import GoogleOIDCTokenVerifier

pytestmark = [pytest.mark.security]


def _claims(**overrides: Any) -> dict[str, object]:
    values: dict[str, object] = {
        "iss": "https://accounts.google.com",
        "aud": "https://store-os.internal/tick",
        "email": "scheduler@store-os-prod.iam.gserviceaccount.com",
        "email_verified": True,
        "sub": "1029384756",
    }
    values.update(overrides)
    return values


def _verifier(claims: dict[str, object]) -> GoogleOIDCTokenVerifier:
    def verify(token: str, request: object, audience: str) -> dict[str, object]:
        del token, request, audience
        return claims

    return GoogleOIDCTokenVerifier(
        audience="https://store-os.internal/tick",
        service_account="scheduler@store-os-prod.iam.gserviceaccount.com",
        verify_token=verify,  # type: ignore[arg-type]
    )


def test_google_oidc_verifier_accepts_only_exact_scheduler_identity() -> None:
    assert _verifier(_claims())("signed-token")
    assert not _verifier(_claims(aud="https://other.internal/tick"))("signed-token")
    assert not _verifier(_claims(email="other@store-os-prod.iam.gserviceaccount.com"))(
        "signed-token"
    )
    assert not _verifier(_claims(email_verified=False))("signed-token")
    assert not _verifier(_claims(iss="attacker.example"))("signed-token")
    assert not _verifier(_claims(sub=""))("signed-token")


def test_google_oidc_verifier_fails_closed_on_jwk_or_transport_error() -> None:
    def unavailable(token: str, request: object, audience: str) -> dict[str, object]:
        del token, request, audience
        raise RuntimeError("JWK endpoint unavailable")

    verifier = GoogleOIDCTokenVerifier(
        audience="https://store-os.internal/tick",
        service_account="scheduler@store-os-prod.iam.gserviceaccount.com",
        verify_token=unavailable,  # type: ignore[arg-type]
    )
    assert not verifier("signed-token")
    assert not verifier("")


@pytest.mark.parametrize(
    ("audience", "account"),
    [
        ("http://store-os.internal/tick", "scheduler@p.iam.gserviceaccount.com"),
        ("https://store-os.internal/tick", "owner@example.com"),
    ],
)
def test_google_oidc_configuration_rejects_unsafe_values(audience: str, account: str) -> None:
    with pytest.raises(ValueError):
        GoogleOIDCTokenVerifier(audience=audience, service_account=account)


def test_tick_route_uses_oidc_verifier_and_fails_closed() -> None:
    calls: list[str] = []

    def verify(token: str) -> bool:
        calls.append(token)
        return token == "scheduler-token"

    app = create_worker_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {"errors": [], "advanced": []},
        tick_token_verifier=verify,
    )
    client = TestClient(app)

    assert client.post("/tick").status_code == 401
    assert client.post("/tick", headers={"Authorization": "Bearer wrong"}).status_code == 401
    response = client.post("/tick", headers={"Authorization": "Bearer scheduler-token"})

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert calls == ["", "wrong", "scheduler-token"]


def test_tick_route_rejects_ambiguous_auth_configuration() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        create_worker_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {"errors": []},
            tick_secret="shared",
            tick_token_verifier=lambda _token: True,
        )
