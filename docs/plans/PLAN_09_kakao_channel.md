# 구현 계획 — PLAN_09 카카오 채널 도입 (WS-2)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·02
**Status**: Partial · consent/template/dispatch policy + sanitizer tests GREEN · Kakao transport/endpoints/photo fetch unimplemented · **SPEC**: §13·§16 · 리서치 v2.0 §N8(카카오 제품 분해)

> Phase 1에서 보류한 카카오를 정식 도입. **카카오는 단일 API가 아님** — 챗봇 Skill(req-res) ≠ 알림톡/친구톡(템플릿 심사) ≠ Event API. `notify_send`에 kakao 어댑터를 추가(채널 추상화 검증).

## 0. Success Criteria
- [ ] 챗봇 Skill: 직원 사진·조회 카카오 경로(모바일웹과 병행)
- [ ] 알림톡/친구톡 템플릿 **심사 통과** → proactive push(마감 알림)·단골 캠페인 활성화
- [ ] 사진 media 외부저장 ToS·개인정보 고지 확정 → `kakao_photo_fetch`
- [ ] 채널 종속 회피: 데이터 자체 서버, 모바일웹 fallback 유지

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `MessageTemplate`·`ConsentState`(수신동의) |
| Application | `SendKakaoNotify`·`PublishCampaign` (NotifyPort 경유) |
| Infra | 카카오 챗봇 Skill 서버(webhook→JSON), 알림톡/친구톡 API 어댑터, `kakao_photo_fetch` |

**Key**: `NotifyPort`에 `channel="kakao"` 어댑터 추가 — capability 코드 무변경(ADR 검증).

## 2. Dependencies
- 카카오 비즈채널 개설·오픈빌더, **알림톡 템플릿 심사 승인**, 사진저장 ToS 법무 확인, 발송 단가 합의(리서치 §9 잔여)

## 3. Phases
### Phase 1: 챗봇 Skill (req-res)
- RED: `test/integration/test_kakao_skill.py` — webhook 수신→JSON 응답, 직원 사진 업로드 경로, 세션·actor 주입(메시지 비파싱)
- GREEN target: 챗봇 Skill 서버 엔드포인트
- Gate: 권한 세션 바인딩(§5.2), 모바일웹과 동등 기능
### Phase 2: 알림톡/친구톡 (proactive)
- RED: `test/integration/test_kakao_alimtalk.py` — 템플릿 발송, 실패 fallback queue, 수신동의·opt-out 존중
- GREEN target: 알림톡(정보성)·친구톡(광고성) 어댑터, `notify_send` kakao 채널
- Gate: 심사 통과 템플릿만 발송, 발송 성공률·fallback
### Phase 3: 사진 fetch + ToS
- RED: `test/integration/test_kakao_photo.py` — media URL 유효기간 내 fetch→Storage(tenant prefix·해시), ToS 준수
- GREEN target: `kakao_photo_fetch`
- Gate: 무결성(해시·서버시각), ToS·개인정보 고지

## 4. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 알림톡 심사 지연/반려 | 중 | 중 | 모바일웹 알림 유지, 템플릿 사전 검토 |
| media URL 만료 | 중 | 중 | 즉시 fetch→자체 저장 |
| 채널 종속 | 중 | 중 | 데이터 자체 서버, 모바일웹 병행 |
Rollback: 카카오 장애 시 모바일웹 채널로 degrade(notify_send 라우팅).

## 5. Progress: P1~P3 not GREEN — callback-based dispatch policy is unit-tested, but chatbot Skill/photo fetch endpoints are absent and `KakaoNotifyDriver.send` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)/`kakao_alimtalk_send` remain fail-closed `NotImplementedError`; channel review/credentials follow implementation
## 6. Notes: NotifyPort 어댑터 추가만으로 흡수 = Phase 1 계약우선 ADR 검증.

---
*PLAN_09 카카오 채널 · 2026-06-14*
