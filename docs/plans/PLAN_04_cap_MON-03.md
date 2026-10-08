# 구현 계획 — PLAN_04 MON-03 지원금 헌터

**My Shop Manager · Capability 수직 슬라이스 (MVP)**

**Status**: ✅ Impl Complete (Phase 1-5 GREEN) + bizinfo 실배선·실 PG 전체 루프·라이브 검증(2026-06-25) · **Started**: 2026-06-14 · **Last Updated**: 2026-06-25
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(기반), PLAN_02(기업마당·notify)
**SPEC**: §9.4 (MON-03) · 운영루프 §6.3 · 리서치 v2.0 §10.1 · **MVP 1순위**(공개 API)

> **2026-10-08 PLAN_70 개정.** 이 문서의 Phase별 체크박스는 착수 시점의 작업 목록입니다. 체크 표시가 구현 상태와 일치하지 않으므로 진척의 기준으로 읽지 않습니다. 구현 상태는 Status 줄과 센서, 코드로 확인합니다. 2026-10-07 PLAN_70 Phase 2에서 지운 코드는 해당 줄에 '제거'로 표시했습니다.

**Required before implementation**
- PLAN_27 Tasks 0-5 contract-green and PLAN_28 authority/readiness contract reflected.
- Any async/outbox/eval/subagent/VFS path in this capability must wait for PLAN_27 Tasks 6-7 contract presence in SPEC/PLAN/ports/tests.
- Production release still waits for PLAN_27 Tasks 0-7 and readiness manifest green.

---

## 0. 개요

### 0.1 Feature Description
기업마당 신규 공고를 cron 수집 → 테넌트 업종·지역·매출 규모로 **매칭/필터링** → 마감 임박도 계산 → **신청서 초안(L1)** + D-7/D-3 알림. **제출은 사람**(자동 제출·자격 확정 금지, T3).

> **회의 반영 보정(2026-06-18, PLAN_27)**: 지원금 정보는 산발적이지만 기업마당 Bizinfo API가 primary source로 존재한다(SPEC §9.4). Phase 1은 **Bizinfo API primary + K-Startup API secondary + 지자체/소진공 crawl supplemental** 구조로 운영한다. crawl은 월 1회 low-confidence 보조 소스이며, API source freshness TTL과 confidence가 기준 미달이면 초안 생성을 막고 degraded-mode 추천만 제공한다.

### 0.2 Success Criteria
- [ ] **자동 제출 0건, 자격 "확정" 0건**(추천까지만) — SPEC §9.4 `MUST`, 진단 §C-4 (침투/회귀 검증)
- [ ] 공고 데이터에 `source_url·공고ID·추출일·confidence` 저장(비정형 LLM 추출 추적) — 진단 §C-2
- [ ] Bizinfo API daily primary, K-Startup API daily secondary, 지자체/소진공 crawl monthly supplemental. source freshness TTL과 confidence 저장, stale beyond TTL 또는 `confidence < threshold` 시 `grant_draft is blocked`
- [ ] 매칭 정확도 telemetry → 업종별 개선 제안(Learn) — SPEC §6.3 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [ ] cross-tenant 매칭/초안 누출 0

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `GrantCatalog`·`ApplicationStatus`(draft·status) 엔티티, 매칭 규칙(업종·지역·매출 VO), 마감임박도 |
| Application | `MatchGrants`·`DraftApplication`·`NotifyDeadline` 유스케이스 (포트) |
| Infrastructure | 기업마당/K-Startup 어댑터(PLAN_02), `grants_catalog`·`grant_applications` repo(RLS, 전역 카탈로그는 tenant_id NULL), cron, notify |

**Key**: `grants_catalog`는 전역 공용 가능(`tenant_id NULL`, RLS `tenant_or_global`), `grant_applications`는 테넌트 소유. 초안 생성은 LLM이나 **제출 경로 자체를 코드에 두지 않음**(T3 구조적 차단).

**PLAN_31 반영 — MON-03 Cron 유형 분류** `[PLAN_31 T11-F5]`

| Cron | 유형 | 동작 | 운영 원칙 |
|---|---|---|---|
| Bizinfo/K-Startup daily 수집 | **Stateful cron** | 이전 수집 timestamp를 checkpoint에 carry → 신규·변경·만료 공고만 delta ingest | 전체 재수집 대신 delta만 처리하여 API 쿼터·중복 적재 방지 |
| 지자체/소진공 monthly supplemental crawl | **Stateless cron** | 매월 독립적으로 전체 crawl 수행(이전 상태 불필요) | 소량·저빈도이므로 checkpoint 불필요 |

> 운영 원칙: 완료된 cron job이 더 이상 필요 없어지면 즉시 삭제한다("다 쓴 cron 삭제"). 비활성 cron이 남으면 불필요한 API 호출·비용·오탐이 발생할 수 있다.

**Source registry**

| Source | Role | Cadence | Fallback |
|---|---|---|---|
| Bizinfo API | primary | daily cron | retry/backoff, stale cache if fresh enough |
| K-Startup API | secondary | daily cron | used when Bizinfo unavailable or category missing |
| 지자체/소진공 crawl | supplemental | monthly crawl | low-confidence, draft requires source warning |

If all sources are stale beyond TTL or `confidence < threshold`, `grant_draft is blocked` and the run returns degraded-mode recommendation only.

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
- [ ] `test/unit/mon/test_grant_match.py`: 업종·지역·매출 규모 적격 판정, 비적격 제외, 마감임박도(D-n) (2026-10-07 PLAN_70에서 제거: 마감 임박 D-7 표시와 임박순 정렬을 하던 `match_grants`와 그 시험. `days_to_deadline` 계산은 남음)
#### GREEN
- [ ] `src/domain/entities/grant.py`, `src/domain/services/grant_match.py`
#### Quality Gate
- [ ] 단위 ≥90%, 도메인 외부 import 0

### Phase 2: 기업마당 수집·정규화·적재
#### RED
- [ ] `test/integration/test_grant_ingest.py`: `grant_api_fetch` → `GrantCatalog` 적재(전역 tenant_id NULL), `source_url·공고ID·추출일` 저장, 중복 공고 idempotent
#### GREEN
- [ ] `src/application/use_cases/ingest_grants.py`(**Bizinfo daily primary + K-Startup daily secondary + 지자체/소진공 monthly supplemental crawl**), 보조 소스 coverage 부족 시 low-confidence 표시
- [ ] (선택) 소스별 수집 subagent가 결과를 `vfs_root/sources/{id}.json`에 기록 → orchestrator reduce 단계에서 교차검증하는 VFS shared workpaper 패턴 적용 검토 `[PLAN_31 T3-F7]`

##### PLAN_31 반영 — 소스유형→OKFSearchResult 기본값 매핑 `[PLAN_31 T5-F4]`
> 각 수집 노드가 `OKFSearchResult`를 구성할 때 아래 기본값을 적용한다. 어휘는 PLAN_28 §7 `allow/sanitize/quarantine/block` 정본.

| Source | source_type | trust_level | injection_policy | stale(TTL 내) |
|---|---|---|---|---|
| Bizinfo API (primary) | `official_api` | `official` | `allow` | `False` |
| K-Startup API (secondary) | `driver_normalized` | `curated` | `allow` | `False` |
| 지자체/소진공 crawl (supplemental) | `driver_normalized` | `curated` 이하 | `sanitize` 또는 `quarantine` | TTL 짧게 설정 |

- crawl 소스는 비정형 HTML 파싱 결과이므로 `injection_policy='sanitize'`를 기본으로 하고, LLM 추출 신뢰도가 threshold 미달이면 `quarantine`으로 강등한다.
- `injection_policy='block'`은 수집 자체를 차단하므로 MON-03에서는 사용하지 않는다(대신 `grant_draft blocked` + degraded-mode 추천으로 처리).

#### Quality Gate
- [ ] 적재·중복방지·메타 저장 통과, API source freshness TTL 준수, 보조 크롤링은 **월 1회**
- [ ] Bizinfo/K-Startup fetch 노드 및 crawl 노드에 **per-source fetch timeout** 설정이 존재하고, timeout 초과 시 `stale cache` 또는 `degraded-mode` 분기가 작동함을 검증 `[PLAN_31 T1-F8]`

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
- [ ] `src/application/use_cases/notify_deadline.py` (2026-10-08 확인: 호출처가 없습니다. PLAN_70 D-03 처리 대상)
#### Quality Gate
- [ ] 알림·T3 침투 테스트 통과 (자동제출 0건)

### Phase 5: Learn + E2E
#### RED
- [ ] `test/e2e/test_mon03_loop.py`: 수집→매칭→초안→알림→(수령 성공/실패 telemetry)→업종별 매칭 개선 propose (telemetry·Learn 구간은 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### GREEN
- [ ] `src/application/use_cases/improve_matching.py`(telemetry → propose_skill, admin 승인) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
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
- P1 도메인:100% P2 수집:100% P3 매칭/초안:100% P4 알림/T3:100% P5 Learn/E2E:100% · **Overall 100%**
  - **2026-10-08 PLAN_70 개정.** P5 Learn 구간의 매칭 학습 use case(`improve_matching`)는 PLAN_70 Phase 2(C5)에서 제거했습니다. 위 비율은 제거 전 상태입니다.

### 구현 노트 (2026-06-19)
- **[2026-06-25] bizinfo 실배선 + 실 PG 전체 루프**: `CredentialInjectingTransport`(crtfcKey 주입, raw secret 미노출) + `composition.ingest_bizinfo_grants`(build_bizinfo_driver→fetch_all→ingest_grants) + 전역 service-role 적재(app role 전역 INSERT 차단 WITH CHECK 회귀) + jsonb 어댑터. 신규: `test_mon03_real_repo.py`·`test_repo_jsonb.py`·`test_bizinfo_ingest_live.py`(gated). **실 기업마당 API→실 PG end-to-end 라이브 검증 통과**.
- **TDD GREEN 29 테스트** (unit/mon 3개 파일 + integration grant_ingest/draft/deadline + security no_auto_submit + e2e mon03_loop). 전체 active suite **209 passed**(2026-06-19 기준).
- **도메인**: `entities/grant.py`(Grant·TenantProfile·ApplicationStatus) + `services/grant_match.py`(적격·D-n·정렬) + `value_objects/grant_source.py`(소스 레지스트리·신선도·degraded) + `events/grant_outcome.py`(telemetry). (이 중 `events/grant_outcome.py` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- **application**: `ingest_grants`(idempotent 전역 적재) · `match_and_draft`(L1 초안·degraded) · `notify_deadline`(D-7/D-3·만료) · `improve_matching`(업종별 propose). 모두 포트에만 의존(app→infra=0). (이 중 `improve_matching` 은 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- **infra**: migration `0005_mon03.sql`(grants_catalog 추적 메타 + external_id UNIQUE) — 로컬 Postgres 검증.
- **T3 구조적 차단**: ApplicationStatus에 submitted/qualified/confirmed 부재 + use case에 submit/confirm callable 부재(보안 침투 `test_no_auto_submit`).
- **연기(비-blocking)**: 실 Bizinfo/K-Startup credential 해석 + crawl 파서 + cron 트리거 + 전역행 service-role 쓰기 배선 = composition root(경계는 seam으로 검증). subagent/VFS reduce(T3-F7)는 PLAN_27 Tasks 6-7 시점.

### Phase 6: 직원수→고용지원금 매칭 축 (✅ 구현 2026-07-11)
- **구현 GREEN**: `TenantProfile.employee_count`(int|None=None, None=미입력 fail-closed 신호) + `Grant.min/max_employee_count`(둘 다 None=제한없음) 하위호환 default. `grant_match.is_eligible`에 직원수 4번째 축 — 공고가 직원수 요건 보유 시 employee_count None→배제(fail-closed), 값 있으면 [min,max] 경계포함 판정. 제한없는 공고는 기존 3축(업종·지역·매출) 보존. `match_grants` 자동반영. (2026-10-07 PLAN_70에서 제거: `match_grants`)
- **RED→GREEN 테스트**: `test/unit/domain/test_grant_match_headcount.py`(구간 내/외·None fail-closed·무제한 회귀)·`test/unit/domain/test_grant_entity_shape.py`. 기존 209 suite 무파손.
- **후속(실효 배선)**: ① 공고 실제 min/max_employee_count = 기업마당 인입 파서에서 직원수 요건 추출 배선 필요(현재 인입측 None 투영). ② `TenantProfile.employee_count` 실입력 = 온보딩 직원수 구간/PEO 데이터에서 profile 하이드레이션 주입(현재 매칭 소비측만 준비). 온보딩 구간은 "5인 경계 걸침 금지" 원칙(2026-07-10 결정).

## 7. Notes
- MVP 1순위 — 기업마당 공개 API로 외부 의존이 "공개 데이터"뿐.
- 가치 메시지는 "탐색·매칭·초안·알림까지"로 정직하게 한정(진단 §C-4).
- 회의 반영(2026-06-17) + 보정(2026-06-18): 기업마당 Bizinfo API는 primary daily source로 활용한다. K-Startup은 daily secondary, 지자체/소진공은 coverage 부족을 보완하는 **월 1회 supplemental crawl**로 감시한다.

---
*내 가게 매니저 · PLAN_04 MON-03 · 2026-06-14*
