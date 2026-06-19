"""순마진 악화 → 연계 신호(telemetry) 발행 use case (PLAN_05B Phase 4 · SPEC §7.6).

순마진 리포트가 악화(적자 또는 얇은 마진) 상태면 telemetry 싱크로 `MarginSignalEvent`를 발행해
인텔리전스/성장 서브시스템의 입력으로 흘려보낸다. 건전하면 신호 없음(노이즈 0). 결정적·도메인 의존.
"""

from __future__ import annotations

from collections.abc import Callable

from src.domain.entities.margin import MarginReport
from src.domain.events.margin_signal import MarginSignalEvent

# 연계 신호 발행 임계 — overall 마진율이 이 미만이면 신호(악화).
SIGNAL_MARGIN_THRESHOLD = 0.15


def _severity(report: MarginReport, *, threshold: float) -> str:
    if report.has_loss or report.overall_margin_rate < 0:
        return "critical"
    if report.overall_margin_rate < threshold:
        return "warn"
    return "info"


def emit_margin_signal(
    report: MarginReport,
    *,
    telemetry_sink: Callable[[MarginSignalEvent], None],
    threshold: float = SIGNAL_MARGIN_THRESHOLD,
) -> MarginSignalEvent | None:
    """악화 시 연계 신호를 telemetry로 발행하고 이벤트를 반환. 건전하면 None(발행 안 함)."""
    severity = _severity(report, threshold=threshold)
    if severity == "info":
        return None
    event = MarginSignalEvent(
        event="margin.signal",
        tenant_id=report.tenant_id,
        overall_margin_rate=report.overall_margin_rate,
        loss_menu_count=len(report.loss_lines),
        severity=severity,
    )
    telemetry_sink(event)
    return event
