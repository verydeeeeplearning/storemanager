# 구현 계획 — PLAN_21 PEO-02 노무 계산기

> **Superseded historical plan.** PEO-02 current authority is `PLAN_35` attendance; labor/payroll scope moved to LAB-01 `PLAN_36`. Do not use this file as active backlog.

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·05
**Status**: Superseded by PLAN_35/36 · **SPEC**: §8.3 · 리서치 v2.0 §10.3 · MutabilityTier T0 룰엔진

> 아래 RED/GREEN·progress는 폐기 전 역사적 목표이며 현재 구현 상태로 집계하지 않는다.

> 확정 Shift → 주휴·연장·야간 수당 + 4대보험 **결정적 계산**. **룰엔진 2-레이어**(코드+요율테이블 / 법제처 근거). **L4 영구 금지**(오계산=법적 책임).
> **회의 반영(2026-06-17) — 합의 아키텍처(세무와 대칭)**: 노무도 **AI 앞단 처리 → 노무사 뒷단 검수·도장(승인)**. 에이전트는 "계산기"가 아니라 **앞단 업무(intake·자료 정리·결정적 계산·초안·검수 패키지 구성)의 수행 주체**다. 단순 수당·4대보험은 룰엔진(결정적)으로 닫히고, **근로계약·징계·복잡 4대보험 등 고위험 노무 판단은 앞단(자료 정리·초안·체크리스트)만 구성해 노무사 HITL로 핸드오프**한다(검수·도장은 노무사 전담). SPEC §8.3·§16.6.

## 0. Success Criteria
- [ ] 주휴·연장·야간 수당 + 4대보험 산출(결정적, LLM 추정 금지)
- [ ] 요율(2026 국민연금 9.5%·건강 7.19% 등) 테이블 `effective_from` 버전관리
- [ ] 조회·표시만(L1), 면책 필수, **L4 영구 금지**, cross-tenant 0
- [ ] **고위험 노무 사안**: 앞단 산출물을 **노무사 검수 패키지**로 묶어 **노무사 HITL 검수·도장 후 확정**(자동 확정 0건)

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `LaborCalc`·수당 산식(코드)·요율 테이블(`effective_from`) |
| Application | `CalcLabor` 유스케이스 |
| Infra | 요율 룰 데이터, 법제처(`law_ref_fetch`→OKF RuleReference), 확정 Shift(PLAN_05) |

## 2. Phases
### Phase 1: 수당·4대보험 결정적 계산
- RED: `test/unit/peo/test_labor_calc.py` — 주휴/연장/야간/4대보험 케이스 표 전수, 요율 테이블 버전별, 경계값
- GREEN: `labor_calc`(코드+요율테이블), RuleReference 적재(근거)
- Gate: 결정적·LLM 금지, 단위 ≥90%, 요율 버전관리
### Phase 2: 면책 + 룰엔진 실패 처리
- RED: `test/integration/test_labor_disclaimer.py` — 모든 출력 면책, 룰 입력 부족 시 사람 요청(LLM 대체 금지), L4 거부
- GREEN: 면책·degrade 경로(SPEC §14.2)
- Gate: 면책 필수, L4 영구 거부, 룰 실패 시 사람 검토 요청
### Phase 3: 고위험 노무 → 노무사 HITL 핸드오프 (회의 합의 2026-06-17, 세무 PLAN_20 Phase 2와 대칭)
- RED: `test/security/test_labor_hitl.py` — 고위험 노무 사안 자동 확정 부재, 노무사 검수 패키지 구성·HITL 검수 경로, 임금 지급 확정 자동화 0건
- GREEN: 노무사 검수 패키지 빌더 + HITL 검수·도장 경로(앞단=에이전트 / 뒷단=노무사)
- Gate: 고위험 자동 확정 0건, 검수 패키지 완전성, 노무사 도장 전 미확정

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 오계산 법적 책임 | 저 | 높음 | 케이스 표 전수·결정적·면책·L1 |
| 요율 개정 누락 | 중 | 높음 | 요율 테이블 effective_from·담당자 갱신 |
| 고위험 노무 무자격 판단 | 저 | 높음 | 앞단만 에이전트·뒷단 노무사 HITL 검수·도장(자동 확정 금지) |
Rollback: 계산 비활성 → 입력 데이터 표시만.

## 4. Progress: P1~P3 0% · Overall 0%
## 5. Notes: PEO-01(제약 체크)의 후속(급여 계산). C1=자체빌드, 요율 운영 부담 인지.

---
*PLAN_21 PEO-02 노무 · 2026-06-14*
