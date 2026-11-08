"""Identity Platform ID 토큰 검증 (PLAN_63 Phase B · D63-01·D63-03).

## 무엇을 고정하는가

Firebase/Identity Platform 이 문서로 정한 검증 규칙 그대로다(2026-09-04 공식 문서 확인):

- 헤더 `alg` 는 **RS256** 이고 `kid` 는 securetoken x509 목록의 것이어야 한다
- `aud` 는 프로젝트 id, `iss` 는 `https://securetoken.google.com/<projectId>`
- `sub` 는 비어 있지 않은 문자열이며 그것이 사용자 uid 다
- `exp` 는 미래, `iat`·`auth_time` 은 과거

🔴 **`google-auth` 는 issuer 를 검사하지 않는다**(`verify_firebase_token` → `verify_token`
소스 확인). audience 와 서명·시각만 본다. 그래서 issuer 는 **우리가** 본다 — 빠뜨리면 다른
Firebase 프로젝트가 발급한 토큰이 audience 만 맞으면 통과한다.

🔒 **401 과 503 을 가른다.** 토큰이 틀린 것은 `jwt.InvalidTokenError`(→401)이고, 인증서를
못 가져오는 것은 전송 실패(→503)다. 둘을 뭉치면 구글 장애 중에 전 사용자에게 *"로그인이
만료됐습니다"* 를 띄우고, 사용자는 다시 로그인해도 같은 화면을 본다.
"""

from __future__ import annotations

import base64
import json
import time
from typing import Any

import jwt
import pytest
from google.auth import exceptions as google_exceptions
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.auth.identity_claims import CLAIM_NAMESPACE, derive_actor_id
from src.infrastructure.auth.identity_platform_jwt import (
    IdentityPlatformJWTVerifier,
    identity_platform_issuer,
)

_PROJECT = "test-project"
_SUBJECT = "kR3nQ0pLm9XcVb2As5Df7Gh1Jk4Z"
_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "22222222-2222-2222-2222-222222222222"


def _token(alg: str = "RS256") -> str:
    def enc(value: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    return (
        f"{enc({'alg': alg, 'typ': 'JWT', 'kid': 'k1'})}.{enc({'sub': _SUBJECT})}.{enc({'s': 'x'})}"
    )


def _claims(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "sub": _SUBJECT,
        "aud": _PROJECT,
        "iss": identity_platform_issuer(_PROJECT),
        "auth_time": int(time.time()) - 30,
        CLAIM_NAMESPACE: {"tenant_id": _TENANT, "role": "owner", "store_id": _STORE},
    }
    base.update(overrides)
    return base


def _verifier(claims: dict[str, Any] | None = None, **kwargs: Any) -> IdentityPlatformJWTVerifier:
    payload = _claims() if claims is None else claims
    return IdentityPlatformJWTVerifier(
        project_id=_PROJECT, token_verifier=lambda token, audience: payload, **kwargs
    )


# ── 성립하는 경우 ─────────────────────────────────────────────────────────────


def test_a_sound_token_becomes_a_product_identity() -> None:
    identity = _verifier().verify(_token())
    assert isinstance(identity, ProductIdentity)
    assert identity.tenant_id == _TENANT
    assert identity.role == "owner"
    assert identity.store_id == _STORE


def test_the_actor_id_is_derived_from_the_subject_not_taken_raw() -> None:
    """🔴 `localId` 는 UUID 가 아니다. 그대로 쓰면 `users.id`(uuid) 삽입이 실패한다."""
    identity = _verifier().verify(_token())
    assert identity.actor_id == derive_actor_id(_SUBJECT)
    assert identity.actor_id != _SUBJECT


def test_a_tenantless_token_still_passes_the_user_scope_door() -> None:
    """가입 직후에는 소속이 아직 없다 — 그 경로가 존재하는 이유다(PLAN_49 M1.1)."""
    identity = _verifier(_claims(**{CLAIM_NAMESPACE: None})).verify_user_scope(_token())
    assert isinstance(identity, UserScopeIdentity)
    assert identity.actor_id == derive_actor_id(_SUBJECT)


def test_the_user_scope_identity_carries_the_vendor_subject() -> None:
    """🔴 **파생은 역방향이 없다.** 벤더에 소속을 쓰려면 `localId` 가 필요한데 UUID 에서는
    되찾을 수 없다. 그래서 subject 가 호출 지점까지 함께 흘러야 한다."""
    identity = _verifier(_claims(**{CLAIM_NAMESPACE: None})).verify_user_scope(_token())
    assert identity.subject == _SUBJECT


def test_the_user_scope_door_does_not_read_the_membership() -> None:
    """🔒 완화되는 것은 소속 요구 하나뿐이다 — 소속이 있어도 담아 나르지 않는다.
    담을 자리를 만들면 그 값이 tenant-scope 경로로 흘러갈 통로가 생긴다."""
    identity = _verifier().verify_user_scope(_token())
    assert not hasattr(identity, "tenant_id")


# ── 거부하는 경우 ─────────────────────────────────────────────────────────────


def test_a_token_from_another_firebase_project_is_refused() -> None:
    """🔴 **google-auth 가 issuer 를 안 본다.** 이 단언이 그 공백을 메운다 — 빠뜨리면 다른
    프로젝트가 발급한 토큰이 audience 만 맞으면 통과한다."""
    other = _claims(iss=identity_platform_issuer("someone-elses-project"))
    with pytest.raises(jwt.InvalidTokenError):
        _verifier(other).verify(_token())


@pytest.mark.parametrize("alg", ["none", "HS256", "ES256", ""])
def test_only_rs256_is_accepted(alg: str) -> None:
    """🔒 Identity Platform 은 RS256 으로만 서명한다. 다른 알고리즘을 받아 주면 `none` 이
    섞여 들어올 통로가 생기고, 그 통로는 **서명 검증 자체를 건너뛴다.**"""
    with pytest.raises(jwt.InvalidTokenError):
        _verifier().verify(_token(alg))


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param(_claims(sub=""), id="empty-subject"),
        pytest.param(_claims(sub=None), id="null-subject"),
        pytest.param(_claims(iss="https://evil.example/test-project"), id="wrong-issuer-host"),
        pytest.param(_claims(iss=""), id="no-issuer"),
    ],
)
def test_a_malformed_token_is_a_401_not_a_503(claims: dict[str, Any]) -> None:
    with pytest.raises(jwt.InvalidTokenError):
        _verifier(claims).verify(_token())


def test_a_future_auth_time_is_a_401_not_a_503() -> None:
    # 전체 검사가 길어져도 수집 시각의 미래 값이 과거로 바뀌지 않게 한다.
    claims = _claims(auth_time=int(time.time()) + 3600)
    with pytest.raises(jwt.InvalidTokenError):
        _verifier(claims).verify(_token())


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param(_claims(**{CLAIM_NAMESPACE: None}), id="no-membership"),
        pytest.param(
            _claims(**{CLAIM_NAMESPACE: {"tenant_id": _TENANT, "role": "root"}}),
            id="unknown-role",
        ),
        pytest.param(
            {
                **_claims(),
                "app_metadata": {"tenant_id": _TENANT, "role": "owner"},
                CLAIM_NAMESPACE: None,
            },
            id="supabase-shape-only",
        ),
    ],
)
def test_a_token_without_a_sound_membership_cannot_be_a_product_identity(
    claims: dict[str, Any],
) -> None:
    """🔴 D63-03 — 역할이 빈 토큰은 **거부한다.** 통과시키면 사용자는 로그인에 성공한 채
    모든 tenant-scope 호출에서 막히고, 원인이 인가로 보여 추적이 어긋난다."""
    with pytest.raises(jwt.InvalidTokenError):
        _verifier(claims).verify(_token())


@pytest.mark.parametrize("token", ["", "   ", "x" * 16_385])
def test_an_absent_or_oversized_token_never_reaches_the_vendor(token: str) -> None:
    calls: list[str] = []

    def _record(token: str, audience: str) -> dict[str, Any]:
        calls.append(token)
        return _claims()

    verifier = IdentityPlatformJWTVerifier(project_id=_PROJECT, token_verifier=_record)
    with pytest.raises(jwt.InvalidTokenError):
        verifier.verify(token)
    assert calls == [], "빈/거대 토큰이 인증서 조회까지 나갔다"


def test_a_rejected_signature_is_a_401() -> None:
    """google-auth 는 서명 불일치를 `ValueError` 계열로 올린다 — 401 로 옮긴다."""

    def _reject(token: str, audience: str) -> dict[str, Any]:
        raise google_exceptions.MalformedError("Could not verify token signature.")

    verifier = IdentityPlatformJWTVerifier(project_id=_PROJECT, token_verifier=_reject)
    with pytest.raises(jwt.InvalidTokenError):
        verifier.verify(_token())


def test_a_certificate_fetch_failure_is_not_a_401() -> None:
    """🔴 **영구 차단과 일시 장애를 가른다.** 인증서를 못 가져온 것을 401 로 접으면 구글
    장애 중에 전 사용자에게 *"로그인이 만료됐습니다"* 를 띄우고, 다시 로그인해도 같은
    화면이 나온다. 전송 실패는 그대로 올려 `resolve_http_*` 가 503 으로 옮기게 한다."""

    def _outage(token: str, audience: str) -> dict[str, Any]:
        raise google_exceptions.TransportError("certs endpoint unreachable")

    verifier = IdentityPlatformJWTVerifier(project_id=_PROJECT, token_verifier=_outage)
    with pytest.raises(google_exceptions.TransportError):
        verifier.verify(_token())
    assert not isinstance(google_exceptions.TransportError("x"), jwt.InvalidTokenError)


# ── 설정 ──────────────────────────────────────────────────────────────────────


def test_a_verifier_without_a_project_refuses_to_exist() -> None:
    """🔒 프로젝트 id 가 없으면 audience·issuer 검사가 **무엇과도 비교하지 않는다.**"""
    for empty in ("", "   "):
        with pytest.raises(ValueError):
            IdentityPlatformJWTVerifier(project_id=empty)


def test_the_issuer_is_built_from_the_project_id() -> None:
    assert identity_platform_issuer(_PROJECT) == f"https://securetoken.google.com/{_PROJECT}"


def test_the_default_verifier_is_the_firebase_one() -> None:
    """🔒 기본 경로가 **securetoken 인증서 목록**을 쓰는지 고정한다. 일반 구글 OAuth 인증서
    (`oauth2/v1/certs`)로 검증하면 Identity Platform 토큰은 kid 를 못 찾아 전부 거부되고,
    그 실패는 "로그인이 안 된다" 로만 보인다."""
    from google.oauth2 import id_token
    from src.infrastructure.auth import identity_platform_jwt as module

    assert module._DEFAULT_TOKEN_VERIFIER is id_token.verify_firebase_token
    assert (
        id_token._GOOGLE_APIS_CERTS_URL
        == "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
    )


def test_an_expired_token_is_a_401() -> None:
    """만료 판정은 google-auth 가 `ValueError` 로 올린다(PLAN_68C Q02 2-b). 서명 불일치와
    같은 401 경로이지만, 만료가 503 이나 통과로 바뀌는 회귀를 이름으로 고정한다."""

    def _expired(token: str, audience: str) -> dict[str, Any]:
        raise ValueError("Token expired, 1759550400 < 1759554000")

    verifier = IdentityPlatformJWTVerifier(project_id=_PROJECT, token_verifier=_expired)
    with pytest.raises(jwt.InvalidTokenError):
        verifier.verify(_token())
