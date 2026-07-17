"""Typed outer-runtime seam for asynchronous MON-03 dossier research.

The application layer decides whether a parent observation is eligible and freezes a
ref-only child request.  Durability and execution live behind ``AsyncDossierQueue``;
the child never receives approval, outbox, or direct-executor authority.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal, Protocol, runtime_checkable
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    AgentContextProjection,
    ModelRequest,
    Observation,
    RunContext,
    TenantScope,
)
from src.domain.services.capability_catalog import require_agent_run_capability


@runtime_checkable
class AsyncDossierQueue(Protocol):
    """Durable MON-03 queue implemented by the infrastructure Deep Agent runtime."""

    def enqueue(
        self,
        *,
        run: RunContext,
        request: ModelRequest,
        projection: AgentContextProjection,
        parent_step_id: str,
        task_ref: str,
        input_ref: str,
        idempotency_key: str,
        scope: TenantScope,
        timeout_seconds: int = 240,
        max_attempts: int = 3,
    ) -> str: ...

    def job_status(self, *, job_id: str, scope: TenantScope) -> DossierJobStatus: ...


@dataclass(frozen=True)
class DossierJobStatus:
    """Tenant-scoped child lifecycle used to roll terminal state into its parent."""

    job_id: str
    status: Literal[
        "queued",
        "running",
        "completed",
        "failed",
        "cancelled",
        "timed_out",
        "budget_exhausted",
    ]
    error_code: str | None = None


@runtime_checkable
class DossierDispatcherPort(Protocol):
    def enqueue(
        self,
        *,
        ctx: RunContext,
        observation: Observation,
        request: ModelRequest,
        scope: TenantScope,
        parent_step_id: str,
    ) -> str | None: ...

    def job_status(self, *, job_ref: str, scope: TenantScope) -> DossierJobStatus: ...


@dataclass(frozen=True)
class Mon03DossierDispatcher:
    """Select admitted MON-03 evidence and atomically enqueue one frozen child job."""

    queue: AsyncDossierQueue
    timeout_seconds: int = 240
    max_attempts: int = 3

    def __post_init__(self) -> None:
        if not 30 <= self.timeout_seconds <= 240:
            raise ValueError("MON-03 dossier timeout must be between 30 and 240 seconds")
        if not 1 <= self.max_attempts <= 10:
            raise ValueError("MON-03 dossier max_attempts must be between one and ten")

    def job_status(self, *, job_ref: str, scope: TenantScope) -> DossierJobStatus:
        prefix = "deep-agent-job:"
        if not isinstance(job_ref, str) or not job_ref.startswith(prefix):
            raise InvalidValue("invalid MON-03 dossier job reference")
        raw_job_id = job_ref.removeprefix(prefix)
        try:
            canonical_job_id = str(UUID(raw_job_id))
        except (TypeError, ValueError, AttributeError) as exc:
            raise InvalidValue("invalid MON-03 dossier job reference") from exc
        if canonical_job_id != raw_job_id:
            raise InvalidValue("non-canonical MON-03 dossier job reference")
        status = self.queue.job_status(job_id=canonical_job_id, scope=scope)
        if status.job_id != canonical_job_id:
            raise InvalidValue("MON-03 dossier status changed its durable job id")
        return status

    def enqueue(
        self,
        *,
        ctx: RunContext,
        observation: Observation,
        request: ModelRequest,
        scope: TenantScope,
        parent_step_id: str,
    ) -> str | None:
        projection = request.context_projection
        definition = require_agent_run_capability(ctx.capability)
        if (
            definition.async_job_kind != "mon03_dossier"
            or observation.capability != ctx.capability
            or projection is None
            or projection.capability != ctx.capability
            or not projection.selected_refs
        ):
            return None
        if (
            ctx.identity.tenant_id != scope.tenant_id
            or request.identity != ctx.identity
            or request.lease_owner != ctx.lease_owner
            or request.run_version != ctx.run_version
            or not ctx.lease_owner
            or type(ctx.run_version) is not int
        ):
            raise InvalidValue("MON-03 dossier enqueue requires the exact live parent claim")
        observed_refs = {fact.fact_ref for fact in observation.facts}
        if (
            observation.summary_ref != projection.summary_ref
            or not set(projection.selected_refs).issubset(observed_refs)
        ):
            raise InvalidValue("MON-03 dossier projection is not bound to the observation")
        privacy = request.privacy_decision
        if privacy is None:
            raise InvalidValue("MON-03 dossier requires a frozen privacy decision")

        request_id = f"{request.request_id}:dossier"
        payload_refs = tuple(
            dict.fromkeys(
                (
                    projection.summary_ref,
                    *projection.selected_refs,
                    *projection.citation_refs,
                )
            )
        )
        frozen_request = replace(
            request,
            request_id=request_id,
            purpose="grant_draft",
            payload_refs=payload_refs,
            raw_payload={},
            output_schema_ref=None,
            privacy_decision=replace(
                privacy,
                decision_id=f"{privacy.decision_id}:dossier",
                request_id=request_id,
                purpose="grant_draft",
            ),
        )
        job_id = self.queue.enqueue(
            run=ctx,
            request=frozen_request,
            projection=projection,
            parent_step_id=parent_step_id,
            task_ref=f"task:mon03-dossier:{ctx.identity.run_id}",
            input_ref=projection.summary_ref,
            idempotency_key=f"deep-agent:{ctx.identity.run_id}:dossier:v1",
            scope=scope,
            timeout_seconds=self.timeout_seconds,
            max_attempts=self.max_attempts,
        )
        try:
            canonical_job_id = str(UUID(job_id))
        except (TypeError, ValueError, AttributeError) as exc:
            raise InvalidValue("durable dossier queue returned an invalid job id") from exc
        if canonical_job_id != job_id:
            raise InvalidValue("durable dossier queue returned a non-canonical job id")
        return f"deep-agent-job:{canonical_job_id}"
