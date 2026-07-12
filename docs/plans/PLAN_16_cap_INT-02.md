# 구현 계획 — PLAN_16 INT-02 POS 수요·인력 예측

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·10(POS)
**Status**: Contract GREEN · deterministic forecast/quality fallback unit-tested · production POS history/read-model wiring pending · **SPEC**: §11.3 · 리서치 v2.0 §4(INT-02)

> 시간대별 매출·메뉴 판매속도·계절 → 피크 인력·발주 타이밍·계절 수요(2~3개월 전) 예측. **POS 데이터 품질에 직접 의존** → 품질 score ≥ 임계일 때만 활성화.

## 0. Success Criteria
- [ ] 피크 인력 추천·발주 타이밍 신호·계절 수요 예측(L2 제안)
- [ ] 출력 → PEO-01(피크)·EXE-02(발주) 입력 연계
- [ ] 데이터 품질 score 미달 시 예측 비활성(저품질 예측 차단)

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Forecast`(type·horizon·value)·`DemandSignal` |
| Application | `ForecastDemand`·`EmitStaffingSignal` 유스케이스 |
| Infra | POS 시계열(PLAN_10), 예측 모델(통계/시계열), telemetry 연계 |

## 2. Phases
### Phase 1: 시계열 준비 & 품질 게이트
- RED: `test/integration/test_forecast_input.py` — POS 시계열 적재, 품질 score, 미달 시 예측 차단
- GREEN target: 시계열 파이프라인, 품질 게이트(PLAN_10 연계)
- Gate: 품질 미달 차단
### Phase 2: 예측 & 연계 신호
- RED: `test/integration/test_forecast.py` — 피크 인력·발주 타이밍·계절 예측(L2), PEO-01·EXE-02 연계 신호
- GREEN target: `forecast_demand`, 신호 발행
- Gate: 예측 산출·연계, 사람 의사결정 입력(L2)

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| POS 부재/저품질 | 중 | 중 | 품질 score 게이트, USER-INPUT |
| 예측 과신 | 중 | 중 | L2 제안형, 신뢰구간 표시 |
Rollback: 예측 비활성 → 과거 추세 표시만.

## 4. Progress: pure forecast rules GREEN; P1~P2 production history pipeline, persistence/API and downstream PEO-01/EXE-02 signal wiring pending
## 5. Notes: POS(PLAN_10) 선행 필수. 품질 게이트가 신뢰성 핵심(진단 §C-7).

---
*PLAN_16 INT-02 예측 · 2026-06-14*
