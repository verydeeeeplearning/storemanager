# 구현 계획 — PLAN_05 PEO-01 AI 스케줄러

**My Shop Manager · Capability 수직 슬라이스 (MVP)**

**Status**: In Progress · **Started**: 2026-06-14 · **Last Updated**: 2026-06-14
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(기반·룰), PLAN_02(notify)
**SPEC**: §8.2 (PEO-01) · **MVP**(페인포인트 1위 인력관리) · C2 확정: 포함

> **범위 경계**: 본 문서는 **스케줄 생성 + 근로기준법 *제약 체크*** 까지. 정확한 급여·4대보험 *계산*(PEO-02)은 MVP 제외(별도). 제약 룰도 PLAN_01의 룰엔진 2-레이어(코드+한도테이블 / 법제처 근거) 원칙을 따른다(리서치 §10.3).

---

## 0. 개요

### 0.1 Feature Description
직원 가용시간·피크타임·매장 규칙(OKF)을 입력받아 **근로기준법 제약(주52h·휴게·연속근무·야간)을 충족하는 스케줄 draft 생성** → 충돌 자동 감지 → 1-click 확정(L2) → 직원 모바일웹 공유. 인력 부족 시 대체 인력 추천 + 미충족 슬롯 명시.

### 0.2 Success Criteria
- [ ] 생성 스케줄 **근로기준법 위반 0건** (`MUST`, 제약 룰엔진 결정적) — SPEC §8.2
- [ ] 충돌(중복 배정·휴게 미준수) 자동 감지·경고
- [ ] 확정 전 사람 승인 필수(L2 이하), cross-tenant 스케줄 누출 0
- [ ] 인력 부족 시 미충족 슬롯 명시 + 대체 추천
- [ ] 제약 위반 시 LLM 추정으로 대체 금지(룰엔진 실패 → 사람 입력 요청) — SPEC §14.2

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `Shift`·`Availability`·`StaffingDemand` 엔티티, **근로기준법 제약 규칙(결정적)**: 주52h·휴게·연속근무·야간 (코드+한도 테이블 `effective_from`) |
| Application | `GenerateSchedule`·`DetectConflict`·`SuggestSubstitute` 유스케이스 |
| Infrastructure | `shifts` repo(RLS), OKF 매장규칙, POS(피크, Phase 2)/USER-INPUT, notify, 법제처→OKF RuleReference(근거) |

**Key**: 제약 체크는 **결정적 코드**(LLM 아님), 한도·요율은 테이블 버전관리, 근로기준법 조문은 OKF RuleReference(근거·면책). 스케줄 *생성*은 제약 만족 탐색(최적화/휴리스틱) + 사람 확정.

---

## 2. Dependencies
- PLAN_01: `StateRepository`·RLS·autonomy(L2 상한 L3)·룰엔진 2-레이어 기반
- PLAN_02: `notify_send`(모바일웹), POS(Phase 2)
- OKF: 매장 운영 규칙, RuleReference(근로기준법)
- 한도 데이터: 주52h·휴게(4h/30분,8h/1h)·연속근무 — RULE-DATA 테이블(고시/법령 기준)

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Unit(domain) | 제약 규칙(주52h·휴게·연속·야간), 충돌 감지, 미충족 슬롯 (케이스 표) |
| Integration | 입력→생성→확정→공유, RLS, 룰엔진 실패 시 사람 요청 |
| Security | cross-tenant·권한(확정은 store_mgr+) |

## 4. Implementation Phases

### Phase 1: 스케줄 도메인 + 근로기준법 제약 룰
#### RED
- [ ] `test/unit/peo/test_labor_constraints.py`: 주52h 초과·휴게 미준수·연속근무·야간 위반 케이스 표 전수, 위반 0 보장
- [ ] `test/unit/peo/test_conflict.py`: 중복 배정·휴게 미준수 충돌 감지
#### GREEN
- [ ] `src/domain/entities/shift.py`, `src/domain/services/labor_constraints.py`(결정적), 한도 테이블(`effective_from`)
#### Quality Gate
- [ ] 단위 ≥90%, 위반 0건, 도메인 외부 import 0, 한도 테이블 버전관리

### Phase 2: 입력 수집
#### RED
- [ ] `test/integration/test_schedule_input.py`: 가용시간(USER-INPUT)·피크(POS/입력)·매장규칙(OKF) 수집, 결측 시 degrade
#### GREEN
- [ ] `src/application/use_cases/collect_scheduling_input.py`
#### Quality Gate
- [ ] 입력 수집·결측 처리 통과

### Phase 3: 스케줄 생성 (제약 충족, L2 draft)
#### RED
- [ ] `test/integration/test_generate_schedule.py`: 제약 충족 `Shift[]` draft, 인력부족 시 미충족 슬롯 명시, 룰엔진 입력 부족 시 사람 요청(LLM 추정 금지)
#### GREEN
- [ ] `src/application/use_cases/generate_schedule.py`(`schedule_generate`, autonomy L2), 대체 인력 추천
#### Quality Gate
- [ ] 위반 0·충돌 경고·미충족 명시, 룰엔진 실패 fallback(SPEC §14.2)

### Phase 4: 확정 + 공유
#### RED
- [ ] `test/integration/test_confirm_schedule.py`: 1-click 확정(L2, store_mgr+ 권한) → `notify_send` 직원 모바일웹, audit
#### GREEN
- [ ] `src/application/use_cases/confirm_schedule.py`
#### Quality Gate
- [ ] 확정 전 사람 승인 강제, 권한·audit·cross-tenant 통과 ([Phase 2: 카카오 발송])

### Phase 5: Learn + E2E
#### RED
- [ ] `test/e2e/test_peo01_loop.py`: 입력→생성→확정→공유, telemetry(작성시간 절감) → 규칙 개선 propose
#### GREEN
- [ ] `src/application/use_cases/improve_scheduling.py`(propose→approve)
#### Quality Gate
- [ ] 운영 루프 닫힘, 개선 propose→approve

---

## 5. Risk / Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 근로기준법 위반 산출 | 저 | 높음 | 결정적 제약 룰+케이스 표 전수, 위반 0 게이트 |
| 한도·법 개정 누락 | 중 | 높음 | 한도 테이블 effective_from·담당자 갱신 |
| POS 부재로 피크 저품질 | 중 | 중 | USER-INPUT fallback, 품질 score 게이트 |

Rollback: 자동 생성 비활성 → 수동 스케줄 입력 + 제약 체크만(L1).

## 6. Progress Tracking
- P1 제약룰:0% P2 입력:0% P3 생성:0% P4 확정:0% P5 Learn/E2E:0% · **Overall 0%**

## 7. Notes
- 제약 *체크*(MVP)와 급여 *계산*(PEO-02, 후속) 경계 명확.
- 제약 룰도 2-레이어: 코드+한도테이블 / 법제처 근거.

---
*내 가게 매니저 · PLAN_05 PEO-01 · 2026-06-14*
