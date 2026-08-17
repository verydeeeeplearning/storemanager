"""전송 결과를 세는 `SpanExporter` 래퍼 (PLAN_51 Phase 1 · X-4).

## 왜 이 층인가

`BatchSpanProcessor` 는 span 을 큐에 넣고 **워커 스레드**에서 내보낸다. 그래서 401·타임아웃·
DNS 실패는 `OtelTraceExporter.export()` 가 `True` 를 돌려준 **뒤에** 일어나고, 호출부는
아무것도 모른다. 발행 경로(`RuntimeTracePublisher._fan_out`)에 계측을 달면 **영원히 0을 센다.**

실패를 볼 수 있는 유일한 자리는 `BatchSpanProcessor` 가 실제로 호출하는 객체 — 즉
`SpanExporter` 안쪽이다. 그래서 래핑한다:

    BatchSpanProcessor(CountingSpanExporter(OTLPSpanExporter(...)))

## 로그에 무엇을 남기나

| 남긴다 | 남기지 않는다 |
|---|---|
| `span_id`(트레이스↔로그 조인 키) | 예외 객체·메시지 |
| 결과 코드·개수·span 이름 | 속성 값·payload |

🔒 **예외 본문을 로그에 넣지 않는다.** psycopg 예외 문자열에는 컬럼 값이 실린다(실측:
`Key (email)=(hong@example.com)`). 관측을 고치려고 만든 코드가 로그로 PII 를 내보내면
같은 문제를 다른 곳으로 옮기는 것이다. **타입 이름만** 분류자로 남긴다.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from threading import Lock
from typing import Any

from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

_log = logging.getLogger(__name__)

#: 로그 한 줄에 실을 span_id 상한. 배치가 커도 로그가 폭발하지 않게 자른다.
_SPAN_ID_SAMPLE = 5


@dataclass(frozen=True)
class SpanExportCounts:
    """readiness 3상태(`unconfigured`/`configured_unverified`/`failing`)의 입력."""

    succeeded: int
    failed: int

    @property
    def total(self) -> int:
        return self.succeeded + self.failed

    @property
    def observed(self) -> bool:
        """한 번이라도 전송을 시도했는가 — `configured_unverified` 와 구별하는 값."""
        return self.total > 0


class CountingSpanExporter(SpanExporter):
    """실 exporter 를 감싸 성공/실패를 세고, 실패만 경고로 남긴다.

    스레드 안전해야 한다 — `BatchSpanProcessor` 워커가 호출하고 readiness 는 요청 스레드에서
    읽는다.
    """

    def __init__(self, inner: SpanExporter) -> None:
        self._inner = inner
        self._lock = Lock()
        self._succeeded = 0
        self._failed = 0

    @property
    def counts(self) -> SpanExportCounts:
        with self._lock:
            return SpanExportCounts(succeeded=self._succeeded, failed=self._failed)

    def export(self, spans: Sequence[Any]) -> SpanExportResult:
        try:
            result = self._inner.export(spans)
        except Exception as exc:  # noqa: BLE001 -- 배치 워커에서 새면 프로세서가 죽는다
            self._record(len(spans), failed=True)
            _log.warning(
                "trace span export raised: kind=%s spans=%d span_ids=%s",
                type(exc).__name__,
                len(spans),
                _span_ids(spans),
            )
            return SpanExportResult.FAILURE
        if result is SpanExportResult.SUCCESS:
            self._record(len(spans), failed=False)
            return result
        self._record(len(spans), failed=True)
        _log.warning(
            "trace span export failed: result=%s spans=%d span_ids=%s",
            getattr(result, "name", result),
            len(spans),
            _span_ids(spans),
        )
        return result

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return bool(self._inner.force_flush(timeout_millis))

    def shutdown(self) -> None:
        self._inner.shutdown()

    def _record(self, count: int, *, failed: bool) -> None:
        with self._lock:
            if failed:
                self._failed += count
            else:
                self._succeeded += count


def _span_ids(spans: Sequence[Any]) -> str:
    """조인 키만 뽑는다. 속성·이벤트는 값이 실려 있을 수 있으므로 건드리지 않는다."""
    ids: list[str] = []
    for span in spans[:_SPAN_ID_SAMPLE]:
        attributes = getattr(span, "attributes", None) or {}
        value = attributes.get("storeos.span_id")
        if value is None:
            context = getattr(span, "context", None)
            span_id = getattr(context, "span_id", None)
            value = format(span_id, "016x") if isinstance(span_id, int) else "unknown"
        ids.append(str(value))
    suffix = "…" if len(spans) > _SPAN_ID_SAMPLE else ""
    return ",".join(ids) + suffix
