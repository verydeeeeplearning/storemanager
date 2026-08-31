# PLAN_61 — 기준 평면과 워크플로 엔진

| 항목 | 내용 |
|---|---|
| 문서 | 운영 문서를 **실행 가능한 선언**으로 바꾸고, `P1·P2·P3` 을 **한 엔진**으로 접는 구현 계획 |
| 상태 | **Draft — 착수 승인 대기** |
| 작성 | 2026-08-31 |
| 근거 | 경쟁 분석(리드플래닛·리드데이타 소개서 10쪽) → 업무 지도 79건 → 워크플로 패턴 11 → 시스템 설계. 코드 근거는 전부 `demo/cheongsolro9` 실측 |
| 선행 | `PLAN_03`(EXE-01 판정 경로) · `PLAN_32`(OKF) · `PLAN_54 C5`(점검 세션) · `PLAN_57`(점검 쓰는 쪽) · `PLAN_60`(런타임 기준선) |
| 종착점 | **하나의 선언으로 `P1·P2·P3` 이 돌고, agent 가 기준을 인용하며 판정한다** |

> 🔒 **이 문서는 커널을 소유하지 않는다.** run queue · checkpointer · durable HITL ·
> `ToolPolicyGateway` · 승인→outbox 원자성 · 멱등 · RLS · 계보는 **한 줄도 고치지 않는다.**
> 여기가 소유하는 것은 넷이다: ① **기준 평면**(선언 저장소 + 기준 링크) ② **작업 전개 엔진**
> ③ **판정 노드 일반화** ④ **배포(P4)**. 그 바깥은 §9 후속으로 넘긴다.

---

## 0. 전제

### 0.1 확정된 사용자 결정

| # | 결정 | 이 문서에 주는 제약 |
|---|---|---|
| **Q1** | `P1`·`P3` 을 **한 엔진 + 옵션**으로 | 설계 중 `P2` 도 같은 엔진으로 판정 — §2.2. 갈라지면 Phase 3 에서 나눈다 |
| **Q3** | **계산은 tool · 판정은 agent · 권한은 사람** | `judge` 노드가 agent 자리. 산술은 tool 유지 — LLM 이 자리올림을 못 한다 |
| **Q3-a** | 운영 매뉴얼은 **문서로 존재**한다. 거기서 변수를 채우고, 필요하면 문서를 refer 한다 | 두 층 구조 — 선언(변수) + OKF(원문). §2.1 |
| **U1** | 우선순위 없음 → **순서는 의존관계가 정한다** | Phase 순서를 "무엇이 없으면 다음이 검증 불가능한가" 로 세운다 |
| **U2** | 기획된 모든 기능을 production level | 79개 업무가 분모. 이 계획은 그중 **패턴 3개**(P1·P2·P3)와 **배포**(P4)를 연다 |
| **U3** | agent 는 되도록 쓰기까지 | `judge` 확대. 단 `act` 노드에는 agent 가 없다 |

### 0.2 이 계획이 **하지 않는** 것

| 무엇 | 왜 |
|---|---|
| `P5` 통신 엔진 | 통째로 신설이라 별도 계획(§9 후속 A). 이 계획의 `P4` 도달 확인은 인앱 알림함으로 임시 대체 |
| 문서 → 선언 **자동 추출** | Phase 7 에서 열지만 **초안 생성까지**다. 완전 자동 추출은 §9 후속 B |
| 매뉴얼 **저작 화면**의 정보구조 | 🔴 `test_operation_authoring_surface_gap.py` 가 *"코딩 에이전트가 대신 정할 자리가 아니다"* 로 등재. **기획(황동건) 선행** — §4 D-1 |
| 법정 `gates` 의 **값** | 숙려기간·통지 횟수·유예기간의 일수. 가맹거래사 확인 대상 — §4 D-2 |
| `P6·P7·P8·P9·P10·P11` | 이미 돌거나 넓히기만 하면 되는 것. 이 계획의 엔진이 선 뒤 각자 인스턴스로 붙는다 |

### 0.3 착수 시점 실측 (2026-08-31)

| 항목 | 값 | 출처 |
|---|---|---|
| 선언 저장소 | `operation_templates` — **`store_id uuid NOT NULL`, PK 포함** | `0062_f02_operation_sessions.sql:6,18` |
| 주기 | **`open` · `close` 둘뿐** (DB CHECK) | `0062:9` |
| 기한 범위 | **±1440분**(하루) | `operation_session.py:116` |
| 본사 층위 선언 | `Manual`(`tenant_id` 만) + `distribute_manual.py` **실재** · 테이블·API·production 호출자 **0** | `entities/manual.py:22-30` · `use_cases/distribute_manual.py` |
| 레시피 | `Recipe`+`Ingredient` 실재 · `recipes` 테이블·호출자 **0** | `entities/recipe.py:21-27` |
| 판정 | Vision 은 **관찰만**, status 는 `judge()` 가 결정론으로 — *"Vision 오판과 룰 분리"* | `evaluate_manual_check.py:1-7` |
| run 이 나르는 것 | `identity` · `policy` · `control` · `capability` **넷** | `ports/sense.py:41-57` |
| 트리거 | `automation_registry` — `trigger_kind IN ('schedule','event')` · `cron_expr` · `event_name` | `0024_automation_registry.sql:10-12` |
| 저작 화면 | **0장** — 공백이 센서로 등재됨 | `test/harness/test_operation_authoring_surface_gap.py` |
| 인용 검증기 | `dossier_producer.py` 에 실재 · **판정 경로 미적용** | 실측 |
| 승급 API | `POST /promotions` · `/{id}/decision` · `/{id}/canary` 실재 · **BFF·화면 0건** | `eval_promotion.py:2202,2235,2250` |
| 다음 마이그레이션 | **0097** | `migrations/` |

---

## 1. Overview

### 1.1 무엇을 만드나

운영 문서(매뉴얼)를 **기계가 실행할 수 있는 선언**으로 바꾸고, 그 선언 하나로 주기 점검·기한 추적·단계 전개가
같은 엔진에서 돌게 한다. 그리고 그 엔진의 판정 칸에서 **agent 가 기준을 인용하며 판단**하게 한다.

### 1.2 왜 지금인가

**agent 역할 확대의 선행 조건이기 때문이다.** agent 가 기준에 맞춰 판단하려면 기준이 먼저 있어야 하고,
근거 없는 판단은 판단이 아니라 환각이다. 지금 기준을 넣는 문이 제품에 없어 **우리가 시드로 넣어 주고 있다** —
고객이 둘만 돼도 성립하지 않는다.

그리고 🔴 **선언이 매장 단위라 40개 매장이면 40벌이다.** 이 위에 SV·표준화·다점포를 쌓으면 쌓는 것마다 40벌이 된다.
**고객이 1곳인 지금이 이 마이그레이션이 가장 싼 시점이다.**

### 1.3 Success Criteria

- [ ] **S1** 브랜드 층위 선언 하나가 여러 매장에서 동시에 실행된다 (40벌 → 1벌)
- [ ] **S2** 같은 엔진이 `recurrence`·`depends_on`·`lead_days` 옵션만으로 `P1`·`P2`·`P3` 을 돈다
- [ ] **S3** 선언 항목이 문서 span 을 들고 있고, agent 판정이 **그 span 을 인용**한다
- [ ] **S4** 인용이 없거나 `standard_refs` 밖을 가리키는 판정은 **거부된다**
- [ ] **S5** 문서가 개정되면 영향받는 선언 항목이 **재승인 대기로 올라온다**
- [ ] **S6** 배포(`P4`)가 대상·발효시점·진행중 처리·도달 확인을 한 벌로 소유한다
- [ ] **S7** 판정 정확도를 재고 자율도를 조절하는 **제품 표면이 존재한다**

---

## 2. Architecture Decisions

### 2.1 두 층 구조 — 무엇이 변수가 되고 무엇이 문서로 남나

| | 선언 (실행 정본) | 문서 (판정 근거) |
|---|---|---|
| 성격 | 값이 있고 매번 대조하고 실행을 좌우한다 | 값으로 못 줄이고 맥락이 필요하다 |
| 예 | 항목·기한·담당역할·증빙종류·**임계값**(5℃)·주기 | *"온도계는 중앙 선반에 · 문을 연 직후 값은 무효 · 성에가 끼면 제상 후 재측정"* |
| 저장 | 테이블 (`MutabilityTier T2` — 테넌트 승인) | OKF (`page_idx` 보존) |

🥇 **왜 둘 다 필요한가** — 선언만 있으면 agent 는 *"5도 이하인가"* 만 본다. 문서가 있어야
*"그 측정이 유효한가"* 를 본다. **그게 판정 확대의 실체다.**

🔴 **그래서 선언 스키마에 기준 서술 자리를 처음부터 넣는다.** 지금 `ChecklistItem.description` 은
사람이 읽는 한 줄이라 판정 근거로는 얇다. 나중에 붙이면 전 매장 매뉴얼을 다시 쓴다.

### 2.2 Q1 — 한 엔진, 옵션 셋

```
WorkPlan
  scope       : 브랜드 | 매장군 | 매장
  trigger     : schedule(cron) | deadline(기한데이터) | manual | event
  items[]     : { 라벨, 기준서술, 담당역할, 기한오프셋, 증빙규칙, 심각도, 개인정보등급 }
  recurrence  : none | 일 | 주 | 월 | 분기 | 연 | 캘린더식     ← P1
  depends_on  : item → item[]                                ← P3
  lead_days   : [90, 30, 7]                                  ← P2
  anchor      : 목표일 역산 | 시작일 순산
  gates[]     : { 조건식, 위반시 = 차단 | 경고 }
  escalation  : [ 재요청 N회 → 역할 계층 ]
```

| 패턴 | 켜는 방법 | 인스턴스 예 |
|---|---|---|
| P1 주기 점검 | `recurrence=일` | 오픈·마감 · SV 점검 · 주간 재고실사 |
| P2 기한 추적 | `trigger=deadline` · `lead_days` | 인허가 갱신 · 계약 만료 · 지원사업 마감 |
| P3 단계 전개 | `depends_on` · `anchor=역산` | 신규 출점 · 폐업 정리 · 신메뉴 출시 |

⚠️ **`P2` 합류는 설계자 판단이다.** 트리거 모델(시계 vs 기한 데이터)이 실제로 갈리면 Phase 3 에서 나눈다 —
그 판정을 Phase 3 Exit 에 넣었다.

### 2.3 Layer Mapping

| 레이어 | 컴포넌트 | 책임 |
|---|---|---|
| Domain | `WorkPlan` · `WorkItemDefinition` · `StandardSpan` · `WorkflowBinding` | 선언·기준링크·바인딩의 불변식 |
| Application | `expand_work_plan` · `judge_against_standard` · `distribute_declaration` | 전개·판정·배포 use case (포트에만 의존) |
| Infrastructure | `0097~` 마이그레이션 · 엔진 노드 · `automation_registry` 확장 · 승급 BFF | 어댑터·배선 |
| Presentation | 저작 화면(D-1 대기) · 승급 검토함 | 입출력 번역 |

### 2.4 Key Decisions

| 결정 | 근거 | 대가 |
|---|---|---|
| **선언에 버전을 박고 run 이 그것을 얼린다** | 실행 중 기준이 바뀌어도 그 run 은 시작 시점 기준으로 끝난다. `identity`·`policy` 를 얼리는 것과 같은 규율 | 선언 변경이 즉시 반영되지 않는다 — **의도한 것** |
| **`standard_refs` 는 사전 바인딩** | 판정마다 RAG 를 태우면 비용이 판정 수에 비례하고, 정작 예외 상황에 예산이 없다 | 선언에 없는 사례는 시점 검색 fallback 필요 |
| **패턴은 서로를 부르지 않는다 — 이벤트로 잇는다** | 직접 호출하면 run 하나가 여러 패턴을 걸쳐 **실패·재개·감사 경계가 흐려진다**. `automation_registry` 가 이미 `event` 트리거를 갖고 있다 | 합성이 두 run 이 된다 (그 대신 **합성이 선언으로 표현된다**) |
| **버전·발효는 `P4` 가 통째로 소유** | 지금 버전 로직이 **최소 세 벌**(`OperationTemplate` · `DelegationPolicyVersion` · `model_versions`) | `P4` 가 커지고 그 버그가 전 패턴에 퍼진다 → 가장 좁게 만들고 센서를 두껍게 |
| **커널 무변경** | 여기가 흔들리면 위 셋의 안전 주장이 전부 무효 | 엔진이 커널 계약에 맞춰야 한다 (반대가 아니라) |

---

## 3. Dependencies

### 3.1 착수 전 필요 없음 (전부 코드)

Phase 0~6 은 외부 자원·사람 결정 없이 진행 가능하다.

### 3.2 Phase 7 이 기다리는 것

- **D-1 매뉴얼 저작 화면의 정보구조** — 기획(황동건). `test_operation_authoring_surface_gap.py` 가
  *"코딩 에이전트가 대신 정할 자리가 아니다"* 로 등재. **직렬 병목**
- **D-2 법정 `gates` 의 값** — 가맹거래사. 구조만 만들고 값은 비운다

### 3.3 External

없음. OKF·LangGraph·DeepSeek 는 이미 배선돼 있다.

---

## 4. Test Strategy

**TDD 원칙**: 테스트를 먼저 쓴다. 이 계획의 모든 Phase 는 RED 로 시작한다.

| Test Type | Coverage Target | 무엇 |
|---|---|---|
| Unit | ≥90% | `WorkPlan` 전개·의존 해소·역산·gate 평가 (도메인, 외부의존 0) |
| Integration | 실 PG | 선언 저장·기준 링크·배포·RLS 격리 |
| Harness | 상시 | 공백 등재 교체 · 계약 회귀 · clean-arch 경계 |
| E2E | `test/e2e/` | 브랜드 선언 → 다매장 전개 → 판정 → 승인 관통 |

🔒 **뮤테이션으로 센서를 확인한다.** 새 단언마다 그것이 잡아야 할 것을 일부러 깨뜨려 빨개지는지 본다.
초록인 단언은 단언이 아니다.

⚠️ **Phase 마다 전체 스위트를 돌리지 않는다**(`HARNESS_PROTOCOL §7`). 바뀐 파일·영향 디렉터리 +
`ruff` + `mypy src`. **계약을 바꾼 Phase(1·4)와 묶음 종료에만 전량.**

---

## 5. Implementation Phases

### Phase 0 — 접합부를 실물로 잰다

**Goal**: 설계의 전제 셋이 참인지 확인한다. 틀리면 설계를 고치고 진행한다.
**Status**: Pending

🔒 **왜 Phase 로 두나** — 셋 다 틀리면 뒤 Phase 의 형태가 바뀐다. 그리고 셋 다 **증상이 원인을 안 닮는다** —
나중에 만나면 진단에 시간이 든다.

#### RED
- [ ] **0.1** `V1` — `operation_templates.store_id` 를 nullable 로 여는 것이 기존 행·소비자를 깨는가
  - 파일: `test/integration/test_work_plan_scope_migration_pg.py`
  - 재는 법: PK 에 포함된 컬럼을 nullable 로 바꾼 뒤 기존 소비자 전수 실행
  - 갈래: 깨지면 **별도 브랜드 테이블 + 상속**으로 간다 (Phase 1 형태가 바뀐다)
- [ ] **0.2** `V2` — `RunContext` 에 필드를 더하면 **진행 중 run 의 checkpoint 재개**가 깨지는가
  - 파일: `test/integration/test_run_context_checkpoint_compat.py`
  - 재는 법: 필드 없이 만든 checkpoint 를 필드 있는 코드로 resume
  - 🔴 이게 깨지면 배포 시점에 **진행 중 run 이 전부 죽는다** — 증상은 "재개 실패"이고 원인은 계약 변경이다
- [ ] **0.3** `V3` — OKF 인입이 **매뉴얼 문서**(법령 아님)를 통과시키는가
  - 파일: `test/integration/test_okf_manual_ingest.py`
  - 재는 법: 실제 프랜차이즈 매뉴얼 형식(표·이미지·번호목록) 샘플을 인입
  - 지금 검증된 것은 법제처 조문 경로뿐이다

#### Quality Gate
- [ ] 셋 다 **측정값**으로 답이 나왔다 (추론 아님)
- [ ] 틀린 전제가 있으면 §2 Architecture Decisions 를 고쳤다
- [ ] `ruff check src test` · `ruff format --check` 통과

---

### Phase 1 — 선언의 층위를 연다

**Goal**: 브랜드 층위 선언이 존재하고, 매장이 그것을 상속한다.
**Status**: Pending · **선행 Phase 0.1**

🔴 **이것이 이 계획의 중심이다.** `Manual`(`tenant_id` 만)과 `distribute_manual` 이 이미 있으므로
**새로 만드는 것이 아니라 되찾는 것**이다 — 원래 설계가 옳았고 구현이 매장 단위로 좁게 갔다.

#### RED
- [ ] **1.1** 브랜드 선언 하나가 여러 매장에서 조회된다
  - 파일: `test/unit/domain/test_work_plan_scope.py`
  - 단언: `scope=브랜드` 선언이 `store_id=None` 으로 저장되고, 매장 조회 시 상속된다
- [ ] **1.2** 매장 오버라이드가 브랜드 선언을 이긴다 — 그리고 **오버라이드가 명시적으로 보인다**
  - 단언: 상속과 오버라이드가 구별된다 (조용히 덮이지 않는다)
- [ ] **1.3** 🔒 **cross-tenant 격리** — 다른 테넌트의 브랜드 선언이 보이지 않는다
  - 파일: `test/security/test_work_plan_isolation.py`
  - `store_id` 가 nullable 이 되면 RLS 술어가 바뀐다. **여기가 가장 위험한 자리**

#### GREEN
- [ ] **1.4** 마이그레이션 `0097_work_plan_scope.sql`
  - `store_id` nullable + PK 재구성 + RLS 술어 갱신 (Phase 0.1 결과에 따라 형태 결정)
- [ ] **1.5** `src/domain/entities/work_plan.py` — `WorkPlan`(`Manual` 을 흡수·승격)
- [ ] **1.6** `src/application/use_cases/resolve_work_plan.py` — 상속·오버라이드 해소

#### REFACTOR
- [ ] **1.7** `Manual` / `OperationTemplate` 두 개념을 하나로 — 남기는 쪽을 정하고 다른 쪽 소비자를 이관
- [ ] **1.8** `test/harness/` 의 관련 공백 등재 갱신

#### Quality Gate
- [ ] RED→GREEN 순서 준수 · 뮤테이션으로 1.3 확인
- [ ] `pytest test/security test/harness` 전량 (계약 변경 Phase)
- [ ] Clean Arch: `work_plan.py` 외부 의존 0
- [ ] cross-tenant 위반 0

---

### Phase 2 — 선언 스키마를 넓힌다

**Goal**: 한 스키마가 `P1`·`P2`·`P3` 을 표현한다.
**Status**: Pending · **선행 Phase 1**

#### RED
- [ ] **2.1** `recurrence` 로 주·월·분기·연 주기가 표현된다 — `open|close` 밖의 종류가 산다
- [ ] **2.2** `depends_on` 이 있으면 선행 항목이 끝나야 다음이 열린다 · **순환은 거부**된다
- [ ] **2.3** `anchor=역산` 이 목표일에서 항목 기한을 만든다 (하루를 넘는 오프셋)
- [ ] **2.4** `gates` 위반이 `차단`이면 다음 단계가 **열리지 않는다**
  - 파일: `test/unit/domain/test_work_plan_expansion.py`
- [ ] **2.5** `기준서술` 필드가 항목에 있고 비어 있으면 판정에 쓸 수 없다고 표시된다

#### GREEN
- [ ] **2.6** 마이그레이션 `0098_work_plan_options.sql`
  - `operation_kind` CHECK 해제 → 자유 종류 · `due_offset` 범위 확장 · `recurrence`·`depends_on`·`lead_days`·`anchor`·`gates` 컬럼
- [ ] **2.7** `src/domain/services/work_plan_expansion.py` — 전개·의존 해소·역산 (결정론, LLM 없음)

#### Quality Gate
- [ ] 순환 의존 거부 확인 · 역산이 캘린더 경계(월말·공휴일)를 넘긴다
- [ ] 🔴 **시간대**: 매장 시간대로 전개된다 — 서버 UTC × 매장 서울 경계 확인
- [ ] `pytest test/unit/domain` · `mypy src`

---

### Phase 3 — 엔진 노드를 세운다

**Goal**: `plan → gate → observe → compute → judge → route → decide → act → record` 한 바퀴가 돈다.
**Status**: Pending · **선행 Phase 2**

#### RED
- [ ] **3.1** 세 인스턴스(P1·P2·P3)가 **같은 엔진**을 통과한다
  - 파일: `test/e2e/test_work_engine_three_patterns.py`
- [ ] **3.2** `act` 노드에 agent 가 **없다** — 승인 없이는 outbox 적재 0
- [ ] **3.3** `compute` 는 tool 이 낸다 — 모델 응답의 숫자가 결과에 들어가지 않는다
  - 🔒 이 단언이 Q3 의 *"산술은 tool"* 을 코드로 고정한다

#### GREEN
- [ ] **3.4** `src/infrastructure/agents/work_engine.py` — 노드 정의 + LangGraph 배선
- [ ] **3.5** 기존 `evaluate_manual_check` 를 이 엔진의 `judge` 인스턴스로 이관

#### Exit — Q1 재판정
- [ ] **3.6** ⚠️ **`P2` 가 이 엔진에 남는지 판정한다.** 트리거 모델이 갈리면 여기서 나눈다.
  판정 근거를 §10 Notes 에 남긴다 — 나중에 "왜 하나였나/둘이었나" 를 묻는 사람이 있다

#### Quality Gate
- [ ] 세 패턴이 한 엔진 통과 · `act` 무 agent 확인 (뮤테이션)
- [ ] `pytest test/e2e/test_work_engine_three_patterns.py test/harness`

---

### Phase 4 — run 계약에 `WorkflowBinding` 을 얹는다

**Goal**: run 이 "어느 선언으로 무엇에 대해" 도는지를 얼린 채 나른다.
**Status**: Pending · **선행 Phase 0.2 · Phase 3**

#### RED
- [ ] **4.1** `WorkflowBinding` 이 `declaration_ref` 에 **버전을 포함**한다 — 실행 중 선언이 바뀌어도 그 run 은 안 바뀐다
- [ ] **4.2** 🔴 **필드 추가 후에도 이전 checkpoint 가 재개된다** (Phase 0.2 결과 반영)
  - 파일: `test/integration/test_run_context_checkpoint_compat.py` (0.2 에서 만든 것 활성화)
- [ ] **4.3** `automation_registry` 가 `capability` 대신 워크플로 인스턴스를 키로 받는다 — 기존 행은 계속 돈다

#### GREEN
- [ ] **4.4** `src/domain/interfaces/ports/sense.py` — `RunContext.workflow` 추가
- [ ] **4.5** `src/application/run_context.py` — resolver 가 binding 복원
- [ ] **4.6** 마이그레이션 `0099_automation_workflow_key.sql` — 기존 행 보존 마이그레이션 포함

#### Quality Gate
- [ ] 🔴 **전량 `pytest`** — 포트 계약 변경이다
- [ ] `test/unit/domain/test_runtime_contracts.py` 갱신 (계약 sentinel)
- [ ] 기존 `capability` 기반 run 이 계속 돈다 (하위호환)

---

### Phase 5 — 기준 링크와 판정 확대

**Goal**: agent 가 문서 span 을 인용하며 판정하고, 인용 없는 판정은 거부된다.
**Status**: Pending · **선행 Phase 0.3 · Phase 4**

#### RED
- [ ] **5.1** 선언 항목이 `StandardSpan`(doc_id · page_idx · concept_id · excerpt_hash)을 들고 있다
- [ ] **5.2** 🔒 **인용 없는 판정은 거부된다**
- [ ] **5.3** 🔒 **`standard_refs` 밖을 가리키는 인용도 거부된다** — 근거를 지어내지 못한다
  - 파일: `test/unit/agents/test_judge_citation.py`
- [ ] **5.4** `confidence < τ` 또는 `autonomy < L3` 이면 `escalated=True`
- [ ] **5.5** 판정 출력이 **구조화 계약**이다 — dict·str 은 `TypeError`

#### GREEN
- [ ] **5.6** `src/domain/entities/judge_result.py` — `ManualCheckEvalResult` 를 엔진 공용으로 일반화
- [ ] **5.7** `dossier_producer` 의 인용 검증기를 `judge` 경로에 적용
- [ ] **5.8** 마이그레이션 `0100_standard_links.sql`

#### Quality Gate
- [ ] 🥇 **실 DeepSeek 로 확인** — 인용 준수 · 지어낸 근거 0건
- [ ] 뮤테이션: 검증기를 죽이면 빨개진다
- [ ] `pytest -m security` (프롬프트 주입으로 인용 우회 시도)

---

### Phase 6 — 배포 엔진 (P4)

**Goal**: 선언이 대상 매장에 내려가고, 개정이 재승인으로 올라온다.
**Status**: Pending · **선행 Phase 5**

#### RED
- [ ] **6.1** 버전 증가 + 대상 선정 + 발효 예약이 한 벌로 돈다
- [ ] **6.2** 진행 중 세션이 `in_flight_policy` 대로 처리된다 (유지 | 전환)
- [ ] **6.3** 🔴 **문서 개정 시 영향받는 선언 항목이 지목된다** (`excerpt_hash` 대조)
- [ ] **6.4** 배포는 admin 권한 — 비-admin 거부 (`distribute_manual` 의 기존 단언 승계)
- [ ] **6.5** 🔒 `recompute` 가 영향 계산을 다시 돌린다 (단가 변경 → 전 매장 마진)

#### GREEN
- [ ] **6.6** `src/application/use_cases/distribute_declaration.py` — `distribute_manual` 승격·확장
- [ ] **6.7** 마이그레이션 `0101_declaration_distribution.sql`

#### REFACTOR
- [ ] **6.8** ⚠️ 버전 로직 세 벌(`OperationTemplate`·`DelegationPolicyVersion`·`model_versions`) 중
  **이 계획 범위 안의 것만** 흡수. 나머지는 §9 후속 C

#### Quality Gate
- [ ] 도달 확인이 남는다 (분쟁 시 증거) · cross-tenant 배포 불가
- [ ] `pytest test/integration test/security`

---

### Phase 7 — 저작·추출·승급 표면

**Goal**: 고객이 스스로 기준을 넣고, 판정 정확도를 보고 자율도를 조절한다.
**Status**: Pending · **선행 D-1(기획) · Phase 6**

🔴 **이 Phase 는 사람 결정을 기다린다.** 저작 화면의 정보구조는 기획 몫이고,
그 결정 없이 만들면 `test_operation_authoring_surface_gap.py` 가 등재한 이유를 어긴다.

#### RED
- [ ] **7.1** 저작 화면이 `POST /v1/operations/templates` 를 부른다
  - 🔒 이 순간 `test_operation_authoring_surface_gap.py` 가 **빨개진다** — 등재를 지우는 것이 이 작업의 일부다
- [ ] **7.2** agent 가 문서에서 선언 **초안**을 만들고, 못 뽑은 것을 **못 뽑았다고 표시**한다
- [ ] **7.3** 승급 검토함이 실 API 를 부른다 — fixture 상수가 아니다
  - 🔴 현재 `web/app/api/dashboard/route.ts:68` 의 `pending_promotion_count` 는 **E2E fixture 안의 상수**다

#### GREEN
- [ ] **7.4** `web/app/api/promotions/` BFF + 승급 검토 화면
- [ ] **7.5** 저작 화면 (D-1 확정 후)
- [ ] **7.6** `src/application/use_cases/draft_declaration_from_document.py`

#### Quality Gate
- [ ] 공백 등재 센서 교체 완료
- [ ] `pnpm typecheck && pnpm --dir web test:unit && node --test web/lib/e2e-mock.test.mjs`
- [ ] `pnpm run e2e:test` · 🔴 **`e2e:live`·`e2e:demo`·`e2e:qa` 도** (공용 UI 변경 — 스위트 셋이 함께 낡는다)

---

## 6. Risk Assessment

| # | 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|---|
| R-1 | 🔴 **Phase 0.2 가 깨진다** — 계약 변경이 진행 중 run 을 죽인다 | 중 | 높 | Phase 0 에서 먼저 잰다. 깨지면 binding 을 **별도 테이블**로 빼고 run 은 참조만 |
| R-2 | `store_id` nullable 이 **RLS 술어를 조용히 넓힌다** | 중 | **매우 높** | Phase 1.3 을 security 마커로 · 뮤테이션 필수 · cross-tenant 침투 테스트 |
| R-3 | `P2` 가 엔진에 안 맞는다 | 중 | 중 | Phase 3.6 Exit 에서 판정하고 나눈다. 나누는 비용이 합치는 비용보다 싸다 |
| R-4 | **판정 확대가 환각을 함께 넓힌다** | 중 | 높 | 인용 검증기를 **같은 커밋에**(5.2·5.3·5.7). 없으면 봉인을 풀지 않는다 |
| R-5 | D-1(기획)이 오래 걸려 Phase 7 이 멈춘다 | 높 | 중 | Phase 0~6 이 **D-1 과 독립**이도록 잘랐다. 저작은 그동안 API 직접 호출로 시드 |
| R-6 | 버전 로직 통합이 **다른 계획의 소비자를 깨뜨린다** | 중 | 중 | Phase 6.8 을 범위 안으로 한정. `model_versions` 는 건드리지 않는다 |
| R-7 | 🔴 **작업 트리를 다른 세션과 공유 중** | 높 | 중 | 부분 커밋(`git commit -F msg -- <경로>`) · **`git checkout` 절대 금지** |
| R-8 | 마이그레이션 후 `storeos_live`·`storeos_dev` 를 안 돌려 E2E 가 조용히 깨진다 | 높 | 중 | Phase 종료마다 두 DB 재migrate (AGENTS.md §E) |

---

## 7. Rollback Strategy

| Phase | 되돌리는 법 |
|---|---|
| 0 | 측정만 — 되돌릴 것 없음 |
| 1 | 마이그레이션 역방향(`store_id` NOT NULL 복원). **브랜드 선언 행이 있으면 먼저 매장으로 전개** |
| 2 | 컬럼은 additive — 코드만 revert 하면 기존 경로가 그대로 돈다 |
| 3 | 엔진은 신규 파일. `evaluate_manual_check` 이관을 되돌리면 이전 경로 복원 |
| 4 | 🔴 **가장 비싼 롤백.** binding 필드를 optional 로 두어 없이도 돌게 만든다 — 그래야 되돌릴 수 있다 |
| 5 | 인용 검증기를 끄면 이전 판정으로. **검증기는 남긴다** |
| 6 | 배포 use case 는 신규 — 조립에서 빼면 된다 |
| 7 | 화면 제거. API 는 남는다 |

🔒 **모든 Phase 에서 `git checkout`/`git restore` 금지.** 이 레포는 그 명령으로 미커밋 세션 작업 전부를
잃은 적이 있다. 되돌림은 원본 바이트를 변수에 담았다가 되쓰거나 파일 단위 revert 로 한다.

---

## 8. Progress Tracking

| Phase | 상태 | % |
|---|---|---|
| Phase 0 접합부 검증 | Pending | 0% |
| Phase 1 선언 층위 | Pending | 0% |
| Phase 2 스키마 확장 | Pending | 0% |
| Phase 3 엔진 노드 | Pending | 0% |
| Phase 4 run 계약 | Pending | 0% |
| Phase 5 기준 링크·판정 | Pending | 0% |
| Phase 6 배포 엔진 | Pending | 0% |
| Phase 7 표면 | Pending (D-1 대기) | 0% |

**Overall: 0%**

---

## 9. 후속 (이 계획 밖)

| # | 무엇 | 왜 밖인가 |
|---|---|---|
| **A** | `P5` 통신 엔진 — 공문·클레임·설문·법정통지 | 통째로 신설. 값이 두 겹(운영 + **법적 증거**)이라 독립 계획이 맞다 |
| **B** | 문서 → 선언 **완전 자동 추출** | Phase 7.2 는 초안까지. 정확도를 재는 eval 이 선행 |
| **C** | 버전 로직 나머지 통합 (`model_versions` 등) | Phase 6.8 범위 밖. 기능을 막지 않는다 |
| **D** | `P9` 인과 사슬 · `P11` POS 인입 | 엔진과 독립. 각각 `INT-04` · `D6`(사람 결정) |
| **E** | 79개 업무의 나머지 인스턴스 선언 | 엔진이 선 뒤 **데이터 작업**이 된다 — 코드가 아니다 |

---

## 10. Notes & Learnings

> 착수 후 여기에 배운 것을 남긴다. 특히 **틀린 전제**를 지우지 말고 정정으로 남긴다.

- **(착수 전)** 이 계획의 가장 큰 발견은 *"없다"* 가 아니라 **"설계는 있는데 배선이 없다"** 였다.
  `Manual`(본사 층위) · `distribute_manual` · `Recipe`+`Ingredient` 가 전부 도메인에 실재하고
  테이블·API·호출자만 0건이다. **원래 설계가 옳았고 구현이 좁게 갔다** — 그래서 Phase 1 은
  신설이 아니라 **복원**이다.
- **(착수 전)** `test_operation_authoring_surface_gap.py` 가 이 공백을 이미 등재해 두었다.
  공백을 문서가 아니라 단언으로 적어 둔 것이 실제로 값을 했다 — 이 계획이 그 센서를 빨갛게 만드는 것이
  Phase 7 의 Exit 다.

---

## 부록. 근거 문서

| 문서 | 무엇 |
|---|---|
| `docs/specs/SSOT_제품정의.md` | 제품 정의·페르소나·승인 3단계 |
| `docs/specs/내가게매니저_제품SPEC_v1.0.md` §5·§15 | `MutabilityTier` · `AutonomyLevel` · eval→promotion |
| `docs/plans/PLAN_03_cap_EXE-01.md` Phase 3·4 | 판정 경로 · `distribute_manual` 원설계 |
| `docs/plans/PLAN_60_production_transition.md` | 런타임 기준선 · U1~U8 |
| `docs/HARNESS_PROTOCOL.md` | TDD 사이클 · 품질게이트 · Clean Arch 강제 |
