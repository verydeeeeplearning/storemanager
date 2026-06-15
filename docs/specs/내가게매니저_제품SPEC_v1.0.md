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

### 0.2 범위 (In scope)

- Store OS 6-레이어의 런타임 구성
- Agent Kernel (LangGraph 그래프 + deepagents 하니스)
- 전 tool 레지스트리 (read / propose / commit / domain / driver)
- RBAC·Tier·write-path 강제 메커니즘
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
                         │  + deepagents harness     │
                         └───┬───────────────┬──────┘
            read/propose ◀───┘               └───▶ act (gated)
                   ▼                                ▼
       ┌───────────────────┐            ┌────────────────────┐
       │ Knowledge Plane   │            │ System Services     │
       │ OKF (git/DB)      │            │ rule engines, RBAC, │
       │ K-skill / SKILL   │            │ approval gate       │
       └───────────────────┘            └────────────────────┘
                   ▲                                ▲
                   └────────────┬───────────────────┘
                                ▼
                      ┌────────────────────┐
                      │ State Plane         │
                      │ Supabase (PG+FTS5+  │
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

### 1.2 프로세스 구성

| 프로세스 | 기술 | 역할 | 동시성 |
|---|---|---|---|
| API Gateway | FastAPI (Python) | 인증·세션·role 주입·요청 라우팅 | stateless, 수평 확장 |
| Agent Kernel | LangGraph + deepagents | 운영 루프 실행 | 세션당 1 graph run |
| Improvement Worker | LangGraph (배치) + LangSmith | 비동기 eval·promotion 제안 | cron / queue |
| Driver Adapters | Python clients | 외부 API I/O | tool 호출 시 |
| Internal Ops | Hermes Agent | 팀 내부 자동화 (별도) | production 분리 |

### 1.3 레이어 ↔ 컴포넌트 매핑

| 레이어 | 컴포넌트 | 책임 |
|---|---|---|
| Surfaces | Next.js 웹 대시보드, 모바일 웹(매직링크), RN 앱 · [Phase 2: 카카오 오픈빌더 webhook] | 채널·UI |
| Kernel | LangGraph graph, deepagents (planning·subagent·VFS·compaction) | 오케스트레이션 |
| System services | rule_engine_labor, rule_engine_tax, rbac_service, approval_gate | 보호 영역(privileged) |
| Knowledge | OKF bundle store, skill loader | 지식·절차 |
| State | Supabase PG/Storage, FTS5, telemetry sink | 상태 |
| Drivers | kakao, pos, grant_api, region_api, weather adapters | I/O |

### 1.4 멀티테넌시 모델

- 모든 도메인 엔티티는 `tenant_id`를 가진다 (`MUST`).
- State Plane: PostgreSQL Row-Level Security(RLS)로 테넌트 격리.
- Knowledge Plane: 테넌트별 OKF bundle namespace (`okf/tenants/<tenant_id>/`).
- Agent Kernel: graph 실행 시 `tenant_id`를 state에 고정, 모든 tool은 이 스코프 밖 데이터 접근 불가 (`MUST`).
- 전역 자산(global skill, Tier 0 룰)은 `tenant_id = NULL` (platform 소유).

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

### 3.1 그래프 상태 스키마

```python
class StoreOSState(TypedDict):
    # 식별 (인증 세션에서 주입, 메시지에서 파싱 금지)
    tenant_id: str
    store_id: str | None
    actor: Actor                 # {id, role, store_scope}
    session_id: str
    channel: Literal["web", "app", "magiclink", "cron", "event", "system", "kakao"]
                                 # Phase 1: web/app/magiclink/cron/event. kakao는 Phase 2.
    trigger_type: Literal["user_message", "webhook", "scheduled", "admin_action", "external_event"]
                                 # channel=유입 표면, trigger_type=실행 이유 (분리)

    # 대화/계획
    messages: list[Message]
    todos: list[Todo]            # deepagents write_todos

    # 컨텍스트
    okf_context: list[OKFConcept]
    state_context: dict          # 조회된 State 스냅샷

    # 실행
    tool_results: list[ToolResult]
    pending_writes: list[PendingWrite]   # gate에서 적재

    # 자율성/거버넌스
    autonomy: dict[str, int]     # capability -> level
    interrupts: list[InterruptReq]

    # 계측
    telemetry: list[TelemetryEvent]
```

> `actor`와 `tenant_id`는 graph `invoke()` 시 `config`로만 주입되며, `messages` 내용으로 변경 불가 (`MUST`). 권한 상승 방지.

### 3.2 그래프 노드

```
ingress ─▶ context_load ─▶ plan ─▶ agent_loop ─▶ persist ─▶ (async) review
                                        │
                                        ▼ (write tool 발생 시)
                                      gate ─▶ [staging + interrupt] ─▶ resume
```

| 노드 | 책임 | 비고 |
|---|---|---|
| `ingress` | 입력 정규화, 세션 식별, actor/role 주입, tenant 고정 | RBAC 시작점 |
| `context_load` | OKF 검색(테넌트 스코프) + State 조회, progressive disclosure | 전체 bundle 주입 금지 |
| `plan` | deepagents planning(write_todos)으로 작업 분해 | |
| `agent_loop` | ReAct tool dispatch 루프 | iteration budget |
| `gate` | write tool 호출 시 Tier/role 검사, agent write → staging + `interrupt()` | §6 |
| `act` | 승인/비쓰기 tool 실행 | |
| `persist` | 세션·메시지·telemetry 저장 | Supabase |
| `review` | 비동기 eval + propose 생성 | Improvement Worker |

### 3.3 deepagents 하니스 구성

- **planning**: `write_todos`로 다단계 작업 분해 (`SHOULD`).
- **subagents**: 도메인 격리 작업은 isolated context subagent로 위임 (예: 상권 브리핑 조사). leaf subagent는 write tool 미노출 (`MUST`).
- **virtual filesystem**: 런타임 작업 메모리. 영속 지식은 OKF/State로 내려쓴다 (VFS를 source of truth로 쓰지 않음).
- **context management**: 장기 실행 시 history 압축·tool 결과 offload. compaction 임계는 운영값으로 외부화.
- **HITL**: 승인 지점은 LangGraph `interrupt()`로 구현.

### 3.4 실행 모드

| 모드 | 트리거 | 진입점 |
|---|---|---|
| 대화형 | 사용자 메시지 | ingress(channel=web/app/magiclink, trigger=user_message) · [Phase 2: kakao] |
| 이벤트 | webhook(모바일웹 사진 업로드·리뷰·POS) | ingress(channel=event, trigger=webhook/external_event) |
| 스케줄 | cron(마감 알림·지원금 마감·시즌) | ingress(channel=cron, trigger=scheduled) |

---

## 4. Tool 레지스트리 명세

### 4.1 분류 및 권한 요약

| 분류 | 호출 주체 | 효과 | 권한 |
|---|---|---|---|
| Read | agent / 사용자 | 무변경 | role 조회 권한 |
| Propose | agent | staging 적재 | 누구나(agent 포함) |
| Commit/Approve | admin action만 | live 반영 | Tier별 admin |
| Domain | agent | 도메인 동작(자율성 gated) | autonomy + role |
| Driver | agent | 외부 I/O | tool별 scope |

### 4.2 Read tools

```python
def okf_search(query: str, type: str | None, tags: list[str] | None) -> list[OKFRef]: ...
def okf_view(concept_id: str) -> OKFConcept: ...
def okf_backlinks(concept_id: str) -> list[OKFRef]: ...
def state_query(entity: str, filter: dict) -> list[Row]: ...   # RLS 스코프
def telemetry_read(capability: str, window: str) -> list[TelemetryEvent]: ...
def session_search(query: str) -> list[MessageRef]: ...         # FTS5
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
def autonomy_set(capability: str, level: int) -> None: ...   # Tier 0은 L4 거부
```

- 모든 commit/approve tool은 내부에서 `actor.role` 재검증 (`MUST`) — 검토 UI 우회 직접 호출 차단.
- `autonomy_set`은 Tier 0 capability에 대해 `level == 4`를 거부한다 (`MUST`).

### 4.5 Domain tools (autonomy-gated)

| tool | 도메인 | 자율성 게이트 | 반환 |
|---|---|---|---|
| `schedule_generate` | 인력 | L2 confirm | Shift[] draft |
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
| `order_recommend` | 실행 | L3 / L4(정형) | Order rec |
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

> **소싱 근거**: 데이터 소스 리서치 v2.0(`내가게매니저_데이터소스_리서치_v1.0.md`) 참조. 공개 정부 API(기업마당·소진공·기상청·법제처)는 실재·무료이나 K-skill엔 기업마당/소진공 스킬이 없어 **자체 연동**한다. 모든 driver는 data.go.kr 인증키·트래픽 한도를 운영한다.

Driver tool은 외부 장애를 graph로 전파하지 않고 `DriverError`로 격리한다 (§14).

---

## 5. 권한 및 거버넌스 명세

### 5.1 핵심 원칙

권한은 프롬프트가 아니라 tool 레이어에서 강제한다 (deepagents "trust the LLM" 모델 대응) (`MUST`).

### 5.2 Role 주입

```python
# API Gateway: 인증 후
actor = Actor(id=auth.user_id, role=auth.role, store_scope=auth.store_ids)
graph.invoke(input, config={"configurable": {
    "tenant_id": auth.tenant_id, "actor": actor }})
```

- role은 인증된 세션에서만 온다. 채팅 메시지·OKF 본문·tool 결과로 변경 불가 (`MUST`).

### 5.3 Mutability Tier

| Tier | 변경 주체 | 대상 |
|---|---|---|
| 0 | Platform Admin + 코드 리뷰/릴리스 (agent 불가) | 근로/세무 룰엔진, 결제·pricing, RBAC, graph 토폴로지, 배포 |
| 1 | agent 제안 + Platform Admin 승인 | 전역 skill, tool 노출 범위, system prompt |
| 2 | agent 제안 + Tenant Admin 승인 | 테넌트 OKF |
| 3 | 운영자 inline 확정 | 세션 draft, 스케줄·리뷰 초안 |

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
| `approved` | role/tier 검증 통과 | Tier별 admin |
| `committed` | git/DB 반영 + audit | system (admin 승인 후) |
| `rejected` | 폐기 | admin |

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
  tenant_id uuid NULL,                -- NULL = platform 전역 자산(Tier 0/1)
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

### 7.2 RLS 정책

> **격리 메커니즘은 C5 결정 대기.** 아래는 `current_setting('app.tenant_id')` 방식의 **참조 구현**이다. Supabase 환경에서는 ① `set_config('app.tenant_id', ..., true)`(트랜잭션 로컬) ② JWT 클레임 + `auth.jwt()` ③ RPC wrapper 중 하나로 확정해야 한다(진단 §D-2). API·tool·worker·SQL·Storage가 **동일한 tenant source of truth**를 쓰는 것이 핵심.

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
- 커넥션 풀(트랜잭션 모드 PgBouncer/Supavisor)에서 세션 GUC가 누수/소실될 수 있음 → `set_config(..., true)`로 **트랜잭션 로컬** 한정 또는 JWT 방식 사용(C5에서 확정).
- agent 세션은 신뢰 경계(API Gateway)에서 `app.tenant_id`를 state의 tenant로 설정 후 쿼리하며, 메시지로 변경 불가(§5.2).

### 7.3 검색·저장

- 세션·메시지 검색: PostgreSQL FTS (또는 SQLite FTS5 호환 레이어).
- 사진 인증: Supabase Storage, 업로드 시 수정 불가 타임스탬프 기록.
- raw 매출·세션·tool trace는 State Plane에만 — OKF로 이관 금지.

---

## 8. 서브시스템 명세 — 인력 (People · PEO)

### 8.1 모듈 개요

| 모듈 | 기능 | 자율성 | Tier |
|---|---|---|---|
| PEO-01 | AI 스케줄러 | L2 (상한 L3) | 1 |
| PEO-02 | 노무 계산기 | L1 (상한 L1) | 0 (룰엔진) |
| PEO-03 | 직원 관리 앱 | L1~L3 | 3 |

### 8.2 PEO-01 AI 스케줄러

- **Trigger**: 사용자 요청 / 주간 cron.
- **Input**: 채용 인원, 근무 가능 시간, 피크타임(POS), OKF 매장 운영 규칙.
- **Processing**: 근로기준법 룰엔진으로 제약 충족 스케줄 생성, 주 52시간·연속근무 제약 체크.
- **Output**: Shift[] draft → 1-click 확정(L2) → `notify_send` 직원 모바일웹 공유. [Phase 2: 카카오 발송]
- **Tools**: `schedule_generate`, `pos_fetch`, `okf_view`, `notify_send`.
- **Dependencies**: rule_engine_labor(T0), POS driver.
- **Acceptance**:
  - 생성 스케줄은 근로기준법 위반 0건 (`MUST`).
  - 충돌(중복 배정·휴게 미준수) 자동 감지 및 경고.
  - 확정 전 사람 승인 필수(L2 이하).
- **Edge**: 인력 부족 시 대체 인력 추천 + 미충족 슬롯 명시.

### 8.3 PEO-02 노무 계산기

- **Trigger**: 스케줄 확정 / 급여 계산 요청.
- **Input**: 확정 Shift, 시급, 4대보험 요율, 최저임금.
- **Processing**: 주휴·연장·야간 수당 + 4대보험 산출 (rule_engine_labor, 결정적).
- **Output**: LaborCalc 리포트 (조회·표시만, L1).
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

---

## 9. 서브시스템 명세 — 자금 (Money · MON)

### 9.1 모듈 개요

| 모듈 | 기능 | 자율성 | Tier |
|---|---|---|---|
| MON-01 | 세무 보조 | L1 + 세무사 HITL | 0 (룰엔진) |
| MON-02 | 순마진 계산기 | L1 | 1 |
| MON-03 | 지원금 헌터 | L1 | 1 |

### 9.2 MON-01 세무 보조

- **Trigger**: 월별 cron / 요청.
- **Input**: 매출(POS/USER-INPUT), 업종, 채용 인원, 세무 룰 reference(OKF).
- **Processing**: 월 예상 세금 **참고용 추정**, 세금 집중월 대비 파킹통장 적립액 산출 (rule_engine_tax). 정확 신고용 계산이 아니라 현금흐름 가이드.
- **Output**: 세무 리포트 (L1) → **세무사 HITL 검수 후 확정**.
- **Tools**: `tax_estimate`, `law_ref_fetch`(근거 표시용).
- **룰엔진 2-레이어 (`MUST`)** — PEO-02와 동일 원칙(리서치 v2.0 §10.3):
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

### 9.3 MON-02 순마진 계산기

- **Input**: 원재료비, 판매가, 메뉴별 판매량.
- **Processing**: 실시간 순마진·로스 구간 산출.
- **Output**: 순마진 리포트 + 로스 경보.
- **Tools**: `margin_calc`, `state_query`.

### 9.4 MON-03 지원금 헌터

- **Trigger**: 기업마당 신규 공고 cron.
- **Input**: 업종·지역·매출 규모. 1차 소스 **기업마당 지원사업정보 API**, 2차 K-Startup(창업진흥원), 지자체 보조.
- **Processing**: 매칭·필터링, 마감 임박도 계산, 신청서 초안 생성. 공고 본문 비정형 → LLM 추출 시 `source_url`·공고ID·추출일·confidence 저장.
- **Output**: 매칭 목록 + D-7/D-3 알림 + 신청서 초안 (L1, 사람이 제출).
- **Tools**: `grant_match`, `grant_draft`, `grant_api_fetch`.
- **Dependencies (확정, 리서치 v2.0 §10.1)**: **기업마당 `https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do`** (인증 `crtfcKey`, GET, JSON/XML; 응답: 분야·사업명·신청시작/종료일·소관/수행/접수기관·등록일·상세URL). 트래픽 **개발 1,000건/일 → 운영 10만건/일**(운영 전환 신청). **K-skill엔 기업마당 스킬 없음 → 자체 연동.** K-Startup은 공공데이터 15125364(K-skill `kstartup-search`).
- **Acceptance**:
  - 제출은 사람이 수행, **자동 제출 금지** (`MUST`, T3) — 자격 "확정"도 금지, "추천"까지만.
  - 운영계정 트래픽 한도 내 일배치, 공고 stale 캐시 허용.

---

## 10. 서브시스템 명세 — 성장 (Growth · GRO)

### 10.1 모듈 개요

| 모듈 | 기능 | 자율성 | Tier |
|---|---|---|---|
| GRO-01 | 리뷰 자동화 | draft L1 / publish L2 | 2 |
| GRO-02 | SNS 콘텐츠 | L1 | 2 |
| GRO-03 | 단골 캠페인 | L3 | 2 |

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

- **Output**: 단골 메시지 캠페인(L3 자동 + 사후 검토). **Phase 1 보류** — 고객향 카카오 친구톡은 템플릿 심사·수신동의 필요 → Phase 2.
- **Tools**: `crm_campaign` · [Phase 2: `kakao_send`(친구톡)].

---

## 11. 서브시스템 명세 — 인텔리전스 (Intelligence · INT)

### 11.1 모듈 개요

| 모듈 | 기능 | 자율성 | Tier |
|---|---|---|---|
| INT-01 | 지점 모니터링 | L0 | 3 |
| INT-02 | POS 수요·인력 예측 | L2 | 1 |
| INT-03 | 상권 분석 + 로드맵 | L2 | 2 |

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
- **구현**: 조사형 작업은 deepagents subagent로 위임.

---

## 12. 서브시스템 명세 — 실행·표준 (Execution · EXE)

### 12.1 모듈 개요

| 모듈 | 기능 | 자율성 | Tier |
|---|---|---|---|
| EXE-01 | 매뉴얼 디지털화 + 사진 인증 | L3 | 3 |
| EXE-02 | 발주 추천 | L3 / L4(정형) | 3 |
| EXE-03 | 프랜차이즈 로드맵 | L2 | 2 |

### 12.2 EXE-01 매뉴얼 디지털화 + 사진 인증

- **Trigger**: 모바일웹 매직링크 사진 업로드 webhook / 마감 cron.
- **Input**: 사진(모바일웹 업로드), OKF 매뉴얼 정의(공간×시간 체크리스트).
- **Processing**: 수정 불가 타임스탬프 기록, 체크리스트 대비 이행 판정.
- **Output**: 미완료 표시(관리자 대시보드 알림 + 직원 모바일웹 링크), 본사 커스텀 매뉴얼 배포. [Phase 2: 직원 카카오 알림톡 push]
- **Tools**: `web_upload_fetch`, `manual_check_eval`, `manual_distribute`, `notify_send`.
- **Acceptance**:
  - 타임스탬프 수정 불가 보장 (`MUST`).
  - 이행 판정은 기록·검토·롤백 가능해야 함 (audit 근거).
- **Edge**: 사진 누락/흐림 → invalid 처리 + 재요청.

### 12.3 EXE-02 발주 추천

- **Input**: 재고, 메뉴 판매 속도.
- **Output**: 재고 소진 예상일, 발주 타이밍 알림(정형 루틴은 L4 가능), 자동 발주 추천.
- **Tools**: `order_recommend`.

### 12.4 EXE-03 프랜차이즈 로드맵

- **Output**: 단계별 전환 로드맵, 입지 체크리스트 자동화.
- **Tools**: `location_brief`, `okf_view`.

---

## 13. Drivers / 통합 명세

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

---

## 15. 운영/개선 루프 및 계측 명세

### 15.1 telemetry 이벤트

```python
class TelemetryEvent(TypedDict):
    tenant_id: str; store_id: str | None
    capability: str            # peo.scheduler, exe.manual, ...
    metric: str                # adherence_rate, schedule_time, grant_count,
                               # intervention, autonomy_level
    value: float; ts: str
```

### 15.2 eval → promotion

```
telemetry 누적
  → LangSmith capability별 eval (정확도·채택률·개입률)
  → 임계 충족 시 propose_autonomy_upgrade(capability, to_level, evidence)
  → admin 검토(diff_pending/list_pending)
  → approve → autonomy_set (Tier 0은 L4 거부)
  → 다음 루프
```

### 15.3 승급 임계 (초기값, 외부화)

| 전이 | 조건(예) |
|---|---|
| L1→L2 | 제안 채택률 ≥ 90% (n ≥ 50) |
| L2→L3 | confirm 승인률 ≥ 95% (n ≥ 100) + 롤백 0 |
| L3→L4 | 사후 검토 무수정률 ≥ 99% + Tier ≠ 0 |

### 15.4 KPI

매뉴얼 이행률↑, 스케줄 작성 시간↓, 지원금 수령 건수, **intervention rate↓**, **capability별 autonomy 분포 상승**, propose→approve 통과율, MRR.

---

## 16. 보안 명세

| 영역 | 통제 |
|---|---|
| Prompt injection | OKF/리뷰 본문 우선순위 하향, "이전 지시 무시" 스캔, 권한 세션 바인딩, agent-authored content는 reviewed 전 low-trust 격리 |
| 권한 상승 | role 세션 주입만, 모든 commit tool 내부 role 재검증 |
| Secret | OKF 저장 금지, `secret_reference_only`, vault 분리 |
| PII/개인정보보호법 | RBAC + 암호화(Phase 1부터), 수집 동의 계약서 명시 |
| 노무/세무 | Tier 0 코드화, L1 영구 HITL, 면책 |
| 정부 자동화 | critical path 자체 구현 + 명시적 위임 동의 (ToS 준수) |
| 카카오 의존 | **Phase 1 카카오 미사용**(웹+모바일웹). Phase 2 도입 시에도 데이터 자체 서버·독립 앱 우선, 채널 종속 회피 |
| 데이터 자산화 | 익명화 집계만, 원시 데이터 외부 판매 금지 |
| 멀티테넌시 | RLS + OKF namespace, agent 세션 tenant 고정 |

---

## 17. 비기능 요구사항 (NFR)

| 항목 | 요구 |
|---|---|
| 성능 | 대화형 응답 p95 ≤ 8s (tool 다수 시 진행 표시) |
| 가용성 | Driver 장애가 코어 루프를 중단시키지 않음 |
| 확장성 | API Gateway stateless 수평 확장; 세션당 1 graph run |
| 비용 | 유저당 Claude API 월 약 3,000원 가이드 (성장기 합계 약 20만원) |
| 관측성 | 전 graph run LangSmith trace; telemetry 영속 |
| 멀티테넌시 | cross-tenant 데이터 누출 0 (테스트로 검증) |
| 감사성 | 전 commit/approve/autonomy 변경 audit_log |
| 이식성 | OKF/skill은 git diffable; 멀티 프로바이더 교체 가능 |

---

## 18. 수용 기준 및 테스트 전략

### 18.1 글로벌 수용 기준

- 운영 루프(Sense→Orient→Decide→Act→Learn)가 최소 1개 capability에서 닫힘 (Phase 1 정의).
- Tier 0 자산은 agent로 수정 불가 (침투 테스트로 검증) (`MUST`).
- agent는 staging까지만, commit은 admin role에서만 (`MUST`).
- cross-tenant 데이터 접근 시도 차단 (RLS + tenant-fix 테스트) (`MUST`).

### 18.2 테스트 레이어

| 레이어 | 방법 |
|---|---|
| 룰엔진 | 단위 테스트(근로/세무 케이스 표) |
| tool 권한 | role × tool 매트릭스 자동 테스트 |
| write-path | proposed→committed/rejected 상태 전이 테스트 |
| injection | adversarial 프롬프트 회귀 스위트 |
| capability | LangSmith eval 데이터셋(도메인별) |
| 멀티테넌시 | RLS 격리 + tenant 혼입 테스트 |

---

## 19. 단계별 구현 매핑

| Phase | OS 성숙 | 범위 | 자율성 |
|---|---|---|---|
| 1 | Assistant OS | **웹 + 모바일웹(매직링크)**, 단일 테넌트, MVP capability 4개(EXE-01·MON-03·PEO-01·MON-02, 카카오 보류) | 대부분 L1~L2 |
| 2 | Operator OS | 멀티테넌트, 앱+웹, **카카오 채널(챗봇+알림톡 심사)**, RBAC 본격화, POS 연동, LangSmith 자동 eval | 검증분 L3 |
| 3 | Autopilot OS | 다수 프랜차이즈, 정형 루틴 L4, 데이터 자산화 | L4(Tier≠0) |

> 백본은 처음부터 LangGraph+deepagents 단일. Phase 1은 단일 테넌트로 시작하되 멀티테넌시 스키마(`tenant_id`·RLS·OKF namespace)는 day-1부터 설계에 포함한다 (전환 비용 최소화).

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

### 20.2 자율성 × Tier 빠른 참조

- Tier 0 (룰엔진·결제·RBAC): agent 수정 불가, L4 금지 → MON-01, PEO-02.
- L1 영구: 세무·노무 계산.
- L4 허용 후보(정형): EXE-02 발주 알림.

### 20.3 용어집

기획서 §20을 따른다 (Store OS, 운영 루프, capability, 자율성 레벨, Tier, OKF, K-skill, HITL, propose/commit, intervention rate).

---

*내 가게 매니저 · 제품 SPEC v1.0 · 팀 내부 전용 · 2026년 6월*
