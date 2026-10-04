"""Private review receipt wording from validated plans; no model completion claims."""

from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_message_item_result import ManagerMessageItemResult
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
# Avoids accepted/completed wording; both answers must say the same thing.
_REVIEW_CLOSING = "검토함에서 대상·기한·필요한 결정을 확인한 뒤 업무를 맡길 수 있어요."


def _plan_line(prepared: ManagerPlanPreparation, candidate: ManagerNextActionCandidate) -> str:
    feature = _FEATURES.get(prepared.draft.payload.feature_id)
    if feature is None:
        raise InvalidValue("answer requires supported planned items")
    return f"{feature}: {_ACTIONS[candidate.action_kind]}"


def _missing_line(keys: set[str]) -> list[str]:
    return ["확인할 내용: " + ", ".join(_INPUTS[key] for key in sorted(keys))] if keys else []


def manager_review_answer(
    plans: tuple[tuple[ManagerPlanPreparation, ManagerNextActionCandidate], ...],
) -> str:
    if not isinstance(plans, tuple) or not 1 <= len(plans) <= 20:
        raise InvalidValue("review answer requires bounded validated plans")
    lines = [f"검토할 업무 계획 {len(plans)}개를 준비했어요."]
    missing: set[str] = set()
    for index, (prepared, candidate) in enumerate(plans):
        if prepared.draft.item_index != index:
            raise InvalidValue("review answer requires complete ordered supported items")
        lines.append(f"{index + 1}. {_plan_line(prepared, candidate)}")
        missing.update(candidate.missing_inputs)
    lines += [*_missing_line(missing), _REVIEW_CLOSING]
    # Do not turn free model summaries/reason strings into claims of completed work.
    return normalize_summary_body("\n".join(lines))


_REASONS = {
    "unsupported": "지원 범위 밖의 요청이라 지금은 맡을 수 없어요.",
    # A supported question, responsibility, change or stop item whose owner is not wired yet.
    "owner_not_wired": "이 종류의 요청을 처리하는 기능이 아직 연결되지 않아 지금은 맡을 수 없어요.",
    "target_required": "어떤 대상인지 정해 주셔야 진행할 수 있어요.",
    "details_required": "결정할 내용을 알려 주셔야 진행할 수 있어요.",
    # Inputs are listed once below, so 20 question items stay within retained content.
    "evidence_required": "질문에 답하려면 자료가 더 필요해요.",
}


def manager_mixed_answer(
    plans: tuple[tuple[ManagerPlanPreparation, ManagerNextActionCandidate], ...],
    results: tuple[ManagerMessageItemResult, ...],
) -> str:
    """One numbered line per item, in message order: plans to review and non-work results.

    🔒 Unsupported and clarification lines never say the work was accepted or answered.
    """
    if not results or len(plans) + len(results) > 20:
        raise InvalidValue("mixed answer requires bounded plans and item results")
    lines: dict[int, str] = {}
    missing: set[str] = set()
    for prepared, candidate in plans:
        lines[prepared.draft.item_index] = _plan_line(prepared, candidate)
        missing.update(candidate.missing_inputs)
    for result in results:
        lines[result.item_index] = _REASONS[result.reason_code]
        if result.reason_code == "evidence_required":
            missing.update(result.missing_inputs)
    if sorted(lines) != list(range(len(lines))) or len(lines) != len(plans) + len(results):
        raise InvalidValue("mixed answer must cover every item exactly once")
    head = (
        f"요청 {len(lines)}개 중 검토할 업무 계획 {len(plans)}개를 준비했어요."
        if plans
        else f"요청 {len(lines)}개를 확인했어요. 지금 맡길 업무는 없어요."
    )
    body = [head, *(f"{index + 1}. {lines[index]}" for index in sorted(lines))]
    body += _missing_line(missing)
    if plans:
        body.append(_REVIEW_CLOSING)
    return normalize_summary_body("\n".join(body))
