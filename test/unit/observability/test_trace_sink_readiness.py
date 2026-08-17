"""트레이스 싱크 readiness 는 **3상태**다 (PLAN_51 Phase 7 · 검토 M-3).

## 왜 2상태로는 안 되나

`_trace_sink_configured()` 는 참/거짓만 답한다. 그런데 실제 상태는 셋이다:

| 상태 | 뜻 | 롤아웃 판단 |
|---|---|---|
| `unconfigured` | endpoint 미설정 · 거부된 목적지 | 관측 없이 배포할 것인지 **정책 결정** |
| `configured_unverified` | 설정됐고 아직 span 이 안 나갔다 | 정상 — 방금 뜬 인스턴스 |
| `failing` | 전송 실패가 관측됐다 | 🚨 조용한 401·타임아웃. 이것이 배포 게이트가 되어야 한다 |

2상태로 접으면 둘 중 하나가 된다: `configured_unverified` 를 실패로 보면 **막 뜬 인스턴스가
롤아웃을 막고**(M-3 경고), 성공으로 보면 `failing` 이 초록으로 통과한다.

🔑 판단 근거는 `CountingSpanExporter` 의 카운터다 — `export()` 의 반환값이 아니다. 그 값은
배치 큐에 넣었다는 뜻이고 배달 증거가 아니다(Phase 1).
"""

from __future__ import annotations

from src.infrastructure.observability.span_export_metrics import SpanExportCounts
from src.infrastructure.observability.trace_sink_health import trace_sink_state

# ⚠️ `readiness` 마커를 달지 않는다. 그 마커는 `readiness_manifest.json`(32개 큐레이션 게이트)의
#    정확집합 센서에 등재돼야 하고, 등재는 **blocking 게이트 + 소유자(사람 이름)** 선언이다.
#    소유자를 코딩 에이전트가 정할 수 없으므로 등재는 사람 결정으로 남긴다(PLAN_51 §10 잔여).


def test_unconfigured_when_the_destination_is_absent_or_refused() -> None:
    assert trace_sink_state(accepted=False, counts=None) == "unconfigured"
    assert trace_sink_state(accepted=False, counts=SpanExportCounts(5, 0)) == "unconfigured"


def test_configured_but_not_yet_verified() -> None:
    """막 뜬 인스턴스다 — 실패로 접으면 롤아웃을 막는다."""
    assert trace_sink_state(accepted=True, counts=None) == "configured_unverified"
    assert trace_sink_state(accepted=True, counts=SpanExportCounts(0, 0)) == "configured_unverified"


def test_failing_when_any_export_failed() -> None:
    """🚨 한 건이라도 실패하면 실패다 — 조용한 401 이 초록으로 통과하면 안 된다."""
    assert trace_sink_state(accepted=True, counts=SpanExportCounts(0, 1)) == "failing"
    assert trace_sink_state(accepted=True, counts=SpanExportCounts(100, 1)) == "failing"


def test_healthy_only_when_something_actually_landed() -> None:
    assert trace_sink_state(accepted=True, counts=SpanExportCounts(1, 0)) == "healthy"


def test_the_states_are_exactly_four_and_named() -> None:
    """어휘를 고정한다 — 상태 이름이 롤아웃 스크립트의 계약이다."""
    from src.infrastructure.observability.trace_sink_health import TRACE_SINK_STATES

    assert TRACE_SINK_STATES == (
        "unconfigured",
        "configured_unverified",
        "failing",
        "healthy",
    )
