"""Knowledge Plane(OKF) 계약 — 검색 결과·컨텍스트 admission·thin adapter·인입 lifecycle
(SPEC §6 · PLAN_28 §7 · PLAN_32 §2.1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

from src.domain.interfaces.ports.common import (
    Diff,
    InjectionPolicy,
    OKFConcept,
    PendingWriteId,
)
from src.domain.interfaces.ports.runtime_control import ActionRiskTier
from src.domain.interfaces.ports.state_runtime import TenantScope
from src.domain.value_objects.knowledge import DocumentRef, IngestStatus


@dataclass(frozen=True)
class OKFSearchResult:
    concept_id: str
    tenant_id: str | None
    scope: Literal["tenant", "global"]
    title: str
    snippet: str
    citation_ref: str
    source_url: str | None
    source_type: Literal[
        "official_api",
        "manual",
        "user_note",
        "law_ref",
        "driver_normalized",
        "agent_proposal",
    ]
    trust_level: Literal["official", "curated", "tenant_admin", "agent_generated", "user_input"]
    review_status: Literal["approved", "review_required", "stale", "rejected"]
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    injection_policy: InjectionPolicy
    ttl_days: int | None
    stale: bool
    score: float


@dataclass(frozen=True)
class KnowledgeContext:
    results: tuple[OKFSearchResult, ...]
    prompt_allowed: bool
    citation_required: bool
    max_action_risk_tier: ActionRiskTier
    downgrade_reason: str | None = None


@runtime_checkable
class OKFPort(Protocol):
    """Knowledge Plane thin adapter — deep lock-in 금지 (SPEC §6, 진단 §B)."""

    def search(
        self, query: str, type: str | None, tags: list[str] | None, scope: TenantScope
    ) -> list[OKFSearchResult]: ...
    def view(self, concept_id: str, scope: TenantScope) -> OKFConcept: ...
    def propose_patch(self, concept_id: str, patch: Diff, rationale: str) -> PendingWriteId: ...


@runtime_checkable
class KnowledgeIngestionPort(Protocol):
    """OKF 문서 인입 lifecycle — enqueue/status/delete/reindex (PLAN_32 §2.1 · SPEC §6).

    enqueue는 인입 잡을 적재하고 track_id를 반환한다(실제 파싱·LightRAG ainsert는 비동기 워커 —
    RAG-Anything는 infrastructure 한정). 테넌트 격리는 DocumentRef.tenant_id/scope + TenantScope로
    강제(workspace fail-closed, D3). delete=GDPR/파기, reindex=개정/재색인(#7).
    """

    def enqueue(self, ref: DocumentRef, *, idempotency_key: str) -> str: ...
    def status(self, track_id: str, scope: TenantScope) -> IngestStatus: ...
    def delete(self, doc_id: str, scope: TenantScope) -> None: ...
    def reindex(self, doc_id: str, scope: TenantScope) -> str: ...
