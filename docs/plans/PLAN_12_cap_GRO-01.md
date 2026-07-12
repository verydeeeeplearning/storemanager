# 구현 계획 — PLAN_12 GRO-01 리뷰 자동화

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·02
**Status**: Contract GREEN · draft/publish guard unit tests only · Google adapter/API/persistence wiring pending · **SPEC**: §10.2 · 리서치 v2.0 §3(플랫폼별 격차)

> **플랫폼 격차 (리서치)**: 구글만 공식 자동게시(GBP API). 네이버·카카오·배민은 공식 답글 API 없음 → **초안 생성 + 사람 게시**, 자동게시는 구글 우선.

## 0. Success Criteria
- [ ] 신규 리뷰 수집 → 브랜드 톤(OKF) 반영 답글 초안(L1)
- [ ] 구글: 게시(L2 confirm) 공식 API 자동; 네이버/카카오/배민: 초안만(복붙)
- [ ] 게시 전 사람 승인(L2 유지, 평판 리스크), cross-tenant 0
- [ ] 스크래핑 자동게시 금지(ToS·계정정지 위험)

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Review`·`ReviewReply`(draft·status)·`BrandVoice`(OKF) |
| Application | `DraftReply`·`PublishReply` 유스케이스 |
| Infra | Google Business Profile API(`reviews.list`/`updateReply`, OAuth+승인), 네이버/카카오/배민 수집 어댑터(읽기), notify |

## 2. Dependencies
- PLAN_01(repo·RLS·autonomy L2), PLAN_02(notify), OKF `BrandVoice`
- Google Business Profile API 승인·다점포 location(리서치 §9 잔여)

## 3. Phases
### Phase 1: 리뷰 도메인 + 답글 초안
- RED: `test/unit/gro/test_reply_draft.py` — 리뷰+브랜드톤 → 답글 초안, 톤 일관, 평점별 분기
- GREEN target: 도메인 + `review_draft`(L1, OKF brand-voice)
- Gate: 단위 ≥90%, 톤 반영
### Phase 2: 구글 공식 게시 (L2)
- RED: `test/integration/test_google_publish.py` — GBP `updateReply` 게시, 게시 전 승인(L2), 다점포 location 매핑
- GREEN target: GBP 어댑터 + `review_publish`
- Gate: 승인 없이 게시 불가, cross-tenant 0
### Phase 3: 비공식 플랫폼 초안 + 수집
- RED: `test/integration/test_review_ingest.py` — 네이버/카카오/배민 리뷰 수집(읽기), 초안만 제공(자동게시 경로 부재)
- GREEN target: 수집 어댑터, "복붙 게시" UX 신호
- Gate: 자동게시 tool 부재 정적 검증(ToS)

## 4. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| GBP API 승인 지연 | 중 | 중 | 초안만 우선, 승인 후 자동게시 |
| 비공식 스크래핑 ToS | 중 | 높음 | 자동게시 금지, 초안+사람 |
| 평판 리스크(오답글) | 중 | 높음 | L2 사람 승인 유지 |
Rollback: 게시 자동화 비활성 → 초안만.

## 5. Progress: pure domain/use-case functions GREEN; P1~P3 source ingestion, production API/composition, GBP adapter and live platform activation pending
## 6. Notes: 구글=공식, 나머지=초안. 가치 메시지 정직하게 한정.

---
*PLAN_12 GRO-01 리뷰 · 2026-06-14*
