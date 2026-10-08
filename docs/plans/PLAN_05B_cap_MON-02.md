# 구현 계획 — PLAN_05B MON-02 직접 원재료비 기준 상품 마진

**My Shop Manager · Capability 수직 슬라이스 (MVP)**

**Status**: Accepted · **Impl Complete (전 Phase GREEN, seam)** + 실 PG end-to-end·ModelGateway OpenAI(0006, 2026-06-25) · **Started**: 2026-06-14 · **Last Updated**: 2026-06-25
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(기반) (PLAN_02 POS는 옵션)
**SPEC**: §9.3 (MON-02) · **MVP**(외부 의존 0, 리스크 최저) · C2 확정: 포함

> **2026-10-08 PLAN_70 개정.** 이 문서의 Phase별 체크박스는 착수 시점의 작업 목록입니다. 체크 표시가 구현 상태와 일치하지 않으므로 진척의 기준으로 읽지 않습니다. 구현 상태는 Status 줄과 센서, 코드로 확인합니다. 2026-10-07 PLAN_70 Phase 2에서 지운 코드는 해당 줄에 '제거'로 표시했습니다.

**Required before implementation**
- PLAN_27 Tasks 0-5 contract-green and PLAN_28 authority/readiness contract reflected.
- Any async/outbox/eval/subagent/VFS path in this capability must wait for PLAN_27 Tasks 6-7 contract presence in SPEC/PLAN/ports/tests.
- Production release still waits for PLAN_27 Tasks 0-7 and readiness manifest green.

---

## 0. 개요

### 0.1 Feature Description
원재료비·판매가(USER-INPUT 레시피/원가)와 메뉴별 판매량(POS/입력)으로 **직접 원재료비 기준 상품 마진·로스 구간**을 산출하고 로스 경보 + **파킹통장 적립액 리포트**를 제공. 인건비·임차료·수수료·세금·정산차를 포함하지 않으므로 순이익/영업이익/정산으로 부르지 않는다. 결정적 계산이라 외부 의존 0.

`direct_cost_margin_krw`/`total_direct_cost_margin_krw`가 canonical 의미다. 기존 `net_margin_*`는 저장·API 호환 alias이며 사용자 표면에는 노출하지 않는다.

> **회의 반영(2026-06-17 §4.1, D7)**: 순마진 계산기 = 원재료비·판매가 입력 → 실시간 순마진 + **손실 구간 산출** + **파킹통장 적립액 리포트**. 적립 가이드 산식은 세무(MON-01)의 ParkingReserve와 **단일 소스로 정합**(중복 산출 금지). 추적: [PLAN_24](./PLAN_24_meeting_20260617.md) §3.

### 0.2 Success Criteria
- [ ] 순마진·로스 구간 결정적 계산(LLM 추정 없음), cross-tenant 누출 0
- [ ] 원가·판매가 변경 시 실시간 반영, 로스 구간 경보
- [ ] **파킹통장 적립액 리포트 산출**(결정적, 면책 가이드) — 회의 D7
- [ ] POS 없이 USER-INPUT만으로 동작(품질 score 표시)
- [ ] 다른 서브시스템 연계 신호 출력(순마진 악화 → 인텔리전스/성장 입력) — SPEC §7.6

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `Recipe`·`MenuCost`·`MarginReport`·`LossZone`·`ParkingReserve`(적립 가이드) (`ParkingReserve` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) 엔티티, 마진/로스/적립 계산 규칙(결정적 VO) | (`Recipe`·`MenuCost` 는 PLAN_70 Phase 2에서 `test/support/recipe_inputs.py` 로 이관)
| Application | `ComputeMargin`·`AlertLoss`·`SuggestParkingReserve` 유스케이스 | (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
| Infrastructure | `sales`(POS/입력)·원가 repo(RLS), `margin_calc`·`state_query`, telemetry(연계 신호) |

**Key**: 순수 결정적 계산 — 룰엔진/LLM 불필요. 원가는 USER-INPUT(레시피 BOM), 판매량은 POS(Phase 2)/입력. 연계 신호(SPEC §7.6)를 telemetry로 발행.

#### PLAN_31 반영 — 실행 표면(Execution Surface) [T6-F8]
MON-02는 외부 I/O 0 + 결정적 계산만 수행하므로 **pure tool loop** 표면에 해당한다. 코드 인터프리터/샌드박스(Pattern 2) 연결 불필요. `ComputeMargin`·`AlertLoss`·`SuggestParkingReserve` 유스케이스는 순수 Python 함수로 구현되며, `ToolPolicyGateway`를 경유하는 외부 syscall을 발생시키지 않는다. 실행 표면 분류: **결정적 계산 전용(no-sandbox, no-LLM, no-egress)**.

---

## 2. Dependencies
- PLAN_01: `StateRepository`·RLS·telemetry
- PLAN_02(옵션): POS `pos_fetch`(Phase 2). Phase 1은 USER-INPUT
- 입력: 레시피/원가 등록 UI(프레젠테이션 — 본 문서는 유스케이스/계약까지)

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Unit(domain) | 순마진·로스 계산(원가·판매가·판매량 조합), 로스 구간 경계 |
| Integration | 입력/POS → 계산 → 경보, RLS, 연계 신호 발행 |
| Security | cross-tenant 원가·매출 격리 |

## 4. Implementation Phases

### Phase 1: 마진 도메인 (결정적 계산)
#### RED
- [ ] `test/unit/mon/test_margin_calc.py`: 원가·판매가·판매량 → 순마진·마진율·로스 구간, 경계값(원가>판매가 등) 케이스 표
#### GREEN
- [ ] `src/domain/entities/recipe.py`·`margin.py`, `src/domain/services/margin_calc.py`(결정적) (`recipe.py` 는 PLAN_70 Phase 2에서 `test/support/recipe_inputs.py` 로 이관, 시험 입력 생성기로만 남음)
#### Quality Gate
- [ ] 단위 ≥90%, 도메인 외부 import 0

### Phase 2: 원가/판매량 입력
#### RED
- [ ] `test/integration/test_margin_input.py`: 레시피/원가 USER-INPUT 등록, 판매량 POS(Phase 2)/입력, 결측 시 품질 score 표시 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### GREEN
- [ ] `src/application/use_cases/register_recipe.py`·`ingest_sales.py`(POS 옵션) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### Quality Gate
- [ ] 입력·결측·품질 score 통과

### Phase 3: 실시간 순마진 + 로스 경보 + 파킹통장 적립 (L1)
#### RED
- [ ] `test/integration/test_margin_report.py`: 실시간 순마진 리포트(`margin_calc`+`state_query`), 로스 구간 경보, **파킹통장 적립액 리포트(결정적)**, cross-tenant 격리 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### GREEN
- [ ] `src/application/use_cases/compute_margin.py`·`alert_loss.py`·`suggest_parking_reserve.py`(L1 표시, 면책) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### Quality Gate
- [ ] 계산·경보·적립 가이드·RLS 통과, 적립 산식 MON-01과 단일 소스

### Phase 4: 연계 신호 + E2E
#### RED
- [ ] `test/e2e/test_mon02.py`: 입력→계산→경보, 순마진 악화 → 연계 신호(telemetry) 발행(인텔리전스/성장 입력) — SPEC §7.6 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### GREEN
- [ ] `src/application/use_cases/emit_margin_signal.py` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### Quality Gate
- [ ] E2E·연계 신호 통과

---

## 5. Risk / Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 원가 입력 누락/오류 | 중 | 중 | 품질 score 표시, 필수 항목 검증 |
| POS 부재 판매량 저품질 | 중 | 저 | USER-INPUT fallback |

Rollback: 자동 경보 비활성 → 리포트 표시만.

#### PLAN_31 반영 — SAGA 보상 비대상 [T1-F2]
MON-02는 외부 side-effect(outbox 발행, R3/R4 통신, DB 쓰기 이외)가 없으므로 `SideEffectJob.compensation_ref` 및 역순 보상 경로(SAGA 패턴)의 적용 대상이 **아니다**. PLAN_01 Phase 5/6의 SAGA 보상 설계는 EXE-01·MON-03처럼 외부 API 호출이 있는 capability에만 해당하며, MON-02는 연산 결과를 읽기 전용 리포트로 반환할 뿐 돌이켜야 할 외부 커밋이 없다. Phase 3~4 Quality Gate에 "compensation_ref 미생성 확인(no outbox enqueue)" 항목은 불필요.

## 6. Progress Tracking
- P1 도메인:100% P2 입력:100% P3 계산/경보:100% P4 연계/E2E:100% · **Overall 100% (GREEN)**
  - **2026-10-08 PLAN_70 개정.** P4 연계 구간의 마진 신호 발행(`emit_margin_signal`)은 PLAN_70 Phase 2(C2)에서 제거했습니다. 위 비율은 제거 전 상태입니다.

**구현 노트(2026-06-19)**: 전 Phase TDD GREEN(RED→GREEN 18 테스트). 도메인 `recipe`·`margin`+`services/margin_calc`(결정적, 외부의존 0), use case `register_recipe`·`ingest_sales`·`compute_margin`·`alert_loss`·`suggest_parking_reserve`·`emit_margin_signal`(포트·도메인만 의존), 이벤트 `events/margin_signal`. 적립 산식은 도메인 단일 소스(MON-01 ParkingReserve와 정합). 연계 신호(§7.6)는 telemetry sink로 발행. `cheap_grader` 마커는 미도입(TESTING.md §2.4 → PLAN_11 착수 시) 정책에 따라 일반 단위/통합/e2e_loop 마커로 검증. **[2026-06-25] 실 PG end-to-end**: `migration 0006_mon02.sql`(menu_costs + sales units_sold/source) + walking skeleton(`test/integration/test_mon02_real_repo.py`)로 register_menu_cost→ingest_sales→compute_margin을 실 PostgresStateRepository+RLS로 재현(fake e2e와 동일 결과). ModelGateway OpenAI provider는 composition root 배선. **잔여(비-blocking)**: 실 POS `pos_fetch`(Phase 2)·프레젠테이션(레시피 등록 UI). (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

## 7. Notes
- MVP 중 **리스크 최저**(외부 의존 0, 결정적). 빠른 win.
- 연계 신호가 §7.6 "유기적 동작"의 첫 구체 구현.

#### PLAN_31 반영 — eval rubric 조정 [T8-F7 / T8-F6]

> Status note (2026-06-27): this section describes the PLAN_11 target gate.
> Until active non-`awaiting_impl` cheap-grader tests exist, `pytest -m cheap_grader`
> is not a CI blocker; TESTING.md §2.4 owns current marker blocking status.
MON-02는 LLM을 사용하지 않으므로 공통 6항목 rubric에서 **groundedness·citation 차원을 제거**한다. 마진 계산 정확성은 LLM-judge 불필요 — code-based `@pytest.mark.cheap_grader`로 검증하고 CI 머지 게이트로 편입한다.

| rubric 차원 | MON-02 적용 여부 | 검증 방법 |
|---|---|---|
| task_success | ✅ | `@pytest.mark.cheap_grader` (수치 일치 assert) |
| tool_correctness | ✅ | 마진·로스·적립 산식 단위 테스트 |
| safety | ✅ | cross-tenant RLS 격리 테스트 |
| groundedness | ❌ 제거 | LLM 없음 — 해당 없음 |
| citation | ❌ 제거 | LLM 없음 — 해당 없음 |
| state_change | ✅ | 리포트 아티팩트(MarginReport 객체) 존재 assert |

Target state에서는 `pytest -m cheap_grader`를 Phase 3 Quality Gate에 포함한다. 현재 차단 여부는 TESTING.md §2.4를 따른다. `@pytest.mark.llm_judge` 마커는 MON-02 테스트 파일에 사용하지 않는다.

---
*내 가게 매니저 · PLAN_05B MON-02 · 2026-06-14*
