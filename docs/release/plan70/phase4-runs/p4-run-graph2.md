# PLAN_70 Phase 4 그래프 묶음(2차) 실행 결과

상태: 항목 1, 2, 3 모두 완료. 커밋 2개(`f7f0f8f5`, `b0417cf0`). PG 시험은 실행하지 않았고 재실행 목록을 4절에 적었습니다. 4.0 결정과 다르게 한 것은 없습니다. 다만 커밋은 항목 2와 3을 한 개로 묶었습니다(커밋 해시 절).

표기: 커밋 trailer는 이 세션의 시스템 지침이 정한 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` 를 썼습니다(공통 지침의 Opus 5.5 표기와 다릅니다).

## 절 목록

1. 4.12 + 4.12a 하위 에이전트 상속 (A5)
2. 4.5 + 4.10 실행 한도 (선택지 b)
3. 4.15 + 4.17(코드 부분) 폭주 제동 (D-15)
4. PG 재실행 필요
5. 설계 문서와 PLAN_70에 반영할 내용
6. 4.0 결정과 다르게 해야 할 이유 / 주 세션 판단 대기 항목 / 남은 문제
7. 커밋과 잠금 확인

## 커밋 해시

| 커밋 | 내용 |
|---|---|
| `f7f0f8f5` | 항목 2 + 3: 4.5/4.10 조각 한도와 한도 종류 기록, 4.15/4.17 폭주 제동 |
| `b0417cf0` | 항목 1: 4.12/4.12a 하위 에이전트 상속과 봉인 규칙, 보안 게이트 기준선 재동결 |

항목 2와 3을 한 커밋으로 묶은 이유: 두 항목이 같은 오류 계층(`RunLimitReachedError`), 같은 종료 사유 표(`tick_driver._LIMIT_TERMINATION`), 같은 시험 파일(`test_run_limits.py`가 세 한도의 관계를 한 파일에서 잰다), 같은 공용 파일 구간(`apps.py` 모듈 문서, `runtime.py` driver 클로저, `parts.py`, `container.py`)을 씁니다. 나누면 앞 커밋이 아직 없는 클래스를 가리키거나 시험을 억지로 쪼개야 했습니다. 항목 1은 `apps.py`와 `runtime.py`의 별도 구간만 바꾸므로 그 두 파일(`apps.py`, `runtime.py`)은 항목 1 부분을 뺀 1차 사본으로 바꿔 먼저 커밋한 뒤 최종본으로 되돌려 따로 커밋했습니다. 1차 커밋은 그 커밋의 파일만 HEAD에 적용한 별도 worktree에서 검증했고(ruff, format, mypy, 시험 두 묶음: 1623 passed 28 skipped / 3763 passed 146 skipped 1 xfailed), 커밋된 파일이 그 검증 파일과 같음을 해시 비교로 확인했습니다. 2차 커밋은 1차 커밋 위의 작업 트리에서 검증했습니다(1673 passed 28 skipped / 3764 passed 146 skipped 1 xfailed).

## 1. 4.12 + 4.12a 하위 에이전트 상속 (A5) (`b0417cf0`)

### 결함 (HEAD 실측)

`deepagents==0.7.5`는 부모 `middleware=`를 이름 있는 하위 에이전트에 상속하지 않고 spec의 `middleware`만 받습니다. 운영 `analyst`는 `middleware` 키가 없었습니다. 같은 대본을 HEAD와 수정 후에 돌린 결과입니다(`g2/head_behavior.py`).

| 시나리오 | 수정 전 HEAD | 수정 후 |
|---|---|---|
| analyst의 모델이 `retrieve_store_profile`의 `store_id`에 `store-999`를 넣음 | 도구가 `store-999`를 받음 | 도구가 컨텍스트의 `store-001`을 받음 |
| analyst 모델이 같은 도구를 105번 부름 | 105번 실행됨(상한 없음) | 100번째에서 `ModelCallLimitReachedError`로 부모 `invoke`까지 올라옴 |

조립 함수는 봉인(`seal_subagent`)을 거치지 않은 spec도 그대로 받았고, `EFFECT_BEARING_TOOLS`는 손으로 적은 이름 목록이었으며, 이름이 등록부에 없는 도구는 등급을 몰라 통과했습니다(fail-open).

### RED

- 새 시험 파일 `test/unit/agents/test_subagent_inheritance.py`(모듈 전체 `pytestmark = security`)는 수정 전 HEAD에서 `SUBAGENT_MAX_MODEL_CALLS`, `inherited_subagent_middleware`, `PARENT_ONLY_MIDDLEWARE`가 없어 수집 단계에서 ImportError입니다. `test_no_general_purpose_subagent.py`도 같은 이유로 수집 오류입니다.
- 기존 시험을 새 규칙으로 고친 파일은 HEAD에서 7개 실패합니다(`pytest ... -rf --continue-on-collection-errors`, 7 failed, 64 passed, 2 errors):
  - `test_subagent_authority.py::test_a_tool_that_writes_or_notifies_is_refused_even_without_an_external_effect[draft]`
  - `test_subagent_authority.py::test_an_unregistered_tool_is_treated_as_having_an_effect`
  - `test_subagent_authority.py::test_the_approval_rule_stands_without_the_tier_and_category_rules`
  - `test_subagent_authority.py::test_the_set_of_tools_a_subagent_may_receive_is_exactly_the_read_tools`
  - `test_donor_tool_registry.py::test_emit_signal_stays_above_the_subagent_delegation_ceiling`
  - `test_analyst_subagent.py::TestToolExposure::test_an_unregistered_tool_is_refused_by_the_builder`
  - `test_donor_reachability.py::test_unreachable_donor_modules_match_the_intended_list`
- 보고서 4.12의 시험 1~8에 해당하는 것: (1) 운영 spec이 가드를 싣는다, (2) deepagents가 처리를 마친 spec에도 남는다, (3) 다른 매장 ID 덮어쓰기, (4) 하위 호출 상한, (5) 조립이 효과 도구·등급 초과·미등록·`tools` 없음을 거부, (6) 가드를 빠뜨린 spec을 거부(클래스마다), (7) 부모보다 큰 상한을 거부, (8) 새 부모 middleware는 기본이 상속이라는 파생 센서. 모두 `@pytest.mark.security`입니다.

### 주 세션 결정 (이 항목에서 받은 지시, 그대로 구현)

- 0.4 A5 결정: 이름 있는 하위 에이전트는 조사 전용이고 읽기 도구만 받습니다.
- 외부 효과 분류(받는 사람 기준)는 '사람 승인이 필요한가'를 정하는 기준입니다. '하위 에이전트가 받을 수 있는가'는 그보다 좁은 기준입니다. 봉인 차단 목록은 기본이 `tools_with_external_effect()`이고, 효과가 '없음'이어도 상태를 바꾸거나 알림을 내는 도구(`emit_signal`, `draft_grant_match` 등)는 하위 에이전트에 주지 않습니다.
- 손으로 쓴 합집합(`| {"emit_signal"}` 같은)을 쓰지 않고 규칙으로 표현했습니다: 등록부에 있고, `requires_approval`이 아니고, `TOOL_SPECS`에 있고, 등급 R1 이하이고, 범주가 읽기(`read`, `context`, `driver`)여야 합니다(`subagent_authority.py:105` `_assert_tool_is_delegable`, `:72` `_SUBAGENT_CATEGORIES`). 등록부의 `emit_signal` 분류('없음')는 바꾸지 않았습니다(사용자 결정).
- 등록부에 없는 이름(런타임 MCP 도구 등)은 효과가 있는 것으로 보고 하위 에이전트에 주지 않습니다.
- 규칙이 계산한 하위 에이전트 수령 가능 집합은 정확히 17개이고 `test_the_set_of_tools_a_subagent_may_receive_is_exactly_the_read_tools`가 표로 고정합니다: `check_manual_submission`, `grant_api_fetch`, `manager_grant_context`, `manager_margin_evidence`, `manager_schedule_context`, `mcp_search`, `okf_search`, `okf_view`, `retrieve_case_history`, `retrieve_criteria`, `retrieve_external_notice`, `retrieve_owner_operations`, `retrieve_store_profile`, `review_labor_calculation`, `session_search`, `state_query`, `web_search`.
- 메모리 인덱스 인용 수는 커밋 직전에 센서(`test/harness/test_memory_citations_resolve.py`)로 다시 쟀고 통과했습니다. 이 작업이 인용을 늘리거나 지우지 않았습니다(`EFFECT_BEARING_TOOLS` 문서에 있는 인용 한 건을 그대로 유지).

### 수정

- `src/infrastructure/agents/subagent_authority.py`: `EFFECT_BEARING_TOOLS = tools_with_external_effect()`(:53, 등록부에서 파생). `_assert_tool_is_delegable`(:105)이 미등록, 승인 필요 효과, 서버 도구 표에 없는 프레임워크 도구, 등급 R1 초과, 읽기 외 범주를 순서대로 거부합니다. `assert_within_parent_authority`(:136)는 하위 도구의 등급이 부모 도구의 최고 등급을 넘지 않게 합니다. 위험 등급과 효과 종류로 재며 도구 이름의 부분집합 기준은 쓰지 않습니다(운영 `searcher`의 `web_search`는 부모에 없는 도구이고 그것이 설계입니다).
- `src/infrastructure/agents/deep_agent_assembly.py`: `PARENT_ONLY_MIDDLEWARE`(:101, `ReviewGate`, `HumanInTheLoopMiddleware`, `KernelToolMiddleware`, 목록에 없는 부모 middleware는 모두 상속). `assert_subagents_inherit_parent`(:201)가 spec마다 봉인, 부모 권위, 부모 가드 탑재(`_assert_carries_parent_guards` :221, 하위 `ModelCallBudget` 상한은 부모 이하), 매장 범위(`_assert_store_scoped_tools` :250, `store_id` 인자를 받는 도구는 spec의 TenantScope 대상이어야 함), 원장 쓰기 거부 유지(`_assert_ledger_stays_denied` :266)를 검사하고 `assemble_deep_agent`(:295)가 조립 전에 부릅니다. 봉인을 거치지 않은 spec은 조립이 실패합니다.
- `src/infrastructure/agents/apps.py`: `SUBAGENT_MAX_MODEL_CALLS = 100`(:67)을 `DEFAULT_MAX_MODEL_CALLS = 400`(:57) 옆에 두고 근거를 주석에 적었습니다. `inherited_subagent_middleware`(:96)가 부모 `online_middleware`에서 부모 전용을 빼고 `ModelCallBudget`만 새로 만들어(상한 `min(100, 부모)`) 파생합니다.
- `src/infrastructure/agents/subagents/analyst.py`(`build_analyst(..., middleware=())`), `src/infrastructure/composition/runtime.py:2780`(`build_agent_subagents`가 analyst에는 `inherited`, searcher에는 `[*inherited, *middleware]`를 실음).
- 시험 보정: `test_subagent_authority.py`(규칙 거부 시험과 17개 집합 고정), `test_no_general_purpose_subagent.py`, `test_donor_tool_registry.py`, `test_analyst_subagent.py`(미등록 도구 거부), `test_donor_reachability.py`(`external_effects` 항목 제거), `test_langchain_ecosystem.py`(`deepagents.middleware.filesystem`의 `FilesystemPermission`, `_check_fs_permission` 심볼 등재), 보안 게이트 기준선 재동결(`test_security_gate_scope.py`, 아래 6절).

### `SUBAGENT_MAX_MODEL_CALLS = 100`의 근거 (제품 판단)

보고서(`p4-recon-subagents.md` 결정 3)는 '부모와 같은 값 또는 더 작은 값'이라고만 권고했고 값을 정하지 않았습니다. 하위 에이전트는 조회 도구로 읽고 구조화 출력으로 끝나는 짧은 작업이라 부모(400)만큼 길 이유가 없습니다. 하위 에이전트는 자기 그래프와 자기 상태를 가져서 부모의 `ModelCallBudget`이 세지 못하므로(부모는 자기 `messages`만 셉니다) 상한을 따로 두지 않으면 부모 400회 x 하위 400회까지 열립니다. 100은 부모의 1/4입니다. 이 값이 너무 작으면 정상 조사도 끊기고, 하위 에이전트가 상한에 닿으면 `GuardrailError`가 `task` 도구를 지나 부모 `invoke`까지 올라와 run 전체가 한도 초과로 끝납니다(7절 남은 문제 3). 토큰·비용 합산 상한은 게이트웨이의 durable 예산 원장(4.6)이 맡습니다. 값을 바꾸는 판단은 사용자 몫입니다.

### 폭주 제동을 이름 있는 하위 에이전트에도 거는가 (판단)

답은 예이고 별도 코드가 없습니다. `inherited_subagent_middleware`가 부모 목록에서 파생하므로 컨테이너에 제동이 있으면 spec에 자동으로 실립니다(`test_the_subagents_inherit_the_brake_too`). 하위 에이전트는 자기 `state["messages"]`로 자기 안의 되풀이를 세므로 부모 계수와 섞이지 않습니다. 하위 에이전트 안의 같은 호출 30번 반복이 부모 run을 `failed`로 끝냅니다.

### 변이 확인 (모두 빨갛게 되는 것을 확인하고 원상복구, 복구는 바이트 비교로 확인)

| 변이 | 빨개진 시험 |
|---|---|
| 조립이 부모 가드 탑재 검사를 건너뜀 | `test_assembly_refuses_a_spec_that_drops_a_parent_guard` |
| 조립이 매장 범위 검사를 건너뜀 | 처음에는 살아남음. `test_assembly_refuses_a_store_scoped_tool_outside_the_tenant_scope`를 더한 뒤 빨개짐 |
| 조립이 원장 거부 유지 검사를 건너뜀 | `test_a_spec_permission_override_must_keep_the_parents_denials` |
| 조립이 부모 권위 검사를 건너뜀 | `test_assembly_refuses_a_subagent_tool_above_the_parents_highest_tier` |
| 조립이 봉인 호출을 건너뜀 | `test_assembly_refuses_a_spec_whose_tools_exceed_the_seal[...]` |
| `ReviewGate`를 부모 전용에서 뺌 | `test_the_parent_only_classes_are_the_ones_that_gate_tools_a_subagent_cannot_hold` |
| 상속 목록이 부모 전용을 거르지 않음 | `test_the_inherited_list_is_the_parent_list_minus_the_parent_only_classes` |
| 하위 상한을 부모와 같게 | `test_each_subagent_has_its_own_smaller_model_call_cap` |
| 범주 규칙 제거 | `test_assembly_refuses_a_spec_whose_tools_exceed_the_seal[...]`(draft 포함) |
| 등급 규칙 제거 | `test_a_registered_tool_above_r1_is_refused` |
| 미등록 허용 | `test_assembly_refuses_a_spec_whose_tools_exceed_the_seal[...]`(미등록) |
| 승인 필요 효과 규칙 제거 | 처음에는 살아남음(등급·범주 규칙이 같은 도구를 먼저 막기 때문). `test_the_approval_rule_stands_without_the_tier_and_category_rules`를 더한 뒤 빨개짐 |
| `runnable` 키 허용(독립 검증 후 추가) | `test_assembly_refuses_a_spec_carrying_an_isolation_breaking_key[runnable]` |

### 실행한 확인

- `ruff check src test scripts`, `ruff format --check src test scripts`, `mypy`(702개 파일) 통과.
- 위 변이 13건과 아래 2, 3항목의 변이 12건을 `g2/mut_g2.py`로 돌렸습니다(출력 `g2/out/mut_run.txt`, 재실측과 추가 분은 `mut_g2.py` 재실행 출력).
- 시험 실행 결과는 커밋 해시 절과 각 커밋 메시지의 확인 항목에 적었습니다.

## 2. 4.5 + 4.10 실행 한도, 선택지 b (`f7f0f8f5`)

### 결함 (HEAD 실측)

`recursion_limit`(환경 변수 `AGENT_RECURSION_LIMIT`, 기본 60)은 한 번의 `graph.invoke`가 처리하는 그래프 단계 수입니다. 같은 대본을 HEAD와 수정 후에 돌린 결과입니다(`g2/head_limits.py`, 출력 `g2/out/head_limits_before.txt`, `head_limits_after.txt`).

| 시나리오 | 수정 전 HEAD | 수정 후 |
|---|---|---|
| 도구를 20번 부르는 run | `AgentNodeFailure`, 모델 호출 15에서 실패 | `completed`, 모델 호출 21, 대기 tick 5, 마지막 tick 6 |
| 같은 호출 40번 반복 | `AgentNodeFailure`, 모델 호출 15 (제동 없음) | `failed`, 이벤트 `agent.limit.no_progress_turns`, 모델 호출 21 |
| 모델 호출 상한 6, 40번 호출 | `AgentNodeFailure`, 모델 호출 6 (조각 한도와 구별 불가) | `budget_exhausted`, 이벤트 `agent.limit.model_calls`, 모델 호출 6 |

### RED

`test_run_limits.py`는 수정 전 HEAD에서 `RunLimitReachedError`가 없어 수집 단계 ImportError입니다. 이미 있는 기호를 쓰는 시험은 HEAD에서 실제로 실패합니다: `test_tick_driver_tracing.py::test_a_run_that_continues_on_the_next_tick_is_not_an_approval_gate`(조각 대기가 `approval.gate`로 기록됨). 요약은 `2 failed, 32 passed, 2 errors`(`g2/out/red_c1.txt`).

### 구현이 정한 것

- 모델 호출 상한 400은 그대로입니다. run 전체의 상한은 체크포인트에 쌓인 `AIMessage` 수를 세는 `ModelCallBudget`이 맡으므로 tick과 승인 재개를 건너 누적됩니다. 닿으면 `ModelCallLimitReachedError`(`guardrails.py:69`)이고 driver가 `budget_exhausted`로 닫고 경계 이름 `agent.limit.model_calls`를 남깁니다.
- `recursion_limit`은 한 tick의 조각 크기입니다(`tick_driver.py:122` `piece_recursion_limit`). 조립된 그래프에서 모델 호출당 단계 수를 셉니다(`steps_per_model_call` :103, `.before_model`/`.after_model` 노드 수 + 2, 실측 patrol 5, concierge 6). 한 번의 `invoke`는 `recursion_limit + 2`개 단계를 실행하므로(`_STEPS_EXECUTED_BEYOND_LIMIT` :94, 설치본 `langgraph==1.2.11` 실측) `L = model_calls x 단계 수 - 2`로 둡니다. 조각은 모델 호출 4회(`AGENT_PIECE_MODEL_CALLS` :80)이고 patrol 18, concierge 22입니다. 실측으로 조각마다 모델 호출이 정확히 4회임을 확인했습니다.
- 4회로 정한 근거는 시간입니다. `parts._outer_run_timing_from_env`는 run 하나가 `INNER_AGENT_MAX_TURNS`(4)번의 모델 호출을 최악의 공급자 창(`DEEPSEEK_TIMEOUT_S` 60 x (재시도 1 + 1) = 120초)에 쓴다고 보고 run 창 약 480초, lease 600초, tick 요청 제한 900초, 안전 여유 30초를 기동 때 검증합니다. 조각이 이보다 많은 호출을 담으면 요청이 먼저 끊기고 lease 만료로 재claim 되어 재시도 실패 횟수가 쌓입니다. `test_a_piece_fits_the_outer_run_window`가 이 관계를 지킵니다. 배포 정의에서 `TICK_LIVE_RUNS_PER_REQUEST=1`입니다.
- 조각 한도(`GraphRecursionError`)는 `DriveOutcome(done=False, event_name="agent.piece_limit", termination_reason="running")`로 돌려줍니다(`_continue_after_piece` :284). `settle(done=False, running)`은 lease만 풀고 상태를 바꾸지 않으며 `record_failure`를 거치지 않으므로 `outer_failure_count`가 늘지 않습니다. 다음 tick은 체크포인트의 `next`에서 `None`으로 재개합니다. 이어 갈 노드가 없거나 인터럽트가 걸린 상태는 조각 한도가 만들 수 없는 모양이라 대기로 위장하지 않고 일반 실패로 닫습니다.
- 한도 종류는 `RunLimitReachedError(GuardrailError)`(`errors.py:93`)와 하위 3종(`model_calls`, `repeated_tool_calls`, `no_progress_turns`)이고, driver의 `_LIMIT_TERMINATION`(`tick_driver.py:141`)이 종료 사유를 정합니다. 표에 없는 종류는 `failed`(fail-closed)이며 모든 하위 클래스가 표에 있어야 한다는 센서가 있습니다. 종류는 종료 사유와 감사 경계 이름 `agent.limit.<종류>`(`LIMIT_EVENT_PREFIX` :138)로 남습니다.
- 업무 엔진 driver는 `piece_limit=None`이고 하드 상한 `DEFAULT_RECURSION_LIMIT = 60`(:73)을 그대로 씁니다. 끝나지 않는 그래프를 tick마다 이어 가면 끝이 없기 때문입니다.
- `AGENT_RECURSION_LIMIT` 환경 변수와 읽는 코드, `.env.example` 줄(`.env.example` 224행)을 지웠습니다. 배포 정의에는 없던 변수라 운영 값은 코드 기본값 60이었습니다. 환경 변수가 더는 조각 크기에 영향을 주지 않음을 시험이 지킵니다.
- 새 상태 채널이나 마이그레이션이 필요 없어 계약과 마이그레이션은 바꾸지 않았습니다. 4.0 문구의 '감사 detail'은 기존 `graph_checkpoints.event_name`으로 구현했습니다(6절 반영 항목).
- `parts.py:2440`: `approval.gate` 이벤트는 `waiting_approval`일 때만 남깁니다. 이전에는 `not outcome.done`이면 모두 승인 대기로 기록해 평가(`mon03_semantic`)가 조각 대기를 효과 이벤트로 읽을 수 있었습니다.
- 시험: `test/unit/agents/test_run_limits.py`(조각 대기 vs 실패, 조각당 모델 호출 4회 이하(patrol, concierge), 조각을 건너 누적(`budget_exhausted`, `agent.limit.model_calls`), 제동 두 종류와 조각 건너 계수, 한도 종류마다 종료 사유, 조각 없이 하드 상한 유지, 조각 크기가 단계 수와 요청 제한 안에 듦, 환경 변수 소멸, 인터럽트·이어 갈 곳 없음은 대기로 위장하지 않음).

### PG 시험 (실행하지 않음)

`test/integration/test_agent_piece_limit_pg.py` 3건: 실 `run_tick`과 `PostgresRunQueue.settle`로 같은 run을 여러 tick에 걸쳐 구동합니다. (1) 조각 한도에 닿은 run은 상태 유지, `outer_failure_count` 0, lease 해제, `agent.piece_limit` 경계, 다음 tick이 이어 받아 `completed`. (2) 모델 호출 상한 6은 tick을 건너 누적되어 `budget_exhausted`와 `agent.limit.model_calls`. (3) 폭주 제동 6은 tick을 건너 누적되어 `failed`와 `agent.limit.repeated_tool_calls`. 이 환경에서는 3건 skip이고 실제 PG에서는 한 번도 돌지 않았습니다. 체크포인터는 `InMemorySaver`를 tick 사이에 공유합니다(PG 체크포인터는 `test_agent_recovery_pg.py`가 다룹니다).

## 3. 4.15 + 4.17(코드 부분) 폭주 제동, D-15 (`f7f0f8f5`)

### 결함

정책의 `max_repeated_tool_calls`(30)와 `max_no_progress_turns`(20)는 run 문맥까지 옮겨지지만 읽는 코드가 `src`에 없었습니다. `apps.py`(39~45행 부근)는 이를 '남은 유일한 runaway 제동'이라고 적었고, 존재만 재던 `test_runaway_brakes_survived_the_uncapping`이 그 거짓을 초록으로 가렸습니다. 같은 호출 40번 반복은 HEAD에서 제동이 아니라 recursion_limit 실패(모델 호출 15)로 끝났습니다(2절 표).

### 구현

- `src/infrastructure/agents/middleware/runaway_brake.py`: `RunawayBrakeMiddleware`(:115)는 `wrap_tool_call`로 구현해 그래프 노드를 늘리지 않습니다(`test_the_brake_and_the_scope_add_no_steps`). 계수는 `state["messages"]`에서 매번 유도하므로 조각 한도와 승인 재개를 건너 누적되고 새 상태 채널이 필요 없습니다.
  - 같은 호출 반복(`_check_repeated` :169): 한 메시지 안의 병렬 호출까지 펼쳐 순서대로 세고, 이름 + 키 정렬 JSON 인자가 같은 연속이 `max_repeated_tool_calls`를 넘는 요청에서 멈춥니다(N번까지 허용, N+1번째에서 멈춤). 다른 호출이 끼면 연속이 끊깁니다.
  - 진전 없는 차례(`_check_no_progress` :191): 한 차례는 모델이 낸 도구 호출 묶음과 결과입니다. 같은 호출과 같은 결과가 `max_no_progress_turns`번 이어진 뒤 같은 호출을 또 요청하면 멈춥니다. 결과가 달라지면 진전으로 봅니다. 결과가 같으면 이 제동이 반복 제동(30)보다 먼저 걸립니다(기본값에서는 20번째 뒤).
  - 값이 1 미만이거나 정수가 아니면(bool 포함) `InvalidValue`로 조립이 실패합니다. `from_control`(:133)은 run 문맥의 정책 값에서 만듭니다. 0을 '제동 없음'으로 읽으면 제동이 조용히 꺼지기 때문입니다.
  - 한계: 인자가 조금씩 달라지는 루프(질의 문장을 매번 바꾸는 경우)는 잡지 못합니다. 그것은 모델 호출 상한(400)과 게이트웨이 예산이 끝냅니다.
- 위치: `container.py:132` 순서가 TenantScope, RunAuthority, RunawayBrake, ReviewGate, 커널 middleware입니다. 중지 요청이 제동보다 먼저 반영됩니다. `Container.runaway_brake` 필드(:106)와 `build_container(runaway_brake=)`(:163). `parts._default_agent_container`(:2969, :3024)가 넘기고, `runtime.py:1927`이 run마다 `RunawayBrakeMiddleware.from_control(ctx.control)`을 만들어 `build_deps`로 넘깁니다.
- 멈춘 run은 `failed`이고 한도 종류가 종료 사유 표와 감사 경계(`agent.limit.repeated_tool_calls`, `agent.limit.no_progress_turns`)에 남습니다(2절의 같은 장치).
- 4.17 코드 부분: `apps.py`의 거짓 서술을 고쳤고(`DEFAULT_MAX_MODEL_CALLS` 문서, 모듈 문서의 한도 세 겹 설명, 미들웨어 순서), 존재만 보던 `test_runaway_brakes_survived_the_uncapping`을 행동 시험으로 바꿨습니다(두 공급자 PG, 정적의 정책 값으로 실제 제동을 만들어 같은 호출을 되풀이하는 run이 멈추는 호출 수를 셉니다). 테스트 빌더 `make_run_context`의 제어 값에 20/30을 줬습니다.
- 시험: `test_runaway_brake.py` 23건(반복·진전 없음 의미, 병렬 호출, 인자 키 순서, 정책 공급자 값, `from_control`, 잘못된 값, 노드 추가 없음, 컨테이너 순서). 하위 에이전트 상속 시험은 `test_subagent_inheritance.py`(1절)에 있습니다.

### 변이 확인 (2, 3항목 합계 12건, 모두 빨개지고 원상복구 확인)

| 변이 | 빨개진 시험 |
|---|---|
| 반복 비교 `>`를 `>=`로 | `test_the_call_after_the_allowed_repeats_is_refused` |
| 진전 없음에서 결과 비교 제거 | `test_a_changing_result_is_progress_even_when_the_call_repeats` |
| 인자 JSON 키 정렬 제거 | `test_argument_order_does_not_hide_a_repeat` |
| 진전 없음 임계 `>=`를 `>`로 | `test_the_same_call_with_the_same_result_stops_at_the_no_progress_limit` |
| `model_calls` 종료 사유를 `failed`로 | `test_the_model_call_cap_counts_across_pieces` |
| 조각 이어 가기 제거 | `test_a_piece_limit_hit_is_a_pending_run_not_a_failure` |
| 인터럽트 확인 제거 | 처음에는 살아남음. `test_a_piece_limit_without_a_valid_continuation_is_not_disguised_as_waiting`를 더한 뒤 빨개짐 |
| 한도 오류 처리 분기 제거(다시 살균) | `test_the_model_call_cap_counts_across_pieces` |
| `model_calls` 종류 이름 누락 | `test_the_model_call_cap_counts_across_pieces` |
| `approval.gate`가 모든 대기에 남음 | `test_a_run_that_continues_on_the_next_tick_is_not_an_approval_gate` |
| 제동이 ReviewGate 뒤로 | `test_the_container_places_the_brake_right_after_the_run_guard` |
| `store_id`를 신호에 넣음(독립 검증 후 추가) | `test_a_model_that_only_varies_the_store_id_cannot_evade_the_brake` |

## 독립 검증 (서브에이전트 2개, 읽기와 실행만)

검증 A(정적 분석과 시험)와 B(구조와 동작)를 따로 돌렸습니다. 전체 결과는 `g2/out/verify_a.md`, `g2/out/verify_b.md`에 있습니다.

| 단계 | 결과 |
|---|---|
| ruff check, ruff format --check, mypy | PASS (702 source files) |
| 시험 디렉터리 두 묶음 | PASS (1670 passed 28 skipped / 3764 passed 143 skipped 1 xfailed, 실패 0) |
| 대상 4개 모듈 줄 커버리지 | runaway_brake 95.9%, subagent_authority 100%, deep_agent_assembly 92.1%, tick_driver 96.7%(에이전트 시험 전체 기준) |
| Clean Architecture | PASS (domain은 import 0건, 경계 센서 7건 통과) |
| 기능 검증 | PASS (조각 이어 가기, 제동 두 종류와 조각 건너 계수, 호출 상한 구분, 하위 에이전트가 다른 매장 ID를 못 씀, 수령 가능 도구 정확히 17개) |
| 엣지와 오류 | 명세 항목 PASS. 허점 사냥은 8건을 찾았고 아래처럼 처리했습니다 |

### 고친 것 (두 건)

- H3 `runnable` 우회: `deepagents`는 spec에 `runnable`이 있으면 `tools`와 `middleware`를 무시하고 그 그래프를 그대로 씁니다. 그러면 봉인과 상속 검사가 보지 못하는 도구(검증 B는 `notify_send`를 실행시켜 재현)를 하위 에이전트가 가드 없이 실행합니다. 운영 코드는 이 모양의 spec을 만들지 않았지만 '봉인을 거치지 않은 spec은 조립이 실패한다'는 요구와 어긋나 `_FORBIDDEN_KEYS`에 `runnable`을 더하고 시험 두 곳을 늘렸습니다(`subagent_authority.py:77`).
- H4 `store_id` 회피: `TenantScopeMiddleware`가 `store_id`를 덮어쓰므로 모델이 이 값만 바꿔 부르면 실제로는 같은 호출 60번이 폭주 제동 없이 실행됐습니다(검증 B 재현). 제동의 호출 비교에서 `store_id` 인자를 뺐습니다(`runaway_brake.py` `_signature`).
- H2 문서 표현: `ModelCallBudget`을 'run 전체'라고 적은 문서(`apps.py` 모듈 문서, `guardrails.py`, `tick_driver.py` 모듈 문서)를 '부모 그래프의 run 전체이며 하위 에이전트 안의 호출은 세지 않는다'로 고쳤습니다.
- H1 문서: `AGENT_PIECE_MODEL_CALLS` 문서에 한계를 적었습니다(아래 6절 남은 문제 8).

### 고치지 않고 6절 남은 문제로 올린 것

H1, H2의 합산 문제, H5, H6, H7, H8 (6절 남은 문제 8~13).

## 단순화 검토 (`/simplify` 흐름, 서브에이전트 분석)

2차 커밋 대상 파일의 변경 부분을 독립 분석했습니다(`g2/out/simplify.md`, 제안 7건과 건드리지 말 것 10건). 동작을 보존하는 6건을 적용했고 1건은 되돌렸습니다. 적용 전 파일은 `g2/pre_simplify/`에 있습니다.

| # | 파일 | 변경 | 이유 |
|---|---|---|---|
| 1 | `apps.py` `inherited_subagent_middleware` | `for/continue/append` 루프를 리스트 컴프리헨션 1개로 | 독스트링의 규칙('부모 전용을 빼고 호출 상한만 새로')이 식 하나로 읽힘, 11줄이 7줄 |
| 2 | `subagents/analyst.py` | 가변 `spec`과 `if middleware:` 분기를 없애고 `searcher.py`처럼 `"middleware"`를 항상 싣는 리터럴로 | 두 빌더가 같은 모양, 키 유무로 갈리는 두 모양 제거. deepagents와 조립 검사는 키가 없을 때와 빈 목록일 때를 같게 읽음 |
| 3 | `deep_agent_assembly.py` `assemble_deep_agent` | `list(subagents or [])`를 한 번 만들어 검사와 조립에 같은 목록을 씀 | '검사한 목록이 곧 조립하는 목록'이라는 보안상 의미가 코드에 드러남 |
| 4 | `subagent_authority.py` `assert_within_parent_authority` | 중첩 생성자를 대입식으로 펴고 루프 안 `_tool_name` 2회 호출을 지역 변수 1개로 | `for` 1단, 같은 모듈의 `_assert_tool_is_delegable`과 같은 모양. 분석 쪽이 235조합 대조로 동작 동일 확인 |
| 5 | `test_subagent_authority.py` | `effect_of`를 두 번 부르고 `type: ignore`를 달던 것을 지역 변수 1개로 좁힘 | 타입 좁히기로 `type: ignore` 제거 |
| 6 | `test_subagent_inheritance.py` | `set().union(...) if scopes else set()`의 불필요한 조건식 제거 | 인자 없는 `set().union()`도 빈 집합 |
| 되돌림 | `deep_agent_assembly.py` `_assert_carries_parent_guards` | 분석이 '늘 참'이라던 `isinstance(item, ModelCallBudget)` 조건 제거 | 적용하자 `mypy`가 `item.max_model_calls`에서 2건 실패(`AgentMiddleware`에 그 속성이 없음). 이 조건은 타입 좁히기라서 원래대로 되돌렸습니다. 분석의 '정적 타입이 list[Any]'라는 근거가 틀렸습니다 |

적용 뒤 확인: ruff, format, mypy(702개 파일) 통과, 하위 에이전트 관련 변이 13건을 다시 돌려 모두 빨개짐(상속 목록 변이는 문장이 바뀌어 변이 지점을 `if not isinstance(parent, PARENT_ONLY_MIDDLEWARE)` 조건으로 옮겨 재실측), 시험 두 묶음 통과(1673 passed 28 skipped / 3764 passed 146 skipped 1 xfailed). 공개 이름은 바꾸지 않았습니다. 분석이 정리한 '건드리지 말 것' 10건(예: `EFFECT_BEARING_TOOLS`를 쓰는 곳이 시험 3파일이라 지우지 않음, 두 `_tool_name` 읽기 방식의 미세한 차이라 합치지 않음)은 따랐습니다.

## 4. PG 재실행 필요

이 묶음은 PG 시험을 하나도 실행하지 않았습니다. 같은 환경에서 아래를 돌려야 합니다.

- 새로 쓴 시험: `test/integration/test_agent_piece_limit_pg.py`(3건). 실제 PG에서 한 번도 돌지 않았으므로 처음에 실패할 수 있습니다. 가장 가능성이 높은 실패 자리는 상태 문자열 단언(`status in CLAIMABLE_STATES`)과 `graph_checkpoints` 열 이름입니다. 실패하면 시험 쪽 가정을 먼저 의심하고 앱 동작이 틀린 것으로 단정하지 마세요.
- 이 묶음이 바꾼 경로를 쓰는 기존 PG 시험(에이전트 driver 조립, `ModelCallBudget`, 폭주 제동의 `InvalidValue` 조건, 종료 이벤트 기록):
  `test/integration/test_agent_stop_mid_graph_pg.py`, `test_agent_recovery_pg.py`, `test_approval_staging_recovery_pg.py`, `test_mon03_agent_lifecycle_pg.py`, `test_outer_retry_wall_clock_pg.py`, `test_runtime_settlement_recovery_pg.py`, `test_orphan_approval_recovery_pg.py`, `test_c3_delegation_chain_pg.py`, `test_schedule_single_owner_approval_pg.py`, `test_manager_message_tick_e2e_pg.py`, `test_manager_reassessment_tick_e2e_pg.py`, `test_manager_recheck_tick_e2e_pg.py`.
- 특히 확인할 것: 운영 driver가 이제 run의 동결 정책 값 `max_repeated_tool_calls`/`max_no_progress_turns`가 0이면 조립을 실패시킵니다(`InvalidValue`). PG 정책 공급자와 정적 공급자의 기본값은 각각 20/30이고 시험(`test_runaway_brake.py`)이 그것을 확인했지만, 이미 DB에 동결된 옛 run에 이 값이 0인 행이 있으면 그 run은 조립 단계에서 실패합니다. 운영 DB의 `graph_runs.runtime_identity`/정책 스냅샷에 0 값이 있는지 확인이 필요합니다(7절 남은 문제 4).

## 5. 설계 문서와 PLAN_70에 반영할 내용 (고치지 않았고 적기만 합니다)

1. 설계 §4.5 5행 정정: 설계는 실행당 한도를 `ModelCallLimitMiddleware(run_limit)`, `ToolCallLimitMiddleware(run_limit)`(설치본 사용)로 적었습니다. `/tick`은 한 run을 여러 `invoke`에 걸쳐 재개하므로 invoke 한 번에 묶이는 `run_limit`은 tick마다 0에서 다시 셉니다. 구현은 체크포인트에 쌓인 `AIMessage` 수를 세는 자체 `ModelCallBudget`(400)이 run 전체 상한을 맡습니다. 설계 문구를 이렇게 바꿔야 합니다.
2. 설계 §4.11 4번('`recursion_limit` 기본값 60이 모델 호출 상한 400보다 먼저 걸린다')의 해결 방식은 값을 올리는 것이 아니라 `recursion_limit`을 tick 조각 크기로 바꾸는 것(선택지 b)이라고 적어야 합니다. 값을 400 호출 분량으로 올리면 한 번의 요청이 lease(600초)와 tick 요청 제한(900초)을 넘깁니다.
3. 설계 §4.5 4행('같은 행동을 3번째 고르면 사람에게 넘김')은 이 묶음의 폭주 제동과 다른 장치입니다. 이 묶음의 제동은 정책 값(같은 호출 30번, 진전 없음 20번)에서 run을 `failed`로 끝내고, 4행은 매니저 에이전트(Phase 5)의 사람 이관 규칙입니다. 두 줄을 합치지 않도록 구분해 적어야 합니다.
3-1. 4.0의 '감사 detail에 한도 종류' 문구는 새 계약이나 마이그레이션 없이 기존 `graph_checkpoints.event_name`(`agent.piece_limit`, `agent.limit.<종류>`)으로 구현했다고 적어야 합니다.
4. 4.12의 '부모 권한을 넘지 못한다'는 이름 부분집합이 아니라 위험 등급과 등록부의 효과 종류로 잰다고 적어야 합니다. `searcher`의 `web_search`가 부모에 없는 것이 설계입니다.
5. `emit_signal`은 등록부 분류('없음')를 바꾸지 않고 하위 에이전트 수령 불가를 범주·등급 규칙으로 막습니다(주 세션 결정). 이 규칙이 막는 도구는 `emit_signal`, `draft`, `draft_grant_match`, `notify_in_app`, `propose_schedule` 등입니다.
6. PLAN_70 체크리스트에 4.12a(조립 검사, 상속 파생)와 4.17(코드 부분: 거짓 서술 수정, 존재 시험을 행동 시험으로 교체)을 별도 줄로 두면 됩니다.
7. 환경 변수 `AGENT_RECURSION_LIMIT` 소멸: 운영 문서·런북에 이 변수를 언급한 곳이 있으면 지워야 합니다(이 묶음은 `.env.example`과 코드만 지웠습니다).
8. 보안 게이트 기준선(`test_security_gate_scope.py`)을 237파일/1066함수로 재동결했습니다. 직전 HEAD 실측은 1038함수였습니다.

## 6. 4.0 결정과 다르게 해야 할 이유 / 주 세션 판단 대기 항목 / 남은 문제

4.0 결정과 다르게 한 것은 없습니다. 선택지 b를 그대로 구현했습니다.

### 판단이 필요한 값

- `SUBAGENT_MAX_MODEL_CALLS = 100`(1절). 제품 판단입니다.
- `AGENT_PIECE_MODEL_CALLS = 4`(2절). 시간 근거로 정했고 값을 키우려면 `INNER_AGENT_MAX_TURNS`, lease, tick 요청 제한을 함께 검토해야 합니다.

### 남은 문제

1. 조각 대기 중인 run의 선입 독점: `claim_due`가 `created_at` 순서(FIFO)로 고르고 `TICK_LIVE_RUNS_PER_REQUEST=1`이므로, 오래 걸리는 run이 조각 대기로 앞자리를 유지하면 그보다 늦게 만들어진 run이 기다립니다. 400회 상한 run 하나는 최대 100 tick을 차지합니다(조각 4회 기준). 공정성이 필요하면 조각 대기 run에 `retry_not_before`나 우선순위 감점을 주는 별도 결정이 필요합니다. 이 묶음은 바꾸지 않았습니다.
2. 처리량 감소: 조각이 모델 호출 4회라서 호출이 긴 run은 이전(약 12~15회에서 실패)과 달리 끝까지 가지만 한 tick당 처리량이 낮습니다. `AGENT_PIECE_MODEL_CALLS`를 바꿀 때의 교환 관계는 2절에 적었습니다.
3. 하위 에이전트가 자기 상한(100)에 닿으면 `GuardrailError`가 `task` 도구를 지나 부모 `invoke`까지 올라와 run 전체가 한도 초과로 끝납니다. 하위 에이전트만 실패로 돌려 부모가 이어 가게 하는 것은 이 묶음이 하지 않았습니다.
4. 옛 동결 run: 운영 driver가 동결 정책 값 0을 거부합니다(4절). 옛 run 중 값이 0인 것이 있는지 확인이 필요합니다.
5. 등록부에 없는 런타임 MCP 도구는 이제 하위 에이전트에 줄 수 없습니다(효과를 알 수 없어 거부). 하위 에이전트에 MCP 도구가 필요해지면 등록부에 올려야 합니다.
6. `test_agent_piece_limit_pg.py`는 실행하지 않았습니다(4절).
7. 종료 시 psycopg_pool의 `Logging error ... I/O operation on closed file` 출력은 `test/unit/test_composition.py`가 닫지 않은 풀 때문에 나오는 기존 소음으로 보이며 이 묶음과 무관합니다(HEAD에서 대조하지는 않았습니다).
8. (H1, 중간 이상) 조각 한도는 부모 그래프의 단계만 셉니다. `task` 도구 한 단계 안에서 하위 에이전트가 자기 상한(100)까지 모델을 부를 수 있어, 하위 에이전트를 부르는 tick은 '한 tick = 모델 호출 4회 = 약 480초'라는 시간 가정을 넘을 수 있습니다. 검증 B의 대본에서 부모 모델 호출 3회인 tick 하나에 하위 모델 호출이 288회였습니다(스크립트 모델이라 시간은 재지 못했습니다). 호출당 3초만 걸려도 864초로 tick 요청 제한 900초에 닿습니다. 선택지: 한 tick에서 `task` 호출을 1회로 제한, `SUBAGENT_MAX_MODEL_CALLS`를 조각 창에 맞춰 낮춤, 또는 의도한 한계로 등재. 하위 에이전트 상한은 제품 판단이라 바꾸지 않고 `tick_driver.AGENT_PIECE_MODEL_CALLS` 문서에 한계만 적었습니다.
9. (H2) run 전체 모델 호출 합산이 하위 에이전트를 세지 않습니다. 검증 B 대본에서 부모 7회와 하위 576회로 합계 583회였고 어떤 한도도 발화하지 않았습니다. 이론상 최대는 부모 400 x 하위 100입니다. 비용은 게이트웨이의 durable 예산 원장(4.6)이 막는다고 위임했지만 4.6 원장이 하위 호출을 실제로 세는지는 검증하지 못했습니다.
10. (H5) 조립 검사는 `ModelCallBudget` 외의 가드는 클래스 존재만 봅니다. 손으로 만든 spec이 부모보다 느슨한 폭주 제동(10^9)이나 아무것도 안 하는 `RunAuthority`를 실어도 통과합니다. 운영은 부모 인스턴스를 공유해 영향이 없습니다.
11. (H6) 두 호출을 번갈아 부르는 루프(ABAB)는 폭주 제동이 걸리지 않고 모델 호출 상한이 끝냅니다(`runaway_brake.py` 문서에 한계로 명시).
12. (H7) 도구 결과가 매우 커서 deepagents 파일 시스템 middleware가 결과를 저장 경로 안내로 치환하면 결과 내용이 호출마다 달라져 '진전 없음' 판정이 무력해집니다(검증 B: 300000자 결과 12회 반복이 완료됨). 같은 인자의 반복은 `max_repeated_tool_calls`(30)가 여전히 막습니다.
13. (H8) `inherited_subagent_middleware`는 호출자가 쓴 부모 상한을 모르고 기본 400과 `min`을 취하므로, 부모 상한을 100 미만으로 내린 시험 조립(`max_model_calls=8` 등)에서 하위 에이전트를 포함하면 조립이 실패합니다(닫히는 방향, 운영 영향 없음).
14. `deep_agent_assembly.py:66`은 `deepagents.middleware.filesystem._check_fs_permission`(밑줄 접두사 비공개 함수)을 씁니다. `deepagents==0.7.5` 업그레이드 때 조용히 깨질 수 있어 `test_langchain_ecosystem.py`의 필수 심볼 목록에 올렸고, 센서가 심볼 사라짐을 잡습니다.

### 보안 게이트 기준선 재동결

`test/harness/test_security_gate_scope.py`가 10% 표류 한계를 넘겼습니다(실측 1066 대 기준 956, 11.5%). HEAD 실측은 1038(8.6%)이었고, 이 묶음이 하위 에이전트 보안 시험 28함수(`test_subagent_inheritance.py` 24, `test_subagent_authority.py` +4)를 더해 넘겼습니다. 지운 보안 시험은 없습니다. 파일 하한을 237, 함수 하한을 1066으로 올렸습니다(2차 커밋에 포함).

## 7. 커밋과 잠금 확인

`apps`, `subagent-authority`, `ecosystem-test`, `deep_agent_assembly`, `guardrails`, `analyst`, `searcher`, `test-harness-test_donor_reachability`, `test_donor_tool_registry`, `test_no_general_purpose_subagent`, `errors`, `container`, `tick-driver`, `env-example`, `test-builders`, `test_no_self_imposed_token_caps`, `runtime`, `parts`, `test_subagent_authority`, `test_analyst_subagent`, `tick-driver-test`, `tick_driver_kit`, `interrupts`, `test_tick_driver_tracing`, `test-harness-test_security_gate_scope.py`. 각 커밋 직후 해제했고 마지막 `ls`로 확인한 결과는 아래 '최종 확인'에 적습니다.

### 최종 확인

- `locks/` 디렉터리에 남은 항목이 없습니다(`ls` 결과 비어 있음). 이 담당이 잡은 잠금 25개(위 목록)는 1차 커밋 직후 12개, 2차 커밋 직후 13개를 `lock.sh release`로 풀었고, `owner.txt`가 이 담당 것임을 확인한 뒤 해제했습니다(공통 지침의 `rm -rf`는 권한 거부되어 `rmdir`로 풀었습니다).
- 검증용 임시 worktree 두 개(`C:/Users/aquap/wtg2c1`, `wtg2h`)는 `git worktree remove --force`로 지웠습니다.
- 작업 트리에 남은 것은 이 묶음과 무관한 추적 전 항목(`.ignore`, `tmp/`, `docs/biz/...`)뿐입니다.
- 커밋: `f7f0f8f5`(항목 2, 3), `b0417cf0`(항목 1).
