import pytest
from src.application.automations.run_rule_policy import build_online_eval_run_rule
from src.domain.interfaces.ports import TriggerKind
from src.domain.services.business_sli import EVALUATOR_VERSION, FEATURE_SLI_CATALOG

from test.builders import make_automation, make_trigger_spec


@pytest.mark.readiness
def test_online_eval_run_rule_policy_is_tenant_scoped_and_extended_retention():
    automation = make_automation(
        trigger=make_trigger_spec(kind=TriggerKind.SCHEDULE, capability="MON-03")
    )

    policy = build_online_eval_run_rule(
        automation,
        annotation_queue_id="queue-quality-review",
        sampling_rate=0.25,
    )

    assert policy.display_name.startswith(f"{automation.identity.tenant_id}:MON-03:")
    assert policy.sampling_rate == 0.25
    assert f"eq(metadata.tenant_id,{automation.identity.tenant_id})" in policy.filter
    assert "eq(metadata.capability,MON-03)" in policy.filter
    assert policy.evaluators
    assert policy.code_evaluators == ("total_cost", "error_count", EVALUATOR_VERSION)
    assert set(FEATURE_SLI_CATALOG) == {f"F{index:02d}" for index in range(1, 11)}
    assert policy.add_to_annotation_queue_id == "queue-quality-review"
    assert policy.group_by == "thread_id"
    assert policy.retention_class == "extended"


@pytest.mark.readiness
def test_online_eval_sampling_rate_is_required_and_bounded():
    automation = make_automation()

    with pytest.raises(ValueError):
        build_online_eval_run_rule(
            automation,
            annotation_queue_id="queue",
            sampling_rate=0,
        )
    with pytest.raises(ValueError):
        build_online_eval_run_rule(
            automation,
            annotation_queue_id="queue",
            sampling_rate=1.01,
        )
