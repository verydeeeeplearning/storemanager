"""Decision이 근거 축에 들어와도 결정론 축(정책)은 그대로 먼저 이긴다 (P71-DM2, SPEC §5.1).

`DisposeJudgmentUseCase`의 4축 중 근거 대조만 모델 판단이고, 근거 없음, 부적격, 중복, 기한,
일일 예산은 코드 규칙입니다. 근거 대조가 Decision으로 바뀐 뒤에도 다음이 성립해야 합니다.

- 규칙 축이 끝낸 후보는 Decision을 부르지 않습니다(질문 문장이 외부로 나가지 않고 비용도 없다).
- Decision이 어떤 확률을 내도 규칙 축의 결과는 바뀌지 않습니다.
- Decision이 통과를 내도 예산 경합은 그대로 적용됩니다.
"""

from __future__ import annotations

from datetime import date

from src.domain.agents.value_objects.enums import DispositionReason, Verdict
from src.domain.agents.value_objects.ids import CaseId
from src.domain.services.decision_routing import DEFAULT_DECISION_THRESHOLDS
from src.infrastructure.agents.external.decision_grounding import (
    GROUNDING_QUESTION,
    DecisionGrounding,
)

from test.support.runtime_decision import ScriptedDecisionPort, predicate_reply
from test.unit.agents.application.test_dispose_judgment import (
    STORE,
    build,
    candidate,
)


class _ForbiddenFallback:
    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        raise AssertionError("이 시험에서 기존 review 모델은 불리면 안 된다")


def _decision_grounding(probability: float) -> tuple[DecisionGrounding, ScriptedDecisionPort]:
    port = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, probability))
    grounding = DecisionGrounding(
        port,
        fallback=_ForbiddenFallback(),
        thresholds=DEFAULT_DECISION_THRESHOLDS,
        analyst_model="deepseek:deepseek-v4-flash",
        run_id="run-policy",
    )
    return grounding, port


def test_a_confident_decision_lets_a_clean_candidate_pass() -> None:
    grounding, port = _decision_grounding(0.99)
    use_case, _ = build(grounding=grounding)  # type: ignore[arg-type]

    assert use_case.execute(STORE, candidate()).disposition.verdict is Verdict.PASS
    assert len(port.calls) == 1


def test_a_confident_decision_cannot_rescue_a_candidate_without_evidence() -> None:
    grounding, port = _decision_grounding(1.0)
    use_case, _ = build(grounding=grounding)  # type: ignore[arg-type]

    disposition = use_case.execute(STORE, candidate(evidence=())).disposition

    assert disposition.verdict is Verdict.REJECT
    assert disposition.reason is DispositionReason.NO_EVIDENCE
    assert port.calls == []


def test_a_confident_decision_cannot_make_an_ineligible_candidate_eligible() -> None:
    grounding, port = _decision_grounding(1.0)
    use_case, _ = build(grounding=grounding)  # type: ignore[arg-type]

    disposition = use_case.execute(STORE, candidate(deadline=date(2026, 8, 1))).disposition

    assert disposition.verdict is Verdict.REJECT
    assert disposition.reason is DispositionReason.NOT_ELIGIBLE
    assert port.calls == []


def test_a_confident_decision_cannot_undo_a_merge() -> None:
    grounding, port = _decision_grounding(1.0)
    use_case, _ = build(grounding=grounding, existing_case=CaseId("case-0007"))  # type: ignore[arg-type]

    disposition = use_case.execute(STORE, candidate()).disposition

    assert disposition.verdict is Verdict.MERGE
    assert port.calls == []


def test_a_confident_decision_cannot_exceed_the_daily_budget() -> None:
    grounding, _ = _decision_grounding(1.0)
    use_case, _ = build(grounding=grounding, emitted_today=5, daily_budget=5)  # type: ignore[arg-type]

    disposition = use_case.execute(STORE, candidate()).disposition

    assert disposition.verdict is not Verdict.PASS
    assert disposition.reason is not DispositionReason.PASSED


def test_a_confidently_ungrounded_claim_is_rejected_for_grounding() -> None:
    grounding, _ = _decision_grounding(0.0)
    use_case, _ = build(grounding=grounding)  # type: ignore[arg-type]

    disposition = use_case.execute(STORE, candidate()).disposition

    assert disposition.verdict is Verdict.REJECT
    assert disposition.reason is DispositionReason.GROUNDING_FAILED
