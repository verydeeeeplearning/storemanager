"""Fail-closed Google OIDC verification for the private Cloud Scheduler tick route."""

from __future__ import annotations

import hmac
import logging
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlparse

from google.auth.transport.requests import Request
from google.oauth2 import id_token

_log = logging.getLogger("storeos.security.google_oidc")

TokenClaims = Mapping[str, Any]
TokenVerifier = Callable[[str, Request, str], TokenClaims]

_GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})


class GoogleOIDCTokenVerifier:
    """Verify signature, audience and the exact Scheduler service-account identity.

    Cloud Run IAM remains the first boundary. This verifier is the application-side
    boundary and deliberately accepts no user token, access token, or arbitrary Google
    service account.
    """

    def __init__(
        self,
        *,
        audience: str,
        service_account: str,
        verify_token: TokenVerifier | None = None,
        request: Request | None = None,
    ) -> None:
        parsed = urlparse(audience)
        if parsed.scheme != "https" or not parsed.netloc or parsed.fragment:
            raise ValueError("tick OIDC audience must be an absolute HTTPS URL")
        normalized_account = service_account.strip().lower()
        if (
            not normalized_account.endswith(".iam.gserviceaccount.com")
            or "@" not in normalized_account
        ):
            raise ValueError("tick OIDC service account must be a Google service-account email")
        self._audience = audience
        self._service_account = normalized_account
        self._verify = verify_token or id_token.verify_oauth2_token
        self._request = request or Request()

    def __call__(self, token: str) -> bool:
        if not token or len(token) > 16_384:
            return False
        try:
            claims = self._verify(token, self._request, self._audience)
        except Exception as exc:  # noqa: BLE001 -- any verifier/network/JWK failure is authentication failure
            # fail-closed 유지 + 원인 타입만 로깅(토큰/클레임은 절대 로깅 금지) — 진단 #18.
            _log.warning("tick OIDC verification failed (%s)", type(exc).__name__)
            return False
        issuer = claims.get("iss")
        audience = claims.get("aud")
        email = claims.get("email")
        subject = claims.get("sub")
        return bool(
            issuer in _GOOGLE_ISSUERS
            and isinstance(audience, str)
            and hmac.compare_digest(audience, self._audience)
            and isinstance(email, str)
            and hmac.compare_digest(email.lower(), self._service_account)
            and claims.get("email_verified") is True
            and isinstance(subject, str)
            and subject
        )
