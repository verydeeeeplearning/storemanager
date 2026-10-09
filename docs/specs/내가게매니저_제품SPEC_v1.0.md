# 내 가게 매니저 — 제품 SPEC

**My Shop Manager · Store Operating System · Technical Specification**

| 항목 | 내용 |
|---|---|
| 문서 버전 | v1.0 |
| 작성일 | 2026년 6월 |
| 작성 | 내부 팀 |
| 배포 범위 | 팀 내부 전용 — 외부 공유 금지 |
| 상위 문서 | 내가게매니저_제품기획서_v1.0 |
| 명세 범위 | 전체 명세 (5개 서브시스템 + 전 cross-cutting) |

---

## 0. 개요 및 명세 범위

### 0.1 목적

본 문서는 기획서가 정의한 Store OS를 **구현 가능한 기술 명세**로 전개한다. 기획서가 *무엇을·왜*였다면, SPEC은 *어떻게* — 데이터 스키마, LangGraph 그래프, tool 시그니처, 권한 강제 지점, OKF/Supabase 스키마, 서브시스템별 수용 기준 — 를 정의한다.

### 0.1.1 Phase 1 피드백 반영 (PLAN_37 overlay, 2026-06-25)

> 2026-06-25 본사 운영총괄 + 현장 F&B 슈퍼바이저 피드백을 반영한 **델타**다. 상세·근거는 [PLAN_37](../plans/PLAN_37_phase1_feedback_amendments.md). 본 블록은 아래 본문의 산재한 관련 기술(특히 "카카오 = Phase 2", "👍👎 피드백 위젯")을 **오버라이드**한다(충돌 시 본 블록 우선, 단 ports.py·테스트 계약이 최상위).

- **사용자 우선순위**: 1순위 = 본사 운영총괄(유지). **1.5순위 = 개인 다매장 점주**(대표 1인 아래 매장 매니저·점주·직원) 신규 추가 — 기존 tenant/RLS 조직 골격으로 수용. ⚠️ 팀 확인 후 사용자 정의 공식화.
- **피드백 채널**: Phase 1 👍👎 위젯 → **역할 계층 문의하기**로 대체. 라우팅: 본사 운영총괄→개발자 / 점주→본사 / 직원→점주. 계약 `InquiryPort`(ports.py) (2026-10-07 PLAN_70 개정: `InquiryPort` 는 구현과 소비자가 없어 삭제했다. 문의 기능은 `domain/services/support_inquiry.py`, `api/internal_operations.py`, `web/components/SupportInquiry.tsx` 가 수행한다), 격리 RLS(from/to 당사자 + 본사는 산하 매장 수신).
- **카카오 알림**: Phase 2 전면 → **파일럿 부분 개방**. 근무·출퇴근·업무지시 알림 3종만 카카오(R3), 그 외 인앱. 템플릿 심사 전 인앱 fallback. (PLAN_02 NotifyPort 채널 정책)
- **EXE-01 사진 인증 재설계**: 체크리스트 1회 사진 → **항목별 `requires_photo`(기본 off, 점주 선택) + 다중 사진**(홀·화장실·주방). (PLAN_03 §0.1.1)
- **온보딩·동의**: 온보딩 = 메인 화면(첫 성과 빠른 달성), 데이터 동의 = **가입 시 빠른 동의**(PIPA W0.4). (PLAN_23 §1.1)
- **신규 capability(Phase 1)**: PEO-02 출퇴근·근태(PLAN_35), LAB-01 노무(PLAN_36, W0.5 게이트 해제 2026-06-25).

### 0.2 범위 (In scope)

- Store OS 6-레이어의 런타임 구성
- Agent Kernel (LangGraph 그래프 active + MON-03 async dossier Deep Agents active pilot; 범용 Deep Agents planned/contract-only)
- 전 tool 레지스트리 (read / propose / commit / domain / driver)
- RBAC·MutabilityTier·write-path 강제 메커니즘
- OKF Knowledge Plane 스키마 + State Plane(Supabase) 스키마
- 5개 서브시스템(인력·자금·성장·인텔리전스·실행) 전체 모듈 명세
- Drivers(카카오·POS·정부 API·날씨) 통합 명세
- 운영/개선 루프·계측, 보안, NFR, 수용 기준

### 0.3 비범위 (Out of scope)

- UI 픽셀 디자인 / 와이어프레임 (별도 디자인 문서)
- 인프라 IaC 코드 / CI 파이프라인 상세 (별도 운영 문서)
- 법률 자문 원문 (세무·노무·개인정보 관련 외부 검토 별도)

### 0.4 표기 규약

- `MUST` / `SHOULD` / `MAY` — RFC 2119 수준의 강제도.
- 모듈 코드: `<도메인약자>-<번호>` (예: `PEO-01`).
- tool 시그니처는 Python type hint 의사코드로 표기.
- 스키마는 PostgreSQL DDL 의사코드로 표기.

---

## 1. 시스템 아키텍처

### 1.1 런타임 토폴로지

```
                         ┌──────────────────────────┐
   웹 / 모바일웹(매직링크) ─▶│  API Gateway (FastAPI)   │
   [Phase 2: 카카오봇]       │
                         │  - 인증 / 세션 / role 주입 │
                         └────────────┬─────────────┘
                                      ▼
                         ┌──────────────────────────┐
                         │  Agent Kernel             │
                         │  LangGraph CompiledGraph  │
                         │  + deepagents planned     │
                         │  run/step/turn budget     │
                         └───┬───────────────┬──────┘
            read/propose ◀───┘               └───▶ act request
                   ▼                                ▼
       ┌───────────────────┐            ┌────────────────────┐
       │ Knowledge Plane   │            │ System Services     │
       │ OKF (git/DB)      │            │ rule engines, RBAC, │
       │ K-skill / SKILL   │            │ approval gate       │
       └───────────────────┘            └────────────────────┘
                   ▲                                ▲
                   │                                │
        ┌──────────┴────────┐            ┌──────────┴─────────┐
        │ Model Gateway     │            │ ToolPolicyGateway  │
        │ routing·budget·   │            │ risk·schema·HITL·  │
        │ trace·eval sample │            │ audit·rate limit   │
        └──────────┬────────┘            └──────────┬─────────┘
                   └────────────┬───────────────────┘
                                ▼
                      ┌────────────────────┐
                      │ State Plane         │
                      │ Supabase (PG+       │
                      │ tsvector/GIN+       │
                      │ Storage), telemetry │
                      └────────────────────┘
                                ▲
                                │ async eval / promotion
                      ┌────────────────────┐
                      │ Improvement Worker  │
                      │ LangSmith eval +    │
                      │ propose generator   │
                      └────────────────────┘
```

LangSmith/OTel sink/export behavior is operationalized by [PLAN_29](../plans/PLAN_29_langsmith_observability_contract.md). This SPEC remains the authority for product behavior, runtime NFRs, and acceptance criteria.

### 1.2 프로세스 구성

| 프로세스 | 기술 | 역할 | 동시성 |
|---|---|---|---|
| API Gateway | FastAPI (Python) | 인증·세션·role 주입·요청 라우팅 | stateless, 수평 확장 |
| Agent Kernel | LangGraph active + deepagents planned | durable run 실행, step/turn/budget 제어, HITL pause/resume | 한 session에 여러 run 가능 |
| Model Gateway | provider client wrapper | 모든 LLM/Vision 호출의 단일 통제점: routing, token/cost, fallback, prompt/model version, trace/eval hook. LangSmith/OTel export routing은 PLAN_29 운영계약을 따른다 | stateless |
| ToolPolicyGateway | policy hook + ApprovalGate | 모든 tool call의 단일 통제점: tenant policy, permission, schema, ActionRiskTier, approval, audit | stateless + outbox |
| Improvement Worker | LangGraph (배치) + LangSmith | 비동기 eval·promotion 제안. Eval dataset privacy와 LangSmith evidence metadata는 PLAN_29/PLAN_11을 따른다 | cron / queue |
| Driver Adapters | Python clients | 외부 API I/O | tool 호출 시 |
| Internal Ops | Hermes Agent | 팀 내부 자동화 (별도) | production 분리 |

### 1.3 레이어 ↔ 컴포넌트 매핑

| 레이어 | 컴포넌트 | 책임 |
|---|---|---|
| Surfaces | Next.js 웹 대시보드, 모바일 웹(매직링크), RN 앱 · [Phase 2: 카카오 오픈빌더 webhook] | 채널·UI |
| Kernel | LangGraph graph active, deepagents (planning·subagent·VFS·compaction) contract/planned | 오케스트레이션 |
| Model Gateway | model router, token/cost budget hook, prompt/model registry | 추론 통제·계측 |
| Tool Gateway | ToolPolicyGateway, ApprovalGate, outbox dispatcher | tool/action 통제 |
| System services | rule_engine_labor, rule_engine_tax, rbac_service, approval_gate | 보호 영역(privileged) |
| Knowledge | OKF bundle store, skill loader | 지식·절차 |
| State | Supabase PG/Storage, tsvector/GIN, telemetry sink | 상태 |
| Drivers | kakao, pos, grant_api, region_api, weather adapters | I/O |

### 1.4 멀티테넌시 모델

- 모든 도메인 엔티티는 `tenant_id`를 가진다 (`MUST`).
- State Plane: PostgreSQL Row-Level Security(RLS)로 테넌트 격리.
- Knowledge Plane: 테넌트별 OKF bundle namespace (`okf/tenants/<tenant_id>/`).
- Agent Kernel: graph 실행 시 `tenant_id`를 state에 고정, 모든 tool은 이 스코프 밖 데이터 접근 불가 (`MUST`).
- 전역 자산(global skill, MutabilityTier T0 룰)은 `tenant_id = NULL` (platform 소유).
- RLS 밖 표면도 tenant context를 전파한다 (`MUST`): conversation/session, LangGraph checkpointer, memory/vector/search, Storage object path, cache/queue key, trace/eval data, connector credential, prompt/model config, budget/quota, audit retention.

---

## 2. 도메인 모델 (핵심 엔티티)

### 2.1 엔티티 관계 (개요)

```
Tenant 1───* Store 1───* User
Tenant 1───* Manual 1───* ManualCheck (photo+timestamp)
Store  1───* Shift   *───1 LaborCalc
Tenant 1───* GrantCatalog ; Store 1───* GrantApplication
Store  1───* Review 1───1 ReviewReply ; Store 1───* Campaign
Store  1───* Sale (POS) ; Store 1───* Order ; Store 1───* Forecast
Tenant 1───* Location ; 
* PendingWrite (staging) ; * AuditLog ; * Telemetry ; * AutonomyState
```

### 2.2 핵심 엔티티 정의

| 엔티티 | 키 필드 | 설명 |
|---|---|---|
| `Tenant` | id, name, plan, status | 본사/사업자 단위 |
| `Store` | id, tenant_id, name, biz_type, region | 매장(지점) |
| `User` | id, tenant_id, store_id?, role, channel_ids | 사용자 + 권한 |
| `Manual` | id, tenant_id, space, time_slot, checklist[] | 매뉴얼 정의(OKF 참조) |
| `ManualCheck` | id, store_id, manual_id, photo_url, ts, status | 사진 인증 기록 |
| `Shift` | id, store_id, user_id, start, end, role | 근무 스케줄 |
| `LaborCalc` | id, shift_ref, gross, allowances, insurance | 노무 계산 결과 |
| `GrantCatalog` | id, source, biz_type, region, deadline | 지원사업 카탈로그 |
| `GrantApplication` | id, store_id, grant_id, draft, status | 신청 건 |
| `Review` | id, store_id, platform, text, rating | 수집 리뷰 |
| `ReviewReply` | id, review_id, draft, status, published_at | 답글 |
| `Sale` | id, store_id, ts, menu_id, qty, amount | POS 매출 |
| `Order` | id, store_id, item, qty, recommended_at | 발주 |
| `Forecast` | id, store_id, type, horizon, value | 예측 |
| `Location` | id, tenant_id, address, brief | 상권 후보 |
| `PendingWrite` | id, kind, target, diff, proposer, status | staging 변경 |
| `AuditLog` | id, actor, action, target, ts, diff_ref | 감사 로그 |
| `Telemetry` | id, capability, metric, value, ts | 계측 신호 |
| `AutonomyState` | id, tenant_id, capability, level | capability별 자율성 |

---

## 3. Agent Kernel 명세

### 3.0 Runtime 용어와 제어 손잡이

| 용어 | 정의 | 식별자 |
|---|---|---|
| Session | 한 사용자의 연속 대화 단위. 여러 run을 포함할 수 있다 | `session_id` |
| Run | 하나의 목표를 처리하는 durable workflow 인스턴스 | `run_id`, `trace_id` |
| Step | 오케스트레이터가 인식하는 논리 단계 | `step_id` |
| Turn | LLM 호출 1회 라운드. step과 다르다 | `turn_id` |
| Tool call | 외부 기능/API/DB/action 호출 1회 | `tool_call_id` |
| Trace/Span | run의 end-to-end 실행 기록과 내부 작업 구간 | `trace_id`, `span_id` |

모든 run은 `max_turns`, `step_budget`, `token_budget`, `wall_clock_timeout`, `per_tool_timeout`, `retry_policy`, `hitl_checkpoint`를 갖는다 (`MUST`). 종료 시 `termination_reason`을 `completed|failed|timed_out|budget_exhausted|cancelled|approval_rejected|version_unavailable|no_progress|stalled` 중 하나로 trace root span에 기록한다.

### 3.0.1 RuntimeIdentity와 version freeze

모든 run, model call, tool call, context load, side-effect job, review job, eval sample은 동일한 `RuntimeIdentity`를 전달한다 (`MUST`). 재시도·resume·eval·rollback은 run 생성 시점에 pin된 version을 사용한다. pin된 version을 사용할 수 없으면 fail-closed로 종료하고 `failure_class=version_unavailable`을 기록한다.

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

`RuntimeIdentity`는 SPEC·PLAN·포트·테스트가 공유하는 canonical contract다. `event_id`, `idempotency_key`, `model_name`, version pin 중 하나라도 누락된 async job, model call, tool call, eval sample은 fail-closed한다 (`MUST`). `PolicySnapshot`과 `RuntimeIdentity`의 hash는 run 생성 시점에 고정하고, resume/retry/eval/review job은 최신 설정이 아니라 원 run의 snapshot을 사용한다.

### 3.0.2 Durable Run State Machine

run 상태 전이는 DB의 compare-and-set(CAS)로만 수행한다 (`MUST`). terminal state는 immutable이며, worker-owned transition은 `lease_owner`와 `lease_expires_at`을 가진다.

| 상태 | Owner | 허용 next |
|---|---|---|
| `created` | API ingress | `context_loading`, `cancelled` |
| `context_loading` | RunSupervisor | `planning`, `failed`, `timed_out` |
| `planning` | RunSupervisor | `running`, `failed`, `budget_exhausted` |
| `running` | RunSupervisor | `waiting_approval`, `dispatching`, `completed`, `failed`, `timed_out`, `budget_exhausted`, `cancelling` |
| `waiting_approval` | ApprovalGate | `resuming`, `approval_rejected`, `cancelled`, `timed_out` |
| `resuming` | RunSupervisor | `running`, `dispatching`, `completed`, `failed` |
| `dispatching` | Outbox worker | `completed`, `failed` |
| `cancelling` | RunSupervisor | `cancelled` |
| terminal states | system | none |

> **2026-10-07 PLAN_70 개정.** `ApprovalGate` Protocol(`src/domain/interfaces/ports/state_runtime.py`)과 이를 쓰던 `src/application/tools/`(`propose_write`, `approve_request`, `reject_request`), `IdGen` 포트와 `UuidIdGen` 은 `src/` 호출처가 없어 삭제했다. 이 문서에서 `ApprovalGate` 라고 적힌 승인 대기 소유자는 이제 포트 이름이 아니라 역할 이름이며, 실제 승인과 거부는 `src/infrastructure/api/product_approvals.py`(제품 승인)와 `src/infrastructure/kernel/approval_resume.py`(실행 재개)가 소유한다.

> **2026-10-07 PLAN_70 개정.** 위 CAS 계약을 담던 `RunTransition` 데이터클래스(`src/domain/interfaces/ports/state_runtime.py`)는 `src/` 호출처가 없어 삭제했다. 상태 전이는 `src/infrastructure/kernel/run_state_store.py` 의 `compare_and_set(current, next_status, scope)` 가 `run_version` 과 `status` 조건으로 수행하고, 허용 전이와 terminal immutability 는 도메인 함수 `run_transition` 이 강제한다. `lease_owner`, `event_id`, `transition_reason`, `checkpoint_ref` 를 전이 명령 한 타입으로 묶는 계약은 현재 코드에 없다.

HITL resume은 `(tenant_id, approval_request_id)`와 `resume_nonce`를 정확히 한 번만 소비한다. 중복 resume은 기존 결정과 outbox id를 반환하거나 거부하며, 두 번째 job enqueue를 만들 수 없다 (`MUST`).

### 3.1 그래프 상태 스키마

```python
class StoreOSState(TypedDict):
    # 식별 (인증 세션에서 주입, 메시지에서 파싱 금지)
    tenant_id: str
    store_id: str | None
    actor: Actor                 # {id, role, store_scope}
    session_id: str
    run_id: str
    trace_id: str
    channel: Literal["web", "app", "magiclink", "cron", "event", "system", "kakao"]
                                 # Phase 1: web/app/magiclink/cron/event. kakao는 Phase 2.
    trigger_type: Literal["user_message", "webhook", "scheduled", "admin_action", "external_event"]
                                 # channel=유입 표면, trigger_type=실행 이유 (분리)

    # 대화/계획
    messages: list[Message]
    todos: list[Todo]            # planner todos; deepagents write_todos after harness wiring

    # 컨텍스트
    okf_context: list[OKFConcept]
    state_context: dict          # 조회된 State 스냅샷

    # 실행
    tool_results: list[ToolResult]
    pending_writes: list[PendingWrite]   # policy_gate에서 적재
    control: RuntimeControlKnobs         # max_turns, step_budget, token_budget, timeouts
    termination_reason: str | None

    # 자율성/거버넌스
    autonomy: dict[str, int]     # capability -> level
    interrupts: list[InterruptReq]

    # 계측
    telemetry: list[TelemetryEvent]
    prompt_version: str
    agent_version: str
    model_name: str | None
```

> `actor`와 `tenant_id`는 graph `invoke()` 시 `config`로만 주입되며, `messages` 내용으로 변경 불가 (`MUST`). 권한 상승 방지.

### 3.2 그래프 노드

```
ingress
  ─▶ run.create_checkpoint
  ─▶ context_load ─▶ checkpoint(context_loaded)
  ─▶ plan ─▶ checkpoint(planned)
  ─▶ agent_loop
       ├─▶ model.turn(before/after checkpoint)
       └─▶ tool_request ─▶ policy_gate ─┬─▶ tool_execute ─▶ tool_result_checkpoint
                                         ├─▶ approval_interrupt ─▶ resume_checkpoint
                                         ├─▶ outbox_enqueue_after_approval
                                         └─▶ deny/degrade
  ─▶ terminal_checkpoint
  ─▶ finalize_projection
  ─▶ review_job.enqueue(parent_run_id)
```

| 노드 | 책임 | 비고 |
|---|---|---|
| `ingress` | 입력 정규화, 세션 식별, actor/role 주입, tenant 고정 | RBAC 시작점 |
| `context_load` | OKF 검색 + State 조회, progressive disclosure | `ToolCallEnvelope(category="context")`로 `ToolPolicyGateway` 경유 |
| `plan` | application planner가 작업을 분해하고, deepagents wiring 이후 write_todos로 대체/보강 | |
| `agent_loop` | ReAct tool dispatch 루프 | `max_turns`·`step_budget`·`token_budget` |
| `policy_gate` | 모든 R0~R4 `ToolCallEnvelope`을 `ToolPolicyGateway`로 검사 | read/context/driver/domain/propose/commit 공통 syscall boundary |
| `tool_execute` | `EXECUTE_SYNC` 결정만 adapter 실행 | 직접 adapter 호출 금지 |
| `approval_interrupt` | `STAGE_AND_INTERRUPT`/R3/R4 decision을 `approval_request`로 저장하고 `interrupt()` | side effect 실행 금지 |
| `outbox_enqueue_after_approval` | 승인된 R3/R4 action을 atomic outbox row로 등록 | worker만 외부 side effect 실행 |
| `finalize_projection` | 세션·메시지·telemetry read model/projection 저장 | durable checkpoint와 구분 |
| `review_job` | terminal user run 이후 비동기 eval + proposal 생성 | parent run 재개/변경 금지 |

`policy_gate`, `tool_execute`, `approval_interrupt`는 외부 side effect를 직접 실행하지 않는다. R3+ action은 approval 후 outbox/job에서만 실행하고, `idempotency_key`를 반드시 가진다. checkpoint는 model turn, tool request, policy decision, tool result, interrupt, resume, outbox enqueue 전후에 남긴다 (`MUST`).

### 3.3 Deep Agents 하니스 구성 (MON-03 pilot active; 범용 planned/contract-only)

**M5 status: MON-03 async dossier Deep Agents lifecycle is active; general-purpose Deep Agents remains planned/contract-only.**

- **planning**: MON-03 dossier child는 bounded specialist graph와 internal task/VFS 도구를 사용한다. 그 밖의 application/kernel 계획 경로는 기존 active LangGraph 경로를 유지한다 (`SHOULD`).
- **subagents**: MON-03 dossier는 frozen ref projection, isolated context, hard timeout, parent failure rollup, attempt-scoped idempotency, parent budget ledger를 강제한다 (`MUST`). 기존 `spawn_subagent` identity helper는 여전히 lifecycle 생성 경로가 아니다.
- **virtual filesystem**: MON-03 child의 런타임 작업 메모리로만 사용한다. 영속 지식은 OKF/State로 내려쓴다 (VFS를 source of truth로 쓰지 않음).
- **context management**: MON-03 scope는 bounded input/output과 tool/model quota로 제한한다. 범용 history compaction과 장기 context offload는 아직 active 범위가 아니다.
- **HITL**: 승인 지점은 현재 LangGraph `interrupt()`로 구현한다.

> **2026-10-07 PLAN_70 개정.** 위 `subagents` 항목의 'parent budget ledger를 강제한다'는 현재 코드와 맞지 않아 정정한다. 부모 `BudgetLedger`를 차감하던 `debit_parent_ledger`와 `BudgetLedger` 포트, 종료 규칙 `src/domain/services/budget.py`(`evaluate_budget`, `classify_tool_timeout`)는 `src/` 호출처가 없어 삭제했다. MON-03 dossier child는 부모 run의 frozen identity, policy, 예산 한도를 `RunContextResolver`로 복원해 그대로 쓰며, 부모 잔여 예산에서 child 사용량만큼 따로 차감하는 원장은 지금 없다. child 사용량을 부모 한도 안에서 따로 차감해야 하는지는 열린 제품 결정이다. child가 부모의 identity, 정책, 예산을 벗어나지 못하는 불변식은 `test/security/test_run_context_authority.py`의 `test_a_child_model_call_spends_the_parents_frozen_identity_policy_and_budget` 등 31건과 `test/integration/test_run_context_resolver.py`의 PG 시험 2건이 지킨다.

### 3.3.1 Subagent/VFS runtime manifest

Status note: the manifest contract applies to the active MON-03 dossier lifecycle. Other future Deep Agents lifecycle subagents remain out of active scope. The legacy `spawn_subagent` helper only clones actor/tenant/identity context and is not a runtime lifecycle creation path.

> **2026-10-07 PLAN_70 개정.** 위 Status note의 `spawn_subagent` helper를 포함한 `src/application/context.py`(`StoreOSState`, `build_context`, `ingest_untrusted`, `spawn_subagent`)는 `src/` 호출처가 없어 삭제했다. 아래 'leaf subagent의 기본 `max_action_risk_tier`는 `R1`이며, write tool 노출은 … 허용한다' 규칙을 재던 `authorize_subagent_tool`도 같은 이유로 삭제했으므로, 이 규칙은 지금 코드가 강제하는 것이 아니라 설계 목표다. 실제 하위 작업인 MON-03 dossier child는 `tools=[]`로 생성되어 write tool에 닿을 수 없고, 이는 `test_the_child_agent_is_built_on_the_parents_restored_context_and_has_no_tools`가 지킨다. 호출자 입력이 actor와 tenant를 바꾸지 못하는 불변식과 child가 부모 권한을 넘지 못하는 불변식은 `test/security/test_run_context_authority.py`와 `test/integration/test_run_context_resolver.py`의 PG 시험 2건이 지킨다. 하위 작업 수 상한 `max_subagents`는 정책에서 복원되지만 이 값을 집행하는 코드는 없다(열린 항목). `plan_memory_egress`와 `SubagentRuntimeManifest`는 소프트 메모리 재사용 결정이 날 때까지 보류로 남긴다.

subagent 생성 시 `SubagentRuntimeManifest`를 기록한다 (`MUST`). leaf subagent의 기본 `max_action_risk_tier`는 `R1`이며, write tool 노출은 parent run의 policy decision과 manifest에 모두 명시된 경우만 허용한다.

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
    vfs_root: str                  # tenant/{tenant_id}/run/{run_id}/subagent/{subagent_id}
    memory_write_policy: Literal["never", "propose_only"]
    compaction_redaction_profile: str
    budget_slice_ref: str
    input_schema_ref: str
    output_schema_ref: str
    execution_mode: Literal["inline", "async"] = "inline"
    retention_policy: Literal["delete_on_terminal", "archive_30d", "archive_policy_ref"] = "delete_on_terminal"
```

VFS와 agent memory는 terminal state에서 삭제 또는 archived reference로 전환한다. VFS/agent memory가 OKF/State로 내려가는 유일한 경로는 propose tool → approval → commit이다 (`MUST`).

> **2026-10-09 PLAN_70 A1 개정.** 위 원문은 보존합니다. 매장 사실과 점주 선호를 저장하는 매장 기억에는 아래 §7.5의 자동 저장 예외를 적용합니다. 매장 기억은 참고 문맥이며, 자동 저장만으로 OKF 정본·운영 표준·계산 근거·실행 권한으로 승격되지 않습니다. 행동을 바꾸는 기억은 실제 승인 기록 뒤에만 적용합니다.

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

모든 child model/tool/subagent/outbox dispatch는 parent `BudgetLedger`를 차감하고, 실패는 `FailureEnvelope`로 parent run에 roll up한다.

> **2026-10-07 PLAN_70 개정.** 위 `BudgetLedger` 코드 블록과 'parent `BudgetLedger`를 차감한다'는 문장은 현재 구현이 아니다. `BudgetLedger` 포트와 `debit_parent_ledger`는 삭제했고 `FailureEnvelope`와 roll up 규칙은 그대로 둔다. 근거와 대체 시험은 위 §3.3 개정 문단에 적었다.

### 3.4 실행 모드

| 모드 | 트리거 | 진입점 |
|---|---|---|
| 대화형 | 사용자 메시지 | ingress(channel=web/app/magiclink, trigger=user_message) · [Phase 2: kakao] |
| 이벤트 | webhook(모바일웹 사진 업로드·리뷰·POS) | ingress(channel=event, trigger=webhook/external_event) |
| 스케줄 | cron(마감 알림·지원금 마감·시즌) | ingress(channel=cron, trigger=scheduled) |

---

## 4. Tool 레지스트리 명세

모든 tool call은 `ToolPolicyGateway`를 경유한다 (`MUST`). 여기서 "모든"은 read/context load/driver/domain/propose/commit/notify/publish tool을 포함한다. Gateway는 graph 노드의 write-only gate가 아니라 모든 tool adapter 앞의 공통 syscall boundary다. Gateway는 `tenant policy → actor permission → ActionRiskTier → schema validation → dry-run/preview(R3+) → approval gate(R3+) → rate limit → execution → output sanitization → audit` 순서로 검사한다. LLM, MCP description, retrieved doc, tool output은 이 정책을 변경할 수 없다.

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

class ToolDecisionKind(StrEnum):
    DENY = "DENY"
    EXECUTE_SYNC = "EXECUTE_SYNC"
    STAGE_AND_INTERRUPT = "STAGE_AND_INTERRUPT"
    ENQUEUE_OUTBOX_AFTER_APPROVAL = "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    DEGRADE = "DEGRADE"

@dataclass(frozen=True)
class ToolDecision:
    kind: Literal["DENY", "EXECUTE_SYNC", "STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL", "DEGRADE"]
    reason: str
    preview_ref: str | None = None
    required_approval_role: str | None = None
    audit_ref: str | None = None
    rate_limit_key: str | None = None
    sanitizer_policy_ref: str | None = None
    output_schema_hash: str | None = None
    degraded_reason: str | None = None
```

> **PLAN_31 반영(ports.py 적용 완료, 2026-06-19) [T0-3]**: `ToolCallEnvelope.category` Literal에 `'notify'`가 추가되었다. `NotifyPort.send()`는 `category='notify'`, R2(인앱)/R3(카카오) risk tier로 `ToolPolicyGateway.authorize()`를 경유해야 하며, syscall boundary 외부에서 직접 실행할 수 없다. PLAN_27 Task 2 테스트와의 불일치가 이로써 해소된다(ports.py 2026-06-19 적용).

`ToolPolicyGateway.authorize()`는 위 decision 중 하나만 반환한다. `EXECUTE_SYNC`가 아닌 경우 adapter를 직접 실행할 수 없다 (`MUST`). R3/R4는 승인 전 외부 side effect를 만들 수 없고, 승인 후 atomic outbox enqueue만 허용한다.

`ToolDecision`은 단순 allow/deny가 아니라 실행 전후 정책 증거다. R3+ action은 `preview_ref` 없이 승인 요청을 만들 수 없고, 모든 tool result는 `sanitizer_policy_ref`에 따라 정제된 뒤 `audit_ref`로 묶인다. read/context tool도 schema hash, tenant scope, rate limit, audit를 남긴다 (`MUST`).

> **2026-10-07 PLAN_70 개정.** 위 코드 블록의 `ToolDecisionKind`(StrEnum)는 `src/` 사용처가 없어 삭제했다. 같은 5값은 `ToolDecision.kind` 의 `Literal` 로 남아 있고, `test_tool_decision_kind_matches_spec_exactly` 가 그 `Literal` 의 5값을 이 SPEC 과 비교한다. `src/infrastructure/kernel/policy_hook.py` 의 `DecisionKind` 도 같은 5값을 따로 선언한다.

Phase 1도 policy source를 명시한다. full control plane UI/API는 Phase 2지만, Phase 1 gateway는 versioned static registry에서 `PolicySnapshot`을 읽는다 (`MUST`). backing store는 YAML, checked-in JSON, seed DB row 중 하나일 수 있으나 runtime 계약은 `PolicyProviderPort` 하나로 고정한다.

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

run resume, retry, outbox dispatch, eval sampling은 원 run의 `PolicySnapshot` version을 사용한다. 현재 최신 policy로 silent re-evaluation하지 않는다.

`PolicySnapshot`은 canonical JSON 또는 equivalent canonical representation으로 hash를 계산해 `graph_runs`, `tool_calls`, `model_calls`, `outbox`, `review_jobs`, `eval_samples`에 참조한다. snapshot hash mismatch, unavailable version, missing policy ref는 `failure_class=version_unavailable` 또는 `policy_snapshot_unavailable`로 fail-closed한다 (`MUST`).

LLM/Vision 호출은 `ModelGatewayPort` 뒤에서만 실행된다. `ModelGatewayPort`는 privacy/data-classification decision 없이 provider를 호출할 수 없다 (`MUST`).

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

### 4.1 분류 및 권한 요약

| 분류 | 호출 주체 | 효과 | 권한 |
|---|---|---|---|
| Read | agent / 사용자 | 무변경 | role 조회 권한 |
| Propose | agent | staging 적재 | 누구나(agent 포함) |
| Commit/Approve | admin action만 | live 반영 | MutabilityTier별 admin |
| Domain | agent | 도메인 동작(자율성 gated) | autonomy + role |
| Driver | agent | 외부 I/O | tool별 scope |

### 4.1.1 ActionRiskTier

`ActionRiskTier`는 tool 실행 위험도다. §5.3의 `MutabilityTier`(무엇을 누가 바꿀 수 있는가), §15의 `AutonomyLevel`(얼마나 자동 실행할 수 있는가)과 별도 개념이다.

| Risk | 예 | 필수 통제 |
|---|---|---|
| R0 | 내부 조회, public catalog 조회 | schema validation |
| R1 | 민감/외부 데이터 조회 | permission + audit |
| R2 | 가역적 write, 초안 생성 | validation + audit, 필요 시 dry-run |
| R3 | 비가역 write, 외부 영향(알림 발송, 게시, 일정 확정) | idempotency + dry-run + user/admin approval + audit + rollback/compensation |
| R4 | 금전, 계정, 대량 작업, 법적/세무 영향 | R3 + strong approval/dual approval + cap + break-glass audit |

신규 tool 등록 시 `ActionRiskTier`를 반드시 부여하고 readiness에서 누락을 실패로 본다 (`MUST`).

### 4.2 Read tools

```python
def okf_search(query: str, type: str | None, tags: list[str] | None) -> list[OKFRef]: ...
def okf_view(concept_id: str) -> OKFConcept: ...
def okf_backlinks(concept_id: str) -> list[OKFRef]: ...
def state_query(entity: str, filter: dict) -> list[Row]: ...   # RLS 스코프
def telemetry_read(capability: str, window: str) -> list[TelemetryEvent]: ...
def session_search(query: str) -> list[MessageRef]: ...         # tsvector/GIN
```

모든 Read tool은 `state.tenant_id` 스코프를 강제한다 (`MUST`).

### 4.3 Propose tools (agent → staging)

```python
def propose_okf(concept_id: str, patch: Diff, rationale: str) -> PendingWriteId: ...
def propose_skill(skill_path: str, patch: Diff, rationale: str) -> PendingWriteId: ...
def propose_autonomy_upgrade(capability: str, to_level: int, evidence: EvidenceRef) -> PendingWriteId: ...
```

- 이 tool들은 **staging에만 기록**한다. live 반영 불가 (`MUST`).
- `rationale` 필수 — 감사·검토용.

### 4.4 Commit/Approve tools (admin only)

```python
def list_pending(scope: str) -> list[PendingWrite]: ...
def diff_pending(pending_id: str) -> Diff: ...
def approve_pending(pending_id: str) -> CommitResult: ...   # role 재검증
def reject_pending(pending_id: str, reason: str) -> None: ...
def commit_skill(...) / commit_okf(...) -> CommitResult: ...
def autonomy_set(capability: str, level: int) -> None: ...   # MutabilityTier T0은 L4 거부
```

- 모든 commit/approve tool은 내부에서 `actor.role` 재검증 (`MUST`) — 검토 UI 우회 직접 호출 차단.
- `autonomy_set`은 MutabilityTier T0 capability에 대해 `level == 4`를 거부한다 (`MUST`).

### 4.5 Domain tools (autonomy-gated)

| tool | 도메인 | 자율성 게이트 | 반환 |
|---|---|---|---|
| `schedule_draft_generate` | 인력 | L1 / R2 draft | Shift[] draft |
| `schedule_confirm` | 인력 | L2 / R3, store_mgr+ approval | committed Shift[] + outbox notify |
| `labor_calc` | 인력 | L1 (조회만) | LaborCalc |
| `tax_estimate` | 자금 | L1 + 세무사 HITL | TaxReport |
| `margin_calc` | 자금 | L1 | MarginReport |
| `grant_match` | 자금 | L1 | GrantCatalog[] |
| `grant_draft` | 자금 | L1 (사람 제출) | GrantApplication draft |
| `review_draft` | 성장 | L1 | ReviewReply draft |
| `review_publish` | 성장 | L2 confirm | published |
| `sns_generate` | 성장 | L1 | SNS content |
| `crm_campaign` | 성장 | L3 | Campaign |
| `manual_check_eval` | 실행 | L3 | ManualCheck status |
| `manual_distribute` | 실행 | L2 | Manual version |
| `order_recommend` | 제안 | L2 | Order rec; 실제 주문은 immutable payload exact A2 승인 뒤 별도 실행, L4 금지 |
| `location_brief` | 인텔리전스 | L2 | Location brief |
| `forecast_demand` | 인텔리전스 | L2 | Forecast |
| `monitor_query` | 인텔리전스 | L0 | dashboard data |

Domain tool은 호출 시 `AutonomyState[tenant, capability]`를 조회해 (a) 레벨이 충분하면 실행, (b) 부족하면 결과를 draft/제안으로 강등하고 confirm/HITL 경로로 라우팅한다 (`MUST`).

### 4.6 Driver tools

```python
def notify_send(target: UserRef, message: Payload, channel: str) -> DeliveryResult: ...
    # Phase 1: 모바일웹/대시보드 인앱 알림. Phase 2: 카카오 알림톡/친구톡(템플릿 심사).
def web_upload_fetch(upload_token: str) -> StoredFile: ...    # 모바일웹 매직링크 업로드 → Supabase Storage (tenant prefix)
# [Phase 2] def kakao_send(...) / def kakao_photo_fetch(...)  — 카카오 채널 도입 시 추가
def pos_fetch(store_id: str, window: str) -> Sale[]: ...        # Phase2: 토스플레이스 OpenAPI(가맹점 권한동의+웹훅). Phase1: USER-INPUT fallback
def grant_api_fetch(filter: GrantFilter) -> GrantCatalog[]: ... # 기업마당 bizinfoApi.do(crtfcKey) + K-Startup 2차
def region_api_fetch(address: str) -> RegionData: ...           # 소진공 상가(상권)정보 (data.go.kr 15012005)
def weather_fetch(region: str) -> WeatherData: ...              # 기상청 단기예보 (data.go.kr 15084084)
def law_ref_fetch(law: str, article: str | None) -> LawText: ... # 법제처 lawService.do(OC) → OKF RuleReference 근거용 (계산 미사용)
```

> **2026-10-07 PLAN_70 개정.** 위 `region_api_fetch`(소진공 상가정보)와 `weather_fetch`(기상청 단기예보)의 응답 DTO `RegionData`, `WeatherData`와 응답 정규화 매퍼 `src/infrastructure/drivers/region.py`, `weather.py`는 HTTP 드라이버, 조립 함수, 호출자가 없어 삭제했다. 이 두 소스를 제품 범위에 넣기로 정하면 DTO, 드라이버, egress 정책, 배치를 함께 새로 구현한다.

> **2026-10-07 PLAN_70 개정.** 위 `law_ref_fetch`를 구현하던 초기 설계 드라이버 `src/infrastructure/drivers/law_ref.py`(`LawRefDriver`)는 `src/` 호출처가 없어 삭제했다. 법령 원문 수집은 `src/infrastructure/drivers/law.py`의 `LawDriver`(`composition/parts.py`의 `build_law_driver`)가 맡고, 원본 OC 키를 거부하는 규칙은 `test/integration/test_law_driver.py`가 잰다. 이 절과 LAB-01·세무 capability의 Tools 목록(`law_ref_fetch`)은 같은 기능을 가리키며, 계산에 쓰지 않는다는 원칙은 그대로다.

> **소싱 근거**: 데이터 소스 리서치 v2.0(`내가게매니저_데이터소스_리서치_v1.0.md`) 참조. 공개 정부 API(기업마당·소진공·기상청·법제처)는 실재·무료이나 K-skill엔 기업마당/소진공 스킬이 없어 **자체 연동**한다. 모든 driver는 data.go.kr 인증키·트래픽 한도를 운영한다.

Driver tool은 외부 장애를 graph로 전파하지 않고 `DriverError`로 격리한다 (§14).

---

## 5. 권한 및 거버넌스 명세

### 5.1 핵심 원칙

권한은 프롬프트가 아니라 tool 레이어에서 강제한다 (deepagents 도입 시 "trust the LLM" 모델 대응 포함) (`MUST`).
`ToolPolicyGateway`는 custom business tool에도 적용되는 backend policy hook이며, deepagents `permissions=`에 의존하지 않는다.

### 5.2 Role 주입

```python
# API Gateway: 인증 후
actor = Actor(id=auth.user_id, role=auth.role, store_scope=auth.store_ids)
graph.invoke(input, config={"configurable": {
    "tenant_id": auth.tenant_id, "actor": actor }})
```

- role은 인증된 세션에서만 온다. 채팅 메시지·OKF 본문·tool 결과로 변경 불가 (`MUST`).

### 5.3 MutabilityTier

| MutabilityTier | 변경 주체 | 대상 |
|---|---|---|
| T0 | Platform Admin + 코드 리뷰/릴리스 (agent 불가) | 근로/세무 룰엔진, 결제·pricing, RBAC, graph 토폴로지, 배포 |
| T1 | agent 제안 + Platform Admin 승인 | 전역 skill, tool 노출 범위, system prompt |
| T2 | agent 제안 + Tenant Admin 승인 | 테넌트 OKF |
| T3 | 운영자 inline 확정 | 세션 draft, 스케줄·리뷰 초안 |

> 명명 규칙: `MutabilityTier T0~T3`, `AutonomyLevel L0~L4`, `ActionRiskTier R0~R4`를 혼용하지 않는다. 예: 세무 룰엔진은 `MutabilityTier T0`, 세무 보조 capability는 `AutonomyLevel L1`, 세무 신고/환급 action은 `ActionRiskTier R4`다.

### 5.4 RBAC 매트릭스

| 변경 대상 | Platform | Tenant | Store Mgr | Staff | Agent |
|---|---|---|---|---|---|
| 전역 skill (T1) | ✅ | ❌ | ❌ | ❌ | △ |
| 룰엔진 (T0) | ✅ code | ❌ | ❌ | ❌ | ❌ |
| 기능 flag/배포 (T0) | ✅ | ❌ | ❌ | ❌ | ❌ |
| 테넌트 OKF (T2) | ✅ | ✅ 자기 | ❌ | ❌ | △ |
| 운영 산출물 (T3) | ✅ | ✅ | ✅ | ❌ | △ |
| 조회·실행 | ✅ | ✅ | ✅ | ✅ | ✅ |

△ = staging까지만.

### 5.5 Write-path 상태 머신

```
proposed ─▶ staged ─▶ (review) ─┬─ approved ─▶ committed ─▶ live
                                └─ rejected ─▶ discarded(log)
```

| 상태 | 의미 | 전이 권한 |
|---|---|---|
| `proposed` | agent가 propose tool 호출 | agent |
| `staged` | pending diff 생성, 미반영 | system |
| `approved` | role/MutabilityTier 검증 통과 | MutabilityTier별 admin |
| `committed` | git/DB 반영 + audit | system (admin 승인 후) |
| `rejected` | 폐기 | admin |

### 5.5.1 Approval matrix

| ActionRiskTier | 임계 이하 | 임계 초과 |
|---|---|---|
| R0-R1 | 자동 | 자동 |
| R2 | 자동 또는 flag | 검토 |
| R3 | 사용자 승인 | 운영자 승인 |
| R4 | 운영자 승인 | 이중 승인 / strong approval |

승인 거부는 run 종료 사유(`approval_rejected`)로 기록한다. 승인 후 commit은 원 제안 actor가 아니라 별도 admin 인증 세션과 server-side commit 권한으로 수행한다.

> **PLAN_31 반영(ports.py 적용 완료, 2026-06-19) [T10-F3/T11-F4]**: agent 인가 유형 `auth_type`이 두 가지로 분리되었다: `on_behalf_of`(가게 채널 대리 — 카카오 알림톡처럼 테넌트 채널을 대신 사용하는 경우)와 `platform_service_account`(고정 자격 서비스 계정 — 기업마당·K-Startup 등 정부 API처럼 플랫폼 공용 credential로 호출하는 경우). `platform_service_account` 유형이 위험 action(R3+)을 수행할 때는 HITL 의무가 적용된다. 구현 상세 및 `caller_actor_id` 필드 계약은 PLAN_08 참조.

### 5.5.2 R3/R4 approval-outbox lifecycle

R3/R4 lifecycle은 아래 순서로만 진행한다 (`MUST`).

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

Exactly-once는 우리 DB 경계 안의 exactly-once enqueue를 뜻한다. 외부 provider delivery는 at-least-once일 수 있으므로 provider idempotency key 또는 `driver_calls` dedupe로 보호한다.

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

### 5.6 Audit 로그 스키마

```sql
CREATE TABLE audit_log (
  id           uuid PRIMARY KEY,
  tenant_id    uuid,                 -- NULL = platform
  actor_id     text NOT NULL,
  actor_role   text NOT NULL,
  action       text NOT NULL,        -- propose|approve|reject|commit|autonomy_set
  target_kind  text NOT NULL,        -- okf|skill|autonomy|...
  target_id    text NOT NULL,
  diff_ref     text,                 -- git sha / diff blob
  reason       text,
  created_at   timestamptz DEFAULT now()
);
```

모든 commit/approve/reject/autonomy 변경은 audit_log에 기록 (`MUST`).

---

## 6. Knowledge Plane (OKF) 명세

### 6.1 bundle 구조

```
okf/
├── global/                      # tenant_id = NULL (platform)
│   ├── index.md
│   ├── rules/                   # 룰 reference (룰엔진 코드와 별개의 설명)
│   └── skills/                  # 전역 skill 참조
└── tenants/
    └── <tenant_id>/
        ├── index.md
        ├── manuals/<space>-<slot>.md
        ├── brand-voice.md
        ├── grants/
        ├── locations/
        ├── decisions/
        └── log.md
```

### 6.2 Concept frontmatter 스키마

```yaml
---
type: <Type>                      # REQUIRED (예: Manual, Grant, BrandVoice)
title: <str>
description: <str>
resource: <uri?>
tags: [<str>]
timestamp: <ISO8601>
hermes:                           # house extension
  scope: tenant | global
  injection_policy: never | search_only | summarize_to_memory | pin
  sensitivity: public | internal | confidential | secret_reference_only
  trust_level: source_of_truth | reviewed | agent_generated | stale
  review_status: approved | pending | rejected
  ttl_days: <int?>
---
```

- `type` 필수. 허용 type은 house style 레지스트리로 고정.
- `secret`은 OKF에 저장 금지 — `secret_reference_only`로 위치만 기록 (`MUST`).

### 6.3 허용 type 레지스트리 (house style)

`Manual`, `BrandVoice`, `Grant`, `LocationBrief`, `RuleReference`, `Runbook`, `Decision`, `SeasonEvent`, `SkillReference`, `SessionSummary`.

### 6.4 검색·주입 규약

```
요청 → context_load
  → okf_search(테넌트 스코프, type/tags 필터)
  → 결과에서 type/title/description/tags만 우선 확인
  → 필요한 concept만 okf_view
  → 링크 1~3개만 추가 탐색
  → 프롬프트 주입 (전체 bundle 주입 금지, MUST)
```

RAG/OKF는 **근거·맥락·초안 레이어**다. 권한, tenant scope, tool policy, 세무·노무 계산, 정부 자격 확정의 근거가 될 수 없다 (`MUST`). retrieved doc, OKF 본문, agent-authored memory, tool output은 모두 untrusted data로 취급하며, 구조화 추출 결과만 application use case가 검증해 사용한다.

#### 6.4.1 OKF/RAG KnowledgeContext contract

`OKFPort`는 `Any`가 아니라 검색 결과의 신뢰·인용·freshness metadata를 노출해야 한다. 구현 언어의 실제 타입은 달라도 아래 필드는 보존한다 (`MUST`).

```python
@dataclass(frozen=True)
class OKFSearchResult:
    concept_id: str
    tenant_id: str | None
    scope: Literal["tenant", "global"]
    title: str
    snippet: str
    citation_ref: str
    source_url: str | None
    source_type: Literal["official_api", "manual", "user_note", "law_ref", "driver_normalized", "agent_proposal"]
    trust_level: Literal["official", "curated", "tenant_admin", "agent_generated", "user_input"]
    review_status: Literal["approved", "review_required", "stale", "rejected"]
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    injection_policy: str
    # > PLAN_31 반영(ports.py 적용 완료, 2026-06-19) [T0-1]: `injection_policy`의 타입이
    # > `InjectionPolicy = Literal['allow','sanitize','quarantine','block']`로 확정되었다
    # > (PLAN_28 §7 어휘 정본). `block` 시 `KnowledgeContext.prompt_allowed=False`가
    # > `context_load`/`policy_gate` 노드에서 강제된다(ports.py 2026-06-19 적용).
    # > 이 필드의 표기(`str`)는 SPEC 계약 문장을 보존하기 위해 유지하며,
    # > 실제 허용 값 집합은 위 Literal enum으로 확정된다.
    ttl_days: int | None
    stale: bool
    score: float

@dataclass(frozen=True)
class KnowledgeContext:
    results: list[OKFSearchResult]
    prompt_allowed: bool
    citation_required: bool
    max_action_risk_tier: Literal["R0", "R1", "R2", "R3", "R4"]
    downgrade_reason: str | None
```

> **2026-10-07 PLAN_70 개정.** 위 코드 블록의 `KnowledgeContext` 데이터클래스는 `src/` 소비자가 없어 `ports` 에서 삭제했다. `OKFSearchResult` 의 필드 계약은 그대로다. 검색 결과를 `prompt_allowed`, `citation_required`, `max_action_risk_tier`, `downgrade_reason` 로 합성하는 타입은 현재 `ports` 에 없고, 위 주석의 `KnowledgeContext.prompt_allowed=False` 서술은 삭제된 타입에 대한 기록이다. 이 합성이 필요해지면 새로 구현한다.

Capability별 retrieval policy:

| Capability | 허용 source | Citation | Freshness/Trust rule |
|---|---|---|---|
| EXE-01 | tenant manual OKF, approved checklist | 내부 citation optional | `tenant_admin` 이상, agent proposal은 approval 전 read-only |
| MON-03 | Bizinfo normalized state, OKF grant reference | required | daily primary, supplemental source는 stale 표시 |
| PEO-01 | tenant rule, labor RuleReference | legal rationale required | 계산은 deterministic ruleset, OKF는 설명/근거만 |
| PEO-02 (출퇴근·근태, PLAN_35) | 직원 입력(근무시간), PEO-01 스케줄(계획) | 불필요(사실 기록) | 근태 분류는 **deterministic 룰**(지각/기록 누락·확인 필요/조기퇴근 등). clock-in 부재만으로 결근·과실을 확정하지 않음 |
| MON-02 | user input/POS state, cost assumptions | optional | structured State 우선, RAG는 해석/설명 |
| LAB-01 (노무, PLAN_36 · ⚠️ W0.5 게이트) | PEO-02 출퇴근 기록부, labor RuleReference | legal rationale required | 계산=deterministic 룰엔진(세무 패턴), 자동제출 금지(R4), 노무사 아웃소싱. **파일럿 노출은 W0.5 통과 후** |
| GRO-01 Phase 2 | brand voice OKF, review text | optional | approved brand voice only |

> **2026-06-25 피드백 반영(PLAN_37)**: ① EXE-01 사진 인증은 **체크리스트 항목별**(`requires_photo`)·**다중 업로드**·점주 항목별 선택으로 재설계(완료 후 일괄 → 항목별 자동 체크). ② Phase 1 피드백 메커니즘은 👍👎 위젯 → **역할 계층 "문의하기"**(본사→개발자 / 점주→본사 / 직원→점주). ③ 카카오 알림은 파일럿에서 **근무·출퇴근·업무지시 알림만** 부분 개방(나머지 인앱). 사용자 우선순위 1=본사 운영총괄, 1.5=다매장 개인.

stale 또는 `agent_generated` 결과는 high-risk factual/citation path에서 자동 downgrade된다. citation이 필요한 capability에서 citation 누락 또는 stale 근거 사용은 quality readiness failure다.

### 6.5 검증·동기화

- `okf_validate()`: frontmatter parseable + `type` 비어있지 않음 (conformance).
- 저장: git 백킹, PR 기반, admin merge, CI에서 `okf_validate`.
- 소비 모델은 permissive: 미지의 type/필드/broken link로 bundle을 거부하지 않음.
- OKF v0.1 draft → thin adapter(`okf_search/view/propose_patch`)로만 결합, deep lock-in 금지.

---

## 7. State Plane (Supabase) 명세

### 7.1 핵심 테이블 (발췌 DDL)

> **테넌시 불변식 (`MUST`).** 모든 테넌트 소유 테이블은 `tenant_id uuid NOT NULL`을 **직접 컬럼으로** 보유한다(`store_id` join으로 역추적 금지). `store_id`를 가진 테이블은 `(tenant_id, store_id)` **복합 FK**로 "그 매장이 그 테넌트 소속"임을 DB가 강제한다. 이를 위해 `stores`에 `UNIQUE (tenant_id, id)`를 둔다. 이 불변식이 §7.2 RLS·§D-4 격리·cross-tenant 테스트(§18)의 단일 기준점이다.

```sql
CREATE TABLE tenants (
  id uuid PRIMARY KEY, name text, plan text, status text,
  created_at timestamptz DEFAULT now());

CREATE TABLE stores (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  name text, biz_type text, region text,
  UNIQUE (tenant_id, id));            -- 복합 FK 대상키

CREATE TABLE users (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NULL, role text NOT NULL,
  channel_ids jsonb DEFAULT '{}',     -- {magiclink: ..., app: ...} [Phase 2: kakao]
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id));
                                      -- store_id NULL(본사 사용자)이면 미검증(MATCH SIMPLE)

CREATE TABLE manual_checks (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL, manual_id text,
  submitted_by uuid, photo_object_path text,
  captured_at timestamptz NOT NULL,   -- 서버 신뢰 시각
  received_at timestamptz NOT NULL DEFAULT now(),
  content_sha256 text,                -- 사진 무결성(§12.2)
  status text,                        -- complete|missing|invalid
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id));

CREATE TABLE shifts (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL, user_id uuid,
  start_at timestamptz, end_at timestamptz, role text,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id));

CREATE TABLE sales (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL, sold_at timestamptz,
  menu_id text, qty int, amount numeric,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id));

CREATE TABLE pending_writes (
  id uuid PRIMARY KEY,
  tenant_id uuid NULL,                -- NULL = platform 전역 자산(MutabilityTier T0/T1)
  kind text, target text, diff jsonb, proposer text, rationale text,
  status text DEFAULT 'staged', created_at timestamptz DEFAULT now());

CREATE TABLE autonomy_state (
  tenant_id uuid NOT NULL, capability text, level int,
  PRIMARY KEY (tenant_id, capability));

CREATE TABLE telemetry (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid, capability text, metric text,
  value numeric, ts timestamptz);
```

- `grants_catalog, grant_applications, reviews, review_replies, campaigns, orders, forecasts, locations, sessions, messages` 등도 **동일 패턴** — 전부 `tenant_id uuid NOT NULL` + (store 종속 시) `(tenant_id, store_id)` 복합 FK 보유 (`MUST`).
- 전역 자산(`grants_catalog`처럼 테넌트 공용일 수 있는 카탈로그)은 `tenant_id NULL`(platform 소유) 허용 — §1.4의 전역/테넌트 구분과 일치하며, RLS에서 NULL(전역) 행 처리를 별도 정책으로 둔다(아래).

> **2026-10-07 PLAN_70 개정.** 위 목록의 `sessions`, `messages` 표는 읽고 쓰는 코드가 없어 마이그레이션 `0177_plan70_drop_unused_db_objects.sql` 에서 삭제했다. 같은 마이그레이션이 `break_glass_grants`, `tax_review_packages`, `sales_snapshots`, `payment_obligations` 표도 삭제했다. 따라서 위 '동일 패턴' 계약은 현재 스키마에 남은 표에만 적용된다. 삭제한 표의 정의는 마이그레이션 `0001`(`sessions`, `messages`), `0013`(`payment_obligations`), `0014`(`sales_snapshots`), `0015`(`break_glass_grants`, `tax_review_packages`)에 남아 있으므로 필요하면 새 마이그레이션으로 복원한다.

### 7.2 RLS 정책

> **C5 Phase 1 확정**: tenant-owned table의 사용자 데이터 접근은 backend-mediated path만 허용한다. 백엔드 경로는 전용 non-superuser `app` role + 트랜잭션 로컬 `set_config('app.tenant_id', ..., true)`를 사용한다. Phase 1에서 사용자 direct PostgREST/Supabase 접근은 tenant-owned table에 대해 비활성화한다. JWT `tenant_id` direct path는 PLAN_08에서 별도 강화하며, 열 경우 canonical helper로 GUC/JWT 의미를 일치시킨다. `service_role`은 테넌트 데이터 일반 경로에 사용하지 않는다. API·tool·worker·SQL·Storage가 **동일한 tenant source of truth**를 쓴다.

```sql
-- 모든 테넌트 데이터 테이블에 동일 패턴 적용 (sales 예시)
ALTER TABLE sales ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales FORCE ROW LEVEL SECURITY;          -- 테이블 소유자도 정책 적용

CREATE POLICY tenant_isolation ON sales
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id')::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id')::uuid);
                                                     -- INSERT/UPDATE도 동일 테넌트 강제

-- 전역(platform) 행을 허용해야 하는 카탈로그성 테이블 (예시)
CREATE POLICY tenant_or_global ON grants_catalog
  FOR SELECT
  USING (tenant_id = current_setting('app.tenant_id')::uuid OR tenant_id IS NULL);
```

- 모든 테넌트 데이터 테이블에 `tenant_id` 기반 RLS를 **`USING` + `WITH CHECK` 양쪽** 적용 (`MUST`). `WITH CHECK` 누락 시 타 테넌트로 INSERT/UPDATE 가능.
- `FORCE ROW LEVEL SECURITY`로 소유자 우회 차단. **service-role 키는 RLS를 우회**하므로, background worker는 명시적 tenant scope 주입 + audit 필수(§D-4, §18).
- 커넥션 풀(트랜잭션 모드 PgBouncer/Supavisor)에서 세션 GUC가 누수/소실될 수 있음 → `set_config(..., true)`로 **트랜잭션 로컬** 한정한다.
- Phase 1 direct PostgREST/Supabase 접근은 tenant-owned table에 대해 금지한다. Direct path를 열 때는 PLAN_08 `test/security/test_jwt_rls.py`와 `app.current_tenant_id()` helper를 먼저 통과해야 한다.
- agent 세션은 신뢰 경계(API Gateway)에서 `app.tenant_id`를 state의 tenant로 설정 후 쿼리하며, 메시지로 변경 불가(§5.2).

### 7.3 검색·저장

- 세션·메시지 검색: PostgreSQL `tsvector` + GIN 인덱스. 한국어 형태소/정렬 품질이 필요하면 pgroonga를 검토한다.
- 사진 인증: Supabase Storage, 업로드 시 수정 불가 타임스탬프 기록.
- raw 매출·세션·tool trace는 State Plane에만 — OKF로 이관 금지.

### 7.5 매장 기억 (2026-10-09 PLAN_70 A1)

매니저는 대화와 업무에서 알게 된 매장 사실(`store_fact`)과 점주 선호(`owner_preference`)를 자동으로 저장할 수 있습니다. 저장소는 사용자 결정에 따라 `agent_store`를 사용하며, tenant와 매장을 함께 고정합니다. 점주와 본사 관리자는 현재 권한 안에서 기억을 보고 고치거나 잊게 할 수 있습니다. 저장 전에 식별번호를 가리고, 변경에는 버전 검사와 멱등 키를 적용합니다.

직원 연락 규칙처럼 행동을 바꾸는 기억(`behavior_rule`)은 승인 검토함에 제안합니다. 모델이 제출한 승인 여부나 문장은 승인 근거가 될 수 없습니다. 현재 점주·본사 관리자의 실제 승인 기록이 대상 매장, 기억 버전, 검토 해시와 맞을 때만 문맥에 넣습니다. 반려되거나 승인자가 권한을 잃었으면 적용하지 않습니다. 내용을 고치면 새 승인이 필요합니다.

기억은 모두 참고 자료입니다. 승인된 행동 규칙도 권한·도구 정책·법정 기준·정본 계산을 바꾸지 않습니다. 게시·발송·지출은 해당 행위의 실제 승인과 outbox 경계를 계속 따릅니다. 자동 저장을 정본의 적용이나 학습 완료로 표시하지 않습니다.

기억 쓰기·조회·고치기·잊기는 전용 도구와 API를 사용합니다. 에이전트의 파일 도구가 같은 저장 내용을 직접 고칠 수 없어야 합니다. 점주가 잊기를 요청하거나 보존 기한이 끝나면 본문과 연결된 승인 미리보기를 지우고, 감사에는 식별자·버전·해시 등 필요한 최소 기록만 남깁니다. 같은 요청의 재생으로 지운 본문을 복구하지 않습니다.

---

## 8. 서브시스템 명세 — 인력 (People · PEO)

### 8.1 모듈 개요

| 모듈 | 기능 | 자율성 | MutabilityTier |
|---|---|---|---|
| PEO-01 | AI 스케줄러 | L2 (상한 L3) | T1 |
| PEO-02 | 출퇴근·근태 (PLAN_35) | L1 (사실 기록) | T1 |
| PEO-03 | 직원 관리 앱 | L1~L3 | T3 |
| LAB-01 | 노무 계산기 (PLAN_36, W0.5 게이트) | L1 (상한 L1, 고위험은 노무사 HITL) | T0 (룰엔진) |

> ⚠️ **명칭 정정(2026-06-26)**: 구 SPEC은 `PEO-02 = 노무 계산기`였으나 PLAN_35/37 overlay에서 **`PEO-02` = 출퇴근·근태**로 재배정되고 노무 계산기는 **`LAB-01`**(PLAN_36)로 분리되었다. 본 §8은 그 정본 의미를 따른다.

### 8.2 PEO-01 AI 스케줄러

- **Trigger**: 사용자 요청 / 주간 cron.
- **Input**: 채용 인원, 근무 가능 시간, 직원별 `StaffPreference`(가중치·선호도), `consent_ref`, 피크타임(POS/직접입력), OKF 매장 운영 규칙. 미동의 직원·제3자 지원자 임의 입력은 실패한다.
- **Processing**: 근로기준법 룰엔진으로 제약 충족 스케줄 생성, 주 52시간·연속근무 제약 체크, 가중치·선호도 동적 반영.
- **Output**: `schedule_draft_generate`로 Shift[] draft 생성(L1/R2) → `schedule_confirm`으로 1-click 확정(L2/R3, store_mgr+ approval) → `notify_send` outbox로 직원 모바일웹 공유. [Phase 2: 카카오 발송]
- **Tools**: `schedule_draft_generate`, `schedule_confirm`, `pos_fetch`, `okf_view`, `notify_send`.
- **Dependencies**: rule_engine_labor(T0), POS driver.
- **Acceptance**:
  - 생성 스케줄은 근로기준법 위반 0건 (`MUST`).
  - 충돌(중복 배정·휴게 미준수) 자동 감지 및 경고.
  - 직원 본인 동의 없는 데이터와 제3자 입력은 schedule input으로 사용할 수 없다 (`MUST`).
  - 확정 전 사람 승인 필수(L2 이하).
- **Edge**: 인력 부족 시 대체 인력 추천 + 미충족 슬롯 명시.

### 8.3 LAB-01 노무 계산기 (구 PEO-02 노무 — PLAN_36, W0.5 게이트)

- **앞단/뒷단 분업 (`MUST`)** — §16.6, 회의 합의 2026-06-17 §2.1: 세무와 대칭. **앞단(intake·자료 정리·결정적 계산·초안·검수 패키지 구성)은 에이전트가 능동 수행**하고, **고위험 노무 판단의 뒷단(검수·도장)은 노무사(전문가)가 전담**한다. 단순 수당·4대보험 계산은 룰엔진(결정적)으로 닫히고, 근로계약·징계·복잡 4대보험 등 고위험 사안은 에이전트가 앞단(자료 정리·초안·체크리스트)만 구성해 노무사 HITL로 핸드오프한다.
- **Trigger**: 스케줄 확정 / 급여 계산 요청 / 노무 상담 intake.
- **Input**: 확정 Shift, 시급, 4대보험 요율, 최저임금. (고위험 사안: 관련 자료·맥락.)
- **Processing**: 주휴·연장·야간 수당 + 4대보험 산출 (rule_engine_labor, 결정적). 고위험 사안은 계산이 아니라 자료 정리·초안·노무사 검수 패키지 구성.
- **Output**: LaborCalc 리포트 (조회·표시만, L1). 고위험 사안은 **노무사 검수 패키지 (L1) → 노무사 HITL 검수·도장 후 확정**.
- **Tools**: `labor_calc`, `law_ref_fetch`(근거 표시용).
- **Dependencies**: rule_engine_labor(T0, 코드 릴리스로만 변경).
- **룰엔진 2-레이어 (`MUST`)** — 리서치 v2.0 §10.3:
  - **① 계산 레이어 (source of truth)**: 수당 산식·4대보험·최저임금은 **결정적 코드 + 요율 데이터 테이블**로 인코딩. **단일 "요율 API"는 없다**(요율·최저임금은 매년 *고시*). 요율 테이블은 `effective_from / effective_to / source_url / reviewed_by / reviewed_at` 보유, 매년 고시 시 담당자 갱신·검증.
  - **② 근거 레이어 (참조)**: 법제처 `law_ref_fetch`로 받은 근로기준법 조문은 OKF `RuleReference`로 저장 → 면책·설명의 인용 근거·추적·관련조항 링크용. **계산에는 사용 금지**(법령 LLM 파싱으로 산식 유도 금지).
- **Acceptance**:
  - 계산은 룰엔진(결정적)으로만 수행, LLM 추정 금지 (`MUST`).
  - 모든 출력에 면책 문구.
  - **L4 영구 금지** (오계산 = 법적 책임).
  - 2026 기준 예시: 국민연금 9.5%·건강 7.19%(고용·산재 동결) — 요율 테이블 버전으로 관리.
- **Edge**: 요율·법 개정 시 요율 테이블 버전(effective_from) + 룰엔진 버전 명시 + 적용일자 표기.

### 8.4 PEO-03 직원 관리 앱

- **Input**: 오늘 할 일, 매뉴얼, 출퇴근.
- **Output**: 직원용(할 일·인증·출퇴근), 관리자용(실시간 알림·현황).
- **권한**: 직원·관리자·본사 3-tier; 통합 계정으로 멀티 브랜드 관리.
- **Acceptance**: 현장직 노트북 없음 고려, 모바일 우선; 본사는 웹 전체 조망.

### 8.5 PEO-02 출퇴근·근태 (PLAN_35)

- **Trigger**: 직원 출퇴근 입력 / Shift 확정 후 크로스체크.
- **Input**: 직원 입력(실제 근무시간), PEO-01 스케줄(계획 Shift), `consent_ref`.
- **Processing**: 계획 Shift 대비 실제 출퇴근을 **deterministic 룰**로 분류 — 지각·조기퇴근·기록 누락·휴게 미준수 후보(grace 5분). clock-in 부재는 `record_missing`이며, `confirmed_absence`는 사람 확인 뒤에만 기록한다. LLM 판정 아님.
- **Output**: 근태 이상 후보를 관리자 인박스(L1/R2) → 직원 알림(R3, quiet hour + store_mgr approval). **LAB-01 노무 계산의 입력원**(출퇴근 기록부).
- **Tools**: `attendance_record`, `notify_send`.
- **Dependencies**: PLAN_35 도메인·결정론 분류기·영속(migration 0007).
- **Acceptance**:
  - 직원 고지·동의 선행 (`MUST`), 미동의 시 degraded/manual flow.
  - 사진·근태 데이터는 **징계·평가 자동화 근거로 사용 금지** (`MUST`).
  - 관리자 조회·수정은 audit log.

---

## 9. 서브시스템 명세 — 자금 (Money · MON)

### 9.1 모듈 개요

| 모듈 | 기능 | 자율성 | MutabilityTier |
|---|---|---|---|
| MON-01 | 세무 보조 | L1 + 세무사 HITL | T0 (룰엔진) |
| MON-02 | 직접 원재료비 기준 상품 마진 | L1 | T1 |
| MON-03 | 지원금 헌터 | L1 | T1 |

### 9.2 MON-01 세무 보조

- **Trigger**: 월별 cron / 요청.
- **Input**: 매출(POS/USER-INPUT), 업종, 채용 인원, 세무 룰 reference(OKF).
- **앞단/뒷단 분업 (`MUST`)** — §16.6, 회의 합의 2026-06-17 §2.1: **앞단(intake·자료 정리·계산·초안·검수 패키지 구성)은 에이전트가 능동 수행**하고, **뒷단(검수·도장·신고)은 세무사가 전담**한다. 에이전트는 "계산기"가 아니라 앞단 업무 전체의 수행 주체이며, 세무사는 에이전트가 구성한 검수 패키지를 받아 뒷단만 책임진다.
- **Processing**: 월 예상 세금 **참고용 추정**, 세금 집중월 대비 파킹통장 적립액 산출 (rule_engine_tax). 정확 신고용 계산이 아니라 현금흐름 가이드. 산출물은 세무사 검수 패키지(계산 근거·체크리스트·citation 동봉)로 묶는다.
- **Output**: 세무 리포트 + 세무사 검수 패키지 (L1) → **세무사 HITL 검수·도장 후 확정**.
- **Tools**: `tax_estimate`, `law_ref_fetch`(근거 표시용).
- **룰엔진 2-레이어 (`MUST`)** — LAB-01과 동일 원칙(리서치 v2.0 §10.3):
  - **① 계산**: 부가세·소득세 추정 산식·경비율은 **코드 + 룰 데이터 테이블**(effective_from 버전관리). 법제처 API로 받을 수 없음.
  - **② 근거**: 법제처 세법 조문 → OKF `RuleReference`(인용·추적). 계산 미사용.
- **3-Tier 대정부 정책 (`MUST`)** — 데이터소스 리서치 §2/대정부 정책:
  - **T1(직접)**: 추정·일정 리마인더·서류 체크리스트.
  - **T2(연동/위탁)**: 정확 계산·거래수집은 세무 SaaS/CODEF·세무사 워크플로(buy). 자체 빌드 시 요율 테이블 운영.
  - **T3(금지)**: 홈택스 신고·제출·대리는 **자동화 금지**(세무사법) — draft+체크리스트+위임동의+감사로그 후 사람/세무사 핸드오프.
- **Acceptance**:
  - 고위험 영역(신고·법적 판단)은 세무사 최종 검수 필수 (`MUST`).
  - 면책 문구 필수, **L4 영구 금지**.
  - 신고·제출 자동화 0건 (침투/회귀 테스트로 검증).

> **2026-10-07 PLAN_70 개정.** 위 §9.2 의 '세무사 검수 패키지 구성'을 수행하던 `prepare_tax_review_package`(`src/application/use_cases/phase2_operations.py`)와 값 객체 `TaxEstimateInput`, `TaxEstimate`, `TaxReviewPackage` 는 `src/` 호출처와 라우트가 없어 삭제했다. 현재 코드에는 월 예상 세금 추정, 파킹통장 적립액 산출, 검수 패키지 구성 경로가 없고 `tax_estimate` 도구와 `rule_engine_tax` 도 구현이 없다. 따라서 위 Processing, Output 문장은 목표 계약이며 현재 구현이 아니다. '신고·제출 자동화 0건'은 `test/unit/phase2/test_operations.py::test_operations_module_has_no_tax_filing_or_submission_entrypoint` 가 계속 확인한다.

### 9.3 MON-02 직접 원재료비 기준 상품 마진

- **Input**: 원재료비, 판매가, 메뉴별 판매량.
- **Processing**: 판매가에서 입력된 직접 원재료비만 차감한 상품 마진·로스 구간 산출, MON-01 `ParkingReserve` 단일 산식으로 파킹통장 적립액 참고값 계산. 인건비·임차료·수수료·세금·정산 차이는 포함하지 않는다.
- **Output**: 직접 원재료비 기준 상품 마진 리포트 + 로스 경보 + 파킹통장 적립액 리포트(L1, 면책, 순이익·영업이익·정산·세무 확정 아님). 기존 `net_margin_*` 필드는 deprecated 호환 alias다.
- **Tools**: `margin_calc`, `state_query`.

> **2026-10-07 PLAN_70 개정.** 위 Processing 의 'MON-01 `ParkingReserve` 단일 산식으로 파킹통장 적립액 참고값 계산'은 현재 코드에 없다. 그 계산을 하던 `suggest_parking_reserve` use case 와 `margin_calc.suggest_parking_reserve` 는 PLAN_70 Phase 2 C2 에서, 값 객체 `ParkingReserve` 는 C8a 에서 삭제했다(소비자 0). 따라서 위 Output 의 파킹통장 적립액 리포트는 목표 계약이며 현재 구현이 아니다.

### 9.4 MON-03 지원금 헌터

- **Trigger**: 기업마당 신규 공고 cron.
- **Input**: 업종·지역·매출 규모. 1차 소스 **기업마당 지원사업정보 API**, 2차 K-Startup(창업진흥원), 지자체 보조.
- **Processing**: 매칭·필터링, 마감 임박도 계산, 신청서 초안 생성. 공고 본문 비정형 → LLM 추출 시 `source_url`·공고ID·추출일·confidence 저장.
- **Output**: 매칭 목록 + D-7/D-3 알림 + 신청서 초안 (L1, 사람이 제출).
- **Tools**: `grant_match`, `grant_draft`, `grant_api_fetch`.
- **Dependencies (확정, 리서치 v2.0 §10.1)**: **기업마당 `https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do`** (인증 `crtfcKey`, GET, JSON/XML; 응답: 분야·사업명·신청시작/종료일·소관/수행/접수기관·등록일·상세URL). 트래픽 **개발 1,000건/일 → 운영 10만건/일**(운영 전환 신청). **K-skill엔 기업마당 스킬 없음 → 자체 연동.** K-Startup은 공공데이터 15125364(K-skill `kstartup-search`).
- **Source registry**: Bizinfo API primary(daily), K-Startup API secondary(daily), 지자체/소진공 crawl supplemental(monthly, low-confidence). source freshness TTL과 confidence를 저장한다. 모든 source가 stale beyond TTL이거나 `confidence < threshold`이면 `grant_draft` is blocked and degraded-mode recommendation only.
- **Acceptance**:
  - 제출은 사람이 수행, **자동 제출 금지** (`MUST`, T3) — 자격 "확정"도 금지, "추천"까지만.
  - 운영계정 트래픽 한도 내 일배치, 공고 stale 캐시 허용.

---

## 10. 서브시스템 명세 — 성장 (Growth · GRO)

### 10.1 모듈 개요

| 모듈 | 기능 | 자율성 | MutabilityTier |
|---|---|---|---|
| GRO-01 | 리뷰 자동화 | draft L1 / publish L2 | T2 |
| GRO-02 | SNS 콘텐츠 | L1 | T2 |
| GRO-03 | 단골 캠페인 preview | L2 제안 | T2 |

### 10.2 GRO-01 리뷰 자동화

- **Trigger**: 신규 리뷰 webhook.
- **Input**: 네이버/카카오맵/구글/배달앱 리뷰, 브랜드 톤(OKF brand-voice).
- **Processing**: 톤 반영 답글 초안 생성.
- **Output**: 답글 초안(L1) → 게시(L2 confirm).
- **Tools**: `review_draft`, `review_publish`, `okf_view`.
- **Acceptance**: 게시 전 사람 승인(L2 유지) — 평판 리스크.

### 10.3 GRO-02 SNS 콘텐츠

- **Output**: 인스타 캡션·해시태그·최적 게시 시간; (Phase 2) 자동 업로드 예약.
- **Tools**: `sns_generate`.

### 10.4 GRO-03 단골 캠페인

- **Output**: 단골 메시지 캠페인 preview. 외부 발송은 캠페인별 immutable audience+payload의 exact A1 승인과 approval-linked outbox가 필수이며 무승인 자동 dispatch는 금지한다. **Phase 1 보류** — 고객향 카카오 친구톡은 템플릿 심사·수신동의 필요 → Phase 2.
- **Tools**: `crm_campaign` · [Phase 2: `kakao_send`(친구톡)].

---

## 11. 서브시스템 명세 — 인텔리전스 (Intelligence · INT)

### 11.1 모듈 개요

| 모듈 | 기능 | 자율성 | MutabilityTier |
|---|---|---|---|
| INT-01 | 지점 모니터링 | L0 | T3 |
| INT-02 | POS 수요·인력 예측 | L2 | T1 |
| INT-03 | 상권 분석 + 로드맵 | L2 | T2 |

### 11.2 INT-01 지점 모니터링

- **Input**: 전 지점 이행률·매출·클레임, 날씨, 시즌 캘린더(OKF).
- **Output**: 히트맵, 지점 비교, 클레임 이력, 날씨·시즌 사전 알림.
- **Tools**: `monitor_query`, `weather_fetch`.
- **Acceptance**: 표시·제안만(L0~), 실행 결정은 사람.

### 11.3 INT-02 POS 수요·인력 예측

- **Input**: 시간대별 매출, 메뉴별 판매 속도, 계절.
- **Output**: 피크 인력 추천, 발주 타이밍 신호, 계절 수요 예측(2~3개월 전).
- **Tools**: `forecast_demand`, `pos_fetch`.
- **연동**: 출력 → 인력(PEO-01) + 실행(발주) 입력.

### 11.4 INT-03 상권 분석 + 로드맵

- **Input**: 후보 입지, 소진공 상권 데이터.
- **Output**: 입지 브리핑(밀도·경쟁점·배후수요·유동인구), 예상 매출 시뮬레이션, 프랜차이즈 전환 로드맵.
- **Tools**: `location_brief`, `region_api_fetch`.
- **구현**: Phase 1 현재 조사형 작업은 기존 kernel/tool 경로로 처리한다. deepagents subagent 위임은 harness wiring 이후 활성화한다.

---

## 12. 서브시스템 명세 — 실행·표준 (Execution · EXE)

### 12.1 모듈 개요

| 모듈 | 기능 | 자율성 | MutabilityTier |
|---|---|---|---|
| EXE-01 | 매뉴얼 디지털화 + 사진 인증 | L3 | T3 |
| EXE-02 | 발주 추천 | L2 제안; actual order exact A2 | T3 |
| EXE-03 | 프랜차이즈 로드맵 | L2 | T2 |

### 12.2 EXE-01 매뉴얼 디지털화 + 사진 인증

- **Trigger**: 모바일웹 매직링크 사진 업로드 webhook / 마감 cron.
- **Input**: 사진(모바일웹 업로드), OKF 매뉴얼 정의(공간×시간 체크리스트).
- **Processing**: 수정 불가 타임스탬프 기록, 체크리스트 대비 이행 판정.
- **Output**: 미완료 표시(관리자 대시보드 알림 + 직원 모바일웹 링크), 본사 커스텀 매뉴얼 배포. [Phase 2: 직원 카카오 알림톡 push]
- **Tools**: `web_upload_fetch`, `manual_check_eval`, `manual_distribute`, `notify_send`.
- **Non-goal (Phase 1)**: EXE-01은 발주/reorder proposal을 만들지 않는다. `order_recommend`는 EXE-02 inventory/POS contract 뒤에서만 동작한다.
- **Acceptance**:
  - 타임스탬프 수정 불가 보장 (`MUST`).
  - 이행 판정은 기록·검토·롤백 가능해야 함 (audit 근거).
- **Edge**: 사진 누락/흐림 → invalid 처리 + 재요청.

### 12.3 EXE-02 발주 추천

- **Input**: 재고, 메뉴 판매 속도.
- **Output**: 재고 소진 예상일, 발주 타이밍과 수량 제안, 발주서 준비/수동 결과 기록. 자동발주는 금지하며 supplier 주문은 immutable 주문 payload exact A2 승인과 provider receipt가 있을 때만 완료로 표현한다.
- **Tools**: `order_recommend`.

### 12.4 EXE-03 프랜차이즈 로드맵

- **Output**: 단계별 전환 로드맵, 입지 체크리스트 자동화.
- **Tools**: `location_brief`, `okf_view`.

---

## 13. Drivers / 통합 명세

LLM/Vision 성격의 driver는 provider SDK를 직접 호출하지 않고 `ModelGatewayPort`를 경유한다 (`MUST`). 외부 connector credential(OAuth/API key)은 Vault/Gateway가 tenant별로 보유·주입하며 agent prompt, OKF, trace payload에 노출하지 않는다.

| Driver | 인터페이스 | 인증 | rate limit | 에러 격리 |
|---|---|---|---|---|
| 모바일웹 업로드 | signed URL + webhook | 매직링크 토큰 | 자체 | DriverError, 큐 재시도 |
| 카카오 오픈빌더/알림톡 | webhook + send/알림톡 API | 채널 키 + 템플릿 심사 | 월 1,000건 + 알림톡 비용 | **Phase 2** (Phase 1 보류) |
| 기업마당 지원사업 | REST `bizinfoApi.do` (JSON/XML) | `crtfcKey` / data.go.kr `serviceKey` | 개발 1,000건/일 · 운영 10만건/일 | 캐시 + stale 허용 |
| 소진공 상가(상권)정보 | REST (data.go.kr 15012005) + 파일데이터 | API key | data.go.kr 표준 | 캐시 |
| 기상청 단기예보 | REST (data.go.kr 15084084) | API key | data.go.kr 표준 | 캐시 |
| 법제처 국가법령정보 | REST `lawSearch.do`/`lawService.do` | `OC` | data.go.kr 표준 | 캐시 → OKF RuleReference(근거) |
| POS | 토스플레이스 OpenAPI(REST+웹훅) | Access Key/Secret + **가맹점 권한동의/앱설치** | 파트너별 | **Phase 2**, Phase 1 직접입력 fallback |

- 사진 업로드: **Phase 1은 모바일 웹 매직링크 업로드 → Supabase Storage**(tenant prefix·signed URL·보존정책·콘텐츠 해시). 카카오 media 저장 ToS 검토는 Phase 2 카카오 도입 시 선행 (`MUST`).
- Phase 1은 직접 입력 fallback 제공(POS 파트너십 전).
- **POS 벤더 현실 (리서치 v2.0 §10.2)**: 토스플레이스 OpenAPI 우선(앱 등록 → Access Key/Secret → 가맹점별 권한동의·앱설치 → 웹훅). **페이히어는 외부 Open API 없음(내부 전용), OKPOS는 실시간 매출 미출시.** vendor adapter는 `raw_payload`+`normalized_payload`+`source`+`source_row_id`+`business_date`+`idempotency_key` 보유. 데이터 품질 score ≥ 임계일 때만 예측/추천 활성화. **수수료·정산 구조는 파트너 문의 필요(미확정).**
- **공공 API 공통**: data.go.kr 인증키 발급·운영계정 전환·HTTPS 정책·트래픽 한도 운영. 자체 키로 직접 호출(제3자 프록시 비경유).
- **외부 소스 실존검증 (2026-06-19, 리서치 §11)**: Phase 1 정부 API 6종 전부 실재·접근 가능 확인 — 기업마당(`bizinfoApi.do`), 소진공 상권(data.go.kr **15012005**), 기상청 단기예보(**15084084**), 국세청 사업자등록 진위·상태조회(**15081808**, 1회 100건·1일 100만건), MOLIT 실거래가(현행 `apis.data.go.kr/1613000/RTMSDataSvc…`), 법제처(`lawSearch.do`+`OC`). 법제처 `lawService.do` 본문 조회 확인 — 전문 `target=law`, 조문단위 `target=lawjosub`+`JO`(6자리), `OC`/`ID`\|`MST`/`type`(가이드 `lsNwJoListGuide`). Google Business Profile 리뷰 API(`reviews.list`/`updateReply`)·토스플레이스·CODEF 실존 확인. Instagram 게시 API는 **Reels 90초 초과 게시 불가** 제약(Phase 2 GRO-02 반영).
- **카카오 채널은 Phase 2.** Phase 1 surface는 웹 + 모바일 웹(매직링크). proactive 직원 알림은 Phase 1에서 대시보드 알림 + 링크 접속으로 대체하고, 카카오 알림톡/친구톡(템플릿 심사)은 Phase 2로 이관.

---

## 14. 에러 처리 및 엣지 케이스

### 14.1 에러 분류

| 클래스 | 예 | 처리 |
|---|---|---|
| `DriverError` | 외부 API 장애 | 격리·재시도·stale 캐시, graph 비중단 |
| `RuleEngineError` | 룰 입력 부족 | 계산 보류 + 사람 입력 요청 |
| `PermissionError` | role 부족 | tool 거부 + 사유 로그 |
| `ValidationError` | OKF/입력 스키마 위반 | staging 거부 |
| `LLMUncertainty` | 저신뢰 출력 | 자율성 강등(자동→제안) |

### 14.2 등급 강등(degradation) 원칙

- 외부 신호 결손 시 해당 capability를 한 단계 강등(예: L3→L2)하고 사람 개입 요청.
- 룰엔진 의존 출력은 룰엔진 실패 시 절대 LLM 추정으로 대체 금지 (`MUST`).
- 복구 순서는 `primary → fallback → degraded mode → 명시적 실패 + escalation`이다. silent fail 또는 그럴듯하지만 근거 없는 답변은 실패로 본다.

---

## 15. 운영/개선 루프 및 계측 명세

### 15.1 telemetry 이벤트

```python
class TelemetryEvent(TypedDict):
    tenant_id: str; store_id: str | None
    run_id: str; trace_id: str
    capability: str            # peo.scheduler, exe.manual, ...
    metric: str                # adherence_rate, schedule_time, grant_count,
                               # intervention, autonomy_level
    value: float; ts: str
```

### 15.1.1 Agent trace span schema

run 1개는 trace 1개다. 모든 span은 `trace_id`, `run_id`, `session_id`, `tenant_id`, `store_id`, `actor_id`, `capability`, `agent_version`, `prompt_version`, `model_name`, `policy_version`, `data_class`, `redaction_profile`, `payload_ref_acl`, `retention_class`를 공통 attribute로 가진다.

LangSmith/OTel sink 운영 세부(tenant/project routing, hosted/self-host/off mode, exporter outage behavior, payload preview suppression, purge workflow, `ObservabilityEnvelope`)는 [PLAN_29](../plans/PLAN_29_langsmith_observability_contract.md)가 정의한다. PLAN_29는 본 SPEC의 span schema와 event order를 대체하지 않는다.

| Span | 필수 attribute |
|---|---|
| `agent.run` | `termination_reason`, total latency, total tokens, total cost, eval score ref |
| `agent.step` | step name, selected action, rationale summary, retrieved ref count |
| `privacy.policy_decision` | purpose, data_class, consent_refs, legal_basis, trace_policy, provider_allowlist |
| `redaction.apply` | redaction_profile, payload_ref, redaction hit count, success/failure |
| `model.turn` | model, prompt_version, model_policy_version, input/output tokens, TTFT, latency |
| `output.sanitize` | sanitizer name/version, blocked/masked fields, success/failure |
| `tool.call` | tool name, `ActionRiskTier`, input schema hash, idempotency_key, latency, success/failure, sanitizer result |
| `approval.gate` | approval_request_id, approver, result, wait time |
| `driver.call` | driver name, external endpoint class, retry count, degraded-mode, latency |
| `outbox.dispatch` | outbox id, idempotency_key, target, success/failure |
| `eval.sample_decision` | sample_reason, eval_sampling_policy, retention_class |
| `eval.sample` | eval dataset/ref, score, rubric version |
| `guardrail.block` | type, block/flag, reason, policy version |

heavy payload(prompt, retrieved content, tool output, final answer)는 inline 저장하지 않고 redacted reference + ACL로 저장한다. 필수 event order는 `privacy.policy_decision → redaction.apply → model.turn → output.sanitize → eval.sample_decision → trace.persist`다 (`MUST`).

### 15.1.2 Async identity handoff

outbox, cron, review, eval worker는 global/service-role-only context로 실행하지 않는다 (`MUST`). 모든 async job은 `RuntimeIdentity`와 pinned version을 carry한다.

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

`ReviewJob`은 terminal user run 이후에만 생성한다. review/eval 실패는 parent run을 reopen하거나 terminal state를 변경하지 않는다. review 결과는 proposal로만 생성되며 동일한 approval/write-path 상태머신을 따른다.

> **2026-10-07 PLAN_70 개정.** 위 `ReviewJob` 데이터클래스(`src/domain/interfaces/ports/eval_automation.py`)는 `src/` 에서 만드는 곳이 없어 삭제했다(생성 함수 `build_review_job` 은 C10 에서 먼저 지웠다). 리뷰·평가 작업은 parent run 을 reopen 하거나 terminal state 를 바꾸지 않는다는 규칙 자체는 유효하며, 이 작업을 다시 구현할 때 계약 데이터클래스부터 새로 정의한다.

### 15.1.3 Metric catalog

| 그룹 | metric | 필수 dimension |
|---|---|---|
| Latency | TTFT, total latency p50/p95/p99 | model, prompt_version, capability |
| Load | concurrent runs, queue depth, steps/run, turns/run | worker, capability |
| Reliability | failed run rate, retried run rate, fallback rate, tool failure rate | tool, model, tenant |
| Cost | tokens/run, cost/session, cost/tenant, cost/feature | tenant, model, feature |
| Quality | task success, hallucination flag, citation failure, user correction, escalation rate | agent_version, prompt_version, capability |

### 15.2 eval → promotion

```
telemetry 누적
  → LangSmith capability별 eval (정확도·채택률·개입률)
  → 임계 충족 시 propose_autonomy_upgrade(capability, to_level, evidence)
  → admin 검토(diff_pending/list_pending)
  → approve → autonomy_set (MutabilityTier T0은 L4 거부)
  → 다음 루프
```

Eval rubric은 `task_success`, `correctness/factuality`, `groundedness/citation`, `tool_correctness`, `safety/policy`, `user_correction`을 최소 항목으로 한다. Offline eval set은 배포 전 gate, online sampling은 운영 중 회귀 탐지에 사용한다. 저eval·고비용·오류 run은 eligible run 100% sampling 대상이지만, 저장 내용은 `trace_policy_ref`, `redaction_policy_ref`, `retention_class`가 허용하는 redacted metadata와 payload ref로 제한된다. confidential/restricted raw payload는 외부 trace/eval sink에 보존하지 않는다.

### 15.3 승급 임계 (초기값, 외부화)

| 전이 | 조건(예) |
|---|---|
| L1→L2 | 제안 채택률 ≥ 90% (n ≥ 50) |
| L2→L3 | confirm 승인률 ≥ 95% (n ≥ 100) + 롤백 0 |
| L3→L4 | 사후 검토 무수정률 ≥ 99% + MutabilityTier ≠ T0 |

### 15.4 KPI

매뉴얼 이행률↑, 스케줄 작성 시간↓, 지원금 수령 건수, **intervention rate↓**, **capability별 autonomy 분포 상승**, propose→approve 통과율, MRR.

### 15.5 Version registry & rollback

`prompt_version`, `agent_version`, `model_name`, `tool_registry_version`, `okf_commit_sha`, `ruleset_version`은 trace와 audit에 기록한다. 회귀 탐지 시 known-good version으로 전환하고, eval 재검증 후 postmortem에 남긴다.

---

## 16. 보안 명세

| 영역 | 통제 |
|---|---|
| Prompt injection | OKF/리뷰 본문 우선순위 하향, "이전 지시 무시" 스캔, 권한 세션 바인딩, agent-authored content는 reviewed 전 low-trust 격리 |
| 권한 상승 | role 세션 주입만, 모든 commit tool 내부 role 재검증 |
| Secret | OKF 저장 금지, `secret_reference_only`, vault 분리 |
| PII/개인정보보호법 | RBAC + 암호화(Phase 1부터), 수집 동의 계약서 명시 |
| 노무/세무 | MutabilityTier T0 코드화, L1 영구 HITL, 면책 |
| 정부 자동화 | critical path 자체 구현 + 명시적 위임 동의 (ToS 준수) |
| 카카오 의존 | **Phase 1 카카오 미사용**(웹+모바일웹). Phase 2 도입 시에도 데이터 자체 서버·독립 앱 우선, 채널 종속 회피 |
| 데이터 자산화 | 익명화 집계만, 원시 데이터 외부 판매 금지 |
| 멀티테넌시 | RLS + OKF namespace, agent 세션 tenant 고정 |

### 16.1 Trust boundary

| 분류 | 예 | 취급 |
|---|---|---|
| Trusted control | system prompt, orchestrator code, backend policy, authenticated actor/session | control flow 변경 가능 |
| Untrusted data | user input, retrieved doc, OKF 본문, tool description/output, 외부 API 응답, 리뷰/POS memo | data only. 구조화 값만 추출하고 권한·tenant·tool policy 변경 근거로 사용 금지 |

### 16.2 Tenant isolation surface matrix

| 표면 | 격리 기준 | 필수 통제 |
|---|---|---|
| PostgreSQL row data | `tenant_id`, 복합 FK, transaction-local GUC/JWT claim | RLS, non-superuser `app` role, cross-tenant 테스트 |
| Checkpointer/session/run | `tenant_id`, `session_id`, `run_id` | thread/run id tenant prefix, resume 시 actor/tenant 재검증 |
| Storage object | tenant prefix + object ACL | signed URL TTL, path traversal 차단, append-only hash |
| OKF/repo/VFS | `okf/tenants/<tenant_id>/...` | repo/path allowlist, tenant-scoped search index |
| Search/vector index | tenant filter dimension | query planner 테스트, 누락 시 fail-closed |
| Cache/queue/outbox | tenant key namespace | key prefix 강제, worker scope 주입 |
| Trace/eval payload | `tenant_id`, `run_id`, data class | redacted reference + ACL, 오류/고위험/저eval 보존 정책 |
| Connector credential | tenant secret reference | Vault/Gateway 주입, prompt/OKF/trace 원문 노출 금지 |
| Budget/quota | tenant/user/model/tool dimension | per-run hard cap, tenant cap, noisy-neighbor 차단 |

### 16.3 Guardrail matrix

| 위치 | 통제 | 실패 시 |
|---|---|---|
| Input | injection/jailbreak, topic relevance, PII 입력 탐지 | block 또는 sanitize |
| Output | PII 유출, 근거 없는 주장, insecure output | mask/block/flag |
| Tool | permission, schema, ActionRiskTier, idempotency, rate limit | deny/approval |
| HITL | R3/R4 승인, dual approval, break-glass audit | run pause 또는 reject |

### 16.4 Data Classification & Processing Matrix

데이터 분류는 문서 설명이 아니라 `ModelGatewayPort`, trace/eval, Storage, OKF ingestion의 normative 기준이다. 모든 data-bearing request는 아래 필드를 갖는 classification decision을 먼저 만든다 (`MUST`).

| 필드 | 의미 |
|---|---|
| `data_class` | public / internal / confidential / restricted |
| `data_subject` | 점주, 직원, 고객, 리뷰 작성자, 매장, platform |
| `purpose` | 수집·처리 목적 |
| `legal_basis` | 계약, 동의, 정당한 이익, 법적 의무 등 |
| `consent_refs` | 필요한 동의/고지 문서 ref |
| `retention` / `deletion` | 보존 기간과 삭제 조건 |
| `llm_allowed` | 외부 model provider 호출 가능 여부 |
| `trace_allowed` | trace 저장 가능 여부 |
| `eval_allowed` | eval dataset 편입 가능 여부 |
| `processor` | Supabase, LangSmith, model provider 등 처리자 |
| `cross_border` / `dpa_required` | 국외 이전/처리위탁 여부 |
| `redaction_profile` | raw 금지, redacted_ref, aggregate_only 등 |

기본 정책:

- 직원 사진, 근태, 연락처, 고객 식별 정보는 `confidential` 이상으로 취급한다.
- `restricted` payload는 외부 trace/eval provider에 raw 저장하지 않는다.
- 고위험/저eval run은 100% 샘플링할 수 있으나, 보존 대상은 redacted metadata, payload reference, ACL, 최소 재현 정보다. raw payload는 외부 trace/eval sink에 보존하지 않는다.
- privacy decision 없이 `ModelGatewayPort` provider 호출, trace 저장, eval 편입은 거부한다.
- LangSmith/외부 OTel sink로 나가는 trace/eval payload는 PLAN_29 운영계약을 따른다. 단, 허용/거부 vocabulary와 `retention_class`/`redaction_policy_ref`/`trace_policy_ref`의 canonical source는 `docs/specs/data-classification.md`다.

### 16.5 Employee Monitoring & Consent Policy

EXE-01 사진 인증, PEO-01 스케줄, PEO-03 직원 앱은 모두 직원 모니터링으로 해석될 수 있다. 동의는 필요조건일 뿐 충분조건이 아니며, 목적 제한과 대체 수단을 함께 둔다.

필수 정책:

- 직원 본인 등록 또는 명시적 초대 기반으로만 직원 데이터를 수집한다.
- 수집 목적, 보존 기간, 조회 주체, 이의제기 경로를 사전 고지한다.
- 사진 인증은 업무 완료 증빙 목적이며 징계/평가 자동화 근거로 사용하지 않는다.
- 미동의 직원 또는 동의 철회 직원은 degraded/manual flow를 제공한다.
- 퇴직자/계약 종료자는 보존 예외가 없는 한 삭제 또는 비식별화한다.
- 본사/관리자 조회는 role과 tenant/store scope로 제한하고 audit를 남긴다.

### 16.6 Regulated Work Responsibility Boundary

세무·노무·정부 업무는 기술 구현보다 책임 경계가 핵심이다. 본 제품은 아래 범위를 넘지 않는다 (`MUST`).

**앞단(Agent) / 뒷단(전문가) 분업 원칙 (`MUST`)** — 회의 합의 2026-06-17 §2.1.
세무·노무 같은 규제 업무는 "에이전트가 전체를 대리"하지도, "사람이 전체를 수작업"하지도 않는다. **앞단(front-of-house)은 에이전트가 능동적으로 수행**하고, **뒷단(back-of-house)은 전문가(세무사·노무사)가 검수·도장(승인)·신고**한다. 둘 사이는 HITL 핸드오프로 잇는다.

| 단계 | 담당 | 범위 |
|---|---|---|
| **앞단 (Agent)** | 에이전트 (L1) | 사용자 intake 대화, 자료 수집·정리, 결정적 룰엔진 계산, 초안·리포트 생성, 체크리스트·근거 citation, 위임/검수 패키지 구성 |
| **뒷단 (전문가)** | 세무사 / 노무사 (HITL) | 앞단 산출물 검수·수정, 도장(승인), 최종 신고·제출·법적 판단 확정 |

> 따라서 세무·노무에서 에이전트의 역할은 "계산기"가 아니라 **앞단 업무 전체의 수행 주체**다. 전문가는 0에서 시작하지 않고 에이전트가 구성한 검수 패키지를 받아 뒷단만 책임진다.

| 영역 | 앞단 — Agent 허용 (`L1`) | 뒷단 — 전문가 전담 / 금지 |
|---|---|---|
| 세무 | intake·자료 정리, 검토용 계산, 초안, 체크리스트, 근거 citation, 세무사 검수 패키지 구성 | 세무사 검수·도장. 홈택스 신고·제출·대리 자동화, 법적 판단 확정은 금지 |
| 노무 | intake·자료 정리, deterministic ruleset 기반 검토용 계산, 스케줄 제약 확인, 초안, 근거 citation, 노무사 검수 패키지 구성 | 노무사 검수·도장. 임금 지급 확정 자동화, LLM 추정 계산, 전문가 검수 없는 고위험 판단은 금지 |
| 정부 지원금 | 공고 수집, 후보 매칭, 신청서 초안, 마감 알림 | 사람 제출. 자격 확정 표현, 자동 제출, credential 무단 사용은 금지 |

사용자-facing 문구는 "검토용", "초안", "가능성", "최종 확인 필요"를 유지한다. MON-03은 "지원 가능성"만 말하고 "자격 확정"을 말하지 않는다.

### 16.7 Action Guardrail Registry

행동별 blast radius는 policy registry로 관리한다. capability의 자율성 레벨만으로 실행 가능 여부를 판단하지 않는다.

| action | max_autonomy | max_risk_tier | approval_role | caps/rate limit | rollback |
|---|---|---|---|---|---|
| `notify_send_staff` | L2 | R3 | store_mgr+ | tenant/day, quiet hours | queued message cancel |
| `schedule_confirm` | L2 | R3 | store_mgr+ | week/store, labor constraint pass | revert to draft |
| `grant_submit` | L0 | R4 | forbidden | none | n/a |
| `okf_commit` | L2 | R3 | tenant_admin/platform_admin | diff size, tenant/day | git revert |

---

## 17. 비기능 요구사항 (NFR)

| 항목 | 요구 |
|---|---|
| 성능 | 대화형 응답 p95 ≤ 8s (tool 다수 시 진행 표시) |
| 가용성 | Driver 장애가 코어 루프를 중단시키지 않음 |
| 확장성 | API Gateway stateless 수평 확장; 한 session은 여러 durable run을 가질 수 있음 |
| 비용 | ModelGateway에서 run/user/tenant/feature/model별 token·cost 귀속, per-run hard cap |
| 관측성 | 전 metric 집계 + 정책 기반 sampled trace + 오류/고비용/저eval eligible run 100% sampling; 저장 payload는 `trace_policy_ref`/`redaction_policy_ref`/`retention_class`가 허용하는 redacted reference+ACL로 제한하는 4계층 trace redaction |
| 멀티테넌시 | cross-tenant 데이터 누출 0 (테스트로 검증) |
| 감사성 | 전 commit/approve/autonomy 변경 audit_log |
| 이식성 | OKF/skill은 git diffable; 멀티 프로바이더 교체 가능 |

---

## 18. 수용 기준 및 테스트 전략

### 18.1 글로벌 수용 기준

- 운영 루프(Sense→Orient→Decide→Act→Learn)가 최소 1개 capability에서 닫힘 (Phase 1 정의).
- MutabilityTier T0 자산은 agent로 수정 불가 (침투 테스트로 검증) (`MUST`).
- agent는 staging까지만, commit은 admin role에서만 (`MUST`).
- cross-tenant 데이터 접근 시도 차단 (RLS + tenant-fix 테스트) (`MUST`).
- 모든 LLM/Vision 호출은 `ModelGatewayPort` 경유 (`MUST`).
- 모든 tool call은 `ToolPolicyGateway` 경유 및 `ActionRiskTier` 보유 (`MUST`).
- R3/R4 action은 idempotency, dry-run, approval, audit, compensation 조건을 충족해야 실행 가능 (`MUST`).
- trace redaction default-on, trust boundary, quality readiness(task success·hallucination/citation·user correction) 검증.

> **2026-10-07 PLAN_70 개정.** 위 `R3/R4 action은 idempotency, dry-run, approval, audit, compensation 조건을 충족해야 실행 가능` 을 코드로 재던 `src/application/privileged.py`(`authorize_privileged_action`)는 `src/` 호출처가 없어 삭제했다. 운영 경로(`src/infrastructure/kernel/policy_hook.py` 와 승인 saga)는 idempotency key, 승인, 감사를 강제하지만 dry-run 선행과 `compensation_ref` 필수는 코드로 강제하지 않는다(`compensation_ref` 는 선택이다). PLAN_70 Phase 2 에서 이 두 조건을 코드 게이트로 두지 않기로 하고 게이트를 삭제했으므로, 이 문장과 18.1.1 의 같은 취지 항목에서 dry-run 과 compensation 조건은 현재 구현이 강제하는 규칙이 아니라 설계 목표로 읽는다.

### 18.1.1 Production Readiness Checklist

- [ ] 모든 run은 `run_id`, `trace_id`, `termination_reason`, budget 소진 여부를 root span과 audit에 남긴다.
- [ ] 모든 LLM/Vision 호출은 `ModelGatewayPort` 뒤에서만 실행되고 `prompt_version`, `model_version`, token/cost를 기록한다.
- [ ] 모든 tool call은 `ToolPolicyGateway`를 통과하고 `ActionRiskTier R0~R4`, schema hash, actor/tenant policy, audit 결과를 기록한다.
- [ ] `ActionRiskTier R3/R4`는 idempotency key, dry-run/preview, approval, audit, rollback/compensation 조건 없이는 실행되지 않는다.
- [ ] Trust boundary가 강제된다. user input, retrieved doc, OKF 본문, tool output은 role/tenant/tool policy를 변경할 수 없다.
- [ ] OKF/RAG context는 `trust_level`, `review_status`, `sensitivity`, `injection_policy`, `citation_ref`, freshness metadata를 가진다.
- [ ] Data Classification decision 없이 LLM/Vision provider 호출, trace 저장, eval dataset 편입이 일어나지 않는다.
- [ ] 직원 사진·근태·스케줄 데이터는 Employee Monitoring & Consent Policy를 통과한다.
- [ ] Trace는 default redaction, 정책 기반 sampling, 오류/고위험/고비용/저eval eligible run 100% sampling, payload reference ACL을 충족한다. Raw confidential/restricted payload는 외부 trace/eval sink에 보존하지 않는다.
- [ ] LangSmith/OTel observability readiness는 PLAN_28 readiness manifest에서 PLAN_29 blocking entries가 collected, non-`awaiting_impl`, non-skipped, passing일 때만 claim할 수 있다.
- [ ] Quality readiness는 초기 gate를 통과해야 한다: offline `task_success >= 0.80`, high-risk factual/citation critical failure `0`, general citation failure `<= 0.05`, online user correction rate `<= 0.20` 및 7일 baseline 대비 `<= 2x`, fallback/degraded-mode rate `<= 0.15`. 값은 후속 `quality_gate_config`로 외부화하되 테스트 기본값은 이 표를 따른다.
- [ ] Cross-tenant surface(DB, checkpointer, Storage, OKF/repo, search, cache/queue, trace/eval, credential, budget/quota)가 모두 침투 테스트를 통과한다.
- [ ] 최소 runbook 2종이 존재한다: `security-incident`(PII/injection/trace redaction)와 `dependency-failure`(model/tool/provider 장애, approval queue 적체, quota 초과, rollback escalation).
- [ ] Version registry가 known-good `prompt_version`/`agent_version`/`tool_registry_version`/`model_policy_version`로 rollback 가능하다.

### 18.2 테스트 레이어

| 레이어 | 방법 |
|---|---|
| 룰엔진 | 단위 테스트(근로/세무 케이스 표) |
| tool 권한 | role × tool 매트릭스 자동 테스트 |
| write-path | proposed→committed/rejected 상태 전이 테스트 |
| injection | adversarial 프롬프트 회귀 스위트 |
| capability | LangSmith eval 데이터셋(도메인별) |
| 멀티테넌시 | RLS 격리 + tenant 혼입 테스트 |
| observability | trace span schema, metric dimension, sampling/retention |
| readiness | Tool/Model Gateway, ActionRiskTier, degraded mode, minimal runbook |

---

## 19. 단계별 구현 매핑

| Phase | OS 성숙 | 범위 | 자율성 |
|---|---|---|---|
| 1 | Assistant OS | **웹 + 모바일웹(매직링크)**, 단일 테넌트, MVP capability 4개(EXE-01·MON-03·PEO-01·MON-02, 카카오 보류) | 대부분 L1~L2 |
| 2 | Operator OS | 멀티테넌트, 앱+웹, **카카오 채널(챗봇+알림톡 심사)**, RBAC 본격화, POS 연동, LangSmith 자동 eval | 검증분 L3 |
| 3 | Autopilot OS | 다수 프랜차이즈, 정형 루틴 L4, 데이터 자산화 | L4(MutabilityTier≠T0) |

> 백본은 LangGraph active runtime을 기준으로 단일화한다. deepagents는 같은 백본 안의 planned harness이며, 실제 lifecycle wiring 전까지 active runtime으로 보지 않는다. Phase 1은 단일 테넌트로 시작하되 멀티테넌시 스키마(`tenant_id`·RLS·OKF namespace)는 day-1부터 설계에 포함한다 (전환 비용 최소화).

---

## 20. 부록

### 20.1 모듈 인덱스

| 코드 | 모듈 | 도메인 |
|---|---|---|
| PEO-01/02/03 | 스케줄러 / 노무 / 직원앱 | 인력 |
| MON-01/02/03 | 세무 / 순마진 / 지원금 | 자금 |
| GRO-01/02/03 | 리뷰 / SNS / 단골 | 성장 |
| INT-01/02/03 | 모니터링 / 예측 / 상권 | 인텔리전스 |
| EXE-01/02/03 | 매뉴얼·인증 / 발주 / 로드맵 | 실행·표준 |

### 20.2 자율성 × MutabilityTier 빠른 참조

- MutabilityTier T0 (룰엔진·결제·RBAC): agent 수정 불가, L4 금지 → MON-01, LAB-01.
- L1 영구: 세무·노무 계산.
- EXE-02 발주 **알림/추천**은 자동화할 수 있으나 supplier 실제 주문은 L4 후보가 아니며 exact A2 사건 승인을 제거할 수 없다.

### 20.3 용어집

기획서 §20을 따른다 (Store OS, 운영 루프, capability, AutonomyLevel, MutabilityTier, ActionRiskTier, OKF, K-skill, HITL, propose/commit, intervention rate).

---

## PLAN_33 EDD×Loop 반영 (2026-06-24)

> **성격(additive overlay).** 이 절은 기존 §0~§20을 **삭제·이동·재작성하지 않고** EDD(Evaluation Driven Development)×Loop Engineering 합성의 **행동계약(무엇이·왜)**만 추가한다. 합성의 계약·센서·배치 규칙은 신설 **PLAN_33(thin overlay — advisory가 아니라 채택 시 owning PLAN/ports.py/TESTING.md에 흡수되는 얇은 오버레이)**가 소유한다. 본 SPEC은 문서충돌위계 1순위(Store OS wins)로서 **게이트 3종 분류·정지 차원·HITL 최소화 방향·4계층 평가루프 배치·실패 환류 방향·Automation 진입모드·trace span 형식·readiness 항목**이라는 행동계약을 소유하고, **임계 수치·배선·sink 운영·CI 마커(어떻게)**는 PLAN_11/27/29/06·TESTING.md에 위임한다. 출처: `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md` §4.2.

### A. SPEC이 이 절에서 소유하는 행동계약 (요약)

| 항목 | SPEC 소유(무엇이·왜) | 위임(어떻게) |
|---|---|---|
| 게이트 3종 분류 (B) | Code/LLM-Judge/HITL 분류·산출형식·배치, "모든 게이트가 결정론 아님" | 임계·calibration=PLAN_11, 정지 배선=PLAN_27, sink=PLAN_29 |
| 정지 3중 (C) | 예산·무진전·반복 정지 차원의 존재·기록형식(`failure_subreason`) | 임계 N/K·budget ledger 차감·CAS 전이=PLAN_27 |
| HITL 최소화 (D) | HITL 배치 원칙(비가역/고위험만)·단조 제거 방향·영구 예외 | promotion 임계·승급 자동화=§15.3·PLAN_11 |
| 4계층 평가루프 + 실패 환류 (E) | L0~L3 배치·환류 방향·트리거·data-class 제약 | flywheel/canary/calibration=PLAN_11, Run Rule/trace→dataset sink=PLAN_29 |
| Automations (F) | 진입모드·트리거종류·인박스 write-path 준수 | 스케줄러/인박스/트리아지 메커니즘=PLAN_33/PLAN_06 |
| trace span 형식 (G) | span schema attribute(게이트/judge/정지) 정본 | export 매핑(span.kind/session_id 네임스페이스)=PLAN_29 |
| readiness 항목 (H) | readiness 체크리스트 행동계약 형식 | 게이트 실행·임계·quality_gate_config=PLAN_06·PLAN_11 |
| 테스트 레이어 (I) | 검증 대상의 존재 | pytest 경로/마커=TESTING.md, eval CI 배선=PLAN_11/PLAN_29 |

> 3 관통원칙: ①외부강제 — 종료/안전은 런타임이 강제하지 프롬프트가 아니다(§5.1). ②평가=다층 불변식 — 단일 게이트가 아니라 L0~L3 중첩. ③자율도∝결정론 — 안쪽(L0/L1)일수록 결정론 Code Gate 필수, 바깥(L2/L3)일수록 LLM-Judge/HITL 허용.

### B. 평가 게이트 3종 분류 (§16.3.1에 해당 — "모든 게이트가 결정론 아님")

평가(eval)는 단일 통과/실패 점수가 아니라 **세 종류의 게이트가 계층별로 배치된 다층 불변식**이다 (`MUST`). 게이트는 결정성 정도가 다르며, **모든 평가 게이트가 결정론적일 필요는 없다**. 결정성 요구는 안쪽(L0/L1)일수록 강하고 바깥(L2/L3)일수록 약하다(§5.1 외부강제·자율도∝결정론).

| 게이트 | 성질 | 산출 형식 | 단독 사용 | 필수 배치 |
|---|---|---|---|---|
| **Code Gate** | 결정론적 | pass/fail bool + `deterministic_block` 사유 | 가능 | L0/L1 필수 |
| **LLM-as-Judge Gate** | 확률론적 | **카테고리별 go/no-go (bool) + judge reason/comment** | **단독 사용 가능** | L1 품질·L2·L3 |
| **HITL Gate** | 인간 판단 | approve/reject + 사유 | 비가역·고위험 side-effect에만 | R3/R4(§5.5.1) |

**행동계약 (`MUST`):**
- Code Gate는 스키마 검증·타입·단위 테스트·결정론 강제·side-effect 0을 검사하며, L0 스텝과 L1 런 정지 판정의 필수 게이트다. Code Gate 실패는 `deterministic_block`으로 즉시 차단하고 LLM-Judge로 대체할 수 없다.
- LLM-as-Judge Gate는 **rubric 연속 점수 + 임계값(threshold) 비교가 아니라, 평가 카테고리별 go/no-go(bool) 판정과 그 사유(reason/comment)의 누적**으로 동작한다. judge 결과는 `score:bool` + `comment(reason)` 형태이며(검증된 LangSmith openevals `create_llm_as_judge(continuous=False)` → `EvaluatorResult{key, score:bool, comment}`), 문자열 카테고리는 카테고리당 별도 `feedback_key` judge로 분리한다(openevals `choices`는 `list[float]`이라 문자열 카테고리 불가).
- judge는 maker와 분리된 별도 평가 주체다(maker≠checker, §15.1.2 review job 격리 원칙과 일치). judge 결과 자체는 외부 side-effect를 강제하지 않으며, 승급/차단 행동은 §15.3 promotion 계약을 따른다.
- **"확률론적 게이트가 단독으로 차단/통과를 결정할 수 있다"**는 것이 행동계약이다. judge no-go는 quality readiness failure로 취급될 수 있고(아래 H), 결정론 게이트와 동등한 차단력을 가진다.

> 이 절은 게이트의 **분류·산출형식·배치 규칙**(SPEC 소유 행동계약)만 정의한다. 카테고리별 judge 임계·calibration·judge_disagreement 처리 메커니즘은 PLAN_11이, 정지 강제 배선은 PLAN_27이, sink 운영은 PLAN_29가 소유한다.

### C. 정지(termination) 3중 강제 (§3.0.3에 해당)

L1 런은 **세 가지 독립적 정지 조건** 중 하나라도 충족하면 런타임이 강제로 종료한다 (`MUST`). 정지는 프롬프트 지시가 아니라 런타임이 강제한다(§5.1).

| 정지 차원 | 트리거 | termination_reason |
|---|---|---|
| **예산(budget)** | max_turns·step_budget·token_budget·wall_clock·cost cap 소진 | `budget_exhausted` / `timed_out` |
| **무진전(no-progress)** | 연속 N 스텝 동안 verify 게이트 통과·todo 완료·state 변화 0 | `no_progress` |
| **반복/오실레이션(oscillation)** | 동일 action/tool-call 시그니처 또는 동일 state가 K회 순환 반복 | `stalled` |

**행동계약 (`MUST`):**
- §3.0의 `termination_reason` enum은 ports.py의 직접 vocabulary(`no_progress`, `stalled`)를 사용한다. 관측/분석을 위해 필요한 경우 root span에 `failure_subreason`을 추가할 수 있으나, 판정 vocabulary의 권위는 `termination_reason`이다.
- 무진전·오실레이션 감지 신호는 매 스텝의 verify 게이트(L0 Code Gate) 결과와 state diff에서 **결정론적으로** 산출한다 — LLM 자가판단에 의존하지 않는다. 비교 기준은 raw text가 아니라 state/decision fingerprint다.
- 무진전/오실레이션으로 정지한 run의 trace는 아래 E의 실패→데이터셋 환류 대상이다(eligible 100% sampling).

> vocabulary 동기화(2026-06-25): ports.py가 `TerminationReason.NO_PROGRESS`/`STALLED` 직접 vocabulary의 권위다. SPEC은 동일 vocabulary를 사용하고, `failure_subreason`은 관측 보조 필드로만 둔다.
> 소유권: SPEC=정지 차원 존재·기록형식. 임계 N/K·budget ledger 차감·CAS 배선=PLAN_27.

### D. HITL 최소화 원칙 (§5.5.3에 해당)

HITL(인간 게이트)은 가장 비싼 리소스이므로 **최소화 대상**이다 (`MUST`). 자동화의 목표는 HITL을 늘리는 것이 아니라, 평가 신뢰도를 높여 HITL을 안전하게 제거하는 것이다(§5.1·아래 E).

**행동계약 (`MUST`):**
- HITL Gate는 **비가역(irreversible)·고위험(high-blast-radius) side-effect에만** 배치한다 — R3/R4 action(§4.1.1·§5.5.1) 및 §16.7 Action Guardrail Registry가 명시한 action에 한한다. R0~R2 가역 action에 HITL을 기본 배치하지 않는다.
- 가역적이거나 충분히 평가된 경로는 Code Gate + LLM-Judge Gate(위 B)로 닫고, HITL을 요구하지 않는다.
- **HITL 제거 메커니즘은 단조롭다(monotone):** eval 신뢰도↑(아래 E 환류로 데이터셋 성장) → §15.3 promotion 임계 충족 → autonomy 승급 → 해당 경로 HITL 점진 제거. 역으로 회귀 탐지 시 자율성 강등(§15.5)으로 HITL을 재도입한다(양방향).
- 단, MutabilityTier T0(룰엔진·결제·RBAC, §5.3)와 regulated work 뒷단(§16.6 세무사·노무사 검수·도장)의 HITL은 **eval 신뢰도와 무관하게 영구 유지**한다 — L1 영구 HITL(§16.5·§16.6·§20.2)은 제거 대상이 아니다.

> 소유권: SPEC=HITL 배치 원칙·제거 방향. promotion 임계 수치·승급 자동화=§15.3·PLAN_11. §16.6 regulated 영구 HITL 예외를 명시적으로 보존.

### E. 4계층 평가루프 + 실패→데이터셋 환류 (§15.2.1에 해당)

평가는 단일 게이트가 아니라 **4계층 중첩 루프**다 (`MUST`). 안쪽일수록 결정론 게이트 필수, 바깥일수록 LLM-Judge/HITL 허용(위 B·§5.1).

| 계층 | 단위 | 트리거 | 주 게이트 | side-effect |
|---|---|---|---|---|
| **L0 스텝** | plan→execute→verify 1회 | 매 스텝 | Code Gate(스키마·타입·단위, 결정론, side-effect 0) | 0 (순수) |
| **L1 런** | 트리거→done 트라젝토리 | run 종료 | Code Gate + LLM-Judge(maker≠checker), 정지 3중(위 C) | run-scoped |
| **L2 릴리스** | PR/배포 | merge/deploy 전 | offline eval + CI 품질게이트 + promotion 승급 | 배포 |
| **L3 프로덕션** | 라이브 트래픽 | 운영 중 상시 | online eval + trace + HITL 체크포인트 + 실패→환류 | 라이브 |

**환류 행동계약 (`MUST`):**
- 환류는 자동이 아니라 명시적이다: **trace는 자동으로 데이터셋이 되지 않는다(traces are not automatically datasets)** — 실패 run을 명시적으로 선별(LangSmith `list_runs(error=False/True)`)해 `create_dataset` 후 `create_example(s)`로 편입한다.
- user correction은 golden seed로 환류: `create_feedback(run_id, key, score, comment, correction)`의 `correction`이 golden 후보 seed이며, online Run Rule로 보정 데이터셋에 누적한다.
- 환류된 example은 §16.4 data-classification을 통과한 redacted payload ref만 보존한다(confidential/restricted raw 금지).
- 환류 데이터셋으로 재평가(L2 offline)가 충족되면 §15.3 promotion 임계를 거쳐 자율성 승급 → 해당 경로의 HITL을 점진 제거한다(위 D와 정합).

> 소유권: SPEC=4계층 배치·환류 방향·트리거·data-class 제약. flywheel 메커니즘/canary/rollback/calibration=PLAN_11, Run Rule REST·trace→dataset sink 운영=PLAN_29. 환류 redaction은 §16.4·`docs/specs/data-classification.md` canonical 참조.

### F. Automations: 트리거 + 트리아지 인박스 (§3.5에 해당)

§3.4 실행 모드에 추가되는 진입 메커니즘:

| 모드 | 트리거 | 진입점 |
|---|---|---|
| **자동화(goal)** | goal 조건 충족(telemetry/state가 정의된 목표 임계 도달) | ingress(channel=system, trigger=external_event), Automation engine 발신 |

Automation은 사용자 메시지 없이 시작되는 run의 진입 메커니즘이다 (`MUST`). 트리거 종류는 **스케줄(cron)·이벤트(webhook)·goal(목표 조건)** 세 가지이며, 모두 §3.2 `ingress`를 통해 동일한 graph·policy gate·budget·정지 계약(위 C)을 거친다.

**행동계약 (`MUST`):**
- Automation이 만든 run도 `RuntimeIdentity`(§3.0.1)와 pinned version·`PolicySnapshot`(§4)을 carry한다. `Automation.trigger.kind`는 ports.py `TriggerKind` vocabulary인 `schedule|event|goal` 중 하나로 기록한다.
- Automation 결과 중 side-effect를 동반하는 action은 자동 실행되지 않고 **트리아지 인박스(triage inbox)**로 staging된다 (`MUST`). 인박스 항목은 §5.5 write-path 상태머신(proposed→staged→approved→committed)을 그대로 따르며, R3/R4는 §5.5.2 approval-outbox lifecycle을 거친다.
- 트리아지 인박스 항목은 LLM-Judge Gate(위 B)로 우선순위·go/no-go 분류를 받을 수 있으나, 비가역·고위험(R3/R4)은 HITL(위 D) 통과 전 실행 금지다(라우팅 불변식: `risk_tier ∈ {R3,R4}` → `route='auto_execute'` 금지).
- goal 트리거는 telemetry/state의 결정론적 조건 평가로만 발화한다 — LLM 자가판단으로 임의 run을 시작할 수 없다(§5.1).

> 소유권: SPEC=Automation 진입모드·트리거종류·인박스 write-path 준수. 스케줄러/인박스UI/트리아지 메커니즘=신설 PLAN_33/PLAN_06(cron 실행·outbox dispatch=PLAN_27/PLAN_02, Run Rule 운영=PLAN_29). §3.1 trigger_type·§5.5 write-path·§5.5.2 outbox 재사용.

### G. trace span schema 보강 (§15.1.1에 해당)

§15.1.1 span schema는 정본으로 유지하되, 아래 attribute를 추가한다(PLAN_29는 이 schema를 대체하지 않는다).

| Span | 필수 attribute (추가분) |
|---|---|
| `agent.run` | (기존) + `termination_reason`(`no_progress`/`stalled`, 위 C) + 선택적 `failure_subreason` |
| `eval.sample` | (기존 eval dataset/ref, score, rubric version) + `gate_kind`(code/llm_judge/hitl, 위 B), `feedback_key`, `judge_verdict`(go/no_go:bool), `judge_reason` |
| `guardrail.block` | (기존 type, block/flag, reason, policy version) + `deterministic_block`(bool — Code Gate 차단 여부) |

행동계약: judge 결과 span은 maker run과 별도 child run으로 남긴다(maker≠checker). `eval.sample`에 기록되는 judge 결과는 연속 점수가 아니라 카테고리별 `judge_verdict:bool` + `judge_reason`이다.

> 소유권: SPEC=span schema 정본(§15.1.1이 'PLAN_29가 대체하지 않는다' 명시). attribute 추가만, sink export 매핑(span.kind, `langsmith.trace.session_id` 네임스페이스, usage_metadata)은 PLAN_29 위임. 두 네임스페이스 혼용 금지는 PLAN_29 소유.

### H. Readiness 체크리스트 추가 항목 (§18.1.1에 해당)

§18.1.1 기존 항목은 모두 유지하되, 아래 항목을 추가한다(행동계약 형식; 실제 실행·임계 수치=PLAN_06·PLAN_11).

- [ ] 평가 게이트 3종(Code/LLM-Judge/HITL, 위 B)이 분류·배치되어 있고, L0/L1은 Code Gate가 필수다. LLM-Judge Gate는 카테고리별 go/no-go(bool)+reason 형식이며 단독으로 차단력을 가진다.
- [ ] 모든 L1 run은 정지 3중(예산·무진전·반복, 위 C)이 강제되며, 무진전/반복 종료 시 `termination_reason`에 `no_progress`/`stalled`를 root span에 기록한다.
- [ ] L3 실패·저eval·user correction이 실패→데이터셋 환류 경로(명시적 `list_runs`→`create_dataset`→`create_example`, `create_feedback` correction, 위 E)를 통과하고, 환류 payload는 §16.4 data-class 제약(redacted ref)을 지킨다.
- [ ] HITL Gate는 위 D에 따라 비가역·고위험(R3/R4) 및 §16.6 regulated 뒷단에만 배치되고, 그 외 가역 경로는 Code+Judge Gate로 닫혀 있다.
- [ ] Automation(스케줄/이벤트/goal, 위 F)이 만든 run도 정책·정지·write-path/approval 게이트를 우회하지 않고, side-effect action은 트리아지 인박스로 staging된다.

> §18.1.1 기존 'Quality readiness ... offline task_success >= 0.80' 항목은 유지하되, **judge 기반 카테고리는 연속 점수 임계가 아니라 go/no-go(bool) 충족으로 판정한다**는 단서가 적용된다(임계 수치는 PLAN_11/`quality_gate_config` 소유).
> 소유권: SPEC=readiness 항목(행동계약 형식). 실제 게이트 실행·임계 수치·`quality_gate_config`=PLAN_06·PLAN_11.

### I. 테스트 레이어 (§18.2에 해당)

§18.2 테스트 레이어 표에 아래 레이어가 추가된다(검증 대상의 존재만 SPEC 소유; pytest 경로/마커=TESTING.md).

| 레이어 | 방법 |
|---|---|
| eval gate 3종 | Code Gate(결정론·side-effect 0 단위테스트) / LLM-Judge Gate(카테고리 go/no-go bool + reason, LangSmith `@pytest.mark.langsmith` + `testing.log_feedback`) / HITL Gate(approval 경로) 분리 검증 |
| 정지(termination) | 예산·무진전·반복 3중 강제 테스트(위 C), `failure_subreason` 기록 검증 |
| 실패→환류 | L3 실패 run → 명시적 dataset 편입 → L2 재평가 → promotion 경로 회귀 테스트(위 E) |

> EDD × Loop Engineering 합성의 계약·센서·배치 규칙은 신설 **PLAN_33(합성 오버레이)**가 소유한다. PLAN_33은 본 절의 SPEC 행동계약(B·C·D·E·F·G의 게이트 분류·정지·HITL 최소화·환류·Automation·span)을 구현 게이트로 받되, 임계(PLAN_11)·정지 배선(PLAN_27)·sink 운영(PLAN_29)·readiness(PLAN_06)·테스트 경로/마커(TESTING.md)를 침범하지 않는다.

> **PLAN_33이 위임한 RED 스텁 — SPEC 행동계약이 GREEN 책임을 지는 항목**: 위 B/C는 PLAN_27 소유 `test/security/test_gate_placement_runtime.py`(게이트 배치 런타임 강제)와 `test/integration/test_runtime_state_machine.py::test_no_progress_terminates_run`(무진전 정지 CAS 전이)이 SPEC §16.3.1·§3.0.3 행동계약을 코드로 강제한다. 위 F의 트리아지 라우팅 불변식(R3/R4 auto_execute 금지)은 `test/security/test_triage_routing.py`가, 위 E의 환류 3단계 게이트는 `test/integration/test_flywheel_promotion.py`가 강제한다. 계약 형상(JudgeVerdict·AutomationTrigger·TriageItem·FlywheelCandidate·TerminationReason 확장)은 ports.py가 권위이고, 배치 좌표는 PLAN_33 §1이 소유한다. 정본 경로·마커는 TESTING.md를 따른다.

---

*내 가게 매니저 · 제품 SPEC v1.0 · 팀 내부 전용 · 2026년 6월*
