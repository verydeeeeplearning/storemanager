"""Draft K09 deny-only RED: actual authorizer and worker, no SQL echo oracle.

The cursor supplies stored, otherwise-valid authority and server marker metadata.
It does not inspect the proposed marker expression or emulate ID JOINs. The actual
Postgres companion owns stored marker projection and exact ID relationship proof.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateDispatchAuthorizationDenied,
    AggregateSagaToolRegistry,
    AggregateSagaToolSpec,
    AggregateSagaWorker,
    PostgresAggregateDispatchAuthorizer,
    _BoundAuthorizationGuard,
)
from src.infrastructure.outbox.aggregate_saga import ClaimedApprovedActionStep
from src.infrastructure.runtime.schedule_approval import (
    SCHEDULE_NOTIFY_SCHEMA,
    SCHEDULE_NOTIFY_TOOL,
)
from test.unit.domain.test_manager_contact_preview import prepare, uid

_MISSING = object()
CONTACT_MARKERS = [
    pytest.param(
        {
            key: value
            for key, value in prepare().stager_fields().items()
            if key in {"manager_contact_preview", "manager_contact_semantic_hash", "preview_ref"}
        },
        id="canonical-typed",
    ),
    pytest.param({"manager_contact_preview": {}}, id="partial-empty-object"),
    pytest.param({"manager_contact_preview": False}, id="partial-false-payload"),
    pytest.param({"manager_contact_preview": ""}, id="partial-empty-payload"),
    pytest.param({"manager_contact_semantic_hash": ""}, id="partial-empty-hash"),
    pytest.param({"manager_contact_semantic_hash": False}, id="partial-false-hash"),
    pytest.param({"manager_contact_semantic_hash": "f" * 64}, id="hash-only"),
    pytest.param({"preview_ref": "manager-contact:"}, id="bare-reserved-prefix"),
    pytest.param({"preview_ref": "manager-contact:v999:unknown"}, id="unknown-version-prefix"),
]


class AuthorityDatabase:
    """Stateful authority view; requested SQL text is not the expected answer."""

    def __init__(self, *, marker=None, metadata=False):
        self.row = {
            "tenant_id": uid(1),
            "store_id": uid(2),
            "requester_actor_id": uid(12),
            "required_role": "store_mgr",
            "action_risk_tier": "R3",
            "decided_by": uid(50),
            "snapshot_schema_version": ACTIVE_SNAPSHOT_SCHEMA_VERSION,
            "runtime_identity": {
                "actor_id": uid(12),
                "actor_role": "store_manager",
                "auth_type": "on_behalf_of",
                "caller_actor_id": uid(12),
            },
            "policy_snapshot": {"allowed_tools": {"schedule_confirm": "R3"}, "revocation_epoch": 0},
            "capability": "peo01",
            "allowed_tools": ["schedule_confirm"],
            "effect_kill_switch": False,
            "manager_contact_preview": None,
            "manager_contact_semantic_hash": None,
            "preview_ref": "legacy:review",
        }
        self.row.update(marker or {})
        if metadata is not _MISSING:
            self.row["manager_contact_marked"] = metadata
        self.members = {uid(12): "store_manager", uid(50): "owner"}
        self.revocation = None
        self.result = None
        self.reads = []
        self.cursor = self
        self.connect_calls = 0

    def forbidden_connect(self):
        self.connect_calls += 1
        pytest.fail("worker authorization opened a separate transaction")

    def execute(self, query, params=()):
        # Classify existing source owners, not the future predicate/JOIN syntax.
        if "approval_requests" in query and "tenant_policies" in query:
            self.reads.append("authority")
            self.result = copy.deepcopy(self.row)
        elif "pg_advisory_xact_lock" in query:
            self.reads.append("revocation-lock")
            self.result = None
        elif "delegation_policy_revocations" in query:
            self.reads.append("revocation")
            self.result = copy.deepcopy(self.revocation)
        elif "tenant_memberships" in query:
            self.reads.append("membership")
            tenant_id, actor_id, roles, store_id = params
            role = self.members.get(actor_id)
            self.result = (
                {"present": 1}
                if tenant_id == uid(1) and role in roles and store_id == uid(2)
                else None
            )
        else:
            raise AssertionError(f"unexpected authority owner: {query}")
        return self

    def fetchone(self):
        return self.result


def claim():
    now = datetime.now(UTC)
    return ClaimedApprovedActionStep(
        tenant_id=uid(1),
        approval_request_id=uid(40),
        aggregate_outbox_id=uid(41),
        step_id=uid(42),
        step_index=0,
        step_kind="notify",
        tool_name=SCHEDULE_NOTIFY_TOOL,
        tool_schema_hash=SCHEDULE_NOTIFY_SCHEMA,
        risk_tier="R3",
        target_ref=f"staff:{uid(10)}",
        payload_ref="fixture:historical-notification",
        payload_hash="a" * 64,
        idempotency_key="fixture:one-notification",
        compensation_ref=None,
        execute_before=now + timedelta(hours=1),
        attempt_count=1,
        lease_owner="fixture-worker",
        lease_expires_at=now + timedelta(minutes=5),
    )


class Service:
    """Observe worker decisions; actual SQL atomicity is tested only on Postgres."""

    def __init__(self, database):
        self.database = database
        self.claim = claim()
        self.claimed = False
        self.started_at = None
        self.receipt_ref = None
        self.step_status = "leased"
        self.outbox_status = "leased"
        self.rejections = []
        self.guard_cursors = []

    def claim_next(self, _scope, **_kwargs):
        if self.claimed:
            return None
        self.claimed = True
        return self.claim

    def confirm_dispatch(self, current, _scope, *, authorization_guard):
        self.guard_cursors.append(self.database.cursor)
        authorization_guard.authorize_in_transaction(
            self.database.cursor,
            {
                "tenant_id": current.tenant_id,
                "approval_request_id": current.approval_request_id,
                "aggregate_outbox_id": current.aggregate_outbox_id,
                "step_id": current.step_id,
                "tool_name": current.tool_name,
                "tool_schema_hash": current.tool_schema_hash,
                "risk_tier": current.risk_tier,
            },
        )
        self.started_at = datetime.now(UTC)
        return True

    def reject_unstarted(self, _current, _scope, *, retryable):
        assert self.started_at is None
        self.rejections.append(retryable)
        self.step_status = "failed"
        self.outbox_status = "dead_letter"

    def finish_step(self, _current, _scope, *, outcome, receipt_ref):
        assert self.started_at is not None and outcome == "completed"
        self.step_status = "completed"
        self.outbox_status = "dispatched"
        self.receipt_ref = receipt_ref


def worker(database):
    service = Service(database)
    effects = []

    def handler(current, _scope):
        effects.append(current.step_id)
        return "fixture:receipt"

    spec = AggregateSagaToolSpec(
        SCHEDULE_NOTIFY_TOOL,
        SCHEDULE_NOTIFY_SCHEMA,
        "R3",
        handler,
        policy_tool_name="schedule_confirm",
    )
    authorizer = PostgresAggregateDispatchAuthorizer(database.forbidden_connect)
    current_worker = AggregateSagaWorker(
        service,
        AggregateSagaToolRegistry((spec,)),
        authorizer,
    )
    return current_worker, service, authorizer, spec, effects


@pytest.mark.parametrize("marker", CONTACT_MARKERS)
def test_contact_denial_preserves_direct_start_and_terminal_state_without_effect(marker):
    database = AuthorityDatabase(marker=marker, metadata=True)
    _worker, service, authorizer, spec, effects = worker(database)
    before = (service.started_at, service.step_status, service.outbox_status, service.receipt_ref)
    with pytest.raises(AggregateDispatchAuthorizationDenied):
        service.confirm_dispatch(
            service.claim,
            SimpleNamespace(tenant_id=uid(1)),
            authorization_guard=_BoundAuthorizationGuard(
                authorizer, service.claim, SimpleNamespace(tenant_id=uid(1)), spec
            ),
        )
    assert (
        service.started_at,
        service.step_status,
        service.outbox_status,
        service.receipt_ref,
    ) == before
    assert effects == [] and service.rejections == [] and database.connect_calls == 0


@pytest.mark.parametrize("marker", CONTACT_MARKERS)
def test_actual_authorizer_in_worker_same_cursor_rejects_contact_permanently(marker):
    database = AuthorityDatabase(marker=marker, metadata=True)
    current_worker, service, _authorizer, _spec, effects = worker(database)
    assert (
        current_worker.dispatch(SimpleNamespace(tenant_id=uid(1)), worker_id="fixture-worker") == 0
    )
    assert service.guard_cursors == [database.cursor]
    assert database.connect_calls == 0 and effects == []
    assert service.started_at is None and service.receipt_ref is None
    assert service.rejections == [False]
    assert (service.step_status, service.outbox_status) == ("failed", "dead_letter")
    assert (
        current_worker.dispatch(SimpleNamespace(tenant_id=uid(1)), worker_id="fixture-worker") == 0
    )
    assert service.rejections == [False] and effects == []


@pytest.mark.parametrize("metadata", [None, 0, "false", {}, _MISSING])
def test_invalid_or_missing_server_marker_metadata_cannot_admit_dispatch(metadata):
    database = AuthorityDatabase(metadata=metadata)
    current_worker, service, _authorizer, _spec, effects = worker(database)
    assert (
        current_worker.dispatch(SimpleNamespace(tenant_id=uid(1)), worker_id="fixture-worker") == 0
    )
    assert service.rejections == [False]
    assert effects == [] and service.started_at is None and service.receipt_ref is None


def test_legacy_null_marker_actual_authorizer_preserves_existing_positive_authority():
    database = AuthorityDatabase(metadata=False)
    current_worker, service, _authorizer, _spec, effects = worker(database)
    assert (
        current_worker.dispatch(SimpleNamespace(tenant_id=uid(1)), worker_id="fixture-worker") == 1
    )
    assert effects == [service.claim.step_id] and service.started_at is not None
    assert service.receipt_ref == "fixture:receipt" and service.rejections == []
    assert (service.step_status, service.outbox_status) == ("completed", "dispatched")
    assert database.reads.count("membership") == 2 and database.connect_calls == 0


@pytest.mark.parametrize("guard", ["kill", "tool", "epoch", "approver", "requester"])
def test_legacy_marker_absence_does_not_bypass_existing_current_authority(guard):
    database = AuthorityDatabase(metadata=False)
    if guard == "kill":
        database.row["effect_kill_switch"] = True
    elif guard == "tool":
        database.row["allowed_tools"] = []
    elif guard == "epoch":
        database.revocation = {"revocation_epoch": 1, "forbidden_actions": []}
    elif guard == "approver":
        database.members.pop(uid(50))
    else:
        database.members.pop(uid(12))
    current_worker, service, _authorizer, _spec, effects = worker(database)
    assert (
        current_worker.dispatch(SimpleNamespace(tenant_id=uid(1)), worker_id="fixture-worker") == 0
    )
    assert service.rejections == [False] and effects == []
    assert service.started_at is None and service.receipt_ref is None
