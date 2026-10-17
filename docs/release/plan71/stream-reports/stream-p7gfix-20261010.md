# 흐름 p7gfix 보고서: W 후보 m21 매니저 Playwright 실패 3건 수정

작업 트리: C:/Users/aquap/.codex/worktrees/p71-p7gfix (W 후보 m21 복사본)
PG 시험 DB: storeos_p71_p7gfix / 브라우저 DB: storeos_dev_plan70_e2e (이 흐름 전용)

## 1. 목표
- m21 매니저 프로젝트 전체 실행의 실패 3건(22 passed, 3 failed)을 원인별로 고칩니다.
  1. `agent-responsibilities.spec.ts:35` 반복 책임 접수 흐름
  2. `agent-staff-contact.spec.ts:76`, `:119` 직원 연락 흐름 2건
- 기대값을 약하게 바꾸지 않고, 앱 결함이면 RED PG 시험을 먼저 쓴 뒤 고칩니다.

## 2. 실패 사실
- 로그: W `tmp/plan71-claude-browser-m21all-20261010-185015.log` (읽기 전용). 22 passed, 3 failed.
- 실패 1: `acceptNativeWork`가 '이 업무 맡기기' 버튼을 240초 기다리다 시간 초과. 대기 로케이터에 `name: '이 업무 맡기기', exact: true`가 있었습니다.
- 실패 2, 3: `settleContactPreparation`이 tick 6회 뒤에도 '준비 완료 + 승인 pending + run completed'를 보지 못함. 첫 tick에서 run `d41e6209-...`이 completed, 이후 tick은 모두 빈 결과.
- 브라우저 DB(`storeos_dev_plan70_e2e`)에 실패 당시 행이 그대로 남아 있어 직접 읽었습니다(읽기 전용 질의, 아래 3절).

## 3. 원인 진단
### 3.1 실패 1: 반복 책임 접수 (spec/fixture 작성 오류, 확정)
- 제품 정본: `web/lib/manager-conversation-view.ts`의 `confirmLabel(kind)`가 초안 종류마다 버튼 이름을 정합니다. `responsibility`는 '계속 살피도록 맡기기', `change`는 '이 변경 맡기기', `stop`은 '중단 맡기기', 그 밖(`task`, `check`)은 '이 업무 맡기기'입니다(`web/components/ManagerConversationSurface.tsx:654`가 사용, `web/lib/manager-conversation-view.test.ts:286-289`가 고정).
- `e2e/manager/fixtures/native-work.ts`의 `acceptNativeWork`가 종류와 관계없이 '이 업무 맡기기'만 눌러서, 반복 책임 초안(`kind=responsibility`)에서 로케이터가 240초 동안 버튼을 찾지 못했습니다. 로그의 대기 로케이터(`name: '이 업무 맡기기', exact: true`)와 일치합니다. 앱 결함이 아닙니다.

### 3.2 실패 2, 3: 직원 연락 (시연 게이트웨이의 run 종료 방식 오류, 확정. 통합 담당 가설은 부분적으로만 맞음)
통합 담당 가설은 '준비 뒤 `record_result`→`manager_answer`가 Case를 종결해서 Case 제어가 승인 요청을 취소한다'였습니다. 실제 DB 상태는 다음과 같아 이 가설을 반증합니다. `manager_answer`는 Case를 바꾸지 않았고, 취소는 다른 경로가 했습니다.

브라우저 DB(`storeos_dev_plan70_e2e`) 읽기 전용 질의 결과(실패한 Case `fa795874-...`, 승인 요청 `7eb9e70a-...`, 두 번째 흐름 Case `ab21892e-...`, 승인 요청 `615e2a42-...` 모두 같은 모양):
1. `manager_case_events`: `case.opened`(10:06:53) -> `case.source_data_awaited` -> `case.agent_result_recorded`(10:07:29, `record_result`) -> `case.lifecycle_transitioned`(10:07:31, 멱등 키 `manager-agent-due-attention:...`, actor `platform_service_account`). 종결이나 해결 사건은 없습니다.
2. `agent_wakeup_claims`: 이 Case의 예약 약속(`purpose=case_agent_followup`, `due_at` 10:07:15)의 claim이 `status=attention`, `error_code=run_ended_unapplied`, `attention_attempts=1`입니다. 약속 자체는 `status=cancelled`, `reason_code=case_left_monitoring`, `closed_at=10:07:31`입니다.
3. `agent_manager_case_tool_receipts`: 영수증은 `record_result`(version 2 -> 3, terminal=false) 하나뿐입니다. 약속을 처리하는 도구(`schedule_check`, `complete_case`, `ask_owner`, `handover`) 영수증이 없습니다.
4. `approval_requests`: 같은 Case 인계 트랜잭션(10:07:31.40)에서 `status=cancelled`, `decided_by=NULL`입니다. 생성 후 2.5초입니다.

메커니즘(코드 확인):
- `src/infrastructure/persistence/wakeup_claim_repository.py:154`: 연결된 run이 끝났는데 약속이 아직 active이면 claim을 `run_ended_unapplied` attention으로 닫습니다.
- `src/application/use_cases/consume_manager_agent_inputs.py:119-123`: attention claim은 `attention_handover.handover_due(reason_code="attempt_limit")`로 넘어갑니다.
- `src/infrastructure/persistence/manager_agent_followups.py:907-` `handover_due_in_transaction`: `read_contact_authorities`로 찾은 연락 승인 요청을 `_cancel_pending_approvals`로 취소하고, run과 outbox를 멈추고, Case를 `NEEDS_TAKEOVER`로 바꿉니다. 사람이 인계받는 동작이므로 승인 대기 연락도 취소하는 것이 설계입니다(`test_human_stop_or_takeover_before_release_cancels_the_unsent_contact`가 고정).
- 이 '약속을 처리하지 않고 끝난 예약 확인 run은 사람에게 넘긴다'는 규칙은 Phase 6 정본입니다. PLAN_70 6.1은 에이전트의 마무리 도구를 '다음 확인 예약, 결과·완료, 점주에게 묻기, 사람에게 넘기기'로 정하고, `schedule_check`는 같은 목적의 active 약속을 supersede해 약속을 처리합니다(`wakeup_repository.py:177-210`). 결정 7과 7.4 문구('준비본과 승인 요청 생성, run당 1회, 승인 전 발송 없음')는 연락 준비 도구가 약속을 대신 처리한다고 말하지 않습니다.

판정: 앱 결함이 아니라 e2e 전용 고정 모델(`Plan70DemoGateway`)의 시나리오 오류입니다. 고정 모델은 예약 확인 run에서 `manager_prepare_staff_contact` -> `record_result` -> `manager_answer`로 끝냈고 약속을 처리하지 않았습니다. 마진 시나리오가 같은 순서(`record_result` -> `manager_answer`)로 통과하는 이유는 원천 영수증 run이어서 약속이 없기 때문입니다. p7g의 PG 시험은 run 종료를 상태 CAS로 대신해 이 Phase 6 종료 규칙을 밟지 않았습니다.

### 3.3 추가 발견: 회차 결과가 업무 상세에서 읽히지 않음 (앱 결함, 확정)
실패 1의 버튼을 고친 뒤 같은 spec이 다음 줄에서 실패했습니다(`agent-responsibilities.spec.ts:76`, 첫 회차 뒤 `GET /api/manager/cases/<회차 업무>`의 `operational_result.body`가 undefined). 앞선 단언(회차 1개, 회차 run completed, `record_result` 영수증 1건, 부모 version 2, 다음 약속 이어짐)은 모두 통과했습니다.
- 쓰는 쪽은 동작합니다. 브라우저 DB `agent_manager_operational_outputs`에 이 회차 Case(`00a545b8-...`, case_version 5)의 `[native round] 2026-10-10 회차를 확인했습니다...` 행이 있습니다.
- 읽는 쪽이 회차를 모릅니다. `src/infrastructure/persistence/manager_operational_results.py`의 읽기 질의는 wakeup 종류를 `scheduled`, `source_receipt`, `morning_check`로 제한하고, Case 출처도 `manager_intent`, `grant_deadline`, `manager_morning_check` 세 가지만 묶습니다. 회차 업무(`source_type='manager_native_round'`, wakeup 종류 `responsibility_round`)는 어느 가지에도 들지 않아 항상 None입니다. 회차 DTO(`ManagerResponsibilityRoundDTO`)에도 결과 본문이 없어, 점주가 '최근 확인 기록'에서 '업무 보기'를 눌러도 에이전트가 확인한 내용을 볼 방법이 없습니다.
- 계획서 근거: `docs/release/plan70/phase7-runs/p7-native-round-boundaries.md` 80행은 '앱 기록·제안의 private 수신자는 그 회차에 기록한 acting_for이며 현재 권한·보존 기한을 다시 확인합니다'라고 정하고, p7-9 기록은 '회차 결과는 7.1~7.3 병합 뒤 연결합니다'라고 남겼습니다. 결과가 기록되지만 읽히지 않는 상태는 의도가 아니라 연결 누락입니다. 쓰는 쪽만 있고 읽는 쪽이 없는 결함입니다. 시험(`test_manager_native_round_graph_pg.py`)도 출력 행 수만 세고 읽기를 확인하지 않았습니다.
- 판정: 제품 결함입니다. 단언을 지우지 않고 읽기를 고칩니다(RED PG 시험 먼저).

### 3.4 추가 발견: 목표 진척 spec의 재실행 격리 (spec 결함, 앱 결함 아님)
전체 실행 1회차(`all`)에서 기존 통과 spec `agent-goal-progress.spec.ts:17`이 `strict mode violation`(같은 제목의 카드 3개)으로 실패했습니다. 고정 모델은 목표 제목이 항상 '고정 모델 시연: 상품별 마진 준비 목표'이고, 같은 DB에 앞선 실행(m21 전체 실행이 만든 목표 2개)과 같은 실행의 `agent-intake` 묶음 목표가 남아 있었습니다. m21 실행에서 통과한 것은 알파벳 순서상 이 spec이 먼저 돌아 같은 제목 목표가 아직 없었기 때문입니다. 제품 코드와 무관합니다(DB `manager_goals`에 같은 제목 4행 확인). 5절의 카드 한정으로 고쳤고 단언은 약해지지 않았습니다(카드 안 단언은 그대로).

## 4. 설계 결정
1. 실패 1은 fixture에서 고칩니다. `e2e/manager/fixtures/native-work.ts`에 초안 종류별 버튼 이름 표(`CONFIRM_LABEL`, 기본값 '이 업무 맡기기')와 `confirmButtonName(kind)`를 두고, `acceptNativeWork`가 받은 초안의 `kind`로 버튼을 고릅니다. `web/` 코드는 e2e에서 `@/` 별칭 때문에 import할 수 없어 사본을 두되, 제품 `confirmLabel`과 어긋나면 `test/unit/test_manager_native_e2e_fixtures.py`의 새 시험이 실패합니다(제품 파일을 읽어 비교). task/check 접수는 기존과 같은 이름을 누르므로 기존 spec 동작이 변하지 않습니다.
2. 실패 2, 3은 시연 게이트웨이에서 고칩니다. 앱 결함이 아니라는 근거는 3.2절입니다(Phase 6 정본 규칙: 약속을 처리하지 않고 끝난 예약 확인 run은 사람에게 넘기고, 사람에게 넘기면 승인 대기 연락도 취소). `Plan70DemoGateway`의 연락 시나리오를 `manager_prepare_staff_contact` -> `record_result` -> `schedule_check`(24시간 뒤) -> `manager_answer`로 바꿉니다. `schedule_check`는 같은 목적의 active 약속을 supersede해 약속을 처리하고 Case를 monitoring으로 유지하므로, 승인 요청은 pending으로 남고 p7g가 고친 `_validate_current`의 영수증 사슬(비종결 영수증만 허용)도 그대로 통과합니다. 24시간은 연락 기간(36시간) 안에서 시험이 끝난 뒤이며 접수 보존(7일)과 약속 범위(300초~366일) 안입니다. 종결 도구(`complete_case`, `ask_owner`, `handover`)는 승인을 멈추므로 쓰지 않습니다.
3. 게이트웨이가 `schedule_check`를 바인딩하지 않은 run에서는 연락 시나리오를 시작하지 않고 `RuntimeError`로 멈춥니다(마진 시나리오의 '실제 바인딩 도구 없음' 거부와 같은 방식). 그렇지 않으면 약속 미처리 종료가 다시 조용히 승인 요청을 취소합니다.
4. 실패 2, 3에는 제품 코드를 바꾸지 않습니다. 앱 결함으로 볼 만한 후보(연락 준비가 약속을 처리하지 않음)는 8절 위험에 적어 사용자 판단 사항으로 남깁니다.
5b. 3.3절의 읽기 누락은 제품 결함으로 고칩니다. `PostgresManagerOperationalResults`의 읽기 질의에 네 번째 가지를 더합니다. 기존 세 가지와 같은 보호(원 수신자 본인, 현재 멤버십, 정확한 Case 버전, 보존 기한)를 그대로 쓰고, 추가로 `agent_manager_native_rounds` 행이 같은 회차·같은 Case·같은 acting_for와 결속될 때만 읽습니다. wakeup 종류 `responsibility_round`는 이 가지에서만 허용하고 기존 세 가지의 허용 종류는 늘리지 않습니다. 단위 시험이 아니라 실제 회차 그래프를 돌린 PG 시험으로 확인합니다.
5. 브라우저 실행 환경: 이 작업 트리의 `web/node_modules`가 W로 연결된 junction이어서 Turbopack이 'Symlink ... points out of the filesystem root'로 웹 서버를 시작하지 못했습니다(첫 실행 실패, 시험 코드와 무관). 그래서 임시 설정 `playwright.manager.p7gfix.config.ts`(기본 설정을 가져와 웹 서버 명령만 `next dev --webpack`으로 바꿈)로 실행했고, 실행 뒤 지웠습니다. 저장소에 남지 않습니다.

## 5. 변경 파일
작업 트리 `C:/Users/aquap/.codex/worktrees/p71-p7gfix`. migration 없음, web 파일 변경 없음, 공용 파일(`ports/__init__.py`, composition, `generated.ts`) 변경 없음.

제품 코드 (1개)
- `src/infrastructure/persistence/manager_operational_results.py`: 읽기 질의에 회차 가지(`agent_manager_native_rounds` 결속, wakeup 종류 `responsibility_round`) 추가, 종류 조건을 `_BOUNDS_HEAD/_BOUNDS_TAIL/_BOUNDS/_ROUND_BOUNDS`로 분리, 질의 인자를 `params * 4`로 변경. 기존 세 가지의 조건과 종류 목록은 바이트 단위로 같은 문자열을 만듭니다.

e2e 전용 시연 지원 (1개)
- `scripts/dev/manager_plan70_demo.py`: `_CONTACT_FOLLOW_UP`(24시간) 추가, `_contact_step`이 `record_result` 뒤 `schedule_check`를 호출, 연락 시나리오가 `schedule_check` 미바인딩이면 `RuntimeError`.

e2e fixture·spec (2개)
- `e2e/manager/fixtures/native-work.ts`: `CONFIRM_LABEL`, `DEFAULT_CONFIRM_LABEL`, `confirmButtonName(kind)` 추가, `acceptNativeWork`가 초안 종류의 버튼을 누름.
- `e2e/manager/tests/agent-goal-progress.spec.ts`: 목표 카드를 제목만이 아니라 방금 접수한 업무 링크(`a[href="/cases/<첫 업무>"]`)로도 좁힘(재실행 격리, 3.4절).

시험 (4개 수정, 1개 신규)
- 수정 `test/unit/test_manager_native_e2e_fixtures.py`: 버튼 이름 표가 제품 `confirmLabel`과 같은지 확인하는 시험 추가(+1), 고정 모델 동기화 시험의 도구 목록에 `schedule_check` 추가.
- 수정 `test/unit/test_manager_plan70_native_browser_gateway.py`: 연락 시험의 도구 목록에 `schedule_check`, 연락 run 마무리 순서 단언, 종결 도구·중복 준비 금지 시험(+1), 미바인딩 거부 시험(+1).
- 수정 `test/integration/test_manager_staff_contact_e2e_graph_pg.py`: 실제 그래프 시험에 `settles` 매개변수 2개 추가. 정상(`settles_commitment`)은 영수증이 `record_result`, `schedule_check`이고 종료 뒤 tick의 다음 due pass가 인계하지 않으며 승인 요청이 pending으로 남는지 확인. 대조(`unsettled_control`)는 이전 시나리오(약속 미처리)가 같은 due pass에서 `handover:attempt_limit`로 승인 요청을 `cancelled`로 만드는지 확인. 기존 후반(승인, 야간 보류, 아침 앱 안 전달 1회)은 정상 쪽에서 그대로 실행.
- 수정 `test/integration/test_manager_staff_contact_e2e_fixture_pg.py`: 고정 모델에 주는 도구 목록에 `schedule_check` 추가.
- 신규 `test/integration/test_manager_round_result_read_pg.py`: 회차 결과 읽기 PG 시험 4건(본인 읽기, 다른 점주 거부, 멤버십 철회 거부, 회차 만료 거부).

임시 파일 (삭제함)
- `playwright.manager.p7gfix.config.ts`: 브라우저 실행용 임시 설정(5번 설계 결정). 실행 뒤 지웠습니다.

## 6. RED 증거
모두 구현 전에 실행해 실패를 확인했습니다. 환경은 공통 규칙의 명령입니다(`UV_PROJECT_ENVIRONMENT`=W의 `.venv`, `PYTHONUTF8=1`, PG는 `storeos_p71_p7gfix`).

1. 브라우저 RED (m21 W 전체 실행): 22 passed, 3 failed. 로그 `W/tmp/plan71-claude-browser-m21all-20261010-185015.log`. 실패 3건의 원인은 3절과 같습니다.
2. 버튼 이름 단위 RED: `uv run --frozen --no-sync pytest test/unit/test_manager_native_e2e_fixtures.py -k browser_accept_helper --tb=short` -> `1 failed, 94 deselected`, EXIT=1. 실패 지점은 `native-work.ts`에 `CONFIRM_LABEL` 표가 없어 `IndexError`(fixture가 버튼 이름 표를 갖지 않음).
3. 연락 게이트웨이 RED: `uv run --frozen --no-sync pytest test/unit/test_manager_plan70_native_browser_gateway.py -k staff_contact --tb=short` -> `3 failed, 2 passed, 18 deselected`. 실패 3건: 준비 후 세 번째 호출이 `schedule_check`가 아니라 `manager_answer`(약속 미처리 종료 재현), 종결 도구 금지 시험의 같은 지점, `schedule_check` 미바인딩 run에서 `RuntimeError`가 나지 않음.
4. 회차 결과 읽기 PG RED: `uv run --frozen --no-sync pytest test/integration/test_manager_round_result_read_pg.py --tb=short` (PG 환경변수 설정) -> `2 failed, 2 passed in 86.59s`, EXIT=1. 실패 2건은 본인 읽기(`assert None is not None`)와 만료 시험의 사전 단언(읽기가 먼저 성공해야 함). 통과한 2건(다른 점주 거부, 멤버십 철회 거부)은 읽기가 아직 None이어서 구현 전에도 통과하는 보안 부정 시험이며, 구현 뒤에는 실제로 읽히는 상태에서 거부를 확인하는 시험이 됩니다.

## 7. GREEN 증거
### 7.1 단위·정적 검증 (작업 트리 `C:/Users/aquap/.codex/worktrees/p71-p7gfix`)
스크립트 `scratchpad/p7gfix_final.sh`, 로그 `scratchpad/p7gfix_final.log`. 환경은 공통 규칙의 명령입니다. 이후 PG 시험 파일 2개를 고쳐 그 부분만 `p7gfix_final2.sh`(로그 `p7gfix_final2.log`)로 다시 실행했고, 정적 검사는 변경 파일 7개로 한 번 더 실행했습니다.

| 검사 | 결과 |
|---|---|
| `ruff check` 변경한 Python 7개 | EXIT=0, All checks passed |
| `ruff format --check` 같은 7개 | EXIT=0, 7 files already formatted |
| `mypy scripts/dev/manager_plan70_demo.py src/infrastructure/persistence/manager_operational_results.py` | EXIT=0, no issues found in 2 source files |
| `web`에서 `pnpm exec tsc --noEmit -p ../e2e/tsconfig.json` (goal-progress spec 수정 뒤 포함) | EXIT=0 |
| `pytest test/unit/test_manager_plan70_native_browser_gateway.py test/unit/test_manager_plan70_demo.py test/unit/test_manager_native_e2e_fixtures.py` | `151 passed in 6.85s`, EXIT=0 (p7g의 148건에서 +3: 버튼 이름 1, 게이트웨이 2) |

### 7.2 PG 시험 (`storeos_p71_p7gfix`)
- 회차 결과 읽기: `test_manager_round_result_read_pg.py` `4 passed in 79.57s`, EXIT=0.
- 읽기 질의를 공유하는 파일의 회귀: `test_manager_operational_results_pg.py`, `test_manager_case_api_pg.py`, `test_manager_goal_progress_pg.py`, `test_manager_activity_pg.py`, `test_manager_native_round_graph_pg.py` 합계 `38 passed in 192.63s`, EXIT=0 (`p7gfix_pg_regress.log`).
- 연락 PG(p7g 시험 갱신 뒤): `test_manager_staff_contact_e2e_fixture_pg.py` + `test_manager_staff_contact_e2e_graph_pg.py` `3 passed in 97.71s`, EXIT=0. 그래프 시험의 두 매개변수(정상, 대조)가 모두 통과했습니다. 대조 매개변수는 약속 미처리 시나리오가 다음 due pass에서 인계되고 승인 요청이 `cancelled`가 되는 것을 실제 DB로 재현하므로, 3.2절의 메커니즘 진단이 맞다는 PG 수준 증거입니다.
- `final.sh`의 첫 PG 묶음(8개 파일)에서는 갱신 전의 p7g 시험 2건이 새 게이트웨이 때문에 실패했습니다(`schedule_check` 미바인딩 `RuntimeError`, 영수증 목록이 `record_result` 하나라는 옛 단언). 시나리오 변경의 직접 결과이고 두 시험을 위처럼 갱신했습니다. 나머지 6개 파일은 같은 실행에서 통과했습니다(`2 failed, 33 passed in 712.43s`).

### 7.3 하네스
`uv run --frozen --no-sync pytest test/harness --tb=short` -> `5 failed, 840 passed, 2 skipped in 442.78s`, EXIT=1. 실패 5건은 모두 `test_memory_citations_resolve.py`이고 원인은 `FileNotFoundError: src/application/use_cases/manager_instruction_conflicts.py`입니다. 이 파일은 W 후보에서도 이미 스테이지된 삭제(`D `)이고 이 흐름이 건드린 파일이 아닙니다. 이 흐름의 변경과 무관한 W 후보의 기존 상태이며 통합 담당이 확인할 항목입니다. 미러·경계·import 순서·라우트 등록부 센서는 통과했습니다.

### 7.4 브라우저 (이 흐름 전용 포트 8120/3120, DB `storeos_dev_plan70_e2e`)
실행: `scratchpad/run_manager_browser_p7gfix.sh <label> [spec...]` (W용 `run_manager_browser.sh`의 `cd` 경로를 이 작업 트리로 바꾼 사본. 공통 환경변수와 `pnpm exec playwright test ... --project=manager`). 임시 설정 `playwright.manager.p7gfix.config.ts`(웹 서버 명령만 `next dev --webpack`으로 교체, 실행 뒤 삭제)를 `--config`로 썼습니다. 사전 조치: `UPDATE tenant_policies SET max_runs_per_day = 1000;`(허용된 한도 조정), DB 시계 `restore`.

| 실행 | 대상 | 결과 | 로그(`scratchpad/`) |
|---|---|---|---|
| 1 (`two`, 버튼·게이트웨이 수정 후, 읽기 수정 전) | `agent-responsibilities` + `agent-staff-contact` | 4 passed, 1 failed (`agent-responsibilities.spec.ts:76`, 3.3절) | `p7gfix-browser-two-20261010-192401.log` |
| 2 (`two2`, 읽기 수정 후) | 같은 두 spec | 5 passed (seed 1 + 4), PLAYWRIGHT_EXIT=0, 5.0분 | `p7gfix-browser-two2-20261010-193959.log` |
| 3 (`all`, 전체) | manager 프로젝트 전체 | 24 passed, 1 failed (`agent-goal-progress`, 3.4절), 18.4분 | `p7gfix-browser-all-20261010-194510.log` |
| 4 (`goal`, 카드 한정 수정 후) | `agent-goal-progress`만 | 2 passed (seed 1 + 1), 같은 제목 목표 5개가 남은 DB에서 통과 | `p7gfix-browser-goal-20261010-200425.log` |
| 5 (`all2`, 최종 전체) | manager 프로젝트 전체(인자 없음) | **25 passed, 0 failed**, PLAYWRIGHT_EXIT=0, 20.9분 | `p7gfix-browser-all2-20261010-200554.log` |

- 웹 서버가 Turbopack 오류로 시작하지 못한 최초 시도는 시험 결과가 아니어서 표에 넣지 않았습니다.
- m21 W 전체 실행의 실패 3건(`agent-responsibilities.spec.ts:35`, `agent-staff-contact.spec.ts:76`, `:119`)이 모두 통과했고 나머지 22개도 통과했습니다. 사전 시연 조건: `STOREOS_MANAGER_DEMO_BUSINESS_DATE`는 실행 스크립트가 KST 오늘로 지정.

## 8. 미완료·위험
1. 연락 준비 도구가 대상 약속을 처리하지 않는 점은 제품 설계 판단 사항으로 남깁니다. 이 흐름은 앱 결함으로 보지 않았습니다(3.2절: Phase 6 규칙이 일관되고 시험으로 고정). 다만 실제 모델이 `manager_prepare_staff_contact`만 부르고 `schedule_check` 같은 마무리 도구를 부르지 않고 끝내면, 다음 tick이 업무를 사람에게 넘기고 방금 만든 승인 요청이 취소됩니다. 실제 에이전트 프롬프트와 도구 설명이 '연락 준비 뒤에도 약속을 처리해야 한다'를 안내하는지는 확인하지 않았습니다. 사용자 판단 필요: 연락 준비 도구가 같은 트랜잭션에서 대상 약속을 처리하게 할지, 프롬프트 안내로 둘지.
2. 회차 결과 읽기 가지는 새 읽기 경로(보안 민감)입니다. 기존 세 가지와 같은 보호를 쓰고 PG 시험 4건으로 확인했지만, 책임이 중지된 뒤에도 과거 회차 결과를 회차 보존 기한(`agent_manager_native_rounds.expires_at`)까지 계속 읽게 하는 정책은 계획서에 명시되어 있지 않습니다.
3. 회차 DTO(`ManagerResponsibilityRoundDTO`)에는 여전히 결과 본문이 없습니다. 점주는 '업무 보기'로 들어가야 결과를 봅니다. 책임 상세에 결과 요약을 직접 보일지는 계획서에 없어 정하지 않았습니다.
4. 브라우저 DB `storeos_dev_plan70_e2e`에 이 흐름의 실행 5회분 행이 쌓였고 `tenant_policies.max_runs_per_day`를 1000으로 올렸습니다. DB 시계는 `restore`로 복원했고(`{"clock": "database"}`), 포트 8120/3120은 비어 있습니다.
5. 브라우저 실행은 webpack 개발 서버로 했습니다. W에서는 `node_modules`가 실제 디렉터리라 Turbopack 기본 설정이며, 이 결과가 Turbopack에서도 같은지는 확인하지 않았습니다. 웹 코드는 바꾸지 않았습니다.
6. `test_memory_citations_resolve.py` 5건 실패는 W 후보의 기존 상태입니다(7.3절).
7. 새 PG 시험 4개는 준비(fixture)가 각각 약 17~20초입니다. 필요하면 한 시험으로 합칠 수 있습니다.
8. 이 흐름이 PG 시험으로 대신 확인하지 못한 것: 책임 상세의 '최근 확인 기록' 화면에서 결과 본문을 보이는 UI(브라우저 spec은 Case 상세 API의 `operational_result`까지만 확인).

## 9. 통합 시 주의
변경 파일 전체 목록 (작업 트리 `C:/Users/aquap/.codex/worktrees/p71-p7gfix`, m21 대비. migration·web·공용 파일 변경 없음)

제품 코드 1개
- `src/infrastructure/persistence/manager_operational_results.py`

e2e 전용 시연 지원 1개 (배포 이미지에 실리지 않음)
- `scripts/dev/manager_plan70_demo.py`

e2e fixture·spec 2개
- `e2e/manager/fixtures/native-work.ts`
- `e2e/manager/tests/agent-goal-progress.spec.ts`

시험 수정 4개, 신규 1개
- 수정 `test/unit/test_manager_native_e2e_fixtures.py`
- 수정 `test/unit/test_manager_plan70_native_browser_gateway.py`
- 수정 `test/integration/test_manager_staff_contact_e2e_graph_pg.py`
- 수정 `test/integration/test_manager_staff_contact_e2e_fixture_pg.py`
- 신규 `test/integration/test_manager_round_result_read_pg.py`

병합 시 주의
- 위 파일 중 `manager_plan70_demo.py`, `test_manager_plan70_native_browser_gateway.py`, `test_manager_staff_contact_e2e_graph_pg.py`, `test_manager_native_e2e_fixtures.py`는 p7g가 만든 파일입니다. 이 흐름의 변경은 m21 후보 위에 쌓았으므로 m21에 바로 적용하면 됩니다.
- 다른 흐름이 `manager_operational_results.py`의 질의에 가지를 더했다면 `_QUERY`의 UNION 가지와 `cur.execute(_QUERY, params * 4)`의 반복 횟수를 가지 수에 맞춰야 합니다.
- 새 PG 시험은 `test_manager_native_round_graph_pg.py`의 보조 함수(`accept_through_the_graph`, `finish_the_proposal_run`, `native_services`, `tick_the_round`, `REVIEW_BODY`)를 import합니다. 이름을 바꾸면 이 시험이 깨집니다.
- `agent-goal-progress.spec.ts`는 카드 선택 3줄만 바뀌었습니다. 다른 흐름이 같은 spec을 고쳤다면 충돌할 수 있습니다.
- 문서는 갱신하지 않았습니다. `docs/agents/e2e-control.md`(버튼 이름 정본, 목표 카드 격리), `TESTING.md` 인벤토리, PLAN_70 Phase 7 진행 기록에 '반복 책임 회차 결과를 업무 상세에서 읽는 가지'를 적는 일은 통합 담당 판단입니다.
- 이 작업 트리에서 브라우저를 다시 실행하려면 `web/node_modules` junction 때문에 Turbopack이 거부하므로 W에서 실행합니다. DB 시계가 고정된 채 남았다면 `uv run --frozen --no-sync python e2e/manager/fixtures/staff_contact.py clock "<admin DSN>" restore`를 먼저 실행합니다.
