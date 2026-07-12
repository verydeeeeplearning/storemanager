# 구현 계획 — PLAN_13 GRO-02 SNS 콘텐츠

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·02
**Status**: Contract GREEN · draft/schedule/publish guards unit-tested · Instagram adapter/API/persistence wiring pending · **SPEC**: §10.3 · 리서치 v2.0 §3(GRO-02)

> Instagram Graph API로 공식 게시 가능(비즈니스/크리에이터 계정, OAuth, **Meta 앱심사** 선행). Phase 1은 생성까지, 자동게시 Phase 2.

## 0. Success Criteria
- [ ] 인스타 캡션·해시태그·최적 게시시간 생성(L1)
- [ ] 자동 업로드 예약(사진/릴스/캐러셀, Meta 앱심사 후)
- [ ] 브랜드 톤(OKF) 반영, cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `SnsContent`·`PublishSchedule`·`BrandVoice` |
| Application | `GenerateSns`·`SchedulePublish` 유스케이스 |
| Infra | Instagram Graph API(content publishing, OAuth, `instagram_content_publish` 권한), 미디어 처리 |

## 2. Dependencies
- Meta Facebook 앱 생성·**앱심사**(`instagram_content_publish`), 비즈니스 계정 연결(리서치 §9 잔여)
- PLAN_01, OKF `BrandVoice`

## 3. Phases
### Phase 1: 콘텐츠 생성 (L1)
- RED: `test/unit/gro/test_sns_generate.py` — 메뉴/이벤트+톤 → 캡션·해시태그·게시시간
- GREEN target: `sns_generate`(L1)
- Gate: 톤 반영, 단위 ≥90%
### Phase 2: 게시 예약 (앱심사 후)
- RED: `test/integration/test_ig_publish.py` — 미디어 업로드 컨테이너→게시, 예약, 권한·rate limit
- GREEN target: IG Graph 어댑터(사진/릴스/캐러셀)
- Gate: 앱심사 권한 확인, 예약 정확

## 4. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| Meta 앱심사 지연/반려 | 중 | 중 | 생성만 우선, 심사 병행 |
| 미디어 포맷 제약 | 중 | 저 | 포맷 검증·전처리 |
Rollback: 게시 비활성 → 생성·수동 업로드.

## 5. Progress: pure domain/use-case functions GREEN; P1~P2 production API/composition, media handling, Instagram adapter and Meta activation pending
## 6. Notes: 공식 게시 가능하나 Meta 앱심사가 게이트.

---
*PLAN_13 GRO-02 SNS · 2026-06-14*
