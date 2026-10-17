"""Idempotent persistence adapter for cross-feature ManagerCase projections."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection

from src.domain.entities.manager_case import (
    CompletionContract,
    CompletionEvidence,
    ManagerCase,
    transition_manager_case,
)
from src.domain.services.manager_case_projection import (
    FeatureCaseProjection,
    project_feature_case,
    refresh_feature_case,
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

    def refresh_dossier_answers_in_transaction(
        self,
        cur: Any,
        projection: FeatureCaseProjection,
        scope: GucTenantScope,
        *,
        dossier_id: str,
        dossier_version: int,
        actor_ref: str,
    ) -> None:
        """Late answer retries cannot overwrite guidance from a newer source state."""

        if (
            projection.source_type != "grant_dossier"
            or projection.source_ref != f"grant-dossier:{dossier_id}"
        ):
            raise ValueError("answer refresh requires its dossier source")
        candidate = project_feature_case(projection, actor_type="product_user", actor_ref=actor_ref)
        cur.execute(
            "SELECT version,state,updated_at FROM grant_dossier_cases "
            "WHERE tenant_id=%s AND store_id=%s AND case_id=%s FOR SHARE",
            (scope.tenant_id, projection.store_id, dossier_id),
        )
        source = cur.fetchone()
        if (
            source is None
            or source["version"] != dossier_version
            or source["state"] not in {"facts_needed", "matched_candidate"}
        ):
            return
        case = self._repository.lock_in_transaction(
            cur, candidate.case.case_id, scope, store_id=projection.store_id
        )
        change = refresh_feature_case(
            case,
            replace(projection, observed_at=source["updated_at"]),
            actor_type="product_user",
            actor_ref=actor_ref,
        )
        if change is not None:
            self._repository.compare_and_set_in_transaction(
                cur, change, case.version, scope, store_id=projection.store_id
            )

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

    def project_in_transaction(
        self,
        cur: Any,
        projection: FeatureCaseProjection,
        scope: GucTenantScope,
        *,
        actor_type: str,
        actor_ref: str,
    ) -> ManagerCase:
        """Keep projection persistence inside the caller's source-state lock."""
        change = project_feature_case(projection, actor_type=actor_type, actor_ref=actor_ref)
        return self._repository.create_in_transaction(
            cur, change, scope, store_id=projection.store_id
        )

    def lock_in_transaction(
        self,
        cur: Any,
        projection: FeatureCaseProjection,
        scope: GucTenantScope,
        *,
        actor_type: str,
        actor_ref: str,
    ) -> ManagerCase:
        """Lock the source Case before stock/demand writes, matching native commands."""
        case = self.project_in_transaction(
            cur, projection, scope, actor_type=actor_type, actor_ref=actor_ref
        )
        return self._repository.lock_in_transaction(
            cur, case.case_id, scope, store_id=projection.store_id
        )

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
        return self._transition_case(
            case,
            projection,
            scope,
            target=target,
            actor_type=actor_type,
            actor_ref=actor_ref,
            occurred_at=occurred_at,
            evidence_refs=evidence_refs,
            completion_attestation_ref=completion_attestation_ref,
            reopen_signal=reopen_signal,
        )

    def transition_in_transaction(
        self,
        cur: Any,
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
        """Keep the source, locked Case, all intermediate states and events in one Tx."""
        case = self.lock_in_transaction(
            cur, projection, scope, actor_type=actor_type, actor_ref=actor_ref
        )
        return self._transition_case(
            case,
            projection,
            scope,
            target=target,
            actor_type=actor_type,
            actor_ref=actor_ref,
            occurred_at=occurred_at,
            evidence_refs=evidence_refs,
            completion_attestation_ref=completion_attestation_ref,
            reopen_signal=reopen_signal,
            cur=cur,
        )

    def _transition_case(
        self,
        case: ManagerCase,
        projection: FeatureCaseProjection,
        scope: GucTenantScope,
        *,
        target: CaseLifecycle,
        actor_type: str,
        actor_ref: str,
        occurred_at: datetime,
        evidence_refs: tuple[str, ...],
        completion_attestation_ref: str | None,
        reopen_signal: str | None,
        cur: Any = None,
    ) -> ManagerCase:
        for step in _transition_path(case.lifecycle, target):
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
            if cur is None:
                case = self._repository.compare_and_set(
                    change,
                    case.version,
                    scope,
                    store_id=projection.store_id,
                )
            else:
                case = self._repository.compare_and_set_in_transaction(
                    cur,
                    change,
                    case.version,
                    scope,
                    store_id=projection.store_id,
                )
        return case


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
