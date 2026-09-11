"""State Plane·durable run 계약 — tenancy·state repo·run store·checkpoint·HITL·관측 봉투
(PLAN_01 P2/P4 · PLAN_27 Task 0 · PLAN_29 §5)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol, runtime_checkable

from src.domain.interfaces.ports.common import ApprovalRequestId, CommitResult, Row
from src.domain.interfaces.ports.policy import PolicySnapshot
from src.domain.interfaces.ports.runtime_control import (
    RuntimeControlKnobs,
    RuntimeIdentity,
    TerminationReason,
)
from src.domain.interfaces.ports.workflow import WorkflowBinding

if TYPE_CHECKING:
    # 순환 회피(write.py→ports 패키지): 런타임 미참조라 TYPE_CHECKING import로 mypy만 실타입 해석.
    from src.domain.entities.core import Actor
    from src.domain.entities.write import PendingWrite


@dataclass(frozen=True)
class RunTransition:
    """Durable run 상태 전이 명령 (PLAN_27 Task 0 §256, SPEC §3.0.2).

    전이는 DB compare-and-set으로만 수행한다(expected_version/expected_status).
    terminal state는 immutable, worker-owned 전이는 lease_owner를 보유한다.
    """

    run_id: str
    expected_version: int
    expected_status: str
    next_status: str
    lease_owner: str | None
    event_id: str
    transition_reason: str
    termination_reason: TerminationReason | None = None
    failure_class: str | None = None
    checkpoint_ref: str | None = None


@dataclass(frozen=True)
class RuntimeState:
    run_id: str
    run_version: int
    status: str
    identity: RuntimeIdentity
    control: RuntimeControlKnobs
    # Full run-creation snapshot. None is representable only so a legacy state can fail
    # explicitly at the runtime boundary instead of fabricating current policy versions.
    policy: PolicySnapshot | None = None
    termination_reason: TerminationReason | None = None
    # 이 run이 속한 capability(F-D-2) — durable 행에서 적재. default로 기존 생성처 무파손.
    capability: str = ""
    stop_requested_at: datetime | None = None
    stop_reason: str | None = None
    stop_requested_by: str | None = None
    stop_requested_run_version: int | None = None
    stop_consumed_at: datetime | None = None
    # PLAN_61 Phase 4: 이 run 이 시작 시점에 얼린 워크플로 결속.
    # 🔴 **등록부를 조인해 읽지 않는다.** 등록부는 바뀔 수 있고, 그러면 진행 중 run 이
    #    새 버전을 따라간다 — 결속이 막으려는 것이 정확히 그것이다.
    workflow: WorkflowBinding | None = None


@dataclass(frozen=True)
class SubagentRuntimeManifest:
    """Subagent 격리 계약 (PLAN_27 §5 Task 7 Step 2, PLAN_31 T0-4).

    leaf subagent는 기본 max R1, write tool은 명시 entry + 부모 승인 정책 필요.
    VFS는 terminal 시 삭제/아카이빙되고, OKF/State 영속은 propose→approval로만.
    """

    subagent_id: str
    parent_run_id: str
    parent_step_id: str
    identity: RuntimeIdentity
    allowed_tools: list[str]
    max_action_risk_tier: str
    vfs_root: str
    memory_write_policy: Literal["never", "propose_only"]
    compaction_redaction_profile: str
    budget_slice_ref: str
    # PLAN_31 §8.1 채택 — PLAN_27 Task 7 T3/T4 proposed extension materialize.
    description: str  # parent→subagent 라우팅 계약(typed 설명) [T3-F4]
    input_schema_ref: str  # 입력 구조 schema hash 고정(자유 dict 금지) [T3-F5]
    output_schema_ref: str  # 반환 구조화 출력 계약 [T3-F5]
    # inline=동기 호출(현재). async=fire-and-steer(Phase 2 후보, 착수 시 fail-closed). [T3-F3]
    execution_mode: Literal["inline", "async"] = "inline"
    # VFS terminal 처리 방침을 manifest 수준에서 강제 [T4-F6]
    retention_policy: Literal["delete_on_terminal", "archive_30d", "archive_policy_ref"] = (
        "delete_on_terminal"
    )


@dataclass(frozen=True)
class BudgetLedger:
    """부모 run의 budget 원장 — frozen(불변). child subagent의 debit는 새 ledger를 반환한다
    (PLAN_27 §5 Task 7 Step 3 · PLAN_38 domain-3: in-place 변형 제거로 동시 lost-update 차단)."""

    run_id: str
    max_turns: int
    step_budget: int
    token_budget: int
    wall_clock_deadline: datetime
    per_tool_timeout_ms: int


@dataclass(frozen=True)
class FailureEnvelope:
    """노드/subagent/outer run 실패의 구조화 rollup (PLAN_27, PLAN_66 RUN-03)."""

    failure_class: Literal[
        "provider_error",
        "storage_error",
        "tool_error",
        "policy_denied",
        "timeout",
        "budget_exhausted",
        "version_unavailable",
    ]
    retryable: bool
    retry_count: int
    degraded_mode: bool
    child_run_id: str | None
    termination_candidate: str | None


@dataclass(frozen=True)
class ObservabilityEnvelope:
    """Sink-facing 관측 봉투 (PLAN_29 §5, PLAN_31 T7-F1).

    `RuntimeIdentity.trace_id`만으로는 부족하다 — 모든 sink-facing event/span은
    이 봉투로 표현 가능해야 한다(OTel span 명명·속성·retention).
    proposed `policy_event_ref`[T9-F7]는 미확정이므로 포함하지 않는다.
    """

    trace_id: str
    span_id: str
    parent_span_id: str | None
    traceparent: str | None
    run_id: str
    session_id: str
    tenant_id: str
    store_id: str | None
    actor_id: str
    actor_role: str
    capability: str
    event_seq: int
    event_name: str
    span_kind: str
    started_at: str
    ended_at: str | None
    service_name: str
    service_version: str
    deployment_env: str
    graph_version: str
    prompt_version: str
    agent_version: str
    model_name: str | None
    tool_registry_version: str
    model_policy_version: str
    policy_snapshot_hash: str
    data_class: str
    redaction_profile: str
    redaction_policy_ref: str
    trace_policy_ref: str
    retention_class: str
    payload_ref: str | None
    payload_ref_acl: str | None
    cost_ref: str | None
    eval_ref: str | None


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
class RunStateStore(Protocol):
    """Durable runtime state transitions use CAS and preserve terminal immutability."""

    def create(
        self,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        scope: TenantScope,
        *,
        capability: str | None = None,
    ) -> RuntimeState: ...
    def load(self, run_id: str, scope: TenantScope) -> RuntimeState: ...
    def compare_and_set(
        self,
        current: RuntimeState,
        next_status: str,
        scope: TenantScope,
    ) -> RuntimeState: ...


@runtime_checkable
class Checkpointer(Protocol):
    """LangGraph checkpoint boundary, abstracted as a domain port for Phase 1."""

    def checkpoint(self, state: RuntimeState, event_name: str, payload_ref: str | None) -> None: ...


@runtime_checkable
class ApprovalGate(Protocol):
    """write-path: propose(staging) → admin approve/reject (SPEC §5.5)."""

    def stage(self, pw: PendingWrite) -> ApprovalRequestId: ...
    def approve(self, req_id: str, approver: Actor) -> CommitResult: ...  # role 재검증 필수
    def reject(self, req_id: str, approver: Actor, reason: str) -> None: ...


@runtime_checkable
class RenderedResultStore(Protocol):
    """렌더된 판정결과 공유상태 — 사장 후속질문 시 agent 재조회 (PLAN_03 · PLAN_31 T12-F5).

    run_id + tenant scope로 격리. state_query(entity='rendered_result', run_id=...)의 backing.
    """

    def put(self, *, run_id: str, scope: TenantScope, result: Any) -> None: ...
    def get(self, *, run_id: str, scope: TenantScope) -> Any | None: ...


@runtime_checkable
class PolicyProviderPort(Protocol):
    """Phase 1 static registry, Phase 2 control plane backing store."""

    def snapshot_for(self, identity: RuntimeIdentity) -> PolicySnapshot: ...


@runtime_checkable
class ApprovalDecisionReader(Protocol):
    """HITL resume 신호 공급 — run의 최신 승인 결정을 tri-state로 환원(F-D-3 6.1, INV-3).

    'yes'(승인)/'no'(거부)/None(미결). drive()가 거부 시 Command(resume='no')로 재개해
    거부 run을 terminal(APPROVAL_REJECTED)로 흘려보내 영구 park starvation을 막는다.
    """

    def decision_for_run(self, run_id: str, scope: TenantScope) -> str | None: ...


@runtime_checkable
class Clock(Protocol):
    def now(self) -> Any: ...


@runtime_checkable
class IdGen(Protocol):
    def new(self) -> str: ...
