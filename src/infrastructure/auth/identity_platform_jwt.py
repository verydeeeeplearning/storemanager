"""Identity Platform ID 토큰 검증 — `supabase_jwt` 의 대체 (PLAN_63 Phase B · D63-01).

## 검증 규칙 (2026-09-04 공식 문서 확인)

- 헤더 `alg` 는 **RS256**, `kid` 는 securetoken x509 목록의 것
- `aud` 는 프로젝트 id, `iss` 는 `https://securetoken.google.com/<projectId>`
- `sub` 는 비어 있지 않은 문자열이며 그것이 사용자 uid(`localId`)다
- `exp` 는 미래, `iat`·`auth_time` 은 과거

## 🔴 `google-auth` 는 issuer 를 검사하지 않는다

`google.oauth2.id_token.verify_firebase_token` → `verify_token` 의 소스를 직접 읽어 확인했다
(설치본 2.55.0). 서명·`iat`·`exp`·`aud` 는 보지만 `iss` 는 보지 않는다. 그래서 issuer 는
**여기서** 본다 — 빠뜨리면 다른 Firebase 프로젝트가 발급한 토큰이 audience 만 맞으면
통과한다.

## 🔒 401 과 503 을 가른다

토큰이 틀린 것은 `jwt.InvalidTokenError` 로 옮겨 `resolve_http_*` 가 **401** 을 내게 하고,
인증서를 못 가져오는 전송 실패(`TransportError`)는 **그대로 올려** 503 이 되게 한다. 둘을
뭉치면 구글 장애 중에 전 사용자에게 *"로그인이 만료됐습니다"* 를 띄우게 되고, 사용자는 다시
로그인해도 같은 화면을 본다([[permanent-block-vs-transient-failure]]).

## 🔒 subject 를 버리지 않는다

`actor_id` 는 subject 에서 파생한 UUID 이고 역방향이 없다(`identity_claims` 머리말).
소속을 벤더에 쓰려면 `localId` 가 필요하므로 user-scope 신원이 subject 를 함께 나른다.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

import jwt
from google.auth import exceptions as google_exceptions
from google.oauth2 import id_token

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.auth.identity_claims import (
    ClaimContractError,
    derive_actor_id,
    read_membership,
)

#: 🔒 **securetoken 인증서 목록**을 쓰는 함수를 이름으로 고정한다. 일반 구글 OAuth 인증서로
#: 검증하면 Identity Platform 토큰은 `kid` 를 못 찾아 전부 거부되고, 그 실패는 "로그인이
#: 안 된다" 로만 보인다.
_DEFAULT_TOKEN_VERIFIER: Final = id_token.verify_firebase_token

#: 토큰 상한. Supabase 검증기와 같은 값이다 — 거대한 입력이 인증서 조회까지 가지 않게 한다.
_MAX_TOKEN_BYTES: Final = 16_384

#: Identity Platform 은 RS256 으로만 서명한다.
_ALLOWED_ALGORITHM: Final = "RS256"

#: `auth_time` 이 미래여도 허용할 시계 오차(초).
_CLOCK_SKEW_SECONDS: Final = 60

TokenVerifier = Callable[[str, str], Mapping[str, Any]]


def identity_platform_issuer(project_id: str) -> str:
    """Identity Platform ID 토큰의 issuer."""
    return f"https://securetoken.google.com/{project_id}"


def _default_token_verifier(token: str, audience: str) -> Mapping[str, Any]:
    from google.auth.transport import requests as google_requests

    return _DEFAULT_TOKEN_VERIFIER(token, google_requests.Request(), audience=audience)


@dataclass
class IdentityPlatformJWTVerifier:
    """Identity Platform ID 토큰 → 제품 신원.

    `token_verifier` 는 시험 이음매다 — 네트워크 없이 계약만 검증한다.
    """

    project_id: str
    token_verifier: TokenVerifier | None = None

    def __post_init__(self) -> None:
        self.project_id = (self.project_id or "").strip()
        if not self.project_id:
            # 🔒 프로젝트 id 가 없으면 audience·issuer 검사가 **무엇과도 비교하지 않는다.**
            raise ValueError("Identity Platform project id is required")
        self._issuer = identity_platform_issuer(self.project_id)
        self._verify = self.token_verifier or _default_token_verifier

    # ── 공통 문 ──────────────────────────────────────────────────────────────

    def _claims(self, token: str) -> Mapping[str, Any]:
        """서명·issuer·audience·시각 검증을 거친 클레임. **두 verify 가 공유하는 유일한 문이다.**

        🔒 user-scope 경로가 이 함수를 우회하면 완화되는 것이 소속 요구 하나가 아니라
        **검증 전체**가 된다.
        """
        cleaned = (token or "").strip()
        if not cleaned or len(cleaned.encode("utf-8")) > _MAX_TOKEN_BYTES:
            raise jwt.InvalidTokenError("missing or oversized access token")

        # 🔒 알고리즘을 **먼저** 본다. `none` 이 섞여 들어올 통로를 서명 검증 이전에 닫는다.
        try:
            algorithm = str(jwt.get_unverified_header(cleaned).get("alg", ""))
        except jwt.PyJWTError as exc:
            raise jwt.InvalidTokenError("access token header is not readable") from exc
        if algorithm != _ALLOWED_ALGORITHM:
            raise jwt.InvalidTokenError("Identity Platform tokens must be signed with RS256")

        try:
            claims = self._verify(cleaned, self.project_id)
        except google_exceptions.TransportError:
            # 🔴 **일시 장애다.** 401 로 접지 않는다 — 그러면 구글 장애가 "로그인 만료" 로
            #    보이고, 사용자는 다시 로그인해도 같은 화면을 본다.
            raise
        except (google_exceptions.GoogleAuthError, ValueError) as exc:
            raise jwt.InvalidTokenError("Identity Platform rejected the access token") from exc

        if str(claims.get("iss") or "") != self._issuer:
            # 🔴 google-auth 가 보지 않는 자리다. 빠뜨리면 다른 Firebase 프로젝트의 토큰이
            #    audience 만 맞으면 통과한다.
            raise jwt.InvalidTokenError("access token issuer is not this project")

        auth_time = claims.get("auth_time")
        if isinstance(auth_time, (int, float)) and auth_time > time.time() + _CLOCK_SKEW_SECONDS:
            raise jwt.InvalidTokenError("access token auth_time is in the future")
        return claims

    def _subject(self, claims: Mapping[str, Any]) -> str:
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.strip():
            raise jwt.InvalidTokenError("subject must be a non-empty string")
        return subject.strip()

    # ── 두 문 ────────────────────────────────────────────────────────────────

    def verify_user_scope(self, token: str) -> UserScopeIdentity:
        """테넌트 소속을 **묻지 않는** 검증 (`23` §2.1 user-scope).

        🔒 완화하는 것은 소속 요구 하나뿐이다 — 서명·issuer·audience 는 `verify` 와 **같은
        경로**를 탄다. 그리고 소속이 있어도 읽지 않는다: 담을 자리를 만들면 그 값이
        tenant-scope 경로로 흘러갈 통로가 생긴다.
        """
        subject = self._subject(self._claims(token))
        return UserScopeIdentity(actor_id=derive_actor_id(subject), subject=subject)

    def verify(self, token: str) -> ProductIdentity:
        claims = self._claims(token)
        subject = self._subject(claims)
        try:
            membership = read_membership(claims)
            actor_id = derive_actor_id(subject)
        except ClaimContractError as exc:
            # 🔴 D63-03 — 소속이 없거나 모양이 틀리면 **거부한다.** 통과시키면 사용자는
            #    로그인에 성공한 채 모든 tenant-scope 호출에서 막히고, 원인이 인증이 아니라
            #    인가로 보여 추적이 어긋난다.
            raise jwt.InvalidTokenError("token carries no sound storeos membership") from exc
        return ProductIdentity(
            tenant_id=membership.tenant_id,
            actor_id=actor_id,
            role=membership.role,  # type: ignore[arg-type]
            store_id=membership.store_id,
        )
