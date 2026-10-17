"""Decision 포트를 감싸 `model.turn` 계열 span 을 낸다 (dm1, D2-2).

`TracingModelGateway` 의 규칙을 그대로 쓴다: 5단 순서, 원장 청구 값 우선, 거절은 `guardrail.block`
만, `cost_ref` 가 없으면 `model.turn` 을 내지 않고 흔적을 남기며, 모델 실패는 삼키지 않는다.
`DecisionRequest` 가 `request_id` 와 `identity` 를 노출하므로 같은 `context_for` 를 쓴다.

span 에는 답 내용이 아니라 `DecisionResult.output_ref`(답의 SHA256)만 해시로 한 번 더 싸서 싣는다.
이 경계를 쓰면 C08 이 연결한 LangSmith 와 Langfuse 두 sink 모두에서 Decision 사용량이 보인다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.interfaces.ports import DecisionRequest, DecisionResult, PolicySnapshot, TokenBudget
from src.infrastructure.observability.tracing_gateway import TracingModelGateway


@dataclass
class TracingDecisionGateway(TracingModelGateway):
    """`DecisionModelPort` 를 감싸는 데코레이터. 계약은 그대로다."""

    def decide(
        self, request: DecisionRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> DecisionResult:
        result = self._traced("decide", request, policy, budget)  # type: ignore[arg-type]
        return result  # type: ignore[return-value]
