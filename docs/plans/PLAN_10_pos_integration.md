# 구현 계획 — PLAN_10 POS 연동 (WS-3)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·02
**Status**: Partial · mapper/fetch driver (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) + local schema/guard tests GREEN · production webhook/downstream wiring and partner activation pending · **SPEC**: §4.6·§13 · 리서치 v2.0 §10.2

> 토스플레이스 우선 매출 신호 수급. 페이히어 외부 API 없음·OKPOS 미출시 → 토스플레이스부터. POS 데이터가 INT-02 예측·EXE-02 발주·PEO-01 피크·MON-02 판매량을 활성화.

## 0. Success Criteria
- [ ] 토스플레이스 OpenAPI 연동(앱 등록 → Access Key/Secret → 가맹점 권한동의·앱설치 → 웹훅)
- [ ] vendor adapter: `raw_payload`+`normalized_payload`+`source`+`source_row_id`+`business_date`+`idempotency_key`
- [ ] 데이터 품질 score ≥ 임계일 때만 예측/추천 활성화
- [ ] 가맹점별 권한 동의(개인정보·매출 위탁 구조), cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Sale`(정규화)·`PosConnection`·`DataQualityScore` |
| Application | `IngestPos`·`ScorePosQuality` 유스케이스 |
| Infra | 토스플레이스 어댑터(REST+웹훅), `pos_fetch` 구현, vendor adapter 인터페이스 |

**Key**: PLAN_02의 `pos_fetch` stub를 실구현으로 교체. adapter 인터페이스로 다vendor 확장 대비.

## 2. Dependencies
- 토스플레이스 파트너 등록·수수료 합의(리서치 §10.2 잔여 해소), 가맹점 동의 플로우

## 3. Phases
### Phase 1: adapter 인터페이스 & 정규화
- RED: `test/unit/pos/test_tossplace_mapper.py` — 토스플레이스 주문/결제/상품 → `Sale` 정규화, raw 분리 저장, idempotent
- GREEN target: `src/infrastructure/drivers/pos_sales.py` fetch driver/mapper seam (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- Gate: 매퍼·멱등·raw/normalized 분리
### Phase 2: 인증 & 가맹점 권한동의
- RED: `test/integration/test_pos_consent.py` — 앱 설치→가맹점 권한동의→데이터 접근, 미동의 시 0
- GREEN target: Access Key/Secret 관리, 가맹점 연동 플로우
- Gate: 권한동의 없는 매장 접근 차단, 시크릿 안전
### Phase 3: 웹훅 & 품질 score
- RED: `test/integration/test_pos_webhook.py` — 실시간 이벤트 수신·서명검증·replay 방지, 품질 score 산정
- GREEN target: 웹훅 핸들러(outbox 연계), `ScorePosQuality`
- Gate: replay 방지·품질 score, score≥임계 시 예측 on 신호
### Phase 4: 다운스트림 활성화
- RED: `test/integration/test_pos_downstream.py` — POS 신호 → INT-02·EXE-02·PEO-01·MON-02 입력 연계(품질 게이트)
- GREEN target: 신호 라우팅
- Gate: 품질 미달 시 자동 비활성, USER-INPUT fallback

## 4. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 파트너 협상/수수료 | 중 | 중 | USER-INPUT fallback 유지, 다vendor |
| 데이터 의미 vendor 상이 | 중 | 중 | 정규화 계층·품질 score |
| 웹훅 replay | 중 | 중 | 서명검증·idempotency |
Rollback: POS 장애 시 USER-INPUT, 예측/발주 자동 비활성.

## 5. Progress: P1 driver/composition seam and local tests GREEN; P2~P4 partner auth, production webhook/API·worker, downstream routing and live smoke pending
## 6. Notes: pos_fetch stub→실구현 교체. 품질 score 게이트가 예측 신뢰성의 핵심(진단 §C-7).

---
*PLAN_10 POS 연동 · 2026-06-14*
