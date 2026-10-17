from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from src.infrastructure.composition import build_aggregate_saga_worker
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateDispatchAuthorizationDenied,
    AggregateRetryableDispatchError,
    AggregateSagaToolRegistry,
    AggregateSagaToolSpec,
    AggregateSagaWorker,
)
from src.infrastructure.outbox.aggregate_saga import ClaimedApprovedActionStep
from src.infrastructure.outbox.worker import OutboxService


def _claim(**overrides: object) -> ClaimedApprovedActionStep:
    now = datetime.now(UTC)
    values: dict[str, object] = {
        "tenant_id": "11111111-1111-1111-1111-111111111111",
        "approval_request_id": "22222222-2222-2222-2222-222222222222",
        "aggregate_outbox_id": "33333333-3333-3333-3333-333333333333",
        "step_id": "44444444-4444-4444-4444-444444444444",
        "step_index": 0,
        "step_kind": "notify",
        "tool_name": "reviewed_notify",
        "tool_schema_hash": "sha256:reviewed-notify-v1",
        "risk_tier": "R3",
        "target_ref": "subject:one",
        "payload_ref": "payload:one",
        "payload_hash": "a" * 64,
        "idempotency_key": "aggregate:one",
        "compensation_ref": None,
        "execute_before": now + timedelta(hours=1),
        "attempt_count": 1,
        "lease_owner": "worker",
        "lease_expires_at": now + timedelta(minutes=5),
    }
    values.update(overrides)
    return ClaimedApprovedActionStep(**values)  # type: ignore[arg-type]


class _Service:
    def __init__(self, claims: list[ClaimedApprovedActionStep]) -> None:
        self.claims = claims
        self.events: list[tuple[object, ...]] = []
        self.confirmed = True

    def claim_next(self, _scope: object, **kwargs: object) -> object:
        self.events.append(("claim", kwargs["worker_id"]))
        return self.claims.pop(0) if self.claims else None

    def confirm_dispatch(
        self,
        claim: ClaimedApprovedActionStep,
        _scope: object,
        *,
        authorization_guard: object,
    ) -> bool:
        self.events.append(("confirm", claim.step_id))
        if not self.confirmed:
            return False
        row = {
            "tool_name": claim.tool_name,
            "tool_schema_hash": claim.tool_schema_hash,
            "risk_tier": claim.risk_tier,
        }
        transactional = getattr(authorization_guard, "authorize_in_transaction", None)
        if callable(transactional):
            transactional(object(), row)
        else:
            authorization_guard(row)  # type: ignore[operator]
        return True

    def reject_unstarted(
        self,
        claim: ClaimedApprovedActionStep,
        _scope: object,
        *,
        retryable: bool,
    ) -> None:
        self.events.append(("reject", claim.step_id, retryable))

    def finish_step(self, claim: object, _scope: object, **kwargs: object) -> None:
        self.events.append(("finish", claim.step_id, kwargs))


class _Authorizer:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    def authorize(self, *_args: object, **_kwargs: object) -> None:
        self.calls += 1
        if self.error is not None:
            raise self.error


def _spec(handler: object) -> AggregateSagaToolSpec:
    return AggregateSagaToolSpec(
        tool_name="reviewed_notify",
        tool_schema_hash="sha256:reviewed-notify-v1",
        risk_tier="R3",
        handler=handler,  # type: ignore[arg-type]
    )


def test_registry_requires_exact_tool_schema_and_risk_binding() -> None:
    called: list[str] = []
    spec = _spec(lambda claim, _scope: called.append(claim.step_id) or "receipt:one")
    registry = AggregateSagaToolRegistry((spec,))

    assert registry.resolve(_claim()) is spec
    assert registry.resolve(_claim(tool_schema_hash="sha256:other")) is None
    assert AggregateSagaToolRegistry().registered_keys == ()
    with pytest.raises(ValueError, match="duplicate"):
        AggregateSagaToolRegistry((spec, spec))
    assert called == []


def test_missing_handler_is_permanent_before_authorization_or_effect() -> None:
    service = _Service([_claim()])
    authorizer = _Authorizer()
    worker = AggregateSagaWorker(service, AggregateSagaToolRegistry(), authorizer)  # type: ignore[arg-type]

    assert worker.dispatch(SimpleNamespace(tenant_id=_claim().tenant_id), worker_id="w") == 0
    assert authorizer.calls == 0
    assert ("reject", _claim().step_id, False) in service.events
    assert all(event[0] != "confirm" for event in service.events)


def test_authorization_precedes_handler_and_receipt_completes_step() -> None:
    claim = _claim()
    service = _Service([claim])
    authorizer = _Authorizer()
    ordering: list[str] = []

    class _OrderedAuthorizer(_Authorizer):
        def authorize(self, *_args: object, **_kwargs: object) -> None:
            ordering.append("authorize")
            super().authorize()

    ordered = _OrderedAuthorizer()
    worker = AggregateSagaWorker(
        service,  # type: ignore[arg-type]
        AggregateSagaToolRegistry(
            (_spec(lambda _claim, _scope: ordering.append("handler") or "receipt:one"),)
        ),
        ordered,
    )

    assert worker.dispatch(SimpleNamespace(tenant_id=claim.tenant_id), worker_id="w") == 1
    assert ordering == ["authorize", "handler"]
    finish = next(event for event in service.events if event[0] == "finish")
    assert finish[2] == {"outcome": "completed", "receipt_ref": "receipt:one"}
    assert authorizer.calls == 0


def test_postgres_authorizer_cursor_hook_is_used_inside_dispatch_start_transaction() -> None:
    claim = _claim()
    service = _Service([claim])
    calls: list[str] = []

    class _CursorAuthorizer:
        def authorize(self, *_args: object, **_kwargs: object) -> None:
            pytest.fail("separate authorization transaction was used")

        def authorize_from_cursor(self, cur: object, *_args: object, **_kwargs: object) -> None:
            assert cur is not None
            calls.append("same-transaction")

    worker = AggregateSagaWorker(
        service,  # type: ignore[arg-type]
        AggregateSagaToolRegistry((_spec(lambda *_args: "receipt"),)),
        _CursorAuthorizer(),
    )

    assert worker.dispatch(SimpleNamespace(tenant_id=claim.tenant_id), worker_id="w") == 1
    assert calls == ["same-transaction"]


def test_current_authorization_denial_is_permanent_and_handler_never_runs() -> None:
    claim = _claim()
    service = _Service([claim])
    effects: list[str] = []
    worker = AggregateSagaWorker(
        service,  # type: ignore[arg-type]
        AggregateSagaToolRegistry(
            (_spec(lambda _claim, _scope: effects.append("effect") or "receipt"),)
        ),
        _Authorizer(AggregateDispatchAuthorizationDenied("revoked")),
    )

    assert worker.dispatch(SimpleNamespace(tenant_id=claim.tenant_id), worker_id="w") == 0
    assert effects == []
    assert ("reject", claim.step_id, False) in service.events


def test_transient_authorization_store_failure_releases_unstarted_generation() -> None:
    claim = _claim()
    service = _Service([claim])
    worker = AggregateSagaWorker(
        service,  # type: ignore[arg-type]
        AggregateSagaToolRegistry((_spec(lambda *_args: "receipt"),)),
        _Authorizer(RuntimeError("database unavailable")),
    )

    assert worker.dispatch(SimpleNamespace(tenant_id=claim.tenant_id), worker_id="w") == 0
    assert ("reject", claim.step_id, True) in service.events


@pytest.mark.parametrize("mode", ["exception", "empty_receipt"])
def test_ambiguous_handler_outcome_never_auto_retries(mode: str) -> None:
    claim = _claim()
    service = _Service([claim])

    def handler(*_args: object) -> str:
        if mode == "exception":
            raise RuntimeError("provider response lost")
        return ""

    worker = AggregateSagaWorker(
        service,  # type: ignore[arg-type]
        AggregateSagaToolRegistry((_spec(handler),)),
        _Authorizer(),
    )

    assert worker.dispatch(SimpleNamespace(tenant_id=claim.tenant_id), worker_id="w") == 0
    finish = next(event for event in service.events if event[0] == "finish")
    assert finish[2] == {"outcome": "outcome_unknown", "receipt_ref": None}


def test_explicit_no_effect_retryable_error_is_the_only_handler_retry_path() -> None:
    claim = _claim()
    service = _Service([claim])

    def handler(*_args: object) -> str:
        raise AggregateRetryableDispatchError("connection failed before send")

    worker = AggregateSagaWorker(
        service,  # type: ignore[arg-type]
        AggregateSagaToolRegistry((_spec(handler),)),
        _Authorizer(),
    )

    assert worker.dispatch(SimpleNamespace(tenant_id=claim.tenant_id), worker_id="w") == 0
    finish = next(event for event in service.events if event[0] == "finish")
    assert finish[2] == {
        "outcome": "failed",
        "receipt_ref": None,
        "retryable": True,
    }


def test_cancel_or_expiry_wins_confirmation_without_handler_call() -> None:
    claim = _claim()
    service = _Service([claim])
    service.confirmed = False
    effects: list[str] = []
    worker = AggregateSagaWorker(
        service,  # type: ignore[arg-type]
        AggregateSagaToolRegistry((_spec(lambda *_args: effects.append("effect") or "receipt"),)),
        _Authorizer(),
    )

    assert worker.dispatch(SimpleNamespace(tenant_id=claim.tenant_id), worker_id="w") == 0
    assert effects == []
    assert all(event[0] not in {"finish", "reject"} for event in service.events)


def test_generic_outbox_dispatch_invokes_bound_aggregate_worker(monkeypatch) -> None:
    calls: list[tuple[str, int]] = []

    class _Aggregate:
        def dispatch(self, _scope: object, *, worker_id: str, lease_seconds: int) -> int:
            calls.append((worker_id, lease_seconds))
            return 2

    service = OutboxService(lambda: None, aggregate_worker=_Aggregate())
    monkeypatch.setattr(service, "_claim_dispatch_jobs", lambda *_args, **_kwargs: [])

    assert service.dispatch(object(), lambda _ref: "unused", worker_id="outer") == 2
    assert calls == [("outer:aggregate", 300)]


def test_composition_default_registry_enables_only_local_schedule_effects() -> None:
    worker = build_aggregate_saga_worker(lambda: None)

    assert worker._registry.registered_keys == (
        # PLAN_70 7.4: the native staff contact only writes local APP content and receipts.
        (
            "manager_staff_contact",
            "schema:manager-staff-contact:v1",
            "R3",
        ),
        (
            "schedule_shift_version_commit",
            "schema:schedule-shift-version-commit:v1",
            "R3",
        ),
        (
            "schedule_shift_version_commit",
            "schema:schedule-shift-version-commit:v2",
            "R3",
        ),
        (
            "schedule_staff_notify",
            "schema:schedule-staff-notification:v1",
            "R3",
        ),
    )
