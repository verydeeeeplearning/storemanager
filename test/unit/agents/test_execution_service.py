from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.service import ExecutionService

from test.unit.agents.test_execution_authority import setup as setup


class Native:
    def __init__(self):
        self.created = []
        self.cancelled = []
        self.state = {"values": {"messages": []}, "tasks": [], "next": []}
        self.threads = SimpleNamespace(
            create=lambda **kw: {}, get=lambda tid: {}, get_state=lambda tid: self.state
        )
        self.runs = SimpleNamespace(
            create=self.create,
            get=lambda tid, rid: {"run_id": rid, "status": "success"},
            cancel=self.cancel,
        )

    def create(self, *args, **kwargs):
        self.created.append(kwargs)
        return {"run_id": str(uuid4()), "status": "pending"}

    def cancel(self, *args, **kwargs):
        self.cancelled.append((args, kwargs))


def service(setup):
    authority, ledger, record, state = setup
    native = Native()
    source = SimpleNamespace(
        freeze=lambda who, rid: record,
        payload=lambda rec: {"messages": [{"role": "user", "content": "synthetic"}]},
        stop=lambda rec, who: None,
        resume=lambda rec, approval, native_state: (_ for _ in ()).throw(
            PermissionDenied("no approval")
        ),
    )
    return ExecutionService(authority, source, lambda rec, token, bearer: native), native, record


def test_payload_change_cannot_be_signed_as_the_original_source(setup):
    svc, native, record = service(setup)
    svc.source.payload = lambda rec: {"messages": [{"role": "user", "content": "changed"}]}
    with pytest.raises(PermissionDenied):
        svc.start(identity(record), record.run_id, "client-key", "jwt")
    assert not native.created


def identity(record):
    return SimpleNamespace(tenant_id=record.tenant_id, actor_id=record.actor_id)


def test_network_retry_returns_the_same_execution_without_another_native_create(setup):
    svc, native, record = service(setup)
    svc.start(identity(record), record.run_id, "client-key", "jwt")
    svc.start(identity(record), record.run_id, "client-key", "jwt")
    assert len(native.created) == 1


def test_first_admission_does_not_require_an_existing_receipt(setup):
    svc, native, record = service(setup)
    with svc.ledger.connect() as db:
        db.execute("DELETE FROM executions WHERE run_id=?", (record.run_id,))
    result = svc.start(identity(record), record.run_id, "first-key", "jwt")
    assert result["delivery"] == "submitted"


def test_native_create_timeout_is_not_reported_as_success_or_repeated(setup):
    svc, native, record = service(setup)

    def lost(*args, **kwargs):
        native.created.append(kwargs)
        raise TimeoutError("synthetic")

    native.runs.create = lost
    assert (
        svc.start(identity(record), record.run_id, "client-key", "jwt")["delivery"] == "unconfirmed"
    )
    svc.start(identity(record), record.run_id, "client-key", "jwt")
    assert len(native.created) == 1


def test_read_for_another_actor_cannot_use_a_known_run_id(setup):
    svc, native, record = service(setup)
    with pytest.raises(PermissionDenied):
        svc.view(
            SimpleNamespace(tenant_id=record.tenant_id, actor_id=str(uuid4())), record.run_id, "jwt"
        )


def test_resume_requires_a_canonical_approval_before_native_command(setup):
    svc, native, record = service(setup)
    svc.start(identity(record), record.run_id, "client-key", "jwt")
    with pytest.raises(PermissionDenied):
        svc.resume(identity(record), record.run_id, str(uuid4()), "jwt")
    assert len(native.created) == 1


def test_stream_starts_at_native_beginning_then_forwards_reconnect_cursor(setup):
    svc, native, record = service(setup)
    svc.start(identity(record), record.run_id, "client-key", "jwt")
    calls = []

    def join(*args, **kwargs):
        calls.append(kwargs)
        return iter([SimpleNamespace(event="updates", id="123-1", data={"value": "synthetic"})])

    native.runs.join_stream = join
    first = b"".join(svc.stream(identity(record), record.run_id, "jwt"))
    assert first.startswith(b"id: 123-1\nevent: updates\n")
    assert calls[0] == {"last_event_id": "0-0", "cancel_on_disconnect": False}
    list(svc.stream(identity(record), record.run_id, "jwt", "123-1"))
    assert calls[1]["last_event_id"] == "123-1"
    with pytest.raises(ValueError):
        svc.stream(identity(record), record.run_id, "jwt", "bad\r\nheader")


def test_resume_command_cannot_target_another_interrupt_or_update_state(setup):
    svc, native, record = service(setup)
    svc.start(identity(record), record.run_id, "client-key", "jwt")
    native.state["tasks"] = [{"interrupts": [{"id": "expected-interrupt", "value": {}}]}]
    svc.source.resume = lambda *args: (record, {"resume": {"other-interrupt": {"decisions": []}}})
    with pytest.raises(PermissionDenied):
        svc.resume(identity(record), record.run_id, str(uuid4()), "jwt")
    assert len(native.created) == 1
