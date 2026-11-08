from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.dispatch import (
    AgentDispatchWorker,
    AgentWork,
    ResultPending,
)

from test.unit.agents.test_execution_authority import setup as setup
from test.unit.agents.test_execution_service import service


@pytest.fixture
def dispatch(setup):
    svc, native, record = service(setup)
    original = native.runs.create

    def create(*args, **kwargs):
        result = original(*args, **kwargs)
        svc.ledger.consume(svc._latest(record.run_id).operation_id, result["run_id"])
        return result

    native.runs.create = create
    work = AgentWork(ProductIdentity(record.tenant_id, record.actor_id, "owner"), record.run_id)
    receipts, effects = {}, []

    class Owner:
        def receipt(self, current, key):
            return receipts.get(key)

        def apply(self, current, result, key):
            if key not in receipts:
                effects.append(result["native_status"])
                receipts[key] = "synthetic-result:" + key
            return receipts[key]

    queue = SimpleNamespace(
        tenant_id=record.tenant_id, pending=lambda limit: [work], observed=lambda item: None
    )
    worker = AgentDispatchWorker(
        queues=lambda: [queue], services=lambda who: svc, owners=lambda who: Owner(), limit=10
    )
    return SimpleNamespace(
        worker=worker,
        svc=svc,
        native=native,
        record=record,
        effects=effects,
        receipts=receipts,
        queue=queue,
        work=work,
    )


def test_passes_and_process_restart_reuse_native_and_business_receipts(dispatch):
    assert dispatch.worker.run_once()["outcomes"][0]["state"] == "applied"
    restarted = replace(dispatch.worker)
    assert restarted.run_once()["outcomes"][0]["state"] == "applied"
    assert len(dispatch.native.created) == 1
    assert dispatch.effects == ["success"]


def test_native_success_with_pending_nodes_is_not_settled(dispatch):
    dispatch.native.state["next"] = ["tools"]
    assert dispatch.worker.run_once()["outcomes"][0]["state"] == "pending"
    assert not dispatch.effects


def test_pending_child_reconciles_the_same_native_result_without_restarting(dispatch):
    ready = False
    attempts = []

    class Owner:
        def receipt(self, current, key):
            return None

        def apply(self, current, result, key):
            attempts.append(key)
            if not ready:
                raise ResultPending("child projection pending")
            return "child-result:" + key

    worker = replace(dispatch.worker, owners=lambda _: Owner())
    first = worker.run_once()
    assert first["outcomes"][0]["state"] == "pending" and not first["errors"]
    ready = True
    assert worker.run_once()["outcomes"][0]["state"] == "applied"
    assert attempts[0] == attempts[1]
    assert len(dispatch.native.created) == 1


def test_one_rejected_source_does_not_prevent_independent_work_in_the_same_tenant(dispatch):
    rejected = replace(dispatch.work, run_id=str(uuid4()))
    owner = dispatch.worker.owners(dispatch.work.identity)

    def binding(item):
        if item == rejected:
            raise PermissionDenied("source revoked")
        return dispatch.svc, owner

    dispatch.queue.pending = lambda limit: [rejected, dispatch.work]
    worker = replace(dispatch.worker, for_work=binding)
    result = worker.run_once()
    assert result["errors"] == [{"run_id": rejected.run_id, "reason": "PermissionDenied"}]
    assert result["outcomes"][0]["state"] == "applied"
    assert len(dispatch.native.created) == 1


def test_native_failure_is_projected_as_failure_and_not_as_completed(dispatch):
    dispatch.native.runs.get = lambda *args: {"status": "error"}
    dispatch.native.state["next"] = ["tools"]
    assert dispatch.worker.run_once()["outcomes"][0]["state"] == "applied"
    assert dispatch.effects == ["error"]


@pytest.mark.parametrize("native_status", ["success", "interrupted"])
def test_only_real_native_interrupts_are_approval_waits(dispatch, native_status):
    dispatch.native.runs.get = lambda *args: {"status": native_status}
    dispatch.native.state.update(next=["tools"], tasks=[{"interrupts": [{"id": "synthetic"}]}])
    assert dispatch.worker.run_once()["outcomes"][0]["state"] == "waiting_approval"
    assert not dispatch.effects


def test_lost_ack_is_reconciled_without_another_native_creation(dispatch):
    original = dispatch.native.runs.create

    def lost(*args, **kwargs):
        original(*args, **kwargs)
        raise TimeoutError("synthetic lost acknowledgement")

    dispatch.native.runs.create = lost
    # Native consume linked the accepted run before its acknowledgement was lost.
    assert dispatch.worker.run_once()["outcomes"][0]["state"] == "applied"
    dispatch.worker.run_once()
    assert len(dispatch.native.created) == 1 and dispatch.effects == ["success"]


def test_unconfirmed_creation_never_gets_reissued(dispatch):
    dispatch.native.runs.create = lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError())
    dispatch.native.runs.list = lambda *args: []
    for _ in range(2):
        assert dispatch.worker.run_once()["outcomes"][0]["state"] == "unconfirmed"
    assert not dispatch.effects


def test_authority_revocation_blocks_projection(dispatch, setup):
    setup[3]["revoked"] = True
    assert dispatch.worker.run_once()["errors"]
    assert not dispatch.native.created and not dispatch.effects


def test_candidate_tenant_cannot_escape_its_queue_scope(dispatch):
    dispatch.queue.tenant_id = str(uuid4())
    assert dispatch.worker.run_once()["errors"]
    assert not dispatch.native.created


def test_result_receipt_cannot_leak_a_body_into_worker_logs(dispatch):
    dispatch.worker = replace(
        dispatch.worker,
        owners=lambda who: SimpleNamespace(
            receipt=lambda rec, key: "private answer body", apply=lambda *args: "unexpected"
        ),
    )
    result = dispatch.worker.run_once()
    assert result["errors"][0]["reason"] == "InvalidValue"
    assert "private answer" not in str(result)


def test_stopped_native_success_with_pending_interrupt_is_settled_as_cancellation(dispatch, setup):
    dispatch.native.state.update(next=["tools"], tasks=[{"interrupts": [{"id": "synthetic"}]}])
    assert dispatch.worker.run_once()["outcomes"][0]["state"] == "waiting_approval"
    setup[3]["source"] = replace(dispatch.record, stopped=True)
    stopped = []

    def finish(record, result, key):
        stopped.append(result["stopped"])
        return "cancelled:" + key

    dispatch.worker = replace(
        dispatch.worker,
        owners=lambda who: SimpleNamespace(receipt=lambda rec, key: None, apply=finish),
    )
    assert dispatch.worker.run_once()["outcomes"][0]["state"] == "applied"
    assert stopped == [True]
    assert len(dispatch.native.created) == 1


def test_stop_before_any_native_start_can_settle_without_creating_a_run(dispatch, setup):
    setup[3]["source"] = replace(dispatch.record, stopped=True)
    cancelled = []

    def finish(record, result, key):
        cancelled.append(result)
        return "cancelled:" + key

    dispatch.worker = replace(
        dispatch.worker,
        owners=lambda who: SimpleNamespace(receipt=lambda rec, key: None, apply=finish),
    )
    assert dispatch.worker.run_once()["outcomes"][0]["state"] == "applied"
    assert not dispatch.native.created
    assert cancelled[0]["native_status"] == "not_started" and cancelled[0]["stopped"]
