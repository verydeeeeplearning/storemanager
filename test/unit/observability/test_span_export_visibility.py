"""싱크 실패가 보이는가 (PLAN_51 Phase 1 · X-4 · X-1).

## 왜 계측 지점이 `_fan_out` 이 아닌가

원안은 `RuntimeTracePublisher._fan_out` 의 `failures` 리스트를 로그로 흘리려 했다. 그런데
실제 전송 실패는 그 지점에 **도달하지 않는다**:

```
_fan_out → OtelTraceExporter.export → tracer.start_span/end → BatchSpanProcessor 큐
                                                                     ↓ (다른 스레드, 나중)
                                                              OTLPSpanExporter.export → HTTP
```

`export()` 는 span 을 큐에 넣고 **True 를 돌려준다.** 401·타임아웃·DNS 실패는 그 뒤에
워커 스레드에서 일어나고 `BatchSpanProcessor` 가 삼킨다. 즉 원안의 "잘못된 키 → 로그에
실패" 스모크는 **아무것도 출력하지 않는다**. 그리고 Phase 7의 readiness 카운터는 영원히
0을 읽는다.

그래서 계측은 `SpanExporter` **안쪽**에 들어간다 — `BatchSpanProcessor` 가 실제로 호출하는
그 객체다.

## 로그 규약

- 조인 키로 `span_id` 를 남긴다(트레이스와 로그를 잇는 유일한 값)
- 저카디널리티 분류자만 — 결과 코드·개수·span 이름
- 🔒 **예외 객체를 넣지 않는다.** psycopg 예외 문자열에는 컬럼 값이 실린다(실측:
  `Key (email)=(hong@example.com)`). HTTP 계열도 응답 본문을 물고 오는 경우가 있다.
  타입 이름만 남긴다
"""

from __future__ import annotations

import logging

import pytest
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.span_export_metrics import CountingSpanExporter

from test.builders import make_identity, make_policy

# ⚠️ `readiness` 마커를 달지 않는다. 그 마커는 `readiness_manifest.json`(32개 큐레이션된
#    출시 게이트)의 정확집합 센서에 등재돼야 하고, 등재는 곧 **blocking 게이트 + 소유자**
#    선언이다. readiness 3상태 설계는 Phase 7이 소유한다(M-3: 현 설계는 롤아웃을 막을 수
#    있다). 여기서 마커만 달면 등재 없이 센서를 깨거나, 결정 없이 게이트를 만든다.


class _Failing(SpanExporter):
    def export(self, spans):  # type: ignore[no-untyped-def]
        return SpanExportResult.FAILURE

    def shutdown(self) -> None:
        return None


class _Raising(SpanExporter):
    def export(self, spans):  # type: ignore[no-untyped-def]
        raise RuntimeError("psycopg-style detail: Key (email)=(hong@example.com)")

    def shutdown(self) -> None:
        return None


class _Succeeding(SpanExporter):
    def __init__(self) -> None:
        self.batches: list[int] = []

    def export(self, spans):  # type: ignore[no-untyped-def]
        self.batches.append(len(spans))
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


def _envelope():
    identity = make_identity(run_id="run-visibility")
    policy = make_policy(
        redaction_policy_ref="redact-contact-v1", trace_policy_ref="trace-redacted-v1"
    )
    from src.domain.interfaces.ports import ObservabilityEnvelope

    return ObservabilityEnvelope(
        trace_id=identity.trace_id,
        span_id="span-visibility-1",
        parent_span_id=None,
        traceparent=None,
        run_id=identity.run_id,
        session_id=identity.session_id,
        tenant_id=identity.tenant_id,
        store_id=identity.store_id,
        actor_id=identity.actor_id,
        actor_role=identity.actor_role,
        capability="mon03",
        event_seq=1,
        event_name="agent.run",
        span_kind="agent.run",
        started_at="2026-08-17T00:00:00+00:00",
        ended_at=None,
        service_name="store-os",
        service_version="test",
        deployment_env="test",
        graph_version=identity.graph_version,
        prompt_version=identity.prompt_version,
        agent_version=identity.agent_version,
        model_name=identity.model_name,
        tool_registry_version=identity.tool_registry_version,
        model_policy_version=identity.model_policy_version,
        policy_snapshot_hash=policy.snapshot_hash,
        data_class="internal",
        redaction_profile="default",
        redaction_policy_ref="redact-contact-v1",
        trace_policy_ref="trace-redacted-v1",
        retention_class="trace_standard",
        payload_ref="sha256:" + "a" * 64,
        payload_ref_acl="tenant:read",
        cost_ref=None,
        eval_ref=None,
    )


def _provider(inner: SpanExporter) -> tuple[TracerProvider, CountingSpanExporter]:
    counting = CountingSpanExporter(inner)
    provider = TracerProvider(resource=Resource.create({"service.name": "store-os-test"}))
    provider.add_span_processor(BatchSpanProcessor(counting))
    return provider, counting


def test_batched_failure_is_counted_even_though_export_returned_true(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """X-4 그 자체 — 호출부는 True 를 받았는데 배달은 실패했다."""
    provider, counting = _provider(_Failing())
    sink = OtelTraceExporter(tracer=provider.get_tracer("store-os"), provider=provider)

    with caplog.at_level(logging.WARNING):
        assert sink.export(_envelope(), None, span_name="agent.run") is True
        assert provider.force_flush() is True

    assert counting.counts.failed == 1, "배치 워커의 실패가 카운터에 도달하지 않았다"
    assert counting.counts.succeeded == 0
    assert any("span-visibility-1" in record.getMessage() for record in caplog.records), (
        "로그에 조인 키(span_id)가 없으면 트레이스와 로그를 이을 수 없다"
    )
    provider.shutdown()


class _FakeSpan:
    """`attributes` 만 있는 최소 span — 래퍼가 조인 키를 어디서 읽는지 고정한다."""

    def __init__(self, span_id: str) -> None:
        self.attributes = {"storeos.span_id": span_id}


def test_raising_exporter_is_contained_and_never_logs_the_exception_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    counting = CountingSpanExporter(_Raising())

    with caplog.at_level(logging.WARNING):
        result = counting.export((_FakeSpan("span-raise-1"),))

    assert result is SpanExportResult.FAILURE, "예외가 호출부로 새면 배치 스레드가 죽는다"
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "RuntimeError" in messages, "실패 분류자(예외 타입)는 남아야 한다"
    assert "hong@example.com" not in messages, "예외 본문에 컬럼 값이 실려 나갔다"


def test_success_is_counted_and_delegated(caplog: pytest.LogCaptureFixture) -> None:
    inner = _Succeeding()
    provider, counting = _provider(inner)
    sink = OtelTraceExporter(tracer=provider.get_tracer("store-os"), provider=provider)

    with caplog.at_level(logging.WARNING):
        sink.export(_envelope(), None, span_name="agent.run")
        provider.force_flush()

    assert counting.counts.succeeded == 1
    assert counting.counts.failed == 0
    assert inner.batches == [1], "래퍼가 실 exporter 를 대신 삼키면 안 된다"
    assert caplog.records == [], "성공 경로에서 경고를 남기면 신호가 묻힌다"
    provider.shutdown()


def test_counts_are_readable_for_readiness() -> None:
    """Phase 7 readiness 3상태가 이 값을 읽는다 — `configured_unverified` 판정의 입력이다.

    세는 단위는 **span** 이다(호출이 아니다). 빈 배치는 아무것도 배달하지 않았으므로
    `observed` 를 움직이지 않는 것이 맞다 — "설정됐지만 아직 아무것도 안 나갔다" 와
    "나갔고 성공했다" 를 구별하는 값이기 때문이다.
    """
    counting = CountingSpanExporter(_Succeeding())

    assert counting.counts.total == 0
    assert counting.counts.observed is False

    counting.export(())
    assert counting.counts.observed is False, "빈 배치는 배달 증거가 아니다"

    counting.export((_FakeSpan("span-readiness-1"), _FakeSpan("span-readiness-2")))
    assert counting.counts.observed is True
    assert counting.counts.succeeded == 2
