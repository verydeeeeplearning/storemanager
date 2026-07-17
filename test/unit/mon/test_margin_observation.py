from __future__ import annotations

from src.domain.entities.margin import LossZone, MenuMargin
from src.domain.services.margin_observation import (
    MarginExceptionType,
    detect_margin_exceptions,
)


def _line(menu_id: str, *, margin: int, rate: float, zone: LossZone) -> MenuMargin:
    return MenuMargin(
        menu_id=menu_id,
        name=menu_id,
        unit_cost_krw=8_000,
        sell_price_krw=10_000,
        units_sold=1,
        net_margin_krw=margin,
        margin_rate=rate,
        zone=zone,
    )


def test_margin_exception_detection_is_deterministic_and_only_marks_high_impact() -> None:
    findings = detect_margin_exceptions(
        lines=(
            _line("loss", margin=-1_000, rate=-0.1, zone=LossZone.LOSS),
            _line("thin", margin=1_000, rate=0.1, zone=LossZone.THIN),
        ),
        line_evidence={
            "loss": ("menu_cost:loss", "sales:loss"),
            "thin": ("menu_cost:thin", "sales:thin"),
        },
        missing_recipe_menu_ids=("missing",),
        source_evidence_refs=("sales:csv:store:2026-07-14",),
        stale_source_refs=("sales:csv:store:2026-07-14",),
        input_completeness_ratio=0.5,
        calculation_blocked=False,
        sales_missing=False,
    )

    assert [item.type for item in findings] == [
        MarginExceptionType.NEGATIVE_MARGIN,
        MarginExceptionType.LOW_MARGIN,
        MarginExceptionType.MISSING_RECIPE,
        MarginExceptionType.STALE_INPUT,
    ]
    assert [item.type for item in findings if item.high_impact] == [
        MarginExceptionType.NEGATIVE_MARGIN,
        MarginExceptionType.MISSING_RECIPE,
        MarginExceptionType.STALE_INPUT,
    ]
    assert findings[0].evidence_refs == ("menu_cost:loss", "sales:loss")
    assert findings[1].baseline == {"healthy_margin_rate_gte": 0.15}


def test_healthy_current_inputs_produce_no_exception() -> None:
    assert (
        detect_margin_exceptions(
            lines=(_line("healthy", margin=5_000, rate=0.5, zone=LossZone.HEALTHY),),
            line_evidence={"healthy": ("menu_cost:healthy", "sales:healthy")},
            missing_recipe_menu_ids=(),
            source_evidence_refs=("sales:live:store:2026-07-14",),
            stale_source_refs=(),
            input_completeness_ratio=1.0,
            calculation_blocked=False,
            sales_missing=False,
        )
        == ()
    )
