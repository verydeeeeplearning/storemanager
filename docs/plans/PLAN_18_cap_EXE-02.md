# 구현 계획 — PLAN_18 EXE-02 발주 추천

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·10(POS)·16
**Status**: Contract GREEN · recommendation/cap/kill-switch/rollback rules unit-tested · inventory pipeline/API/supplier executor wiring pending · **SPEC**: §12.3 · 리서치 v2.0 §5(EXE-02)

> 재고·판매속도 → 소진 예상일·발주 타이밍·수량 제안. 실제 supplier 주문은 L4 금지이며 immutable 주문 payload exact A2 승인, 금액 cap, kill switch, provider receipt가 모두 있어야 한다.

## 0. Success Criteria
- [ ] 재고 소진 예상일·발주 타이밍 알림, 자동 발주 추천
- [ ] actual order는 exact A2 승인 — 금액 cap·cancel/compensation·예외 에스컬레이션
- [ ] POS 없으면 USER-INPUT, cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Order`(recommended)·`Inventory`·`DepletionForecast` |
| Application | `RecommendOrder`·`execute_approved_order`(exact A2) 유스케이스 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| Infra | 재고 repo, POS 판매속도(PLAN_10/16), guardrail(PLAN_06) |

## 2. Phases
### Phase 1: 소진 예측 & 발주 추천 (L3)
- RED: `test/unit/exe/test_order_recommend.py` — 재고+판매속도 → 소진 예상일·발주량 추천
- GREEN target: `order_recommend`(L3)
- Gate: 추천 정확, 단위 ≥90%
### Phase 2: 승인 발주 (exact A2 + guardrail)
- RED: `test/integration/test_approved_order.py` — 승인 payload drift/direct auto-order 차단, 금액 cap 초과 시 에스컬레이션, provider receipt와 취소 상태 구분
- GREEN target: `execute_approved_order`를 approval-linked outbox 뒤에만 배선. supplier connector 전에는 runtime/tool/API bind 금지 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- Gate: 금액 cap·rollback·kill switch(PLAN_06)

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 과발주(자동) | 중 | 높음 | 금액 cap·rollback·예외 에스컬레이션 |
| POS 부재 | 중 | 중 | USER-INPUT 재고/판매 |
Rollback: supplier write flag off, 추천/발주서 준비만 유지, 승인 발주 kill switch.

## 4. Progress: pure recommendation/execution callback rules GREEN; P1~P2 production inventory persistence/API, approval/outbox and supplier executor activation pending
## 5. Notes: 추천은 결정적 자동화 가능. 실제 주문은 영구적으로 사건별 exact A2이며 PLAN_06/27 guardrail 필수.

---
*PLAN_18 EXE-02 발주 · 2026-06-14*
