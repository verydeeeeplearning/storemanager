"""`StaffInvitation` 불변식 — F0 (순수 도메인, DB·HTTP 없음)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.staff_invitation import (
    InvitationRejection,
    InvitationState,
    StaffInvitation,
)
from src.domain.errors import InvalidValue

_NOW = datetime(2026, 8, 17, 12, 0, tzinfo=UTC)


def _invitation(**overrides: object) -> StaffInvitation:
    base: dict[str, object] = {
        "invitation_id": "inv-1",
        "tenant_id": "t1",
        "store_id": "s1",
        "role": "staff",
        "invited_by": "u-owner",
        "expires_at": _NOW + timedelta(days=7),
    }
    return StaffInvitation(**(base | overrides))  # type: ignore[arg-type]


class TestOnlyTwoRolesCanBeMinted:
    @pytest.mark.parametrize("role", ["owner", "hq_admin", "auditor", "", "admin"])
    def test_a_privileged_or_unknown_role_is_refused(self, role: str) -> None:
        """🔒 링크 하나가 테넌트 전역 권한을 민팅하면 안 된다."""
        with pytest.raises(InvalidValue, match="초대로 만들 수 없는 역할"):
            _invitation(role=role)

    @pytest.mark.parametrize("role", ["staff", "store_manager"])
    def test_the_two_invitable_roles_are_accepted(self, role: str) -> None:
        assert _invitation(role=role).role == role


class TestTheRejectionReasonIsSpecific:
    """🔒 만료·취소·이미수락은 사용자가 할 일이 서로 다르다 — 하나로 접지 않는다."""

    def test_a_live_pending_invitation_has_no_rejection(self) -> None:
        assert _invitation().rejection(now=_NOW) is None
        assert _invitation().is_acceptable(now=_NOW)

    def test_an_expired_invitation_says_expired(self) -> None:
        invitation = _invitation(expires_at=_NOW - timedelta(seconds=1))
        assert invitation.rejection(now=_NOW) is InvitationRejection.EXPIRED

    def test_the_expiry_boundary_is_exclusive(self) -> None:
        """만료 시각 **정각**은 이미 만료다 — `>=` 여야 "1초 남았을 때"가 명확해진다."""
        assert _invitation(expires_at=_NOW).rejection(now=_NOW) is InvitationRejection.EXPIRED
        assert _invitation(expires_at=_NOW + timedelta(seconds=1)).rejection(now=_NOW) is None

    def test_a_revoked_invitation_says_revoked(self) -> None:
        invitation = _invitation(state=InvitationState.REVOKED)
        assert invitation.rejection(now=_NOW) is InvitationRejection.REVOKED

    def test_an_accepted_invitation_beats_expiry(self) -> None:
        """🔒 **순서가 계약이다.** 이미 수락된 초대가 나중에 만료 시각을 지나면 두 사유가
        동시에 참이 되는데, 그때 정확한 안내는 "이미 수락했습니다"(→ 그냥 로그인) 이지
        "만료됐습니다"(→ 재발급 요청) 가 아니다.
        """
        invitation = _invitation(
            state=InvitationState.ACCEPTED, expires_at=_NOW - timedelta(days=1)
        )
        assert invitation.rejection(now=_NOW) is InvitationRejection.ALREADY_ACCEPTED


class TestTheInvitationIsWellFormed:
    def test_a_naive_expiry_is_refused(self) -> None:
        """🔒 타임존 없는 값은 비교가 로컬시간 가정으로 조용히 어긋난다 — 만료 판정이
        어긋나면 만료된 초대가 통과하거나 산 초대가 막힌다.
        """
        with pytest.raises(InvalidValue, match="타임존"):
            _invitation(expires_at=datetime(2026, 9, 1, 0, 0))

    @pytest.mark.parametrize("issuer", ["", "   "])
    def test_an_invitation_needs_an_issuer(self, issuer: str) -> None:
        with pytest.raises(InvalidValue, match="발급자"):
            _invitation(invited_by=issuer)
