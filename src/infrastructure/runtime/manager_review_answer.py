"""Private review receipt wording from validated plans; no model completion claims."""

from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_next_action import NextActionKind
from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue

_FEATURES = {"F03": "근무", "F05": "마진", "F06": "지원사업"}
_ACTIONS = {
    NextActionKind.READ: "자료 확인 계획",
    NextActionKind.COMPUTE: "계산 계획",
    NextActionKind.REQUEST_MISSING_INPUT: "자료 보완 필요",
    NextActionKind.PROPOSE_ACTION: "계획 검토 필요",
    NextActionKind.WAIT: "추가 확인 대기",
    NextActionKind.RECHECK: "재확인 시점 검토",
    NextActionKind.ESCALATE: "사람 판단 필요",
    NextActionKind.COMPLETION_CANDIDATE: "완료 근거 검토 필요",
}
_INPUTS = {
    "input:cost_coverage": "원가 자료",
    "input:sales_coverage": "판매 자료",
    "input:staff_response": "직원 응답",
    "input:date": "기준 날짜",
    "input:target": "대상",
    "input:grant_source": "지원사업 자료",
    "input:human_decision": "결정할 내용",
}


def manager_review_answer(
    plans: tuple[tuple[ManagerPlanPreparation, ManagerNextActionCandidate], ...],
) -> str:
    if not isinstance(plans, tuple) or not 1 <= len(plans) <= 20:
        raise InvalidValue("review answer requires bounded validated plans")
    lines = [f"검토할 업무 계획 {len(plans)}개를 준비했어요."]
    missing: set[str] = set()
    for index, (prepared, candidate) in enumerate(plans):
        if prepared.draft.item_index != index or prepared.draft.payload.feature_id not in _FEATURES:
            raise InvalidValue("review answer requires complete ordered supported items")
        feature = _FEATURES[prepared.draft.payload.feature_id]
        lines.append(f"{index + 1}. {feature}: {_ACTIONS[candidate.action_kind]}")
        missing.update(candidate.missing_inputs)
    if missing:
        lines.append("확인할 내용: " + ", ".join(_INPUTS[key] for key in sorted(missing)))
    lines.append("검토함에서 대상·기한·필요한 결정을 확인한 뒤 업무를 맡길 수 있어요.")
    # Do not turn free model summaries/reason strings into claims of completed work.
    return normalize_summary_body("\n".join(lines))
