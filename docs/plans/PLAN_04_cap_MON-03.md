# 구현 계획 — PLAN_04 MON-03 지원금 헌터

**My Shop Manager · Capability 수직 슬라이스 (MVP)**

**Status**: In Progress · **Started**: 2026-06-14 · **Last Updated**: 2026-06-14
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(기반), PLAN_02(기업마당·notify)
**SPEC**: §9.4 (MON-03) · 운영루프 §6.3 · 리서치 v2.0 §10.1 · **MVP 1순위**(공개 API)

---

## 0. 개요

### 0.1 Feature Description
기업마당 신규 공고를 cron 수집 → 테넌트 업종·지역·매출 규모로 **매칭/필터링** → 마감 임박도 계산 → **신청서 초안(L1)** + D-7/D-3 알림. **제출은 사람**(자동 제출·자격 확정 금지, T3).

### 0.2 Success Criteria
- [ ] **자동 제출 0건, 자격 "확정" 0건**(추천까지만) — SPEC §9.4 `MUST`, 진단 §C-4 (침투/회귀 검증)
- [ ] 공고 데이터에 `source_url·공고ID·추출일·confidence` 저장(비정형 LLM 추출 추적) — 진단 §C-2
- [ ] 운영계정 트래픽 한도(10만/일) 내 일배치, 공고 stale 캐시 허용
- [ ] 매칭 정확도 telemetry → 업종별 개선 제안(Learn) — SPEC §6.3
- [ ] cross-tenant 매칭/초안 누출 0

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `GrantCatalog`·`GrantApplication`(draft·status) 엔티티, 매칭 규칙(업종·지역·매출 VO), 마감임박도 |
| Application | `MatchGrants`·`DraftApplication`·`NotifyDeadline` 유스케이스 (포트) |
| Infrastructure | 기업마당/K-Startup 어댑터(PLAN_02), `grants_catalog`·`grant_applications` repo(RLS, 전역 카탈로그는 tenant_id NULL), cron, notify |

**Key**: `grants_catalog`는 전역 공용 가능(`tenant_id NULL`, RLS `tenant_or_global`), `grant_applications`는 테넌트 소유. 초안 생성은 LLM이나 **제출 경로 자체를 코드에 두지 않음**(T3 구조적 차단).

---

## 2. Dependencies
- PLAN_01: repo·RLS(전역행 정책)·audit·autonomy(L1 고정)
- PLAN_02: `grant_api_fetch`(기업마당)·K-Startup·`notify_send`
- 미해결: 기업마당 약관 원문(리서치 §9 잔여)

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Unit | 매칭 규칙(업종/지역/매출 적격), 마감임박도, 초안 템플릿 |
| Integration | 수집→정규화→매칭→초안→알림, 전역/테넌트 RLS |
| Security | **자동 제출 불가**(제출 tool 부재 검증), cross-tenant |

## 4. Implementation Phases

### Phase 1: 지원금 도메인 + 매칭 규칙
#### RED
- [ ] `test/unit/mon/test_grant_match.py`: 업종·지역·매출 규모 적격 판정, 비적격 제외, 마감임박도(D-n)
#### GREEN
- [ ] `src/domain/entities/grant.py`, `src/domain/services/grant_match.py`
#### Quality Gate
- [ ] 단위 ≥90%, 도메인 외부 import 0

### Phase 2: 기업마당 수집·정규화·적재
#### RED
- [ ] `test/integration/test_grant_ingest.py`: `grant_api_fetch` → `GrantCatalog` 적재(전역 tenant_id NULL), `source_url·공고ID·추출일` 저장, 중복 공고 idempotent
#### GREEN
- [ ] `src/application/use_cases/ingest_grants.py`(cron), K-Startup 2차 병합
#### Quality Gate
- [ ] 적재·중복방지·메타 저장 통과, 한도 내 배치

### Phase 3: 매칭 + 신청서 초안 (L1)
#### RED
- [ ] `test/integration/test_grant_draft.py`: 테넌트 프로필 → 매칭 목록 + 초안 생성(`grant_draft`, L1), **제출 tool 호출 불가**, confidence 저장
#### GREEN
- [ ] `src/application/use_cases/match_and_draft.py`(autonomy L1 고정, 강등 없음)
#### Quality Gate
- [ ] 초안까지만, 제출 경로 부재 정적 검증

### Phase 4: 마감 알림 + T3 강제
#### RED
- [ ] `test/integration/test_grant_deadline.py`: D-7/D-3 cron 알림(notify_send), 만료 처리
- [ ] `test/security/test_no_auto_submit.py`: 자동 제출·자격 확정 시도 전부 거부(T3)
#### GREEN
- [ ] `src/application/use_cases/notify_deadline.py`
#### Quality Gate
- [ ] 알림·T3 침투 테스트 통과 (자동제출 0건)

### Phase 5: Learn + E2E
#### RED
- [ ] `test/e2e/test_mon03_loop.py`: 수집→매칭→초안→알림→(수령 성공/실패 telemetry)→업종별 매칭 개선 propose
#### GREEN
- [ ] `src/application/use_cases/improve_matching.py`(telemetry → propose_skill, admin 승인)
#### Quality Gate
- [ ] 운영 루프 닫힘, 개선 propose→approve

---

## 5. Risk / Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 공고 비정형 LLM 추출 오류 | 중 | 중 | source_url·confidence·사람검토, 원문 링크 |
| 기업마당 약관/한도 | 중 | 중 | 약관 확인(잔여), 운영계정·캐시 |
| 자동제출 유혹(스코프 크립) | 저 | 높음 | 제출 tool 자체 부재(구조적), 침투 테스트 |

Rollback: 매칭 자동화 비활성 → 공고 목록 표시만, 수동 매칭.

## 6. Progress Tracking
- P1 도메인:0% P2 수집:0% P3 매칭/초안:0% P4 알림/T3:0% P5 Learn/E2E:0% · **Overall 0%**

## 7. Notes
- MVP 1순위 — 기업마당 공개 API로 외부 의존이 "공개 데이터"뿐.
- 가치 메시지는 "탐색·매칭·초안·알림까지"로 정직하게 한정(진단 §C-4).

---
*내 가게 매니저 · PLAN_04 MON-03 · 2026-06-14*
