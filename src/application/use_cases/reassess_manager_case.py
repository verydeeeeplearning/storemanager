"""PLAN68 K08-A: 새 사실로 접수된 업무를 다시 판단하는 run 1회의 순서를 정한다.

먼저 이 run 의 결과가 이미 기록되었는지 확인하고, 기록되었으면 모델을 다시 부르지 않는다.
다음으로 현재 업무와 근거를 읽고 모델이 run 의 도구를 실제로 호출해 다음 행동을 고른다.
마지막으로 반복·상한 규칙으로 결과를 받아들일지 정한다. 받아들이면 새 결정 version 을 저장하고
head 를 선택한다. 판단 중 사실이 바뀌어 선택이 거절되면 재판단을 다시 예약한다.
"""

from __future__ import annotations

from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_reassessment import ActionSignature
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_reassessment import (
    ManagerReassessmentJudgePort,
    ManagerReassessmentResultsPort,
    ManagerReassessmentSourcePort,
    ReassessmentOutcome,
    ReassessmentStopped,
)
from src.domain.interfaces.ports.sense import RunContext
from src.domain.services.manager_reassessment import (
    DEFAULT_MAX_REASSESSMENTS,
    ReassessmentVerdict,
    judge_reassessment,
)

_ESCALATION_REASONS = {
    ReassessmentVerdict.ESCALATE_REPEATED: "repeated_action",
    ReassessmentVerdict.ESCALATE_LIMIT: "reassessment_limit",
}


def action_signature(candidate: ManagerNextActionCandidate) -> ActionSignature:
    return ActionSignature(
        candidate.action_kind,
        candidate.tool_name,
        candidate.wait_condition,
        tuple(candidate.missing_inputs),
    )


class ReassessManagerCase:
    def __init__(
        self,
        *,
        source: ManagerReassessmentSourcePort,
        judge: ManagerReassessmentJudgePort,
        results: ManagerReassessmentResultsPort,
        max_reassessments: int = DEFAULT_MAX_REASSESSMENTS,
    ) -> None:
        if type(max_reassessments) is not int or max_reassessments < 1:
            raise InvalidValue("max_reassessments must be a positive integer")
        self._source, self._judge, self._results = source, judge, results
        self._max = max_reassessments

    def __call__(self, context: RunContext) -> ReassessmentOutcome:
        if self._source.recorded(context) is not None:
            return ReassessmentOutcome.REPLAYED
        try:
            material = self._source.load(context)
        except PermissionDenied:
            # 🔒 권한을 잃은 접수자를 대신해 원천을 읽거나 판단하지 않는다.
            return self._results.hand_over(
                context, None, reason_code="owner_access_lost", tool_calls=()
            )
        except ManagerContractConflict:
            # 약속이 먼저 닫혔거나 업무가 monitoring 을 떠났다. 판단하지 않는다. 닫힌 사유는
            # 결과 포트가 현재 상태로 다시 정해 기록한다.
            return self._results.hand_over(
                context, None, reason_code="case_unavailable", tool_calls=()
            )
        try:
            judgement = self._judge.judge(context, material.input)
        except ReassessmentStopped as stopped:
            return self._results.hand_over(
                context, material, reason_code=stopped.reason_code, tool_calls=stopped.tool_calls
            )
        verdict = judge_reassessment(
            material.previous, action_signature(judgement.candidate), max_reassessments=self._max
        )
        if verdict is not ReassessmentVerdict.ACCEPT:
            return self._results.hand_over(
                context,
                material,
                reason_code=_ESCALATION_REASONS[verdict],
                tool_calls=judgement.tool_calls,
                candidate=judgement.candidate,
            )
        try:
            self._results.publish(context, material, judgement)
        except ManagerContractConflict:
            return self._results.reserve_again(context, material, judgement)
        return ReassessmentOutcome.SELECTED
