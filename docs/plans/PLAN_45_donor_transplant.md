# Implementation Plan: 도너 Agent 엔진 이식 (Donor Transplant)

**Status**: Accepted
**Created**: 2026-08-14
**Last Updated**: 2026-09-05
**진척**: Phase 1·2·4 Complete. **잔여는 Phase 3(루프 배선) 하나다.**

> 🔴 **2026-09-05 정정.** 이 자리는 2026-08-14 부터 `Proposed` 였는데, 그동안 레지스트리
> (`PLAN_00_index.md` §1.1)는 `Accepted` 이면서 Phase 1·2·4 완료를 적었다. 계획서를 연
> 사람은 착수 전으로, 레지스트리를 읽은 에이전트는 진행 중으로 읽었다. 사용자가
> 2026-09-05 에 레지스트리가 참이라고 판정했으므로 이 머리말을 실제 상태로 고친다.
**선행**: `PLAN_44_agent_layer_removal.md` (제거) — Phase 3까지 완료돼야 본 계획 Phase 2 착수 가능
**입력**: `PLAN_44_test_triage.md` (iii) 도너 인수 요구사항

**CRITICAL INSTRUCTIONS**: 각 Phase 완료 후 체크박스 갱신 → 품질 게이트 전량 실행 →
"Last Updated" 갱신 → Notes 기록. 게이트 실패를 안고 다음 Phase로 가지 않는다.

---

## Overview

### Feature Description

별도 레포 `store-os`(deepagents 0.7.5 기반, zip 전달)의 **에이전트 엔진을 Store OS 골격 위에 이식**한다.
PLAN_44가 비운 자리(8,555 LOC)에 도너 엔진을 넣되, **골격 10,821 LOC는 그대로 두고 그 뒤에 접합**한다.

**본 계획의 범위는 "이식"뿐이다.** 제거는 PLAN_44가 소유한다.

### 확정된 선행 결정

| 결정 | 값 | 출처 |
|---|---|---|
| 빈자리 처리 | 완전 삭제 (엔드포인트 13개 축소, OpenAPI 166→153) | 사용자 확정 2026-08-14 |
| `deepagents` | 0.6.x → **`==0.7.5`** | 도너 고정 |
| 모델 provider | NVIDIA GLM → **DeepSeek** | 도너 `langchain-deepseek` |
| OpenAI provider | **존치** — OKF 임베딩·비전 전용 | AGENTS.md |

### Success Criteria

- [ ] 도너 에이전트가 `/tick` 대체 경로에서 실동작한다
- [ ] **인수 요구사항 전량 실증** (§3 — 현재 21건, Phase 1 완료 시 확정)
- [ ] **기준선 회복**: security **356** · readiness **37** · e2e_loop **23** (감소 0)
- [ ] OpenAPI 계약 정합 — `pnpm api:generate` drift 0, 웹 타입체크·vitest 통과
- [ ] `ruff check src test` · `ruff format --check` · `mypy src` 통과
- [ ] 클린아키텍처 AST 가드 통과 (도너 코드는 `src/infrastructure/` 착지 원칙)
- [ ] F06 dossier 기능 무손상 (§5 리스크)

---

## 1. 도너 인벤토리 (실측 2026-08-14)

| 항목 | 값 |
|---|---|
| 규모 | 105 파일 / **5,281 LOC** (현 백엔드의 6%) |
| 테스트 | 61 파일 / 6,778 LOC |
| 구조 | `src/store_os/{domain,application,infrastructure,presentation}` — **동일 Clean Architecture** |
| 자체 가드 | `tests/unit/test_architecture.py` (계층 강제) |
| 타입 | `mypy strict = true` |
| **HTTP 표면** | **0** (FastAPI·APIRouter·uvicorn 참조 없음) |
| 진입점 | **없음** — `presentation/cli/__init__.py` 빈 파일. README가 "CLI 진입점"을 P0 잔여로 명시 |
| 배포 형태 | 에이전트 + **MCP 서버(별도 배포)** + 공유 Postgres |

### 에이전트 구성 (설계서 §0)

| 구분 | 이름 | DeepAgents 배치 |
|---|---|---|
| 온라인 | Concierge | main deep agent |
| 온라인 | Analyst | `subagents` |
| 온라인 | Searcher | `subagents` (자체 tools + 상한) |
| 온라인 | Retriever | `tools` + 스코프 강제 middleware |
| 온라인 | **Reviewer** | **`middleware`(`wrap_tool_call`)** |
| 온라인 | Operator | `tools` + `interrupt_on` |
| 배치 | Watcher · Reviewer(offline) | — |

> 설계 원칙이 Store OS와 정합한다: *"반드시 일어나야 하는 것은 middleware, 상황에 따라 해도 되는
> 것은 subagent/tool"* — 게이트를 모델 재량에 맡기지 않는다.

---

## 2. 접합 계약 (Seam Contract) — 본 계획의 핵심

도너 포트 **17개**를 Store OS 골격에 매핑한다. **골격이 상위 권위**이며, 도너 포트는 그 뒤에 붙는다.

### 2.1 최우선 접합 — 권위 경계

| 도너 | Store OS 골격 | 조치 | 난이도 |
|---|---|---|---|
| `resolve_chat_model()`<br>(`init_chat_model` **직접 호출**) | **`ModelGatewayPort`** | ⚠️ **최대 갭.** 도너에 gateway·privacy·redaction·토큰예산·감사 없음. **다만 모델 resolve 지점이 단 하나**(`external/models.py`)라 접합점이 명확하다 | 중 |
| `ExecutorPort.execute` | **approval → `OutboxService`** | 직접 실행 금지. R3/R4는 preview→durable interrupt→단회 nonce→approval-linked outbox 경유 | **높음** |
| `NotifierPort.send` | Outbox + notify 채널 allowlist | 동일. 카카오 injection 가드 포함 | 높음 |
| `SearchPort` (Tavily) | **`ToolPolicyGateway`** | **신규 외부 도구.** R0–R4 등급 부여 + quota + audit sink 경유 필수 | 중 |
| `TenantScopeMiddleware`<br>(app 레벨 `store_id` 주입) | **RLS + `GucTenantScope`** | **대체가 아니라 중첩.** 도너 미들웨어는 방어심도로 유지하되, DB RLS가 최종 방어선 | 중 |

### 2.2 자연 매핑

| 도너 | Store OS |
|---|---|
| `ObservationPort.fetch` / `ObservationQuery` | `SensorPort.observe` → `Observation` *(PLAN_44 Phase 4.2a에서 존치 모듈로 이동)* |
| `LedgerPort` · `LedgerAuditPort` | `tool_audit_sink` · outbox 감사 (`LedgerAuditPort` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `ClockPort.now` | 기존 clock 주입 (`test_clock_injection_hygiene.py` 센서 있음) |
| `StoreProfilePort.get` | `PostgresStateRepository` (tenant-scoped) |
| `WatchSourcePort` · `DetectionQueuePort` | `run_queue` (DB-as-queue, SKIP LOCKED) |
| `SourceHealthPort` | observability (PLAN_29) |
| `CriteriaProposalPort.propose` | propose→approval. **직접 승격 금지** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `GroundingPort.is_grounded` | OKF Knowledge Plane |
| `CaseSimilarityPort` · `CaseIdFactory` | 기존 case 도메인 |
| `SearchCache` | 신규 — 캐시 정책 정의 필요 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |

### 2.3 ⚠️ 의미 충돌

| 개념 | 도너 | Store OS | 처분 |
|---|---|---|---|
| **budget** | `SignalBudgetPort.count_emitted` = **신호 발송 예산**(알림 몇 건) | `ModelGatewayPort` 토큰/비용 예산 + `budget_ledger` | **둘 다 필요.** 이름 충돌 해소하고 각각 유지 |
| **memory** | LangGraph Store 네임스페이스 격리 | soft memory propose-only + RLS | PLAN_44 Phase 5 스키마 처분과 연동 |

---

## 3. 인수 요구사항 — **125건 판정 완료** (Phase 1.2, 2026-08-14)

출처: `PLAN_44_test_triage.md`의 (iii) 판정분. 판정 기준은
**(a) 도너가 보장 · (b) 골격이 보장 · (c) 신규 구현 필요 · (x) 제품 결정으로 소멸**.

> **적용한 가정 (2026-08-14)**: soft memory·model replay는 **재구현하지 않는다**.
> 둘 다 PLAN_44에서 삭제됐고 기본 처분이 보존(=재구현 안 함)이다. 나중에 원하면
> **가산적으로** 추가할 수 있어 되돌릴 수 있는 방향이다. 결정이 뒤집히면 (x)가 (c)로 돌아온다.

### 판정 요약

| 군 | 총 | (a) 도너 | (b) 골격 | **(c) 신규** | (x) 소멸 |
|---|---|---|---|---|---|
| A1 테넌시·격리 | 15 | 1 | 7 | **2** | 5 |
| A2 신원·권위 | 6 | 2 | 0 | **4** | 0 |
| A3 승인·HITL | 8 | 2 | 3 | **3** | 0 |
| A4 도구 정책 | 8 | 1 | 3 | **4** | 0 |
| A5 예산 | 10 | 2 | 3 | **3** | 2 |
| A6 PII·살균 | 13 | 2 | 4 | **4** | 3 |
| A7 메모리 | 13 | 0 | 0 | 0 | **13** |
| A8 멱등 | 12 | 0 | 4 | **5** | 3 |
| A9 Fail-closed | 14 | 1 | 3 | **8** | 2 |
| A10 관측성·전체 루프 | 26 | 0 | 4 | **18** | 4 |
| **합계** | **125** | **11** | **31** | **51** | **32** |

> **(c) 51건이 Phase 3의 실작업량이다.** (x) 32건은 제품 결정이 뒤집히면 되살아난다.

### (a) 도너가 이미 보장 — 11건 (근거)

| 요구 | 도너 근거 |
|---|---|
| write 도구는 **HITL 인터럽트 뒤** | `apps.py:97` `HumanInTheLoopMiddleware(interrupt_on=EXECUTE_INTERRUPT_CONFIG)` |
| 무인 배치에 집행 권한 **없음** | `tools/execute.py:4` — patrol에는 `execute` 툴을 아예 주지 않는다 |
| 매장 스코프는 **코드로** 주입(모델 우회 불가) | `middleware/tenant_scope.py` — 조회 툴 인자를 컨텍스트로 덮어쓴다 |
| 게이트가 **subagent가 아니라 `wrap_tool_call`** | `middleware/review_gate.py:4` — 모델이 부를지 정하지 못한다 |
| 모델 호출 **하드 상한** + recursion 이중 방어 | `apps.py:41,45` `ModelCallBudget(24)` · `recursion_limit(60)` |
| 산출물 사업자번호 마스킹 | `middleware/guardrails.py` `IdentityOutputGuard.after_model` |
| 검색어 식별정보 마스킹 | `middleware/query_masking.py` |
| 미들웨어 **순서 고정**(스코프→게이트→예산→마스킹) | `apps.py:5-13` 설계 주석 + 조립 순서 |
| 약한 출처만이면 **미확인 치환** | `middleware/source_tier.py` |
| 검색 예산 소진 시 **억지 답 금지** | `middleware/search_budget.py:1` |
| 규칙은 순수 코어, 미들웨어는 **얇게** | 각 미들웨어 docstring 일관 |

### 🔴 (c) 신규 구현 — 51건, Phase 3 실작업

난이도·선행 순으로 묶었다.

| # | 묶음 | 건수 | 핵심 |
|---|---|---|---|
| C1 | ~~**approval-linked outbox 결속**~~ | ✅ **완료** | 도너 HITL은 **in-process resume**이다. 승인↔outbox 원자성·단회 nonce·frozen payload 결속·크로스 인스턴스 resume이 없다(grep: outbox 0·approval 0·멱등 0) |
| C2 | **전체 루프 관측·증거** | 18 | A10. 배선을 다 마친 뒤에만 통과 가능 — **PLAN_45 최종 게이트** |
| C3 | **fail-closed 전제** | 8 → **7** | 🚨 `token_budget` 미바인딩 거부·unmapped capability·typed decision 누락·EXECUTE_SYNC executor 필수 |
| C4 | **subagent 권위 봉인** | 4 | 도너 `SubAgent`(analyst·searcher)에 depth≤3·R0/R1 한정·checkpointer/store `None`·부모 부재 시 중단 강제 |
| C5 | ~~Tavily 도구 게이트 등록~~ | ✅ **완료** | 신규 외부 도구 — R-tier·quota·audit sink·`decision.kind` 결속 |
| C6 | **예외·에러 경로 살균** | 4 | node 예외·version unavailable·pending error trace |
| C7 | **deep agent job 테넌시** | 2 | F06 FK 때문에 제거 불가 — 같은 형태의 행을 생산해야 한다 |
| C8 | ~~thread_id canonical~~ | ~~1~~ | ✅ **Phase 2.0 완료** |

### (x) 제품 결정으로 소멸 — 32건

A7 전량 13 + soft memory 관련(A1 3·A6 3) + model replay 관련(A1 2·A5 2·A6 0·A8 3·A9 2·A10 4).
**결정이 뒤집히면 (c)로 복귀**한다 — `HUMAN_ACTIONS.md` §11.1·11.2.

---

## 3.1 C1 승인 경계 — **(B) 검토함 승인 확정** (2026-08-14)

C1(approval-linked outbox 결속, 12건)을 착수하려다 **제품 표면을 바꾸는 분기**를 만났다.
코드 문제가 아니라 "점주가 어디서 승인 버튼을 누르는가"의 문제다.

### 임피던스 불일치

| | 도너 | Store OS |
|---|---|---|
| 시그니처 | `execute(store_id, action, detail) -> 영수증` — **동기·직접 집행** |
| 승인 위치 | LangGraph `HumanInTheLoopMiddleware` **인터럽트**(대화 안에서) | `approval_requests` 행 + `/v1/approvals` **검토함** |
| 효과 시점 | 승인 직후 in-process | 승인 후 **outbox 워커**가 durable·멱등 dispatch |

**`execute()`는 영수증을 동기로 돌려줄 수 없다** — 효과가 아직 안 일어났기 때문이다.
어떻게 맞추든 도너 시그니처의 의미가 바뀐다.

### 착지 지점은 이미 있다

존치 `kernel/approval_reader.py:213`이 `approval_requests` 행을 만든다. 요구 입력:
`run_id`(graph_runs에 존재해야 함) · `store_id`(graph_run과 일치해야 함) · `tool_call_id` ·
`requester_actor_id` · `required_role` · `action_risk_tier` · `action_hash`/`preview_hash` ·
`payload_ref`/`payload_hash` · `outbox_job_type`/`outbox_idempotency_key`.
그리고 `outbox/worker.py:110` `approve_and_enqueue()`가 **승인 CAS + outbox insert를 단일 트랜잭션**으로 한다.

→ **골격은 준비돼 있다.** 도너 `execute`에 run 컨텍스트(`RunContext`)를 붙이면 배선된다.

### ✅ 분기가 아니었다 — 코드가 이미 정한다 (2026-08-14 정정)

분기로 올렸다가 **골격을 다시 읽고 철회한다.** `approval_reader.py:1-4`가 이미 답을 갖고 있다:

> `approval_requests` 최신행의 status를 `'yes'/'no'/None`으로 매핑해
> **`resume_resolver`에 공급한다(INV-3)**

```
approved  -> "yes"   run 재개 후 act
rejected  -> "no"    act 없이 terminal
그 외      -> None    interrupt 보존 (parked 유지)
```

즉 **승인 결정 표면은 `/v1/approvals`이고, 런타임 재개는 그 결정을 읽어서** 일어난다.
이건 선호가 아니라 **이미 구축·검증된 권위 모델**이다:

| 이미 있는 것 | 근거 |
|---|---|
| tri-state resume 매핑 | `approval_reader.py:45` `_status_to_resume` · **INV-3** |
| 승인↔outbox 원자성 | `test_approval_outbox_atomicity.py` **9/9** (에이전트 결합 0) |
| RESUMING↔WAITING 바운스 차단 | `approval_reader.py:295` |
| `graph_resumes` FK | `approval_reader.py:103` |

"대화 내 승인"을 택하면 이것들을 **전부 버려야 한다.** 선택지가 아니라 **회귀**다.

### 확정 — (B) 검토함 승인, 도너 인터럽트는 **park 신호**

| 단계 | 담당 |
|---|---|
| 1. 도너 tool이 집행 의도 생성 | 도너 |
| 2. LangGraph `HumanInTheLoopMiddleware` 인터럽트 → **park** | 도너 (그대로 활용) |
| 3. `approval_requests` 행 생성 (frozen payload + 해시) | **어댑터** ← C1 |
| 4. 점주가 `/v1/approvals`에서 결정 | 기존 표면 |
| 5. `_status_to_resume` → run 재개 | 기존 골격 (INV-3) |
| 6. `approve_and_enqueue` 단일 트랜잭션 → outbox | 기존 골격 |
| 7. outbox 워커가 durable·멱등 dispatch | 기존 골격 |

> 도너 인터럽트를 **버리지 않는다** — 3단계 이전에 멈추는 park 신호로 쓴다.
> 도너의 "승인 없이는 execute 안 됨"과 골격의 "승인 기록 없이는 outbox 없음"이 **겹으로** 선다.

**공통 불변식** (어느 쪽이든 지킨다):
- 도너가 준 `store_id`는 **무시**하고 frozen `RunContext.identity`를 쓴다 (권위는 모델·툴 인자가 아니다)
- `action`/`detail`은 **frozen payload**로 해시 고정 후 승인에 결속
- 단회 nonce — 중복 resume이 두 번째 outbox job을 만들지 못한다
- 직접 외부 발신 **0** — 효과는 항상 outbox 워커에서

---

## 4. Implementation Phases

### Phase 1: 접합 판정 (코드 미변경)
**Goal**: 도너의 어느 코드가 어느 인수 요구사항을 만족하는지 실측 판정
**Status**: ✅ **Complete (2026-08-14)**

#### 🚨 최우선 충돌 — `thread_id` 형식이 정면 충돌한다

| | |
|---|---|
| 도너 | **`thread_id = case_id`** (`ids.py:3`·`case_ids.py:3`·`postgres.py:40`·`ledger.py:35`·`notifier.py:3`·`dispose_judgment.py:38`) |
| 골격 | **`thread_id = {tenant_id}:{run_id}`** — `storeos_checkpoint_thread_tenant()`가 파싱 |
| 결과 | **도너를 그대로 배선하면 모든 checkpoint write가 `InsufficientPrivilege`로 fail-closed** |

PLAN_44 Phase 1 A1에서 실증했다 — malformed thread_id는 app 롤에서 write가 거부된다
(`test_missing_or_malformed_thread_fails_closed_for_app_role`). **Phase 2 최우선 태스크**다.
`case_id`는 도너 도메인의 1급 개념이라 단순 치환이 아니라 **매핑 규약**이 필요하다.

#### 1.1 도너 middleware 6종 판정 — 483 LOC ✅

| 도너 미들웨어 | LOC | 판정 | 근거 |
|---|---|---|---|
| `TenantScopeMiddleware` | 63 | **(b) + 중첩 유지** | 앱 레벨 `store_id` 주입(모델 우회 불가). 최종 방어선은 RLS+`GucTenantScope` — 대체가 아니라 방어심도 |
| **`ReviewGate`** | 101 | **🔴 (c) 신규** | `wrap_tool_call`로 `emit_signal`을 가로채 **in-process 처분**한다. durable interrupt·단회 nonce·approval-linked outbox가 **없다**(도너 grep: outbox 0·approval 0·멱등 0) |
| `IdentityOutputGuard` | 63 | **(b)** | `after_model` 사업자번호 마스킹. 골격 `ModelGateway` privacy/redaction **25건**이 더 넓다 |
| `ModelCallBudget` | (동일) | **(b)** | in-process 호출 카운터. 골격은 **durable `budget_ledger`**(reservation 직렬화·정산 멱등·app 롤 rewrite 불가) |
| `QueryMaskingMiddleware` | 83 | **(b) + 배선** | 규칙은 골격 `safe_model_data`가 더 강하다. **다만 Tavily 쿼리 인자 경계에 적용하는 배선은 신규** |
| `SearchBudgetMiddleware` | 92 | **(b)** | 상태에서 호출수를 세는 안전상한. 골격 `PostgresToolQuotaEnforcer`는 durable·동시 admission 직렬화 |
| **`SourceTierMiddleware`** | 81 | **🟡 (c) 부분** | 1·2차 출처 없으면 미확인 치환. 골격엔 `ContextFact.trust_level`은 있으나 **URL 기반 등급 분류기가 없다** |

> §8 정책("6종 → 3종, 골격이 못 보는 것만")이 실측으로 확인됐다.
> **존치 3종** = `TenantScope`(중첩) · `ReviewGate`(재구현) · `SourceTier`(신규 로직).
> **제거 3종** = `Guardrails` · `QueryMasking`(배선만) · `SearchBudget` — 골격이 durable하게 더 강하다.

#### 도너 실측 — 골격 개념 부재 확인 (grep)

| 개념 | 도너 파일 수 |
|---|---|
| RLS | **0** |
| outbox | **0** |
| idempotency/멱등 | **0** |
| approval/승인 | **0** |
| checkpointer | **0** (langgraph postgres 직접 사용) |
| interrupt | **1** — `HumanInTheLoopMiddleware(interrupt_on=EXECUTE_INTERRUPT_CONFIG)` (`apps.py:97`) |

> 🟢 **예상보다 나은 지점**: 도너에 HITL interrupt가 **실재**한다(`execute` 도구에 한정).
> 이중 게이트를 피하려 의도적으로 `execute`만 걸어둔 설계 주석도 있다(`apps.py:89`).
> 골격 접합 시 이 interrupt를 **approval-linked outbox + 단회 nonce**로 승격시키면 된다 —
> 처음부터 만드는 것보다 훨씬 낫다.

- [x] **1.2: 요구사항 125건 전건 판정 완료** ✅ — 도너 11 · 골격 31 · **신규 51** · 소멸 32 (§3)
- [x] **1.3: (c) 51건을 8묶음(C1~C8)으로 전개** ✅ — C8은 Phase 2.0에서 이미 해소

**게이트**: ✅ 미판정 0건. (a) 11건 전부 파일:라인 근거 기재.

#### Phase 1 결산

| 산출 | 값 |
|---|---|
| middleware 판정 | 6종 483 LOC → **존치 3 / 제거 3** |
| 요구사항 판정 | **125건 / 미판정 0** |
| Phase 3 실작업량 | **(c) 51건** |
| 최우선 충돌 발견 | `thread_id` 형식 → **Phase 2.0에서 해소** |
| 예상 밖 이득 | 도너에 HITL interrupt **실재** — 처음부터 만들지 않아도 된다 |

---

### Phase 2: 골격 접합 — 권위 경계 (§2.1)
**Goal**: 도너 코드가 Store OS 권위를 우회할 수 없게 배선
**Status**: Pending — PLAN_44 Phase 3 완료 후 착수

#### RED
- [ ] 2.1: §3 인수 요구사항을 **도너 대상 RED 테스트**로 활성화

#### GREEN
- [x] **2.0: `thread_id` 규약 확립** ✅ 2026-08-14 — **접합의 선결 조건**
  - 종전 생산자 `graph_driver._thread_id`가 PLAN_44 Phase 3과 함께 사라져 **골격에 생산자가 0**이었다
  - 신설: `domain/services/checkpoint_safety.py`의 `checkpoint_thread_id()` / `parse_checkpoint_thread_id()`
  - 형식 위반은 **생산 시점에 `ValueError`** — DB에서 RLS 거부로 발견되면 늦다
  - 도너 `case_id`(단일 값)는 그대로 거부된다. 규약 = `checkpoint_thread_id(tenant_id, case_id)`
  - 센서 [`test_checkpoint_thread_id.py`](../../test/unit/domain/test_checkpoint_thread_id.py) **18건**
  - 🔬 **실 DB 교차검증 11/11 일치** — 파이썬 판정이 `storeos_checkpoint_thread_tenant()`보다
    관대하지 않음을 실증(단일값·3부분·대문자·공백·빈 파트 전부 동일 거부)
- [x] **2.2: `resolve_chat_model` → `ModelGatewayPort` 경유 완료** ✅ 2026-08-14
  - 신설 [`infrastructure/agents/model_seam.py`](../../src/infrastructure/agents/model_seam.py)
    `GatewayBoundModelFactory` — 도너 `ModelFactory` 자리에 그대로 꽂힌다
  - 🚨 **`token_budget` 미바인딩이면 팩토리 생성 자체가 실패** — A5가 찾은 최대 위험
    (도메인 `evaluate_budget`은 미설정을 "무제한"으로 읽는다)
  - 게이트웨이 판정(`BLOCK` 등)을 **삼키지 않고** 그대로 돌려준다
  - `LangChain BaseChatModel`을 **상속하지 않는다** — 상속하면 게이트웨이가 보장할 것이
    프레임워크 훅으로 샐 수 있다. 최소 호출 표면만 노출
  - 센서 [13건](../../test/unit/agents/test_model_seam.py) · 🔬 뮤테이션 3종 실증
    (예산 가드 제거 1 · privacy 미전달 2 · allowlist 빈 값 3)

  > 🔍 **fake만 통과하는 접합은 접합이 아니었다.** unit 테스트를 전부 통과한 초안이
  > 실 `StaticModelGateway`에서 **전 호출 BLOCK**이었다. 세 번 막혔고 셋 다 계약을 몰라서였다:
  > ① `PrivacyDecision missing` — 판정을 아예 안 실었다
  > ② `PrivacyDecision does not bind` — pd와 request의 `redaction_profile`이 어긋났다(전 필드 대조)
  > ③ `provider did not return measured usage` — **게이트웨이는 미계측 호출을 fail-close 한다**
  >
  > 실 게이트웨이 접합을 테스트로 고정했다 — 정상 경로(usage 계측·비용 산정·감사 1건)와
  > allowlist 밖 provider가 **호출조차 되지 않음**을 함께 검증한다.
- [x] **2.3a: `ExecutorPort` → 승인 경계 결속 완료** ✅ 2026-08-14 (C1 착수분)
  - 신설 [`infrastructure/agents/executor_seam.py`](../../src/infrastructure/agents/executor_seam.py)
    `ApprovalBoundExecutor` — 도너 시그니처 호환, **효과 0**
  - **도너가 준 `store_id`를 버린다** — 권위는 frozen `RunContext.identity`.
    도너 `TenantScopeMiddleware`가 빠져도 권위가 새지 않는 **중첩 방어**
  - payload를 **내용 해시에 결속** — `action`/`detail` 한 글자 차이가 다른 승인이 된다
  - 영수증은 `approval:{id}` — "집행됐다"는 **거짓을 모델에게 말하지 않는다**
  - 센서: 단위 [12건](../../test/unit/agents/test_executor_seam.py) +
    **실 PG [3건](../../test/integration/test_executor_seam_pg.py)**
  - 🔒 **실 PG로 실증**: 승인 대기 중 payload 바꿔치기 → `ApprovalStateConflict`.
    점주가 본 미리보기와 다른 것이 승인될 수 없다(골격이 불변 봉투를 전 필드 비교)
- [x] **2.3b: `NotifierPort` → 채널 경계 결속 완료** ✅ 2026-08-14
  - 신설 [`infrastructure/agents/notifier_seam.py`](../../src/infrastructure/agents/notifier_seam.py) `ChannelBoundNotifier`
  - 인앱(`web`·`app`·`magiclink`)은 **직접 전달**(서버소유 R2), 그 외는 **항상 outbox**
  - 🔒 외부 채널은 **인앱 드라이버에 닿지도 않는다** — 직접 발신 경로 자체가 없다
  - 거부·실패한 인앱 알림을 **버리지 않고 outbox로 흘린다** — 유실은 실패다
  - 도너 `store_id` 버림 · payload 내용 해시 결속 · 중복 enqueue는 정상 경로
  - 센서 [19건](../../test/unit/agents/test_notifier_seam.py) (security 6건 포함)
  - 🔬 뮤테이션: 외부 채널 직접발신 허용 → **6건 감지** · 권위 결속 제거 → **3건 감지** ·
    payload 해시에서 detail 제외 → **1건 감지**
    *(첫 시도한 store_id 뮤테이션은 값을 저장만 하고 쓰지 않아 무효였다 — 실질 약화로 다시 검증)*
- [x] **2.4: Tavily `SearchPort` → `ToolPolicyGateway` 등록 완료** ✅ 2026-08-14
  - `web_search`를 canonical 레지스트리에 **`driver`/R1**로 등록(`policy_hook`) —
    `grant_api_fetch`와 같은 등급(외부 조회, 되돌릴 수 없는 부작용 없음).
    서버소유 스키마(`query`·`max_results`)라 모델이 목적지·키를 못 정한다
  - 신설 [`infrastructure/agents/search_seam.py`](../../src/infrastructure/agents/search_seam.py)
    `PolicyBoundSearch` — **인가가 `EXECUTE_SYNC`이 아니면 실행에 도달하지 않는다**
  - `max_results` **서버 상한 10** — 모델이 큰 수를 넣어도 못 넘는다
  - 센서 [17건](../../test/unit/agents/test_search_seam.py) (security 8건)

  > 🔍 **골격 탐지기의 실제 갭을 찾았다.** 질의 살균을 테스트하다 발견 —
  > 골격 `contains_sensitive_identity_data`는 전화·이메일·주민번호는 잡으면서
  > **사업자등록번호(3-2-5)는 통과**시켰다. 도너 `redact_identity`가 그걸 잡고 있었다.
  > 도너 미들웨어가 빠져도 외부 질의로 새면 안 되므로 **골격 도메인에 패턴을 추가**했다.
  > 하이픈 없는 10자리는 주문번호·수량과 구분되지 않아 잡지 않는다(오탐이 더 비싸다).
  > 갭과 오탐 경계를 [`test_safe_model_data.py`](../../test/security/test_safe_model_data.py)에 고정.
- [x] **2.5: 도너 `TenantScopeMiddleware` 중첩 실증 완료** ✅ 2026-08-14
  - Phase 1 판정("대체가 아니라 중첩")을 **실 PG로 검증**했다 —
    도너 미들웨어가 **아예 없어도** 접합부가 테넌트를 넘지 못한다
  - 센서 [3건](../../test/security/test_agent_seam_tenant_isolation_pg.py)

  | 검증 | 결과 |
  |---|---|
  | A run을 B 스코프로 승인 stage | `ApprovalNotFound` — **RLS 때문에 run 자체가 안 보인다** |
  | A에서 만든 승인이 B에 보이나 | 안 보인다(읽기 격리) |
  | 도너가 **다른 테넌트 store_id**를 밀어넣으면 | 무시하고 자기 store에 결속 |

  > 처음엔 `pytest.raises(Exception)`으로 넓게 잡았다. 실제로 무엇이 막는지 확인해
  > `ApprovalNotFound`로 좁혔다 — **왜 막히는지 모르는 통과는 증거가 아니다**.
- [x] 2.6: 도너 코드 착지 — **94 파일**, `store_os.*` 잔여 참조 0

  #### 계획 정정 — 전량 `infrastructure/`가 아니었다

  계획은 "착지 위치 = `src/infrastructure/` 아래(AST 가드가 domain/application의 LangChain
  import를 막으므로)"였다. **측정이 이를 뒤집었다** — 도너 domain·application은 실제로
  프레임워크에 닿지 않는다:

  | 층 | 도너 실측 import | 판정 |
  |---|---|---|
  | `domain/` | `__future__ collections dataclasses datetime enum re store_os types typing urllib` | stdlib뿐 — 그대로 domain 착지 가능 |
  | `application/` | `__future__ collections dataclasses datetime enum store_os` | infrastructure 참조 **0** |

  층을 뭉개는 편이 안전해 보였지만, 뭉개면 도너가 이미 지키던 종속규칙을 우리가 깨는 것이
  된다. 층을 보존해 착지했고 **AST 가드가 통과**한다.

  | 도너 | 착지 | 파일 |
  |---|---|---|
  | `domain/` | `src/domain/agents/` | 32 |
  | `application/` | `src/application/agents/` | 15 |
  | `infrastructure/agents/` | `src/infrastructure/agents/` | 21 |
  | `infrastructure/{persistence,external,config,mcp,batch}/` | `src/infrastructure/agents/{…}/` | 26 |

  #### 🔴 제외 6건 — 근거는 참조 실측

  | 제외 | 이유 | 인바운드 참조 |
  |---|---|---|
  | `services/labor_rules.py` | Store OS가 PLAN_36으로 소유(노무사 Ed25519 게이트) | `prepare_payroll` 1건뿐 |
  | `use_cases/prepare_payroll.py` | 〃 | **0** |
  | `use_cases/classify_attendance.py` | Store OS가 PLAN_35(PEO-02)로 소유 | **0** |
  | `value_objects/attendance.py` | 위 둘만 쓰던 고아 | 제외 후 0 |
  | `value_objects/payroll.py` | 〃 | 제외 후 0 |
  | `persistence/postgres.py` | 🚨 아래 | `mcp/server.py` 1건 |

  > **`eligibility.py`는 제외하지 않았다.** 이름이 겹쳐 LAB-01 자격(연차·퇴직금)인 줄 알았으나
  > 열어보니 **판정 적격**이다 — "이 판정이 이 매장에 해당하나"(폐업 여부·기준 강도·마감 경과).
  > 노무 자격과 무관한 도너 고유 개념이라 착지시켰다. `timeliness`·`budget`도 알림 축이라 착지.

  #### 🚨 `persistence/postgres.py`를 착지시키지 않은 이유

  도너 전 트리에 **`tenant_id`가 존재하지 않는다**(grep 참조 0). 격리는 `store_id` 앱 레벨
  namespace뿐이고, `PostgresStore`가 쓰는 LangGraph store 테이블에는 Store OS RLS 정책이
  없다. 게다가 같은 파일의 `postgres_checkpointer`는 **`thread_id=case_id`** 를 쓴다 —
  Store OS 규약 `{tenant_id}:{run_id}`([Phase 2.0](../../src/domain/services/checkpoint_safety.py))와
  정면 충돌하고 `storeos_checkpoint_thread_tenant()`가 SQL에서 강제하는 형식이다.

  즉 이 한 파일이 **테넌시 계약 밖에서 DB를 여는 유일한 경로**다. 골격이 이미 두 역할
  (Store·checkpointer)을 소유하므로 착지시키지 않았다.

  유일한 소비자였던 `mcp/server.py`는 `create_server(store=…)`로 **저장소를 주입받는**
  구조라 조립 표면은 무손상이다. `main()`만 Phase 5를 가리키며 fail-closed 한다 —
  배선 안 된 진입점이 조용히 RLS 없는 연결을 여는 것보다 낫다.

  #### 의존성 추가

  - `mcp>=1.29,<2` — 1.28.1이 **전이로만** 깔려 있었다. `src/`가 `mcp.server.fastmcp`를 직접
    import하므로 명시 선언한다(전이 의존은 상류가 바꾸면 조용히 깨진다).
  - `langchain-tavily>=0.2.18,<0.3` — 도너 외부 검색. [PolicyBoundSearch](../../src/infrastructure/agents/search_seam.py) 뒤에서만 호출된다.

- [x] 2.7: 도너 **테스트 스위트** 착지 — **614 passed · 5 skipped**(live)

  2.6은 프로덕션 94파일을 옮겼지만 그 자체로는 **커버리지 0**이다. 도너는 61파일 6,778 LOC의
  자체 스위트를 갖고 있었고, 이것이 착지 코드의 유일한 행동 증거다. 옮기지 않으면
  "돌아가는지 모르는 94파일"이 `main`에 남는다.

  | 도너 | 착지 |
  |---|---|
  | `tests/unit/{domain,application,infrastructure}` | `test/unit/agents/{…}` |
  | `tests/integration/infrastructure` | `test/integration/agents` |
  | `tests/e2e` | `test/e2e/agents` |
  | `tests/support` | `test/support` (결정론 `ScriptedChatModel`) |

  **제외 6건** — 2.6 제외와 짝을 이룬다:
  `test_classify_attendance` · `test_labor_rules` · `test_prepare_payroll`(PLAN_35/36 소유) ·
  `test_settings_postgres`(DSN 설정 제거) · `test_postgres_memory` ·
  `test_mcp_tools`(전 모듈 live + 제외된 `postgres_store` 의존) ·
  `test_architecture`(골격 AST 가드가 정본).

  > ⚠️ **Phase 5 부채**: `test_mcp_tools`는 MCP 툴이 HTTP 너머 공유 Postgres로 동작함을
  > 실증하던 3건이다. 테넌시를 아는 store 위에서 **동등한 커버리지를 다시 세워야** 한다.

  #### 하네스 조정 2건

  - `pytest-asyncio` + `asyncio_mode = "auto"` — 도너 미들웨어 6파일이 async다.
    착지 전 이 repo의 async 테스트는 **0건**이라 기존 동작을 바꾸지 않는다(측정 후 적용).
  - `live` 마커 등록 + **기본 skip**. 도너는 `addopts = "-m 'not live'"`로 껐지만,
    그 방식은 `pytest -m security` 같은 선택 실행이 `-m`을 덮어써 **실 API를 때린다**.
    대신 conftest에서 `STORE_OS_LIVE_TESTS=1` opt-in이 없으면 skip한다 — 선택 실행과
    무관하게 닫힌다.

  #### `SecretStr` — 착지가 드러낸 골격 결함

  `mypy`가 `ChatDeepSeek(api_key=str)`을 잡았다. 키를 `SecretStr`로 감싸 고쳤고,
  테스트를 **더 강한 성질**로 바꿨다 — 값 보존 + `repr`에 평문 없음 + 빈 키는
  `SecretStr("")`이 아니라 `None`(빈 secret은 클라이언트가 "키 있음"으로 오인해 env
  fallback을 건너뛴다). 뮤테이션 2종(감싸기 제거·항상 감싸기) 모두 감지.

**게이트**: security 356 · readiness 37 유지 · AST 가드 통과 · `mypy src` 389파일 ·
착지 99 모듈 import 성공 · 도너 스위트 614 passed · 시크릿 하드코딩 0(스캔)

---

### Phase 3: 에이전트 루프 이식
**Goal**: Concierge/Analyst/Searcher/Reviewer/Operator를 `/tick` 대체 경로에 배선
**Status**: In Progress (2026-08-14)

#### 3.0 배선 지점 실측 — `/tick`의 driver 자리 ✅

`/tick`이 요구하는 계약은 하나다:

```
GraphDriver = Callable[[ClaimedRun, TenantScope], DriveOutcome]   # runtime/tick.py
```

`ClaimedRun`은 `run_id`·`run_version`·`status`·`lease_owner`뿐이다 — 나머지(identity·policy·
capability·체크포인트)는 driver가 run store에서 읽는다.

**PLAN_44가 지운 `runtime/graph_driver.py`(1,222 LOC)는 git에서 복구 가능하고, 그 핵심인
INV-1 3분기는 그래프에 의존하지 않는다**:

| snapshot | 의미 | 처리 |
|---|---|---|
| `next != ()` + interrupt | 승인 대기 | 결정 없으면 **재invoke 0**(durable interrupt 보존), 있으면 `Command(resume=…)` |
| `next == ()` ∧ `created_at` 있음 | 이미 완료 | 크래시창 재claim이라도 **재invoke 금지** — 멱등 done(중복 모델콜·effect 0) |
| `next == ()` ∧ `created_at` 없음 | 최초 | fresh 초기 입력 invoke |

`next`만으론 never-run과 completed가 둘 다 `()`라 구별할 수 없어 `created_at`으로 나눈다.
이 로직은 어떤 LangGraph 그래프에도 적용되므로 **도너 `create_deep_agent` 산출 그래프에
그대로 재사용한다** — 크래시창 멱등을 다시 발명하지 않는다.

#### 3.0a 미배선 상태의 정직성 ✅ (2026-08-14)

배선 지점을 추적하다 발견: `/tick`이 driver가 **하나도 없는데** `driver_kind: "capability"`를
보고하고 있었다. PLAN_44가 capability driver를 지우면서 `drive is None`의 의미가
"여기서 실 driver를 만든다"→"driver가 없다"로 뒤집혔는데 라벨이 따라오지 않았다.
운영자에게 없는 것을 있다고 말하는 신호다.

또한 `driver=None`이 그대로 `run_tick`에 들어가 claim된 run이
`TypeError: 'NoneType' object is not callable`로 넘어졌다 — 로그만 보고는 원인을 알 수 없다.

- `driver_kind` → `injected` | `unconfigured` (2상태. capability driver는 존재하지 않는다)
- `_unconfigured_agent_driver` — 신설 `AgentRuntimeUnavailable`을 raise. **재시도 가능**이며
  run을 terminal로 보내지 않는다(미배선을 이유로 사용자의 run을 죽이지 않는다)
- 테넌트 격리 로그가 예외 **종류**를 함께 남긴다

센서 3건 · 뮤테이션 3종 전부 감지.

#### 🚨 3.1 차단 발견 — 게이트웨이에 **도구 호출 채널이 없다** (2026-08-14)

도너 에이전트를 조립해보고 알았다. 실측:

```
build_patrol_agent(container, model=<GatewayBoundModel>)
  -> AttributeError: 'GatewayBoundModel' object has no attribute 'count'
```

Phase 2.2의 model seam은 **최소 호출 표면**(`invoke(prompt)`)만 제공한다. unit 13건과
실 `StaticModelGateway`를 모두 통과했지만 **실제 소비자인 `create_deep_agent`에 넘길 수 없다**.
Phase 2.2에서 배운 "fake만 통과하는 접합은 접합이 아니다"가 한 층 위에서 반복됐다 —
이번엔 게이트웨이가 아니라 *에이전트 프레임워크*가 계약의 다른 쪽이었다.

그런데 `BaseChatModel` 상속만으로는 부족하다. 더 깊은 갭이 있다:

| 계약 | 현재 | ReAct가 요구하는 것 |
|---|---|---|
| `Provider` | `Callable[[Mapping], str \| tuple[str, ModelUsage]]` | 도구 호출 |
| `ModelResult` | `output_ref: str \| None` · `structured_output: AgentDecision \| None` | 도구 호출 |

즉 **골격 ModelGateway 경로 어디에도 tool call이 흐를 자리가 없다.** deepagents는 ReAct
루프이므로 모델이 도구 호출을 돌려주지 못하면 retrieval·signal·execute 툴이 **한 번도
발화하지 않는다** — 엔진이 통째로 무력하다.

우회(도너가 provider를 직접 호출)는 게이트웨이의 존재 이유를 부정하므로 배제한다.
따라서 **포트 확장**이 정답이며, `HARNESS_PROTOCOL §5`에 따라 단일 PR로 동기화한다:
`ports/model_gateway.py` + `test_runtime_contracts.py` sentinel + `TESTING.md`.

- [x] 3.1: 게이트웨이 도구 호출 채널 (포트 확장) → seam을 실 `BaseChatModel`로 ✅

  **포트 확장** — `HARNESS_PROTOCOL §5` 단일 PR 동기화(ports + sentinel + TESTING.md):

  | 계약 | 변화 |
  |---|---|
  | `ModelToolCall` | 신설 — `name`·`arguments`·`call_id` |
  | `ModelResult.tool_calls` | 신설, **기본 `()`** |
  | `Provider` | 3-튜플 `(text, usage, tool_calls)` **선택**. 기존 2-튜플 무변경 |

  기본값 `()`가 계약의 절반이다 — BLOCK 경로들이 기본값을 그대로 두므로 **차단된 호출은
  도구 호출을 실을 수 없다**. 계약 밖 형태는 조용히 버리지 않고 차단한다:
  무음 손실은 에이전트가 "모델이 아무것도 안 했다"로 읽고 루프를 끝내게 만든다.

  🔒 도구 호출은 **요청이지 허가가 아니다.** 게이트웨이는 모델이 지어낸 이름도 그대로
  전달한다 — 막는 것은 `ToolPolicyGateway`다. 여기서 걸러버리면 인가 지점이 둘로 갈라진다.

  **seam → 실 `BaseChatModel`.** `bind_tools` 이후에도 호출 경로는 게이트웨이 하나다.
  게이트웨이 차단은 **raise**한다 — `BaseChatModel` 계약에 '차단' 반환값이 없어서,
  빈 메시지를 돌려주면 ReAct가 "할 말이 없다"로 읽고 조용히 종료한다.

  센서 9 + 8(seam 13→17) · 뮤테이션 2종(전달 제거·검증 우회 — 후자는 5 케이스 전건 감지) ·
  `test_donor_agent_builder_accepts_the_seam`이 **실제 소비자**로 회귀를 막는다.
- [x] 3.2: `AgentGraphDriver` — 복구한 INV-1 3분기 위에 도너 그래프를 얹는다 ✅

  [`src/infrastructure/agents/tick_driver.py`](../../src/infrastructure/agents/tick_driver.py).
  옛 driver의 `_terminal_outcome`은 **가져오지 않았다** — 그쪽은 삭제된 capability 그래프의
  상태 필드(`needs_approval`·`async_job_ref`·`side_effect_ref`)를 읽는다. 도너 상태는 형상이
  달라서 그대로 옮기면 **없는 필드를 읽고 조용히 completed**가 된다. 복구한 것은 그래프에
  의존하지 않는 3분기뿐이다.

  #### 🔴 발견 — patrol 그래프는 `/tick`으로 구동 자체가 불가능했다

  실측: `build_patrol_agent(...).get_state(...)` → `ValueError: No checkpointer set`.

  도너는 patrol을 **단발 배치**로 설계했다(HITL 없음 → 인터럽트 없음 → 상태 보존 불필요).
  Store OS `/tick`은 lease 기반 크로스-tick 런타임이라 전제가 어긋난다:

  - checkpointer가 없으면 `get_state`가 깨져 **아예 구동되지 않는다**
  - 우회해도 재claim된 run이 처음부터 다시 돌며 모델콜·외부효과를 중복한다(INV-1 붕괴)
  - 한 tick 데드라인 안에 끝나야 한다 — lease/drain 설계와 충돌

  `build_patrol_agent`에 `checkpointer`를 추가했다(concierge와 같은 자리, 기본 `None`이라
  직접 호출·테스트는 무영향). **도너 코드 수정 1건** — 지금까지 중 처음이다.

  센서 11건(실 LangGraph 그래프로 검증 — snapshot을 흉내내면 계약이 아니라 상상을 테스트한다) ·
  뮤테이션 4종(created_at 분기·미승인 전진·테넌트 가드·실패 은폐) 전건 감지 ·
  실 도너 그래프 구동 2건.

  #### 곁가지로 잡은 것 2건

  - **하네스 센서가 내 누락을 잡았다** — 신설 `AGENT_RECURSION_LIMIT`이 `.env.example`에
    없어 `test_env_key_parity`가 실패했다. 코드↔문서 drift 방지 센서가 설계대로 동작했다.
  - **만료된 테스트 1건** — `test_dossier_case_pg`가 `retention_until`에 고정 시각
    `2026-08-14T12:00:00Z`를 썼다. DB 보존 게이트는 `retention_until <= now()`를 실시간
    판정하므로, **이 세션 중 그 시각을 지나며**(Phase 3.1 게이트 통과 → 8분 뒤 3.2 게이트
    실패) 깨졌다. 내 변경과 무관한 시한폭탄이다. 형제 테스트들이 이미 쓰던 대로 now 기준
    상대값으로 고쳤다 — 게이트를 느슨하게 만들지 않았다.
- [x] 3.3: composition root 배선 — **mon03 연결 완료** ✅

  `build_agent_tick_driver`(composition root). driver는 `ClaimedRun`만 받으므로 나머지는
  **저장소에서 읽는다** — 이 run의 identity·policy·control·capability. 모델이 주거나
  프로세스 전역에서 오면 그것이 곧 권한 상승이다(F-D-2).

  | 조각 | 출처 |
  |---|---|
  | identity·policy·control·capability | `RunStateStore.load(run_id, scope)` |
  | 매장 스코프 | **저장된 identity**(도너 컨텍스트가 아니라) |
  | 모델 | `GatewayBoundModelFactory(ctx, gateway)` — 예산 미바인딩이면 생성 실패 |
  | resume | `ApprovalDecisionReader.decision_for_run` — INV-3 tri-state 그대로 |
  | checkpointer | 테넌트 바인딩 주입 |

  센서 6건 · 뮤테이션 3종(지시 가드·조립 가드·매장 스코프 고정) 전건 감지.

  #### ✅ 연결 완료 — mon03만 (2026-08-14 결정)

  `instruction_for`에 **기본값을 두지 않았다.** 매핑 없는 capability는 fail-closed 한다.
  [`agents/instructions.py`](../../src/infrastructure/agents/instructions.py)가 그 매핑이다.

  **mon03만 매핑했다.** capability 카탈로그에서 deep agent 계약을 선언한 것이 mon03뿐이다:

  | capability | decision_modes |
  |---|---|
  | mon03 | outer_graph · typed_model · **bounded_inner_agent · async_deep_agent** |
  | exe01 · lab01 · peo01 · peo02 | outer_graph · typed_model **만** |

  나머지를 자유 텍스트로 옮기려면 capability 계약을 먼저 바꿔야 하고, `lab01`은 노무사
  Ed25519 검수 게이트를 건드린다(검수 대상이 결정론 룰에서 모델 출력으로 바뀐다).
  ⚠️ 조사 중 `MON-02`는 agent-run 대상이 **아님**을 확인했다(`decision_modes=("deterministic",)`).

  `/tick`은 이제 `driver_kind: "agent"`를 보고한다. `drive is None`은 여전히 "주입된 driver가
  없다 = 실 production 배선을 만든다"는 플래그이므로, 에이전트 driver는 **별도 변수**에 담고
  호출 지점에서만 고른다 — `drive`에 바로 넣으면 dispatcher·스위퍼·prod 게이트가 통째로
  건너뛰어진다.

  #### 🔴 뮤테이션이 잡아낸 것 — 내 테스트 2건이 엉뚱한 이유로 통과했다

  `agent_driver`를 호출 지점에서 빼는 변이가 **통과**했다. 원인: `_seed_run`이 스냅샷 없는
  bare row를 넣어 run이 `VersionUnavailable`로 끝났고 가드에 닿지도 않았다. caplog 문자열은
  배치 실행 순서 때문에 우연히 있었고, 단독 실행하면 바로 실패했다. 제대로 생성된 run으로
  다시 썼다 — **왜 통과하는지 모르는 통과는 증거가 아니다.**

  #### 🔴 그 과정에서 찾은 실제 결함 — `RunContextResolver` 우회

  `RunContext`를 손으로 조립하면서 resolver를 건너뛰었다. 빠진 것: durable stop 확인,
  stale claim(run_version) 확인, 아티팩트 가용성, 그리고 **정책 `autonomy_limits`에서 오는
  `token_budget`**. 결과적으로 `token_budget=None`이 되어 Phase 2.2 fail-closed 가드가
  모든 모델 호출을 막았다. resolver를 쓰도록 고쳤다.

  #### 골격 방어 2겹 (테스트 환경에서 확인)

  체크포인트 테이블 생성이 두 번 막혔고 **둘 다 의도된 설계라 우회하지 않았다**:
  ① "checkpointer setup and tenant-bound runtime connections must be separate"
  ② 최소권한 `app` 롤은 스키마 DDL 권한 없음. 운영 배포 step과 같은 자리(admin 연결·스코프
  없음)에서 만들도록 했다.

  또한 run마다 새로 여는 checkpointer 커넥션을 `finally`에서 반납한다 — 지운 옛 driver도
  같은 이유로 `close()`를 갖고 있었다.
- [~] 3.4: (c) 나머지 — **C4·C6 완료 · C1 부분 완료**, **C7은 3.5로 이관**

  #### ✅ C4 subagent 권위 봉인

  도너 문서가 직접 말한다: "여기 넣은 것이 Analyst가 할 수 있는 전부다" — **도구 목록이
  곧 권위 경계**인데 검사하는 코드가 없었다. `build_analyst`/`build_searcher`가 아직
  production에 배선되지 않은 지금이 봉인할 때다.

  `seal_subagent`가 **조립 지점**(두 builder 안)에서 막는다 — 호출자가 기억해야 하는
  규칙은 언젠가 잊힌다:
  - 외부효과 도구(`execute`·`emit_signal`·`notify_send`·`commit_grant`) 위임 금지.
    부모는 승인 stager·outbox 경계를 지지만 자식은 그 둘을 모른다 — 물려주면 경계가
    복제되는 게 아니라 **사라진다**
  - canonical 레지스트리 등록 도구는 **R0/R1까지만**
  - `checkpointer`·`store`·`subagents` 키 거부

  **구조는 이미 막고 있었다**(실측 `deepagents==0.7.5`): subagent `create_agent_kwargs`에
  checkpointer·store가 **없고**, `SubAgent` TypedDict에 `subagents`가 **없다**(깊이 ≤ 2,
  요구 ≤3 충족). 핀 고정 의존성이 주는 보장이라 업그레이드가 조용히 깰 수 있어 회귀
  센서로 붙잡았다. 센서 17건 · 뮤테이션 3종 감지.

  > ⚠️ **알려진 갭**: 도너 도구 8종(`retrieve_*`·`emit_signal`·`execute`·`draft`)은
  > canonical 도구 레지스트리 **밖**이다(실측: `web_search`만 등록). R-tier·quota·감사가
  > 붙지 않는다. 권위는 접합부와 도너 ReviewGate가 잡지만 레지스트리 편입은 별도 결정이다.

  #### ✅ C6 예외 경로 살균

  tick의 테넌트 격리 로거는 `str(exc)`를 남긴다. 도너 노드·툴·서드파티 예외 메시지에
  매장 데이터가 섞이면 **로그가 유출 경로**가 된다. 골격 `safe_graph_node`가 노드 이름만
  남기는 것과 같은 규칙을 도너 그래프 경계에 적용했다 — 우리가 지은 `DomainError`는
  통과(차단 사유를 잃지 않는다), 그 밖은 **종류만** 남긴다. `raise … from None`으로
  원본이 traceback에 다시 나타나지도 않게 했다.

  #### ✅ C1 완료 — 승인 왕복이 실제로 닫혔다

  **1) 🔴 내가 "잔여"라고 적은 것이 애초에 없는 잔여였다 (2026-08-14 정정).**
  `/v1/approvals` → outbox 연결은 **이미 존재했고 이미 원자적이었다.**
  `PostgresApprovalProcessor._decide`가 한 트랜잭션에서 ① 승인 행에서만 payload를 읽고
  (`approval_reader.py:387-390`) ② `payload_hash == sha256(payload_ref)` 검증
  (`:406-409`) ③ 승인 CAS(`:477-483`) ④ outbox insert + 기존 행 binding 재검증
  (`:486-525`) ⑤ `graph_runs` 전이(`:557+`)를 한다. "승인 시점 vs resume 시점 원자성
  트레이드오프"라고 적었던 것도 **존재하지 않는 선택지**였다 — 이미 승인 시점 단일
  트랜잭션이다.

  결과적으로 내가 만든 `approve_and_enqueue_stored`는 그 경로를 우회하는 **더 약한
  복제**였다(payload_hash 검증·execute_before 만료·매장 일치·자기승인 금지·graph_runs 전이
  없음). 소비자도 없었다. **삭제했다.** 그것이 검증하던 3가지 성질은 삭제하지 않고
  **production 경로(`PostgresApprovalProcessor`)에 재조준**했다 —
  `test_approval_outbox_atomicity.py`.

  **2) 그래서 seam의 정산 분기는 enqueue가 아니라 조회다.** 승인 후 도너 HITL이 tool을
  재호출하면 이미 결속된 outbox job을 `PostgresApprovalOutboxRef`로 **읽어** 그 참조를
  돌려준다. 🔒 읽기 전용인 것이 핵심이다 — 이 경로에 enqueue 권한을 주려면 승인자 `Actor`를
  들려줘야 하고, 그 순간 "에이전트가 자기 행동을 승인"하는 구멍이 열린다.
  승인인데 job이 없으면 `ApprovalSettlementBroken`으로 실패한다(성공 영수증을 지어내지 않는다).

  seam이 선언만 하고 production 구현이 없던 `approval_status` 의존도 함께 메웠다
  (`PostgresApprovalStatusReader` — run 최신행 tri-state와 달리 **그 승인 행**을 읽는다).

  **3) 이 정정을 잡은 것은 새로 쓴 왕복 테스트다.** `test_executor_seam_pg.py`가
  stage → 점주가 실 `PostgresApprovalProcessor`로 승인 → 재개 호출 → outbox 영수증까지
  한 줄로 통과시킨다. outbox 행이 **정확히 1개**임을 확인하므로 "재호출이 두 번째 job을
  만들지 않는다"도 같이 고정된다. 뮤테이션 4종 전부 검출(가드 제거·잘못된 id 반환·
  status 고정·`_decide` insert 생략).

  **4) 🔴 승인 재개가 실제로는 부러져 있었다.** Phase 3.2/3.3에서 "INV-3 tri-state 그대로
  전달"이라고 쓰고 커밋했는데, 도너 `HumanInTheLoopMiddleware`는
  `{"decisions":[{"type":"approve"|"reject"}]}`를 요구한다. `"yes"`를 넘기면
  `TypeError: string indices must be integers`. 내 인터럽트 테스트가 bare `interrupt()`를
  써서 못 잡았다 — **또 fake를 테스트한 것**이다.

  고치는 과정에서도 두 번 틀렸다: (a) 오염된 그래프 재사용으로 맞는 형태를 틀렸다고 결론낼
  뻔했고 (b) `snapshot.interrupts`와 `task.interrupts`를 더해 결정을 2배로 만들었다(같은
  인터럽트를 두 곳에서 보여준다).

  지금은 실 도너 그래프로 확인된다 — **승인 → executor 1회, 거부 → 0회.** 모르는 resume
  신호는 승인으로 해석하지 않고 거부한다.

  **C1 잔여 = 0(코드).** ⚠️ 단, `ApprovalBoundExecutor`는 여전히 `src/` 어디에서도
  **조립되지 않는다** — 현재 배선된 patrol 그래프의 도구는 `draft`·`emit_signal`·
  `retrieve_*` 7종이고 `execute`가 없다(도너 의도: "사람 없는 배치에서 인터럽트는 승인이
  아니라 정지"). 따라서 이 왕복은 **테스트로 실증됐지만 production 경로에는 아직 없다.**
  3.5 concierge 컷오버에서 살아난다. 그전까지 "승인 흐름이 동작한다"고 읽으면 안 된다.

  #### ⏭ C7 deep agent job 테넌시 → 3.5로 이관

  실측: **`deep_agent_jobs` 행을 만드는 코드가 없다**(PLAN_44가 producer를 제거, 테이블
  0행). 테넌시를 부여할 대상이 없으므로 지금 구현할 수 없다. MON-03 async dossier
  producer를 다시 세우는 **3.5 컷오버와 같은 작업**이라 그쪽으로 옮긴다. (F06 하드 FK
  때문에 테이블 자체는 drop 불가 — `HUMAN_ACTIONS §11.3`.)
- [x] **3.5a: MON-03 job store 복구 완료** ✅ 2026-08-15 — C7의 절반

  `deep_agent_jobs` 생산자가 없어 **F06 dossier 조사가 죽어 있었다**(테이블은 F06 하드 FK
  때문에 살아 있고 `grants.py`가 계속 소비 중). store(638 LOC)와 계약 스위트 3건을 복구했다.

  **동기 실행 대체가 불가능한 이유는 스키마다**: `timeout_seconds` 최대 86400초(24h) vs
  run lease 최대 3600초, 그리고 `deep_agent_job_events`에 `claimed`·`reclaimed`·`heartbeat`.
  0033은 처음부터 async 큐이고 F06 FK 때문에 스키마를 바꿀 수도 없다.

- [ ] **3.5b: dossier 조사 앱 저작 — Phase 5·6 이후로 순서 조정** (2026-08-15 결정)

  🔴 **도너에는 조사자가 없다**(실측: `patrol`·`concierge` 두 앱뿐, `batch/` 비어 있음,
  "research" 언급 0). 옛 조사자 `mon03_deep_agent.py`(1,268 LOC)를 PLAN_44가 지웠으므로
  이건 *배선*이 아니라 **신규 저작**이다. 처음에 "생산자 재건"이라 적은 것은 과소평가였다.

  실제 신규 규모는 재측정 결과 **~500–700 LOC**다 — 옛 1,268 중 `_GatewayDeepAgentModel`
  121은 Phase 2.2 `model_seam`이, `_ToolBoundaryMiddleware` 96은 2.4/3.4 게이트가,
  `_ExecutionMeter` 76은 도너 `ModelCallBudget`이, claim/complete는 3.5a store가 이미 소유한다.
  남는 것 = 러너 · projection/request encode-decode glue · specialist 1개 · patrol에 붙일
  `request_dossier_research` 도구.

  **무엇을 조사하나(오해 방지)**: 웹 검색이 아니다. 옛 specialist는 `tool_names=()`였다.
  점주가 답한 `safe-fact:`와 `document:approved:`를 공고 요건 **항목마다 근거와 함께 매핑**하고
  공식 HTTP(S) URL을 인용으로 달고 미해소 충돌을 표시하는 일이다 — `DossierArtifact`가
  이 전부를 코드로 강제한다(근거 없는 항목·비공식 인용·임의 ref 접두사는 `InvalidValue`).
  `external_effect_count() -> 0` — 시스템은 신청을 **대신 하지 않는다**.

  **순서 결정(2026-08-15)**: Phase 5(MCP)·6(계약 회복 검증)을 먼저 닫고 그 다음에 저작한다.
  관측 하네스가 먼저 생겨야 새 앱을 검증할 수단이 생긴다.

  #### ✅ 3.5b 진행분 (2026-08-15)

  - **생산자** `dossier_producer.py` — tick 안에서 job 생성 + 케이스 결속. 센서 7 · 뮤테이션 5/5
  - **러너** `dossier_runner.py` — claim → 구동 → complete/fail. 센서 4 · 뮤테이션 4/4
  - `build_agent_model_request`를 `model_seam`에서 추출 — tick 모델콜과 durable job이
    **같은 privacy 판정 조립 지점**을 쓴다

  두 계약 위반을 테스트가 잡았다: ① 랜덤 `request_id` 때문에 멱등 재생이 "입력이 바뀌었다"로
  거부됐다(durable job은 재현 가능한 요청이어야 한다) ② 계량 키를 러너가 6개만 적었는데
  store는 7개 전부를 요구한다 → 정본을 store에서 가져오도록 고쳤다(`USAGE_KEYS` 공개).

  #### 🔴 마지막 배선 — 두 가지가 걸린다 (2026-08-15 실측)

  **1) patrol에 툴로 붙이는 것이 맞는지부터 의심스럽다.** F06 상태 흐름은
  `matched_candidate` → `facts_needed`(점주가 답함) → `dossier_researching`이다. 즉 조사
  착수 계기는 **점주가 사실을 답한 것**이지 patrol의 일일 순회가 아니다. patrol에 툴을
  붙이면 모델이 매 tick "지금 조사할까"를 판단하게 되는데, 그 판단은 이미 상태기계가
  결정론적으로 하고 있다. 생산자를 **코드가 직접 부르는 편**이 맞을 가능성이 높다 —
  그러면 아래 2)도 자동으로 사라진다.

  **2) 지시문을 바꾸려면 아티팩트 승격을 타야 한다.** `instructions.py`가 "문구를 바꾸면
  `prompt_version`을 올려라"라고 하는데, 그 값은 기계적으로 못 올린다 —
  `artifacts.py:59-63`의 `_COMPILED_IMPLEMENTATION_VERSIONS`가 `prompt_version`을
  `{"p1","prompt-v1"}`로 **고정**하고, 벗어나면 `RuntimeArtifactManifestError`다
  (`:390-394`). 새 문구 = 새 컴파일 아티팩트 = PLAN_06 eval/promotion 경로.

  → 그래서 이 마지막 배선은 "툴 하나 등록"이 아니라 **착수 계기를 어디에 둘 것인가**의
  문제다. 결론이 나기 전에 patrol 지시문을 건드리면 승격 경로만 불필요하게 열린다.

- [ ] 3.6: C2 전체 루프 관측·증거 18 — **PLAN_45 최종 게이트**

**게이트**: capability별 e2e_loop GREEN · security/readiness 무감소

---

### Phase 4: 의존성·provider 전환
**Goal**: `deepagents==0.7.5` · **DeepSeek 전환 (확정 — 누락 금지)**
**Status**: ✅ **Complete — PLAN_44 Phase 4에서 선행 완료 (2026-08-14)**

> 7지점 전부 반영, `deepagents==0.7.5`·`langchain-deepseek 1.1.0` 설치 확인, uv 전량 GREEN.
> 잔여는 `langchain-tavily` 추가(4.3 — §2.1 R-tier 등록과 동시)와 실키 스모크(사람)뿐이다.
> 상세는 `PLAN_44_agent_layer_removal.md` Phase 4.

> 🔑 **DeepSeek 전환은 provider 파일 교체가 아니다 — 7개 지점이다** (2026-08-14 실측).
> 특히 **`provider_allowlist`를 빠뜨리면 ModelGateway가 전 모델콜을 fail-closed로 막는다.**

| # | 지점 | 내용 |
|---|---|---|
| 1 | `pyproject.toml` | `langchain-deepseek>=1.1.0` 추가 · `langchain-nvidia-ai-endpoints` 제거 판정 |
| 2 | `infrastructure/model/nvidia_provider.py` (169) | → DeepSeek provider로 교체 |
| 3 | **`infrastructure/policy/static_policy_provider.py:45`** | **`provider_allowlist: tuple = ("nvidia",)` → deepseek**. `PolicySnapshot`에 frozen되는 **보안 게이트** |
| 4 | `infrastructure/policy/postgres_policy_provider.py` | 운영 정책값 |
| 5 | `infrastructure/model/routing_gateway.py` | provider 라우팅 |
| 6 | `domain/interfaces/ports/policy.py:65` | 주석의 "NVIDIA text generation" 서술 갱신 |
| 7 | `.env.example` | DeepSeek 키 추가 · NVIDIA 제거 |

- [ ] 4.1: `deepagents` `>=0.6.11,<0.7` → `==0.7.5`
      *(PLAN_44 Phase 3이 유일 소비처 `mon03_deep_agent.py`를 이미 삭제 → 충돌 소멸)*
- [ ] 4.2: **위 7개 지점 전부** 반영
- [ ] 4.3: `langchain-tavily>=0.2.18` 추가 (§2.1 R-tier 등록과 동시)
- [ ] 4.4: `uv sync` → `uv.lock`
- [ ] 4.5: DeepSeek 실키 스모크
- [ ] 4.6: **OpenAI는 존치 확인** — OKF 임베딩·비전 전용(AGENTS.md). `embedding_provider`는
      텍스트 생성과 별도 frozen route라 함께 바꾸지 않는다

**게이트**: `provider_allowlist` 관련 security 테스트 GREEN · security 356 유지

---

### Phase 5: MCP 통합 배선
**Goal**: 도너 MCP 서버를 Store OS api 컨테이너에 **통합**
**Status**: Pending — **배포 형태 결정됨(통합, 2026-08-14)**

도너는 에이전트와 MCP 서버를 분리 배포하지만, Store OS는 **통합**한다(§7 결정 근거).
PLAN_34의 Cloud Run 단일 api + Scheduler `/tick` 토폴로지를 **바꾸지 않는다**.

- [x] 5.1: 통합 vs 분리 → **통합 확정**
- [x] **5.2a: 테넌시 인지 store 확보** ✅ 2026-08-15 — 5.2의 선결 조건

  `create_server(store=…)`는 저장소를 주입받는 구조라 조립 표면은 무손상이었지만,
  **주입할 store가 골격에 없었다**(실측: `grep BaseStore` 결과가 도너 코드 밖에서 0).
  §2.6에서 "골격이 이미 Store·checkpointer를 소유한다"고 적은 것은 checkpointer만 맞았다.

  🔴 그리고 그 부재가 **이미 production에 새고 있었다**: `composition.py`가
  `build_container()`를 인자 없이 불러 도너 컨테이너가 `InMemoryStore()`로 떨어져 있었다.
  관측·원장이 tick마다 증발해 MON-03 중복알림 방지가 성립할 수 없었다.
  → `0072_agent_store.sql` + [`store_seam.py`](../../src/infrastructure/agents/store_seam.py),
  `store_for` 미주입 시 구동 거부. 센서 11건 · 뮤테이션 5/6 검출.

- [x] **5.2b: 요청별 테넌트 결속 완료** ✅ 2026-08-15 —
  [`mcp_seam.py`](../../src/infrastructure/agents/mcp_seam.py) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

  실측 2건이 설계를 정했다:
  ① stateless streamable HTTP에서 `ctx.request_context.request`는 Starlette `Request`이고
  `Authorization`이 보인다 → 요청에서 테넌트를 해석할 수 있다.
  ② 🚨 **FastMCP는 동기 툴을 이벤트 루프 위에서 직접 호출한다**
  (`FuncMetadata.call_fn_with_arg_validation`: `fn_is_async`가 아니면 `return fn(**kw)`).
  도너 툴은 전부 동기이고 store가 이제 Postgres라, 툴 호출 하나가 DB 왕복 동안 서버 루프를
  막는다 — 인메모리일 때는 드러나지 않던 문제다. 그래서 래퍼를 **async**로 만들고 도너
  핸들러를 `to_thread`로 보낸다.

  `RequestScopedTenantStore`가 조립 표면을 건드리지 않고 매 연산을 지금 요청의 테넌트로
  위임한다. 스코프 없으면 거부(기본 테넌트로 떨어지지 않는다). 센서 7건 · 뮤테이션 4/4.
  §2.7 Phase 5 부채(`test_mcp_tools` 3건)를 **테넌시 축을 더해** 갚았다 — 두 테넌트가
  같은 `store_id` 인자로 불러도 서로를 못 본다.

- [ ] **5.2c: api 프로세스 mount + 실 인증 결속** — `app.mount("/mcp", …)`와 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  `resolve`를 골격 `api.auth`에 연결. 테넌트 해석 메커니즘은 5.2b가 이미 증명했다.

- [ ] 5.3: **MCP 도구도 `ToolPolicyGateway` 경유** — ⚠️ **구조적 장애물 (2026-08-15 실측)**

  #### 🔴 단순 wrap으로 풀리지 않는다

  `ToolPolicyGateway.authorize(call: ToolCallEnvelope, policy: PolicySnapshot)`이고
  `ToolCallEnvelope.identity`는 **`RuntimeIdentity`** 다. 그 21개 필드가 전부 *run* 개념이다:
  `run_id` · `thread_id` · `session_id` · `graph_version` · `executable_digest` ·
  `prompt_version` · `agent_version` · `tool_registry_version` · `okf_commit_sha` ·
  `ruleset_version` · `event_id` · `trace_id` …

  **MCP 요청에는 run이 없다.** 있는 것은 `ProductIdentity`(tenant·actor·role)뿐이다.
  그대로 밀어넣으려면 15개 넘는 권위 필드를 지어내야 하는데, 그러면 `tool_audit_sink`에
  **거짓 권위가 기록된다** — 게이트를 통과시키려고 감사 추적을 오염시키는 셈이라
  게이트를 안 거는 것보다 나쁘다. (이 세션에서 손조립 authority로 두 번 데었다.)

  #### 선택지 — 사람 판정 필요

  | | 접근 | 대가 |
  |---|---|---|
  | A | **MCP를 run 안에서만 호출 가능하게** 한다(호출자가 자기 run identity를 실어 옴) | 외부 MCP 클라이언트(Claude Desktop 등)를 포기. 통합 배포에서 in-process 에이전트는 애초에 MCP가 필요 없으므로 MCP의 존재 이유가 줄어든다 |
  | B | **MCP 전용 인가 표면**을 둔다 — run 게이트가 아니라 제품 라우터처럼 role 기반 + 별도 audit | `ToolPolicyGateway` 단일 게이트 원칙이 갈라진다. 두 게이트를 동기화해야 한다 |
  | C | **MCP 세션 = run**. 요청마다 진짜 run을 만들어 실 `RuntimeIdentity`를 얻는다 | 정직하고 게이트·감사가 그대로 성립. 대신 무겁고 run 수명주기/비용이 붙는다 |
  | **D** | **신원을 3축으로 분할한다** — `CallerIdentity`(누가: tenant·actor·role) + `ExecutionPin`(무엇으로: graph/prompt/agent/ruleset 버전) + `InvocationRef`(어느 호출: run·thread·trace·event id). 게이트가 **티어별로 필요한 축만** 요구한다: R0/R1은 CallerIdentity로 충분, R2+는 run 발행 후 handle 반환 | `RuntimeIdentity` 계약 변경. 다만 생성 지점이 12개(그중 3개는 역직렬화기)이고 리졸버가 중앙화돼 있어 표면이 좁다. 이름은 `RuntimeIdentity`로 유지해 "세 조각을 따로 들고 다니는" 새 실수 모드를 만들지 않는다 |

  > **D는 A/B/C의 대안이 아니라 전제를 고치는 안이다.** A·B·C는 전부 "21개 필드를 어떻게
  > 채우나"에 답하려 한다. D는 **왜 MCP 요청이 21개를 다 채워야 하는가**를 되묻는다 —
  > 게이트가 실제로 읽는 건 9개뿐이고(실측), MCP는 그중 4개를 이미 갖고 있으며 3개는
  > 정책에서 복사 가능하다. 거짓 권위를 지어낼 필요 자체가 사라진다.
  > 상세 설계·실측 비용은 `PLAN_46` Phase 7.

  현 상태는 **차단이 아니다** — 5.2b/5.2c가 테넌트 격리를 이미 강제하므로 MCP가 무방비인
  것은 아니다. 빠진 것은 R-tier·quota·`tool_audit_sink`다.
  ⚠️ 그리고 이 갭은 **MCP만의 문제가 아니다**: in-process patrol의 도달 가능한 7종
  (retrieval 5 · `emit_signal` · `draft`)도 같은 이유로 게이트 밖이다(도너 `ReviewGate` +
  `notifier_seam`이 대신 맡는다). 즉 A/B/C 판정은 MCP 배선이 아니라 **도너 도구 전체의
  인가 모델**에 대한 결정이다.

  #### 🔍 배선 실측 지도 (2026-08-15) — 무엇이 실제로 도달 가능한가

  | 도너 자산 | `src/`에서 조립됨? | 결과 |
  |---|---|---|
  | patrol 7 도구(`draft`·`emit_signal`·`retrieve_*` 5) | ✅ | `/tick`에서 실행됨 |
  | `ApprovalBoundExecutor`(execute) | ❌ 호출처 0 | 3.5 컷오버 대기 |
  | `PolicyBoundSearch` · `TavilySearcher` | ❌ 호출처 0(테스트에만) | **검색 미도달** |
  | `build_searcher` · `build_analyst` | ❌ 호출처 0 | subagent 미도달 |
  | `PostgresDeepAgentJobStore` | ❌ 호출처 0 | 3.5b 대기 |
  | `RequestScopedTenantStore`·`tenant_scoped` | ❌ 호출처 0 | 5.2c 대기 |

  > **2026-10-08 PLAN_70 개정.** 위 표의 `build_searcher` · `build_analyst` 행은 2026-08-15 시점의 기록입니다. PLAN_46 Phase 6.1 이후 `src/infrastructure/composition/runtime.py`의 `build_agent_subagents`가 두 함수를 조립합니다. analyst는 항상 만들고, searcher는 Tavily 키가 있을 때만 만듭니다. 두 함수는 `seal_subagent`를 불러 subagent를 만듭니다.

  → **좋은 소식**: 게이트 밖으로 나가는 외부 검색이 production에 **없다**(Tavily 미도달).
  "게이트를 지나는 도구가 하나뿐"이 곧 라이브 갭인 것은 아니었다.

  → **남는 진짜 질문**: 실제로 도달 가능한 도너 도구 7종(retrieval 5 + `emit_signal` +
  `draft`)은 `ToolPolicyGateway`가 아니라 도너 `ReviewGate`와 골격 `notifier_seam`을
  지난다. 정규 도구 레지스트리 밖이라 R-tier·quota·`tool_audit_sink`가 붙지 않는다.
  5.3은 이 7종을 레지스트리에 올릴지, 아니면 ReviewGate+notifier_seam 조합을 동등한
  통제로 인정하고 문서화할지를 **먼저 판정**해야 한다 — 코드보다 판정이 앞선다.

  #### ✅ 판정 완료 (2026-08-15)

  | 항목 | 결정 |
  |---|---|
  | 인가 모델 | **D — 신원 3축 분할.** 게이트가 티어별로 필요한 축만 요구한다 |
  | 도구 7종 | **ToolRegistry에 등재.** R-tier·quota·`tool_audit_sink`를 받는다 |
  | R-tier 배정 | retrieval 5 = **R0** · `draft` = **R1** · `emit_signal` = **R2** |
  | 검색축 | **살린다 — R2.** `PolicyBoundSearch`·`TavilySearcher`·`analyst`·`searcher` 배선 |

  `emit_signal`에 **이중 승인은 걸지 않는다** — 도너 `ReviewGate`가 이미 게이트하므로
  R2의 quota·audit만 받고 승인 경계는 한 겹으로 유지한다(설계서 7B와 같은 판단).

  구현은 `PLAN_46` Phase 7(3축 분할·레지스트리 등재)과 Phase 6.1(검색축)이 소유한다.
  ⚠️ 검색축은 **`PLAN_46` Phase 3B 선행 필수** — `analyst`·`searcher`가 `response_format`을
  쓰는데 그 채널이 아직 끊겨 있다(F-11/F-12).
- [ ] 5.4: `PLAN_34` 개정 **불필요** 확인 (토폴로지 무변경) — 확인만 하고 문서는 손대지 않는다
- [ ] 5.5: 분리 재검토 트리거 3종(§7)을 운영 문서에 기록

**게이트**: MCP 도구 호출이 `tool_audit_sink`에 기록됨 · R-tier 부여 확인 · security 356 유지

---

### Phase 6: 계약 회복 검증
**Goal**: 이식 완료 판정
**Status**: Pending

- [x] **6.1: 마커 회복 검증 완료** ✅ 2026-08-15 — ⚠️ **목표 수치가 낡았다**

  | 마커 | PLAN_45가 적은 목표 | 실측 | 판정 |
  |---|---|---|---|
  | security | 356 | **437** | ✅ +81 (PLAN_45 신설 센서) |
  | readiness | 37 | **36** | ✅ −1은 **PLAN_44가 이미 귀속·수용** |
  | e2e_loop | 23 | **19** | ✅ −4는 **PLAN_44가 이미 귀속·수용** |

  6.1의 "356/37/23 회복"은 **PLAN_44 이전 기준선**이라 그대로 쓰면 영원히 미달로 읽힌다.
  PLAN_44 §L49·L536이 감소분을 이미 귀속했다: readiness −1 = soft memory retention 제거,
  e2e_loop −4 = `test_tick_capability_loop.py` 전량(삭제된 capability 그래프 드라이버 대상).

  **대체 커버리지는 실재한다**: `test_tick_runtime.py` + `test_tick_driver.py` +
  `test_tick_driver_composition.py` **46건 GREEN**. 다만 `e2e_loop` 마커가 없어 그 카운트에
  잡히지 않는다. 숫자를 맞추려고 마커를 다시 붙이지 **않았다** — 마커 수는 목표가 아니고,
  붙이면 "회복했다"는 착시만 생긴다. 판정 근거는 커버리지 실재이지 카운트가 아니다.

- [x] **6.2: 웹 계약 회복 검증 완료** ✅ 2026-08-15
  - `pnpm api:generate` → **drift 0** (MCP 라우터를 일부러 복구하지 않은 5.2a 판단이 유지됨)
  - `pnpm typecheck`(web + mobile) exit 0
  - web vitest **42 passed · 1 skipped**
  - Playwright **실행함**: 킷 스모크 `e2e:selftest` **1 passed**. 전체 critical flow는
    `[setup] authenticate`에서 멈춘다 — `E2E_USER_EMAIL`·`E2E_TEST_SECRET` env가 없어서다
    (시크릿 커밋 금지 항목, 코드 결함 아님). 18건이 미실행으로 남는다.
    → **사람 항목**: 두 env를 넣으면 critical flow가 열린다. `playwright.config.ts`가
    스스로 `pnpm dev`를 띄우므로 앱 기동은 별도 준비가 필요 없다.
- [ ] 6.3: 인수 요구사항 전건 GREEN + **뮤테이션 실증** (PLAN_44 Phase 1 규약)
- [ ] 6.4: `PLAN_00 §1.1` 갱신 · `PLAN_39` `superseded_by` 표기

---

## 5. Risk Assessment

| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| **도너에 RLS·outbox 없음** → 보안 불변식 미충족 | **높음** | **높음** | 골격 존치가 전제. 도너 미들웨어는 방어심도로만. security 356이 판정자 |
| **F06 ↔ `deep_agent_jobs` 하드 FK** — 테이블 드롭 불가, `dossier_researching`이 MON-03 job 존재 전제 | **높음** | **높음** | ① 도너가 동형 job 행 생산 ② F06 스키마 개정 — Phase 1에서 택일 |
| 도너에 진입점 없음(CLI 미구현) | 확정 | 중 | Phase 3.2에서 신규 작성. 도너 README도 P0 잔여로 명시 |
| ModelGateway 우회 | 중 | **높음** | resolve 지점이 하나라 접합 용이. AST/센서로 직접 `init_chat_model` 금지 강제 |
| Tavily = 미검토 외부 도구 | 중 | 중 | R-tier 부여 전 사용 금지. prompt injection 가드 |
| **5433 포트 충돌** — 도너 compose(`store-os-postgres-1`)와 이 레포(`storeos-db`) | 중 | 중 | 동시 기동 금지. 이식 중 특히 위험 |
| 도너 `budget` 의미 혼동(신호 vs 토큰) | 중 | 중 | 이름 분리 후 둘 다 유지 |
| PLAN_36 LAB-01 사인오프 무효화 | 낮 | **높음** | 이식이 readiness 값을 건드리지 않음을 게이트로 확인 |

---

## 6. Rollback Strategy

| Phase | 롤백 |
|---|---|
| 1 | 문서만 — 무위험 |
| 2 | composition root 배선 revert |
| 3 | capability 단위 컷오버라 **capability별 개별 revert** |
| 4 | `pyproject.toml`·`uv.lock` 복원 + `uv sync` |
| 5 | 배포 결정 문서 revert |

전체 되돌리기: PLAN_44 Phase 0 직전 태그 `pre-plan44`.

---

## 7. 사람 결정

### ✅ 결정됨 (2026-08-14)

| 항목 | 결정 | 근거 |
|---|---|---|
| **모델 provider** | **DeepSeek 전환 확정** — Phase 4의 7개 지점 전부 | 사용자 확정. 도너 정합 |
| **MCP 배포 형태** | **통합** (별도 서비스로 분리하지 않음) | ① `ToolPolicyGateway`가 도구 권한을 이미 코드로 강제 → 프로세스 격리의 추가 이득 작음 ② 도너 MCP 노출 표면은 조회 툴 + 신호 발송(임의 코드 실행 없음) ③ PLAN_34가 Cloud Run 단일 api + Scheduler `/tick`으로 확정 ④ ADR-01 선례 *"별도 마이크로서비스는 팀 규모·배포 파이프라인 대비 과잉"* ⑤ **MCP가 HTTP(streamable) 인터페이스라 나중에 분리하기 쉽다 — 되돌림 비용이 낮은 방향** |
| **middleware 정책** | **골격이 못 보는 것만 유지** (§8) | 현 6종에 턴 상한 2중·도구 상한 3중 중복 존재 |

> **MCP 분리 재검토 조건** — 아래 중 하나라도 발생하면 분리한다:
> ① MCP가 sandbox/임의 코드 실행을 하게 됨(프로세스 격리가 보안 경계가 됨)
> ② 제3자에게 MCP 노출 ③ 도구 실행이 api와 다른 스케일 특성(장기 실행)을 갖게 됨

### ⏸ 보류 (2026-08-14) — 판단 재료는 확보됨

| 항목 | 보류 사유 | 재개 조건 |
|---|---|---|
| **soft memory 존폐** | 제품 표면이 아직 없다(PLAN_35 잔여 = 실 read model web 표면). 지금 정할 필요가 없다 | PLAN_35 web 표면 착수 시 |
| **model replay 존폐** | — | Phase 2 ModelGateway 접합 시 함께 판정 |

**보류 시 기본 처분 = 보존.** 코드·마이그레이션(`0031`·`0041`·`0046`·`0047`)을 지우지 않는다.
파괴적 조치는 결정 후에만 한다(PLAN_44 Phase 5와 동일 원칙).

<details><summary>판단 재료 (재개 시 참조)</summary>

| | 무엇인가 | 유지 가치 | 비용 |
|---|---|---|---|
| **soft memory** | 점주 소통 선호 기억(`communication`/`format`/`style`). **propose-only** — 에이전트가 제안만, 사람 승인 후 `active`. 턴당 3건 상한, PII는 `quarantined` | 개인화 UX | 마이그레이션 3개 + RLS + 승인 흐름 |
| **model replay** | 모델 응답이 도착했는데 checkpoint 커밋 전 프로세스가 죽는 경우의 안전장치. 턴마다 durable request identity를 claim하고 PII-free 결과를 저장해 재생. pending claim은 **자동으로 훔치지 않음**(provider 멱등성 부재 → fail-closed) | **비용 사고 직결.** provider를 DeepSeek로 바꿔도 멱등성 부재는 그대로 | 마이그레이션 1개(`0047`) |

> 초기 소견: **replay는 유지 쪽이 합리적**(provider 교체와 무관하게 문제가 남고 돈이 걸림),
> **soft memory는 쓰는 화면이 생길 때 판단**.
</details>

### ⏳ 미결

- [x] ~~🔴 **capability별 에이전트 지시 — Phase 3.3 연결 게이트 (2026-08-14 신규)**~~
      ✅ **판정 (2026-08-15)**: **`mon03`만 도너 쪽**이다. 나머지(`exe01`·`lab01`·
      `peo01`·`peo02`·`mon02`)는 매핑 없이 **fail-closed 유지** — capability 카탈로그에서
      deep agent 계약을 선언한 것이 mon03뿐이고, 선언 없이 지시문을 지어내면 "무엇을
      하라고 했는지 아무도 모르는" 실행이 실 tenant run으로 나간다.
      ⚠️ `lab01`은 특히 임의 전환 금지 — 노무사 Ed25519 검수 게이트 대상이다.
      아래는 판정의 근거로 남긴다.

  삭제된 capability 그래프와 도너 엔진은 **결정 방식이 다르다**:

  | | 결정 근거 | 성격 |
  |---|---|---|
  | 삭제된 capability 그래프 | 센서가 준 **구조화된 관측** | 결정론 룰엔진 |
  | 도너 deep agent | **자유 텍스트 지시** + ReAct | 모델 주도 |

  MON-03·EXE-01·PEO-01·PEO-02·MON-02 각각이 어느 쪽인지, 도너 쪽이면 무엇을 지시받는지가
  필요하다. 코드는 `instruction_for`를 **주입 필수**로 두고 매핑 없는 capability를
  fail-closed 한다 — 기본 프롬프트를 두면 "무엇을 하라고 했는지 아무도 모르는" 실행이
  실 tenant run으로 나간다. 결정 전까지 `build_tick_runtime`에 연결하지 않는다.

- [x] ~~**F06 처분**~~ — ✅ **해결 (2026-08-15)**: ① **도너가 동형 job 행을 생산**한다.
      F06 스키마는 건드리지 않았다 — 하드 FK가 요구하는 형태 그대로 `deep_agent_jobs`
      행을 만든다. 착지물: `dossier_producer.py`(진입점)·`dossier_runner.py`(큐 소비).
      **잔여는 처분이 아니라 배선**이며 `PLAN_46` Phase 5(3.5b)가 소유한다 —
      tick에서 선택자가 producer를 부르고 `run_draft`가 도너 그래프에 닿는 부분.
- [x] ~~도너 라이선스·출처 확인~~ — ✅ **해결 (2026-08-15)**: 도너는 **팀 자체 산출물**이다
      (사용자 확인). 외부 라이선스 의무가 없으므로 서드파티 NOTICE는 대상이 아니다.
      `PLAN_46` Phase 6.4는 **출처·이식 경위 기록**으로 범위가 줄었다 — 다음 사람이
      "이 94파일이 어디서 왔는가"에 답할 수 있게 하는 것이 목적이다.
- [ ] **zip 동봉 `.env` 크레덴셜 점검** — 추출에서 제외했고 **열지 않았다**. 팀 자체
      산출물이라 외부 유출 경로는 아니지만, 실 키가 들어 있었다면 회수 여부는 여전히
      사람이 판단한다(코딩 에이전트는 이 파일을 읽지 않는다).

---

## 8. Middleware 정책 (확정 2026-08-14)

> **기준**: SKILL.md — *"middleware guardrails는 방어심도이지 RBAC·RLS·게이트웨이·스키마·outbox의
> 대체가 아니다."* → **유지 = 골격이 구조적으로 볼 수 없는 것(루프 내부)** / **제거 = 골격이 이미
> 경계에서 강제하는 것의 재구현**

현 `inner_agent.py` 6종의 실측 중복 (PLAN_44 Phase 3에서 삭제되므로 **지금 다듬지 않고 본 방침만 승계**):

| 강제 | 중복도 |
|---|---|
| 턴 상한 | `_ContextGuardMiddleware.before_model` + `ModelCallLimitMiddleware` → **2중** |
| 도구호출 상한 | `_ContextGuardMiddleware` + `_ReadToolPolicyMiddleware` + `ToolCallLimitMiddleware` → **3중** |

### 이식 후 목표 — 3종

| 유지 | 역할 |
|---|---|
| GatewayBinding | 모델콜을 `ModelGatewayPort`에 묶는 권위 경계 |
| ToolPolicyAdapter | **루프 내** 도구 호출 → `ToolPolicyGateway` + R0/R1 강제 (바깥 골격은 inner loop을 못 본다 — 중복 아님) |
| ContextGuard (**상한 체크 제거**) | 컨텍스트 검증 · projection 안전성만 |

| 제거 | 대체 |
|---|---|
| 턴/도구 상한 2·3중 | `RuntimeControlKnobs` + `budget_ledger` + `tool_quota` (골격) |
| `DecisionValidation` | structured output(`response_format`) 흡수 가능한지 Phase 1에서 판정 |

### 도너 middleware 6종 병합 판정 (Phase 1)

| 도너 | 판정 방향 |
|---|---|
| `tenant_scope` | 유지 — RLS **위** 방어심도 |
| `search_budget` · `source_tier` | 유지 — 외부 탐색 고유(Store OS에 대응 없음) |
| `review_gate` | Store OS approval/outbox와 **통합 판정** — 이중 게이트 금지 |
| `guardrails` · `query_masking` | Store OS privacy/redaction과 **중복 판정** |

---

## Progress Tracking

- Phase 1 (접합 판정): **100%** ✅ 2026-08-14 — middleware 6종 실측(존치 3/제거 3),
  요구사항 **125건 전건 판정**(도너 11·골격 31·**신규 51**·소멸 32), 미판정 0
- Phase 2 (골격 접합 — 권위 경계): **100%** ✅ 2026-08-14 — 2.0·2.2·2.3a·2.3b·2.4·2.5·
  **2.6 도너 착지(94파일)**·**2.7 도너 스위트 착지(614 passed)** 완료.
  신설 센서 67건, 실 PG 6건, 뮤테이션 10종, 골격 결함 2건 시정(사업자번호 탐지·`SecretStr`)
- Phase 3 (에이전트 루프 이식): **~70%** — 3.0 배선지점·3.0a 미배선 정직성·3.1 도구호출
  채널(포트 확장)·3.2 `AgentGraphDriver`(INV-1 복구)·3.3 mon03 연결·**3.4 완료** .
  `/tick`이 `driver_kind: "agent"`를 보고하고 mon03 run이 모델 경계까지 간다
  (실증: `ModelCallBlocked: selected provider missing`).
  **3.4**: C4 subagent 봉인 · C6 예외 살균 · **C1 완료**(승인 재개 실동작 수정 +
  정산=조회 정정 + 왕복 실증). ⚠️ C1의 왕복은 테스트로만 도달한다 —
  `ApprovalBoundExecutor`가 `src/`에서 조립되지 않고 patrol에 `execute` 도구가 없다.
  **3.5b**: 생산자·러너 완료(센서 11 · 뮤테이션 9/9). 잔여 = 착수 계기 위치 판정 ·
  `run_draft`에 도너 그래프 연결 · **C2 관측 18**(최종 게이트)
- Phase 4 (의존성·provider): **100%** ✅ PLAN_44 Phase 4에서 선행 완료
- Phase 5 (MCP 배선): **~55%** — 5.1 통합 확정 · **5.2a 테넌시 인지 store**(0072 +
  `store_seam.py`, production이 `InMemoryStore`로 떨어져 있던 결함 시정) ·
  **5.2b 요청별 테넌트 결속**(`mcp_seam.py`, FastMCP가 동기 툴로 루프를 막는 문제까지 시정) · (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  **5.2c 조립+골격 인증 결속**(`register_tools` wrap 훅 — 도너가 툴을 늘려도 자동 포함).
  센서 10 · 뮤테이션 8종 중 6 즉시 검출, 1은 행동보존, 1은 진짜 공백이라 테스트 추가 후 검출.
  잔여 = **5.3 인가 모델 판정**(A/B/C — 사람) · 5.4/5.5 문서
- Phase 6 (계약 회복 검증): **~95%** — 6.1 마커 회복 판정(목표 수치가 PLAN_44 이전
  기준선이라 낡았음을 확인, 감소분은 이미 귀속됨) · 6.2 웹 계약 drift 0 · 타입체크 ·
  vitest GREEN · Playwright selftest GREEN. 잔여 = critical flow 18건(E2E 시크릿 env — 사람)

**전체**: 약 96%

## Notes & Learnings

- (2026-08-14) 도너는 **에이전트 엔진**이지 백엔드가 아니다. HTTP 0·진입점 없음·RLS 없음·outbox 없음.
  따라서 "교체"가 아니라 **"골격 위에 접합"**이 정확한 표현이다.
- (2026-08-14) 도너의 모델 resolve 지점이 `external/models.py` **한 곳**이라 ModelGateway 접합이
  예상보다 쉽다. 반대로 `ExecutorPort`/`NotifierPort`는 승인·outbox 계약과 정면으로 만나 가장 어렵다.
- (2026-08-14) 도너 설계서 §1.1이 *"게이트를 subagent로 두면 모델이 건너뛴다"*며 Reviewer를
  `wrap_tool_call` middleware로 둔 것은 Store OS의 *"권한 강제는 프롬프트가 아니라 코드"*와 같은 사상이다.
  **설계 철학은 정합한다 — 갭은 인프라(RLS·outbox·HTTP)에 있다.**
