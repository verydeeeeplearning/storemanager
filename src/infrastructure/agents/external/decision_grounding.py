"""근거 대조를 Decision predicate로 먼저 묻는다 (P71-DM2).

`ModelGrounding`은 review 슬롯 채팅 모델(deepseek-v4-pro)에 'GROUNDED 또는 UNGROUNDED 한 단어'를
묻습니다. 이 질문은 predicate("주장이 발췌에서 직접 따라오는가")이므로 Decisions API가 더 빠르고
싸게 답합니다. 이 모듈은 Decision을 **앞단**에 두고, 확신이 없을 때는 기존 경로에 그대로 넘깁니다.

| Decision 결과 | 행동 |
|---|---|
| 확률이 수락 임계값 이상 | 근거 있음. 기존 review 모델을 부르지 않는다 |
| 확률이 거절 임계값 이하 | 근거 없음. 기존 review 모델을 부르지 않는다 |
| 그 사이 | 기존 review 모델이 판단한다 |
| 거절(refusal), 형식 오류, 예외, 시간 초과 | 기존 review 모델이 판단한다 |
| 기존 review 모델도 실패 | 예외가 그대로 올라간다(근거를 대조하지 못한 채 통과시키지 않는다) |

## 모드 (P71-DMW)

- `on`: 위 표대로 Decision이 수락, 거절을 정한다.
- `shadow`: Decision을 호출하되 결과를 판정에 쓰지 않는다. 기존 review 모델이 언제나 판단하고,
  `(확률, Decision이 고른 구간, 기존 판단)`을 관측으로 보낸다. 임계값을 라벨 없이 정한 처음 며칠은
  이 모드로 일치율을 모은다. 기록이 실패해도 판정은 그대로다.
- `off`: 이 클래스를 조립하지 않는다(조립 지점이 `ModelGrounding`을 그대로 쓴다). 직접 만들어
  `off`를 주면 Decision을 부르지 않고 기존 경로에 위임한다.

## 지키는 계약

- **claim과 quotes만 보냅니다.** 분석가의 추론은 넘기지 않습니다(`GroundingPort` 계약, 설계서 7.1).
- **판정 모델과 같은 모델이면 쓰지 않습니다.** 자기 평가는 통과율만 올리므로(설계서 7.1)
  포트의 모델이 분석가 모델과 같으면 Decision을 건너뛰고 기존 경로로 갑니다.
- **발췌가 없으면 호출하지 않습니다.** 근거가 비면 이미 앞 축에서 기각되지만, 이 클래스가 단독으로
  쓰여도 '발췌 없음'을 통과시키지 않습니다.
- **임계값은 `DecisionThresholds`에서만 읽습니다.** 이 파일에는 임계값 숫자가 없습니다.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from typing import Final

from src.domain.agents.interfaces.grounding import GroundingPort
from src.domain.interfaces.ports.runtime_decision import (
    DecisionMode,
    DecisionQuestion,
    RuntimeDecisionPort,
    ShadowObservation,
    ShadowRecorder,
)
from src.domain.services.decision_routing import (
    DecisionThresholds,
    PredicateRoute,
    predicate_probability,
    route_predicate,
)

_log = logging.getLogger("storeos.agents.grounding.decision")

GROUNDING_QUESTION: Final = "claim_follows_from_quotes"
PURPOSE: Final = "store_monitor"

_INSTRUCTIONS: Final = (
    "주장이 아래 원문 발췌에서 직접 따라오는가. "
    "오직 원문 발췌만 근거로 삼고 세상 지식이나 추측을 더하지 않는다. "
    "발췌가 주장을 부분적으로만 뒷받침하거나 애매하면 참일 확률을 낮게 본다."
)


def _same_model(left: str | None, right: str) -> bool:
    """`deepseek:deepseek-v4-flash`와 `deepseek-v4-flash`를 같은 모델로 본다."""
    if not left or not right:
        return False
    return left.split(":")[-1].strip().lower() == right.split(":")[-1].strip().lower()


@dataclass(frozen=True, slots=True)
class DecisionGrounding:
    """`GroundingPort` 구현. Decision 우선, 불확실하면 기존 구현으로 위임."""

    decisions: RuntimeDecisionPort
    fallback: GroundingPort
    thresholds: DecisionThresholds
    analyst_model: str | None
    run_id: str
    mode: DecisionMode = DecisionMode.ON
    shadow: ShadowRecorder | None = None
    """그림자 관측을 받는 쪽. 없으면 관측 없이 기존 판단만 쓴다."""

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        if not quotes:
            return False
        if self.mode is DecisionMode.OFF:
            return self.fallback.is_grounded(claim, quotes)
        if _same_model(self.analyst_model, self.decisions.model_name):
            _log.info("grounding decision skipped: same model as the analyst")
            return self.fallback.is_grounded(claim, quotes)

        request_id = self._request_id(claim, quotes)
        probability = self._ask(claim, quotes, request_id)
        route = (
            None
            if probability is None
            else route_predicate(
                probability,
                accept_min=self.thresholds.grounding_accept_min,
                reject_max=self.thresholds.grounding_reject_max,
            )
        )
        if self.mode is DecisionMode.SHADOW:
            return self._judge_in_shadow(claim, quotes, request_id, probability, route)
        if route is None:
            return self.fallback.is_grounded(claim, quotes)
        _log.info("grounding decision route=%s", route.value)
        if route is PredicateRoute.ACCEPT:
            return True
        if route is PredicateRoute.REJECT:
            return False
        return self.fallback.is_grounded(claim, quotes)

    def _judge_in_shadow(
        self,
        claim: str,
        quotes: tuple[str, ...],
        request_id: str,
        probability: float | None,
        route: PredicateRoute | None,
    ) -> bool:
        """기존 판단을 그대로 돌려주고, Decision이 고른 구간과 나란히 기록한다.

        기존 경로가 실패하면 예외가 그대로 올라가고 관측은 남기지 않는다. 기존 판단이 없으면
        비교할 쌍이 없고, 근거를 대조하지 못한 채 통과시키지 않는다는 규칙도 그대로다.
        """
        existing = self.fallback.is_grounded(claim, quotes)
        decided = "unavailable" if route is None else route.value
        _log.info("grounding decision shadow route=%s", decided)
        self._observe(
            ShadowObservation(
                consumer="grounding",
                request_id=request_id,
                probability=probability,
                decision=decided,
                existing="grounded" if existing else "ungrounded",
            )
        )
        return existing

    def _observe(self, observation: ShadowObservation) -> None:
        if self.shadow is None:
            return
        try:
            self.shadow.record_shadow(observation)
        except Exception as exc:  # noqa: BLE001 - 관측 실패가 판정을 바꾸면 안 된다.
            _log.warning(
                "grounding shadow record failed (%s); judgment unchanged", type(exc).__name__
            )

    def _request_id(self, claim: str, quotes: tuple[str, ...]) -> str:
        digest = hashlib.sha256("\n".join((claim, *quotes)).encode("utf-8")).hexdigest()[:12]
        return f"ground:{self.run_id}:{digest}"

    def _ask(self, claim: str, quotes: tuple[str, ...], request_id: str) -> float | None:
        """사용할 수 있는 확률 또는 `None`. `None`은 기존 경로로 내려가는 신호입니다."""
        quoted = "\n".join(f"- {quote}" for quote in quotes)
        try:
            answers = self.decisions.decide(
                input=f"주장:\n{claim}\n\n원문 발췌:\n{quoted}",
                questions=(
                    DecisionQuestion(
                        kind="predicate", name=GROUNDING_QUESTION, instructions=_INSTRUCTIONS
                    ),
                ),
                purpose=PURPOSE,
                request_id=request_id,
                timeout_s=self.thresholds.grounding_timeout_s,
            )
        except Exception as exc:  # noqa: BLE001 - 어떤 실패든 기존 경로가 판단한다.
            # 주장과 발췌는 로그에 남기지 않는다. 예외 종류만 남긴다.
            _log.warning("grounding decision unavailable (%s); falling back", type(exc).__name__)
            return None
        probability = predicate_probability(answers, GROUNDING_QUESTION)
        if probability is None:
            _log.warning("grounding decision answer unusable; falling back")
        return probability
