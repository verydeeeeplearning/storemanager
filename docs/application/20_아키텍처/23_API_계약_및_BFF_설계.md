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

> ## 🔴 [D10 확정 2026-08-16] — 온보딩 API에서 **인증 표면이 전부 사라졌다**
>
> `identity`(PASS) · `business-verifications`(진위확인) · `registration-items` · `consents`가
> 삭제되고, **`stores`(매장 등록)** 와 **`billing`(결제)** 가 그 자리를 대신한다.
> 지도 매칭은 인증이 아니라 매장 등록 소관이라 **그대로 유지**된다.
> 근거 [`71` D10](../70_미결사항/71_정책_결정_대기목록.md) · 계획 [`PLAN_48`](../../plans/PLAN_48_verification_removal.md).

### 2.1 가입·Trial (Phase 1)

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/v1/onboarding/workspaces/provisional` | Provisional Workspace 생성 (`WORKSPACE_TRIAL`). OAuth 가입 직후 1회. user-scope |
| GET | `/v1/onboarding/status` | 온보딩 전체 상태: `{ phase, workspace_state, dday_at, billing, stores[] }` — 앱 진입 분기의 단일 소스. **[D10]** `identity`·`items[]` → `billing`·`stores[]` 로 교체 |
| GET | `/v1/me/entitlements` | 업장별 기능 게이트 매트릭스 (`21` §3.1) |

- `dday_at` 계산 기준: **`account_created_at` 기준 KST 일자 +14일 [C1 확정]** — 서버 설정값으로 외부화하고 응답에 절대시각으로만 내려준다(클라이언트 계산 금지).
- D-day 도달 시 서버가 `workspace_state = PAYMENT_REQUIRED`로 전이 **[D10 — 구 `VERIFICATION_REQUIRED`]**. **데이터 삭제·이전은 하지 않는다** (rev2 보수적 처리 유지 [P3]).
- **[L3]** TRIAL tenant 생성 시 서버가 Supabase `app_metadata.tenant`를 갱신하고 응답에 `requires_token_refresh: true`를 반환 — 클라이언트는 세션 토큰 갱신 후 tenant-scope API를 호출한다. **[D10]** 온보딩 중 그룹 생성/전환이 사라졌으므로(TRIAL tenant를 그대로 쓴다) 이 갱신은 **가입 시 1회**뿐이다. 설정 화면의 다중 그룹 전환에는 같은 규칙이 그대로 적용된다.
- **[L4]** D-day 전이는 이중 메커니즘 [설계 제안]: (1) **lazy 평가** — `status`/entitlements 계산 시 `now ≥ dday_at`이면 전이 확정(클라이언트 시계 불신), (2) **일일 배치** — 기존 Cloud Scheduler tick 경로 재사용으로 미접속 사용자 전이·D-13 알림 발송 처리 [C2].

### 2.2 ~~본인인증 (IDENTITY)~~ → **소멸 [D10 2026-08-16]**

`POST /v1/identity/sessions` · `GET /v1/identity/sessions/{id}` · PASS 콜백 수신 전부 삭제한다.
사람 식별은 **OAuth 세션**이 하고, 온보딩은 그 위에서 시작한다.

### 2.3 매장 등록 (STORE) [D10 2026-08-16 신설 — 구 "사업체 인증"]

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/v1/onboarding/stores` | 매장 등록(자기신고): `{ name, address, biz_type, confirmed_distinct? }`. 멱등키 필수 |
| GET | `/v1/onboarding/stores` | 등록 중인 매장 목록 + `map_state` + 후보 |
| POST | `/v1/onboarding/stores/{id}/map-confirm` | 지도 후보 확정 (사용자 확인) |
| POST | `/v1/onboarding/stores/{id}/map-search` | 지도 오버레이 직접 검색 결과를 후보로 승격 |
| POST | `/v1/onboarding/stores/{id}/commit` | 등록 확정. **결제 활성 전제** [D1] |

**삭제된 경로** — `POST /v1/business-verifications`(경로 A·B) · 국세청 진위확인 왕복 ·
`POST /v1/registration-items` · `POST /v1/onboarding/groups`(그룹 확정 [S5]).

#### 2.3.1 유사 매장 확인은 **차단이 아니라 응답 필드다** [D3]

```
POST /v1/onboarding/stores        → 200 { store: null, similar: [ {id, name, address, reason} ] }  (유사 매장 있음, 아직 만들지 않음)
POST /v1/onboarding/stores        → 200 { store, similar: [] }  (confirmed_distinct=true 재요청, 이때 생성)
POST /v1/onboarding/stores        → 200 { store, similar: [] }  (유사 매장 없음, 바로 생성)
```

🔒 **409를 쓰지 않는다.** 유사 매장은 오류가 아니다 — 분점·양수도가 정상 경로이므로
차단하면 정상 고객을 막는다. 서버는 후보를 **알려주고**, 사용자가 "별도 매장"을 고르면
그대로 생성한다.

🔒 **후보가 있으면 먼저 묻고 만든다**(2026-10-31 사용자 결정, PLAN_75). 첫 요청은 매장을 만들지
않고 `store: null`과 후보만 돌려준다. "같은 매장"이면 아무것도 만들지 않고, "별도 매장"이면
`confirmed_distinct=true`로 다시 요청해 그때 1개를 만든다. 예전처럼 먼저 만들고 알리면
"같은 매장" 답에도 초안이 남는데, 초안을 지울 경로가 없고 과금 단위가 매장이라 그 초안이
청구 대상이 될 수 있었다(PLAN_53 §13). `31` §2의 순서도와 시퀀스도 이 흐름이다.

🔒 **매장을 만들 때마다 감사 기록을 남긴다**(`32` §7, PLAN_75 Phase 4). 매장 INSERT와 같은
트랜잭션에서 `audit_log`에 `action='onboarding.store.registered'`, `target='store:<id>'` 1행을
쓰고, `diff_ref`에 등록자, 상호·주소·업종, 유사 후보 제시 여부, `confirmed_distinct`, 그때 조회한
후보를 담는다. 묻기만 한 응답은 매장이 없으므로 기록하지 않는다(2026-10-31 사용자 결정).

- 탐지는 **조회 기반**이다 — `canonical_key`류 UNIQUE 제약을 만들지 않는다(`PLAN_48` §3.4).
- 범위는 **같은 tenant 안**이다. 계정을 가로지르는 중복은 RLS 때문에 여기서 보이지 않으며,
  직원 전화번호 해시가 담당한다 [D4].

#### 2.3.2 지도 매칭 [유지]

자동 검색 → Store List 제안 → 사용자 확인 → 이상 시 오버레이 직접 검색. **인증이 아니라
매장 등록 소관이라 D10의 영향을 받지 않는다.** 입력이 바뀌었을 뿐이다 — 예전에는
"경로 A 사용자 입력 / 경로 B OCR"이었고 지금은 **자기신고 상호·주소** 하나다.
(진위확인이 상호를 안 돌려준다는 제약이 사라졌으므로 [D8-e] 논점도 함께 소멸했다.)

### 2.4 ~~동의·Grant (CONSENT/GRANT)~~ → **소멸 [D10 2026-08-16]**

`POST /v1/consents` · `GET /v1/consents/by-token/{token}` · `POST accept` ·
`/consent/manage` 철회 표면 전부 삭제한다. 명의자를 시스템이 알지 못하므로 대상이 없다.
**내부 위임**(운영자→매니저)의 초대·회수는 기존 delegation 표면을 쓴다.

### 2.5 결제 등록 (BILLING) [D1 신설]

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/v1/billing/subscriptions` | 구독 생성 — 과금 대상 = **확정된 매장 수**. 청구 주체 = account group(tenant) |
| GET | `/v1/billing/subscriptions/current` | 현재 구독·플랜·다음 청구일 |
| POST | `/v1/billing/payment-methods` | 결제수단 등록 (PG 토큰만 수신) |

🔒 **카드 원문은 서버에 오지 않는다** — PG 토큰만 저장한다. 요금 수치·플랜 구성·PG 선정은
**B1** 소관이고 이 문서는 **게이트의 위치**만 고정한다.

- D-day 도달 시 `workspace_state = PAYMENT_REQUIRED`. **데이터 삭제·이전은 하지 않는다** [P3].
- 결제 활성 + 매장 확정이 되면 `commit` → `entitlements` 갱신(기능 5+ 해제).
- 사용자는 **D-day 전에도 결제할 수 있다** — 인증과 달리 조기 시작을 막을 이유가 없다.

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
| 상태머신 위반 (예: map-confirm 전 commit) | 409 | `INVALID_STATE_TRANSITION` |
| 게이트 미충족 기능 호출 | 403 | `FEATURE_LOCKED` (+ 필요한 state 명시) |
| 외부 조회 일시 실패 (지도) | 503 | `MAP_SEARCH_RETRYABLE` — retryable=true |
| **유사 매장 존재** | **200** | **오류 아님** — `similar[]`를 함께 내려주고 사용자가 정한다 [D3]. 🔒 409로 바꾸지 말 것 |
| 결제 미등록 상태의 commit | 409 | `PAYMENT_REQUIRED` |
| 결제 실패·거절 | 402 | `PAYMENT_DECLINED` (PG 사유 코드 전달, 카드 정보 미노출) |
| ~~진위확인 일시 실패~~ · ~~번호·개업일 불일치~~ · ~~휴폐업~~ · ~~OCR 실패~~ · ~~대표자성명 불일치~~ | — | **전부 소멸 [D10]** |
| ~~중복 Claim~~ (`CLAIM_CONFLICT`) | — | **소멸 [D10]** — 충돌이 발생하지 않는다 (`31` §2.4) |
| ~~그룹 미확정 Item 생성~~ (`GROUP_REQUIRED`) | — | **소멸 [D10]** — TRIAL tenant를 그대로 쓴다 |
| ~~동의 토큰 만료~~ (`CONSENT_EXPIRED`) | — | **소멸 [D10]** |
| 멱등 재요청 | 200 | (원 결과 재반환) |
