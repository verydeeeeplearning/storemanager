"""P3: 권한 표 재사용·위조·응답 불명·중지의 반례."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.authority import (
    ExecutionAuthority,
    FrozenExecution,
    payload_digest,
)
from src.infrastructure.agent_execution.ledger import SqliteExecutionLedger

from test.support.plan76_graphs import SCOPE

NOW = datetime(2026, 11, 3, 10, tzinfo=UTC)
pytestmark = pytest.mark.security


@pytest.fixture
def setup(tmp_path):
    source = FrozenExecution(
        run_id=str(uuid4()),
        tenant_id=SCOPE.tenant_id,
        store_id=SCOPE.store_id,
        actor_id=SCOPE.actor_id,
        graph="manager",
        run_version=1,
        source_ref="synthetic:input",
        input_expires_at=NOW + timedelta(minutes=10),
        input_sha256=payload_digest({"messages": [{"role": "user", "content": "synthetic"}]}),
    )
    state = {"source": source, "now": NOW, "revoked": False}

    def current(record):
        if state["revoked"]:
            raise PermissionDenied("membership revoked")
        return state["source"]

    ledger = SqliteExecutionLedger(tmp_path / "receipts.db", evaluation_only=True)
    authority = ExecutionAuthority(
        key=b"synthetic-p3-key-32-bytes-only!!",
        ledger=ledger,
        current=current,
        clock=lambda: state["now"],
    )
    ledger.admit(source, "client-key")
    return authority, ledger, source, state


def test_grant_can_be_consumed_once_across_repository_instances(setup):
    authority, ledger, source, _ = setup
    op = authority.issue(source, "start", {"input": {"messages": []}})
    authority.consume(
        op.token,
        action="start",
        thread_id=source.thread_id,
        graph="manager",
        payload_hash=op.payload_hash,
        native_run_id=str(uuid4()),
    )
    with pytest.raises(PermissionDenied):
        authority.consume(
            op.token,
            action="start",
            thread_id=source.thread_id,
            graph="manager",
            payload_hash=op.payload_hash,
            native_run_id=str(uuid4()),
        )
    other = SqliteExecutionLedger(ledger.path, evaluation_only=True)
    assert other.operation(op.operation_id).native_run_id is not None


@pytest.mark.parametrize(
    "field,value", [("graph", "patrol"), ("thread_id", str(uuid4())), ("payload_hash", "b" * 64)]
)
def test_grant_is_bound_to_exact_operation_and_payload(setup, field, value):
    authority, _, source, _ = setup
    op = authority.issue(source, "start", {"input": {"messages": []}})
    args = dict(
        action="start",
        thread_id=source.thread_id,
        graph="manager",
        payload_hash=op.payload_hash,
        native_run_id=str(uuid4()),
    )
    args[field] = value
    with pytest.raises(PermissionDenied):
        authority.consume(op.token, **args)


@pytest.mark.parametrize("change", ["expiry", "version", "revocation", "stop"])
def test_current_source_wins_over_a_previously_valid_grant(setup, change):
    authority, ledger, source, state = setup
    op = authority.issue(source, "start", {"input": {"messages": []}})
    if change == "expiry":
        state["now"] += timedelta(minutes=5)
    elif change == "version":
        state["source"] = replace(source, run_version=2)
    elif change == "revocation":
        state["revoked"] = True
    else:
        ledger.stop(source.run_id)
    with pytest.raises(PermissionDenied):
        authority.consume(
            op.token,
            action="start",
            thread_id=source.thread_id,
            graph="manager",
            payload_hash=op.payload_hash,
            native_run_id=str(uuid4()),
        )


def test_uncertain_send_is_not_retried_as_a_second_run(setup):
    authority, ledger, source, _ = setup
    first = authority.issue(source, "start", {"input": {"messages": []}})
    assert ledger.begin_send(first.operation_id)
    assert not ledger.begin_send(first.operation_id)
    assert (
        authority.issue(source, "start", {"input": {"messages": []}}).operation_id
        == first.operation_id
    )


def test_sqlite_is_explicitly_evaluation_only(tmp_path):
    with pytest.raises(ValueError):
        SqliteExecutionLedger(tmp_path / "not-production.db", evaluation_only=False)
