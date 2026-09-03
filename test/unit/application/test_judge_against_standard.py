"""PLAN_61 Phase 5.5·5.7·5.8·5.13 — 기준이 없어도 돌고, 약하면 단정하지 않는다.

🔴 이 use case 의 시험은 *"판정이 맞는가"* 가 아니다. **기준이 0인 매장에서 제품이
돌아가는가**, 그리고 **약한 근거가 강한 말을 하지 못하는가** 다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from src.application.use_cases.judge_against_standard import (
    JudgeAsk,
    JudgeDecision,
    judge_against_standard,
)
from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.entities.judge_result import JudgeResult, ObservationRecord
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import Observation, WorkflowBinding
from src.domain.services.grounding_scope import AdmittedGrounds
from src.domain.value_objects.enums import AutonomyLevel

_TPL = "cccccccc-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TENANT = "11111111-1111-1111-1111-111111111111"

_OBSERVED = Grounding(
    kind=GroundingKind.OBSERVED,
    observed_lo=2.0,
    observed_hi=5.0,
    observed_n=30,
    observed_window_days=14,
    observed_metric=ObservedMetric.DEGREES_CELSIUS,
)
_DEFAULT = Grounding(kind=GroundingKind.DEFAULT, default_source="industry:cafe")
_CONFIRMED = Grounding(
    kind=GroundingKind.CONFIRMED,
    confirmed_by="owner-1",
    confirmed_at=datetime(2026, 8, 31, tzinfo=UTC),
)

_BINDING = WorkflowBinding(
    pattern_id="P1", declaration_ref=f"template:{_TPL}@1", subject_ref=f"store:{_STORE}"
)
_OBSERVATION = Observation(
    capability="exe01", summary_ref="obs:1", signals={"reading_c": "9", "count": "10"}
)


class _Repo:
    """`GroundingRepositoryPort` 페이크. 🔴 **빈 집합이 정상 상태다**(M0)."""

    def __init__(self, admitted: AdmittedGrounds) -> None:
        self.admitted = admitted
        self.calls: list[tuple[str, str, str]] = []

    def admitted_for(
        self, *, tenant_id: str, declaration_ref: str, item_id: str
    ) -> AdmittedGrounds:
        self.calls.append((tenant_id, declaration_ref, item_id))
        return self.admitted


def _run(
    *,
    admitted: AdmittedGrounds,
    decision: JudgeDecision | None = None,
    autonomy: AutonomyLevel = AutonomyLevel.L3,
    confidence_floor: float = 0.6,
    repo: _Repo | None = None,
) -> Any:
    seen: list[JudgeAsk] = []

    def _judge(ask: JudgeAsk) -> JudgeDecision:
        seen.append(ask)
        assert decision is not None, "빈 admitted 경로에서는 판정자가 불리면 안 된다"
        return decision

    store = repo or _Repo(admitted)
    result = judge_against_standard(
        binding=_BINDING,
        tenant_id=_TENANT,
        item_id="fridge",
        observation=_OBSERVATION,
        judge=_judge,
        autonomy_level=autonomy,
        groundings=store,
        confidence_floor=confidence_floor,
    )
    return result, seen, store


# ── 5.5 M0: 기준이 없어도 돈다 ───────────────────────────────────────────────


def test_no_standard_records_an_observation_instead_of_judging() -> None:
    """🔴 기준이 0이어도 **돈다.** 예외를 내면 이 제품의 **기본 상태**가 fail-closed 된다."""
    result, seen, _ = _run(admitted=AdmittedGrounds())

    assert isinstance(result, ObservationRecord)
    assert result.summary_ref == "obs:1"
    assert dict(result.signals)["reading_c"] == "9"
    assert result.note, "왜 판정 안 했는지 화면이 말할 수 있어야 한다"


def test_no_standard_does_not_even_ask_the_model() -> None:
    """🥇 **모델을 부르지 않는다.** 부르면 근거 없이 답할 기회를 주는 것이고, 돈도 든다."""
    _, seen, _ = _run(admitted=AdmittedGrounds())

    assert seen == []


def test_the_repository_is_scoped_by_tenant_and_pinned_declaration() -> None:
    """🔒 조회가 **핀된 선언**으로 간다 — 최신이 아니라 이 run 이 시작할 때의 그것."""
    _, _, repo = _run(admitted=AdmittedGrounds())

    assert repo.calls == [(_TENANT, f"template:{_TPL}@1", "fridge")]


# ── 5.5·5.6 M1: 신호까지, 단정 금지 ──────────────────────────────────────────


def test_m1_produces_a_signal_and_never_a_verdict() -> None:
    admitted = AdmittedGrounds(observations=(_OBSERVED,))
    decision = JudgeDecision(
        rationale="평소 2~5도인데 9도입니다",
        confidence=0.95,
        groundings=(_OBSERVED,),
        signal="평소와 다른데 맞나요?",
    )

    result, _, _ = _run(admitted=admitted, decision=decision)

    assert isinstance(result, JudgeResult)
    assert result.status is None
    assert result.signal
    assert not result.may_block


def test_a_model_that_asserts_on_m1_evidence_is_refused() -> None:
    """🔒 모델이 규칙을 어기면 **결과가 안 만들어진다.** 프롬프트가 아니라 생성자가 막는다."""
    admitted = AdmittedGrounds(observations=(_OBSERVED,))
    decision = JudgeDecision(
        rationale="기준 초과입니다", confidence=0.95, groundings=(_OBSERVED,), status="FAIL"
    )

    with pytest.raises(InvalidValue, match="단정할 수 없다"):
        _run(admitted=admitted, decision=decision)


def test_a_default_only_judgment_is_marked_provisional() -> None:
    """업종 기본값뿐이면 화면이 **'임시 기준'** 이라 말한다(Q4)."""
    admitted = AdmittedGrounds(default_sources=frozenset({"industry:cafe"}))
    decision = JudgeDecision(
        rationale="카페 기본값 기준 5도",
        confidence=0.8,
        groundings=(_DEFAULT,),
        signal="업종 기본값으로는 벗어납니다 — 맞나요?",
    )

    result, _, _ = _run(admitted=admitted, decision=decision)

    assert isinstance(result, JudgeResult)
    assert result.provisional is True


# ── 5.4 지어낸 근거 ──────────────────────────────────────────────────────────


def test_a_fabricated_grounding_discards_the_judgment() -> None:
    """admitted 밖의 근거를 대면 판정 **전체**를 버린다."""
    admitted = AdmittedGrounds(observations=(_OBSERVED,))
    inflated = Grounding(
        kind=GroundingKind.OBSERVED,
        observed_lo=2.0,
        observed_hi=5.0,
        observed_n=200,
        observed_window_days=14,
        observed_metric=ObservedMetric.DEGREES_CELSIUS,
    )
    decision = JudgeDecision(
        rationale="200건 관측", confidence=0.9, groundings=(inflated,), signal="다릅니다"
    )

    with pytest.raises(InvalidValue, match="실제 관측"):
        _run(admitted=admitted, decision=decision)


def test_a_judgment_with_no_groundings_is_refused() -> None:
    admitted = AdmittedGrounds(observations=(_OBSERVED,))
    decision = JudgeDecision(rationale="그냥 FAIL", confidence=0.9, groundings=())

    with pytest.raises(InvalidValue, match="근거가 없다"):
        _run(admitted=admitted, decision=decision)


# ── 5.7 escalation ───────────────────────────────────────────────────────────


def _m2_decision(confidence: float) -> JudgeDecision:
    return JudgeDecision(
        rationale="확인된 기준 5도 이하, 관측 9도",
        confidence=confidence,
        groundings=(_CONFIRMED,),
        status="FAIL",
    )


def test_low_confidence_escalates() -> None:
    admitted = AdmittedGrounds(confirmations=(_CONFIRMED,))
    result, _, _ = _run(admitted=admitted, decision=_m2_decision(0.4))

    assert isinstance(result, JudgeResult)
    assert result.escalated is True


def test_high_confidence_does_not_escalate() -> None:
    """🥇 **양성 대조** — 이것이 없으면 *"전부 escalate"* 도 위를 통과한다."""
    admitted = AdmittedGrounds(confirmations=(_CONFIRMED,))
    result, _, _ = _run(admitted=admitted, decision=_m2_decision(0.95))

    assert isinstance(result, JudgeResult)
    assert result.escalated is False


def test_autonomy_below_l3_escalates() -> None:
    """🔒 `evaluate_manual_check` 의 `_MIN_AUTONOMY` 규율을 승계한다."""
    admitted = AdmittedGrounds(confirmations=(_CONFIRMED,))
    result, _, _ = _run(admitted=admitted, decision=_m2_decision(0.95), autonomy=AutonomyLevel.L2)

    assert isinstance(result, JudgeResult)
    assert result.escalated is True


def test_low_maturity_does_not_double_escalate() -> None:
    """🔴 M1 은 **이미** 확인 요청이다. escalated 를 또 세우면 **알림이 두 번 간다** —
    점주는 같은 건을 두 번 보고, 하나를 처리하면 나머지가 유령으로 남는다."""
    admitted = AdmittedGrounds(observations=(_OBSERVED,))
    decision = JudgeDecision(
        rationale="평소와 다릅니다",
        confidence=0.1,  # 바닥보다 한참 낮다
        groundings=(_OBSERVED,),
        signal="평소와 다른데 맞나요?",
    )

    result, _, _ = _run(admitted=admitted, decision=decision, autonomy=AutonomyLevel.L0)

    assert isinstance(result, JudgeResult)
    assert result.escalated is False


# ── 5.8 구조화 계약 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("bad", [{"status": "PASS"}, "PASS", 1, None])
def test_the_judge_must_return_the_contract_type(bad: object) -> None:
    """🔒 dict·문자열은 결과가 아니다 — `ManualCheckEvalResult` 의 규율을 승계한다."""
    admitted = AdmittedGrounds(confirmations=(_CONFIRMED,))

    def _bad_judge(ask: JudgeAsk) -> Any:
        return bad

    with pytest.raises((InvalidValue, AttributeError, TypeError)):
        judge_against_standard(
            binding=_BINDING,
            tenant_id=_TENANT,
            item_id="fridge",
            observation=_OBSERVATION,
            judge=_bad_judge,
            autonomy_level=AutonomyLevel.L3,
            groundings=_Repo(admitted),
        )


def test_the_fake_repo_satisfies_the_port() -> None:
    """🔒 페이크가 계약을 만족하는지 여기서 확인한다 — 안 하면 이 파일의 초록이
    *"내가 만든 것과 내가 만든 것이 맞는다"* 가 된다."""
    from src.domain.interfaces.ports import GroundingRepositoryPort

    assert isinstance(_Repo(AdmittedGrounds()), GroundingRepositoryPort)
