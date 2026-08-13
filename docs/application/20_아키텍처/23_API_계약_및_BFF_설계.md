# API 계약 및 BFF 설계

> 원칙: 앱은 FastAPI를 직접 호출한다(기존 Expo 방식 유지). 웹은 기존 BFF(Next.js route) 경유. 신규 API는 온보딩 bounded context에 한정한다.

---

## 1. 공통 규약

| 항목 | 규약 | 근거 |
|---|---|---|
| 인증 | `Authorization: Bearer <Supabase JWT>` — 기존 `supabase_jwt.py` 검증 경로 | GIT_REPO §9.1 |
| 테넌트 스코프 | JWT `app_metadata`의 tenant + RLS. 온보딩 초기 구간은 user-scope (아래 §2 주석) | GIT_REPO §9.2 |
| 멱등성 | 모든 쓰기 POST에 `Idempotency-Key` 헤더 요구. 서버는 (user, key) 단위 결과 재반환 | 기존 outbox/nonce 철학 승계 |
| 오류 모델 | `{ error: { code, message, retryable: bool, state?: <현재 상태> } }` — 상태머신 위반은 409 + 현재 상태 반환 | 클라이언트가 상태 재동기화 |
| 페이징 | cursor 기반 | 기존 관행 |
| 버저닝 | `/v1` 유지 | 기존 관행 |

## 2. 신규: 온보딩 API [설계 제안]

### 2.1 가입·Trial (Phase 1)

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/v1/onboarding/workspaces/provisional` | Provisional Workspace 생성 (`WORKSPACE_TRIAL`). OAuth 가입 직후 1회. user-scope |
| GET | `/v1/onboarding/status` | 온보딩 전체 상태: `{ phase, workspace_state, dday_at, identity, items[] }` — 앱 진입 분기의 단일 소스 |
| GET | `/v1/me/entitlements` | 업장별 기능 게이트 매트릭스 (`21` §3.1) |

- `dday_at` 계산 기준: **`account_created_at` 기준 KST 일자 +14일 [C1 확정]** — 서버 설정값으로 외부화하고 응답에 절대시각으로만 내려준다(클라이언트 계산 금지).
- D-day 도달 시 서버가 `workspace_state = VERIFICATION_REQUIRED`로 전이. **데이터 삭제·이전은 하지 않는다** (rev2 보수적 처리).
- **[L3]** TRIAL tenant 생성 시 서버가 Supabase `app_metadata.tenant`를 갱신하고 응답에 `requires_token_refresh: true`를 반환 — 클라이언트는 세션 토큰 갱신 후 tenant-scope API를 호출한다. G1에서 **신규 그룹 생성/전환** 시에도 동일 규칙(TRIAL 승격은 동일 tenant id라 갱신 불필요).
- **[L4]** D-day 전이는 이중 메커니즘 [설계 제안]: (1) **lazy 평가** — `status`/entitlements 계산 시 `now ≥ dday_at`이면 전이 확정(클라이언트 시계 불신), (2) **일일 배치** — 기존 Cloud Scheduler tick 경로 재사용으로 미접속 사용자 전이·D-13 알림 발송 처리 [C2].

### 2.2 본인인증 (IDENTITY)

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/v1/onboarding/identity/sessions` | PASS 세션 시작 → `{ session_id, provider_url }` |
| POST | `/v1/onboarding/identity/sessions/{id}/callback` | 인증기관 서버 콜백 (서버 간). CI/DI 수신·저장은 서버만 |
| GET | `/v1/onboarding/identity/sessions/{id}` | `IDENTITY_PENDING / VERIFIED / FAILED` + 실패 원인 코드 |

- 성공 시 `LegalHolder`(사용자 본인) upsert. CI는 암호화 저장, 주민등록번호 원문 비보관 (`51` §2).
- 명의자 독립 세션도 동일 API를 동의 웹에서 사용한다 (동의 토큰 컨텍스트 하에).
- **[L2]** `/callback`은 사용자 JWT가 아닌 **서버 간 인증**으로 보호한다 [설계 제안]: 인증기관 전문 서명 검증(HMAC/전자서명) + timestamp·nonce 재전송 방지 + 발신 IP allowlist. 세션 대조는 서버 보관 `session_id` ↔ 기관 거래번호 매핑으로 수행하며, 콜백 payload의 CI/DI는 이 경로에서만 수신한다.

### 2.3 사업체 인증·업장 Item (BIZ_VERIFY/PROOF/CLAIM) — [확정 2026-08-09]

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/v1/onboarding/groups` | **[S5]** Account Group 생성 또는 기존 그룹 선택 → tenant 확정 + 요청자 Membership 생성. **PASS 성공 직후·사업체 인증 이전**에 통과하므로 모든 Item이 그룹 컨텍스트를 갖는다. 기본안: 가입 시 만든 TRIAL tenant를 그룹으로 **승격**(추가 그룹은 신규 생성) **[M3 · 설계 제안]**. rev3 흐름도는 이 단계(그룹 생성/선택 노드)를 삭제하고 `등록할 업장 복수 선택` → `목록 외 업장을 추가하는가?`로 직결한다 — 엔드포인트 존치 여부 **`[C8 · R5 결정 대기 — 확정 전 현행 유지]`** |
| POST | `/v1/onboarding/business-verifications` | **사업체 인증 (신규 · 확정 주 경로).** body: `{ mode: NUMBER\|DOC, biz_no?, opened_on?, trade_name?, address?, doc_ref? }` — `NUMBER`=사업자등록번호+개업년월일 직접 입력(+지도 검색용 상호·주소 — **아래 §2.3.1**), `DOC`=업로드한 등록증 이미지(`doc_ref`)에서 OCR로 동일 필드 추출. 두 경로 모두 **국세청 진위·상태 확인**으로 수렴 → `{ verification_id, state, valid, holder_name_match, biz_no_masked, biz_status, echo: { trade_name, address } }` |
| GET | `/v1/onboarding/business-verifications/{id}` | 진위확인 상태 조회 (`BIZ_VERIFY_PENDING/VERIFIED/MISMATCH/INACTIVE/RETRYABLE`) + OCR 추출값(경로 B는 사용자 수정 가능) |
| POST | `/v1/onboarding/registration-items` | 인증된 사업체들로 Item 일괄 생성. body: `[{ business_verification_id, unit?, holder_contact? }]` → 업장별 독립 Item. `claim_type(OWN\|OTHER)`은 진위확인의 `holder_name_match`로 **서버가 결정** (사용자 입력 아님) **[S3]** |
| GET | `/v1/onboarding/registration-items` | Item 목록 + 상태 (progress 보드 데이터) + 자동 검색된 지도 후보 |
| POST | `/v1/onboarding/registration-items/{id}/proof` | 증빙 보완 제출 (재촬영·추가 서류) → `PROOF_PENDING`. 주 경로가 실패했거나 수동 검토로 넘어간 Item용 |
| POST | `/v1/onboarding/registration-items/{id}/map-candidates` | 지도 후보 검색. **Item이 Ready가 되면 서버가 자동 1회 실행**하므로 클라이언트는 재검색(사용자가 식별정보를 보완한 경우)에만 호출한다 → `{ candidates[], match_state }` |
| POST | `/v1/onboarding/registration-items/{id}/map-search` | **지도 오버레이 직접 검색 (신규).** body: `{ query?, viewport?, place_ref? }` — 사용자가 지도를 움직이며 상호·주소로 검색하거나 핀을 직접 고른 결과를 후보로 승격 → `{ candidates[] }` |
| POST | `/v1/onboarding/registration-items/{id}/map-confirm` | 사용자가 후보 확정 → `MATCH_CONFIRMED` (충돌 검사 트리거) |
| POST | `/v1/onboarding/registration-items/{id}/map-review` | 반복 실패 시 수동 검토 요청 → `MATCH_MANUAL_REVIEW` `[rev3 미표기 · 구현 판단 필요 — C9/R9]` |
| POST | `/v1/onboarding/registration-items/{id}/commit` | 업장별 등록 Commit — **Store·Claim 저장**(Membership scope는 rev3에서 저장 대상에서 제외 [C11]; fail-closed 원칙은 유지 [R7]). 실패 시 해당 Item만 `FAILED_RETRYABLE` — 부분 성공/실패 분기는 rev3 흐름도에서 삭제됨(Commit→`STORE_CLAIM_ACTIVE` 직결) `[rev3 미표기 · 구현 판단 필요 · R10]` |
| POST | `/v1/onboarding/registration-items/{id}/retry` | 재시도 (횟수 제한 [정책 미결]) — 재시도 대상인 부분 실패 상태 자체가 rev3 미표기 `[R10]` |
| GET | `/v1/onboarding/businesses` | **[보조 · opt-in]** 명의 사업체 목록 조회 adapter. 확정 절차의 필수 경로가 아니며, 계약·법무가 통과한 경우에만 활성화되어 `business-verifications` 입력을 **프리필**하는 용도로만 쓴다. 비활성/실패는 온보딩을 막지 않는다 |

서버 내부 규칙:

- **[S5]** Item 생성은 그룹 컨텍스트 필수 — 그룹 미확정 상태의 `registration-items` 호출은 409 `GROUP_REQUIRED` (암묵 생성 없음, `31` flowchart G1과 1:1 대응).
- **[S3 · 확정 반영]** `claim_type`은 진위확인 결과로 결정한다: **대표자성명 = PASS 명의 → `OWN`**, **불일치 → `OTHER`**(명의자 동의 경로). 사용자의 `claims_own` 자기신고 입력은 받지 않는다 — rev3 분기 "현재 PASS 사용자 명의인가?"[C6: rev2 "…주장?"에서 텍스트 변경 — 자기신고 프레이밍→사실 판정 프레이밍]도 **주장이 아니라 대조 결과**로 자동 판정되므로 규칙 4(자기신고 확정 금지)가 API 계약 수준에서 강제된다. **로직 변경 없음**(source=LIST→OWN 강제, MANUAL→분기 규칙 유지).
- **[확정]** 경로 A(`NUMBER`)와 경로 B(`DOC`)는 **같은 검증기**를 지난다. 차이는 입력 수단뿐이며, 경로 B는 OCR 추출값을 사용자가 확인·수정한 뒤 검증에 넘긴다(OCR 오독이 반려로 직결되지 않게).
- **[확정]** `map-candidates` 자동 실행 정책: **주소가 있으면 주소검색 우선 → 후보 0개·저신뢰 시 상호검색 병용**, 주소가 없으면 상호검색 단독. 입력 출처는 §2.3.1 참조(진위확인 응답이 아니다). 결과는 `MATCH_SUGGESTED`로 저장하며 **자동 확정하지 않는다** (ADR-05).
- 등록증 이미지는 `DOC` 모드의 입력이므로 업로드 검증(매직바이트·정화)과 보존기간 정책(`51` §2, [정책 미결 #10])이 그대로 적용된다.
- 본인 명의 Item도 자기신고만으로 확정 금지 → `HolderStoreProof` 검증 통과(`PROOF_VERIFIED`) 필수 (rev2). 확정 절차에서 그 근거는 `method=NTS_VERIFY`(경로 A) 또는 `DOC_OCR`(경로 B)이다.
- Commit은 `CLAIM_CONFLICT` 검사 후 트랜잭션으로 수행. 충돌 시 **관리주체 변경 및 매장 Identity 신규생성 플로우로 유도**(rev3 결정 — `9번은 신규 생성으로 해결` [C10]), 나머지 Item은 계속 진행. 기존 Claim 보유자 통지·이의제기 절차는 **미결 [R6]**.

#### 2.3.1 지도 검색 입력의 출처 — 국세청 진위확인은 상호·주소를 돌려주지 않는다 ⚠

국세청 `사업자등록정보 진위확인` API의 계약은 다음과 같다.

| 구분 | 필드 |
|---|---|
| 필수 입력 | `b_no`(사업자번호) · `start_dt`(개업일자) · `p_nm`(대표자성명) |
| **선택 입력 (대조용)** | `b_nm`(상호) · `b_adr`(사업장 주소) · `b_sector`(업태) · `b_type`(종목) |
| 응답 | `valid`(01 일치 / 02 불일치) · `valid_msg` · `request_param`(입력 에코) · `status`(`b_stt` 계속/휴업/폐업 등) |

**상호·주소는 조회 결과가 아니라 대조 입력이다.** 따라서 지도 자동 검색의 입력은 진위확인 응답에서 나올 수 없고, 경로별로 출처가 다르다.

| 경로 | 상호·주소 출처 | 진위확인에서의 역할 |
|---|---|---|
| **A (번호+개업년월일)** | **사용자 입력** — 상호는 필수, 주소는 선택 | 같은 값을 `b_nm`·`b_adr` 선택 입력으로 함께 전송 → **대조 항목이 늘어 `valid` 판정이 더 엄격해진다** (추가 입력이 검증 강도로 환원됨) |
| **B (등록증 사진)** | **OCR 추출값**(사용자가 확인·수정) | 동일 — 추출된 상호·주소를 대조 입력으로 전송 |

> **[D8-e · 확정 필요]** D8 원문의 경로 A 입력은 "사업자 번호 + 개업년월일" 2개였다. 위 계약상 그 2개만으로는 D8 3번(자동 지도검색)의 입력이 존재하지 않으므로 **상호 1필드를 추가**했다. 대안은 (a) 경로 A만 지도 오버레이 직접 검색으로 시작(→"자동으로"가 경로 A에서 성립하지 않음), (b) 상용 사업자정보 API 도입(→계약·법무 리스크가 필수 경로에 복귀, ADR-06 기각 사유에 저촉). 상호 추가가 이탈폭이 가장 작고 검증 강도까지 올리므로 채택했으나, **원문을 넘어선 입력이므로 사용자 확정이 필요하다** (`71` D8-e).

### 2.4 동의·Grant (CONSENT/GRANT)

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/v1/consents` | 동의 요청 생성+발송 (Outbox 경유). body: `item_id, scope` — 대상 Group·업장(사업자등록 기준)·명의자 연락처는 item에서 파생해 표시 **[S1: 수락 시점에 Store 미존재이므로 대상은 Item 기준]** → `CONSENT_REQUESTED` |
| POST | `/v1/consents/{id}/resend` | 재발송 → `PENDING` 복귀 (rate limit, 만료 정책 [정책 미결]) |
| GET | `/v1/consents/by-token/{token}` | **명의자 웹 플로우 진입**: 요청자·대상 Group/Store·scope 표시용 (개인정보 최소 노출) |
| POST | `/v1/consents/by-token/{token}/accept` | 명의자 수락 — 전제: 명의자 세션 `IDENTITY_VERIFIED` + 외부 명의 관계 `PROOF_VERIFIED` → `ConsentGrant ACTIVE` |
| POST | `/v1/consents/by-token/{token}/reject` | 거절 → 해당 Item 제외, 나머지 Item 계속 |
| POST | `/v1/grants/{id}/revoke` | 철회 — Membership/Store scope 권한 회수 + 감사 이력 보존 (rev2) |
| GET | `/v1/grants` | 내가 준/받은 Grant 목록 (설정 화면) |

- 동의 토큰: 단회성·만료부 서명 토큰. 수락은 토큰만으로 불가하며 **명의자 본인 PASS + 관계 증명**이 결합되어야 한다 (rev2 "외부 명의자 PASS 후에도 Holder–Store Proof 필수").
- 수락/거절/철회는 `Approval Receipt`형 감사 이벤트로 기록 (기존 감사 계약 재사용).
- **[S1]** Grant의 `target_store_id`는 수락 시점에 NULL(Store 미존재)이며, 해당 Item의 Commit 성공 시 backfill된다. 잠금 해제 평가는 backfill과 무관하게 Item 참조로 수행한다 (`21` §3.1 1단).

## 3. 기존 API 연계 (앱이 소비)

| 기능 | 기존 API (GIT_REPO §10 확인) | 앱 소비 방식 |
|---|---|---|
| F01 브리핑 | manager briefing, dashboard projection | (owner)/today. 결정 카드 + 승인 액션 |
| 승인 | approval decision | DecisionCard 버튼 → 기존 nonce 계약 준수 |
| F02 관제 | manual check, staff task, upload | (staff)/checklist — 기존 mobile 로직 이전 |
| F03 근무표 | schedules, shifts, vacancies | owner: 초안 확인·확정 승인 / staff: 조회·공석 응답 |
| F04 근태 | attendance, payslip, labor close | staff: 출퇴근(오프라인 큐) / owner: 요약·정정 승인 |
| F05 마진 | finance margins | owner/store 탭 — **게이트 대상 (기능 5+)** |
| F06~F10 | grants, customer case, incident, campaign… | Phase 상 후순위. 게이트 대상 |

주의: 기존 46 Next route는 **웹 세션 전용 BFF**이므로 앱은 사용하지 않는다. 앱↔FastAPI 직행이 기존 Expo 패턴이다.

## 4. 실시간성 전략

| 요구 | 방식 |
|---|---|
| 온보딩 progress | 폴링(5s, 화면 활성 시) + 상태 변경 푸시로 invalidate. WebSocket은 도입하지 않음(온보딩은 저빈도) [설계 제안] |
| 동의 수락 통지 | Outbox → 푸시 |
| 브리핑 갱신 | 포그라운드 진입 시 refetch + 긴급 카드는 푸시 |

## 5. OpenAPI·계약 관리

- 신규 라우터도 기존 `scripts/`의 OpenAPI 생성·drift check 대상에 포함한다.
- 앱은 생성된 TS 클라이언트를 사용 — 웹(`web/lib`)과 타입 공유를 위해 pnpm workspace에 `packages/api-client` 신설을 권장 [설계 제안].

## 6. 상태 코드 매핑 (요약)

| 상황 | HTTP | error.code |
|---|---|---|
| 상태머신 위반 (예: PROOF 전 commit) | 409 | `INVALID_STATE_TRANSITION` |
| 게이트 미충족 기능 호출 | 403 | `FEATURE_LOCKED` (+ 필요한 state 명시) |
| 외부 조회 일시 실패 (진위확인·지도) | 503 | `BIZ_VERIFY_RETRYABLE` · `MAP_SEARCH_RETRYABLE` — retryable=true |
| 사업자번호·개업년월일 불일치 | 422 | `BIZ_VERIFY_MISMATCH` (+ 어느 필드가 어긋났는지 hint, 원문 미노출) |
| 대표자성명 불일치 (타 명의) | 200 | 오류 아님 — `claim_type=OTHER`로 진행 (동의 경로 안내) |
| 휴업·폐업 사업자 | 422 | `BIZ_VERIFY_INACTIVE` (+ 국세청 상태값) |
| OCR 추출 실패 (경로 B) | 422 | `DOC_OCR_UNREADABLE` — 재촬영 또는 경로 A 전환 안내 |
| 중복 Claim | 409 | `CLAIM_CONFLICT` (관리주체 변경·매장 Identity 신규생성 플로우로 유도 — 구 `CLAIM_CONFLICT_HOLD`/HOLD 상태는 rev3에서 신규 생성으로 대체 [C10]; 기존 보유자 통지·이의제기 미결 [R6]) |
| 그룹 미확정 상태의 Item 생성 [S5] | 409 | `GROUP_REQUIRED` |
| 동의 토큰 만료 | 410 | `CONSENT_EXPIRED` |
| 멱등 재요청 | 200 | (원 결과 재반환) |
