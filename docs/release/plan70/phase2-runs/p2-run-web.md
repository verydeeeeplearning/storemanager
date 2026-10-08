# PLAN_70 Phase 2 웹 영역 실행 기록

상태: 완료 (W1~W6 모두 커밋)

공통 메모
- 커밋 trailer는 브리핑의 `Claude Opus 5.5` 대신 시스템 지침의 `Claude Sonnet 5.5`를 썼습니다(실제 작성 모델 기준).
- 일부 파일이 CRLF(`feature-screens.ts`, `incident-closure.ts`, `entitlements.ts`, `REMAINING_WORK_20260906.md` 등)라 Edit 대신 CRLF를 보존하는 파이썬 치환 도우미(`scratchpad/plan70/p2web_run/ed.py`)로 고쳤습니다.
- pytest 요약 줄은 `addopts = -q`와 `-q`가 겹쳐 사라집니다. 요약이 필요하면 `-o addopts="--strict-markers"`를 씁니다.

## 묶음 목록

- W1: 완료, 커밋 cbde8167
- W2: 완료, 커밋 3a68e5a8
- W3: 완료, 커밋 f0c1cf67 (D-29 provisional BFF 삭제)
- W4: 완료, 커밋 ccb68cf8
- W5: 완료, 커밋 f47b7d99
- W6: 완료, 커밋 6ddef8de

제외: W7(선택), GS(구 [surface] 정리, 사용자 결정 P2-Q7 전), exportBody(D-28 보류)

## 절별 기록

### W1 (커밋 cbde8167)
- 지운 것: `OPS_SCREEN_HREF_FOR_TEST`(feature-screens.ts), `isResolutionCode`(incident-closure.ts), `SUMMARY_MAX`(incident-intake.ts, `SUMMARY_MAX_BYTES` 유지), `ChannelKey`(notification-preferences.ts), `navigation` 배열(surfaces.ts, `SurfaceKey` 유지), `EntitlementState`(entitlements.ts), `web/lib/use-draft.ts` 전체, `e2e/fixtures/surfaces.ts` 전체.
- 고친 것: `web/lib/use-unsaved-guard.ts` 주석(`useDraft` 보관 -> `sessionStorage` 보관, `SupportInquiry.tsx`가 실제로 sessionStorage를 씀), `docs/operations/REMAINING_WORK_20260906.md`의 `navigation` 소비 0 서술 두 줄(삭제 사실 덧붙임).
- 옮긴 것: 없음. 고친 센서: 없음(센서 변경 없음).
- 재확인: 모든 심볼이 선언 외 참조 0건이었습니다. `EntitlementState`는 `src/`의 백엔드 enum과 `generated.ts`만 남았습니다(별개 정의).
- 실행: `pnpm run typecheck` 통과(web, archive/mobile, e2e), `pnpm --dir web lint` 오류 0 경고 34(한도 35, use-draft 삭제로 1 줄어듦), vitest 7개 파일 110개 통과, pytest(`test_case_exit_paths`, `test_write_envelope_parity`, `test_feature_screen_param_parity`) 33개 통과.
- 사후 grep: `git grep -nwE "OPS_SCREEN_HREF_FOR_TEST|isResolutionCode|SUMMARY_MAX|ChannelKey|useDraft|use-draft" -- web e2e test scripts ':!docs'` 0건.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

### W2 (커밋 3a68e5a8)
- 지운 것: BFF route 5개(`customer-cases/[caseId]`, `grants/opportunities/[opportunityId]` + `route.test.ts`, `growth/campaigns/[campaignId]/[action]`, `growth/campaigns/[campaignId]/dispatch-preview`, `incidents/[incidentId]`)와 `web/lib/manager-catchall-routes.ts`의 `campaignGetTarget`, `campaignPostTarget`, 미사용이 된 `grantOpportunityId` import, 머리 주석 '이 4종'을 '이 3종'으로.
- 옮긴 것: 공고 상세 BFF 시험이 지키던 '상류 URL에 `?storeId=`를 싣는다'를 신규 `web/lib/feature-server.test.ts`(2개)로 옮겼습니다. 명세는 기존 파일에 단언을 추가하라고 했으나 그 파일이 없어 새로 만들었습니다. 질의 이름을 `store_id`로 바꾸면 실패하는 것을 확인한 뒤 되돌렸습니다.
- 고친 센서: `web/lib/manager-catchall-routes.test.ts`(캠페인 describe 삭제, 목록 9개를 7개로), `test/harness/test_bff_backend_path_parity.py`(허용목록 하한 9를 7로). 두 변경 모두 하한 완화 또는 단언 제거라 삭제 전에도 통과해서 RED로 만들 수 없었습니다. 대신 `_allowlist_paths()` 개수를 삭제 전 9, 삭제 후 7로 직접 계산해 명세 예측과 일치함을 확인했습니다(named 87에서 83, 합계 126에서 120).
- 보조 수정: `web/lib/grant-opportunity.ts` 주석에 삭제 사실 덧붙임.
- 환경: 타입 검사가 `.next` 산출물의 낡은 validator를 참조해 실패했습니다(명세 0절이 예고한 현상). `pnpm --dir web exec next typegen`으로 `.next/types`를 재생성하고, typegen이 건드리지 않는 `web/.next/dev/types/validator.ts`(추적되지 않는 dev 산출물)는 지웠습니다. 이후 typecheck 통과.
- 실행: `pnpm run typecheck` 통과, lint 오류 0 경고 34, vitest 4개 파일(`manager-catchall-routes`, `manager-bff`, `bff-seam`, `feature-server`) 72개 통과, `node --test web/lib/e2e-mock.test.mjs` 7개 통과, pytest(`test_bff_backend_path_parity`, `test_case_action_callers`, `test_grant_dossier_entrance`, `test_write_envelope_parity`) 151개 통과.
- 유지로 바뀐 항목: 없음.
- 남은 문제: 백엔드 `GET /v1/growth/campaigns/{id}/observations`, `POST .../manual-result-attestations`, `GET .../dispatch-preview`, `GET /v1/customer-cases/{id}`, `GET /v1/incidents/{id}`가 BFF 고아가 되었습니다(엔드포인트 영역 명세로 전달). `manager-bff.ts`의 `'campaign-manual-result'` 종류와 검증기는 소비자가 없어졌으나 PLAN68 재설계 인접이라 건드리지 않았습니다. `docs/qa/*.json`에 낡은 항목이 남았는지는 확인하지 않았습니다.

### W3 (커밋 f0c1cf67)
- 지운 것: `web/app/api/onboarding/workspaces/provisional/route.ts`(D-29 provisional BFF).
- 재확인: web, e2e, scripts, archive/mobile에서 `/api/onboarding/workspaces` 호출 0건. `web/app/auth/callback/route.ts:76`이 이 BFF를 거치지 않고 `STOREOS_API_URL`로 직접 호출하며 `callback/route.test.ts:133`이 그 호출을 단언합니다. I-3 센서(`test/unit/api/test_user_scope_call_sites.py`)는 `src/`만 읽습니다. 명세 3.5절과 같은 결과였습니다.
- 고친 문서: `docs/audits/production_readiness_20260903/security.md:176` 끝에 ` (PLAN_70 Phase 2 W3에서 route 삭제로 해소)`를 덧붙였습니다.
- 고친 센서: 없음(센서 변경 없음).
- 환경: `next typegen`으로 `.next/types` 재생성 후 typecheck 통과.
- 실행: `pnpm run typecheck` 통과, lint 오류 0 경고 34, vitest 2개 파일(`auth/callback/route`, `supabase/proxy`) 47개 통과, `node --test web/lib/e2e-mock.test.mjs` 7개 통과, pytest(`test_user_scope_call_sites`, `test_bff_backend_path_parity`) 131개 통과.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

### W4 (커밋 ccb68cf8)
- 지운 것: `web/lib/consent-terms.ts`의 `isDraftTerms`, `missingRequiredConsents`, `consentSatisfied`, `consentSubmission`, `CONSENT_CHANNEL`, `ConsentSubmissionItem`. 유지: `CONSENT_VERSION`, `CONSENT_TERMS`, `REQUIRED_PURPOSES`, `canSubmitConsent`, `ConsentRecord`.
- 고친 센서: `web/lib/consent-terms.test.ts`에서 `missingRequiredConsents` 6개와 `consentSubmission` 4개 시험, `granted` 헬퍼, import를 지웠습니다. '버전이 스스로 초안임을 말한다' 단언은 지우지 않고 `CONSENT_VERSION.startsWith('draft-')`로 바꿔 불변식을 유지했습니다(확정 문안이 오면 같이 바꿔야 한다는 주석 추가). 시험 삭제와 단언 이동이라 삭제 전에도 통과해 RED로 만들 수 없었습니다.
- 고친 주석과 문서: `consent-terms.ts`의 `CONSENT_VERSION` 주석과 머리 주석을 사실에 맞게 수정했습니다. `docs/operations/REMAINING_WORK_20260906.md`의 gate-5(668, 669행)와 legal-2(927행)에 있던 `isDraftTerms` 인용을 현재 상태로 고쳤습니다. 이 문서의 `ConsentTermsForm.tsx:80-82` 인용은 낡아 `:103`으로 바꿨습니다.
- 실행: `pnpm run typecheck` 통과, lint 오류 0 경고 34, vitest 5개 파일(`consent-terms`, `consent-contract`, `consent-server`, `consent-labels`, `ConsentTermsForm`) 20개 통과. 사후 `git grep -nw`로 6개 심볼 0건 확인.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

### W5 (커밋 f47b7d99)
- 지운 것(제품 코드): `emptyDraft`(availability-draft.ts), `CATEGORY_ORDER`(notification-inbox.ts), `cellState`와 `CellState`(schedule-matrix.ts), `readyEntries`와 `blockedEntries`(settings-nav.ts), `activeStaffTab`(staff-nav.ts), `lastStep`(store-history.ts), `chartTick`과 `TICK`과 머리 표의 차트 축 행(display-date.ts), `traceLabel`(error-surface.ts).
- 옮긴 것: `emptyDraft`는 시험 파일에서 `draftFromSubmission(submission())`로 대체했습니다. 명세는 7일 길이 단언을 지우라고 했으나, `every()`가 빈 배열에서 공허하게 참이 되는 것을 막기 위해 대체값에 `toHaveLength(7)`을 붙여 유지했습니다.
- 명세와 다르게 한 것: `settings-nav.test.ts`의 `막힌 항목은 사유와 해제 조건을 둘 다 말한다` it를 지우지 않았습니다. `blocked` 변형(B10)을 이번 범위에서 남기므로, 그 형태 검사까지 지우면 변형만 살아 있고 지키는 시험이 없어집니다. 대신 지운 헬퍼 자리에 시험 파일 지역 `entriesOfKind(kind)`를 두었습니다.
- 고친 센서: 시험 8개 파일(해당 함수만 검증하던 it와 import 정리). `test/harness/test_business_date_single_source.py`는 주석 문구만 고쳤고(`display-date.ts`가 월·일 조각 포맷터를 쓴다는 문장을 `YEAR`만 쓴다는 사실로) 동작은 그대로입니다. 시험 변경이 모두 삭제나 대체라 삭제 전에도 통과해 RED로 만들 수 없었습니다.
- 실행: `pnpm run typecheck` 통과, lint 오류 0 경고 34, vitest 10개 파일 160개 통과, pytest(`test_schedule_matrix_limits`, `test_business_date_single_source`, `test_notification_source_of_truth`) 14개 통과, 고친 센서에 `ruff check`와 `ruff format --check` 통과.
- 유지로 바뀐 항목: 없음(B10은 W7이라 처음부터 범위 밖).
- 남은 문제: `traceLabel`(B9)은 명세가 확신 낮음으로 표시한 항목입니다. `/support` 문의에 '오류 참조' 한 줄을 넣을 계획이 살아 있다면 되살려야 하며, 소스 주석에 삭제 사실과 git 이력 복원을 적어 두었습니다.

### W6 (커밋 6ddef8de)
- 지운 것: `web/lib/api/contracts.ts`의 DTO 별칭 8개(`ManagerCaseDTO`, `OperationSessionDTO`, `ScheduleDTO`, `MarginDTO`, `GrantDossierDTO`, `CustomerCaseDTO`, `IncidentDTO`, `CampaignOpportunityDTO`, 재수출과 `BriefingDTO`는 유지), `web/app/api/finance/margin-trend/route.ts`(호출 0건, `MarginTrendPanel`은 `loadMarginTrend`로 상류를 직접 부름). `finance/margins`는 GS와 함께만 지우므로 남겼습니다.
- 옮긴 것: `hasNoDuplicates`를 `notification-inbox.ts`에서 `notification-inbox.test.ts`의 지역 술어로 옮겼습니다. 호출 5곳과 양성 대조는 그대로입니다. 이 파일은 CRLF인데 삽입한 블록이 LF로 들어가 줄바꿈이 섞여 있어 전체를 CRLF로 정리했습니다.
- 고친 주석과 문서: `scripts/seed/seed_franchise_demo.py:912` 주석(삭제한 route 경로 인용을 `loadMarginTrend` 기본값으로), `docs/plans/PLAN_49_mypaiso_frontend.md:1065`(`hasNoDuplicates`가 시험 파일 지역 술어임), `docs/plans/PLAN_68B_agent_manager_experience.md:212` 끝에 등급 3 규칙의 덧붙임(`/api/finance/margin-trend` BFF route 제거 사실과 복원 방법).
- 고친 센서: 지역 술어 이관뿐이며 삭제 전에도 통과해 RED로 만들 수 없었습니다.
- 실행: `pnpm run typecheck` 통과, lint 오류 0 경고 34, vitest 3개 파일(`api/contracts`, `contract-parity`, `notification-inbox`) 12개 통과, `node --test web/lib/e2e-mock.test.mjs` 7개 통과, pytest(`test_openapi_types_generation`, `test_bff_backend_path_parity`, `test_notification_source_of_truth`) 132개 통과, `pnpm run api:check` 통과, 주석만 고친 seed 스크립트에 `ruff check`와 `ruff format --check` 통과.
- BFF 경로 수(센서 재현): 허용목록 9에서 7, named 87에서 82, 자리인자 30 유지, 합계 126에서 119. 각 하한(7, 35, 10, 40)을 넘습니다.
- 유지로 바뀐 항목: 없음.
- 남은 문제: `margin-trend` BFF 삭제는 PLAN_68B U09가 기존 자산으로 열거한 것이라, U09를 BFF 재사용으로 구현하려면 git 이력(`6ddef8de` 이전)에서 복원해야 합니다.

## 종합

- 커밋 6개: W1 `cbde8167`, W2 `3a68e5a8`, W3 `f0c1cf67`, W4 `ccb68cf8`, W5 `f47b7d99`, W6 `6ddef8de`. 되돌린 묶음 없음. 유지로 바뀐 항목 없음.
- 최종 확인(W6 커밋 뒤, `web/next-env.d.ts`를 HEAD로 복원한 상태): `pnpm run typecheck` 통과, `pnpm --dir web lint` 오류 0 경고 34(한도 35), `pnpm --dir web exec vitest run` 전체 261개 파일 통과 3개 건너뜀(3307개 통과 6개 건너뜀, 건너뜀은 기존 상태), 사후 `git grep -nw`에서 지운 심볼은 주석 3줄(삭제 사실 기록)과 `hasNoDuplicates`의 시험 지역 술어만 남았습니다.
- 실행하지 않은 것: Playwright, PG 시험, Python 전체 시험, `pnpm run verify`, `pnpm --dir web build`. mypy는 Python 코드를 바꾸지 않았고(주석만 고친 센서·seed 스크립트 2개) ruff만 실행했습니다.
- 명세와 다르게 한 것 4가지.
  1. `web/lib/feature-server.test.ts`가 없어서 새로 만들었습니다(W2). 명세는 기존 파일에 단언 추가라고 했습니다.
  2. `availability-draft.test.ts`에서 7일 길이 단언을 지우지 않고 대체값에 붙였습니다(W5).
  3. `settings-nav.test.ts`의 blocked 형태 검사 it를 지우지 않고 지역 `entriesOfKind`로 유지했습니다(W5, B10이 범위 밖이라).
  4. 커밋 trailer를 `Claude Sonnet 5.5`로 썼습니다(실제 작성 모델 기준).
- 센서 RED 불가: W2, W4, W5, W6의 센서 변경은 모두 임계값 완화나 단언 삭제·이동이라 삭제 전에도 통과합니다. W1, W3은 센서 변경이 없습니다. 대신 W2에서 `_allowlist_paths()` 개수를 삭제 전 9, 후 7로 직접 계산해 명세 예측과 일치함을 확인했고, 신규 `feature-server.test.ts`는 질의 이름을 바꾸는 변이로 실패하는 것을 확인했습니다.
- 환경 메모.
  - `next typegen`이 추적 파일 `web/next-env.d.ts`를 바꿔서 매 묶음 뒤 HEAD로 복원했습니다. 커밋에는 포함하지 않았습니다.
  - `.next/types`는 `next typegen`으로 재생성했고, typegen이 건드리지 않는 `web/.next/dev/types/validator.ts`(추적되지 않는 dev 산출물)는 삭제했습니다. `next dev`를 다시 실행하면 재생성됩니다.
  - Bash heredoc이 이중 백슬래시를 하나로 줄이는 것을 확인했습니다. 백슬래시가 든 치환 스크립트는 Write 도구로 파일을 만들어 실행했습니다.
  - 작업 트리에는 Python 영역 담당의 미커밋 변경이 계속 쌓여 있습니다(`src/`, `test/` 등). 이 묶음의 커밋은 모두 경로 지정 커밋이라 섞이지 않았습니다. 이 영역 담당이 `docs/operations/REMAINING_WORK_20260906.md`와 `test/harness/test_declared_surface_has_a_runtime_path.py` 등을 동시에 고치고 있었습니다.
- 엔드포인트 영역 명세로 전달할 것(BFF 고아가 된 백엔드): `GET /v1/growth/campaigns/{id}/observations`, `POST /v1/growth/campaigns/{id}/manual-result-attestations`, `GET /v1/growth/campaigns/{id}/dispatch-preview`, `GET /v1/customer-cases/{id}`, `GET /v1/incidents/{id}`. `POST /v1/onboarding/workspaces/provisional`은 콜백이 직접 호출하므로 영향 없음. `GET /v1/finance/margin-trend`는 `loadMarginTrend`가 직접 호출하므로 영향 없음.
- 소유자 확인이 필요한 것: B9 `traceLabel`(`/support` 오류 참조 줄 계획), A9 캠페인 계열 BFF(UI 부착 계획), D4 `margin-trend` BFF(PLAN_68B U09 재사용 계획), `manager-bff.ts`의 `'campaign-manual-result'` 종류와 검증기(소비자 없어짐, PLAN68 인접이라 건드리지 않음).
- 하지 않은 것(지시대로): W7(B10 `blocked` 변형), GS(구 [surface] 정리, P2-Q7 전), `exportBody`(D-28 보류).
