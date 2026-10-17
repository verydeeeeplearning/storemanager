"""LangSmith 운영 sink: `RuntimeTracePublisher` 가 부르는 exporter 자리 (PLAN_71 P71-C08).

## 위치

```
RuntimeTracePublisher._fan_out          영속이 먼저, 외부 전송은 파생이다
  -> prepare_trace_export               테넌트 opt-out, 정책 거부, 외부 전송 여부(기존 규칙)
  -> LangSmithSpanSink.export (이 모듈)  봉투를 sink 독립 ref 로 옮겨 대기열에 넣고 바로 돌아온다
  -> 단일 작업 스레드                    계층(부모 run)을 풀고 exporter 에 넘긴다
  -> LangSmithTraceExporter             투영(allowlist), route pin, 명시 Client
  -> EgressGuardSession                 전송 직전 최종 검사
```

이 모듈이 **운영에서 LangSmith exporter 를 만드는 유일한 곳**이다(`build_langsmith_span_sink`).
이 함수를 부르는 곳도 composition(`composition/parts.py`) 한 곳이다. 두 사실은
`test/harness/test_langsmith_boundary.py` 가 고정한다.

## 호출 경로를 막지 않는다

exporter 는 span 한 건마다 동기 `POST /runs` 를 한다. 이를 업무 경로에서 직접 부르면 span 마다
네트워크 왕복이 들어간다. 그래서 `export()` 는 순수 계산(정책 판정, 봉투 변환)만 하고 제한된
대기열에 넣은 뒤 돌아온다. 전송은 단일 작업 스레드가 **들어온 순서대로** 한다(부모 run 이 자식보다
먼저 서버에 닿는다). 대기열이 가득 차면 새 span 을 버리고 세어서 알린다. 영속 trajectory 가 정본이고
외부 전송은 파생이므로 업무를 기다리게 하지 않는다. 전송 재시도는 업무를 다시 실행하지 않는다:
run id 가 (route, 이벤트) 에서 결정론적으로 파생되어 같은 이벤트는 서버가 같은 run 으로 받는다.

## 계층

부모 run 의 dotted_order 를 만들려면 부모(root)의 시작 시각이 필요하다. 같은 프로세스가 root 를
보냈다면 기억해 둔 값을 쓰고, 아니면(재시작, 다른 인스턴스에서 이어 받은 run) 영속 trajectory 의
root 시각을 읽는 `root_started_at` 으로 푼다. 둘 다 안 되면 계층 없이 평평하게 보내고 그 건수를
`stats().flat` 에 센다.

## 진단

`stats()` 는 건수와 이유 코드만 돌려준다. 값(키, URL, 본문)은 담지 않는다. 이유 코드는 처음
나올 때 한 번만 경고 로그로 남긴다.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC
from typing import Any

import requests

from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import prepare_trace_export
from src.domain.services.trace_causal_source import (
    operation_ref,
    projection_source_from_envelope,
)
from src.domain.services.trace_projection import (
    TRACE_SINK_LANGSMITH,
    TraceDestinationV1,
    TraceRouteBindingError,
    TraceRouteBindingV1,
)
from src.infrastructure.observability.langsmith_exporter import (
    LangSmithTraceExporter,
    RunLineage,
    build_langsmith_exporter,
)
from src.infrastructure.observability.span_export_metrics import SpanExportCounts
from src.infrastructure.observability.trace_route_binding import InMemoryTraceRoutePinStore
from src.infrastructure.observability.trace_sink_selection import (
    LANGSMITH_PROJECTION_POLICY_REF,
    LANGSMITH_RETENTION_POLICY_REF,
    LangSmithSettings,
)

_log = logging.getLogger(__name__)

#: 시작 시각을 영속 trajectory 에서 찾는 함수. `(tenant_id, run_id) -> ISO-8601 | None`.
RootStartedAt = Callable[[str, str], str | None]

_STOP = object()


@dataclass(frozen=True)
class LangSmithSinkStats:
    """건수와 이유 코드. 값은 담지 않는다."""

    succeeded: int
    failed: int
    blocked: int
    dropped: int
    flat: int
    reasons: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class _Job:
    source: dict[str, Any]
    binding: TraceRouteBindingV1
    tenant_id: str
    run_id: str


class LangSmithSpanSink:
    """봉투를 LangSmith run 으로 보내는 sink. `OtelTraceExporter` 와 같은 호출 모양을 가진다."""

    def __init__(
        self,
        *,
        exporter: LangSmithTraceExporter,
        destination: TraceDestinationV1,
        root_started_at: RootStartedAt | None = None,
        projection_policy_ref: str = LANGSMITH_PROJECTION_POLICY_REF,
        retention_policy_ref: str = LANGSMITH_RETENTION_POLICY_REF,
        worker: bool = True,
        queue_size: int = 2048,
        lineage_cache_size: int = 8192,
    ) -> None:
        self._exporter = exporter
        self._destination = destination
        self._root_started_at = root_started_at
        self._projection_policy_ref = projection_policy_ref
        self._retention_policy_ref = retention_policy_ref
        self._use_worker = worker
        self._queue: queue.Queue[Any] = queue.Queue(maxsize=queue_size)
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()
        self._lineages: OrderedDict[str, RunLineage] = OrderedDict()
        self._lineage_cache_size = lineage_cache_size
        self._lock = threading.Lock()
        self._succeeded = 0
        self._failed = 0
        self._blocked = 0
        self._dropped = 0
        self._flat = 0
        self._reasons: dict[str, int] = {}

    # -- RuntimeTracePublisher 가 부르는 면 ---------------------------------------

    @property
    def exporter(self) -> LangSmithTraceExporter:
        """시험과 진단용. 이 exporter 의 모든 요청은 전선 방어를 지난다."""
        return self._exporter

    @property
    def export_counts(self) -> SpanExportCounts:
        """실전송 결과 카운터. readiness 는 이 값으로 `healthy`, `failing` 을 판정한다.

        `blocked`(우리 정책이 보내지 않은 것)는 전송 실패가 아니므로 `failed` 에 넣지 않는다.
        대기열이 가득 차 버린 span(`dropped`)은 전달되지 못했으므로 `failed` 에 센다.
        """
        with self._lock:
            return SpanExportCounts(succeeded=self._succeeded, failed=self._failed + self._dropped)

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
        """span 한 건을 대기열에 넣는다. 외부 전송 대상이 아니거나 못 넣으면 `False`.

        `payload` 는 받지만 쓰지 않는다. 운영 mode 는 불투명 ref 만 보낸다.
        `span_name` 은 봉투의 `event_name` 과 같아야 하므로 무시한다(이름은 봉투에서 읽는다).
        """
        del payload, span_name
        projection = prepare_trace_export(
            envelope,
            None,
            tenant_trace_enabled=tenant_trace_enabled,
            usage=usage,
            termination_reason=termination_reason,
        )
        if not projection["external_export"]:
            return False
        try:
            binding = TraceRouteBindingV1(
                operation_ref=operation_ref(envelope),
                sink=TRACE_SINK_LANGSMITH,
                endpoint_ref=self._destination.endpoint_ref,
                workspace_ref=self._destination.workspace_ref,
                project_ref=self._destination.project_ref,
                credential_ref=self._destination.credential_ref,
                projection_policy_ref=self._projection_policy_ref,
                created_at=envelope.started_at,
                retention_policy_ref=self._retention_policy_ref,
            )
        except TraceRouteBindingError:
            self._note("blocked", ("binding_invalid",))
            return False
        job = _Job(
            projection_source_from_envelope(
                envelope, usage=usage, termination_reason=termination_reason
            ),
            binding,
            envelope.tenant_id,
            envelope.run_id,
        )
        if not self._use_worker:
            self._process(job)
            return True
        self._ensure_worker()
        try:
            self._queue.put_nowait(job)
        except queue.Full:
            self._note("dropped", ("queue_full",))
            return False
        return True

    def force_flush(self, timeout_millis: int = 5000) -> bool:
        """대기열이 빌 때까지 기다린다. 시간 안에 비면 `True`."""
        deadline = time.monotonic() + timeout_millis / 1000
        with self._queue.all_tasks_done:
            while self._queue.unfinished_tasks:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._queue.all_tasks_done.wait(remaining)
        return True

    def shutdown(self) -> None:
        """남은 일을 짧게 비우고 작업 스레드를 멈춘다."""
        self.force_flush(2000)
        thread = self._thread
        if thread is None:
            return
        try:
            self._queue.put_nowait(_STOP)
        except queue.Full:
            return
        thread.join(timeout=3.0)

    def stats(self) -> LangSmithSinkStats:
        with self._lock:
            return LangSmithSinkStats(
                self._succeeded,
                self._failed,
                self._blocked,
                self._dropped,
                self._flat,
                tuple(sorted(self._reasons.items())),
            )

    # -- 작업 스레드 --------------------------------------------------------------

    def _ensure_worker(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        with self._start_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._run, name="langsmith-trace-sink", daemon=True
            )
            self._thread.start()

    def _run(self) -> None:
        while True:
            job = self._queue.get()
            try:
                if job is _STOP:
                    return
                self._process(job)
            except Exception:  # noqa: BLE001 - 전송 문제는 업무로 새지 않는다. 코드만 센다.
                self._note("failed", ("worker_error",))
            finally:
                self._queue.task_done()

    def _process(self, job: _Job) -> None:
        parent = self._parent_of(job)
        outcome = self._exporter.export_run(job.source, job.binding, parent=parent)
        if outcome.status == "exported":
            if outcome.lineage is not None:
                self._remember(job.source["source_event_ref"], outcome.lineage)
            self._note("succeeded", outcome.reasons)
        elif outcome.status == "blocked":
            self._note("blocked", outcome.reasons)
        else:
            self._note("failed", outcome.reasons)

    def _parent_of(self, job: _Job) -> RunLineage | None:
        parent_ref = job.source.get("parent_event_ref")
        if parent_ref is None:
            return None
        with self._lock:
            known = self._lineages.get(parent_ref)
        if known is not None:
            return known
        if self._root_started_at is None:
            return None
        try:
            started = self._root_started_at(job.tenant_id, job.run_id)
        except Exception:  # noqa: BLE001 - 시각을 못 읽으면 계층 없이 보낸다
            return None
        if started is None:
            return None
        return self._exporter.root_lineage(job.binding, parent_ref, started)

    def _remember(self, event_ref: str, lineage: RunLineage) -> None:
        with self._lock:
            self._lineages[event_ref] = lineage
            self._lineages.move_to_end(event_ref)
            while len(self._lineages) > self._lineage_cache_size:
                self._lineages.popitem(last=False)

    def _note(self, kind: str, reasons: tuple[str, ...]) -> None:
        fresh: list[str] = []
        with self._lock:
            if kind == "succeeded":
                self._succeeded += 1
                if "lineage_unresolved" in reasons:
                    self._flat += 1
            elif kind == "blocked":
                self._blocked += 1
            elif kind == "dropped":
                self._dropped += 1
            else:
                self._failed += 1
            for code in reasons:
                if code not in self._reasons:
                    fresh.append(code)
                self._reasons[code] = self._reasons.get(code, 0) + 1
        for code in fresh:
            _log.warning("langsmith trace sink: %s reason=%s", kind, code)


class PostgresTraceRootClock:
    """run 의 root(`agent.run`) 시작 시각을 영속 trajectory 에서 읽는다.

    프로세스가 바뀌어도 같은 답이 나오는 유일한 근거다. 읽기 전용이고 테넌트 범위(RLS)를 지킨다.
    """

    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    def __call__(self, tenant_id: str, run_id: str) -> str | None:
        from src.infrastructure.persistence.tenant_scope import GucTenantScope

        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT min(occurred_at) FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s AND event_name='agent.run'",
                    (tenant_id, run_id),
                )
                row = cur.fetchone()
        value = row[0] if row else None
        return value.astimezone(UTC).isoformat() if value is not None else None


def build_langsmith_span_sink(
    settings: LangSmithSettings,
    *,
    root_started_at: RootStartedAt | None = None,
    worker: bool = True,
    transport: Callable[..., requests.Response] | None = None,
) -> LangSmithSpanSink:
    """운영 LangSmith sink 를 만든다. composition 만 부른다.

    `transport` 는 합성 전송 대역을 끼우는 자리다(시험, 라이브 확인 스크립트의 dry-run).
    목적지 검증은 `settings.deploy_allowlist()` 생성 시점에 끝나며, 위반이면 예외가 난다.
    """
    exporter = build_langsmith_exporter(
        deploy=settings.deploy_allowlist(),
        destination=settings.destination,
        api_key=settings.api_key,
        pin_store=InMemoryTraceRoutePinStore(),
        transport=transport,
    )
    return LangSmithSpanSink(
        exporter=exporter,
        destination=settings.destination,
        root_started_at=root_started_at,
        worker=worker,
    )
