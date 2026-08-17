"""결정론 span/trace id 를 OTel SDK 에 강제한다 (PLAN_51 Phase 3 · 3S 선택지 B).

## 왜 필요한가

`tracer.start_span()` 은 **span_id 를 인자로 받지 않는다** — SDK 가 `IdGenerator` 로 만든다
(3S 실측). 그래서 우리 결정론 id 를 쓰려면 generator 를 갈아야 한다.

원안은 이 방법을 *"전역 영향"* 으로 기각했는데 틀렸다: `set_tracer_provider` 호출이 레포
전수 **0건**이고 `build_trace_exporter` 는 자기 provider 만 만든다. 실측으로 다른
`TracerProvider` 가 오염되지 않는 것도 확인했다 — **provider 스코프**다.

## 왜 스레드 로컬인가

pin 값은 "다음 `start_span` 이 쓸 값" 이라는 **상태**다. 스레드 둘이 동시에 `start_span`
하면 서로의 값을 집는다(3S 부수 발견 — 계획에 없던 요구사항). `BatchSpanProcessor` 워커와
요청 스레드가 같은 provider 를 쓰므로 가정이 아니라 실재하는 조건이다.

## pin 이 없으면

무작위로 떨어진다(`RandomIdGenerator`). 즉 이 모듈은 **기능을 끄는 쪽으로 안전**하다 —
pin 을 안 심으면 예전과 같은 동작이다.
"""

from __future__ import annotations

import threading

from opentelemetry.sdk.trace.id_generator import IdGenerator, RandomIdGenerator


class PinnedIdGenerator(IdGenerator):
    """다음에 생성할 trace/span id 를 호출자가 지정한다. 미지정이면 무작위."""

    def __init__(self) -> None:
        self._local = threading.local()
        self._fallback = RandomIdGenerator()

    def pin(self, *, trace_hex: str | None, span_hex: str | None) -> None:
        """다음 `start_span` 이 쓸 값을 이 스레드에 심는다.

        `trace_hex=None` 은 "부모 context 가 trace_id 를 준다"는 뜻이다 — 자식 span 은
        traceparent 에서 trace_id 를 물려받으므로 여기서 심지 않는다.
        """
        self._local.trace_hex = trace_hex
        self._local.span_hex = span_hex

    def clear(self) -> None:
        self.pin(trace_hex=None, span_hex=None)

    def generate_span_id(self) -> int:
        pinned = getattr(self._local, "span_hex", None)
        if pinned is None:
            return self._fallback.generate_span_id()
        # 한 번 쓰면 소비한다 — 남겨 두면 다음 span 이 같은 id 를 받아 트레이스가 깨진다.
        self._local.span_hex = None
        return int(pinned, 16)

    def generate_trace_id(self) -> int:
        pinned = getattr(self._local, "trace_hex", None)
        if pinned is None:
            return self._fallback.generate_trace_id()
        self._local.trace_hex = None
        return int(pinned, 16)
