# PLAN_70 Phase 2 삭제 명세: 웹(web/, e2e/) 영역

상태: 완료(0~6절 작성). 기준 HEAD `79001c46`, 브랜치 `codex/plan70-agent-manager`. 레포는 수정하지 않았고 시험·서버·DB도 실행하지 않았습니다. 정적 검색(`git grep -nw`, `git ls-files -z`)과 정규식으로 센서 임계값을 재현하는 스크립트(`scratchpad/plan70/p2web/*.py`)만 썼습니다.

## 절 목록
- [x] 0. 공통 전제와 확인한 사실
- [x] 1. 요약 표
- [x] 2. 커밋 묶음 제안과 묶음별 명령
- [x] 3. 항목별 표 (3.1 §2.4.1, 3.2 §2.4.2, 3.3 §3.4 즉시분, 3.4 §4.4, 3.5 D-29, 3.6 목록 밖 추가 발견)
- [x] 4. DEL-S 조건부 묶음(구 [surface] 표면 정리) 상세와 e2e spec, 롤백 표(D-31)
- [x] 5. 센서와 문서 수정 목록 (묶음별)
- [x] 6. 확신이 낮은 항목과 열린 질문

## 0. 공통 전제와 확인한 사실

- `archive/mobile/`은 web 모듈을 import하지 않습니다. `archive/mobile/tsconfig.json`의 `paths`가 `@/*` -> `./*`(archive/mobile 내부)이고, `archive/mobile/app/index.tsx`가 쓰는 `@/lib/incident-intake` 등은 `archive/mobile/lib/` 안의 자체 사본입니다. `git grep -nE "(\.\./)+web/" -- archive/mobile`과 BFF 경로(`/api/customer-cases|grants|growth|incidents|onboarding|actions|dashboard|inventory|finance`) 검색이 모두 0건입니다. 따라서 이 영역의 삭제는 동결된 모바일 61개 시험에 영향이 없습니다.
- web vitest 센서 중 `readdirSync`로 소스 전체를 훑는 것이 많습니다(alert-dialog, auth-scope, assistant-surfaces, back-link, brand-tokens, design-tokens, display-date, e2e-mock.test.mjs, external-link, hint-glyph, icon-vocab, live-region, login-reason 등). 파일을 지워도 훑는 대상이 줄 뿐이라 대부분 영향이 없지만, 이름 문자열로 특정 파일을 읽는 센서는 항목마다 따로 적었습니다.
- Python 하네스가 web 파일을 읽는 센서는 다음과 같습니다. 항목마다 해당되는 것만 적었습니다. `test/harness/test_bff_backend_path_parity.py`, `test_case_action_callers.py`, `test_write_envelope_parity.py`, `test_inventory_write_callers.py`, `test_bff_state_filters_match_the_backend.py`, `test_deep_screens_are_reachable.py`, `test_case_exit_paths.py`, `test_business_date_single_source.py`, `test/unit/test_monthly_budget_accounting.py`, `test/unit/test_qa_screen_manifest.py`, `test/unit/test_schedule_matrix_limits.py`, 공용 도달성 계산 `test/web_reachability.py`.
- 임계값을 정적으로 재현한 결과입니다(`scratchpad/plan70/p2web/bff_counts.py`, `branch_readers.py`, `deep_sim.py`).
  - `test_bff_backend_path_parity.py`의 `len(_allowlist_paths()) >= 9` 하한은 현재 정확히 9입니다. `manager-catchall-routes.ts`의 캠페인 함수 둘(literal 2개)을 지우면 7이 되어 실패하므로 하한을 7로 고쳐야 합니다. 나머지 하한(named 87>=35, 자리인자 30>=10, 합계 126>=40)은 아래 모든 BFF 삭제 뒤에도 여유가 있습니다(각각 78, 30, 115). `_UNCHECKED_DYNAMIC` 목록은 삭제 대상 route가 기여하는 항목이 없어 그대로 유지됩니다.
  - `web/lib/e2e-mock.test.mjs`의 `readers.length >= 8` 하한은 현재 21, `actions`·`dashboard`·`onboarding`·`provisional` route를 지운 뒤 17이라 통과합니다.
  - `test_deep_screens_are_reachable.py::test_every_deep_screen_has_a_way_in`은 SurfaceClient, IncidentOwnerSurface, incident-types, use-draft를 제거한 가정에서도 깊은 화면 48장이 모두 링크를 유지합니다(고아 0건).
- `web/tsconfig.json`이 `.next/types/**`를 include하고, `web/.next`가 실재합니다. route 파일을 지운 뒤 `tsc`가 `.next/types`의 낡은 참조를 지적하면 코드 결함이 아니라 빌드 산출물 잔재입니다. `web/.next`를 다시 만들어야 합니다(레포 추적 파일이 아닙니다).
- `e2e/tsconfig.json`이 `noUnusedLocals`·`noUnusedParameters`를 켭니다. e2e spec의 일부를 지우면 남는 import도 함께 정리해야 `pnpm run typecheck:e2e`가 통과합니다.
- 명령에서 vitest 범위 지정은 `pnpm --dir web exec vitest run <web 기준 상대 경로>`로 적었습니다(`pnpm --dir web test:unit`의 범위 지정판입니다). Python은 `uv run --frozen --no-sync pytest <파일> -q`입니다. 적어 둔 Python 시험은 PG 마커가 없는 하네스·단위 시험이지만, 공유 PG를 쓰는 다른 세션과 겹치지 않을 때 실행해야 합니다.

## 1. 요약 표

| 구분 | 값 |
|---|---|
| 처리한 목록 행 | 38행(§2.4.1 12, §2.4.2 10, §3.4 11, §4.4 4, 목록 밖에서 새로 찾은 것 1) |
| 판정 `삭제` (즉시) | 24행 |
| 판정 `삭제(선택)` (확신 낮음, 기본 묶음에서 제외) | 1행 (`SettingsEntryState`의 `blocked` 변형) |
| 판정 `삭제(조건부)` (구 [surface] 정리 묶음 GS) | 10행 |
| 판정 `이관` | 2행 (`emptyDraft`를 시험 파일 지역 헬퍼로, `hasNoDuplicates`를 시험 파일로) |
| 판정 `보류` | 1행 (`exportBody`, 규칙 7의 D-28) |
| 판정 `유지로 바뀜` / `이미 없음` | 0행 / 0행 |
| 지울 코드 파일 | 19개 (즉시 묶음 9개 + GS 10개) |
| 지울 시험 파일(통째) | 5개 (`grants/opportunities/[opportunityId]/route.test.ts`, GS의 `SurfaceClient.consent.test.tsx`, `incident-types.test.ts`, `live-feature-onboarding.test.ts`, e2e `staff-flow.spec.ts`) |
| 지울 시험 함수·블록 | 즉시 묶음 약 28개(consent 10, DEL-T 약 9, 허용목록 2, BFF 4, 기타 3), GS는 별도 약 60개와 e2e 분량(수치는 어림값) |
| 고쳐야 하는 센서 | 즉시 묶음: `test_bff_backend_path_parity.py`(하한 9 -> 7), `manager-catchall-routes.test.ts`, `consent-terms.test.ts`, `settings-nav.test.ts`, `availability-draft.test.ts`, `notification-inbox.test.ts`, `schedule-matrix.test.ts`, `staff-nav.test.ts`, `store-history.test.ts`, `display-date.test.ts`, `error-surface.test.ts`. GS: `bff-input.test.ts`, `e2e-mock.test.mjs`, `surfaces.test.ts`, `surface-hub.test.ts`, `deep-surfaces.test.ts`, `live-feature-types.test.ts`, `test_inventory_write_callers.py`, `test_bff_state_filters_match_the_backend.py`, `test_monthly_budget_accounting.py`(제품 결정 필요), e2e spec 7개와 `e2e/SSOT.md` |
| 고칠 문서 | `REMAINING_WORK_20260906.md`(567-568, 668-669, 927), `docs/specs/TECH_SPEC.md:350`, `e2e/SSOT.md:20-36`, `docs/agents/e2e-control.md:111`, `e2e/specs/{mon-02-margin,mon-03-grant-hunter,peo-01-scheduler,owner-briefing}.md`, 계획서 각주(`PLAN_60:2002`, `PLAN_49:1180`) |

GS에는 선행 결정이 네 가지 있고(4.0절) 아래 둘은 그중 차단 사항입니다. 즉시 묶음 W1~W6은 이 결정과 무관하게 진행할 수 있습니다. 첫째, GS에서 `agent-ops`를 지우면 `SurfaceClient.tsx`의 Run inspector와 '이번 달 모델 비용' 칸이 사라지는데, `test/unit/test_monthly_budget_accounting.py::test_the_number_reaches_a_screen`이 이 파일을 직접 읽습니다. 모델 비용을 보여줄 다른 화면을 정하거나 이 센서를 의도적으로 내려야 하므로 제품 결정이 필요합니다. 둘째, GS는 PLAN_60 롤백 표의 `[surface]` 문구와 PLAN_49의 '구 표면 보존' 약속을 건드리므로 소유자가 정리 시점을 정해야 합니다(결함 의심 D-31) 이 밖에 두 가지가 더 있습니다. 하나는 `ApprovalQueue.surfaceTitle`이 `surfaces`의 제목으로 승인 항목의 '대상' 라벨을 만들기 때문에 키를 지우면 라벨이 영문 키로 바뀌는데 이를 잡는 시험이 없으므로 라벨 표를 먼저 옮겨야 한다는 점입니다. 다른 하나는 `test_e2e_kit_liveness_guard.py`가 요구하는 spec 4개 중 `staff-flow.spec.ts`와 `owner-approval.spec.ts`가 지워지므로 필수 집합을 바꿔야 한다는 점입니다.

## 2. 커밋 묶음 제안과 묶음별 명령

묶음은 서로 독립적으로 지우고 시험할 수 있습니다. 즉시 묶음 W1~W6은 순서와 무관합니다. GS는 W2·W3·W6 뒤에 하는 편이 안전합니다(같은 파일 `manager-catchall-routes.ts`, `manager-bff.ts`를 만지지 않지만, `bff-input.test.ts` 등 센서 편집이 겹치지 않게 하기 위해서입니다).

### W1. 참조 0건 심볼과 죽은 e2e 목록 (코드 파일 2개 삭제)

대상: A1 `OPS_SCREEN_HREF_FOR_TEST`, A2 `isResolutionCode`, A3 `SUMMARY_MAX`, A4 `ChannelKey`, A5 `navigation`, A6 `use-draft.ts`(+주석 1줄), B1 `EntitlementState`, N1 `e2e/fixtures/surfaces.ts`.
명령(실행하지 말고 적습니다):
```
pnpm run typecheck
pnpm --dir web lint
pnpm --dir web exec vitest run lib/surfaces.test.ts lib/incident-closure.test.ts lib/incident-intake.test.ts lib/notification-preferences.test.ts lib/entitlements.test.ts lib/feature-screens.test.ts lib/bff-seam.test.ts
uv run --frozen --no-sync pytest test/harness/test_case_exit_paths.py test/harness/test_write_envelope_parity.py test/harness/test_feature_screen_param_parity.py -q
git grep -nwE "OPS_SCREEN_HREF_FOR_TEST|isResolutionCode|SUMMARY_MAX|ChannelKey|useDraft|use-draft" -- web e2e test scripts ':!docs'
```
lint 참고: `use-draft.ts:43` 은 2026-10-05 전체 lint 기록(`docs/release/plan68/evidence/binding-full-20261005/full-run.txt:644-653`)에서 `react-hooks/set-state-in-effect` 경고를 낸 파일이므로, 지우면 `--max-warnings 35` 여유가 1 늘어납니다.

### W2. 호출처 없는 BFF route 5개와 캠페인 허용목록 (코드 파일 5개, 시험 파일 1개 삭제)

대상: A7 `customer-cases/[caseId]`, A8 `grants/opportunities/[opportunityId]`(+`route.test.ts`), A9 `growth/campaigns/[campaignId]/[action]`(+`manager-catchall-routes.ts`의 `campaignGetTarget`·`campaignPostTarget`과 시험), A10 `dispatch-preview`, A11 `incidents/[incidentId]`.
명령:
```
pnpm run typecheck
pnpm --dir web lint
pnpm --dir web exec vitest run lib/manager-catchall-routes.test.ts lib/manager-bff.test.ts lib/bff-seam.test.ts
node --test web/lib/e2e-mock.test.mjs
uv run --frozen --no-sync pytest test/harness/test_bff_backend_path_parity.py test/harness/test_case_action_callers.py test/harness/test_grant_dossier_entrance.py test/harness/test_write_envelope_parity.py -q
```
(`e2e-mock.test.mjs`는 vitest가 수집하지 않는 파일이라 `node --test`로만 실행합니다.)

### W3. D-29 provisional BFF 제거 (코드 파일 1개 삭제)

대상: A12 `web/app/api/onboarding/workspaces/provisional/route.ts`. 확인 결과는 3.5절에 있습니다.
명령:
```
pnpm run typecheck
pnpm --dir web exec vitest run app/auth/callback/route.test.ts lib/supabase/proxy.test.ts
node --test web/lib/e2e-mock.test.mjs
uv run --frozen --no-sync pytest test/unit/api/test_user_scope_call_sites.py test/harness/test_bff_backend_path_parity.py -q
```

### W4. consent 레거시 도우미 (코드 편집 1개, 시험 10개 삭제)

대상: C1 `consent-terms.ts`의 `isDraftTerms`, `missingRequiredConsents`, `consentSatisfied`, `consentSubmission`, `CONSENT_CHANNEL`, `ConsentSubmissionItem`.
명령:
```
pnpm run typecheck
pnpm --dir web exec vitest run lib/consent-terms.test.ts lib/consent-contract.test.ts lib/consent-server.test.ts lib/consent-labels.test.ts components/ConsentTermsForm.test.tsx
```

### W5. 시험 전용 함수 정리 (코드 편집 8개)

대상: B2 `emptyDraft`(이관), B3 `CATEGORY_ORDER`, B4 `cellState`, B5 `readyEntries`·`blockedEntries`, B6 `activeStaffTab`, B7 `lastStep`, B8 `chartTick`(+`TICK`), B9 `traceLabel`.
명령:
```
pnpm run typecheck
pnpm --dir web lint
pnpm --dir web exec vitest run lib/availability-draft.test.ts lib/notification-inbox.test.ts lib/schedule-matrix.test.ts lib/settings-nav.test.ts lib/staff-nav.test.ts lib/store-history.test.ts lib/display-date.test.ts lib/error-surface.test.ts lib/icon-vocab.test.ts lib/promise-destination.test.ts
uv run --frozen --no-sync pytest test/unit/test_schedule_matrix_limits.py test/harness/test_business_date_single_source.py test/harness/test_notification_source_of_truth.py -q
```

### W6. 등급 3 로컬 정리 (코드 파일 1개 삭제, 편집 2개)

대상: D2 `web/lib/api/contracts.ts`의 DTO 별칭 8개, D3 `hasNoDuplicates` 이관, D4의 `finance/margin-trend` route. 사용자가 등급 3 제거를 승인했으므로 삭제하지만, `PLAN_68B_agent_manager_experience.md:212`가 U09의 기존 자산으로 열거한다는 점을 소유자가 알아야 합니다(6절).
명령:
```
pnpm run typecheck
pnpm --dir web exec vitest run lib/api/contracts.test.ts lib/contract-parity.test.ts lib/notification-inbox.test.ts
uv run --frozen --no-sync pytest test/unit/api/test_openapi_types_generation.py test/harness/test_bff_backend_path_parity.py test/harness/test_notification_source_of_truth.py -q
pnpm run api:check
```

### W7. (선택) `blocked` 변형 제거

대상: B10. 확신이 낮아 기본 계획에서 제외합니다(6절).

### GS. 구 [surface] 표면 정리 (조건부, 소유자 결정 후)

상세는 4절입니다. 순서와 명령만 적습니다.
```
GS-1  SurfaceClient 계열: surfaces 키 8개(consent, staff, approvals, store-onboarding, inquiries, tax, reports, agent-ops), BFF 3개(actions, dashboard, onboarding), 시험·e2e
GS-2  IncidentOwnerSurface 계열: 키 incidents, incident-types(+시험), Python 센서 1개
GS-3  LiveFeatureSurface 6개 키(schedule, margin, grants, orders, reviews, campaigns)와 policies 키, BFF 4개(grants/matches, growth/campaign-opportunities, inventory/status, finance/margins), live-feature-types 파서
GS-4  레지스트리·페이지 정리(surfaces.ts, surface-hub.ts, [surface]/page.tsx)와 남은 센서
GS-5  e2e spec 7개와 fixture, e2e/SSOT.md
GS-6  문서와 계획서 각주
```
각 단계 공통 명령:
```
pnpm run typecheck
pnpm --dir web lint
pnpm --dir web exec vitest run lib/surfaces.test.ts lib/surface-hub.test.ts lib/deep-surfaces.test.ts lib/live-feature-types.test.ts lib/bff-input.test.ts lib/staff-nav.test.ts lib/manager-catchall-routes.test.ts lib/settings-nav.test.ts
node --test web/lib/e2e-mock.test.mjs
uv run --frozen --no-sync pytest test/harness/test_deep_screens_are_reachable.py test/harness/test_inventory_write_callers.py test/harness/test_bff_state_filters_match_the_backend.py test/harness/test_bff_backend_path_parity.py test/harness/test_case_action_callers.py test/unit/test_qa_screen_manifest.py test/unit/test_monthly_budget_accounting.py -q
pnpm run typecheck:e2e
pnpm --dir web build            # 마지막 단계에서만. route 목록에서 삭제한 BFF가 빠졌는지 확인
pnpm exec playwright test e2e/tests/readable-surfaces.spec.ts e2e/tests/deep-surfaces.spec.ts e2e/tests/owner-briefing.spec.ts e2e/tests/owner-approval-shell.spec.ts e2e/tests/phase2-surfaces.spec.ts e2e/tests/capability-flows.spec.ts   # 전용 환경에서만
```

## 3. 항목별 표

열 이름은 지침의 '항목마다 적을 것' 표를 따릅니다. 참조 확인의 기본 명령은 `git grep -nw -e <심볼> -- web e2e test scripts archive/mobile ':!web/lib/api/generated.ts'`이며, 문서는 `-- docs ':!docs/release/plan68/evidence' ':!docs/release/plan70' ':!docs/audits'`로 따로 봤습니다. `archive/reference/`는 모든 검색에서 뺐고 `archive/mobile/`은 참조로 셌습니다. 줄 번호는 HEAD `79001c46` 기준이며 목록(dc-c)의 번호와 일치했습니다.

### 3.1 §2.4.1 확실 (12행)

| 목록 위치 | 판정 | 현재 위치 | 참조 확인 | 함께 지울 것 | 함께 고칠 것 | 위험 |
|---|---|---|---|---|---|---|
| A1 §2.4.1 `OPS_SCREEN_HREF_FOR_TEST` | 삭제 | `web/lib/feature-screens.ts:136-137` (주석 1줄 + `export const OPS_SCREEN_HREF_FOR_TEST = OPS_SCREEN_HREF;`) | 선언 1줄뿐(web 0, e2e 0, test 0, scripts 0, docs 0). `test_case_exit_paths.py:27-54`는 `const OPS_SCREEN_HREF : Record<string,string> = {...}` 선언을 정규식으로 읽을 뿐 `_FOR_TEST`를 읽지 않음 | 없음 | 없음 | 낮음. 원본 `OPS_SCREEN_HREF`(`:125`)는 `caseScreenHref`가 쓰므로 남깁니다 |
| A2 §2.4.1 `isResolutionCode` | 삭제 | `web/lib/incident-closure.ts:79-81` | 선언 1줄뿐. `RESOLUTION_CODES`는 `IncidentCloseForm.tsx:8,206`, `bff-seam.test.ts:496`, `incident-closure.test.ts:49-50`이 쓰므로 유지. `test_write_envelope_parity.py:77`은 같은 파일의 `INCIDENT_ENVELOPE` 선언만 읽음 | 없음 | 없음 | 낮음 |
| A3 §2.4.1 `SUMMARY_MAX` | 삭제 | `web/lib/incident-intake.ts:39` | 선언 1줄뿐(`-w`). `SUMMARY_MAX_BYTES`(`:41`)와 이름이 닮아 `-w` 없이 지우면 안 됩니다. `archive/mobile/lib/incident-intake.ts`는 자체 사본이고 `SUMMARY_MAX` 문자열이 없음 | 없음 | 없음 | 낮음 |
| A4 §2.4.1 `ChannelKey` | 삭제 | `web/lib/notification-preferences.ts:52` | 선언 1줄뿐. `NOTIFICATION_CHANNELS`는 `NotificationPreferences.tsx:7,110`, 시험 `:3,22,26`이 쓰므로 유지 | 없음 | 없음 | 낮음 |
| A5 §2.4.1 `navigation` 배열 | 삭제 | `web/lib/surfaces.ts:194-207` (14줄) | `lib/surfaces`를 import하는 13곳이 모두 `surfaces`·`SurfaceDefinition`·`SurfaceKey`만 가져옴(`git grep -nE "lib/surfaces'|\./surfaces'"`). 이름이 같은 다른 `navigation`: `hq03-staff-detail-flow.test.tsx:9`의 지역 변수, `e2e/qa/frontend/hq-content.spec.ts:48`의 지역 변수, `next/navigation` import. 모두 이 배열과 무관 | 없음 | `docs/operations/REMAINING_WORK_20260906.md:567-568`이 '소비자 0'으로 인용(GS-6에서 같이 정리). `SurfaceKey` export는 남깁니다 | 낮음. GS에서 어차피 키 16개가 빠지므로 먼저 지워 두면 GS의 `surfaces.ts` 편집이 단순해집니다 |
| A6 §2.4.1 `useDraft` 모듈 | 삭제 | `web/lib/use-draft.ts:1-59` (파일 전체) | `git grep -n "use-draft"`는 소스에서 0건, `useDraft`는 `web/lib/use-unsaved-guard.ts:11` 주석 1줄뿐. `SupportInquiry.tsx`도 import하지 않음. `docs/release/plan68/evidence/**`의 `freeze.json`·`source-manifest.json`·`qualification.json`에 파일 목록·해시로 남아 있으나 과거 동결 기록이라 건드리지 않음. test/·scripts/·.github/·deploy/ 0건 | 없음 | `web/lib/use-unsaved-guard.ts:11`의 '`useDraft` 로 보관한다' 문장을 '보관하지 않고 경고한다' 취지로 고칩니다 | 낮음. 2026-10-05 lint 기록(`binding-full-20261005/full-run.txt:644-653`)에서 이 파일이 `react-hooks/set-state-in-effect` 경고를 내므로 지우면 `--max-warnings 35` 여유가 1 늘어납니다 |
| A7 §2.4.1 BFF `GET /api/customer-cases/[caseId]` | 삭제 | `web/app/api/customer-cases/[caseId]/route.ts:1-15` | web 호출은 `/api/customer-cases`(등록 `CustomerCaseIntake.tsx:76`, 목록 `LiveFeatureSurface.tsx:45`)와 하위 `/${id}/drafts|fact-requests|fact-responses|resolve|manual-publish-attestations`(`[caseId]/[action]/route.ts` 담당)뿐이고 단건 GET 호출은 0건. 시험 import 0건. 화면은 `CaseDetailShell.tsx:56`이 `loadStoreScopedRead`로 서버에서 직접 부름. `test_case_action_callers.py`는 `[caseId]/[action]/route.ts`의 `kinds`만 읽음 | 없음 | 없음. `test_bff_backend_path_parity.py`의 named 경로가 1개 줄지만 하한(35)에 여유가 큽니다 | 낮음. `[caseId]/` 디렉터리는 `[action]/` 때문에 남습니다 |
| A8 §2.4.1 BFF `GET /api/grants/opportunities/[opportunityId]` | 삭제 | `web/app/api/grants/opportunities/[opportunityId]/route.ts:1-51`, 시험 `route.test.ts`(115줄, it 4개) | web·e2e·test 호출 0건. 화면 `app/store/grants/[opportunityId]/page.tsx:3,29-31`이 `CaseDetailShell upstream="/v1/grants/opportunities"`로 서버 직접 호출. `grantOpportunityId`는 `grants/[opportunityId]/dossiers/route.ts`, `growth/campaign-opportunities/[opportunityId]/plans/route.ts`가 계속 씀 | `route.test.ts` 통째 | `web/lib/grant-opportunity.ts:6-7`, `app/store/grants/[opportunityId]/page.tsx:10`의 과거형 주석(선택). 선행 권고: 이 시험이 유일하게 지키던 '상세가 `storeId`를 상류에 싣는다'는 불변식의 SSR 대응(`web/lib/feature-server.ts:89` `new URLSearchParams({ storeId })`)에는 시험이 없으므로(`git grep loadStoreScopedRead -- 'web/**/*.test.*'` 결과가 이 파일의 주석 1건뿐) `feature-server.test.ts`에 단언 1개를 이관합니다 | 중간. 회귀 시험이 사라지는 자리입니다 |
| A9 §2.4.1 BFF `GET/POST /api/growth/campaigns/[campaignId]/[action]` | 삭제 | `web/app/api/growth/campaigns/[campaignId]/[action]/route.ts:1-23`, 동반 코드 `web/lib/manager-catchall-routes.ts:144-162`(`// ── 캠페인(campaign)` 구역, `campaignGetTarget`·`campaignPostTarget`), 시험 `web/lib/manager-catchall-routes.test.ts:4-5,143-158,169-170` | web 호출 0건(`/api/growth/campaigns`는 `CampaignPlanForm.tsx:124`가 부르는 별도 `campaigns/route.ts`). 허용목록 함수 소비자는 이 route와 시험뿐. `campaign-manual-result` 종류는 `manager-bff.ts:531,1022`만 소비 | `manager-catchall-routes.test.ts`의 `describe('캠페인(campaign) 경로')`(it 2개), `🔒 공허한 통과 방지`의 두 줄(`:169-170`)과 `toHaveLength(9)` -> `7`, `OTHER` 상수(`:32`)와 import 2줄 | `test/harness/test_bff_backend_path_parity.py`의 `assert len(_allowlist_paths()) >= 9`를 `>= 7`로 고치고 메시지 수치를 맞춥니다(현재 정확히 9, 삭제 후 7을 재현). `manager-catchall-routes.ts` import의 `grantOpportunityId` 제거, 헤더 주석 '이 4종' -> '이 3종'. 연쇄 후보: `manager-bff.ts:531`(`'campaign-manual-result'` 유니온 항목), `:1022-1028`(검증기 약 7줄)은 소비자가 사라집니다. 이 파일은 PLAN68 재설계 인접이라 이 묶음에서는 건드리지 않고 표시만 합니다 | 중간. 백엔드 `GET /v1/growth/campaigns/{id}/observations`와 `POST .../manual-result-attestations`(`src/infrastructure/api/growth.py:2562-2579`)의 마지막 BFF가 사라지므로 엔드포인트 영역 명세(등급 4)에 전달해야 합니다. dc-c §6.7은 앞으로 UI를 붙일 계획이 있을 수 있다고 소유자 확인을 권했습니다 |
| A10 §2.4.1 BFF `GET /api/growth/campaigns/[campaignId]/dispatch-preview` | 삭제 | `web/app/api/growth/campaigns/[campaignId]/dispatch-preview/route.ts:1-28` | `git grep -n "dispatch-preview" -- web e2e`에서 이 파일 자신 외 0건(백엔드 시험 `test_growth_api_pg.py:222,240`, `test_campaign_direct_dispatch_forbidden.py:41`은 백엔드 경로를 직접 호출). docs/plans에도 사용 언급 없음 | 없음 | 없음 | 낮음. 백엔드 `GET /v1/growth/campaigns/{id}/dispatch-preview`(`growth.py:2516`)가 BFF 고아가 되므로 엔드포인트 명세에 전달 |
| A11 §2.4.1 BFF `GET /api/incidents/[incidentId]` | 삭제 | `web/app/api/incidents/[incidentId]/route.ts:1-26` | 호출 0건. `IncidentCloseForm.tsx:115,135,179`는 `[incidentId]/[...action]/route.ts`만 호출. 화면 `store/incidents/[incidentId]`는 서버 직접 호출. `GET /api/incidents` 목록 route는 별개 파일이라 남음 | 없음 | 없음 | 낮음. 삭제 뒤 `GET /api/incidents/{id}`는 `[...action]`이 한 조각 이상을 요구해 404가 됩니다(호출처 없음) |
| A12 §2.4.1 + D-29 BFF `POST /api/onboarding/workspaces/provisional` | 삭제 (확인 완료) | `web/app/api/onboarding/workspaces/provisional/route.ts:1-43` | 3.5절 참고 | 없음(이 route 전용 시험 없음) | 3.5절 참고 | 3.5절 참고 |

### 3.2 §2.4.2 추정 (10행)

| 목록 위치 | 판정 | 현재 위치 | 참조 확인 | 함께 지울 것 | 함께 고칠 것 | 위험 |
|---|---|---|---|---|---|---|
| B1 §2.4.2 `EntitlementState` | 삭제 (확신 중) | `web/lib/entitlements.ts:14-18` | `git grep -nw EntitlementState -- web e2e`: 선언 1건, 주석 `:6` 1건, `web/lib/api/generated.ts:403,405`(OpenAPI 생성 스키마). 나머지 히트는 `src/`·`test/unit/domain/test_feature_gate.py`의 백엔드 enum(별개 정의). 같은 파일의 `Entitlement.state`와 `unlockHint(state: string)`가 문자열을 받아 타입을 쓰지 않음. `generated.ts:405`가 같은 4값 유니온을 이미 제공 | 없음 | 없음. 파일 머리 주석 `:6`의 `(EntitlementState)`는 백엔드 도메인 enum을 가리키는 문장이라 고치지 않습니다(목록의 '주석 함께 정리'는 불필요) | 낮음. `PLAN_47_app_delivery.md:373`도 백엔드 enum 언급입니다 |
| B2 §2.4.2 `emptyDraft` | 이관 (시험 파일에서 `draftFromSubmission(submission())`으로 대체) | `web/lib/availability-draft.ts:89-91` | 제품 호출 0건. 호출은 `availability-draft.test.ts:8(import),74,79,113,149`뿐. `draftFromSubmission(submission())`은 같은 시험 `:72`가 '7일 전부 unset'을 이미 단언하므로 동일한 값을 만듭니다(`WEEK='2026-07-13'`, `weekStart: WEEK`) | `availability-draft.test.ts:74`의 `expect(emptyDraft(WEEK)).toHaveLength(7)` 한 줄 | `:79`, `:113`, `:149`의 `emptyDraft(WEEK)`를 `draftFromSubmission(submission())`으로 바꾸고 `:8` import 삭제 | 낮음 |
| B3 §2.4.2 `CATEGORY_ORDER` | 삭제 | `web/lib/notification-inbox.ts:52-57` | `inboxSections`(`:59`)는 이 상수를 쓰지 않음(파일 안 참조는 선언 1건뿐). 호출은 `notification-inbox.test.ts:6,72`뿐 | `notification-inbox.test.ts:71-73`의 `it('긴급 → 결정 → 대기 → 정보')` 1개와 `:6` import. 실제 순서는 바로 아래 `:75` it가 `inboxSections` 결과로 이미 단언 | 없음. `InboxCategory` 타입(`:27`)은 유지 | 낮음 |
| B4 §2.4.2 `cellState` | 삭제 | `web/lib/schedule-matrix.ts:277-294` (주석 277-284 + 함수 285-294) | 제품 호출 0건. 시험 `schedule-matrix.test.ts:13(import),267-268`. `CellState` 타입(`:74`)은 이 함수의 반환형으로만 쓰임(`git grep -nw CellState -- web` 2건) | `schedule-matrix.test.ts`의 it `🔒 사람의 빈 칸은 휴무다`(`:262-269`) 1개와 `:13` import. 필요하면 `matrix.rows[..].cells[..].shifts.length`로 다시 씁니다 | `CellState` 타입(`:74`)도 함께 지웁니다. `test/unit/test_schedule_matrix_limits.py`는 `export const NIGHT_START_HOUR|NIGHT_END_HOUR|MAX_CONSECUTIVE_DAYS`만 읽어 영향 없음 | 낮음. 공석(`vacant`)과 휴무(`off`)를 가르는 의미는 `:257` it가 별도로 지킴 |
| B5 §2.4.2 `readyEntries`, `blockedEntries` | 삭제 | `web/lib/settings-nav.ts:172-174`, `:176-178` | 제품 호출 0건(`groupedEntries`를 `app/settings/page.tsx:8`이 씀). 시험 `settings-nav.test.ts:10,12(import),37,81,133` | `:81`의 it `막힌 항목은 사유와 해제 조건을 둘 다 말한다` | `:37`과 `:133`의 `readyEntries()`를 `SETTINGS_ENTRIES.filter((e) => e.state.kind === 'ready')`로 바꿉니다. `assertBlockedShape`와 양성 대조 it(`:72-100`)는 B10 판단 전까지 남기고, 필요하면 `blockedEntries()` 자리에 `SETTINGS_ENTRIES.filter(...)`를 둡니다 | 중간. B10과 결합되어 있어 B5만 먼저 하면 `blocked` 변형이 시험에서만 살아 있게 됩니다 |
| B6 §2.4.2 `activeStaffTab` | 삭제 | `web/lib/staff-nav.ts:106-111` | 제품 호출 0건. `StaffShell`은 모든 `/work/**` 페이지가 `active="today|attendance|more"`를 직접 넘김(`web/app/work/*/page.tsx` 8곳). 시험 `staff-nav.test.ts:6,105-110` | `staff-nav.test.ts`의 it `현재 탭을 하위 경로에서도 잡는다`(`:105-110`)와 import | `StaffNavKey` 타입은 유지 | 낮음 |
| B7 §2.4.2 `lastStep` | 삭제 | `web/lib/store-history.ts:97-105` (주석 97-102) | 제품 호출 0건. 시험 `store-history.test.ts:8,101-107` | `store-history.test.ts`의 it `마지막 걸음이 지금 어디서 멈춰 있는지 말한다`와 import | 없음 | 낮음 |
| B8 §2.4.2 `chartTick` | 삭제 | `web/lib/display-date.ts:156-166` (+ 상수 `TICK` `:71`, 머리 표 `:28`의 '차트 축' 행 설명) | 제품 호출 0건(`components/ui/charts.tsx`는 안 씀). 시험 `display-date.test.ts:7,54-56,65` | `display-date.test.ts`의 it `차트 축만 짧은 모양을 쓴다`와 `:65`의 `expect(chartTick(bad)).toBeNull();` 줄과 import | `test/harness/test_business_date_single_source.py:164` 주석의 '실제로 `display-date.ts` 가 이 둘을 쓴다'는 사실과 달라지므로 문구만 고칩니다(합성 소스를 쓰는 음성 대조라 시험 동작은 그대로). 같은 센서의 `Asia/Seoul` 존재 단언(`:185-190`)은 유지됨 | 낮음 |
| B9 §2.4.2 `traceLabel` | 삭제 (확신 낮음) | `web/lib/error-surface.ts:187-196` | 제품 호출 0건. 시험 `error-surface.test.ts:3,123-132`. 주석에 설계 의도가 있음: '문의를 쓸 때 그대로 읽어 주면 되는 값, `/support` 가 생긴 뒤에도 남는다' | `error-surface.test.ts`의 `describe('traceLabel')`(it 2개)와 import | `error-surface.ts:38`의 `traceLabel` 언급 문장 | 중간. `/support` 문의 작성에 '오류 참조' 한 줄을 넣으려는 의도(주석 `:183-193`)가 계획에서 살아 있는지 확인 필요(6절) |
| B10 §2.4.2 `SettingsEntryState`의 `blocked` 변형 | 삭제(선택, 기본 묶음에서 제외) | `web/lib/settings-nav.ts:21`, `web/app/settings/page.tsx:59-63`(`BLOCKED` 상수 포함), `web/lib/settings-nav.test.ts:72-100` | `SETTINGS_ENTRIES` 9개 모두 `state: { kind: 'ready' }`(`grep -n "kind: 'ready'" web/lib/settings-nav.ts` 결과 :57,68,86,100,113,129,140,153,168 의 9줄, :20 은 타입 선언). `blocked`는 시험과 표시 분기에서만 살아 있음 | `settings-nav.test.ts`의 `assertBlockedShape`, 양성 대조 it, `blockedEntries` it | `settings-nav.ts:1-8,48` 머리 주석, `app/settings/page.tsx`의 `BLOCKED`·`state-badge--wait`·`hub-card-lock` 분기, `data-unlocked` | 중간. '잠긴 기능을 숨기지 않고 사유와 해제 조건을 함께 보인다'는 규칙(PLAN_49 M3, `/store` 게이트 허브와 같은 규칙)이 코드와 시험에서 모두 사라집니다(6절) |

### 3.3 §3.4 즉시 처리분 (consent 레거시 1행, exportBody 1행)

| 목록 위치 | 판정 | 현재 위치 | 참조 확인 | 함께 지울 것 | 함께 고칠 것 | 위험 |
|---|---|---|---|---|---|---|
| C1 §3.4 consent 레거시 도우미 6개 | 삭제 | `web/lib/consent-terms.ts`: `CONSENT_CHANNEL` `:14-15`, `isDraftTerms` `:58-61`, `missingRequiredConsents` `:69-88`, `consentSatisfied` `:90-95`, `ConsentSubmissionItem` `:102-107`, `consentSubmission` `:109-130` | 제품 호출 0건(`git grep -nw`로 각 심볼: `web/lib/consent-terms.test.ts` 외 없음). 제품은 `consent-contract.ts`의 `termCommand`를 `ConsentTermsForm.tsx:64-67`이 씀. 유지해야 하는 것: `CONSENT_VERSION`(`ConsentTermsForm.tsx:9,103`, `consent-server.ts:7`), `CONSENT_TERMS`(`ConsentTermsForm.tsx:8,39-59`, `consent-contract.ts:2,117`, `consent-labels.test.ts:6`), `REQUIRED_PURPOSES`(`consent-contract.ts:2,72`, `consent-server.ts:8,25`), `canSubmitConsent`(`ConsentTermsForm.tsx:10,44`), `ConsentRecord`(`consent-server.ts:9,25`; 같은 이름이 `consent-filter.ts:23`에도 따로 있으니 혼동 주의). `archive/mobile/app/index.tsx:128-129`의 `CONSENT_CHANNEL`·`CONSENT_VERSION`은 같은 이름의 별개 지역 상수 | `web/lib/consent-terms.test.ts`의 `describe('missingRequiredConsents')`(it 6개), `describe('consentSubmission')`(it 4개), 그 둘만 쓰는 `granted` 헬퍼, `:7-12`의 해당 import | `consent-terms.ts:8-11` `CONSENT_VERSION` 주석('`isDraftTerms` 가 이것으로 판정하고 화면이 미확정 배지를 띄운다')을 사실에 맞게 고칩니다. `consent-terms.test.ts:37-41`의 `isDraftTerms` 단언은 지우지 말고 `expect(CONSENT_VERSION.startsWith('draft-')).toBe(true)`로 바꿔 '확정 문안 전에는 버전이 스스로 초안임을 말한다'는 불변식을 유지합니다. `docs/operations/REMAINING_WORK_20260906.md:668-669,927`의 `isDraftTerms` 인용은 이미 낡았습니다(`ConsentTermsForm.tsx`는 `isDraftTerms`를 쓰지 않고 `:103`이 버전 문자열만 보임). 인용을 고칩니다 | 중간. 왕복 일관성 시험(`consentSubmission` -> `consentSatisfied`)이 사라지지만 두 함수가 함께 사라지므로 잃는 보증은 없습니다. 확정 약관이 오면 `startsWith('draft-')` 단언을 같이 바꿔야 합니다 |
| C2 §3.4 `exportBody` | 보류 (규칙 7: D-28) | `web/lib/order-actions.ts:112-118` | 호출은 `web/lib/bff-seam.test.ts:80(import),344,538`뿐. 제품 `OrderProposalActions.tsx:114-122`는 같은 본문(`proposalVersion`, `format`, `idempotencyKey`)을 인라인으로 만듭니다. `test_write_envelope_parity.py:98`은 같은 파일의 `ORDER_ENVELOPE`만 읽음 | 지우지 않습니다 | 지우는 대신 `OrderProposalActions.tsx:114-122`가 `exportBody`를 쓰게 연결하는 쪽이 D-28의 권고입니다. 이 묶음에서는 다루지 않습니다 | 해당 없음 |

### 3.4 §4.4 등급 3 (4행, 사용자가 제거를 승인함)

| 목록 위치 | 판정 | 현재 위치 | 참조 확인 | 함께 지울 것 | 함께 고칠 것 | 위험 |
|---|---|---|---|---|---|---|
| D1 §4.4 정적 화면 `tax`·`reports`·`agent-ops` | 삭제(조건부, GS-1) | `web/lib/surfaces.ts`의 키 3개(`tax` `:160`, `reports` `:173`, `agent-ops` `:182`), 렌더러 `web/components/SurfaceClient.tsx` | 제품 링크 0(`web/lib/deep-surfaces.ts:56-57`가 '대응 경로 0건인 정적 껍데기라 링크하지 않는다'고 적음). e2e만 열음: `readable-surfaces.spec.ts:61`(`/tax`, `/reports`), `phase2-surfaces.spec.ts:9,10,53`(`/tax`, `/agent-ops`). `agent-ops`만 `/api/dashboard`를 부름(`SurfaceClient.tsx:89,317-321`의 `dashboardSurfaces`). `owner`·`hq`는 `[surface]/page.tsx`에서 `ManagerBriefingSurface`로 가서 SurfaceClient를 거치지 않으므로 `agent-ops`만 실제 소비자 | GS-1에 포함 | GS-1(4절). `surfaces.test.ts`의 `STATIC_ONLY` 구역(`:25-57`) 전체 삭제 | 높음. `agent-ops` 삭제는 `SurfaceClient.tsx`의 `RunInspector`(`:175-235`)와 '이번 달 모델 비용' 칸(`<dt>이번 달 모델 비용</dt>`)이 사라진다는 뜻이고, `test/unit/test_monthly_budget_accounting.py::test_the_number_reaches_a_screen`이 바로 그 문자열을 `SurfaceClient.tsx`에서 단언합니다. 4절 GS-1 참고 |
| D2 §4.4 `contracts.ts` DTO 별칭 8개 | 삭제 | `web/lib/api/contracts.ts:16-23` (`ManagerCaseDTO`, `OperationSessionDTO`, `ScheduleDTO`, `MarginDTO`, `GrantDossierDTO`, `CustomerCaseDTO`, `IncidentDTO`, `CampaignOpportunityDTO`). `BriefingDTO`(`:15`)와 재수출(`:7-14`)은 유지 | 8개 이름을 `git grep -nw`로 검색한 결과 web·e2e·archive/mobile에서 `contracts.ts` 선언 외 0건. test/의 히트(`GrantDossierDTO`, `CustomerCaseDTO`, `IncidentDTO`, `CampaignOpportunityDTO`)는 백엔드 Pydantic 클래스이고 `components['schemas'][...]` 이름은 `generated.ts`(자동 생성)에 따로 있음. `contracts.ts`를 import하는 곳은 `contracts.test.ts:8`(API_OPERATIONS 등)과 `contract-parity.test.ts:6`(`BriefingDTO`)뿐 | 없음 | 없음. `test/unit/api/test_openapi_types_generation.py:34-41`이 같은 스키마 이름 9개가 백엔드 OpenAPI에 있는지 이미 단언하므로, 별칭이 주던 '스키마가 사라지면 tsc 실패'라는 부수 효과는 그 시험이 대신합니다 | 낮음. PLAN_68B 계열에서 별칭을 점진적으로 늘리려던 선제 스캐폴드(`contracts.ts:1-2`)였으나 승인에 따라 삭제 |
| D3 §4.4 `hasNoDuplicates` | 이관 (시험 파일의 지역 술어로) | `web/lib/notification-inbox.ts:88-101` (주석 88-91 + 함수 92-101) | 제품 호출 0건. 호출은 `notification-inbox.test.ts:7(import),89,98,109,117,154`뿐. `PLAN_49_mypaiso_frontend.md:1065`가 이 술어를 알림함 '중복 방지 센서'로 명시 | `notification-inbox.ts`에서 함수와 주석 삭제 | `notification-inbox.test.ts` 상단에 같은 본문을 지역 함수로 두고 `:7` import 삭제. `PLAN_49:1065`의 `hasNoDuplicates` 표기를 '시험 파일의 지역 술어'로 보충(선택). 5개 호출과 양성 대조(`:117`)는 그대로 유지 | 낮음. 센서의 의미는 보존됩니다 |
| D4 §4.4 `finance/margin-trend`, `finance/margins` BFF | 삭제 (등급 3 승인. margin-trend는 W6, margins는 GS-3) | `web/app/api/finance/margin-trend/route.ts`, `web/app/api/finance/margins/route.ts` | `margin-trend`: 호출 0건(`MarginTrendPanel`은 `web/lib/feature-server.ts:129`로 상류를 직접 부름). `git grep -n "margin-trend" -- web e2e`의 나머지 히트는 CSS 클래스 `.margin-trend-bar`·`.margin-trend-track`와 `e2e/demo/tests/07-margin-drilldown.spec.ts:337-340`의 선택자뿐. `margins`: 호출처가 `LiveFeatureSurface.tsx:42`(`margin` 키) 1곳 | 없음 | `scripts/seed/seed_franchise_demo.py:912` 주석의 `web/app/api/finance/margin-trend/route.ts` 인용은 주석만이므로 문구 수정. `PLAN_68B_agent_manager_experience.md:212`가 U09의 기존 자산으로 열거 | 중간. U09 구현이 BFF를 재사용하려 하면 되살려야 합니다(dc-c §6.6). `margins`를 단독으로 먼저 지우면 구 `/margin` 표면이 깨지므로 GS-3와 함께만 지웁니다 |

### 3.5 D-29 `onboarding/workspaces/provisional` BFF 확인 결과 (A12)

판정: 삭제. 확인 항목과 근거는 다음과 같습니다.

1. I-3 센서가 이 BFF 경로를 기대하는가: 아니요. `PLAN_49_mypaiso_frontend.md:333`(I-3)과 `:949`(호출처 유일성)가 말하는 센서의 실물은 `test/unit/api/test_user_scope_call_sites.py`이며, `src/` 아래 Python 파일만 AST로 훑어 `resolve_user_scope_identity`·`resolve_http_user_scope_identity` 호출 지점을 `("infrastructure/api/onboarding.py", "create_onboarding_router.user_scope")`와 `("infrastructure/api/invitations.py", "create_invitation_router.invitee")` 두 곳으로 고정합니다. web 파일을 읽지 않습니다(`_SRC = parents[3] / "src"`).
2. 상류 `web/app/auth/callback/route.ts`가 이 BFF를 거치지 않는가: 거치지 않습니다. `provision(accessToken)`(`:71`)이 `process.env.STOREOS_API_URL`로 `/v1/onboarding/workspaces/provisional`을 직접 `fetch`하고(`:76`) 헤더에 방금 교환한 `data.session.access_token`(`:57`)을 Bearer로 싣습니다. `/api/onboarding/workspaces/provisional` 문자열은 callback에 없고, 시험 `web/app/auth/callback/route.test.ts:133`이 직접 호출하는 상류 URL과 Bearer 헤더를 단언합니다.
3. 다른 호출처: `git grep -n "onboarding/workspaces" -- web e2e scripts` 결과가 이 route 파일, callback(직접 상류), `web/lib/api/generated.ts:189`(생성 스키마)뿐입니다. e2e 0건, scripts 0건, archive/mobile 0건.
4. 미들웨어 영향: `web/lib/supabase/proxy.ts`의 `PUBLIC_PREFIXES`·`PUBLIC_EXACT_PATHS`에 이 경로가 없어, 비로그인 호출은 이미 401입니다. 삭제해도 공개 경로 목록과 `proxy.test.ts`는 바꾸지 않아도 됩니다.
5. 센서: `web/lib/e2e-mock.test.mjs`의 갈래 쿠키 소비자 열거는 이 route만 지우면 21 -> 20이고(하한 8), `test_bff_backend_path_parity.py`는 이 route의 상류 URL이 `` `${apiUrl...}/v1/onboarding/workspaces/provisional` `` 템플릿이라 센서의 `/v1/` 따옴표 추출 패턴에 걸리지 않아 영향이 0입니다(`bff_counts.py`로 확인).
6. 함께 고칠 것: `docs/audits/production_readiness_20260903/security.md:176`의 '[심각도: 중간] BFF가 검증하지 않은 호출자 토큰을 상위로 중계한다' 항목에 '2026-10 W3 커밋으로 route 삭제, 해소'를 덧붙이는 정도(선택). 다른 코드·시험 수정은 없습니다.
7. 위험: 낮음. `web/app/api/onboarding/workspaces/` 디렉터리가 비어 사라지고, `web/.next/types`에 낡은 참조가 남을 수 있습니다. 백엔드 `POST /v1/onboarding/workspaces/provisional`은 callback이 계속 직접 호출하므로 엔드포인트 영역 분류(CALLED)는 바뀌지 않습니다.

### 3.6 목록 밖에서 새로 찾은 항목 (1행)

| 목록 위치 | 판정 | 현재 위치 | 참조 확인 | 함께 지울 것 | 함께 고칠 것 | 위험 |
|---|---|---|---|---|---|---|
| N1 목록 밖: `e2e/fixtures/surfaces.ts` (§3.4 구 [surface] 행이 '수정해야 하는 fixture'로 적었으나 실제로는 import가 없음) | 삭제 (W1) | `e2e/fixtures/surfaces.ts:1-29` (`PRODUCT_SURFACES`, `NARROW_EXTRA_SURFACES`, `NARROW_WIDTHS`) | `git grep -nE "PRODUCT_SURFACES|NARROW_EXTRA_SURFACES|NARROW_WIDTHS" -- e2e web test scripts`에서 선언 3건 외 0건, `git grep -n "fixtures/surfaces"`는 `docs/release/plan68/evidence/**`의 동결 기록뿐. `readable-surfaces.spec.ts:22-82`는 자체 `SURFACES` 배열을 따로 갖고 있어 이 파일을 쓰지 않습니다(주석은 '한 곳이 소유한다'고 적지만 실제 소유자가 아님). `e2e/shell-narrow.spec.ts` 등 다른 spec도 import 0건 | 없음 | 없음 | 낮음. 복제 목록이 둘 있다는 사실 자체가 `sync-list-cannot-count-itself`의 사례입니다. GS-5에서 `readable-surfaces.spec.ts`의 `SURFACES`를 고칠 때 한 곳만 남깁니다 |

## 4. DEL-S 조건부 묶음 GS: 구 [surface] 표면 정리

### 4.0 전제, 결정이 필요한 것, 정리 뒤에 남는 모양

- 소유자가 정리 시점을 정해야 합니다(결함 의심 D-31). 사용자가 등급 3 제거를 승인했으므로 `tax`·`reports`·`agent-ops`는 지울 수 있지만, 나머지 13개 키는 목록이 '조건부'로 표시했습니다. 이 명세는 16개 키를 모두 지우는 계획을 적습니다.
- 정리 뒤 `surfaces` 키는 8개로 줄어듭니다: `labor`, `monitoring`, `forecast`, `franchise`, `social`, `location`(LiveFeatureSurface, `DeepSurfaceLinks`가 링크), `owner`, `hq`(ManagerBriefingSurface, 등급 5). 그러면 `[surface]/page.tsx`는 두 렌더러만 남습니다.
- 지우는 16개 키: `consent`, `staff`, `approvals`, `store-onboarding`, `inquiries`, `schedule`, `margin`, `grants`, `orders`, `policies`, `incidents`, `reviews`, `campaigns`(13개, §3.4) + `tax`, `reports`, `agent-ops`(3개, §4.4).
- 결정 필요 1 (차단): `agent-ops`의 Run inspector와 '이번 달 모델 비용' 칸은 `SurfaceClient.tsx`에만 있습니다. `test/unit/test_monthly_budget_accounting.py::test_the_number_reaches_a_screen`(`:210-238`)이 `web/components/SurfaceClient.tsx`를 직접 읽어 `<dt>이번 달 모델 비용</dt>`, `modelSpendLabel(overview.tenant_policy_quota)`, `집계 없음`이 있는지 단언합니다. 지우면 이 시험이 파일 없음으로 실패합니다. 모델 비용을 보여 줄 다른 화면을 먼저 정하거나, 이 센서를 '화면 없음'으로 의도적으로 내리고(`register-gaps-as-sensors` 방식으로 사유를 적어 등재) 진행해야 합니다.
- 결정 필요 2 (차단): `web/components/ApprovalQueue.tsx:47-49`의 `surfaceTitle(kind)`가 `surfaces[kind].title`로 승인 항목의 '대상' 라벨을 만듭니다(`:674`, 제안의 `target_kind`가 표면 키이므로 `orders`, `schedule`, `campaigns` 등). 키를 지우면 `Object.hasOwn` 검사에서 빠져 라벨이 원문 키(`orders`)로 떨어집니다. 오류도 시험 실패도 없이 사용자 표면만 영문으로 바뀝니다(`ApprovalQueue.test.tsx:33`이 `target_kind: 'orders'`를 쓰지만 `git grep -n "재고·발주 추천" -- web e2e test`가 `surfaces.ts:150`과 `phase2-surfaces.spec.ts:9`만 보여 주므로 라벨을 단언하는 시험은 없습니다. 즉 지금 어떤 센서도 이 퇴행을 잡지 못합니다). 키를 지우기 전에 `ApprovalQueue.tsx`에 `target_kind` -> 한글 라벨 표를 옮겨 두어야 하며, 값의 전수는 제안 원천(`src/infrastructure/api/product_approvals.py:283`의 `target AS target_kind`)에서 확인해야 합니다.
- 결정 필요 3 (센서): `test/harness/test_e2e_kit_liveness_guard.py:13-20`이 `e2e/tests`에 `staff-flow.spec.ts`, `owner-approval.spec.ts`, `capability-flows.spec.ts`, `phase2-surfaces.spec.ts`가 있는지 단언합니다. 이 spec들을 지우거나 비우려면 이 집합을 바꿔야 합니다. 권고: `{"staff-work.spec.ts", "owner-approval-shell.spec.ts", "capability-flows.spec.ts", "phase2-surfaces.spec.ts"}`(앞 둘은 새 셸 대응 spec이 이미 실재하고, 뒤 둘은 축소해 유지합니다).
- 결정 필요 4 (제품): 지운 표면의 e2e 보증이 새 셸에서 대체되는지 확인해야 합니다. `/settings/consents`(ConsentSurface)에는 e2e `goto`가 0건이며 vitest(`ConsentSurface.test.tsx`, `consent-contract.test.ts`, `api/consents/route.test.ts`)가 동의 철회 명령(`expectedEventId: null` + `idempotencyKey`)을 지킵니다. `자동발주는 제공하지 않습니다` 문구 단언(`phase2-surfaces.spec.ts:20`)은 이 spec이 유일한 소비자이고 문구의 정본(`surfaces.ts:152`)도 같이 사라집니다. 새 재고 화면(`/store/inventory`)에 같은 경계 문구가 필요한지 정해야 합니다.

### 4.1 항목 표 (C3~C11 9행. D1은 3.4절의 표에 있음)

| 목록 위치 | 판정 | 현재 위치 | 참조 확인 | 함께 지울 것 | 함께 고칠 것 | 위험 |
|---|---|---|---|---|---|---|
| C3 §3.4 구 [surface] 키 13개 | 삭제(조건부, GS-1~4) | `web/lib/surfaces.ts` 키 정의(4.2절 표), `web/app/[surface]/page.tsx:60-81`의 분기 | 키별 UI 링크 0, e2e만 열음(4.2절). 링크 생산자는 `DeepSurfaceLinks.tsx:36`뿐이고 6개 live 키만 링크. `surfaces`를 키로 읽는 코드는 `[surface]/page.tsx:37,49,61`, `ApprovalQueue.tsx:48`(결정 필요 2), `surface-hub.ts`, 시험 5개입니다. 이 키 문자열을 코드에서 링크로 쓰는 곳은 없음(따옴표로 감싼 `/consent` 등을 검색한 결과 e2e와 주석뿐) | 4.3절 | 4.3~4.5절 | 높음. 결정 필요 1, 2, 3 |
| C4 §3.4 `IncidentOwnerSurface` 묶음 | 삭제(조건부, GS-2) | `web/components/IncidentOwnerSurface.tsx`(138줄), `web/lib/incident-types.ts`(59줄), `web/lib/incident-types.test.ts`(28줄, it 1개) | prod importer는 `[surface]/page.tsx:6,64` 한 곳. `incident-types.ts`는 이 컴포넌트만 import. `GET /api/incidents` 목록 호출은 이 컴포넌트(`:34`)뿐이고 POST는 `StaffIncidentIntake.tsx:105`가 씀 | 세 파일 통째 | `test/harness/test_bff_state_filters_match_the_backend.py`의 `_INCIDENT_TYPES`(`:39`)와 `_PAIRS` 마지막 튜플(`:47-48`, '세 번째 사본')과 docstring `:21-22`를 제거합니다. `surfaces.test.ts`의 `LEGACY_ONLY`에서 `IncidentOwnerSurface.tsx` 제거. `web/app/api/incidents/route.ts`의 GET 핸들러는 호출처가 사라집니다(POST만 유지) | 중간. 상태 집합 사본 3개 중 하나가 줄지만 `manager-bff.ts`의 `INCIDENT_STATES` 대조가 남아 센서의 보증은 유지됩니다 |
| C5 §3.4 `SurfaceClient.tsx` | 삭제(조건부, GS-1) | `web/components/SurfaceClient.tsx`(656줄), `web/components/SurfaceClient.consent.test.tsx`(it 5개) | prod importer는 `[surface]/page.tsx:9,76` 한 곳. 부르는 BFF 중 이 컴포넌트 전용은 `/api/actions`(`:528`), `/api/dashboard`(`:319`), `/api/onboarding`(`:381`) 셋뿐이고 `/api/consents`, `/api/approvals`, `/api/inquiries`, `/api/operations/daily-status`, `/api/stores`는 다른 호출처가 있음. import하는 `consent-contract.ts`, `bff-input.ts`, `display-date.ts`, `business-date.ts`, `SurfaceHero.tsx`, `live-feature-types.ts`는 모두 다른 곳에서도 씀(`orphans.py` 정적 확인: 고아로 남는 모듈 0, import가 끊기는 export는 `consent-contract.ts`의 타입 `PublishedConsentTerm` 하나) | 두 파일 통째 | `test_monthly_budget_accounting.py::test_the_number_reaches_a_screen`(결정 필요 1). `surfaces.test.ts`: `LEGACY_ONLY`의 `SurfaceClient.tsx` 제거, 양성 대조(`existsSync(components/SurfaceClient.tsx)`와 `files.some(basename === 'SurfaceClient.tsx')`)를 남는 렌더러(`LiveFeatureSurface.tsx`)로 교체. `web/app/globals.css`의 RunInspector 전용 규칙(`.live-overview`, `.inspector-heading|kpis|details|summaries`, `.run-table-wrap`, `.run-table`, `.run-state`, `.empty-run`, `.compact-counts`가 `:399-422` 부근에 있고 미디어 질의 안의 `:819-824`, `:852-855`에도 같은 계열이 있음)은 SurfaceClient만 쓰므로 고아가 됩니다. 단 `.read-only-badge`(`:402`, `:853`)는 `LaborCorrectionSection`, `LiveFeatureSurface`, `IncidentOwnerSurface`도 쓰므로 지우면 안 됩니다. `web/lib/style-classes.test.ts`는 'JSX 클래스가 CSS에 있는가'만 단방향으로 검사하므로(`:15-16`의 `DEFINED` 집합) 고아 CSS는 시험을 깨지 않습니다. 따라서 CSS 정리는 GS-1에서 필수가 아니며 선택 후속 커밋으로 둡니다. 토큰 센서(`design-tokens.test.ts`, `brand-tokens.test.ts`)가 '쓰이지 않는 토큰'을 검사하는지는 정적으로 확인하지 않았습니다. 동의 철회 명령의 동등 보증이 `ConsentSurface.test.tsx`에 있는지 확인 | 높음. 결정 필요 1. 동의 화면(`/consent`, `ConsentSurface`와 다른 SurfaceClient 분기)과 직원 홈(`/staff`)이 같이 사라집니다 |
| C6 §3.4 BFF `/api/actions` | 삭제(조건부, GS-1) | `web/app/api/actions/route.ts`(33줄) | 호출 `SurfaceClient.tsx:528`, e2e `owner-approval.spec.ts:52` | 없음 | `web/lib/bff-input.test.ts:60`의 `ROUTES`에서 항목 제거 및 describe 제목 '넷' -> '셋'. `web/lib/e2e-mock.test.mjs:150-171`의 `test('web action payload matches the strict backend contract')` 전체 삭제(이 route를 `read`로 읽음). `docs/qa/*.json`과 `docs/qa/endpoints.json`에 낡은 항목이 남을 수 있음(목록 §9.2) | 중간. 백엔드 `POST /v1/actions`가 BFF 고아가 되는지 엔드포인트 명세에 전달 |
| C7 §3.4 BFF `/api/dashboard` | 삭제(조건부, GS-1) | `web/app/api/dashboard/route.ts`(94줄) | 호출 `SurfaceClient.tsx:319`(`agent-ops`)뿐. `web/lib/promotions-e2e.ts:5` 주석이 이 파일의 주석을 인용 | 없음 | `promotions-e2e.ts:5` 주석 문구 | 중간. 백엔드 `GET /v1/dashboard/overview`(`src/infrastructure/api/dashboard.py`)가 마지막 BFF를 잃으므로 엔드포인트 명세에 전달. `test_monthly_budget_accounting.py`의 백엔드 단언(`:222-230`)은 유지됩니다 |
| C8 §3.4 BFF `/api/onboarding`(상태) | 삭제(조건부, GS-1) | `web/app/api/onboarding/route.ts`(47줄) | 호출 `SurfaceClient.tsx:381`뿐. `web/lib/settings-nav.ts:67`의 `upstream: '/api/onboarding'`은 메타 문자열(호출 아님) | 없음 | `settings-nav.ts:67`을 실재하는 `/api/onboarding/stores`로 바꿉니다(시험은 `^/api/` 정규식만 보지만 지운 BFF를 가리키면 거짓 메타가 됩니다). `live-feature-types.ts`의 `store-onboarding` 파서 분기(`:135-178`)와 `web/lib/live-feature-onboarding.test.ts`(it 10개)도 소비자가 `SurfaceClient.tsx:384`뿐이라 함께 지웁니다. 새 `/onboarding` 쪽 상태 파서가 같은 보증(결제 필요를 숨기지 않는다, D-day를 클라이언트가 계산하지 않는다)을 시험하는지 확인 | 중간. 상류 `GET /v1/onboarding/status`는 서버 직접 호출이 남아 CALLED 유지 |
| C9 §3.4 BFF `/api/grants/matches` | 삭제(조건부, GS-3) | `web/app/api/grants/matches/route.ts`(23줄) | 호출 `LiveFeatureSurface.tsx:43`(`grants` 키)뿐. `/store/grants`는 상류를 직접 부름 | 없음 | 없음(`named` 경로 -1) | 낮음 |
| C10 §3.4 BFF `/api/growth/campaign-opportunities` (목록) | 삭제(조건부, GS-3) | `web/app/api/growth/campaign-opportunities/route.ts`(23줄). 하위 `[opportunityId]/plans/route.ts`는 남김 | 호출 `LiveFeatureSurface.tsx:54`(`campaigns` 폴백)뿐. `CampaignPlanForm.tsx:149`는 `.../plans`만 부름 | 없음 | 없음 | 낮음 |
| C11 §3.4 BFF `/api/inventory/status` | 삭제(조건부, GS-3) | `web/app/api/inventory/status/route.ts`(12줄) | 호출 `LiveFeatureSurface.tsx:44`(`orders` 키)뿐 | 없음 | `test/harness/test_inventory_write_callers.py:46`의 `_ALREADY_CALLED = "/api/inventory/status"`는 양성 대조인데, `web_sources()`가 호출 문자열을 `LiveFeatureSurface.tsx`에서만 찾으므로 키를 지우면 `test_the_inventory_is_not_empty`가 실패합니다. 다른 상시 호출 문(예: `"/api/stores"`)으로 바꾸고 `:101`의 `routes` 표 항목과 주석(`:45`)도 정리합니다. `web/lib/deep-surfaces.test.ts:112` 주석의 `/api/inventory/status` 인용 | 중간 |

### 4.2 키별 처리표 (16개 키)

| 키 | `surfaces.ts` 줄 | 렌더러 | `surface-hub.ts` 항목 | 새 셸 대응 | e2e가 여는 곳 | 비고 |
|---|---|---|---|---|---|---|
| `consent` | `:13` | SurfaceClient | onboarding | `/consent-terms`, `/settings/consents` | `phase2-surfaces.spec.ts:36`, `staff-flow.spec.ts:5`, `readable-surfaces.spec.ts:22` | `ConsentSurface`(`/settings/consents`)는 별개 컴포넌트로 유지 |
| `staff` | `:24` | SurfaceClient | today | `/work` | `staff-flow.spec.ts:12,35`, `readable:23` | `LiveSurfaceKey`의 `staff` 파서는 `StaffToday`가 쓰므로 유지 |
| `approvals` | `:66` | SurfaceClient | notifications | `/notifications/approvals` | `owner-approval.spec.ts:15,29,38`, `readable:26` | 결정 필요 2(ApprovalQueue 라벨) |
| `store-onboarding` | `:72` | SurfaceClient | onboarding | `/onboarding` | `owner-approval.spec.ts:21,46`, `readable:27` | `LiveSurfaceKey`의 `store-onboarding`과 파서 분기도 제거 |
| `inquiries` | `:167` | SurfaceClient | settings | `/support`, `/store/inquiries` | `phase2-surfaces.spec.ts:26`, `readable:26` | |
| `schedule` | `:85` | LiveFeatureSurface | ops | `/ops/schedule` | `capability-flows.spec.ts:10`, `readable:23` | `live-feature-types.ts:474-497` 파서, `weekRange` 제거 |
| `margin` | `:98` | LiveFeatureSurface | store | `/store/margin` | `capability-flows.spec.ts:16`, `readable:23` | `live-feature-types.ts:557-575` 파서 |
| `grants` | `:103` | LiveFeatureSurface | store | `/store/grants` | `capability-flows.spec.ts:21`, `readable:26` | `live-feature-types.ts:576-595` 파서와 `parseDossier`/`DossierView`(`:63-75,614-635`), `LiveFeatureSurface.loadDossier`(`:121-141`) 제거 |
| `orders` | `:149` | LiveFeatureSurface | store | `/store/inventory` | `phase2-surfaces.spec.ts:9,18`, `readable:23` | `live-feature-types.ts:393-429` 파서, `자동발주는 제공하지 않습니다` 문구(`:152`) |
| `policies` | `:60` | DelegationPolicySurface | settings | `/settings/policy` | `readable:61` | 컴포넌트는 `/settings/policy`가 `definition` 없이 쓰므로 유지(REDESIGN 인접). `[surface]/page.tsx`의 분기와 import만 제거 |
| `incidents` | `:114` | IncidentOwnerSurface | ops | `/store/incidents` | `readable:61` | C4 |
| `reviews` | `:109` | LiveFeatureSurface | ops | `/store/inquiries` | `phase2-surfaces.spec.ts:7`, `readable:61` | `live-feature-types.ts:179-200` 파서 |
| `campaigns` | `:126` | LiveFeatureSurface | store | `/store/campaigns` | `phase2-surfaces.spec.ts:7`, `readable:61` | `live-feature-types.ts:596-613` 파서 |
| `tax` | `:160` | SurfaceClient(정적) | store | 없음 | `phase2-surfaces.spec.ts:9`, `readable:61` | 제품 로드맵(세무)에서 채울 자리일 수 있음. 등급 3 승인 |
| `reports` | `:173` | SurfaceClient(정적) | settings | 없음 | `readable:61` | 파일럿 리포트 자리일 수 있음. 등급 3 승인 |
| `agent-ops` | `:182` | SurfaceClient(정적 + RunInspector) | settings | 없음 | `phase2-surfaces.spec.ts:10,53`, `readable:27` | 결정 필요 1. `AGENTS.md:98`이 이 키를 '옮긴 곳'으로 적음 |

### 4.3 GS 단계별 파일 작업

GS-1 (SurfaceClient 계열, 키 8개 + BFF 3개)
- 지움: `web/components/SurfaceClient.tsx`, `web/components/SurfaceClient.consent.test.tsx`, `web/app/api/actions/route.ts`, `web/app/api/dashboard/route.ts`, `web/app/api/onboarding/route.ts`, `web/lib/live-feature-onboarding.test.ts`.
- 고침: `web/lib/surfaces.ts`(키 8개 삭제: `consent`, `staff`, `approvals`, `store-onboarding`, `inquiries`, `tax`, `reports`, `agent-ops`), `web/lib/surface-hub.ts`(해당 키 제거), `web/app/[surface]/page.tsx`(SurfaceClient import와 마지막 폴백 분기를 `notFound()`로 대체하거나 두 렌더러만 남김), `web/lib/live-feature-types.ts`(`store-onboarding` 분기 `:135-178`과 `LiveSurfaceKey`의 `store-onboarding`), `web/lib/settings-nav.ts:67`, `web/lib/bff-input.test.ts`, `web/lib/e2e-mock.test.mjs`, `web/lib/surfaces.test.ts`, `web/lib/surface-hub.test.ts`, `web/lib/deep-surfaces.test.ts`(`productRoutes`의 `staff`는 유지, `store-onboarding` 항목 제거), `test/unit/test_monthly_budget_accounting.py`, `test/harness/test_e2e_kit_liveness_guard.py`.
- 선행: 결정 필요 1, 2, 3. `web/app/globals.css`의 RunInspector 전용 규칙은 시험을 깨지 않으므로 이 단계에서 필수가 아닙니다(C5 행 참고).

GS-2 (IncidentOwnerSurface 계열)
- 지움: `web/components/IncidentOwnerSurface.tsx`, `web/lib/incident-types.ts`, `web/lib/incident-types.test.ts`.
- 고침: `surfaces.ts`(`incidents`), `surface-hub.ts`, `[surface]/page.tsx`, `web/app/api/incidents/route.ts`(GET 핸들러 제거 여부는 선택), `test_bff_state_filters_match_the_backend.py`, `surfaces.test.ts`의 `LEGACY_ONLY`.

GS-3 (LiveFeatureSurface 6개 키 + policies + BFF 4개)
- 지움: `web/app/api/grants/matches/route.ts`, `web/app/api/growth/campaign-opportunities/route.ts`, `web/app/api/inventory/status/route.ts`, `web/app/api/finance/margins/route.ts`.
- 고침: `LiveFeatureSurface.tsx`(`endpoint`의 6개 분기, `contextLabel`, `dateControl`, `weekRange`, `loadDossier`와 dossier 상태 3개, 해당 JSX), `live-feature-types.ts`(`LiveSurfaceKey`와 `LIVE_FEATURE_FETCHABLE`에서 6개 키 제거 후 `labor`, `monitoring`, `forecast`, `franchise`, `social`, `location`만 남김, 파서 분기 약 140줄, `parseDossier`와 `DossierView`), `web/lib/live-feature-types.test.ts`(`:10-62` 중 `labor` 기대만 남기고 두 번째 it 삭제), `deep-surfaces.test.ts`(`:38`의 `>= 10`을 `>= 7`로, `:106-125`의 `productRoutes`는 `staff`만 남김, 4.5절 참고), `surfaces.ts`, `surface-hub.ts`, `[surface]/page.tsx`(`DelegationPolicySurface` 분기와 import), `test_inventory_write_callers.py`.
- 선행: 결정 필요 2(ApprovalQueue 라벨 표를 먼저 옮김).

GS-4 (레지스트리 정리와 남은 센서)
- `surfaces.ts`를 최종 8개 키로 맞춥니다. `surface-hub.ts`의 `SURFACES_BY_HUB`는 `today: ['owner','hq']`만 남기고 나머지는 빈 배열로 둡니다. `surfaces.test.ts`의 임계값 두 곳(`:72`의 `keys.length > 10`, `:150`의 `legacyKeys.length > 10`)을 `> 5`로, 양성 대조 샘플 `href="/approvals"`(`:152`)를 남는 키(`/labor`)로 바꾸고 `STATIC_ONLY` 구역을 삭제합니다. `surface-hub.test.ts:13`의 `>= 20`을 `>= 8`로 바꿉니다. 두 임계값을 안 고치면 키가 8개로 줄어드는 순간 둘 다 실패합니다. `staff-nav.test.ts:76`은 키 집합이 줄 뿐이라 수정이 필요 없습니다.
- `e2e/qa/screens.manifest.ts`와 `docs/qa/*`는 `/[surface]` 예외(`test_qa_screen_manifest.py:33`)가 남아 영향이 없습니다. 확인 명령: `uv run --frozen --no-sync pytest test/unit/test_qa_screen_manifest.py -q`.

GS-5 (e2e)와 GS-6 (문서)는 4.4절과 4.6절에 있습니다.

### 4.4 e2e spec 변경표

| 파일 | 처리 | 근거와 비고 |
|---|---|---|
| `e2e/tests/staff-flow.spec.ts` (test 2개) | 삭제 | `/consent`, `/staff`만 씀. 좁은 폭 레일 확인은 `shell-narrow.spec.ts`가 같은 규칙으로 가짐(주석 `:32-34`). 삭제하면 `test_e2e_kit_liveness_guard.py` 집합에서 빼야 함. 시드 `staff-ready`도 다른 사용처 0 |
| `e2e/tests/owner-approval.spec.ts` (test 4개) | 삭제 | 시험 1은 `/owner` 부분이 `owner-briefing.spec.ts`와 중복이고 `/approvals`와 `/store-onboarding` 부분은 SurfaceClient 전용. 시험 2와 3은 `owner-approval-shell.spec.ts`(`/notifications/approvals`, 시드 `runtime-approval`, `approvals-empty`)가 같은 보증을 가짐. 시험 4는 `/api/actions` 본문 `storeId` 고정이라 route와 함께 소멸. 시드 `owner-attention` 사용처도 0. `owner-approval-shell.spec.ts:6-8` docstring('구 표면을 걷어낼 때 이 파일만 남는다')을 현재형으로 고침 |
| `e2e/tests/capability-flows.spec.ts` (test 1개) | 축소 유지 | `/schedule`, `/margin`, `/grants` 구간 삭제, `/labor` 구간('신고·지급·법률 확정은 자동화하지 않습니다')만 남김. 시드 `capabilities-ready`는 유지. 주석(`:3-6`)의 `/schedule·/margin·/grants·/labor` 문구 수정 |
| `e2e/tests/phase2-surfaces.spec.ts` (test 3개) | 축소 유지 | test 1: 목록에서 `/reviews`, `/campaigns`, `/orders`, `/tax`, `/agent-ops` 제거(남김: `/social`, `/monitoring`, `/forecast`, `/location`, `/franchise`, `/hq`)하고 `/orders` 음성 단언 블록 삭제. test 2(`/inquiries`, `/consent`) 삭제. test 3(Run inspector) 삭제(`/owner`와 `/hq` 음성 루프도 대상 컴포넌트가 없어 공허해짐). `e2e/SSOT.md:31,36`의 설명도 갱신 |
| `e2e/tests/readable-surfaces.spec.ts` | 목록 수정 | `SURFACES`에서 16개 제거(`/consent`, `/margin`, `/schedule`, `/staff`, `/orders`, `/grants`, `/inquiries`, `/approvals`, `/agent-ops`, `/store-onboarding`, `/policies`, `/incidents`, `/reviews`, `/campaigns`, `/tax`, `/reports`)하고 `/labor`, `/monitoring`, `/forecast`, `/franchise`, `/social`, `/location`, `/hq`, `/owner`는 유지. 블록 주석(`:30-60`) 정리. 제거하지 않으면 각 항목이 404가 되어 `checked > 5` 양성 대조에서 실패합니다 |
| `e2e/tests/owner-briefing.spec.ts` | 주석만 | `:73`의 '구 셸 `/approvals`' 설명. 단언(`/notifications/approvals$`)은 그대로 |
| `e2e/fixtures/surfaces.ts` | 삭제 | N1(W1에서 이미 처리). 목록 §3.4가 '고칠 e2e fixture'라 적었으나 import가 없음 |
| `e2e/specs/mon-02-margin.md`, `mon-03-grant-hunter.md`, `peo-01-scheduler.md`, `owner-briefing.md` | 시작 경로 갱신 또는 폐기 | 각각 `/margin`, `/grants`, `/schedule`, `/approvals`가 시작 경로. `test_e2e_kit_liveness_guard.py`는 `specs/*.md`가 하나 이상 있기만 하면 됨 |
| `e2e/SSOT.md:20-36` | 표 수정 | `peo-01-scheduler`(`/schedule`), `staff-workspace`(`/staff`), `owner-approval`(`/owner`), `phase2-surfaces`(`/reviews`) 행과 '`phase2-surfaces`의 heading/버튼 통과는…' 문장을 새 상태에 맞춤 |

### 4.5 센서·시험 변경 요약표 (GS)

| 파일 | 고칠 곳 |
|---|---|
| `web/lib/surfaces.test.ts` | `STATIC_ONLY` 구역(`:25-57`) 삭제, `keys.length > 10`(`:72`)과 `legacyKeys.length > 10`(`:150`), `LEGACY_ONLY`(5개 중 `SurfaceClient.tsx`, `IncidentOwnerSurface.tsx` 제거, `DelegationPolicySurface.tsx`는 새 셸이 쓰므로 제외 사유 재검토), 양성 대조의 `SurfaceClient.tsx` 참조와 샘플 `/approvals` 교체 |
| `web/lib/surface-hub.test.ts` | `>= 20`(`:13`)을 `>= 8`로 |
| `web/lib/deep-surfaces.test.ts` | `liveSurfaceKeys().length >= 10`(`:38`)을 `>= 7`로(남는 `LiveSurfaceKey`는 6개 + `staff`). `productRoutes`(`:106-125`)는 `staff: 'app/work/page.tsx'` 한 항목만 남김. `endpointsBySurface().size >= 6`(`:39`)은 정리 뒤 정확히 6이라 통과하지만 여유가 0이므로 `>= 5`로 낮추는 것을 권고. `:112` 주석 정리 |
| `web/lib/live-feature-types.test.ts` | `:10-62` 축소, 두 번째 it 삭제 |
| `web/lib/live-feature-onboarding.test.ts` | 파일 삭제 |
| `web/lib/bff-input.test.ts` | `ROUTES`(`:59-64`)와 '넷 다' 문구 |
| `web/lib/e2e-mock.test.mjs` | `:150-171` 시험 삭제(`readers.length >= 8`은 17로 통과) |
| `web/lib/manager-catchall-routes.test.ts` | W2에서 처리 |
| `test/harness/test_inventory_write_callers.py` | `_ALREADY_CALLED`(`:46`)와 `routes`(`:101`) |
| `test/harness/test_bff_state_filters_match_the_backend.py` | `_INCIDENT_TYPES`, `_PAIRS` 마지막 튜플, docstring |
| `test/harness/test_e2e_kit_liveness_guard.py` | 필수 spec 집합(결정 필요 3) |
| `test/unit/test_monthly_budget_accounting.py` | `test_the_number_reaches_a_screen`(결정 필요 1) |
| `test/harness/test_deep_screens_are_reachable.py` | 수정 없음. 정적 재현(`deep_sim.py`)에서 고아 0건 |
| `test/unit/test_qa_screen_manifest.py` | 수정 없음(`/[surface]` 페이지 유지) |

### 4.6 롤백 표 D-31 수정 필요 여부

- `docs/plans/PLAN_60_production_transition.md:2002`(`| P6 | 내비 등록 제거 - [surface] 경로는 그대로 살아 있다 |`): 수정은 필수가 아닙니다. P6이 승격한 화면은 `labor`, `monitoring`, `forecast`, `franchise`, `social`, `location` 여섯이고 GS 뒤에도 `[surface]`에 남으므로 롤백 절차(내비 등록 제거)는 그대로 성립합니다. 다만 같은 문서의 `:1469-1475`('P6.2: `[surface]` 22장을 제품 셸로 옮겼다')와 `:1591`('P6.5: `readable-surfaces` 목록에 22장 전부')는 GS 뒤에 사실과 달라지므로 각주 한 줄('16개 키는 PLAN_70 Phase 2에서 삭제')을 권고합니다.
- `docs/plans/PLAN_49_mypaiso_frontend.md:1180`: 과거 결함 서술이며 인용한 '§0.6'에는 현재 그 문구가 없습니다(§0.6은 시크릿·GCP 전제, `:150`). 수정은 필수가 아닙니다. 정리 완료를 알리려면 섀도잉 결함 서술(`:1170-1192`) 끝에 한 줄 덧붙입니다.
- 함께 고칠 문서: `AGENTS.md:98`('`/agent-ops`·`/store-onboarding` 으로 옮겼다')은 두 키가 삭제되면 낡으므로 한 문장 갱신합니다. 라우터 파일이라 PLAN_70 소유자 승인 후 수정합니다. `docs/specs/TECH_SPEC.md:348-350`의 컴포넌트 목록(`IncidentOwnerSurface`, `SurfaceClient`, `AppNav`), `docs/operations/REMAINING_WORK_20260906.md:567-568`('`navigation` 소비 0', 24키), `docs/agents/e2e-control.md:111`('표면 20장'), `e2e/SSOT.md`.

### 4.7 GS 뒤에 새로 호출처가 없어지는 핸들러 (이 명세에서는 지우지 않음)

GS-3에서 `LiveFeatureSurface`의 6개 키가 빠지면 다음 BFF 핸들러가 마지막 호출처를 잃습니다. 파일 안에 다른 핸들러나 하위 경로가 남아 있어 파일 삭제 대상은 아니므로, 후속 점검 항목으로만 적습니다.

| 핸들러 | 마지막 호출처 | 남는 것 |
|---|---|---|
| `GET /api/customer-cases` (`web/app/api/customer-cases/route.ts`) | `LiveFeatureSurface.tsx:45`(`reviews` 키) | 같은 파일의 `POST`(`CustomerCaseIntake.tsx:76`)와 `[caseId]/` 하위 경로. `customerCaseQuery`(`manager-bff.ts`)의 다른 소비자 확인 필요 |
| `GET /api/schedules` 목록 (`web/app/api/schedules/[[...operation]]/route.ts`가 처리) | `LiveFeatureSurface.tsx:39`(`schedule` 키) | 같은 catch-all의 다른 작업(`cycles`, `drafts`, `confirmations/me` 등)은 계속 호출됨 |

## 5. 센서와 문서 수정 목록 (묶음별)

### 5.1 센서와 시험

| 묶음 | 파일 | 고칠 곳 | 비고 |
|---|---|---|---|
| W1 | (없음) | 고칠 센서가 없습니다 | `navigation` 배열을 읽는 시험이 없고(`surfaces.test.ts`는 `surfaces` 객체만 읽음), `OPS_SCREEN_HREF_FOR_TEST`는 `test_case_exit_paths.py`가 읽지 않습니다 |
| W2 | `test/harness/test_bff_backend_path_parity.py` | `assert len(_allowlist_paths()) >= 9`를 `>= 7`로, 메시지 수치도 7로 | 정적 재현 값은 현재 9, 삭제 뒤 7. 이 줄을 안 고치면 W2 커밋이 빨개집니다 |
| W2 | `web/lib/manager-catchall-routes.test.ts` | `describe('캠페인(campaign) 경로')` 삭제, `:169-170` 두 줄과 `toHaveLength(9)` -> `7`, `OTHER` 상수(`:32`)와 import 2줄 정리 | A9 행 참고 |
| W2 | `web/lib/feature-server.test.ts` | 단언 1개 추가(A8의 `route.test.ts`가 지키던 'storeId를 상류에 싣는다'의 SSR 대응) | 삭제 전에 먼저 추가하는 편이 안전합니다 |
| W3 | (없음) | 고칠 센서가 없습니다 | `test_user_scope_call_sites.py`는 `src/`만 읽고, `proxy.test.ts`는 이 경로를 목록에 두지 않습니다 |
| W4 | `web/lib/consent-terms.test.ts` | `missingRequiredConsents`(it 6개)와 `consentSubmission`(it 4개) 블록, `granted` 헬퍼, import | C1 행 참고 |
| W5 | `availability-draft.test.ts`, `notification-inbox.test.ts`, `schedule-matrix.test.ts`, `settings-nav.test.ts`, `staff-nav.test.ts`, `store-history.test.ts`, `display-date.test.ts`, `error-surface.test.ts` | 항목 B2~B9의 '함께 지울 것' 열 | 줄 번호는 3.2절 표와 같습니다 |
| W5 | `test/harness/test_business_date_single_source.py:164` | 주석 문구만(`chartTick` 삭제로 사실과 달라짐) | 합성 소스를 쓰는 음성 대조라 동작은 그대로입니다 |
| W6 | `web/lib/notification-inbox.test.ts` | `hasNoDuplicates`를 지역 함수로 두고 `:7` import 삭제 | D3 행 참고 |
| W6 | `pnpm run api:check` | 실행만(수정 없음) | `contracts.ts` 별칭 삭제가 `generated.ts` 재생성 결과와 어긋나지 않는지 확인 |
| GS | `web/lib/surfaces.test.ts` | 섀도잉 센서 본체(`:67-84`)는 유지. `STATIC_ONLY`(`:25-57`) 삭제, `:72`와 `:150`의 `length > 10` 두 곳을 `> 5`로, `LEGACY_ONLY`와 양성 대조의 `SurfaceClient.tsx`·`/approvals` 참조 교체 | 정리 뒤에도 `[surface]` 동적 라우트가 남으므로 섀도잉 규칙 자체는 계속 필요합니다 |
| GS | `web/lib/surface-hub.test.ts`, `deep-surfaces.test.ts`, `live-feature-types.test.ts`, `bff-input.test.ts`, `e2e-mock.test.mjs` | 4.5절 표 | `e2e-mock.test.mjs`는 `node --test`로 실행 |
| GS | `test/harness/test_inventory_write_callers.py` | `_ALREADY_CALLED`(`:46`)와 `routes`(`:101`) | 키를 지우면 양성 대조가 빈 목록을 보고 실패합니다 |
| GS | `test/harness/test_bff_state_filters_match_the_backend.py` | `_INCIDENT_TYPES`(`:39`), `_PAIRS`의 세 번째 튜플(`:47-48`), docstring(`:21-22`) | |
| GS | `test/harness/test_e2e_kit_liveness_guard.py` | 필수 spec 집합 4개(`:13-20`)를 새 집합으로 | 권고 집합은 4.0절 결정 필요 3 |
| GS | `test/unit/test_monthly_budget_accounting.py` | `test_the_number_reaches_a_screen`(`:210-238`) | 4.0절 결정 필요 1. 정리 전에 결정해야 합니다 |

### 5.2 문서와 주석

| 묶음 | 파일 | 고칠 곳 |
|---|---|---|
| W1 | `web/lib/use-unsaved-guard.ts:11` | 'useDraft로 보관한다' 문장 |
| W1, GS | `docs/operations/REMAINING_WORK_20260906.md:567-568, 668-669, 927` | `navigation` 소비 0, 24키 서술 |
| W2 | `web/lib/manager-catchall-routes.ts` | 머리 주석의 '이 4종', import의 `grantOpportunityId` |
| W2 | `web/lib/grant-opportunity.ts:6-7`, `web/app/store/grants/[opportunityId]/page.tsx:10` | 삭제된 BFF를 가리키는 과거형 주석(선택) |
| W3 | `docs/audits/production_readiness_20260903/security.md:176` | 해소 사실 한 줄(선택) |
| W4 | `web/lib/consent-terms.ts:8-11` | `CONSENT_VERSION` 주석의 `isDraftTerms` 언급 |
| W5 | `web/lib/error-surface.ts:38` | `traceLabel` 언급 문장 |
| W6 | `scripts/seed/seed_franchise_demo.py:912`, `docs/plans/PLAN_49_mypaiso_frontend.md:1065` | 삭제한 BFF 경로와 `hasNoDuplicates` 표기 |
| GS | `AGENTS.md:98` | '`/agent-ops`·`/store-onboarding` 으로 옮겼다' 문장. 라우터 파일이므로 PLAN_70 소유자 승인 후 수정 |
| GS | `docs/specs/TECH_SPEC.md:348-350` | 컴포넌트 목록에서 `IncidentOwnerSurface`, `SurfaceClient` 제거 |
| GS | `docs/agents/e2e-control.md:111` | `readable-surfaces` '표면 20장' 수치(정리 뒤 8장 안팎) |
| GS | `e2e/SSOT.md:20-36`, `e2e/specs/{mon-02-margin,mon-03-grant-hunter,peo-01-scheduler,owner-briefing}.md` | 4.4절 표 |
| GS | `docs/plans/PLAN_60_production_transition.md:1469-1475, 1591`, `:2002`, `docs/plans/PLAN_49_mypaiso_frontend.md:1180` | 4.6절의 D-31 판단. `:2002`와 `:1180`은 수정이 필수가 아니고 각주 한 줄을 권고 |

### 5.3 수정이 필요 없음을 확인한 것

- `test/unit/test_qa_screen_manifest.py`: `/[surface]` 예외가 있어 키가 줄어도 영향이 없습니다.
- `test/harness/test_deep_screens_are_reachable.py`: 정적 재현에서 SurfaceClient, IncidentOwnerSurface, incident-types, use-draft를 뺀 가정으로도 고아 0건입니다.
- `TESTING.md:859`: `readable-surfaces.spec.ts`를 파일 이름으로만 언급하며 장 수가 없습니다.
- `web/lib/staff-nav.test.ts`(GS): 키 집합이 줄어도 `:76`의 단언은 그대로 통과합니다.
- `archive/mobile/`: web 모듈 import 0건이라 동결된 61개 시험은 영향이 없습니다(0절).
- `web/lib/style-classes.test.ts`: JSX -> CSS 단방향 검사라 고아 CSS가 남아도 깨지지 않습니다(C5 행).

## 6. 확신이 낮은 항목과 열린 질문

확신이 낮은 항목은 이유와 소유자가 정해야 할 것을 함께 적었습니다. 모든 판단은 정적 검색 결과이며, 런타임 조립 경로와 e2e 실행 여부(skip, CI 편입)는 확인하지 못했습니다(dc-c 6절 10번과 같은 한계).

| 항목 | 확신 | 이유 | 소유자가 정할 것 |
|---|---|---|---|
| B9 `traceLabel` | 낮음 | 호출은 0건이지만 주석(`error-surface.ts:183-193`)이 '`/support` 문의에 오류 참조 한 줄을 넣을 때 쓴다'는 설계 의도를 적었습니다 | `/support`에 오류 참조 줄을 넣을 계획이 살아 있는지. 살아 있으면 보존 |
| B10 `blocked` 변형 | 낮음 | 항목 9개가 모두 `ready`라 실행되지 않는 분기이지만, '잠긴 기능을 사유와 해제 조건과 함께 보인다'는 PLAN_49 M3 규칙의 틀입니다 | 이 규칙을 `/store` 게이트 허브만 지킬지. 기본 묶음에서 제외(W7) |
| B1 `EntitlementState` | 중간 | `generated.ts:405`가 같은 4값 유니온을 제공해 대체 가능하지만, 도메인 용어 문서 역할을 한다는 해석도 가능합니다 | 없음(기본 삭제) |
| A8 `grants/opportunities/[opportunityId]` 시험 | 중간 | 이 `route.test.ts`가 지키던 '상세가 storeId를 싣는다'는 불변식의 SSR 대응에는 시험이 없습니다 | `feature-server.test.ts`에 단언을 먼저 이관할지(권고: 이관) |
| A9 및 캠페인 계열 BFF | 중간 | web, e2e, scripts에서 호출 0건은 확실하지만 백엔드 엔드포인트가 살아 있어 UI를 붙일 계획이 있을 수 있습니다(dc-c 6절 7번) | A9, A10, A7의 사용 계획 여부 |
| D4 `finance/margin-trend`, `finance/margins` | 중간 | `PLAN_68B_agent_manager_experience.md:212`가 U09(마진 조사)의 기존 자산으로 열거합니다 | U09를 BFF 재사용으로 구현할지 서버 직접 호출로 구현할지 |
| D1 `tax`, `reports` | 중간 | 사용자가 등급 3 제거를 승인했지만 제품 로드맵(세무, 파일럿 리포트)의 자리 표시일 수 있습니다 | 로드맵에서 이 두 화면을 다시 만들 때 구 정적 정의를 쓰지 않는다는 확인 |
| C1 `isDraftTerms` 주석 | 낮음 | 함수는 제품 호출 0건이나 `consent-terms.ts:9, 58`의 주석이 '화면이 미확정 배지를 띄운다'고 적습니다. `git grep -n -e 미확정 -e isDraftTerms -- web e2e`에서 이 배지를 그리는 제품 코드는 없었습니다. 미확정 상태 표시는 새 계약 쪽(`e2e/tests/consent-terms.spec.ts:65`의 '승인 문안이 없으면 동의를 받지 않고 미확정 상태를 밝힌다')이 따로 지킵니다 | 없음(주석 두 곳만 고침) |
| GS 차단 1 | 높음(차단) | 모델 비용 칸이 `SurfaceClient.tsx`에만 있고 센서가 그 파일을 읽습니다 | 모델 비용을 보여 줄 화면 또는 센서 하향 |
| GS 차단 2 | 높음(차단) | `ApprovalQueue.surfaceTitle`이 `surfaces` 제목에 의존하고, 이 퇴행을 잡는 시험이 없습니다 | 라벨 표를 `ApprovalQueue.tsx`로 옮기는 선행 커밋 |
| GS 차단 3 | 높음 | `test_e2e_kit_liveness_guard.py`의 필수 spec 4개 중 3개가 지워지거나 축소됩니다 | 새 필수 집합 |
| GS 차단 4 | 중간 | `/settings/consents` e2e `goto` 0건, 재고 경계 문구의 새 위치 | 새 셸에 같은 보증 시험을 먼저 둘지 |
| GS CSS와 토큰 센서 | 낮음 | `.inspector-*` 등 고아 CSS를 지울 때 `design-tokens.test.ts`, `brand-tokens.test.ts`가 '쓰이지 않는 토큰'을 검사하는지 정적으로 확인하지 못했습니다 | CSS 정리를 별도 후속 커밋으로 분리 |

열린 질문은 다음 네 가지입니다.

1. 구 `[surface]` 정리(GS)를 이번 Phase 2에서 할지, 매니저 재설계(Phase 8) 뒤로 미룰지. 목록은 '정리 시점은 소유자 결정'으로 두었습니다.
2. `policies` 키를 지우면 `DelegationPolicySurface`는 `/settings/policy` 한 곳만 쓰게 됩니다. 이 컴포넌트는 등급 5(REDESIGN)이므로 이 명세는 컴포넌트를 건드리지 않고 `[surface]/page.tsx`의 분기와 import만 제거합니다.
3. `exportBody`(D-28)는 규칙 7에 따라 보류했습니다. 지우는 쪽이 아니라 `OrderProposalActions.tsx:114-122`가 이 함수를 쓰도록 연결하는 쪽이 D-28의 권고입니다.
4. 등급 5로 분류된 BFF 7개(`manager/action-receipts/[receiptId]`, `briefing`, `cases`, `cases/[caseId]`, `cases/[caseId]/events`, `connections`, `policies/[featureId]/versions`)는 호출처가 없지만 규칙 7에 따라 이 명세에서 제외했습니다.
