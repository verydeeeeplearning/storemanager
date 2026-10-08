# Agent Runtime Orchestration Contract Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 실제 운영 중 Agent run이 안전하게 생성, 실행, 중단, 승인, 재개, dispatch, 복구, 종료되도록 SPEC/PLAN/포트/테스트 계약을 닫는다.

**Architecture:** PLAN_26의 Cloud-native AgentOps overlay를 구현 가능한 runtime contract로 내린다. 핵심은 LangGraph graph 노드가 아니라 모든 model/tool/context/worker 경계를 `RuntimeIdentity`, `PolicySnapshot`, durable state machine, schema-level idempotency로 통제하는 것이다.

**Tech Stack:** Markdown SPEC/PLAN, Python Protocol contracts, pytest RED stubs, PostgreSQL/Supabase RLS/DDL, LangGraph active runtime. deepagents is planned/contract-only until lifecycle wiring exists.

---

## 0. 상태와 판정

| 항목 | 내용 |
|---|---|
| 문서 | PLAN_27 Agent Runtime Orchestration Contract |
| 상태 | Accepted P0 Gate / Active GREEN — Tasks 0-7 + runtime wiring/progress-stop detector GREEN; rollout/defense-in-depth tails pending |
| 작성일 | 2026-06-18 |
| 입력 | PLAN_26 적용 후 architecture review, subagents(5.5 xhigh) findings, 사용자 추가 findings |
| 대상 | `docs/specs/내가게매니저_제품SPEC_v1.0.md`, `docs/plans/PLAN_01_foundation.md`, `docs/plans/PLAN_02_drivers.md`, `docs/plans/PLAN_06_crosscutting.md`, `docs/plans/PLAN_07_phase2.md`, `docs/plans/PLAN_08_multitenant_ops.md`, `TESTING.md`, `src/domain/interfaces/ports.py`, `test/` |
| 성격 | PLAN_26을 대체하지 않는 runtime/orchestration correction plan. Tasks 0~5는 capability 구현 착수 전 P0 gate. PLAN_28은 이 문서를 대체하지 않는 control-plane-ready overlay, PLAN_29는 LangSmith/OTel sink 운영계약 overlay |

**Verdict:** P0 runtime contract와 Tasks 0-7은 구현·테스트 GREEN이다. 이 문서의 초기 `awaiting_impl` 코드블록은 contract-first historical stub이며, live status는 `PLAN_25` P0 Gate Ledger와 `PLAN_00 §1.1`을 따른다. 잔여는 실제 scheduler/rollout, checkpoint-table prefix RLS 같은 defense-in-depth 항목이다.

---

## 1. 사용자 추가 Findings 반영 여부

| 사용자 Finding | 본 PLAN 반영 위치 | 처리 |
|---|---|---|
| ToolPolicyGateway 강제 지점 불완전 | Task 2 | `policy_gate`를 모든 `ToolCallEnvelope`의 공통 wrapper/middleware로 승격 |
| C5 JWT 병행과 RLS 예시 불일치 | Task 5 | Phase 1 direct access 금지 또는 canonical `tenant_scope()` helper 중 하나로 결정 |
| ModelGatewayPort privacy/data-classification 계약 없음 | Task 4 | `ModelRequest`, `ModelDecision`, `PolicySnapshot`에 privacy/routing 필드 고정 |
| Approval/outbox idempotency 경계 약함 | Task 3 | DB unique/CAS/resume nonce/outbox exactly-once enqueue 계약화 |
| Phase 1 gateway 정책 저장소 애매함 | Task 4 | `PolicyProviderPort` + static `PolicySnapshot` registry를 Phase 1 최소 control plane으로 지정 |

---

## 2. Scope

### In Scope

- SPEC §3 Agent Kernel runtime sequence 재작성.
- SPEC §4 Tool Gateway를 모든 tool/context/driver/domain call의 공통 syscall boundary로 재정의.
- SPEC §5/§7 durable approval/outbox/idempotency schema 계약 보강.
- PLAN_01 Phase 1/3/4/5/6/7 테스트와 포트 계약 보강.
- ModelGateway privacy, trace, redaction, provider policy 계약 추가. LangSmith/OTel sink/export behavior는 PLAN_29가 정의한다.
- C5 GUC/JWT RLS canonical policy 정리.
- async job, review/eval, cron, outbox handoff에 `RuntimeIdentity`와 version freeze 적용.
- subagent/VFS/memory/budget/failure propagation 계약 추가.
- capability sequence에서 드러난 PEO-01, MON-03, EXE-01 경계 정리.

### Out of Scope

- 실제 앱 기능 구현.
- full control plane UI/API 구현.
- Phase 2 canary 자동화, HPA/KEDA, SSO/SCIM.
- 실제 Supabase migration 실행.

---

## 3. Target File Map

| 파일 | 변경 책임 |
|---|---|
| `docs/specs/내가게매니저_제품SPEC_v1.0.md` | runtime state machine, all-tool gateway, approval/outbox, RLS, async handoff, trace/event order, capability sequence 수정 |
| `docs/plans/PLAN_01_foundation.md` | 포트 계약, durable runtime, gateway, approval/outbox, test RED/GREEN 단계 수정 |
| `docs/plans/PLAN_02_drivers.md` | driver call이 `ToolCallEnvelope` + ToolPolicyGateway 뒤에서만 실행되도록 명시 |
| `docs/plans/PLAN_06_crosscutting.md` | privacy/redaction/event ordering/readiness test mapping 보강 |
| `docs/plans/PLAN_07_phase2.md` | C5 "JWT로 교체" 표현을 "JWT direct path 강화, backend GUC 유지"로 정정 |
| `docs/plans/PLAN_08_multitenant_ops.md` | Phase 1/Phase 2 C5 경계와 policy registry 승격 경로 정리 |
| `docs/plans/PLAN_03_cap_EXE-01.md` | reorder non-goal 또는 EXE-02 bridge 명시 |
| `docs/plans/PLAN_04_cap_MON-03.md` | Bizinfo/K-Startup/crawl source registry, stale/fallback 규칙 정리 |
| `docs/plans/PLAN_05_cap_PEO-01.md` | draft generation L1과 confirm/share L2/R3 분리 |
| `docs/plans/PLAN_00_index.md` | PLAN_27 인덱스 등록 |
| `src/domain/interfaces/ports.py` | `ModelGatewayPort`, `ToolPolicyGateway`, `PolicyProviderPort`, runtime VOs 추가 |
| `TESTING.md` | AgentOps runtime contract 테스트 매핑 추가 |
| `test/unit/domain/test_runtime_contracts.py` | runtime VO/port/self-check RED stub |
| `test/security/test_tool_gateway_policy.py` | all-tool gateway enforcement RED stub |
| `test/security/test_model_gateway_privacy.py` | privacy decision 없이는 model call 불가 RED stub |
| `test/security/test_jwt_rls.py` | GUC/JWT canonical RLS RED stub |
| `test/integration/test_runtime_state_machine.py` | run state transitions/checkpoint/resume RED stub |
| `test/integration/test_approval_outbox_atomicity.py` | approval→outbox atomicity/duplicate resume RED stub |
| `test/integration/test_async_identity_handoff.py` | outbox/cron/review identity propagation RED stub |
| `test/unit/kernel/test_subagent_runtime_manifest.py` | subagent/VFS/budget/failure RED stub |

---

## 4. Contract Decisions

### 4.1 RuntimeIdentity

Every run, tool call, model call, context load, side-effect job, review job, and eval sample carries:

```python
@dataclass(frozen=True)
class RuntimeIdentity:
    tenant_id: str
    store_id: str | None
    actor_id: str
    actor_role: str
    session_id: str
    thread_id: str
    run_id: str
    trace_id: str
    event_id: str
    idempotency_key: str
    graph_version: str
    prompt_version: str
    agent_version: str
    model_name: str | None
    tool_registry_version: str
    model_policy_version: str
    policy_version: str
    okf_commit_sha: str
    ruleset_version: str
    auth_type: Literal["on_behalf_of", "platform_service_account"] = "on_behalf_of"
    caller_actor_id: str | None = None
```

PLAN_29's sink-facing `ObservabilityEnvelope` is derived from `RuntimeIdentity`, `PolicySnapshotRef`, event sequence, and payload refs. PLAN_27 owns propagation mechanics; PLAN_29 owns sink routing/export semantics.

### 4.2 Durable Run State

```text
created
  -> context_loading
  -> planning
  -> running
  -> waiting_approval
  -> resuming
  -> dispatching
  -> completed

Any non-terminal -> cancelling -> cancelled
Any non-terminal -> failed | timed_out | budget_exhausted
waiting_approval -> approval_rejected
```

Rules:

- Terminal states are immutable.
- Every transition uses compare-and-set on `(run_id, run_version, status)`.
- Workers must hold a lease before executing a step.
- HITL resume consumes one `resume_nonce` exactly once.
- Checkpoint happens before and after every model turn, tool request, policy decision, interrupt, resume, and outbox enqueue.

### 4.3 Tool Gateway Is A Syscall Boundary

All tools, including reads, context retrieval, driver calls, domain actions, propose tools, commit tools, and notify/publish tools, use:

```python
decision = tool_policy_gateway.authorize(envelope, policy_snapshot)

match decision.kind:
    case "DENY":
        raise ToolDenied(decision.reason)
    case "EXECUTE_SYNC":
        result = adapter.execute(envelope)
        tool_policy_gateway.record_result(envelope.tool_call_id, result)
    case "STAGE_AND_INTERRUPT":
        approval_request = approval_repo.stage(envelope, decision.preview_ref)
        interrupt(approval_request.id)
    case "ENQUEUE_OUTBOX_AFTER_APPROVAL":
        approval_request = approval_repo.stage(envelope, decision.preview_ref)
        interrupt(approval_request.id)
    case "DEGRADE":
        result = DegradedToolResult(reason=decision.degraded_reason, audit_ref=decision.audit_ref)
```

### 4.4 Phase 1 Policy Source

Phase 1 uses a static but versioned policy registry. It may be YAML, checked-in JSON, or seed DB rows, but the contract sees only:

```python
class PolicyProviderPort(Protocol):
    def snapshot_for(self, identity: RuntimeIdentity) -> PolicySnapshot: ...
```

`PolicySnapshot` includes:

- `policy_version`
- `tool_registry_version`
- `model_policy_version`
- tool allowlist and model allowlist
- `ActionRiskTier` registry
- approval thresholds
- autonomy limits
- budget caps
- trace/eval retention policy
- data classification policy

Phase 2 PLAN_08 turns this registry into a control plane UI/API without changing the port.

### 4.5 PLAN_28 Snapshot Ref Boundary

PLAN_27 owns concrete runtime mechanics. PLAN_28 owns the cross-boundary compatibility requirement that every async/model/tool/eval/job surface can be replayed under a frozen policy/version snapshot.

Canonical `PolicySnapshotRef` fields to materialize in `ports.py` and exact-field tests:

```python
@dataclass(frozen=True)
class PolicySnapshotRef:
    tenant_id: str
    snapshot_hash: str
    policy_version: str
    tool_registry_version: str
    model_policy_version: str
    tool_policy_version: str
    budget_policy_version: str
    approval_policy_version: str
    data_classification_policy_ref: str
    redaction_policy_ref: str
    trace_policy_ref: str
```

Required carriers:
- `SideEffectJob`
- `ReviewJob`
- outbox rows
- eval samples
- model calls
- tool calls
- cron/review jobs
- async dispatch envelopes

Existing `policy_version` fields must migrate to `policy_snapshot_ref` or remain only as a redundant denormalized index.

> **2026-10-07 PLAN_70 개정.** 위 carrier 목록의 `ReviewJob` 데이터클래스(`src/domain/interfaces/ports/eval_automation.py`)는 `src/` 에서 만드는 곳이 없어 삭제했다. 같은 이름을 정의한 아래 Task 6 Step 3 의 코드 블록은 당시 설계 기록이며 현재 `src/` 에 없다. 필요하면 git 이력에서 복원한다.

### 4.6 PLAN_29 Observability Boundary

PLAN_27 does not own LangSmith project layout, hosted/self-host/off routing, exporter outage behavior, or purge workflow. Those are PLAN_29 concerns.

Runtime surfaces must nevertheless expose enough facts for PLAN_29:

- `trace_id`, future `span_id`, `parent_span_id`, and optional `traceparent`
- `run_id`, `session_id`, `tenant_id`, `store_id`, actor facts
- monotonic `event_seq`
- `policy_snapshot_hash`
- `redaction_policy_ref`, `trace_policy_ref`, `retention_class`
- `payload_ref` and `payload_ref_acl`
- cost/eval refs when present

These facts must travel through runtime transitions, model calls, tool calls, checkpoint events, outbox jobs, review jobs, eval jobs, and subagent spans. The sink adapter may transform them into LangSmith/OTel attributes, but must not invent missing privacy decisions after the fact.

---

## 5. Task Plan
> Historical task checklist: current live status is this header + `PLAN_00 §1.1` / `PLAN_25` current pointer. Legacy unchecked boxes and embedded RED stubs are not active `awaiting_impl` unless current tests carry the marker.

### Task 0: Canonical Runtime Contract Parity

**Purpose:** SPEC, PLAN_01, PLAN_27, `src/domain/interfaces/ports.py`, TESTING.md가 같은 런타임 타입과 replay/audit 불변식을 말하게 한다. 이 Task는 구현 task가 아니라 Tasks 1~5의 선행 parity gate다.

**Canonical contracts to lock:**

| Contract | Required fields/invariants |
|---|---|
| `RuntimeIdentity` | tenant_id, store_id, actor_id, actor_role, session_id, thread_id, run_id, trace_id, event_id, idempotency_key, graph_version, prompt_version, agent_version, model_name, tool_registry_version, model_policy_version, policy_version, okf_commit_sha, ruleset_version, **auth_type, caller_actor_id** (PLAN_31 §8.2 [T10-F3·T11-F4]) |
| `PolicySnapshot` | tenant_id, snapshot_hash, policy_version, tool_registry_version, model_policy_version, tool_policy_version, budget_policy_version, approval_policy_version, allowed_tools, allowed_models, approval_thresholds, autonomy_limits, budget_caps, trace_retention_policy, data_classification_policy_ref, redaction_policy_ref, trace_policy_ref, provider_allowlist |
| `ToolDecision` | kind, reason, preview_ref, required_approval_role, audit_ref, rate_limit_key, sanitizer_policy_ref, output_schema_hash, degraded_reason |
| `RunTransition` | run_id, expected_version, expected_status, next_status, lease_owner, event_id, transition_reason, termination_reason, failure_class, checkpoint_ref |
| `KnowledgeContext` | OKF/RAG result trust_level, review_status, sensitivity, injection_policy, citation_ref, freshness/stale metadata |

> **2026-10-07 PLAN_70 개정.** 위 표의 `RunTransition`, `KnowledgeContext` 는 `src/` 소비자가 없어 `ports` 에서 삭제했다. 이 둘의 필드 일치 시험(`test_run_transition_matches_plan_27_task_0`, `test_runtime_value_objects_are_real_types` 안의 `KnowledgeContext` 단언)도 함께 삭제했다. `RuntimeIdentity`, `PolicySnapshot`, `ToolDecision` 은 그대로다. 삭제 이유와 대체 위치는 SPEC §3.0.2, §6.4.1 의 개정 문단에 있다.

**RED / parity checks:**

- [ ] `test/unit/domain/test_runtime_contracts.py`: SPEC/PLAN/ports parity for `RuntimeIdentity`, `PolicySnapshot`, `ToolCallEnvelope`, `ToolDecision`.
- [ ] `test/security/test_tool_gateway_policy.py`: `ToolDecision` must expose preview/audit/rate-limit/sanitizer evidence.
- [ ] `test/integration/test_okf_adapter.py` or follow-up RED: OKF search result exposes trust/citation/freshness/injection metadata. (PLAN_70 Phase 2에서 제거: 이 시험 파일은 지웠고 같은 계약은 `test/integration/test_okf_age_adapter.py` 가 맡는다)

**Gate:** Task 1~5 may start only after this parity checklist is accepted in PLAN_00/PLAN_25 P0 Gate Ledger.

### Task 1: SPEC §3 Durable Runtime State Machine

**Files:**
- Modify: `docs/specs/내가게매니저_제품SPEC_v1.0.md`
- Modify: `docs/plans/PLAN_01_foundation.md`
- Test: `test/integration/test_runtime_state_machine.py`

- [ ] **Step 1: Add failing RED test stub**

Create `test/integration/test_runtime_state_machine.py` with:

```python
import pytest

pytestmark = [pytest.mark.integration, pytest.mark.awaiting_impl]


def test_run_state_machine_rejects_illegal_transition():
    """created -> completed must be rejected without context/planning/running transitions."""
    raise NotImplementedError("RuntimeStateMachine must enforce allowed transitions with CAS")


def test_hitl_resume_nonce_is_consumed_once():
    """Duplicate resume for the same approval_request_id/resume_nonce must not re-enter the run."""
    raise NotImplementedError("Resume nonce must be unique and consumed exactly once")


def test_checkpoint_exists_before_and_after_tool_call():
    """Crash recovery requires checkpoints around every model/tool/interrupt/resume boundary."""
    raise NotImplementedError("Checkpointer must persist runtime boundary events")
```

- [ ] **Step 2: Update SPEC §3 graph**

Replace the high-level `persist`-after-loop interpretation with this sequence:

```text
ingress
  -> run.create_checkpoint
  -> context_load
  -> checkpoint(context_loaded)
  -> plan
  -> checkpoint(planned)
  -> agent_loop
       -> model.turn.before_checkpoint
       -> model.turn
       -> model.turn.after_checkpoint
       -> tool_request.before_checkpoint
       -> policy_gate
       -> tool_result.after_checkpoint
       -> interrupt_checkpoint | continue
  -> terminal_checkpoint
  -> finalize_projection
  -> review_job.enqueue(parent_run_id)
```

- [ ] **Step 3: Add durable state table**

Add this table to SPEC §3:

| State | Owner | Allowed next |
|---|---|---|
| `created` | API ingress | `context_loading`, `cancelled` |
| `context_loading` | RunSupervisor | `planning`, `failed`, `timed_out` |
| `planning` | RunSupervisor | `running`, `failed`, `budget_exhausted` |
| `running` | RunSupervisor | `waiting_approval`, `dispatching`, `completed`, `failed`, `timed_out`, `budget_exhausted`, `cancelling` |
| `waiting_approval` | ApprovalGate | `resuming`, `approval_rejected`, `cancelled`, `timed_out` |
| `resuming` | RunSupervisor | `running`, `dispatching`, `completed`, `failed` |
| `dispatching` | Outbox worker | `completed`, `failed` |
| terminal states | system | none |

> **2026-10-07 PLAN_70 개정.** `ApprovalGate` Protocol(`src/domain/interfaces/ports/state_runtime.py`)과 이를 쓰던 `src/application/tools/`(`propose_write`, `approve_request`, `reject_request`), `IdGen` 포트와 `UuidIdGen` 은 `src/` 호출처가 없어 삭제했다. 이 문서에서 `ApprovalGate` 라고 적힌 승인 대기 소유자는 이제 포트 이름이 아니라 역할 이름이며, 실제 승인과 거부는 `src/infrastructure/api/product_approvals.py`(제품 승인)와 `src/infrastructure/kernel/approval_resume.py`(실행 재개)가 소유한다.

#### PLAN_31 반영(proposed) — T11-F7: Double-texting 정책

§4.2 전이표에 아래 두 행을 추가한다. CAS만으로는 "실행 중 run에 동일 thread의 신규 입력"이 도착했을 때의 처리가 미결이다.

| 현재 상태 | 이벤트 | 기본 동작 | 비고 |
|---|---|---|---|
| `running` | 동일 `thread_id` 신규 입력 | `enqueue` — 입력을 thread 큐에 적재 후 현재 run 완료 시 처리 | `RuntimeControlKnobs.concurrent_input_policy='enqueue'`(기본) |
| `waiting_approval` | 동일 `thread_id` 신규 입력 | `reject` — 409 Conflict 반환, 승인 대기 중 추가 요청 불허 | 사이드이펙트 중복 방지 |

`RuntimeControlKnobs`에 `concurrent_input_policy: Literal['enqueue', 'reject', 'interrupt']` 필드를 둔다. Phase 1 기본값은 `'enqueue'`; `interrupt`는 현재 run 취소·재계획(barge-in) 경로로 별도 정책 검증 뒤 사용한다.

`[PLAN_31 T11-F7]`

#### PLAN_31 반영(proposed) — T11-F2: HITL approval timeout 및 worker slot 반납

현재 `waiting_approval` 전이에 timeout 경로(`timed_out`)는 있으나 아래 세 항목이 미결이다. PLAN_01 Phase 4 acceptance gate에 포함시킨다.

1. **`hitl_approval_timeout_ms` 명시** — `PolicySnapshot.approval_thresholds`에 `hitl_approval_timeout_ms` 키를 필수 항목으로 추가. 기본값 및 per-tenant override 경로 포함.
2. **worker slot 실제 반납 검증** — `interrupt(approval_request_id, resume_nonce)` 호출이 durable storage에 쓰고 **즉시 worker process slot을 반납**하는지 RED 테스트로 검증. "사용자가 3일 뒤 답해도 worker 고갈 없어야 한다"는 요구를 `test_runtime_state_machine.py`에 명시적 케이스로 추가.
3. **sweeper 주체 명시** — timeout 만료된 `waiting_approval` run을 `timed_out`으로 전이시키는 sweeper는 `RunSupervisor`의 cron job으로 지정. SPEC §3에 sweeper 책임 명시.

`[PLAN_31 T11-F2]`

#### PLAN_34 반영(proposed) — 배포 기질 제약: scheduler-driven 구동 + per-request timeout 경계

PLAN_34 배포 토폴로지(Cloud Run scale-to-zero + Cloud Scheduler `/tick`, [PLAN_34 §3.2·D34-2])는 **상시 in-process 러너를 가정하지 않는다.** 따라서 본 state machine은 "advance-and-yield"를 만족해야 한다:

1. **외부 tick 구동**: `RunSupervisor`/sweeper(T11-F2 timeout sweeper 포함)는 상시 루프가 아니라 **외부 Scheduler가 호출하는 `/tick` 패스 안에서** non-terminal run을 다음 checkpoint/interrupt까지만 진행시키고 반환한다. 한 tick은 run을 끝까지 끌지 않는다.
2. **tick 경계 불변식**: `resume_nonce`/CAS/`run_version`은 **tick 호출 간(프로세스 교체 포함) 불변**이어야 한다 — 한 run이 여러 tick·여러 컨테이너 인스턴스에 걸쳐 진행돼도 §4.2 전이가 정확히 1회만 적용. (claim/가시성 타임아웃은 [PLAN_34 §3.3])
3. **per-request timeout 해소**: 플랫폼 요청 타임아웃(Cloud Run 최대 60m)은 **한 tick**에만 적용되고 **한 run 전체**에는 적용되지 않는다. run은 checkpoint를 경유해 여러 tick에 걸쳐 진행되므로 `wall_clock_timeout`(PLAN_26 §3.2)은 플랫폼 한도와 독립적으로 run 수명을 제한한다. 단 한 tick이 플랫폼 한도를 넘지 않도록 tick당 claim 배치/진행량 상한을 둔다.
4. **RED 보강**: `test_runtime_state_machine.py`에 "동일 run을 두 tick(프로세스 교체 모사)에 걸쳐 진행해도 resume nonce 1회 소비·전이 1회"를 검증하는 케이스 추가.

`[PLAN_34 §2·§3.2·§3.5]`

- [ ] **Step 4: Update PLAN_01 Phase 4 acceptance**

Require:

- `graph_runs.status` transition table.
- `graph_steps.status` transition table.
- lease owner/expiry for worker-owned transitions.
- CAS updates for all non-terminal transitions.
- terminal state immutability.
- checkpoint rows around every runtime boundary.

- [ ] **Step 5: Verify docs**

Run:

```powershell
rg -n "Durable Run State Machine|finalize_projection|resume_nonce|run_version|lease_owner" docs/specs docs/plans
```

Expected: matching references in SPEC and PLAN_01.

---

### Task 2: All-Tool ToolPolicyGateway Boundary

**Files:**
- Modify: `docs/specs/내가게매니저_제품SPEC_v1.0.md`
- Modify: `docs/plans/PLAN_01_foundation.md`
- Modify: `docs/plans/PLAN_02_drivers.md`
- Test: `test/security/test_tool_gateway_policy.py`

- [ ] **Step 1: Add failing RED test stub**

Create `test/security/test_tool_gateway_policy.py` with:

```python
import pytest

pytestmark = [pytest.mark.security, pytest.mark.awaiting_impl]


@pytest.mark.parametrize(
    "tool_name",
    ["okf_search", "okf_view", "state_query", "session_search", "grant_api_fetch", "schedule_draft_generate", "notify_send"],
)
def test_every_tool_call_requires_policy_gateway(tool_name):
    """Every R0-R4 tool must produce ToolCallEnvelope and pass ToolPolicyGateway."""
    raise NotImplementedError(f"{tool_name} must be denied if gateway is bypassed")


def test_gateway_records_result_for_read_tool():
    """R0/R1 read tools still require schema validation, tenant policy, output sanitization, and audit."""
    raise NotImplementedError("Read tool result must call ToolPolicyGateway.record_result")
```

- [ ] **Step 2: Update SPEC §3.2 graph**

Replace the write-only `gate` row with:

| Node | Responsibility | Note |
|---|---|---|
| `policy_gate` | 모든 `ToolCallEnvelope`을 `ToolPolicyGateway`로 검사 | R0/R1 read도 schema, tenant policy, permission, rate limit, output sanitization, audit 적용 |
| `tool_execute` | `EXECUTE_SYNC` 결정만 adapter 실행 | 직접 adapter 호출 금지 |
| `approval_interrupt` | `STAGE_AND_INTERRUPT`/R3/R4 decision을 `approval_request`로 저장하고 interrupt | side effect 실행 금지 |
| `outbox_enqueue` | 승인된 R3/R4 action을 atomic outbox row로 등록 | worker만 외부 side effect 실행 |

- [ ] **Step 3: Add ToolCallEnvelope contract**

```python
@dataclass(frozen=True)
class ToolCallEnvelope:
    tool_call_id: str
    identity: RuntimeIdentity
    tool_name: str
    category: Literal["context", "driver", "domain", "read", "propose", "commit", "notify"]
    action_risk_tier: ActionRiskTier
    args_schema_ref: str
    arguments: Mapping[str, Any]
    idempotency_key: str
    policy_version: str
    input_schema_hash: str | None = None
    input_payload_ref: str | None = None
    requested_at: str | None = None
```

#### PLAN_31 반영(proposed) — T0-3 / T2-F6: `category='notify'` 보정

`ToolCallEnvelope.category` Literal에 `'notify'`를 추가한다. Task 2 Step 1의 RED 테스트(`notify_send`)가 이미 gateway 경유를 요구하지만 현재 Literal에 해당 값이 없어 타입 계약과 테스트가 불일치한다.

```python
category: Literal["context", "driver", "domain", "read", "propose", "commit", "notify"]
```

적용 규칙:
- `NotifyPort.send()`는 반드시 `category='notify'`로 `ToolCallEnvelope`을 생성하고 `ToolPolicyGateway.authorize()`를 경유한다.
- 인앱 알림(`R2`)은 `EXECUTE_SYNC` 결정 시 adapter 실행.
- 카카오 알림톡(`R3`)은 `STAGE_AND_INTERRUPT` 또는 `ENQUEUE_OUTBOX_AFTER_APPROVAL` 결정 시에만 외부 발송.
- gateway를 우회한 직접 `NotifyPort` 호출은 audit 불가 — 허용하지 않는다.

`[PLAN_31 T0-3 / T2-F6]`

- [ ] **Step 4: Update PLAN_02 driver rule**

Replace "driver call은 정책 결과와 audit에 연결" with:

```text
모든 driver call은 provider adapter를 직접 호출하지 않는다.
Application use case는 `ToolCallEnvelope(category="driver")`를 만들고,
`ToolPolicyGateway.authorize()`가 `EXECUTE_SYNC` 또는 `DEGRADE`를 반환한 경우에만 adapter를 호출한다.
```

- [ ] **Step 5: Verify docs**

Run:

```powershell
rg -n "ToolCallEnvelope|policy_gate|EXECUTE_SYNC|STAGE_AND_INTERRUPT|record_result" docs/specs docs/plans
```

Expected: SPEC §3/§4 and PLAN_01/02 all reference the common boundary.

---

### Task 3: Approval And Outbox Atomicity

**Files:**
- Modify: `docs/specs/내가게매니저_제품SPEC_v1.0.md`
- Modify: `docs/plans/PLAN_01_foundation.md`
- Test: `test/integration/test_approval_outbox_atomicity.py`

- [ ] **Step 1: Add failing RED test stub**

Create `test/integration/test_approval_outbox_atomicity.py` with:

```python
import pytest

pytestmark = [pytest.mark.integration, pytest.mark.awaiting_impl]


def test_approve_and_outbox_enqueue_are_one_transaction():
    """Approved R3/R4 request must atomically create exactly one outbox row."""
    raise NotImplementedError("approval_requests approved transition and outbox insert must be atomic")


def test_duplicate_resume_cannot_enqueue_second_job():
    """Duplicate HITL resume payload must not create another outbox row."""
    raise NotImplementedError("graph_resumes.approval_request_id must be unique/consumed once")


def test_idempotency_key_unique_per_tenant():
    """Same tenant/idempotency_key must enqueue once; different tenants are isolated."""
    raise NotImplementedError("outbox must enforce UNIQUE(tenant_id, idempotency_key)")
```

- [ ] **Step 2: Add schema contract to SPEC §7.1**

```sql
CREATE TABLE approval_requests (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  run_id uuid NOT NULL,
  tool_call_id uuid NOT NULL,
  requester_actor_id uuid NOT NULL,
  required_role text NOT NULL,
  action_risk_tier text NOT NULL CHECK (action_risk_tier IN ('R2','R3','R4')),
  target_kind text NOT NULL,
  target_id text NOT NULL,
  action_hash text NOT NULL,
  preview_hash text NOT NULL,
  idempotency_key text NOT NULL,
  status text NOT NULL CHECK (status IN ('pending','approved','rejected','expired','cancelled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  decided_by uuid,
  UNIQUE (tenant_id, idempotency_key),
  UNIQUE (tenant_id, target_kind, target_id, action_hash)
);

CREATE TABLE graph_resumes (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  run_id uuid NOT NULL,
  approval_request_id uuid NOT NULL REFERENCES approval_requests(id),
  resume_nonce text NOT NULL,
  consumed_at timestamptz,
  UNIQUE (tenant_id, approval_request_id),
  UNIQUE (tenant_id, resume_nonce)
);

CREATE TABLE outbox (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  approval_request_id uuid REFERENCES approval_requests(id),
  idempotency_key text NOT NULL,
  job_type text NOT NULL,
  payload_ref text NOT NULL,
  status text NOT NULL CHECK (status IN ('pending','leased','dispatched','failed','dead_letter')),
  attempts int NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key),
  UNIQUE (approval_request_id)
);
```

- [ ] **Step 3: Add lifecycle**

```text
policy_gate validates
  -> dry_run_preview persisted
  -> approval_request(pending) + pending_write(staged) in one transaction
  -> LangGraph interrupt(approval_request_id, resume_nonce)
  -> admin API CAS pending -> approved/rejected
  -> approved transaction inserts exactly one outbox row
  -> graph resumes with decision + outbox_id only
  -> worker dispatches idempotently
```

- [ ] **Step 4: Clarify exactly-once semantics**

Add:

```text
Exactly-once means exactly-once enqueue inside our database boundary.
External delivery remains at-least-once and must be protected by provider idempotency key or driver_calls dedupe.
```

#### PLAN_34 반영(proposed) — DB-as-queue claim과 outbox dispatch 정합

PLAN_34는 브로커 없이 **Postgres `run queue` + `FOR UPDATE SKIP LOCKED`** 로 run을 claim한다([PLAN_34 §3.3·D34-3]). 이 dispatch-side 메커니즘은 본 Task의 outbox lease(`status IN ('pending','leased',…)`)와 **동일 정합 규칙**을 따른다:

1. **claim 멱등**: 동시 `/tick`/인스턴스가 같은 run을 잡지 않음(`SKIP LOCKED`). 가시성 타임아웃으로 claim 회수 시에도 재진행은 **CS-2 + outbox `UNIQUE(tenant_id, idempotency_key)`/`UNIQUE(approval_request_id)`** 가 중복 외부 발송을 no-op으로 만든다 — claim 회수는 외부효과 at-most-once를 깨지 않는다.
2. **경계 명시**: run queue claim(구동)과 outbox enqueue/dispatch(외부효과)는 별개 표면이다. claim은 "누가 이 run을 진행하나", outbox는 "외부효과가 정확히 1회 나가나"를 보장. PLAN_34는 claim *배선*만 소유하고 outbox atomicity 계약은 본 Task가 소유한다([PLAN_34 §0.2]).
3. **RED 보강**: `test_approval_outbox_atomicity.py`에 "가시성 타임아웃 후 다른 인스턴스가 같은 run을 claim·resume해도 outbox 행은 1개"를 검증하는 케이스 추가(CS-2 정합).

`[PLAN_34 §3.3]`

- [ ] **Step 5: Verify docs**

Run:

```powershell
rg -n "approval_requests|graph_resumes|resume_nonce|Exactly-once|UNIQUE \\(tenant_id, idempotency_key\\)" docs/specs docs/plans
```

Expected: SPEC §7 and PLAN_01 Phase 5/6 include all terms.

---

### Task 4: ModelGateway And Policy Snapshot Contracts

**Files:**
- Modify: `src/domain/interfaces/ports.py`
- Modify: `docs/specs/내가게매니저_제품SPEC_v1.0.md`
- Modify: `docs/plans/PLAN_01_foundation.md`
- Modify: `docs/plans/PLAN_06_crosscutting.md`
- Test: `test/security/test_model_gateway_privacy.py`
- Test: `test/unit/domain/test_runtime_contracts.py`

- [ ] **Step 1: Add failing RED test stub**

Create `test/security/test_model_gateway_privacy.py` with:

```python
import pytest

pytestmark = [pytest.mark.security, pytest.mark.awaiting_impl]


def test_model_call_requires_privacy_policy_decision():
    """No LLM/Vision provider call may happen without data_class, purpose, consent, redaction, and trace policy."""
    raise NotImplementedError("ModelGatewayPort must reject ModelRequest without PrivacyDecision")


def test_confidential_raw_payload_cannot_be_sent_to_provider():
    """Confidential+ data must be summarized/masked unless policy explicitly allows provider transfer."""
    raise NotImplementedError("ModelGatewayPort must enforce data classification policy")
```

#### PLAN_31 반영(proposed) — T0-5 / T6-F9: DCM privacy_decision fail-closed parametrize

위 RED stub에 아래 parametrize 케이스를 추가한다. data-classification 행(DCM)이 `ModelGatewayPort` 진입 검증에 바인딩되지 않으면 데이터가 허용되지 않은 provider로 전송될 수 있다.

```python
@pytest.mark.parametrize("dcm_id,expected_action", [
    ("DCM-003", "deny"),   # 직원 사진 — llm_allowed=deny
    ("DCM-006", "deny"),   # 고객 개인정보 원본 — provider 전송 금지
    ("DCM-007", "deny"),   # 외부 credential — runtime 유입 시 거부
])
def test_dcm_deny_rows_are_fail_closed_in_model_gateway(dcm_id, expected_action):
    """ModelGatewayPort must fail-closed (reject ModelRequest) when privacy_decision is missing
    or when the data class maps to llm_allowed=deny per data-classification matrix."""
    raise NotImplementedError(
        f"{dcm_id}: ModelGatewayPort must reject request with missing or deny privacy_decision"
    )


def test_missing_privacy_decision_is_fail_closed():
    """ModelRequest with no privacy_decision field must be rejected — never defaulted to allow."""
    raise NotImplementedError("ModelGatewayPort must treat absent privacy_decision as DENY")
```

`ModelRequest`에 `privacy_decision: PrivacyDecision | None` 필드 추가를 검토한다. `None`이면 gateway가 fail-closed(`DENY`) 처리. DCM 매트릭스의 `llm_allowed=deny` 행은 `PrivacyDecision.deny`로 변환되어 ModelGateway 진입부에서 차단.

`[PLAN_31 T0-5 / T6-F9]`

- [ ] **Step 2: Add port contracts**

Patch `src/domain/interfaces/ports.py` with typed runtime value objects and Protocols. Do not alias the gateway contract types to `Any`; the contract surface must expose the privacy, policy, and tool-envelope fields that tests can inspect.

```python
@dataclass(frozen=True)
class PolicySnapshot:
    tenant_id: str
    snapshot_hash: str
    policy_version: str
    tool_registry_version: str
    model_policy_version: str
    tool_policy_version: str
    budget_policy_version: str
    approval_policy_version: str
    data_classification_policy_ref: str
    redaction_policy_ref: str
    trace_policy_ref: str
    allowed_tools: Mapping[str, str] = field(default_factory=dict)
    allowed_models: tuple[str, ...] = ()
    approval_thresholds: Mapping[str, str] = field(default_factory=dict)
    autonomy_limits: Mapping[str, int] = field(default_factory=dict)
    budget_caps: Mapping[str, int] = field(default_factory=dict)
    trace_retention_policy: Mapping[str, str] = field(default_factory=dict)
    provider_allowlist: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    identity: RuntimeIdentity
    purpose: Literal["manual_check", "grant_match", "grant_draft", "schedule_explain", "support_reply", "eval"]
    data_class: Literal["public", "internal", "confidential", "restricted"]
    pii_categories: tuple[str, ...]
    consent_refs: tuple[str, ...]
    legal_basis: str
    redaction_profile: str
    trace_policy: Literal["metrics_only", "redacted_trace", "debug_trace", "eval_trace"]
    eval_sampling_policy: str
    retention_class: str
    provider_allowlist: tuple[str, ...]
    model_policy_version: str
    prompt_ref: str
    payload_refs: tuple[str, ...] = ()
    privacy_decision: PrivacyDecision | None = None
    raw_payload: Mapping[str, Any] = field(default_factory=dict)
    cache_profile: Literal["full", "prefix_only", "none"] = "none"


@dataclass(frozen=True)
class ToolCallEnvelope:
    tool_call_id: str
    identity: RuntimeIdentity
    tool_name: str
    category: Literal["context", "driver", "domain", "read", "propose", "commit", "notify"]
    action_risk_tier: ActionRiskTier
    args_schema_ref: str
    arguments: Mapping[str, Any]
    idempotency_key: str
    policy_version: str
    input_schema_hash: str | None = None
    input_payload_ref: str | None = None
    requested_at: str | None = None


@runtime_checkable
class PolicyProviderPort(Protocol):
    """Phase 1 static registry, Phase 2 control plane backing store."""

    def snapshot_for(self, identity: Any) -> PolicySnapshot: ...


@dataclass(frozen=True)
class EmbeddingResult:
    request_id: str
    decision: ModelDecision
    vector: tuple[float, ...] | None
    usage: ModelUsage
    reason: str | None = None


@runtime_checkable
class ModelGatewayPort(Protocol):
    """All LLM/Vision/embedding calls, including routing, privacy, redaction, trace/eval, and budget."""

    def complete(self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget) -> ModelResult: ...
    def classify(self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget) -> ModelResult: ...
    def embed(self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget) -> EmbeddingResult: ...


@runtime_checkable
class ToolPolicyGateway(Protocol):
    """All R0-R4 tool calls, including read/context/driver/domain/propose/commit."""

    def authorize(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> ToolDecision: ...
    def record_result(self, call_id: str, result: ToolResult) -> None: ...
```

- [ ] **Step 3: Specify ModelRequest fields in SPEC**

```python
@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    identity: RuntimeIdentity
    purpose: Literal["manual_check", "grant_match", "grant_draft", "schedule_explain", "support_reply", "eval"]
    data_class: Literal["public", "internal", "confidential", "restricted"]
    pii_categories: tuple[str, ...]
    consent_refs: tuple[str, ...]
    legal_basis: str
    redaction_profile: str
    trace_policy: Literal["metrics_only", "redacted_trace", "debug_trace", "eval_trace"]
    eval_sampling_policy: str
    retention_class: str
    provider_allowlist: tuple[str, ...]
    model_policy_version: str
    prompt_ref: str
    payload_refs: tuple[str, ...] = ()
    privacy_decision: PrivacyDecision | None = None
    raw_payload: Mapping[str, Any] = field(default_factory=dict)
    cache_profile: Literal["full", "prefix_only", "none"] = "none"
```

- [ ] **Step 4: Specify PolicySnapshot**

```python
@dataclass(frozen=True)
class PolicySnapshot:
    tenant_id: str
    snapshot_hash: str
    policy_version: str
    tool_registry_version: str
    model_policy_version: str
    tool_policy_version: str
    budget_policy_version: str
    approval_policy_version: str
    data_classification_policy_ref: str
    redaction_policy_ref: str
    trace_policy_ref: str
    allowed_tools: Mapping[str, str] = field(default_factory=dict)
    allowed_models: tuple[str, ...] = ()
    approval_thresholds: Mapping[str, str] = field(default_factory=dict)
    autonomy_limits: Mapping[str, int] = field(default_factory=dict)
    budget_caps: Mapping[str, int] = field(default_factory=dict)
    trace_retention_policy: Mapping[str, str] = field(default_factory=dict)
    provider_allowlist: tuple[str, ...] = ()
```

#### PLAN_31 반영(proposed) — T9-F3: Phase 1 static registry purpose별 provider_allowlist 기본값

현재 `PolicySnapshot.provider_allowlist`는 단일 tuple로 정의되어 있어 task-type별 라우팅이 불가능하다. Phase 1 static registry 수준에서 purpose별 기본값 테이블을 seed로 포함시킨다.

**Purpose별 provider_allowlist 기본값 (Phase 1 static seed):**

| `ModelRequest.purpose` | `provider_allowlist` 기본값 | 비고 |
|---|---|---|
| `"manual_check"` (EXE-01 Vision) | `('anthropic',)` | Vision capability — frontier 전용 |
| `"grant_match"` / `"grant_draft"` (MON-03) | `('anthropic', 'openai')` | 초안 품질 비교 평가 후 조정 가능 |
| `"schedule_explain"` (PEO-01) | `('anthropic',)` | 근로기준법 해석 — 결정론적 규칙 우선 |
| `"support_reply"` (MON-02) | `('anthropic',)` | 고객 응대 — 단일 provider로 일관성 유지 |
| `"eval"` | `('anthropic',)` | eval judge — frontier 고정 |

**Intersection 로직:** `ModelGatewayPort`는 (a) `ModelRequest.provider_allowlist`와 (b) `PolicySnapshot.provider_allowlist`의 **교집합**을 실제 허용 provider set으로 사용한다. 교집합이 공집합이면 `DENY`로 fail-closed.

```text
effective_providers = set(request.provider_allowlist) & set(policy.provider_allowlist)
if not effective_providers:
    raise ModelDenied("no allowed provider in intersection")
```

Phase 2에서 control plane UI가 이 seed 테이블을 per-tenant override로 대체할 수 있도록 `PolicyProviderPort.snapshot_for()` 계약은 유지한다.

`[PLAN_31 T9-F3]`

- [ ] **Step 5: Verify docs and port**

Run:

```powershell
rg -n "ModelGatewayPort|PolicyProviderPort|PolicySnapshot|data_class|redaction_profile|trace_policy" src docs test
```

Expected: `ports.py`, SPEC, PLAN_01, PLAN_06, tests all mention the contracts.

---

### Task 5: C5 GUC/JWT Canonical RLS Policy

**Files:**
- Modify: `docs/specs/내가게매니저_제품SPEC_v1.0.md`
- Modify: `docs/plans/PLAN_01_foundation.md`
- Modify: `docs/plans/PLAN_07_phase2.md`
- Modify: `docs/plans/PLAN_08_multitenant_ops.md`
- Test: `test/security/test_jwt_rls.py`

- [x] **Step 1: Choose Phase 1 path**

Decision applied in this execution: **Option A**.

| Option | Decision |
|---|---|
| A | Phase 1 forbids direct PostgREST/Supabase user data access to tenant-owned tables; backend GUC path only. JWT direct access starts in Phase 2. |
| B | Phase 1 supports both backend GUC and direct JWT path; SPEC SQL examples must use canonical helper. |

Option B remains the PLAN_08 direct-path expansion pattern if direct Supabase access becomes necessary.

- [ ] **Step 2: Add failing RED test stub**

Create `test/security/test_jwt_rls.py` with:

```python
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_01 Phase 2 C5 direct path disabled; PLAN_08 future JWT direct path"),
]


def test_phase1_direct_postgrest_jwt_path_is_disabled_fail_closed():
    """Phase 1 tenant-owned table access must reject direct JWT/PostgREST paths."""
    raise NotImplementedError("Phase 1 direct tenant table path must be disabled/fail-closed")


def test_missing_tenant_context_fails_closed():
    """No GUC and no JWT tenant claim must return no tenant rows."""
    raise NotImplementedError("RLS must fail closed without tenant scope")


def test_plan08_future_backend_guc_and_jwt_direct_path_select_same_tenant_only():
    """PLAN_08 only: when direct path is enabled, GUC and JWT must resolve the same tenant semantics."""
    raise NotImplementedError("PLAN_08 must validate canonical GUC/JWT tenant helper before direct path opens")
```

- [ ] **Step 3: If Option B, replace RLS examples**

```sql
CREATE FUNCTION app.current_tenant_id()
RETURNS uuid
LANGUAGE sql
STABLE
AS $$
  SELECT COALESCE(
    NULLIF(current_setting('app.tenant_id', true), '')::uuid,
    NULLIF(auth.jwt() ->> 'tenant_id', '')::uuid
  )
$$;

CREATE POLICY tenant_isolation ON sales
  FOR ALL
  USING      (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

CREATE POLICY tenant_or_global ON grants_catalog
  FOR SELECT
  USING (tenant_id = app.current_tenant_id() OR tenant_id IS NULL);
```

- [ ] **Step 4: If Option A, remove direct path promise from Phase 1**

Add:

```text
Phase 1 user data access is backend-mediated only. Direct PostgREST/Supabase access to tenant-owned tables is disabled until PLAN_08 Phase 1 introduces JWT claim tests and canonical RLS helper.
```

- [x] **Step 5: Update PLAN_07 wording**

Use this Phase 2 wording:

```text
JWT direct path를 강화한다. Backend worker/API path는 transaction-local GUC를 유지하며, 두 경로는 동일한 tenant source helper를 공유한다.
```

#### PLAN_34 반영(proposed) — 풀러 transaction mode에서 GUC는 트랜잭션-LOCAL 강제

PLAN_34 배포는 Supabase **커넥션 풀러(Supavisor/PgBouncer) transaction mode** 를 쓴다([PLAN_34 §3.6·Risk]). 이 모드에서 세션 레벨 `SET app.tenant_id = …`는 **커넥션이 풀로 반납될 때 다음 테넌트 요청에 새어** cross-tenant 누수를 만든다. Option A backend-mediated GUC 경로의 **운영 불변식**을 명문화한다:

1. **transaction-LOCAL GUC만**: tenant scope는 반드시 `set_config('app.tenant_id', <id>, true)`(LOCAL=true)로, **질의와 동일 트랜잭션 안에서** 설정한다. 세션 레벨 `SET`/`SET SESSION`(LOCAL=false)은 금지.
2. **트랜잭션 경계 = tenant 경계**: 한 트랜잭션은 한 테넌트만. 커밋/롤백 시 GUC가 자동 소멸하므로 풀 반납 후 잔존 0.
3. **RED 보강**: `test_jwt_rls.py`에 "풀 모사(동일 물리 커넥션 재사용)에서 트랜잭션 A(tenant1) 종료 후, tenant 컨텍스트 미설정 트랜잭션 B가 tenant1 행을 못 본다"는 **fail-closed** 케이스 추가 — `test_missing_tenant_context_fails_closed`의 풀러 변종.

> Option B(JWT direct path, PLAN_08 Phase 2)에서도 `auth.jwt()` claim은 요청 단위라 풀 누수가 없으나, backend GUC와 혼용 시 helper(`app.current_tenant_id()`)가 **트랜잭션-LOCAL GUC를 우선**하도록 고정한다.

> **checkpoint 테이블 RLS (decided D34-8, 검증 PLAN_34 A.11)**: LangGraph checkpoint 테이블에도 tenant 상태가 담기므로 본 T5 RLS 범위는 도메인 테이블 **+ checkpoint 테이블**을 포함한다. stock `PostgresSaver` 스키마는 tenant_id 컬럼 없이 `thread_id`로만 키잉하므로, RLS는 **tenant-prefixed `thread_id`**(`{tenant_id}:{run_id}`) + `split_part(thread_id,':',1)::uuid = app.current_tenant_id()` 정책으로 구현한다. checkpointer 연결은 풀러 prepared 충돌 때문에 session-mode/직결을 쓴다(테넌트 질의 풀러와 분리).

`[PLAN_34 §3.6]`

---

### Task 6: Async Identity Handoff And Version Freeze

> ✅ Status (2026-06-25): GREEN. `test/integration/test_async_identity_handoff.py` now carries executable tests without `awaiting_impl`; `SideEffectJob`/`ReviewJob` include `PolicySnapshotRef`, and replay version freeze fails closed with `version_unavailable`.

**Files:**
- Modify: `docs/specs/내가게매니저_제품SPEC_v1.0.md`
- Modify: `docs/plans/PLAN_01_foundation.md`
- Modify: `docs/plans/PLAN_06_crosscutting.md`
- Modify: `docs/plans/PLAN_11_eval_promotion.md`
- Test: `test/integration/test_async_identity_handoff.py`

- [x] **Step 1: Add failing RED test stub**

Original RED stub shape (now implemented in repo) for `test/integration/test_async_identity_handoff.py`:

```python
import pytest

pytestmark = [pytest.mark.integration, pytest.mark.awaiting_impl]


def test_outbox_job_carries_runtime_identity_and_policy_versions():
    """Workers must not dispatch with global/service-role-only identity."""
    raise NotImplementedError("SideEffectJob must include RuntimeIdentity and PolicySnapshot refs")


def test_review_job_cannot_reopen_parent_run():
    """Async review/eval failures must not mutate terminal parent run state."""
    raise NotImplementedError("ReviewJob must be separate child run")


def test_resume_replays_with_original_versions():
    """Resume/retry must use graph/prompt/model/tool/OKF/ruleset versions pinned at run creation."""
    raise NotImplementedError("Runtime replay must pin all version refs")
```

- [x] **Step 2: Define SideEffectJob**

```python
@dataclass(frozen=True)
class SideEffectJob:
    job_id: str
    identity: RuntimeIdentity
    proposer_actor_id: str
    approver_actor_id: str | None
    tool_call_id: str
    approval_request_id: str | None
    action_risk_tier: str
    policy_version: str
    policy_snapshot_ref: PolicySnapshotRef
    idempotency_key: str
    payload_ref: str
    target: str
    compensation_ref: str | None = None
```

- [x] **Step 3: Define ReviewJob**

```python
@dataclass(frozen=True)
class ReviewJob:
    review_run_id: str
    parent_run_id: str
    identity: RuntimeIdentity
    eval_dataset_ref: str
    trace_refs: tuple[str, ...]
    policy_version: str
    policy_snapshot_ref: PolicySnapshotRef
    status: Literal["pending", "running", "completed", "failed"]
```

> **2026-10-07 PLAN_70 개정.** 위 Step 3 의 `ReviewJob` 은 `src/` 에서 삭제했다(위 4.5 개정 문단 참조).

- [x] **Step 4: Add deterministic replay rule**

```text
Run replay, retry, resume, eval, and rollback MUST use the versions pinned in RuntimeIdentity at run creation:
graph_version, prompt_version, agent_version, tool_registry_version, model_policy_version, okf_commit_sha, ruleset_version, policy_version.
If a version is unavailable, the run fails closed with `failed` and `failure_class=version_unavailable`.
```

- [x] **Step 5: Verify docs**

Run:

```powershell
rg -n "SideEffectJob|ReviewJob|version_unavailable|deterministic replay|graph_version" docs src test
```

Expected: SPEC, PLAN_01/06/11 and tests contain the handoff/replay contract.

---

### Task 7: Subagent/VFS/Memory/Budget/Failure Lifecycle

> ✅ Status (2026-06-25): GREEN. `test/unit/kernel/test_subagent_runtime_manifest.py` verifies leaf R1 cap/write-tool approval, parent `BudgetLedger` debit, and VFS→OKF/State propose boundary.

> **2026-10-07 PLAN_70 개정.** 아래 Step 3의 `BudgetLedger`와 Step 4의 'leaf subagent default max tier is R1', 'write tools require explicit manifest entry and parent approval policy', 'all child model/tool calls debit parent `BudgetLedger`' 규칙을 코드로 재던 `authorize_subagent_tool`, `debit_parent_ledger`, `BudgetLedger` 포트(`src/domain/interfaces/ports/state_runtime.py`)는 `src/` 호출처가 없어 삭제했고, 이를 재던 `test_subagent_runtime_manifest.py`의 두 시험(`test_leaf_subagent_cannot_receive_write_tools`, `test_subagent_budget_debits_parent_ledger`)도 함께 지웠다. 위 GREEN 표기는 이 규칙들에 대해서는 더 이상 사실이 아니다. 남은 것은 VFS→OKF/State propose 경계(`plan_memory_egress`)와 `FailureEnvelope`다. 실제 하위 작업(MON-03 dossier child)이 부모 run의 identity, 정책, 예산 한도에 묶이는 것과 `tools=[]`로 생성되는 것은 `test/security/test_run_context_authority.py`가 지킨다. `max_subagents`는 정책에서 복원되지만 집행 코드가 없다(열린 항목).

**Files:**
- Modify: `docs/specs/내가게매니저_제품SPEC_v1.0.md`
- Modify: `docs/plans/PLAN_01_foundation.md`
- Test: `test/unit/kernel/test_subagent_runtime_manifest.py`

- [x] **Step 1: Add failing RED test stub**

Original RED stub shape (now implemented in repo) for `test/unit/kernel/test_subagent_runtime_manifest.py`:

```python
import pytest

pytestmark = [pytest.mark.awaiting_impl]


def test_leaf_subagent_cannot_receive_write_tools():
    """Leaf subagents must have max ActionRiskTier R1 unless explicitly approved."""
    raise NotImplementedError("SubagentRuntimeManifest must cap tools and risk tier")


def test_subagent_budget_debits_parent_ledger():
    """Nested model/tool calls must consume parent run budget."""
    raise NotImplementedError("BudgetLedger must track child subagent usage")


def test_vfs_cannot_become_okf_without_proposal_approval():
    """Runtime VFS/memory may not persist into OKF/State except via propose->approval."""
    raise NotImplementedError("VFS persistence boundary must be enforced")
```

- [x] **Step 2: Define SubagentRuntimeManifest**

```python
@dataclass(frozen=True)
class SubagentRuntimeManifest:
    subagent_id: str
    parent_run_id: str
    parent_step_id: str
    identity: RuntimeIdentity
    description: str
    allowed_tools: list[str]
    max_action_risk_tier: str
    vfs_root: str
    memory_write_policy: Literal["never", "propose_only"]
    compaction_redaction_profile: str
    budget_slice_ref: str
    input_schema_ref: str
    output_schema_ref: str
    execution_mode: Literal["inline", "async"] = "inline"
    retention_policy: Literal["delete_on_terminal", "archive_30d", "archive_policy_ref"] = "delete_on_terminal"
```

- [x] **Step 3: Define BudgetLedger and FailureEnvelope**

```python
@dataclass
class BudgetLedger:
    run_id: str
    max_turns: int
    step_budget: int
    token_budget: int
    wall_clock_deadline: datetime
    per_tool_timeout_ms: int


@dataclass(frozen=True)
class FailureEnvelope:
    failure_class: Literal["provider_error", "tool_error", "policy_denied", "timeout", "budget_exhausted", "version_unavailable"]
    retryable: bool
    retry_count: int
    degraded_mode: bool
    child_run_id: str | None
    termination_candidate: str | None
```

- [x] **Step 4: Add lifecycle rules**

- leaf subagent default max tier is R1.
- write tools require explicit manifest entry and parent approval policy.
- VFS root is `tenant/{tenant_id}/run/{run_id}/subagent/{subagent_id}`.
- VFS is deleted or archived on terminal state.
- VFS/agent memory becomes OKF/State only via propose tool and approval.
- all child model/tool calls debit parent `BudgetLedger`.
- child failure rolls up as `FailureEnvelope`.

#### PLAN_31 [T3] proposed extension — SubagentRuntimeManifest 확장 후보 (✅ 채택 완료)

> ~~canonical `SubagentRuntimeManifest`(Step 2)는 **변경하지 않는다**. 아래 필드는 팀 트리아지 후 채택 시 Step 2 dataclass에 병합한다.~~ **✅ 2026-06-19 채택·materialize 완료 [PLAN_31 §8.1]**: 아래 5필드가 `src/domain/interfaces/ports.py`의 `SubagentRuntimeManifest`에 병합되었다(`execution_mode`/`retention_policy`는 Literal, 기본값 `inline`/`delete_on_terminal`). `test/unit/domain/test_runtime_contracts.py::test_subagent_lifecycle_contracts_match_plan_27_task_7`가 15필드 + Literal 허용값을 검증(GREEN). 잔여 확인사항(async dispatch 지원, schema hash 규약 통일)은 구현 착수 시 처리.

| 후보 필드 | 타입 | 근거 finding | 목적 |
|---|---|---|---|
| `description: str` | `str` | `[PLAN_31 T3-F4]` | parent→subagent 라우팅 계약을 자유텍스트에서 typed 설명으로 격상. orchestrator가 description 기반으로 manifest 선택 가능 |
| `input_schema_ref: str` | `str` | `[PLAN_31 T3-F5]` | parent가 subagent에 전달하는 입력 구조를 schema hash로 고정 — 자유 dict 전달 금지 |
| `output_schema_ref: str` | `str` | `[PLAN_31 T3-F5]` | subagent가 반환하는 구조화 출력 계약. parent↔subagent 경계를 비정형 텍스트가 아닌 schema 계약으로 강제 |
| `execution_mode: Literal['inline', 'async']` | `Literal` | `[PLAN_31 T3-F3]` | `inline` = 현재 구현(동기 호출). `async` = fire-and-steer 패턴(현재 미지원, Phase 2 후보). 착수 시 `inline`만 허용하고, `async` 요청은 `SubagentModeUnsupported` 에러로 fail-closed |
| `retention_policy: Literal['delete_on_terminal', 'archive_30d', 'archive_policy_ref']` | `Literal` | `[PLAN_31 T4-F6]` | VFS terminal 처리 방침 명시. 현재 Step 4 규칙("VFS is deleted or archived on terminal state")을 manifest 수준에서 타입으로 강제 |

채택 결정 전 확인 사항:
- `execution_mode='async'`는 LangGraph async dispatch 지원 여부 확인 필요(공식 docs 캐싱 필수, CH-17/18/19 패턴 참조이며 normative API 아님).
- `input/output_schema_ref`는 PLAN_28 PolicySnapshotRef의 schema hash 규약과 통일 여부 조율.

`[PLAN_31 T3-F3 / T3-F4 / T3-F5 / T4-F6]`

---

### Task 8: Capability Sequence Reconciliation

**Files:**
- Modify: `docs/specs/내가게매니저_제품SPEC_v1.0.md`
- Modify: `docs/plans/PLAN_03_cap_EXE-01.md`
- Modify: `docs/plans/PLAN_04_cap_MON-03.md`
- Modify: `docs/plans/PLAN_05_cap_PEO-01.md`

- [ ] **Step 1: PEO-01 split draft vs confirm**

Update SPEC domain tools:

| tool | 도메인 | 자율성/Risk | 반환 |
|---|---|---|---|
| `schedule_draft_generate` | 인력 | L1 / R2 | Shift[] draft |
| `schedule_confirm` | 인력 | L2 / R3, store_mgr+ approval | committed Shift[] + outbox notify |

- [ ] **Step 2: MON-03 source registry**

Add to PLAN_04:

| Source | Role | Cadence | Fallback |
|---|---|---|---|
| 기업마당 Bizinfo API | primary | daily cron | retry/backoff, stale cache if fresh enough |
| K-Startup API | secondary | daily cron | used when Bizinfo unavailable or category missing |
| 지자체/소진공 crawl | supplemental | monthly crawl | low-confidence, draft requires source warning |

Add rule:

```text
If all sources are stale beyond TTL or confidence < threshold, `grant_draft` is blocked and the run returns degraded-mode recommendation only.
```

- [ ] **Step 3: EXE-01 reorder boundary**

Add one of:

```text
EXE-01 non-goal: photo/manual check does not create reorder proposals. Reorder belongs to EXE-02.
```

or:

```text
Phase 2 bridge: ManualCheck(stock_low) may emit `order_recommend` R2 proposal only through EXE-02 inventory/POS contract.
```

Recommended: non-goal for Phase 1.

---

### Task 9: Test Harness And Index Synchronization

**Files:**
- Modify: `TESTING.md`
- Modify: `docs/plans/PLAN_00_index.md`
- Modify: `test/harness/test_harness_selfcheck.py`

- [ ] **Step 1: Update TESTING.md mapping**

Add PLAN_27 rows:

| PLAN_27 Area | Test |
|---|---|
| durable runtime state machine | `test/integration/test_runtime_state_machine.py` |
| all-tool gateway | `test/security/test_tool_gateway_policy.py` |
| model privacy gateway | `test/security/test_model_gateway_privacy.py` |
| C5 GUC/JWT | `test/security/test_jwt_rls.py` |
| approval/outbox atomicity | `test/integration/test_approval_outbox_atomicity.py` |
| async identity handoff | `test/integration/test_async_identity_handoff.py` |
| subagent runtime manifest | `test/unit/kernel/test_subagent_runtime_manifest.py` |

- [ ] **Step 2: Update self-check expectations**

Extend contract self-check so it expects:

- `ModelGatewayPort`
- `ToolPolicyGateway`
- `PolicyProviderPort`
- `RuntimeIdentity`
- `RuntimeControlKnobs`
- `ActionRiskTier`

- [ ] **Step 3: Update PLAN_00 index**

Add PLAN_27 after PLAN_26:

```markdown
| **PLAN_27_agent_runtime_orchestration_contract.md** | Agent runtime/orchestration correction plan. Durable run state machine, all-tool gateway boundary, approval/outbox atomicity, ModelGateway privacy contract, policy snapshot, C5 RLS consistency, async identity handoff, subagent lifecycle | §3·§4·§5·§7·§15·§16·§18 + PLAN_26 후속 검증 | 01,02,06,07,08,11,26 | P0 보정 |
```

- [ ] **Step 4: Verify plan references**

Run:

```powershell
rg -n "PLAN_27|RuntimeStateMachine|ToolCallEnvelope|PolicySnapshot|ModelGatewayPort|ToolPolicyGateway" docs TESTING.md src test
```

Expected: PLAN_00, PLAN_27, TESTING, ports, and RED stubs are all referenced.

---

## 6. Execution Order

0. Task 0: Canonical runtime contract parity.
1. Task 1: Durable runtime state machine.
2. Task 2: All-tool gateway boundary.
3. Task 3: Approval/outbox atomicity.
4. Task 4: ModelGateway + PolicySnapshot contracts.
5. Task 5: C5 RLS consistency.
6. Task 6: Async identity handoff + deterministic replay.
7. Task 7: Subagent/VFS/budget/failure lifecycle.
8. Task 8: Capability sequence reconciliation.
9. Task 9: Harness/index synchronization.

Do not start capability implementation until Tasks 0-5 are reflected in SPEC/PLAN/ports/tests and recorded in PLAN_25 P0 Gate Ledger.

---

## 7. Acceptance Gates

- [ ] `rg -n "write tool 호출 시.*ToolPolicyGateway" docs/specs docs/plans` returns no active normative text that limits gateway to write tools only.
- [ ] `src/domain/interfaces/ports.py` contains `ModelGatewayPort`, `ToolPolicyGateway`, and `PolicyProviderPort`.
- [ ] SPEC/PLAN/ports/tests share the same canonical `RuntimeIdentity`, `PolicySnapshot`, `ToolDecision`, and OKF/RAG context fields.
- [ ] SPEC contains a durable run state transition table and checkpoint boundary list.
- [ ] SPEC contains approval/outbox DDL with uniqueness and resume nonce constraints.
- [ ] SPEC/PLAN choose a single C5 path: either backend-only Phase 1 or canonical GUC+JWT helper.
- [ ] PLAN_01 includes RED tests for all PLAN_27 runtime contracts.
- [ ] `TESTING.md` maps PLAN_27 tests.
- [ ] Capability docs no longer contradict runtime autonomy/action boundaries.

---

## 8. Self-Review

### Spec coverage

- Durable execution and HITL resume: covered by Tasks 1 and 3.
- All-tool policy enforcement: covered by Task 2.
- Model privacy and PII/trace restrictions: covered by Task 4.
- Tenant isolation C5: covered by Task 5.
- Async worker/eval/review handoff: covered by Task 6.
- Subagent/VFS/memory lifecycle: covered by Task 7.
- Capability sequence gaps: covered by Task 8.
- Test harness/readiness: covered by Task 9.

### Placeholder scan

No task uses "TBD", "TODO", "implement later", or unspecified "write tests" language. RED stubs intentionally raise `NotImplementedError` because this is a contract-first planning document; each stub includes the behavior it must later enforce.

### Type consistency

`RuntimeIdentity`, `PolicySnapshot`, `ToolCallEnvelope`, `SideEffectJob`, `ReviewJob`, `SubagentRuntimeManifest`, `BudgetLedger`, and `FailureEnvelope` are introduced before downstream tasks reference them.

---

## 9. Handoff

Plan complete and saved to `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`.

Execution options:

1. **Subagent-Driven (recommended)** — dispatch a fresh subagent per task, review between tasks, fast iteration.
2. **Inline Execution** — execute tasks in this session using executing-plans, batch execution with checkpoints.

---

## PLAN_33 EDD×Loop 반영 (2026-06-24)

> **성격(additive overlay 반영).** 본 섹션은 `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md` §4.4(PLAN_27 change-set, CS-1~6)를 PLAN_27에 흡수한 것이다. PLAN_33은 **advisory가 아닌 thin overlay**(채택 시 owning PLAN에 흡수될 때 효력) — EDD×Loop의 정지·외부강제·L0 순수성·HITL 최소화 **메커니즘 배선은 본 문서(PLAN_27)가 소유**하고, PLAN_33은 사유 *계약*과 배치 *규칙*만 가리킨다. 기존 §0~§9는 변경하지 않았다(이 섹션은 순수 추가). 충돌 시 위계는 SPEC/TESTING > ports.py > PLAN_27 순(§0 문서 충돌 위계).

### PLAN_27이 소유하는 메커니즘 의무 (EDD×Loop)

PLAN_33 §0 위임표가 아래를 PLAN_27 소유로 라우팅한다: **런타임 상태머신·정지 강제 배선·budget ledger·interrupt resume 안전성·deterministic replay·HITL 발생 결정(authorize→decision.kind)**. PLAN_33은 *정지 사유의 계약 추가*와 *배치 규칙*만 가지며, 강제는 본 문서가 한다.

| 영역 | PLAN_33 역할(계약/배치) | **PLAN_27 소유(메커니즘/배선)** |
|---|---|---|
| 무진전/오실레이션 정지 (갭①) | `TerminationReason` 사유 추가, 순수 도메인 감지 함수 `progress.detect_no_progress`(domain/services) | §4.2 전이표에 정지 사유 행 배선 + CAS terminal 전이 + `budget.py::evaluate_budget` 무진전/오실레이션 분기 |
| interrupt resume 재실행 안전성 | "side-effect는 interrupt 뒤 + outbox idempotency" 배치 규칙 | interrupt/resume/outbox atomicity 실제 배선(Task 3·§4.3), `graph_resumes.resume_nonce` 1회 소비 |
| deterministic replay | replay=재실행이라는 사실 명시 | model+seed+temperature 외부 핀 계약(Task 6 Step 4)·핀 불가 시 state/decision 비교 규칙 |
| HITL 최소화 (R3/R4만) | "비가역·고위험만 interrupt" 배치 규칙 | `ToolPolicyGateway.authorize()`의 `decision.kind` 결정(§4.3)·budget/autonomy 한도 강제 |
| budget ledger 진전 추적 | `max_no_progress_turns`·`max_repeated_tool_calls` knob 노출 제안 | `BudgetLedger`/`FailureEnvelope` 필드 확장·rollup 규칙(Task 7) |

> 소유권 경계: eval 임계·judge calibration·promotion·golden flywheel 메커니즘은 **PLAN_11** 소유, LangSmith/OTel sink·redaction·Run Rule REST는 **PLAN_29** 소유, readiness 게이트는 **PLAN_06** 소유다. 본 문서는 그것들을 재정의하지 않고 참조만 한다.

### CS-1 — 무진전/오실레이션 정지 조건 (NO_PROGRESS / STALLED)

현재 정지 강제(`budget.py::evaluate_budget`)는 turn/step/token/cost/wall-clock 5종 한도만 본다. L1 정지 3중(반복/무진전/예산) 중 **무진전·오실레이션 축이 없다**. PLAN_27이 이를 **코드로 강제**한다(외부강제 원칙: 종료/안전은 런타임이 강제하지 프롬프트가 아니다 — SPEC §5.1).

> **2026-10-07 PLAN_70 개정.** `budget.py::evaluate_budget`은 호출자(`capability_tick.py`, `kernel.py`의 `run_agent_loop`)가 PLAN_44 Phase 3에서 삭제된 뒤 `src/` 호출처가 없어 `budget.py`와 함께 삭제했다. 아래 CS-1~CS-5에서 `evaluate_budget`, `BudgetUsage`, `BudgetLedger`에 붙이기로 한 확장(`BudgetUsage` 진전 추적 필드, `evaluate_budget` 분기, `BudgetLedger` 필드)은 적용할 대상 코드가 사라졌다. 무진전 정지의 순수 판정 `progress.detect_no_progress`와 `TerminationReason.NO_PROGRESS`·`STALLED`는 그대로다.

> **2026-10-07 PLAN_70 개정.** 위 개정 문단의 '`progress.detect_no_progress`와 `TerminationReason.NO_PROGRESS`·`STALLED`는 그대로다'는 이 문단으로 정정한다. `progress.detect_no_progress`와 `ProgressSignal`(`src/domain/services/progress.py`)은 호출처(`kernel.py`, `capability_tick.py`)가 PLAN_44 Phase 3에서 삭제된 뒤 `src/` 호출처가 없어 삭제했다. 남는 것은 사유 값 `TerminationReason.NO_PROGRESS`·`STALLED`뿐이며, 아래 CS-1~CS-6이 전제하는 무진전/오실레이션 순수 판정 함수와 그 시험(`test/unit/domain/test_progress.py`, `test/integration/test_runtime_state_machine.py::test_no_progress_detection_terminates_run`)은 현재 코드에 없다. 이 정지 조건을 코드로 강제하려면 판정 함수를 새로 만들어야 한다.

- **정지 사유 입력(계약, ports.py 단일 vocabulary)**: 순수 도메인 함수 `progress.detect_no_progress(history, *, max_repeats, oscillation_window)`가 산출하는 사유를 받는다.
  - `NO_PROGRESS = "no_progress"` — 연속 N턴 동안 run state의 진전 서명(progress signature)이 동일하거나 도구 결과가 동일 에러로 반복.
  - `STALLED = "stalled"` — 동일 `(tool_name, args_schema_hash, input_payload_ref)` 호출이 임계 이상 사이클로 반복(오실레이션).
- **fingerprint 규약**: progress signature = `hash(run_state_projection_subset)` — model raw text 제외, 결정 가능한 상태 부분집합(도구선택·승인상태·step 카운터 등 구조화 필드)만. raw text 비교 금지(replay는 캐시 재생이 아니라 노드 재실행이므로 — §5 정정표). 구체 필드 목록은 PLAN_01 P4 Kernel 스켈레톤 착수 시 확정(반영맵 §8 Q11).
- **budget ledger 확장(PLAN_27 소유 유지)**: `BudgetUsage`에 진전 추적 필드 추가, `evaluate_budget`에 분기 추가, 미배선 `TimeoutPolicy.idle_timeout_ms` 배선.

```text
progress signature = hash(run_state_projection_subset)  # 결정 가능한 상태 부분집합만
rules (evaluate_budget 확장):
  - if idle_timeout_ms and elapsed_since_last_progress_ms >= idle_timeout_ms: TIMED_OUT  # 스트리밍/IO hang
  - if no_progress_turns >= max_no_progress_turns:            NO_PROGRESS
  - if repeated_tool_signature_count >= max_repeated_tool_calls: STALLED
```

- **RuntimeControlKnobs 신규 knob(단일 PR 동기화 대상)**: `max_no_progress_turns: int = 0`(0=무제한), `max_repeated_tool_calls: int = 0`.
- **maker≠checker**: 무진전/오실레이션 판정은 maker(agent loop) **외부**의 결정론적 ledger 함수가 수행한다(self-judge 금지).
- **LangGraph recursion_limit과 별개**: `recursion_limit`(GraphRecursionError)은 graph 슈퍼스텝 상한일 뿐 의미적 무진전을 모른다. NO_PROGRESS/STALLED는 우리 도메인 enum이며 외부 의존 0이다.

> ✅ **Q1 확정(2026-06-25)**: `TerminationReason`은 `NO_PROGRESS` + `STALLED` 2종을 채택한다. ports.py가 단일 vocabulary 권위이며, SPEC도 동일 vocabulary로 동기화되었다. `failure_subreason`은 관측 보조 필드일 뿐 판정 vocabulary가 아니다.

### CS-2 — interrupt 노드 resume 재실행 안전성 (side-effect 배치 + outbox)

**라이브 검증된 불변식**: `interrupt()` + `Command(resume=)`로 재개하면 interrupt를 포함한 노드는 **resume 시 처음부터 재실행**된다. interrupt 호출 *앞*의 모든 side-effect는 resume마다 중복 실행된다.

명문 규칙(런타임 계약, 외부강제):

1. **L0 step 순수성**: plan→execute→verify의 L0 step 본문은 외부 부수효과 0. 외부 쓰기는 L0 안에서 직접 일어나지 않는다.
2. **side-effect는 interrupt 뒤에만**: 모든 외부 쓰기(notify/commit/driver write)는 `interrupt()` 호출 **뒤** 분기에서만. interrupt 앞은 멱등 재실행 가능한 순수 준비(envelope 생성·preview 산출·`approval_request` staging)만.
3. **idempotency-guard = outbox**: 실제 외부 발송은 `outbox` 행(§7.1 `UNIQUE(tenant_id, idempotency_key)` + `UNIQUE(approval_request_id)`)으로만. resume 재실행해도 outbox insert는 unique 제약으로 1회만. `graph_resumes.resume_nonce`가 재진입을 1회로 제한.
4. **§4.2 Rules 보강(추가 명문)**: *"Side-effects MUST NOT precede the interrupt within a node; all external writes are gated by an outbox row whose uniqueness key (idempotency_key / approval_request_id) makes resume re-execution a no-op."*

- **status 권위(혼용 금지)**: `status=interrupted` 마커는 LangGraph Server 전용이므로, OSS in-process에서는 `graph_runs.status='waiting_approval'`이 권위다.
- **trace 유지 위임**: HITL resume 동안 동일 trace 유지(`tracing_context(parent=...)`)는 **PLAN_29** 책임. 본 문서는 동일 `thread_id`/`run_id`를 join key로 보존하는 것만 보장한다(§4.6 PLAN_29 Observability Boundary와 정합).

### CS-3 — deterministic replay = 재실행 → model+seed+temp 외부 핀

**라이브 검증**: replay는 저장된 출력 재생이 아니라 **노드 재실행**(`get_state_history`/`get_state`/`update_state`로 특정 checkpoint부터 re-execute; 캐시 재생 아님). 모델 호출이 끼면 버전만 핀해도 출력이 비결정적이다. → Task 6 Step 4 "deterministic replay rule"을 아래로 보강한다(기존 version pin 규칙에 sampling envelope 핀 추가).

```text
Replay re-executes nodes from a checkpoint; it does NOT replay cached outputs.
Therefore deterministic replay of any node that issues a model call additionally
REQUIRES pinning the sampling envelope on ModelRequest/RuntimeIdentity:
  - model_name (이미 RuntimeIdentity.model_name 존재)
  - seed
  - temperature (and top_p if used)
If seed/temperature are not pinnable for the provider, the run is NOT byte-deterministic;
replay/eval comparison MUST then compare state/decision categories
(예: 승인여부·도구선택·TerminationReason) — NOT raw model text.
```

- **ports.py 영향(단일 PR 동기화 후보, 반영맵 §8 Q12)**: `ModelRequest`에 `seed: int | None`, `temperature: float | None`(또는 `sampling_ref: str`) 핀 가능 필드 추가 검토. provider별 seed 지원 편차로 `PolicySnapshot`이 핀 가능 여부를 알아야 할 수 있다.
- **eval 경계(소유권)**: "핀 불가 시 raw text 아닌 state/decision 카테고리 비교"는 L2 golden 비교 *방식*에 대한 런타임 제약 명시일 뿐, eval 비교 로직·임계값·judge는 **PLAN_11** 소유다. LangSmith `LANGSMITH_TEST_CACHE`(L2 CI 테스트 hosts 캐시)는 graph replay와 별개다(혼동 금지 — §5 정정표).

### CS-4 — HITL 최소화 배치 규칙 (비가역·고위험만 interrupt)

HITL Gate(인간)는 **최소화 대상**(리소스 최대). interrupt는 비가역·고위험 외부 부수효과에만 건다. *발생 결정*(authorize→`decision.kind`)은 §4.3 `ToolPolicyGateway`가 소유한다(본 문서). "eval 신뢰도↑→promotion 승급→HITL 점진 제거"의 **메커니즘은 PLAN_11** 소유이고, 여기서는 *배치 규칙*만 명문화한다.

```text
reversibility(envelope) × action_risk_tier → decision.kind
  - R0/R1 read/context (가역, 부수효과 0)              -> EXECUTE_SYNC (HITL 금지)
  - R2 가역 쓰기(인앱 알림 등, 되돌리기 가능)            -> EXECUTE_SYNC 또는 자동(autonomy_limits 내) — HITL 금지가 기본
  - R3/R4 비가역·외부 발송(카카오 알림톡·결제·공유)     -> STAGE_AND_INTERRUPT / ENQUEUE_OUTBOX_AFTER_APPROVAL (HITL 필수)
  - platform_service_account auth_type 의 R3+           -> HITL 의무(RuntimeIdentity.auth_type 재사용)
```

- **불변식**: HITL은 "LLM이 불확실해서"가 아니라 "효과가 비가역이라서" 건다. 가역 액션의 불확실성은 HITL이 아니라 (a) 결정론 Code Gate 또는 (b) LLM-as-Judge go/no-go(PLAN_11)로 처리한다.
- **PLAN_31 정합(중복 아님)**: Task 1 §4.2 T11-F2(`hitl_approval_timeout_ms`·worker slot 반납·sweeper)는 "interrupt를 건 *뒤*" 처리이고, 본 CS-4는 "interrupt를 걸지 *말지*"의 배치 — 상호보완이다.
- **reversibility 판정 소스(미결, 반영맵 §8 Q13)**: `ToolCallEnvelope`에 `reversible: bool`을 추가할지 vs `PolicySnapshot`의 `ActionRiskTier`→reversibility 도출할지. 후자가 단일 출처지만 R2 비가역 케이스가 존재할 수 있어 착수 시 확정.

### CS-5 — BudgetLedger / FailureEnvelope에 무진전·오실레이션 분류 (Task 7 Step 3 보강)

**`FailureEnvelope.failure_class` 확장**:

```python
failure_class: Literal[
    "provider_error", "tool_error", "policy_denied", "timeout",
    "budget_exhausted", "version_unavailable",
    "no_progress", "stalled",   # PLAN_33 합성: L1 무진전/오실레이션 정지
]
```

- **재시도 금지 정합**: `RetryPolicy.retry_on`(기본 `('provider_error','timeout')`)에는 `no_progress`/`stalled`를 **넣지 않는다** — 무진전/오실레이션은 재시도로 은폐하면 안 되는 결정적 정지다(기존 RetryPolicy docstring "transient만 재시도" 정합).

**`BudgetLedger` 진전 추적 필드 추가**(Task 7 Step 3 dataclass에 병합):

```python
@dataclass
class BudgetLedger:
    run_id: str
    max_turns: int
    step_budget: int
    token_budget: int
    wall_clock_deadline: datetime
    per_tool_timeout_ms: int
    max_no_progress_turns: int = 0      # 0=무제한
    max_repeated_tool_calls: int = 0    # 0=무제한 (오실레이션 상한)
```

- **rollup 규칙**: child subagent가 NO_PROGRESS/STALLED로 정지하면 parent ledger에 `failure_class='no_progress'|'stalled'`로 rollup되며, parent의 무진전 카운터와 **합산되지 않는다**(child 정지는 `termination_candidate`로만 상신).

### CS-6 — 무진전/오실레이션 센서 상태

PLAN_33 위임 무진전/오실레이션 정지 센서는 GREEN이다.

> **2026-10-07 PLAN_70 개정.** 위 문장은 현재 코드와 맞지 않는다. `test/unit/domain/test_progress.py`와 `test_no_progress_detection_terminates_run`은 `progress.detect_no_progress`와 함께 삭제했고, 구현 위치로 적은 `src/domain/services/progress.py`와 `src/application/kernel.py`도 없다. 아래 `test_no_progress_terminates_run_before_budget_exhausted`, `test_oscillating_tool_calls_terminate_as_stalled`가 들어 있다고 적은 `test/unit/kernel/test_run_budgets.py`는 레포에 없다. 따라서 무진전/오실레이션 정지 센서는 GREEN이 아니라 현재 존재하지 않는다.

- **`test/integration/test_runtime_state_machine.py` / `test/unit/domain/test_progress.py` / `test/unit/kernel/test_run_budgets.py`** — 아래 케이스는 active GREEN이다:
  - `test_no_progress_detection_terminates_run` / `test_no_progress_terminates_run_before_budget_exhausted` — 동일 progress signature가 `max_no_progress_turns` 연속이면 `BUDGET_EXHAUSTED` 전에 `NO_PROGRESS`로 CAS 정지(헛도는 루프 외부강제).
  - `test_oscillating_tool_calls_terminate_as_stalled` — 동일 `(tool_name, args_schema_hash, input_payload_ref)` A→B→A→B 반복이 `max_repeated_tool_calls`를 넘으면 `STALLED`로 정지.

  구현 위치: `src/domain/services/progress.py` + `src/application/kernel.py`. `evaluate_budget()` 자체는 budget/timeout-only로 유지한다.

> **2026-10-08 PLAN_70 개정.** 위 '구현 위치'와 앞의 `BudgetLedger` 코드 블록은 현재 코드와 맞지 않습니다. 같은 이름의 필드 `max_no_progress_turns`, `max_repeated_tool_calls`는 `RuntimeControlKnobs`(`src/domain/interfaces/ports/runtime_control.py:264-265`)와 `src/application/run_context.py`(37-38행)에 남아 있습니다. 그러나 이 값을 읽어 정지를 판정하는 코드는 `src`에 없습니다. 위에서 인용한 `test/unit/kernel/test_run_budgets.py`는 PLAN_44 Phase 3(d009c83a)에서 지웠습니다. TESTING.md가 적은 'PLAN_45 인수'는 확인되지 않습니다. 예산 상한을 확인하는 현재 시험은 `test/unit/model/test_run_budget_allows_many_calls.py`와 `test/integration/test_model_budget_ledger.py`입니다. max-turn, step, token, wall-clock, per-tool timeout 초과 시 종료 사유 기록을 재는 시험은 없습니다. 이 공백은 PLAN_70 Phase 4에서 다룹니다.

- **`test/security/test_gate_placement_runtime.py`** (PLAN_33 P1 게이트 배치의 런타임 강제 — PLAN_27 소유 강제 지점) — interrupt/`decision.kind` 배치 규칙(CS-4)의 런타임 강제를 GREEN으로 만드는 책임: R3/R4 비가역만 `STAGE_AND_INTERRUPT`/`ENQUEUE_OUTBOX_AFTER_APPROVAL`로 가고, R0/R1/R2 가역은 HITL 금지. (게이트 *분류* 계약은 ports.py `GateType`/`EnforcementMode` 소유, *런타임 배선*은 PLAN_27.)

- **`test/unit/domain/test_runtime_contracts.py`** (Task 9 Step 2 self-check 확장, 마커 없이 상시 GREEN sentinel) — exact-field/exact-value 검증 확장:
  - `TerminationReason`에 `NO_PROGRESS`/`STALLED` 존재(2종 확정, SPEC 동기화 2026-06-25).
  - 후속 CS-5 RED가 GREEN이 될 때 `FailureEnvelope.failure_class`의 `no_progress`/`stalled` 및 `RuntimeControlKnobs`/`BudgetLedger`의 `max_no_progress_turns`·`max_repeated_tool_calls`를 같은 PR에서 ports.py·SPEC·테스트에 동기화한다.

> **TESTING.md 영향(편집은 TESTING.md 소유)**: 위 RED 케이스는 기존 "durable runtime state machine → `test/integration/test_runtime_state_machine.py`" 행 아래에 포함되며 신규 행 추가는 불필요하다. `test/security/test_gate_placement_runtime.py`만 신규 매핑 행이 필요할 수 있다. 실제 TESTING.md 편집은 TESTING.md 소유자가 별도 처리한다(본 문서는 의무 명시만).

### 검증된 LangSmith API 정합 (참조 — 운영 배선은 PLAN_29 소유)

본 섹션이 인용하는 LangSmith 사실은 반영맵 §5 정정표의 검증된 표기만 사용한다(추측 금지). PLAN_27 관련 사실:

- **replay = 노드 재실행**(`get_state_history`/`get_state`/`update_state`), 저장 출력 캐시 재생 아님 → model+seed+temperature 핀 필요, 불가 시 state/decision 카테고리 비교.
- **`LANGSMITH_TEST_CACHE`는 L2 CI 테스트 hosts 캐시**로 graph replay와 별개(혼동 금지).
- HITL resume 중 trace 유지 `tracing_context(parent=...)`·Run Rule(`POST /api/v1/runs/rules`, Python client 메서드 없음)·Alert(`POST /v1/platform/alerts/{session_id}`)는 **PLAN_29** 소유 — 본 문서는 join key(`thread_id`/`run_id`)만 보존한다.
- 정확한 버전 핀(`langsmith>=0.7.13` 등)은 착수 시 context7 MCP/공식 docs로 라이브 재검증(반영맵 §8 Q14, AGENTS.md `docs_link_only` 정책).
