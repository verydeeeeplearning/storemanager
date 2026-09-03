"""Identity Platform 토큰에 싣는 소속 클레임의 **단일 계약** (PLAN_63 Phase B · D63-03).

## 🔴 왜 별도 모듈인가

소속(테넌트·역할·매장)을 토큰에 싣는 일은 두 어댑터가 나눠 한다 — 쓰는 쪽은
`identity_platform_directory`, 읽는 쪽은 `identity_platform_jwt` 다. 두 파일이 각자 키
이름과 모양을 적으면 한쪽만 바뀌었을 때 조용히 어긋나고, 그 어긋남은 **역할이 빈 토큰**으로
나타난다. 그 토큰은 만료가 아니라 **권한 부족**으로 실패하므로 증상이 원인을 닮지 않는다.

계약을 여기 하나로 두고 `test/unit/auth/test_identity_claims.py` 가 **왕복**을 잰다.

## 🔴 actor id 는 subject 에서 파생한다

Supabase 는 사용자 id 가 UUID 라 `users.id` 에 그대로 넣었다. Identity Platform 의
`localId` 는 **UUID 가 아니라 불투명 문자열**이다. 그런데 `users.id` 는 `uuid PRIMARY KEY`
이고 외래키 4개와 uuid 인자 저장 프로시저가 딸려 있다(실측 2026-09-04). 열 타입을 바꾸는
쪽이 훨씬 크므로, subject 에서 UUID5 를 **파생**한다 — 결정론적이라 어디에도 저장할 필요가
없다.

⚠️ 그 대가로 **역방향이 없다.** UUID 에서 subject 를 되찾을 수 없으므로, 벤더에 쓰기를
하려면 subject 가 호출 지점까지 함께 흘러야 한다. 그래서 `UserScopeIdentity` 와
`AuthDirectoryPort` 가 subject 를 따로 들고 다닌다(D63-02 forward_constraint 가 예고한 바로
그 자리다 — 포트의 `actor_id` 가 *"우리 DB 의 사람"* 과 *"공급자 계정"* 두 질문에 동시에
답하고 있었고, 그것이 성립한 이유는 Supabase 가 UUID 를 쓴 우연뿐이었다).

## 🔒 최상위에 흩뿌리지 않는다

Firebase 커스텀 클레임은 **토큰 최상위에 병합**된다. 이름 하나가 OIDC·Firebase 예약어와
부딪히면 발급 자체가 거부되므로, 우리 것은 네임스페이스 하나(`storeos`) 아래에 모은다.
상한은 1000바이트다(공식 문서).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

#: 토큰 최상위에 실리는 우리 네임스페이스. 🔒 바꾸면 **기존 토큰 전부가 소속을 잃는다.**
CLAIM_NAMESPACE: Final = "storeos"

#: subject → actor id 파생 네임스페이스.
#: 🔒 **바꾸면 기존 사용자 전원이 새 사람이 된다** — 자기 테넌트와 매장을 잃는다.
ACTOR_ID_NAMESPACE: Final = uuid.UUID("8f1e6a5c-2b70-5d4a-9c31-6e0f2a7b4d81")

#: 제품 역할 5종. `supabase_jwt._ROLES` 와 같은 집합이며, 이관이 끝나면 여기만 남는다.
ROLES: Final = frozenset({"owner", "hq_admin", "store_manager", "staff", "auditor"})

#: Firebase 커스텀 클레임 상한(공식 문서). 넘으면 쓰기가 거부된다.
MAX_CUSTOM_ATTRIBUTES_BYTES: Final = 1000


class ClaimContractError(ValueError):
    """소속 클레임이 계약을 만족하지 않는다.

    🔒 값을 메시지에 싣지 않는다 — 이 예외는 인증 경로에서 로그로 간다.
    """


@dataclass(frozen=True)
class Membership:
    """토큰에서 읽어 낸 소속. `ProductIdentity` 로 가는 재료다."""

    tenant_id: str
    role: str
    store_id: str | None


def _uuid_or_none(value: Any, *, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ClaimContractError(f"{field} must be a UUID") from exc


def derive_actor_id(subject: str) -> str:
    """공급자 subject → 우리 `users.id`. **결정론적**이어야 한다.

    🔒 빈 subject 를 파생하면 모든 빈 토큰이 **같은 사용자**가 된다. 거부한다.
    """
    cleaned = (subject or "").strip()
    if not cleaned:
        raise ClaimContractError("actor id derivation requires a subject")
    return str(uuid.uuid5(ACTOR_ID_NAMESPACE, cleaned))


def validate_membership(*, tenant_id: str, role: str, store_id: str | None) -> Membership:
    """소속 세 값의 모양을 검사하고 **정리된 값**을 돌려준다.

    🔴 **공급자와 무관한 조항이다.** 클레임을 만드는 쪽(Identity Platform)과 `app_metadata`
    를 쓰는 쪽(Supabase)이 각자 검사하면 한쪽만 느슨해지고, 그 느슨함은 **틀린 소속이 이미
    벤더에 적힌 뒤**에야 드러난다. 그때는 벤더에서 지워야 하므로 되돌리기가 비싸다.

    ⚠️ 그 사용자의 증상은 *"로그인은 되는데 모든 요청이 막힌다"* 이고, 원인이 인증이 아니라
    인가로 보여 추적이 어긋난다(D63-03).

    센서: `test/unit/auth/test_directory_port_contract.py` 가 두 어댑터에 같은 조항을 물린다.
    """
    cleaned_role = (role or "").strip()
    if cleaned_role not in ROLES:
        raise ClaimContractError("role is not one of the contract roles")
    return Membership(
        tenant_id=_uuid_or_none(tenant_id, field="tenant_id"),
        role=cleaned_role,
        store_id=None if store_id is None else _uuid_or_none(store_id, field="store_id"),
    )


def build_custom_attributes(*, tenant_id: str, role: str, store_id: str | None) -> str:
    """소속 → Identity Toolkit `customAttributes` 문자열.

    🔒 **쓰는 자리에서 모양을 검사한다.** 읽는 자리에서만 검사하면 잘못된 클레임이 이미
    토큰에 실린 뒤이고, 그 사용자는 로그인은 되는데 모든 요청이 401 이다.

    🔒 `store_id` 는 값이 없어도 **명시적 `null` 로 싣는다** — 그것이 곧 *"이 계정은 매장에
    묶여 있지 않다"* 는 선언이다. 키를 빼면 옛 값이 살아남는 경로가 생기고, 매장을 옮긴
    직원의 토큰이 옛 매장을 계속 주장한다(Supabase 어댑터가 같은 이유로 항상 실었다).
    """
    membership = validate_membership(tenant_id=tenant_id, role=role, store_id=store_id)
    payload = {
        CLAIM_NAMESPACE: {
            "tenant_id": membership.tenant_id,
            "role": membership.role,
            "store_id": membership.store_id,
        }
    }
    encoded = json.dumps(payload, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > MAX_CUSTOM_ATTRIBUTES_BYTES:
        raise ClaimContractError("custom attributes exceed the vendor limit")
    return encoded


def read_membership(claims: Mapping[str, Any]) -> Membership:
    """검증된 토큰 클레임 → 소속.

    🔴 **없거나 모양이 틀리면 거부한다**(D63-03). 통과시키면 사용자는 로그인에 성공한 채
    모든 tenant-scope 호출에서 막히고, 원인이 인증이 아니라 인가로 보여 추적이 어긋난다.

    🔒 옛 공급자의 모양(`app_metadata`)을 대비책으로 받지 않는다. 받으면 이관이 끝난 뒤에도
    옛 토큰이 통하고 *"Supabase 를 걷어냈다"* 가 거짓이 된다.
    """
    membership = claims.get(CLAIM_NAMESPACE)
    if not isinstance(membership, Mapping):
        raise ClaimContractError("token carries no storeos membership claim")
    role = str(membership.get("role") or "").strip()
    if role not in ROLES:
        raise ClaimContractError("membership role is not one of the contract roles")
    raw_store = membership.get("store_id")
    return Membership(
        tenant_id=_uuid_or_none(membership.get("tenant_id"), field="tenant_id"),
        role=role,
        store_id=None if raw_store is None else _uuid_or_none(raw_store, field="store_id"),
    )
