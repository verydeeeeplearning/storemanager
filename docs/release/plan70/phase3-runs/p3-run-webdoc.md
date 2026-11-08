> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN_70 Phase 3 웹·문서·설정 묶음 실행 결과

작업일: 2026-10-08. 담당: 웹·문서·설정 묶음. PG 시험과 Playwright e2e는 실행하지 않습니다.

커밋 첨부 줄은 시스템 지침의 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`를 썼습니다(공통 지침 파일은 Opus 5.5로 적었지만, 이 브랜치의 앞선 커밋이 모두 Sonnet 5.5 줄을 쓰고 이 세션의 모델도 Sonnet 5.5입니다).

## 1. D-36 + Q-MA-1 직원 더보기 거짓 '준비 중' 표시 삭제

커밋: `e740a712` (fix(plan70): D-36 ...)

RED 시험: `web/lib/staff-nav.test.ts`의 `staffPending` 단언 2개를 지우고 새 시험 3개로 바꿨습니다.
- 시험 1: '준비 중'이라고 적힌 코드 줄(주석 제외)이 이미 만들어진 기능의 이름(근무표 등 링크 라벨, '공석 지원', '지원·철회')을 담지 않는다.
- 시험 2(대조): 위 검사가 거짓 문구는 잡고 참인 문구는 놓아 준다.
- 시험 3(특성화): 공석 응답 흐름의 파일 3개와 BFF 3종(`responses`, `withdrawals`, `objections`), 근무표의 `/work/vacancies/` 링크가 실재한다.

실패 확인 출력(수정 전): `8 tests | 1 failed`. 시험 1이 `lib/staff-nav.ts: 이미 만들어진 기능을 "준비 중" 이라고 적었다`로 실패했고, 검출된 줄은 `reason: '지원·철회 기능은 준비 중입니다. 지금은 점주나 매장 관리자에게 알려 주세요.',`였습니다. 시험 2는 통과했습니다. 시험 3은 `StaffAvailabilityReply.tsx`를 잠시 옮기는 변이로 빨개졌고 되돌렸습니다.

수정한 `파일:줄`:
- `web/lib/staff-nav.ts`: `StaffPendingItem`, `staffPending` 삭제, `staffMoreLinks` 머리 주석과 근무표 항목 주석 수정. 근무표 설명 문구는 바꾸지 않았습니다.
- `web/app/work/more/page.tsx`: '준비 중' 절, `PendingWiring`/`staffPending` import, 낡은 주석 삭제 및 수정.
- `web/components/PendingWiring.tsx`: 삭제.
- `web/app/globals.css:1087`: `.pending-wiring[data-pending='true']` 규칙 삭제, 머리 주석 수정. `.pending-wiring` 실선 기본 규칙과 하위 클래스는 60여 화면이 쓰므로 남겼습니다.
- `web/lib/design-tokens.test.ts`: 점선 시험 3개와 `jsxUsersOf`, `readdirSync` import 삭제. `.pending-wiring` 실선 시험과 `NoStoreYet` 점선 표시 없음 시험은 남겼습니다. 점선 머리 주석을 해당 `describe` 위로 옮기고 현재 상태로 고쳤습니다.
- `web/components/NoStoreYet.tsx`: 삭제된 컴포넌트를 가리키던 주석 수정.
- `e2e/tests/staff-attendance.spec.ts:98-114`: 거짓 문구를 단언하던 시험을 '준비 중 목록이 없고 근무표가 링크로 닿는다'로 교체.
- `docs/specs/SPEC_화면_배선.md` 2곳(`:189`, `:660` 아래), `docs/operations/REMAINING_WORK_20260906.md`(web-wire-8 항목 끝)에 개정 문단. RW 체크박스는 바꾸지 않았습니다.

줄 끝: CRLF 파일(`more/page.tsx`, `globals.css`, `design-tokens.test.ts`, SPEC, RW)은 바이트 단위로 고쳤고 `git diff --stat`가 예상 줄 수와 같았습니다.

실행한 명령과 결과:
- `pnpm --dir web exec vitest run lib/staff-nav.test.ts lib/design-tokens.test.ts lib/settings-nav.test.ts components/StaffSchedule.vacancy.test.tsx`: 4 files, 71 passed.
- `globals.css`를 읽는 나머지 8개 vitest 파일: 117 passed. 파일 시스템을 훑는 19개 vitest 파일: 176 passed. `lib/hq02-navigation.test.ts`: 4 passed.
- `pnpm --dir web typecheck`, `pnpm run typecheck:e2e`: 통과. `pnpm --dir web lint`: 오류 0, 경고 33(상한 35).
- `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/harness/test_memory_citations_resolve.py test/harness/test_plans_are_registered.py test/harness/test_entry_points_cite_paths_that_exist.py test/harness/test_testing_md_paths_exist.py`: 26 passed.

영향받는 e2e spec(실행하지 않음): `e2e/tests/staff-attendance.spec.ts`의 '더보기에 "준비 중" 목록이 없고 만든 화면은 링크로 닿는다 [F3a]'. 같은 파일의 그 외 시험은 바뀌지 않았습니다.

## 2. D-42 승급 화면 문구

커밋: `45ededc8` (fix(plan70): D-42 ...)

RED 시험: `web/lib/promotions.test.ts`를 먼저 고쳤습니다. (1) 경계를 넘는 승급 문장은 '맡기는 쪽을 고릅니다'와 '확신이 낮을 때'를 담는다, (2) 어떤 승급 문장도 효력 표현(맡깁니다, 넓어집니다, 켜져, 켠 뒤 등)을 담지 않는다, (3) 위 정규식이 거짓 문장을 잡는 대조, (4) `RECORD_ONLY_NOTE`가 '기록만'과 '바뀌지 않습니다'를 말하고 레벨 숫자·내부 이름이 없다.

실패 확인 출력(수정 전): `16 tests | 3 failed`. `expected '점검 판단을 매번 확인하지 않고 에이전트에게 맡깁니다. 확신이 낮으…' to contain '맡기는 쪽을 고릅니다'`, `expected '점검 은 계속 매번 확인합니다. 에이전트가 할 수 있는 범위만 넓어…' not to match /맡깁니다|맡겨집니다|넓어집니다|…/`, `RECORD_ONLY_NOTE` 미정의(`undefined and string`). 대조와 경계 아래 문장 시험 13개는 통과했습니다.

수정한 `파일:줄`:
- `web/lib/promotions.ts`: 머리 설명(`autonomy_state`를 읽는 코드가 없고 `PolicySnapshot`에 `autonomy_level`이 없어 판정 자율도는 항상 L3), `SELF_JUDGING_FROM` 주석, `promotionSentence` 세 갈래(일이 벌어졌다고 말하지 않고 고르는 것만 말함), `REVERSIBLE_NOTE` 삭제와 `RECORD_ONLY_NOTE` 신설.
- `web/components/PromotionReview.tsx`: 기다리는 행과 '지금까지 정한 것' 카드에 `RECORD_ONLY_NOTE`를 보입니다.
- `web/app/promotions/page.tsx`: 부제를 '맡길지 계속 확인할지 기록합니다'로 바꿨습니다.
- `web/lib/manager-bff.ts:518-521`, `web/app/api/promotions/[proposalId]/decision/route.ts:8-12`: '승인하면 L3을 넘어 사람 확인이 빠진다'는 주석을 사실로 고쳤습니다.
- `e2e/tests/promotions.spec.ts`: 문구 단언을 새 문구로 바꿨습니다('맡기는 쪽을 고릅니다', '기록만 됩니다', '되돌릴 수 있습니다' 부재).

판단 기록:
- 승인은 `model_versions`의 후보 버전 전환도 함께 일으키므로(`eval_promotion.py:1630-1665`) '아무것도 바뀌지 않는다'고 쓰지 않고 '에이전트가 사람 확인 없이 판단하는 범위(자율도)'로 범위를 좁혀 적었습니다.
- '켠 뒤에도 되돌릴 수 있다'는 안심 문구는 켜지는 것이 없고 점주가 쓸 수 있는 되돌리기 화면도 없어서 뺐습니다. PLAN_61 P8.4가 '되돌릴 수 있다고 먼저 말한다'를 요구했다면 그 요구는 이 결정으로 바뀐 것이므로 계획서 소유자가 확인해야 합니다.
- 버튼 이름('맡길게요', '계속 확인할게요'), 제목, 운영 메뉴 링크는 점주의 선택 표현이라 그대로 두었습니다.

실행한 명령과 결과:
- `pnpm --dir web exec vitest run lib/promotions.test.ts lib/write-action.test.ts lib/no-jargon.test.ts lib/style-classes.test.ts lib/live-region.test.ts`: 5 files, 120 passed.
- `pnpm --dir web typecheck`, `pnpm run typecheck:e2e`: 통과. `pnpm --dir web lint`: 오류 0, 경고 33.
- `pytest test/harness/test_promotion_surface_is_ungated.py`: 통과.
- 이 시점에 `test/harness/test_memory_citations_resolve.py` 2건이 실패했습니다(`register-is-not-falsifiable: 색인 7 / 실제 8`). 원인은 다른 담당이 `test/harness/test_declared_surface_has_a_runtime_path.py`에 새 인용을 더한 미커밋 변경이며, 내 변경은 `[[슬러그]]` 인용을 더하거나 지우지 않았습니다(`git diff`로 확인).

영향받는 e2e spec(실행하지 않음): `e2e/tests/promotions.spec.ts`의 첫 시험('기다리는 승급이 무엇을 바꾸는지 한 문장으로 말한다')과 셋째 시험('지금은 선택이 기록만 된다고 먼저 말한다').

남은 문제(내 범위 밖):
- `web/lib/write-action.ts:143-151`의 `autonomy` 주체('맡기는 범위가 바뀌었습니다', '자율도 조절 기능이 아직 열리지 않았습니다')와 주석 '권한 위임이다'는 오류 상황 문구라 보고서 기재 위치가 아니어서 건드리지 않았습니다.
- `src/infrastructure/composition/parts.py:2788`의 '필드가 없어 항상 기본값' 명시, `autonomy_state` 읽기 0건 센서, `docs/release/plan70/dead-code-inventory-20261007.md:697`의 '정책 스냅샷에서 온다' 정정은 Python·센서·문서 담당의 몫입니다.

## 3. D-37 ASSISTANT_CONVERSATION 플래그 목록

커밋: `a9b4ca85` (fix(plan70): D-37 ...)

RED 시험: `test/unit/deploy/test_plan40_flag_deploy_wiring.py`에 4개를 더했습니다. 이름 사전의 모든 기능은 운영 자세(`production.env.example`의 목록)에 있거나 `_CLOSED_IN_PRODUCTION`에 이유와 함께 등재돼 있어야 합니다. 나머지 셋은 등재가 낡지 않았는지, 등재 사유의 표지 문장(`G68-PILOT`이 `feature_flags.py`에 남아 있음)이 서 있는지, 위 검사가 공허하지 않은지(대조)입니다. `AGENT_MANAGER_CONVERSATION`은 기존 이유를 등재했습니다. 기존 센서는 예시가 적은 이름만 왕복해서 빠진 이름을 잡지 못했습니다.

실패 확인 출력(수정 전): `1 failed, 20 passed`, `AssertionError: 운영 자세에도 닫음 등재에도 없는 기능: ['ASSISTANT_CONVERSATION']`.

수정:
- `deploy/gcp/production.env.example:25`: 목록에 `ASSISTANT_CONVERSATION`을 더하고 켠 사실과 사람이 확인할 것을 영문 주석으로 적었습니다(이 파일의 기존 주석이 영문).
- `.env.example:16` 위: '운영에서 켠다(2026-10-08 PLAN_70 결정 D-37). 켜기 전에 모델 비용 상한과 질문 문장의 개인정보 처리 확인 필요, GitHub production 변수 등록은 사람이 한다' 주석 3줄.
- GitHub `production` 환경 변수 `PLAN40_ENABLED_FEATURE_FLAGS`는 건드리지 않았습니다. 값 등록은 사람이 해야 합니다.

실행한 명령과 결과:
- `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/unit/deploy/test_plan40_flag_deploy_wiring.py test/unit/deploy/test_gcp_production_bootstrap.py`: 28 passed. `test/unit/api/test_plan40_route_gate_coverage.py`, `test/harness/test_legacy_inventory.py`, `test/security/test_no_secret_files_tracked.py`를 포함한 5개 파일 묶음: 61 passed, 2 skipped, 1 failed. 실패 1건은 `test/harness/test_legacy_inventory.py::test_every_supabase_surface_is_classified`(`src/domain/services/release_gates.py` 미분류)이며 다른 담당이 그 파일과 시험을 고치는 중이라 내 변경과 무관합니다. skip 2건의 사유는 확인하지 않았습니다.
- `ruff check`, `ruff format --check`(변경한 시험), `mypy` 전체(698 파일): 통과.

PG 재실행 필요: 없음.

남은 문제: GitHub `production` 변수에 `ASSISTANT_CONVERSATION`을 포함한 값을 등록하는 것은 사람의 몫입니다. 켜기 전 확인할 것은 운영 모델 키와 예산 상한, 질문 문장이 모델 사업자로 나가는 것에 대한 개인정보 검토입니다. Phase 8 이후 `/manager` 화면과 나머지 화면의 입구가 달라지는 문제는 보고서 선택지 1의 충돌 항목 그대로 남아 있습니다.

## 4. D-35 PLAN_32A·PLAN_61 개정 문단

커밋: `6c0c871f` (docs(plan70): D-35 ...). 문서만 바꿔서 RED 시험은 없습니다.

HEAD에서 다시 확인한 사실(보고서의 줄 번호가 Phase 2 이후 움직여 새로 적었습니다):
- 운영 문서 인입은 `src/infrastructure/composition/runtime.py:3994`가 `parts.build_okf_ingest_vision`(`parts.py:1666`)을 `vision_model_func`로 넘깁니다. 보고서의 `:3989`는 이동했습니다.
- `build_okf_openai_vision`(`parts.py:1752`)은 `src` 호출처가 없고 `deploy/local/ingest-worker/smoke_vision.py:44`와 시험만 부릅니다(보고서는 스크립트 호출이 없다고 적었으나 이 smoke 스크립트가 부릅니다).
- `build_vision_gateway`(`parts.py:3079`)는 `src` 호출 0건, `VisionDriver(`를 `src`에서 만드는 곳 0건입니다.
- `test/harness/test_vision_driver_carries_no_image.py`는 없고 `test/unit/drivers/test_vision_driver_carries_the_image.py`가 대체했습니다.

수정(원문은 지우지 않았습니다):
- `docs/plans/PLAN_32A_ingest_quality_agnostic.md`: 144행 아래에 개정 하위 항목 1개. 인입용 vision은 점검 사진 판정과 별개이며 유지한다고 적었습니다.
- `docs/plans/PLAN_61_workflow_engine.md`: 9.4a 블록 뒤(9.5 앞)에 개정 인용 문단 1개. 운영 조립이 없다는 사실과 사용자 결정 D-23(점검 사진은 사람이 판정, AI 판독 사슬은 PLAN_70 Phase 3에서 삭제 예정)을 적었습니다. 삭제가 끝나면 9.4, 9.4a의 사진 항목을 '(PLAN_70 Phase 3에서 제거)'로 고치라고 남겼습니다.

줄 끝: PLAN_32A는 LF, PLAN_61은 CRLF로 바이트 단위로 고쳤고 `git diff --stat`은 각각 +1, +3줄이었습니다.

실행한 명령과 결과: 문서 4개 시험(`test_memory_citations_resolve`, `test_plans_are_registered`, `test_entry_points_cite_paths_that_exist`, `test_testing_md_paths_exist`)은 22 passed, 4 failed. 실패 4건은 다른 담당의 미커밋 작업 때문입니다(`test_declared_surface_has_a_runtime_path.py`의 새 `register-is-not-falsifiable` 인용으로 색인 7/8 불일치, 다른 담당이 지운 시험 파일 9개를 `TESTING.md`가 아직 가리킴). 내 변경은 `[[슬러그]]` 인용을 더하거나 지우지 않았습니다.

남은 문제: D-23 삭제를 하는 담당이 삭제 커밋에서 PLAN_61 9.4, 9.4a와 이 개정 문단을 함께 고쳐야 합니다. 이 개정 문단은 그 시점까지만 참입니다.

## 5. Q-MA-2 scripts/README.md 표시

커밋: `961d261c` (docs(plan70): Q-MA-2 ...). 문서만 바꿔서 RED 시험은 없습니다.

확인: `scripts/README.md`는 이미 `run_recurring_billing.py`를 '이미지에 실리지만 실행 Job이 없다(Scheduler 배포 전, ...)'로 표시했습니다(D-48, D-50 커밋 `027aff9c`). 그러나 2026-10-08 결정(Job 설계는 PLAN_66 후속)은 없어서 두 곳에 덧붙였습니다: 표의 소비자 칸 끝(36행)과 표 아래 경고 문단의 `run_recurring_billing.py` 설명 끝(140행). `deploy/api/Dockerfile`은 고치지 않았습니다. `scripts/README.md`를 읽는 시험은 없습니다(`git grep` 확인). 문서 4개 시험은 직전 항목과 같은 결과(22 passed, 다른 담당 때문에 4 failed)입니다.

## 6. 이진 자산 상한 25MB에서 30MB

커밋: `287abf8b` (test(plan70): 추적 이진 자산의 합계 상한을 25MB에서 30MB로 ...)

RED: 상한을 올리기 전에 `test/harness/test_tracked_binary_assets_stay_bounded.py`를 실행했습니다. `AssertionError: 추적 이진 자산이 25.34MB 로 상한 25.0MB 를 넘었다 (파일 149개)`, `1 failed, 3 passed`.

직접 다시 잰 결과: 센서가 만들어진 커밋 `7de79726`(2026-09-05)의 추적 트리와 HEAD를 `git ls-tree -r -l`로 비교했습니다. 71개 20.14MB가 149개 25.34MB가 되었습니다.
- 늘어남 103개 11.56MB: `docs/research/assets` 27개 5.01MB, `docs/release/plan68` 증거 화면 75개 4.74MB, `docs/design/assets` 1개 1.81MB. 지시문의 수치와 일치합니다.
- 줄어듦 25개 6.36MB: `제거된 고객 자료`. 지시문에 없던 항목입니다. 이것을 빼야 순증가 5.2MB(= 25.34 - 20.14)가 맞습니다.
- 폰트 서브셋 2개는 크기가 약간 바뀌었습니다(합계에 영향이 없는 수준).
- 새 상한 30MB는 현재값에 약 4.7MB 여유를 줍니다. 단일 파일 상한 4MB는 그대로이고 현재 최대는 2.88MB입니다.

수정: `_TOTAL_CEILING_MB`를 25.0에서 30.0으로 올렸습니다. 센서 머리말에 '상한을 올린 이력' 절(위 표와 사용자 결정 2026-10-08, 파일은 지우지 않음)을 넣었고, 상수 위 주석에 2026-10-08 실측을 적었습니다. 커밋 메시지에도 같은 내역을 적었습니다. 센서 로직은 바꾸지 않았습니다.

실행한 명령과 결과: 올린 뒤 같은 시험 4 passed. `ruff check`, `ruff format --check` 통과(처음에 E501 2건이 나와 줄을 나눠 고쳤습니다).

참고: 커밋 메시지의 '줄어든 것' 항목 끝 괄호('이 센서가 상한을 올릴 때 근거로 삼는 정리')는 부정확한 표현입니다. 사실은 `제거된 고객 자료` 25개가 추적에서 빠졌다는 뜻입니다. 이미 만든 커밋이라 고치지 않았습니다.

## 영향받는 e2e spec (실행하지 않음)

- `e2e/tests/staff-attendance.spec.ts`: '🔒 더보기에 "준비 중" 목록이 없고 만든 화면은 링크로 닿는다 [F3a]'(D-36).
- `e2e/tests/promotions.spec.ts`: '기다리는 승급이 무엇을 바꾸는지 한 문장으로 말한다', '🔴 지금은 선택이 기록만 된다고 먼저 말한다'(D-42).

## PG 재실행 필요

없음. 이 묶음은 PG 시험을 건드리지 않았습니다.

## 계획서에 반영할 내용

- D-36, Q-MA-1: 해소(`e740a712`). `staffPending`, `PendingWiring`, 점선 규칙, 관련 시험을 지웠습니다. 3.0 표에서 '해소'로 옮길 수 있습니다.
- D-42 화면 문구: 해소(`45ededc8`). 센서(`autonomy_state` 읽기 0건 고정, `_autonomy_for` 항상 L3 특성 시험)와 `parts.py` 주석, `dead-code-inventory-20261007.md:697` 정정은 다른 담당 몫으로 남아 있습니다. PLAN_61 P8.4가 요구한 '되돌릴 수 있다고 먼저 말한다'는 이 결정으로 문구를 뺐으므로(켜지는 것이 없고 점주용 되돌리기 화면도 없음) PLAN_61 쪽 서술과 PLAN_70 Phase 5(A8)에서 다시 정해야 합니다.
- D-37: 레포 부분 해소(`a9b4ca85`). 남은 일은 사람의 몫입니다. 켜기 전 모델 비용 상한과 질문 문장의 개인정보 처리를 확인하고, GitHub `production` 변수 `PLAN40_ENABLED_FEATURE_FLAGS`에 `ASSISTANT_CONVERSATION`을 포함한 값을 등록해야 합니다. 새 센서(이름 사전의 모든 기능은 운영 자세에 있거나 닫음 등재에 있어야 함)가 생겼으므로 `AGENT_MANAGER_CONVERSATION`을 G68-PILOT에서 켤 때는 `_CLOSED_IN_PRODUCTION`에서 빼야 시험이 통과합니다.
- D-35: 문서 부분 해소(`6c0c871f`). D-23 삭제를 하는 담당이 삭제 커밋에서 PLAN_61 9.4, 9.4a 표시와 이 개정 문단을 함께 고쳐야 합니다.
- Q-MA-2: 해소(`961d261c`). README에 'Job 설계는 PLAN_66 후속' 표시를 더했습니다.
- 기준선(이진 자산 상한): 해소(`287abf8b`). 기준선 실패 목록(PLAN_70 `:239`, `:494`, `:523`)에서 `test_tracked_binary_assets_stay_bounded`를 뺄 수 있습니다.

## 남은 문제

- `test/harness/test_memory_citations_resolve.py` 2건(`test_the_index_counts_match_the_citations`, `test_the_header_totals_match_the_rows`)이 지금 실패합니다. 다른 담당이 `test/harness/test_declared_surface_has_a_runtime_path.py`에 `register-is-not-falsifiable` 인용을 더했는데 `docs/agents/memory-index.md`가 아직 7건(실제 8건)·871건(실제 872건)으로 남아 있기 때문입니다. 이 묶음의 변경과 무관하며, 그 담당이 색인을 고쳐야 합니다. 작업 중간에 `TESTING.md`가 지운 시험 파일 9개를 가리켜 실패하던 2건은 마지막 확인에서 통과했습니다.
- `test/harness/test_legacy_inventory.py::test_every_supabase_surface_is_classified`(`src/domain/services/release_gates.py` 미분류)는 D-37 확인 때 실패했습니다. 다른 담당이 해당 파일과 시험을 고치는 중이었고 이 묶음과 무관합니다. 마지막 확인에서는 실행하지 않았습니다.
- `web/lib/write-action.ts:143-151`의 `autonomy` 주체 오류 문구('맡기는 범위가 바뀌었습니다', '자율도 조절 기능이 아직 열리지 않았습니다')와 '권한 위임이다' 주석은 보고서 기재 위치가 아니어서 건드리지 않았습니다.
- Playwright e2e는 실행하지 않았습니다. 바꾼 e2e spec 2곳은 타입 검사(`pnpm run typecheck:e2e`)만 통과했습니다.
