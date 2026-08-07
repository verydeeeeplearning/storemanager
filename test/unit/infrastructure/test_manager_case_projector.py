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


def test_projected_transition_to_current_state_attaches_late_evidence() -> None:
    projector = object.__new__(PostgresFeatureCaseProjector)
    repository = _Repository()
    projector._repository = repository
    scope = GucTenantScope(TENANT)

    projector.transition(
        _projection(2),
        scope,
        target=CaseLifecycle.EXECUTING,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=10),
        evidence_refs=("state:export:1",),
    )
    attached = projector.transition(
        _projection(3),
        scope,
        target=CaseLifecycle.EXECUTING,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=20),
        evidence_refs=("attestation:manual:1",),
    )
    # Re-applying the same evidence at the same state is an idempotent no-op.
    replayed = projector.transition(
        _projection(3),
        scope,
        target=CaseLifecycle.EXECUTING,
        actor_type="product_user",
        actor_ref="owner:1",
        occurred_at=NOW + timedelta(minutes=30),
        evidence_refs=("attestation:manual:1",),
    )

    assert repository.states == [
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.EXECUTING,
    ]
    assert attached.lifecycle is CaseLifecycle.EXECUTING
    assert "attestation:manual:1" in attached.evidence_refs
    assert replayed.version == attached.version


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
