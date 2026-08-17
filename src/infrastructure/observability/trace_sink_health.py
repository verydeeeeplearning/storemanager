"""트레이스 싱크 상태 판정 (PLAN_51 Phase 7 · 검토 M-3).

## 왜 참/거짓이 아닌가

`_trace_sink_configured()` 는 2상태다. 실제 상태는 넷이고, 접으면 둘 중 하나가 망가진다:

- `configured_unverified` 를 **실패**로 보면 → 막 뜬 인스턴스가 롤아웃을 막는다
- `configured_unverified` 를 **성공**으로 보면 → `failing`(조용한 401)이 초록으로 통과한다

| 상태 | 뜻 |
|---|---|
| `unconfigured` | endpoint 미설정이거나 **거부된 목적지**(P0.3) |
| `configured_unverified` | 설정됐고 아직 아무 span 도 나가지 않았다 |
| `failing` | 🚨 전송 실패가 관측됐다 — 배포 게이트가 되어야 한다 |
| `healthy` | 실제로 배달됐다 |

🔑 판단 근거는 `CountingSpanExporter` 의 카운터다 — `export()` 의 반환값이 아니다. 그것은
배치 큐에 넣었다는 뜻이고 배달 증거가 아니다(Phase 1 · X-4).
"""

from __future__ import annotations

from typing import Any, Literal

TraceSinkState = Literal["unconfigured", "configured_unverified", "failing", "healthy"]

TRACE_SINK_STATES: tuple[TraceSinkState, ...] = (
    "unconfigured",
    "configured_unverified",
    "failing",
    "healthy",
)


def trace_sink_state(*, accepted: bool, counts: Any | None) -> TraceSinkState:
    """싱크 상태. `accepted` 는 목적지 검증 결과(`otlp_endpoint_accepted`)다.

    🔒 **거부된 목적지는 `unconfigured` 다.** 카운터가 성공을 보고해도 그렇다 — 조립이 거부할
    목적지를 "설정됨" 으로 답하면 롤아웃이 거짓 초록으로 통과한다(P0.3과 같은 이유).
    """
    if not accepted:
        return "unconfigured"
    if counts is None or not counts.observed:
        return "configured_unverified"
    if counts.failed > 0:
        return "failing"
    return "healthy"
