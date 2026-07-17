"""Inner agent·soft memory·sense 계약.

Observation/RunContext·bounded inner loop·propose-only 메모리 (F-D-2 · PLAN_31 T12-F5).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from src.domain.interfaces.ports.model_gateway import (
    AgentContextProjection,
    ContextFact,
    ModelRequest,
    ModelResult,
)
from src.domain.interfaces.ports.policy import PolicySnapshot
from src.domain.interfaces.ports.runtime_control import RuntimeControlKnobs, RuntimeIdentity
from src.domain.interfaces.ports.state_runtime import TenantScope
from src.domain.services.soft_memory import MemoryProposalCandidate


@dataclass(frozen=True)
class Observation:
    """SensorPort.observe 산출 — capability 운영 루프 sense 단계 입력(framework 독립 DTO, F-D-2)."""

    capability: str
    summary_ref: str
    signals: Mapping[str, str] = field(default_factory=dict)
    facts: tuple[ContextFact, ...] = ()


@runtime_checkable
class SensorPort(Protocol):
    """capability별 sense — 외부 상태를 관측해 Observation으로 환원(드라이버/리포 뒤, F-D-2)."""

    def observe(self, identity: RuntimeIdentity, scope: TenantScope) -> Observation: ...


@dataclass(frozen=True)
class RunContext:
    """ClaimedRun을 구동 가능한 형태로 하이드레이션한 값객체 (F-D-2).

    identity·policy(정책 게이트)·control(budget)·capability(sensor 선택)를 한 번에 운반한다.
    생성 경계가 PolicyProviderPort로 snapshot을 고정하고, RunContextResolver는 RunStateStore에서
    그 identity/policy를 그대로 복원한다.
    """

    identity: RuntimeIdentity
    policy: PolicySnapshot
    control: RuntimeControlKnobs
    capability: str
    # Active queue claim and durable graph-step identity. They must never be
    # checkpointed as authority or used to mutate the frozen identity/policy.
    lease_owner: str | None = None
    run_version: int | None = None
    model_call_id: str | None = None


@runtime_checkable
class InnerAgentPort(Protocol):
    """Bounded, read-only LangChain loop nested inside the outer LangGraph runtime."""

    def supports(self, ctx: RunContext, projection: AgentContextProjection) -> bool: ...

    def complete(
        self,
        ctx: RunContext,
        request: ModelRequest,
        *,
        task_ref: str,
    ) -> ModelResult: ...


@runtime_checkable
class SoftMemoryContextPort(Protocol):
    """Read-only projection of approved preferences for one frozen run identity."""

    def project(self, ctx: RunContext) -> tuple[tuple[str, ...], str]: ...


@runtime_checkable
class SoftMemoryProposalPort(Protocol):
    """Proposal-only memory hook bound to the frozen authenticated human run."""

    def eligible(self, ctx: RunContext) -> bool: ...

    def propose(
        self,
        ctx: RunContext,
        candidates: tuple[MemoryProposalCandidate, ...],
    ) -> tuple[str, ...]: ...
