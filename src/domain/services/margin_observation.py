"""Deterministic F05 margin-exception findings over the canonical MON-02 result."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from src.domain.entities.margin import LossZone, MenuMargin
from src.domain.services.margin_calc import THIN_MARGIN_THRESHOLD

RULESET_VERSION = "f05.margin-observation.v1"
_HIGH_IMPACT_COMPLETENESS_FLOOR = 0.8


class MarginExceptionType(StrEnum):
    NEGATIVE_MARGIN = "negative_margin"
    LOW_MARGIN = "low_margin"
    MISSING_RECIPE = "missing_recipe"
    SALES_ANOMALY = "sales_anomaly"
    STALE_INPUT = "stale_input"


@dataclass(frozen=True)
class MarginExceptionFinding:
    type: MarginExceptionType
    subject_ref: str
    observed_value: dict[str, int | float | bool | str]
    baseline: dict[str, int | float | bool | str]
    evidence_refs: tuple[str, ...]
    severity: Literal["attention", "urgent"]
    high_impact: bool


def detect_margin_exceptions(
    *,
    lines: Sequence[MenuMargin],
    line_evidence: Mapping[str, tuple[str, ...]],
    missing_recipe_menu_ids: Sequence[str],
    source_evidence_refs: Sequence[str],
    stale_source_refs: Sequence[str],
    input_completeness_ratio: float,
    calculation_blocked: bool,
    sales_missing: bool,
) -> tuple[MarginExceptionFinding, ...]:
    """Return only findings supported by the deterministic calculation inputs."""

    findings: list[MarginExceptionFinding] = []
    for line in lines:
        if line.zone is LossZone.LOSS:
            findings.append(
                MarginExceptionFinding(
                    type=MarginExceptionType.NEGATIVE_MARGIN,
                    subject_ref=f"menu:{line.menu_id}",
                    observed_value={
                        "direct_cost_margin_krw": line.direct_cost_margin_krw,
                        "direct_cost_margin_rate": line.margin_rate,
                    },
                    baseline={"direct_cost_margin_rate_gte": 0},
                    evidence_refs=line_evidence.get(line.menu_id, ()),
                    severity="urgent",
                    high_impact=True,
                )
            )
        elif line.zone is LossZone.THIN:
            findings.append(
                MarginExceptionFinding(
                    type=MarginExceptionType.LOW_MARGIN,
                    subject_ref=f"menu:{line.menu_id}",
                    observed_value={"direct_cost_margin_rate": line.margin_rate},
                    baseline={"healthy_margin_rate_gte": THIN_MARGIN_THRESHOLD},
                    evidence_refs=line_evidence.get(line.menu_id, ()),
                    severity="attention",
                    high_impact=False,
                )
            )

    missing_is_high_impact = (
        calculation_blocked or input_completeness_ratio < _HIGH_IMPACT_COMPLETENESS_FLOOR
    )
    source_refs = tuple(dict.fromkeys(source_evidence_refs))
    for menu_id in missing_recipe_menu_ids:
        findings.append(
            MarginExceptionFinding(
                type=MarginExceptionType.MISSING_RECIPE,
                subject_ref=f"menu:{menu_id}",
                observed_value={"recipe_present": False},
                baseline={"recipe_present": True},
                evidence_refs=source_refs,
                severity="urgent" if missing_is_high_impact else "attention",
                high_impact=missing_is_high_impact,
            )
        )

    stale_refs = tuple(dict.fromkeys(stale_source_refs))
    all_sources_stale = bool(source_refs) and set(source_refs).issubset(stale_refs)
    for source_ref in stale_refs:
        findings.append(
            MarginExceptionFinding(
                type=MarginExceptionType.STALE_INPUT,
                subject_ref=source_ref,
                observed_value={"stale": True},
                baseline={"stale": False},
                evidence_refs=(source_ref,),
                severity="urgent" if all_sources_stale else "attention",
                high_impact=all_sources_stale,
            )
        )

    if sales_missing:
        findings.append(
            MarginExceptionFinding(
                type=MarginExceptionType.SALES_ANOMALY,
                subject_ref="sales:missing",
                observed_value={"sales_rows_present": False},
                baseline={"sales_rows_present": True},
                evidence_refs=(),
                severity="urgent",
                high_impact=True,
            )
        )
    return tuple(findings)


__all__ = [
    "MarginExceptionFinding",
    "MarginExceptionType",
    "RULESET_VERSION",
    "detect_margin_exceptions",
]
