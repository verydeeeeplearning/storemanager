"""Idempotent persistence adapter for cross-feature ManagerCase projections."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection

from src.domain.entities.manager_case import (
    CompletionContract,
    CompletionEvidence,
    ManagerCase,
    attach_case_evidence,
    transition_manager_case,
)
from src.domain.services.manager_case_projection import (
    FeatureCaseProjection,
    project_feature_case,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]


class PostgresFeatureCaseProjector:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._repository = PostgresManagerCaseRepository(conn_factory)

    def project(
        self,
        projection: FeatureCaseProjection,
        scope: GucTenantScope,
        *,
        actor_type: str,
        actor_ref: str,
    ) -> ManagerCase:
        change = project_feature_case(
            projection,
            actor_type=actor_type,
            actor_ref=actor_ref,
        )
        return self._repository.create(change, scope, store_id=projection.store_id)

    def transition(
        self,
        projection: FeatureCaseProjection,
        scope: GucTenantScope,
        *,
        target: CaseLifecycle,
        actor_type: str,
        actor_ref: str,
        occurred_at: datetime,
        evidence_refs: tuple[str, ...] = (),
        completion_attestation_ref: str | None = None,
        reopen_signal: str | None = None,
    ) -> ManagerCase:
        """Advance a projected case through legal intermediate states idempotently."""

        case = self.project(
            projection,
            scope,
            actor_type=actor_type,
            actor_ref=actor_ref,
        )
        path = _transition_path(case.lifecycle, target)
        if not path:
            # Already at the requested state: the lifecycle walk is a no-op, but the
            # caller may still be attaching late evidence (진단 #21: F07 수기확인서는
            # export가 케이스를 EXECUTING으로 올려둔 뒤 도착한다). Record it append-only
            # at the current state instead of silently dropping it.
            return self._attach_evidence(
                case,
                projection,
                scope,
                actor_type=actor_type,
                actor_ref=actor_ref,
                occurred_at=occurred_at,
                evidence_refs=evidence_refs,
            )
        for step in path:
            completion_contract = None
            completion_evidence = None
            step_reopen_signal = None
            if step is CaseLifecycle.RESOLVED:
                completion_contract = CompletionContract(human_attestation_required=True)
                completion_evidence = CompletionEvidence(
                    human_attestation_ref=completion_attestation_ref
                )
            elif case.lifecycle is CaseLifecycle.RESOLVED:
                completion_contract = CompletionContract(
                    reopen_signals=(
                        frozenset({reopen_signal}) if reopen_signal is not None else frozenset()
                    )
                )
                step_reopen_signal = reopen_signal
            event_id = str(
                uuid5(
                    NAMESPACE_URL,
                    f"store-os:manager-case-transition:{case.case_id}:{step.value}:"
                    f"{projection.source_watermark}",
                )
            )
            change = transition_manager_case(
                case=case,
                expected_tenant_id=projection.tenant_id,
                expected_store_id=projection.store_id,
                target=step,
                event_id=event_id,
                idempotency_key=f"manager-case-transition:{event_id}",
                actor_type=actor_type,
                actor_ref=actor_ref,
                occurred_at=max(occurred_at, case.updated_at),
                evidence_refs=evidence_refs,
                completion_contract=completion_contract,
                completion_evidence=completion_evidence,
                reopen_signal=step_reopen_signal,
            )
            case = self._repository.compare_and_set(
                change,
                case.version,
                scope,
                store_id=projection.store_id,
            )
        return case

    def _attach_evidence(
        self,
        case: ManagerCase,
        projection: FeatureCaseProjection,
        scope: GucTenantScope,
        *,
        actor_type: str,
        actor_ref: str,
        occurred_at: datetime,
        evidence_refs: tuple[str, ...],
    ) -> ManagerCase:
        """Append late evidence to a case already at the requested state.

        Re-applying refs the case already carries is a no-op, so idempotent producer
        replays (same source watermark) leave the case and its version untouched.
        """

        new_refs = tuple(ref for ref in evidence_refs if ref not in case.evidence_refs)
        if not new_refs:
            return case
        event_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:manager-case-evidence:{case.case_id}:{case.lifecycle.value}:"
                f"{projection.source_watermark}",
            )
        )
        change = attach_case_evidence(
            case=case,
            expected_tenant_id=projection.tenant_id,
            expected_store_id=projection.store_id,
            evidence_refs=new_refs,
            event_id=event_id,
            idempotency_key=f"manager-case-evidence:{event_id}",
            actor_type=actor_type,
            actor_ref=actor_ref,
            occurred_at=max(occurred_at, case.updated_at),
        )
        return self._repository.compare_and_set(
            change,
            case.version,
            scope,
            store_id=projection.store_id,
        )


def _transition_path(
    current: CaseLifecycle,
    target: CaseLifecycle,
) -> tuple[CaseLifecycle, ...]:
    if current is target:
        return ()
    if target is CaseLifecycle.CANCELLED and current in {
        CaseLifecycle.DETECTED,
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.AWAITING_APPROVAL,
        CaseLifecycle.NEEDS_TAKEOVER,
    }:
        return (target,)
    if current is CaseLifecycle.RESOLVED and target is CaseLifecycle.ASSESSING:
        return (target,)
    if target is CaseLifecycle.ASSESSING and current in {
        CaseLifecycle.DETECTED,
        CaseLifecycle.NEEDS_TAKEOVER,
    }:
        return (target,)
    if target is CaseLifecycle.NEEDS_TAKEOVER:
        if current is CaseLifecycle.DETECTED:
            return (CaseLifecycle.ASSESSING, target)
        if current is CaseLifecycle.RESOLVED:
            return (CaseLifecycle.ASSESSING, target)
        return (target,)
    if target is CaseLifecycle.EXECUTING:
        if current is CaseLifecycle.DETECTED:
            return (
                CaseLifecycle.ASSESSING,
                CaseLifecycle.PLANNED,
                CaseLifecycle.EXECUTING,
            )
        if current is CaseLifecycle.NEEDS_TAKEOVER:
            return (
                CaseLifecycle.ASSESSING,
                CaseLifecycle.PLANNED,
                CaseLifecycle.EXECUTING,
            )
        if current is CaseLifecycle.ASSESSING:
            return (CaseLifecycle.PLANNED, CaseLifecycle.EXECUTING)
        if current is CaseLifecycle.PLANNED:
            return (CaseLifecycle.EXECUTING,)
    if target is CaseLifecycle.RESOLVED:
        prefix: list[CaseLifecycle] = []
        if current is CaseLifecycle.DETECTED:
            prefix.extend((CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED))
            current = CaseLifecycle.PLANNED
        elif current is CaseLifecycle.ASSESSING:
            prefix.append(CaseLifecycle.PLANNED)
            current = CaseLifecycle.PLANNED
        elif current is CaseLifecycle.NEEDS_TAKEOVER:
            prefix.extend((CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED))
            current = CaseLifecycle.PLANNED
        if current is CaseLifecycle.PLANNED:
            prefix.append(CaseLifecycle.EXECUTING)
            current = CaseLifecycle.EXECUTING
        if current in {CaseLifecycle.EXECUTING, CaseLifecycle.MONITORING}:
            prefix.append(target)
            return tuple(prefix)
    raise ValueError(f"unsupported projected transition: {current.value}->{target.value}")


__all__ = ["PostgresFeatureCaseProjector"]
