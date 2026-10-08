# PLAN_70 Phase 2 웹 GS 실행 기록

- 시작: 2026-10-07
- 상태: 완료 (선행 P1~P4, GS-1~GS-6, 후속 보정 2건)

## 환경 메모

- 앞 묶음 W1~W6 환경 메모를 따릅니다(`next typegen` 후 `web/next-env.d.ts`를 HEAD로 복원, 백슬래시가 든 치환 스크립트는 Write로 파일 생성).

## 선행 작업 4개 (각각 별도 커밋, 키 삭제보다 먼저)

### P1. '이번 달 모델 비용' 칸을 새 셸 화면으로 이동
- 상태: 완료, 커밋 d365c41f
- 선택한 화면: `/settings/policy`(`web/app/settings/policy/page.tsx`). 이유 세 가지입니다.
  1. 값의 출처가 `GET /v1/dashboard/overview` 의 `tenant_policy_quota`(테넌트 정책 블록)이고, 정책 화면은 같은 테넌트 정책의 자동 처리 범위를 다룹니다. 에이전트가 자동으로 쓴 모델 비용은 '어디까지 자동으로 맡길지'를 정할 때 함께 보는 숫자입니다.
  2. `/settings/billing` 은 구독 상태와 과금 대상 매장 수를 보이는 화면이고 `status === null` 이면 아무것도 그리지 않습니다. 결제 상태 조회가 실패했다는 이유로 모델 비용 칸까지 사라지면 안 되므로 고르지 않았습니다.
  3. 정책 화면은 서버 컴포넌트라 서버 로더(`loadModelSpendUsage`)로 상류를 직접 부를 수 있고, 그러면 BFF `/api/dashboard` 는 소비자가 없어져 GS-1에서 지울 수 있습니다. `DelegationPolicySurface`(등급 5)는 건드리지 않고 그 위에 카드만 얹었습니다.
- 추가한 파일: `web/lib/model-spend.ts`(파서와 라벨), `web/lib/model-spend-server.ts`(서버 로더, 실패하면 `null`), `web/components/ModelSpendCard.tsx`(공용 `Stat` 사용), 시험 3개(`model-spend.test.ts`, `model-spend-server.test.ts`, `ModelSpendCard.test.tsx`).
- 동작 유지: 값이 없으면 `집계 없음`, 0원은 `0원`. 세션 없음, API 주소 없음, 상류 거절(403), 도달 실패, 모양이 다른 응답은 모두 `null` 이라 `집계 없음` 으로 보입니다. 로더 실패와 집계 부재를 한 문구로 접은 것은 기존 `modelSpendLabel(undefined)` 동작과 같습니다.
- 센서: `test/unit/test_monthly_budget_accounting.py::test_the_number_reaches_a_screen` 이 `SurfaceClient.tsx` 대신 파서, 로더, 카드, 정책 화면 네 파일을 읽습니다. RED 확인: 새 파일이 없는 상태에서 `FileNotFoundError` 로 실패했습니다. 변이 확인: 정책 화면에서 `<ModelSpendCard` 를 떼면 센서가 실패했습니다.
- 실행: `pnpm run typecheck` 통과(web, archive/mobile, e2e), `pnpm --dir web lint` 오류 0 경고 34, vitest 3개 파일 27개 통과, 인접 vitest 4개 파일(`style-classes`, `settings-nav`, `surfaces`, `DelegationPolicySurface`) 51개 통과, pytest `test_monthly_budget_accounting` 10개 통과.
- 기준선 실패(이 작업과 무관): `test/harness/test_deep_screens_are_reachable.py::test_every_deep_screen_has_a_way_in` 이 `/work/inspections/[sessionId]` 를 고아로 봅니다. 링크가 `InspectionSessionList.tsx` 의 `detailBase` 템플릿 리터럴이라 정적 검색에 걸리지 않는 것이며, 명세 작성(HEAD 79001c46) 이후 생긴 결함입니다. 이 묶음이 만든 링크·라우트 변경은 없습니다.
- 환경 변경 없음. `.next` 재생성도 필요 없었습니다.

### P2. ApprovalQueue 대상 라벨 표 이전
- 상태: 완료, 커밋 25228177
- 값의 전수: 제안의 `target_kind` 는 `product_approvals.py` 의 `target AS target_kind`(= `pending_writes.target`)이고, 그 값은 `product_actions.py::_RISK_BY_SURFACE` 키 22개만 들어올 수 있습니다(그 밖은 `InvalidValue`). 22개 중 20개는 현재 `surfaces` 제목과 같고, `onboarding` 과 `ops` 는 `surfaces` 에 같은 키가 없어 지금도 원문 영문 키가 그대로 뜨던 기존 결함입니다. 이번에 '매장 온보딩', '운영'(내비 항목 이름)으로 정했습니다.
- 한 일: `ApprovalQueue.tsx` 의 `surfaceTitle` 과 `surfaces` import 를 지우고 `PROPOSAL_TARGET`(22개)과 `proposalTargetTitle` 을 두었습니다. 표 밖의 값은 그대로 돌려줍니다(파서가 채우는 '대상 미기재'를 가리지 않기 위해). 실행 승인(kind run)은 기존 `RUNTIME_TARGET` 표를 그대로 씁니다.
- 시험: `web/components/ApprovalQueue.target.test.tsx` 신규(25개). 기대 표를 시험이 따로 들고 백엔드 `_RISK_BY_SURFACE` 키 전수와 대조하며(정본 파일을 읽는 방식은 `feature-flags.test.ts` 선례), 22개 키를 렌더해 한글 라벨 표시와 원문 키 부재를 확인하고, '대상 미기재' 통과와 실행 승인의 별도 어휘도 확인합니다. RED: 표를 옮기기 전 `onboarding`, `ops` 두 키가 실패했습니다.
- 표 값 보존: 20개 라벨은 `surfaces` 제목을 글자 그대로 옮겼습니다. 판단을 섞지 않았으므로 `owner`('오늘, 가게는 잘 돌고 있어요') 같이 대상 라벨로는 어색한 값도 그대로입니다. 다만 R1 표면(owner, hq, consent, staff, inquiries, margin, monitoring, forecast, location)은 백엔드가 `accepted` 로 바로 처리해 승인함에 뜨지 않습니다.
- 실행: `pnpm run typecheck` 통과, lint 오류 0 경고 34, vitest 5개 파일 79개 통과(`ApprovalQueue.target`, `ApprovalQueue`, `ApprovalQueue.contact`, `approval-queue`, `surfaces`).
- 환경: 이 파일은 작업 트리에서 CRLF 입니다(index 는 LF, autocrlf). Edit 도구 대신 CRLF 를 보존하는 파이썬 스크립트로 고쳤습니다.

### P3. e2e kit liveness 가드의 필수 spec 집합 교체
- 상태: 완료, 커밋 8a42cea3
- 바꾼 것: `test/harness/test_e2e_kit_liveness_guard.py` 의 필수 집합을 `{staff-work, owner-approval-shell, capability-flows, phase2-surfaces}.spec.ts` 로 교체했습니다. 네 파일이 모두 `e2e/tests` 에 실재하고 `test(` 를 각각 8, 4, 1, 3개 갖고 있음을 확인했습니다.
- 덧붙인 것: 존재만 보면 비운 파일도 통과하므로 필수 spec 마다 `test(` 가 하나 이상 있는지 확인하는 단언과, 없는 spec 이름을 적는 실패 메시지를 넣었습니다(GS-5에서 `capability-flows`, `phase2-surfaces` 를 줄여서 유지할 때 시험 0개가 되면 빨개집니다).
- RED 불가: 새 집합이 기존 파일 이름의 부분집합이라 변경 전에도 통과합니다. 대신 `staff-work.spec.ts` 를 잠시 옮기면 '필수 e2e spec 이 없다' 로 실패하는 것을 확인하고 되돌렸습니다.
- 실행: `ruff check`, `ruff format --check` 통과, pytest 1개 통과. `staff-flow.spec.ts`, `owner-approval.spec.ts` 는 GS-5에서 삭제합니다(집합에서 이미 빠졌으므로 삭제해도 가드가 실패하지 않습니다).

### P4. 재고 경계 문구를 /store/inventory 에 고정
- 상태: 완료, 커밋 18044ffd
- 정본 문구 위치(옮긴 뒤): `web/components/InventoryBoundaryNote.tsx` 의 `AUTO_ORDER_BOUNDARY`('자동발주는 제공하지 않습니다.'). 제품 근거는 `docs/specs/내가게매니저_제품SPEC_v1.0.md` §12.3 EXE-02 Output 줄('자동발주는 금지하며 …')입니다.
- 옮기기 전 정본: `web/lib/surfaces.ts:150-153` 의 `orders.guardrail`('자동발주는 제공하지 않습니다. 내보내기와 수동 주문 attestation은 supplier provider receipt가 아닙니다.'). 단언은 `e2e/tests/phase2-surfaces.spec.ts:20` 한 곳뿐이었고, GS-3·GS-5에서 함께 사라집니다.
- 화면: `web/app/store/inventory/page.tsx` 의 `footer` 맨 앞(예측, 재고 입력, 발주안보다 먼저)에 `<InventoryBoundaryNote />` 를 두었습니다. 구 문구의 둘째 문장은 점주가 읽는 말('발주서 내보내기와 직접 주문했다는 기록은 공급사가 접수했다는 증거가 아닙니다.')로 옮겼고 뜻은 같습니다.
- 한계: `footer` 는 `FeatureScreenShell` 이 읽기에 성공(`load.kind === 'ok'`)했을 때만 그립니다. 게이트(503)나 장애 화면에서는 이 문구가 나오지 않습니다. 그 상태에서는 발주 후보가 보이지 않으므로 오해할 대상이 없다고 판단했고, 구 화면과 달리 셸을 건드려 항상 보이게 하지는 않았습니다.
- 시험(vitest): `InventoryBoundaryNote.test.tsx` 3개(문구 고정), `app/store/inventory/page.test.tsx` 3개(페이지가 셸에 넘긴 `footer` 를 직접 그려 `role=note` 문구가 실제로 열리는지, F07 화면인지). RED: 컴포넌트가 없을 때 import 실패, 화면 연결 시험은 note 부재로 실패한 뒤 구현했습니다.
- 실행: `pnpm run typecheck` 통과, lint 오류 0 경고 34, vitest 4개 파일 26개 통과(`InventoryBoundaryNote`, `store/inventory/page`, `style-classes`, `deep-surfaces`), pytest `test_inventory_write_callers` 통과.
- 기준선 실패 재확인: `test_deep_screens_are_reachable` 은 P1과 같은 `/work/inspections/[sessionId]` 고아 1건으로 실패합니다(이 묶음과 무관).

## GS 단계 (명세 4.3)

### GS-1. SurfaceClient 계열 (키 8개, BFF 3개)
- 상태: 완료, 커밋 14c640b9
- 재확인: 지우기 직전 `git grep` 으로 `SurfaceClient`, `api/actions`, `api/dashboard`, `api/onboarding`(상태 route), `store-onboarding` 호출처를 다시 찾았고 명세와 같았습니다. `SurfaceClient` 가 부르던 BFF 중 `/api/consents`, `/api/approvals`, `/api/inquiries`, `/api/operations/daily-status`, `/api/stores` 는 다른 호출처(ConsentSurface, ApprovalQueue, SupportInquiry, StaffToday, 여러 화면)가 있어 남깁니다.
- 지운 것: `web/components/SurfaceClient.tsx`(656줄), `SurfaceClient.consent.test.tsx`(it 5개), BFF `app/api/actions/route.ts`, `dashboard/route.ts`, `onboarding/route.ts`(하위 `onboarding/stores` 는 남김), `web/lib/live-feature-onboarding.test.ts`(it 10개), `live-feature-types.ts` 의 `store-onboarding` 파서 분기와 `LiveSurfaceKey` 항목, `surfaces.ts` 키 8개(`consent`, `staff`, `approvals`, `store-onboarding`, `inquiries`, `tax`, `reports`, `agent-ops`).
- 같은 보증이 남는 곳: 온보딩 상태 파서의 보증(부분 응답이면 null, 서버가 준 D-day 그대로, 매장 0건 허용, 잠금은 서버 상태로 판정)은 `onboarding-status.test.ts` 가 `parseOnboardingStatus` 로 지킵니다. 동의 철회 명령 본문(`expectedEventId` + `idempotencyKey`)은 `api/consents/route.test.ts`, `consent-contract.test.ts` 가 지킵니다. 다만 지운 `SurfaceClient.consent.test.tsx` 의 '구 프로토타입 전용 동의를 null 이벤트로 철회', '재동의', '조회 실패 시 신규 동의 차단', '충돌 시 재조회' 4개는 그 UI 흐름이 사라져 대응 시험이 없습니다(코드가 같이 사라졌으므로 이식 대상이 아닙니다).
- 새로 만든 것: `web/lib/surface-render.ts`(`[surface]` 렌더러 선택을 한 함수가 소유, 렌더러가 없으면 null 이고 라우트는 `notFound()`). 마지막 폴백이던 `SurfaceClient` 가 없어져 '키는 있는데 그릴 곳이 없다'가 생길 수 있게 되므로 `surfaces.test.ts` 가 모든 키에 렌더러가 있음을 강제합니다.
- 고친 센서: `surfaces.test.ts`(걷어낸 키 목록 `REMOVED_SURFACE_KEYS`를 두고 되돌아오지 않음, 렌더러 전수, 누수 검사가 걷어낸 키도 함께 보게 함, `STATIC_ONLY` 두 시험 삭제(청춘로 검사는 유지), 임계값 `> 10` 을 `> 5` 로, `LEGACY_ONLY` 에서 `SurfaceClient` 제거, 양성 대조 교체), `surface-hub.test.ts`(`>= 20` 을 `>= 8`), `deep-surfaces.test.ts`(`productRoutes` 의 `store-onboarding`), `bff-input.test.ts`(ROUTES 넷을 셋으로), `e2e-mock.test.mjs`(`/api/actions` 시험 1개), `surface-hub.ts`(키 제거, 빈 배열은 `NavKey` 전수 때문에 유지), `settings-nav.ts`(upstream 메타를 `/api/onboarding/stores` 로).
- 명세에 없던 변경 2건: (1) `web/lib/no-jargon.test.ts` 가 `SurfaceClient.tsx` 의 `Outbox` 문구를 면제하던 `OPERATOR_SURFACES` 예외와 그 양성 대조 시험을 갖고 있었습니다. 대상 파일이 사라져 양성 대조가 실패하게 되므로(시험 스스로 '필요 없어지면 예외를 지운다' 고 적음) 예외와 시험을 지웠습니다. (2) 삭제한 문구의 한글 음절 3자(갰, 긁, 팀)가 소스에서 사라져 `font-subset.test.ts` 의 `--check` 가 실패했습니다. `node scripts/build-font-subsets.mjs` 로 서브셋(`web/app/fonts/subset/*`)을 다시 만들어 같은 커밋에 넣었습니다(생성물이라 이진 파일 diff 입니다).
- RED: `surface-render` 모듈 부재, 걷어낸 키 8개 잔존('되돌아오지 않는다'), 렌더러 없는 키 8개('렌더러가 없는 키가 없다'), 양성 대조(`approvals` 가 레지스트리에 있음)가 실패하는 것을 확인한 뒤 지웠습니다.
- 실행: `pnpm run typecheck` 통과(web, archive/mobile, e2e), lint 오류 0 경고 34, vitest 11개 파일 136개 통과(`surfaces`, `surface-hub`, `deep-surfaces`, `live-feature-types`, `bff-input`, `staff-nav`, `manager-catchall-routes`, `settings-nav`, `no-jargon`, `live-feature-staff`, `style-classes`), 소스를 훑는 센서 17개 파일 중 `font-subset` 만 실패해 서브셋 재생성 뒤 5개 통과, `node --test web/lib/e2e-mock.test.mjs` 6개 통과, pytest 9개 파일 170개 통과(`test_deep_screens_are_reachable`, `test_inventory_write_callers`, `test_bff_state_filters_match_the_backend`, `test_bff_backend_path_parity`, `test_case_action_callers`, `test_qa_screen_manifest`, `test_monthly_budget_accounting`, `test_e2e_kit_liveness_guard`, `test_write_envelope_parity`).
- 이 커밋 시점의 알려진 불일치: 구 표면을 여는 e2e spec(`owner-approval`, `staff-flow`, `phase2-surfaces`, `readable-surfaces`)은 GS-5 에서 고치므로 Playwright 로 돌리면 실패합니다(실행하지 않음).
- 환경: `next typegen` 후 `web/next-env.d.ts` 를 HEAD 로 복원, `web/.next/dev/types/validator.ts` 삭제.

### GS-2. IncidentOwnerSurface 계열
- 상태: 완료, 커밋 a24aa16e
- 지운 것: `web/components/IncidentOwnerSurface.tsx`(138줄), `web/lib/incident-types.ts`, `incident-types.test.ts`(it 1개), `surfaces.ts` 의 `incidents` 키. `surface-render.ts`, `[surface]/page.tsx`, `surface-hub.ts`(ops 탭)에서 해당 분기와 항목을 뺐습니다.
- 고친 센서: `surfaces.test.ts`(`REMOVED_SURFACE_KEYS` 에 `incidents`, `LEGACY_ONLY` 에서 `IncidentOwnerSurface.tsx` 제거), `test/harness/test_bff_state_filters_match_the_backend.py`(`INCIDENT_STATES` 세 번째 사본 대조 한 쌍, 경로 상수, docstring 문단 삭제. 대조 쌍은 5개에서 4개이고 BFF 와 백엔드 enum 대조는 그대로).
- RED: `incidents` 가 레지스트리에 남아 있어 '되돌아오지 않는다'가 실패하는 것을 확인한 뒤 지웠습니다.
- 남긴 것: `web/app/api/incidents/route.ts` 의 GET 핸들러는 호출처가 사라졌지만 같은 파일의 POST(`StaffIncidentIntake`)가 있고 명세가 선택으로 둔 항목이라 지우지 않았습니다. 후속 점검 항목입니다.
- 실행: typecheck 통과, lint 오류 0 경고 33, vitest 12개 파일 158개 통과(`font-subset` 포함, 이번에는 서브셋 재생성이 필요 없었음), `node --test` 6개 통과, 바뀐 센서 `ruff check`, `ruff format --check`, mypy 통과, pytest 4개 파일 133개 통과.

### GS-3. LiveFeatureSurface 6개 키와 policies, BFF 4개
- 상태: 완료, 커밋 87a26ac7
- 지운 키 7개: `schedule`(새 셸 `/ops/schedule`), `margin`(`/store/margin`), `grants`(`/store/grants`), `orders`(`/store/inventory`), `reviews`(`/store/inquiries`), `campaigns`(`/store/campaigns`), `policies`(`/settings/policy`). 라이브 화면 여섯(`labor`, `monitoring`, `forecast`, `franchise`, `social`, `location`)은 `DeepSurfaceLinks` 가 링크하므로 남겼습니다.
- 지운 BFF 4개: `app/api/grants/matches/route.ts`, `growth/campaign-opportunities/route.ts`(목록만. 하위 `[opportunityId]/plans` 는 `CampaignPlanForm` 이 부르므로 남김), `inventory/status/route.ts`, `finance/margins/route.ts`. 호출처는 `LiveFeatureSurface` 뿐이었습니다.
- 백엔드 고아 여부: `GET /v1/grants/matches`, `/v1/growth/campaign-opportunities`, `/v1/inventory/status`, `/v1/finance/margins` 는 새 셸 화면이 `web/lib/feature-screens.ts` 의 upstream 으로 서버에서 직접 읽으므로 고아가 아닙니다.
- 줄인 것: `live-feature-types.ts` 에서 여섯 키의 파서 분기, `DossierView` 와 `parseDossier`, `LiveSurfaceKey`·`LIVE_FEATURE_FETCHABLE` 의 여섯 항목(이제 `LIVE_FEATURE_FETCHABLE` 은 여섯 키). `LiveFeatureSurface.tsx` 에서 여섯 키의 endpoint 분기, `weekRange`, `contextLabel`, `dateControl`, 준비실(dossier) 상태와 `loadDossier`. 날짜 입력은 `labor` 의 '급여 월'만 남았습니다.
- 바꾼 것: `LiveFeatureSurface.endpoint` 의 마지막 catch-all(캠페인 BFF 로 떨어지던 줄)을 없애고 `never` 로 전수를 타입이 강제하게 했습니다(매핑이 없으면 컴파일 오류). `DelegationPolicySurface` 컴포넌트는 새 셸 `/settings/policy` 가 계속 쓰므로 건드리지 않았습니다(등급 5).
- 고친 센서: `surfaces.test.ts`(걷어낸 키 일곱을 더하고 남은 키가 정확히 여덟임을 못박음, RED 확인), `live-feature-types.test.ts`(일곱 화면 정규화 시험을 `labor` 하나로 줄이고 준비실 수동 제출 경계와 `orders` prototype drift 거절 시험은 파서와 함께 지움), `deep-surfaces.test.ts`(임계값과 `productRoutes`), `test_inventory_write_callers.py`(양성 대조를 `/api/stores` 로 바꿈).
- 실행: typecheck 통과, lint 오류 0 경고 33, vitest 17개 파일 185개 통과, `node --test` 6개 통과, pytest 7개 파일 151개 통과, 바뀐 센서 `ruff check`, `ruff format --check` 통과.

### GS-4. 레지스트리 정리와 남은 센서
- 상태: 완료, 커밋 b1431954
- 명세의 레지스트리 정리(`surfaces.ts` 키, `surface-hub.ts` 탭 표, 센서 임계값)는 단계마다 시험이 깨지지 않도록 GS-1~GS-3 에서 이미 했습니다. 이 커밋은 `[surface]/page.tsx` 와 `surface-hub.ts` 의 주석을 최종 상태(8개 키: 라이브 여섯과 `owner`, `hq`)에 맞춘 것뿐입니다.
- 명세와 다르게 한 곳: `surfaces.test.ts` 의 양성 대조 샘플을 `/labor` 로 바꾸지 않고 `href="/approvals"` 를 남겼습니다. `approvals` 가 이제 `REMOVED_SURFACE_KEYS` 에 있으므로, 이 샘플이 걷어낸 키도 누수 검사가 계속 본다는 것을 직접 확인하는 대조가 됩니다.
- 실행: typecheck 통과, lint 오류 0 경고 33, vitest 11개 파일 116개, `node --test` 6개, pytest 7개 파일 151개 통과.

### GS-5. e2e spec 7개, fixture, e2e/SSOT.md
- 상태: 완료, 커밋 c69f9b2c (Playwright 는 실행하지 않았고 `typecheck:e2e` 와 `playwright test --list` 로 수집만 확인했습니다. 57개 시험 수집)
- 삭제: `e2e/tests/staff-flow.spec.ts`(it 2개, 레일 규칙은 `shell-narrow.spec.ts` 가 같은 `.pos-rail` 로 지킴), `owner-approval.spec.ts`(it 4개, `/owner` 부분은 `owner-briefing.spec.ts` 와 중복, 승인 부분은 `owner-approval-shell.spec.ts` 가 같은 보증을 가짐).
- 줄여서 유지: `capability-flows.spec.ts`(`/labor` 구간만), `phase2-surfaces.spec.ts`(목록 시험 여섯 화면만. `/orders` 단언은 vitest 로, 모델 비용 칸은 vitest 와 `test_monthly_budget_accounting` 으로 옮김), `readable-surfaces.spec.ts`(`SURFACES` 에서 구 키 16개 주소를 뺌. 남기면 404 라서 `checked > 5` 양성 대조에서 실패).
- 문서: `e2e/SSOT.md` 표, `e2e/specs/{mon-02-margin, mon-03-grant-hunter, peo-01-scheduler, owner-briefing}.md` 의 시작 경로와 이동 경로를 새 셸 주소로 바꿨습니다.
- 사라졌고 새 셸에서 e2e 로 따로 지켜지지 않는 단언(소유자 확인 필요): `/schedule` 의 '초안 채택·확정·직원 연락은 별도 승인 계약 없이 실행하지 않습니다.' 문장, `/grants` 의 '외부 제출 버튼은 제공하지 않습니다'와 '제출' 버튼 부재. 새 `/store/grants` 는 같은 뜻('접수는 점주가 직접 하셔야 합니다. 이 화면은 대신 제출하지 않습니다.')을 화면에 적지만 e2e 단언은 없습니다.
- 실행: typecheck 통과(web, archive/mobile, e2e), pytest `test_e2e_kit_liveness_guard`, `test_qa_screen_manifest` 3개 통과.

### GS-5 이후 발견한 센서 결함 2건 (마지막 확인 중 드러남)
- 상태: 둘 다 고침, 커밋 547902b1, 72600dd2
- `test/unit/test_live_e2e_harness_contract.py::test_the_screen_sweep_watches_phrases_that_still_exist_in_the_product` 가 빨갰습니다. 원인은 `e2e/live/tests/13-screen-sweep.spec.ts` 의 `/store/incidents` 항목이 삭제한 `IncidentOwnerSurface` 의 문구('사건 현황을 불러오지 못했습니다…')의 부재를 단언한 것입니다. `/store/incidents` 는 범용 `FeatureScreenShell` 이라 그 문구를 그린 적이 없으므로 단언은 삭제 전에도 항상 참이었고, 파이썬 센서는 구 컴포넌트가 문자열을 들고 있어서 초록이었을 뿐입니다. `absent: []` 로 바꿨습니다(같은 셸의 `/store/inquiries` 와 같은 형태이고, 상류 실패 시 보이는 '일시적인 오류입니다.'는 모든 화면에서 이미 0건을 단언합니다). 명세에 없던 파일입니다. `e2e/live` 는 실 PG 가 필요해 실행하지 않았습니다.
- `web/lib/role-label.test.ts` '역할 표는 `role-label.ts` 에만 있다' 가 빨갰습니다. P2 에서 `ApprovalQueue.tsx` 에 둔 `PROPOSAL_TARGET` 이 `{ owner: '…', staff: '…' }` 모양이라 두 번째 역할 표로 읽힌 것입니다. P2 때 이 센서를 돌리지 않았던 제 누락입니다. 센서를 고치거나 면제를 등재하지 않고, PLAN_60 P6.2 가 같은 충돌에서 쓴 방식대로 표의 모양을 `[키, 라벨]` 쌍의 `ReadonlyMap` 으로 바꿨습니다. 조회 결과는 같습니다(`ApprovalQueue.target.test.tsx` 25개가 그려진 결과로 확인).
- 같은 종류의 누락을 막으려고, 소스를 읽는 파이썬 센서 55개 파일 549건을 한 번에 돌렸습니다. 548건 통과, 1건 실패(아래 기준선 실패). 이 전수 실행은 단계마다 하지 않았고 마지막에 한 번만 했습니다. 단계마다 돌렸다면 두 결함을 해당 단계에서 잡았을 것입니다.

### GS-6. 문서와 계획서 각주 (4.6 롤백 표 덧붙임 포함)
- 상태: 완료, 커밋 1145c302
- 롤백 표 덧붙임(4.6): `docs/plans/PLAN_60_production_transition.md` 의 P6 행('내비 등록 제거' 절차, 2002행 부근) 끝에 '(2026-10-07 PLAN_70 Phase 2 GS에서 구 [surface] 표면 16개 키를 제거했다. P6이 승격한 화면 여섯(…)은 남아 있으므로 이 절차는 그대로 성립한다)'를 덧붙였습니다. 원문은 지우지 않았습니다.
- `docs/plans/PLAN_49_mypaiso_frontend.md`: 섀도잉 결함 절 끝(`전체 E2E: 31/31 GREEN` 뒤)에 PLAN_70 개정 문단을 두었습니다. 4.6 이 지목한 `:1180` 은 표가 아니라 그 절의 서술이라 절 끝에 문단으로 덧붙였습니다. 같은 문서의 '`SurfaceClient` 를 버린다' 표 행(`:278`)에는 삭제 사실을 괄호로 덧붙였습니다.
- PLAN_60 각주: P6.2('22장을 제품 셸로 옮겼다')와 P6.5('22장 전부 매번 열린다') 머리 줄 바로 아래에 2026-10-07 각주를 달았습니다.
- 계약 문장 옆 개정 문단(P2-Q5): `docs/specs/TECH_SPEC.md` §9.1 컴포넌트 목록, `docs/specs/SPEC_화면_배선.md` §5.2(구 표면 키 예시)에 '> **2026-10-07 PLAN_70 개정.**' 문단을 두었습니다. `PLAN_47_app_delivery.md` 에는 0.2 절 끝에 같은 문단을 두었습니다.
- 등급 3 접미 규칙: `PLAN_50`(`IncidentOwnerSurface`), `PLAN_61`(`api/dashboard/route.ts:68`, `SurfaceClient.tsx:186`·`:240`), `PLAN_68B`(`live-feature-onboarding.test.ts`)에 '(PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)' 접미를 붙였고, `PLAN_55` 표 셀에는 삭제 사실을 괄호로 덧붙였습니다.
- `docs/agents/e2e-control.md:111`: '표면 20장'이 2026-08-23 당시 값이고 지금 `SURFACES` 목록은 39장이라고 적었습니다(명세의 '8장 안팎'은 실측과 달랐습니다. 목록이 그 사이 제품 화면으로 늘었습니다). '약 17초'는 다시 재지 않았습니다.
- `docs/operations/REMAINING_WORK_20260906.md`: `[web-wire-7]` 항목 아래에 처리 줄 하나를 덧붙였습니다. 체크박스는 PLAN_70 소유자가 확인한 뒤 바꾸도록 그대로 두었습니다. `668-669`, `927` 의 `isDraftTerms` 인용은 W4 가 이미 고쳐 두어서 손대지 않았습니다.
- `e2e/specs/login.md`: 보호 페이지 예시를 `/schedule` 에서 `/ops/schedule` 로 바꿨습니다.
- 고치지 않은 것: `AGENTS.md:98`('`/agent-ops`·`/store-onboarding` 으로 옮겼다')는 두 키가 삭제돼 낡았지만 라우터 파일이라 PLAN_70 소유자 승인 뒤에 고쳐야 합니다. `docs/qa/surface-coverage.json` 은 지운 키 24개 목록과 방문 경로를 담은 스냅샷이고 plan68 증거 freeze 가 해시로 고정하고 있어 건드리지 않았습니다.
- 실행: 문서 편집은 줄 단위 추가가 대부분이고 `git diff --stat` 로 12개 파일 20줄 추가 9줄 삭제(바뀐 줄은 모두 덧붙임 접미)를 확인했습니다.

## 롤백 표 덧붙임 (4.6)
- `PLAN_60` P6 행: 덧붙임 완료(GS-6). 원문 삭제 없음.
- `PLAN_49` 섀도잉 절: 덧붙임 완료(GS-6). 원문 삭제 없음.

## 최종 확인
- 상태: 완료. 브랜치 `codex/plan70-agent-manager`, 마지막 커밋 72600dd2.
- 이 실행의 커밋(순서대로): d365c41f(P1), 25228177(P2), 8a42cea3(P3), 18044ffd(P4), 14c640b9(GS-1), a24aa16e(GS-2), 87a26ac7(GS-3), b1431954(GS-4), c69f9b2c(GS-5), 547902b1(sweep 후속), 1145c302(GS-6), 72600dd2(P2 후속). 사이사이 파이썬 담당 에이전트의 커밋이 끼어 있습니다.
- 레지스트리 최종 상태: `web/lib/surfaces.ts` 키 8개(`owner`, `hq`, `labor`, `monitoring`, `forecast`, `franchise`, `social`, `location`). 지운 키 16개는 `surfaces.test.ts` 의 `REMOVED_SURFACE_KEYS` 가 되돌아오지 않게 지키고, 새 셸이 그 키로 다시 링크하지 않는 누수 검사도 걷어낸 키를 함께 봅니다. `ManagerBriefingSurface`(owner, hq)와 라이브 화면 여섯은 남겼습니다.
- 마지막 실행 결과:
  - `pnpm run typecheck`(web, archive/mobile, e2e) 통과
  - `pnpm --dir web lint` 오류 0, 경고 33(한도 35)
  - `pnpm --dir web exec vitest run` 전체: 264개 파일 통과, 3개 skip, 3338개 시험 통과, 6개 skip
  - `node --test web/lib/e2e-mock.test.mjs` 6개 통과
  - 소스를 읽는 파이썬 센서 55개 파일 549건 중 548건 통과
- 실행하지 않은 것: Playwright(웹 e2e 와 `e2e/live`), PG 시험, `pnpm run verify`, `pnpm --dir web build`(`.next` 오염 위험을 피함. 라우트 타입은 `next typegen` 을 거친 typecheck 가 확인).
- 기준선 실패(이 묶음과 무관): `test/harness/test_tracked_binary_assets_stay_bounded.py` 가 추적 이진 자산 25.34MB 로 상한 25.0MB 를 넘어 실패합니다. 이 묶음의 폰트 서브셋 재생성은 오히려 744바이트를 줄였습니다. 첫 전체 vitest 에서 `StaffSchedule.acknowledgement.test.tsx` 첫 시험이 한 번 실패했으나 typecheck·lint 와 동시에 돌린 CPU 경합 탓이고, 단독 실행과 두 번째 전체 실행에서 통과했습니다.

## 남은 문제와 사람이 볼 것
1. `AGENTS.md:98` 한 문장 갱신(PLAN_70 소유자 승인 필요).
2. `REMAINING_WORK_20260906.md` 의 `[web-wire-7]` 체크박스는 소유자가 확인한 뒤 바꿔야 합니다.
3. 사라진 보증(대응 시험 없음): 구 동의 UI 흐름 4개('구 프로토타입 전용 동의를 null 이벤트로 철회', '재동의', '조회 실패 시 신규 동의 차단', '충돌 시 재조회'), `/schedule` 의 자동 실행 금지 문장, `/grants` 의 외부 제출 금지 e2e 단언.
4. `web/app/api/incidents/route.ts` 의 GET 핸들러는 호출처가 없지만 같은 파일에 POST 가 있어 지우지 않았습니다(후속 점검).
5. `globals.css` 의 RunInspector 계열 규칙 11개와 `.dossier-room` 은 소스에서 쓰는 곳이 0건입니다(`style-classes` 가 CSS 방향만 봐서 깨지지 않음). 선택 후속입니다. 전체 훑기에서는 25개 클래스가 비소스 참조 0건으로 나왔고, 그중 12개가 이 묶음에서 지운 컴포넌트가 쓰던 것입니다.
6. `/settings/policy` 의 모델 비용 카드는 서버 로더가 상류를 직접 부르므로 e2e mock 에서는 `집계 없음` 으로 보입니다(서버측 mock 훅이 없음). 값이 화면에 닿는 것은 vitest 와 파이썬 센서가 지킵니다.
7. 커밋 꼬리말: 지시문은 `Claude Opus 5.5` 였으나 실제 모델은 Sonnet 5.5 라서 앞 W 묶음 선례대로 `Co-Authored-By: Claude Sonnet 5.5` 를 썼습니다.
8. 중간 커밋 GS-1~GS-4 에서는 구 표면을 여는 e2e spec 이 GS-5 전까지 맞지 않습니다(Playwright 를 돌리면 실패). 단계별로 되돌리려면 GS-5 까지 함께 되돌려야 합니다.
9. 제 실수 한 건: sweep 후속 커밋의 첫 시도에서 `git commit -m` 만 써서 파이썬 담당 에이전트가 스테이징해 둔 삭제 10개 파일(`src/application/notify_boundary.py` 등)이 함께 커밋됐습니다. 바로 `git reset --soft HEAD~1` 로 되돌리고(HEAD 가 움직이지 않았음을 확인) `git commit --only -- <경로>` 로 다시 커밋했습니다. 그 10개 삭제는 스테이징 상태 그대로 남아 있고 작업 트리는 건드리지 않았습니다. 이전 커밋들은 모두 명시한 경로만 담았음을 `git show --name-only` 로 다시 확인했습니다.
10. `TECH_SPEC.md` 의 'web/, 106 파일' 수치는 고치지 않았습니다(이 묶음 범위 밖의 오래된 수치).
