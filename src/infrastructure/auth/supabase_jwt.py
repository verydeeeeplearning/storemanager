"""Supabase access-token verifier: asymmetric JWKS first, legacy HS256 via Auth server."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import jwt

from src.application.use_cases.product_actions import ProductIdentity

ClaimsDecoder = Callable[[str], Mapping[str, Any]]
LegacyValidator = Callable[[str], Mapping[str, Any]]
_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff", "auditor"})


@dataclass
class SupabaseJWTVerifier:
    project_url: str
    publishable_key: str
    asymmetric_decoder: ClaimsDecoder | None = None
    legacy_validator: LegacyValidator | None = None

    def __post_init__(self) -> None:
        self.project_url = self.project_url.rstrip("/")
        if not self.project_url.startswith("https://") or not self.publishable_key:
            raise ValueError("Supabase URL(https) and publishable key are required")
        self._issuer = f"{self.project_url}/auth/v1"
        self._jwks = jwt.PyJWKClient(f"{self._issuer}/.well-known/jwks.json", cache_jwk_set=True)

    def _decode_asymmetric(self, token: str) -> Mapping[str, Any]:
        if self.asymmetric_decoder is not None:
            return self.asymmetric_decoder(token)
        header = jwt.get_unverified_header(token)
        algorithm = str(header.get("alg", ""))
        if algorithm not in {"ES256", "RS256"}:
            raise jwt.InvalidAlgorithmError("unsupported asymmetric JWT algorithm")
        signing_key = self._jwks.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=[algorithm],
            audience="authenticated",
            issuer=self._issuer,
            options={"require": ["exp", "iss", "sub"]},
        )

    def _validate_legacy(self, token: str) -> Mapping[str, Any]:
        if self.legacy_validator is not None:
            return self.legacy_validator(token)
        response = httpx.get(
            f"{self._issuer}/user",
            headers={"apikey": self.publishable_key, "Authorization": f"Bearer {token}"},
            timeout=5.0,
        )
        if response.status_code != 200:
            raise jwt.InvalidTokenError("Supabase Auth rejected legacy access token")
        user = response.json()
        return {
            "sub": user.get("id"),
            "app_metadata": user.get("app_metadata") or {},
        }

    def verify(self, token: str) -> ProductIdentity:
        if not token or len(token) > 16_384:
            raise jwt.InvalidTokenError("missing or oversized access token")
        algorithm = str(jwt.get_unverified_header(token).get("alg", ""))
        claims = (
            self._validate_legacy(token)
            if algorithm == "HS256"
            else self._decode_asymmetric(token)
        )
        app_metadata = claims.get("app_metadata")
        if not isinstance(app_metadata, Mapping):
            raise jwt.InvalidTokenError("trusted app_metadata is required")
        actor_id = str(claims.get("sub") or "")
        tenant_id = str(app_metadata.get("tenant_id") or "")
        role = str(app_metadata.get("role") or "")
        store_id = str(app_metadata.get("store_id") or "") or None
        try:
            actor_id = str(UUID(actor_id))
            tenant_id = str(UUID(tenant_id))
            if store_id is not None:
                store_id = str(UUID(store_id))
        except ValueError as exc:
            raise jwt.InvalidTokenError("subject and app_metadata.tenant_id must be UUIDs") from exc
        if role not in _ROLES:
            raise jwt.InvalidTokenError("app_metadata.role is not allowed")
        return ProductIdentity(
            tenant_id=tenant_id,
            actor_id=actor_id,
            role=role,  # type: ignore[arg-type]
            store_id=store_id,
        )
