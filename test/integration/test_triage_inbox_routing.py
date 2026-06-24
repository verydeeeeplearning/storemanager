import pytest
from src.application.automations.run_rule_policy import route_eval_to_triage_inbox


@pytest.mark.readiness
def test_eval_failure_or_user_correction_routes_to_tenant_scoped_triage_inbox():
    failed = route_eval_to_triage_inbox(
        tenant_id="tenant-a",
        run_id="run-1",
        eval_passed=False,
        user_correction=False,
        annotation_queue_id="queue-a",
    )
    corrected = route_eval_to_triage_inbox(
        tenant_id="tenant-a",
        run_id="run-2",
        eval_passed=True,
        user_correction=True,
        annotation_queue_id="queue-a",
    )
    passed = route_eval_to_triage_inbox(
        tenant_id="tenant-a",
        run_id="run-3",
        eval_passed=True,
        user_correction=False,
        annotation_queue_id="queue-a",
    )

    assert failed is not None
    assert failed.reason == "eval_failed"
    assert failed.tenant_scope_key == "tenant-a:run-1"
    assert corrected is not None
    assert corrected.reason == "user_correction"
    assert corrected.tenant_scope_key == "tenant-a:run-2"
    assert passed is None


def test_triage_inbox_routes_do_not_cross_tenant_scope():
    tenant_a = route_eval_to_triage_inbox(
        tenant_id="tenant-a",
        run_id="same-run",
        eval_passed=False,
        user_correction=False,
        annotation_queue_id="queue-a",
    )
    tenant_b = route_eval_to_triage_inbox(
        tenant_id="tenant-b",
        run_id="same-run",
        eval_passed=False,
        user_correction=False,
        annotation_queue_id="queue-b",
    )

    assert tenant_a is not None
    assert tenant_b is not None
    assert tenant_a.tenant_scope_key != tenant_b.tenant_scope_key
