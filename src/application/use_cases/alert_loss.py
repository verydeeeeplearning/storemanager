"""로스(적자) 구간 경보 use case (PLAN_05B Phase 3 · SPEC §9.3).

순마진 리포트에서 LOSS 구간 메뉴만 골라 경보를 만든다. 외부 발송은 선택적 notify 싱크로
위임(인앱/대시보드는 프레젠테이션). 결정적·도메인 의존. 외부 side-effect(outbox) 없음(SAGA 비대상).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from src.domain.entities.margin import MarginReport


@dataclass(frozen=True)
class LossAlert:
    """적자 메뉴 1건 경보."""

    menu_id: str
    name: str
    net_margin_krw: int
    margin_rate: float
    message: str


def alert_loss(
    report: MarginReport, *, notify: Callable[[LossAlert], None] | None = None
) -> list[LossAlert]:
    """LOSS 구간 메뉴마다 경보 생성. notify 싱크가 있으면 각 경보를 발행."""
    alerts: list[LossAlert] = []
    for line in report.loss_lines:
        alert = LossAlert(
            menu_id=line.menu_id,
            name=line.name,
            net_margin_krw=line.net_margin_krw,
            margin_rate=line.margin_rate,
            message=(
                f"'{line.name}' 직접 원재료비 기준 상품 마진 "
                f"{line.direct_cost_margin_krw:,}원 (원재료비가 판매가를 초과)"
            ),
        )
        if notify is not None:
            notify(alert)
        alerts.append(alert)
    return alerts
