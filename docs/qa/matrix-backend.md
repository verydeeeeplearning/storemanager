# 백엔드 매트릭스 — Store OS

Phase 1 · 2026-08-24 · 단위 = 엔드포인트 · 근거 = `docs/qa/endpoints.json`, `axis-coverage.json`, `coverage-raw.json`

## 0. 어떻게 잰 것인가

엔드포인트 목록은 **손으로 세지 않았다.** 커밋된 OpenAPI 파생 정본
`web/lib/api/generated.ts`(`OPENAPI_SHA256=90fafea99331e67f…`)를 파싱했다.
`app.routes` 는 이 레포에서 157→11 로 잘못 보이는 전례가 있어 쓰지 않았다.

| | 값 |
|---|---|
| 경로 | **189** |
| 오퍼레이션 (method×path) | **212** |
| 데이터 변경 (POST/PUT/PATCH/DELETE) | **129** ← IDOR·D축 대상 |
| 읽기 | 83 |

### 0.1 커버리지 측정의 한계를 먼저 적는다

pytest 코퍼스에서 **경로 문자열이 등장하는가**로 재면 189 중 **185** 가 잡힌다.
이 숫자는 거의 아무 말도 하지 않는다 — "언급됨"은 "그 축을 검증함"이 아니다.

그래서 축별로 코퍼스를 먼저 좁힌 뒤 교차했다:

```
Z_cross_tenant  파일 68    Z_forbidden 파일 81
D_idempotency   파일 147   D_concurrency 파일 150
DU_usage        파일 46
```

⚠️ **교차테넌트 파일에 경로가 등장하는 것은 필요조건이지 충분조건이 아니다.**
Phase 2 에서 P0 대상은 spec 을 열어 실제 단언을 확인한다.

## 1. 군별 매트릭스

| 엔드포인트 군 | ops | 변경 | 교차테넌트 미언급 | B | Z | Z-S | D | D-U |
|---|---:|---:|---:|---|---|---|---|---|
| `actions` 🔴 | 1 | 1 | **1** | 기존 | 없음 | N/A | 약함 | 없음 |
| `approvals` | 2 | 1 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `attendance` | 11 | 7 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `automation-inbox` | 1 | 0 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `automations` 🔴 | 5 | 4 | **4** | 기존 | 없음 | N/A | 약함 | 없음 |
| `billing` | 4 | 3 | **1** | 기존 | 약함 | N/A | 약함 | 없음 |
| `control` | 10 | 3 | **1** | 기존 | 약함 | N/A | 약함 | 기존 |
| `customer-cases` 🔴 | 9 | 7 | **7** | 기존 | 없음 | N/A | 약함 | 없음 |
| `dashboard` | 1 | 0 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `evals` | 17 | 13 | **0** | 기존 | 기존 | N/A | 약함 | 기존 |
| `finance` | 5 | 3 | **1** | 기존 | 약함 | N/A | 약함 | 없음 |
| `grants` 🔴 | 10 | 7 | **7** | 기존 | 없음 | N/A | 약함 | 없음 |
| `growth` 🔴 | 21 | 11 | **11** | 기존 | 없음 | N/A | 약함 | 없음 |
| `incidents` | 13 | 11 | **1** | 기존 | 약함 | N/A | 약함 | 없음 |
| `infra` | 3 | 1 | **0** | 기존 | 기존 | 재해석 | 약함 | 없음 |
| `inquiries` | 2 | 1 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `inventory` | 3 | 2 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `invitations` | 5 | 3 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `knowledge` | 3 | 2 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `labor` | 3 | 1 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `manager` | 18 | 10 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `me` 🔴 | 3 | 1 | **1** | 기존 | 없음 | N/A | 약함 | 없음 |
| `onboarding` | 9 | 6 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `operations` | 12 | 8 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `ops` | 8 | 4 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `order-proposals` | 5 | 4 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `pos` 🔴 | 3 | 1 | **1** | 기존 | 없음 | N/A | 약함 | 없음 |
| `redacted-summaries` | 2 | 1 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `runbooks` | 1 | 0 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `schedules` | 8 | 4 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `staff-tasks` | 3 | 2 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `stores` | 1 | 0 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |
| `vacancies` | 10 | 7 | **0** | 기존 | 기존 | N/A | 약함 | 없음 |

🔴 = 그 군의 **변경 오퍼레이션 전부**가 교차테넌트 테스트에 한 번도 등장하지 않는다.

## 2. 🔴 P0 — 교차테넌트(IDOR) 미언급 변경 오퍼레이션 **36건**

규칙 §2 "데이터를 바꾸는 엔드포인트의 IDOR" 는 **논의 없이 P0** 다.

- `POST /v1/actions`
- `POST /v1/automations`
- `POST /v1/automations/{automation_id}/disable`
- `POST /v1/automations/{automation_id}/enable`
- `POST /v1/automations/{automation_id}/events`
- `POST /v1/billing/subscriptions/cancel`
- `POST /v1/customer-cases`
- `POST /v1/customer-cases/{case_id}/customer-response`
- `POST /v1/customer-cases/{case_id}/drafts`
- `POST /v1/customer-cases/{case_id}/fact-requests`
- `POST /v1/customer-cases/{case_id}/fact-responses`
- `POST /v1/customer-cases/{case_id}/manual-publish-attestations`
- `POST /v1/customer-cases/{case_id}/resolve`
- `POST /v1/finance/margin-observations`
- `POST /v1/grants/dossiers/{case_id}/answers`
- `POST /v1/grants/dossiers/{case_id}/cancel`
- `POST /v1/grants/dossiers/{case_id}/documents/{document_ref}/select`
- `POST /v1/grants/dossiers/{case_id}/manual-submission`
- `POST /v1/grants/dossiers/{case_id}/review`
- `POST /v1/grants/dossiers/{case_id}/supplements`
- `POST /v1/grants/{opportunity_id}/dossiers`
- `POST /v1/growth/campaign-opportunities/{opportunity_id}/plans`
- `POST /v1/growth/campaigns`
- `POST /v1/growth/campaigns/{campaign_id}/manual-result-attestations`
- `POST /v1/growth/customer-segments`
- `POST /v1/growth/location-briefs`
- `POST /v1/growth/location-briefs/{location_id}/scenarios`
- `POST /v1/growth/reviews`
- `POST /v1/growth/reviews/{review_id}/draft-reply`
- `POST /v1/growth/social-posts/drafts`
- `POST /v1/growth/social-posts/{post_id}/schedule`
- `POST /v1/incidents/manual-signal-attestations`
- `POST /v1/pos/webhooks/{tenant_id}/{connection_id}`
- `PUT /v1/control/tenant-policy`
- `PUT /v1/growth/customers`
- `PUT /v1/me/notification-preferences`

### 2.1 이 중에서도 먼저 봐야 할 것

**`POST /v1/pos/webhooks/{tenant_id}/{connection_id}`** — 테넌트 ID 가 **경로에 그대로 있다.**
webhook 은 보통 인증이 약하고, 경로의 tenant_id 를 그대로 믿으면 임의 테넌트에 POS 이벤트를
주입할 수 있다. 매출 데이터의 입구이므로 마진·급여 계산까지 오염된다.

**`PUT /v1/control/tenant-policy`** — 테넌트 정책(허용 도구·예산)을 쓴다.
여기가 뚫리면 승인 게이트와 예산 상한이 **동시에** 무력해진다.

**`POST /v1/grants/dossiers/*` 7건** — 지원사업 서류. 타 매장 서류 열람·수정은 영업기밀이다.

## 3. Z-S (스트리밍 엔드포인트 인증) — **재해석**

이 앱에는 스트리밍 표면이 없다(`StreamingResponse|text/event-stream` = 0, 양성 대조 통과).
사용자 결정(2026-08-24)에 따라 **에이전트 실행 채널**로 매핑한다:

| 원래 Z-S 항목 | Store OS 매핑 |
|---|---|
| 토큰을 쿼리스트링으로 받는가 | `POST /tick` 의 `TICK_SHARED_SECRET` / 토큰 검증기 위치 |
| 연결 후 만료·권한 회수 시 끊기는가 | run 진행 중 승인 철회·멤버십 해제 시 run 이 계속 도는가 |
| 타 사용자 세션·conversationId 구독 거부 | 타 테넌트 `graph_runs` / `/v1/approvals` 조회 차단 |

## 4. D-U (토큰 사용량·비용 귀속)

기전은 존재한다 — `budget_ledger.py`(reservation→settlement), `GET /v1/control/quota-status`,
`0023_tenant_daily_run_quota.sql`.

⚠️ **`True` 는 배달 증거가 아니다.** 예약이 성공했다는 반환값과 실제로 원장에 행이 남았다는
사실은 다르다. D-U 시나리오는 **DB 를 되읽어** 확인한다(후속 조회 API 또는 직접 질의).

## 5. 막힘

없음. 전 엔드포인트가 Playwright `request` 픽스처로 도달 가능하다.
단 `POST /tick` 은 인증 시크릿이 필요하고, `/v1/pos/webhooks/*` 는 서명 검증이 있을 수 있다 —
Phase 3 에서 확인한다.
