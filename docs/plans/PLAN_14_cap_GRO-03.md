# 구현 계획 — PLAN_14 GRO-03 단골 캠페인

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·09(카카오)
**Status**: Contract GREEN · segmentation/campaign guards unit-tested · customer persistence/API and Kakao sender wiring pending · **SPEC**: §10.4 · 리서치 v2.0 §3(GRO-03)

> 단골 카카오 친구톡 캠페인 preview. 발송채널=카카오 친구톡(WS-2/PLAN_09 후), 고객 데이터 **수집 동의 필수**(개인정보보호법). 실제 발송은 캠페인별 immutable audience+payload exact A1 승인 뒤 approval-linked outbox로만 가능하며 무승인 자동발송은 금지한다.

## 0. Success Criteria
- [ ] 단골 세그먼트(방문이력) → 캠페인 preview → exact A1 승인 → outbox 발송
- [ ] 고객 연락처 **수집 동의** + opt-out 존중(개인정보보호법)
- [ ] 친구톡 템플릿 심사 통과분만 발송, cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Customer`(동의상태)·`Campaign`·`Segment` |
| Application | `BuildSegment`·`RunCampaign` 유스케이스 |
| Infra | 친구톡 어댑터(PLAN_09), 고객 repo(RLS·PII 분류), notify |

## 2. Dependencies
- PLAN_09 친구톡(템플릿 심사), PLAN_01·06(PII Data Classification — 고객 데이터 민감)
- 고객 동의 수집 UX

## 3. Phases
### Phase 1: 고객 동의 & 세그먼트
- RED: `test/integration/test_customer_consent.py` — 동의 없는 고객 캠페인 제외, opt-out 즉시 반영, PII 분류 적용
- GREEN target: `Customer`(동의), `BuildSegment`
- Gate: 동의·opt-out·PII 정책(PLAN_06) 통과
### Phase 2: 캠페인 발송 (campaign별 exact A1)
- RED: `test/integration/test_campaign.py` — 친구톡 발송(심사 템플릿), immutable audience/payload exact A1, 무승인 direct dispatch 금지, 야간발송 금지(guardrail), 빈도 cap
- GREEN target: `crm_campaign`+친구톡, autonomy L3
- Gate: guardrail(야간·빈도·kill switch, PLAN_06) 적용

## 4. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 개인정보 동의 미흡 | 중 | 높음 | 동의 필수·opt-out·PII 분류 |
| 친구톡 심사/단가 | 중 | 중 | 정보성 알림톡 대안, 빈도 cap |
| 과발송 평판 | 중 | 중 | 빈도 cap·야간금지·캠페인별 A1 사전승인 |
Rollback: 자동 발송 비활성 → 사람 승인 후 발송.

## 5. Progress: pure domain/use-case functions GREEN; P1~P2 customer data pipeline, production API/composition and Kakao transport/activation pending
## 6. Notes: 고객 PII가 민감 — PLAN_06 Data Classification 강결합.

---
*PLAN_14 GRO-03 단골 · 2026-06-14*
