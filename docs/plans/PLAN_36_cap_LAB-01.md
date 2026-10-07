# 구현 계획 — PLAN_36 LAB-01 노무 (Labor / Payroll)

**Status**: Phase 1 backend GREEN (도메인·영속·실 어댑터 루프) · 2026 공식자료 기반 rules review package·원자 loader GREEN · 운영 활성화는 독립 노무 전문가의 Ed25519 서명 대기 · 잔여=알림·web · **Started**: 2026-06-25
**Owner**: 태환(AI 계산 경계)+동건(법무 소통) · **출처**: 본사 운영총괄 피드백(노무=세무 패턴), 2026-06-25.

> 충돌 위계: 제품SPEC·TESTING.md > `ports.py` > PLAN_27/28/29 > 본 PLAN. **세무(MON-01)와 동일 패턴·동일 법무 게이트.**

## 0. 개요

### 0.1 Feature Description
출퇴근 기록부(PEO-02)를 입력으로, AI가 **계산·서류 초안**을 만든다. 실제 신고/분쟁/판단 등 **자격·법적책임이 필요한 행위는 노무사에게 아웃소싱**한다(maker(AI 계산)≠checker(노무사)).

**AI가 하는 것(계산/문서화 — 도구):**
- worker deduction subset 기준 4대보험료 계산, 주휴수당·연장·야간수당 계산
- 급여명세서 생성, 출퇴근 기록부 정리
- 각종 신고서 **초안** 생성

**노무사가 하는 것(아웃소싱 — 자격/책임):**
- 실제 신고 제출
- 부당해고·임금체불 분쟁, 근로자성 판단 등 판단/대리

### 0.2 ⚠️ 규제 경계 (최우선)
- **노무사법**: "노무사 업무 대행"으로 보이면 위반. 계산기/문서 생성은 허용 영역이나 경계가 모호.
- **게이트(HARD)**: ✅ **`PLAN_25 W0.5` 노무사법 법무 검토 완료(2026-06-25, 창업자 사인오프) — 파일럿 노출 게이트 해제.** maker/checker·R4 자동제출 금지·노무사 아웃소싱 경계는 영구 설계 불변식으로 유지(게이트와 무관).
- maker/checker 경계를 **코드로 강제**(SPEC §5.1): AI 산출물은 항상 "초안/계산"이며 자동 제출·법적 판정 금지(ActionRiskTier 높음 → HITL/노무사 핸드오프).

### 0.3 Success Criteria
> Historical checklist: backend calc/persistence/outsourcing seam과 2026 공식자료 기반 review package/loader는 GREEN이다. production activation은 독립 노무 검토·서명, notification, web surface가 남았다.

- [x] 출퇴근 기록부 → 급여/수당 **결정론 계산**(룰엔진, 위반 0 보장)
- [x] 급여명세서·신고서 **초안** 생성 (자동 제출 금지)
- [x] 노무사 아웃소싱 **핸드오프 seam**(자격 필요 행위 분리)
- [x] W0.5 법무 게이트가 readiness/출시 게이트에 반영
- [ ] 독립 노무 전문가의 exact-target Ed25519 서명으로 2026 production package 활성화

## 1. Architecture Decisions
| 레이어 | 컴포넌트 | 책임 |
|---|---|---|
| Domain | `labor_payroll`(룰엔진, 결정론), `PayrollCalc`·`InsuranceCalc`·`PayslipDraft` 엔티티, `LaborFilingDraft` | 4대보험·주휴·연장·야간 계산(외부의존 0) |
| Application | `compute_payroll`, `draft_payslip`, `draft_filing`, `handoff_to_laborer` use case | 오케스트레이션 + 아웃소싱 핸드오프 |
| Infrastructure | StateRepository·StoragePort(서류)·NotifyPort·(노무사 핸드오프 채널) | 외부 I/O |

**핵심 결정**
- **D1. 계산 = MutabilityTier T0 결정론 룰엔진**(세무와 동일). 법정 계산식은 코드, AI는 설명/초안만.
- **D2. 자동 제출·법적 판정 = 금지**(ActionRiskTier R4 → 항상 HITL/노무사). 코드/보안테스트로 강제.
- **D3. 노무사 핸드오프 = 명시 seam**: 자격 필요 행위는 outsourcing port로 위임(직접 수행 코드 없음).
- **D4. 입력 = PEO-02 출퇴근 기록부**(단일 입력원). 기록부 스키마 계약 의존.

## 2. Dependencies
- **선행**: PEO-02(PLAN_35) 기록부 · 근로기준법 룰(PEO-01 일부 공유) · StateRepository.
- **게이트**: W0.5 노무사법 법무 검토는 완료됐다. production 노출은 독립 노무 전문가의
  exact-target Ed25519 서명과 trusted reviewer keyring 검증 전까지 차단한다.

## 3. Test Strategy
| 유형 | 대상 |
|---|---|
| Unit | 4대보험·주휴·연장·야간 계산 정확성(법정 케이스·경계) ≥90%, 위반 0 |
| Security | 자동 제출 금지(T3), 노무사 전속 행위 차단, cross-tenant 격리 |
| Integration | 기록부→계산→명세서/초안, 노무사 핸드오프 |
| Readiness | unsigned/untrusted/tampered LAB-01 approval이면 production 노출 차단(release gate) |

## 4. Implementation Phases (TDD)
### Phase 1: 노무 계산 룰엔진 (결정론)
- RED: 4대보험·주휴·연장·야간 계산 케이스. GREEN: `src/domain/services/labor_payroll.py`
### Phase 2: 급여명세서 + 출퇴근기록부 정리
- RED/GREEN: PEO-02 기록부 → 명세서·정리 산출
### Phase 3: 신고서 초안 + 자동제출 금지 강제
- RED: 초안 생성 + R4 자동제출 차단(보안). GREEN: `draft_filing` + 게이트
### Phase 4: 노무사 아웃소싱 핸드오프 seam
- RED/GREEN: 자격 필요 행위 위임(outsourcing port)
### Phase 5: 게이트 + Learn + E2E
- RED: W0.5 readiness 게이트, 전체 루프. GREEN: release gate 연결(완료)

### Phase 6: 계산 정확성 — 5인 분기·휴일·요율 (✅ 구현 2026-07-11, 노출 게이트)
- **구현 GREEN**: `PayrollInput.regular_headcount`(음수거부) + 5인 미만 분기(None→InsufficientInputError, <5→OT/야간/휴일 가산 0, BASE·주휴는 규모무관). §56 휴일 단계가산(8h이내 `holiday_premium`·초과분 +연장배수) + 근로자의날 규모무관 특례. `LaborRateSet`+`long_term_care_rate`·`minimum_wage_hourly`(None→fail-closed) + 장기요양 공제·최저임금 하한. `run_payroll`이 `holiday_calendar`에서 `holiday_dates` 로드→`compute_payslip` 배선(휴일수당 상시 0 버그 회귀차단). migration `0013_lab01_calc_accuracy.sql`(labor_rate_set 2컬럼 ALTER + holiday_calendar 테이블, 전역read/tenant write RLS).
- **RED→GREEN 테스트**: `test/unit/lab01/test_labor_payroll_headcount.py`·`test_labor_payroll_holiday.py`·`test_run_payroll_holiday_wiring.py`·`test/integration/test_labor_rate_schema.py`·`test/readiness/test_lab01_calc_accuracy_gate.py`.
- **⚠️ 노출 게이트**: readiness manifest `lab01_calc_accuracy`(release_claim_allowed=false) — 아래 노무사 사인오프 전 점주 노출 차단. `2026-review-package.json`과 두 seed에는 2026 요율·공휴일·공식 출처·golden vector가 모두 있으나 상태는 `pending_independent_labor_review`이며 운영 적재는 fail-closed다.
- **👤 사인오프 대기**: 직전 1개월 근로자일수÷가동일수와 가동일 과반 override를 쓰는 상시근로자 산정, 장기요양/4대보험 요율·2026 최저임금·§56 휴일단계·근로자의날 특례의 exact target을 독립 노무 전문가가 검토하고 Ed25519로 서명한다. 검토자는 maker와 달라야 한다.

### Phase 7: 주15h 연차·퇴직금 자격 판정 (§9-7, ✅ 구현 2026-07-11, 노출 게이트)
- **구현 GREEN**: `labor_eligibility.determine_eligibility`(주15h는 `weekly_holiday_threshold_hours` 재사용; 연차=주15h∧출근율≥임계, 퇴직금=주15h∧계속근로≥임계). 신규 `EmploymentTenure`·`EligibilityDetermination`(frozen), `StaffProfile/StaffRegistration.hire_date`(None→fail-closed), `LaborRateSet`+`annual_leave_min_attendance_rate`·`severance_min_service_days`. `run_labor_eligibility` use case + `escalate_eligibility_dispute`(LaborerOutsourcingPort.handoff seam). 입력부족→InsufficientInputError('자격없음' 단정 금지).
- **테스트**: `test/unit/domain/test_labor_eligibility.py`(경계 14.9/15.0h·364/365d·79/80%), `test/security/test_labor_eligibility_no_verdict_submit.py`(R4 자동제출 0·handoff만·cross-tenant 격리), `test/readiness/test_lab01_eligibility_exposure_gate.py`.
- **⚠️ 노출 게이트**: readiness `lab01_eligibility_exposure`. **👤 대기**: 출근율 80%·계속근로 365일 임계·주15h 자격기준·점주 노출 가부를 같은 exact-target 독립 검토와 Ed25519 서명으로 승인한다.

### Phase 8: 선제 지급의무 알림 (§9-4, ✅ 구현 2026-07-11, 팀 확정 대기)
- **구현 GREEN**: `payment_obligation.forecast_payment_obligations`(주간 isocalendar 버킷·개근 게이트·`threshold_hours` 재사용·`lead_days` seam) + `payment_obligation_notice.build`(결정론) + `notify_payment_obligations` use case(forecast→builder→NotifyPort.send + StateRepository 완료-스킵 멱등키 `staff_id:iso_week:kind`). 완료 확정 시만 스킵, 상태 미상은 억제 금지(법정 경고 무음 방지). ports.py 무변경(NotifyPort·StateRepository 재사용). (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- **테스트**: `test/unit/lab01/test_payment_obligation_forecast.py`·`test/unit/application/test_notify_payment_obligation.py`·`test_payment_obligation_skip_completed.py`·`test/integration/test_payment_obligation_sweep.py`. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- **⚠️ DRAFT/대기**: `DEFAULT_LEAD_DAYS=2`·의무 범위(현재 주휴만)·완료 상태 공급원 = 팀 확정 + SPEC §9-4 반영. 완료-스킵 실 기록(payment_obligations 테이블/outbox)은 후속 배선. (`payment_obligations` 테이블은 2026-10-07 PLAN_70 Phase 2에서 DROP(migration 0177), 필요하면 0013에서 복원)

## 5. Risk / Rollback
| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| **노무사법 위반** | 중 | **매우 높음** | W0.5 게이트(HARD), maker/checker 코드 강제, 아웃소싱 seam, 자동제출 금지 |
| 계산 오류(법정) | 중 | 높음 | 결정론 룰엔진 + 적대적 검증(세무 패턴) |
| 급여 PII | 높음 | 높음 | PII 매트릭스(PLAN_06)·RLS·at-rest 통제 |
- 롤백: capability seam 독립 롤백. LAB-01 signature/keyring 검증 실패 시 production rule activation은 fail-closed다.

## 6. Progress Tracking
- 도메인 결정론 계산(주휴·연장·야간·휴일·근로자 부담 공제: 국민연금·건강·고용; 산재는 사업주 부담으로 공제 제외)·LaborerOutsourcingPort(R4 자동제출 금지)·영속(0008)·실 어댑터 루프: ✅ GREEN. 신규 테스트: `test/unit/lab01/*`·`test/integration/test_lab01_persistence.py`. Phase별 잔여=알림·web 표면.
- **사람 게이트**: ✅ W0.5 노무사법 법무 검토 완료(2026-06-25). 2026 package·서명 검증·원자 provisioning은 구현됐고, 잔여는 maker와 독립된 노무 전문가의 exact-target Ed25519 서명과 공개키 keyring을 `lab01-trusted-reviewer-keys` secret version에 등록하는 일이다. 에이전트가 대신 승인하지 않는다.

## 7. 상세 설계 (2026-06-25 확정)

> `services/labor_constraints.py`(근로기준법)·`entities/shift.py`(Shift.worked_hours) 재사용. `LAW_REF_OC`(법제처) → `rule_ref` 면책. 계산=MutabilityTier T0 결정론(세무 패턴), 제출=ActionRiskTier R4 금지.

### 7.1 도메인 모델 (신규)
```python
# entities/payroll.py
class PayItem(StrEnum):
    BASE="base"; WEEKLY_HOLIDAY="weekly_holiday"; OVERTIME="overtime"
    NIGHT="night"; HOLIDAY="holiday"

@dataclass(frozen=True)
class PayrollInput:
    staff_id: str; month: str                  # "YYYY-MM"
    ledger: AttendanceLedger                    # PEO-02 입력(단일 입력원)
    wage_type: str; wage_amount: int           # 시급/월급
    rate_set_ref: str                          # 적용 법정값 버전(RULE-DATA)

@dataclass(frozen=True)
class Payslip:                                  # 급여명세서
    staff_id: str; month: str
    items: Mapping[PayItem, int]               # 항목별 지급
    deductions: Mapping[str, int]              # 4대보험·소득세 초안
    gross: int; net: int; rule_ref: str

@dataclass(frozen=True)
class LaborFilingDraft:                         # 신고서 초안(제출 X)
    kind: str; payload_ref: str; status: str = "draft"

@dataclass(frozen=True)
class LaborerHandoff:                           # 자격 필요 행위 위임 marker
    action: str; reason: str                    # 예: "filing_submit","dispute"
```

### 7.2 법정값 = 버전닝 config 테이블 (RULE-DATA, 세무 패턴) ✅확정
- 근로자 부담 공제(국민연금·건강·고용·장기요양)·최저임금·연장/야간/휴일 배수 등은 **`labor_rate_set` RULE-DATA 테이블**에 연도/효력일 버전닝한다. 2026 값과 공휴일은 `2026-review-package.json`에 공식 출처와 함께 존재한다.
- maker/checker 강제: 독립 검토자의 Ed25519 서명이 exact code/data digest와 일치하고 `reviewer_key_id`가 배포 시 고정한 trusted keyring에 있어야 migration job이 원자적으로 `review_status=approved`를 적재한다. **코드는 요율을 참조만** 하며 unsigned/untrusted/tampered 입력은 거부한다.
- `PayrollInput.rate_set_ref`로 어떤 버전을 적용했는지 추적(재현성).

### 7.3 결정론 계산 (`services/labor_payroll.py`)
```
주휴수당(제55조): 주 15h↑ ∧ 개근 → 1일분 유급
연장(제56조): 1일 8h / 주 40h 초과 × 1.5
야간(제56조): 22:00–06:00 × 0.5 가산
휴일: × 1.5
근로자 부담 공제: rate_set × 보수월액 (국민연금·건강·고용; 산재는 사업주 부담으로 공제 제외)
→ 모두 labor_rate_set 버전 참조. 위반 0 보장(적대적 검증, 세무 패턴).
```

### 7.4 포트 전략 — 신규 1개
- `StateRepository`(payroll 엔티티·`labor_rate_set`) 재사용 + **신규 `LaborerOutsourcingPort`**(노무사 핸드오프 — 자격 필요 행위 위임 경계를 포트로 명시).
- R4 자동제출 금지: `draft_filing`은 항상 draft, 제출은 `LaborerOutsourcingPort.handoff()` 경유(직접 제출 코드 없음). 보안테스트가 강제.

### 7.5 확정 결정
- 법정값 **버전닝 config 테이블 + signed independent review** · 신규 포트 **LaborerOutsourcingPort 1개** · 계산 **T0 결정론** · 제출 **R4 금지**(HITL/노무사) · **LAB-01 서명 검증 전 production 비노출**.

## Notes
- 세무(MON-01)와 형제 capability. 동일한 "AI 계산/초안 + 전문가 아웃소싱 + 법무 게이트" 패턴.
- 사용자 결정(2026-06-25): Phase 1 빌드. W0.5는 통과했으며 production 노출은 독립 LAB-01 서명 검증 후다.
