# 백엔드 HTTP 엔드포인트 호출처 조사 (dc-b)

> 조사일 2026-10-07, 브랜치 `codex/plan68-u05`. 레포 파일은 수정하지 않았다. 호출처는 정적 읽기와 문자열 검색으로 찾았고, 서버 실행·DB 연결·시험 실행은 하지 않았다.
> 근거 표기는 `파일:줄`이다. 아래 접두사는 줄여 쓴다. `api/` = `src/infrastructure/api/`, `BFF/` = `web/app/api/`, `cmp/` = `web/components/`, `lib/` = `web/lib/`, `app/` = `web/app/`, `mobile/` = `archive/mobile/`.

## 0. 조사 방법과 확실도

- route 목록은 `uv run --frozen --no-sync python` 으로 `src.infrastructure.api.main:app` 을 import 해 `app.routes` 를 펼쳐 얻었다. 환경 변수를 비운 `env -i` 상태에서 서버와 DB 없이 앱 객체만 만들었다. 이 FastAPI 버전은 `include_router` 결과를 `_IncludedRouter` 로 감싸므로 `original_router.routes` 를 재귀로 풀었다. (확실)
- 결과는 api 앱 296개 (메서드, 경로) 쌍, 262개 고유 경로다. 커밋된 OpenAPI 계약 `lib/api/generated.ts:5` 의 `OPENAPI_PATH_COUNT = 262` 와 일치한다. 차이는 1건이며 `.../documents/{document_ref:path}/select` 가 계약에서 `{document_ref}` 로 적힌 것뿐이다. (확실)
- `api/main.py:660-846` 의 `include_router` 는 전부 무조건 호출이다. 플래그나 환경으로 router 를 빼는 분기는 없다. 서비스가 `None` 이면 핸들러가 503 으로 닫힌다(`api/main.py:732-735` 주석). 또 `api/main.py:421-433` 미들웨어가 `required_plan40_flag` 가 꺼진 경로를 503 `feature_disabled` 로 막는다. 즉 등록은 무조건이고 실행만 플래그 조건부다. (확실)
- `api/deep_agent_jobs.py` 는 어떤 앱에도 include 되지 않는다(`api/main.py:847-848` 주석, PLAN_44 에서 등록 해제). 이 파일의 route 는 목록에 없다. (확실)
- 호출처는 `git ls-files -z` 로 얻은 6,331개 추적 파일(`archive/reference/` 제외, `docs/` 는 호출처로 세지 않음)에서 `/v1/...` 경로 문자열을 정규식으로 뽑고, 주석 줄은 제외했다. 경로 조각(마지막 1~2 세그먼트)으로 보조 검색했고, 시험이 경로를 조합해 부르는 경우(`root + "/approve"` 꼴)도 따로 확인했다. `lib/api/generated.ts` 는 OpenAPI 미러이므로 호출처에서 제외했다.
- 웹은 경로가 두 겹이다. 브라우저 UI 는 `BFF`(`web/app/api/**/route.ts`)를 부르고, BFF 가 백엔드 `/v1/...` 를 부른다. 서버 컴포넌트와 `lib/*-server.ts` 는 백엔드를 직접 부른다. 그래서 BFF 가 백엔드를 부르더라도 그 BFF 경로를 부르는 UI 가 없으면 실질적으로 죽은 경로다. 이 경우를 `CALLED-BFF고아` 로 따로 표시했다. UI 쪽 확인은 `fetch('/api/...')` 문자열과 호출 메서드까지 봤지만, 그 UI 컴포넌트가 실제 화면에 마운트되는지는 일부(assistant 패널)만 확인했다. (추정 영역)
- 분류 표기: `CALLED`(제품 호출처 있음), `CALLED-BFF고아`(BFF 는 부르지만 그 BFF 를 부르는 UI 없음), `CALLED-MOBILE만`(동결된 mobile 코드만 부름), `EXTERNAL`(외부 시스템이 호출), `TEST_ONLY`(시험·e2e·시드 스크립트만 호출), `NONE`(저장소 안 호출처 없음), `TEST_SURFACE`(시험 전용 표면).

## 1. 요약

**결론.** api 앱의 296개 (메서드, 경로) 쌍 가운데 제품 호출처가 없는 것은 TEST_ONLY 69개와 NONE 3개를 합친 72개다. 여기에 BFF 만 있고 그 BFF 를 부르는 UI 가 없는 23개(`CALLED-BFF고아`)와 동결된 mobile 코드만 부르는 2개(`CALLED-MOBILE만`)를 더하면 제품 화면에서 실제로 닿지 않는 후보는 97개다. 전체 296개의 약 33%다.

### 1.1 route 수

| 앱 | route 수 | 비고 |
|---|---|---|
| api (`api/main.py:239` `create_app`) | 296 쌍 / 262 경로 | FastAPI 내장 `/openapi.json`·`/docs`·`/docs/oauth2-redirect`·`/redoc` 4개는 제외 |
| worker (`api/worker_main.py:74`) | 3 | `GET /healthz`, `GET /readyz`, `POST /tick` |
| ops relay (`api/ops_relay_main.py:121`) | 2 | `GET /healthz`, `POST /pubsub` |
| sandbox control (`api/sandbox_control_main.py:96`) | 설정 시 8, 미설정 시 4 | 설정 시 `/healthz` + 제어 5 + 프로브 2. 미설정 시 `/healthz` + 503 catch-all(`/v1/{control_path:path}` 3메서드) |
| 웹 BFF `/api/test/*` | 2 | 백엔드가 아니라 웹의 시험 전용 표면 |

### 1.2 api 앱 296개 분류

| 분류 | 수 | 의미 |
|---|---|---|
| CALLED | 195 | BFF→UI 또는 서버 직접 호출이 있다 |
| CALLED-BFF고아 | 23 | BFF 가 백엔드를 부르지만 그 BFF 경로를 부르는 UI 가 없다(삭제 판단 때 BFF 쪽도 같이 봐야 한다) |
| CALLED-MOBILE만 | 2 | 동결된 `archive/mobile` 코드만 부른다(`attendance/corrections/{id}/dispute`·`withdraw`) |
| EXTERNAL | 4 | `/healthz`, `/readyz`, POS 웹훅, 리뷰 플랫폼 웹훅 |
| TEST_ONLY | 69 | py 시험, e2e IDOR 시험, 시드 스크립트만 호출한다 |
| NONE | 3 | 저장소 안에 호출처도 시험도 없다 |
| TEST_SURFACE | 0 | 백엔드에는 없다. 웹 `/api/test/session`·`/api/test/seed` 2개가 해당하며 `NODE_ENV=production` 이거나 `E2E_MOCK!=1` 이면 404 를 준다(`BFF/test/session/route.ts:36`, `BFF/test/seed/route.ts:13`) |

### 1.3 TEST_ONLY·NONE 72개의 분포

| 경로 묶음 | TEST_ONLY | NONE | 비고 |
|---|---|---|---|
| `/v1/evals/*` | 15 | 0 | 평가·승격 제어면. 웹은 `promotions` 조회·결정 2개만 부른다 |
| `/v1/growth/*` | 10 | 0 | 리뷰·SNS·고객·입지 시나리오 |
| `/v1/governance/*` | 9 | 3 | 동의 약관·이벤트, 파기(purge) 계열. 반출(offboarding) 9개는 웹이 부른다 |
| `/v1/manager/*` | 7 | 0 | PLAN68 REDESIGN 대상 |
| `/v1/automations*` | 5 | 0 | `POST/GET /v1/automations`, `enable`, `disable`, `events` |
| `/v1/incidents/*` | 4 | 0 | `manual-signal-attestations`, `assign`, `close`, `approval-request` |
| `/v1/control/*` | 4 | 0 | `tenant-policy` GET/PUT, `quota-status`, `stores` |
| `/v1/pos/*` | 4 | 0 | `connections`, `events`, `reconciliation` GET/POST (웹훅 수신은 EXTERNAL) |
| 그 밖 | 11 | 0 | `attendance/sessions`, `automation-inbox`, `labor/payslips`×2, `knowledge DELETE`, `ops/store-metrics`, `ops/franchise-roadmaps POST`, `onboarding/staff-phone`, `runbooks`, `vacancies` 2 |

### 1.4 PLAN68 `/v1/manager/*`

`/v1/manager/*` 는 33개이며 CALLED 23, CALLED-BFF고아 3, TEST_ONLY 7이다. 모두 REDESIGN 표시를 비고에 달았다. 삭제 판단은 하지 않았다. 이 중 TEST_ONLY 7개는 `cases/{id}/reassign-requests` 2개, `intents/{id}` GET, `intents/{id}/family`, `intents/{id}/corrections`, `intents/{id}/family/adoptions`, `intents/{id}/confirm` 이다.

## 2. route 전체 표

### 2.1 api 앱 296개 (`api/main.py` 의 `app`)

핸들러 줄은 런타임에서 읽은 함수의 첫 줄이라 데코레이터 줄이다. `→` 앞은 백엔드를 부르는 쪽(BFF 또는 서버 직접 호출), 뒤는 그 BFF 를 부르는 UI 호출처다. `script`·`e2e` 는 시드·시험 호출이다. 시험 건수는 경로 문자열이 시험 파일에 나온 횟수라 조합 호출은 빠질 수 있다.

| 메서드 | 경로 | 핸들러(데코레이터 줄) | 분류 | 호출처 | 비고 |
|---|---|---|---|---|---|
| GET | /healthz | api/internal_surface.py:159 | EXTERNAL | infra/terraform/modules/observability/main.tf:258 (업타임 체크), deploy/api/Dockerfile:52 (HEALTHCHECK) | Cloud Monitoring 업타임 체크·컨테이너 HEALTHCHECK |
| GET | /readyz | api/internal_surface.py:165 | EXTERNAL | .github/workflows/backend-deploy.yml:834,943 (배포 smoke), scripts/checks/smoke_worker_route.py:57 ; script scripts/checks/smoke_worker_route.py:57 | 배포 파이프라인이 인증 포함 호출 |
| POST | /v1/actions | api/main.py:494 | CALLED | BFF/actions/route.ts:28 → cmp/SurfaceClient.tsx:528 |  |
| GET | /v1/stores | api/main.py:544 | CALLED | BFF/stores/route.ts:20 → cmp/IncidentOwnerSurface.tsx:52 |  |
| GET | /v1/approvals | api/main.py:573 | CALLED | BFF/approvals/route.ts:30 → cmp/ApprovalQueue.tsx:160 |  |
| POST | /v1/approvals/{approval_id}/decision | api/main.py:594 | CALLED | BFF/approvals/route.ts:61 → cmp/ApprovalQueue.tsx:160 |  |
| POST | /v1/attendance/sessions | api/operations.py:3086 | TEST_ONLY | script scripts/seed/seed_franchise_demo.py:1882 | py시험 7건 |
| POST | /v1/attendance/clock-in | api/operations.py:3112 | CALLED | BFF/attendance/clock-in/route.ts:12 → cmp/StaffToday.tsx:107 ; mobile(동결) mobile/app/index.tsx:579 |  |
| POST | /v1/attendance/clock-out | api/operations.py:3120 | CALLED | BFF/attendance/clock-out/route.ts:10 → cmp/StaffToday.tsx:107 ; mobile(동결) mobile/app/index.tsx:579 |  |
| GET | /v1/attendance/today | api/operations.py:3133 | CALLED | BFF/attendance/today/route.ts:38 → cmp/StaffToday.tsx:64 ; mobile(동결) mobile/app/index.tsx:354 |  |
| GET | /v1/attendance | api/operations.py:3144 | CALLED | BFF/attendance/route.ts:72 → cmp/StaffAttendance.tsx:78 ; mobile(동결) mobile/lib/staff-actions.ts:116 |  |
| GET | /v1/attendance/exceptions | api/operations.py:3162 | CALLED | lib/ops-deep-server.ts:145 |  |
| POST | /v1/attendance/corrections | api/operations.py:3179 | CALLED | BFF/attendance/corrections/[[...operation]]/route.ts:57 → cmp/StaffAttendance.tsx:111 ; mobile(동결) mobile/lib/secure-offline-queue.ts:90 |  |
| GET | /v1/attendance/corrections/{correction_id} | api/operations.py:3201 | CALLED | BFF/attendance/corrections/[[...operation]]/route.ts:49 → cmp/LaborCorrectionSection.tsx:125 ; mobile(동결) mobile/lib/staff-actions.ts:283 |  |
| POST | /v1/attendance/corrections/{correction_id}/decision | api/operations.py:3215 | CALLED | BFF/attendance/corrections/[[...operation]]/route.ts:74 → cmp/LaborCorrectionSection.tsx:145 |  |
| POST | /v1/attendance/corrections/{correction_id}/dispute | api/operations.py:3236 | CALLED-MOBILE만 | BFF/attendance/corrections/[[...operation]]/route.ts:67-74 ; mobile(동결) mobile/lib/secure-offline-queue.ts:94 | BFF 고아: web UI 호출 0 (LaborCorrectionSection·StaffAttendance 는 조회·decision·신청만). mobile 동결 코드만 호출 |
| POST | /v1/attendance/corrections/{correction_id}/withdraw | api/operations.py:3256 | CALLED-MOBILE만 | BFF/attendance/corrections/[[...operation]]/route.ts:68-74 ; mobile(동결) mobile/lib/secure-offline-queue.ts:98 | BFF 고아: web UI 호출 0. mobile 동결 코드만 호출 |
| POST | /v1/operations/manual-checks | api/operations.py:3275 | CALLED | BFF/manual-checks/route.ts:14 → cmp/ManualCheckSubmit.tsx:51 |  |
| POST | /v1/operations/manual-checks/{check_id}/judge | api/operations.py:3302 | CALLED | BFF/manual-checks/[checkId]/judge/route.ts:28 → cmp/ManualCheckJudge.tsx:55 |  |
| POST | /v1/staff-tasks | api/operations.py:3322 | CALLED | BFF/staff-tasks/route.ts:31 → cmp/StaffTaskBoard.tsx:90 ; mobile(동결) mobile/app/index.tsx:349 |  |
| POST | /v1/staff-tasks/auto-assign | api/operations.py:3336 | CALLED | BFF/staff-tasks/auto-assign/route.ts:19 → cmp/StaffTaskBoard.tsx:114 |  |
| GET | /v1/staff-tasks | api/operations.py:3363 | CALLED | BFF/staff-tasks/route.ts:31 → cmp/StaffTaskBoard.tsx:90 ; mobile(동결) mobile/app/index.tsx:349 |  |
| GET | /v1/operations/daily-status | api/operations.py:3379 | CALLED | lib/ops-deep-server.ts:75 ; mobile(동결) mobile/lib/daily-operations.ts:116 |  |
| PATCH | /v1/staff-tasks/{task_id} | api/operations.py:3394 | CALLED | BFF/staff-tasks/[taskId]/route.ts:29 → cmp/StaffTaskBoard.tsx:114 ; mobile(동결) mobile/app/index.tsx:519 |  |
| POST | /v1/labor/payslips | api/operations.py:3406 | TEST_ONLY | - | py시험 14건 |
| GET | /v1/labor/payslips | api/operations.py:3421 | TEST_ONLY | - | py시험 14건 |
| GET | /v1/labor/close | api/operations.py:3439 | CALLED | BFF/labor/close/route.ts:16 → cmp/LiveFeatureSurface.tsx:41 |  |
| GET | /v1/automation-inbox | api/operations.py:3452 | TEST_ONLY | - | py시험 10건 |
| POST | /v1/automations | api/automation.py:613 | TEST_ONLY | e2e e2e/qa/api/01-idor.spec.ts:142 | py시험 17건 |
| GET | /v1/automations | api/automation.py:629 | TEST_ONLY | - | py시험 17건 |
| POST | /v1/automations/{automation_id}/enable | api/automation.py:637 | TEST_ONLY | - | py시험 1건 |
| POST | /v1/automations/{automation_id}/disable | api/automation.py:647 | TEST_ONLY | - | py시험 4건 |
| POST | /v1/automations/{automation_id}/events | api/automation.py:657 | TEST_ONLY | - | py시험 8건 |
| GET | /v1/control/tenant-policy | api/control_plane.py:868 | TEST_ONLY | e2e e2e/qa/api/01-idor.spec.ts:330 | py시험 4건 |
| PUT | /v1/control/tenant-policy | api/control_plane.py:876 | TEST_ONLY | e2e e2e/qa/api/01-idor.spec.ts:330 | py시험 3건 |
| GET | /v1/control/quota-status | api/control_plane.py:892 | TEST_ONLY | - | py시험 4건 |
| GET | /v1/control/consents | api/control_plane.py:900 | CALLED | lib/consent-server.ts:55 ; mobile(동결) mobile/app/index.tsx:359 |  |
| GET | /v1/control/consents/terms | api/control_plane.py:911 | CALLED | lib/consent-server.ts:81 |  |
| GET | /v1/control/consents/history | api/control_plane.py:919 | CALLED | BFF/consents/route.ts:53 (view 를 경로 조각으로 이음) → cmp/ConsentSurface.tsx:62 |  |
| POST | /v1/control/consents | api/control_plane.py:927 | CALLED | BFF/consents/route.ts:78 → cmp/ConsentSurface.tsx:62 ; mobile(동결) mobile/app/index.tsx:359 |  |
| POST | /v1/control/consents/{consent_id}/revoke | api/control_plane.py:945 | CALLED | BFF/consents/route.ts:121 → cmp/ConsentSurface.tsx:62 ; mobile(동결) mobile/app/index.tsx:494 |  |
| GET | /v1/control/stores | api/control_plane.py:960 | TEST_ONLY | - | py시험 8건 |
| GET | /v1/control/memberships | api/control_plane.py:968 | CALLED | BFF/memberships/route.ts:46 → cmp/StaffAccount.tsx:75 |  |
| GET | /v1/control/members | api/control_plane.py:978 | CALLED | BFF/members/route.ts:25 → cmp/MemberRoster.tsx:82 |  |
| POST | /v1/control/members/{membership_id}/end | api/control_plane.py:988 | CALLED | BFF/members/[membershipId]/end/route.ts:59 → cmp/MemberRoster.tsx:140 |  |
| POST | /v1/control/members/{membership_id}/role | api/control_plane.py:999 | CALLED | BFF/members/[membershipId]/role/route.ts:95 → cmp/MemberRoster.tsx:177 |  |
| GET | /v1/control/assignable-members | api/control_plane.py:1014 | CALLED | lib/ops-deep-server.ts:94 |  |
| POST | /v1/governance/consent-terms | api/governance.py:130 | TEST_ONLY | - | py시험 1건 |
| GET | /v1/governance/consent-terms | api/governance.py:148 | TEST_ONLY | - | py시험 1건 |
| POST | /v1/governance/consent-events | api/governance.py:162 | TEST_ONLY | - | py시험 1건 |
| GET | /v1/governance/consent-events | api/governance.py:180 | TEST_ONLY | - | py시험 1건 |
| GET | /v1/governance/consent-current | api/governance.py:191 | NONE | - | 시험 호출처도 못 찾음(경로를 조합해 부르는 시험은 있을 수 있음) |
| POST | /v1/governance/offboarding | api/governance.py:206 | CALLED | BFF/data-return/[...operation]/route.ts:12 → cmp/DataReturnWorkspace.tsx:10 |  |
| POST | /v1/governance/offboarding/{request_id}/approve | api/governance.py:221 | CALLED | BFF/data-return/[...operation]/route.ts:12,22 → cmp/DataReturnWorkspace.tsx:10 |  |
| POST | /v1/governance/offboarding/{request_id}/effective | api/governance.py:229 | CALLED | BFF/data-return/[...operation]/route.ts:12,22 → cmp/DataReturnWorkspace.tsx:64 |  |
| GET | /v1/governance/offboarding/{request_id} | api/governance.py:237 | CALLED | BFF/data-return/[...operation]/route.ts:12,19 → cmp/DataReturnWorkspace.tsx:10 |  |
| GET | /v1/governance/offboarding | api/governance.py:245 | CALLED | BFF/data-return/[...operation]/route.ts:12 → cmp/DataReturnWorkspace.tsx:10 |  |
| POST | /v1/governance/offboarding/{request_id}/artifacts | api/governance.py:255 | CALLED | BFF/data-return/[...operation]/route.ts:12,23 → cmp/DataReturnWorkspace.tsx:72 |  |
| GET | /v1/governance/offboarding/{request_id}/artifacts/{artifact_id} | api/governance.py:267 | CALLED | BFF/data-return/[...operation]/route.ts:12,26 → cmp/DataReturnWorkspace.tsx:79 |  |
| POST | /v1/governance/offboarding/{request_id}/exported | api/governance.py:285 | CALLED | BFF/data-return/[...operation]/route.ts:12,24 → cmp/DataReturnWorkspace.tsx:91 |  |
| POST | /v1/governance/purge | api/governance.py:297 | TEST_ONLY | - | py시험 1건 |
| GET | /v1/governance/purge/{request_id} | api/governance.py:313 | TEST_ONLY | - | py시험 1건 |
| POST | /v1/governance/purge/{request_id}/approve | api/governance.py:321 | TEST_ONLY | - | 시험이 root + '/approve' 로 경로를 조합해 호출: test/unit/api/test_governance_api.py:155-160 |
| POST | /v1/governance/purge/{request_id}/execute | api/governance.py:336 | TEST_ONLY | - | py시험 1건 |
| POST | /v1/governance/purge/{request_id}/items/{item_id} | api/governance.py:348 | TEST_ONLY | - | 시험이 root + f'/items/…' 로 조합해 호출: test/unit/api/test_governance_api.py:155-175 |
| POST | /v1/governance/purge/{request_id}/reconcile | api/governance.py:364 | NONE | - | 시험 호출처도 못 찾음(경로를 조합해 부르는 시험은 있을 수 있음) |
| POST | /v1/governance/purge/{request_id}/retry | api/governance.py:372 | NONE | - | 시험 호출처도 못 찾음(경로를 조합해 부르는 시험은 있을 수 있음) |
| POST | /v1/redacted-summaries | api/redacted_summaries.py:242 | CALLED | BFF/redacted-summaries/route.ts:15 → cmp/CustomerCaseIntake.tsx:45 |  |
| GET | /v1/redacted-summaries/{summary_id} | api/redacted_summaries.py:250 | CALLED | BFF/redacted-summaries/[summaryId]/route.ts:69 → cmp/RedactedSummaryPanel.tsx:31 |  |
| POST | /v1/knowledge/documents | api/knowledge.py:366 | CALLED | BFF/standard-revisions/[...operation]/route.ts:21 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| GET | /v1/knowledge/ingest-jobs/{track_id} | api/knowledge.py:377 | CALLED | BFF/standard-revisions/[...operation]/route.ts:16 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| DELETE | /v1/knowledge/documents/{doc_id} | api/knowledge.py:385 | TEST_ONLY | - | py시험 9건 |
| POST | /v1/evals/model-versions | api/eval_promotion.py:2016 | TEST_ONLY | - | py시험 11건 |
| GET | /v1/evals/model-versions | api/eval_promotion.py:2031 | TEST_ONLY | - | py시험 10건 |
| POST | /v1/evals/attestations | api/eval_promotion.py:2039 | TEST_ONLY | - | py시험 9건 |
| POST | /v1/evals/datasets | api/eval_promotion.py:2057 | TEST_ONLY | - | py시험 6건 |
| GET | /v1/evals/datasets | api/eval_promotion.py:2073 | TEST_ONLY | - | py시험 7건 |
| POST | /v1/evals/feedback-events | api/eval_promotion.py:2081 | TEST_ONLY | - | py시험 5건 |
| POST | /v1/evals/datasets/{dataset_id}/tombstone | api/eval_promotion.py:2099 | TEST_ONLY | - | py시험 2건 |
| POST | /v1/evals/runs | api/eval_promotion.py:2111 | TEST_ONLY | - | py시험 6건 |
| POST | /v1/evals/datasets/{dataset_id}/cases | api/eval_promotion.py:2124 | TEST_ONLY | - | py시험 8건 |
| GET | /v1/evals/runs/{job_id} | api/eval_promotion.py:2141 | TEST_ONLY | - | py시험 1건 |
| POST | /v1/evals/experiments | api/eval_promotion.py:2149 | TEST_ONLY | - | py시험 3건 |
| POST | /v1/evals/experiments/{experiment_id}/evaluate | api/eval_promotion.py:2168 | TEST_ONLY | - | py시험 3건 |
| POST | /v1/evals/experiments/{experiment_id}/review | api/eval_promotion.py:2185 | TEST_ONLY | - | py시험 3건 |
| POST | /v1/evals/promotions | api/eval_promotion.py:2202 | TEST_ONLY | BFF/promotions/route.ts:27 → cmp/PromotionReview.tsx:58 | BFF web/app/api/promotions/route.ts 는 GET 만 내보낸다. POST 호출처 없음 / py시험 7건 |
| GET | /v1/evals/promotions | api/eval_promotion.py:2224 | CALLED | BFF/promotions/route.ts:27 → cmp/PromotionReview.tsx:58 |  |
| POST | /v1/evals/promotions/{proposal_id}/decision | api/eval_promotion.py:2235 | CALLED | BFF/promotions/[proposalId]/decision/route.ts:27 → cmp/PromotionReview.tsx:81 |  |
| POST | /v1/evals/promotions/{proposal_id}/canary | api/eval_promotion.py:2250 | TEST_ONLY | - | py시험 6건 |
| GET | /v1/finance/margins | api/finance.py:1972 | CALLED | lib/feature-screens.ts:40 |  |
| GET | /v1/finance/margin-trend | api/finance.py:1988 | CALLED | lib/feature-server.ts:129 |  |
| POST | /v1/finance/menu-costs | api/finance.py:2006 | CALLED | BFF/finance/menu-costs/route.ts:14 → cmp/MarginEntryForm.tsx:117 |  |
| POST | /v1/finance/menu-variable-costs | api/finance.py:2018 | CALLED | BFF/finance/menu-variable-costs/route.ts:13 → cmp/MarginEntryForm.tsx:142 |  |
| POST | /v1/finance/store-fixed-costs | api/finance.py:2035 | CALLED | BFF/finance/store-fixed-costs/route.ts:10 → cmp/MarginEntryForm.tsx:336 |  |
| POST | /v1/finance/sales-entries | api/finance.py:2047 | CALLED | BFF/finance/sales-entries/route.ts:13 → cmp/MarginEntryForm.tsx:126 |  |
| POST | /v1/finance/margin-observations | api/finance.py:2058 | CALLED | BFF/finance/margin-observations/route.ts:15 → cmp/MarginObserveAction.tsx:48 |  |
| GET | /v1/grants/matches | api/grants.py:2150 | CALLED | lib/feature-screens.ts:49 |  |
| GET | /v1/grants/opportunities/{opportunity_id} | api/grants.py:2162 | CALLED | BFF/grants/opportunities/[opportunityId]/route.ts:47 → lib/dossier-actions.ts:143 |  |
| POST | /v1/grants/{opportunity_id}/dossiers | api/grants.py:2181 | CALLED | BFF/grants/[opportunityId]/dossiers/route.ts:9 → cmp/LiveFeatureSurface.tsx:132 |  |
| GET | /v1/grants/dossiers/{case_id} | api/grants.py:2198 | CALLED | lib/manager-catchall-routes.ts:64 → app/store/grants/dossiers/[caseId]/page.tsx:31 (서버 직접) |  |
| POST | /v1/grants/dossiers/{case_id}/answers | api/grants.py:2208 | CALLED-BFF고아 | lib/manager-catchall-routes.ts:50,73 | BFF 고아: web/lib/dossier-actions.ts:158-172 가 SUPPORTED_ACTIONS 에서 answer_safe_facts 를 의도적으로 뺐다 |
| POST | /v1/grants/dossiers/{case_id}/documents/{document_ref:path}/select | api/grants.py:2220 | CALLED | lib/manager-catchall-routes.ts:81 → lib/dossier-actions.ts:205 |  |
| POST | /v1/grants/dossiers/{case_id}/cancel | api/grants.py:2240 | CALLED | lib/manager-catchall-routes.ts:51,73 → lib/dossier-actions.ts:184 |  |
| POST | /v1/grants/dossiers/{case_id}/review | api/grants.py:2256 | CALLED | lib/manager-catchall-routes.ts:52,73 → lib/dossier-actions.ts:186 |  |
| POST | /v1/grants/dossiers/{case_id}/manual-submission | api/grants.py:2268 | CALLED | lib/manager-catchall-routes.ts:53,73 → lib/dossier-actions.ts:188 |  |
| POST | /v1/grants/dossiers/{case_id}/supplements | api/grants.py:2284 | CALLED | lib/manager-catchall-routes.ts:54,73 → lib/dossier-actions.ts:190 |  |
| POST | /v1/ops/store-metrics | api/internal_operations.py:2355 | TEST_ONLY | - | py시험 5건 |
| GET | /v1/ops/monitor | api/internal_operations.py:2375 | CALLED | BFF/ops/monitor/route.ts:20 → cmp/LiveFeatureSurface.tsx:46 |  |
| POST | /v1/ops/demand-forecasts | api/internal_operations.py:2388 | CALLED-BFF고아 | BFF/ops/demand-forecasts/route.ts:19 → cmp/LiveFeatureSurface.tsx:47 ; script scripts/seed/seed_franchise_demo.py:2620 | BFF 고아: UI 는 GET 만 부른다(LiveFeatureSurface.tsx:47, DemandForecastSection.tsx:23). POST 호출은 seed_franchise_demo.py:2620 뿐 |
| GET | /v1/ops/demand-forecasts | api/internal_operations.py:2425 | CALLED | cmp/DemandForecastSection.tsx:23 |  |
| PUT | /v1/inventory/policies/{sku} | api/internal_operations.py:2435 | CALLED | BFF/inventory/policies/[sku]/route.ts:25 → lib/inventory-entry.ts:211 |  |
| POST | /v1/inventory/snapshots | api/internal_operations.py:2457 | CALLED | BFF/inventory/snapshots/route.ts:15 → cmp/InventoryEntryForm.tsx:94 |  |
| GET | /v1/inventory/status | api/internal_operations.py:2489 | CALLED | lib/feature-screens.ts:58 |  |
| POST | /v1/ops/order-recommendations | api/internal_operations.py:2497 | CALLED | BFF/orders/route.ts:24 → cmp/OrderProposalStart.tsx:67 |  |
| GET | /v1/ops/order-recommendations | api/internal_operations.py:2537 | CALLED | cmp/OrderProposalSection.tsx:28 |  |
| GET | /v1/order-proposals/{proposal_id} | api/internal_operations.py:2549 | CALLED | lib/manager-catchall-routes.ts:101 → app/store/orders/[proposalId]/page.tsx:26 (서버 직접) |  |
| POST | /v1/order-proposals/{proposal_id}/versions | api/internal_operations.py:2559 | CALLED | lib/manager-catchall-routes.ts:94,110 → cmp/OrderProposalActions.tsx:226 |  |
| POST | /v1/order-proposals/{proposal_id}/export | api/internal_operations.py:2583 | CALLED | lib/manager-catchall-routes.ts:94,110 → cmp/OrderProposalActions.tsx:114 |  |
| POST | /v1/order-proposals/{proposal_id}/manual-order-attestations | api/internal_operations.py:2599 | CALLED | lib/manager-catchall-routes.ts:94,110 → cmp/OrderProposalActions.tsx:300 |  |
| POST | /v1/order-proposals/{proposal_id}/arrival-events | api/internal_operations.py:2629 | CALLED | lib/manager-catchall-routes.ts:94,110 → cmp/OrderProposalActions.tsx:400 |  |
| POST | /v1/ops/franchise-roadmaps | api/internal_operations.py:2655 | TEST_ONLY | BFF/ops/franchise-roadmaps/route.ts:19 → cmp/LiveFeatureSurface.tsx:48 | BFF web/app/api/ops/franchise-roadmaps/route.ts 는 GET 만 내보낸다 / py시험 4건 |
| GET | /v1/ops/franchise-roadmaps | api/internal_operations.py:2675 | CALLED | BFF/ops/franchise-roadmaps/route.ts:19 → cmp/LiveFeatureSurface.tsx:48 |  |
| POST | /v1/inquiries | api/internal_operations.py:2687 | CALLED | BFF/inquiries/route.ts:48 → cmp/SupportInquiry.tsx:253 |  |
| GET | /v1/inquiries | api/internal_operations.py:2701 | CALLED | BFF/inquiries/route.ts:48 → cmp/SupportInquiry.tsx:253 |  |
| GET | /v1/inquiries/{case_id} | api/internal_operations.py:2711 | CALLED | BFF/inquiries/[caseId]/route.ts:33 → cmp/SupportInquiry.tsx:200 |  |
| POST | /v1/inquiries/{case_id}/assign | api/internal_operations.py:2725 | CALLED | BFF/inquiries/[caseId]/[action]/route.ts:55-72 → cmp/SupportInquiry.tsx:229 |  |
| POST | /v1/inquiries/{case_id}/reply | api/internal_operations.py:2745 | CALLED | BFF/inquiries/[caseId]/[action]/route.ts:55-72 → cmp/SupportInquiry.tsx:229 |  |
| POST | /v1/inquiries/{case_id}/confirm | api/internal_operations.py:2765 | CALLED | BFF/inquiries/[caseId]/[action]/route.ts:55-72 → cmp/SupportInquiry.tsx:229 |  |
| POST | /v1/inquiries/{case_id}/close | api/internal_operations.py:2784 | CALLED | BFF/inquiries/[caseId]/[action]/route.ts:55-72 → cmp/SupportInquiry.tsx:229 |  |
| GET | /v1/pos/connections | api/pos_webhooks.py:997 | TEST_ONLY | - | py시험 2건 |
| GET | /v1/pos/events | api/pos_webhooks.py:1007 | TEST_ONLY | - | py시험 2건 |
| POST | /v1/pos/webhooks/{tenant_id}/{connection_id} | api/pos_webhooks.py:1021 | EXTERNAL | src/infrastructure/api/pos_webhooks.py:1-8 (HMAC 서명 웹훅 인입, 모듈 독스트링) ; e2e e2e/qa/api/01-idor.spec.ts:273; e2e/qa/api/01-idor.spec.ts:288 | POS 공급사가 호출. 저장소 안 호출처는 e2e/qa/api/01-idor.spec.ts:273,288 뿐 |
| GET | /v1/pos/reconciliation | api/pos_reconciliation.py:720 | TEST_ONLY | - | py시험 7건 |
| POST | /v1/pos/reconciliation | api/pos_reconciliation.py:750 | TEST_ONLY | - | py시험 10건 |
| POST | /v1/growth/reviews/webhooks/{tenant_id}/{connection_id} | api/review_webhooks.py:102 | EXTERNAL | src/infrastructure/api/review_webhooks.py:1-12 ('외부 리뷰 플랫폼 서명 웹훅') | 리뷰 플랫폼이 호출. 저장소 안 호출처는 py 시험뿐 |
| GET | /v1/dashboard/overview | api/dashboard.py:353 | CALLED | BFF/dashboard/route.ts:91 → cmp/SurfaceClient.tsx:319 |  |
| POST | /v1/growth/reviews | api/growth.py:2361 | TEST_ONLY | - | py시험 8건 |
| GET | /v1/growth/reviews | api/growth.py:2369 | TEST_ONLY | - | py시험 7건 |
| POST | /v1/growth/reviews/{review_id}/draft-reply | api/growth.py:2379 | TEST_ONLY | - | py시험 2건 |
| GET | /v1/growth/review-replies | api/growth.py:2394 | TEST_ONLY | - | py시험 4건 |
| POST | /v1/growth/social-posts/drafts | api/growth.py:2404 | TEST_ONLY | - | py시험 2건 |
| POST | /v1/growth/social-posts/{post_id}/schedule | api/growth.py:2421 | TEST_ONLY | - | py시험 2건 |
| GET | /v1/growth/social-posts | api/growth.py:2437 | CALLED | BFF/growth/social-posts/route.ts:19 → cmp/LiveFeatureSurface.tsx:49 |  |
| PUT | /v1/growth/customers | api/growth.py:2447 | TEST_ONLY | script scripts/seed/seed_franchise_demo.py:2583 | py시험 5건 |
| POST | /v1/growth/customer-segments | api/growth.py:2463 | CALLED | BFF/growth/customer-segments/route.ts:20 → cmp/CampaignPlanForm.tsx:112 |  |
| GET | /v1/growth/customer-segments | api/growth.py:2478 | CALLED-BFF고아 | BFF/growth/customer-segments/route.ts:20 → cmp/CampaignPlanForm.tsx:112 | BFF 고아: UI 는 POST 만 부른다(CampaignPlanForm.tsx:112). GET 호출 0 |
| POST | /v1/growth/campaigns | api/growth.py:2488 | CALLED | BFF/growth/campaigns/route.ts:20 → cmp/CampaignPlanForm.tsx:124 |  |
| GET | /v1/growth/campaigns | api/growth.py:2506 | CALLED-BFF고아 | BFF/growth/campaigns/route.ts:20 → cmp/CampaignPlanForm.tsx:124 | BFF 고아: UI 는 POST 만 부른다(CampaignPlanForm.tsx:124). GET 호출 0 |
| GET | /v1/growth/campaigns/{campaign_id}/dispatch-preview | api/growth.py:2516 | CALLED-BFF고아 | BFF/growth/campaigns/[campaignId]/dispatch-preview/route.ts:25 | BFF 고아: UI 호출 0, 시험도 BFF 단위만 |
| GET | /v1/growth/campaign-opportunities | api/growth.py:2526 | CALLED | lib/feature-screens.ts:88 |  |
| POST | /v1/growth/campaign-opportunities/{opportunity_id}/plans | api/growth.py:2544 | CALLED | BFF/growth/campaign-opportunities/[opportunityId]/plans/route.ts:9 → cmp/CampaignPlanForm.tsx:149 |  |
| POST | /v1/growth/campaigns/{campaign_id}/manual-result-attestations | api/growth.py:2561 | CALLED-BFF고아 | lib/manager-catchall-routes.ts:159 | BFF 고아: UI 호출 0 |
| GET | /v1/growth/campaigns/{campaign_id}/observations | api/growth.py:2578 | CALLED-BFF고아 | lib/manager-catchall-routes.ts:149 | BFF 고아: UI 호출 0 |
| POST | /v1/growth/location-briefs | api/growth.py:2590 | TEST_ONLY | BFF/growth/location-briefs/route.ts:19 → cmp/LiveFeatureSurface.tsx:50 | BFF web/app/api/growth/location-briefs/route.ts 는 GET 만 내보낸다 / py시험 6건 |
| GET | /v1/growth/location-briefs | api/growth.py:2614 | CALLED | BFF/growth/location-briefs/route.ts:19 → cmp/LiveFeatureSurface.tsx:50 |  |
| POST | /v1/growth/location-briefs/{location_id}/scenarios | api/growth.py:2624 | TEST_ONLY | - | py시험 2건 |
| GET | /v1/growth/location-scenarios | api/growth.py:2641 | TEST_ONLY | - | py시험 4건 |
| GET | /v1/manager/briefings/today | api/manager.py:2086 | CALLED | lib/manager-server.ts:45 → lib/manager-server.ts:45 (서버 직접) | REDESIGN(PLAN68) |
| GET | /v1/manager/cases | api/manager.py:2098 | CALLED | lib/manager-server.ts:96 → lib/manager-server.ts:96 (서버 직접) | REDESIGN(PLAN68) |
| GET | /v1/manager/policies | api/manager.py:2117 | CALLED | BFF/manager/policies/route.ts:26 → cmp/DelegationPolicySurface.tsx:135 | REDESIGN(PLAN68) |
| POST | /v1/manager/policies | api/manager.py:2132 | CALLED | BFF/manager/policies/route.ts:26 → cmp/DelegationPolicySurface.tsx:135 | REDESIGN(PLAN68) |
| GET | /v1/manager/policies/{feature_id}/versions | api/manager.py:2146 | CALLED-BFF고아 | BFF/manager/policies/[featureId]/versions/route.ts:27 | BFF 고아: UI 호출 0 (DelegationPolicySurface 는 policies·activate 만) / REDESIGN(PLAN68) |
| POST | /v1/manager/policies/{feature_id}/activate | api/manager.py:2164 | CALLED | BFF/manager/policies/[featureId]/activate/route.ts:33 → cmp/DelegationPolicySurface.tsx:210 | REDESIGN(PLAN68) |
| GET | /v1/manager/connections | api/manager.py:2184 | CALLED-BFF고아 | BFF/manager/connections/route.ts:13 | BFF 고아: UI 호출 0, 서버 직접 호출도 0 / REDESIGN(PLAN68) |
| GET | /v1/manager/action-receipts/{receipt_id} | api/manager.py:2196 | CALLED-BFF고아 | BFF/manager/action-receipts/[receiptId]/route.ts:15 | BFF 고아: UI 호출 0, 서버 직접 호출도 0 / REDESIGN(PLAN68) |
| GET | /v1/manager/cases/{case_id} | api/manager.py:2211 | CALLED | lib/manager-server.ts:67 → lib/manager-server.ts:67 (서버 직접) | REDESIGN(PLAN68) |
| GET | /v1/manager/cases/{case_id}/events | api/manager.py:2218 | CALLED | lib/manager-server.ts:68 → lib/manager-server.ts:68 (서버 직접) | REDESIGN(PLAN68) |
| POST | /v1/manager/cases/{case_id}/acknowledge | api/manager.py:2235 | CALLED | BFF/manager/cases/[caseId]/[command]/route.ts:17-40 → cmp/ManagerCaseDetailSurface.tsx:362 | REDESIGN(PLAN68) |
| POST | /v1/manager/cases/{case_id}/assign | api/manager.py:2247 | CALLED | BFF/manager/cases/[caseId]/[command]/route.ts:17-40 → cmp/ManagerCaseDetailSurface.tsx:362 | REDESIGN(PLAN68) |
| POST | /v1/manager/cases/{case_id}/reassign-requests | api/manager.py:2259 | TEST_ONLY | - | REDESIGN(PLAN68) / py시험 8건 |
| GET | /v1/manager/cases/{case_id}/reassign-requests | api/manager.py:2268 | TEST_ONLY | - | REDESIGN(PLAN68) / py시험 8건 |
| POST | /v1/manager/cases/{case_id}/reopen | api/manager.py:2275 | CALLED | BFF/manager/cases/[caseId]/[command]/route.ts:17-40 → cmp/ManagerCaseDetailSurface.tsx:362 | REDESIGN(PLAN68) |
| POST | /v1/manager/cases/{case_id}/manual-result | api/manager.py:2287 | CALLED | BFF/manager/cases/[caseId]/[command]/route.ts:17-40 → cmp/ManagerCaseDetailSurface.tsx:362 | REDESIGN(PLAN68) |
| POST | /v1/manager/cases/{case_id}/revise-plan | api/manager.py:2299 | CALLED | BFF/manager/cases/[caseId]/[command]/route.ts:17-40 → cmp/ManagerCaseDetailSurface.tsx:362 | REDESIGN(PLAN68) |
| POST | /v1/manager/cases/{case_id}/resume-monitoring | api/manager.py:2311 | CALLED | BFF/manager/cases/[caseId]/[command]/route.ts:17-40 → cmp/ManagerCaseDetailSurface.tsx:362 | REDESIGN(PLAN68) |
| POST | /v1/manager/cases/{case_id}/stop | api/manager.py:2323 | CALLED | BFF/manager/cases/[caseId]/[command]/route.ts:17-40 → cmp/ManagerCaseDetailSurface.tsx:362 | REDESIGN(PLAN68) |
| POST | /v1/manager/cases/{case_id}/takeover | api/manager.py:2332 | CALLED | BFF/manager/cases/[caseId]/[command]/route.ts:17-40 → cmp/ManagerCaseDetailSurface.tsx:362 | REDESIGN(PLAN68) |
| POST | /v1/customer-cases | api/customer_cases.py:981 | CALLED | BFF/customer-cases/route.ts:25 → cmp/CustomerCaseIntake.tsx:76 |  |
| GET | /v1/customer-cases | api/customer_cases.py:992 | CALLED | app/store/inquiries/[caseId]/page.tsx:27; lib/feature-screens.ts:67 |  |
| GET | /v1/customer-cases/{case_id} | api/customer_cases.py:1007 | CALLED | 서버 직접 호출: cmp/CaseDetailShell.tsx:56 (`${upstream}/${caseId}`, upstream 은 app/store/inquiries/[caseId]/page.tsx:27 이 넘김) |  |
| POST | /v1/customer-cases/{case_id}/fact-requests | api/customer_cases.py:1018 | CALLED | BFF/customer-cases/[caseId]/[action]/route.ts:14-20 → cmp/CustomerFactCheck.tsx:116 |  |
| POST | /v1/customer-cases/{case_id}/fact-responses | api/customer_cases.py:1038 | CALLED | BFF/customer-cases/[caseId]/[action]/route.ts:14-20 → cmp/CustomerFactCheck.tsx:143 |  |
| POST | /v1/customer-cases/{case_id}/drafts | api/customer_cases.py:1058 | CALLED | BFF/customer-cases/[caseId]/[action]/route.ts:14-20 → cmp/CustomerReplyForm.tsx:139 |  |
| POST | /v1/customer-cases/{case_id}/manual-publish-attestations | api/customer_cases.py:1078 | CALLED | BFF/customer-cases/[caseId]/[action]/route.ts:14-20 → cmp/CustomerReplyForm.tsx:284 |  |
| POST | /v1/customer-cases/{case_id}/customer-response | api/customer_cases.py:1098 | CALLED-BFF고아 | BFF/customer-cases/[caseId]/[action]/route.ts:14-20 | BFF 고아: BFF 허용목록에는 있으나 UI 호출 0 (customer-intake.ts:58 의 문자열은 목적 상수일 뿐) |
| POST | /v1/customer-cases/{case_id}/resolve | api/customer_cases.py:1118 | CALLED | BFF/customer-cases/[caseId]/[action]/route.ts:14-20 → cmp/CustomerReplyForm.tsx:158 |  |
| POST | /v1/incidents | api/incidents.py:1036 | CALLED | BFF/incidents/route.ts:20 → cmp/IncidentOwnerSurface.tsx:34 ; mobile(동결) mobile/app/index.tsx:815 |  |
| POST | /v1/incidents/manual-signal-attestations | api/incidents.py:1047 | TEST_ONLY | - | py시험 7건 |
| GET | /v1/incidents | api/incidents.py:1061 | CALLED | app/store/incidents/[incidentId]/page.tsx:29; lib/feature-screens.ts:79 ; mobile(동결) mobile/lib/secure-offline-queue.ts:66 |  |
| GET | /v1/incidents/{incident_id} | api/incidents.py:1074 | CALLED | 서버 직접 호출: cmp/CaseDetailShell.tsx:56 (upstream 은 app/store/incidents/[incidentId]/page.tsx:29 이 넘김) |  |
| POST | /v1/incidents/{incident_id}/facts | api/incidents.py:1087 | CALLED-BFF고아 | lib/manager-catchall-routes.ts:115,133 | BFF 고아: IncidentCloseForm 은 acknowledge·manual-attestations·reopen 만 부른다 |
| POST | /v1/incidents/{incident_id}/acknowledge | api/incidents.py:1101 | CALLED | lib/manager-catchall-routes.ts:116,133 → cmp/IncidentCloseForm.tsx:179 |  |
| POST | /v1/incidents/{incident_id}/assign | api/incidents.py:1115 | TEST_ONLY | - | py시험 2건 |
| POST | /v1/incidents/{incident_id}/steps/{step_code}/complete | api/incidents.py:1134 | CALLED-BFF고아 | lib/manager-catchall-routes.ts:138 | BFF 고아: web UI 호출 0 |
| POST | /v1/incidents/{incident_id}/manual-attestations | api/incidents.py:1156 | CALLED | lib/manager-catchall-routes.ts:119,133 → cmp/IncidentCloseForm.tsx:115 |  |
| POST | /v1/incidents/{incident_id}/close | api/incidents.py:1173 | TEST_ONLY | - | py시험 3건 |
| POST | /v1/incidents/{incident_id}/reopen | api/incidents.py:1190 | CALLED | lib/manager-catchall-routes.ts:120,133 → cmp/IncidentCloseForm.tsx:135 |  |
| POST | /v1/incidents/{incident_id}/take-over | api/incidents.py:1204 | CALLED-BFF고아 | lib/manager-catchall-routes.ts:118,133 | BFF 고아: web UI 호출 0 |
| POST | /v1/incidents/{incident_id}/approval-request | api/incidents.py:1218 | TEST_ONLY | - | py시험 4건 |
| GET | /v1/runbooks/{runbook_id}/versions/{version} | api/incidents.py:1240 | TEST_ONLY | - | py시험 1건 |
| POST | /v1/onboarding/workspaces/provisional | api/onboarding.py:1771 | CALLED | app/auth/callback/route.ts:76 |  |
| GET | /v1/onboarding/status | api/onboarding.py:1788 | CALLED | lib/onboarding-server.ts:39 |  |
| GET | /v1/onboarding/stores | api/onboarding.py:1795 | CALLED | lib/onboarding-routes.ts:17 → cmp/StoreRegistrationBoard.tsx:92 |  |
| GET | /v1/onboarding/stores/history | api/onboarding.py:1804 | CALLED | lib/onboarding-server.ts:98 |  |
| POST | /v1/onboarding/stores | api/onboarding.py:1811 | CALLED | lib/onboarding-routes.ts:17 → cmp/StoreRegistrationBoard.tsx:92 |  |
| POST | /v1/onboarding/stores/{store_id}/map-search | api/onboarding.py:1837 | CALLED | lib/onboarding-routes.ts:11,21 → cmp/StoreDetailPanel.tsx:136 |  |
| POST | /v1/onboarding/stores/{store_id}/map-confirm | api/onboarding.py:1847 | CALLED | lib/onboarding-routes.ts:11,21 → cmp/StoreDetailPanel.tsx:109 |  |
| POST | /v1/onboarding/stores/{store_id}/commit | api/onboarding.py:1856 | CALLED | lib/onboarding-routes.ts:11,21 → cmp/StoreDetailPanel.tsx:145 |  |
| GET | /v1/me/entitlements | api/onboarding.py:1863 | CALLED | lib/onboarding-server.ts:65 |  |
| POST | /v1/billing/subscriptions | api/onboarding.py:1870 | CALLED | lib/onboarding-routes.ts:38 → cmp/BillingPanel.tsx:151 |  |
| POST | /v1/billing/subscriptions/cancel | api/onboarding.py:1883 | CALLED | lib/onboarding-routes.ts:42 → cmp/BillingPanel.tsx:108 |  |
| GET | /v1/billing/subscriptions/current | api/onboarding.py:1895 | CALLED | lib/billing-server.ts:12; lib/onboarding-routes.ts:36 → cmp/BillingPanel.tsx:73 |  |
| POST | /v1/billing/payment-methods | api/onboarding.py:1902 | CALLED-BFF고아 | lib/onboarding-routes.ts:44 | BFF 고아: BillingPanel·TossBillingReturn 은 subscriptions·current·cancel 만 부른다. payment-methods 호출 0 |
| POST | /v1/onboarding/staff-phone | api/onboarding.py:1914 | TEST_ONLY | - | py시험 6건 |
| GET | /v1/standards | api/standards.py:242 | CALLED | BFF/standards/route.ts:31 → cmp/StandardConfirmation.tsx:67 |  |
| POST | /v1/standards/confirm | api/standards.py:252 | CALLED | BFF/standards/[decision]/route.ts:15 → cmp/StandardConfirmation.tsx:102 |  |
| POST | /v1/standards/decline | api/standards.py:252 | CALLED | BFF/standards/[decision]/route.ts:16 → cmp/StandardConfirmation.tsx:102 |  |
| POST | /v1/standards/withdraw | api/standards.py:252 | CALLED | BFF/standards/[decision]/route.ts:17 → cmp/StandardConfirmation.tsx:102 |  |
| POST | /v1/assistant/conversations | api/assistant.py:233 | CALLED | BFF/assistant/conversation/route.ts:13 → lib/assistant-transport.ts:146 |  |
| GET | /v1/manager/intents | api/manager_intents.py:426 | CALLED | BFF/manager/intents/route.ts:7 → cmp/ManagerConversationSurface.tsx:321 | REDESIGN(PLAN68) |
| POST | /v1/manager/intents/dismiss | api/manager_intents.py:443 | CALLED | BFF/manager/intents/dismiss/route.ts:11 → cmp/ManagerConversationSurface.tsx:383 | REDESIGN(PLAN68) |
| GET | /v1/manager/intents/{intent_id} | api/manager_intents.py:463 | TEST_ONLY | BFF/manager/intents/confirm/route.ts:11 → cmp/ManagerConversationSurface.tsx:340 | 웹의 /v1/manager/intents/confirm·dismiss 문자열이 경로 매개변수에 우연히 걸린 것. 실제 id 단건 조회 호출처 없음 / REDESIGN(PLAN68) / py시험 13건 web시험 2건 |
| GET | /v1/manager/intents/{intent_id}/family | api/manager_intents.py:471 | TEST_ONLY | - | 시험이 api.path + '/family' 로 조합해 호출: test/unit/api/test_manager_intent_families_api.py:136,367 / REDESIGN(PLAN68) |
| POST | /v1/manager/intents/{intent_id}/corrections | api/manager_intents.py:487 | TEST_ONLY | - | 시험이 api.path + suffix 로 조합해 호출: test/unit/api/test_manager_intent_families_api.py:138,367 / REDESIGN(PLAN68) |
| POST | /v1/manager/intents/{intent_id}/family/adoptions | api/manager_intents.py:536 | TEST_ONLY | - | 시험이 api.path + suffix 로 조합해 호출: test/unit/api/test_manager_intent_families_api.py:138,367 / REDESIGN(PLAN68) |
| POST | /v1/manager/intents/confirm | api/manager_intents.py:578 | CALLED | BFF/manager/intents/confirm/route.ts:11 → cmp/ManagerConversationSurface.tsx:340 | REDESIGN(PLAN68) |
| POST | /v1/manager/intents/{intent_id}/confirm | api/manager_intents.py:595 | TEST_ONLY | - | REDESIGN(PLAN68) / py시험 1건 |
| POST | /v1/manager/conversations | api/manager_conversations.py:260 | CALLED | BFF/manager/conversations/route.ts:16 → cmp/ManagerConversationSurface.tsx:215 | REDESIGN(PLAN68) |
| GET | /v1/manager/conversations | api/manager_conversations.py:281 | CALLED | lib/manager-server.ts:82; lib/manager-server.ts:91 → lib/manager-server.ts:82,91 (서버 직접) | REDESIGN(PLAN68) |
| GET | /v1/manager/conversations/{conversation_id} | api/manager_conversations.py:296 | CALLED | BFF/manager/conversations/[conversationId]/route.ts:11 → cmp/ManagerConversationSurface.tsx:103 | REDESIGN(PLAN68) |
| POST | /v1/manager/conversations/{conversation_id}/messages | api/manager_conversations.py:304 | CALLED | BFF/manager/conversations/[conversationId]/messages/route.ts:22 → cmp/ManagerConversationSurface.tsx:86 | REDESIGN(PLAN68) |
| GET | /v1/manager/conversations/{conversation_id}/messages | api/manager_conversations.py:335 | CALLED | BFF/manager/conversations/[conversationId]/messages/route.ts:22 → cmp/ManagerConversationSurface.tsx:86 | REDESIGN(PLAN68) |
| GET | /v1/me/notification-preferences | api/notification_preferences.py:190 | CALLED | BFF/notification-preferences/route.ts:47 → cmp/NotificationPreferences.tsx:49 |  |
| PUT | /v1/me/notification-preferences | api/notification_preferences.py:198 | CALLED | BFF/notification-preferences/route.ts:47 → cmp/NotificationPreferences.tsx:49 |  |
| POST | /v1/invitations | api/invitations.py:737 | CALLED | BFF/invitations/route.ts:44 → cmp/MemberInvites.tsx:94 |  |
| GET | /v1/invitations | api/invitations.py:754 | CALLED | BFF/invitations/route.ts:44 → cmp/MemberInvites.tsx:94 |  |
| POST | /v1/invitations/{invitation_id}/revoke | api/invitations.py:763 | CALLED | BFF/invitations/[id]/revoke/route.ts:36 → cmp/MemberInvites.tsx:141 |  |
| GET | /v1/invitations/preview | api/invitations.py:772 | CALLED | lib/invite-server.ts:29 |  |
| POST | /v1/invitations/accept | api/invitations.py:786 | CALLED | BFF/invitations/accept/route.ts:58 → cmp/InviteAccept.tsx:57 |  |
| GET | /v1/schedules | api/schedules.py:4604 | CALLED | lib/ops-deep-server.ts:64 → cmp/LiveFeatureSurface.tsx:39 |  |
| POST | /v1/schedules/cycles | api/schedules.py:4622 | CALLED | BFF/schedules/[[...operation]]/route.ts:30 → cmp/ScheduleAuthoring.tsx:190 |  |
| GET | /v1/schedules/cycles/{cycle_id} | api/schedules.py:4630 | CALLED | BFF/schedules/[[...operation]]/route.ts:24 → cmp/ScheduleAuthoring.tsx:71 |  |
| GET | /v1/schedules/me | api/schedules.py:4638 | CALLED | BFF/schedules/me/route.ts:40 → cmp/StaffSchedule.tsx:42 |  |
| GET | /v1/schedules/confirmations/me | api/schedules.py:4668 | CALLED | BFF/schedules/[[...operation]]/route.ts:19 → cmp/ScheduleParticipantAcknowledgement.tsx:34 |  |
| POST | /v1/schedules/confirmations/{confirmation_id}/acknowledgements/me | api/schedules.py:4690 | CALLED | BFF/schedules/[[...operation]]/route.ts:56 → cmp/ScheduleParticipantAcknowledgement.tsx:58 |  |
| PUT | /v1/schedules/cycles/{cycle_id}/availability/me | api/schedules.py:4712 | CALLED | BFF/schedules/[[...operation]]/route.ts:86 → cmp/AvailabilityForm.tsx:87 |  |
| POST | /v1/schedules/cycles/{cycle_id}/drafts | api/schedules.py:4725 | CALLED | BFF/schedules/[[...operation]]/route.ts:37 → cmp/ScheduleAuthoring.tsx:331 |  |
| GET | /v1/schedules/drafts/{draft_id} | api/schedules.py:4739 | CALLED-BFF고아 | BFF/schedules/[[...operation]]/route.ts:24 | BFF 고아: UI 는 /api/schedules/drafts/{id}/approval-request 만 부른다. GET 호출 0 |
| POST | /v1/schedules/drafts/{draft_id}/approval-request | api/schedules.py:4747 | CALLED | BFF/schedules/[[...operation]]/route.ts:48 → cmp/ScheduleApprovalRequest.tsx:35 |  |
| GET | /v1/vacancies | api/schedules.py:4761 | CALLED-BFF고아 | BFF/vacancies/[[...operation]]/route.ts:15 → cmp/StaffAvailabilityReply.tsx:25 | BFF 고아: UI 에 /api/vacancies 목록 호출 0 (StaffAvailabilityReply·VacancyCoordination·VacancyFairnessReview 는 id 하위 경로만 부른다) |
| POST | /v1/vacancies/detect | api/schedules.py:4779 | CALLED-BFF고아 | BFF/vacancies/[[...operation]]/route.ts:43 → cmp/StaffAvailabilityReply.tsx:25 | BFF 고아: UI 에 /api/vacancies/detect 호출 0 |
| GET | /v1/vacancies/{vacancy_id} | api/schedules.py:4787 | CALLED-BFF고아 | BFF/vacancies/[[...operation]]/route.ts:37 → cmp/StaffAvailabilityReply.tsx:25 | BFF 고아: UI 에 /api/vacancies/{id} 단건 호출 0 |
| GET | /v1/vacancies/{vacancy_id}/coordination | api/schedules.py:4795 | CALLED | BFF/vacancies/[[...operation]]/route.ts:21 → cmp/VacancyCoordination.tsx:9 |  |
| GET | /v1/vacancies/{vacancy_id}/me | api/schedules.py:4806 | CALLED | BFF/vacancies/[[...operation]]/route.ts:33 → cmp/StaffAvailabilityReply.tsx:25 ; mobile(동결) mobile/lib/staff-actions.ts:161 |  |
| POST | /v1/vacancies/{vacancy_id}/responses/me | api/schedules.py:4817 | CALLED | BFF/vacancies/[[...operation]]/route.ts:63 → cmp/StaffAvailabilityReply.tsx:70 ; mobile(동결) mobile/lib/secure-offline-queue.ts:79 |  |
| POST | /v1/vacancies/{vacancy_id}/withdrawals/me | api/schedules.py:4833 | CALLED | BFF/vacancies/[[...operation]]/route.ts:66 → cmp/StaffAvailabilityReply.tsx:70 ; mobile(동결) mobile/lib/secure-offline-queue.ts:83 |  |
| POST | /v1/vacancies/{vacancy_id}/objections/me | api/schedules.py:4849 | CALLED | BFF/vacancies/[[...operation]]/route.ts:69 → cmp/StaffAvailabilityReply.tsx:70 ; mobile(동결) mobile/lib/secure-offline-queue.ts:87 |  |
| GET | /v1/vacancies/{vacancy_id}/fairness-reviews | api/schedules.py:4865 | CALLED | BFF/vacancies/[[...operation]]/route.ts:27 → cmp/VacancyFairnessReview.tsx:14 |  |
| POST | /v1/vacancies/{vacancy_id}/fairness-reviews | api/schedules.py:4876 | CALLED | BFF/vacancies/[[...operation]]/route.ts:49 → cmp/VacancyFairnessReview.tsx:72 |  |
| POST | /v1/vacancies/{vacancy_id}/selection-proposals | api/schedules.py:4892 | TEST_ONLY | - | py시험 2건 |
| POST | /v1/vacancies/{vacancy_id}/approval-previews | api/schedules.py:4908 | TEST_ONLY | - | py시험 2건 |
| POST | /v1/vacancies/{vacancy_id}/contact-preparations | api/schedules.py:4924 | CALLED-BFF고아 | BFF/vacancies/[[...operation]]/route.ts:57 → cmp/StaffAvailabilityReply.tsx:25 | BFF 고아: UI 에 contact-preparations 호출 0 |
| GET | /v1/operations/distributions | api/declaration_inbox.py:151 | CALLED | BFF/operation-distributions/[[...operation]]/route.ts:54 → lib/operation-distributions.ts:211 |  |
| GET | /v1/operations/distribution-inbox | api/declaration_inbox.py:162 | CALLED | BFF/operation-distributions/[[...operation]]/route.ts:54 → lib/operation-distributions.ts:211 |  |
| GET | /v1/operations/distributions/{distribution_id} | api/declaration_inbox.py:178 | CALLED | BFF/operation-distributions/[[...operation]]/route.ts:54 → lib/operation-distributions.ts:211 |  |
| GET | /v1/operations/distributions/{distribution_id}/acknowledgements | api/declaration_inbox.py:195 | CALLED | BFF/operation-distributions/[[...operation]]/route.ts:54 → lib/operation-distributions.ts:211 |  |
| POST | /v1/operations/distributions/{distribution_id}/acknowledgements | api/declaration_inbox.py:219 | CALLED | BFF/operation-distributions/[[...operation]]/route.ts:54 → lib/operation-distributions.ts:211 |  |
| GET | /v1/operations/standard-revisions/documents | api/document_revisions.py:106 | CALLED | BFF/standard-revisions/[...operation]/route.ts:10 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| GET | /v1/operations/standard-revisions/documents/{track_id} | api/document_revisions.py:111 | CALLED | BFF/standard-revisions/[...operation]/route.ts:15 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| POST | /v1/operations/standard-revisions/sources | api/document_revisions.py:116 | CALLED | BFF/standard-revisions/[...operation]/route.ts:19 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| GET | /v1/operations/standard-revisions/requests | api/document_revisions.py:131 | CALLED | BFF/standard-revisions/[...operation]/route.ts:11 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| POST | /v1/operations/standard-revisions/requests | api/document_revisions.py:136 | CALLED | BFF/standard-revisions/[...operation]/route.ts:11 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| GET | /v1/operations/standard-revisions/reviews | api/document_revisions.py:151 | CALLED | BFF/standard-revisions/[...operation]/route.ts:12 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| POST | /v1/operations/standard-revisions/reviews/{review_id}/decisions | api/document_revisions.py:156 | CALLED | BFF/standard-revisions/[...operation]/route.ts:24 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| GET | /v1/operations/standard-revisions/reviews/{review_id}/successor | api/document_revisions.py:174 | CALLED | BFF/standard-revisions/[...operation]/route.ts:25 → cmp/DocumentRevisionWorkspace.tsx:12 |  |
| GET | /v1/operations/standards/head | api/operation_standards.py:323 | CALLED | BFF/operation-standards/[[...operation]]/route.ts:34 → cmp/DocumentRevisionWorkspace.tsx:152 |  |
| GET | /v1/operations/standards/sources/{template_id}/{version} | api/operation_standards.py:339 | CALLED | BFF/operation-standards/[[...operation]]/route.ts:39 → cmp/DocumentRevisionWorkspace.tsx:46 |  |
| POST | /v1/operations/standards/drafts | api/operation_standards.py:352 | CALLED | BFF/operation-standards/[[...operation]]/route.ts:42 → cmp/OperationStandardsAuthor.tsx:19 |  |
| GET | /v1/operations/standards/drafts/{draft_id} | api/operation_standards.py:367 | CALLED | BFF/operation-standards/[[...operation]]/route.ts:46 → cmp/OperationStandardsAuthor.tsx:19 |  |
| GET | /v1/operations/standards/drafts/{draft_id}/publication | api/operation_standards.py:372 | CALLED | BFF/operation-standards/[[...operation]]/route.ts:48 → cmp/OperationStandardsAuthor.tsx:19 |  |
| PUT | /v1/operations/standards/drafts/{draft_id} | api/operation_standards.py:382 | CALLED | BFF/operation-standards/[[...operation]]/route.ts:46 → cmp/OperationStandardsAuthor.tsx:19 |  |
| POST | /v1/operations/standards/drafts/{draft_id}/reviews | api/operation_standards.py:396 | CALLED | BFF/operation-standards/[[...operation]]/route.ts:52 → cmp/OperationStandardsAuthor.tsx:187 |  |
| POST | /v1/operations/standards/drafts/{draft_id}/publish | api/operation_standards.py:415 | CALLED | BFF/operation-standards/[[...operation]]/route.ts:55 → cmp/OperationStandardsAuthor.tsx:202 |  |
| GET | /v1/operations/assignable-members | api/operation_sessions.py:2386 | CALLED | lib/operation-routes.ts:35 → cmp/InspectionSessionCreate.tsx:38 |  |
| GET | /v1/operations/declarations/effective | api/operation_sessions.py:2399 | CALLED | lib/operation-routes.ts:32 → cmp/InspectionSessionCreate.tsx:37 |  |
| POST | /v1/operations/templates | api/operation_sessions.py:2418 | CALLED-BFF고아 | lib/operation-routes.ts:68 ; e2e e2e/demo/rehearsal/relay.spec.ts:336; e2e/live/tests/07-operations-and-tasks.spec.ts:57 | BFF 고아: web UI 호출 0. e2e live 시험이 백엔드를 직접 호출해 씨앗 데이터로 사용 |
| GET | /v1/operations/templates/{operation_kind}/versions | api/operation_sessions.py:2431 | CALLED-BFF고아 | lib/operation-routes.ts:48 | BFF 고아: web UI 호출 0 |
| GET | /v1/operations/sessions | api/operation_sessions.py:2449 | CALLED | lib/operation-routes.ts:36; lib/operation-routes.ts:72 → cmp/InspectionSessionList.tsx:43 |  |
| GET | /v1/operations/sessions/{session_id} | api/operation_sessions.py:2469 | CALLED | lib/operation-routes.ts:40 → cmp/InspectionSession.tsx:125 |  |
| POST | /v1/operations/sessions/{session_id}/items/{item_id}/evidence | api/operation_sessions.py:2485 | CALLED | lib/operation-routes.ts:119 → cmp/InspectionSession.tsx:156 |  |
| POST | /v1/operations/sessions/{session_id}/items/{item_id}/waive | api/operation_sessions.py:2507 | CALLED | lib/operation-routes.ts:126 → cmp/InspectionSession.tsx:156 |  |
| POST | /v1/operations/sessions/{session_id}/reassign | api/operation_sessions.py:2529 | CALLED | lib/operation-routes.ts:100 → cmp/InspectionSession.tsx:156 |  |
| POST | /v1/operations/sessions/{session_id}/notification-previews | api/operation_sessions.py:2549 | CALLED-BFF고아 | lib/operation-routes.ts:107 | BFF 고아: InspectionSession 은 open·close·reassign·evidence·waive 만 부른다. notification-previews 호출 0 |
| POST | /v1/operations/sessions | api/operation_sessions.py:2574 | CALLED | lib/operation-routes.ts:36; lib/operation-routes.ts:72 → cmp/InspectionSessionCreate.tsx:74 |  |
| POST | /v1/operations/sessions/{session_id}/open | api/operation_sessions.py:2597 | CALLED | lib/operation-routes.ts:86 → cmp/InspectionSession.tsx:226 |  |
| POST | /v1/operations/sessions/{session_id}/close | api/operation_sessions.py:2613 | CALLED | lib/operation-routes.ts:93 → cmp/InspectionSession.tsx:226 |  |

### 2.2 그 밖의 앱

| 앱 | 메서드 | 경로 | 핸들러 | 분류 | 호출처 | 비고 |
|---|---|---|---|---|---|---|
| worker | GET | /healthz | api/internal_surface.py:159 | EXTERNAL(추정) | `deploy/api/Dockerfile:52` HEALTHCHECK(api·worker 가 같은 이미지) | 같은 이미지를 쓰는 서비스가 모두 이 프로브를 공유한다 |
| worker | GET | /readyz | api/internal_surface.py:165 | EXTERNAL | `.github/workflows/backend-deploy.yml:871`(임시 Job 이 scheduler 신원으로 `/readyz`·`/tick` 호출), `scripts/checks/smoke_worker_route.py:57` | 인증 필요 |
| worker | POST | /tick | api/worker_main.py:138 | EXTERNAL | `infra/terraform/modules/runtime/main.tf:666`(Cloud Scheduler uri), `.github/workflows/backend-deploy.yml:903,910`, `scripts/checks/smoke_worker_route.py:60` | api 앱에는 없다(`api/main.py:481-492`, PLAN_62 D62-04) |
| ops relay | GET | /healthz | api/ops_relay_main.py:130 | EXTERNAL(추정) | 위와 같은 이미지 HEALTHCHECK | |
| ops relay | POST | /pubsub | api/ops_relay_main.py:136 | EXTERNAL | `infra/terraform/modules/ops/main.tf:124`(Pub/Sub push endpoint) | |
| sandbox control | GET | /healthz | api/sandbox_control_main.py:67 | EXTERNAL(추정) | 위와 같은 이미지 HEALTHCHECK | |
| sandbox control | POST | /v1/workspaces | api/sandbox_control.py:380 | CALLED | `src/infrastructure/sandbox/remote.py:655` | 설정된 경우만 존재 |
| sandbox control | POST | /v1/workspaces/{workspace_id}/execute | api/sandbox_control.py:440 | CALLED | `src/infrastructure/sandbox/remote.py:733` | |
| sandbox control | DELETE | /v1/workspaces/by-request/{request_id} | api/sandbox_control.py:501 | CALLED | `src/infrastructure/sandbox/remote.py:799` | |
| sandbox control | DELETE | /v1/workspaces/{workspace_id} | api/sandbox_control.py:517 | CALLED | `src/infrastructure/sandbox/remote.py:797` | |
| sandbox control | GET | /v1/executions/by-request/{request_id} | api/sandbox_control.py:531 | CALLED | `src/infrastructure/sandbox/remote.py:521,998` | |
| sandbox control | POST | /v1/probes/health | api/sandbox_control.py:622 | CALLED(추정) | `src/infrastructure/sandbox/remote.py:446-493`(경로는 `health_path` 설정값) | 기본값이 설정값과 같은지는 확인하지 못했다 |
| sandbox control | POST | /v1/probes/execution | api/sandbox_control.py:623 | CALLED(추정) | 위와 같다(`execution_path` 설정값) | |
| sandbox control(미설정) | GET·POST·DELETE | /v1/{control_path:path} | api/sandbox_control_main.py:81,92 | 해당 없음 | 호출처 없음이 정상 | 제어 자격증명이 없을 때 503 을 주는 fallback |
| web(BFF) | POST | /api/test/session | BFF/test/session/route.ts:35 | TEST_SURFACE | e2e 27곳(`e2e/fixtures/auth.setup.ts:12` 등) | 운영에서 404(`:36`). 인증 우회 목록에도 올라 있다(`lib/supabase/proxy.ts:24`) |
| web(BFF) | POST | /api/test/seed | BFF/test/seed/route.ts:12 | TEST_SURFACE | e2e 2곳 | 운영에서 404(`:13`) |

## 3. TEST_ONLY·NONE 의 함께 지울 수 있는 코드와 시험

이 절은 삭제를 권하지 않는다. TEST_ONLY 69개와 NONE 3개를 지운다고 가정했을 때 함께 사라지거나 고쳐야 하는 자리를 1단계까지만 따라간 목록이다. 판단에 같이 봐야 하는 `CALLED-BFF고아` 23개와 `CALLED-MOBILE만` 2개는 3.4 에 따로 모았다. PLAN68 `/v1/manager/*` 는 3.3 의 manager 행과 3.4 에 REDESIGN 표시만 달았다.

### 3.1 읽는 법과 확실도

- 핸들러 줄은 2절과 같은 장식자 줄이다. 서비스 메서드, Body·DTO 클래스, 유스케이스 줄은 정의가 시작되는 줄이다.
- "라우트 전용"은 같은 이름의 심볼을 `src/` 전체에서 단어 단위로 세어 참조 파일이 정의 파일과 그 핸들러뿐일 때 붙였다. 이름 단위 확인이므로 동명 이종 심볼은 표에 따로 적었다. 다른 파일이 문자열이나 `getattr` 로 부르는 경우는 잡지 못한다. (확실은 이름 단위까지, 동적 호출은 추정)
- 시험 열은 그 route 경로 문자열이 나오는 `test/`·`e2e/` 파일이다. 파일 단위 후보이므로 같은 파일 안의 다른 시험 함수는 남는다. 경로를 조합해 부르는 시험(`root + "/approve"` 꼴)은 따로 확인해 표시했다.
- 서비스 메서드가 다른 route 와 공유되는 경우는 "공유"라고 적고 지울 목록에서 뺐다.

### 3.2 모든 삭제에 공통으로 따라오는 작업

| 자리 | 근거 | 영향 |
|---|---|---|
| OpenAPI 계약 파일 | `test/unit/api/test_openapi_types_generation.py:16-20` 가 `lib/api/generated.ts` 가 생성 결과와 바이트 단위로 같은지 검사한다. 재생성 명령은 `web/package.json:9`(`pnpm api:generate`), 생성기는 `scripts/tools/generate_openapi_types.py` | route 하나라도 지우면 재생성하지 않는 한 시험이 실패한다. (확실) |
| 플래그 매핑 | `api/feature_flags.py:54-55`(`_CAMPAIGN_RESULT_RE`)가 `growth/campaigns/{id}/manual-result-attestations\|observations` 를 개별 정규식으로 적는다. 나머지는 접두사 분기(`:162`, `:176` 등)다 | 접두사 분기는 route 를 지워도 깨지지 않는다. 정규식으로 개별 경로를 적은 자리만 같이 정리해야 한다. (확실) |
| 게이트 범위 시험 | `test/unit/api/test_plan40_route_gate_coverage.py:139-146` 는 `UNGATED_PREFIXES`(`:33-59`, 해당 접두사는 `:40,42,43,52`)에 있는데 route 가 하나도 없는 접두사를 실패로 본다 | `/v1/evals`(CALLED 2개), `/v1/governance`(반출 9개), `/v1/control`, `/v1/pos`(웹훅 EXTERNAL)는 지운 뒤에도 route 가 남으므로 깨지지 않는다. 자동화 계열 `:109-136` 은 `/v1/agent-runs`·`/v1/automations`·`/v1/automation-inbox` 의 GET 이 한 플래그로 묶이는지 `required_plan40_flag` 로 검사하며 route 존재는 보지 않는다. (확실) |
| BFF 경로 대조 | `test/harness/test_bff_backend_path_parity.py:272-292` 가 BFF 상류 경로 40개 이상, 백엔드 경로 50개 이상, 허용목록 9개 이상, `path:` 명명인자 35개 이상, 자리인자 10개 이상의 하한을 둔다 | BFF 고아를 정리하면 허용목록 몫이 줄어 하한에 걸릴 수 있다. 현재 값은 시험을 돌려 보지 않았다. (추정) |
| 쓰기 봉투 대조 | `test/harness/test_write_envelope_parity.py:66-70`(`_DATA_ENVELOPE_MODELS`)가 `OperationTemplateFeatureEnvelopeDTO`·`OperationNotificationPreviewFeatureEnvelopeDTO` 등을 모델 이름으로 등재한다. `:105-110`(`_ODD_ONE_OUT`)은 `/v1/incidents/{incident_id}/approval-request` 를 "부르는 화면이 0장"이라는 사실과 함께 등재한다. 쓰기 route 하한은 `:307`(100개) | 해당 route·DTO 를 지우면 등재 항목도 같이 지워야 한다. 하한 100개는 현재 쓰기 route 수를 읽지 못해 여유를 모른다. (확실은 등재 위치, 여유는 추정) |
| route 열거 시험 | `test/unit/api/test_feature_gate_families.py`, `test/unit/api/test_plan40_feature_flags.py` 가 아래 표의 여러 경로 문자열을 직접 적는다 | 해당 줄을 같이 고쳐야 한다. (확실) |
| DB 스키마 | 이 조사는 마이그레이션을 따라가지 않았다 | route 를 지워도 표·트리거는 남는다. 스키마 정리는 별도 판단이다 |

### 3.3 TEST_ONLY·NONE 묶음별 목록

| 묶음 (분류) | route | 핸들러 | 함께 지울 수 있는 코드 (정의 줄, 라우트 전용) | 함께 고칠 시험 | 주의 |
|---|---|---|---|---|---|
| evals (TEST_ONLY 15) | `POST model-versions`, `GET model-versions`, `POST attestations`, `POST datasets`, `GET datasets`, `POST feedback-events`, `POST datasets/{id}/tombstone`, `POST runs`, `POST datasets/{id}/cases`, `GET runs/{job_id}`, `POST experiments`, `POST experiments/{id}/evaluate`, `POST experiments/{id}/review`, `POST promotions`, `POST promotions/{id}/canary` | `api/eval_promotion.py:2016-2250` | Body 12개: `ModelVersionBody:1794`, `EvalAttestationBody:1807`, `EvalDatasetBody:1815`, `RuntimeFeedbackBody:1831`, `EvalRunBody:1842`, `ExperimentBody:1848`, `ExperimentEvaluationBody:1876`, `ExperimentReviewBody:1881`, `GoldenCaseBody:1886`, `PromotionProposalBody:1957`, `CanaryBody:1972`, `TombstoneBody:1976`. 같은 파일의 서비스 메서드: `register_model_version:776`, `list_model_versions:832`, `create_candidate_attestation:493`, `create_dataset:578`, `list_datasets:649`, `tombstone_dataset:662`, `record_runtime_feedback:686`, `enqueue_eval_run:845`, `get_eval_job:907`, `create_experiment:922`, `curate_golden_case:1028`. 유스케이스 `build_eval_dataset`(`application/use_cases/phase2_foundations.py:331`)는 `api/eval_promotion.py:635`(`create_dataset` 안)에서만 쓰고, `propose_promotion`(`:389`)은 `api/eval_promotion.py:1145`(`propose` 안)에서만 쓴다. | `test/integration/test_eval_promotion_api_pg.py`, `test/unit/api/test_golden_eval_api.py`, 유스케이스 단위 시험 `test/unit/phase2/test_foundations.py`(추정, `evaluate_canary` 시험이 같은 파일에 있다) | 웹이 부르는 `GET /v1/evals/promotions`(`:2224`)와 `POST .../decision`(`:2235`)은 남는다. `approve_promotion`(`phase2_foundations.py:460`)은 `decide`(`api/eval_promotion.py:1254-1443`, 호출 `:1414`)가 쓰므로 남는다. `evaluate_canary` 유스케이스(`phase2_foundations.py:494`)는 `_evaluate_canary`(`api/eval_promotion.py:1480-1763`, 호출 `:1636`)가 부르고, 시스템 경로 `evaluate_canary=service.evaluate_canary_system`(`composition/runtime.py:962`, `runtime/canary.py:422`)이 같은 서비스를 쓰는 것으로 보이므로 남긴다. 두 경로가 `_evaluate_canary` 를 공유하는지는 읽지 못했다(추정). `evaluate_experiment:983`·`review_experiment:1005` 는 `evaluation/experiment_gate.py:385,271` 에 같은 이름이 있어 위임 관계를 읽지 못했다(추정). `propose:1059`·`evaluate_canary:1445` 는 이름이 흔해 다른 심볼과 구분하지 못했고 각각 `POST promotions`·`POST promotions/{id}/canary` 핸들러(`:2203`, `:2253`)가 부른다. |
| governance 동의·파기 (TEST_ONLY 9 + NONE 3) | `POST/GET consent-terms`, `POST/GET consent-events`, `GET consent-current`(NONE), `POST purge`, `GET purge/{id}`, `POST purge/{id}/approve`, `POST purge/{id}/execute`, `POST purge/{id}/items/{item_id}`, `POST purge/{id}/reconcile`(NONE), `POST purge/{id}/retry`(NONE) | `api/governance.py:130-372` | Body 6개: `ConsentTermBody:34`, `ConsentEventBody:47`, `PurgePlanBody:68`, `PurgeOutcomeBody:77`, `PurgeApprovalBody:82`, `PurgeExecuteBody:87`. 저장소 `infrastructure/governance/store.py` 의 `create_consent_term:401`, `list_consent_terms:467`, `append_consent_event:495`, `list_consent_events:532`, `current_consent:560`, `plan_purge:958`, `approve_purge:1225`, `execute_purge:1268`, `get_purge:1490`, `record_purge_outcome:1506`, `reconcile_purge:1559`, `retry_purge:1669`. 이 12개는 `src/` 안 참조가 `api/governance.py` 와 `store.py` 정의뿐이다. 내부 보조 `_read_purge:1128`, `_tenant_query_for_kind:1102`, `_require_executable:1262`, `_execute_item:1319`, `_persist_effect:1443` 은 purge 전용으로 보인다(추정). `is_purged:1704` 는 `src/` 안 호출처가 0이다(확실, 정의만 있음) | `test/unit/api/test_governance_api.py`(HTTP, `:155-175` 에서 경로 조합 호출), 저장소를 직접 부르는 `test/integration/test_governance_lifecycle_pg.py`, `test_governance_purge_effects_pg.py`, `test_governance_return_artifact_pg.py`, `test_purge_parent_scope_pg.py` | NONE 3개는 `test/` 어디에도 경로 문자열이 없다. 단 `consent-current`·`reconcile`·`retry` 의 저장소 메서드는 위 integration 시험이 직접 부른다. 동의 쓰기 로직은 `infrastructure/governance/consent.py`(`PostgresConsentStore`)에 있고 제품 표면 `api/control_plane.py:27` 이 쓰므로 남는다. 반출(offboarding) route 9개(`api/governance.py:206-285`)와 `store.py:586-940` 는 웹이 부르므로 남고, 도메인 서비스 `domain/services/governance.py` 는 `consent.py:15`, `return_artifact.py:26`, `store.py:27` 이 쓰므로 남는다. (확실) |
| growth (TEST_ONLY 10) | `POST reviews`, `GET reviews`, `POST reviews/{id}/draft-reply`, `GET review-replies`, `POST social-posts/drafts`, `POST social-posts/{id}/schedule`, `PUT customers`, `POST location-briefs`, `POST location-briefs/{id}/scenarios`, `GET location-scenarios` | `api/growth.py:2361-2641` | Body: `ReviewIngestBody:157`, `BrandVoiceBody:131`, `SocialDraftBody:163`, `SocialScheduleBody:171`, `CustomerBody:186`, `LocationBriefBody:501`, `LocationScenarioBody:508`. 같은 파일의 서비스 메서드: `ingest_review_batch:672`, `list_reviews:722`, `create_review_reply:736`, `list_review_replies:774`, `create_social_draft:790`, `schedule_social_draft:840`, `save_customer:912`, `create_location_brief:2005`, `create_location_scenario:2049`, `list_location_scenarios:2114` | `test/integration/test_growth_api_pg.py`, `test/unit/api/test_feature_gate_families.py`. `reviews` 계열은 리뷰 웹훅 시험도 같은 경로 문자열을 쓴다(`test/security/test_review_webhook_authority.py`, `test_review_webhook_route.py`, `test/integration/test_review_webhook_pg.py`, `test/readiness/test_plan40_connector_boundaries.py`) | `PUT /v1/growth/customers` 는 시드 스크립트 `scripts/seed/seed_franchise_demo.py:2583` 가 부른다. 먼저 스크립트를 고쳐야 한다. 웹훅 수신(EXTERNAL, `api/review_webhooks.py`)이 `reviews` 에 적재한 것을 읽는 HTTP 경로가 `GET reviews` 뿐이라면 지운 뒤 읽는 경로가 없어진다(읽는 곳 확인은 하지 않았다, 추정). `POST location-briefs` 와 `POST ops/franchise-roadmaps` 는 BFF 가 GET 만 내보낸다(2절 비고). |
| manager · REDESIGN (TEST_ONLY 7) | `POST/GET cases/{id}/reassign-requests`, `GET intents/{id}`, `GET intents/{id}/family`, `POST intents/{id}/corrections`, `POST intents/{id}/family/adoptions`, `POST intents/{id}/confirm` | `api/manager.py:2259,2268`, `api/manager_intents.py:463,471,487,536,595` | `record_reassignment:849`, `reassignment_head:866`, `CaseReassignRequestDTO:145`(`api/manager.py`). `IntentDraftDTO:152`, `IntentFamilyReviewDTO:247`, `IntentCorrectionBody:203`, `IntentCorrectionReceiptDTO:255`, `IntentFamilyAdoptionBody:222`, `IntentFamilyAdoptionReceiptDTO:267`, `IntentReviewBody:85`, `IntentCommandDTO:197`(`api/manager_intents.py`). `prepare_correction`(`application/use_cases/manager_intent_families.py:38`)과 `adopt`(`:53`)는 포트 `domain/interfaces/ports/manager_intent_families.py:20,43`, 저장소 `persistence/manager_intent_family_repository.py:375,510` 로 이어지며 `src/` 안 호출처가 이 route 뿐이다. | `test/unit/api/test_manager_intent_families_api.py`(`:136,138,367` 에서 경로 조합 호출), `test/integration/test_manager_intent_families_pg.py`, `test/unit/application/test_manager_intent_families.py`, `test/unit/api/test_manager_instruction_conflicts_api.py`, `test/integration/test_manager_intents_api_pg.py` 일부 | PLAN68 재설계 대상이다. 삭제 판단은 하지 않았다. `confirm` 유스케이스(`application/use_cases/manager_intents.py:69`)는 배치 `POST intents/confirm`(CALLED, `api/manager_intents.py:578`)과 공유라 남는다. 시험 파일 후보 중 `test_manager_intents_api_pg.py` 등은 `GET intents/{id}` 문자열이 다른 route 시험에도 걸려 오탐일 수 있다. |
| automations (TEST_ONLY 5) + automation-inbox (1) | `POST /v1/automations`, `GET /v1/automations`, `POST .../{id}/enable`, `POST .../{id}/disable`, `POST .../{id}/events`, `GET /v1/automation-inbox` | `api/automation.py:613,629,637,647,657`, `api/operations.py:3452` | `AutomationCreateBody:567`, `AutomationEventBody:576`, 서비스 `set_enabled:493`, `trigger_event:511`(`api/automation.py`, 라우트 전용). `list_automation_inbox:2115`(`api/operations.py`, 라우트 전용). 서비스의 `create`·`list`(`api/automation.py:473`)는 이름이 흔해 다른 심볼과 구분하지 못했다. | `test/integration/test_automation_registry_api_pg.py`, `test/security/test_automation_service_identity.py`, `test/integration/test_automation_to_graph_run_pg.py`(서비스 직접 호출), `test/unit/domain/test_default_automations.py`, `e2e/qa/api/01-idor.spec.ts:142`(IDOR 시험), `test/unit/api/test_plan40_route_gate_coverage.py`, `test/unit/api/test_plan40_feature_flags.py` | 레포 스스로 `POST /v1/automations` 의 웹 BFF 호출자가 0건이라고 적었다(`src/domain/services/default_automations.py:11`, `scripts/workers/run_automation_scheduler.py:34-38`, `src/infrastructure/composition/parts.py:2809`). `automation-inbox` 도 소비자가 없다고 시험 문서가 적었다(`test_plan40_route_gate_coverage.py:118`). 기본 자동화 등록은 HTTP 가 아니라 `src/infrastructure/runtime/automation_provisioning.py` 가 한다(이 파일이 존재함만 확인, 호출 경로는 추정). |
| incidents (TEST_ONLY 4) + runbooks (1) | `POST manual-signal-attestations`, `POST {id}/assign`, `POST {id}/close`, `POST {id}/approval-request`, `GET /v1/runbooks/{id}/versions/{v}` | `api/incidents.py:1047,1115,1173,1218,1240` | 서비스 `ingest_manager_signal_attestations:639`, `attest_closure:809`, `prepare_contact_preview:916`, `get_runbook:953`(라우트 전용). Body·DTO: `IncidentSignalIntakeBody:121`, `IncidentSignalIntakeDTO:286`, `ClosureAttestationBody:152`, `IncidentContactPreviewBody:181`, `IncidentContactPreviewDTO:299`, `ReviewedRunbookDTO:319`. `assign` 핸들러(`:1115`)는 `acknowledge` 서비스를 공유하므로 핸들러와 `AcknowledgeBody:139` 중 `assign` 전용 부분만 정리 대상이다. | `test/unit/api/test_incidents_api.py`, `test/integration/test_incident_pg.py`, `test/readiness/test_plan40_connector_boundaries.py`, `test/harness/test_write_envelope_parity.py:105-110`(`approval-request` 등재), `test/harness/test_bff_backend_path_parity.py` | 웹은 마감을 `manual-attestations`(`lib/manager-catchall-routes.ts:119`)로 하고 `close` 는 부르지 않는다. 두 route 가 같은 일을 하는지는 읽지 못했다. `IncidentMutationDTO:277` 은 CALLED route 도 쓰므로 남는다. |
| control (TEST_ONLY 4) | `GET/PUT /v1/control/tenant-policy`, `GET /v1/control/quota-status`, `GET /v1/control/stores` | `api/control_plane.py:868,876,892,960` | `get_policy:205`, `update_policy:219`, `quota_status:261`, `TenantPolicyBody:72`(`api/control_plane.py`, 라우트 전용). `get_policy` 와 같은 이름이 `billing/policy.py:233` 에 있다(다른 심볼). `list_stores:377` 은 `onboarding.py`, `main.py` 등에도 같은 이름이 있어 구분하지 못했다. | `test/integration/test_control_plane_api_pg.py`, `test/integration/test_tenant_quota.py`, `e2e/qa/api/01-idor.spec.ts:330`(`PUT tenant-policy` 교차 테넌트 시험), `test/integration/test_member_lifecycle_pg.py`, `test_member_roster_pg.py`(`control/stores`) | `tenant-policy` PUT 은 월 예산·허용 모델을 바꾸는 운영 설정 입구다. 외부 운영 도구가 부를 가능성을 배제하지 못했다(4절). |
| pos (TEST_ONLY 4) | `GET /v1/pos/connections`, `GET /v1/pos/events`, `GET /v1/pos/reconciliation`, `POST /v1/pos/reconciliation` | `api/pos_webhooks.py:997,1007`, `api/pos_reconciliation.py:720,750` | `list_connections:546`, `list_event_markers:576`(`pos_webhooks.py`, 라우트 전용), `list_events:582`, `submit:359`, `PosReconciliationRequest:68`(`pos_reconciliation.py`). `list_events`·`submit` 은 이름이 흔해 `manager_case_repository.py:626`, `document_revisions.py:137` 등 다른 심볼과 구분하지 못했다. | `test/integration/test_pos_webhook_api_pg.py`, `test/integration/test_pos_reconciliation_pg.py` | 같은 파일의 웹훅 수신(EXTERNAL)은 남는다. |
| 그 밖 (TEST_ONLY 11 중 위에 안 든 것) | `POST /v1/attendance/sessions`, `POST/GET /v1/labor/payslips`, `DELETE /v1/knowledge/documents/{doc_id}`, `POST /v1/ops/store-metrics`, `POST /v1/ops/franchise-roadmaps`, `POST /v1/onboarding/staff-phone`, `POST /v1/vacancies/{id}/selection-proposals`, `POST /v1/vacancies/{id}/approval-previews` | `api/operations.py:3086,3406,3421`, `api/knowledge.py:385`, `api/internal_operations.py:2355,2655`, `api/onboarding.py:1914`, `api/schedules.py:4892,4908` | `submit_attendance:658`, `AttendanceSessionBody:178`, `create_payslip:1854`, `list_payslips:1940`, `PayslipBody:280`(`operations.py`). `request_purge:304`(`knowledge.py`). `save_store_metrics:708`, `StoreMetricsBody:92`, `create_franchise_roadmap:1518`, `FranchiseRoadmapBody:284`(`internal_operations.py`). `record_staff_phone:1525`, `StaffPhoneBody:389`, `StaffPhoneDTO:394`(`onboarding.py`). `propose_vacancy_selection:3241`, `VacancySelectionProposalBody:820`, `create_vacancy_approval_preview:3389`, `VacancyApprovalPreviewBody:800`(`schedules.py`). 모두 라우트 전용이다. | `test/integration/test_employee_operations_api_pg.py`, `test/unit/api/test_payslip_disclosure_boundary.py`, `test/integration/test_knowledge_upload_pg.py`, `test/security/test_knowledge_upload_authz.py`, `test/integration/test_internal_operations_api_pg.py`, `test/integration/test_onboarding_api_pg.py`, `test/integration/test_schedule_api_pg.py`, `test/unit/api/test_schedule_api.py`, `test/integration/test_schedule_vacancy_partial_response_pg.py` | `POST /v1/attendance/sessions` 는 시드 스크립트 `scripts/seed/seed_franchise_demo.py:1882` 가 부른다. 급여명세서 적재는 HTTP 가 아니라 `application/use_cases/run_payroll.py:142` 가 `payslips` 에 넣는다(확실). `VacancyArtifactDTO:396` 은 다른 vacancy route 도 쓰므로 남는다. `request_purge:304` 는 이름이 purge 지만 `knowledge.py` 안 문서 삭제 요청 서비스다. |

### 3.4 CALLED-BFF고아 23개와 CALLED-MOBILE만 2개

백엔드 route 는 BFF 가 부르지만 그 BFF 경로를 부르는 UI 가 없는 것들이다. 백엔드만 지우면 BFF 가 404 나 502 를 받으므로 웹 쪽 허용목록과 시험도 같이 정리해야 한다. 시험 열은 3.3 과 같은 기준(경로 문자열이 나오는 파일)이다.

| 백엔드 route (핸들러) | 함께 지울 백엔드 코드 | 웹 쪽 정리 대상 | 시험 |
|---|---|---|---|
| `POST /v1/grants/dossiers/{id}/answers` (`api/grants.py:2208`) | `answer_dossier:1640`, `GrantDossierAnswersBody:221` | `lib/manager-catchall-routes.ts:50,73`(허용목록), `lib/manager-bff.ts:508,850`(`dossier-answers`). `lib/dossier-actions.ts:158-172` 가 `answer_safe_facts` 를 의도적으로 뺐다 | `test/unit/api/test_grants_api.py`, `test/integration/test_dossier_case_pg.py`, `web/lib/manager-catchall-routes.test.ts` |
| `GET .../campaigns/{id}/dispatch-preview` (`api/growth.py:2516`) | `campaign_dispatch_preview:1139` | `BFF/growth/campaigns/[campaignId]/dispatch-preview/route.ts` 파일 전체 | `test/integration/test_growth_api_pg.py`, `test/security/test_campaign_direct_dispatch_forbidden.py` |
| `GET .../campaigns/{id}/observations`, `POST .../campaigns/{id}/manual-result-attestations` (`api/growth.py:2578,2561`) | `campaign_observations:1981`, `attest_manual_campaign_result:1847`, `CampaignObservationListDTO:477`, `ManualCampaignResultBody:378`, `ManualCampaignResultDTO:427`, `feature_flags.py:54-55` | `lib/manager-catchall-routes.ts:148-160`, `lib/manager-bff.ts:531,1022`(`campaign-manual-result`), `BFF/growth/campaigns/[campaignId]/[action]/route.ts` | `test/unit/api/test_campaign_opportunity_api.py`, `test/integration/test_campaign_opportunity_api_pg.py`, `test/security/test_campaign_direct_dispatch_forbidden.py`, `test/harness/test_write_envelope_parity.py` |
| `GET /v1/growth/customer-segments`, `GET /v1/growth/campaigns` (`api/growth.py:2478,2506`) | `list_customer_segments:1046`, `list_campaigns:1125` | `BFF/growth/customer-segments/route.ts`, `BFF/growth/campaigns/route.ts` 의 GET 분기(UI 는 POST 만 부른다) | `test/integration/test_growth_api_pg.py`, `test/integration/test_campaign_opportunity_api_pg.py`, `e2e/qa/api/01-idor.spec.ts:167`(`GET campaigns` IDOR 시험) |
| `GET /v1/manager/policies/{feature}/versions`, `GET /v1/manager/connections`, `GET /v1/manager/action-receipts/{id}` · REDESIGN (`api/manager.py:2146,2184,2196`) | `policy_versions:1049`, `connections:1661`, `action_receipt:1699`, `DelegationPolicyListDTO`, `ManagerConnectionListDTO`, `ActionReceiptDTO`(`api/manager_contracts.py:614,505,515`). `connections` 는 이름이 흔하다 | `BFF/manager/policies/[featureId]/versions/route.ts`, `BFF/manager/connections/route.ts`, `BFF/manager/action-receipts/[receiptId]/route.ts` | `web/app/api/manager/policies/policy-version-routes.test.ts`, `web/app/api/manager/manager-evidence-routes.test.ts`, `test/unit/api/test_manager_api.py`, `test/integration/test_delegation_policy_pg.py` |
| `POST /v1/customer-cases/{id}/customer-response` (`api/customer_cases.py:1098`) | `reopen:861`(`api/incidents.py:848` 에 같은 이름의 다른 메서드), `ReopenBody:189` | `BFF/customer-cases/[caseId]/[action]/route.ts:14-20` 허용목록, `lib/manager-bff.ts:513,930`(`customer-reopen`) | `test/unit/api/test_customer_cases_api.py`, `test/integration/test_customer_case_api_pg.py` |
| `POST /v1/incidents/{id}/facts`, `POST .../take-over`, `POST .../steps/{code}/complete` (`api/incidents.py:1087,1204,1134`) | `add_fact:707`, `take_over:882`(`runtime/manager_case_control.py` 에 같은 이름), `complete_step:771`, `FactBody:127`, `TakeoverBody:167`, `RunbookStepBody:145` | `lib/manager-catchall-routes.ts:115-118,133-139` | `test/unit/api/test_incidents_api.py`, `test/integration/test_incident_pg.py` |
| `GET /v1/schedules/drafts/{id}` (`api/schedules.py:4739`) | `draft_detail:2294`, `ScheduleDraftEnvelopeDTO:298` | `BFF/schedules/[[...operation]]/route.ts:24` 의 `drafts` GET 분기 | `test/integration/test_schedule_api_pg.py` 등 8개 파일 |
| `GET /v1/vacancies`, `GET /v1/vacancies/{id}`, `POST /v1/vacancies/detect`, `POST /v1/vacancies/{id}/contact-preparations` (`api/schedules.py:4761,4787,4779,4924`) | `vacancies:2659`(이름이 흔함), `vacancy_detail:3875`, `detect_vacancies:2536`, `prepare_vacancy_contact:3324`, `VacancyEnvelopeDTO:335`, `VacancyDetailEnvelopeDTO:436`, `DetectVacanciesBody:739`, `VacancyContactPreparationBody:825`, `VacancyContactPreparationDTO:856` | `BFF/vacancies/[[...operation]]/route.ts:15,37,43,57`, `lib/manager-bff.ts:498,800`(`vacancy-detect`) | `web/app/api/vacancies/[[...operation]]/route.test.ts`, `test/integration/test_manager_contact_preparation_api_pg.py`, `test/integration/test_schedule_artifact_privacy_pg.py`, `test/harness/test_write_envelope_parity.py` |
| `POST /v1/operations/templates`, `GET .../templates/{kind}/versions`, `POST .../sessions/{id}/notification-previews` (`api/operation_sessions.py:2418,2431,2549`) | `create_template:726`, `template_versions:815`, `create_notification_preview:2215`, `TemplateCreateBody:147`, `NotificationPreviewBody:275`, `OperationTemplateFeatureEnvelopeDTO:464`, `OperationTemplateVersionsFeatureEnvelopeDTO:468`, `OperationNotificationPreviewFeatureEnvelopeDTO:512` | `lib/operation-routes.ts:44-48,67-68,104-110` | `web/lib/operation-routes.test.ts`, `test/unit/api/test_operation_sessions_api.py`, `test/integration/test_operation_session_list_pg.py`, `test/security/test_operation_evidence_scope.py`, `test/harness/test_bff_backend_path_parity.py`, `test/harness/test_write_envelope_parity.py:69`. 먼저 e2e 3곳이 `POST /v1/operations/templates` 로 씨앗 데이터를 만든다(`e2e/live/tests/07-operations-and-tasks.spec.ts:57`, `09-checklist-and-inventory.spec.ts:97`, `e2e/demo/rehearsal/relay.spec.ts:336`) |
| `POST /v1/billing/payment-methods` (`api/onboarding.py:1902`) | `register_payment_method:1477`, `PaymentMethodBody:259`. `PaymentMethodDTO:265` 는 다른 곳도 쓰는지 확인하지 못했다 | `lib/onboarding-routes.ts:44` | `test/integration/test_billing_methods_pg.py`, `test/integration/test_paid_feature_enforcement_pg.py` |
| `POST /v1/ops/demand-forecasts` (`api/internal_operations.py:2388`) | `create_demand_forecast:783`, `DemandForecastBody:117` | `BFF/ops/demand-forecasts/route.ts` 의 POST 분기. 시드 스크립트 `scripts/seed/seed_franchise_demo.py:2620` 도 부른다 | `test/integration/test_internal_operations_api_pg.py`, `test/unit/api/test_feature_gate_families.py` |
| `POST /v1/attendance/corrections/{id}/dispute`, `.../withdraw` · CALLED-MOBILE만 (`api/operations.py:3236,3256`) | `dispute_attendance_correction:1328`, `withdraw_attendance_correction:1382`, `AttendanceCorrectionDisputeBody:363`, `AttendanceCorrectionWithdrawBody:376`. `AttendanceCorrectionDTO:399` 는 다른 route 도 쓰므로 남는다 | `BFF/attendance/corrections/[[...operation]]/route.ts:66-74`, `lib/manager-bff.ts:506-507,832-835`, 동결 코드 `archive/mobile/lib/secure-offline-queue.ts:94,98`, `archive/mobile/lib/staff-actions.ts:302` | `archive/mobile/lib/staff-actions.test.mjs`, `archive/mobile/lib/secure-offline-queue.test.mjs`(회귀 센서 61개에 포함), `test/integration/test_employee_operations_api_pg.py`. mobile 은 동결이지만 회귀 시험이 돌므로 이 두 route 는 mobile 쪽 수정이 선행되어야 한다 |

## 4. 판단이 애매한 항목과 이유

### 4.1 외부 호출자가 있을 수 있는 TEST_ONLY·NONE

저장소 안에서 호출처가 없다는 사실은 확실하다. 그러나 외부 도구, 운영자의 수동 호출, 다른 저장소가 부를 가능성은 저장소만으로 배제할 수 없다. 아래 route 는 입구의 모양이 외부 호출을 전제한 것처럼 보여서 따로 적는다. 아래 판단은 모두 추정이다.

| route | 저장소 안 증거 | 외부 호출 가능성의 근거 | 확인하려면 |
|---|---|---|---|
| `POST /v1/automations/{id}/events` (`api/automation.py:657`) | 시험과 문서뿐이다. `docs/plans/PLAN_07_phase2.md:133` 이 "event idempotency 를 검증해 검토함으로 보낸다"고 적는다 | 요청 본문이 `event_id`, `summary_ref` 뿐인 이벤트 수신 모양이다 | 이 입구에 이벤트를 쏘는 외부 시스템이 있는지 운영자에게 묻는다 |
| `POST /v1/ops/store-metrics` (`api/internal_operations.py:2355`) | 시험(`test_internal_operations_api_pg.py`)과 문서 인벤토리뿐이다 | 매장 KPI(`fulfillment_rate`, `sales_krw`, `claims`)를 적재하는 입구라 본사 배치가 부를 수 있다 | 같은 KPI 를 다른 경로(POS 웹훅 등)로 적재하는지 확인한다 |
| `POST /v1/evals/runs`, `POST /v1/evals/feedback-events` (`api/eval_promotion.py:2111,2081`) | `api/` 밖의 생산자는 찾지 못했다. 작업 저장소는 `evaluation/golden_jobs.py:188` 이 `golden_eval_jobs` 에 넣는다 | 평가 작업을 대기열에 넣는 입구라 CI 나 운영자가 부를 수 있다. 소비 쪽이 `/tick` 의 골든 평가인지는 읽지 못했다 | 평가 대기열 소비자와 CI 워크플로의 호출 여부를 확인한다 |
| `/v1/governance/purge*` 7개와 `consent-current` (NONE 3개 포함, `api/governance.py:191-372`) | 시험과 저장소 직접 호출뿐이다 | 파기 승인·실행·대조·재시도는 운영자가 수동으로 부르는 절차일 수 있다. `docs/`·`deploy/`·`infra/`·`scripts/` 에서 이 경로 문자열로 언급된 곳이 없었다(`generated.ts` 사본 증거 파일 제외) | 개인정보 파기 운영 절차서가 레포 밖에 있는지 묻는다 |
| `PUT/GET /v1/control/tenant-policy`, `GET /v1/control/quota-status` (`api/control_plane.py:868,876,892`) | 시험과 e2e IDOR 시험(`e2e/qa/api/01-idor.spec.ts:330`)뿐이다 | 월 예산·허용 모델을 바꾸는 운영 설정 입구다. 관리 콘솔이 레포 밖에 있다면 그쪽이 부른다 | 운영 설정을 바꾸는 방법이 레포 안 어디에 있는지 확인한다 |

### 4.2 NONE 3개를 "호출처 없음"이라고 증명하는 한계

`GET /v1/governance/consent-current`, `POST .../purge/{id}/reconcile`, `POST .../purge/{id}/retry` 는 `test/`, `e2e/`, `web/`, `scripts/`, `infra/`, `.github/`, `archive/mobile/` 어디에도 경로 문자열이 없다. 이 사실은 확실하다. 다만 세 가지가 남는다.

- 시험이 경로를 변수로 조합하면 문자열 검색이 놓친다. `approve`·`items` 는 `test/unit/api/test_governance_api.py:155-175` 가 `root + "/approve"` 꼴로 조합해 이 방식으로 찾아 TEST_ONLY 로 올렸다. `reconcile`·`retry` 는 같은 파일에서 조합 호출을 찾지 못했으나, 다른 조합 방식(f-string 중간 삽입 등)을 전부 배제하지는 못했다. (추정)
- 세 route 의 저장소 메서드(`reconcile_purge:1559`, `retry_purge:1669`, `current_consent:560`)는 integration 시험이 직접 부른다. 그래서 로직은 시험되지만 HTTP 층은 시험되지 않는다. (확실)
- 외부 운영자의 수동 호출은 4.1 과 같이 배제하지 못한다.

### 4.3 CALLED 로 분류했지만 확실도가 낮은 자리

- **EXTERNAL(추정) 4건.** worker·ops relay·sandbox control 의 `/healthz` 는 같은 이미지의 `HEALTHCHECK`(`deploy/api/Dockerfile:52`)를 근거로 EXTERNAL 로 두었다. 서비스별로 어느 프로브가 실제로 붙는지는 Cloud Run 설정을 읽지 않아 확인하지 못했다. api 의 `/healthz` 는 업타임 검사(`infra/terraform/modules/observability/main.tf:258`)가 부르므로 확실하다.
- **sandbox 프로브 2건.** `POST /v1/probes/health`·`/execution`(`api/sandbox_control.py:622,623`)은 호출 경로가 설정값 `health_path`·`execution_path` 이다(`src/infrastructure/sandbox/remote.py:446-493`, 두 값이 같으면 거부 `:461`). 설정에 실제로 이 경로를 넣는지는 확인하지 못했다. (추정)
- **웹훅 2건.** POS·리뷰 웹훅은 서명 검증을 받는 외부 수신 입구라 EXTERNAL 로 두었다(`api/pos_webhooks.py`, `api/review_webhooks.py` 의 docstring). 실제로 외부 플랫폼에 URL 이 등록되어 있는지는 레포 밖 사실이다.
- **동적 경로로 부르는 CALLED.** 문자열 검색으로 못 잡아 사람이 읽고 CALLED 로 올린 것이 52건(`DYN_OK`)이다. 예를 들어 `GET /v1/control/consents/history` 는 BFF `web/app/api/consents/route.ts:53` 이 `view` 를 경로 조각으로 이어 부르고, 반출(offboarding)은 `data-return` BFF 가 기본 경로에 하위 경로를 이어 붙인다. 이 52건은 코드를 읽고 판단했으므로 문자열 검색보다 확실도가 낮다. 분류를 수동으로 바꾼 것은 `CLASS_OVERRIDE` 11건, BFF 고아에 사유를 단 것이 25건, 주석·산문 오탐으로 제외한 호출처가 15건이다.
- **BFF 고아 23건.** UI 가 `fetch('/api/...')` 문자열과 호출 메서드까지 본 뒤 "부르지 않음"으로 판단했다. 그러나 컴포넌트가 실제 화면에 마운트되는지는 일부만 확인했다. 또 `web/components/assistant/AssistantPanel.tsx` 는 `AppShell.tsx:186` 에서 마운트되고, `AgentOwnerShell.tsx:8` 주석은 대화 패널을 다시 올리지 않는다고 적는다. 따라서 패널이 `lib/assistant-transport.ts:146` 등을 통해 부르는 경로는 현재 CALLED 지만, PLAN68 에서 화면을 `AgentOwnerShell` 로 옮기면 이 호출이 사라질 수 있다. (추정)

### 4.4 이 조사가 보지 않은 것

- **플래그 상태.** 호출처가 있어도 `api/main.py:421-433` 미들웨어가 플래그가 꺼진 경로를 503 으로 막는다. 배포 환경의 플래그 값은 읽지 않았으므로 CALLED 라도 실제로는 막혀 있을 수 있다.
- **docs 인벤토리는 근거로 쓰지 못했다.** `docs/qa/endpoints.json` 은 `web/lib/api/generated.ts` 에서 만든 목록(해시 `90fafea9...`)인데 operation 212개, 경로 189개로 현재(296, 262)보다 오래되었다. `docs/qa/coverage-raw.json` 의 `referenced_in_web_app` 은 스스로 "literal substring match; lower bound only"라고 적으며 BFF 허용목록 문자열도 센다. 예를 들어 이 파일은 `/v1/manager/connections` 와 `/v1/growth/campaigns/{id}/observations` 를 웹 참조로 올리지만 이 조사에서는 BFF 고아다. 이 파일로 호출 여부를 정하면 과대평가가 된다. route 를 지우면 이 세 파일(`endpoints.json`, `coverage-raw.json`, `axis-coverage.json`)에 낡은 항목이 남는다. 시험이 읽는 곳은 `e2e/qa/api/01-idor.spec.ts:13` 의 주석 언급뿐이라 실패로 이어지지는 않는다. (확실)
- **시드 스크립트의 낡은 호출.** `scripts/seed/seed_franchise_demo.py:2314` 가 `{API_BASE}/tick` 을 부른다. api 앱에는 `/tick` 이 없고 worker 가 소유하므로(`api/main.py:481-492`, PLAN_62 D62-04) 이 호출은 404 가 될 것으로 보인다. 같은 파일 `:2267` 의 주석은 옛 배포 기준(항상 500)이다. 어떤 앱을 `API_BASE` 가 가리키는지는 확인하지 못했다. (추정)
- **FastAPI 내장 문서 경로.** `FastAPI(title="Store OS API", version="0.1.0")`(`api/main.py:412`)는 `/docs`, `/redoc`, `/openapi.json`, `/docs/oauth2-redirect` 를 기본으로 연다. 이 4개는 표에서 제외했고 운영에서 끄는지는 확인하지 못했다.
- **반대 방향 경로.** `src/infrastructure/outbox/http_dispatcher.py:91` 이 `{endpoint}/v1/deliveries` 로 보내는 호출은 백엔드가 밖으로 보내는 것이며 이 레포의 route 목록에 수신 route 가 없다. 호출처 없는 route 가 아니라 외부 수신처의 경로다. (확실)
- **PLAN68 REDESIGN.** `/v1/manager/*` 33개 가운데 TEST_ONLY 7개와 BFF 고아 3개는 재설계로 호출처가 새로 생기거나 사라질 수 있다. 삭제 판단은 하지 않았다.
- **시험 파일 후보의 정밀도.** 3절의 시험 열은 경로 문자열이 나오는 파일 단위 후보다. `GET /v1/manager/intents/{id}` 처럼 접두사가 흔한 경로는 다른 route 시험 파일이 섞였을 수 있다. 실제 삭제 때는 파일 안에서 해당 route 를 부르는 시험 함수만 골라야 한다.
