"""PLAN_68 K01: responsibility authority and lifecycle contract."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta
from inspect import Parameter, signature

import pytest
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerResponsibility,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
    ResponsibilityState,
    transition_manager_responsibility,
)
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue
from src.domain.interfaces.ports import manager_responsibilities as manager_ports

TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
ID = "33333333-3333-4333-8333-333333333333"
NOW = datetime(2026, 10, 3, 9, tzinfo=UTC)
SCOPE = ManagerWorkScope(TENANT, STORE)
POLICY = ResponsibilityPolicyBinding("delegation-policy:one", 1, "a" * 64)


def _responsibility(**changes):
    values = dict(
        responsibility_id=ID,
        scope=SCOPE,
        objective_ref="objective:grant-watch",
        success_contract_ref="completion:grant-watch",
        observation_scope_ref="sources:public-grants",
        policy=POLICY,
        recurring=True,
        state=ResponsibilityState.PROPOSED,
        version=1,
        stop_epoch=0,
        starts_at=NOW,
        ends_at=None,
        created_at=NOW,
        updated_at=NOW,
    )
    values.update(changes)
    return ManagerResponsibility(**values)


def _transition(item, target, **changes):
    args = dict(
        responsibility=item,
        scope=SCOPE,
        expected_version=item.version,
        expected_stop_epoch=item.stop_epoch,
        target=target,
        at=item.updated_at + timedelta(minutes=1),
    )
    args.update(changes)
    return transition_manager_responsibility(**args)


def _activate(item=None, **changes):
    return _transition(
        item or _responsibility(),
        ResponsibilityState.ACTIVE,
        policy=POLICY,
        acceptance_ref="acceptance:explicit-1",
        wakeup_ref="wakeup:registered-1",
        **changes,
    )


def test_activation_requires_current_policy_acceptance_and_registered_wakeup():
    proposed = _responsibility()
    for args in (
        {},
        {"policy": POLICY},
        {"policy": POLICY, "acceptance_ref": "acceptance:one"},
    ):
        with pytest.raises(IllegalTransition):
            _transition(proposed, ResponsibilityState.ACTIVE, **args)
    active = _activate(proposed)
    assert active.state is ResponsibilityState.ACTIVE
    assert active.version == 2
    assert active.stop_epoch == 0
    assert proposed.state is ResponsibilityState.PROPOSED
    with pytest.raises(FrozenInstanceError):
        active.version = 5


@pytest.mark.parametrize(
    "scope",
    [ManagerWorkScope(STORE, STORE), ManagerWorkScope(TENANT, ID), ManagerWorkScope(TENANT)],
)
def test_scope_is_exact_and_cannot_be_widened(scope):
    with pytest.raises(CrossTenantAccess):
        _transition(_responsibility(), ResponsibilityState.STOP_REQUESTED, scope=scope)


@pytest.mark.parametrize("field", ["expected_version", "expected_stop_epoch"])
def test_stale_command_cannot_change_responsibility(field):
    with pytest.raises(ManagerContractConflict):
        _transition(_responsibility(), ResponsibilityState.STOP_REQUESTED, **{field: 9})


def test_stop_is_a_barrier_and_confirmation_does_not_claim_unknown_cancellation():
    active = _activate()
    stopping = _transition(active, ResponsibilityState.STOP_REQUESTED)
    assert stopping.stop_epoch == active.stop_epoch + 1
    assert stopping.wakeup_ref is None
    with pytest.raises(IllegalTransition, match="control"):
        _transition(stopping, ResponsibilityState.STOPPED)
    stopped = _transition(
        stopping, ResponsibilityState.STOPPED, control_ref="control:all-children-stopped"
    )
    assert stopped.stop_epoch == stopping.stop_epoch
    assert stopped.state is ResponsibilityState.STOPPED


def test_resume_requires_a_new_acceptance_and_does_not_revive_old_wakeup():
    active = _activate()
    paused = _transition(active, ResponsibilityState.PAUSED, control_ref="control:pause-confirmed")
    assert paused.stop_epoch == 1
    assert paused.wakeup_ref is None
    with pytest.raises(IllegalTransition):
        _transition(paused, ResponsibilityState.ACTIVE)
    with pytest.raises(IllegalTransition, match="acceptance"):
        _activate(paused)
    resumed = _transition(
        paused,
        ResponsibilityState.ACTIVE,
        policy=ResponsibilityPolicyBinding("delegation-policy:two", 2, "b" * 64),
        acceptance_ref="acceptance:explicit-2",
        wakeup_ref="wakeup:registered-2",
    )
    assert resumed.stop_epoch == 2
    assert resumed.policy.version == 2
    assert resumed.wakeup_ref == "wakeup:registered-2"


def test_repeating_cycle_success_does_not_complete_responsibility():
    with pytest.raises(IllegalTransition, match="recurring"):
        _transition(
            _activate(), ResponsibilityState.COMPLETED, completion_ref="completion:one-cycle"
        )


def test_finite_completion_requires_canonical_evidence_and_is_terminal():
    active = _activate(_responsibility(recurring=False))
    with pytest.raises(IllegalTransition, match="completion"):
        _transition(active, ResponsibilityState.COMPLETED)
    completed = _transition(
        active, ResponsibilityState.COMPLETED, completion_ref="completion:verified-outcome"
    )
    assert completed.wakeup_ref is None
    with pytest.raises(IllegalTransition):
        _activate(completed, at=completed.updated_at + timedelta(minutes=1))


@pytest.mark.parametrize(
    "changes",
    [
        {"version": 0},
        {"version": True},
        {"stop_epoch": -1},
        {"starts_at": NOW.replace(tzinfo=None)},
        {"created_at": NOW.replace(tzinfo=None)},
        {"updated_at": NOW - timedelta(seconds=1)},
        {"ends_at": NOW},
        {"objective_ref": " "},
        {"state": "ACTIVE"},
        {"recurring": 1},
        {"responsibility_id": "not-an-id"},
    ],
)
def test_invalid_snapshots_are_rejected(changes):
    with pytest.raises(InvalidValue):
        _responsibility(**changes)


def test_naive_or_backward_transition_time_is_rejected():
    for at in (NOW.replace(tzinfo=None), NOW - timedelta(seconds=1)):
        with pytest.raises(InvalidValue):
            _transition(_responsibility(), ResponsibilityState.STOP_REQUESTED, at=at)


def test_activation_outside_responsibility_window_is_rejected():
    with pytest.raises(IllegalTransition, match="window"):
        _activate(_responsibility(ends_at=NOW + timedelta(seconds=30)))


@pytest.mark.parametrize("digest", ["", "A" * 64, "a" * 63, "not-a-digest"])
def test_policy_binding_requires_a_canonical_digest(digest):
    with pytest.raises(InvalidValue):
        replace(POLICY, content_hash=digest)


def test_scope_rejects_invalid_ids_and_policy_rejects_boolean_version():
    with pytest.raises(InvalidValue):
        ManagerWorkScope("", STORE)
    with pytest.raises(InvalidValue):
        replace(POLICY, version=True)


@pytest.mark.parametrize(
    "port,method",
    [
        (manager_ports.ManagerResponsibilityRepositoryPort, "get"),
        (manager_ports.ManagerResponsibilityRepositoryPort, "create"),
        (manager_ports.ManagerResponsibilityRepositoryPort, "compare_and_set"),
        (manager_ports.ManagerDecisionRepositoryPort, "get"),
        (manager_ports.ManagerDecisionRepositoryPort, "append"),
        (manager_ports.ManagerDecisionRepositoryPort, "selected"),
        (manager_ports.ManagerDecisionRepositoryPort, "select"),
        (manager_ports.ManagerEventRepositoryPort, "append"),
        (manager_ports.ManagerEventRepositoryPort, "find_source"),
    ],
)
def test_repository_calls_require_explicit_actor_separate_from_audit_payload(port, method):
    actor = signature(getattr(port, method)).parameters["actor"]
    assert actor.kind is Parameter.KEYWORD_ONLY
    assert actor.default is Parameter.empty


def test_repository_actor_carries_current_authorization_context_and_exact_tenant():
    actor = manager_ports.ManagerRepositoryActor(
        tenant_id=TENANT,
        principal_id="principal:owner-one",
        principal_kind="human",
        authorization_ref="authorization:verified-session-one",
        authenticated_at=NOW,
        revocation_epoch=1,
    )
    actor.require_scope(SCOPE)
    with pytest.raises(CrossTenantAccess):
        actor.require_scope(ManagerWorkScope(STORE, STORE))
    with pytest.raises(FrozenInstanceError):
        actor.principal_kind = "service"


@pytest.mark.parametrize(
    "changes",
    [
        {"tenant_id": "not-a-tenant"},
        {"principal_id": ""},
        {"principal_kind": "model"},
        {"authorization_ref": ""},
        {"authenticated_at": NOW.replace(tzinfo=None)},
        {"revocation_epoch": True},
        {"revocation_epoch": -1},
    ],
)
def test_repository_actor_rejects_unverifiable_context_shape(changes):
    fields = dict(
        tenant_id=TENANT,
        principal_id="principal:service-one",
        principal_kind="service",
        authorization_ref="authorization:verified-service-one",
        authenticated_at=NOW,
        revocation_epoch=0,
    )
    fields.update(changes)
    with pytest.raises(InvalidValue):
        manager_ports.ManagerRepositoryActor(**fields)
