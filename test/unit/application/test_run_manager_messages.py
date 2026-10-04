"""PLAN68 K04: one bounded discovery pass drives each due receipt with current access."""

from types import SimpleNamespace

import pytest
from src.application.use_cases.process_manager_message import MessageWorkerStep
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.run_manager_messages import RunManagerMessages
from src.domain.entities.manager_conversation import DueManagerMessage
from src.domain.errors import InvalidValue, PermissionDenied

from test.unit.domain.test_manager_conversation_contracts import NOW, OWNER, TENANT, access

FIRST = "00000000-0000-4000-8000-000000000031"
SECOND = "00000000-0000-4000-8000-000000000032"


class Processing:
    def __init__(self, *messages, retires=True):
        self.messages, self.retired, self.limits = messages, [], []
        self.retires = retires

    def due_messages(self, *, tenant_id, limit):
        assert tenant_id == TENANT
        self.limits.append(limit)
        return tuple(
            DueManagerMessage(TENANT, message_id, OWNER, "owner") for message_id in self.messages
        )

    def retire_unprocessable(self, *, tenant_id, message_id, now):
        self.retired.append(message_id)
        return SimpleNamespace(error_code="access_revoked") if self.retires else None


class Access:
    def __init__(self, denied=()):
        self.denied, self.identities = denied, []

    def resolve(self, identity):
        self.identities.append(identity)
        if identity.actor_id in self.denied:
            raise PermissionDenied("membership revoked")
        return access()


class Worker:
    def __init__(self, outcomes):
        self.outcomes, self.calls = outcomes, []

    def execute(self, message_id, granted, **kwargs):
        self.calls.append((message_id, granted, kwargs))
        outcome = self.outcomes[message_id]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def runner(processing, worker, resolver=None):
    return RunManagerMessages(
        processing,
        resolver or Access(),
        worker,
        owner="tick-worker-a",
        salt_version="synthetic-v1",
        limit=5,
        now=lambda: NOW,
    )


def test_each_due_message_runs_with_the_owner_current_access_and_stable_owner():
    worker = Worker(
        {
            FIRST: MessageWorkerStep("interpretation_requested", run_id="run-1"),
            SECOND: MessageWorkerStep("completed", result_message_id="answer"),
        }
    )
    resolver = Access()
    report = runner(Processing(FIRST, SECOND), worker, resolver).run(TENANT)
    assert report.outcomes == ((FIRST, "interpretation_requested"), (SECOND, "completed"))
    assert report.errors == ()
    assert resolver.identities == [ProductIdentity(TENANT, OWNER, "owner")] * 2
    assert [call[2] for call in worker.calls] == [
        {"owner": "tick-worker-a", "salt_version": "synthetic-v1", "now": NOW}
    ] * 2


def test_revoked_owner_is_retired_instead_of_processed():
    processing = Processing(FIRST)
    worker = Worker({})
    report = runner(processing, worker, Access(denied={OWNER})).run(TENANT)
    assert report.outcomes == ((FIRST, "retired"),)
    assert processing.retired == [FIRST] and worker.calls == []


def test_scope_narrowed_after_resolve_is_retired_instead_of_blocking_the_queue():
    # store_manager scope can shrink between access resolution and the RLS read.
    processing = Processing(FIRST, SECOND)
    worker = Worker(
        {FIRST: PermissionDenied("scope narrowed"), SECOND: MessageWorkerStep("waiting")}
    )
    report = runner(processing, worker).run(TENANT)
    assert report.outcomes == ((FIRST, "retired"), (SECOND, "waiting"))
    assert processing.retired == [FIRST]


def test_denial_without_a_db_retirement_condition_stays_a_visible_error():
    processing = Processing(FIRST, retires=False)
    worker = Worker({FIRST: PermissionDenied("rebound receipt")})
    report = runner(processing, worker).run(TENANT)
    assert report.outcomes == ()
    assert report.errors == ((FIRST, "PermissionDenied"),)


def test_one_failing_message_does_not_stop_the_rest_and_exposes_no_exception_text():
    worker = Worker(
        {
            FIRST: RuntimeError("provider said something private"),
            SECOND: MessageWorkerStep("waiting"),
        }
    )
    report = runner(Processing(FIRST, SECOND), worker).run(TENANT)
    assert report.outcomes == ((SECOND, "waiting"),)
    assert report.errors == ((FIRST, "RuntimeError"),)


@pytest.mark.parametrize("limit", [0, 101, True])
def test_pass_size_is_bounded(limit):
    with pytest.raises(InvalidValue):
        RunManagerMessages(
            Processing(),
            Access(),
            Worker({}),
            owner="tick-worker-a",
            salt_version="synthetic-v1",
            limit=limit,
        )


@pytest.mark.parametrize("owner", ["", " ", "x" * 201])
def test_worker_owner_must_be_explicit_and_bounded(owner):
    with pytest.raises(InvalidValue):
        RunManagerMessages(
            Processing(), Access(), Worker({}), owner=owner, salt_version="v1", limit=5
        )
