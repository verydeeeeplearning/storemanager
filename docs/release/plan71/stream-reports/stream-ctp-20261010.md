# ctp 보고서: 연락 준비 도구의 예약 확인 약속 동시 처리

작업 트리: C:/Users/aquap/.codex/worktrees/p71-ctp (W 후보 m22 복사본)
전용 DB: storeos_p71_ctp (연결 확인함)
배정 migration: 0264 (조사 결과 필요 없어 사용하지 않았습니다. 3절 참고)

## 1. 목표
- 사용자 결정(2026-10-10): 연락 준비 도구 `manager_prepare_staff_contact`가 성공하면 이 run이 처리해야 하는 예약 확인 약속(`case_agent_followup`)을 도구 자체가 처리합니다. 실제 모델이 준비 뒤 `schedule_check` 같은 마무리 도구를 빠뜨려도 다음 tick이 업무를 사람에게 넘기며 승인 대기 연락을 취소하는 일이 없어야 합니다.
- 유지할 규칙: 약속을 처리하지 않고 끝난 예약 확인 run은 사람에게 넘깁니다(Phase 6). 사람이 직접 중지·인계하면 승인 대기 연락은 취소됩니다. 연락 준비가 실패하면 약속을 건드리지 않습니다.

## 2. 현재 상태 확인
코드로 확인한 사실입니다.
1. 취소 경로: 연결된 run이 끝났는데 약속이 아직 active이면 claim이 `run_ended_unapplied` attention이 됩니다(`wakeup_claim_repository.py` claim_due의 `linked` 가지). `consume_manager_agent_inputs.py:119-123`이 `handover_due(reason_code="attempt_limit")`로 넘기고, `handover_due_in_transaction`(`manager_agent_followups.py`)이 `read_contact_authorities`로 찾은 승인 요청을 취소하고 Case를 `NEEDS_TAKEOVER`로 바꿉니다.
2. 약속을 '처리'하는 기존 방법은 두 가지입니다. (a) `schedule_check`: Case의 다음 확인 시각을 바꾸고(`reschedule_manager_case_recheck`) 같은 트랜잭션에서 원장이 같은 목적의 active 약속을 supersede합니다(`wakeup_repository._schedule_case`). (b) Case가 monitoring을 떠나는 도구(`complete_case`, `ask_owner`, `handover`): DB 트리거 `cancel_wakeups_when_case_leaves_monitoring`가 약속을 cancelled로 닫습니다. 원장에는 `consumed`도 있지만 재확인(K06)과 책임 회차가 쓰는 어휘이고, `case_agent_followup`에는 쓰이지 않습니다.
3. DB 불변식: monitoring Case의 `next_check_at`이 바뀌면 같은 트랜잭션 끝에 그 시각의 active 약속이 정확히 있어야 합니다(`require_recheck_commitment`, 0147·0186). 약속만 닫고 Case를 그대로 두면 `next_check_state`가 `unregistered`('다시 확인할 일정이 등록되지 않았어요', `web/lib/case-labels.ts`)로 보이고, 승인 결과를 다시 볼 약속이 없어집니다.
4. 승인 검증의 Case 버전 사슬: 연락 준비가 묶은 `case_version` 뒤에 생긴 Case 버전 변화는 같은 Case의 비종결 영수증으로 이어져야 합니다(`manager_staff_contact._validate_case_and_run`). 따라서 도구가 Case를 바꾸면 반드시 비종결 `schedule_check` 영수증이 있어야 합니다. `agent_manager_case_tool_receipts`는 DB 제약으로 action이 5개로 닫혀 있고 `schedule_check` 영수증은 같은 source_ref의 `case_agent_followup` 약속을 요구합니다(0186 commit 트리거).
5. 연락 준비(`PostgresManagerStaffContacts.prepare`)는 두 단계입니다. 준비본 INSERT 트랜잭션과, 별도 연결을 여는 승인 stager(`PostgresApprovalStager`)입니다. 승인 stager는 같은 트랜잭션에 넣을 수 없습니다.
6. 약속과 run의 연결은 `agent_wakeup_claims(status='linked', run_id)`입니다. 원천 수신(회신 깨우기 등)으로 열린 run에는 연결된 약속이 없습니다.

## 3. 설계 결정
1. 닫기 대신 후속 약속으로 대체합니다(사용자 선택지 중 후자). 근거는 2절 2·3번입니다. 기존 어휘 안에서 '처리'는 supersede이고, Case와 원장이 한 쌍으로 움직이는 방식만 DB 불변식을 지킵니다. 대체 약속은 같은 목적 `case_agent_followup`, 사유 코드 `contact_approval_wait`(모델이 직접 예약한 `agent_next_check`와 구분)입니다.
2. 대체 약속의 시각은 연락 기간이 끝나는 때(`window_end`)입니다. 승인 검토도 그때 만료되므로 그 뒤 에이전트가 결과를 다시 봅니다. 다음 확인 규칙(300초 이상, 366일 이내)과 접수 보존 기한 전이라는 조건은 `schedule_check`와 같게 맞췄고, 순수 함수 `plan_contact_wait_due`(domain)가 시각을 정합니다. 조건을 지킬 수 없으면(보존 기한이 300초 안에 끝남) None이고 약속을 건드리지 않습니다. 이때는 기존 규칙대로 사람에게 넘어갑니다.
3. 승인 대기 동안 Case는 사람에게 넘어가지 않습니다. Case는 monitoring으로 남고 다음 확인 시각이 대체 약속과 같습니다. 승인·거절·만료 뒤 흐름(회신 깨우기, 만료 처리)은 이 변경이 건드리지 않습니다. 사람의 중지·인계는 Case가 monitoring을 떠나므로 DB 트리거가 대체 약속도 닫고, 기존 코드가 승인 대기 연락을 취소합니다(시험 `test_human_stop_or_takeover_before_release_cancels_the_unsent_contact`는 그대로 통과합니다).
4. 처리 대상은 이 run에 연결된 active 약속 하나뿐입니다(`agent_wakeup_claims.status='linked' AND run_id=이 run`). 연결된 약속이 없는 run(원천 수신 등), Case가 monitoring이 아님, 접수 스냅샷이 없음에는 아무것도 바꾸지 않습니다. `schedule_check`는 모델이 고른 시각으로 어떤 active 약속이든 대체하지만, 도구가 자동으로 하는 처리는 이 run이 소비하는 약속에 한정합니다.
5. 같은 run에서 모델이 `schedule_check`를 이어 부르면 기존 supersede 규칙으로 대체 약속이 다시 대체됩니다. active 약속은 항상 1개이고 두 영수증 모두 비종결이라 승인 검증 사슬이 유지됩니다(시험 고정).
6. 같은 트랜잭션이 아니라 같은 도구 호출 안의 별도 트랜잭션에서 처리합니다. 사용자 결정 문구는 '같은 트랜잭션'이었으나, 준비본 INSERT와 승인 stager는 원래 서로 다른 연결(2절 5번)이라 승인 요청까지 포함해 한 트랜잭션으로 묶을 수 없습니다. 준비본 INSERT와 같은 트랜잭션에 넣으면 승인 stager가 실패할 때(예: 검토 기한 만료, 일정 입력 변경) 승인 요청 없이 약속만 처리된 상태가 남고 업무가 조용히 기다립니다. 승인 요청이 만들어진 뒤에 처리하면 stager 실패는 약속을 건드리지 않으므로 기존대로 사람에게 넘어갑니다. 처리 자체는 하나의 원자적 트랜잭션입니다(Case 변경, 영수증, 원장 supersede). 두 도구 호출 사이에서 tick이 끼어들 수 없는 이유: 연결된 run이 아직 끝나지 않아 claim_due가 그 약속을 건드리지 않습니다.
7. 재실행 안전: 처리 영수증의 도구 호출 ID는 원 호출 ID의 해시로 파생해 결정적이므로 같은 호출의 재실행(준비본 replay 포함)은 같은 약속을 돌려주고 영수증을 늘리지 않습니다. 준비본과 승인 요청 사이 또는 승인 요청과 처리 사이에 프로세스가 죽은 경우 재실행이 이어서 처리합니다.
8. 구조: 도메인 순수 함수 `plan_contact_wait_due`와 사유 코드 상수, 새 포트 `ManagerContactFollowupSettlementPort`(기존 포트 모듈 `manager_staff_contact.py`에 추가. `ports/__init__.py`는 건드리지 않음), 유스케이스 `ManagerStaffContacts`가 선택 인자 `followup_settlement`를 받아 준비 성공 뒤 호출, 구현은 `PostgresManagerAgentFollowups.settle_followup_for_pending_contact`(영수증·원장·잠금 순서를 `schedule_check`와 공유), 조립은 `manager_agent.py`의 도구 조립 한 곳입니다. migration 0264는 필요 없습니다(영수증 action 어휘를 늘리지 않고 기존 `schedule_check`·`case_agent_followup`·사유 코드를 씁니다).
9. 시연 게이트웨이(`scripts/dev/manager_plan70_demo.py`): `schedule_check` 호출을 남겼습니다. `schedule_check`가 바인딩된 run에서는 호출하고(모델이 마무리를 직접 하는 흐름), 바인딩되지 않은 run에서는 건너뜁니다(빠뜨린 흐름). 이전의 '바인딩 없으면 RuntimeError' 거부는 없앴습니다. 두 흐름 모두 단위 시험과 실 그래프 PG 시험이 고정합니다.

## 4. 변경 파일
작업 트리 `C:/Users/aquap/.codex/worktrees/p71-ctp`. migration 없음, web 파일 변경 없음, `ports/__init__.py`·`generated.ts` 변경 없음. 모든 파일의 줄바꿈은 기존과 같이 유지했습니다(작업 트리 CRLF, git은 `*.py text eol=lf`).

제품 코드 (5개)
- `src/domain/entities/manager_agent_followup.py`: 상수 `CONTACT_WAIT_REASON`, 순수 함수 `plan_contact_wait_due(wait_until, now, retained_until)` 추가(`complete_manager_agent_case` 바로 앞).
- `src/domain/interfaces/ports/manager_staff_contact.py`: 새 Protocol `ManagerContactFollowupSettlementPort` 추가(기존 `ManagerStaffContactPort`는 그대로).
- `src/application/use_cases/manager_staff_contact.py`: `ManagerStaffContacts.__init__`에 선택 인자 `followup_settlement=None` 추가, `prepare`가 준비 성공 뒤 `settle_followup_for_pending_contact(context, prepared.case_id, wait_until=prepared.window_end, tool_call_id=...)` 호출.
- `src/infrastructure/persistence/manager_agent_followups.py`: `PostgresManagerAgentFollowups.settle_followup_for_pending_contact` 추가(`_followup_loop_reason` 바로 앞), `_schedule_in_transaction`에 `reason_code` 인자(기본 `agent_next_check`) 추가, TYPE_CHECKING 포트 적합성 함수 1개.
- `src/infrastructure/composition/manager_agent.py`: 도구 조립 한 곳(`ManagerStaffContacts(...)` 호출)에 `followup_settlement=services.followups` 한 줄과 주석.

e2e 전용 시연 지원 (1개)
- `scripts/dev/manager_plan70_demo.py`: `_contact_step(..., *, follow_up=True)`, `schedule_check`가 바인딩된 run에서만 호출, 미바인딩 `RuntimeError` 거부 삭제, 주석 갱신.

시험 (수정 4개, 신규 2개)
- 신규 `test/integration/test_manager_staff_contact_settlement_pg.py`: 실 PG·실 Case·실 run 시험 8건(6절).
- 신규 `test/unit/application/test_manager_staff_contact_settlement.py`: 유스케이스 호출 순서 시험 5건(준비 뒤 `window_end`로 호출, 준비 거절 시 미호출 2건, 설정 없음, 처리 실패를 숨기지 않음).
- 수정 `test/unit/domain/test_manager_agent_followup.py`: `plan_contact_wait_due` 시험 12건(매개변수 포함).
- 수정 `test/unit/test_manager_plan70_native_browser_gateway.py`: 미바인딩 거부 시험을 '`schedule_check` 없이 준비, 기록, 답변으로 끝남' 시험으로 교체, 주석 갱신.
- 수정 `test/integration/test_manager_staff_contact_e2e_graph_pg.py`: 매개변수 `settles`(2)를 `mode`(3: `with_schedule_check`, `without_schedule_check`, `settlement_disabled_control`)로 바꾸고 단언을 새 결정에 맞춤.
- 수정 `test/integration/test_manager_staff_contact_native_pg.py`: fixture 반환 객체에 `tools=tools` 한 줄 추가(새 시험이 같은 fixture를 재사용).

## 5. RED 증거
환경은 공통 규칙의 명령(`UV_PROJECT_ENVIRONMENT`=W의 `.venv`, `PYTHONUTF8=1`, PG는 `storeos_p71_ctp`)입니다. 구현 전에 실행했습니다.
1. 시연 게이트웨이: `uv run --frozen --no-sync pytest test/unit/test_manager_plan70_native_browser_gateway.py -k staff_contact --tb=short` -> `1 failed, 4 passed, 18 deselected`, EXIT=1. 실패: `RuntimeError: native contact scenario lacks its bound schedule_check tool`(새 시험은 `schedule_check` 없이 끝나야 함).
2. 도메인: `pytest test/unit/domain/test_manager_agent_followup.py` -> 수집 오류 `ImportError: cannot import name 'plan_contact_wait_due'`, EXIT=2.
3. 실 그래프 PG(동작 RED): `pytest test/integration/test_manager_staff_contact_e2e_graph_pg.py --tb=short` -> `3 failed in 71.70s`, EXIT=1.
   - `with_schedule_check`: 영수증이 `record_result`로 시작(`At index 0 diff: ('record_result', False) != ('schedule_check', False)`). 도구가 약속을 처리하지 않음.
   - `without_schedule_check`: 시연 게이트웨이 호출 인자 불일치 `AgentNodeFailure (TypeError)`(시험의 대체 함수가 새 인자를 받지 못함. 이후 시험 대체 함수를 고침).
   - `settlement_disabled_control`: `AttributeError: ... has no attribute 'settle_followup_for_pending_contact'`(구현 전).
   약속을 처리하지 않고 끝난 run이 같은 due pass에서 `handover:attempt_limit`로 승인 요청을 `cancelled`로 만드는 동작은 p7gfix의 대조 매개변수가 이미 실 PG로 재현했습니다. 이번 `settlement_disabled_control`이 그 재현을 새 구조에서도 유지합니다(6절).
4. 서비스 수준 PG: `pytest test/integration/test_manager_staff_contact_e2e_graph_pg.py test/integration/test_manager_staff_contact_settlement_pg.py --tb=short`(그래프 3 + 정책 8) -> `10 failed, 1 passed in 119.82s`, EXIT=1. 정책 시험 7건은 `TypeError: ManagerStaffContacts.__init__() got an unexpected keyword argument 'followup_settlement'`로 실패했고, 대조 매개변수 `unsettled_control`은 설정 전 동작을 검증하므로 처음부터 통과했습니다.

## 6. GREEN 증거
### 6.1 단위·정적
| 검사 | 결과 |
|---|---|
| `pytest test/unit/agents/test_manager_operational_runner.py test/unit/api/test_manager_agent_questions_api.py test/unit/application test/unit/domain/test_manager_agent_followup.py test/unit/infrastructure/test_manager_agent_{action_choices,case_notes,check_activation,check_recovery,deadline_fallback,followups,terminal_recovery}.py test/unit/infrastructure/test_manager_round_completion.py test/unit/outbox/test_aggregate_dispatch.py test/unit/test_manager_native_e2e_fixtures.py test/unit/test_manager_plan70_native_browser_gateway.py test/unit/test_manager_plan70_demo.py` | `596 passed in 13.65s`, UNIT_EXIT=0 |
| `ruff check` 변경한 Python 12개(제품 6, 시험 6) | EXIT=0, All checks passed |
| `ruff format --check` 같은 12개 | EXIT=0, 12 files already formatted |
| `mypy`(변경 소스 5개 + `scripts/dev/manager_plan70_demo.py`) | `Success: no issues found in 6 source files` |
| 새 유스케이스 시험 파일 `ruff check`·`ruff format --check` | All checks passed, 1 file already formatted |

### 6.2 PG 시험 (`storeos_p71_ctp`)
- 새 정책 시험 8건(`test_manager_staff_contact_settlement_pg.py`): 모두 통과(`8 passed in 54.53s`, EXIT=0). 고정하는 내용:
  1. 준비 성공 뒤 이 run의 약속이 superseded가 되고 active 약속이 1개(`contact_approval_wait`, 시각 = 연락 기간 끝 `window_end` 정확히 일치), Case는 monitoring 유지, `next_check_at`이 새 약속과 같고 Case 버전이 준비 버전 + 1, 비종결 `schedule_check` 영수증 1건(`before_version`=준비 버전, `result_ref`=`wakeup:<새 약속>`), 승인 요청 pending.
  2. `settled`: run이 끝난 뒤 due pass(`claim_due`)가 아무것도 반환하지 않음. `unsettled_control`: 같은 run을 설정 없이 두면 claim이 `attention`, `run_ended_unapplied`가 됨(대조는 실제 `claim_due`를 호출).
  3. 처리 뒤 점주가 승인하고 낮 시간에 배달하면 2건 전달(Case 버전 사슬 유지). active 약속은 1개.
  4. 준비 뒤 모델이 `schedule_check`를 추가로 불러도 약속 3행이 `[superseded, superseded, active]`로 active 1개, 영수증 둘 다 비종결, 이후 승인·전달 성공.
  5. 같은 도구 호출의 재실행은 같은 결과를 돌려주고 영수증 1건, 승인 요청 1건.
  6. 준비가 실패하면(야간만 포함하는 연락 기간) `InvalidValue`, 약속·Case·영수증·승인 요청 모두 변화 없음.
  7. 이 run에 active 약속이 없으면(약속을 cancelled로 닫아 둔 상태) 처리하지 않고 Case와 영수증도 변화 없음.
- 실 그래프 시험(`test_manager_staff_contact_e2e_graph_pg.py`) 3개 매개변수 모두 통과(`3 passed in 107.01s`, EXIT=0):
  - `with_schedule_check`: 영수증 순서 `schedule_check`(도구), `record_result`, `schedule_check`(모델), active 약속 1개, 모델의 예약이 도구의 대체 약속을 supersede, 다음 due pass에서 인계 0건.
  - `without_schedule_check`: 영수증 `schedule_check`, `record_result`. 마무리 도구 없이 끝난 run도 다음 due pass에서 인계 0건이고 승인이 pending, active 약속 시각이 현재 기준 35~36시간 뒤. 이후 승인, 야간 보류, 아침 앱 안 전달 1회.
  - `settlement_disabled_control`: 도구 설정을 끈 같은 시나리오는 `handover:attempt_limit`로 승인 요청이 `cancelled`.
- 직원 연락·후속 확인 PG 전체 묶음: `pytest test/integration/test_manager_staff_contact_*_pg.py test/integration/test_manager_contact_*_pg.py test/integration/test_manager_agent_followups_pg.py test/integration/test_manager_followup_loop_guard_pg.py --tb=short` -> `204 passed in 2186.48s (0:36:26)`, PYTEST_EXIT=0(스크립트 `scratchpad/ctp_pg.sh`, 로그 `ctp_pg.log`. 종료 때 psycopg 풀 로깅 오류 메시지가 출력되지만 시험 결과와 무관). 이 묶음에 `test_human_stop_or_takeover_before_release_cancels_the_unsent_contact`(stop, takeover 2건)가 변경 없이 포함되어 통과했습니다.
- 이 묶음 실행 뒤 docstring 줄 길이(ruff E501)만 고쳤고, 다음을 다시 실행했습니다: `pytest test/integration/test_manager_staff_contact_settlement_pg.py test/integration/test_manager_staff_contact_e2e_graph_pg.py test/integration/test_manager_staff_contact_e2e_fixture_pg.py test/integration/test_manager_staff_contact_native_pg.py` -> `27 passed in 490.95s`, EXIT=0.

### 6.3 하네스
`pytest test/harness --tb=short` -> `6 failed, 875 passed, 2 skipped in 353.36s`, HARNESS_EXIT=1(스크립트 `scratchpad/ctp_h.sh`, 로그 `ctp_h.log`). 실패 6건은 이 흐름의 변경과 무관한 W 후보 m22의 기존 상태입니다.
- `test_memory_citations_resolve.py` 5건: `FileNotFoundError: src/application/use_cases/manager_instruction_conflicts.py`(p7gfix 보고서 7.3절과 같은 원인).
- `test_korea_timezone_single_source.py::test_the_sql_side_matches_what_we_declared` 1건: `src/infrastructure/persistence/sales_import_repository.py`가 SQL로 한국 날짜를 정하는 새 자리라고 보고. 이 흐름은 그 파일을 건드리지 않았습니다. 이 시험 파일은 W와 이 트리가 서로 다르므로(`diff -rq` 확인) W에서 이미 다르게 고쳐졌을 수 있습니다.
- 클린 아키텍처 경계, import 순서, 미러, 라우트 등록부 센서는 통과했습니다.

## 7. 미완료·위험
1. 브라우저(Playwright) 시험은 실행하지 않았습니다(공통 규칙). `e2e/manager/tests/agent-staff-contact.spec.ts`와 `fixtures/staff-contact.ts`는 영수증 개수나 약속을 단언하지 않아 충돌하지 않을 것으로 읽었으나 실행 증거는 없습니다. 통합 담당이 W에서 실행해야 합니다. 시연 게이트웨이는 `schedule_check`가 바인딩되어 있으므로 브라우저 run은 도구의 대체 약속을 모델의 24시간 예약이 다시 대체하는 흐름입니다.
2. 대체 약속이 실제로 연락 기간 끝에 새 run을 여는지는 시계를 움직이는 PG 시험으로 확인하지 못했습니다(약속 시각은 DB 트리거로 고정되어 있어 시험이 당길 수 없습니다). 대신 약속이 Case의 `next_check_at`과 정확히 같고 일반 `schedule_check` 약속과 같은 코드·상태 어휘를 쓴다는 점(시험 고정)이 근거입니다.
3. 연락 준비와 처리 사이에 별도 트랜잭션이 있습니다(3절 6번). 승인 요청까지 만든 뒤 처리 트랜잭션이 실패하면 도구가 오류를 돌려주고(숨기지 않음) 약속은 처리되지 않은 채 남습니다. 모델이 같은 호출을 다시 부르면 이어서 처리되고, 새 호출 ID로 다시 부르면 기존 규칙('run당 연락 1건')으로 거부됩니다. 이 경우 run이 끝나면 기존대로 사람에게 넘어가며 승인 대기 연락이 취소됩니다(안전한 방향). 모델이 `schedule_check`를 직접 불러도 복구됩니다.
4. 보존 기한(접수 스냅샷)이 300초 안에 끝나는 경우에는 처리하지 않습니다(`plan_contact_wait_due`가 None). 기존 규칙대로 사람에게 넘어갑니다. 그 시점은 접수 권한이 끝나는 때라 승인된 연락도 어차피 발송 검증을 통과하지 못합니다.
5. 활동 기록(`manager_activity`)과 영수증에는 도구의 처리가 모델의 `schedule_check`와 같은 action(`schedule_check`)으로 남습니다(DB 제약이 action 5개로 닫혀 있고 migration 0264를 쓰지 않으려는 선택). 사유는 약속의 `reason_code=contact_approval_wait`로 구분합니다. 후속 확인 횟수 상한(24시간 48회)의 영수증 집계에는 이 처리도 1회로 들어갑니다. 연락 준비는 run당 1회라 도구의 처리도 run당 최대 1회입니다.
6. 도구가 약속을 대체하는 대상은 이 run에 연결된 active 약속뿐입니다. 원천 수신(회신 깨우기)으로 열린 run이 연락을 준비하면 연결된 약속이 없어 기존과 같습니다(Case에 이미 있는 다른 active 약속도 건드리지 않음).
7. 새 PG 시험 8건은 fixture 준비가 각각 약 7초이며 전용 DB 하나에서 순서대로 도는 전제입니다.

## 8. 통합 시 주의
변경 파일 전체 목록은 4절입니다. migration·web·`ports/__init__.py`·`generated.ts`는 변경하지 않았습니다.

공용 파일(다른 흐름과 겹칠 수 있는 파일)
- `src/infrastructure/composition/manager_agent.py`: 도구 조립 함수 안 `if operational and services.staff_contacts is not None:` 블록의 `ManagerStaffContacts(...)` 호출에 키워드 인자 `followup_settlement=services.followups`와 주석 2줄만 추가했습니다. 다른 흐름이 같은 호출 인자를 바꾸면 이 한 줄을 다시 붙입니다.
- `src/infrastructure/persistence/manager_agent_followups.py`: (1) import 두 곳(`CONTACT_WAIT_REASON`, `plan_contact_wait_due`, TYPE_CHECKING 포트), (2) 새 메서드 `settle_followup_for_pending_contact`(`schedule_check` 아래, `_followup_loop_reason` 위), (3) `_schedule_in_transaction`의 시그니처 끝 `reason_code: str = "agent_next_check"`와 `_ledger._schedule_case(reason_code=reason_code)`, (4) 파일 끝 TYPE_CHECKING 적합성 함수 1개. `schedule_check`·`record_result`·`_hold_in_transaction` 같은 기존 로직은 건드리지 않았습니다. 다른 흐름이 이 파일(특히 `_schedule_in_transaction`, `handover_due_in_transaction`)을 바꾸면 위 네 구간만 병합합니다.
- `src/domain/entities/manager_agent_followup.py`: `complete_manager_agent_case` 바로 앞에 상수와 함수만 추가했습니다(기존 정의 변경 없음).
- `src/domain/interfaces/ports/manager_staff_contact.py`, `src/application/use_cases/manager_staff_contact.py`: 이 흐름만 쓰는 파일에 가깝습니다. 유스케이스 생성자에 선택 인자 하나가 늘었으므로 `ManagerStaffContacts(`를 직접 만드는 다른 코드(시험 fixture 포함)는 기본값 None으로 그대로 동작합니다.
- `scripts/dev/manager_plan70_demo.py`: `_contact_step`의 시그니처(키워드 인자 `follow_up`)와 `complete`의 연락 분기 호출만 바뀌었습니다. p7gfix가 바꾼 같은 함수와 겹치면 `follow_up` 인자와 미바인딩 시 건너뜀 두 가지만 다시 반영합니다. p7gfix의 단위 시험 `test_staff_contact_run_refuses_to_start_without_the_settling_tool`은 이 흐름에서 교체했으므로 병합 때 이 시험이 되살아나지 않게 합니다.
- 시험 병합: `test_manager_staff_contact_e2e_graph_pg.py`는 p7gfix가 바꾼 같은 파일입니다(매개변수 `settles` -> `mode`로 바뀜). 통합 때는 이 흐름의 버전(`mode` 3개)을 채택합니다. `test_manager_staff_contact_native_pg.py`는 fixture 반환 객체에 `tools=tools` 한 줄만 추가했습니다.

행동 변화 요약(통합 담당 확인용)
- 약속에 연결된 예약 확인 run이 `manager_prepare_staff_contact`에 성공하면 Case는 monitoring으로 남고, `case_agent_followup` active 약속이 연락 기간 끝 시각의 `contact_approval_wait` 약속 1개로 바뀝니다. Case 버전이 1 오르고 비종결 `schedule_check` 영수증이 1건 생깁니다. 승인 요청은 pending으로 유지되고 승인 검증 사슬도 유지됩니다.
- 그 외(연결된 약속이 없는 run, 접수 보존이 300초 안에 끝남, 준비 실패)는 이전 동작과 같습니다.
