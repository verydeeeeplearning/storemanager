"""도메인 포트(계약) — PLAN_01 Phase 1 'contract-first' ADR.

capability(PLAN_03~05)·infrastructure가 의존할 **단일 표면**. 구체 구현은 import하지 않는다.
이 파일은 '계약'이므로 RED 단계에서도 존재한다(시그니처는 안정, 구현은 src/infrastructure가 채움).

출처: PLAN_01 §4 Phase1, SPEC §4(tool)·§5(권한)·§7(state)·§6(OKF).
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

# 도메인 타입 자리표시자 — 실제 엔티티/VO가 생기면 교체(여기선 계약 표면만).
Row = dict[str, Any]
Diff = dict[str, Any]
PendingWrite = Any
PendingWriteId = str
ApprovalRequestId = str
CommitResult = Any
OKFRef = Any
OKFConcept = Any
UserRef = Any
Payload = Any
DeliveryResult = Any
SideEffectJob = Any
Actor = Any


@runtime_checkable
class TenantScope(Protocol):
    """C5 추상화 — GUC/JWT/RPC 교체점. 트랜잭션에 테넌트를 강제한다(PLAN_01 §1.2)."""

    tenant_id: str

    def apply(self, conn: Any) -> None: ...


@runtime_checkable
class StateRepository(Protocol):
    """State Plane 접근 — 항상 TenantScope로 RLS 강제 (SPEC §7.2)."""

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]: ...
    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row: ...


@runtime_checkable
class ApprovalGate(Protocol):
    """write-path: propose(staging) → admin approve/reject (SPEC §5.5)."""

    def stage(self, pw: PendingWrite) -> ApprovalRequestId: ...
    def approve(self, req_id: str, approver: Actor) -> CommitResult: ...  # role 재검증 필수
    def reject(self, req_id: str, approver: Actor, reason: str) -> None: ...


@runtime_checkable
class OKFPort(Protocol):
    """Knowledge Plane thin adapter — deep lock-in 금지 (SPEC §6, 진단 §B)."""

    def search(self, query: str, type: str | None, tags: list[str] | None,
               scope: TenantScope) -> list[OKFRef]: ...
    def view(self, concept_id: str, scope: TenantScope) -> OKFConcept: ...
    def propose_patch(self, concept_id: str, patch: Diff, rationale: str) -> PendingWriteId: ...


@runtime_checkable
class NotifyPort(Protocol):
    """알림 — PLAN_02가 구현. Phase 1: 모바일웹/대시보드 인앱. [Phase 2: 카카오]."""

    def send(self, target: UserRef, message: Payload, channel: str) -> DeliveryResult: ...


@runtime_checkable
class Outbox(Protocol):
    """side-effect는 승인 후 job에서만 + 멱등 (진단 S2)."""

    def enqueue(self, job: SideEffectJob, idempotency_key: str) -> None: ...


@runtime_checkable
class Clock(Protocol):
    def now(self) -> Any: ...


@runtime_checkable
class IdGen(Protocol):
    def new(self) -> str: ...
