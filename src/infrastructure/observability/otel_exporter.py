"""OTel trace exporter — envelope→OTLP span (PLAN_29 §5 · IMPL_TRAJECTORY D1).

도메인 `prepare_trace_export`(fail-closed redaction 경계)를 소비해 OTLP span을 낸다. PII는
redaction된 payload로만 속성에 싣고, trace-off/tenant opt-out/endpoint 미설정이면 no-op(예외 0).
tracer는 composition root에서 주입(OTLP HTTP) — 미설정 시 None(no-op). 도메인/포트만 참조.
"""

from __future__ import annotations

import json
from typing import Any

from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import prepare_trace_export


class OtelTraceExporter:
    """ObservabilityEnvelope를 OTLP span으로 export. tracer=None이면 no-op."""

    def __init__(self, *, tracer: Any | None = None) -> None:
        self._tracer = tracer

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
        span = self._tracer.start_span(span_name)
        try:
            for key, value in projection["attributes"].items():
                span.set_attribute(key, value)
            redacted = projection["payload"]
            if redacted is not None:
                span.set_attribute("payload.redacted", json.dumps(redacted, ensure_ascii=False))
        finally:
            span.end()
        return True
