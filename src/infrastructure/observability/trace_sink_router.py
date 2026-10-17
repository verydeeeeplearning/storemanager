"""run 단위 sink 라우터: 새 run 은 선택된 sink, 진행 중 run 은 기존 sink (PLAN_71 P71-C08).

`RuntimeTracePublisher` 는 exporter 객체 하나만 안다. sink 를 바꾸는 동안에는 두 sink 가 함께
살아 있어야 하므로(진행 중 run 은 기존 sink 에서 끝나야 한다) 이 라우터가 그 한 자리를 대신한다.
호출 모양은 `OtelTraceExporter` 와 같다(`export`, `export_counts`, `force_flush`, `shutdown`).

## 불변식

1. **하나의 run 은 하나의 sink 로만 간다.** sink 는 run 의 root 시작 시각과 `SWITCH_AT` 의 비교로
   정해진다(`trace_sink_selection` 참조). 이 시각은 영속 trajectory 에 있어서 재시작과 다른
   인스턴스에서도 같은 답이다.
2. 정해진 sink 는 프로세스 안에서 `TraceRoutePinStore` 에 한 번 더 고정한다. 같은 operation 이 다른
   sink 로 가려 하면(코드 결함) 보내지 않고 `sink_conflict` 로 센다. 이 거부 덕에 이중 전송은
   구조적으로 불가능하다.
3. 정할 수 없으면(시각을 못 읽음) 보내지 않는다. 어느 쪽이 맞는지 모르는데 보내면 이중 전송이 될 수
   있다. 영속 trajectory 는 그대로 남으므로 잃는 것은 외부 사본뿐이다.
4. 라우터는 `payload` 를 만지지 않고 그대로 sink 에 넘긴다. 본문 가림과 `actor_id` 제외는 각 sink 의
   몫이다.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.trace_causal_source import operation_ref
from src.domain.services.trace_projection import TraceRoutePinStore
from src.infrastructure.observability.trace_route_binding import InMemoryTraceRoutePinStore
from src.infrastructure.observability.trace_sink_selection import TraceSinkPlan

_log = logging.getLogger(__name__)

#: 시각을 영속 trajectory 에서 읽는 함수. `(tenant_id, run_id) -> ISO-8601 | None`.
RootStartedAt = Callable[[str, str], str | None]

_ROOT_EVENT = "agent.run"


class RoutedTraceSink:
    """`plan.selected` 와 `plan.previous` 중 run 마다 하나로 보낸다."""

    def __init__(
        self,
        *,
        sinks: Mapping[str, Any],
        plan: TraceSinkPlan,
        root_started_at: RootStartedAt | None = None,
        pins: TraceRoutePinStore | None = None,
        memo_size: int = 50_000,
    ) -> None:
        if not plan.is_switching:
            raise ValueError("RoutedTraceSink needs a plan with previous and switch_at")
        missing = {plan.selected, str(plan.previous)} - set(sinks)
        if missing:
            raise ValueError(f"sinks missing for {sorted(missing)}")
        self._sinks = dict(sinks)
        self._plan = plan
        self._root_started_at = root_started_at
        self._pins = pins if pins is not None else InMemoryTraceRoutePinStore()
        self._memo: OrderedDict[str, str] = OrderedDict()
        self._memo_size = memo_size
        self._lock = threading.Lock()
        self._routed: dict[str, int] = {}
        self._refused: dict[str, int] = {}

    # -- RuntimeTracePublisher 가 부르는 면 ---------------------------------------

    @property
    def export_counts(self) -> Any | None:
        """readiness 는 **새 run 이 가는 sink** 의 전송 결과를 본다."""
        return getattr(self._sinks[self._plan.selected], "export_counts", None)

    def export(
        self,
        envelope: ObservabilityEnvelope,
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> bool:
        name = self._decide(envelope)
        if name is None:
            self._count(self._refused, "route_unresolved")
            return False
        claim = self._pins.claim(operation_ref(envelope), name, f"sink:{name}")
        if not claim.ok:
            self._count(self._refused, claim.reason or "route_pin_refused")
            return False
        self._count(self._routed, name)
        return bool(self._sinks[name].export(envelope, payload, **kwargs))

    def force_flush(self, timeout_millis: int = 5000) -> bool:
        results = [
            bool(sink.force_flush(timeout_millis))
            for sink in self._sinks.values()
            if hasattr(sink, "force_flush")
        ]
        return all(results) if results else False

    def shutdown(self) -> None:
        for sink in self._sinks.values():
            if hasattr(sink, "shutdown"):
                sink.shutdown()

    def stats(self) -> dict[str, dict[str, int]]:
        """sink 별로 보낸 건수와 거부 사유별 건수. 값은 담지 않는다."""
        with self._lock:
            return {"routed": dict(self._routed), "refused": dict(self._refused)}

    # -- 내부 ---------------------------------------------------------------------

    def _decide(self, envelope: ObservabilityEnvelope) -> str | None:
        op = operation_ref(envelope)
        with self._lock:
            cached = self._memo.get(op)
            if cached is not None:
                self._memo.move_to_end(op)
                return cached
        started = self._read_root_start(envelope)
        if started is None:
            return None
        previous = str(self._plan.previous)
        switch_at = self._plan.switch_at
        assert switch_at is not None  # is_switching 이 보장한다
        name = self._plan.selected if started >= switch_at else previous
        with self._lock:
            self._memo[op] = name
            while len(self._memo) > self._memo_size:
                self._memo.popitem(last=False)
        return name

    def _read_root_start(self, envelope: ObservabilityEnvelope) -> datetime | None:
        value: str | None = None
        if self._root_started_at is not None:
            try:
                value = self._root_started_at(envelope.tenant_id, envelope.run_id)
            except Exception:  # noqa: BLE001 - 읽지 못하면 정할 수 없는 것으로 닫는다
                _log.warning("trace sink router: root start lookup failed")
        if value is None and envelope.event_name == _ROOT_EVENT:
            value = envelope.started_at
        if value is None:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)

    def _count(self, bucket: dict[str, int], key: str) -> None:
        with self._lock:
            bucket[key] = bucket.get(key, 0) + 1
