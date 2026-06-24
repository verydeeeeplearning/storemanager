"""PLAN_33 P1 (RED) — 게이트 배치의 *런타임* 강제. awaiting_impl.

배치 형상은 `gate_placement.validate_gate_placement`(GREEN)가 강제한다. 이 파일은 런타임 강제를
추적하는 RED 스텁이다: HITL은 R3/R4 risk action에만 발동(과배치 금지), judge(checker) run은
maker run과 분리(maker≠checker). 강제 배선은 PLAN_27(ToolPolicyGateway·kernel)·PLAN_29(sink) 소유.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_33 P1 / PLAN_27 게이트 런타임 강제"),
]


def test_hitl_gate_only_fires_for_r3_r4_actions():
    # ToolPolicyGateway.authorize가 R<3 action에 HITL을 요구하지 않고(과배치 금지),
    # R3/R4 비가역 action에만 STAGE_AND_INTERRUPT/ENQUEUE_OUTBOX_AFTER_APPROVAL로 HITL을 건다.
    raise NotImplementedError("PLAN_27 ToolPolicyGateway HITL 배치 강제 미구현")


def test_judge_run_is_separate_from_maker_run():
    # maker≠checker: judge(checker)의 run_id/trace_id가 산출(maker) run_id와 달라야 한다
    # (LangSmith t.trace_feedback 별도 child run).
    raise NotImplementedError("maker≠checker run 분리 런타임 강제 미구현")
