# 내 가게 매니저 전체 기능 Agent 메커니즘 및 I/O 정리

> 목적: MVP 4개뿐 아니라 전체 Store OS 기능을 사용자 가치, Agent/인프라 동작 방식, 입력/출력 형태로 한눈에 이해하기 위한 설명 문서다.  
> 정본 근거: `docs/specs/내가게매니저_제품기획서_v1.0.md`, `docs/specs/내가게매니저_제품SPEC_v1.0.md`, `docs/plans/PLAN_00_index.md`, `docs/plans/PLAN_07_phase2.md`, capability별 `PLAN_03~05B`, `PLAN_12~23`.

---

## 1. 전체 컨셉

`내 가게 매니저(Store OS)`는 자영업·프랜차이즈 운영자가 매장 운영에서 반복적으로 놓치는 일을 감지하고, 룰·지식·데이터로 해석하고, 사람이 승인 가능한 제안 또는 안전한 자동 실행으로 바꾸는 운영 OS다.

제품의 핵심은 "채팅형 AI 비서"가 아니라 다음 닫힌 루프다.

```mermaid
flowchart LR
  Sense["Sense\n매장 신호 감지"] --> Orient["Orient\n룰·지식·상태로 해석"]
  Orient --> Decide["Decide\nAgent가 행동 후보 결정"]
  Decide --> Act["Act\nTool 실행·알림·초안·확정"]
  Act --> Learn["Learn\ntelemetry·eval·개선 제안"]
  Learn --> Orient
```

사용자에게 전달하는 핵심 가치는 세 가지다.

| 가치 | 설명 | 사용자 체감 |
|---|---|---|
| 놓치는 운영 이벤트 감소 | 마감 인증, 지원금 마감, 스케줄 충돌, 원가 악화 같은 신호를 자동 감지 | "내가 직접 계속 확인하지 않아도 된다" |
| 승인 가능한 실행 초안 | 지원금 신청서, 스케줄, 리뷰 답글, 세무·노무 검수 패키지 등 사람이 바로 검토할 수 있는 산출물 생성 | "0에서 시작하지 않는다" |
| 시간이 지날수록 개선 | telemetry와 eval을 통해 반복 실패 패턴을 찾고 OKF/skill 개선을 propose | "우리 매장 방식에 점점 맞춰진다" |

---

## 2. 기능 맵

전체 기능은 5개 서브시스템, 15개 capability로 정리된다.

| 도메인 | 코드 | 기능 | Phase | 기본 자율성 | 사용자 가치 |
|---|---|---|---|---|---|
| 인력 | PEO-01 | AI 스케줄러 | Phase 1 MVP | L1→L2, 상한 L3 | 근로기준법 위반 없이 스케줄 초안 생성, 승인 후 공유 |
| 인력 | PEO-02 | 노무 계산기 | Phase 2 | L1 영구 | 수당·4대보험 계산과 노무사 검수 패키지 구성 |
| 인력 | PEO-03 | 직원 관리 앱 | Phase 2 | L1~L3 | 직원 할 일, 인증, 출퇴근, 관리자 현황 통합 |
| 자금 | MON-01 | 세무 보조 | Phase 2 | L1 + 세무사 HITL | 세금 추정, 서류 체크리스트, 세무사 검수 패키지 |
| 자금 | MON-02 | 순마진 계산기 | Phase 1 MVP | L1 | 원가·판매량 기반 순마진, 로스, 파킹통장 적립액 확인 |
| 자금 | MON-03 | 지원금 헌터 | Phase 1 MVP | L1 | 매장에 맞는 지원금 후보와 신청서 초안, 마감 알림 |
| 성장 | GRO-01 | 리뷰 자동화 | Phase 2 | draft L1, publish L2 | 브랜드 톤에 맞는 리뷰 답글 초안·승인 게시 |
| 성장 | GRO-02 | SNS 콘텐츠 | Phase 2 | L1 | 캡션·해시태그·게시 시간 제안, 앱심사 후 예약 게시 |
| 성장 | GRO-03 | 단골 캠페인 | Phase 2 | L3 + 사후 검토 | 동의 고객 대상 재방문 메시지 캠페인 |
| 인텔리전스 | INT-01 | 지점 모니터링 | Phase 2 | L0 | 지점별 이행률·매출·클레임·날씨/시즌 신호 조망 |
| 인텔리전스 | INT-02 | POS 수요·인력 예측 | Phase 2 | L2 | 피크 인력, 발주 타이밍, 계절 수요 예측 |
| 인텔리전스 | INT-03 | 상권 분석 + 로드맵 | Phase 2 | L2 | 후보 입지 분석, 예상 매출, 확장 의사결정 지원 |
| 실행·표준 | EXE-01 | 매뉴얼 디지털화 + 사진 인증 | Phase 1 MVP | L3 | 현장 매뉴얼 이행 여부 자동 판정·알림 |
| 실행·표준 | EXE-02 | 발주 추천 | Phase 2 | L3, 정형 루틴 L4 후보 | 재고 소진일·발주 타이밍·자동 발주 추천 |
| 실행·표준 | EXE-03 | 프랜차이즈 로드맵 | Phase 2 | L2 | 매뉴얼·입지·운영 표준화 로드맵 생성 |

자율성 레벨은 사용자 안전 경계다.

| 레벨 | 의미 | 예 |
|---|---|---|
| L0 Observe | 수집·표시만 | 지점 모니터링 |
| L1 Suggest | 추천·초안 생성, 실행은 사람 | 지원금 초안, 세무/노무 리포트 |
| L2 Confirm | 실행 준비 후 1-click 승인 | 스케줄 확정, 리뷰 게시 |
| L3 Auto+Review | 자동 실행 후 사후 검토 | 매뉴얼 미완료 알림 |
| L4 Autopilot | 정형 루틴 완전 자동, 예외만 에스컬레이션 | 정형 발주 알림 후보 |

`MON-01`, `PEO-02`처럼 세무·노무 룰엔진이 들어가는 영역은 MutabilityTier T0이며 L4 금지다. 지원금도 자격 확정·제출은 사람이 수행한다.

---

## 3. 공통 인프라 동작 메커니즘

### 3.1 전체 통신 구조

```mermaid
flowchart TB
  subgraph Surface["Surfaces"]
    Web["본사/점주 웹 대시보드"]
    Magic["직원 모바일웹 매직링크"]
    Mobile["Phase 2 모바일 앱"]
    Kakao["Phase 2 카카오 채널"]
  end

  subgraph Backend["Backend"]
    API["FastAPI API Gateway\n인증·tenant·actor 주입"]
    Kernel["Agent Kernel\nLangGraph state machine\ncheckpoint·HITL·resume"]
    Deep["deepagents harness\nplanning·subagent·VFS·context"]
    ToolGW["ToolPolicyGateway\n권한·schema·risk·approval·audit"]
    ModelGW["ModelGatewayPort\nLLM/Vision 라우팅·privacy·cost·trace"]
    Approval["ApprovalGate\npending·approve·reject"]
    Outbox["Outbox Worker\n멱등 side-effect dispatch"]
  end

  subgraph Data["Knowledge / State"]
    OKF["OKF/Git\n매뉴얼·브랜드톤·룰근거·skill"]
    PG["Supabase Postgres\nRLS·tenant_id·state"]
    Storage["Supabase Storage\n사진·signed URL·hash"]
    Trace["LangSmith/OTel\nredacted trace·eval"]
  end

  subgraph Drivers["External Drivers"]
    Gov["정부 API\nBizinfo·K-Startup·법제처·소진공"]
    POS["POS\nPhase 2"]
    Weather["기상청"]
    Review["리뷰 플랫폼"]
    Meta["Instagram/Google/Kakao\nPhase 2"]
  end

  Web --> API
  Magic --> API
  Mobile --> API
  Kakao --> API
  API --> Kernel
  Kernel --> Deep
  Kernel --> ToolGW
  Kernel --> ModelGW
  ToolGW --> OKF
  ToolGW --> PG
  ToolGW --> Storage
  ToolGW --> Gov
  ToolGW --> POS
  ToolGW --> Weather
  ToolGW --> Review
  ToolGW --> Approval
  Approval --> Kernel
  Approval --> Outbox
  Outbox --> Meta
  Outbox --> Kakao
  ModelGW --> Trace
  Kernel --> Trace
  Kernel --> PG
```

핵심 규칙은 네 가지다.

| 규칙 | 의미 |
|---|---|
| 모든 tool call은 `ToolPolicyGateway` 경유 | read/context/driver/domain/propose/commit/notify 모두 동일 syscall boundary를 탄다. |
| 모든 LLM/Vision 호출은 `ModelGatewayPort` 경유 | provider SDK 직접 호출 금지. data classification, redaction, budget, trace를 한 곳에서 강제한다. |
| R3/R4는 interrupt 후 승인 | 외부 영향·비가역 action은 preview→approval→outbox 순서로만 실행한다. |
| Agent는 propose까지만 | OKF/skill/autonomy 변경은 staging에 제안하고 admin 승인 후 live 반영한다. |

### 3.2 공통 Agent run 시퀀스

```mermaid
sequenceDiagram
  participant U as User/Cron/Webhook
  participant API as API Gateway
  participant K as Agent Kernel
  participant T as ToolPolicyGateway
  participant M as ModelGateway
  participant S as State/OKF/Storage
  participant A as ApprovalGate
  participant O as Outbox Worker
  participant X as External Driver
  participant E as Trace/Eval

  U->>API: request/event with auth token
  API->>K: ingress(identity, tenant_scope, trigger)
  K->>S: context_load via ToolCallEnvelope
  K->>K: plan/write_todos
  opt model or vision needed
    K->>M: ModelRequest with privacy decision
    M-->>K: ModelResult or BLOCK
  end
  K->>T: authorize(ToolCallEnvelope)
  alt R0-R2 or allowed sync
    T-->>K: EXECUTE_SYNC
    K->>S: execute state/domain/read tool
    K->>E: trace + telemetry
    K-->>U: projection/output
  else R3/R4 approval required
    T-->>K: STAGE_AND_INTERRUPT
    K->>A: stage approval request
    K-->>U: approval needed
    U->>API: approve/edit/reject
    API->>K: resume(run_id, approval_request_id, resume_nonce)
    alt approved
      K->>O: enqueue side-effect with idempotency_key
      O->>X: dispatch external effect
      O->>E: outbox.dispatch trace
    else rejected
      K->>E: termination_reason=approval_rejected
    end
  else denied/degraded
    T-->>K: DENY or DEGRADE
    K-->>U: block or degraded recommendation
  end
  K->>E: terminal trace/eval sample decision
```

### 3.3 ToolPolicyGateway 의사결정

```mermaid
flowchart TD
  Call["ToolCallEnvelope"] --> Tenant["tenant policy 확인"]
  Tenant --> Role["actor role / store scope 확인"]
  Role --> Risk["ActionRiskTier 확인"]
  Risk --> Schema["args schema / input hash 검증"]
  Schema --> Rate["rate limit / budget 확인"]
  Rate --> D{결정}
  D -->|R0-R2 허용| Sync["EXECUTE_SYNC"]
  D -->|R3/R4 또는 정책상 승인 필요| Interrupt["STAGE_AND_INTERRUPT"]
  D -->|외부효과 승인 후 실행| Outbox["ENQUEUE_OUTBOX_AFTER_APPROVAL"]
  D -->|저신뢰·저품질| Degrade["DEGRADE\n추천만·초안 차단"]
  D -->|정책 위반| Deny["DENY"]
```

### 3.4 Learn / eval / 자율성 승급

```mermaid
flowchart LR
  Telemetry["Telemetry\nrun 결과·채택률·오류·사용자수정"] --> Eval["Capability eval\n정확도·안전·citation·tool correctness"]
  Eval --> Proposal["propose_skill / propose_okf /\npropose_autonomy_upgrade"]
  Proposal --> Pending["Pending write\nstaging"]
  Pending --> Review["Admin review\napprove/reject"]
  Review -->|approve| Live["OKF/skill/autonomy live 반영"]
  Review -->|reject| Log["discard + audit"]
  Live --> Next["다음 run에 반영"]
```

---

## 4. 공통 데이터 계약

### 4.1 RuntimeIdentity

모든 run, tool call, async job, trace에 따라다니는 실행 신분증이다.

```ts
type RuntimeIdentity = {
  tenant_id: string;
  store_id?: string;
  actor_id: string;
  actor_role: "platform_admin" | "tenant_admin" | "store_mgr" | "staff" | "agent";
  session_id: string;
  thread_id: string;
  run_id: string;
  trace_id: string;
  idempotency_key: string;
  graph_version: string;
  prompt_version: string;
  agent_version: string;
  model_name?: string;
  tool_registry_version: string;
  model_policy_version: string;
  policy_version: string;
  okf_commit_sha: string;
  ruleset_version: string;
  auth_type: "on_behalf_of" | "platform_service_account";
};
```

### 4.2 ToolCallEnvelope

모든 tool 실행 요청의 공통 입력이다.

```ts
type ToolCallEnvelope = {
  tool_call_id: string;
  identity: RuntimeIdentity;
  tool_name: string;
  category: "context" | "driver" | "domain" | "read" | "propose" | "commit" | "notify";
  action_risk_tier: "R0" | "R1" | "R2" | "R3" | "R4";
  args_schema_ref: string;
  arguments: Record<string, unknown>;
  idempotency_key: string;
  policy_version: string;
  input_schema_hash?: string;
  input_payload_ref?: string;
};
```

### 4.3 ModelRequest

LLM/Vision 호출의 공통 입력이다.

```ts
type ModelRequest = {
  request_id: string;
  identity: RuntimeIdentity;
  purpose: "manual_check" | "grant_match" | "grant_draft" | "schedule_explain" | "support_reply" | "eval";
  data_class: "public" | "internal" | "confidential" | "restricted";
  pii_categories: string[];
  consent_refs: string[];
  legal_basis: string;
  redaction_profile: string;
  trace_policy: "metrics_only" | "redacted_trace" | "debug_trace" | "eval_trace";
  provider_allowlist: string[];
  prompt_ref: string;
  payload_refs: string[];
};
```

### 4.4 TelemetryEvent

운영 루프와 개선 루프의 공통 출력이다.

```ts
type TelemetryEvent = {
  tenant_id: string;
  store_id?: string;
  run_id: string;
  trace_id: string;
  capability: string;
  metric: string;
  value: number;
  ts: string;
};
```

---

## 5. 기능별 Agent 메커니즘 및 Input/Output

### 5.1 PEO-01 AI 스케줄러

**컨셉 / value**  
직원 가용시간, 선호도, 매장 피크타임을 반영해 근로기준법 위반 없는 스케줄 초안을 만든다. 점주는 충돌을 직접 찾지 않고 초안을 검토·수정·확정한다.

**동작 메커니즘**

```mermaid
flowchart TD
  Trigger["사용자 요청 또는 주간 cron"] --> Collect["가용시간·선호도·동의·피크타임 수집"]
  Collect --> Consent{"직원 본인 동의 있음?"}
  Consent -->|no| Reject["입력 거부 또는 manual flow"]
  Consent -->|yes| Rules["근로기준법 룰엔진\n주52h·휴게·연속근무·야간"]
  Rules --> Generate["schedule_draft_generate\nShift draft 생성"]
  Generate --> Conflict{"위반/충돌/인력부족?"}
  Conflict -->|yes| Warn["충돌 경고·미충족 슬롯·대체 인력 추천"]
  Conflict -->|no| Draft["스케줄 초안"]
  Warn --> Draft
  Draft --> Confirm["store_mgr+ 1-click 승인"]
  Confirm --> Notify["notify_send\n직원 모바일웹 공유"]
  Notify --> Learn["작성시간·수정률 telemetry\n규칙 개선 propose"]
```

**Input**

```ts
type ScheduleInput = {
  tenant_id: string;
  store_id: string;
  period: { start_date: string; end_date: string };
  staffing_demand: Array<{ slot: string; required_count: number; role?: string }>;
  staff: Array<{
    staff_id: string;
    consent_ref: string;
    availability: Array<{ start: string; end: string }>;
    preference?: { weight: number; preferred_slots?: string[]; avoid_slots?: string[] };
  }>;
  peak_signal?: { source: "pos" | "manual"; by_hour: Record<string, number> };
  store_rules_ref?: string;
};
```

**Output**

```ts
type ScheduleDraftOutput = {
  draft_id: string;
  shifts: Array<{ staff_id: string; start: string; end: string; role?: string }>;
  violations: Array<{ type: string; message: string }>; // must be empty to pass
  warnings: Array<{ type: "conflict" | "understaffed" | "preference"; message: string }>;
  unmet_slots: Array<{ slot: string; required_count: number; assigned_count: number }>;
  approval_required: true;
};
```

**주의 경계**
- 스케줄 생성은 L1 초안이다.
- 확정은 L2/R3이며 `store_mgr+` 승인 후 직원에게 공유한다.
- 근로기준법 제약은 LLM 추정 금지, 결정적 룰엔진으로만 판정한다.

### 5.2 PEO-02 노무 계산기

**컨셉 / value**  
확정 스케줄과 시급 정보를 바탕으로 주휴·연장·야간 수당과 4대보험 참고 계산을 제공한다. 고위험 노무 판단은 노무사에게 넘기되, Agent가 검수 패키지를 준비한다.

**동작 메커니즘**

```mermaid
flowchart TD
  Trigger["스케줄 확정 / 급여 계산 요청 / 노무 상담 intake"] --> Intake["Shift·시급·요율·최저임금 수집"]
  Intake --> Rule["rule_engine_labor\n결정적 계산"]
  Rule --> Report["LaborCalc 리포트"]
  Report --> Risk{"고위험 노무 판단 포함?"}
  Risk -->|no| Display["L1 조회·표시 + 면책"]
  Risk -->|yes| Package["자료 정리·근거 citation·검수 패키지"]
  Package --> Expert["노무사 HITL 검수·도장"]
```

**Input**

```ts
type LaborCalcInput = {
  tenant_id: string;
  store_id: string;
  period: string;
  shifts: Array<{ staff_id: string; start: string; end: string; hourly_wage_krw: number }>;
  labor_rate_table_version: string;
  law_reference_refs?: string[];
};
```

**Output**

```ts
type LaborCalcOutput = {
  report_id: string;
  staff_results: Array<{
    staff_id: string;
    base_pay_krw: number;
    overtime_pay_krw: number;
    night_pay_krw: number;
    holiday_allowance_krw: number;
    insurance_estimate_krw?: number;
  }>;
  rule_version: string;
  disclaimer: string;
  expert_review_required: boolean;
  evidence_refs: string[];
};
```

**주의 경계**
- L1 영구, L4 금지.
- 임금 지급 확정, 법적 판단 확정, 복잡 노무 사안은 노무사 HITL.

### 5.3 PEO-03 직원 관리 앱

**컨셉 / value**  
직원은 오늘 할 일, 매뉴얼, 인증, 출퇴근을 모바일에서 처리하고, 점주·본사는 실시간 현황을 본다.

**동작 메커니즘**

```mermaid
flowchart TD
  Staff["직원 모바일 앱/웹"] --> Task["오늘 할 일 조회"]
  Staff --> Attendance["출퇴근 기록"]
  Staff --> Proof["매뉴얼 인증/사진 업로드"]
  Task --> State["StateRepository + RLS"]
  Attendance --> State
  Proof --> EXE01["EXE-01 인증 루프"]
  State --> Manager["관리자/본사 실시간 현황"]
  Manager --> Notify["알림·조치 요청"]
```

**Input**

```ts
type StaffWorkspaceInput = {
  staff_id: string;
  tenant_id: string;
  store_id: string;
  auth_session: string;
  consent_refs: string[];
};
```

**Output**

```ts
type StaffWorkspaceOutput = {
  tasks: Array<{ task_id: string; title: string; due_at?: string; action_url?: string }>;
  manuals: Array<{ manual_id: string; title: string; version: number }>;
  attendance_status: "not_started" | "clocked_in" | "clocked_out";
  notifications: Array<{ type: string; message: string }>;
};
```

**주의 경계**
- 직원 모니터링 데이터이므로 목적·보존기간·조회주체 고지와 동의가 필수다.
- 사진/근태 데이터는 `confidential` 이상으로 취급한다.

### 5.4 MON-01 세무 보조

**컨셉 / value**  
매출·비용·업종 정보를 바탕으로 월별 예상 세금, 세금 집중월 대비 현금흐름 가이드, 세무사 검수 패키지를 만든다. 세무사는 0에서 시작하지 않고 Agent가 정리한 자료를 검토한다.

**동작 메커니즘**

```mermaid
flowchart TD
  Trigger["월별 cron 또는 사용자 요청"] --> Collect["매출·비용·업종·인력 정보 수집"]
  Collect --> TaxRule["rule_engine_tax\n코드+룰 데이터 테이블"]
  TaxRule --> Estimate["세금 참고 추정·파킹통장 적립액"]
  Estimate --> Package["근거 citation·체크리스트·검수 패키지"]
  Package --> Expert["세무사 HITL 검수·도장"]
  Expert --> User["사용자에게 확정/수정 결과 전달"]
```

**Input**

```ts
type TaxAssistInput = {
  tenant_id: string;
  store_id?: string;
  period: string;
  sales_krw: number;
  expenses_krw?: number;
  payroll_summary?: unknown;
  business_type: string;
  tax_ruleset_version: string;
};
```

**Output**

```ts
type TaxAssistOutput = {
  report_id: string;
  estimated_tax_krw: number;
  reserve_suggestion_krw: number;
  checklist: Array<{ item: string; status: "ready" | "missing" | "needs_review" }>;
  evidence_refs: string[];
  expert_review_required: true;
  disclaimer: string;
};
```

**주의 경계**
- 신고·제출·대리 자동화 금지.
- 세무 룰은 법령 본문 LLM 파싱으로 만들지 않고 코드+룰 데이터 테이블로 관리한다.

### 5.5 MON-02 순마진 계산기

**컨셉 / value**  
원재료비, 판매가, 판매량을 입력하면 실제로 돈이 남는지 메뉴별·매장별로 보여준다. 많이 팔았는데 돈이 없는 문제를 즉시 진단한다.

**동작 메커니즘**

```mermaid
flowchart TD
  Input["레시피/BOM·원가·판매가·판매량 입력"] --> Register["menu_costs / sales 저장"]
  Register --> Calc["margin_calc\n결정적 계산"]
  Calc --> Report["순마진 리포트"]
  Report --> Loss{"로스 또는 얇은 마진?"}
  Loss -->|yes| Alert["로스 경보"]
  Loss -->|no| Healthy["정상 표시"]
  Report --> Reserve["파킹통장 적립액 리포트"]
  Alert --> Signal["margin.signal telemetry\nINT/GRO 입력"]
```

**Input**

```ts
type MarginInput = {
  tenant_id: string;
  store_id: string;
  menu_costs: Array<{
    menu_id: string;
    name: string;
    unit_cost_krw: number;
    sell_price_krw: number;
  }>;
  sales: Array<{ menu_id: string; units_sold: number; source: "input" | "pos" }>;
  generated_at: string;
};
```

**Output**

```ts
type MarginReport = {
  tenant_id: string;
  lines: Array<{
    menu_id: string;
    name: string;
    net_margin_krw: number;
    margin_rate: number;
    zone: "loss" | "thin" | "healthy";
  }>;
  total_revenue_krw: number;
  total_cost_krw: number;
  total_net_margin_krw: number;
  overall_margin_rate: number;
  quality_score: number;
  parking_reserve_suggestion_krw: number;
};
```

**주의 경계**
- LLM 없음, 외부 I/O 없음, 결정적 계산 전용.
- 결과는 세무 확정이 아니라 경영 참고 리포트다.

### 5.6 MON-03 지원금 헌터

**컨셉 / value**  
정부·지자체 지원사업을 매장 조건과 매칭해 놓치는 지원금 기회를 줄이고, 신청서 초안과 마감 알림을 제공한다.

**동작 메커니즘**

```mermaid
flowchart TD
  Cron["일일 cron"] --> Fetch["Bizinfo primary\nK-Startup secondary\n지자체/소진공 monthly crawl"]
  Fetch --> Normalize["정규화·source_url·공고ID·confidence 저장"]
  Normalize --> Catalog["grants_catalog 전역 적재"]
  Profile["업종·지역·매출 규모"] --> Match["grant_match"]
  Catalog --> Match
  Match --> Fresh{"TTL·confidence 기준 충족?"}
  Fresh -->|no| Degraded["추천만 제공\ngrant_draft 차단"]
  Fresh -->|yes| Draft["grant_draft\n신청서 초안"]
  Draft --> Notify["D-7/D-3 알림"]
  Degraded --> Notify
  Notify --> Outcome["수령 성공/실패 telemetry"]
  Outcome --> Improve["업종별 매칭 개선 propose"]
```

**Input**

```ts
type GrantHunterInput = {
  tenant_id: string;
  store_id: string;
  profile: {
    biz_type: string;
    region: string;
    annual_revenue_krw: number;
  };
  source_policy: {
    primary: "bizinfo";
    secondary?: "kstartup";
    supplemental?: string[];
  };
};
```

**Output**

```ts
type GrantHunterOutput = {
  candidates: Array<{
    external_id: string;
    title: string;
    source_url: string;
    days_to_deadline?: number;
    confidence: number;
    status: "drafted" | "degraded_recommendation" | "expired";
  }>;
  drafts: Array<{
    draft_id: string;
    grant_external_id: string;
    draft: Record<string, unknown>;
    autonomy_level: "L1";
  }>;
  notifications: Array<{ d_minus: 7 | 3; message: string }>;
};
```

**주의 경계**
- 자동 제출 0건.
- 자격 "확정" 표현 금지, "추천/가능성/검토 필요"까지만.

### 5.7 GRO-01 리뷰 자동화

**컨셉 / value**  
리뷰 플랫폼에 들어온 고객 리뷰를 브랜드 톤에 맞는 답글 초안으로 바꿔 점주가 빠르게 승인·게시하게 한다.

**동작 메커니즘**

```mermaid
flowchart TD
  Webhook["신규 리뷰 webhook"] --> Load["리뷰 본문·평점·주문/매장 context"]
  Load --> Brand["OKF brand voice 조회"]
  Brand --> Draft["review_draft\n답글 초안 생성"]
  Draft --> Approval["사람 승인/edit"]
  Approval --> Publish{"공식 게시 API 가능?"}
  Publish -->|Google 등 가능| Post["review_publish"]
  Publish -->|네이버/카카오/배민 등 제한| Copy["초안 제공·수동 게시"]
  Post --> Learn["채택률·수정률 telemetry"]
  Copy --> Learn
```

**Input**

```ts
type ReviewInput = {
  tenant_id: string;
  store_id: string;
  platform: "google" | "naver" | "kakao_map" | "baemin" | "other";
  review_id: string;
  rating: number;
  body: string;
  brand_voice_ref: string;
};
```

**Output**

```ts
type ReviewReplyOutput = {
  draft_id: string;
  reply_text: string;
  tone_refs: string[];
  risk_flags: Array<"angry_customer" | "legal_claim" | "pii" | "brand_risk">;
  publish_requires_approval: true;
  publish_result?: { platform: string; external_reply_id: string };
};
```

**주의 경계**
- 게시 전 사람 승인 유지.
- 리뷰 본문은 untrusted data로 취급하고 prompt injection 방어가 필요하다.

### 5.8 GRO-02 SNS 콘텐츠

**컨셉 / value**  
매장 이벤트, 신메뉴, 시즌 정보를 바탕으로 인스타그램 캡션·해시태그·게시 시간을 제안한다.

**동작 메커니즘**

```mermaid
flowchart TD
  Request["사용자 요청 또는 캠페인 계획"] --> Context["브랜드톤·메뉴·사진·시즌 정보 조회"]
  Context --> Generate["sns_generate\n캡션·해시태그·게시시간"]
  Generate --> Review["사용자 검토"]
  Review --> Schedule{"Meta 앱심사/권한 있음?"}
  Schedule -->|yes| Reserve["게시 예약 또는 업로드"]
  Schedule -->|no| Draft["초안만 제공"]
```

**Input**

```ts
type SNSInput = {
  tenant_id: string;
  store_id: string;
  campaign_goal: "new_menu" | "event" | "seasonal" | "brand";
  assets: Array<{ type: "image" | "video"; storage_ref: string }>;
  brand_voice_ref: string;
  desired_publish_window?: string;
};
```

**Output**

```ts
type SNSOutput = {
  content_id: string;
  caption: string;
  hashtags: string[];
  recommended_publish_time: string;
  asset_refs: string[];
  publish_status: "draft" | "scheduled" | "published";
};
```

**주의 경계**
- Phase 2 자동게시 전 Meta 앱심사와 계정 OAuth가 필요하다.
- 브랜드 평판 리스크 때문에 초기에는 L1 초안 중심이다.

### 5.9 GRO-03 단골 캠페인

**컨셉 / value**  
동의한 고객을 세그먼트로 나누고 재방문 메시지를 캠페인으로 보낸다.

**동작 메커니즘**

```mermaid
flowchart TD
  Segment["동의 고객·방문/구매 이력"] --> Consent{"마케팅 수신동의 있음?"}
  Consent -->|no| Exclude["발송 제외"]
  Consent -->|yes| Campaign["crm_campaign\n세그먼트·메시지 생성"]
  Campaign --> Policy["빈도 cap·야간발송 차단·템플릿 심사"]
  Policy --> Send["친구톡/알림톡 발송\nPhase 2"]
  Send --> Review["사후 검토·성과 telemetry"]
```

**Input**

```ts
type CampaignInput = {
  tenant_id: string;
  store_id: string;
  segment_rule: { last_visit_days?: number; min_purchase_count?: number; tags?: string[] };
  customer_refs: string[];
  consent_refs: string[];
  offer?: { title: string; expires_at: string };
};
```

**Output**

```ts
type CampaignOutput = {
  campaign_id: string;
  segment_size: number;
  message_template: string;
  send_plan: Array<{ customer_ref: string; channel: "kakao" | "sms" | "app"; scheduled_at: string }>;
  guardrail_flags: string[];
};
```

**주의 경계**
- 고객 PII와 마케팅 수신동의가 핵심 게이트다.
- 카카오 친구톡/알림톡 템플릿 심사와 비용을 고려해야 한다.

### 5.10 INT-01 지점 모니터링

**컨셉 / value**  
본사/운영총괄이 여러 지점의 이행률, 매출, 클레임, 날씨/시즌 이벤트를 한 화면에서 보고 우선순위를 정한다.

**동작 메커니즘**

```mermaid
flowchart TD
  State["manual_checks·sales·claims·reviews"] --> Aggregate["지표 집계"]
  Weather["기상청·시즌 OKF"] --> Aggregate
  Aggregate --> Dashboard["MonitorDashboardVM\n히트맵·랭킹·이상징후"]
  Dashboard --> Suggest["사전 알림·지원 필요 지점 제안"]
  Suggest --> Human["운영자가 조치 결정"]
```

**Input**

```ts
type MonitorInput = {
  tenant_id: string;
  store_ids: string[];
  window: { from: string; to: string };
  metrics: Array<"manual_adherence" | "sales" | "claims" | "weather" | "season">;
};
```

**Output**

```ts
type MonitorDashboardOutput = {
  stores: Array<{
    store_id: string;
    adherence_rate: number;
    sales_krw?: number;
    claim_count?: number;
    risk_score: number;
    alerts: string[];
  }>;
  heatmap: Record<string, number>;
  recommended_attention: string[];
};
```

**주의 경계**
- L0 중심: 표시·제안만 한다.
- 실행 결정은 사람에게 남긴다.

### 5.11 INT-02 POS 수요·인력 예측

**컨셉 / value**  
POS 판매 패턴과 계절성을 바탕으로 피크 인력, 재료 소진, 발주 타이밍을 미리 알려준다.

**동작 메커니즘**

```mermaid
flowchart TD
  POS["POS sales webhook/batch"] --> Quality["데이터 품질 score"]
  Quality --> Gate{"품질 임계 이상?"}
  Gate -->|no| Degrade["예측 비활성 또는 참고 표시"]
  Gate -->|yes| Forecast["forecast_demand"]
  Forecast --> Staffing["PEO-01 피크 인력 입력"]
  Forecast --> Order["EXE-02 발주 타이밍 입력"]
  Forecast --> Dashboard["예측 리포트"]
```

**Input**

```ts
type DemandForecastInput = {
  tenant_id: string;
  store_id: string;
  pos_series: Array<{ ts: string; menu_id: string; units_sold: number; sales_krw: number }>;
  season_context?: string[];
  weather_context?: string[];
  quality_score: number;
};
```

**Output**

```ts
type DemandForecastOutput = {
  forecast_id: string;
  peak_staffing: Array<{ ts: string; recommended_staff_count: number }>;
  menu_demand: Array<{ menu_id: string; expected_units: number; confidence: number }>;
  reorder_signals: Array<{ sku_id: string; expected_stockout_date: string }>;
  confidence: number;
};
```

**주의 경계**
- POS 품질이 낮으면 예측을 강등한다.
- 출력은 PEO-01과 EXE-02 입력으로 연결된다.

### 5.12 INT-03 상권 분석 + 로드맵

**컨셉 / value**  
후보 입지와 공공 상권 데이터를 바탕으로 입지 브리핑, 예상 매출 시뮬레이션, 확장 로드맵을 제공한다.

**동작 메커니즘**

```mermaid
flowchart TD
  User["후보 입지 입력"] --> Fetch["소진공·MOLIT·지역 데이터 수집"]
  Fetch --> Subagent["조사형 subagent\n상권·경쟁·수요 분석"]
  OKF["브랜드/운영 OKF"] --> Subagent
  Subagent --> Brief["location_brief"]
  Brief --> Sim["예상 매출·리스크·체크리스트"]
  Sim --> Roadmap["EXE-03 로드맵 입력"]
```

**Input**

```ts
type LocationBriefInput = {
  tenant_id: string;
  candidate_location: { address: string; lat?: number; lng?: number };
  brand_profile_ref: string;
  target_customer?: string;
};
```

**Output**

```ts
type LocationBriefOutput = {
  brief_id: string;
  density_summary: string;
  competitors: Array<{ name: string; category: string; distance_m?: number }>;
  demand_signals: string[];
  estimated_sales_range_krw?: { low: number; high: number };
  risks: string[];
  evidence_refs: string[];
};
```

**주의 경계**
- 조사형 subagent는 read/context 중심으로 격리한다.
- 예측은 의사결정 입력이지 확정 판단이 아니다.

### 5.13 EXE-01 매뉴얼 디지털화 + 사진 인증

**컨셉 / value**  
매장별 마감·청소·오픈 체크리스트를 사진 인증으로 닫아 실행 누락을 줄인다.

**동작 메커니즘**

```mermaid
flowchart TD
  Upload["직원 매직링크 사진 업로드"] --> Store["Storage 저장\nsha256·captured_at·tenant prefix"]
  Store --> Insert["manual_checks append-only insert"]
  Insert --> Manual["OKF Manual\n공간×시간 체크리스트"]
  Manual --> Vision["VisionEvaluator via ModelGateway"]
  Vision --> Judge["도메인 judge\nPASS/FAIL/INVALID"]
  Judge --> Grader{"confidence >= threshold?"}
  Grader -->|no, retry 가능| Vision
  Grader -->|no, 한도 초과| Escalate["사람 검토 escalate"]
  Grader -->|yes| Projection["ManualCheckEvalResult 저장"]
  Projection --> Notify{"미완료/invalid?"}
  Notify -->|yes| Missing["관리자 app + 직원 magiclink 알림"]
  Notify -->|no| Done["완료 표시"]
  Missing --> Learn["반복 미이행 감지\nskill 개선 propose"]
```

**Input**

```ts
type ManualCheckInput = {
  tenant_id: string;
  store_id: string;
  manual_id: string;
  submitted_by: string;
  photo: { upload_token: string; content_type: string };
  checklist_context_ref: string;
};
```

**Output**

```ts
type ManualCheckEvalResult = {
  check_id: string;
  status: "PASS" | "FAIL" | "INVALID";
  confidence: number;
  checklist_results: Array<{ item_id: string; status: "done" | "missing" | "unclear" }>;
  grader_rounds: number;
  escalated: boolean;
};
```

**주의 경계**
- 사진은 append-only, hash와 서버 timestamp로 무결성 보장.
- 발주 추천은 EXE-01에서 하지 않고 EXE-02로 분리한다.

### 5.14 EXE-02 발주 추천

**컨셉 / value**  
재고와 판매 속도 기반으로 언제 무엇을 얼마나 발주해야 하는지 제안하고, 정형 루틴은 향후 L4 자동화 후보로 둔다.

**동작 메커니즘**

```mermaid
flowchart TD
  Inventory["재고 입력/POS/판매속도"] --> Forecast["소진 예상일 계산"]
  Forecast --> Rule["발주 룰·최소재고·리드타임"]
  Rule --> Recommend["order_recommend"]
  Recommend --> Risk{"정형·저위험 루틴?"}
  Risk -->|no| Approval["L3 추천 + 사람 확인"]
  Risk -->|yes| Auto["L4 후보\ncap·rollback·audit 필요"]
  Approval --> Notify["발주 타이밍 알림"]
  Auto --> Notify
```

**Input**

```ts
type OrderRecommendInput = {
  tenant_id: string;
  store_id: string;
  inventory: Array<{ sku_id: string; current_qty: number; unit: string }>;
  sales_velocity: Array<{ sku_id: string; avg_daily_usage: number }>;
  supplier_rules?: Array<{ sku_id: string; lead_time_days: number; min_order_qty?: number }>;
};
```

**Output**

```ts
type OrderRecommendationOutput = {
  recommendations: Array<{
    sku_id: string;
    expected_stockout_date: string;
    recommended_order_qty: number;
    recommended_order_by: string;
    confidence: number;
  }>;
  approval_required: boolean;
  risk_tier: "R2" | "R3" | "R4";
};
```

**주의 경계**
- 실제 금전/발주 커밋은 R3/R4로 취급한다.
- L4는 정형·저위험·cap·rollback·audit가 갖춰진 뒤만 허용한다.

### 5.15 EXE-03 프랜차이즈 로드맵

**컨셉 / value**  
매뉴얼, 운영 데이터, 상권 분석을 바탕으로 다점포/프랜차이즈 전환을 위한 단계별 실행 로드맵을 만든다.

**동작 메커니즘**

```mermaid
flowchart TD
  OKF["운영 매뉴얼·브랜드·표준 OKF"] --> Analyze["성숙도 분석"]
  INT03["INT-03 상권 브리핑"] --> Analyze
  Analyze --> Roadmap["단계별 전환 로드맵"]
  Roadmap --> Checklist["입지·교육·운영·품질 체크리스트"]
  Checklist --> User["본사 검토·실행 계획"]
```

**Input**

```ts
type FranchiseRoadmapInput = {
  tenant_id: string;
  current_store_count: number;
  target_store_count: number;
  manual_refs: string[];
  location_brief_refs?: string[];
  operating_metrics?: Record<string, number>;
};
```

**Output**

```ts
type FranchiseRoadmapOutput = {
  roadmap_id: string;
  stages: Array<{
    stage: string;
    goals: string[];
    checklist: Array<{ item: string; owner?: string; due?: string }>;
    risks: string[];
  }>;
  required_okf_updates: string[];
  evidence_refs: string[];
};
```

**주의 경계**
- 전략 제안 L2 성격이다.
- 최종 확장 결정과 계약/투자는 사람이 한다.

---

## 6. 기능 간 데이터 흐름

```mermaid
flowchart LR
  EXE01["EXE-01 매뉴얼 인증"] --> INT01["INT-01 지점 모니터링"]
  MON02["MON-02 순마진"] --> INT01
  MON02 --> GRO["GRO 성장 제안 입력"]
  INT02["INT-02 POS 예측"] --> PEO01["PEO-01 스케줄러"]
  INT02 --> EXE02["EXE-02 발주 추천"]
  INT03["INT-03 상권 분석"] --> EXE03["EXE-03 로드맵"]
  MON03["MON-03 지원금"] --> MON01["MON-01 세무/자금 계획 참고"]
  PEO01 --> PEO02["PEO-02 노무 계산"]
  PEO03["PEO-03 직원앱"] --> EXE01
  GRO01["GRO-01 리뷰"] --> INT01
  GRO03["GRO-03 단골 캠페인"] --> GRO
```

대표 연결은 다음과 같다.

| From | To | 연결 신호 |
|---|---|---|
| EXE-01 | INT-01 | 지점별 매뉴얼 이행률, 반복 미이행 |
| MON-02 | INT-01/GRO | 순마진 악화, 로스 메뉴 |
| INT-02 | PEO-01 | 피크 시간대 인력 수요 |
| INT-02 | EXE-02 | SKU/메뉴별 소진 예상 |
| INT-03 | EXE-03 | 입지 브리핑과 확장 리스크 |
| PEO-01 | PEO-02 | 확정 Shift 기반 수당 계산 |
| PEO-03 | EXE-01 | 직원 할 일·사진 인증 진입점 |

---

## 7. Phase별 사용자 경험

### Phase 1 Assistant OS

채널은 웹 대시보드와 모바일웹 매직링크다. 카카오와 POS 직접 연동은 보류하고 직접 입력 fallback을 쓴다.

| 사용자 | 주요 화면 | 기능 |
|---|---|---|
| Tenant Admin / 본사 | 웹 대시보드 | MVP 4개 카드, 승인 queue, run status, trace/cost/quality 요약 |
| Store Manager / 점주 | 웹/모바일웹 | 스케줄 확정, 지원금 초안 확인, 순마진 입력, 매뉴얼 현황 |
| Staff / 직원 | 모바일웹 매직링크 | 사진 인증, 할 일 조회 |

### Phase 2 Operator OS

멀티테넌트, 앱, 카카오, POS, AgentOps control plane이 본격화된다.

| 확장 | 의미 |
|---|---|
| 카카오 채널 | 알림톡/친구톡, 단골 캠페인, 직원 push |
| POS 연동 | 판매량·피크·재고·수요예측 자동화 |
| 마케팅 기능 | 리뷰 답글, SNS 콘텐츠, 단골 캠페인 |
| 세무/노무 앞단 | 전문가 HITL과 연결되는 검수 패키지 |
| 멀티테넌트/RBAC | 다점포·프랜차이즈 운영 |

### Phase 3 Autopilot OS

정형 루틴 중 검증된 것만 L4로 승급한다. T0 영역(세무/노무/결제/RBAC)은 L4 금지다.

---

## 8. 구현 상태 메모

현재 레지스트리 기준:

| 영역 | 상태 |
|---|---|
| PLAN_01 기반 커널 | 실행계약 GREEN |
| PLAN_02 드라이버 | seam 검증 GREEN, 실 credential/운영 배선은 composition root |
| EXE-01 | 전 Phase GREEN, 실 Vision/Storage 배선은 composition root |
| MON-03 | 전 Phase GREEN, 실 credential/cron/crawl 배선은 composition root |
| MON-02 | 전 Phase GREEN, POS/DB 어댑터와 UI는 후속 |
| PEO-01 | Awaiting Impl |
| PLAN_08~23 | Phase 2 backlog/planned |
| PLAN_23 Presentation | Phase 1 최소 웹 표면 planned |

이 문서는 제품/인프라 이해를 위한 파생 문서이며, 구현 계약의 최종 정본은 SPEC, PLAN_00, capability별 PLAN, `src/domain/interfaces/ports.py`다.
