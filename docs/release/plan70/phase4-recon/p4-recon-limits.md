# Phase 4 사전 조사: 실행 한도 (4.5, 4.10, 4.13)

기준: HEAD `3c74f1bd`(브랜치 `codex/plan70-agent-manager`), 설치본 LangChain 1.3.15, LangGraph 1.2.11, deepagents 0.7.5. 읽기 전용 조사이며 레포 파일은 바꾸지 않았고 시험 스위트도 실행하지 않았습니다. 설치본 확인용 스크립트 세 개를 스크래치패드(`.../scratchpad/plan70/p4_limits_probe.py`, `p4_limits_probe2.py`, `p4_ast_scan.py`)에 두었습니다. 가짜 모델과 인메모리 체크포인터만 쓰고 레포에는 쓰지 않습니다.

진행 상태: 전체 작성 완료(절 1~8).

## 요약

| 항목 | 현재 상태(한 줄) | 수정 위치(파일) | PG 필요 | 결정 필요 |
|---|---|---|---|---|
| 4.5 RED 관계 시험 | 설계 §4.11 4번은 HEAD에서 사실입니다. driver `recursion_limit` 60은 patrol에서 모델 호출 약 15회, concierge에서 약 12회에 해당하고, 모델 호출 상한 400은 어떤 정상 구성에서도 먼저 걸리지 못합니다. 두 한도 모두 종료 사유가 일반 실패(`tool_error`)로 기록됩니다 | 새 시험 `test/unit/agents/test_run_limits_order.py`, `test_limit_hit_is_not_a_plain_failure.py` | 불필요(인메모리 체크포인터) | 있음(Q-L1, Q-L3) |
| 4.10 한도 값 정리 | 같은 질문(런 하나가 몇 번까지 모델을 부르는가)에 답하는 값이 5곳에 따로 있고(60, 400, 200, 1000, 4), 정책의 `max_turns`, `step_budget`은 `/tick` 에이전트 경로가 읽지 않습니다. 실행 시간(wall-clock) 한도는 어디서도 강제되지 않습니다 | `tick_driver.py`, `apps.py`, `composition/parts.py::_default_agent_graph`, `composition/runtime.py::build_agent_tick_driver`, `guardrails.py`, `runtime/tick.py`, `kernel/run_queue.py`, `.env.example` | 불필요 | 있음(Q-L1, Q-L2, Q-L3, Q-L5, Q-L7) |
| D-15 `max_no_progress_turns` | 사실로 확인됩니다. 이 값(그리고 `max_repeated_tool_calls`)을 읽어 정지를 판정하는 코드가 `src`에 없습니다. `apps.py:44-45`의 '남은 유일한 제동'은 거짓이고, 값이 있다는 것만 고정하는 시험이 그 거짓을 초록으로 가립니다 | `apps.py:39-45`, `test/unit/model/test_no_self_imposed_token_caps.py:78-87`, (구현 선택 시) 새 middleware, 종료 사유 분류 | 불필요 | 있음(Q-L4) |
| 4.13 D-53 센서 | `src`의 `init_chat_model` 호출은 0건입니다. 그러나 이름 검색으로 안 잡히는 우회(문자열 `model=`, `model=None`의 기본 `ChatAnthropic`)가 `create_agent`, `create_deep_agent` 서명에 열려 있습니다 | 새 시험 `test/harness/test_no_gateway_bypass.py` (+ 선택: `apps.py`, `subagents/analyst.py`, `searcher.py`의 `model` 타입 좁히기) | 불필요 | 있음(Q-L6) |

## 항목별 요약 (공통 형식, 근거는 아래 1~8절)

### 4.5 `recursion_limit`과 모델 호출 상한의 관계 시험
- 현재 상태: 설계 §4.11 4번이 HEAD에서 사실입니다. 60스텝은 patrol 약 15회, concierge 약 12회 호출이고 400회 상한은 도달하지 못합니다. 한도에 닿으면 `tool_error`/`failed`로 기록됩니다(`tick_driver.py:51-54,105-108`, `apps.py:39-59`, `guardrails.py:44-63`, `runtime/tick.py:45-74`, `kernel/run_queue.py:301-308`).
- 수정 위치: 시험 신설만 해당합니다(4.10이 GREEN). 부르는 쪽은 `AgentGraphDriver`를 만드는 `runtime.py:1929`와 업무 엔진 `work_engine_cutover.py:135`입니다.
- 다른 항목과 겹치는 파일: `apps.py`(4.7, 4.9, 4.12), `tick_driver.py`(4.4, 4.3), `guardrails.py`(4.9).
- RED 시험 안: 4절 T1~T5(PG 불필요), 선택 T6(PG). T1은 `CAP=40`에서 15회 만에 `GraphRecursionError`로 끊기는 것을 RED로 삼고, T2는 `recursion_limit >= cap x steps_per_cycle`을 구조 센서로 둡니다.
- 결정이 필요한 것: Q-L1(값과 출처), Q-L3(종료 사유).
- 확인과 추정: 스텝 공식은 설치본 실측으로 확인했고, 하위 에이전트 호출이 부모 한도에 안 잡힌다는 점은 추정입니다.

### 4.10 한도 값 정리
- 현재 상태: 같은 질문에 답하는 값이 `AGENT_RECURSION_LIMIT` 60, `DEFAULT_MAX_MODEL_CALLS` 400, 정책 `max_turns` 200, `step_budget` 1,000, 내부 에이전트 4로 나뉘어 있고, 정책 값 둘은 `/tick` 에이전트 경로가 읽지 않습니다. 도구 호출 상한은 커널 도구에만 있습니다. 실행 시간 한도는 없습니다.
- 수정 위치: `tick_driver.py:51-54,105-108`(driver 필드화), `apps.py:39-59,84-145`, `composition/parts.py:3015-3047`, `composition/runtime.py:1910,1929`, `guardrails.py`, `runtime/tick.py:45-74`, `kernel/run_queue.py:95-105,301-308`, `.env.example:224`. `_default_agent_graph`는 `build_patrol_agent`/`build_concierge_agent`의 유일한 운영 호출처입니다.
- 다른 항목과 겹치는 파일: 7절 표.
- RED 시험 안: 4.5와 같습니다.
- 결정이 필요한 것: Q-L1, Q-L2, Q-L3, Q-L5(설계 §4.5 5번의 `run_limit` 정정), Q-L7.
- 확인과 추정: D-39(`3a9832a6`)가 지운 `GRAPH_RECURSION_LIMIT`은 배포 정의에 있던 이름이고, 읽는 이름 `AGENT_RECURSION_LIMIT`은 배포 정의에 없어 운영 값은 한 번도 조정되지 않은 코드 기본값 60입니다(확인). 한 요청에 수 시간 분량이 들어갔을 때의 재claim 동작은 추정입니다.

### D-15 `max_no_progress_turns` (apps.py:44-45)
- 현재 상태: 사실입니다. 두 knob(`max_no_progress_turns`, `max_repeated_tool_calls`)을 읽어 정지를 판정하는 코드가 `src`에 없습니다. `test_runaway_brakes_survived_the_uncapping`이 값의 존재만 재서 거짓 초록입니다.
- 수정 위치: 선택 B는 `apps.py:39-45`와 `test/unit/model/test_no_self_imposed_token_caps.py:78-87`. 선택 A는 새 middleware와 종료 사유 분류. 선택 C는 `ports/runtime_control.py:264-265`, `run_context.py:37-38,163-164`, 공급자 두 곳, 시험 파일 17개.
- 다른 항목과 겹치는 파일: `apps.py`(4.7, 4.9, 4.10), `run_queue.py`(4.5/4.10).
- RED 시험 안: 선택 A라면 같은 (도구, 인자) 호출을 `max_repeated_tool_calls`회 반복하는 `ScriptedChatModel`이 N번째 호출에서 정지하는 시험(PG 불필요). 선택 B라면 knob이 '읽는 코드 없음'으로 등재됐고 등재가 낡으면 실패하는 시험.
- 결정이 필요한 것: Q-L4. 설계 §4.5 4번(case 단위 '3번째 같은 행동이면 사람에게')과는 단위, 입력, 결과가 달라 합치지 않고 Phase 5로 둡니다(3.5절).
- 확인과 추정: 소비자 0건은 확인(`git grep`). 선택지별 영향 파일 수는 확인.

### 4.13 (D-53) `init_chat_model` 직접 호출 금지 센서
- 현재 상태: `src`의 `init_chat_model` import와 호출은 0건(`git grep -w`는 docstring 3건, AST는 0건). 옛 센서(`b02f401d`가 지움)는 한 모듈(`agents/external/models.py`)의 도달 가능성만 쟀습니다. 문자열 `model=`, `model=None`의 기본 `ChatAnthropic` 같은 우회는 이름 검색으로 보이지 않습니다.
- 수정 위치: `test/harness/test_no_gateway_bypass.py` 신설. 허용 목록은 `model/deepseek_provider.py`, `model/openai_provider.py`, `okf/embedding.py`, `model/resilient_provider.py`(import만)입니다. 선택 보강은 `apps.py:87,121`, `subagents/analyst.py:82`, `searcher.py`의 `model` 타입 좁히기입니다.
- 다른 항목과 겹치는 파일: 센서 파일은 겹침 없음. 타입 좁히기만 4.7, 4.12와 겹칩니다.
- RED 시험 안: 5.4절. 위반 0건이라 센서는 처음부터 GREEN이고, 합성 소스 양성 대조와 변이 시험이 RED 역할을 합니다. PG 불필요.
- 결정이 필요한 것: Q-L6(범위).
- 확인과 추정: 호출 수, 허용 목록, 옛 센서 내용은 확인. 새 센서가 `scripts/`는 보지 않는다는 점은 의도입니다(범위 밖).

## 1. 한도 지도

`/tick` 에이전트 경로(patrol, concierge)에 실제로 적용되는 한도입니다. 모두 HEAD에서 직접 읽어 확인했습니다.

| 한도 | 값 | 정하는 곳 | 읽고 강제하는 곳 | 환경 변수, 정책 스냅샷 | 세는 단위 |
|---|---|---|---|---|---|
| LangGraph `recursion_limit` | 60 | `src/infrastructure/agents/tick_driver.py:51` `DEFAULT_RECURSION_LIMIT = 60`, `:54` `_RECURSION_LIMIT = env_int("AGENT_RECURSION_LIMIT", ...)` | `tick_driver.py:105-108` invoke 설정의 `"recursion_limit"`. 같은 driver를 업무 엔진(`work_engine_cutover.py:135`)도 씁니다 | 환경 변수 `AGENT_RECURSION_LIMIT`(`.env.example:224`)만 있고 배포 정의(`backend-deploy.yml`)에는 없으므로 운영 값은 코드 기본값 60입니다. 정책 스냅샷과 무관 | 그래프 스텝(super-step). invoke 하나마다 새로 시작 |
| 모델 호출 상한 | 400 | `src/infrastructure/agents/apps.py:39` `DEFAULT_MAX_MODEL_CALLS = 400` | `apps.py:48-59` `online_middleware`가 `ModelCallBudget`을 넣고, `middleware/guardrails.py:44-63`의 `before_model`이 `state["messages"]` 안 `AIMessage` 개수가 상한 이상이면 `GuardrailError`. 운영 호출 `parts.py:3015-3047 _default_agent_graph`는 `max_model_calls` 인자를 넘기지 않아 항상 400 | 환경 변수, 정책 모두 없음 | 모델 호출. 체크포인트에 쌓인 메시지를 세므로 승인 재개를 건너 누적 |
| 도구 호출 상한 | 그래프 전체에는 없음 | `ToolCallLimitMiddleware`는 `src`에 없습니다. 정책 `autonomy_limits.max_tool_calls` = 8, `max_tool_calls_per_day` = 1,000(`postgres_policy_provider.py:395-396`) | `kernel/policy_hook.py:695-710 _quota_error`가 `PostgresToolQuotaEnforcer.admit`으로 run당, 테넌트 일일 호출을 셉니다. 대상은 `KernelToolMiddleware`가 맡는 커널 도구뿐이며(`middleware/kernel_tools.py:77-110`), 초과하면 거절 메시지가 도구 결과로 돌아가 모델은 계속 돕니다 | 정책 스냅샷 `autonomy_limits` | 커널 도구 호출(내구 장부). `retrieve_*`, `draft`, `emit_signal`은 세지 않음 |
| 정책 `max_turns` | 200 | `postgres_policy_provider.py:52`, `test/support/static_policy_provider.py` | `run_context.py:161`이 `RuntimeControlKnobs.max_turns`로 옮김. 읽는 곳은 `manager_intelligence.py:181,226,362`(내부 에이전트 `min(max_turns, 4)`)뿐 | 정책 스냅샷 `budget_caps` | `/tick` 에이전트 경로는 읽지 않음 |
| 정책 `step_budget` | 1,000 | 같은 표 `:53` | `run_context.py:162`. 읽는 곳은 `manager_intelligence.py:181,252`(`min(step_budget, 24)`)뿐 | 정책 스냅샷 | `/tick` 에이전트 경로는 읽지 않음 |
| 토큰, 비용 | 입력 1,000,000, 호출당 출력 393,216, 누적 출력 393,216 x 200, 비용 1,000,000,000원(`UNCAPPED_COST_KRW`) | `postgres_policy_provider.py:49,57,67-69` | `run_context.py:171-186`이 `TokenBudget`을 만들고 `model_seam.py:154-172`가 매 호출에 넘기며, `model/gateway.py:1424-1450 _admission`과 `:1521`이 호출 전 최악값과 호출 후 실사용을 대조합니다 | 정책 스냅샷 `budget_caps`. 월 상한이 있으면 `postgres_policy_provider.py:276`에서 `min(max_cost_krw, monthly_cap)` | 토큰, 원화. 누적 장부는 게이트웨이의 `budget_ledger` |
| 퇴행 감지 | `max_no_progress_turns` 20, `max_repeated_tool_calls` 30 | `postgres_policy_provider.py:73-74` | 읽어서 정지시키는 코드 없음(3절) | 정책 스냅샷 | 없음 |
| 실행 시간 | 0(미설정) | `TimeoutPolicy.wall_clock_timeout_ms`, `idle_timeout_ms`, `RuntimeControlKnobs.max_runtime_ms`가 기본 0 | `git grep`으로 확인: `src`에서 이 세 필드를 읽는 코드가 없습니다(`run_context.py:170`은 복사만) | 없음 | 에이전트 경로의 실행 시간은 강제되지 않음 |

토큰, 비용 상한의 내구성은 별도 틈입니다. `/tick` 에이전트 driver의 게이트웨이는 `composition/runtime.py:2909-2911`에서 `build_model_gateway()`를 인자 없이 부르고 `_build_default_agent_driver(... gateway=gateway)`(`:2923`)로 들어옵니다. `build_tick_runtime`의 호출처 `api/worker_main.py:117`이 `model_gateway`를 넘기지 않으므로 이 무인자 호출이 운영 경로입니다. `conn_factory`가 없으면 `budget_ledger`는 기본 `InMemoryModelBudgetLedger`(`model/gateway.py:587`, 주입 분기는 `runtime.py:3592-3601`)라서 tick, 인스턴스가 바뀌면 누적이 초기화됩니다. 이는 설계 §4.11 1번이며 4.1, 4.6 담당 범위입니다. 4.10의 한도 정리가 이 장부 위에서 의미를 가지려면 4.6이 먼저 와야 합니다.

그 밖에 이 경로에 영향이 없는 값입니다.
- dossier 워커: `dossier_graph_seam.py:85` `DOSSIER_MAX_MODEL_CALLS = 40`, 환경 변수 `DEEP_AGENT_MAX_MODEL_CALLS`(`runtime.py:2055-2057`, 기본 40, 최대 400). `dossier_draft_seam.py:78`은 설정 없이 `.invoke(...)`를 부르고 `create_agent`가 `recursion_limit` 9,999를 미리 묶어 두므로(`langchain/agents/factory.py:1831`) 이 경로는 모델 호출 상한이 실제로 먼저 걸립니다.
- 내부 에이전트: `manager_intelligence.py:226` `ModelCallBudget(max_model_calls=min(ctx.control.max_turns, 4))`, `:252` `recursion_limit=min(step_budget, 24)`. 정책 값을 읽는 유일한 자리입니다. 환경 변수 `INNER_AGENT_MAX_TURNS`(`.env.example:282`, 배포 정의 4)는 `parts.py:1931`에서 lease, tick 창 검증(`run_window = provider_window * inner_turns`)에만 쓰이고 모델 호출을 제한하지 않습니다. 코드의 4와 환경 변수의 4는 우연히 일치할 뿐 출처가 둘입니다.
- 평가 shadow: `shadow_runtime.py:284` `recursion_limit: 8`.

## 2. 먼저 걸리는 한도와 LangGraph super-step 실측

### 2.1 super-step과 모델 호출 1회의 관계

`recursion_limit`은 invoke 하나가 실행할 수 있는 super-step 수입니다. 설치본 `langgraph/pregel/_loop.py:1701,1961`은 `self.stop = self.step + self.config["recursion_limit"] + 1`로 정하며, 이 계산은 invoke(또는 resume)가 시작될 때마다 새로 합니다. 따라서 `recursion_limit`은 누적 한도가 아니라 한 번의 invoke(`/tick`에서는 driver 한 번 호출)에 대한 한도입니다. 닿으면 `GraphRecursionError`(`pregel/main.py:3002-3010`)입니다.

`create_agent`로 만든 그래프에서 모델 호출 1회가 쓰는 스텝 수는 `2 + (before_model 훅 개수) + (after_model 훅 개수)`입니다. `model` 노드와 `tools` 노드가 2스텝이고, `before_model` 또는 `after_model`을 정의한 middleware마다 노드가 하나씩 더 생깁니다. `wrap_model_call`, `wrap_tool_call`만 가진 middleware는 노드를 만들지 않습니다. 실측 결과(가짜 모델이 매번 도구를 부르는 루프, `create_deep_agent` 기본 구성, 인메모리 체크포인터)는 다음과 같습니다.

| 구성 | 그래프 노드 | recursion_limit | 모델 호출 수 | 결과 |
|---|---|---|---|---|
| patrol 모양: `ModelCallBudget(400)` + `IdentityOutputGuard` | `ModelCallBudget.before_model`, `IdentityOutputGuard.after_model`, `PatchToolCallsMiddleware.before_agent`, `model`, `tools` | 60 | 15 | `GraphRecursionError` |
| concierge 모양: 위 + `HumanInTheLoopMiddleware` | 위 + HITL의 `after_model` | 60 | 12 | `GraphRecursionError` |
| patrol 모양 | 위 | 25 | 6 | `GraphRecursionError` |
| patrol 모양 | 위 | 9999 | 400 | `GuardrailError` |
| `ModelCallBudget(10)` | 위 | 60 | 10 | `GuardrailError` |

운영 구성의 `Container.online_middleware`(`config/container.py:97-110`의 `TenantScopeMiddleware`, `ReviewGate`, 커널 middleware)는 `wrap_tool_call`만 정의하므로(`tenant_scope.py:42`, `review_gate.py:45`, `kernel_tools.py:88`) 노드를 늘리지 않습니다. 그래서 위 표가 운영 구성의 스텝 소비를 그대로 보여 줍니다(확인). 하위 에이전트(analyst, searcher)의 모델 호출은 부모 그래프의 스텝이 아니라 하위 그래프의 스텝이므로 위 표에 포함되지 않고, 부모의 `ModelCallBudget`(부모 `state["messages"]`를 셈)에도 잡히지 않을 것으로 추정합니다. 4.12 담당이 하위 그래프 한도 상속을 확인해야 합니다(추정).

### 2.2 어느 것이 먼저 걸리는가

설계 §4.11 4번은 HEAD에서 사실이며, 격차가 설계가 말한 것보다 큽니다. `recursion_limit` 60은 patrol에서 모델 호출 약 15회, concierge에서 약 12회입니다. 모델 호출 상한 400이 먼저 걸리려면 patrol에서 약 1,600 스텝(400 x 4), concierge에서 약 2,000 스텝(400 x 5)이 필요합니다. 따라서 지금 400은 운영 구성에서 도달하지 못하는 상한이고 실제 제동은 `recursion_limit` 60입니다. 다음 세 곳의 설명은 두 상한이 같은 단위라는 가정을 담고 있어 사실과 다릅니다: `.env.example:224`('ModelCallBudget과 겹으로 폭주 차단'), `tick_driver.py:52`('겹으로 폭주를 막는다'), `apps.py:12-14`('두 겹으로 막는다').

`create_deep_agent`는 컴파일된 그래프에 `with_config({"recursion_limit": 9_999, ...})`를 미리 묶어 둡니다(`deepagents/graph.py:935-937`). driver가 invoke 설정으로 값을 넘기면 그 값이 이깁니다(실측: 25를 넘기면 6회에서 끊김). 즉 60은 9,999를 **낮추는** 방향의 덮어쓰기이며, driver가 값을 넘기지 않으면 모델 호출 상한 400이 먼저 걸립니다(실측: 400회에서 `GuardrailError`).

### 2.3 한도에 닿으면 어떻게 기록되는가

두 한도 모두 종료 사유가 일반 실패와 구별되지 않습니다. `GraphRecursionError`는 `tick_driver.py:152-153,367-379 _sanitized`에서 `AgentNodeFailure`가 되고, `GuardrailError`는 `DomainError`라서 그대로 통과합니다. 두 경우 모두 `classify_run_failure`(`runtime/tick.py:45-74`)에서 `failure_class="tool_error"`, `retryable=False`가 됩니다. `kernel/run_queue.py:301-308`은 `tool_error`를 종료 사유 `failed`로 기록하고 `_TERMINAL_STATUS_BY_REASON`(`:95-105`)이 상태를 `failed`로 정합니다. `budget_exhausted`로 가는 경로는 `BudgetExhausted` 예외뿐이며 한도 초과는 그 예외를 던지지 않습니다. 따라서 점주 화면과 감사에서 '한도 초과'는 '일반 실패'와 같은 값입니다. `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md:1490`이 적은 '종료 사유 기록을 재는 시험이 없다'는 공백이 HEAD에도 그대로이고, `p3-run-docs.md` 35행도 이를 Phase 4 입력으로 넘겼습니다.

### 2.4 설치본 `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware`와 설계 §4.5 5번

설계 §4.5 5번은 `ModelCallLimitMiddleware(run_limit)`, `ToolCallLimitMiddleware(run_limit)`를 쓰고 `thread_limit`은 쓰지 않는다고 적었습니다(설계 119행). 설치본(`langchain/agents/middleware/model_call_limit.py`)을 읽고 실측한 결과 그 근거 문장에 오류가 있습니다.

- `run_model_call_count`는 `UntrackedValue`라서 체크포인트에 저장되지 않고 invoke마다 0에서 다시 시작합니다(`model_call_limit.py:37-38`). `thread_model_call_count`만 저장됩니다. 실측(`recursion_limit=30`, 같은 thread에서 두 번 invoke): `run_limit=10`은 첫 invoke 7회 + 두 번째 invoke 8회 = 15회가 돌았고, `thread_limit=10`은 7회 + 3회 = 10회에서 멈췄으며, 자체 `ModelCallBudget(10)`도 7회 + 3회에서 `GuardrailError`를 냈습니다.
- 이 레포는 thread를 `{tenant_id}:{run_id}`로 만듭니다(`tick_driver.py:106`). thread가 run마다 새로 생기므로 `thread_limit`은 정확히 'run 전체 누적 상한'입니다. 설계의 '의미가 없다'는 반대이고, 영구 차단 위험은 thread를 run 사이에 공유할 때만 생기는데 설계도 run마다 새 thread를 쓰기로 했으므로 해당하지 않습니다. 반대로 `run_limit`만 쓰면 승인 대기를 거쳐 재개할 때마다 상한이 초기화되어 누적을 막지 못합니다.
- `exit_behavior="end"`(기본)는 한도에 닿으면 가짜 AI 메시지를 넣고 그래프를 정상 종료합니다(실측: 모델 호출 10회, 결과 `ok`). driver는 `next == ()`로 보고 `_terminal`에서 `completed`로 기록하므로 한도 초과가 성공으로 기록됩니다. `exit_behavior="error"`는 `ModelCallLimitExceededError`를 던지고 이는 `DomainError`가 아니라서 `AgentNodeFailure`(`failed`)가 됩니다.
- `ToolCallLimitMiddleware(run_limit=5)`의 기본 `exit_behavior="continue"`는 초과한 도구 호출만 막고 모델은 계속 돕니다(실측: 모델 호출 27회에서 `GraphRecursionError`). 종료를 강제하려면 `"end"` 또는 `"error"`가 필요하고, `"end"`는 위와 같이 완료로 기록됩니다.
- `ModelCallLimitMiddleware`는 `before_model`과 `after_model`을 모두 정의하므로 1회 순환에 스텝을 2개 더 씁니다. 지금 patrol의 `ModelCallBudget`은 1개(`before_model`)입니다.

따라서 설계 §4.5 5번은 다음처럼 고쳐야 합니다. 누적 상한은 `thread_limit` 또는 기존 `ModelCallBudget`으로 하고, 두 한도 모두 `exit_behavior="error"`로 하며, 한도 종류를 종료 사유에 남깁니다.

### 2.5 실행 시간과의 관계

실행 시간(wall-clock)을 강제하는 코드가 에이전트 경로에 없습니다(1절 마지막 행). 지금은 `recursion_limit` 60(약 15회 호출)이 사실상 시간 상한 역할을 합니다. 한편 lease, tick 창 검증(`parts.py:1927-1964 _outer_run_timing_from_env`)은 한 run이 `INNER_AGENT_MAX_TURNS`(4)회 호출 x 공급자 창(60초 x 재시도 2 = 약 120초) = 약 480초 안에 끝난다고 가정합니다(lease 600초, tick 요청 제한 900초, run 1개). patrol, concierge는 이미 이 가정을 넘는 약 15회(최악 약 1,800초)를 허용하고 있고, 4.10에서 400회를 먼저 걸리게 하면 한 번의 `/tick` 요청 안에서 수 시간 분량이 가능해집니다. 이 경우 `/tick` 요청이 제한 시간에 먼저 끊기고 lease 만료로 재claim되어 체크포인트에서 재개되므로 정확성은 유지되지만, 재claim 횟수가 `outer_failure_count`에 쌓여 정책 재시도 상한에 닿으면 알 수 없는 시점에 실패로 끝납니다(추정: `run_queue.py` 재시도 정책 동작을 코드로만 확인). 설계 문서가 이 연결을 다루지 않습니다.

실측으로 확인한 사실이 하나 더 있습니다. `GraphRecursionError`가 난 뒤 같은 thread에서 `invoke(None, ...)`로 재개하면 체크포인트 상태가 보존된 채 이어서 돕니다(실측: 두 번째 invoke에서 +6회, +8회). 따라서 `recursion_limit`을 '한 tick의 작업 조각'으로 쓰고 `GraphRecursionError`를 실패가 아니라 대기(`agent.pending`)로 돌려 다음 tick이 이어받게 하는 설계도 기술적으로 가능합니다(Q-L2의 선택지 b).

## 3. max_no_progress_turns 실사 (D-15)

### 3.1 사실 확인

HEAD에서 사실입니다. `src`에서 이 값과 `max_repeated_tool_calls`가 나타나는 곳은 다음이 전부이고 모두 옮기기, 선언, 공급입니다.

| 위치 | 역할 |
|---|---|
| `src/domain/interfaces/ports/runtime_control.py:264-265` | `RuntimeControlKnobs` 필드(기본 0) |
| `src/application/run_context.py:37-38` | 정책에 반드시 있어야 하는 cap 목록 `_REQUIRED_BUDGET_CAPS` |
| `src/application/run_context.py:163-164` | `caps[...]`를 `RuntimeControlKnobs`에 복사 |
| `src/infrastructure/policy/postgres_policy_provider.py:73-74` | 기본값 20, 30 공급 |
| `test/support/static_policy_provider.py:60-61` | 시험용 공급 |
| `src/infrastructure/agents/apps.py:44-45` | '유한하게 둔다 ... `max_no_progress_turns`가 예산을 푼 뒤 남은 유일한 runaway 제동'이라는 설명 |

`.max_no_progress_turns`, `.max_repeated_tool_calls` 속성을 읽는 코드는 `src`에 0건입니다(`git grep -E "\.max_(no_progress_turns|repeated_tool_calls)\b" -- src`). `TerminationReason.NO_PROGRESS`, `STALLED`의 생산자도 0건입니다(`runtime_control.py:38-39` 정의와 `observability/runtime_trace.py:186`의 실패 상태 집합만 있음). 판정 함수 `detect_no_progress`는 Phase 2에서 지웠습니다(`TESTING.md:86,511`). 값이 얼려 둔 옛 스냅샷에도 실려 있어, 키를 요구하는 쪽(`_REQUIRED_BUDGET_CAPS`)을 건드리면 옛 run 재개가 깨질 수 있습니다.

### 3.2 거짓 초록을 만드는 시험

`test/unit/model/test_no_self_imposed_token_caps.py:78-87 test_runaway_brakes_survived_the_uncapping`은 두 값이 `0 < x < 10_000`인지 확인하며 docstring에 '이것이 남은 방어다'라고 적습니다. 값이 존재하는지만 재고 그 값을 읽는 제동이 있는지는 재지 않으므로, 제동이 없는데 시험은 초록입니다. `test/unit/application/test_run_context.py:64-65`, `test/unit/policy/test_static_policy_provider.py:34-35`도 같은 모양입니다.

### 3.3 지금 실제로 있는 폭주 제동

| 제동 | 실제 동작 |
|---|---|
| `recursion_limit` 60 | 약 15회 호출에서 실패. 사실상 유일한 폭주 제동 |
| `ModelCallBudget` 400 | 운영 구성에서 도달하지 못함 |
| 도구 호출 8회(정책) | 커널 도구만, 초과해도 모델은 계속 돎 |
| 게이트웨이 예산 | 비용 상한이 사실상 무제한(10억 원), 장부는 메모리(1절) |
| 같은 도구 반복, 진전 없음 | 감지하는 코드 없음 |

4.10에서 400을 먼저 걸리게 하면 폭주가 허용되는 길이가 약 27배(15회에서 400회)가 되는데 반복 감지 제동은 여전히 없습니다. 따라서 D-15의 선택과 4.10의 값은 서로 묶인 결정입니다.

### 3.4 선택지

| 선택 | 내용 | 변경 범위 | 비용과 위험 |
|---|---|---|---|
| A. 실제 제동 구현(축소판) | 반복 도구 호출 감지 middleware 1개. 같은 (도구 이름, 정규화한 인자 해시)가 연속 `max_repeated_tool_calls`회, 또는 같은 (호출, 결과 해시)가 연속 `max_no_progress_turns`회면 정지. 상태는 `state["messages"]`에서 유도하므로 체크포인트에 저장된 값이 누적되고 새 상태 채널이 필요 없습니다. 노드를 늘리지 않으려면 `wrap_tool_call`에서 구현합니다 | 새 middleware 파일, `apps.py::online_middleware`, 값 전달(`_default_agent_graph` -> middleware), 종료 사유 | 정지 사유를 새 값(`no_progress`, `stalled`)으로 기록하려면 `FailureEnvelope.failure_class` 리터럴(`ports/state_runtime.py:75-90`), `run_queue.py`의 사유 표 두 곳, `test_runtime_contracts.py`, SPEC을 한 PR에서 고쳐야 합니다(PLAN_27 1496행 규약). `budget_exhausted`에 접으면 계약 변경이 없습니다. 기본값 20, 30은 매우 느슨해서(같은 호출 30번) 값 조정도 필요합니다 |
| B. 설명과 시험 정정 | `apps.py:39-45`의 거짓 문장을 고치고, `test_runaway_brakes_survived_the_uncapping`을 '두 값은 아직 읽는 코드가 없다'는 등재(`_AWAITING_DECISION` 패턴, `test_deploy_runtime_env_has_a_reader.py`와 같은 방식)로 바꿉니다. 값은 남깁니다 | `apps.py`, 시험 1개 | 폭주 제동은 늘지 않습니다. 정직해질 뿐입니다 |
| C. 값 삭제 | `RuntimeControlKnobs` 두 필드, `_REQUIRED_BUDGET_CAPS`, 공급자 두 곳, 값을 쓰는 시험 파일 17개(integration 11, security 1, support 1, unit 4)를 고칩니다 | 넓음. 얼려 둔 옛 스냅샷의 키 호환 처리도 필요 | 비용이 크고 위험이 큽니다. 권고하지 않습니다 |

### 3.5 설계 §4.5 4번(반복 행동 감지)과의 관계

겹치는 부분과 겹치지 않는 부분이 있습니다. 설계 §4.5 4번은 `judge_reassessment`(`src/domain/services/manager_reassessment.py:85-100`)의 규칙을 middleware로 옮기는 것입니다. 이 규칙은 재판단 회차(case)를 단위로, `ActionSignature`가 같은 행동을 연속 `MAX_SAME_ACTION_REPEATS`(2)회 고른 뒤 세 번째면 사람에게 넘기고(`ESCALATE_REPEATED`), 회차가 `DEFAULT_MAX_REASSESSMENTS`(6)에 닿으면 넘깁니다(`ESCALATE_LIMIT`). 입력은 DB에 저장된 이전 회차의 행동 서명이고 결과는 '사람에게 넘기기'라는 업무 결과입니다. D-15의 제동은 한 run 안의 도구 호출 반복(임계 20 또는 30)이고 입력은 그 run의 메시지이며 결과는 run 정지입니다. 단위, 임계, 입력, 결과가 모두 다르므로 하나로 합치지 않습니다. 다만 '같은 서명이 반복되는지 세는 함수'는 공유할 수 있습니다. 권고는 D-15의 run 로컬 제동을 Phase 4에서 만들고(patrol, concierge, dossier 경로에도 적용되므로), 설계 §4.5 4번의 case 단위 규칙 이동은 매니저 전용이므로 Phase 5로 두는 것입니다.

## 4. 4.5 RED 시험 안

모두 PG가 필요하지 않습니다. `test/integration/agents/test_apps.py`가 쓰는 `build_container(store=InMemoryStore())`, `test/support/models.py`의 `ScriptedChatModel`, `tool_call_message`와 `langgraph.checkpoint.memory.InMemorySaver`로 구성합니다. `AgentGraphDriver`는 그래프에 `get_state`와 `invoke`만 요구하므로 인메모리 체크포인터 그래프에서 실제 `__call__`을 부를 수 있습니다. driver 호출에는 `ClaimedRun(run_id=<uuid>, run_version=0, status="running")`과 `tenant_id` 속성을 가진 scope(canonical UUID)가 필요합니다(`checkpoint_thread_id` 검증, `tick_driver.py:106`).

현재 시험이 재는 것과 못 재는 것은 다음과 같습니다. `test/integration/agents/test_apps.py::TestRunawayLoopTerminatesExplicitly`와 `test_guardrails.py::TestModelCallBudget`은 에이전트를 직접 invoke하고(`recursion_limit` 설정 없음, 기본 9,999) 상한 초과가 `GuardrailError`로 끝나는지 봅니다. 즉 상한 자체는 재지만 driver가 붙이는 `recursion_limit`과의 관계, 종료 사유 기록, 승인 재개를 건너는 누적은 재지 않습니다. `recursion_limit`을 단언하는 시험은 `test_agent_tool_roundtrip.py`(25를 직접 넘김)와 live 시험뿐이고 driver 설정을 재는 시험은 없습니다.

| 번호 | 파일과 이름 | 단언 | HEAD에서 기대 결과 |
|---|---|---|---|
| T1 | `test/unit/agents/test_run_limits_order.py::test_the_model_call_cap_fires_before_the_recursion_limit[patrol, concierge]` | 매 턴 서로 다른 `call_id`로 `retrieve_criteria`를 부르는 `ScriptedChatModel`(응답 `CAP + 5`개)로 `build_patrol_agent`/`build_concierge_agent(max_model_calls=CAP)`(`CAP=40`)를 `AgentGraphDriver`로 구동합니다. `len(model.calls) == CAP`이고 발생한 예외가 모델 호출 상한 예외(`GuardrailError` 또는 그 하위 클래스)이며 `GraphRecursionError`가 원인인 `AgentNodeFailure`가 아님을 단언 | RED: patrol 15회, concierge 12회에서 `AgentNodeFailure("agent graph failed inside a node (GraphRecursionError)")` |
| T2 | 같은 파일 `::test_the_recursion_limit_covers_the_cap_for_every_assembled_graph` | `parts._default_agent_graph`로 patrol(executor 없음)과 concierge(가짜 executor)를 조립하고, `steps_per_cycle = 2 + 노드 이름이 '.before_model' 또는 '.after_model'로 끝나는 개수`(`graph.get_graph().nodes`)를 계산한 뒤 `driver가 쓰는 recursion_limit >= max_model_calls * steps_per_cycle`을 단언. 4.9가 훅을 더하면 이 시험이 빨개져 한도 재계산을 강제합니다 | RED: 60 < 400 x 4 |
| T3 | `test/unit/agents/test_limit_hit_is_not_a_plain_failure.py::test_a_limit_hit_is_recorded_as_a_limit[recursion, model_calls]` | 두 한도 예외를 `_sanitized`와 `classify_run_failure`에 통과시켜 `failure_class`가 결정한 값(Q-L3 권고: `budget_exhausted`), `retryable is False`임을 단언 | RED: 둘 다 `tool_error` |
| T4 | 같은 파일 `::test_a_limit_hit_never_reads_as_a_completed_run` | 한도에 닿은 run은 `DriveOutcome(event_name="agent.completed", termination_reason="completed")`를 돌려주지 않고 예외로 끝남(`pytest.raises`)을 단언. `ModelCallLimitMiddleware`의 `exit_behavior="end"` 선택을 막는 특성 시험 | 현재는 GREEN(자체 `ModelCallBudget`은 예외를 던짐). 구현을 `end`로 바꾸면 RED가 되는 보호 시험 |
| T5 | `test_run_limits_order.py::test_the_model_call_cap_counts_across_a_resume` | `InMemorySaver` 그래프를 작은 `recursion_limit`으로 두 번 invoke(두 번째는 `None`)했을 때 모델 호출 합계가 `CAP`을 넘지 않음을 단언 | GREEN 특성 시험(실측: 7 + 3 = 10). `run_limit`로 바꾸는 후퇴를 막음 |
| T6 (선택, PG) | `test/integration/test_run_limit_termination_reason_pg.py` | tick을 한 번 돌려 `graph_runs.termination_reason`과 `status`가 결정한 값으로 기록됨을 단언. `test_outer_retry_wall_clock_pg.py`의 driver 조립 방식을 따름 | RED. 단위 T3로 충분하면 생략 가능 |

T1과 T2는 방향이 다릅니다. T1은 동작(실제로 어느 쪽이 먼저 터지는가), T2는 구조(훅 개수를 곱한 값이 맞는가)를 잽니다. T2가 없으면 4.9가 `before_model` 훅을 추가할 때 한도가 조용히 어긋납니다. 이 두 시험은 위 §2.1의 실측 공식이 정확하다는 가정에 서 있으므로, 구현 때 같은 공식이 설치본 업그레이드 뒤에도 맞는지 T2가 함께 지킵니다.

## 5. 4.13 init_chat_model 직접 호출 센서 안 (D-53)

### 5.1 현재 직접 호출 수

`git grep -n -w init_chat_model -- src`는 3건이고 모두 문장 속 언급입니다(`agents/model_seam.py:5`, `composition/config.py:58`, `composition/parts.py:2932`의 docstring). 호출과 import를 AST로 센 결과는 0건입니다. 레포 전체(`archive/reference`, `docs/release` 제외)에서는 `test/e2e/agents/test_grounding_live.py:15,34`, `test_grounding_strictness_live.py:37,76`의 live 시험 두 개가 의도적으로 직접 호출합니다(B6c가 `build_review_model`을 대체함).

`src`의 provider 클래스, SDK 생성은 AST로 다음 네 곳입니다(`src` 640개 `.py`).

| 파일:줄 | 무엇 | 게이트웨이 뒤인 근거 |
|---|---|---|
| `src/infrastructure/model/deepseek_provider.py:204,207` | `ChatDeepSeek(...)` 지연 생성 | `make_deepseek_provider`가 `StaticModelGateway(provider=...)`에 들어가는 전송 계층 |
| `src/infrastructure/model/openai_provider.py:237,239` | `OpenAI(...)` | `make_openai_vision_provider`(`composition/parts.py:1769`)의 vision 전송 |
| `src/infrastructure/okf/embedding.py:80,82` | `OpenAI(...)` | `make_openai_embedder`(`runtime.py:3578-3585`)가 게이트웨이의 `embedding_provider`로 들어감 |
| `src/infrastructure/model/resilient_provider.py:30` | `import openai` | 예외 타입 분류만 하고 클라이언트를 만들지 않음 |

### 5.2 Phase 2에서 지워진 옛 센서가 쟀던 것

`b02f401d`(B6c)가 지운 `test/harness/test_donor_reachability.py::test_the_gateway_bypassing_donor_model_builder_stays_unreachable`(`git show b02f401d^:test/harness/test_donor_reachability.py`로 확인)는 `_DELIBERATELY_UNUSED` 사전에 모듈 `src.infrastructure.agents.external.models`(`init_chat_model`을 직접 부르던 47줄짜리 도너 모듈) 하나만 올려 두고, 그 모듈이 도너 트리(`src/infrastructure/agents` 등)의 진입점에서 **import로 도달 가능해지면** 실패하는 센서였습니다. 즉 재는 대상은 호출이 아니라 한 모듈의 도달 가능성이었습니다. 따라서 (1) 다른 파일이 `init_chat_model`을 직접 부르면 잡지 못했고, (2) 도너 트리 밖(`src/infrastructure/composition`, `model` 등)은 보지 않았으며, (3) provider 클래스 직접 생성도 보지 않았습니다. 모듈을 지우면서 센서도 함께 사라졌고(`test_unreachable_donor_modules_match_the_intended_list`를 먼저 RED로 만든 뒤 삭제), 그 뒤로 우회를 재는 시험은 없습니다(`p2-run-pd1.md` 219행 '남은 문제 4').

### 5.3 이름 검색으로 안 잡히는 우회

`create_agent`와 `create_deep_agent`는 `model`로 문자열을 받으며 내부에서 `init_chat_model`을 부릅니다. `create_deep_agent(model=None)`이면 기본 모델 `ChatAnthropic(model_name="claude-sonnet-4-6")`을 만듭니다(`deepagents/graph.py:140-148,163`). 둘 다 게이트웨이를 우회하는 호출입니다. HEAD의 호출 지점은 모두 변수를 넘기므로 지금은 위반이 없습니다(`apps.py:104,135`, `dossier_graph_seam.py:243`, `manager_intelligence.py:230`, 하위 에이전트 spec `analyst.py:99`). 그러나 서명이 `model: str | BaseChatModel`(`apps.py:87,121`, `subagents/analyst.py:82`)이라 문자열 전달이 타입상 허용되고, `init_chat_model`이라는 글자를 찾는 센서로는 이 경로를 볼 수 없습니다. Phase 4가 `create_deep_agent`를 더 손보므로(4.7, 4.12) 실제로 닿기 쉬운 자리입니다.

### 5.4 센서 안

파일: `test/harness/test_no_gateway_bypass.py`(상시 실행, 마커 없음, PG 불필요). 형제 센서 `test_langfuse_boundary.py`의 방식을 따릅니다(`rglob`, 양성 대조, 파일 존재 확인).

- 스캔 대상: `src/**/*.py`. `git ls-files`가 아니라 `rglob`로 합니다(추적 전 새 파일도 잡아야 하는 센서이기 때문입니다).
- 금지 항목(AST, 주석과 docstring은 무시): ① `init_chat_model`, `init_embeddings`의 import나 호출, ② `langchain_openai`, `langchain_deepseek`, `langchain_anthropic`, `langchain_google_genai`, `langchain_ollama`, `langchain_community`, `openai`, `anthropic`, `litellm`, `google.genai`의 import(함수 안 지연 import 포함), ③ `Chat*`, `OpenAI`, `AsyncOpenAI`, `Anthropic` 호출, ④ `create_agent`, `create_deep_agent` 호출에서 `model=` 키워드가 없거나 `None`이거나 문자열 상수/f-string인 경우, ⑤ 하위 에이전트 spec dict의 `"model"` 값이 문자열 상수인 경우.
- 허용 목록(정확히 파일과 이름 쌍, 이유 문자열 필수): `model/deepseek_provider.py`(`langchain_deepseek`, `ChatDeepSeek`), `model/openai_provider.py`(`openai`, `OpenAI`), `okf/embedding.py`(`openai`, `OpenAI`), `model/resilient_provider.py`(`openai` import, 호출 없음). `src/infrastructure/model/` 전체를 허용하지 않고 파일 단위로 한정해 새 파일이 조용히 허용되지 않게 합니다.
- 허용 목록이 낡았는지 확인하는 시험: 항목마다 실제로 한 건 이상 일치해야 하며 일치가 0건이면 실패해 삭제를 강제합니다(`test_deploy_runtime_env_has_a_reader.py::test_the_awaiting_decision_register_is_not_stale`와 같은 방식).
- 양성 대조: ① 스캐너 함수에 합성 소스 문자열(`init_chat_model("x")`, `from langchain_openai import ChatOpenAI`, `create_deep_agent(model="a:b")`, `create_deep_agent()`, `{"model": "a:b"}`)을 넣어 각각 위반으로 잡힘, ② 허용 목록이 빈 상태에서 실제 트리를 스캔하면 `deepseek_provider.py`의 `ChatDeepSeek`가 잡힘(스캐너가 실제 파일을 읽는다는 증거), ③ 스캔한 파일 수가 500을 넘음.
- 이 센서는 HEAD에서 처음부터 초록입니다(위반 0건). TDD의 RED는 양성 대조(스캐너 구현 전 import 실패, 합성 소스가 잡히지 않음)와 변이 시험(스크래치 사본에 `init_chat_model("x")`를 넣으면 빨개짐)으로 만듭니다.

선택 보강(결정 필요, Q-L6): `build_patrol_agent`, `build_concierge_agent`, `build_analyst`, `build_searcher`의 `model` 타입을 `BaseChatModel`로 좁히고 함수 앞머리에 `isinstance(model, BaseChatModel)` 검사를 둡니다. 센서가 호출 지점만 보는 반면 이쪽은 서명이 문자열을 아예 받지 못하게 합니다. 변경 파일이 `apps.py`, `subagents/*.py`라서 4.7과 겹칩니다.

## 6. 결정이 필요한 것과 권고안

| 번호 | 질문 | 선택지 | 권고와 근거 |
|---|---|---|---|
| Q-L1 | 모델 호출 상한의 값과 출처 | (a) 코드 상수 400 유지, (b) 정책 `max_turns`(200)를 단일 출처로 사용, (c) 더 낮은 값 | (a)를 권고합니다. `apps.py:39-45`가 사용자 결정(2026-08-19, 24에서 400으로)을 적고 있어 값을 낮추면 그 결정을 되돌립니다. 정책 `max_turns`, `step_budget`은 `/tick` 에이전트 경로가 읽지 않는다고 명시만 하고, 정책 단일 출처로의 이동은 매니저가 자기 한도를 갖는 Phase 5로 미룹니다. (b)를 고르면 값이 400에서 200으로 줄어드는 것이 사용자 확인 사항입니다 |
| Q-L2 | `recursion_limit`의 역할 | (a) 백스톱으로만 쓰고 모델 호출 상한에서 유도(`cap x steps_per_cycle + 여유`), (b) tick당 작업 조각으로 두고 `GraphRecursionError`를 `agent.pending`으로 돌려 다음 tick이 재개 | Phase 4에서는 (a)를 권고합니다. 코드 변경이 작고 T1, T2가 직접 재는 구조입니다. 다만 2.5절의 실행 시간 문제(수 시간 분량이 한 요청에 들어갈 수 있음)가 (a)로 더 커지므로, (b) 또는 별도의 실행 시간 한도를 후속 항목으로 등재하는 것을 같이 결정해야 합니다. 값을 주 세션이 정하려면 실제 run의 모델 호출 수 분포가 필요한데 레포에는 그 측정이 없습니다(추정: 트레이스 싱크 `agent.step`에서 뽑을 수 있음) |
| Q-L3 | 한도 초과의 종료 사유 | (a) 기존 `budget_exhausted`로 접고 한도 종류는 로그와 감사 detail에 기록, (b) 새 사유(`step_limit`, `no_progress`, `stalled`)를 계약에 추가 | (a)를 권고합니다. (b)는 `FailureEnvelope` 리터럴, `run_queue` 사유 표 두 곳, `ports`, SPEC, `test_runtime_contracts.py`를 같이 고쳐야 하고, 매니저 테이블 마이그레이션 여러 개(`0149`, `0151`, `0154`, `0168`, `0172`, `0176`)가 종료 상태 목록을 `IN ('completed','failed','timed_out','budget_exhausted','cancelled', ...)`으로 박아 두었으므로 새 상태 값은 마이그레이션 영향이 큽니다. 새 상태 없이 `termination_reason` 텍스트만 늘리는 변형(상태는 `failed`)은 코드만 바꾸면 됩니다 |
| Q-L4 | D-15: `max_no_progress_turns`, `max_repeated_tool_calls` | A 구현(축소판), B 정정만, C 삭제 | B는 필수(거짓 설명과 거짓 초록 시험), A는 4.10이 폭주 허용 길이를 약 27배로 늘리는 만큼 함께 하기를 권고합니다. C는 17개 시험 파일과 옛 스냅샷 호환 때문에 권하지 않습니다. A를 고르면 임계 기본값(20, 30)이 너무 느슨한지(같은 호출 30번)도 정해야 합니다 |
| Q-L5 | 설계 §4.5 5번 정정 | `run_limit` 유지 / `thread_limit`(또는 기존 `ModelCallBudget`)과 `exit_behavior="error"`로 정정 | 정정을 권고합니다(2.4절 실측). 설계 문서 수정은 주 세션 판단입니다. 정정하지 않고 구현하면 승인 재개마다 상한이 초기화되고 한도 초과가 완료로 기록됩니다 |
| Q-L6 | 4.13 센서 범위 | 이름 검색만 / AST로 provider 클래스, SDK, `create_*`의 `model=` 검사 포함 / 서명 타입 좁히기까지 | 중간 단계(AST로 `create_*`의 `model=`까지)를 권고합니다. 이름 검색만으로는 5.3절의 우회가 열려 있습니다. 서명 좁히기는 4.7, 4.12와 같은 파일이므로 그 묶음에 맞추어 함께 하는 편이 낫습니다 |
| Q-L7 | `AGENT_RECURSION_LIMIT` 환경 변수 | 삭제하고 상수에서 유도 / 유지하되 하한 있는 `_bounded_int_env`로 읽고 배포 정의에도 싣기 | 삭제를 권고합니다. 운영에서 한 번도 조정된 적이 없고(배포 정의에 없음), D-39가 지운 `GRAPH_RECURSION_LIMIT`과 같은 '이름만 있는 손잡이'를 만들 위험이 있습니다. 유지한다면 현재 `env_int`는 하한이 없어(0이나 음수는 invoke 시점에야 `ValueError`) `_bounded_int_env`로 바꿔야 하고, 배포 정의에 싣는다면 `test_deploy_runtime_env_has_a_reader.py`가 읽는 코드를 요구합니다. 삭제하면 `.env.example:224`를 같은 커밋에서 지워야 합니다(`test_env_key_parity`) |

Phase 3 D-39 사실의 반영: `3a9832a6`이 `backend-deploy.yml`의 `GRAPH_RECURSION_LIMIT=50`(읽는 코드가 PLAN_44 Phase 3에서 사라진 이름)과 `.env.example`의 같은 줄을 지웠고, 읽는 이름은 `AGENT_RECURSION_LIMIT`뿐이며 배포 정의에는 실려 있지 않습니다. 따라서 운영의 `recursion_limit`은 한 번도 조정되지 않은 코드 기본값 60입니다. 이 값을 4.10이 바꾸면 운영 동작이 바뀌는 첫 사례가 됩니다. 이름을 새로 배포 정의에 실으려면 `test/unit/deploy/test_deploy_runtime_env_has_a_reader.py`(키마다 `src`에 문자열 상수 읽기가 있어야 함)가 요구하는 읽는 코드를 같이 둬야 합니다.

## 7. 다른 Phase 4 항목과 겹치는 파일

| 파일 | 겹치는 항목 | 비고 |
|---|---|---|
| `src/infrastructure/agents/apps.py` | 4.5/4.10(상수, `online_middleware`), 4.7(`HarnessProfile`로 general-purpose 끄기, `create_deep_agent` 호출 두 곳), 4.9(실행 확인 middleware 삽입), 4.12(하위 에이전트 상속), 4.13(`model` 타입 좁히기) | 한 실행 묶음으로 묶는 편이 안전합니다. 특히 4.9가 `before_model` 훅을 넣으면 1회 순환 스텝이 늘어 4.10의 `recursion_limit` 계산과 T2가 영향을 받습니다. 가능하면 훅 노드를 만들지 않는 `wrap_model_call`, `wrap_tool_call`로 구현하도록 4.9에 전달해야 합니다 |
| `src/infrastructure/agents/tick_driver.py` | 4.10(`_RECURSION_LIMIT`), 4.4(중지 요청), 4.3(`context_for`가 만드는 매장 ID), 4.1 | driver는 업무 엔진 경로(`work_engine_cutover.py:135`)와 공용입니다. `recursion_limit`을 driver 필드로 바꿀 때 기본값을 남겨 엔진 경로와 `AgentGraphDriver`를 만드는 시험 약 15개 파일을 깨지 않게 해야 합니다 |
| `src/infrastructure/composition/parts.py::_default_agent_graph` (`:3015-3047`) | 4.6(게이트웨이 연결), 4.7, 4.8, 4.10 | `build_patrol_agent`/`build_concierge_agent`의 유일한 운영 호출처입니다. 한도 값을 run마다 넘기려면 여기와 `runtime.py::build_agent_tick_driver`(`build_graph(...)` 호출 `:1910`, `AgentGraphDriver(...)` 생성 `:1929`)를 같이 고칩니다 |
| `src/infrastructure/composition/runtime.py` | 4.1/4.6(`:2909-2911`의 `build_model_gateway()` 무인자 호출), 4.3, 4.12(`build_agent_subagents`), 4.10 | 큰 파일이라 같은 묶음에서 여러 항목이 동시에 만지면 충돌합니다 |
| `src/infrastructure/agents/middleware/guardrails.py` | 4.5/4.10(예외 종류), 4.9 | `ModelCallBudget`의 예외를 하위 클래스로 만들어도 `test_apps.py`, `test_guardrails.py`의 `pytest.raises(GuardrailError, match="모델 호출")`는 통과합니다 |
| `src/infrastructure/runtime/tick.py::classify_run_failure`, `src/infrastructure/kernel/run_queue.py` (`:95-105`, `:301-308`) | 4.5/4.10(종료 사유), 4.4(중지) | 종료 사유 분류의 단일 정본입니다 |
| `src/infrastructure/policy/postgres_policy_provider.py`, `test/support/static_policy_provider.py`, `src/application/run_context.py` | D-15 선택 C, Q-L1(b), 4.1(budget_caps) | 값을 읽는 쪽을 바꿀 때만 해당합니다 |
| `.env.example`, `test/unit/model/test_no_self_imposed_token_caps.py` | 4.10(Q-L7), D-15(B) | `:224`와 `:78-87` |
| `test/harness/test_no_gateway_bypass.py`(신설) | 4.13만 | 다른 항목과 겹치는 파일이 없습니다. `test_donor_reachability.py`의 `_DELIBERATELY_UNUSED = {}`는 건드리지 않습니다 |
| `src/infrastructure/agents/subagents/analyst.py`, `searcher.py` | 4.12, 4.13(선택 보강) | `model: str | BaseChatModel` 서명(`analyst.py:82`) |

실행 묶음 제안: ① 4.13 센서만 따로(충돌 없음, 먼저 가능), ② 4.5 시험 + 4.10 + 종료 사유 분류(`tick_driver.py`, `apps.py`, `guardrails.py`, `tick.py`, `run_queue.py`, `parts.py`, `runtime.py`의 build_graph 호출 한 곳, `.env.example`), ③ D-15 선택에 따른 정정 또는 middleware(②와 `apps.py`가 겹치므로 ② 뒤에). 4.9의 훅 방식은 ②의 입력입니다.

## 8. 확인과 추정의 구분

- 확인(직접 읽거나 실측): 1절 표의 모든 위치와 값, 2.1절 표(스크립트 실측), 2.2절의 9,999 덮어쓰기, 2.3절의 종료 사유 경로(코드 읽기), 2.4절의 `run_limit` 초기화와 `thread_limit` 누적(실측), 3.1절의 소비자 0건(`git grep`), 5.1절의 호출 수(`git grep -w`와 AST), 5.2절의 옛 센서 내용(`git show b02f401d^`), 5.3절의 deepagents 기본 모델(설치본 소스).
- 추정: 하위 에이전트 모델 호출이 부모 한도에 안 잡힌다는 점(2.1절), 한 요청에 수 시간 분량이 들어갔을 때 재claim과 `outer_failure_count`의 실제 상호작용(2.5절), 실제 run의 모델 호출 수 분포(측정 자료 없음), `AgentGraphDriver`를 만드는 시험 약 15개 파일이 새 선택 필드로 깨지지 않는다는 점(필드 기본값이 있으면 그렇다고 판단).
- 실행하지 않은 것: 레포 시험 스위트 전체. 스크래치 스크립트는 가짜 모델만 썼고 네트워크, DB, 레포 쓰기가 없습니다.
