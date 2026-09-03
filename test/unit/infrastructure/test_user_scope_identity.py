"""user-scope 인증 경로의 격리 불변식 (PLAN_49 M1.1 · `23` §2.1).

`POST /v1/onboarding/workspaces/provisional` 은 **테넌트가 생기기 전에** 불린다.
그래서 `app_metadata.tenant_id` 를 요구하는 기존 검증 경로로는 닿을 수 없다.

🔒 이 완화가 tenant 우회 통로가 되지 않도록 PLAN_49 가 정한 불변식 I-1·I-2·I-4 를
여기서 고정한다(I-3 호출처 유일성은 `test/unit/api/test_user_scope_call_sites.py`).

**완화하는 것은 `tenant_id` 요구 하나뿐이다** — 서명·issuer·audience 검증은 동일한
decode 경로를 그대로 쓴다. 그것까지 느슨해지면 "테넌트 없는 사용자"가 아니라
"검증 없는 사용자"가 된다.
"""

from __future__ import annotations

import base64
import dataclasses
import json

import jwt
import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.api.auth import (
    UnverifiedProductIdentity,
    UnverifiedUserScope,
    resolve_product_identity,
    resolve_user_scope_identity,
)
from src.infrastructure.auth.supabase_jwt import SupabaseJWTVerifier

_ACTOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_TENANT = "11111111-1111-1111-1111-111111111111"


def _token(alg: str) -> str:
    def enc(value: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    return f"{enc({'alg': alg, 'typ': 'JWT'})}.{enc({'sub': _ACTOR})}.{enc({'sig': 'x'})}"


class _Request:
    """FastAPI `Request` 중 resolver 가 실제로 만지는 표면만."""

    def __init__(self, authorization: str | None = None) -> None:
        self.headers = {"Authorization": authorization} if authorization else {}


def _verifier(**kwargs: object) -> SupabaseJWTVerifier:
    return SupabaseJWTVerifier("https://project.supabase.co", "publishable", **kwargs)  # type: ignore[arg-type]


# -- I-1: 타입이 다르다 ---------------------------------------------------------


def test_user_scope_identity_has_no_tenant_field():
    """🔒 `tenant_id` 가 **없다**. 있으면 빈 문자열·`None` 로 채우고 싶어지고,
    그 순간 tenant 없이 tenant-scope 코드를 통과시키는 값이 생긴다.

    🔴 **`subject` 는 2026-09-04 에 더했다** (PLAN_63 Phase B). `actor_id` 는 *"우리 DB 의
    사람"*, `subject` 는 *"공급자의 계정"* 이다 — Supabase 에서는 둘이 같은 값이라 하나로
    보였지만 Identity Platform 의 `localId` 는 UUID 가 아니라 갈라진다. 소속을 공급자에
    쓰려면 `localId` 가 필요하고, `actor_id` 는 거기서 파생한 UUID 라 **역방향이 없다.**

    ⚠️ 이 집합이 늘어나는 것을 자동으로 허용하지 않는다. 새 필드는 *"tenant-scope 로 흘러갈
    통로"* 가 되지 않는다는 판단을 여기서 한 번 더 하게 만든다.
    """
    fields = {field.name for field in dataclasses.fields(UserScopeIdentity)}
    assert fields == {"actor_id", "subject"}
    assert not hasattr(UserScopeIdentity(actor_id=_ACTOR, subject=_ACTOR), "tenant_id")


def test_user_scope_identity_is_not_a_product_identity():
    """양방향으로 남남이어야 한다 — 상속이면 `isinstance` 검사가 통째로 무력해진다."""
    assert not issubclass(UserScopeIdentity, ProductIdentity)
    assert not issubclass(ProductIdentity, UserScopeIdentity)
    assert not isinstance(UserScopeIdentity(actor_id=_ACTOR, subject=_ACTOR), ProductIdentity)


def test_user_scope_identity_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        UserScopeIdentity(actor_id=_ACTOR, subject=_ACTOR).actor_id = "other"  # type: ignore[misc]


# -- I-2: 서로의 경로를 통과하지 못한다 ------------------------------------------


def test_product_identity_resolver_rejects_a_user_scope_identity():
    """🔒 user-scope 토큰이 tenant-scope 라우트로 흘러도 **핸들러에 닿지 않는다.**"""
    with pytest.raises(UnverifiedProductIdentity):
        resolve_product_identity(
            _Request("Bearer t"),  # type: ignore[arg-type]
            lambda token: UserScopeIdentity(actor_id=_ACTOR, subject=_ACTOR),
        )


def test_user_scope_resolver_rejects_a_product_identity():
    """반대 방향도 막는다 — resolver 를 바꿔 끼우는 배선 실수가 조용히 통과하면 안 된다."""
    identity = ProductIdentity(tenant_id=_TENANT, actor_id=_ACTOR, role="owner")
    with pytest.raises(UnverifiedUserScope):
        resolve_user_scope_identity(_Request("Bearer t"), lambda token: identity)  # type: ignore[arg-type]


def test_user_scope_resolver_requires_a_bearer_token():
    with pytest.raises(jwt.InvalidTokenError):
        resolve_user_scope_identity(
            _Request(),  # type: ignore[arg-type]
            lambda token: UserScopeIdentity(actor_id=_ACTOR, subject=_ACTOR),
        )


def test_user_scope_resolver_returns_the_verified_subject():
    resolved = resolve_user_scope_identity(
        _Request("Bearer t"),  # type: ignore[arg-type]
        lambda token: UserScopeIdentity(actor_id=_ACTOR, subject=_ACTOR),
    )
    assert resolved.actor_id == _ACTOR


# -- I-4: 완화되는 것은 tenant 요구뿐 --------------------------------------------


def test_verify_user_scope_accepts_a_token_without_tenant_metadata():
    """이 경로가 존재하는 이유 — 갓 가입한 사용자에게는 tenant 가 아직 없다."""
    verifier = _verifier(asymmetric_decoder=lambda token: {"sub": _ACTOR})
    assert verifier.verify_user_scope(_token("RS256")) == UserScopeIdentity(
        actor_id=_ACTOR, subject=_ACTOR
    )


def test_verify_user_scope_ignores_tenant_metadata_when_present():
    """이미 tenant 가 있는 사용자도 부를 수 있다(멱등). 다만 **가져오지 않는다** —
    이 경로의 반환 타입에는 담을 자리가 없다."""
    verifier = _verifier(
        asymmetric_decoder=lambda token: {
            "sub": _ACTOR,
            "app_metadata": {"tenant_id": _TENANT, "role": "owner"},
        }
    )
    assert verifier.verify_user_scope(_token("RS256")) == UserScopeIdentity(
        actor_id=_ACTOR, subject=_ACTOR
    )


def test_verify_user_scope_rejects_a_non_uuid_subject():
    verifier = _verifier(asymmetric_decoder=lambda token: {"sub": "not-a-uuid"})
    with pytest.raises(jwt.InvalidTokenError):
        verifier.verify_user_scope(_token("RS256"))


def test_verify_user_scope_rejects_a_missing_subject():
    verifier = _verifier(asymmetric_decoder=lambda token: {"app_metadata": {}})
    with pytest.raises(jwt.InvalidTokenError):
        verifier.verify_user_scope(_token("RS256"))


def test_verify_user_scope_still_rejects_unsupported_algorithms():
    """🔒 `alg: none` 을 여기서 열면 인증이 아니라 자칭이 된다."""
    with pytest.raises(jwt.InvalidTokenError):
        _verifier().verify_user_scope(_token("none"))


def test_verify_user_scope_propagates_signature_failure():
    """decode 경로를 우회하지 않는다는 증거 — 서명 실패가 그대로 올라온다."""

    def decoder(token: str) -> dict:
        raise jwt.InvalidSignatureError("bad signature")

    with pytest.raises(jwt.InvalidTokenError):
        _verifier(asymmetric_decoder=decoder).verify_user_scope(_token("RS256"))


def test_verify_user_scope_validates_legacy_tokens_through_the_auth_server():
    verifier = _verifier(legacy_validator=lambda token: {"sub": _ACTOR, "app_metadata": {}})
    assert verifier.verify_user_scope(_token("HS256")).actor_id == _ACTOR


def test_verify_user_scope_rejects_oversized_tokens():
    with pytest.raises(jwt.InvalidTokenError):
        _verifier().verify_user_scope("x" * 16_385)
