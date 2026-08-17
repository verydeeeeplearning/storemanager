"""OTel trace exporter — envelope→OTLP span (PLAN_29 §5 · IMPL_TRAJECTORY D1).

도메인 `prepare_trace_export`(fail-closed redaction 경계)를 소비해 OTLP span을 낸다. PII는
redaction된 payload로만 속성에 싣고, trace-off/tenant opt-out/endpoint 미설정이면 no-op(예외 0).
tracer는 composition root에서 주입(OTLP HTTP) — 미설정 시 None(no-op). 도메인/포트만 참조.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import (
    otel_span_hex,
    otel_trace_hex,
    prepare_trace_export,
)

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _epoch_nanos(moment: datetime) -> int:
    """epoch nanos — **정수 산술로만** 계산한다.

    🚨 원래는 `int(moment.timestamp() * 1_000_000_000)` 였다. `timestamp()` 는 float 이고
    현재 epoch 크기(≈1.79e18 ns)에서 float64 의 간격은 **256 ns** 다. 그래서 872ms 폭이
    872,000,256ns 로 나왔다 — 시각이 256ns 격자에 양자화된 것이다.

    관측에서 256ns 자체는 무해하지만, 그 오차가 **테스트를 플래키로** 만들었다: 어떤 epoch
    값에서는 반올림이 정확히 상쇄돼 통과하고 어떤 값에서는 실패한다. 좁은 실행에서 통과한
    것은 옳아서가 아니라 **운이었다**. `datetime` 은 마이크로초 해상도이므로 정수 산술이
    손실 없이 정확하다.

    naive datetime 은 UTC 로 본다 — `timestamp()` 는 그것을 **로컬 시간**으로 해석했고,
    그러면 배포 지역에 따라 span 이 몇 시간 어긋난다.
    """
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    delta = moment - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1_000


def _span_window(envelope: ObservabilityEnvelope) -> tuple[int | None, int | None]:
    """봉투의 시각을 OTel epoch-nanos 로 바꾼다 (PLAN_51 Phase 7 · C-6).

    모든 span 이 0ms 였다 — 발화가 `started_at == ended_at` 으로 넣고 exporter 가 시간을
    전달하지 않았다. `ended_at` 이 없거나 파싱 불가면 **둘 다 `None`** 을 준다: 그러면 SDK 가
    자기 시계를 쓴다. 🔒 지연을 모를 때 폭을 **지어내지 않는다** — 알 수 없음은 알 수 없음이다.
    """
    try:
        start = datetime.fromisoformat(envelope.started_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None, None
    if envelope.ended_at is None:
        return None, None
    try:
        end = datetime.fromisoformat(envelope.ended_at.replace("Z", "+00:00"))
    except ValueError:
        return None, None
    return _epoch_nanos(start), _epoch_nanos(end)


class OtelTraceExporter:
    """ObservabilityEnvelope를 OTLP span으로 export. tracer=None이면 no-op.

    `provider`(TracerProvider)를 주입하면 SIGTERM drain 시 force_flush/shutdown으로 버퍼를
    비운다(감사 infra-...-6: scale-to-zero trailing span 유실 방지). 미주입이면 no-op.
    """

    def __init__(
        self,
        *,
        tracer: Any | None = None,
        provider: Any | None = None,
        metrics: Any | None = None,
        ids: Any | None = None,
    ) -> None:
        self._tracer = tracer
        self._provider = provider
        self._metrics = metrics
        self._ids = ids

    @property
    def export_counts(self) -> Any | None:
        """실 전송 결과 카운터(`SpanExportCounts`) — 없으면 `None`.

        🔒 `export()` 의 반환값은 **배달 증거가 아니다.** `BatchSpanProcessor` 가 큐에 넣고
        True 를 돌려주므로 401·타임아웃은 그 뒤 워커 스레드에서 일어난다. readiness 가
        "전송되고 있다"고 답할 근거는 이 카운터뿐이다(PLAN_51 Phase 1 · X-4).
        """
        if self._metrics is None:
            return None
        return self._metrics.counts

    def force_flush(self, timeout_millis: int = 5000) -> bool:
        """버퍼된 span을 강제 flush(provider 있을 때). 없으면 no-op(False)."""
        if self._provider is None:
            return False
        return bool(self._provider.force_flush(timeout_millis))

    def shutdown(self) -> None:
        """provider를 종료(SIGTERM drain/프로세스 종료 시). 없으면 no-op."""
        if self._provider is not None:
            self._provider.shutdown()

    def export(
        self,
        envelope: ObservabilityEnvelope,
        payload: dict[str, Any] | None = None,
        *,
        span_name: str = "agent.run",
        tenant_trace_enabled: bool = True,
        usage: Any | None = None,
        termination_reason: str | None = None,
    ) -> bool:
        """span 1건 발행. external_export=False(off/opt-out) 또는 tracer 없음 → no-op(False)."""
        projection = prepare_trace_export(
            envelope,
            payload,
            tenant_trace_enabled=tenant_trace_enabled,
            usage=usage,
            termination_reason=termination_reason,
        )
        if not projection["external_export"] or self._tracer is None:
            return False
        context = None
        if envelope.traceparent:
            context = TraceContextTextMapPropagator().extract(
                carrier={"traceparent": envelope.traceparent}
            )
        # 🔑 span id 는 `start_span` 인자로 줄 수 없다 — SDK 가 `IdGenerator` 로 만든다
        #    (PLAN_51 3S 실측). 그래서 발화 직전에 우리 결정론 값을 pin 한다. pin 이 없으면
        #    무작위로 떨어지므로 이 배선이 없어도 예전과 같은 동작이다(끄는 쪽으로 안전).
        if self._ids is not None:
            self._ids.pin(
                # 자식은 traceparent 에서 trace_id 를 물려받는다 — 여기서 심으면 충돌한다.
                trace_hex=None if context is not None else otel_trace_hex(envelope.trace_id),
                span_hex=otel_span_hex(envelope.span_id),
            )
        started, ended = _span_window(envelope)
        try:
            span = self._tracer.start_span(span_name, context=context, start_time=started)
        finally:
            # 소비되지 않은 pin 이 남으면 **다음 span** 이 그 값을 집는다.
            if self._ids is not None:
                self._ids.clear()
        try:
            for key, value in projection["attributes"].items():
                span.set_attribute(key, value)
            redacted = projection["payload"]
            if redacted is not None:
                span.set_attribute("payload.redacted", json.dumps(redacted, ensure_ascii=False))
        finally:
            span.end(end_time=ended)
        return True
