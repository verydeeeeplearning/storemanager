"""모델 경계가 순서대로 발화하되 **호출을 죽이지 않는가** (PLAN_51 Phase 5a).

## 왜 데코레이터인가

원안은 `StaticModelGateway._record_event` 를 choke point 로 골랐다. 두 가지가 틀렸다:

1. 그 함수는 성공 경로에서 **1회**만 호출된다(AST 전수) → 5단 순서를 낼 수 없다
2. 그 지점이 받는 것은 정제본이 아니라 **원문**이다(`request.raw_payload`). 정제본은 `_run` 의
   지역변수이고 `entry` 에는 **`actor_id` 가 이미 들어 있다** → 가장 짧은 구현이 가장 위험하다

그래서 포트를 감싼다. 게이트웨이 본문은 **0줄** 바뀌지 않는다.

## 🚨 R-1 — 이 Phase 에서 가장 깨뜨리기 쉬운 것

`model.turn` 은 `cost_ref` 없이 발화하면 raise 한다(파이썬 `_validate_envelope` + DB CHECK
이중). 그리고 `model_cost_ref` 는 정산 원장 행이 없으면 `None` 이다 — **단 `or not is_prod()`
때문에 non-prod 에서는 항상 ref 를 준다.** 즉 `APP_ENV=prod` 를 강제하지 않은 RED 는
공허하게 통과한다(X-2).

발화가 raise 하면 `tick.py:196-206` 이 lease 를 반납하고 다시 raise 하므로 **결정론적 무한
재시도**가 된다. 그래서 데코레이터는 봉쇄된 발화(`record_guarded`)만 쓴다.

## D-7 이 만든 제약

*"ref 만 남기면 충분"* 결정의 전제가 **관측에 원문이 없다**는 것이다. 그래서 이 경계가 내는
span 도 ref 만 싣는다 — 여기서 본문을 실으면 그 결정이 조용히 무효가 된다.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.interfaces.ports import ModelDecision, ModelResult, ModelUsage
from src.domain.services.observability import (
    MODEL_TRACE_EVENT_ORDER,
    has_model_trace_event_order,
)
from src.infrastructure.observability.tracing_gateway import TracingModelGateway

from test.builders import make_model_request, make_policy, make_run_context

pytestmark = [pytest.mark.security]

RAW_TEXT = "고객 홍길동(010-1234-5678)이 환불을 요청했습니다"


class _Gateway:
    """실 게이트웨이 자리 — 데코레이터가 본문을 건드리지 않는지 보려고 최소로 둔다."""

    def __init__(
        self,
        *,
        boom: Exception | None = None,
        output_ref: str = RAW_TEXT,
        rejected: bool = False,
    ) -> None:
        self.calls: list[object] = []
        self._boom = boom
        self._output_ref = output_ref
        self._rejected = rejected

    def complete(self, request, policy, budget):  # type: ignore[no-untyped-def]
        self.calls.append(request)
        if self._boom is not None:
            raise self._boom
        if self._rejected:
            # 실 게이트웨이의 거절 결과다: provider 호출 전에 막혀 usage 는 기본값(0 토큰)이다.
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                reason="remaining model budget exhausted",
            )
        return ModelResult(
            request_id=request.request_id,
            decision="EXECUTE",
            output_ref=self._output_ref,
            usage=ModelUsage(input_tokens=10, output_tokens=5, latency_ms=42),
        )

    def classify(self, request, policy, budget):  # type: ignore[no-untyped-def]
        return self.complete(request, policy, budget)

    def embed(self, request, policy, budget):  # type: ignore[no-untyped-def]
        raise AssertionError("embed 은 이 테스트 범위가 아니다")


class _Tracer:
    """봉쇄된 발화 API **만** 노출한다 — 봉쇄되지 않은 것을 쓰면 AttributeError 로 드러난다.

    🔒 `record_many_guarded` 는 실물과 **같은 봉쇄 의미**를 가져야 한다. 그냥 위임하면
    예외가 새서 이 파일의 실패 경로 테스트가 실물보다 관대해진다
    (`[[narrow-test-runs-hide-broken-doubles]]` — 이 세션 4번째 재발이다).
    """

    def __init__(
        self, *, cost_ref: str | None = "model-budget:req-1", charged: ModelUsage | None = None
    ) -> None:
        self.events: list[tuple[str, str | None]] = []
        self.batches: list[list[str]] = []
        self.usages: list[ModelUsage | None] = []
        self._cost_ref = cost_ref
        self._charged = charged

    def record_guarded(self, _ctx, event_name, _logical_key, **kwargs):  # type: ignore[no-untyped-def]
        self.events.append((event_name, kwargs.get("payload_ref")))
        return None

    def record_many_guarded(self, _ctx, specs):  # type: ignore[no-untyped-def]
        """배치도 순서대로 `events` 에 쌓는다 — 발화 **순서** 단언이 계속 일해야 한다."""
        batch = list(specs)
        self.batches.append([name for name, _key, _kwargs in batch])
        try:
            for event_name, _logical_key, kwargs in batch:
                self.events.append((event_name, kwargs.get("payload_ref")))
                if event_name == "model.turn":
                    self.usages.append(kwargs.get("usage"))
        except Exception:  # noqa: BLE001 -- 실물처럼 삼킨다(SC-7)
            return None
        return None

    def model_cost_ref(self, _ctx, _request_id):  # type: ignore[no-untyped-def]
        return self._cost_ref


class _SettlingTracer(_Tracer):
    """원장에서 확정된 사용량(청구 값)을 돌려주는 실물과 같은 모양의 추적기."""

    def model_settlement(self, _ctx, _request_id):  # type: ignore[no-untyped-def]
        return self._cost_ref, self._charged


def _ctx():  # type: ignore[no-untyped-def]
    ctx = make_run_context(run_id="run-gateway-span")
    return replace(
        ctx,
        policy=replace(
            ctx.policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
        ),
    )


def _wrap(gateway, tracer):  # type: ignore[no-untyped-def]
    ctx = _ctx()
    return TracingModelGateway(inner=gateway, tracer=tracer, context_for=lambda _r: ctx), ctx


def test_the_model_boundary_emits_the_required_order() -> None:
    """모델 경계는 `MODEL_TRACE_EVENT_ORDER` 의 **앞 5단**을 소유한다.

    ⚠️ `trace.persist`(6번째)는 이 경계의 것이 **아니다** — run 종결 이벤트이고 tick 조립이
    `outcome.done` 일 때만 낸다(Phase 1에서 `record_guarded` 로 봉쇄했다). 여기서 함께 내면
    아직 도는 run 이 완결로 보인다.

    그래서 run 수준 판정(`has_model_trace_event_order`)은 **tick 이벤트를 이어붙인 뒤**에
    성립해야 한다. 그 관통은 `test/integration/test_agent_trace_spans.py` 가 본다.
    """
    gateway, tracer = _Gateway(), _Tracer()
    wrapped, _ = _wrap(gateway, tracer)

    wrapped.complete(make_model_request(), make_policy(), None)

    names = [name for name, _ in tracer.events]
    assert names == list(MODEL_TRACE_EVENT_ORDER[:-1]), names
    assert has_model_trace_event_order([*names, "trace.persist"]), (
        "tick 종결 이벤트를 이어붙이면 PLAN_29 run 수준 순서가 성립해야 한다"
    )
    assert len(gateway.calls) == 1, "데코레이터가 실 호출을 대신하거나 반복하면 안 된다"


def test_model_turn_carries_a_durable_cost_ref() -> None:
    """`model.turn` 은 `cost_ref` 없이 존재할 수 없다 — 파이썬·DB 양쪽이 거부한다."""
    tracer = _Tracer()
    wrapped, _ = _wrap(_Gateway(), tracer)

    wrapped.complete(make_model_request(), make_policy(), None)

    assert wrapped.last_cost_ref == "model-budget:req-1"


def test_missing_cost_ref_does_not_kill_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """🚨 R-1 — prod 에서 정산 행이 없으면 `model_cost_ref` 가 `None` 이다.

    그때 `model.turn` 을 내면 raise 하고, tick 이 lease 를 반납한 뒤 다시 raise 하므로
    **결정론적 무한 재시도**가 된다. 모델 호출 결과는 살아 있어야 한다.
    """
    monkeypatch.setenv("APP_ENV", "prod")  # 🔒 없으면 `or not is_prod()` 로 공허하게 통과한다
    gateway, tracer = _Gateway(), _Tracer(cost_ref=None)
    wrapped, _ = _wrap(gateway, tracer)

    result = wrapped.complete(make_model_request(), make_policy(), None)

    assert result.decision == "EXECUTE", "관측 결함이 모델 호출을 삼켰다"
    names = [name for name, _ in tracer.events]
    assert "model.turn" not in names, "cost_ref 없이 model.turn 을 내면 발화가 raise 한다"
    assert "guardrail.block" in names, "빠진 span 을 조용히 넘기지 않는다 — 흔적을 남긴다"


def test_provider_failure_still_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    """관측은 실패를 삼키지만 **모델 실패는 삼키지 않는다** — 그건 제품 결정이다."""
    monkeypatch.setenv("APP_ENV", "prod")
    gateway = _Gateway(boom=RuntimeError("provider down"))
    tracer = _Tracer()
    wrapped, _ = _wrap(gateway, tracer)

    with pytest.raises(RuntimeError):
        wrapped.complete(make_model_request(), make_policy(), None)

    names = [name for name, _ in tracer.events]
    assert "guardrail.block" in names, "실패한 모델 호출이 관측에 흔적을 남기지 않았다"


def test_no_raw_content_reaches_the_span_refs() -> None:
    """🔒 D-7 전제 — 이 경계가 내는 span 도 **ref 만** 싣는다.

    `output_ref` 는 `output_schema_ref=None` 일 때 **모델 원문**이다(`gateway.py:918-919`).
    그것을 `payload_ref` 로 그대로 넘기면 `storeos.payload_ref` 가 무조건 export 되므로
    원문이 나간다 — 그리고 파기 경로가 없으므로 지울 수 없는 곳에 앉는다.
    """
    tracer = _Tracer()
    wrapped, _ = _wrap(_Gateway(output_ref=RAW_TEXT), tracer)

    wrapped.complete(make_model_request(), make_policy(), None)

    refs = [ref for _, ref in tracer.events if ref is not None]
    assert refs, "발화가 ref 를 아예 싣지 않으면 이 검사는 공허하다"
    for ref in refs:
        assert RAW_TEXT not in ref, f"원문이 span ref 로 나갔다: {ref!r}"
        assert "010-1234-5678" not in ref
        assert ref.startswith("sha256:") or ":" in ref


def test_model_turn_reports_the_ledger_charge_not_the_provider_report() -> None:
    """원장 비용과 추적 비용은 같은 값이어야 한다 (P71-C04).

    provider 가 추정(estimated) 사용량을 보고하면 원장은 예약량으로 올려 청구한다
    (`budget_ledger._charged_usage`). `model.turn` 이 provider 보고값을 그대로 내보내면
    추적의 합계가 원장보다 작아져 비용 대조가 어긋난다.
    """
    charged = ModelUsage(
        input_tokens=4000,
        output_tokens=512,
        model_name="deepseek-v4-flash",
        latency_ms=42,
        estimated_cost_krw=7,
        usage_provenance="estimated",
        usage_estimator_version="est-v1",
    )
    tracer = _SettlingTracer(charged=charged)
    wrapped, _ = _wrap(_Gateway(), tracer)

    wrapped.complete(make_model_request(), make_policy(), None)

    assert tracer.usages == [charged], "추적 비용이 원장 청구 값과 다르다"


def test_a_rejected_request_leaves_a_block_and_no_model_turn() -> None:
    """게이트웨이가 provider 호출 전에 거절한 요청은 `model.turn` 이 아니다 (P71-C04).

    거절 결과의 usage 는 0 토큰 기본값이다. 이것을 `model.turn` 으로 내면 존재하지 않는
    원장 행을 가리키는 cost_ref 와 0 토큰 호출이 생기고, 커버리지는 모델이 쓰인 것으로 읽는다.
    """
    gateway, tracer = _Gateway(rejected=True), _Tracer()
    wrapped, _ = _wrap(gateway, tracer)

    result = wrapped.complete(make_model_request(), make_policy(), None)

    assert result.decision == ModelDecision.BLOCK
    names = [name for name, _ in tracer.events]
    assert names == ["privacy.policy_decision", "redaction.apply", "guardrail.block"], names
    assert wrapped.last_cost_ref is None
