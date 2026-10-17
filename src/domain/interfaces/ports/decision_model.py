"""Decision 모델 포트 — 평가·채점·분류·라우팅용 구조화 확률 답 (사용자 결정 D2-2).

`ModelGatewayPort` 는 텍스트를 만들어 돌려준다. Decisions API 는 질문 목록을 받아 질문별
확률 답을 돌려주므로 `ModelResult.output_ref: str` 로는 표현할 수 없다. 그래서 별도 포트로
두되, 호출은 **같은 경계 규칙**을 지나야 한다.

- 요청은 `ModelRequest` 를 그대로 품는다. privacy 판정, 데이터 분류, 정책 버전, provider
  allowlist, 예산 원장, 감사는 텍스트 호출과 같은 값으로 검사된다.
- 근거 텍스트는 `model_request.raw_payload["messages"]` 의 user 메시지에 둔다. 비식별화와
  비정형 개인정보 검사가 이 필드를 읽기 때문이다.

## 🔒 결과는 예외가 아니다

거절, 정책 차단, 전송 실패, 계약 위반 응답은 `DecisionResult.status` 로 돌려준다. 호출자는
`answered` 가 아니면 업무를 막지 않고 자기 기본 동작으로 내려가야 한다. 예외는 프로그래밍 오류
(잘못된 요청 모양)에만 쓴다. 모델 응답의 refusal 은 질문 하나의 답이며 `answered` 안에
`RefusalAnswer` 로 들어온다.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from typing import Literal, Protocol, runtime_checkable

from src.domain.interfaces.ports.model_gateway import (
    ModelDecision,
    ModelRequest,
    ModelUsage,
    _empty_model_usage,
)
from src.domain.interfaces.ports.policy import PolicySnapshot
from src.domain.interfaces.ports.runtime_control import RuntimeIdentity, TokenBudget
from src.domain.value_objects.decision import (
    DecisionAnswer,
    DecisionQuestionSet,
    RefusalAnswer,
)

DecisionStatus = Literal["answered", "blocked", "failed", "invalid"]
"""`answered` 만 답을 가진다.

| 상태 | 뜻 | 과금 |
|---|---|---|
| answered | 계약에 맞는 답을 받았다(질문별 refusal 포함) | 있음 |
| blocked | provider 호출 전 정책, privacy, 예산 거절. 또는 정산 후 초과 | 호출 전 거절은 없음 |
| failed | 재시도 상한까지 전송 오류. 또는 설정 없음 | 확인 불가 항목은 미확정 표식 |
| invalid | 응답을 받았지만 질문 계약과 어긋났다 | 있음(받은 사용량을 정산) |
"""


@dataclass(frozen=True)
class DecisionRequest:
    """질문 집합과, 근거·신원·privacy 를 담은 `ModelRequest` 한 쌍."""

    model_request: ModelRequest
    questions: DecisionQuestionSet
    timeout_s: float | None = None
    """이 요청 한 번의 전송 대기 상한(초). `None`이면 전송 계층의 기본값을 쓴다.

    재시도가 켜져 있으면 시도마다 적용되므로 전체 대기는 `timeout_s x max_attempts`까지 늘 수 있다.
    """

    def __post_init__(self) -> None:
        timeout = self.timeout_s
        if timeout is not None and (
            isinstance(timeout, bool)
            or not isinstance(timeout, int | float)
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout_s must be a positive number of seconds")

    @property
    def request_id(self) -> str:
        return self.model_request.request_id

    @property
    def identity(self) -> RuntimeIdentity:
        return self.model_request.identity


@dataclass(frozen=True)
class DecisionResult:
    request_id: str
    status: DecisionStatus
    decision: ModelDecision
    answers: tuple[DecisionAnswer, ...] = ()
    usage: ModelUsage = field(default_factory=_empty_model_usage)
    reason: str | None = None
    """사유 코드. 요청 본문이나 응답 본문 조각을 싣지 않는다."""

    def __post_init__(self) -> None:
        if self.status != "answered" and self.answers:
            raise ValueError("only an answered result carries answers")
        if self.status == "answered" and self.decision is ModelDecision.BLOCK:
            raise ValueError("an answered result cannot be a BLOCK decision")

    @property
    def answered(self) -> bool:
        return self.status == "answered"

    @property
    def refused_names(self) -> tuple[str, ...]:
        return tuple(a.name for a in self.answers if isinstance(a, RefusalAnswer))

    def answer_for(self, name: str) -> DecisionAnswer | None:
        for answer in self.answers:
            if answer.name == name:
                return answer
        return None

    @property
    def output_ref(self) -> str | None:
        """추적용 불투명 참조. 답 내용이 아니라 SHA256 이다. 답이 없으면 None."""
        if not self.answers:
            return None
        canonical = json.dumps(
            [asdict(a) for a in self.answers],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@runtime_checkable
class DecisionModelPort(Protocol):
    """질문 집합을 묻고 질문별 확률 답을 돌려주는 단일 경계."""

    def decide(
        self,
        request: DecisionRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
    ) -> DecisionResult: ...
