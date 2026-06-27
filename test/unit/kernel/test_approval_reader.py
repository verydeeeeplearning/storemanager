"""ApprovalDecisionReader tri-state 매퍼 (PLAN_38 F-D-3 6.1, INV-3). DB 불요 단위."""

from src.domain.interfaces import ports
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalDecisionReader,
    _status_to_resume,
)


def test_is_approval_decision_reader_port():
    assert isinstance(PostgresApprovalDecisionReader(lambda: None), ports.ApprovalDecisionReader)


def test_approved_maps_to_yes():
    assert _status_to_resume("approved") == "yes"


def test_rejected_maps_to_no():
    assert _status_to_resume("rejected") == "no"


def test_undecided_states_map_to_none():
    # 미결·만료·취소·미존재(None)는 모두 None(미결정) — durable interrupt 보존.
    for s in ("pending", "expired", "cancelled", None):
        assert _status_to_resume(s) is None
