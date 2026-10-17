"""모델 경계 관측 — 포트를 감싸는 데코레이터 (PLAN_51 Phase 5a).

## 왜 데코레이터인가 (원안의 choke point 를 철회했다)

원안은 `StaticModelGateway._record_event` 를 단일 발화 지점으로 골랐다. 두 가지가 틀렸다:

1. 그 함수는 **성공 경로에서 1회**만 호출된다 → `privacy.policy_decision` → `redaction.apply`
   → `model.turn` → `output.sanitize` → `eval.sample_decision` 5단 순서를 낼 수 없다
2. 그 지점이 받는 것은 정제본이 아니라 **원문**이다(`request.raw_payload`). 정제본은 `_run` 의
   지역변수이고 감사 `entry` 에는 `actor_id` 가 이미 들어 있다 —
   **가장 짧은 구현이 가장 위험한 구현이었다**

포트를 감싸면 게이트웨이 본문은 **0줄** 바뀌지 않는다. 경계에서만 발화하므로
`test_langfuse_boundary.py` 규약(redaction 우회 경로 금지)과도 정합한다.

## 무엇을 싣나 — ref 만 (D-7 전제)

*"파기 요청 시 ref 만 남기면 충분"* 이라는 결정의 전제가 **관측에 원문이 없다**는 것이다.
`ModelResult.output_ref` 는 `output_schema_ref` 가 없으면 **모델 원문 텍스트**이므로
그대로 실으면 안 된다. 여기서는 해싱한다 — `_safe_ref` 가 발화 쪽에서 한 번 더 걸러 주지만,
**경계에서 먼저 좁히는 것**이 이 결정의 전제를 지키는 방법이다.

## 🚨 관측이 모델 호출을 죽이지 않는다

`model.turn` 은 `cost_ref` 없이 발화하면 raise 한다(파이썬 + DB CHECK 이중). 그리고
`model_cost_ref` 는 prod 에서 정산 원장 행이 없으면 `None` 이다. 그때 발화가 raise 하면
`tick.py:196-206` 이 lease 를 반납하고 다시 raise 하므로 **결정론적 무한 재시도**가 된다.

그래서 이 데코레이터는:

- 발화에 **`record_guarded`** 만 쓴다(Phase 1)
- `cost_ref` 가 없으면 `model.turn` 을 **아예 내지 않고** `guardrail.block` 으로 흔적을 남긴다 —
  조용히 건너뛰면 커버리지 판정이 "모델을 안 썼다"로 읽는다
- 모델 **실패는 삼키지 않는다.** 관측 실패와 제품 실패는 다르다
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any

from src.domain.interfaces.ports import (
    EmbeddingResult,
    ModelRequest,
    ModelResult,
    PolicySnapshot,
    TokenBudget,
)

_log = logging.getLogger(__name__)


def _content_ref(kind: str, value: str | None) -> str | None:
    """본문일 수 있는 값을 **경계에서** 불투명하게 만든다.

    이미 ref 모양이어도 해싱한다 — 여기서 "이건 ref 겠지" 를 판정하는 순간 Phase 0이 닫은
    통과형 분기가 다시 생긴다. 조인이 필요한 값은 호출자가 명시적으로 넘긴다.
    """
    if value is None:
        return None
    return f"{kind}:sha256:{sha256(value.encode()).hexdigest()}"


@dataclass
class TracingModelGateway:
    """`ModelGatewayPort` 를 감싸 모델 경계 span 을 낸다. 계약은 그대로다."""

    inner: Any
    tracer: Any
    context_for: Any
    last_cost_ref: str | None = field(default=None, init=False)

    def complete(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return self._traced("complete", request, policy, budget)

    def classify(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return self._traced("classify", request, policy, budget)

    def embed(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> EmbeddingResult:
        """임베딩은 텍스트 생성 경로가 아니다 — `model.turn` 어휘를 쓰지 않는다."""
        return self.inner.embed(request, policy, budget)

    def _traced(
        self, method: str, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        ctx = self.context_for(request)
        key = request.request_id
        self._emit(ctx, "privacy.policy_decision", f"model:{key}:privacy")
        self._emit(ctx, "redaction.apply", f"model:{key}:redact")
        try:
            result = getattr(self.inner, method)(request, policy, budget)
        except Exception:
            # 🔒 모델 실패는 삼키지 않는다 — 흔적만 남기고 그대로 올린다.
            self._emit(ctx, "guardrail.block", f"model:{key}:failed")
            raise

        if _is_rejection_without_spend(result):
            # 게이트웨이가 provider 호출 전에 거절한 요청이다. 원장 행도 사용량도 없으므로
            # `model.turn` 이 아니라 거절 흔적만 남긴다. 거절 결과의 usage 는 0 토큰 기본값이라
            # `model.turn` 으로 내면 존재하지 않는 원장 행을 가리키는 cost_ref 와 0 토큰 호출이
            # 생기고, 커버리지가 모델이 쓰인 것으로 읽는다.
            self.last_cost_ref = None
            self._emit(ctx, "guardrail.block", f"model:{key}:rejected")
            return result

        cost_ref, charged = self._settlement(ctx, request.request_id)
        self.last_cost_ref = cost_ref
        if cost_ref is None:
            # cost_ref 없이 `model.turn` 을 내면 발화가 raise 한다(파이썬 + DB CHECK).
            # 조용히 건너뛰면 커버리지가 "모델을 안 썼다"로 읽으므로 흔적을 남긴다.
            _log.warning(
                "model.turn omitted: no durable cost ref (request=%s) — budget ledger not settled",
                request.request_id,
            )
            self._emit(ctx, "guardrail.block", f"model:{key}:no-cost-ref")
        else:
            # 🔑 호출 **뒤** 3건은 한 트랜잭션으로 묶는다 — 이 셋은 이미 벌어진 일의 기록이라
            #    늦게 써도 잃을 것이 없다. 쿼리 15 → 7 (`test_trajectory_query_budget_pg.py`).
            #    호출 **전** 2건(`privacy.policy_decision`·`redaction.apply`)은 배치에 넣지
            #    않는다: 모델 호출 중에 죽으면 "정책을 보고 정제까지 했다"는 흔적이 통째로
            #    사라진다. 검토는 `agent.run` 만 제외하라고 했지만 그 근거("착수 흔적은 위험한
            #    동작 전에 남긴다")는 이 둘에도 똑같이 적용된다.
            output_ref = _content_ref("model-output", result.output_ref)
            specs: list[tuple[str, str, dict[str, Any]]] = [
                (
                    "model.turn",
                    f"model:{key}:turn",
                    {
                        "payload_ref": output_ref,
                        "cost_ref": cost_ref,
                        # 토큰·비용·지연은 **투영 인자**다(`PLAN_29:433`) — 봉투 필드를
                        # 늘리지 않고 `gen_ai.*`/`storeos.usage.*` 로 나가고, 지연은 span 폭.
                        # 🔑 원장이 확정한 **청구 값**이 있으면 그것을 싣는다. provider 가 추정
                        #    사용량을 보고하면 원장은 예약량으로 올려 청구하므로, 보고 값을
                        #    그대로 내면 추적의 합계가 원장보다 작아진다(P71-C04).
                        "usage": charged if charged is not None else result.usage,
                    },
                ),
                ("output.sanitize", f"model:{key}:sanitize", {"payload_ref": output_ref}),
                ("eval.sample_decision", f"model:{key}:eval", {}),
            ]
            if _decision_value(result) == _BLOCK:
                # 출력 검증 등으로 거절됐지만 provider 사용량은 이미 청구됐다.
                # 사용량과 거절을 둘 다 남긴다.
                specs.append(("guardrail.block", f"model:{key}:rejected", {}))
            self.tracer.record_many_guarded(ctx, specs)
            return result
        self._emit(
            ctx,
            "output.sanitize",
            f"model:{key}:sanitize",
            payload_ref=_content_ref("model-output", result.output_ref),
        )
        self._emit(ctx, "eval.sample_decision", f"model:{key}:eval")
        return result

    def _emit(self, ctx: Any, event_name: str, logical_key: str, **kwargs: Any) -> None:
        """발화는 **봉쇄된 것만** 쓴다 — 관측이 모델 호출을 죽이지 않는다(SC-7)."""
        self.tracer.record_guarded(ctx, event_name, logical_key, **kwargs)

    def _settlement(self, ctx: Any, request_id: str) -> tuple[str | None, Any | None]:
        """원장이 확정한 `(cost_ref, 청구 사용량)` 을 돌려준다. 조회 실패는 호출을 죽이지 않는다.

        추적기가 `model_settlement` 를 주면 그것을 쓰고, 없으면 `model_cost_ref` 만으로
        동작한다(청구 값은 `None` 이라 호출자가 provider 보고 값을 쓴다).
        """
        try:
            settle = getattr(self.tracer, "model_settlement", None)
            if callable(settle):
                return settle(ctx, request_id)
            resolver = getattr(self.tracer, "model_cost_ref", None)
            if not callable(resolver):
                return None, None
            return resolver(ctx, request_id), None
        except Exception as exc:  # noqa: BLE001 -- 원장 조회 실패가 모델 호출을 죽이지 않는다
            _log.warning("durable cost ref lookup failed: kind=%s", type(exc).__name__)
            return None, None


_BLOCK = "BLOCK"


def _decision_value(result: ModelResult) -> str:
    decision = result.decision
    return str(getattr(decision, "value", decision))


def _is_rejection_without_spend(result: ModelResult) -> bool:
    """provider 호출 없이 거절된 결과인가. 거절이면서 사용 토큰이 0이면 원장에 쓸 것이 없다."""
    if _decision_value(result) != _BLOCK:
        return False
    usage = result.usage
    return not usage or int(usage.get("input_tokens", 0) or 0) == 0
