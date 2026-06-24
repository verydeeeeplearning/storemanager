# 구현 계획 — PLAN_36 LAB-01 노무 (Labor / Payroll)

**Status**: Proposed (Phase 1 빌드 / ⚠️ **W0.5 법무 게이트 — 파일럿 노출 차단**) · **Started**: 2026-06-25
**Owner**: 태환(AI 계산 경계)+동건(법무 소통) · **출처**: 본사 운영총괄 피드백(노무=세무 패턴), 2026-06-25.

> 충돌 위계: 제품SPEC·TESTING.md > `ports.py` > PLAN_27/28/29 > 본 PLAN. **세무(MON-01)와 동일 패턴·동일 법무 게이트.**

## 0. 개요

### 0.1 Feature Description
출퇴근 기록부(PEO-02)를 입력으로, AI가 **계산·서류 초안**을 만든다. 실제 신고/분쟁/판단 등 **자격·법적책임이 필요한 행위는 노무사에게 아웃소싱**한다(maker(AI 계산)≠checker(노무사)).

**AI가 하는 것(계산/문서화 — 도구):**
- 4대보험료 계산, 주휴수당·연장·야간수당 계산
- 급여명세서 생성, 출퇴근 기록부 정리
- 각종 신고서 **초안** 생성

**노무사가 하는 것(아웃소싱 — 자격/책임):**
- 실제 신고 제출
- 부당해고·임금체불 분쟁, 근로자성 판단 등 판단/대리

### 0.2 ⚠️ 규제 경계 (최우선)
- **노무사법**: "노무사 업무 대행"으로 보이면 위반. 계산기/문서 생성은 허용 영역이나 경계가 모호.
- **게이트(HARD)**: 본 capability는 **`PLAN_25 W0.5` 법무 검토 통과 전 실매장 파일럿 노출 금지.** 코드 빌드는 진행 가능, 출시만 게이트(세무 MON-01과 동일).
- maker/checker 경계를 **코드로 강제**(SPEC §5.1): AI 산출물은 항상 "초안/계산"이며 자동 제출·법적 판정 금지(ActionRiskTier 높음 → HITL/노무사 핸드오프).

### 0.3 Success Criteria
- [ ] 출퇴근 기록부 → 급여/수당 **결정론 계산**(룰엔진, 위반 0 보장)
- [ ] 급여명세서·신고서 **초안** 생성 (자동 제출 금지)
- [ ] 노무사 아웃소싱 **핸드오프 seam**(자격 필요 행위 분리)
- [ ] W0.5 법무 게이트가 readiness/출시 게이트에 반영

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
- **게이트**: W0.5 노무사법 법무 검토(동건). 통과 전 파일럿 비노출.

## 3. Test Strategy
| 유형 | 대상 |
|---|---|
| Unit | 4대보험·주휴·연장·야간 계산 정확성(법정 케이스·경계) ≥90%, 위반 0 |
| Security | 자동 제출 금지(T3), 노무사 전속 행위 차단, cross-tenant 격리 |
| Integration | 기록부→계산→명세서/초안, 노무사 핸드오프 |
| Readiness | W0.5 게이트 미충족 시 파일럿 노출 차단(release gate) |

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
- RED: W0.5 readiness 게이트, 전체 루프. GREEN: release gate 연결

## 5. Risk / Rollback
| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| **노무사법 위반** | 중 | **매우 높음** | W0.5 게이트(HARD), maker/checker 코드 강제, 아웃소싱 seam, 자동제출 금지 |
| 계산 오류(법정) | 중 | 높음 | 결정론 룰엔진 + 적대적 검증(세무 패턴) |
| 급여 PII | 높음 | 높음 | PII 매트릭스(PLAN_06)·RLS·at-rest 통제 |
- 롤백: capability seam 독립 롤백. W0.5 미통과 시 feature flag off.

## 6. Progress Tracking
- Phase 1~5: 0%. **사람 게이트**: W0.5 노무사법 법무 검토(동건) — *파일럿 출시 전 필수*. 4대보험료율 등 법정값 출처 확정.

## Notes
- 세무(MON-01)와 형제 capability. 동일한 "AI 계산/초안 + 전문가 아웃소싱 + 법무 게이트" 패턴.
- 사용자 결정(2026-06-25): Phase 1 빌드. 단 파일럿 노출은 W0.5 통과 후(법적 보호).
