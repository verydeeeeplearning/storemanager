# 구현 계획 — PLAN_05B MON-02 순마진 계산기

**My Shop Manager · Capability 수직 슬라이스 (MVP)**

**Status**: In Progress · **Started**: 2026-06-14 · **Last Updated**: 2026-06-14
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(기반) (PLAN_02 POS는 옵션)
**SPEC**: §9.3 (MON-02) · **MVP**(외부 의존 0, 리스크 최저) · C2 확정: 포함

---

## 0. 개요

### 0.1 Feature Description
원재료비·판매가(USER-INPUT 레시피/원가)와 메뉴별 판매량(POS/입력)으로 **실시간 순마진·로스 구간**을 산출하고 로스 경보 + **파킹통장 적립액 리포트**를 제공. "많이 판 것 같은데 돈이 없다"(페인 3위) 직접 대응. 결정적 계산이라 외부 의존 0.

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
| Domain | `Recipe`·`MenuCost`·`MarginReport`·`LossZone`·`ParkingReserve`(적립 가이드) 엔티티, 마진/로스/적립 계산 규칙(결정적 VO) |
| Application | `ComputeMargin`·`AlertLoss`·`SuggestParkingReserve` 유스케이스 |
| Infrastructure | `sales`(POS/입력)·원가 repo(RLS), `margin_calc`·`state_query`, telemetry(연계 신호) |

**Key**: 순수 결정적 계산 — 룰엔진/LLM 불필요. 원가는 USER-INPUT(레시피 BOM), 판매량은 POS(Phase 2)/입력. 연계 신호(SPEC §7.6)를 telemetry로 발행.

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
- [ ] `src/domain/entities/recipe.py`·`margin.py`, `src/domain/services/margin_calc.py`(결정적)
#### Quality Gate
- [ ] 단위 ≥90%, 도메인 외부 import 0

### Phase 2: 원가/판매량 입력
#### RED
- [ ] `test/integration/test_margin_input.py`: 레시피/원가 USER-INPUT 등록, 판매량 POS(Phase 2)/입력, 결측 시 품질 score 표시
#### GREEN
- [ ] `src/application/use_cases/register_recipe.py`·`ingest_sales.py`(POS 옵션)
#### Quality Gate
- [ ] 입력·결측·품질 score 통과

### Phase 3: 실시간 순마진 + 로스 경보 + 파킹통장 적립 (L1)
#### RED
- [ ] `test/integration/test_margin_report.py`: 실시간 순마진 리포트(`margin_calc`+`state_query`), 로스 구간 경보, **파킹통장 적립액 리포트(결정적)**, cross-tenant 격리
#### GREEN
- [ ] `src/application/use_cases/compute_margin.py`·`alert_loss.py`·`suggest_parking_reserve.py`(L1 표시, 면책)
#### Quality Gate
- [ ] 계산·경보·적립 가이드·RLS 통과, 적립 산식 MON-01과 단일 소스

### Phase 4: 연계 신호 + E2E
#### RED
- [ ] `test/e2e/test_mon02.py`: 입력→계산→경보, 순마진 악화 → 연계 신호(telemetry) 발행(인텔리전스/성장 입력) — SPEC §7.6
#### GREEN
- [ ] `src/application/use_cases/emit_margin_signal.py`
#### Quality Gate
- [ ] E2E·연계 신호 통과

---

## 5. Risk / Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 원가 입력 누락/오류 | 중 | 중 | 품질 score 표시, 필수 항목 검증 |
| POS 부재 판매량 저품질 | 중 | 저 | USER-INPUT fallback |

Rollback: 자동 경보 비활성 → 리포트 표시만.

## 6. Progress Tracking
- P1 도메인:0% P2 입력:0% P3 계산/경보:0% P4 연계/E2E:0% · **Overall 0%**

## 7. Notes
- MVP 중 **리스크 최저**(외부 의존 0, 결정적). 빠른 win.
- 연계 신호가 §7.6 "유기적 동작"의 첫 구체 구현.

---
*내 가게 매니저 · PLAN_05B MON-02 · 2026-06-14*
