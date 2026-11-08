"""The Studio worker has a bounded, stoppable workload and truthful health."""

from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.runtime.store_workflow_worker import (
    ScopedWorkflowWorker,
    WorkflowWorkerScope,
)


def test_scope_requires_stores_and_preserves_explicit_empty_workflows():
    tenant, store = str(uuid4()), str(uuid4())
    assert WorkflowWorkerScope(tenant, (store,), ()).workflow_ids == ()
    with pytest.raises(ValueError):
        WorkflowWorkerScope(tenant, ())


def test_poll_schedules_then_admits_then_drives_and_records_actual_success():
    calls = []
    scope = WorkflowWorkerScope(str(uuid4()), (str(uuid4()),))
    worker = ScopedWorkflowWorker(
        scope=scope,
        schedules=SimpleNamespace(run_once=lambda **kwargs: calls.append("schedule") or {}),
        messages=lambda: calls.append("message") or SimpleNamespace(errors=()),
        drive=lambda: calls.append("drive") or {"errors": []},
        record=lambda **kwargs: calls.append(("health", kwargs)),
    )
    assert worker.poll()["errors"] == []
    assert calls[:4] == [
        ("health", {"running": True, "success": False, "error": None}),
        "schedule",
        "message",
        "drive",
    ]
    assert calls[-1] == ("health", {"running": True, "success": True, "error": None})


def test_stop_between_schedule_and_intake_prevents_new_claims():
    stop = Event()
    calls = []
    worker = ScopedWorkflowWorker(
        scope=WorkflowWorkerScope(str(uuid4()), (str(uuid4()),)),
        schedules=SimpleNamespace(run_once=lambda **kwargs: stop.set() or {}),
        messages=lambda: calls.append("message"),
        drive=lambda: calls.append("drive"),
        record=lambda **kwargs: None,
        stop=stop,
    )
    worker.poll()
    assert calls == []


def test_poll_sanitizes_failure_and_never_reports_success():
    records = []

    def failed():
        raise RuntimeError("private provider payload")

    worker = ScopedWorkflowWorker(
        scope=WorkflowWorkerScope(str(uuid4()), (str(uuid4()),)),
        schedules=SimpleNamespace(run_once=lambda **kwargs: {}),
        messages=failed,
        drive=lambda: {},
        record=lambda **kwargs: records.append(kwargs),
    )
    assert worker.poll()["errors"] == ["RuntimeError"]
    assert records[-1]["error"] == "RuntimeError"
    assert records[-1]["success"] is False


def test_empty_queue_allowlist_never_opens_a_connection():
    def refuse():
        pytest.fail("empty allowlist cannot touch the queue")

    assert PostgresRunQueue(refuse).claim_due("worker", object(), include_run_ids=()) == ()


def test_scoped_queue_passes_filter_before_claim_and_stops_before_discovery(monkeypatch):
    from src.infrastructure.composition.store_workflow_worker import WorkflowRunQueue

    calls = []
    stop = Event()
    processing = SimpleNamespace(run_ids=lambda: calls.append("discover") or ("run",))
    monkeypatch.setattr(
        PostgresRunQueue, "claim_due", lambda self, *args, **kwargs: calls.append(kwargs) or ()
    )
    queue = WorkflowRunQueue(lambda: None, processing=processing, stop=stop, lease_seconds=120)
    queue.claim_due("worker", object(), limit=1)
    assert calls == ["discover", {"include_run_ids": ("run",), "limit": 1}]
    stop.set()
    assert queue.claim_due("worker", object()) == ()
    assert len(calls) == 2
