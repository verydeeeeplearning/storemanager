"""정정 액션 자격 술어 — 진단 #21(affordance/강제 발산 해소).

화면이 제시하는 액션과 서버가 실제로 허용하는 액션은 같은 술어를 써야 한다.
이전에는 api 엔벨로프가 자체 role×state 매트릭스를 갖고 있어 세 갈래로 어긋났다:
(1) 동료 건에 '이의제기'가 뜨고 누르면 403, (2) 점주가 자기 요청을 철회할 권한이
있는데 버튼이 없음, (3) auditor·요청자 본인에게 A2 결재 버튼이 뜸(웹 UI가 실제 렌더).
아래 케이스가 그 발산의 회귀를 막는다.
"""

from __future__ import annotations

import pytest
from src.domain.services.attendance_correction import (
    ACTION_DISPUTE,
    ACTION_RECORD_A2_DECISION,
    ACTION_WITHDRAW,
    AttendanceCorrectionState,
    available_correction_actions,
    can_decide_correction,
    can_dispute_correction,
    can_withdraw_correction,
)

STAFF = "staff-1"
OTHER_STAFF = "staff-2"
MANAGER = "mgr-1"


class TestDispute:
    def test_staff_may_dispute_own_decided_correction(self) -> None:
        for state in (AttendanceCorrectionState.APPROVED, AttendanceCorrectionState.REJECTED):
            assert can_dispute_correction(
                actor_role="staff", actor_id=STAFF, subject_staff_id=STAFF, state=state
            )

    def test_staff_may_not_dispute_a_colleagues_correction(self) -> None:
        """회귀 고정: 예전 엔벨로프는 남의 건에도 '이의제기'를 제시했다(누르면 403)."""
        assert not can_dispute_correction(
            actor_role="staff",
            actor_id=STAFF,
            subject_staff_id=OTHER_STAFF,
            state=AttendanceCorrectionState.APPROVED,
        )

    def test_pending_correction_is_not_disputable(self) -> None:
        assert not can_dispute_correction(
            actor_role="staff",
            actor_id=STAFF,
            subject_staff_id=STAFF,
            state=AttendanceCorrectionState.PENDING,
        )

    @pytest.mark.parametrize("role", ["owner", "hq_admin", "store_manager", "auditor"])
    def test_non_staff_may_not_dispute(self, role: str) -> None:
        assert not can_dispute_correction(
            actor_role=role,
            actor_id=STAFF,
            subject_staff_id=STAFF,
            state=AttendanceCorrectionState.APPROVED,
        )


class TestWithdraw:
    @pytest.mark.parametrize("role", ["staff", "owner", "hq_admin", "store_manager"])
    def test_requester_may_withdraw_own_pending_request(self, role: str) -> None:
        """회귀 고정: 예전 엔벨로프는 staff에게만 제시해, 점주가 낸 요청을 철회할 수 없었다."""
        assert can_withdraw_correction(
            actor_role=role,
            actor_id=MANAGER,
            requested_by=MANAGER,
            state=AttendanceCorrectionState.PENDING,
        )

    def test_non_requester_may_not_withdraw(self) -> None:
        assert not can_withdraw_correction(
            actor_role="owner",
            actor_id="owner-1",
            requested_by=MANAGER,
            state=AttendanceCorrectionState.PENDING,
        )

    def test_only_pending_is_withdrawable(self) -> None:
        assert not can_withdraw_correction(
            actor_role="staff",
            actor_id=STAFF,
            requested_by=STAFF,
            state=AttendanceCorrectionState.APPROVED,
        )

    def test_auditor_may_not_withdraw(self) -> None:
        assert not can_withdraw_correction(
            actor_role="auditor",
            actor_id=MANAGER,
            requested_by=MANAGER,
            state=AttendanceCorrectionState.PENDING,
        )


class TestDecide:
    @pytest.mark.parametrize("role", ["owner", "hq_admin", "store_manager"])
    @pytest.mark.parametrize(
        "state", [AttendanceCorrectionState.PENDING, AttendanceCorrectionState.DISPUTED]
    )
    def test_write_role_third_party_may_decide(
        self, role: str, state: AttendanceCorrectionState
    ) -> None:
        assert can_decide_correction(
            actor_role=role, actor_id=MANAGER, requested_by=STAFF, state=state
        )

    def test_requester_may_not_decide_own_request_maker_checker(self) -> None:
        """회귀 고정: 예전 엔벨로프는 요청자 본인에게도 결재 버튼을 제시했다(maker-checker 403)."""
        assert not can_decide_correction(
            actor_role="store_manager",
            actor_id=MANAGER,
            requested_by=MANAGER,
            state=AttendanceCorrectionState.PENDING,
        )

    def test_auditor_may_not_decide(self) -> None:
        """회귀 고정: auditor는 staff가 아니라는 이유만으로 결재 버튼을 받았었다."""
        assert not can_decide_correction(
            actor_role="auditor",
            actor_id="auditor-1",
            requested_by=STAFF,
            state=AttendanceCorrectionState.PENDING,
        )

    def test_settled_state_is_not_decidable(self) -> None:
        assert not can_decide_correction(
            actor_role="owner",
            actor_id="owner-1",
            requested_by=STAFF,
            state=AttendanceCorrectionState.APPROVED,
        )


class TestAvailableActions:
    def test_staff_own_pending_request_offers_withdraw_only(self) -> None:
        assert available_correction_actions(
            actor_role="staff",
            actor_id=STAFF,
            subject_staff_id=STAFF,
            requested_by=STAFF,
            state=AttendanceCorrectionState.PENDING,
        ) == (ACTION_WITHDRAW,)

    def test_staff_own_approved_correction_offers_dispute_only(self) -> None:
        assert available_correction_actions(
            actor_role="staff",
            actor_id=STAFF,
            subject_staff_id=STAFF,
            requested_by=MANAGER,
            state=AttendanceCorrectionState.APPROVED,
        ) == (ACTION_DISPUTE,)

    def test_third_party_manager_offers_decision_only(self) -> None:
        assert available_correction_actions(
            actor_role="store_manager",
            actor_id=MANAGER,
            subject_staff_id=STAFF,
            requested_by=STAFF,
            state=AttendanceCorrectionState.PENDING,
        ) == (ACTION_RECORD_A2_DECISION,)

    def test_requesting_manager_gets_withdraw_not_decision(self) -> None:
        """자기 요청은 철회만 가능하고 결재는 불가(maker-checker)."""
        assert available_correction_actions(
            actor_role="store_manager",
            actor_id=MANAGER,
            subject_staff_id=STAFF,
            requested_by=MANAGER,
            state=AttendanceCorrectionState.PENDING,
        ) == (ACTION_WITHDRAW,)

    def test_auditor_gets_no_actions(self) -> None:
        assert (
            available_correction_actions(
                actor_role="auditor",
                actor_id="auditor-1",
                subject_staff_id=STAFF,
                requested_by=STAFF,
                state=AttendanceCorrectionState.PENDING,
            )
            == ()
        )

    def test_colleague_staff_gets_no_actions(self) -> None:
        assert (
            available_correction_actions(
                actor_role="staff",
                actor_id=OTHER_STAFF,
                subject_staff_id=STAFF,
                requested_by=STAFF,
                state=AttendanceCorrectionState.APPROVED,
            )
            == ()
        )
