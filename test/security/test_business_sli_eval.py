"""Trust boundaries for PLAN_40 deterministic online evaluation."""

from dataclasses import fields
from datetime import UTC, datetime

import pytest
from src.application.automations.run_rule_policy import build_online_eval_run_rule
from src.domain.errors import CrossTenantAccess, InvalidValue
from src.domain.services.business_sli import (
    BusinessSliFact,
    BusinessSliKind,
    evaluate_business_sli,
)

from test.builders import make_automation

pytestmark = [pytest.mark.security]


def _fact(**overrides: object) -> BusinessSliFact:
    values = {
        "tenant_id": "tenant-a",
        "feature_id": "F08",
        "kind": BusinessSliKind.SENSITIVE_OUTPUT_REPORT,
        "evidence_ref": "eval-event:sensitive-output-1",
        "occurred_at": datetime(2026, 7, 14, tzinfo=UTC),
    }
    values.update(overrides)
    return BusinessSliFact(**values)  # type: ignore[arg-type]


def test_online_business_eval_is_ref_only_and_tenant_scoped() -> None:
    fact = _fact()
    result = evaluate_business_sli(tenant_id="tenant-a", facts=(fact,))

    assert {field.name for field in fields(BusinessSliFact)} == {
        "tenant_id",
        "feature_id",
        "kind",
        "evidence_ref",
        "occurred_at",
        "observed_at",
    }
    assert result.evidence_refs == (fact.evidence_ref,)
    assert result.violation_codes == ("observed:sensitive_output_report",)

    with pytest.raises(CrossTenantAccess):
        evaluate_business_sli(
            tenant_id="tenant-b", facts=(fact,)
        )
    with pytest.raises(InvalidValue, match="opaque reference"):
        _fact(evidence_ref="raw customer phone 010-1234-5678")


def test_model_judge_alone_cannot_form_an_online_eval_policy() -> None:
    with pytest.raises(ValueError, match="deterministic code evaluator"):
        build_online_eval_run_rule(
            make_automation(),
            annotation_queue_id="queue",
            sampling_rate=0.1,
            evaluators=("quality_judge",),
            code_evaluators=(),
        )
