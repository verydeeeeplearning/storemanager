"""Guardrail 스위트 — 모델 경계의 입력·출력 검증.

설계서 §7: 반드시 일어나야 하는 것은 미들웨어에 둔다. 툴 경계의 가드(마스킹·예산·
출처등급)와 달리, 여기 둘은 **모델 경계**에 선다.

- `IdentityOutputGuard`(after_model): 산출물에 섞인 사업자번호를 가린다. 마스킹이
  검색어 유입을 막는다면, 이건 모델이 낸 답에 식별정보가 새는 것을 막는다(심층 방어).
- `ModelCallBudget`(before_model): 모델 호출 수를 하드 상한으로 끊는다. 이 그래프의 run 전체
  상한이며 하위 에이전트 안의 호출은 세지 않는다.
  체크포인트에 쌓인 메시지를 세므로 `recursion_limit` 조각 한도와 승인 재개를 건너 누적된다
  (PLAN_70 Phase 4 · 4.5, 4.10). 상한에 닿으면 `ModelCallLimitReachedError` 로 멈추고, driver 가
  이를 `budget_exhausted` 로 기록한다.

훅은 상태를 읽고 갱신만 한다 — 툴 호출을 감싸지 않으므로 `wrap_tool_call`이 아니라
`before_model`/`after_model`을 쓴다.
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage

from src.domain.agents.errors import ModelCallLimitReachedError
from src.domain.agents.value_objects.masking import redact_identity


class IdentityOutputGuard(AgentMiddleware[Any, Any]):
    """모델 산출물에서 사업자번호를 가린다(after_model)."""

    def after_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        messages = state["messages"]
        if not messages:
            return None
        last = messages[-1]
        if not isinstance(last, AIMessage):
            return None

        redacted = redact_identity(last.text)
        if redacted == last.text:
            return None
        # 같은 id로 되돌려주면 메시지 리듀서가 원본을 교체한다(추가가 아니라).
        return {"messages": [AIMessage(id=last.id, content=redacted)]}


class ModelCallBudget(AgentMiddleware[Any, Any]):
    """모델 호출 수를 하드 상한으로 끊는다(before_model).

    상한에 닿으면 조용히 계속하지 않고 `ModelCallLimitReachedError`(`GuardrailError` 의 하위
    클래스)로 실행을 끊는다 - 루프가 새면 비용이 터지므로, 백스톱은 우아함보다 확실함이 먼저다.
    """

    def __init__(self, *, max_model_calls: int) -> None:
        super().__init__()
        self._max_model_calls = max_model_calls

    @property
    def max_model_calls(self) -> int:
        """허용하는 모델 호출 수. 하위 에이전트 조립이 부모 상한과 대조하려고 공개한다."""
        return self._max_model_calls

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        model_calls = sum(1 for message in state["messages"] if isinstance(message, AIMessage))
        if model_calls >= self._max_model_calls:
            msg = (
                f"모델 호출이 상한({self._max_model_calls})을 넘었습니다. "
                "루프가 수렴하지 않아 가드레일이 실행을 끊습니다."
            )
            raise ModelCallLimitReachedError(msg)
        return None
