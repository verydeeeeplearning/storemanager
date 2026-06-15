# 구현 계획 — PLAN_20 MON-01 세무 보조

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·02
**Status**: Planned · **SPEC**: §9.2 · 리서치 v2.0 §10.3 · **3-Tier 대정부 정책**

> **룰엔진 2-레이어** (계산=코드+룰 데이터 테이블 / 근거=법제처→OKF RuleReference). **T3: 신고·제출 자동화 금지(세무사법)**.

## 0. Success Criteria
- [ ] 월 예상세금 **참고용 추정** + 파킹통장 적립 가이드(L1, 면책)
- [ ] 정확 계산은 세무 SaaS/세무사 연동(T2), **신고·제출 자동화 0건(T3)**
- [ ] 세무사 HITL 검수, **L4 영구 금지**, cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `TaxEstimate`·`ParkingReserve`, 추정 산식(코드)·세율 테이블(`effective_from`) |
| Application | `EstimateTax`·`SuggestReserve` 유스케이스 |
| Infra | 세율 룰 데이터, 법제처(`law_ref_fetch`→OKF RuleReference), (T2) 세무 SaaS/CODEF 연동, 매출(POS/입력) |

## 2. Phases
### Phase 1: 추정 룰 2-레이어
- RED: `test/unit/mon/test_tax_estimate.py` — 부가세·소득세 추정 산식(코드+세율테이블), effective_from 버전, 케이스 표; 법제처 조문은 근거(계산 미사용)
- GREEN: 추정 엔진 + RuleReference 적재
- Gate: 결정적 계산, LLM 추정 금지, 단위 ≥90%
### Phase 2: 세무사 HITL + T3 강제
- RED: `test/security/test_tax_t3.py` — 신고·제출 tool 부재, 세무사 검수 워크플로, 면책 출력
- GREEN: HITL 검수 경로, (T2) 외부 연동 어댑터
- Gate: 자동 신고 0건(침투), L4 거부, 면책 필수

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 세율·법 개정 누락 | 중 | 높음 | 세율 테이블 effective_from·담당자 갱신 |
| 무자격 세무대리 | 저 | 높음 | T3 구조적 금지·세무사 HITL |
| 오추정 오해 | 중 | 중 | "참고용" 면책·세무사 검수 |
Rollback: 추정 비활성 → 일정 리마인더·서류 체크리스트만.

## 4. Progress: P1~P2 0% · Overall 0%
## 5. Notes: C1=자체빌드(추정만). 정확 계산은 buy/전문가. 신고는 절대 자동화 X.

---
*PLAN_20 MON-01 세무 · 2026-06-14*
