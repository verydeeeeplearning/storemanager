"""우리 식별자 → OTel 식별자 파생 (PLAN_51 Phase 3 · §6.0).

## 왜 도메인에 두는가

exporter 와 발화 쪽이 **같은 파생**을 써야 한다. 각자 계산하면 어긋나는 순간
traceparent 가 형식 위반이 되고, 그러면 propagator 가 **예외 없이** 그것을 버리고 새 trace
를 만든다 — 실측으로 확인했다. 즉 어긋남의 증상이 에러가 아니라 **조용한 계층 붕괴**다.

## 폭이 맞지 않는다 (실측)

```
our span_id  : 32 hex   ← W3C span-id 는 16 hex
our trace_id : 'tr1' / 'trace:<uuid>'  ← W3C trace-id 는 32 hex
00-tr1-…-01  →  parent=None (무음 새 root)
```
"""

from __future__ import annotations

import re

from src.domain.services.observability import (
    TRACEPARENT_PATTERN,
    otel_span_hex,
    otel_trace_hex,
    traceparent_for,
)

_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_HEX16 = re.compile(r"^[0-9a-f]{16}$")


def test_trace_hex_is_always_32_hex_regardless_of_input_shape() -> None:
    for raw in ("tr1", "trace:0f9c1a2b-3d4e-5f60-8712-9a0b1c2d3e4f", "결론", "x" * 300):
        derived = otel_trace_hex(raw)
        assert _HEX32.fullmatch(derived), f"{raw!r} → {derived!r}"


def test_span_hex_is_always_16_hex() -> None:
    for raw in ("50c1bd6967739779e2a6d7e57664ee71", "short", "결론:매출"):
        derived = otel_span_hex(raw)
        assert _HEX16.fullmatch(derived), f"{raw!r} → {derived!r}"


def test_derivation_is_deterministic() -> None:
    """재시도가 같은 span 을 다시 써야 한다 — 멱등 발화의 전제다."""
    assert otel_trace_hex("tr1") == otel_trace_hex("tr1")
    assert otel_span_hex("s1") == otel_span_hex("s1")
    assert otel_trace_hex("tr1") != otel_trace_hex("tr2")
    assert otel_span_hex("s1") != otel_span_hex("s2")


def test_all_zero_ids_are_never_produced() -> None:
    """all-zero trace_id 는 OTel 에서 **무효**다 — 무음으로 새 root 가 된다(3S 실측)."""
    assert otel_trace_hex("") != "0" * 32
    assert otel_span_hex("") != "0" * 16


def test_traceparent_is_well_formed_and_accepted_by_the_propagator() -> None:
    from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

    header = traceparent_for(trace_id="tr1", parent_span_id="span-root")

    assert TRACEPARENT_PATTERN.fullmatch(header), header
    context = TraceContextTextMapPropagator().extract(carrier={"traceparent": header})
    span_context = next(iter(context.values()))

    assert span_context.get_span_context().trace_id == int(otel_trace_hex("tr1"), 16)
    assert span_context.get_span_context().span_id == int(otel_span_hex("span-root"), 16)
    assert span_context.get_span_context().is_remote is True


def test_the_naive_header_our_ids_would_produce_is_rejected() -> None:
    """🔒 회귀 방지 — raw 값을 넣으면 형식 위반이고, 그 증상은 **에러가 아니라 무음**이다."""
    assert not TRACEPARENT_PATTERN.fullmatch("00-tr1-50c1bd6967739779-01")
    assert not TRACEPARENT_PATTERN.fullmatch(
        "00-50c1bd6967739779e2a6d7e57664ee71-50c1bd6967739779e2a6d7e57664ee71-01"
    )
    assert not TRACEPARENT_PATTERN.fullmatch(f"00-{'0' * 32}-{'0' * 16}-01")
