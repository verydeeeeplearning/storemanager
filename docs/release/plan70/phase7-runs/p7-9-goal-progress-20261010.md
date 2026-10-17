# p7e 보고서 · PLAN_70 7.9 목표 진척(A3)

상태: 구현 완료. 백엔드·웹 시험 통과. Playwright spec은 작성만 했고 실행하지 않았습니다.

작업 트리: `C:/Users/aquap/.codex/worktrees/p71-p7e`, DB: `storeos_p71_p7e`. migration은 사용하지 않았습니다(0199 미사용).

## 1. 목표

PLAN_70 7.9 "목표에 묶인 업무와 회차의 결과로 진척을 보여 주는 API와 화면"과 7.10의 목표 진척 구현 부분을 만듭니다. PLAN71 표의 대응 항목은 "실제 자식 결과·미결·회차에 따른 목표 진척"(F002, F005, F007)입니다.

- native 접수가 만든 `manager_goals` 행과, 그 목표를 `goal_ref='manager-goal:<goal_id>'`로 가리키는 실제 업무(Case)를 모아 매장 단위 읽기 API를 만듭니다.
- 진척은 "N개 중 M개 완료" 같은 사실 집계와 미결 업무 목록으로만 표시합니다. `manager_goals`에는 완료 계약이 없으므로, 목표 자체의 '달성'은 주장하지 않습니다.
- 반복 책임 회차는 아직 native 경로에 없습니다. 따라서 회차 결과를 나중에 더할 수 있는 포트만 두고, 지금은 회차 자료를 만들지 않습니다.

## 2. 설계 결정

### 2.1 자료 출처와 열람 규칙

| 자료 | 출처 | 누가 보는가 |
|---|---|---|
| 목표 접수 시각, 항목 수, 보존 기한 | `manager_goals`(RLS: 매장 범위) | 매장 범위 안의 현재 운영 역할(owner, hq_admin, store_manager) 전원 |
| 항목별 상태(완료·진행·판단 대기·중지·실패)와 갱신 시각 | `manager_cases`(`goal_ref='manager-goal:<id>'`, 같은 매장) | 위와 같음 |
| 목표 제목, 항목 요약, 항목 종류(업무·반복 책임·다음 확인) | `manager_goals.title`, `agent_accepted_intent_snapshots.payload` | 원접수자 본인만. 현재 membership·매장 범위가 유효하고 보존 기한 안일 때만 |
| 결과 기록 여부 | `agent_manager_operational_outputs`(기존 `PostgresManagerOperationalResults.read` 재사용) | 원접수자 본인만 |
| 점주 완료 확인 여부 | `agent_manager_human_attestations`(기존 `PostgresManagerAgentAttestations.read_in_transaction` 재사용) | 원접수자 본인만 |

- 원접수자 판정은 기존 `PostgresManagerAcceptedGoals.read`와 같은 결속 조건을 씁니다. 스냅샷, 원래 링크, 현재 Case의 `source_ref`·`goal_ref`, 같은 명령 영수증과 생산 run, 보존 기한을 모두 확인합니다.
- 범위 확인은 기존 activity API와 같은 `PostgresManagerRepositoryAccess.resolve_human`과 `session`을 재사용합니다. 따라서 다른 매장, `staff` 역할, 해지된 membership, 관리 DB 역할 연결은 모두 `PermissionDenied`가 됩니다.
- 보존 기한(`manager_goals.expires_at`)이 지난 목표는 목록에서 뺍니다.
- 다른 관리자에게는 제목, 요약, 종류, 결과 기록, 완료 확인을 `null`로 보냅니다. 화면은 이 경우 "다른 관리자가 맡긴 목표"로만 표시합니다.

### 2.2 상태 분류

`manager_cases.lifecycle`과 `user_attention`을 도메인 함수 `classify_goal_item` 하나로 분류합니다.

- `resolved` → 완료, `cancelled` → 중지, `failed` → 실패
- `needs_takeover`, `awaiting_approval`, 또는 `user_attention='decision'` → 판단 대기. 단 종료 상태가 항상 먼저입니다(종료된 Case의 남은 attention 표시가 판단 대기로 읽히지 않습니다).
- 그 밖의 진행 상태 → 진행
- 미결 목록은 진행과 판단 대기 항목입니다.

### 2.3 회차 확장 지점

- 새 포트 `ManagerGoalRoundReadPort.summaries(identity, store_id, case_ids)`를 정의합니다. 응답은 Case별 `GoalRoundSummary(recorded, completed)`입니다.
- use case는 이 포트를 선택 인자로 받습니다. 지금 composition은 `None`을 넘기므로 API의 `rounds`는 항상 `null`입니다. 반복 책임 항목은 화면에 "회차 기록은 아직 연결되지 않았어요."라고 사실대로 적습니다.
- use case는 원접수자 본인 목표의 반복 책임 항목에 대해서만 이 포트를 부르고, 묻지 않은 Case에 대한 답은 `PermissionDenied`로 거절합니다.
- p7a가 회차 저장소를 만들면 이 포트의 구현을 `build_manager_goal_progress_service`의 `ManagerGoalProgressService(..., rounds=...)` 한 곳에 연결하면 됩니다.

### 2.4 화면 위치

'맡긴 일'(`web/app/manager/work/page.tsx`)에 "목표 진척" 칸을 더했습니다. 새 라우트를 만들지 않은 이유는 다음과 같습니다.

- 목표 진척은 맡긴 업무를 목표 단위로 묶어 보는 정보이므로, 같은 화면의 업무 목록과 함께 있어야 사용자가 업무 상세로 바로 이동할 수 있습니다.
- '맡긴 일' 화면에는 이미 셸 게이트와 매장 선택이 있으므로, 새 라우트의 등록부(QA 화면 목록, `assistant-surfaces.test.ts`, 읽기 화면 목록)를 늘리지 않아도 됩니다. 실제로 이 등록부 시험은 수정 없이 통과했습니다.
- 대신 브라우저에서 읽는 BFF 경로 `/api/manager/goals`를 새로 만들고, 백엔드 경로 `/v1/manager/goals/progress`와 BFF parity 센서가 대조하게 합니다.

### 2.5 이어받기 시 설계 사실 확인 결과

- `goal_ref='manager-goal:<goal_id>'` 형식은 `autonomous_manager_intents.py` 813행(Case 생성)과 migration 0183의 Case 트리거(`require_manager_intent_case_snapshot`)가 일치하게 강제합니다. 설계가 맞습니다.
- `manager_goals` RLS는 `app.manager_repository_scope_allowed(tenant_id, store_id)` 하나입니다. 따라서 `title`은 DB 정책상 매장 범위 전체가 읽을 수 있습니다. 이전 설계의 "RLS: 매장 범위"는 맞지만, "제목은 원접수자만"은 DB 정책이 아니라 읽기 어댑터가 `CASE WHEN accepted_by = 현재 행위자`로 직접 걸러야 합니다. 이 부분을 정정했습니다. 어댑터는 SQL에서 남의 제목을 아예 선택하지 않고, 도메인 객체를 만들기 전에 한 번 더 검사합니다.
- 스냅샷(`agent_accepted_intent_snapshots`)의 SELECT 정책은 `accepted_by = 현재 행위자`(또는 서비스 주체)로 제한됩니다. 다른 관리자는 스냅샷을 읽지 못하므로, 다른 관리자에게 보이는 자식 업무 목록은 스냅샷 조인 없이 `manager_cases`만으로 만들어야 합니다. 이때 위조된 Case를 거르기 위해 `source_type='manager_intent'`, `source_ref`가 `accepted-intent:`로 시작, `goal_ref='manager-goal:<id>'`를 모두 요구합니다. `source_type='manager_intent'`인 Case는 DB 트리거가 정확한 스냅샷 결속을 보증합니다.
- 완료 확인은 기존 공개 메서드가 "최신 기록이 긍정일 때만" 돌려줍니다. 따라서 '거절' 기록은 구분되지 않고 "현재 유효한 완료 확인 없음"으로 보입니다. 설계 초안의 `confirmed/declined` 두 값은 쓸 수 없어서 `owner_confirmed: bool`로 줄였습니다.
- 대가: 결과 기록 확인은 원접수자 항목마다 세션을 엽니다(기존 단건 reader 재사용의 비용). 쪽당 목표 수를 기본 20, 최대 50으로 제한했습니다. 목표 하나의 항목은 최대 20개입니다.

## 3. 변경 파일

새 파일(백엔드):

- `src/domain/entities/manager_goal_progress.py` 도메인: 상태 분류, 항목·목표·쪽 값 객체, 회차 요약.
- `src/domain/interfaces/ports/manager_goal_progress.py` 포트: `ManagerGoalProgressReadPort`, `ManagerGoalRoundReadPort`.
- `src/application/use_cases/manager_goal_progress.py` use case `ManagerGoalProgressService`.
- `src/infrastructure/persistence/manager_goal_progress.py` PG 어댑터 `PostgresManagerGoalProgress`.
- `src/infrastructure/api/manager_goal_progress.py` 라우터 `GET /v1/manager/goals/progress`.

새 파일(웹):

- `web/lib/manager-goal-progress.ts` 질의 검증, 응답 파서, 문구(닫힌 어휘).
- `web/components/ManagerGoalProgressPanel.tsx` 클라이언트 칸.
- `web/app/api/manager/goals/route.ts` BFF.

새 시험:

- `test/unit/domain/test_manager_goal_progress.py`, `test/unit/application/test_manager_goal_progress.py`, `test/unit/api/test_manager_goal_progress_api.py`, `test/integration/test_manager_goal_progress_pg.py`
- `web/lib/manager-goal-progress.test.ts`, `web/components/ManagerGoalProgressPanel.test.tsx`, `web/app/api/manager/goals/goals-routes.test.ts`
- `e2e/manager/tests/agent-goal-progress.spec.ts` (작성만, 미실행)

수정한 기존 파일(최소 변경):

- `src/domain/interfaces/ports/__init__.py` 포트 2개 import와 `__all__` 항목 2개.
- `src/infrastructure/composition/parts.py` `build_manager_goal_progress_service()` 함수 추가.
- `src/infrastructure/composition/__init__.py` import 1줄과 `__all__` 1줄.
- `src/infrastructure/api/main.py` import 3줄, `create_app` 인자 1개, 서비스 생성 2줄, 라우터 등록 6줄.
- `src/infrastructure/api/feature_flags.py` `/v1/manager/goals`를 `MANAGER_CASES_READ` 접두사 목록에 추가(주석 정리 포함).
- `test/unit/api/test_plan40_feature_flags.py` 매핑 기대값 1줄.
- `web/app/manager/work/page.tsx` 패널 import와 사용 1곳, 주석 2줄.
- `web/lib/api/generated.ts` 생성 결과(경로 1개, 스키마 6개, SHA·개수 갱신). `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py`로 생성했습니다.
- `web/next-env.d.ts`는 이어받기 전부터 자동 생성으로 바뀌어 있었고 제가 건드리지 않았습니다.

## 4. RED 증거

작업 트리 `p71-p7e`, 환경 변수는 공통 규칙대로 설정했습니다.

기준선(이어받기 직후, 변경 없음):
`uv run --frozen --no-sync pytest test/integration/test_manager_activity_pg.py --tb=short` -> 10 passed in 31.91s (환경 정상).

백엔드 RED(구현 전):
`uv run --frozen --no-sync pytest test/unit/domain/test_manager_goal_progress.py test/unit/application/test_manager_goal_progress.py test/unit/api/test_manager_goal_progress_api.py test/integration/test_manager_goal_progress_pg.py --tb=line` -> EXIT=2, 4개 파일 모두 수집 단계 `ModuleNotFoundError`(`src.domain.entities.manager_goal_progress`, `src.application.use_cases.manager_goal_progress`). 구현 모듈이 없어서 실패한 것이며 기대값은 약화하지 않았습니다.

웹 RED:

- `web/lib/manager-goal-progress.test.ts`는 시험과 구현을 같은 단계에서 썼기 때문에, 구현 파일을 잠시 치운 상태에서 `pnpm exec vitest run lib/manager-goal-progress.test.ts`를 실행해 사후에 RED를 확인했습니다. EXIT=1, `Cannot find module './manager-goal-progress'`.
- `app/api/manager/goals`와 `components/ManagerGoalProgressPanel.test.tsx`는 구현 전에 `pnpm exec vitest run app/api/manager/goals components/ManagerGoalProgressPanel.test.tsx` -> EXIT=1, route와 컴포넌트 모듈 없음, Test Files 2 failed.

변이 확인(시험이 실제로 결함을 잡는가): 어댑터에서 (a) 제목을 항상 선택하도록 바꾸고 (b) `source_type='manager_intent'` 조건을 지우자 `test_another_manager_sees_only_general_metadata_and_no_private_review`와 `test_a_case_that_merely_claims_the_goal_ref_is_not_counted` 2건이 실패했습니다. 원복했고 diff가 없음을 확인했습니다.

## 5. GREEN 증거

중간 실행(구현 직후):

- 새 단위 3개 파일: 41 passed (0.58s). 같은 시점의 PG 13건은 1차에서 5건 실패했습니다. 원인은 모두 시험 쪽 가정이었습니다(Case 상태 전이 트리거, `customer` 역할 값이 DB 제약에 없음, 스냅샷 만료 갱신이 payload 제약에 걸림, 위조 Case의 `resolved_at`). 앱 코드는 바꾸지 않고 시험 보조 코드만 고쳤고 기대값은 약화하지 않았습니다.
- 위 수정 뒤 `test_manager_goal_progress_pg.py` 13 passed(46.72s 중 12건 + 재실행 1건 통과).
- 단위+PG+활동+Case API 묶음: 71 passed in 93.11s (새 단위 41 + 새 PG 13 + `test_manager_activity_pg.py` 10 + `test_manager_case_api_pg.py` 7).
- 센서 묶음 1차: 146 passed (feature flag 매핑, BFF parity, goal ref parity, clean arch, domain import order).
- 센서 묶음 2차: 238 passed in 67.67s (`test_plan40_route_gate_coverage`, `test_feature_gate_families`, `test_plan40_feature_flags`, `test_plan40_flag_deploy_wiring`, `test_env_key_parity`, `test_contract_enum_label_parity`, `test_goal_ref_parity`, `test_bff_backend_path_parity`, `test_clean_arch_boundaries`, `test_domain_import_order`, `test_harness_selfcheck`).

시험이 보증하는 것:

- 새 PG 시험 13건은 실제 native 접수(`propose` -> `confirm`)로 만든 목표 1개(업무·반복 책임·다음 확인 3항목)와 실제 Case를 씁니다. 항목: 원접수자 열람, 상태 변화별 집계와 `manager_goals` 행 불변, 다른 관리자 열람(일반 metadata만, 비공개 문자열 미포함), membership 해지 거부, `staff` 역할 거부, 다른 매장 store_manager 거부, 다른 테넌트 거부, 관리 DB 역할 거부, 보존 기한 만료 시 목록에서 제외, 스냅샷 보존 만료 시 항목 비공개 정보 제거, 위조 Case 미계상, 매장 범위·정렬, 실제 결과 기록과 완료 확인 반영(원접수자에게만).
- 목표 달성 미주장 증거 3종: (1) 도메인 `GoalProgress`에 달성·완료·성공 이름의 속성이 없음, (2) API 응답 키 고정과 `achiev`·`success` 문자열 부재, (3) PG에서 Case를 resolved로 만들어도 `manager_goals` 행이 그대로이고 열 이름에 complet·achiev·status가 없음.
- 웹: `pnpm exec vitest run lib/assistant-surfaces.test.ts lib/font-subset.test.ts lib/agent-entry-routing.test.ts lib/goal-labels.test.ts app/api/manager components/ManagerActivitySurface.test.tsx components/ManagerGoalProgressPanel.test.tsx lib/manager-goal-progress.test.ts` -> EXIT=0, Test Files 18 passed, Tests 99 passed. 새 시험은 그중 15건(lib 8, 컴포넌트 5, 라우트 2)입니다.
- `pnpm --dir web run typecheck` -> EXIT=0. `pnpm exec eslint`(변경·신규 웹 파일, `--max-warnings 0`) -> EXIT=0. e2e 타입(`tsc --noEmit -p e2e/tsconfig.json`) -> EXIT=0.
- `node scripts/build-font-subsets.mjs --check` -> 서브셋이 소스와 일치(새 문구의 글자가 기존 서브셋에 이미 있어 재생성 불필요).
- OpenAPI: `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py --check` -> current. 참고로 `pnpm api:check`는 맨 `python`을 써서 이 환경에서는 의존성이 없어 drift로 나옵니다(환경 문제). uv로 실행한 검사가 정본입니다.
- `ruff check`(신규·수정 Python 전부), `ruff format --check`(신규 9개 파일), `mypy`(신규 소스 5개 + parts.py + main.py) -> 모두 통과(`Success: no issues found in 7 source files`).

### 5.1 마지막 소스 변경 뒤 최종 실행

ruff 포맷·정렬 수정과 feature_flags 주석 정리가 끝난 마지막 소스 상태에서 한 번에 실행했습니다(백그라운드 실행, 종료 코드 0).

`uv run --frozen --no-sync pytest test/unit/domain/test_manager_goal_progress.py test/unit/application/test_manager_goal_progress.py test/unit/api/test_manager_goal_progress_api.py test/integration/test_manager_goal_progress_pg.py test/integration/test_manager_activity_pg.py test/integration/test_manager_case_api_pg.py test/integration/test_manager_agent_attestations_pg.py test/integration/test_manager_operational_results_pg.py test/unit/api/test_plan40_route_gate_coverage.py test/unit/api/test_feature_gate_families.py test/unit/api/test_plan40_feature_flags.py test/unit/deploy/test_plan40_flag_deploy_wiring.py test/harness/test_env_key_parity.py test/harness/test_contract_enum_label_parity.py test/harness/test_goal_ref_parity.py test/harness/test_bff_backend_path_parity.py test/harness/test_clean_arch_boundaries.py test/harness/test_domain_import_order.py test/harness/test_harness_selfcheck.py --tb=short`

결과: 325 passed, 1 warning in 268.57s (EXIT=0). 서로 다른 실행의 숫자를 합산하지 않았고, 이 줄이 마지막 소스 상태의 정본입니다. 웹 시험·typecheck·eslint는 이후 웹 파일을 바꾸지 않았으므로 위 결과가 마지막 상태입니다.

## 6. 미완료·위험

- Playwright 브라우저 시험은 실행하지 않았습니다. `e2e/manager/tests/agent-goal-progress.spec.ts`를 작성만 했습니다(묶음 목표 접수 -> '맡긴 일' 화면의 `/api/manager/goals` 응답, 제목, "2개 중 0개 완료", 달성 문구 부재, 영문 ref 부재, 320px 가로 넘침 없음, 다시 확인 버튼). 데모 모델이 `묶음 목표` 문구에서 목표 묶음을 만드는 것을 `agent-intake.spec.ts`와 같은 방식으로 이용합니다. 통합 담당이 W에서 `playwright.manager.config.ts`로 실행해야 합니다. 이 spec의 selector(`성수점 목표 진척` 영역 이름 등)는 라이브 앱에서 확인하지 못했습니다.
- 320px 폭 넘침은 jsdom에서 측정할 수 없습니다. 기존 `.manager-panel`·`.manager-work-list` 클래스만 재사용했고 새 CSS를 추가하지 않았으며, 본문 `overflow-wrap: break-word` 규칙을 그대로 받습니다. 실제 확인은 위 Playwright spec이 맡습니다.
- 회차(7.9의 "회차의 결과")는 구현하지 않았습니다. 포트와 화면 문구만 있고 `rounds`는 항상 `null`입니다. p7a가 회차 저장소를 만든 뒤 `build_manager_goal_progress_service`에 `rounds=`를 연결해야 합니다. 연결 시 `GoalRoundSummary`의 의미(recorded, completed)를 p7a 저장소와 맞춰야 합니다.
- 완료 확인의 '거절' 기록은 구분하지 못합니다(기존 reader가 긍정 기록만 돌려줍니다). 필요하면 기존 attestation reader에 부정 기록을 돌려주는 공개 메서드를 더해야 합니다.
- 결과 기록 확인이 원접수자 항목마다 세션을 엽니다. 원접수자 항목이 수백 개인 매장에서는 느릴 수 있습니다. 필요하면 `manager_operational_results.py`에 목록용 일괄 질의를 더해 교체합니다(포트 경계 안쪽 변경).
- Case 상태를 `resolved` 등으로 바꾸는 PG 시험은 `restrict_manager_case_update` 트리거를 시험 안에서 잠시 끄고 직접 UPDATE합니다. 상태 전이 규칙 자체는 Case 시험의 몫이고, 여기서는 분류와 집계만 검증합니다. 같은 이유로 스냅샷 보존 만료 시험은 스냅샷의 사용자 트리거를 잠시 끄고 payload와 열을 함께 고칩니다.
- `manager_goals`에는 완료 계약이 없으므로 이 기능은 목표 '달성'을 보여 줄 수 없습니다. 달성 표시가 필요하면 별도 계약(완료 조건 판정)이 먼저 필요합니다.
- 다른 관리자가 보는 자식 업무 목록은 `manager_cases` 기본 열(상태, 갱신 시각, Case ID)만 쓰며, Case 목록 API가 이미 보이는 정보보다 많지 않습니다.
- 목표 하나에 묶인 Case 수가 `item_count`보다 적으면 화면이 "아직 확인되지 않은 항목이 N개 있어요."를 적습니다. 지금은 DB 제약상 항상 같아야 하므로 PG 시험에서는 발생하지 않고, 파서 단위 시험으로만 확인했습니다.

## 7. 통합 시 주의

공용 파일에 넣은 변경 줄:

| 파일 | 변경 |
|---|---|
| `src/domain/interfaces/ports/__init__.py` | `from ...ports.manager_goal_progress import (ManagerGoalProgressReadPort, ManagerGoalRoundReadPort)` 4줄, `__all__`에 두 이름 2줄. isort 위치는 `manager_conversations` 다음 |
| `src/infrastructure/composition/parts.py` | `build_manager_goal_progress_service()` 함수 14줄을 `build_manager_conversations_service` 바로 위에 추가. `MANAGER_AGENT_ENABLED`와 상태 DB DSN이 있을 때만 서비스를 만듭니다 |
| `src/infrastructure/composition/__init__.py` | `build_manager_goal_progress_service` import 1줄, `__all__` 1줄 |
| `src/infrastructure/api/main.py` | import 3줄(`ManagerGoalProgressService`, `create_manager_goal_progress_router`, `build_manager_goal_progress_service`), `create_app(... manager_goal_progress_service=None)` 인자 1줄, `if ... is None: = build_...()` 2줄, `app.include_router(create_manager_goal_progress_router(...))` 6줄(완료 확인 라우터 바로 위) |
| `src/infrastructure/api/feature_flags.py` | `startswith` 튜플에 `"/v1/manager/goals"` 1항목과 주석 |
| `web/lib/api/generated.ts` | 생성물입니다. 다른 흐름과 병합 충돌이 나면 직접 합치지 말고 병합 뒤 `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py`로 다시 생성합니다 |
| `web/app/manager/work/page.tsx` | `ManagerGoalProgressPanel` import 1줄과 사용 1곳(`계속 살피기` 칸 위) |

- `src/infrastructure/api/manager.py`(manager 라우트 파일)는 건드리지 않았습니다. 라우터는 `main.py`에서 별도 모듈로 등록합니다.
- migration은 사용하지 않았습니다. 배정 번호 0199는 비어 있습니다.
- 환경 변수 추가는 없습니다(`MANAGER_AGENT_ENABLED` 기존 값을 따릅니다). feature flag는 기존 `MANAGER_CASES_READ`에 묶었습니다. 새 플래그가 없으므로 `test_env_key_parity`와 배포 wiring 시험은 변경 없이 통과합니다.
- 폰트 서브셋은 재생성하지 않았습니다. 통합 후 다른 흐름의 새 문구로 `--check`가 낡았다고 나오면 통합 담당이 `node scripts/build-font-subsets.mjs`를 한 번만 실행합니다.
- 맨 `python`을 쓰는 `pnpm api:check`는 이 환경에서 의존성이 없어 실패합니다. 통합 담당은 uv 인터프리터로 같은 스크립트를 실행해야 합니다.
- 파일 줄 끝: `src/domain/interfaces/ports/__init__.py`와 `web/app/manager/work/page.tsx`는 이어받은 상태가 CRLF라서 CRLF를 유지했습니다. 새 파일은 LF입니다.

## 8. W 병합 결과 (통합 담당, 2026-10-10)

- 병합: 기준 cand4 대비 22개 파일을 그대로 옮기고, `src/domain/interfaces/ports/__init__.py`는 F 평가 코드 병합분과 3-way 병합했습니다(충돌 없음). `web/lib/api/generated.ts`는 다시 생성했고 작업 트리의 결과와 같았습니다. 병합 목록은 `tmp/p71-merge-p7e.json`에 있습니다.
- W 검증: 위 5.1의 pytest 묶음에 `test_runtime_contracts.py`와 `test/unit/evaluation/`을 더해 W의 PG DB에서 실행했고 494 passed, 331.34초, exit 0입니다(`tmp/p71-merge-p7e-w.log`). 웹 vitest 99 passed(`tmp/p71-merge-p7e-web.log`), `web` typecheck exit 0, OpenAPI 생성 타입 current, 폰트 서브셋 일치입니다.
- 남은 것: `e2e/manager/tests/agent-goal-progress.spec.ts`는 Phase 7 품질 게이트에서 다른 Phase 7 흐름과 함께 실행합니다. 회차 결과(`rounds`)는 7.1~7.3 병합 뒤 연결합니다.
