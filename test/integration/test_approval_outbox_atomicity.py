import pytest

pytestmark = [pytest.mark.integration, pytest.mark.awaiting_impl]


def test_approve_and_outbox_enqueue_are_one_transaction():
    """Approved R3/R4 request must atomically create exactly one outbox row."""
    raise NotImplementedError(
        "approval_requests approved transition and outbox insert must be atomic"
    )


def test_duplicate_resume_cannot_enqueue_second_job():
    """Duplicate HITL resume payload must not create another outbox row."""
    raise NotImplementedError("graph_resumes.approval_request_id must be unique/consumed once")


def test_idempotency_key_unique_per_tenant():
    """Same tenant/idempotency_key must enqueue once; different tenants are isolated."""
    raise NotImplementedError("outbox must enforce UNIQUE(tenant_id, idempotency_key)")
