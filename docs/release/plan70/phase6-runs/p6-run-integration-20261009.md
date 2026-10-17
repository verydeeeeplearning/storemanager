# Phase 6 통합 실행 기록

2026-10-09에 coordinator의 통합 실행권을 인수했습니다. 작업 위치는 Phase 6 worktree `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`입니다. PG는 `storeos_plan70_phase6_k05`(loopback 55468), 브라우저는 `storeos_dev_plan70_e2e`(같은 loopback)를 사용합니다. 보호된 `storeos_dev_plan68_e2e`, hosted·외부 DB와 실제 외부 발송을 사용하지 않습니다.

현재 Phase 6은 완료 전입니다. 단위 시험 또는 일부 PG의 통과만으로 요구사항을 완료 처리하지 않습니다. PG와 브라우저는 한 프로세스씩 순서대로 실행하고, 실행 중에는 모든 담당자가 worktree의 소스·시험·문서를 동결합니다. 이미 적용한 0186~0190은 수정하지 않으며 SQL 수리는 forward migration으로만 처리합니다.

## 인수한 실행 증거

| 실행 | 실제 결과 | 판정 |
|---|---|---|
| 최초 Phase 6 PG cohort | 21 failed, 27 passed, 41 errors; 225.35초 | 실패. 공통 생성자·metadata·initial_context fixture 수리를 진행했습니다 |
| 이후 92건 cohort | 94%에서 실행 handle/process가 사라졌으며 종료 요약이 없음 | 중단. 전체 통과 또는 완료 증거로 세지 않습니다 |
| root의 followups·operational recovery 집중 PG | 5 failed, 11 passed; 112.88초 | 실패. 원자 commit guard, service epoch fixture와 살균된 예외 계약을 수리합니다 |

이전 두 PG 로그는 Primary의 `tmp/plan70-p6-pg-cohort-20261009.log`, `tmp/plan70-p6-followup-recovery-focus-20261009.log`입니다. 새 실행 로그는 이 worktree의 `tmp/`에 저장합니다. 서로 다른 후보나 실행의 통과 수를 합산하지 않습니다.

## 실제 원자 commit 진단

`tmp/plan70-p6-atomic-diagnostic-20261009.log`는 전용 DB에서 단독 실행한 precommit 진단입니다. session 18155는 exit 0으로 끝났으며 2 passed, 11.45초입니다. 이 숫자는 기능 완료 시험의 통과 수가 아니라 진단 실행 결과입니다.

complete_case·ask_owner의 실제 변이를 수행한 뒤 commit 전에 Case/receipt/event/run을 조회했습니다. 두 action 모두 Case version과 event가 맞았고 input·receipt TTL, 현재 lease와 producer/자기 stop 결속도 유효했습니다. `to_jsonb(c) @> result_case`는 거짓이며 다른 필드는 같고 `opened_at` 표현만 달랐습니다. ask_owner의 실제 private note도 존재했습니다. 두 변이는 진단 뒤 rollback했고 도구 receipt 0건을 확인했습니다. 비공개 값은 출력하지 않고 boolean과 필드 이름만 기록했습니다.

원래 receipt bytes/hash를 바꾸지 않고 timestamp의 같은 시각을 typed SQL로 검사하는 forward 0189를 수리 담당자가 준비합니다. 나머지 Case/event/result/lease/자기 stop 조건은 유지하고 필드누락·잘못된 타입·다른 시각의 반대 대조를 둡니다. 진단용 임시 시험 파일은 실행 종료 뒤 제거했습니다.

별도로 service 철회 fixture는 `active=false`와 함께 정본 epoch를 1 올립니다. operational recovery PG의 주입 RuntimeError는 driver가 `AgentNodeFailure`로 살균하므로 그 정확한 오류 종류를 기대하도록 고칩니다. 실제 저장된 mutation·새 claim·durable END·provider/tool 재호출 0회 단언은 유지합니다.

## 0189 적용 후 집중 PG

`tmp/plan70-p6-0189-focus-20261009.log`에 기록했습니다. `uv run --frozen --no-sync pytest test/integration/test_manager_agent_followups_pg.py test/integration/test_manager_agent_operational_recovery_pg.py test/integration/test_manager_agent_case_tool_commit_pg.py --tb=short`는 session 90789, exit 1, **3 failed·23 passed, 164.22초**로 끝났습니다. 이 실행부터 0189도 적용된 SQL로 고정합니다.

새 atomic commit PG 10건은 모두 통과했습니다. 같은 opened_at 순간을 다른 offset으로 저장한 완료·질문은 commit되고, 필드누락·null·숫자·naive·다른 시각·다른 Case JSON은 실제 변이·receipt 없이 rollback됐습니다. 기존 완료·질문의 atomic commit 실패와 service 철회 fixture도 해결됐습니다.

남은 실패는 `pending_questions`가 현재 실제 질문을 반환하지 않는 1건과 복구 PG의 호출 횟수 단언 2건입니다. 후자는 설치본 `ScriptedChatModel`이 입력 list를 복사하는 것을 확인했습니다(`model.calls is supplied`가 false). 실제 model 객체의 calls를 검사하도록 fixture를 고치며, 실제 Case commit·원래 claim과 새 claim·durable END의 단언을 줄이지 않습니다. 질문 목록은 현재 역할·Case·TTL과 pending predicate의 정확한 경계를 별도로 수리합니다. 이 작업 중에는 PG와 브라우저를 실행하지 않습니다.

## 요구사항과 남은 증거

| PLAN_70 | 구현·시험 경계 | 완료 판정에 필요한 실제 증거 |
|---|---|---|
| 6.1 | schedule/result/complete/ask_owner/handover의 실제 bound tools·현재 source/lease·완료 계약 | followups·confirmation·recovery PG, 도구 schema/runtime·실제 그래프 회귀. 예약은 검토된 운영 TTL 안에서만 허용합니다 |
| 6.2 | native due·지원 원천→actual Case/run; 미지원 원천 선격리·사람 소유 거부 | operational inputs·confirmation wakeup·조립 PG 및 실제 source 조회·원천 hash/날짜 대조 |
| 6.3 | 같은 업무 행동의 세 번째 선택→정본 인계·자기 run 취소. 일반 30/20 폭주 제동은 별도입니다 | durable 선택 증거·실제 첫 두 handler/세 번째 handler 0·새 wakeup/재시작/재생·현재 권한 PG, 실제 그래프 END 및 outer cancellation CAS |
| 6.4 | Case 중지 뒤 진행 run의 다음 호출 차단·약속 종료 | 실제 control/followups PG와 native agent-work-controls 브라우저 |
| 6.6 | 새 확인 purpose·취소 trigger·중지/인계 후 active 약속 0 | 실제 migration·ledger/control PG |
| 6.5 | 충돌 질문·private owner decision wait; 일반 새 메시지로 자동 재개하지 않음 | 질문·권한·기한 PG와 실제 owner-question 브라우저 |
| 6.7 | 플래그로 native tools·due/source dispatch 연결 | 실제 composition PG, 플래그 회귀와 고정 Gateway가 표시된 native 브라우저 |
| 6.8 | 활동·현재 Case/run/약속·승인·private 결과/질문 읽기 | activity·retention/results PG, 활동·완료 확인·질문·결과 브라우저, API/BFF/UI 계약 |
| 6.9 | 기존 마감 alert와 원천의 같은 commit·준비상태/unknown; manager off의 단순 알림 | deadline service·source/results PG 및 manager-off 회귀. source-only 정보 업무는 서명 계약을 만들어 완료하지 않습니다 |
| PG 게이트 | 재개·원천 사건·업무 제어의 현재 구현 후보 | 완결된 Phase 6 PG cohort |
| agent-work-controls | 실제 native 업무 제어와 기존 제어 회귀 | 단독 프로세스의 완료된 named browser flow |
| agent-margin-reobserve | 실제 원천 저장→같은 Case의 native 조회·기록 | 단독 프로세스의 완료된 named browser flow |
| 활동·완료확인·질문·결과 browser | 실제 API/BFF/UI·private 원천과 고객 표시 | 새 고객 흐름의 완료된 browser 명령 |
| verify:full | 전체 정적/단위/웹/빌드/보안 | browser 종료 뒤 마지막 clean full 명령 |

다음 실행 순서는 원자 commit 수리→followups/recovery 집중 PG→Phase 6 PG cohort→native browser gate→verify:full→요구사항 감사입니다. 실패하면 해당 trace로 원인을 확인하고 수리 뒤 필요한 범위만 재검증합니다. 마지막 전체 게이트가 끝나기 전에는 Phase 6 checkbox를 완료로 바꾸지 않습니다.

## 소유권과 실행 제어

integration 담당만 PG·browser·migration 적용을 실행합니다. followup 담당은 atomic receipt guard·forward 0189·service fixture의 좁은 수리를 맡습니다. UI 담당은 native 마진 재확인·actual native control oracle·활동/완료확인/질문/결과 브라우저 후보와 synthetic Gateway 시나리오를 맡습니다. 담당자의 freeze ready를 모두 받은 뒤 실행하며 실행 종료 뒤에만 다음 편집을 엽니다.

Phase 6의 전체 구현·요구사항 감사·gates를 먼저 끝낸 뒤 Phase 7의 7.1~7.10으로 이어갑니다. Phase 7의 기준선은 기존 mapping/boundary 메모와 별도 quiet-time helper commit `a260d377`이며 현재 Phase 6 worktree에 미리 cherry-pick하지 않습니다. Grade 4 및 실제 사용자 결정이 필요한 부분은 concrete 결과와 함께 root에 보고하고 root가 확인 절차를 맡습니다.

## 질문 목록·재시작의 후속 집중 실행

`tmp/plan70-p6-question-recovery-focus-20261009.log`의 session 27708은 exit 1, **3 failed·6 passed, 58.98초**로 끝났습니다. 명령은 기존 질문 PG 1건, operational recovery 파일과 pending_questions 파일을 함께 실행했습니다. 원래 질문과 새 owner/HQ/store_manager 목록, 역할 철회·자연 만료는 통과했습니다. 새 head 부정 시험은 NEEDS_TAKEOVER Case에 허용되지 않는 stop 전이를 요청한 fixture 오류였습니다. 실제 resume와 Case CAS로 head를 바꾸도록 수정합니다.

복구 2건은 첫 모델 호출과 실제 완료 commit까지 통과했으며, 바로 다음 claim이 0인 자리에서 실패했습니다. 정본 queue는 버려진 lease의 만료 시각부터 30초를 보류합니다. fixture는 이 정책을 바꾸지 않고 먼저 claim 0과 실제 retry_not_before·failure count 1을 확인한 뒤 DB 시각으로 기다립니다. 원래 30초 실행 입력도 자연 만료시켜, 오래 보존된 정확한 terminal receipt만으로 durable END를 마치는 경계를 다시 검사합니다. 이 변경은 PG 재실행 전 후보입니다.

## 같은 행동의 세 번째 선택

설계의 세 번째 업무 행동과 일반 30/20 폭주 제동이 서로 다른 규칙임을 확인했습니다. 공통 pure helper를 Primary `267dac1b`의 코드 3파일에서 가져왔으며 WT의 관련 domain·Clean Architecture 시험은 **35 passed, 2.80초**입니다. 새로운 선택 증거는 Case에 결속한 immutable witness로 구현하며 결정 원장을 만들지 않습니다. read/compute 및 실제 후속 업무의 typed signature는 원문·보고 문장이 바뀌어도 반복 판정을 피할 수 없도록 서버에서 정합니다.

정책·schema·quota 승인이 끝난 실제 executor callback 안에 선택 경계를 추가했습니다. 원 tool call을 낸 최신 저장 AIMessage.id와 주입된 runtime call ID를 사용하며, 모델이 이 값을 인자로 고르지 못합니다. 설치본 ToolNode는 wrap hook 뒤에 별도 검증을 하므로 wrap 진입 자체를 선택 증거로 세지 않습니다. 읽기 날짜도 canonical 검사 뒤에만 callback을 실행합니다. 부모 업무 선택만 기록하고 조사 하위 에이전트는 별도 callback 없는 읽기 도구를 사용합니다. 파일/skill·기억·답변 도구는 보조 수단이므로 업무 행동 횟수에서 제외합니다.

신규 framework 단위는 **RED 9 failed, 4.10초 → GREEN 55 passed, 4.08초**입니다(기존 service/read 회귀 포함). sync/async 실제 create_agent에서 첫 두 handler를 실행하고 세 번째에는 handler 없이 terminal prefix를 거쳐 durable END를 저장했습니다. model 3회와 handler 2회 뒤 추가 호출은 없었습니다. schema·allowlist·quota·runtime identity 거절과 잘못된 조회 날짜는 선택 callback 0회입니다. mypy 3 source와 Ruff도 통과했습니다. 이 증거는 fake terminal receipt를 쓴 단위 결과입니다. 새 forward 0190과 실제 저장·현재 권한·원자 인계 PG가 통과하기 전에는 6.3을 완료 처리하지 않습니다.

실제 Deep Agent의 margin/grant 조사 대조를 더해 parent choice 1회, parent와 child의 원천 읽기 2회, 감사 4회를 확인했습니다. child의 관찰은 parent choice로 저장되지 않습니다. 관련 policy/read/caps/subagent/포트 계약 합동 단위는 **145 passed, 9.95초**입니다. shared followup factor 이후 도구·application·operational runner 단위는 **45 passed, 5.60초**입니다. 서로 다른 실행 수를 합산하지 않습니다.

추가로 설치본 ToolNode가 잘못된 모델 `runtime` 인자를 실제 주입 값으로 덮는 것을 확인했습니다. 권한은 서버 값으로 보호되지만, 그 뒤 visible args만 보면 잘못된 요청도 정상 선택으로 세어졌습니다. 실제 create_agent의 **RED 1 failed, 4.35초 → 관련 GREEN 58 passed, 4.48초**로 저장 AI tool-call의 원래 args와 주입 후 visible args를 대조했습니다. 불일치에는 선택 witness와 원천 읽기가 모두 0회입니다. mypy 3 source·Ruff와 format을 확인했습니다.

0190 적용 전 SQL을 실제 설치 계약과 대조해 allowed_tools 값이 schema 문자열이 아니라 risk 값임을 확인했습니다. READ 3개는 R0, compute는 R2, Case 5개는 R1을 검사합니다. 인계 후 owner_kind도 정본 hold의 agent 값을 따릅니다. forbidden 도구는 adapter와 SQL 모두에서 거절합니다. 원문이 없는 반복 metadata는 source의 운영 보존 기한과 정책에 묶고, 비공개 결과·질문·응답 재생 기한은 별도로 유지합니다. private TTL이 짧아도 살아 있는 Case의 반복 이력이 초기화되지 않는 실제 PG를 작성했습니다. 이 사전 감사는 Primary `84a890d2`에도 기록돼 있으며 0190은 아직 미적용입니다.

다음 집중 후보는 기존 질문 1건, pending_questions 6건, hard-exit recovery 2건, direct choice 16건, 실제 parent graph 1건, full-composition parent/child 2건, DB 격리 3건입니다. `tmp/plan70-p6-choice-focus-collect-20261009.log`에서 **31 tests collected, 4.62초**입니다. 수집은 실제 PG 통과가 아닙니다. 모든 담당자가 동결한 뒤 이 후보를 전용 DB에 단독 실행하고 완결된 종료 결과를 기록합니다.

프레임워크 API 근거는 [LangChain custom middleware 공식 문서](https://docs.langchain.com/oss/python/langchain/middleware/custom)와 실제 설치본 ToolNode·ToolCallRequest·PolicyBoundExecutor입니다. 공식 문서의 tool wrap은 handler를 건너뛸 수 있는 경계이며, 입력 승인·private 데이터·현재 권한·원자 기록은 Store OS의 실제 어댑터에서 검사합니다.

## 0190의 최초 적용 시도

`tmp/plan70-p6-choice-focus-20261009.log`의 session 43757은 exit 1, **31 errors, 11.83초**로 끝났습니다. 31건 모두 0190 함수의 PL/pgSQL CASE 표현식 문법 오류로 setup에서 실패했으며 기능을 실행한 시험은 0건입니다. 이 결과는 성공한 이전 PG 또는 단위 숫자와 합산하지 않습니다.

실행 종료 뒤 전용 DB에서 metadata만 읽었습니다. `current_database()`는 `storeos_plan70_phase6_k05`이며 새 choice 표와 `app.require_manager_action_choice()`가 모두 없었습니다. 0190 한 statement 전체가 rollback돼 성공 적용되지 않았습니다. 따라서 이 미적용 초안의 CASE 표현식에 괄호를 보완합니다. 이미 성공 적용된 0186~0189는 수정하지 않습니다. SQL 문법 수리와 전원 동결 뒤 같은 31건을 다시 실제 실행합니다.

## 0190 적용과 기능 집중 검증

CASE 표현식만 괄호로 묶은 후보의 0190 SHA256은 `92B4559EA1662BE55F72440F4CA002E8481EEA7FE76F1D520BBCB11AA8DE052E`입니다. `tmp/plan70-p6-choice-focus2-20261009.log`의 session 53303은 exit 1, **5 failed·26 passed, 226.39초**로 끝났습니다. 이번에는 0190이 성공 적용됐고 기능을 실행했습니다. 종료 뒤 같은 전용 DB에서 새 표·함수가 존재하는 것을 확인했습니다. 0190은 이 후보 hash로 고정하며 앞으로 수정하지 않습니다.

기존 질문 1건과 새 pending 6건, 자연 backoff·입력 만료를 포함한 실제 hard-exit recovery 2건이 모두 통과했습니다. 같은 run의 정확한 저장 완료를 새 lease로 정리할 때 provider/tool 재호출 없이 durable END를 저장했습니다. direct-choice의 현재 역할·lease·service·frozen policy/control·schema·날짜·system reason 거절, 실제 사람 확인 누락, source-only 및 새 실제 source wakeup, 허위 third commit rollback도 통과했습니다.

남은 실패를 다음처럼 분리했습니다. stale lease의 terminal replay는 정확한 결과 증거가 없는데 conflict 오류를 내고 있어 권한 거절과 인자 변조 conflict를 구분합니다. 짧은 private TTL 시험은 세 번째 실제 인계까지 통과한 뒤 tuple 행을 dict로 읽는 fixture 오류입니다. 독립 actual graph 시험은 source 변이와 durable END까지 통과한 뒤 stop 직후 RUNNING을 CANCELLING으로 잘못 예상했습니다. 정본 제어는 ACTIVE lease의 현재 step을 마치도록 RUNNING과 exact stop/version을 유지하며 outer queue가 CANCELLING→CANCELLED를 소비합니다. 이 실제 CAS와 한 번의 취소 감사를 확인하도록 단언을 맞춥니다.

full-composition 2건은 합성 정책의 입력 cap 20,000이 시스템·skill·프로필·도구 schema를 포함한 실제 enriched JSON 입력에 부족해 정본 Gateway가 차단했습니다. 정책·privacy·예산 검사는 유지하고 새 시험 파일에서 할당 전에 기존 실제 composition과 같은 bounded caps를 동결합니다. 이미 할당된 run이나 정책 행을 바꾸지 않습니다. 후보 수리 뒤 실패한 5건을 집중 실행하고, 통과하면 Phase 6 전체 PG와 browser gate로 이어갑니다.
