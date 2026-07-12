from __future__ import annotations

import base64
import json

import jwt
import pytest
from src.infrastructure.auth.supabase_jwt import SupabaseJWTVerifier

_ACTOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "22222222-2222-2222-2222-222222222222"


def _token(alg: str) -> str:
    def enc(value: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    return f"{enc({'alg': alg, 'typ': 'JWT'})}.{enc({'sub': _ACTOR})}.{enc({'sig': 'x'})}"


def test_asymmetric_verified_claims_use_trusted_app_metadata_only():
    verifier = SupabaseJWTVerifier(
        "https://project.supabase.co",
        "publishable",
        asymmetric_decoder=lambda token: {
            "sub": _ACTOR,
            "app_metadata": {"tenant_id": _TENANT, "store_id": _STORE, "role": "owner"},
            "user_metadata": {"tenant_id": "attacker", "role": "hq_admin"},
        },
    )
    identity = verifier.verify(_token("RS256"))
    assert identity.tenant_id == _TENANT
    assert identity.role == "owner"
    assert identity.store_id == _STORE


def test_legacy_token_is_validated_by_auth_server_adapter():
    verifier = SupabaseJWTVerifier(
        "https://project.supabase.co",
        "publishable",
        legacy_validator=lambda token: {
            "sub": _ACTOR,
            "app_metadata": {"tenant_id": _TENANT, "role": "staff"},
        },
    )
    assert verifier.verify(_token("HS256")).role == "staff"


def test_user_metadata_cannot_authorize():
    verifier = SupabaseJWTVerifier(
        "https://project.supabase.co",
        "publishable",
        asymmetric_decoder=lambda token: {
            "sub": _ACTOR,
            "user_metadata": {"tenant_id": _TENANT, "role": "owner"},
        },
    )
    with pytest.raises(jwt.InvalidTokenError):
        verifier.verify(_token("ES256"))


def test_invalid_store_scope_is_rejected():
    verifier = SupabaseJWTVerifier(
        "https://project.supabase.co",
        "publishable",
        asymmetric_decoder=lambda token: {
            "sub": _ACTOR,
            "app_metadata": {"tenant_id": _TENANT, "store_id": "not-a-uuid", "role": "owner"},
        },
    )
    with pytest.raises(jwt.InvalidTokenError):
        verifier.verify(_token("RS256"))
