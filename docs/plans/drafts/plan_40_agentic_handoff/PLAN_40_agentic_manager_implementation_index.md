# PLAN_40 — Agentic 디지털 매니저 채택 원본 인덱스

| 항목 | 내용 |
|---|---|
| `doc_status` | **Applied source** |
| `adoption_state` | **Adopted 2026-07-14 — 결정은 PLAN_40 adoption record와 owning PLAN/41~43에 이관** |
| 작성일 | 2026-07-14 |
| 제품 입력 | [Agentic 기능 사용자경험 상세기획](../../../specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md) |
| 구현 기준선 | PLAN_39 M0.1~M6 production code path, 기존 Phase 1/2 capability vertical slice |
| 런타임 소유권 | Outer LangGraph = identity·durability·policy·HITL·outbox·effect; LangChain/Deep Agents = bounded reasoning·artifact proposal |
| 실행 포인터 | **변경 없음.** 현재 실행 순서는 `PLAN_00 §1.1`과 `PLAN_25`가 계속 소유 |

## 0. 이 계획군의 목적

이 계획은 10개 기능을 각각 독립된 챗봇으로 추가하는 계획이 아니다. 기존 Store OS의 capability,
LangGraph runtime, 승인-linked outbox, 제품 API와 정적 웹 surface를 하나의 디지털 매니저 경험으로
연결해 사용자가 다음 네 가지 부담을 내려놓게 하는 구현 계획이다.

1. 무슨 일이 생겼는지 계속 확인하는 부담
2. 다음에 무엇을 해야 하는지 기억하는 부담
3. 반복되는 저위험 판단을 매번 다시 내리는 부담
4. 여러 앱·직원·문서를 오가며 후속 조치를 끝까지 추적하는 부담

North Star는 다음과 같다.

> 매장 운영의 정상 흐름은 시스템이 감지·정리·추적하고, 점주는 중요한 예외와 책임 있는 결정만
> 이해 가능한 근거와 함께 처리한다.

`Agentic`은 자율 실행량이 아니다. 이 계획의 최상위 성공 기준은 **점주가 덜 확인하고, 덜 기억하고,
덜 판단해도 되는가**다. 외부 효과가 늘어도 확인량이 함께 늘면 실패다.

## 1. 문서 분할과 읽는 순서

| 문서 | 소유 범위 | 먼저 읽어야 하는 경우 |
|---|---|---|
| 본 문서 | 전체 범위, 현재 기준선, 기능 매핑, 종속 그래프, 채택 절차 | 모든 작업의 시작점 |
| [PLAN_40A](PLAN_40A_shared_runtime_architecture.md) | 공통 case/briefing runtime, LangGraph node, LangChain/Deep Agents 선택, HITL/outbox, memory | backend·agent runtime·policy 작업 |
| [PLAN_40B](PLAN_40B_product_surface_data_api.md) | 사용자 정보구조, FastAPI/BFF/read model, 데이터·이벤트·상태·접근성, web/mobile 통합 | API·DB·web·mobile 작업 |
| [PLAN_40C](PLAN_40C_daily_operations_people.md) | F01 브리핑, F02 오픈·마감, F03 근무표·결원, F04 출퇴근·급여 | 일상 운영·직원 기능 작업 |
| [PLAN_40D](PLAN_40D_money_admin_inventory.md) | F05 정산·마진, F06 지원사업, F07 재고·발주 | 재무 참고·행정·재고 작업 |
| [PLAN_40E](PLAN_40E_customer_incident_growth.md) | F08 고객 회복, F09 Incident, F10 한산 시간 캠페인 | 고객·위험 대응·성장 작업 |
| [PLAN_40F](PLAN_40F_delivery_eval_rollout.md) | TDD, eval, telemetry, migration, pilot, feature flag, rollout·rollback | 구현 순서·QA·출시 판단 |

문서 우선순위는 `AGENTS.md`의 정본 위계를 그대로 따른다. 충돌 시 제품 SPEC, `ports.py`,
`TESTING.md`, `e2e/SSOT.md`, `PLAN_00`, 해당 기존 capability PLAN이 본 계획보다 우선한다.
본 계획이 기존 계약을 바꾸어야 한다면 코드부터 바꾸지 않고 해당 정본과 contract test를 같은 PR에서
먼저 갱신한다.

### 1.1 용어 정규화

사용자 상세기획이 승인 계약을 `T0/T1/T2`로 표기했지만, Store OS 코드와 제품 SPEC은 이미
`MutabilityTier T0~T3`를 전혀 다른 의미로 예약한다. 따라서 이 구현계획군에서는 승인 계약을 다음처럼
**`ApprovalContract A0/A1/A2`**로만 표기한다. 채택 시 사용자 상세기획도 같은 용어로 동기화하며 API·DB에
`tier: T0|T1|T2` 같은 중의적 필드를 추가하지 않는다.

- `A0`: 외부 효과 없는 조회·계산·내부 초안·가역 내부 상태
- `A1`: 사람·고객·공급사·외부 채널에 영향을 주는 exact-preview 승인 행동
- `A2`: 금전·계약·법률·노무·개인정보·중대 안전 책임 행동

`MutabilityTier T0~T3`, `AutonomyLevel L0~L4`, `ActionRiskTier R0~R4`,
`ApprovalContract A0~A2`는 서로 독립된 축이다.

## 2. 채택 전 상태와 비목표

본 계획군은 다음을 의미하지 않는다.

- PLAN_40이 활성 WBS라는 뜻이 아니다.
- 현재 `PLAN_25` 실행 포인터를 건너뛴다는 뜻이 아니다.
- 로컬 vertical slice가 hosted production에서 작동한다는 뜻이 아니다.
- 10개 기능 모두가 실 connector를 보유했다는 뜻이 아니다.
- Deep Agents를 범용 transactional runtime으로 바꾼다는 뜻이 아니다.
- 반복 승인을 학습해 R3/R4를 무승인 실행한다는 뜻이 아니다.
- 발주·환불·결제·계약·노무·개인정보·중대 안전 판단을 Agent에게 넘긴다는 뜻이 아니다.

채택 시 이 Draft family는 disposition·결정 이력으로 승격하고, 기존 범위는 owning PLAN에 흡수한다.
`PLAN_00 §1.1`에는 실제로 독립 실행할 신규 workstream과 갱신된 owning PLAN 상태만 등록하며,
`PLAN_25`에는 승인된 work package만 종속 순서대로 넣는다. 채택 전에는 어떤 `awaiting_impl` RED도
이 문서만을 근거로 추가하지 않는다.

### 2.1 Draft 격리 규칙

이 파일군은 의도적으로 `docs/plans/drafts/plan_40_agentic_handoff/`에 둔다. 채택 전에는 다음을 하지
않는다.

- `PLAN_00 §1.1 Active Plan Registry`에 PLAN_40 행 추가
- `PLAN_25`의 현재 실행 포인터 변경
- 이 Draft만을 근거로 `@pytest.mark.awaiting_impl` 추가
- 기존 `ports.py`·approval·outbox·trace vocabulary 변경
- 기존 capability PLAN의 완료/출시 상태 수정

최종 채택 후에도 PLAN_40은 모든 기능을 영구 소유하지 않는다. 기존 capability에 흡수할 항목은 해당
PLAN/SPEC/test가 정본이 되고, 진짜 신규 workstream만 별도 Accepted PLAN으로 승격한다.

## 3. 현재 구현 기준선

### 3.1 재사용할 production code path

| 계층 | 현재 자산 | PLAN_40 사용 원칙 |
|---|---|---|
| Runtime identity | `RuntimeIdentity`, frozen `PolicySnapshot`, artifact manifest | 모든 case/run/approval/effect에 동일 identity·version 집합을 관통시킨다. |
| Orchestration | `CapabilityTickService`, durable capability LangGraph, PostgresSaver | 감지→판단→승인→resume→outbox의 유일 실행 경계로 재사용한다. |
| Model | `ModelGatewayPort`, NVIDIA text route, durable budget ledger | 모델 직접 호출을 금지하고 privacy·budget·trace를 우회하지 않는다. |
| Tool | server-owned `ToolSpec`, `ToolPolicyGateway`, real handler registry | 모델이 risk·schema·권한을 선택하지 못하게 한다. 모든 R0~R4 호출을 gateway에 통과시킨다. |
| Approval/effect | immutable preview, approval request, single-use resume, linked outbox | 승인 전 effect 0, exactly-once enqueue, at-least-once attempt, provider idempotency가 있는 경우 effectively-once를 지향한다. |
| Observability | runtime trajectory, LangSmith/OTel adapters, eval/canary | 제품 결과 지표와 trajectory 품질을 함께 측정한다. |
| Memory | tenant/user/agent namespace의 propose-only soft memory | 사용자 선호 추론은 제안만 하고 canonical policy를 자동 변경하지 않는다. |
| Long-running agent | MON-03 async Deep Agents lifecycle | 장기 dossier 조사에만 사용하고 transaction·승인·effect 권한은 outer runtime에 남긴다. |
| Secure extension | reviewed MCP, approved-outbox remote sandbox | connector discovery나 host 실행을 허용하지 않는다. |

### 3.2 현재 제품 표면

- FastAPI에는 approvals, dashboard overview, stores, tenant policy/quota/consent, automations,
  agent runs, MON-03 deep-agent jobs, attendance, staff tasks, payslip, POS webhook,
  store metrics/forecast/order recommendation/inquiry, review draft/customer segment/campaign preview가 있다.
- Next.js는 `web/app/[surface]/page.tsx`와 `web/lib/surfaces.ts`의 정적 surface renderer가 중심이며,
  approvals/dashboard/stores/consents/inquiries만 BFF를 통해 실제 API를 읽는다.
- `/v1/actions`는 store-scoped **비실행 proposal** 저장 경로다. runtime approval·outbox 실행 경로와
  동일하게 표현하거나 합치지 않는다.
- Expo 직원 앱은 attendance, staff task, consent의 local API vertical slice만 활성이다.
- 외부 Google/Naver/Kakao/배달 플랫폼 게시, 고객 메시지, supplier 주문, 환불·쿠폰, hosted POS는
  아직 production effect로 간주하지 않는다.

### 3.3 구현 현실성은 세 축으로 표현한다

현실성은 단일 enum이 아니다. 실제 DB에서 동작하면서도 외부 주문은 하지 않는 F07처럼 여러 상태가
동시에 참일 수 있기 때문이다. 모든 PR·API·화면·데모는 아래 세 축을 독립적으로 기록한다.

| 축 | 값 | 의미 |
|---|---|---|
| `delivery_evidence_level` | `CONTRACT_ONLY, LOCAL_INTEGRATED, HOSTED_VERIFIED, PILOT_VERIFIED, PRODUCTION_ACTIVE` | 어디까지 배포·운영 증거가 있는가 |
| `data_source_mode` | `LIVE, USER_INPUT, CSV, MANUAL_ATTESTATION, FIXTURE, MIXED` | 판단에 사용한 데이터가 어디서 왔는가; 복수 material source면 MIXED+source evidence |
| `effect_capability` | `READ_ONLY, PROPOSAL_ONLY, INTERNAL_WRITE, EXTERNAL_EFFECT, BLOCKED` | 이 경로가 실제로 만들 수 있는 효과는 무엇인가 |

예를 들어 현재 F07은 `LOCAL_INTEGRATED + USER_INPUT/CSV + PROPOSAL_ONLY`, hosted connector가 검증된
MON-03 내부 dossier 경로는 `HOSTED_VERIFIED + LIVE + INTERNAL_WRITE`로 표현할 수 있다. 외부 완료 문구는
`effect_capability=EXTERNAL_EFFECT`만으로 허용되지 않으며, 해당 operation의 provider receipt와 기능별
완료 predicate까지 있어야 한다. `FIXTURE`는 production API가 반환하지 않는다.

## 4. 10개 기능과 기존 Store OS 매핑

| ID | 사용자 기능 | 기존 주 소유 capability/PLAN | 현재 재사용 가능한 것 | 핵심 신규 범위 | MVP의 정직한 완료 표현 |
|---|---|---|---|---|---|
| F01 | 통합 예외 브리핑·위임 정책 | PLAN_23/27/33/39, dashboard·approval·automation | run/approval/outbox/automation/dashboard 집계 | cross-capability case와 briefing projection, 정책 diff, stop/takeover | “오늘 확인할 결정 N개, 진행 중 N개” |
| F02 | 오픈·마감 운영관제 | EXE-01 PLAN_03 + PLAN_37 | manual check, photo, vision judgment, rendered result, staff task | 템플릿 version, item 단위 증빙, opening/closing session, 누락 escalation | “마감 증빙 정리 완료 / N건 확인 필요” |
| F03 | 근무표·결원 코디네이터 | PEO-01 PLAN_05 | staff/shift, 제약 계산, draft 생성, confirm seam | availability, schedule version/diff, 응답·결원 case, 후보 순차 요청 | “근무표 초안 준비 / 공유 전 승인 필요” |
| F04 | 출퇴근·급여 준비 클로저 | PEO-02 PLAN_35 + LAB-01 PLAN_36 | clock lifecycle, attendance classifier, payroll/reference calc, PG, notify seam | correction/dispute, month close read model, rate provenance, expert gate UX | “정산 참고자료 준비 / 급여 확정 아님” |
| F05 | 일일 정산·마진 가드 | MON-02 PLAN_05B + POS PLAN_10 | recipe/sales ingest, deterministic direct-cost margin, reserve/loss signal | settlement reconciliation, data confidence, cause case, live read model | “입력 범위 기준 상품 마진 / 정산·영업이익 아님” |
| F06 | 지원사업·행정 dossier | MON-03 PLAN_04 + PLAN_39 M5 | Bizinfo/data.go.kr, deterministic match, draft, deadline, async dossier | scheduler, owner preparation room, question bundle, submission tracking | “신청 초안·증빙 목록 준비 / 제출 안 됨” |
| F07 | 재고·발주 코디네이터 | EXE-02 PLAN_18 + POS PLAN_10 | deterministic recommendation, local PG/API, prototype | stock ingestion, BOM velocity, bundle policy, supplier receipt lifecycle | “발주안 채택·발주서 준비 / 외부 주문 안 됨” |
| F08 | 고객 문의·불만 회복 | GRO-01 PLAN_12 + inquiry seam | review ingest, brand reply draft, customer/consent contracts | generic customer case, SLA, fact request, manual publish attestation, reopening | “답변 초안·수동 게시 추적 / 자동 답변 안 됨” |
| F09 | 매장 Incident Commander | INT-01 PLAN_15 + runtime runbooks | internal metrics, runtime failure signals, audit/kill switch | bounded incident aggregate/state machine, runbook registry, timeline, takeover | “상황 정리·담당자·다음 점검 관리 / 안전 판단 대체 아님” |
| F10 | 한산 시간 매출·캠페인 운영자 | GRO-03 PLAN_14 + INT-02 PLAN_16 | customer consent/segment/frequency cap/campaign preview, forecast seam | lull detector, contribution guard, manual result/attribution, stop monitoring | “캠페인 preview / 외부 발송 안 됨” |

기능 ID는 사용자 경험 portfolio ID다. 기존 capability ID를 교체하지 않는다. 예를 들어 F06은
MON-03의 제품 조합이고, F04는 PEO-02와 LAB-01 결과를 하나의 사용자 업무로 묶는다.
복합 기능의 case는 `primary_capability_id` 하나와 `contributing_capability_refs[]`를 가진다. primary는
case 생성·완료 계약·대표 지표의 owner이고, contributing ref는 입력 사실과 독립 run/receipt를 가리킬
뿐 권한을 합치지 않는다. 각 run은 여전히 정확히 하나의 canonical capability로 실행된다.

### 4.1 요구사항 disposition

| 분류 | 기능 | 최종 소유 방식 |
|---|---|---|
| cross-cutting product slice | F01 | PLAN_23 presentation + PLAN_07/33 automation + PLAN_08 policy + PLAN_27/39 runtime에 흡수 |
| existing capability extension | F02 | EXE-01 PLAN_03/37에 template·session·보완 lifecycle 추가 |
| existing capability family | F03 | PEO-01 PLAN_05에 availability·vacancy case·응답/재검사 추가 |
| composite read model | F04 | PEO-02 PLAN_35와 LAB-01 PLAN_36 결과를 묶되 신규 계산 engine을 만들지 않음 |
| split | F05 | 상품 direct-cost margin은 MON-02; 카드·배달·계좌 **정산 대사**는 별도 신규 후보 |
| existing capability extension | F06 | MON-03 PLAN_04/39 M5에 preparation room·질문 묶음·접수 추적 추가 |
| existing capability extension | F07 | EXE-02 PLAN_18의 추천/발주안 범위; actual supplier effect는 connector 단계 |
| split | F08 | 리뷰 답변 초안은 GRO-01; 일반 문의·불만 lifecycle은 신규 Customer Case 후보 |
| genuinely new bounded capability | F09 | Store Incident aggregate/state machine/runbook worker 신규 후보 |
| existing capability composition | F10 | GRO-03가 INT-02/POS/MON-02 결과를 소비하도록 확장 |

따라서 이 계획은 10개의 새 Agent capability를 제안하지 않는다. 공통 product spine 외에 진짜 신규
도메인 후보는 `Settlement Reconciliation`, `Customer Case Lifecycle`, `Store Incident Lifecycle`
세 개뿐이다.

“신규 세 개” 제한은 **business domain capability**에만 적용한다. 공통 spine 변경은 숨은 네 번째
capability로 만들지 않고 다음 owning PLAN delta로 흡수한다.

| 공통 delta | 흡수할 owning PLAN | 독립 실행 권한 여부 |
|---|---|---|
| canonical capability catalog/parity | PLAN_28·39 | 없음; manifest/model routing 권위를 복제하지 않음 |
| proactive service run/frozen snapshot | PLAN_07·27·33·34 | 기존 outer runtime만 실행 |
| ManagerCase/briefing read model | PLAN_23 | business coordination만 canonical, 기술 lifecycle은 projection |
| delegation policy/compiler | PLAN_08·27 | compiled snapshot을 통해서만 runtime에 적용 |
| aggregate action/outbox cancel/receipt | PLAN_27 | approval-linked outbox 권위를 그대로 사용 |

### 4.2 채택 전 반드시 해소할 정본 충돌

최신 사용자 상세기획의 보수적 자동화 경계와 기존 상위 SPEC/PLAN에는 다음 충돌이 있다.

| 항목 | 상세기획 Draft | 현재 상위 계약의 잔존 표현 | 채택 결정 |
|---|---|---|---|
| F07 발주 | 실제 주문은 A2, 자동발주 금지 | 제품SPEC과 PLAN_18에 L4/auto-order 표현, `execute_auto_order` unit seam 존재 | 자동발주 제거 또는 `execute_approved_order`로 의미 재정의 |
| F10 캠페인 | 매 immutable preview 묶음 A1 승인, 자동발송 금지 | 제품SPEC/PLAN_14에 L3 자동+사후검토 표현 | 무승인 dispatch 제거, 1회 bounded approval로 고정 |
| F02 직원 메시지 | 내부 감지는 A0, 직원 공유·카카오는 A1 | EXE-01의 내부 경보와 직원 메시지가 일부 문구에서 혼재 | internal alert와 external staff notify action 분리 |
| F04 결근 상태 | 사실 미확인 상태는 중립적 “기록 누락/확인 필요” | PLAN_35·코드에 `ABSENT`와 “무단결근” 의미가 혼재 | enum 의미·migration·노무 UX·권리 테스트를 contract PR에서 결정 |
| F05 마진 명칭 | direct-cost 기준 상품 마진이며 영업이익·완전한 순마진 아님 | SPEC·PLAN_05B·코드의 `net_margin` 명칭 | 호환 필드/migration과 사용자 노출명·계산 정의를 contract PR에서 결정 |

관련 정본은 `docs/specs/내가게매니저_제품SPEC_v1.0.md`, `docs/plans/PLAN_14_cap_GRO-03.md`,
`docs/plans/PLAN_18_cap_EXE-02.md`다. 이 충돌은 상세기획 Draft를 구현해 암묵적으로 해결하지 않는다.
제품 결정을 내린 뒤 SPEC, owning PLAN, action registry, unit/security test를 **같은 contract PR**에서
동기화한다.

## 5. 런타임 선택 규칙

| 문제 유형 | 구현 수단 | 적용 기능 | 금지 사항 |
|---|---|---|---|
| 임계값·합계·제약·자격·동의·정산 | deterministic domain service/rule engine | F02~F05, F07, F09, F10 | LLM이 숫자·법적 결과·권리 판단을 확정 |
| 한 번의 불확실한 분류·설명·초안 | ModelGateway의 typed single decision | F01, F05, F08~F10 | 자유 텍스트를 실행 명령으로 사용 |
| 제한된 R0/R1 조회가 필요한 초안 | bounded LangChain `create_agent` inner loop | F05·F08·F10의 선택 경로 | 자체 checkpointer/HITL/write/notify/commit |
| 여러 출처를 장시간 조사하고 artifact 구성 | async Deep Agents lifecycle | F06 MON-03만 기본 활성 | transactional `/tick` 대체, 범용 subagent swarm |
| 실제 외부 효과 | outer LangGraph → approval → outbox worker | A1/R3 및 허용된 A2/R4 보조 경로 | 모델·inner agent·Deep Agent의 직접 effect |

공식 LangChain 생태계 사용 근거:

- [LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview): durable execution과
  human-in-the-loop를 가진 orchestration runtime으로 사용한다.
- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)와
  [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts): production checkpointer,
  `thread_id`, JSON-serializable interrupt, 동일 입력의 durable resume를 사용한다.
- [LangChain agents](https://docs.langchain.com/oss/python/langchain/agents),
  [middleware](https://docs.langchain.com/oss/python/langchain/middleware/overview),
  [structured output](https://docs.langchain.com/oss/python/langchain/structured-output): bounded inner
  reasoning과 typed response 검증에만 사용한다.
- [Deep Agents overview](https://docs.langchain.com/oss/python/deepagents/overview)와
  [subagents](https://docs.langchain.com/oss/python/deepagents/subagents): multi-step dossier에만 적용한다.

## 6. 승인 단계와 ActionRiskTier

사용자 기획에서 정규화한 `ApprovalContract A0/A1/A2`와 커널의 R0~R4는 다음처럼 함께 사용한다.

| 사용자 단계 | 커널 risk | 예시 | 구현 규칙 |
|---|---|---|---|
| A0 내부 처리 | R0~R2 | 조회, 계산, 분류, 내부 초안, case 생성, briefing projection | 정책·권한·schema·audit 후 자동 가능; 외부 효과 0 |
| A1 외부 영향 | R3 | 직원 메시지, 고객 답변 게시, 근무표 공유, 캠페인 1회 발송 | immutable preview 단위 승인, 변경 시 재승인, linked outbox |
| A2 책임 행동 | R4 | 주문, 환불, 결제, 계약, 외부 제출, 노무·개인정보·중대 안전 | standing approval 금지, 별도 사람 판단·강한 승인, 기능별 금지 가능 |

A0도 모든 tool이 `ToolPolicyGateway`를 통과한다. A1의 묶음 승인은 승인 대상·수신자·본문·시각·비용·
영향 범위를 고정해 클릭 수를 줄이는 것이며, 다음 사건으로 재사용하는 상시 위임은 아니다. A2는
반복 선택을 학습해도 자동 승급하지 않는다.

알림 채널은 위험을 뭉뚱그리지 않는다. 점주 본인의 manager inbox와 최소 정보 transactional push는
허용된 A0/R2 attention으로 둘 수 있지만, 직원·고객·공급사·Kakao/SMS/자동전화·제3자 연락은 A1/R3,
금전·권리·법적 책임을 만드는 연락은 A2/R4다. 기능별로 `승인 클릭/해결 case`를 anti-metric으로 측정해
단순 서비스 알림 때문에 handoff가 사라지는지 감시한다.

### 6.1 사용자가 보는 5단계 자율성과 커널 매핑

자율성은 기능 전체가 아니라 **action 종류별**로 지정한다. 같은 F03 안에서도 제약 계산은 자동이고
근무표 공유는 승인 후 실행이다.

| 사용자 자율성 | 허용 커널 범위 | 제품 경험 | 대표 예시 |
|---|---|---|---|
| 관찰 | R0~R1/A0 | 감지·근거·신선도만 보여줌 | POS stale, 공고 변경, 결원 signal |
| 제안 | R0~R2/A0 | 계산·초안·선택지, 외부 효과 0 | 근무표 초안, 발주안, 답변 초안 |
| 승인 후 실행 | R3/A1, R4/A2의 허용된 보조 action | exact preview 승인 뒤 outbox | 직원 공유, 고객 게시, 캠페인 1회 발송, 명시 승인 주문 |
| 정책 내 자동 실행 | 검증된 가역 R0~R2/A0만 | 사전 방침 안에서 내부 처리, audit | case 생성, 중복 제거, 내부 task, 다음 점검 예약 |
| 예외만 보고 | 충분히 검증된 R0~R2/A0 monitoring | 정상은 briefing에 접고 실패·예외만 호출 | 정상 마감 정리, deadline 재확인, receipt monitoring |

승격 순서:

```text
관찰 → 제안 → 검증된 내부 action의 정책 내 자동 실행 → 정상은 예외만 보고
```

`승인 후 실행`은 이 선형 승격의 다음 단계가 아니다. R3/A1과 R4/A2의 책임 경계이며, 데이터가
쌓여도 무승인으로 바꾸지 않는다. 반복 승인은 동일 사건·동일 목적·동일 approver의 immutable bundle과
후속 monitoring을 한 번에 승인해 줄이고, 다른 사건에 standing approval로 재사용하지 않는다.

## 7. 목표 통합 구조

```mermaid
flowchart LR
    S["Domain sensors / webhook / schedule"] --> I["Idempotent event intake"]
    I --> C["Case correlator"]
    C --> R["Outer LangGraph run"]
    R --> D{"Decision type"}
    D -->|"deterministic"| E["Domain rule engine"]
    D -->|"typed single"| M["ModelGateway"]
    D -->|"bounded reads"| L["LangChain inner agent"]
    D -->|"MON-03 dossier"| A["Async Deep Agent job"]
    E --> P["ToolPolicyGateway"]
    M --> P
    L --> P
    A --> X["Artifact proposal"]
    X --> R
    P -->|"R0-R2"| W["Internal write / projection"]
    P -->|"R3-R4"| H["Immutable HITL preview"]
    H --> O["Approval-linked outbox"]
    O --> V["Vendor adapter + receipt"]
    W --> B["Manager case / briefing read model"]
    V --> B
    B --> U["Owner web / staff mobile"]
    U --> F["Correction / feedback / takeover"]
    F --> R
    F --> Q["Soft-memory or policy proposal"]
```

## 8. 구현 종속 그래프와 권고 Wave

가치 순위와 구현 순서는 다르다. 공통 projection 없이 10개 기능 화면부터 만들면 점주가 10개의
인박스를 관리하게 되므로 다음 순서를 고정한다.

### Wave 0 — 채택과 release blocker 분리

- PLAN_40 제품·기술·법무 검토와 `PLAN_00` 채택 여부 결정
- 기존 PLAN_39 hosted rollout, LAB-01 독립 전문가 서명 등 현재 release blocker를 PLAN_40과 분리
- capability별 현실성 레이블과 connector inventory 동결
- 신규 migration 번호, API namespace, feature flag naming 승인

### Wave 1 — 공통 manager spine

- Manager Case aggregate와 append-only case event
- approval/automation/run/outbox를 읽는 projection worker
- F01 오늘 브리핑·결정함·진행함·완료 요약
- stop/takeover/cancel semantics와 receipt timeline
- delegation policy version/diff/effective-at, 단 canonical policy는 server-owned
- Next BFF를 실제 FastAPI read model에 연결하고 E2E fixture는 test-only로 격리

### Wave 2 — 현재 기반이 강한 일상 운영/GTM와 내부 incident slice

- F02 EXE-01 오픈·마감 session과 item 증빙
- F03 PEO-01 schedule version/diff와 결원 case
- F04 PEO-02 month close·correction, LAB-01 signed readiness UX
- F06 MON-03 **로컬 service-run/read model**과 dossier preparation room·deadline case
- F09 수동 incident 생성·내부 timeline·점주 in-app attention만 제공하는 connector 없는 slice

### Wave 3 — 입력 품질을 먼저 증명하는 판단 기능

- F05 `USER_INPUT/CSV` direct-cost margin guard
- F07 `USER_INPUT/CSV` order recommendation bundle와 export
- F08 manual review/inquiry case와 answer draft, manual publish tracking
- F10 campaign preview와 manual result tracking

### Wave 4 — connector-gated external effects

- live POS ingestion·freshness·reconciliation
- 승인된 Kakao/Google/supplier connector의 단일 pilot
- receipt polling, uncertain outcome, cancel/compensation, dead-letter 운영
- 외부 효과는 기능마다 별도 canary와 kill switch를 통과
- F06 hosted scheduler/event worker는 PLAN_34·39 hosted gate 후에만 활성

### Wave 5 — bounded incident의 외부 coordination

- F09 내부 runtime/POS/attendance 자동 신호와 외부 연락 connector
- 승인된 저위험 runbook만 활성
- 안전·의료·기관·물리적 조치는 사람 연결과 evidence package까지만 제공

## 9. 기능 단위 공통 Definition of Ready

기능 구현 PR을 시작하기 전에 아래가 모두 답을 가져야 한다.

- [ ] 사용자 완료 계약과 “완료가 아닌 상태” 문구가 고정됨
- [ ] source event, dedupe key, freshness SLA, stale 동작이 고정됨
- [ ] deterministic / typed model / inner agent / Deep Agent 선택과 이유가 기록됨
- [ ] capability ID, graph/prompt/agent/ruleset/tool registry version이 manifest에 존재함
- [ ] R0~R4, A0~A2, required role, approval envelope, compensation이 action별로 등록됨
- [ ] canonical source와 derived projection이 구분됨
- [ ] tenant/store/actor/subject scope 및 consent/retention/redaction이 고정됨
- [ ] 실패·불확실·부분 성공·중복 callback·재시작 상태가 고정됨
- [ ] 기존 port로 충분한지 검토하고, 신규 port면 contract test와 `TESTING.md` 동기화 범위를 정의함
- [ ] 현재 존재하는 connector와 제안-only 경계를 UX 문구에 반영함
- [ ] unit/integration/security/e2e/readiness/eval RED 경로가 정해짐
- [ ] 요구사항 → 제품 SPEC 절 → owning PLAN → code/test → rollout evidence trace가 한 행으로 연결됨

## 10. 계획군 완료 기준

이 문서군 자체의 완료는 코드 구현 완료가 아니다. 다음 조건을 충족하면 “구현 가능한 계획”으로 본다.

- [ ] F01~F10 각각 기존 재사용·확장·신규 범위가 파일 단위로 매핑됨
- [ ] 각 기능의 domain state, event, API, read model, UI, role, risk, failure recovery가 정의됨
- [ ] 각 기능에 RED→GREEN 단계, 수용 gate, rollout/rollback, 계측 지표가 정의됨
- [ ] 공통 spine이 기존 LangGraph/approval/outbox/ModelGateway/soft memory를 우회하지 않음
- [ ] Deep Agents 사용 범위가 MON-03 장기 dossier로 제한됨
- [ ] 실제 미구현 외부 effect가 화면과 API에서 완료처럼 보이지 않음
- [ ] 사용자 클릭 수가 아니라 decision load와 monitoring load 감소를 측정함
- [ ] PLAN_00/PLAN_25가 채택·순서를 명시하기 전 구현 활성화하지 않음
