"""선택된 sink 하나, 이중 전송 0, actor_id 0 (PLAN_71 P71-C08, 결정 D2-1 2026-10-10).

이전 규칙은 'self-host Langfuse 하나'였다(`test_trace_sink_destination.py` 가 Langfuse 쪽 목적지를
계속 고정한다). 이 파일은 개정된 규칙을 같은 강도로 고정한다.

1. 운영 추적 sink 는 `STOREOS_TRACE_SINK` 로 **하나만** 고른다. 설정이 닫혀 있으면
   다른 sink 로 돌아가지 않고 외부 전송 없이 기동한다(업무는 막지 않는다).
2. 환경 변수만으로 켜지는 LangChain 자동 추적이 있으면 LangSmith sink 를 열지 않는다.
3. 어느 sink 로도 `actor_id` 와 원본 id 는 나가지 않는다.
4. 진단과 로그에는 키와 URL 값이 없다.
5. readiness 는 새 run 이 가는 sink 의 설정과 전송 결과만 본다.
"""

from __future__ import annotations

import logging

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.infrastructure.composition import _trace_sink_configured, build_trace_exporter
from src.infrastructure.observability.langsmith_sink import LangSmithSpanSink
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.span_export_metrics import SpanExportCounts
from src.infrastructure.observability.trace_sink_router import RoutedTraceSink

from test.support.trace_sink_kit import ACTOR, FakeTransport, record_run, tracer_for

pytestmark = [pytest.mark.security]

SECRET = "ls-key-must-never-be-logged"
LANGSMITH_ENV = {
    "LANGSMITH_API_KEY": SECRET,
    "LANGSMITH_PROJECT": "storeos-iso",
    "LANGSMITH_ENDPOINT": "https://langsmith.isolated.example.com",
    "STOREOS_LANGSMITH_HOSTS": "langsmith.isolated.example.com",
}
OWNED = (
    "STOREOS_TRACE_SINK",
    "STOREOS_TRACE_SINK_PREVIOUS",
    "STOREOS_TRACE_SINK_SWITCH_AT",
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "OTEL_EXPORTER_OTLP_HEADERS",
    "STOREOS_TRACE_SINK_HOSTS",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING_V2",
    "LANGCHAIN_TRACING",
    "STOREOS_LANGSMITH_HOSTS",
    "LANGSMITH_API_KEY",
    "LANGSMITH_PROJECT",
    "LANGSMITH_ENDPOINT",
    "LANGSMITH_WORKSPACE_ID",
    "DATABASE_URL",
    "STOREOS_APP_DSN",
)


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in OWNED:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "dev")
    return monkeypatch


def _langsmith(monkeypatch: pytest.MonkeyPatch, **extra: str) -> None:
    monkeypatch.setenv("STOREOS_TRACE_SINK", "langsmith")
    for name, value in {**LANGSMITH_ENV, **extra}.items():
        monkeypatch.setenv(name, value)


def _is_noop(sink: object) -> bool:
    return isinstance(sink, OtelTraceExporter) and sink._tracer is None  # noqa: SLF001


def test_the_default_is_the_unchanged_langfuse_path() -> None:
    assert _is_noop(build_trace_exporter()), "설정이 없으면 예전처럼 외부 전송 없는 no-op 이다"


def test_langsmith_is_selected_only_by_the_explicit_value(_env: pytest.MonkeyPatch) -> None:
    for name, value in LANGSMITH_ENV.items():
        _env.setenv(name, value)
    assert _is_noop(build_trace_exporter()), "LANGSMITH_* 값만으로는 켜지지 않는다"

    _env.setenv("STOREOS_TRACE_SINK", "langsmith")
    assert isinstance(build_trace_exporter(), LangSmithSpanSink)


def test_none_and_typos_send_nothing_anywhere(_env: pytest.MonkeyPatch) -> None:
    _langsmith(_env, STOREOS_TRACE_SINK="none")
    assert _is_noop(build_trace_exporter())
    _env.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:3001/api/public/otel/v1/traces")
    _env.setenv("STOREOS_TRACE_SINK", "langsmit")
    assert _is_noop(build_trace_exporter()), "오타가 다른 sink(Langfuse 포함)를 켜면 안 된다"


@pytest.mark.parametrize(
    "missing", ["LANGSMITH_API_KEY", "LANGSMITH_PROJECT", "LANGSMITH_ENDPOINT"]
)
def test_an_incomplete_langsmith_setup_boots_closed_and_logs_codes_only(
    missing: str, _env: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _langsmith(_env)
    _env.delenv(missing)
    _env.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:3001/api/public/otel/v1/traces")

    with caplog.at_level(logging.WARNING):
        sink = build_trace_exporter()

    assert _is_noop(sink), "LangSmith 를 골랐는데 닫히면 Langfuse 로 되돌아가지 않는다"
    logged = caplog.text
    assert "langsmith_" in logged
    assert SECRET not in logged and "example.com" not in logged
    assert _trace_sink_configured() is False


def test_ambient_langchain_tracing_blocks_the_guarded_sink(_env: pytest.MonkeyPatch) -> None:
    _langsmith(_env, LANGCHAIN_TRACING_V2="true")
    assert _is_noop(build_trace_exporter())
    assert _trace_sink_configured() is False


def test_a_hosted_langfuse_destination_is_still_refused_under_the_new_rule(
    _env: pytest.MonkeyPatch,
) -> None:
    """LangSmith 를 허용했어도 Langfuse 쪽 국외 SaaS 거부는 그대로다(self-host 로만 이전한다)."""
    _env.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://cloud.langfuse.com/api/public/otel")
    with pytest.raises(RuntimeError):
        build_trace_exporter()


def test_switching_builds_a_router_with_both_sinks(_env: pytest.MonkeyPatch) -> None:
    _langsmith(
        _env,
        STOREOS_TRACE_SINK_PREVIOUS="langfuse",
        STOREOS_TRACE_SINK_SWITCH_AT="2026-10-10T12:00:00Z",
    )
    sink = build_trace_exporter()

    assert isinstance(sink, RoutedTraceSink)
    assert isinstance(sink._sinks["langsmith"], LangSmithSpanSink)  # noqa: SLF001
    assert _is_noop(sink._sinks["langfuse"])  # noqa: SLF001 - Langfuse endpoint 미설정이라 no-op


def test_a_switch_without_a_valid_time_never_routes_to_either_side(
    _env: pytest.MonkeyPatch,
) -> None:
    _langsmith(_env, STOREOS_TRACE_SINK_PREVIOUS="langfuse")
    sink = build_trace_exporter()
    assert _is_noop(sink)


def test_readiness_follows_the_selected_sink_only(_env: pytest.MonkeyPatch) -> None:
    _env.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:3001/api/public/otel/v1/traces")
    assert _trace_sink_configured() is True, "기본(langfuse)은 예전 판정 그대로"

    _langsmith(_env)
    assert _trace_sink_configured() is True, "LangSmith 설정이 열려 있다"
    assert _trace_sink_configured(SpanExportCounts(succeeded=3, failed=0)) is True
    assert _trace_sink_configured(SpanExportCounts(succeeded=3, failed=1)) is False

    _env.delenv("LANGSMITH_API_KEY")
    assert _trace_sink_configured() is False, "Langfuse endpoint 가 있어도 선택은 LangSmith 다"

    _env.setenv("STOREOS_TRACE_SINK", "none")
    assert _trace_sink_configured() is False


def test_no_sink_receives_the_actor_or_raw_ids_end_to_end(_env: pytest.MonkeyPatch) -> None:
    """두 sink 를 실제 코드로 구동한다. Langfuse 쪽은 OTel span, LangSmith 쪽은 요청 본문을 본다."""
    spans = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(spans))
    langfuse = OtelTraceExporter(tracer=provider.get_tracer("t"))
    transport = FakeTransport()
    from src.infrastructure.observability.langsmith_sink import build_langsmith_span_sink

    from test.support.trace_sink_kit import settings

    langsmith = build_langsmith_span_sink(settings(), worker=False, transport=transport)

    for sink in (langfuse, langsmith):
        tracer, store = tracer_for(sink)
        record_run(tracer, "run-priv")
        assert store.envelopes

    wire = transport.raw
    span_text = "\n".join(
        f"{k}={v}" for span in spans.get_finished_spans() for k, v in span.attributes.items()
    )
    for text in (wire, span_text):
        assert ACTOR not in text and "actor_id" not in text.lower()
    assert "langfuse.user.id" not in span_text
