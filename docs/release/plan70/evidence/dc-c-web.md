# 웹 앱(`web/`) 쓸모없는 코드 검증 보고서

기준일 2026-10-07, 브랜치 `codex/plan68-u05`. 레포 파일은 수정하지 않았고, 다른 세션의 미커밋 변경도 건드리지 않았다.
참조 근거는 모두 `파일:줄` 이다. 분류 코드는 지시문의 정의를 따르며, 아래 두 가지를 보강한다.

- `KEEP-T`: 시험이 불변식 센서로 쓰는 export 또는 모듈이다. 시험이 살아 있는 한 유지하며, 삭제하면 센서가 함께 사라진다. 지시문의 DEL-T(시험까지 지워도 잃는 것이 없는 경우)와 구분하려고 추가했다.
- `DEL-S(조건부)`: 구 `[surface]` 표면을 정리할 때 함께 지울 수 있는 것이다. 지금 단독으로 지우면 e2e 가 깨진다.

## 1. 요약

### 1.1 방법

`git ls-files -z` 로 추적 파일만 읽었다. TS·JS 838개 파일(web 715, e2e·playwright 설정 121 등)로 import 그래프(정적·동적·`vi.mock`, `@/` 별칭 해석)를 만들고, `web/app` 의 Next.js 규약 파일(page·layout·route·error 등)과 `proxy.ts` 를 시작점으로 도달성을 계산했다. 후보 목록(c.tsv)은 식별자 토큰 수 기반이라 이름이 흔한 심볼을 놓친다(예: `navigation` 은 `next/navigation` 과 이름이 같아 누락). 그래서 문자열·주석을 제거한 뒤 모듈 단위로 export 1,320개를 다시 훑었다. BFF route 는 `/api/...` 문자열(템플릿은 `${}` 를 `*` 로 치환)을 route 패턴과 대조하고, 상수 접두사·URL 조립 함수로 만든 경로는 손으로 확인했다. 페이지는 경로 리터럴·탐색 정의(`nav.ts`·`ops-areas.ts`·`settings-nav.ts`·`staff-nav.ts`·`feature-screens.ts`·`deep-surfaces.ts`)·redirect 를 대조했다. 계획서·감사 문서와 e2e 도 함께 확인했다.

### 1.2 분류별 건수

| 분류 | export·모듈 | BFF route | 페이지·표면 | 컴포넌트 |
|---|---|---|---|---|
| DEL-0 | 7 | 6 | 0 | 0 |
| DEL-S | 7 | 6 (조건부) | 13개 키 (조건부) | 2 (조건부) |
| DEL-T | 9 | 0 | 0 | 0 |
| DEL-W | 1 | 0 | 3개 키 | 0 |
| KEEP-F | 69 | 4 | 해당 없음(페이지 62개 전부 프레임워크 호출) | 해당 없음 |
| KEEP-D | 0 | 2 | 2 | 0 |
| KEEP-P | 9 + 모듈 1 | 2 | 0 | 0 |
| KEEP-T | 18 + 모듈 5 | 0 | 0 | 4 (export 만) |
| REDESIGN | 8 | 16 | 4 페이지 + 2개 키 | 5 |

- export·모듈 열은 후보 106건, 미사용 모듈 12건, 후보 밖에서 추가로 찾은 15건을 합한 것이다. c.tsv 106건은 KEEP-F 64, DEL-0 4, DEL-S 2, DEL-T 7, KEEP-P 4, KEEP-T 16, REDESIGN 8, 그리고 `exportBody` 1건(DEL-S)으로 모두 분류했다.
- 페이지 62개 중 UI 링크도 e2e 도 없어서 완전히 도달 불가인 페이지는 0건이다. 다만 `[surface]` 24개 키 중 18개는 UI 링크가 없고 e2e 로만 열린다(4.2).
- 컴포넌트 파일 109개 중 import 가 없거나 시험만 import 하는 파일은 0건이다.

### 1.3 예상 삭제 줄 수

| 구분 | 코드 | 시험 | 비고 |
|---|---|---|---|
| DEL-0 심볼·모듈 | 85 | 0 | `use-draft.ts` 59, `navigation` 14, 나머지 12 |
| DEL-0 BFF route 6개 | 186 | 115 | 시험은 `grants/opportunities/[opportunityId]/route.test.ts` |
| 위 route 의 동반 코드 | 19 | 16 | `manager-catchall-routes.ts` 의 캠페인 허용 목록 함수와 시험 |
| DEL-S (consent 레거시·`exportBody`) | 67 | 약 75 | consent-terms 시험 약 65, bff-seam 약 10 |
| DEL-T 9건 | 69 | 약 60 | 시험은 참조 블록 단위 어림값 |
| 합계 | 약 426 | 약 266 | 시험 수치는 추정 |
| 조건부(구 `[surface]` 정리) | 약 225 이상 | e2e 6개 spec 수정 | `IncidentOwnerSurface` 138, `incident-types.ts` 59, 시험 28 등. `SurfaceClient`(656줄)·`LiveFeatureSurface` 일부·`surfaces.ts` 정의는 별도 |

### 1.4 핵심 결론

1. 확실한 죽은 코드는 작다. 심볼 단위 DEL-0 은 `useDraft`(모듈 전체)·`navigation`·`isResolutionCode`·`SUMMARY_MAX`·`ChannelKey`·`EntitlementState`·`OPS_SCREEN_HREF_FOR_TEST` 이다.
2. 가장 큰 덩어리는 호출처가 없는 BFF route 6개이다. 서버 페이지가 상류를 직접 부르도록 바뀐 뒤에도 GET 상세 route 가 남았다. `onboarding/workspaces/provisional` 은 검증 없이 토큰을 중계한다는 보안 감사 지적(`docs/audits/production_readiness_20260903/security.md:176`)까지 있다.
3. 두 번째로 큰 덩어리는 구 `[surface]` 표면 18개 키와 그 전용 컴포넌트이다. UI 링크가 없다. 그 키들 중 16개를 링크로 정의한 곳이 `surfaces.ts:194` 의 `navigation` 배열인데 아무도 쓰지 않는다. e2e 만 연다. 신 셸에 대응 화면이 있어서 대체된 중복이지만, e2e 가 묶여 있어 한 번에 지울 수 없다.
4. `consent-terms.ts` 의 레거시 도우미 6개는 파일 머리 주석(`consent-terms.ts:4-5`)이 스스로 "승인 문안의 공급원이 아니다" 라고 적는다. 제품은 `consent-contract.ts` 를 쓰므로 대체된 중복이다.
5. `exportBody` 는 삭제보다 배선 점검이 필요하다. 시험(`bff-seam.test.ts:344,538`)은 `exportBody` 로 만든 본문을 BFF 이음매에 먹이지만, 제품(`OrderProposalActions.tsx:114-122`)은 같은 본문을 인라인으로 만든다. 시험이 검증하는 코드와 제품이 실행하는 코드가 다르다.
6. 시험 접점(`*_FOR_TEST`·`css-tokens.ts`·`contrast.ts` 등)은 삭제 대상이 아니다. 이전 감사(`docs/audits/diagnosis_20260827_원본/07_dead_code.md:452-463`)도 같은 결론이다.

## 2. export·모듈 표

### 2.1 후보 106건 중 `web/app` 의 64건: KEEP-F (확실)

`page.tsx` 의 default export 56건과 시험이 import 하는 page 8건, `generateMetadata`(`[surface]/page.tsx:47`), `RootLayout`(`layout.tsx:104`), `GlobalRouteError`(`error.tsx:21`), `GlobalError`(`global-error.tsx:19`)이다. Next.js 가 파일 규약으로 호출한다. 이 64건 중 호출처가 없는 페이지도 없다(4.1). 목록은 다음과 같다.

`[surface]/page.tsx:47,52`, `cases/[caseId]/page.tsx:33`, `error.tsx:21`, `global-error.tsx:19`, `invite/[token]/page.tsx:30`, `layout.tsx:104`, `manager/context/page.tsx:21`, `manager/page.tsx:22`, `manager/work/page.tsx:22`, `notifications/approvals/page.tsx:25`, `notifications/page.tsx:32`, `onboarding/dday/page.tsx:21`, `onboarding/intro/page.tsx:30`, `onboarding/page.tsx:23`, `onboarding/stores/[storeId]/page.tsx:27`, `ops/attendance/page.tsx:28`, `ops/checklist-status/page.tsx:35`, `ops/page.tsx:39`, `ops/schedule/page.tsx:23`, `ops/standards/page.tsx:15`, `ops/standards/rechecks/page.tsx:12`, `ops/tasks/page.tsx:22`, `promotions/page.tsx:27`, `settings/account/page.tsx:30`, `settings/billing/page.tsx:23`, `settings/billing/toss-return/page.tsx:20`, `settings/consents/page.tsx:21`, `settings/data-return/page.tsx:13`, `settings/members/page.tsx:41`, `settings/notifications/page.tsx:30`, `settings/page.tsx:29`, `settings/policy/page.tsx:20`, `settings/stores/page.tsx:26`, `standards/page.tsx:29`, `store/campaigns/page.tsx:21`, `store/grants/[opportunityId]/page.tsx:23`, `store/grants/dossiers/[caseId]/page.tsx:22`, `store/grants/page.tsx:15`, `store/incidents/[incidentId]/page.tsx:20`, `store/incidents/page.tsx:17`, `store/inquiries/[caseId]/page.tsx:18`, `store/inquiries/page.tsx:17`, `store/inventory/page.tsx:18`, `store/margin/page.tsx:25`, `store/orders/[proposalId]/page.tsx:17`, `store/page.tsx:30`, `support/page.tsx:35`, `today/page.tsx:28`, `work/account/page.tsx:18`, `work/attendance/page.tsx:20`, `work/incident/page.tsx:24`, `work/inspections/[sessionId]/page.tsx:14`, `work/more/page.tsx:20`, `work/schedule/page.tsx:24`, `work/support/page.tsx:26`, `login/page.tsx:10`, `notifications/standards/page.tsx:14`, `ops/distributions/page.tsx:14`, `ops/schedule/vacancies/[vacancyId]/page.tsx:18`, `ops/sessions/[sessionId]/page.tsx:35`, `work/page.tsx:23`, `work/standards/page.tsx:12`, `work/vacancies/[vacancyId]/page.tsx:13` (모두 `web/app/` 아래).

### 2.2 후보 중 `web/lib` 42건과 후보 밖에서 추가로 찾은 항목

비고 열의 줄 수는 선언과 앞의 주석 블록을 합한 값이다. 시험 줄 수는 참조 블록 단위의 어림값이다.

| 파일:줄 | 심볼 | 분류 | 확신 | 근거 | 함께 지울 시험 | 비고 |
|---|---|---|---|---|---|---|
| `web/lib/feature-screens.ts:136-137` | `OPS_SCREEN_HREF_FOR_TEST` | DEL-0 | 확실 | web·e2e·docs 어디에도 참조 0건. 시험도 import 하지 않는다 | 없음 | 2줄. 원본 `OPS_SCREEN_HREF` 는 사용 중 |
| `web/lib/incident-closure.ts:79-81` | `isResolutionCode` | DEL-0 | 확실 | 참조 0건. 같은 파일 `RESOLUTION_CODES` 는 사용 중이나 판별 함수는 호출되지 않는다 | 없음 | 3줄 |
| `web/lib/incident-intake.ts:39` | `SUMMARY_MAX` | DEL-0 | 확실 | 참조 0건. 같은 값의 `SUMMARY_MAX_BYTES`(`:41`)가 사용 중 | 없음 | 1줄 |
| `web/lib/notification-preferences.ts:52` | `ChannelKey` | DEL-0 | 확실 | 참조 0건 | 없음 | 1줄 |
| `web/lib/surfaces.ts:194-207` | `navigation` | DEL-0 | 확실 | `surfaces.ts` 에서 import 하는 이름은 `surfaces`·`SurfaceDefinition`·`SurfaceKey` 뿐이다(`app/[surface]/page.tsx:16`, `components/ApprovalQueue.tsx:21` 등). 후보 목록에서 빠진 이유는 `next/navigation` 과 이름이 같기 때문이다 | 없음 | 14줄. 후보 밖 추가 발견. UI 링크가 없는 `[surface]` 키 18개 중 16개를 링크로 정의한 배열이었다 |
| `web/lib/use-draft.ts` (모듈 전체) | `useDraft` | DEL-0 | 확실 | 모듈을 import 하는 파일 0개. 시험도 없다. 언급은 `lib/use-unsaved-guard.ts:11` 의 주석 한 줄뿐이다 | 없음 | 59줄. 삭제할 때 `use-unsaved-guard.ts:11` 의 주석을 함께 고쳐야 한다. 후보 밖 추가 발견(미사용 모듈 목록에 포함) |
| `web/lib/entitlements.ts:14-18` | `EntitlementState` | DEL-0 | 추정 | 참조 0건. 같은 파일 `unlockHint(state: string)` 이 문자열을 받는다. 백엔드 enum 의 거울 타입일 수 있어 확신을 낮췄다(`docs/plans/PLAN_47_app_delivery.md:373` 이 도메인 enum 으로 언급) | 없음 | 5줄. 파일 머리 주석(`:6`)이 이름을 언급하므로 함께 정리해야 한다. 후보 밖 추가 발견 |
| `web/lib/consent-terms.ts:90-95` | `consentSatisfied` | DEL-S | 확실 | 제품은 `ConsentTermsForm.tsx:64-67` 에서 `consent-contract.ts` 의 `termCommand` 로 제출한다. 파일 머리 주석(`consent-terms.ts:4-5`)이 "legacy version helpers 는 승인 문안의 공급원이 아니다" 라고 적는다 | `consent-terms.test.ts:56-87,101-127` | 6줄 |
| `web/lib/consent-terms.ts:109-130` | `consentSubmission` | DEL-S | 확실 | 위와 같음. 제품 호출 0건 | `consent-terms.test.ts:101-127` | 22줄 |
| `web/lib/consent-terms.ts:58-61, 69-88, 14-15, 102-107` | `isDraftTerms`, `missingRequiredConsents`, `CONSENT_CHANNEL`, `ConsentSubmissionItem` | DEL-S | 확실 | 시험 또는 위 두 함수만 참조한다. `CONSENT_VERSION`·`CONSENT_TERMS`·`REQUIRED_PURPOSES`·`canSubmitConsent` 는 사용 중이므로 남긴다 | `consent-terms.test.ts:37-41` 외 | 합계 약 32줄. 후보 밖 추가 발견 |
| `web/lib/order-actions.ts:112-118` | `exportBody` | DEL-S | 추정 | 제품은 `OrderProposalActions.tsx:114-122` 에서 같은 본문(`proposalVersion`·`format`·`idempotencyKey`)을 인라인으로 만든다. 호출하는 곳은 `bff-seam.test.ts:344,538` 뿐이다 | `bff-seam.test.ts:80,344,538` | 7줄. 삭제보다 컴포넌트가 이 함수를 쓰도록 연결하는 편이 안전하다(6장 5번) |
| `web/lib/availability-draft.ts:89-91` | `emptyDraft` | DEL-T | 추정 | 제품 호출 0건. 같은 파일의 앞 함수(`:80-85`)가 서버 창이 없는 날을 `unset` 으로 채워 같은 결과를 만든다 | `availability-draft.test.ts:74,79,113,149` (헬퍼로 4곳 사용, 시험 수정 필요) | 3줄 |
| `web/lib/notification-inbox.ts:52-57` | `CATEGORY_ORDER` | DEL-T | 추정 | 시험이 값만 확인한다(`notification-inbox.test.ts:72`). 실제 순서는 `inboxSections` 가 따로 정한다 | `notification-inbox.test.ts:6,72` | 6줄 |
| `web/lib/schedule-matrix.ts:277-294` | `cellState` | DEL-T | 추정 | 시험만 호출한다 | `schedule-matrix.test.ts:13,267-268` | 18줄 |
| `web/lib/settings-nav.ts:172-174, 176-178` | `readyEntries`, `blockedEntries` | DEL-T | 추정 | 시험만 호출한다. 제품은 `groupedEntries` 를 쓴다. 이 둘이 거르는 `blocked` 항목은 하나도 없다(DEL-W 행) | `settings-nav.test.ts:10,12,37,81,133` (시험 3곳 수정) | 6줄 |
| `web/lib/staff-nav.ts:106-111` | `activeStaffTab` | DEL-T | 추정 | 시험만 호출한다. `StaffShell` 은 `active` 를 props 로 받는다 | `staff-nav.test.ts:6,106-110` | 6줄 |
| `web/lib/store-history.ts:97-105` | `lastStep` | DEL-T | 추정 | 시험만 호출한다 | `store-history.test.ts:8,104,106` | 9줄 |
| `web/lib/display-date.ts:156-166` | `chartTick` | DEL-T | 추정 | 제품 호출 0건. 주석은 "차트 축 전용" 이라고 적지만 `components/ui/charts.tsx` 는 쓰지 않는다. `PLAN_59_uiux_remediation.md:561` 은 개발 경위만 언급한다 | `display-date.test.ts:7,55,65` | 11줄. 후보 밖 추가 발견 |
| `web/lib/error-surface.ts:187-196` | `traceLabel` | DEL-T | 추정 | 제품 호출 0건. 주석이 "남는다" 고 적지만 화면이 호출하지 않는다 | `error-surface.test.ts:3,123-131` | 10줄. 후보 밖 추가 발견 |
| `web/lib/settings-nav.ts:21` 의 `blocked` 변형 | `SettingsEntryState` 의 `blocked` | DEL-W | 추정 | 변형(`settings-nav.ts:21`)과 표시 코드(`app/settings/page.tsx:59-63`)는 있으나 `SETTINGS_ENTRIES` 9개가 전부 `ready`(`settings-nav.ts:57-153`)이다 | `settings-nav.test.ts:72-90` 의 `assertBlockedShape` | 약 10줄. 설계 의도(앞으로 잠긴 항목을 둔다)가 있어 6장에도 적는다 |
| `web/lib/contrast.ts:48,51` | `AA_BODY`, `AA_LARGE` | KEEP-T | 확실 | `design-tokens.test.ts:6` 이 WCAG 대비 시험에 쓴다. 이전 감사가 "설계상 테스트 전용" 으로 기록(`07_dead_code.md:454-455`) | 해당 없음 | `e2e/fixtures/readable.ts:29` 가 같은 이름을 자체 정의한 복제본이다 |
| `web/lib/css-tokens.ts:39,55,64,91,107,125` | `pxTokenValue`, `isReferenced`, `rawPxValues`, `ruleBody`, `selectorsReferencing`, `resolveVars` | KEEP-T | 확실 | `design-tokens.test.ts`·`brand-shape.test.ts`·`tint-contrast.test.ts` 가 소비한다. `PLAN_55_uiux_redesign.md:1031` 이 `resolveVars` 의 존재 이유를 적는다 | 해당 없음 | 모듈 전체가 시험 지원 코드다 |
| `web/lib/deep-surfaces.ts:109` | `HUB_BY_API_NAMESPACE` | KEEP-T | 확실 | 배치 규칙의 코드 표현이며 `deep-surfaces.test.ts:5,67` 이 `LiveFeatureSurface` 의 endpoint 와 대조한다(주석 `:104-108`) | 해당 없음 | |
| `web/lib/feature-views.ts:1006`, `feature-vocab.ts:834`, `goal-labels.ts:47`, `ref-display.ts:96`, `schedule-linkage-reason.ts:84` | `LIST_STATE_FOR_TEST`, `VOCAB_FOR_TEST`, `GOAL_LABEL_FOR_TEST`, `REF_KIND_LABEL_FOR_TEST`, `LINKAGE_REASON_FOR_TEST` | KEEP-T | 확실 | 이름이 시험 접점임을 선언한다. 각 시험이 어휘 표의 전수성을 검사한다(`feature-views.test.ts:1033`, `feature-vocab.test.ts:56,83,196-208`, `goal-labels.test.ts:34`, `ref-display.test.ts:38`, `schedule-linkage-reason.test.ts:165-169`) | 해당 없음 | |
| `web/lib/nav.ts:51` | `NAV_ORDER` | KEEP-T | 확실 | `nav.test.ts:6,51` 이 `primaryNav` 와 대조하고 `deep-surfaces.test.ts:6`, `surface-hub.test.ts:4` 도 쓴다 | 해당 없음 | |
| `web/lib/surface-hub.ts:56` | `declaredSurfaceHubs` | KEEP-T | 확실 | 주석(`:55`)이 "센서 전용" 이라고 적는다. `surface-hub.test.ts:5,20,42` | 해당 없음 | |
| `web/lib/entitlements.ts:102` | `FEATURE_CODES` | KEEP-T | 확실 | 주석(`:101`)이 "테스트가 대조할 수 있게 내보낸다" 고 적는다. `entitlements.test.ts:4,111-120` | 해당 없음 | 후보 밖 추가 발견 |
| `web/lib/login-reason.ts:96` | `LOGIN_REASON_CODES` | KEEP-T | 확실 | 주석(`:95`)이 센서용이라고 적는다. `login-reason.test.ts:6` | 해당 없음 | 후보 밖 추가 발견 |
| `web/lib/api/contracts.ts:16,18,19` | `ManagerCaseDTO`, `ScheduleDTO`, `MarginDTO` | KEEP-P | 추정 | 참조 0건이다. 파일 머리 주석(`contracts.ts:1-2`)이 "Add aliases incrementally as BFF routes replace handwritten DTOs" 라고 적고, 이전 감사(`07_dead_code.md:458-460`)가 선제 스캐폴드로 기록했다 | 해당 없음 | 참조 0건이므로 소유자가 스캐폴드를 포기하면 DEL-0 이다 |
| `web/lib/api/contracts.ts:17,20,21,22,23` | `OperationSessionDTO`, `GrantDossierDTO`, `CustomerCaseDTO`, `IncidentDTO`, `CampaignOpportunityDTO` | KEEP-P | 추정 | 위와 같다. `CustomerCaseDTO`·`IncidentDTO` 는 문자열 속 같은 이름이 있어 토큰 수로는 사용 중처럼 보인다 | 해당 없음 | 후보 밖 추가 발견. `BriefingDTO`(`:15`)만 `contract-parity.test.ts:6` 이 쓴다 |
| `web/lib/notification-inbox.ts:92-102` | `hasNoDuplicates` | KEEP-P | 확실 | `docs/plans/PLAN_49_mypaiso_frontend.md:1065` 가 알림함의 중복 방지 센서로 명시한다. 호출은 `notification-inbox.test.ts:89,98,109,117,154` | 해당 없음 | |
| `web/lib/manager-conversation-contract.ts:24,51,60` | `ManagerIntentWorkWire`, `ManagerNextCheckWire`, `ManagerCompletionWire` | REDESIGN | 확실 | 참조 0건. 파일 머리 주석(`:1`)이 PLAN68 U01 의 "미래 투영" 계약이라고 적는다 | 해당 없음 | 표시만 한다 |
| `web/lib/manager-conversation-contract.ts:106,169,188` | `projectManagerMessageReceipt`, `projectManagerNextCheck`, `projectManagerCompletion` | REDESIGN | 확실 | 제품은 같은 파일의 `projectManagerIntentWork` 와 `MESSAGE_PROCESSING_LABELS` 만 쓴다(`manager-conversation-view.ts:7-11`). 나머지 셋은 `manager-conversation-contract.test.ts` 만 호출한다 | `manager-conversation-contract.test.ts:6,7,4` 외 | DEL-T 성격이나 PLAN68 재설계 영향권이라 표시만 한다 |
| `web/lib/manager-bff.ts:1083-1098` | `managerCaseMutation` | REDESIGN | 추정 | 제품 호출 0건. `manager-bff.test.ts:7,227,235` 만 호출 | 위 시험 | 16줄. DEL-T 성격 |
| `web/lib/delegation-policy-view.ts:92-98` | `policyRow` | REDESIGN | 추정 | 제품 호출 0건. 주석은 "상세 화면도 같은 줄을 쓴다" 고 적지만 상세 화면이 없다. 자동 처리 권한은 PLAN68 재설계 영향권이다 | `delegation-policy-view.test.ts:29,247-250` | 7줄. DEL-T 성격 |

### 2.3 미사용 모듈 12건

| 파일 | 분류 | 확신 | 근거 | 비고 |
|---|---|---|---|---|
| `web/app/global-error.tsx` | KEEP-F | 확실 | Next.js 가 파일명 규약으로 로드한다 | |
| `web/app/manifest.ts` | KEEP-F | 확실 | Next.js 메타데이터 라우트. 시험 3개가 import 한다 | |
| `web/lib/api/contracts.ts` | KEEP-P | 추정 | 제품 import 0, 시험 2개(`contracts.test.ts`, `contract-parity.test.ts:6`). 이전 감사 `07_dead_code.md:458-460` 이 선제 스캐폴드로 기록 | 2.2 의 별칭 8개와 한 묶음이다 |
| `web/lib/contract-coverage.ts` | KEEP-T | 확실 | 시험 1개(`contract-coverage.test.ts:6`). `PLAN_56_screen_depth.md:279-284`, 감사 `07_dead_code.md:461-462` 가 의도적 시험·CI 전용이라고 적는다 | 래칫 센서이다 |
| `web/lib/contrast.ts` | KEEP-T | 확실 | `design-tokens.test.ts:6` | 감사 `07_dead_code.md:454-455` |
| `web/lib/css-tokens.ts` | KEEP-T | 확실 | 시험 4개 | 감사 `07_dead_code.md:456-457` |
| `web/lib/operation-distributions.test-data.ts` | KEEP-T | 확실 | 시험 2개(`operation-distributions.test.ts:3`, `OperationDistributionInbox.test.tsx:4`)가 쓰는 픽스처 | |
| `web/lib/operation-scheduling.test-data.ts` | KEEP-T | 확실 | 시험 10개가 쓰는 픽스처 | |
| `web/lib/use-draft.ts` | DEL-0 | 확실 | 2.2 참조 | 59줄 |
| `web/next-env.d.ts` | KEEP-F | 확실 | Next.js 가 생성·로드하는 타입 선언 | |
| `web/proxy.ts` | KEEP-F | 확실 | Next.js 16 의 미들웨어 개명 규약(이전 감사 `07_dead_code.md:438-441`). 전체 앱 세션 인증을 맡는다 | |
| `web/vitest.config.ts` | KEEP-F | 확실 | 도구 설정. 시험 실행기가 파일명으로 로드한다 | |

### 2.4 `export` 키워드만 과한 항목은 삭제 대상이 아니다

문자열·주석을 제거한 재검사에서 다른 파일이 쓰지 않는 export 가 219건, 시험만 쓰는 export 가 127건 더 나왔다. 이 중 같은 파일 안에서 쓰이는 것(각각 197건, 83건)은 죽은 코드가 아니라 `export` 키워드가 불필요한 경우이다. 대부분 타입(172건)이다. 예를 들어 `BriefingRows`(`BriefingBoard.tsx:43`), `ConsentItem`(`ConsentSurface.tsx:30`), `ChartTone`(`ui/charts.tsx:30`), `PARETO_CUTOFF`(`ui/charts.tsx:327`)이다. 코드 줄은 줄지 않으므로 삭제 줄 수에 넣지 않았다. 컴포넌트 export 중 시험만 쓰는 것은 `AgentOwnerShellView`(`AgentOwnerShell.tsx:45`), `consentIdOf`·`caseIdOf`(`GrantDossierStart.tsx:161,168`), `leaveNotice`(`ManagerConversationSurface.tsx:125`)이며, 모두 같은 파일이 내부에서도 쓰므로 KEEP-T 이다.

## 3. BFF route 표

`web/app/api/**/route.ts` 102개와 `web/app/auth/*/route.ts` 3개, 합계 105개이다. 호출처는 web 코드의 `fetch`·전송 함수(`파일:줄`)이며, 일부 표 항목의 "시험 N, e2e M" 은 해당 route 로 보이는 문자열이 시험·e2e 에 있다는 뜻이다. 분류가 `-` 이면 제품 코드에 호출처가 있어 사용 중이다. 하위 작업을 나누는 catch-all route(`[...operation]`·`[action]`·`[command]`)는 route 단위로만 확인했고, 하위 작업별 호출 여부는 `data-return`·`billing`·`attendance/corrections` 에서 표본으로만 확인했다(6장 10번).

| 경로 | 파일 | 호출처 | 분류 |
|---|---|---|---|
| `/api/actions` | `web/app/api/actions/route.ts` | components/SurfaceClient.tsx:528 (시험 0, e2e 1) / 호출처는 구 `[surface]` 의 `SurfaceClient` 한 곳. 구 `[surface]` 정리 때 함께 지울 수 있다(조건부). 추정 | DEL-S |
| `/api/approvals` | `web/app/api/approvals/route.ts` | components/ApprovalQueue.tsx:160, components/ApprovalQueue.tsx:198 외 3곳 (시험 2, e2e 0) | - |
| `/api/assignable-members` | `web/app/api/assignable-members/route.ts` | components/LaborCorrectionSection.tsx:74, components/ScheduleAuthoring.tsx:89 외 2곳 (시험 4, e2e 2) | - |
| `/api/assistant/conversation` | `web/app/api/assistant/conversation/route.ts` | lib/assistant-transport.ts:146 | - |
| `/api/attendance/clock-in` | `web/app/api/attendance/clock-in/route.ts` | components/StaffToday.tsx:107 | - |
| `/api/attendance/clock-out` | `web/app/api/attendance/clock-out/route.ts` | components/StaffToday.tsx:107 | - |
| `/api/attendance/corrections/[[...operation]]` | `web/app/api/attendance/corrections/[[...operation]]/route.ts` | components/LaborCorrectionSection.tsx:125, components/LaborCorrectionSection.tsx:145 외 2곳 (시험 0, e2e 1) | - |
| `/api/attendance/exceptions` | `web/app/api/attendance/exceptions/route.ts` | components/LaborCorrectionSection.tsx:90 | - |
| `/api/attendance` | `web/app/api/attendance/route.ts` | components/StaffAttendance.tsx:78, components/StoreAttendanceLedger.tsx:84 (시험 1, e2e 0) | - |
| `/api/attendance/today` | `web/app/api/attendance/today/route.ts` | components/StaffToday.tsx:64 | - |
| `/api/billing/[[...operation]]` | `web/app/api/billing/[[...operation]]/route.ts` | components/BillingPanel.tsx:73, components/BillingPanel.tsx:108 외 3곳 (시험 0, e2e 1) | - |
| `/api/consents` | `web/app/api/consents/route.ts` | components/ConsentSurface.tsx:62, components/ConsentSurface.tsx:170 외 8곳 (시험 2, e2e 0) | - |
| `/api/customer-cases/[caseId]/[action]` | `web/app/api/customer-cases/[caseId]/[action]/route.ts` | components/CustomerFactCheck.tsx:116, components/CustomerFactCheck.tsx:143 외 3곳 (시험 2, e2e 0) | - |
| `/api/customer-cases/[caseId]` | `web/app/api/customer-cases/[caseId]/route.ts` | 없음 / GET 상세. 화면 `store/inquiries/[caseId]` 는 `CaseDetailShell` 이 상류를 직접 부른다(`components/CaseDetailShell.tsx:56`). 확실 | DEL-0 |
| `/api/customer-cases` | `web/app/api/customer-cases/route.ts` | components/CustomerCaseIntake.tsx:76 (POST), components/LiveFeatureSurface.tsx:45 (GET 목록, `reviews` 키) (시험 1) / GET 목록의 호출처는 `reviews` 키 한 곳이다 | - |
| `/api/dashboard` | `web/app/api/dashboard/route.ts` | components/SurfaceClient.tsx:319 / 호출처는 구 `[surface]` 의 `SurfaceClient`(owner·hq·agent-ops) 한 곳. 구 `[surface]` 정리 때 함께 지울 수 있다(조건부). 추정 | DEL-S |
| `/api/data-return/[...operation]` | `web/app/api/data-return/[...operation]/route.ts` | components/DataReturnWorkspace.tsx:10 (const API) | - |
| `/api/finance/margin-observations` | `web/app/api/finance/margin-observations/route.ts` | components/MarginObserveAction.tsx:48 (시험 1, e2e 0) | - |
| `/api/finance/margin-trend` | `web/app/api/finance/margin-trend/route.ts` | 없음 / `MarginTrendPanel` 은 `lib/feature-server.ts:129` 로 상류를 직접 부른다. 다만 `PLAN_68B_agent_manager_experience.md:212` 가 기존 자산으로 열거한다. 추정 | KEEP-P |
| `/api/finance/margins` | `web/app/api/finance/margins/route.ts` | components/LiveFeatureSurface.tsx:42 / 호출처는 `LiveFeatureSurface`(margin 키) 한 곳이다. `PLAN_68B_agent_manager_experience.md:212` 가 재사용 대상으로 열거. 추정 | KEEP-P |
| `/api/finance/menu-costs` | `web/app/api/finance/menu-costs/route.ts` | components/MarginEntryForm.tsx:117 (시험 1, e2e 1) | - |
| `/api/finance/menu-variable-costs` | `web/app/api/finance/menu-variable-costs/route.ts` | components/MarginEntryForm.tsx:142 | - |
| `/api/finance/sales-entries` | `web/app/api/finance/sales-entries/route.ts` | components/MarginEntryForm.tsx:126 (시험 1, e2e 1) | - |
| `/api/finance/store-fixed-costs` | `web/app/api/finance/store-fixed-costs/route.ts` | components/MarginEntryForm.tsx:336 | - |
| `/api/grants/[opportunityId]/dossiers` | `web/app/api/grants/[opportunityId]/dossiers/route.ts` | lib/dossier-actions.ts:143 | - |
| `/api/grants/dossiers/[...operation]` | `web/app/api/grants/dossiers/[...operation]/route.ts` | lib/dossier-actions.ts:181,205; components/LiveFeatureSurface.tsx:132 | - |
| `/api/grants/matches` | `web/app/api/grants/matches/route.ts` | components/LiveFeatureSurface.tsx:43 / 호출처는 `LiveFeatureSurface`(grants 키) 한 곳. 구 `[surface]` 정리 때 함께 지울 수 있다(조건부). 추정 | DEL-S |
| `/api/grants/opportunities/[opportunityId]` | `web/app/api/grants/opportunities/[opportunityId]/route.ts` | 없음 / `app/store/grants/[opportunityId]/page.tsx:3` 가 상류 직접 호출. 함께 지울 시험 `route.test.ts`(115줄). 확실 | DEL-0 |
| `/api/growth/campaign-opportunities/[opportunityId]/plans` | `web/app/api/growth/campaign-opportunities/[opportunityId]/plans/route.ts` | components/CampaignPlanForm.tsx:149 (시험 1, e2e 0) | - |
| `/api/growth/campaign-opportunities` | `web/app/api/growth/campaign-opportunities/route.ts` | components/LiveFeatureSurface.tsx:54 / 호출처는 `LiveFeatureSurface`(campaigns 키 폴백) 한 곳. `/store/campaigns` 는 상류를 직접 부른다. 구 `[surface]` 정리 때 함께 지울 수 있다(조건부). 추정 | DEL-S |
| `/api/growth/campaigns/[campaignId]/[action]` | `web/app/api/growth/campaigns/[campaignId]/[action]/route.ts` | 없음 / 허용 목록 함수 `lib/manager-catchall-routes.ts:144-162` 와 시험 `manager-catchall-routes.test.ts:143-158` 도 함께 사라진다. 확실 | DEL-0 |
| `/api/growth/campaigns/[campaignId]/dispatch-preview` | `web/app/api/growth/campaigns/[campaignId]/dispatch-preview/route.ts` | 없음 / 문서·시험·e2e 모두 참조 0건. 확실 | DEL-0 |
| `/api/growth/campaigns` | `web/app/api/growth/campaigns/route.ts` | components/CampaignPlanForm.tsx:124 (시험 1, e2e 0) | - |
| `/api/growth/customer-segments` | `web/app/api/growth/customer-segments/route.ts` | components/CampaignPlanForm.tsx:112 (시험 1, e2e 0) | - |
| `/api/growth/location-briefs` | `web/app/api/growth/location-briefs/route.ts` | components/LiveFeatureSurface.tsx:50 (시험 1, e2e 0) | - |
| `/api/growth/social-posts` | `web/app/api/growth/social-posts/route.ts` | components/LiveFeatureSurface.tsx:49 (시험 1, e2e 0) | - |
| `/api/incidents/[incidentId]/[...action]` | `web/app/api/incidents/[incidentId]/[...action]/route.ts` | components/IncidentCloseForm.tsx:115, components/IncidentCloseForm.tsx:135 외 1곳 (시험 1, e2e 0) | - |
| `/api/incidents/[incidentId]` | `web/app/api/incidents/[incidentId]/route.ts` | 없음 / GET 상세. `store/incidents/[incidentId]` 도 상류 직접 호출. 확실 | DEL-0 |
| `/api/incidents` | `web/app/api/incidents/route.ts` | components/IncidentOwnerSurface.tsx:34 (GET 목록), components/StaffIncidentIntake.tsx:105 (POST) / GET 목록의 호출처는 구 `[surface]` 의 `incidents` 키 한 곳이다 | - |
| `/api/inquiries/[caseId]/[action]` | `web/app/api/inquiries/[caseId]/[action]/route.ts` | components/SupportInquiry.tsx:229 | - |
| `/api/inquiries/[caseId]` | `web/app/api/inquiries/[caseId]/route.ts` | components/SupportInquiry.tsx:200 | - |
| `/api/inquiries` | `web/app/api/inquiries/route.ts` | components/SupportInquiry.tsx:253, components/SupportInquiry.tsx:308 외 2곳 (시험 0, e2e 1) | - |
| `/api/inventory/policies/[sku]` | `web/app/api/inventory/policies/[sku]/route.ts` | lib/inventory-entry.ts:210 (InventoryEntryForm.tsx:267) | - |
| `/api/inventory/snapshots` | `web/app/api/inventory/snapshots/route.ts` | components/InventoryEntryForm.tsx:94 (시험 1, e2e 0) | - |
| `/api/inventory/status` | `web/app/api/inventory/status/route.ts` | components/LiveFeatureSurface.tsx:44 (시험 1, e2e 0) / 호출처는 `LiveFeatureSurface`(orders 키) 한 곳. 구 `[surface]` 정리 때 함께 지울 수 있다(조건부). 추정 | DEL-S |
| `/api/invitations/[id]/revoke` | `web/app/api/invitations/[id]/revoke/route.ts` | components/MemberInvites.tsx:141 | - |
| `/api/invitations/accept` | `web/app/api/invitations/accept/route.ts` | components/InviteAccept.tsx:57 (시험 1, e2e 0) | - |
| `/api/invitations` | `web/app/api/invitations/route.ts` | components/MemberInvites.tsx:94, components/MemberInvites.tsx:115 (시험 1, e2e 0) | - |
| `/api/invitations/start` | `web/app/api/invitations/start/route.ts` | app/invite/[token]/page.tsx:102, lib/supabase/proxy.ts:32 (시험 1, e2e 0) / HTML form `action` 으로 호출(`app/invite/[token]/page.tsx:102`) | KEEP-F |
| `/api/labor/close` | `web/app/api/labor/close/route.ts` | components/LiveFeatureSurface.tsx:41 | - |
| `/api/manager/action-receipts/[receiptId]` | `web/app/api/manager/action-receipts/[receiptId]/route.ts` | 없음 / 호출처 없음. 서버 페이지는 `lib/manager-server.ts` 로 상류를 직접 부른다. 삭제 판단은 하지 않는다 | REDESIGN |
| `/api/manager/briefing` | `web/app/api/manager/briefing/route.ts` | 시험만: `app/api/manager/briefing/route.test.ts`, `test-support/manager-briefing.pg.integration.test.ts:5`, `manager-degraded.pg.integration.test.ts:5` / 호출처 없음, PLAN_68B:249 가 기존 자산으로 열거 | REDESIGN |
| `/api/manager/cases/[caseId]/[command]` | `web/app/api/manager/cases/[caseId]/[command]/route.ts` | components/ManagerCaseDetailSurface.tsx:362; e2e `e2e/manager/tests/agent-work-controls.spec.ts:36,53` | REDESIGN |
| `/api/manager/cases/[caseId]/events` | `web/app/api/manager/cases/[caseId]/events/route.ts` | 없음 / 호출처 없음(`ManagerCaseDetailSurface.tsx:362` 의 `${selectedCommand}` 는 `events` 를 고르지 않는다). PLAN_68B:167 열거 | REDESIGN |
| `/api/manager/cases/[caseId]` | `web/app/api/manager/cases/[caseId]/route.ts` | 없음 / 호출처 없음. `PLAN_68B_agent_manager_experience.md:167` 이 `/api/manager/cases` 계열을 기존 자산으로 열거 | REDESIGN |
| `/api/manager/cases` | `web/app/api/manager/cases/route.ts` | 없음 / 호출처 없음. `PLAN_68B_agent_manager_experience.md:167` 이 `/api/manager/cases` 계열을 기존 자산으로 열거 | REDESIGN |
| `/api/manager/connections` | `web/app/api/manager/connections/route.ts` | 없음 / 호출처 없음. `PLAN_68B_agent_manager_experience.md:68` 이 재사용 대상으로 열거 | REDESIGN |
| `/api/manager/conversations/[conversationId]/messages` | `web/app/api/manager/conversations/[conversationId]/messages/route.ts` | components/ManagerConversationSurface.tsx:86, components/ManagerConversationSurface.tsx:103 외 1곳 | REDESIGN |
| `/api/manager/conversations/[conversationId]` | `web/app/api/manager/conversations/[conversationId]/route.ts` | components/ManagerConversationSurface.tsx:103 | REDESIGN |
| `/api/manager/conversations` | `web/app/api/manager/conversations/route.ts` | components/ManagerConversationSurface.tsx:215 | REDESIGN |
| `/api/manager/intents/confirm` | `web/app/api/manager/intents/confirm/route.ts` | components/ManagerConversationSurface.tsx:340 (시험 1, e2e 0) | REDESIGN |
| `/api/manager/intents/dismiss` | `web/app/api/manager/intents/dismiss/route.ts` | components/ManagerConversationSurface.tsx:383 (시험 1, e2e 0) | REDESIGN |
| `/api/manager/intents` | `web/app/api/manager/intents/route.ts` | components/ManagerConversationSurface.tsx:321 (시험 5, e2e 0) | REDESIGN |
| `/api/manager/policies/[featureId]/activate` | `web/app/api/manager/policies/[featureId]/activate/route.ts` | components/DelegationPolicySurface.tsx:210 | REDESIGN |
| `/api/manager/policies/[featureId]/versions` | `web/app/api/manager/policies/[featureId]/versions/route.ts` | 없음 / 호출처 없음. `DelegationPolicySurface.tsx:129` 주석이 과거 호출을 제거했다고 적는다 | REDESIGN |
| `/api/manager/policies` | `web/app/api/manager/policies/route.ts` | components/DelegationPolicySurface.tsx:135, components/DelegationPolicySurface.tsx:173 | REDESIGN |
| `/api/manual-checks/[checkId]/judge` | `web/app/api/manual-checks/[checkId]/judge/route.ts` | components/ManualCheckJudge.tsx:55 (시험 2, e2e 0) | - |
| `/api/manual-checks` | `web/app/api/manual-checks/route.ts` | components/ManualCheckSubmit.tsx:51 (시험 1, e2e 0) | - |
| `/api/members/[membershipId]/end` | `web/app/api/members/[membershipId]/end/route.ts` | components/MemberRoster.tsx:140 (시험 1, e2e 1) | - |
| `/api/members/[membershipId]/role` | `web/app/api/members/[membershipId]/role/route.ts` | components/MemberRoster.tsx:177 (시험 1, e2e 0) | - |
| `/api/members` | `web/app/api/members/route.ts` | components/MemberRoster.tsx:82, components/MemberRoster.tsx:88 (시험 1, e2e 2) | - |
| `/api/memberships` | `web/app/api/memberships/route.ts` | components/StaffAccount.tsx:75 (시험 0, e2e 2) | - |
| `/api/notification-preferences` | `web/app/api/notification-preferences/route.ts` | components/NotificationPreferences.tsx:49, components/NotificationPreferences.tsx:66 | - |
| `/api/onboarding` | `web/app/api/onboarding/route.ts` | components/SurfaceClient.tsx:381 / 호출처는 구 `[surface]` 의 `SurfaceClient`(store-onboarding) 한 곳. `settings-nav.ts:67` 는 문자열 메타데이터일 뿐 호출이 아니다. 구 `[surface]` 정리 때 함께 지울 수 있다(조건부). 추정 | DEL-S |
| `/api/onboarding/stores/[[...operation]]` | `web/app/api/onboarding/stores/[[...operation]]/route.ts` | components/StoreDetailPanel.tsx:45, components/StoreRegistrationBoard.tsx:92 외 1곳 (시험 0, e2e 2) | - |
| `/api/onboarding/workspaces/provisional` | `web/app/api/onboarding/workspaces/provisional/route.ts` | 없음 / 상류 호출은 `app/auth/callback/route.ts:76` 이 직접 수행한다. 검증 없는 토큰 중계라서 보안 감사가 지적했다(`docs/audits/production_readiness_20260903/security.md:176`). 확실 | DEL-0 |
| `/api/operation-distributions/[[...operation]]` | `web/app/api/operation-distributions/[[...operation]]/route.ts` | lib/operation-distributions.ts:211 | - |
| `/api/operation-standards/[[...operation]]` | `web/app/api/operation-standards/[[...operation]]/route.ts` | components/DocumentRevisionWorkspace.tsx:46, components/DocumentRevisionWorkspace.tsx:48 외 3곳 (시험 2, e2e 2) | - |
| `/api/operations/[...operation]` | `web/app/api/operations/[...operation]/route.ts` | components/InspectionSession.tsx:125, components/InspectionSession.tsx:156 외 8곳 (시험 4, e2e 4) | - |
| `/api/operations/daily-status` | `web/app/api/operations/daily-status/route.ts` | components/StaffToday.tsx:87, components/SurfaceClient.tsx:360 (시험 1, e2e 0) | - |
| `/api/ops/demand-forecasts` | `web/app/api/ops/demand-forecasts/route.ts` | components/LiveFeatureSurface.tsx:47 (시험 1, e2e 0) | - |
| `/api/ops/franchise-roadmaps` | `web/app/api/ops/franchise-roadmaps/route.ts` | components/LiveFeatureSurface.tsx:48 (시험 1, e2e 0) | - |
| `/api/ops/monitor` | `web/app/api/ops/monitor/route.ts` | components/LiveFeatureSurface.tsx:46 (시험 1, e2e 0) | - |
| `/api/order-proposals/[...operation]` | `web/app/api/order-proposals/[...operation]/route.ts` | components/OrderProposalActions.tsx:114, components/OrderProposalActions.tsx:226 외 2곳 (시험 1, e2e 0) | - |
| `/api/orders` | `web/app/api/orders/route.ts` | components/OrderProposalStart.tsx:67 | - |
| `/api/promotions/[proposalId]/decision` | `web/app/api/promotions/[proposalId]/decision/route.ts` | components/PromotionReview.tsx:81 | - |
| `/api/promotions` | `web/app/api/promotions/route.ts` | components/PromotionReview.tsx:58 | - |
| `/api/redacted-summaries/[summaryId]` | `web/app/api/redacted-summaries/[summaryId]/route.ts` | components/RedactedSummaryPanel.tsx:31 | - |
| `/api/redacted-summaries` | `web/app/api/redacted-summaries/route.ts` | components/CustomerCaseIntake.tsx:45, components/CustomerFactCheck.tsx:36 외 3곳 (시험 4, e2e 0) | - |
| `/api/schedules/[[...operation]]` | `web/app/api/schedules/[[...operation]]/route.ts` | components/AvailabilityForm.tsx:87, components/LiveFeatureSurface.tsx:39 외 7곳 (시험 4, e2e 0) | - |
| `/api/schedules/me` | `web/app/api/schedules/me/route.ts` | components/StaffSchedule.tsx:42 | - |
| `/api/staff-tasks/[taskId]` | `web/app/api/staff-tasks/[taskId]/route.ts` | components/StaffTaskBoard.tsx:324 (시험 1) | - |
| `/api/staff-tasks/auto-assign` | `web/app/api/staff-tasks/auto-assign/route.ts` | components/StaffTaskBoard.tsx:114 (시험 1) | - |
| `/api/staff-tasks` | `web/app/api/staff-tasks/route.ts` | components/StaffTaskBoard.tsx:90, components/StaffTaskBoard.tsx:288 (시험 1, e2e 0) | - |
| `/api/standard-revisions/[...operation]` | `web/app/api/standard-revisions/[...operation]/route.ts` | components/DocumentRevisionWorkspace.tsx:12 (const API) | - |
| `/api/standards/[decision]` | `web/app/api/standards/[decision]/route.ts` | components/StandardConfirmation.tsx:102 | - |
| `/api/standards` | `web/app/api/standards/route.ts` | components/StandardConfirmation.tsx:67 (시험 0, e2e 1) | - |
| `/api/stores` | `web/app/api/stores/route.ts` | components/IncidentOwnerSurface.tsx:52, components/LiveFeatureSurface.tsx:98 외 9곳 (시험 6, e2e 1) | - |
| `/api/stores/select` | `web/app/api/stores/select/route.ts` | components/ManagerCaseDetailSurface.tsx:290, components/OperationSessionScopeGate.tsx:17 외 2곳 (시험 2, e2e 11) | - |
| `/api/test/seed` | `web/app/api/test/seed/route.ts` | e2e: `e2e/**` 1곳 / 시험 전용 endpoint. 운영에서 비활성이어야 한다(`AGENTS.md` 작업 원칙) | KEEP-D |
| `/api/test/session` | `web/app/api/test/session/route.ts` | e2e: `e2e/**` 14곳 이상, 시험 `route.test.ts` / 시험 전용 endpoint | KEEP-D |
| `/api/vacancies/[[...operation]]` | `web/app/api/vacancies/[[...operation]]/route.ts` | components/StaffAvailabilityReply.tsx:25, components/StaffAvailabilityReply.tsx:70 외 3곳 (시험 4, e2e 1) | - |
| `/auth/callback` | `web/app/auth/callback/route.ts` | components/OAuthButtons.tsx:50 (OAuth redirectTo) | KEEP-F |
| `/auth/confirm` | `web/app/auth/confirm/route.ts` | components/LoginForm.tsx:39 (emailRedirectTo) | KEEP-F |
| `/auth/signout` | `web/app/auth/signout/route.ts` | form action: app/settings/account/page.tsx:51, app/work/account/page.tsx:27, components/ConsentTermsForm.tsx:162 | KEEP-F |

## 4. 페이지 표

### 4.1 `page.tsx` 62개

도달 불가 페이지는 0건이다. 진입 경로가 한 곳뿐이거나 예외가 있는 것을 굵게 표시했다.

| 경로 | 파일 | 진입 경로 | 분류 |
|---|---|---|---|
| `/` | `web/app/page.tsx` | 도메인 루트이다. 역할별 분기는 `lib/entry-routing.ts` | - |
| `/[surface]` | `web/app/[surface]/page.tsx` | 4.2 참조 | 혼합 |
| `/cases/[caseId]` | `web/app/cases/[caseId]/page.tsx` | `components/BriefingBoard.tsx`, `DecisionReviewCard.tsx`, `InboxItemCard.tsx`, `app/ops/page.tsx` 등 10곳 | REDESIGN |
| `/consent-terms` | `web/app/consent-terms/page.tsx` | `app/page.tsx:32` 의 redirect | - |
| `/invite/[token]` | `web/app/invite/[token]/page.tsx` | `lib/invite-flow.ts:41`. 초대 메일 링크가 진입한다 | KEEP-D |
| `/login` | `web/app/login/page.tsx` | `entryDestination` 의 redirect, 인증 route 들(40곳) | - |
| `/manager` | `web/app/manager/page.tsx` | `app/today/page.tsx:51`, `components/AgentOwnerShell.tsx:67`, `lib/agent-entry-routing.ts:91` | REDESIGN |
| `/manager/context` | `web/app/manager/context/page.tsx` | `lib/agent-entry-routing.ts:93` | REDESIGN |
| `/manager/work` | `web/app/manager/work/page.tsx` | `lib/agent-entry-routing.ts:92`, `app/cases/[caseId]/page.tsx:62` | REDESIGN |
| `/notifications` | `web/app/notifications/page.tsx` | `lib/nav.ts:43` (좌측 레일) | - |
| `/notifications/approvals` | `web/app/notifications/approvals/page.tsx` | `app/notifications/page.tsx`, `components/BriefingBoard.tsx` 등 5곳 | - |
| `/notifications/standards` | `web/app/notifications/standards/page.tsx` | `app/notifications/page.tsx:62`, `app/ops/distributions/page.tsx:22` | - |
| `/onboarding` | `web/app/onboarding/page.tsx` | `lib/nav.ts:46` | - |
| `/onboarding/dday` | `web/app/onboarding/dday/page.tsx` | `lib/entry-routing.ts:49` (결제 필요 상태의 redirect) | - |
| `/onboarding/intro` | `web/app/onboarding/intro/page.tsx` | `lib/entry-routing.ts:52`, `lib/onboarding-bootstrap.ts:30` | - |
| `/onboarding/stores/[storeId]` | `web/app/onboarding/stores/[storeId]/page.tsx` | `app/settings/stores/page.tsx:83`, `components/StoreRegistrationBoard.tsx:288` | - |
| `/ops` | `web/app/ops/page.tsx` | `lib/nav.ts:44` | - |
| `/ops/attendance` | `web/app/ops/attendance/page.tsx` | `lib/ops-areas.ts:85`, `lib/feature-screens.ts:129` | - |
| `/ops/checklist-status` | `web/app/ops/checklist-status/page.tsx` | `lib/ops-areas.ts:52`, `lib/feature-screens.ts:127` | - |
| `/ops/distributions` | `web/app/ops/distributions/page.tsx` | `app/notifications/page.tsx:65`, `components/OperationStandardsAuthor.tsx:351` | - |
| `/ops/schedule` | `web/app/ops/schedule/page.tsx` | `lib/ops-areas.ts:76`, `lib/feature-screens.ts:128` | - |
| `/ops/schedule/vacancies/[vacancyId]` | `web/app/ops/schedule/vacancies/[vacancyId]/page.tsx` | `lib/vacancy-review.ts:17` | - |
| `/ops/sessions/[sessionId]` | `web/app/ops/sessions/[sessionId]/page.tsx` | `components/InspectionSessionCreate.tsx:130`, `OperationStandardsAuthor.tsx:346-347`, `OperationStandardsImpact.tsx:49` | - |
| `/ops/standards` | `web/app/ops/standards/page.tsx` | `app/ops/page.tsx` 외 7곳 | - |
| `/ops/standards/rechecks` | `web/app/ops/standards/rechecks/page.tsx` | `app/ops/standards/page.tsx:23` (owner·hq_admin 에게만 링크) | - |
| `/ops/tasks` | `web/app/ops/tasks/page.tsx` | **`lib/ops-areas.ts:55` 한 곳**(허브 카드 "업무 지시하기") | - |
| `/promotions` | `web/app/promotions/page.tsx` | **`lib/ops-areas.ts:69` 한 곳**(허브 카드 "에이전트에게 맡기기") | - |
| `/settings` | `web/app/settings/page.tsx` | `lib/nav.ts:47` | - |
| `/settings/account` | `web/app/settings/account/page.tsx` | `lib/settings-nav.ts:158` (설정 허브 카드, `app/settings/page.tsx:52` 가 링크 렌더) | - |
| `/settings/billing` | `web/app/settings/billing/page.tsx` | `lib/settings-nav.ts:118`, `components/GraceBanner.tsx:37` | - |
| `/settings/billing/toss-return` | `web/app/settings/billing/toss-return/page.tsx` | `lib/toss-billing.ts:25` (결제사가 되돌려 보내는 URL) | KEEP-D |
| `/settings/consents` | `web/app/settings/consents/page.tsx` | `lib/settings-nav.ts:91` | - |
| `/settings/data-return` | `web/app/settings/data-return/page.tsx` | `lib/settings-nav.ts:55` | - |
| `/settings/members` | `web/app/settings/members/page.tsx` | `lib/settings-nav.ts:73`, `components/ScheduleAuthoring.tsx:232`, `StaffTaskBoard.tsx:214` | - |
| `/settings/notifications` | `web/app/settings/notifications/page.tsx` | `lib/settings-nav.ts:134` | - |
| `/settings/policy` | `web/app/settings/policy/page.tsx` | `lib/settings-nav.ts:105`, `app/today/page.tsx:72`, `app/manager/context/page.tsx:47` | - (`DelegationPolicySurface` 는 REDESIGN 인접) |
| `/settings/stores` | `web/app/settings/stores/page.tsx` | `lib/settings-nav.ts:62` | - |
| `/standards` | `web/app/standards/page.tsx` | **`lib/ops-areas.ts:62` 한 곳**(허브 카드 "기준 확인하기") | - |
| `/store` | `web/app/store/page.tsx` | `lib/nav.ts:45` | - |
| `/store/campaigns` | `web/app/store/campaigns/page.tsx` | `lib/feature-screens.ts:87` | - |
| `/store/grants` | `web/app/store/grants/page.tsx` | `lib/feature-screens.ts:48` | - |
| `/store/grants/[opportunityId]` | `web/app/store/grants/[opportunityId]/page.tsx` | 목록의 `detailPath`(`app/store/grants/page.tsx:23`)가 `lib/feature-views.ts:673` 에서 행 링크를 만든다 | - |
| `/store/grants/dossiers/[caseId]` | `web/app/store/grants/dossiers/[caseId]/page.tsx` | `components/GrantDossierStart.tsx:102` (`router.push`) | - |
| `/store/incidents` | `web/app/store/incidents/page.tsx` | `lib/feature-screens.ts:78` | - |
| `/store/incidents/[incidentId]` | `web/app/store/incidents/[incidentId]/page.tsx` | `app/store/incidents/page.tsx:27` 의 `detailPath` → `feature-views.ts:1085` | - |
| `/store/inquiries` | `web/app/store/inquiries/page.tsx` | `lib/feature-screens.ts:66` | - |
| `/store/inquiries/[caseId]` | `web/app/store/inquiries/[caseId]/page.tsx` | `app/store/inquiries/page.tsx:24` 의 `detailPath` → `feature-views.ts:1085` | - |
| `/store/inventory` | `web/app/store/inventory/page.tsx` | `lib/feature-screens.ts:57` | - |
| `/store/margin` | `web/app/store/margin/page.tsx` | `lib/feature-screens.ts:39` | - |
| `/store/orders/[proposalId]` | `web/app/store/orders/[proposalId]/page.tsx` | `lib/order-proposal.ts:121` (`OrderProposalSection` 이 사용) | - |
| `/support` | `web/app/support/page.tsx` | `lib/settings-nav.ts:145`, `lib/error-surface.ts:124`, `components/OperationStandardsAuthor.tsx:264` | - |
| `/today` | `web/app/today/page.tsx` | `lib/nav.ts:42`, `entryDestination` | - |
| `/work` | `web/app/work/page.tsx` | `entryDestination`(staff 역할), `lib/staff-nav.ts` | - |
| `/work/account` | `web/app/work/account/page.tsx` | `lib/staff-nav.ts:51` | - |
| `/work/attendance` | `web/app/work/attendance/page.tsx` | `lib/staff-nav.ts:25` | - |
| `/work/incident` | `web/app/work/incident/page.tsx` | `lib/staff-nav.ts:65` | - |
| `/work/inspections/[sessionId]` | `web/app/work/inspections/[sessionId]/page.tsx` | `components/InspectionSessionList.tsx:89`, `OperationSessionTransitions.tsx:20`, `StaffInspections.tsx:139` | - |
| `/work/more` | `web/app/work/more/page.tsx` | `lib/staff-nav.ts:26`, `app/work/standards/page.tsx:17` | - |
| `/work/schedule` | `web/app/work/schedule/page.tsx` | `lib/staff-nav.ts:71` | - |
| `/work/standards` | `web/app/work/standards/page.tsx` | `lib/staff-nav.ts:45`, `app/notifications/page.tsx:62` | - |
| `/work/support` | `web/app/work/support/page.tsx` | `lib/staff-nav.ts:57` | - |
| `/work/vacancies/[vacancyId]` | `web/app/work/vacancies/[vacancyId]/page.tsx` | `components/StaffSchedule.tsx:113` | - |

섀도잉 센서(`web/lib/surfaces.test.ts:67-84`)는 `[surface]` 키와 같은 이름의 정적 라우트가 없는지 확인한다. 현재 정적 라우트 중 `[surface]` 키와 이름이 겹치는 것은 없다(`ops`·`onboarding` 은 2026-08-16 에 키를 `agent-ops`·`store-onboarding` 으로 옮겼다).

### 4.2 `[surface]` 24개 키

`[surface]/page.tsx` 하나가 24개 URL 을 렌더한다. UI 에서 링크가 걸리는 것은 `DeepSurfaceLinks.tsx:36` 의 6개(`app/ops/page.tsx`, `app/store/page.tsx` 에 배치)뿐이다. 나머지 18개는 링크가 없고 e2e 로만 열린다. `lib/surfaces.ts:194-207` 의 `navigation` 배열이 18개 중 대부분을 링크 형태로 정의했으나 아무도 import 하지 않는다(2.2). `readable-surfaces.spec.ts:56-61` 의 주석과 `PLAN_60_production_transition.md:1591` 이 `policies`·`incidents`·`reviews`·`campaigns`·`tax`·`reports` 를 e2e 대상으로 등재했다고 적는다.

| 키 | 렌더 컴포넌트 | 진입 경로 | e2e | 신 셸 대응 | 분류 |
|---|---|---|---|---|---|
| `labor`, `monitoring`, `forecast`, `franchise`, `social`, `location` | `LiveFeatureSurface` | `DeepSurfaceLinks.tsx:36` | `e2e/tests/deep-surfaces.spec.ts:21-31` | 없음(이 6개가 정본 위치다) | - |
| `owner`, `hq` | `ManagerBriefingSurface` | UI 링크 없음 | `owner-briefing.spec.ts:17,158`, `owner-approval.spec.ts:8` | `/today`, `/manager` | REDESIGN |
| `consent` | `SurfaceClient` | UI 링크 없음 | `phase2-surfaces.spec.ts:36`, `staff-flow.spec.ts:5` | `/consent-terms` | DEL-S (조건부, 추정) |
| `staff` | `SurfaceClient` | UI 링크 없음 | `staff-flow.spec.ts:12,35` | `/work` | DEL-S (조건부, 추정) |
| `approvals` | `SurfaceClient` | UI 링크 없음 | `owner-approval.spec.ts:15,29,38` | `/notifications/approvals` | DEL-S (조건부, 추정) |
| `store-onboarding` | `SurfaceClient` | UI 링크 없음 | `owner-approval.spec.ts:21,46` | `/onboarding` | DEL-S (조건부, 추정) |
| `inquiries` | `SurfaceClient` | UI 링크 없음 | `phase2-surfaces.spec.ts:26` | `/support`, `/store/inquiries` | DEL-S (조건부, 추정) |
| `schedule` | `LiveFeatureSurface` | UI 링크 없음 | `capability-flows.spec.ts:10` | `/ops/schedule` | DEL-S (조건부, 추정) |
| `margin` | `LiveFeatureSurface` | UI 링크 없음 | `capability-flows.spec.ts:16` | `/store/margin` | DEL-S (조건부, 추정) |
| `grants` | `LiveFeatureSurface` | UI 링크 없음 | `capability-flows.spec.ts:21` | `/store/grants` | DEL-S (조건부, 추정) |
| `orders` | `LiveFeatureSurface` | UI 링크 없음 | `phase2-surfaces.spec.ts:18` | `/store/inventory` | DEL-S (조건부, 추정) |
| `policies` | `DelegationPolicySurface` | UI 링크 없음 | `readable-surfaces.spec.ts:61` 만 | `/settings/policy` | DEL-S (조건부, 추정) |
| `incidents` | `IncidentOwnerSurface` | UI 링크 없음 | `readable-surfaces.spec.ts:61` 만 | `/store/incidents` | DEL-S (조건부, 추정) |
| `reviews` | `LiveFeatureSurface` | UI 링크 없음 | `readable-surfaces.spec.ts:61` 만 | `/store/inquiries` | DEL-S (조건부, 추정) |
| `campaigns` | `LiveFeatureSurface` | UI 링크 없음 | `readable-surfaces.spec.ts:61` 만 | `/store/campaigns` | DEL-S (조건부, 추정) |
| `tax`, `reports` | `SurfaceClient`(정적 정의) | UI 링크 없음. `deep-surfaces.ts` 가 "openapi 경로가 0건인 정적 껍데기" 라서 링크하지 않는다고 적는다(`deep-surfaces.ts:56-57`) | `readable-surfaces.spec.ts:61` 만 | 없음 | DEL-W (추정) |
| `agent-ops` | `SurfaceClient`(정적 정의) | UI 링크 없음 | `phase2-surfaces.spec.ts:53` | 없음 | DEL-W (추정) |

## 5. 컴포넌트 표

`web/components` 의 prod 파일 109개를 모두 확인했다. import 가 없는 파일은 0건이고, 시험만 import 하는 파일도 0건이다. 이전 감사(`07_dead_code.md:463-465`)도 컴포넌트 0건이라고 결론 냈으며 그 뒤 늘어난 파일에서도 같은 결과이다. 아래는 도달 조건이 붙거나 재설계 영향권인 것들이다.

| 컴포넌트 | prod importer | 도달 조건 | 분류 | 비고 |
|---|---|---|---|---|
| `components/IncidentOwnerSurface.tsx` (138줄) | `app/[surface]/page.tsx:6` 한 곳 | `incidents` 키 한정(UI 링크 없음, e2e 는 `readable-surfaces` 만) | DEL-S (조건부, 추정) | 함께 지울 파일: `lib/incident-types.ts`(59줄, 이 컴포넌트만 import), `incident-types.test.ts`(28줄). 이 컴포넌트가 부르는 `GET /api/incidents` 도 호출처가 사라진다(POST 는 `StaffIncidentIntake.tsx:105` 가 사용) |
| `components/SurfaceClient.tsx` (656줄) | `app/[surface]/page.tsx:9` 한 곳 | `consent`·`staff`·`approvals`·`store-onboarding`·`inquiries`·`tax`·`reports`·`agent-ops` 8개 키 | DEL-S (조건부, 추정) | 호출 BFF `/api/actions`·`/api/dashboard`·`/api/onboarding` 은 이 컴포넌트 전용이다(3장) |
| `components/LiveFeatureSurface.tsx` | `app/[surface]/page.tsx:7` 한 곳 | 12개 키 중 6개는 `DeepSurfaceLinks` 로 도달, 6개(`schedule`·`margin`·`grants`·`orders`·`reviews`·`campaigns`)는 e2e 만 | 사용 중 | 유지 |
| `components/ManagerBriefingSurface.tsx` | `app/[surface]/page.tsx:8` | `owner`·`hq` 키 | REDESIGN | |
| `components/ManagerConversationSurface.tsx` | `app/manager/page.tsx` | `/manager` | REDESIGN | |
| `components/ManagerCaseDetailSurface.tsx` | `app/cases/[caseId]/page.tsx` | `/cases/[caseId]` | REDESIGN | `RedactedSummaryPanel.tsx` 는 이 컴포넌트 전용이다 |
| `components/AgentOwnerShell.tsx` | `app/manager/**` | `/manager` 계열 | REDESIGN | |
| `components/DelegationPolicySurface.tsx` | `app/settings/policy/page.tsx:4`, `app/[surface]/page.tsx:5` | `/settings/policy` | REDESIGN | `policies` 키가 정리되면 importer 가 하나 줄어든다 |
| `AgentOwnerShellView`, `consentIdOf`, `caseIdOf`, `leaveNotice` (export) | 같은 파일 내부 사용 | 시험도 import | KEEP-T | 컴포넌트 파일 안의 시험 접점이다 |

## 6. 판단이 애매한 항목과 이유

1. 구 `[surface]` 18개 키와 전용 컴포넌트(4.2, 5). 신 셸에 대응 화면이 있어 대체된 중복이 맞지만 e2e 6개 spec(`capability-flows`, `owner-approval`, `owner-briefing`, `phase2-surfaces`, `staff-flow`, `readable-surfaces`)과 `e2e/fixtures/surfaces.ts` 가 직접 열고 있다. `docs/plans/PLAN_49_mypaiso_frontend.md:1180` 은 "구 표면은 M3 정리 때까지 살려 둔다" 고 적었고 `PLAN_60_production_transition.md:2002` 의 롤백 표도 `[surface]` 경로가 살아 있다는 전제로 쓰였다. 정리 시점은 소유자 결정이다. `owner`·`hq` 는 REDESIGN, `tax`·`reports`·`agent-ops` 는 제품 로드맵(세무·파일럿 리포트·운영 제어면)에서 앞으로 채울 자리일 수 있어 DEL-W 확신을 낮췄다.
2. `lib/api/contracts.ts` 별칭 8개(KEEP-P). 참조는 0건이지만 선제 스캐폴드라는 설계 의도가 코드 주석과 감사 문서에 있다. 소유자가 포기하면 DEL-0 이다.
3. 시험 접점 18건과 시험 지원 모듈 5개(KEEP-T). 삭제 대상이 아니다. 다만 `web/lib` 안에 시험 지원 코드가 있으면 export 검사에서 계속 후보로 걸리므로, 장기적으로는 `web/test/` 로 옮기는 편이 검사 잡음을 줄인다. 옮길지는 선택이다.
4. REDESIGN 표시 항목(export 8, BFF 16, 페이지 4, 키 2, 컴포넌트 5). 삭제 판단은 하지 않았다. 다만 BFF 중 호출처가 없는 7개(`manager/action-receipts/[receiptId]`, `briefing`, `cases`, `cases/[caseId]`, `cases/[caseId]/events`, `connections`, `policies/[featureId]/versions`)는 서버 페이지가 `lib/manager-server.ts` 로 상류를 직접 부르므로 현재 호출되지 않는다. `PLAN_68B_agent_manager_experience.md:68,167,249` 가 `connections`·`cases`·`events`·`briefing` 을 재사용 대상 기존 자산으로 열거한다.
5. `exportBody` 의 DEL-S 와 배선 문제(2.2). 제품이 같은 본문을 인라인으로 만든다는 근거는 확실하다. 그러나 지울지 연결할지는 정책 판단이다. 연결하면 `bff-seam.test.ts` 가 실제 제품 코드를 검증하게 된다.
6. `finance/margin-trend`·`finance/margins` BFF(3장). 호출처가 없거나 한 곳뿐이지만 `PLAN_68B_agent_manager_experience.md:212` 가 U09(마진 조사)의 기존 자산으로 열거해서 KEEP-P 로 두었다. U09 구현 방식이 서버 직접 호출로 정해지면 DEL-0 이다.
7. DEL-0 BFF route 6개의 확신. 호출처가 없다는 것은 web·e2e·scripts 전수 검색으로 확실하다. 그러나 대응 백엔드 엔드포인트(`/v1/growth/campaigns/{id}/...` 등)가 살아 있어 앞으로 UI 를 붙일 계획이 있을 수 있다. 계획서(`docs/plans`, PLAN68 문서)에서 `dispatch-preview`·`manual-result-attestations`·`customer-cases/{id}` BFF 를 쓰겠다는 언급은 찾지 못했다. 찾지 못한 것과 없는 것은 다르므로 소유자 확인을 권한다.
8. `onboarding/workspaces/provisional` BFF. `PLAN_49_mypaiso_frontend.md:333` 의 I-3("user-scope resolver 를 쓰는 라우트는 이것 하나") 센서가 이 파일을 열거했을 수 있다. 저장소에서 그 센서를 코드로 찾지는 못했지만, 삭제 전에 `test/` 의 AST 센서가 이 경로를 기대하는지 확인해야 한다.
9. `settings-nav` 의 `blocked` 변형(DEL-W). 설계상 잠긴 항목을 표시하려는 틀이다(`settings-nav.ts:1-8` 주석). 항목이 하나도 없어서 지금은 실행되지 않는 분기이다.
10. 검증의 한계. (가) 정적 분석이다. 템플릿 URL 은 손으로 만든 상수 접두사까지 확인했지만, 런타임에 조립되는 경로는 놓칠 수 있다. (나) catch-all route 의 하위 작업별 호출 여부는 일부만 확인했다. (다) e2e 가 현재 실행되는지(skip 여부)와 CI 에 들어가는지는 확인하지 않았다. `[surface]` 18개 키가 "e2e 로만 열린다" 는 말은 spec 이 존재한다는 뜻이다. (라) `archive/mobile`(동결)은 BFF 를 호출하지 않는다는 것을 확인했다(`/api/` 리터럴 0건).
11. 작업 중 만든 임시 파일. 분석용 스크립트와 중간 결과를 이 보고서와 같은 scratchpad 폴더(`dcgraph.py`, `dcexports.py`, `*.json`)에 두었다. 레포 안에는 쓰지 않았다(잘못 한 번 레포 루트에 만든 `routehits.json` 은 즉시 scratchpad 로 옮겼고 `git status` 로 확인했다).
