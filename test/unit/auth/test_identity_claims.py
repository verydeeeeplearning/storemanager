"""Identity Platform 소속 클레임의 **단일 계약** (PLAN_63 Phase B).

## 🔴 왜 이 파일이 따로 있는가

소속(테넌트·역할·매장)을 토큰에 싣는 일은 **쓰는 쪽**(`identity_platform_directory`)과
**읽는 쪽**(`identity_platform_jwt`)이 나뉜다. 두 파일이 각자 키 이름과 모양을 적으면 한쪽만
바뀌었을 때 조용히 어긋나고, 그 어긋남은 **역할이 빈 토큰**으로 나타난다 — 만료가 아니라
권한 부족으로 실패하므로 증상이 원인을 닮지 않는다(D63-03 이 지목한 위험이다).

그래서 계약을 한 모듈에 두고, 여기서 **왕복**을 잰다. 쓴 것을 그대로 읽어 내지 못하면
그 자리에서 빨개진다.
"""

from __future__ import annotations

import json

import pytest
from src.infrastructure.auth.identity_claims import (
    ACTOR_ID_NAMESPACE,
    CLAIM_NAMESPACE,
    MAX_CUSTOM_ATTRIBUTES_BYTES,
    ROLES,
    ClaimContractError,
    Membership,
    build_custom_attributes,
    derive_actor_id,
    read_membership,
)

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "22222222-2222-2222-2222-222222222222"
#: Identity Platform 의 `localId` 는 UUID 가 아니다 — 28자 안팎의 불투명 문자열이다.
_SUBJECT = "kR3nQ0pLm9XcVb2As5Df7Gh1Jk4Z"


# ── actor id 파생 ─────────────────────────────────────────────────────────────


def test_the_actor_id_is_a_uuid_even_though_the_subject_is_not() -> None:
    """🔴 **이 파생이 Phase B 의 전제다.**

    `users.id` 는 `uuid PRIMARY KEY` 이고 외래키 4개와 uuid 인자 저장 프로시저가 딸려
    있다(실측 2026-09-04). Supabase 는 사용자 id 가 UUID 라 그대로 썼지만 Identity Platform
    의 `localId` 는 불투명 문자열이다. 열 타입을 바꾸는 대신 **subject 에서 UUID 를
    파생**한다 — 결정론적이라 저장할 필요가 없다.
    """
    from uuid import UUID

    actor_id = derive_actor_id(_SUBJECT)
    assert str(UUID(actor_id)) == actor_id
    assert actor_id != _SUBJECT


def test_the_same_subject_always_derives_the_same_actor_id() -> None:
    """🔒 결정론이 깨지면 **같은 사람이 로그인할 때마다 새 사용자**가 된다."""
    assert derive_actor_id(_SUBJECT) == derive_actor_id(f"  {_SUBJECT}  ")


def test_different_subjects_derive_different_actor_ids() -> None:
    assert derive_actor_id(_SUBJECT) != derive_actor_id(_SUBJECT[:-1] + "Y")


def test_an_empty_subject_has_no_actor_id() -> None:
    """🔒 빈 subject 를 파생하면 **모든 빈 토큰이 같은 사용자**가 된다."""
    for empty in ("", "   "):
        with pytest.raises(ClaimContractError):
            derive_actor_id(empty)


def test_the_derivation_namespace_is_pinned() -> None:
    """🔒 네임스페이스를 바꾸면 **기존 사용자 전원이 새 사람이 된다** — 자기 매장을 잃는다.

    값 자체를 고정해 두어, 리팩터가 이 상수를 다시 생성하는 일을 막는다.
    """
    assert str(ACTOR_ID_NAMESPACE) == "8f1e6a5c-2b70-5d4a-9c31-6e0f2a7b4d81"


# ── 쓰기 계약 ─────────────────────────────────────────────────────────────────


def test_custom_attributes_are_namespaced_json() -> None:
    """🔒 최상위에 흩뿌리지 않는다. Firebase 커스텀 클레임은 토큰 최상위에 병합되므로,
    이름 하나가 예약어(OIDC·Firebase)와 부딪히면 발급이 거부된다."""
    payload = json.loads(build_custom_attributes(tenant_id=_TENANT, role="owner", store_id=_STORE))
    assert set(payload) == {CLAIM_NAMESPACE}
    assert payload[CLAIM_NAMESPACE] == {"tenant_id": _TENANT, "role": "owner", "store_id": _STORE}


def test_the_store_is_written_even_when_it_is_absent() -> None:
    """🔒 **명시적 `null` 이 곧 "이 계정은 매장에 묶여 있지 않다" 는 선언이다.**

    Supabase 어댑터가 같은 이유로 항상 실었다 — 키를 빼면 옛 값이 살아남는 경로가 생기고,
    매장을 옮긴 직원의 토큰이 옛 매장을 계속 주장한다.
    """
    payload = json.loads(build_custom_attributes(tenant_id=_TENANT, role="staff", store_id=None))
    assert payload[CLAIM_NAMESPACE]["store_id"] is None


@pytest.mark.parametrize(
    ("tenant_id", "role", "store_id"),
    [
        ("not-a-uuid", "owner", None),
        ("", "owner", None),
        (_TENANT, "root", None),
        (_TENANT, "", None),
        (_TENANT, "owner", "not-a-uuid"),
    ],
)
def test_a_malformed_membership_never_becomes_a_claim(
    tenant_id: str, role: str, store_id: str | None
) -> None:
    """🔒 **쓰는 자리에서 막는다.** 읽는 자리에서만 검사하면 잘못된 클레임이 이미 토큰에
    실린 뒤이고, 그 사용자는 로그인은 되는데 모든 요청이 401 이다."""
    with pytest.raises(ClaimContractError):
        build_custom_attributes(tenant_id=tenant_id, role=role, store_id=store_id)


def test_every_contract_role_can_be_written() -> None:
    """양성 대조 — 거부 검사가 **전부** 거부하고 있으면 위 테스트가 공허하다."""
    for role in ROLES:
        assert build_custom_attributes(tenant_id=_TENANT, role=role, store_id=None)


def test_the_written_payload_fits_the_vendor_limit() -> None:
    """Firebase 커스텀 클레임 상한은 1000바이트다(공식 문서). 넘으면 쓰기가 거부되는데,
    그 실패는 가입 트랜잭션 안에서 나므로 사용자에게는 "가입 실패" 로만 보인다."""
    payload = build_custom_attributes(tenant_id=_TENANT, role="store_manager", store_id=_STORE)
    assert len(payload.encode("utf-8")) <= MAX_CUSTOM_ATTRIBUTES_BYTES
    assert MAX_CUSTOM_ATTRIBUTES_BYTES == 1000


# ── 읽기 계약 ─────────────────────────────────────────────────────────────────


def test_a_written_membership_reads_back_unchanged() -> None:
    """🥇 **왕복**. 쓰는 쪽과 읽는 쪽이 갈라지면 여기가 먼저 빨개진다."""
    written = json.loads(build_custom_attributes(tenant_id=_TENANT, role="owner", store_id=_STORE))
    assert read_membership(written) == Membership(tenant_id=_TENANT, role="owner", store_id=_STORE)


def test_a_membership_without_a_store_reads_back_as_none() -> None:
    written = json.loads(build_custom_attributes(tenant_id=_TENANT, role="staff", store_id=None))
    assert read_membership(written).store_id is None


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param({}, id="no-namespace"),
        pytest.param({CLAIM_NAMESPACE: None}, id="null-namespace"),
        pytest.param({CLAIM_NAMESPACE: "owner"}, id="not-a-mapping"),
        pytest.param({CLAIM_NAMESPACE: {"role": "owner"}}, id="no-tenant"),
        pytest.param({CLAIM_NAMESPACE: {"tenant_id": _TENANT}}, id="no-role"),
        pytest.param({CLAIM_NAMESPACE: {"tenant_id": "x", "role": "owner"}}, id="tenant-not-uuid"),
        pytest.param({CLAIM_NAMESPACE: {"tenant_id": _TENANT, "role": "root"}}, id="unknown-role"),
        pytest.param(
            {CLAIM_NAMESPACE: {"tenant_id": _TENANT, "role": "owner", "store_id": "x"}},
            id="store-not-uuid",
        ),
    ],
)
def test_a_token_without_a_sound_membership_is_refused(claims: dict) -> None:
    """🔴 **D63-03 의 핵심 단언.** 역할이 비거나 모양이 틀린 토큰을 통과시키면, 그 사용자는
    로그인에 성공한 채 모든 tenant-scope 호출에서 막힌다 — 원인이 인증이 아니라 인가로
    보여 추적이 어긋난다."""
    with pytest.raises(ClaimContractError):
        read_membership(claims)


def test_the_supabase_shape_is_not_silently_accepted() -> None:
    """🔒 옛 공급자의 모양(`app_metadata`)을 대비책으로 받지 않는다.

    받으면 이관이 끝난 뒤에도 옛 토큰이 통하고, *"Supabase 를 걷어냈다"* 가 거짓이 된다.
    """
    with pytest.raises(ClaimContractError):
        read_membership({"app_metadata": {"tenant_id": _TENANT, "role": "owner"}})
