"""순마진 연계 신호 이벤트 (PLAN_05B Phase 4 · SPEC §7.6).

순마진 악화를 인텔리전스/성장 서브시스템에 알리는 telemetry 이벤트. 도메인 순수(외부 의존 0).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MarginSignalEvent:
    """순마진 악화 연계 신호 — 다른 서브시스템의 입력(유기적 동작)."""

    event: str  # "margin.signal"
    tenant_id: str
    overall_margin_rate: float
    loss_menu_count: int
    severity: str  # "info" | "warn" | "critical"
