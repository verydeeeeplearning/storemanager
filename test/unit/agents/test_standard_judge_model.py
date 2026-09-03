"""판정자가 **실제로 모델을 부른다** — 그리고 근거를 지어낼 수 없다 (PLAN_61 Phase 9.4).

## 🔴 이 어댑터가 없으면 Phase 5 는 호출자가 없다

`judge_against_standard` 는 `JudgeModel` 을 **주입받는다**. 그 구현이 production 에 0건이라
(2026-08-31 실측, `test_the_judge_has_no_caller`) 판정 경로 전체가 테스트에서만 돌았다.

## 🥇 인용은 **서버가 매긴 번호**로만 한다

모델에게 근거를 *"적어 내라"* 고 하면 그것은 지어낼 수 있는 자리가 된다. 그래서 서버가
쓸 수 있는 근거를 열거해 번호를 매기고, 모델은 **번호만** 고른다 — 없는 번호는 거부다.
`verify_groundings` 는 그 뒤의 두 번째 벽으로 남는다([[sensor-fires-boundary-may-be-wrong]]).

## ⚠️ 모델이 단정하려 하면 **내려 적되 기록한다**

M1 근거로 `PASS` 를 내면 `JudgeResult` 생성자가 `InvalidValue` 를 낸다. 그것을 그대로
흘리면 모델 응답 한 번이 그 매장의 선언 run 전체를 죽인다. 그렇다고 조용히 지우면
모델이 규율을 어긴 사실이 사라진다 — 내려 적고 **이유에 남긴다.**
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from src.application.use_cases.judge_against_standard import JudgeAsk
from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    ModelDecision,
    Observation,
    RuntimeControlKnobs,
    TokenBudget,
)
from src.domain.services.grounding_scope import AdmittedGrounds

from test.builders import make_identity, make_policy

pytestmark = [pytest.mark.security]

_TENANT = "11111111-1111-4111-8111-111111111111"

_OBSERVED = Grounding(
    kind=GroundingKind.OBSERVED,
    observed_lo=2.0,
    observed_hi=4.0,
    observed_n=12,
    observed_window_days=30,
    observed_metric=ObservedMetric.MINUTES_FROM_DUE,
)
_CONFIRMED = Grounding(
    kind=GroundingKind.CONFIRMED,
    confirmed_by="owner-1",
    confirmed_at=datetime(2026, 8, 20, 3, 0, tzinfo=UTC),
)
_DEFAULT_SOURCE = "industry:cafe"


class _Gateway:
    """모델 경계 대역. 🔒 **응답 문자열만** 정한다 — 파싱·매핑이 이 파일의 과녁이다."""

    def __init__(self, text: str, *, decision: Any = ModelDecision.EXECUTE) -> None:
        self.text = text
        self.decision = decision
        self.requests: list[Any] = []

    def complete(self, request: Any, _policy: Any, budget: Any) -> Any:
        self.requests.append((request, budget))
        return type(
            "R",
            (),
            {
                "request_id": request.request_id,
                "decision": self.decision,
                "output_ref": self.text,
                "reason": "차단 사유",
                "tool_calls": (),
            },
        )()


def _ctx() -> Any:
    from src.domain.interfaces.ports import RunContext

    return RunContext(
        identity=make_identity(tenant_id=_TENANT),
        policy=make_policy(provider_allowlist=("deepseek",)),
        control=RuntimeControlKnobs(
            max_turns=4,
            token_budget=TokenBudget(
                max_input_tokens=8_000, max_output_tokens=1_024, max_cost_krw=800
            ),
        ),
        capability="exe01",
    )


def _ask(admitted: AdmittedGrounds) -> JudgeAsk:
    return JudgeAsk(
        subject_ref="store:33333333-3333-4333-8333-333333333333",
        item_id="fridge",
        observation=Observation(
            capability="exe01", summary_ref="obs:1", signals={"row_count": "3"}
        ),
        admitted=admitted,
    )


def _model(gateway: _Gateway) -> Any:
    from src.infrastructure.agents.standard_judge import build_standard_judge_model

    ctx = _ctx()
    return build_standard_judge_model(ctx=ctx, gateway=gateway, budget=ctx.control.token_budget)


# ── 인용은 번호로만 ────────────────────────────────────────────────────────


def test_the_model_can_only_cite_grounds_the_server_enumerated() -> None:
    """🥇 모델이 고른 번호가 **서버가 준 그 근거 객체**로 되돌아온다."""
    gateway = _Gateway(
        json.dumps(
            {
                "cites": [1],
                "signal": "평소보다 늦었는데 맞나요?",
                "rationale": "관측 범위 안",
                "confidence": 0.8,
            }
        )
    )

    decision = _model(gateway)(_ask(AdmittedGrounds(observations=(_OBSERVED,))))

    assert decision.groundings == (_OBSERVED,)
    assert decision.rationale == "관측 범위 안"
    assert decision.confidence == pytest.approx(0.8)


def test_an_out_of_range_citation_is_refused_not_clamped() -> None:
    """🔴 없는 번호를 **가장 가까운 것으로 접지 않는다** — 접으면 지어낸 인용이 통과한다."""
    gateway = _Gateway(json.dumps({"cites": [7], "rationale": "…", "confidence": 0.9}))

    with pytest.raises(InvalidValue, match="번호|citation"):
        _model(gateway)(_ask(AdmittedGrounds(observations=(_OBSERVED,))))


def test_citing_nothing_is_refused_here_rather_than_downstream() -> None:
    """⚠️ 아래(`judge_against_standard`)도 막지만, 여기서 막아야 **원인이 보인다.**"""
    gateway = _Gateway(json.dumps({"cites": [], "rationale": "그냥", "confidence": 0.9}))

    with pytest.raises(InvalidValue, match="근거"):
        _model(gateway)(_ask(AdmittedGrounds(observations=(_OBSERVED,))))


def test_the_prompt_actually_carries_the_admitted_grounds() -> None:
    """🔒 **양성 대조.** 근거가 프롬프트에 안 실리면 위 단언들은 빈 방을 지킨다."""
    gateway = _Gateway(
        json.dumps({"cites": [1, 2], "status": "PASS", "rationale": "확인됨", "confidence": 0.9})
    )
    admitted = AdmittedGrounds(observations=(_OBSERVED,), confirmations=(_CONFIRMED,))

    _model(gateway)(_ask(admitted))

    prompt = gateway.requests[0][0].raw_payload["prompt"]
    assert "owner-1" in prompt, "확인 근거가 모델에 안 갔다"
    assert "30" in prompt and "12" in prompt, "관측 분포가 모델에 안 갔다"
    # 🔒 예산도 **run 의 것**이다 — 여기서 상수를 쓰면 분류용 상한이 문장 생성을 자른다
    #    ([[max-tokens-is-not-answer-length]]).
    assert gateway.requests[0][1].max_output_tokens == 1_024


# ── 차단·파싱 실패는 판정이 아니다 ─────────────────────────────────────────


def test_a_blocked_model_call_does_not_become_a_judgment() -> None:
    """🔴 차단을 판정으로 바꾸면 게이트웨이가 막은 것이 **PASS 로 새어 나간다.**"""
    gateway = _Gateway("", decision=ModelDecision.BLOCK)

    with pytest.raises(InvalidValue, match="차단|blocked"):
        _model(gateway)(_ask(AdmittedGrounds(observations=(_OBSERVED,))))


def test_an_unparseable_response_is_not_a_default_pass() -> None:
    """⚠️ 응답이 잘리면 **빈 문자열**이 온다 — 그것을 기본값으로 메우지 않는다."""
    gateway = _Gateway("")

    with pytest.raises(InvalidValue, match="응답|JSON"):
        _model(gateway)(_ask(AdmittedGrounds(observations=(_OBSERVED,))))


# ── 단정 규율 ──────────────────────────────────────────────────────────────


def test_an_over_assertion_on_m1_evidence_is_downgraded_and_recorded() -> None:
    """🔴 모델이 M1 근거로 `PASS` 를 내면 **내려 적되 그 사실을 남긴다.**

    ⚠️ 그대로 흘리면 `JudgeResult` 생성자가 `InvalidValue` 를 내고, 그 예외가 엔진의
    `judge` 노드를 죽여 **그 매장의 선언 run 전체**가 실패한다. 조용히 지우면 모델이
    규율을 어긴 사실이 사라진다.
    """
    gateway = _Gateway(
        json.dumps({"cites": [1], "status": "PASS", "rationale": "괜찮아 보임", "confidence": 0.95})
    )

    decision = _model(gateway)(_ask(AdmittedGrounds(observations=(_OBSERVED,))))

    assert decision.status is None, "M1 인데 단정이 그대로 통과했다"
    assert decision.signal, "단정을 내렸으면 확인 요청이 그 자리를 채워야 한다"
    assert "단정" in decision.rationale, f"내려 적은 사실이 안 남았다: {decision.rationale!r}"


def test_a_confirmed_ground_lets_the_model_assert() -> None:
    """🔒 **양성 대조.** 위 규율이 M2 까지 눌러 버리면 이 제품은 아무것도 단정 못 한다."""
    gateway = _Gateway(
        json.dumps({"cites": [1], "status": "FAIL", "rationale": "기준 벗어남", "confidence": 0.9})
    )

    decision = _model(gateway)(_ask(AdmittedGrounds(confirmations=(_CONFIRMED,))))

    assert decision.status == "FAIL"
    assert decision.groundings == (_CONFIRMED,)


def test_a_default_source_is_citable_by_number_too() -> None:
    """업종 기본값도 근거다(M1) — 번호 체계가 종류를 가리지 않는다."""
    gateway = _Gateway(
        json.dumps(
            {
                "cites": [1],
                "signal": "임시 기준인데 맞나요?",
                "rationale": "임시 기준",
                "confidence": 0.5,
            }
        )
    )

    decision = _model(gateway)(_ask(AdmittedGrounds(default_sources=frozenset({_DEFAULT_SOURCE}))))

    assert decision.groundings[0].kind is GroundingKind.DEFAULT
    assert decision.groundings[0].default_source == _DEFAULT_SOURCE


# ── 검증할 수 없는 종류는 통과시키지 않는다 ────────────────────────────────


def test_document_grounds_are_refused_because_this_adapter_cannot_hash_them() -> None:
    """🔴 `DOCUMENT` 근거는 sha256 발췌 해시가 필수인데 `AdmittedGrounds.documents` 는
    `doc_id -> 쪽 수` 뿐이다 — 해시를 지어내면 *"해시가 있다"* 가 비교 불가능한 값이 된다.

    ⚠️ 지금 `PostgresGroundingRepository` 가 `documents={}` 로 fail-closed 하므로 이 분기는
    돌지 않는다. 돌기 시작하면 **조용히 무시하지 말고 여기서 죽어야** 한다 — 무시하면
    문서를 가진 고객의 M3 근거가 판정에서 사라지는데 화면은 정상이다.
    """
    gateway = _Gateway(json.dumps({"cites": [1], "rationale": "…", "confidence": 0.9}))

    with pytest.raises(InvalidValue, match="문서|document"):
        _model(gateway)(_ask(AdmittedGrounds(observations=(_OBSERVED,), documents={"doc-1": 4})))


def test_neither_a_verdict_nor_a_signal_is_a_format_failure_not_a_default() -> None:
    """⚠️ 위 내려적기와 **다른 자리**다. 단정도 신호도 없으면 모델이 형식을 안 지킨 것이고,
    그것을 기본 문장으로 메우면 답을 안 한 사실이 사라진다."""
    gateway = _Gateway(json.dumps({"cites": [1], "rationale": "음", "confidence": 0.5}))

    with pytest.raises(InvalidValue, match="확인 요청"):
        _model(gateway)(_ask(AdmittedGrounds(observations=(_OBSERVED,))))


def test_may_assert_is_recomputed_from_what_the_model_actually_cited() -> None:
    """🔴 확인된 근거가 **있어도** 모델이 관측만 인용하면 그 판정은 M1 이다.

    ⚠️ 서버가 준 목록(citable)으로 세면 `JudgeResult` 생성자가 그 뒤에서 `InvalidValue` 를
    내고, 그 예외가 엔진의 judge 노드를 죽여 **그 매장의 선언 run 전체**가 실패한다.
    내가 처음에 그렇게 짰고 이 단언이 잡았다.
    """
    gateway = _Gateway(
        json.dumps({"cites": [1], "status": "PASS", "rationale": "괜찮음", "confidence": 0.9})
    )
    # 확인 근거가 목록에는 있다 — 그러나 모델은 1번(관측)만 인용했다.
    admitted = AdmittedGrounds(observations=(_OBSERVED,), confirmations=(_CONFIRMED,))

    decision = _model(gateway)(_ask(admitted))

    assert decision.groundings == (_OBSERVED,)
    assert decision.status is None, "인용하지 않은 확인 근거가 단정을 허락했다"
    assert decision.signal


def test_citing_a_confirmed_ground_without_a_verdict_is_refused() -> None:
    """⚠️ M2 이상은 **단정해야** 한다 — 신호로 접으면 확인된 기준이 영원히 물어보기만 한다."""
    gateway = _Gateway(
        json.dumps(
            {"cites": [1], "signal": "맞나요?", "confidence": 0.9, "rationale": "확인은 됐는데"}
        )
    )

    with pytest.raises(InvalidValue, match="판정을 내지 않았다"):
        _model(gateway)(_ask(AdmittedGrounds(confirmations=(_CONFIRMED,))))
