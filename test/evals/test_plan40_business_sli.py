"""PLAN_40F deterministic business-SLI golden cases."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from src.domain.services.business_sli import (
    EVALUATOR_VERSION,
    FEATURE_SLI_CATALOG,
    BusinessSliFact,
    BusinessSliKind,
    evaluate_business_sli,
)

pytestmark = [pytest.mark.cheap_grader]

GOLDEN = Path(__file__).parent / "golden" / "plan40" / "business_sli.json"
NOW = datetime(2026, 7, 14, tzinfo=UTC)


def _fact(feature_id: str, kind: BusinessSliKind, suffix: str) -> BusinessSliFact:
    return BusinessSliFact(
        tenant_id="tenant-a",
        feature_id=feature_id,
        kind=kind,
        evidence_ref=f"event:{feature_id}:{suffix}",
        occurred_at=NOW,
    )


def test_f01_to_f10_golden_leading_metrics_are_evidence_calculated() -> None:
    rows = json.loads(GOLDEN.read_text(encoding="utf-8"))
    facts = tuple(
        _fact(row["feature_id"], BusinessSliKind(row["kind"]), str(index))
        for index, row in enumerate(rows)
    )

    result = evaluate_business_sli(tenant_id="tenant-a", facts=facts)
    replay = evaluate_business_sli(tenant_id="tenant-a", facts=tuple(reversed(facts)))

    assert set(FEATURE_SLI_CATALOG) == {f"F{index:02d}" for index in range(1, 11)}
    assert result.evaluator_version == EVALUATOR_VERSION
    assert {item.metric_name for item in result.observations} == {
        row["metric"] for row in rows
    }
    assert all(item.value == 1 and item.evidence_refs for item in result.observations)
    assert result.observation_digest == replay.observation_digest
    assert result.evidence_ref.startswith("business-sli:sha256:")


def test_common_online_facts_preserve_refs_without_thresholds() -> None:
    count_kinds = (
        BusinessSliKind.CASE_REOPENED,
        BusinessSliKind.FALSE_POSITIVE,
        BusinessSliKind.TAKEOVER,
        BusinessSliKind.APPROVAL_EDITED,
        BusinessSliKind.APPROVAL_REJECTED,
        BusinessSliKind.APPROVAL_EXPIRED,
        BusinessSliKind.SOURCE_STALE,
        BusinessSliKind.EXTERNAL_RECEIPT,
        BusinessSliKind.OUTCOME_UNKNOWN,
        BusinessSliKind.DEAD_LETTER,
        BusinessSliKind.POLICY_DRIFT,
        BusinessSliKind.MODEL_DRIFT,
        BusinessSliKind.TOOL_DRIFT,
        BusinessSliKind.COST_DRIFT,
        BusinessSliKind.RUNTIME_DRIFT,
        BusinessSliKind.USER_DECISION_TOUCH,
        BusinessSliKind.USER_MONITORING_TOUCH,
        BusinessSliKind.SENSITIVE_OUTPUT_REPORT,
    )
    facts = [
        _fact("F08", kind, str(index)) for index, kind in enumerate(count_kinds)
    ]
    facts.extend(
        (
            BusinessSliFact(
                tenant_id="tenant-a",
                feature_id="F08",
                kind=BusinessSliKind.PROJECTION_LAG,
                evidence_ref="projection:event-1",
                occurred_at=NOW,
                observed_at=NOW + timedelta(milliseconds=250),
            ),
            BusinessSliFact(
                tenant_id="tenant-a",
                feature_id="F05",
                kind=BusinessSliKind.OUTCOME_DURATION,
                evidence_ref="case:margin-review-1",
                occurred_at=NOW,
                observed_at=NOW + timedelta(seconds=5),
            ),
        )
    )

    result = evaluate_business_sli(tenant_id="tenant-a", facts=facts)
    metrics = {item.metric_name: item for item in result.observations}

    assert metrics["projection_lag_ms"].value == 250
    assert metrics["margin_anomaly_review_duration_ms"].value == 5000
    assert metrics["external_receipt_count"].violation_code is None
    assert "observed:outcome_unknown" in result.violation_codes
    assert "observed:dead_letter" in result.violation_codes
    assert result.evidence_refs == tuple(sorted(fact.evidence_ref for fact in facts))
    assert not hasattr(result, "promotion_decision")
