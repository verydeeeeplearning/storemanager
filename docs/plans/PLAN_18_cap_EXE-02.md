# 구현 계획 — PLAN_18 EXE-02 발주 추천

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·10(POS)·16
**Status**: Contract GREEN · recommendation/cap/kill-switch/rollback rules unit-tested · inventory pipeline/API/supplier executor wiring pending · **SPEC**: §12.3 · 리서치 v2.0 §5(EXE-02)

> 재고·판매속도 → 소진 예상일·발주 타이밍·추천. **정형 루틴은 L4 가능**(MutabilityTier≠T0), 단 금액 cap·rollback 필요.

## 0. Success Criteria
- [ ] 재고 소진 예상일·발주 타이밍 알림, 자동 발주 추천
- [ ] 정형 루틴 L4(autopilot) 후보 — 금액 cap·rollback·예외 에스컬레이션
- [ ] POS 없으면 USER-INPUT, cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Order`(recommended)·`Inventory`·`DepletionForecast` |
| Application | `RecommendOrder`·`AutoOrder`(L4 정형) 유스케이스 |
| Infra | 재고 repo, POS 판매속도(PLAN_10/16), guardrail(PLAN_06) |

## 2. Phases
### Phase 1: 소진 예측 & 발주 추천 (L3)
- RED: `test/unit/exe/test_order_recommend.py` — 재고+판매속도 → 소진 예상일·발주량 추천
- GREEN target: `order_recommend`(L3)
- Gate: 추천 정확, 단위 ≥90%
### Phase 2: 정형 자동 발주 (L4 + guardrail)
- RED: `test/integration/test_auto_order.py` — 정형 루틴 L4 자동, 금액 cap 초과 시 에스컬레이션, rollback/취소 가능
- GREEN target: `AutoOrder`(autonomy L4, MutabilityTier≠T0), guardrail 연계
- Gate: 금액 cap·rollback·kill switch(PLAN_06)

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 과발주(자동) | 중 | 높음 | 금액 cap·rollback·예외 에스컬레이션 |
| POS 부재 | 중 | 중 | USER-INPUT 재고/판매 |
Rollback: L4→L3 강등(추천만), 자동발주 kill switch.

## 4. Progress: pure recommendation/execution callback rules GREEN; P1~P2 production inventory persistence/API, approval/outbox and supplier executor activation pending
## 5. Notes: 유일한 L4 후보(정형). guardrail(PLAN_06) 필수.

---
*PLAN_18 EXE-02 발주 · 2026-06-14*
