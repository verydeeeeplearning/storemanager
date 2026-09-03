"""Supabase access-token verifier: asymmetric JWKS first, legacy HS256 via Auth server."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import jwt

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity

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

    def _claims(self, token: str) -> Mapping[str, Any]:
        """서명·issuer·audience 검증을 거친 클레임. **두 verify 가 공유하는 유일한 문이다.**

        🔒 user-scope 경로가 이 함수를 우회하면 완화되는 것이 `tenant_id` 요구 하나가
        아니라 **검증 전체**가 된다. 공유해야 `alg: none` 같은 것이 한쪽으로만 새지 않는다.
        """
        if not token or len(token) > 16_384:
            raise jwt.InvalidTokenError("missing or oversized access token")
        algorithm = str(jwt.get_unverified_header(token).get("alg", ""))
        return (
            self._validate_legacy(token) if algorithm == "HS256" else self._decode_asymmetric(token)
        )

    def verify_user_scope(self, token: str) -> UserScopeIdentity:
        """테넌트 소속을 **묻지 않는** 검증 (`23` §2.1 user-scope).

        🔒 완화하는 것은 `app_metadata.tenant_id` 요구 하나뿐이다 — 서명·issuer·audience
        는 `verify` 와 **같은 경로**를 탄다. 그리고 `app_metadata` 를 읽지 않는다:
        읽을 이유가 없고, 읽으면 반환 타입에 담을 자리를 만들고 싶어진다.

        이미 테넌트가 있는 사용자가 불러도 정상이다(프로비저닝은 멱등이다).
        """
        claims = self._claims(token)
        try:
            actor_id = str(UUID(str(claims.get("sub") or "")))
        except ValueError as exc:
            raise jwt.InvalidTokenError("subject must be a UUID") from exc
        # 🔴 Supabase 에서는 공급자 계정 id 와 `users.id` 가 **같은 값**이다 — 그쪽 사용자
        #    id 가 UUID 라서 그렇다. 두 필드에 같은 값을 넣는 것이 그 사실의 정확한 표현이고,
        #    Identity Platform 으로 옮기면 둘이 갈라진다(`UserScopeIdentity` docstring).
        return UserScopeIdentity(actor_id=actor_id, subject=actor_id)

    def verify(self, token: str) -> ProductIdentity:
        claims = self._claims(token)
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
