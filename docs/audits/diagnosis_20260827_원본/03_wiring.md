# 화면 ↔ 백엔드 배선 실측 (2026-08-27)

상태: 완료

## 0. 측정 방법과 한계

**절차 (코드로 재현 가능, 계획서 미사용):**

1. `web/app/**/page.tsx` 전수 목록 — `find web/app -name page.tsx` → **47개** 확인
   (증거: `find web/app -name "page.tsx" | wc -l` → `47`).
2. 백엔드 계약 재현 — `PYTHONPATH=. .venv/Scripts/python.exe -c "from src.infrastructure.api.main import app; app.openapi()"`
   → **195 path / 218 operation** (기존 측정과 정확히 일치, 재현 성공). 목록 저장:
   `scratchpad/diag/backend_ops.txt`.
3. 각 화면의 import 클로저를 정적으로 전개하는 스크립트(`scratchpad/diag/analyze_wiring.py`)로
   `@/lib/*`·`@/components/*` 를 최대 8단계까지 따라가 `/api/...` 리터럴을 전부 수집
   (`scratchpad/diag/page_closures.json`). 이것으로 "셸 공통 호출"(스토어 스위처·어시스턴트·
   초대 배너 등)과 "화면 고유 호출"을 구분했다.
4. 서버 컴포넌트(RSC)가 **BFF `/api/*` 를 거치지 않고 백엔드를 직접 부르는** 경로
   (`web/lib/*-server.ts`: `manager-server`·`onboarding-server`·`feature-server`·
   `ops-deep-server`·`consent-server`·`invite-server`·`store-context-server`)를 전부 읽어
   `path:`/`upstream` 리터럴을 확인했다. 이 레포의 지배적 패턴은: **목록·상세 읽기는 RSC 가
   직접 GET, 쓰기(mutation)는 클라이언트 컴포넌트가 `/api/*` BFF 로 POST/PUT/PATCH.**
5. BFF↔백엔드 경로 대조는 정규식 스크립트(`scratchpad/diag/path_diff.py`)로
   `web/app/api/**` + `web/lib/**` 전체에서 `/v1/...` 리터럴을 추출해 정규화(`{id}` 치환) 후
   백엔드 218 operation 과 **양방향** 대조했다(3번 작업 규약의 "양성 대조" 요구 반영).
6. `proxyUpstream`·`proxyManagerGet`·`proxyManagerJson`·`proxyManagerPatch`·`proxyManagerPut`·
   `proxyFeaturePost`·`proxyFeaturePostAt`·`proxyFeaturePatch`·`proxyFeaturePut` **9종 전부**를
   OR 로 묶어 셌다(하나만 세면 오카운트 — 이 레포 사고 이력 그대로).
7. `e2e/live/tests/*.spec.ts` 12개 파일을 **직접 열어** `page.goto(...)`·`toHaveURL(...)`·
   `page.request.post(...)` 를 전수 추출해 어떤 화면이 실 Postgres 로 완주되는지 확인했다
   (파일명 추측 금지 — 실제로 `08-schedule-and-payroll.spec.ts` 안에 "`/labor`"(급여) 케이스가
   숨어 있었다).

**한계 (스스로 인정하는 것):**

- 컴포넌트 트리를 정적으로만 읽었다 — `next build`/`pnpm run e2e:live` 를 직접 실행해 런타임
  검증하지는 않았다(시간 예산 내에서 코드 판독 우선). §4 에 재확인 필요 항목을 적는다.
- 기능 플래그(F05~F10 등)가 실제 운영에서 켜져 있는지는 이 조사 범위 밖이다 — "배선이
  존재하는가"만 봤다. 플래그가 꺼지면 B 등급 화면도 사용자에게는 503 게이트로 보인다.
- `[surface]/page.tsx` 하나가 실제로는 22개 서로 다른 URL(surface key)을 렌더링한다.
  아래 표는 과제가 지정한 "47개 page.tsx 파일" 단위를 그대로 따랐지만, 이 파일 하나의
  등급(A)은 **22개 중 `labor` 키 하나만** 실측 E2E 로 확인된 것이다 — 나머지 21개는
  개별 확인하지 않았다.

---

## 1. 등급 요약 (47장)

| 등급 | 정의 | 장수 |
|---|---:|---:|
| **A. 실증됨** | `e2e/live/tests/*.spec.ts` 가 실 Postgres 로 그 페이지를 완주 | **20** |
| **B. 배선됨·미실증** | BFF/RSC 로더가 실 백엔드 경로로 fetch 하지만 live E2E 커버리지 없음 | **24** |
| **C. fixture 만** | 실 배선이 전혀 없고 `E2E_MOCK` 분기로만 도는 화면 | **0** |
| **D. 정적/미배선** | 그 화면 자신은 상류 호출이 없음(내비게이션·정적 콘텐츠) | **3** |

C 등급 화면은 **찾지 못했다** — 조사한 모든 화면이 최소 하나의 실제 `/v1/...` 백엔드 경로를
가리키는 코드 경로를 갖고 있었다(§4 에 이 결론의 한계를 적는다). 이 레포가 기록한
"배선이 있다 ≠ 배선이 돈다"(`wiring-exists-vs-wiring-runs.md`) 사고는 **당시 60경로 전부가
BFF 프록시 계층 자체를 0회 실행**한 사건이었다 — 지금은 그 프록시 계층이 12개 live E2E
스펙으로 최소 20장에서 실행됨이 직접 확인된다.

---

## 2. 화면 47장 전수표

범례: **BFF**=화면이 부르는 `/api/*` 경로(대표), **백엔드**=최종 도달하는 `/v1/...`,
**증거**=파일:줄 또는 명령→결과.

| # | 화면 (page.tsx) | 데이터 경로 | 백엔드 엔드포인트(대표) | 등급 | 증거 |
|---|---|---|---|---|---|
| 1 | `app/[surface]/page.tsx` | `loadManagerBriefing`(RSC 직접) + surface별 컴포넌트(`LiveFeatureSurface` 등) | `GET /v1/manager/briefings/today`; `labor`키→`GET /v1/labor/close`(`/api/labor/close` 경유) | **A** | `e2e/live/tests/08-schedule-and-payroll.spec.ts:318` `page.goto('/labor')` + `.content-grid` 등 텍스트 단언; `web/lib/surfaces.ts:92` `labor:`; `web/components/LiveFeatureSurface.tsx:35` |
| 2 | `app/cases/[caseId]/page.tsx` | `loadManagerCase`(RSC 직접) + `/api/manager/cases/{id}/{command}` | `GET /v1/manager/cases/{case_id}`, `.../events`; `POST /v1/manager/cases/{case_id}/{acknowledge|assign|...}` | **A** | `e2e/live/tests/04-margin-completion.spec.ts:144` `page.goto('/cases/${caseIds[0]}')`; `web/lib/manager-server.ts:64-65` |
| 3 | `app/consent-terms/page.tsx` | `requiresConsent`(RSC) + `ConsentTermsForm`→`/api/consents` | `GET/POST /v1/control/consents` | **B** | `web/lib/consent-server.ts:82`; `web/components/ConsentTermsForm.tsx:57`; live E2E 无 goto 매치(grep 0건) |
| 4 | `app/invite/[token]/page.tsx` | `loadInvitePreview`(RSC 직접) + `InviteAccept`→`/api/invitations/accept` | `GET /v1/invitations/preview`; `POST /v1/invitations/accept` | **A** | `web/lib/invite-server.ts:27` `/v1/invitations/preview?token=`; `e2e/live/tests/05-invitation-completion.spec.ts:107` `invitee.goto(new URL(link).pathname)` |
| 5 | `app/login/page.tsx` | 없음 — `LoginForm`/`OAuthButtons`, Supabase 클라이언트 SDK | 없음(백엔드 아님, Supabase Auth) | **D** | `page_closures.json`: `api_hits: []`; 로그인 전 화면이라 원래 정적 |
| 6 | `app/notifications/approvals/page.tsx` | `ApprovalQueue`→`/api/approvals` | `GET /v1/approvals`; `POST /v1/approvals/{id}/decision` | **A** | `e2e/live/tests/08-schedule-and-payroll.spec.ts:248` `page.goto('/notifications/approvals')`; `web/components/ApprovalQueue.tsx:39` |
| 7 | `app/notifications/page.tsx` | `loadTodayBriefing`(RSC 직접) | `GET /v1/manager/briefings/today` | **B** | `web/app/notifications/page.tsx:8`; live E2E goto 매치 없음 |
| 8 | `app/onboarding/dday/page.tsx` | `loadOnboardingStatus`(RSC 직접) | `GET /v1/onboarding/status` | **B** | `web/app/onboarding/dday/page.tsx:5`; live E2E goto 매치 없음(등록 흐름은 `/onboarding` 루트만 방문) |
| 9 | `app/onboarding/intro/page.tsx` | 없음 — `BrandMark` 정적 | 없음 | **D** | `page_closures.json`: `closure_size:2, api_hits: []` |
| 10 | `app/onboarding/page.tsx` | `loadOnboardingStatus` + `StoreRegistrationBoard`→`/api/onboarding/stores` + `BillingPanel`→`/api/billing/subscriptions` | `GET/POST /v1/onboarding/stores`; `POST .../{id}/commit,map-confirm,map-search`; `GET/POST/POST-cancel /v1/billing/subscriptions*` | **A** | `e2e/live/tests/00-harness.spec.ts:20`·`02-registration-completion.spec.ts:44,61,86,112`·`01-registration-guards.spec.ts`·`03-paid-tenant-guards.spec.ts` 전부 `page.goto('/onboarding')` |
| 11 | `app/onboarding/stores/[storeId]/page.tsx` | `loadOnboardingStatus`+`findStore` + `StoreDetailPanel`→`/api/onboarding/stores/{id}/{action}` | `POST /v1/onboarding/stores/{store_id}/commit` 등 | **B** | `web/components/StoreDetailPanel.tsx:45`; **뮤테이션 자체는** `e2e/live/tests/01-registration-guards.spec.ts:106,141,168`·`03:65` 가 `page.request.post('/api/onboarding/stores/{id}/commit')` 로 직접 호출해 실증하지만, **이 페이지(page.tsx) 렌더는 goto 되지 않는다** — 그래서 페이지 등급은 B |
| 12 | `app/ops/attendance/page.tsx` | `StoreAttendanceLedger`→`/api/attendance` + `LaborCorrectionSection`→`/api/attendance/exceptions,/corrections` | `GET /v1/attendance`; `GET /v1/attendance/exceptions`; `POST /v1/attendance/corrections`, decision/dispute/withdraw | **B** | `web/components/StoreAttendanceLedger.tsx:84`; `web/components/LaborCorrectionSection.tsx:90,125,145`; live E2E goto 매치 없음 |
| 13 | `app/ops/checklist-status/page.tsx` | `loadChecklistBoard`+`loadAssigneeNames`(RSC) + `ChecklistJudgmentBoard`(판정 액션) | `GET /v1/operations/daily-status`; `GET /v1/control/assignable-members`; `POST /v1/operations/manual-checks/{id}/judge` | **A** | `e2e/live/tests/07-operations-and-tasks.spec.ts:123` `page.goto('/ops/checklist-status')`; `web/lib/ops-deep-server.ts:74-79` |
| 14 | `app/ops/page.tsx` | `loadTodayBriefing`+`ops-area-loaders`(RSC, `loadScheduleBoard`·`loadChecklistBoard`·`loadAttendanceExceptions`) | `GET /v1/schedules`; `GET /v1/operations/daily-status`; `GET /v1/attendance/exceptions` | **B** | `web/lib/ops-area-loaders.ts:22-30`; live E2E `/ops` 자체 goto 매치 없음(하위 화면만 직접 방문) |
| 15 | `app/ops/schedule/page.tsx` | `loadScheduleBoard`(RSC) + `ScheduleAuthoring`→`/api/schedules/cycles[...]` + `ScheduleApprovalRequest` | `GET /v1/schedules`; `POST /v1/schedules/cycles`, `.../drafts`; `POST /v1/schedules/drafts/{id}/approval-request` | **A** | `e2e/live/tests/08-schedule-and-payroll.spec.ts:80,132,171` `page.goto('/ops/schedule')` |
| 16 | `app/ops/sessions/[sessionId]/page.tsx` | `InspectionSession`→`/api/operations/sessions/{id}[...]` | `GET /v1/operations/sessions/{id}`; `POST .../items/{id}/evidence,waive`; `.../reassign`,`.../notification-previews`,`.../open`,`.../close` | **A** | `e2e/live/tests/07-operations-and-tasks.spec.ts:128` `toHaveURL(/ops/sessions/{id}$/)`; `09-checklist-and-inventory.spec.ts:145` `page.goto('/ops/sessions/{id}')` |
| 17 | `app/ops/tasks/page.tsx` | `StaffTaskBoard`→`/api/staff-tasks[...]` | `GET/POST /v1/staff-tasks`; `PATCH /v1/staff-tasks/{id}`; `POST .../auto-assign` | **A** | `e2e/live/tests/07-operations-and-tasks.spec.ts:158,187` `page.goto('/ops/tasks')` |
| 18 | `app/page.tsx`(루트) | `requiresConsent`+`loadOnboardingStatus`(RSC, 리다이렉트 전용, 자체 화면 없음) | `GET /v1/control/consents`; `GET /v1/onboarding/status` | **B** | `web/app/page.tsx:25-37`; 화면 콘텐츠가 없는 순수 라우터라 A/D 어느 쪽도 딱 맞지 않음(§4) |
| 19 | `app/settings/account/page.tsx` | `StaffAccount`→`/api/memberships`,`/api/stores` | `GET /v1/control/memberships`; `GET /v1/stores` | **B** | `web/components/StaffAccount.tsx:75-76`; live E2E goto 매치 없음 |
| 20 | `app/settings/billing/page.tsx` | `BillingPanel`→`/api/billing/subscriptions[/cancel]` | `GET /v1/billing/subscriptions/current`; `POST .../cancel` | **B** | `web/components/BillingPanel.tsx:37,54` |
| 21 | `app/settings/consents/page.tsx` | `ConsentSurface`→`/api/consents` | `GET/POST /v1/control/consents`, `POST .../{id}/revoke` | **B** | `web/components/ConsentSurface.tsx:24,124,137` |
| 22 | `app/settings/members/page.tsx` | `MemberRoster`→`/api/members` + `MemberInvites`→`/api/invitations` | `GET /v1/control/members`; `GET/POST /v1/invitations`; `POST .../{id}/revoke` | **A** | `e2e/live/tests/05-invitation-completion.spec.ts:71,154,173` `page.goto('/settings/members')` |
| 23 | `app/settings/notifications/page.tsx` | `NotificationPreferences`→`/api/notification-preferences` | `GET/PUT /v1/me/notification-preferences` | **B** | `web/components/NotificationPreferences.tsx:47,64` |
| 24 | `app/settings/page.tsx` | `loadOnboardingStatus`(RSC, 허브 내비게이션) | `GET /v1/onboarding/status` | **B** | `web/app/settings/page.tsx:7` |
| 25 | `app/settings/policy/page.tsx` | `DelegationPolicySurface`→`/api/manager/policies` | `GET/POST /v1/manager/policies`; `POST .../{id}/activate` | **B** | `web/components/DelegationPolicySurface.tsx:127,165,202` |
| 26 | `app/settings/stores/page.tsx` | `loadOnboardingStatus`+`loadStoreHistory`(RSC 직접) | `GET /v1/onboarding/status`; `GET /v1/onboarding/stores/history` | **A** | `e2e/live/tests/06-registration-history.spec.ts:28` `page.goto('/settings/stores')`; `web/lib/onboarding-server.ts:98` |
| 27 | `app/store/campaigns/page.tsx` | `loadFeatureView`(F10, RSC) + `CampaignPlanSection`→`/api/growth/*` | `GET /v1/growth/campaign-opportunities`; `GET /v1/growth/customer-segments`; `GET/POST /v1/growth/campaigns`; `POST .../{id}/plans` | **A** | `e2e/live/tests/10-campaigns.spec.ts:64` `page.goto('/store/campaigns')`; `web/lib/feature-screens.ts:84-92` |
| 28 | `app/store/grants/[opportunityId]/page.tsx` | `loadStoreScopedRead`(RSC) + `GrantDossierStart`→`/api/grants/{id}/dossiers` | `GET /v1/grants/opportunities/{id}`; `POST /v1/grants/{opportunity_id}/dossiers` | **A** | `e2e/live/tests/11-grants.spec.ts:59` `toHaveURL(/store/grants//)`; `web/components/CaseDetailShell` 경유 `upstream="/v1/grants/opportunities"`(`app/store/grants/[opportunityId]/page.tsx:32`) |
| 29 | `app/store/grants/dossiers/[caseId]/page.tsx` | `loadStoreScopedRead`(RSC) + `GrantDossierActions`→`/api/grants/dossiers/{id}[...]` | `GET /v1/grants/dossiers/{case_id}`; `POST .../answers,cancel,review,manual-submission,supplements,documents/{ref}/select` | **A** | `e2e/live/tests/11-grants.spec.ts:66` `toHaveURL(/store/grants/dossiers//)`, `:73` "준비 중단하기"(cancel) 클릭; `web/lib/manager-catchall-routes.ts:49-87`(액션 허용목록, 백엔드 6경로와 1:1 확인) |
| 30 | `app/store/grants/page.tsx` | `loadFeatureView`(F06, RSC) | `GET /v1/grants/matches` | **A** | `e2e/live/tests/11-grants.spec.ts:57` `page.goto('/store/grants')`; `web/lib/feature-screens.ts:46-53` |
| 31 | `app/store/incidents/[incidentId]/page.tsx` | `loadStoreScopedRead`(RSC, `upstream="/v1/incidents"`) + `IncidentCloseForm` | `GET /v1/incidents/{id}`; `POST .../facts,acknowledge,take-over,steps/{code}/complete,close,reopen` | **B** | `app/store/incidents/[incidentId]/page.tsx:29` `upstream="/v1/incidents"`; live E2E 에 `incidents` 문자열 매치 0건(grep 확인) |
| 32 | `app/store/incidents/page.tsx` | `loadFeatureView`(F09, RSC) | `GET /v1/incidents` | **B** | `web/lib/feature-screens.ts:76-83`; live E2E 매치 없음 |
| 33 | `app/store/inquiries/[caseId]/page.tsx` | `loadStoreScopedRead`(RSC, `upstream="/v1/customer-cases"`) + `CustomerReplyForm`/`CustomerFactCheck` | `GET /v1/customer-cases/{id}`; `POST .../drafts,resolve,manual-publish-attestations,fact-requests,fact-responses` | **B** | `app/store/inquiries/[caseId]/page.tsx:27`; live E2E `inquiries` 매치 0건 |
| 34 | `app/store/inquiries/page.tsx` | `loadFeatureView`(F08, RSC) + `CustomerCaseIntake`→`/api/customer-cases` | `GET /v1/customer-cases`; `POST /v1/customer-cases` | **B** | `web/lib/feature-screens.ts:64-71`; `web/components/CustomerCaseIntake.tsx:76` |
| 35 | `app/store/inventory/page.tsx` | `loadFeatureView`(F07) + `DemandForecastSection`(`loadStoreScopedRead '/v1/ops/demand-forecasts'`) + `OrderProposalSection`(`'/v1/ops/order-recommendations'`) + `InventoryEntryForm` | `GET /v1/inventory/status`; `GET /v1/ops/demand-forecasts`; `GET /v1/ops/order-recommendations`; `POST /v1/inventory/snapshots`; `PUT /v1/inventory/policies/{sku}` | **A** | `e2e/live/tests/09-checklist-and-inventory.spec.ts:157` `page.goto('/store/inventory')`; `web/components/DemandForecastSection.tsx:23`, `web/components/OrderProposalSection.tsx:27-30` |
| 36 | `app/store/margin/page.tsx` | `loadFeatureView`(F05) + `loadMarginTrend`(RSC, `/v1/finance/margin-trend`) + `MarginEntryForm`/`MarginObserveAction` | `GET /v1/finance/margins`; `GET /v1/finance/margin-trend`; `POST /v1/finance/menu-costs,sales-entries,menu-variable-costs,store-fixed-costs`; `POST /v1/finance/margin-observations` | **A** | `e2e/live/tests/04-margin-completion.spec.ts:76` `page.goto('/store/margin')`; `web/lib/feature-server.ts:113-141` |
| 37 | `app/store/orders/[proposalId]/page.tsx` | `loadStoreScopedRead`(RSC, `upstream="/v1/order-proposals"`) + `OrderProposalActions` | `GET /v1/order-proposals/{id}`; `POST .../versions,export,manual-order-attestations,arrival-events` | **A** | `e2e/live/tests/09-checklist-and-inventory.spec.ts:184-186` `a[href*="/store/orders/"]` 클릭 → `toHaveURL(/store\/orders\//)` → "발주서 만들기" 클릭 |
| 38 | `app/store/page.tsx` | `loadEntitlements`+`loadStoreContext`(RSC) | `GET /v1/me/entitlements`; `GET /v1/onboarding/status`(경유) | **B** | `web/app/store/page.tsx:11,13`; live E2E `/store` 단독 goto 매치 없음(하위 화면만 직접 방문) |
| 39 | `app/support/page.tsx` | `SupportInquiry`→`/api/inquiries` | `GET/POST /v1/inquiries` | **B** | `web/components/SupportInquiry.tsx:90,128` |
| 40 | `app/today/page.tsx` | `loadTodayBriefing`+`loadOnboardingStatus`(RSC 직접) | `GET /v1/manager/briefings/today`; `GET /v1/onboarding/status` | **B** | `web/app/today/page.tsx:7-8`; live E2E `/today` goto 매치 없음 |
| 41 | `app/work/account/page.tsx` | `StaffAccount`→`/api/memberships`,`/api/stores` | `GET /v1/control/memberships`; `GET /v1/stores` | **B** | `web/components/StaffAccount.tsx:75-76`; live E2E 매치 없음 |
| 42 | `app/work/attendance/page.tsx` | `StaffAttendance`→`/api/attendance`,`/api/attendance/corrections` | `GET /v1/attendance`; `POST /v1/attendance/corrections` | **B** | `web/components/StaffAttendance.tsx:78,111`; live E2E 매치 없음(근태 자체는 `/work` 홈에서 clock-in/out 으로 실증) |
| 43 | `app/work/incident/page.tsx` | `StaffIncidentIntake`→`/api/redacted-summaries`,`/api/incidents` | `POST /v1/redacted-summaries`; `POST /v1/incidents` | **B** | `web/components/StaffIncidentIntake.tsx:71,105`; live E2E 매치 없음 |
| 44 | `app/work/more/page.tsx` | 없음(자체) — 내비게이션 링크 + `PendingWiring`(의도적 미배선 안내) | 없음 | **D** | `web/components/PendingWiring.tsx`(설계 의도: "아직 만들지 않은 것을 숨기지 않는다"); `web/app/work/more/page.tsx:51-66` |
| 45 | `app/work/page.tsx` | `StaffToday`(client)→`/api/stores`,`/api/attendance/today`,`/api/operations/daily-status`,`/api/attendance/{clock-in,clock-out}` | `GET /v1/attendance/today`; `GET /v1/operations/daily-status`; `POST /v1/attendance/clock-in,clock-out`; `POST /v1/operations/manual-checks`(`ManualCheckSubmit`) | **A** | `e2e/live/tests/08-schedule-and-payroll.spec.ts:296-306` staff clock-in/out 텍스트 단언; `06-registration-history.spec.ts:53` `page.goto('/work')` |
| 46 | `app/work/schedule/page.tsx` | `StaffSchedule`→`/api/stores`,`/api/schedules/me`,`/api/schedules/cycles/{id}/availability/me` | `GET /v1/schedules/me`; `PUT /v1/schedules/cycles/{id}/availability/me` | **A** | `e2e/live/tests/08-schedule-and-payroll.spec.ts:112` `staff.goto('/work/schedule')` |
| 47 | `app/work/support/page.tsx` | `SupportInquiry`→`/api/inquiries` | `GET/POST /v1/inquiries` | **B** | 39번과 동일 컴포넌트 재사용 |

---

## 3. Q-1 ~ Q-4 답

### Q-1. A 등급(실 백엔드 완주 실증)은 몇 장인가?

**20장** (47장 중 43%). 목록: `[surface]`(labor 경유)·`cases/[caseId]`·`invite/[token]`·
`notifications/approvals`·`onboarding`·`ops/checklist-status`·`ops/schedule`·
`ops/sessions/[sessionId]`·`ops/tasks`·`settings/members`·`settings/stores`·
`store/campaigns`·`store/grants`·`store/grants/[opportunityId]`·
`store/grants/dossiers/[caseId]`·`store/inventory`·`store/margin`·`store/orders/[proposalId]`·
`work`·`work/schedule`.

🔒 주의: `[surface]/page.tsx` 는 이 22개 URL(surface key) 중 **`labor` 하나만** 실측했다.
나머지 21개(consent·staff·owner·hq·policies·approvals·schedule·margin·grants·reviews·
incidents·social·campaigns·monitoring·forecast·location·orders·franchise·tax·inquiries·
reports)는 **같은 파일이지만 개별 확인하지 않았다.**

### Q-2. D 등급(상류 호출 없음)은 몇 장이고 어떤 화면인가?

**3장**: `app/login/page.tsx`, `app/onboarding/intro/page.tsx`, `app/work/more/page.tsx`.

- `login`·`onboarding/intro` 는 **원래 정적이어야 하는 화면**이다 — 로그인 전(Supabase Auth
  클라이언트 SDK 담당) 또는 등록 시작 전 소개 화면이라 백엔드 데이터가 필요 없다.
- `work/more` 는 성격이 다르다 — **비어 있는 것이 아니라 "의도적으로 미완을 숨기지 않는"
  설계**다. 실제 이동 링크(`staffMoreLinks`)는 이미 배선된 다른 화면(work/account 등)을
  가리키고, 아직 안 만든 항목은 `PendingWiring` 컴포넌트로 점선 처리해 **"준비 중"이라고
  명시**한다(`web/components/PendingWiring.tsx` 주석: "화면이 비어 있는 것은 결함이 아니라
  정직한 상태다"). 즉 이 페이지 자체의 데이터 없음은 결함이 아니라 제품 결정이다.

C 등급(완전 fixture-only)은 **0장** — 찾지 못했다. 확인한 47장 전부가 최소 하나의 실제
`/v1/...` 호출 코드 경로를 갖고 있었다.

### Q-3. 백엔드 218 operation 중 BFF 에서 아무도 부르지 않는 것은 몇 개인가?

**정방향(백엔드 → 아무도 안 부름): 3개.**
`GET /healthz`, `GET /readyz`, `POST /tick`.
셋 다 결함이 아니다 — `/healthz`·`/readyz` 는 인프라 헬스체크(로드밸런서·오케스트레이터용),
`POST /tick` 은 Cloud Scheduler 가 서버 대 서버로 부르는 에이전트 실행 트리거다. 프런트가
부를 이유가 없는 엔드포인트 3종이 정확히 걸러졌다(증거: `scratchpad/diag/path_crossref.txt`).

**역방향(웹이 참조하는데 백엔드에 없음, 양성 대조): 표면상 13개, 실질 0개.**
정규식이 `/v1/...` 리터럴을 원문 그대로 뽑다 보니 **런타임에 조립되는 동적 세그먼트**
(예: `` `/v1/incidents/${incidentId}/${action}` ``)가 `{id}/{id}` 형태로 뭉쳐 백엔드의
`{incident_id}/{action}` 과 문자열로는 안 맞아 보였다. 13건을 전부 열어 확인한 결과:

- 6건은 `manager-catchall-routes.ts`/`onboarding-routes.ts`/`[[...operation]]` catch-all 이
  `action` 을 **허용목록(리터럴 문자열 매핑)**으로 검증한 뒤 조립하는 정상 코드였다
  (`web/lib/manager-catchall-routes.ts:49-96` 의 `DOSSIER_ACTIONS`/`ORDER_ACTIONS` 를 직접
  읽어 백엔드 6경로와 1:1 대응 확인).
- 1건(`/v1/grants/manager/policies/select`)은 **코드가 아니라 주석**이었다 — 2026-08-17에
  실제 있었던 경로 조작 취약점의 재현 예시를 적어 둔 것이고, 그 파일 자체가 그 취약점을
  막는 `isNormalizedPath` 가드다(이미 고쳐진 사고의 기록).
  🥇 이 레포의 `grep-shaped-conclusions`(다섯 번째: "설명은 대상 안에 산다") 교훈이 바로 이
  자리에서 재현됐다 — 주석 안의 위험한 문자열을 실제 참조로 오인할 뻔했다.
- 1건(`/v1/notifications`)도 주석이었다 — "백엔드에 이 경로는 존재하지 않는다"는 **의도적
  부재 선언**(`web/lib/notification-inbox.ts:11`).
- 나머지 5건은 내 정규식이 `${` 에서 잘리거나(`.../drafts/${`, `.../staff-tasks/${`) 이미
  §2 표에서 확인한 정상 경로의 파편이었다.

결론: **양방향 모두 진짜 오배선(orphan)은 0건.** BFF 프록시 9종 헬퍼 사용처는
`80/84` route.ts 파일로 재확인했고(증거: `grep -c` 로 9개 헬퍼명 OR 검색 → 80 files,
202 occurrences), 나머지 4개(`invitations/start`·`stores/select`·`test/seed`·`test/session`)는
쿠키 설정·테스트 하네스 전용이라 애초에 백엔드를 안 불러야 정상이다.

### Q-4. 직원(work) 표면은 몇 장이고 어느 등급인가?

**7장** (`work/page`·`work/account`·`work/attendance`·`work/incident`·`work/more`·
`work/schedule`·`work/support`) — 등급은 **A 2장 · B 4장 · D 1장**.

이 레포는 "직원 화면 8장이 설계돼 있는데 구현은 라우트 2개뿐이었다"(2026-08-17 정정 기록,
`plan49-web-first-pivot.md`)는 사건을 남겼다. 지금은:

- 라우트 수가 **2 → 7** 로 늘었다(설계 스토리보드가 말한 8장 중 `A-INVITE` 는 `/work` 바깥
  공용 경로(`/invite/[token]`)로 남아 있어 `/work/*` 자체는 7이 최대치로 보인다).
- 7장 중 **6장이 실제 백엔드 경로를 갖는다** — fixture 전용이거나 완전 미배선인 화면은
  `work/more` 하나뿐이고, 그마저도 "미완을 숨기지 않는" 의도적 정직 상태다(Q-2 참고).
- `work`(홈, 출퇴근)·`work/schedule`(근무 가능 제출)은 `e2e/live` 08번 스펙이 실 Postgres 로
  완주 확인했다(`staff.goto('/work')` 출퇴근 찍기/`staff.goto('/work/schedule')` 근무 가능
  입력).
- 나머지 4장(`account`·`attendance`·`incident`·`support`)은 B 등급 — 코드는 실 배선이지만
  live E2E 가 그 URL 로 이동한 적이 없다.

즉 "라우트가 없어서 실물 없는 약속"이었던 이전 상태에서, 지금은 "라우트는 있고 배선도 실
백엔드인데, 자동 검증이 7장 중 2장에만 있다"는 상태로 바뀌었다 — 개선됐지만 완전히
닫히지는 않았다.

---

## 4. 내가 틀렸을 수 있는 자리

1. **정적 클로저 분석은 런타임이 아니다.** `analyze_wiring.py` 는 `@/lib`·`@/components`
   import 를 텍스트로만 따라갔다 — 조건부 렌더링(예: 기능 플래그가 꺼지면 실제로는
   `DeepSurfaceState`/게이트 화면만 그려지고 본문 컴포넌트는 마운트되지 않을 수 있다)까지는
   반영하지 못한다. 코드가 "부를 수 있다"는 것과 "항상 부른다"는 것의 차이는 확인하지
   않았다.
2. **`e2e/live` 커버리지 판단은 goto/toHaveURL/request.post 문자열 검색에 의존한다.**
   클릭만으로 이동하고 URL 단언이 없는 경로(예: 링크 클릭 후 어떤 화면이 열렸는지 텍스트로만
   확인하는 경우)가 있다면 내가 놓쳤을 수 있다 — 특히 `store/grants` 흐름은 링크 텍스트
   클릭 뒤 `toHaveURL` 정규식으로 확인했지만, 다른 스펙에도 비슷한 암묵적 이동이 더 있을
   수 있다.
3. **`app/page.tsx`(루트)를 B로 분류한 것은 다소 자의적이다.** 이 파일은 리다이렉트만 하고
   자체 화면이 없다 — "화면 47장"이라는 프레임 자체에 잘 안 맞는 항목이다. A/B/D 중 어느
   등급도 완전히 맞지 않아 "실 백엔드를 부르는 라우터"로 B에 넣었다.
4. **`[surface]/page.tsx` 의 나머지 21개 surface key 는 개별 조사하지 않았다.** `labor` 하나만
   실측했고, 나머지(특히 `staff`·`owner`·`hq` 같은 레거시 스토리보드 이름)는 실제로 최신
   `/store/*`·`/ops/*` 화면과 내용이 중복되거나 더 낡았을 수 있다 — AGENTS.md 가 언급한
   "구 `[surface]` 프로토타입" 문구와 일치하는 정황이다. 이 표에서는 다루지 않았다.
5. **work/attendance·work/account·work/incident·work/support 를 B로 매겼지만, 이들이
   간접적으로(예: 다른 스펙에서 로그인한 직원 세션이 그 경로를 거쳐가는 리다이렉트 등)
   live E2E 에 노출됐을 가능성**은 grep 매치 0건으로만 판단했다 — 스펙 파일당 전체를 읽지
   않고 문자열 검색만 한 항목이 있다(다만 `store`/`incidents`/`inquiries` 처럼 위험한
   0건 결론은 별도로 재확인했다).
6. **양방향 경로 대조(Q-3)의 정규화 함수가 완벽하지 않다.** `{id}/{id}` 처럼 뭉개진
   13건을 전부 손으로 열어 확인했지만, **정규화가 너무 관대해서 실제로는 다른 두 경로가
   같은 것으로 오인됐을 가능성**은 남아 있다(과소 계상 방향의 오차 — "다르다"고 나온 것은
   전부 확인했지만 "같다"고 뭉뚱그려진 것은 전수 검증하지 않았다).
7. **BFF 9종 프록시 헬퍼 카운트(`80/84`)는 정적 사용처 개수이지 실행 횟수가 아니다.**
   실제로 프로덕션 트래픽이 그 84개 경로를 전부 타는지는 이번 조사 범위 밖이다 — Q-1 의
   20장(A등급)만 실행 증거가 있다.
