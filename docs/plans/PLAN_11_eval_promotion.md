# 구현 계획 — PLAN_11 LangSmith 자동 eval & L3 승급 (WS-4)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·06
**Status**: Planned · **SPEC**: §15 · 진단 §E-5 · PLAN_06 Phase 4 확장

> 개선 루프 자동화. capability별 eval → `propose_autonomy_upgrade` → admin 승인 → `autonomy_set`. **통계 하한·테넌트별·게이밍 방지**(진단 §E-5).

## 0. Success Criteria
- [ ] capability별 eval dataset(도메인별), 자동 계측(채택률·승인률·롤백·무수정률)
- [ ] 임계 충족 시 자동 `propose_autonomy_upgrade` → admin 승인 → `autonomy_set`
- [ ] Tier 0 L4 거부, 테넌트별 격리 승급(전역 일반화 금지)
- [ ] 통계 하한(Wilson)·이상탐지로 게이밍 방지

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `EvalResult`·`PromotionProposal`·`AutonomyLevel` 규칙(통계 하한) |
| Application | `RunCapabilityEval`·`ProposePromotion` 유스케이스 |
| Infra | LangSmith eval/dataset 연계, telemetry 집계, propose→approve 파이프라인 |

## 2. Phases
### Phase 1: eval dataset & 계측
- RED: `test/integration/test_capability_eval.py` — capability별 dataset, 채택률/승인률/롤백/무수정률 집계, 테넌트별 분리
- GREEN: LangSmith eval 연계, telemetry 집계기
- Gate: 메트릭 정확·테넌트 격리
### Phase 2: 자동 승급 제안 (통계 보수화)
- RED: `test/unit/test_promotion_thresholds.py` — L1→L2(채택률 Wilson 하한≥0.9, n≥50), L2→L3(승인률≥0.95+롤백0), Tier 0 L4 거부
- GREEN: `propose_autonomy_upgrade` 자동 생성(임계+하한), 이상탐지
- Gate: 임계·하한·Tier0 거부 통과
### Phase 3: 승인 → autonomy_set
- RED: `test/integration/test_promotion_approve.py` — admin 승인 → `autonomy_set`(tenant,capability), audit, 강등 경로
- GREEN: 승인 파이프라인(propose→approve, 직접쓰기 금지 — 진단 §E-6)
- Gate: 승급/강등·audit·테넌트별

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 게이밍(무성의 승인) | 중 | 중 | 롤백률·무수정률·이상탐지 병행 |
| 작은 표본 | 중 | 중 | Wilson 하한·n 최소 |
| 테넌트 일반화 오류 | 중 | 높음 | (tenant,capability) 격리 승급 |
Rollback: 오작동 capability 즉시 강등(L3→L2)·kill switch.

## 4. Progress: P1~P3 0% · Overall 0%
## 5. Notes: PLAN_06 Phase 4의 Phase 2 확장. 승급은 항상 propose→admin approve(자율 직접쓰기 금지).

---
*PLAN_11 eval & 승급 · 2026-06-14*
