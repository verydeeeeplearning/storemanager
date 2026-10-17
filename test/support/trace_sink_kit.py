"""추적 sink 시험 공용 도구 (PLAN_71 P71-C08).

- `FakeTransport`: `requests.Session.request` 자리의 합성 전송 대역. 받은 요청을 그대로 기록한다.
- `StoreSpy` / `record_run`: 실제 `ActiveRuntimeTracer` 와 `RuntimeTracePublisher` 를 거쳐
  봉투를 만든다.
  저장소만 메모리 대역이고, 봉투를 만드는 코드와 외부 전송 호출은 운영 코드 그대로다.
- `settings()`: 합성 LangSmith 설정. 값은 모두 시험용 가짜이고 호스트는 `.example.com` 이다.
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from typing import Any

import requests
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    RuntimeTracePublisher,
    TrajectoryAppendResult,
)
from src.infrastructure.observability.trace_sink_selection import LangSmithSettings

from test.builders import make_run_context

ACTOR = "actor-secret-123"
API_URL = "https://langsmith.isolated.example.com"
HOST = "langsmith.isolated.example.com"
PROJECT = "storeos-isolated-c08"
API_KEY = "test-key-not-a-secret"


def settings(**overrides: Any) -> LangSmithSettings:
    base: dict[str, Any] = dict(
        api_url=API_URL,
        project=PROJECT,
        workspace_id=None,
        api_key=API_KEY,
        allowed_hosts=frozenset({HOST}),
        prod=False,
    )
    base.update(overrides)
    return LangSmithSettings(**base)


class FakeTransport:
    """합성 전송 대역. 전송 중에 붙잡아 둘 수 있다(대기열 시험)."""

    def __init__(self, *, status: int = 200) -> None:
        self.status = status
        self.requests: list[dict[str, Any]] = []
        self.gate: threading.Event | None = None
        self._lock = threading.Lock()

    def __call__(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        if self.gate is not None:
            self.gate.wait(timeout=10)
        data = kwargs.get("data")
        text = data.decode("utf-8") if isinstance(data, bytes) else (data or "")
        with self._lock:
            self.requests.append(
                {
                    "method": method,
                    "url": url,
                    "headers": {
                        str(k).lower(): v for k, v in (kwargs.get("headers") or {}).items()
                    },
                    "text": text,
                    "body": json.loads(text) if text else None,
                }
            )
        response = requests.Response()
        response.status_code = self.status
        response._content = b"{}"
        response.url = url
        return response

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [r["body"] for r in self.requests]

    @property
    def raw(self) -> str:
        return "\n".join(r["text"] for r in self.requests)


class StoreSpy:
    """영속 저장소 대역. 봉투를 모은다."""

    def __init__(self) -> None:
        self.envelopes: list[ObservabilityEnvelope] = []

    def register_baseline(self, **_values: object) -> None:
        return None

    def append_next(self, envelope, *_a, **_kw):  # type: ignore[no-untyped-def]
        self.envelopes.append(envelope)
        return TrajectoryAppendResult(f"event:{len(self.envelopes)}", True), envelope

    def append_many(self, envelopes, *a, **kw):  # type: ignore[no-untyped-def]
        return [self.append_next(envelope, *a, **kw) for envelope in envelopes]


EVENTS = (
    ("agent.run", "agent:run:{run}:start", {}),
    ("privacy.policy_decision", "model:req-1:privacy", {}),
    ("model.turn", "model:req-1:turn", {"cost_ref": "model-budget:req-1"}),
    ("trace.persist", "agent:run:{run}:persist", {}),
)

USAGE = {
    "input_tokens": 120,
    "output_tokens": 30,
    "model_name": "m-1",
    "latency_ms": 5,
    "estimated_cost_krw": 77,
    "usage_provenance": "measured",
    "usage_estimator_version": "v1",
}


def tracer_for(
    exporter: Any, store: StoreSpy | None = None
) -> tuple[ActiveRuntimeTracer, StoreSpy]:
    store = store or StoreSpy()
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=store, otel_exporter=exporter),
        trajectory_store=store,
        run_store=object(),
        conn_factory=lambda: None,
    )
    return tracer, store


def record_run(
    tracer: ActiveRuntimeTracer,
    run_id: str = "run-x",
    *,
    trace_policy_ref: str = "trace-redacted-v1",
    tenant_id: str | None = None,
    events: tuple[tuple[str, str, dict[str, Any]], ...] = EVENTS,
) -> None:
    """한 run 의 이벤트를 운영 추적기로 기록한다. `model.turn` 에는 사용량을 싣는다."""
    ctx = make_run_context(run_id=run_id, **({"tenant_id": tenant_id} if tenant_id else {}))
    ctx = replace(
        ctx,
        identity=replace(ctx.identity, actor_id=ACTOR, trace_id=f"trace:{run_id}"),
        policy=replace(
            ctx.policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref=trace_policy_ref,
        ),
    )
    for name, key, kwargs in events:
        extra = dict(kwargs)
        if name == "model.turn":
            extra["usage"] = USAGE
        tracer.record(ctx, name, key.format(run=run_id), **extra)
