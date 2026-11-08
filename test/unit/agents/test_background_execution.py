from datetime import timedelta

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.evaluation.replay_auth import decode_grant

from test.unit.agents.test_execution_authority import setup as setup
from test.unit.agents.test_execution_service import identity, service

pytestmark = pytest.mark.security


def test_background_intake_and_polling_never_need_a_user_bearer(setup):
    svc, native, record = service(setup)
    selected = []

    def client(rec, ticket, bearer):
        selected.append((ticket, bearer))
        assert bearer is None
        assert ticket
        svc.authority.verify(ticket)
        return native

    svc.client_for = client
    result = svc.start(identity(record), record.run_id, "background", None)
    assert result["native_status"] == "success"
    assert len(native.created) == 1
    assert any(
        svc.ledger.operation(decode_grant(ticket).grant_id).action == "read"
        for ticket, _ in selected
    )


def test_read_ticket_cannot_create_a_thread_or_run_or_change_state(setup):
    from src.infrastructure.agent_execution.registry import ExecutionRegistry

    svc, _, record = service(setup)
    op = svc.authority.issue(record, "read", None)
    registry = ExecutionRegistry(
        key=b"synthetic-p3-key-32-bytes-only!!",
        services=lambda tenant, actor: svc,
        identity=lambda bearer: None,
        service_token=lambda token: False,
        clock=svc.authority.clock,
    )
    assert registry.authenticate(record.run_id, ticket=op.token, bearer=None)["action"] == "read"
    for action in ("thread", "run", "cancel"):
        with pytest.raises(PermissionDenied):
            registry.native(
                record.run_id,
                record.tenant_id,
                record.actor_id,
                op.operation_id,
                action,
                None,
                None,
            )
    assert not svc.ledger.operation(op.operation_id).consumed


def test_new_read_ticket_after_expiry_preserves_the_same_run_without_creation(setup):
    svc, native, record = service(setup)
    svc.start(identity(record), record.run_id, "background", None)
    first = svc.read_client(record, None)
    setup[3]["now"] += timedelta(minutes=6)
    assert svc.view(identity(record), record.run_id, None)["native_status"] == "success"
    assert first is native
    assert len(native.created) == 1
    assert len([op for op in svc.ledger.operations(record.run_id) if op.action == "read"]) == 2


def test_expired_read_ticket_cannot_be_renewed_after_membership_revocation(setup):
    svc, _, record = service(setup)
    op = svc.authority.issue(record, "read", None)
    setup[3]["now"] += timedelta(minutes=6)
    with pytest.raises(PermissionDenied):
        svc.authority.verify(op.token)
    setup[3]["revoked"] = True
    with pytest.raises(PermissionDenied):
        svc.authority.issue(record, "read", None)
