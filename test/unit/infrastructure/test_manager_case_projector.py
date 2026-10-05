from dataclasses import replace
from datetime import UTC, datetime, timedelta

from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.services.manager_case_projection import (
    FeatureCaseProjection,
    project_feature_case,
)
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    EffectCapability,
    UserAttention,
)
from src.infrastructure.persistence.manager_case_projector import (
    PostgresFeatureCaseProjector,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-2222-2222-222222222222"
NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def _projection(version: int = 1) -> FeatureCaseProjection:
    return FeatureCaseProjection(
        tenant_id=TENANT,
        store_id=STORE,
        feature_id="F09",
        primary_capability_id="inc01",
        source_type="incident",
        source_ref="incident:33333333-3333-4333-8333-333333333333",
        goal_ref="goal:human-control",
        title="사건 확인",
        kind=ManagerCaseKind.EXCEPTION,
        severity=CaseSeverity.URGENT,
        user_attention=UserAttention.IMMEDIATE,
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="role:store-manager",
        observed_at=NOW,
        stale_after=NOW + timedelta(minutes=30),
        source_watermark=f"incident-v{version}",
        confidence=0.5,
        confidence_basis="reported",
        data_source_mode=DataSourceMode.USER_INPUT,
        effect_capability=EffectCapability.INTERNAL_WRITE,
        canonical_refs=("incident:33333333-3333-4333-8333-333333333333",),
        evidence_refs=("report:1",),
    )


class _Repository:
    def __init__(self) -> None:
        self.case = project_feature_case(
            _projection(), actor_type="product_user", actor_ref="staff:1"
        ).case
        self.states: list[CaseLifecycle] = []

    def create(self, _change, _scope, *, store_id):
        assert store_id == STORE
        return self.case

    def compare_and_set(self, change, expected_version, _scope, *, store_id):
        assert self.case.version == expected_version
        assert store_id == STORE
        self.case = change.case
        self.states.append(change.case.lifecycle)
        return self.case


def test_projected_incident_resolve_and_reopen_follow_legal_case_transitions() -> None:
    projector = object.__new__(PostgresFeatureCaseProjector)
    repository = _Repository()
    projector._repository = repository
    scope = GucTenantScope(TENANT)

    resolved = projector.transition(
        _projection(2),
        scope,
        target=CaseLifecycle.RESOLVED,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=10),
        evidence_refs=("evidence:closed",),
        completion_attestation_ref="attestation:closed",
    )
    reopened = projector.transition(
        _projection(3),
        scope,
        target=CaseLifecycle.ASSESSING,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=20),
        evidence_refs=("evidence:recurred",),
        reopen_signal="incident_recurred",
    )

    assert repository.states == [
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.RESOLVED,
        CaseLifecycle.ASSESSING,
    ]
    assert resolved.lifecycle is CaseLifecycle.RESOLVED
    assert reopened.lifecycle is CaseLifecycle.ASSESSING


def test_projected_case_can_cancel_from_detected_without_fake_completion() -> None:
    projector = object.__new__(PostgresFeatureCaseProjector)
    repository = _Repository()
    projector._repository = repository

    cancelled = projector.transition(
        _projection(2),
        GucTenantScope(TENANT),
        target=CaseLifecycle.CANCELLED,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=10),
        evidence_refs=("state:dossier:cancelled",),
    )

    assert repository.states == [CaseLifecycle.CANCELLED]
    assert cancelled.lifecycle is CaseLifecycle.CANCELLED


def test_projected_case_can_complete_after_human_takeover() -> None:
    projector = object.__new__(PostgresFeatureCaseProjector)
    repository = _Repository()
    projector._repository = repository
    scope = GucTenantScope(TENANT)

    projector.transition(
        _projection(2),
        scope,
        target=CaseLifecycle.NEEDS_TAKEOVER,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=10),
        evidence_refs=("evidence:exception",),
    )
    resolved = projector.transition(
        _projection(3),
        scope,
        target=CaseLifecycle.RESOLVED,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=20),
        evidence_refs=("evidence:completed",),
        completion_attestation_ref="attestation:completed",
    )

    assert repository.states == [
        CaseLifecycle.ASSESSING,
        CaseLifecycle.NEEDS_TAKEOVER,
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.RESOLVED,
    ]
    assert resolved.lifecycle is CaseLifecycle.RESOLVED


def test_resolved_projected_case_can_reopen_into_human_takeover() -> None:
    projector = object.__new__(PostgresFeatureCaseProjector)
    repository = _Repository()
    projector._repository = repository
    scope = GucTenantScope(TENANT)

    projector.transition(
        _projection(2),
        scope,
        target=CaseLifecycle.RESOLVED,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=10),
        completion_attestation_ref="attestation:initial-completion",
    )
    takeover = projector.transition(
        _projection(3),
        scope,
        target=CaseLifecycle.NEEDS_TAKEOVER,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=20),
        evidence_refs=("evidence:recurred",),
        reopen_signal="incident_recurred",
    )

    assert repository.states[-2:] == [
        CaseLifecycle.ASSESSING,
        CaseLifecycle.NEEDS_TAKEOVER,
    ]
    assert takeover.lifecycle is CaseLifecycle.NEEDS_TAKEOVER


class _TransactionRepository(_Repository):
    def __init__(self):
        super().__init__()
        self.cur = object()
        self.calls = []
        self.projected_case = self.case

    def create_in_transaction(self, cur, _change, scope, *, store_id):
        assert cur is self.cur and store_id == STORE and scope.tenant_id == TENANT
        self.calls.append("create")
        return self.projected_case

    def lock_in_transaction(self, cur, case_id, scope, *, store_id):
        assert cur is self.cur and store_id == STORE and scope.tenant_id == TENANT
        assert case_id == self.case.case_id
        self.calls.append("lock")
        return self.case

    def compare_and_set_in_transaction(self, cur, change, expected_version, scope, *, store_id):
        assert cur is self.cur
        assert self.calls[1] == "lock"
        self.calls.append("cas")
        return super().compare_and_set(change, expected_version, scope, store_id=store_id)

    def create(self, *_args, **_kwargs):
        raise AssertionError("transaction projector must not open a new create transaction")

    def compare_and_set(self, *_args, **_kwargs):
        raise AssertionError("transaction projector must not open a new CAS transaction")


def test_same_transaction_projector_locks_before_every_legal_step_and_replay_has_no_new_cas():
    projector = object.__new__(PostgresFeatureCaseProjector)
    repository = _TransactionRepository()
    projector._repository = repository
    arguments = dict(
        target=CaseLifecycle.NEEDS_TAKEOVER,
        actor_type="product_user",
        actor_ref="staff:1",
        occurred_at=NOW,
        evidence_refs=("evidence:objection",),
    )
    case = projector.transition_in_transaction(
        repository.cur, _projection(2), GucTenantScope(TENANT), **arguments
    )
    assert repository.calls == ["create", "lock", "cas", "cas"]
    assert repository.states == [CaseLifecycle.ASSESSING, CaseLifecycle.NEEDS_TAKEOVER]
    replay = projector.transition_in_transaction(
        repository.cur, _projection(2), GucTenantScope(TENANT), **arguments
    )
    assert replay == case
    assert repository.calls == ["create", "lock", "cas", "cas", "create", "lock"]


def test_same_transaction_projector_uses_locked_current_case_instead_of_unlocked_create_replay():
    projector = object.__new__(PostgresFeatureCaseProjector)
    repository = _TransactionRepository()
    repository.case = replace(
        repository.case,
        lifecycle=CaseLifecycle.NEEDS_TAKEOVER,
        version=3,
        owner_ref="owner:current",
        updated_at=NOW + timedelta(minutes=2),
    )
    projector._repository = repository
    updated = projector.transition_in_transaction(
        repository.cur,
        _projection(2),
        GucTenantScope(TENANT),
        target=CaseLifecycle.ASSESSING,
        actor_type="product_user",
        actor_ref="staff:1",
        occurred_at=NOW,
    )
    assert repository.calls == ["create", "lock", "cas"]
    assert updated.version == 4
    assert updated.owner_ref == "owner:current"
    assert updated.updated_at == NOW + timedelta(minutes=2)
