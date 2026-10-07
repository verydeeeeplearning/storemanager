# 구현 계획 — PLAN_20 MON-01 세무 보조

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·02
**Status**: Contract GREEN · fail-closed tax review package unit-tested · legal gate and production rule/source/HITL wiring pending · **SPEC**: §9.2 · 리서치 v2.0 §10.3 · **3-Tier 대정부 정책** · 회의 반영(2026-06-17)

> **룰엔진 2-레이어** (계산=코드+룰 데이터 테이블 / 근거=법제처→OKF RuleReference). **T3: 신고·제출 자동화 금지(세무사법)**.
> **회의 반영(2026-06-17) — 합의 아키텍처**: **AI 앞단 처리 → 세무사 뒷단 검수·도장(승인)**. AI는 **계산·초안·참고용 정보 제공에만** 사용하고, 최종 세무신고·제출은 **세무사 HITL 필수**. 인력은 **인소싱(김태환·황동건) + 외부 세무업체 병렬 검토**. 본 capability 착수(Phase 2) 전 **세무사법 법률 검토 게이트** 통과 필수.

## 0. Success Criteria
- [ ] 월 예상세금 **참고용 추정** + 파킹통장 적립 가이드(L1, 면책)
- [ ] 정확 계산은 세무 SaaS/세무사 연동(T2), **신고·제출 자동화 0건(T3)**
- [ ] 세무사 HITL 검수, **L4 영구 금지**, cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `TaxEstimate`·`ParkingReserve`, 추정 산식(코드)·세율 테이블(`effective_from`) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| Application | `EstimateTax`·`SuggestReserve` 유스케이스 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| Infra | 세율 룰 데이터, 법제처(`law_ref_fetch`→OKF RuleReference), (T2) 세무 SaaS/CODEF 연동, 매출(POS/입력) |

## 2. Phases
### Phase 1: 추정 룰 2-레이어
- RED: `test/unit/mon/test_tax_estimate.py` — 부가세·소득세 추정 산식(코드+세율테이블), effective_from 버전, 케이스 표; 법제처 조문은 근거(계산 미사용)
- GREEN target: 추정 엔진 + RuleReference 적재
- Gate: 결정적 계산, LLM 추정 금지, 단위 ≥90%
### Phase 2: 세무사 HITL + T3 강제
- RED: `test/security/test_tax_t3.py` — 신고·제출 tool 부재, 세무사 검수 워크플로, 면책 출력
- GREEN target: HITL 검수 경로, (T2) 외부 연동 어댑터
- Gate: 자동 신고 0건(침투), L4 거부, 면책 필수

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 세율·법 개정 누락 | 중 | 높음 | 세율 테이블 effective_from·담당자 갱신 |
| 무자격 세무대리 | 저 | 높음 | T3 구조적 금지·세무사 HITL |
| 오추정 오해 | 중 | 중 | "참고용" 면책·세무사 검수 |
Rollback: 추정 비활성 → 일정 리마인더·서류 체크리스트만.

## 4. 법률 검토 게이트 (회의 2026-06-17 §2.3, Phase 2 착수 전)
- [ ] **세무사법 준수**: AI 보조 vs. 대리 행위 범위 정의 (법무팀, 2-3주)
- [ ] **삼쩜삼 벤치마킹**: 제휴 세무사 위임 구조 적용 가능성 검증 (김태환, 1주)
- [ ] **데이터 활용 동의**: 세무 위탁 목적 외 분석 활용의 법적 한계 확인 (→ PLAN_06 PII 매트릭스·목적제한)
> 위 3개 미통과 시 MON-01 착수 보류. 추적: [PLAN_24_meeting_20260617.md](./PLAN_24_meeting_20260617.md) §3·§4.

## 5. Progress: pure estimate/review-package rules GREEN; legal approval, versioned tax source, persistence/API, tax-accountant HITL and professional activation pending
## 6. Notes: C1=자체빌드(추정만). 정확 계산은 buy/전문가. 신고는 절대 자동화 X. 파킹통장 적립 가이드는 MON-02(순마진)와 정합(중복 산출 금지, 단일 소스).

---
*PLAN_20 MON-01 세무 · 2026-06-14*
