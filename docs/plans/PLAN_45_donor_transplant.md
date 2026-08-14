# Implementation Plan: 도너 Agent 엔진 이식 (Donor Transplant)

**Status**: Proposed
**Created**: 2026-08-14
**Last Updated**: 2026-08-14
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
| `LedgerPort` · `LedgerAuditPort` | `tool_audit_sink` · outbox 감사 |
| `ClockPort.now` | 기존 clock 주입 (`test_clock_injection_hygiene.py` 센서 있음) |
| `StoreProfilePort.get` | `PostgresStateRepository` (tenant-scoped) |
| `WatchSourcePort` · `DetectionQueuePort` | `run_queue` (DB-as-queue, SKIP LOCKED) |
| `SourceHealthPort` | observability (PLAN_29) |
| `CriteriaProposalPort.propose` | propose→approval. **직접 승격 금지** |
| `GroundingPort.is_grounded` | OKF Knowledge Plane |
| `CaseSimilarityPort` · `CaseIdFactory` | 기존 case 도메인 |
| `SearchCache` | 신규 — 캐시 정책 정의 필요 |

### 2.3 ⚠️ 의미 충돌

| 개념 | 도너 | Store OS | 처분 |
|---|---|---|---|
| **budget** | `SignalBudgetPort.count_emitted` = **신호 발송 예산**(알림 몇 건) | `ModelGatewayPort` 토큰/비용 예산 + `budget_ledger` | **둘 다 필요.** 이름 충돌 해소하고 각각 유지 |
| **memory** | LangGraph Store 네임스페이스 격리 | soft memory propose-only + RLS | PLAN_44 Phase 5 스키마 처분과 연동 |

---

## 3. 인수 요구사항 (도너가 만족해야 하는 것)

`PLAN_44_test_triage.md`의 (iii) 판정분. **Phase 1 완료 시 A3~A10분이 추가된다.**

### A1 테넌시·격리 — 15건

도너에 **RLS 없음**(grep 0건). 격리가 LangGraph Store 네임스페이스 수준이다.

- [ ] soft memory RLS 동등 보장 (또는 기능 제거 판정)
- [ ] `inner_model_results` replay 소유권·동시성 (또는 기능 제거 판정)
- [ ] async job 테넌트·lease·멱등 (**F06 FK 때문에 제거 불가** — §5)
- [ ] **`thread_id = {tenant}:{run}` canonical 형식 생산** — 안 지키면 checkpoint RLS가 전부 fail-closed

### A2 신원·권위 — 6건

도너에 **subagent가 실재**(analyst·searcher)하므로 직접 적용된다.

- [ ] 자식 subagent **권한 없음** (backend만, checkpointer/store/interrupt_on `None`)
- [ ] depth ≤ 3 · general-purpose 금지 · **R0/R1만**
- [ ] unfrozen/unsafe context 거부
- [ ] 부모 부재 시 **자식 model/tool 이전에** 중단
- [ ] model egress **이전에** identity mismatch 거부
- [ ] sensor capability ≠ frozen runtime → **모델콜 0회로** 실패

> 도너의 `TenantScopeMiddleware`·`ReviewGate`가 이 역할을 하는지 **Phase 1에서 코드로 판정**한다.

### A3~A10 — Phase 1 진행 중

승인·HITL / 도구 정책 / 예산 / PII·살균 / 메모리 propose-only / 멱등 / fail-closed / 관측성.

---

## 4. Implementation Phases

### Phase 1: 접합 판정 (코드 미변경)
**Goal**: 도너의 어느 코드가 어느 인수 요구사항을 만족하는지 실측 판정
**Status**: Pending

- [ ] 1.1: 도너 `middleware/` 6종(`tenant_scope`·`review_gate`·`guardrails`·`query_masking`·`search_budget`·`source_tier`)을 §3 요구사항에 대조
- [ ] 1.2: 각 요구사항을 **(a) 도너가 보장 (b) 골격이 보장 (c) 신규 구현 필요**로 판정
- [ ] 1.3: (c) 목록이 이식 실작업량이다 → Phase 3 태스크로 전개

**게이트**: 요구사항 전건에 판정 근거(파일:라인) 존재. 미판정 0건.

---

### Phase 2: 골격 접합 — 권위 경계 (§2.1)
**Goal**: 도너 코드가 Store OS 권위를 우회할 수 없게 배선
**Status**: Pending — PLAN_44 Phase 3 완료 후 착수

#### RED
- [ ] 2.1: §3 인수 요구사항을 **도너 대상 RED 테스트**로 활성화

#### GREEN
- [ ] 2.2: `resolve_chat_model` → `ModelGatewayPort` 경유로 교체 (단일 지점)
- [ ] 2.3: `ExecutorPort`·`NotifierPort` → approval + OutboxService 경유
- [ ] 2.4: Tavily `SearchPort` → `ToolPolicyGateway` R-tier 등록 + quota + audit
- [ ] 2.5: 도너 `TenantScopeMiddleware`를 RLS **위에** 중첩 (대체 금지)
- [ ] 2.6: 도너 코드 착지 위치 — **`src/infrastructure/` 아래**(AST 가드: LangChain import는 domain/application 금지)

**게이트**: security 356 · readiness 37 유지 · AST 가드 통과 · `mypy src`

---

### Phase 3: 에이전트 루프 이식
**Goal**: Concierge/Analyst/Searcher/Reviewer/Operator를 `/tick` 대체 경로에 배선
**Status**: Pending

- [ ] 3.1: Phase 1의 (c) 신규 구현 목록 소화
- [ ] 3.2: composition root 배선 (도너 진입점이 없으므로 **신규 작성** — 도너 P0 잔여)
- [ ] 3.3: capability 단위 컷오버 (MON-03 → EXE-01 → …). 각 컷오버마다 게이트 전량

**게이트**: capability별 e2e_loop GREEN · security/readiness 무감소

---

### Phase 4: 의존성·provider 전환
**Goal**: `deepagents==0.7.5` · **DeepSeek 전환 (확정 — 누락 금지)**
**Status**: Pending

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
- [ ] 5.2: 도너 `infrastructure/mcp/server.py`를 api 프로세스 내 배선 (별도 Cloud Run 생성 안 함)
- [ ] 5.3: **MCP 도구도 `ToolPolicyGateway` 경유** — reviewed MCP 정책. MCP 뒤에 있다고 게이트를 우회하지 않는다
- [ ] 5.4: `PLAN_34` 개정 **불필요** 확인 (토폴로지 무변경) — 확인만 하고 문서는 손대지 않는다
- [ ] 5.5: 분리 재검토 트리거 3종(§7)을 운영 문서에 기록

**게이트**: MCP 도구 호출이 `tool_audit_sink`에 기록됨 · R-tier 부여 확인 · security 356 유지

---

### Phase 6: 계약 회복 검증
**Goal**: 이식 완료 판정
**Status**: Pending

- [ ] 6.1: security **356** · readiness **37** · e2e_loop **23** 회복
- [ ] 6.2: `pnpm api:generate` drift 0 · 웹 타입체크 · vitest · Playwright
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

- [ ] **F06 처분** — 도너가 `deep_agent_jobs` 동형 행 생산 vs F06 스키마 개정 (§5 하드 FK)
- [ ] 도너 라이선스·출처 확인
- [ ] **zip 동봉 `.env` 크레덴셜 점검** — 추출에서 제외했고 열지 않았다. 실 키라면 회수 검토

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

- Phase 1 (접합 판정): 0%
- Phase 2 (골격 접합): 0%
- Phase 3 (루프 이식): 0%
- Phase 4 (의존성·provider): 0%
- Phase 5 (MCP 배포): 0%
- Phase 6 (계약 회복): 0%

**Overall: 0%** — PLAN_44 Phase 3 완료가 Phase 2 착수 조건

---

## Notes & Learnings

- (2026-08-14) 도너는 **에이전트 엔진**이지 백엔드가 아니다. HTTP 0·진입점 없음·RLS 없음·outbox 없음.
  따라서 "교체"가 아니라 **"골격 위에 접합"**이 정확한 표현이다.
- (2026-08-14) 도너의 모델 resolve 지점이 `external/models.py` **한 곳**이라 ModelGateway 접합이
  예상보다 쉽다. 반대로 `ExecutorPort`/`NotifierPort`는 승인·outbox 계약과 정면으로 만나 가장 어렵다.
- (2026-08-14) 도너 설계서 §1.1이 *"게이트를 subagent로 두면 모델이 건너뛴다"*며 Reviewer를
  `wrap_tool_call` middleware로 둔 것은 Store OS의 *"권한 강제는 프롬프트가 아니라 코드"*와 같은 사상이다.
  **설계 철학은 정합한다 — 갭은 인프라(RLS·outbox·HTTP)에 있다.**
