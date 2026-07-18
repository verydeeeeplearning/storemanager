"""매니저 케이스의 소유자 귀속 (진단 #21 추출분).

`owner_kind`와 `owner_ref`는 **함께** 정해져야 한다. 따로 정하면 "종류는 점장인데
참조는 직원 개인"처럼 앞뒤가 안 맞는 귀속이 기록된다. api 6개 모듈이 각자 같은 표를
복사해 두고 있었고, 실제로 셋으로 갈라져 있었다:

- `schedules`: 미지 역할 → (STORE_MANAGER, "role:store_manager") — **짝이 맞는 유일한 구현**
- `grants`·`internal_operations`: 미지 역할 → STORE_MANAGER인데 ref는 행위자 그대로(짝 어긋남)
- `customer_cases`·`finance`·`growth`: 미지 역할 → KeyError

마지막 갈래는 실제 결함이었다. `growth.campaign_opportunity`는 auditor를 통과시키는
가드 뒤에서 auditor를 모르는 표를 찾아 500을 냈다. 여기서는 `schedules`의 짝 맞는
동작을 정본으로 삼는다 — 관리 역할이 아니면 케이스 주인은 **개인이 아니라 점장 역할**이다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from src.domain.value_objects.manager import CaseOwnerKind

#: 케이스를 직접 소유할 수 있는 관리 역할. staff·auditor는 여기 없다 —
#: 직원은 자기 일정에 대해서만 행동하고, 감사자는 읽기 전용 감독이다.
MANAGERIAL_CASE_OWNER_KINDS: Mapping[str, CaseOwnerKind] = MappingProxyType(
    {
        "owner": CaseOwnerKind.OWNER,
        "hq_admin": CaseOwnerKind.HQ_ADMIN,
        "store_manager": CaseOwnerKind.STORE_MANAGER,
    }
)

#: 특정 개인이 아닌 "그 매장의 점장"을 가리키는 참조. 관리 역할이 아닌 행위자가
#: 케이스를 촉발했을 때 쓴다(그 사람에게 귀속시키면 안 되기 때문).
UNASSIGNED_STORE_MANAGER_REF = "role:store_manager"


@dataclass(frozen=True)
class CaseOwnership:
    """케이스 소유 종류와 참조 — 항상 짝으로 다룬다."""

    kind: CaseOwnerKind
    ref: str


def resolve_case_ownership(role: object, *, actor_id: str) -> CaseOwnership:
    """행위자 역할에서 케이스 소유를 정한다.

    관리 역할이면 그 사람이 주인이 된다. 그 외(직원·감사자·미지 역할)는 개인이 아니라
    점장 역할이 주인이다 — 직원이 결원 응답을 철회해서 생긴 케이스의 주인이 그 직원이
    되어선 안 되고, 감사자가 조회하다 생긴 케이스의 주인이 감사자여서도 안 된다.
    """
    kind = MANAGERIAL_CASE_OWNER_KINDS.get(role) if isinstance(role, str) else None
    if kind is None:
        return CaseOwnership(kind=CaseOwnerKind.STORE_MANAGER, ref=UNASSIGNED_STORE_MANAGER_REF)
    return CaseOwnership(kind=kind, ref=actor_id)
