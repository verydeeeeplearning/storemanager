"""직원 초대 — F0 (`41` §7 · `AUDIT_remaining_plan_20260817` §1).

매장 범위 멤버십(`tenant_memberships.store_id IS NOT NULL`)을 만드는 **유일한 경로**의
불변식을 담는다. 저장·HTTP 를 모르는 순수 도메인이다.

## 🔒 이 모듈이 지키는 것

- **초대가 민팅할 수 있는 역할은 둘뿐이다.** `owner`·`hq_admin` 을 초대로 발급할 수 있으면
  링크 하나가 테넌트 전역 권한을 만든다. 그 둘은 가입 경로가 만든다.
- **거절 사유를 한 덩어리로 접지 않는다.** 만료·취소·이미수락은 사용자가 할 일이 서로
  다르다(재발급 요청 / 문의 / 그냥 로그인). 하나로 접으면 화면이 셋 다 "초대가 유효하지
  않습니다" 로 그리게 되고, 그건 세 경우 모두에게 틀린 안내다.
- **수락은 재시도로 낫지 않는 실패와 낫는 실패를 가른다.** 셋 다 `retryable=False` 다 —
  시간이 지나도 상태가 되돌아오지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum

from ..errors import InvalidValue

INVITABLE_ROLES = frozenset({"staff", "store_manager"})
"""🔒 초대로 만들 수 있는 역할. `owner`·`hq_admin` 은 여기 **없다** — 위 모듈 주석 참조."""

DEFAULT_INVITATION_TTL_DAYS = 7
"""초대장 유효기간.

7일인 이유는 근거가 있어서가 아니라 **무한하지 않아야 하기 때문**이다. 카카오톡으로 링크를
보내고 잊는 것이 정상 사용이고, 잊힌 링크가 영원히 유효하면 그것은 만료 없는 자격증명이다.
재발급이 가능하므로(같은 매장에 다시 발급) 짧은 쪽의 대가가 작다.
"""


class InvitationState(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REVOKED = "revoked"


class InvitationRejection(StrEnum):
    """수락이 거부된 **이유**. 화면 문구가 이것으로 갈린다."""

    EXPIRED = "expired"
    REVOKED = "revoked"
    ALREADY_ACCEPTED = "already_accepted"


@dataclass(frozen=True)
class StaffInvitation:
    """발급된 초대장 1건. 토큰 원문은 **담지 않는다** — 발급 순간에만 존재한다."""

    invitation_id: str
    tenant_id: str
    store_id: str
    role: str
    invited_by: str
    expires_at: datetime
    state: InvitationState = InvitationState.PENDING
    invitee_label: str | None = None
    # 점주가 초대 때 확정한 채용 조건. 비어 있으면 수락자 입력을 따른다(옛 초대).
    confirmed_hire_date: date | None = None
    confirmed_hourly_wage_krw: int | None = None

    def __post_init__(self) -> None:
        if self.role not in INVITABLE_ROLES:
            raise InvalidValue(
                f"초대로 만들 수 없는 역할: {self.role!r} (허용: {sorted(INVITABLE_ROLES)})"
            )
        if not self.invited_by.strip():
            raise InvalidValue("초대에는 발급자가 필요하다")
        if self.expires_at.tzinfo is None:
            # 🔒 naive datetime 을 받으면 비교가 로컬시간 가정으로 조용히 어긋난다.
            #    만료 판정이 어긋나면 만료된 초대가 통과하거나 산 초대가 막힌다.
            raise InvalidValue("expires_at 은 타임존을 포함해야 한다")

    def rejection(self, *, now: datetime | None = None) -> InvitationRejection | None:
        """지금 수락할 수 있으면 `None`, 아니면 **왜 안 되는지**.

        🔒 상태를 만료보다 **먼저** 본다. 이미 수락된 초대가 나중에 만료 시각을 지나면
        두 사유가 동시에 참이 되는데, 그때 사용자에게 정확한 것은 "이미 수락했습니다"
        (→ 그냥 로그인하면 된다)이지 "만료됐습니다"(→ 재발급을 요청하게 된다)가 아니다.
        """
        moment = now or datetime.now(UTC)
        if self.state is InvitationState.ACCEPTED:
            return InvitationRejection.ALREADY_ACCEPTED
        if self.state is InvitationState.REVOKED:
            return InvitationRejection.REVOKED
        if moment >= self.expires_at:
            return InvitationRejection.EXPIRED
        return None

    def is_acceptable(self, *, now: datetime | None = None) -> bool:
        return self.rejection(now=now) is None
