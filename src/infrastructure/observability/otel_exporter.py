"""OTel trace exporter — envelope→OTLP span (PLAN_29 §5 · IMPL_TRAJECTORY D1).

도메인 `prepare_trace_export`(fail-closed redaction 경계)를 소비해 OTLP span을 낸다. PII는
redaction된 payload로만 속성에 싣고, trace-off/tenant opt-out/endpoint 미설정이면 no-op(예외 0).
tracer는 composition root에서 주입(OTLP HTTP) — 미설정 시 None(no-op). 도메인/포트만 참조.
"""

from __future__ import annotations

import json
from typing import Any

from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import prepare_trace_export


class OtelTraceExporter:
    """ObservabilityEnvelope를 OTLP span으로 export. tracer=None이면 no-op.

    `provider`(TracerProvider)를 주입하면 SIGTERM drain 시 force_flush/shutdown으로 버퍼를
    비운다(감사 infra-...-6: scale-to-zero trailing span 유실 방지). 미주입이면 no-op.
    """

    def __init__(self, *, tracer: Any | None = None, provider: Any | None = None) -> None:
        self._tracer = tracer
        self._provider = provider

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
    ) -> bool:
        """span 1건 발행. external_export=False(off/opt-out) 또는 tracer 없음 → no-op(False)."""
        projection = prepare_trace_export(
            envelope, payload, tenant_trace_enabled=tenant_trace_enabled
        )
        if not projection["external_export"] or self._tracer is None:
            return False
        context = None
        if envelope.traceparent:
            context = TraceContextTextMapPropagator().extract(
                carrier={"traceparent": envelope.traceparent}
            )
        span = self._tracer.start_span(span_name, context=context)
        try:
            for key, value in projection["attributes"].items():
                span.set_attribute(key, value)
            redacted = projection["payload"]
            if redacted is not None:
                span.set_attribute("payload.redacted", json.dumps(redacted, ensure_ascii=False))
        finally:
            span.end()
        return True
