# Phase 4 사전 조사: 4.4·4.9 그래프 실행 중 중지 요청

> 작성: 2026-10-08. 읽기 전용 조사입니다. 시험은 실행하지 않았고, 설치본 확인용 짧은 `uv run python` 명령 3개만 파일 변경 없이 실행했습니다. 브랜치 `codex/plan70-agent-manager`, HEAD `3c74f1bd`에서 읽었습니다. 설치본은 langchain 1.3.15, langgraph 1.2.11, deepagents 0.7.5입니다(`uv run` 출력으로 확인). 파일 경로는 레포 루트 기준입니다.

## 요약

| 항목 | 현재 상태(한 줄) | 수정 위치(파일) | PG 필요 | 결정 필요 |
|---|---|---|---|---|
| 4.4 RED: 그래프 실행 중 중지 요청이 다음 모델 호출 전에 반영되는 시험 | 틈이 HEAD에 그대로 있습니다. 중지는 `graph.invoke`가 끝난 뒤에야 `run_tick`이 소비하고(`src/infrastructure/runtime/tick.py:270-280`), 그래프 안에는 중지를 읽는 곳이 없습니다 | 시험 3개를 새로 만듭니다(아래 4.4 절). 운영 코드는 바꾸지 않습니다 | RED-A와 RED-B는 불필요, RED-C만 필요 | 없음 |
| 4.9 GREEN: 실행 확인 middleware(중지 요청, run 버전) | 없습니다. `resolve_context`가 driver 시작에 1회만 중지와 run 버전을 확인합니다(`src/infrastructure/composition/runtime.py:1709`) | 새 `src/infrastructure/agents/middleware/run_authority.py`, `agents/config/container.py`, `composition/parts.py`, `composition/runtime.py`, 기존 시험 1개 | 구현과 단위 확인은 불필요, 통합 확인(RED-C)은 필요 | 있음: 결정 1~6(아래 4.9 절) |

권고안 요약입니다.

1. 종료 표현은 예외 `RunStopRequested`(모델 호출 전 `before_model`, 도구 호출 전 `wrap_tool_call`)로 합니다. `jump_to: "end"`로 정상 종료시키지 않습니다. 던진 예외는 `run_tick`의 기존 규칙 '중지가 driver 실패보다 우선'(`test/unit/runtime/test_tick_failure_isolation.py:96-102`)에 그대로 들어갑니다.
2. 확인 질의는 driver가 이미 받는 `resolve_context`(`RunContextResolver.resolve`)를 호출마다 다시 부르는 것으로 합니다. 새 포트도 `build_agent_tick_driver`의 새 인자도 만들지 않습니다. 이 레포는 침묵 기본값을 금지해 새 인자를 명시 주입으로 만드는 관례여서(`runtime.py:1673-1696`), 새 필수 인자를 두면 시험 파일 10개의 호출 18곳(`git grep` 계수)을 함께 고쳐야 합니다.
3. 회사 전체 정지(D-44 `delegation_policy_revocations`, `effect_kill_switch`)는 Phase 4에서 그래프 안에 넣지 않습니다. 이 둘은 발송 직전 문에서 막는 장치이고, 외부 효과 등록부(4.11, 4.14)가 정할 일입니다.
4. 적용 대상은 patrol, concierge 주 그래프를 필수로 하고, 이름 있는 하위 에이전트는 4.12가 같은 middleware를 spec에 넣습니다. MON-03 dossier 그래프와 mgr01 `create_agent` 경로는 제외합니다(각각 job lease 확인과 SQL 확인이 이미 있음).
5. 위치는 `TenantScopeMiddleware` 바로 뒤, `ReviewGate`와 `KernelToolMiddleware`보다 바깥입니다. 안쪽에 두면 커널 도구 호출은 `KernelToolMiddleware`가 `handler`를 부르지 않고 직접 답하므로 가드에 도달하지 않습니다.
6. 4.7(general-purpose 하위 에이전트 끄기)이 4.9의 선행 조건입니다. 켜 둔 채로는 `task` 도구로 만든 하위 에이전트 안에서 중지가 반영되지 않습니다.
7. 4.9를 `before_model` 훅으로 만들면 모델 호출마다 그래프 단계가 1개 늘어납니다(측정함). 4.5, 4.10의 `recursion_limit` 계산은 4.9 뒤에 해야 합니다.

## 4.4 그래프 실행 중 중지 요청이 다음 모델 호출 전에 반영되는 시험

- 현재 상태: 계획서와 설계 §4.11 5번의 주장이 HEAD에서 그대로 사실입니다. 중지 요청은 `graph_runs.stop_requested_at`에 기록되고(근거 1), 소비는 `AgentGraphDriver.__call__`이 `self.graph.invoke(...)`를 끝내고 돌아온 뒤 `run_tick`의 `consume_stop_request`에서 일어납니다(`src/infrastructure/agents/tick_driver.py:151`, `src/infrastructure/runtime/tick.py:270-280`). 그 사이 모델 호출은 최대 400회(`src/infrastructure/agents/apps.py:39`), 그래프 단계는 최대 60(`tick_driver.py:51-54,107`)까지 계속됩니다. 중지와 run 버전은 driver 시작에서 1회만 확인합니다(`runtime.py:1709`, `src/application/run_context.py:77-102`). 근거 2 참조.
- 수정 위치: 시험 파일만 만듭니다. 운영 코드는 4.9가 바꿉니다.
- 다른 항목과 겹치는 파일: `test/unit/agents/test_tick_driver_composition.py`를 RED-B에서 고치면, 같은 파일의 `_build`, `_Resolver`, `_Gateway` 도우미를 쓰는 4.1, 4.3, 4.6 시험과 충돌할 수 있습니다. 병렬 작업 시 새 파일에 두는 것을 권합니다(권고: `test/unit/agents/test_tick_driver_run_authority.py`).
- RED 시험 안:

  기존에 비슷한 시험은 있으나 모두 다른 것을 잽니다. 중지를 큐에서 소비하는 시험(`test/integration/test_manager_case_approval_outbox_pg.py:305-362`, `test/unit/runtime/test_tick_outer_lease.py:161-181`), 중지가 driver 실패보다 우선하는 시험(`test/unit/runtime/test_tick_failure_isolation.py:96-102`), `resolve`가 중지를 거부하는 시험(`test/unit/application/test_run_context.py:155-166`), 모델 호출 전 훅 선례(`test/unit/agents/test_dossier_worker.py:309-317`, `test/integration/agents/test_guardrails.py:75-97`)가 있습니다. 그래프가 도는 동안 중지가 다음 호출을 막는지를 재는 시험은 없습니다(`RunStopRequested`를 쓰는 시험은 `test_run_context.py`와 `test_node_safety.py` 둘뿐임을 검색으로 확인).

  RED-A. PG 없음. 새 파일 `test/integration/agents/test_run_authority_middleware.py`(이 디렉터리의 `test_guardrails.py`, `test_apps.py`가 PG 없이 `create_deep_agent`와 `ScriptedChatModel`을 씁니다). 고정 응답 모델은 `test/support/models.py`의 `ScriptedChatModel`, `tool_call_message`, `final_message`입니다.
  1. `test_a_stop_requested_during_a_tool_call_blocks_the_next_model_call`: 모델 응답은 `[tool_call_message("echo"), final_message("끝")]`. `echo` 도구 본문이 공유 상태 `stop["on"] = True`를 켭니다(첫 단계 중에 중지 요청이 들어온 상황). 확인 함수는 `stop["on"]`이면 `RunStopRequested`를 던집니다. 단언: `pytest.raises(RunStopRequested)`, `len(model.calls) == 1`.
  2. `test_without_a_stop_request_the_same_script_completes`: 같은 대본에서 `stop`을 켜지 않으면 `len(model.calls) == 2`이고 마지막 AI 문장이 '끝'입니다. 대조군입니다. 이것이 없으면 무조건 던지는 구현도 1번을 통과합니다.
  3. `test_a_stop_requested_before_a_tool_call_blocks_the_tool`: `ScriptedChatModel`을 상속해 `_generate`가 첫 응답을 낸 직후 `stop["on"] = True`로 바꿉니다. 도구 본문은 호출 기록 목록에 추가합니다. 단언: 예외가 `RunStopRequested`이고 도구 호출 기록이 비어 있습니다(도구 호출 전 확인).
  4. `test_a_changed_run_version_surfaces_as_version_unavailable_not_as_a_tool_error`: 확인 함수가 `VersionUnavailable`을 던지면 `ToolNode`가 이를 `ToolMessage` 오류로 바꾸지 않고 그대로 올려야 합니다. 근거: `ToolNode`의 기본 `handle_tool_errors`는 `ToolInvocationError`만 처리하고 나머지는 다시 던집니다(`langgraph/prebuilt/tool_node.py:383-391`). 단언: `pytest.raises(VersionUnavailable)`.
  5. 순서: `online_middleware(container, max_model_calls=10)`의 이름 목록이 `["TenantScopeMiddleware", "RunAuthorityMiddleware", "ReviewGate", "ModelCallBudget", "IdentityOutputGuard"]`입니다(`kernel_middleware`가 있으면 `ReviewGate` 뒤에 `KernelToolMiddleware`). 기존 `test/integration/agents/test_apps.py:34-44`는 가드가 없는 컨테이너 기준이므로, 필드를 선택 인자로 두면 그대로 통과하고 새 시험을 별도로 추가합니다.

  이 파일은 HEAD에서 `ImportError`(새 클래스가 없음)로 빨개집니다. 행동으로 빨개지는 시험은 RED-B와 RED-C입니다.

  RED-B. PG 없음. 운영 조립(`build_agent_tick_driver`)이 가드를 실제로 그래프에 싣는지 재는 시험입니다. 새 파일 `test/unit/agents/test_tick_driver_run_authority.py`가 `test/unit/agents/test_tick_driver_composition.py`의 `_build`, `_Gateway`, `_Resolver` 모양을 따릅니다. `_Resolver`는 호출을 세고, 모델 대역(`_Gateway`)이 한 번 이상 불린 뒤의 호출에서 `RunStopRequested`를 던집니다. 호출 순서는 1번이 driver 시작의 `resolve_context`, 2번이 첫 모델 호출 전 확인(아직 통과), 3번이 첫 응답의 도구 호출 전 확인(여기서 던짐)입니다. 몇 번째 호출인지는 단언하지 않아 순서 변경에 깨지지 않습니다. `_Gateway.complete`는 첫 응답에 `retrieve_criteria` 도구 호출을, 두 번째부터 최종 문장을 냅니다. 단언: `driver(_claimed(), _Scope())`가 `RunStopRequested`를 던지고(`_sanitized`가 `DomainError`를 그대로 통과시킴, `tick_driver.py:367-379`), `len(gateway.calls) == 1`, `resolver.calls >= 2`. HEAD에서는 `resolver`가 1번만 불리고 `gateway`가 2번 불려 정상 종료하므로 행동으로 빨개집니다. 대조군: 던지지 않는 `_Resolver`에서는 정상 종료하고 `gateway.calls == 2`입니다.

  RED-C. PG 필요. 새 파일 `test/integration/test_agent_stop_mid_graph_pg.py`(`pytestmark = pytest.mark.integration`). 틀은 `test/integration/test_runtime_settlement_recovery_pg.py`의 `_create`, `PostgresRunQueue`, `run_tick`, `AgentGraphDriver`와 그 파일 173-179행의 SQL로 만든 중지 요청 방식입니다. 그래프는 `create_deep_agent`에 `ScriptedChatModel`, 중지 요청을 쓰는 도구 `request_stop`, `RunAuthorityMiddleware(assert_runnable=RunContextResolver(PostgresRunStateStore(app_conn_factory)).resolve 호출)`을 넣어 만듭니다. `request_stop`은 `manager_case_control.py:269-288`과 같은 문장을 실행합니다: `UPDATE graph_runs SET stop_requested_at=now(), stop_reason=..., stop_requested_by=..., stop_requested_run_version=run_version, run_version=run_version+1 WHERE run_id=...`. 단언: (1) `len(model.calls) == 1`, (2) `TickReport.completed == (run_id,)`, (3) 행이 `status='cancelled'`, `termination_reason='cancelled'`, `stop_consumed_at IS NOT NULL`, (4) 중지를 막은 가드가 `RunStopRequested`를 냈고 `VersionUnavailable`이 아님(중지 요청이 `run_version`도 올리므로 가드가 중지를 버전보다 먼저 봐야 함, `run_context.py:88-96`의 순서). 선택 시험: 같은 구성에서 도구가 `run_version`만 올리면(재claim 흉내) `VersionUnavailable`로 끝나고 `settle`이 거부되어 행이 바뀌지 않음.
  - 알려진 위험(추정): `StaticPolicyProvider` 정책 스냅샷이 `RunContextResolver.resolve`의 `_control_from_policy`(필수 예산 항목, `hitl_approval_timeout_ms`)를 통과하는지는 시험으로 확인하지 못했습니다. 다른 PG 시험(`test/integration/test_mon03_agent_lifecycle_pg.py` 등)이 운영 조립으로 같은 `resolve`를 쓰는지 착수 때 먼저 확인합니다.
- 결정이 필요한 것: 없습니다. 위 시험 형태는 권고안(4.9 절 결정 1, 2)을 전제로 합니다. 결정 1, 2가 바뀌면 RED-A의 단언(예외 종류)과 RED-B의 `_Resolver` 위치가 바뀝니다.
- 확인과 추정:
  - 확인: 위 현재 상태 전부(코드 직접 읽음). `ScriptedChatModel`과 `create_deep_agent`, `build_patrol_agent`를 PG 없이 쓰는 선례(`test_guardrails.py`, `test_apps.py`, `test_agent_tool_roundtrip.py`). 던진 `RunStopRequested`가 체크포인트 직렬화를 통과함(`JsonPlusSerializer.dumps_typed`가 msgpack으로 쓰고 `loads_typed`가 repr 문자열로 되돌림, 설치본에서 실행해 확인. `GuardrailError`도 같은 결과).
  - 추정: RED-B가 HEAD에서 정확히 위 모양으로 실패하는지는 시험을 실행하지 않아 확인하지 못했습니다. RED-C의 정책 스냅샷 문제(위).

## 4.9 실행 확인 middleware(중지 요청, run 버전)

- 현재 상태: 모델·도구 호출 경계에서 중지와 run 버전을 보는 middleware가 Deep Agents 경로(patrol, concierge)에 없습니다(근거 7의 표). 비슷한 확인이 다른 세 곳에 있습니다: (a) MON-03 dossier 그래프의 `LeaseHeartbeat.before_model`이 job lease 소유를 확인(`src/infrastructure/agents/dossier_graph_seam.py:94-113`), (b) mgr01 `create_agent` 경로는 `_InputGuard.before_model`이 외부 `source_validator`를 불러, 그 안의 SQL이 `stop_requested_at IS NULL`과 `run_version`, `lease_owner`, `lease_expires_at`을 매 모델 호출마다 읽음(`manager_interpretation_repository.py:122-135`, `manager_plan_source.py:68-76`, `manager_reassessment_store.py:585-598`), (c) 옛 outer 그래프의 `safe_graph_node`가 `RunStopRequested`를 '다음 노드 시작 전 중지'로 바꿈(`src/infrastructure/runtime/node_safety.py:43-44`, 지금은 `shadow_runtime.py:235`만 사용).
- 수정 위치(권고안 기준):

  | 파일 | 변경 | 호출처와 영향 |
  |---|---|---|
  | `src/infrastructure/agents/middleware/run_authority.py`(새 파일) | `RunAuthorityMiddleware(AgentMiddleware)`: 생성자 인자 `assert_runnable: Callable[[], None]` 하나. `before_model`/`abefore_model`과 `wrap_tool_call`/`awrap_tool_call`이 먼저 `assert_runnable()`을 부른 뒤 통과시킴. 예외는 가공하지 않고 올림 | 기존 `TenantScopeMiddleware`(`tenant_scope.py:26-63`)가 sync와 async를 모두 구현하는 모양을 따름 |
  | `src/infrastructure/agents/config/container.py` | `Container`에 선택 필드 `run_guard: AgentMiddleware \| None = None`, `build_container(..., run_guard=None)` 인자 추가. `online_middleware`가 `(tenant_scope, run_guard, review_gate, kernel_middleware)` 순으로 돌려줌(없는 것은 건너뜀) | `build_container` 호출은 `parts._default_agent_container` 한 곳(`parts.py:2996`)과 시험. `test/harness/test_agent_container_wiring.py`가 운영 조립에 `run_guard=` 키워드를 요구함 |
  | `src/infrastructure/composition/parts.py:2954-3012` | `_default_agent_container(..., run_guard=None)`에 인자를 받아 `build_container`에 넘김 | `build_deps(...)` 호출 한 곳(`runtime.py:1892`) |
  | `src/infrastructure/composition/runtime.py:1892-1899` | driver 안에서 run마다 `RunAuthorityMiddleware(assert_runnable=lambda: resolve_context(claimed.run_id, scope, lease_owner=claimed.lease_owner or None, run_version=claimed.run_version))`를 만들어 `build_deps(..., run_guard=...)`에 넘김 | `build_agent_tick_driver`의 시그니처는 그대로(새 인자 없음) |
  | `src/infrastructure/agents/apps.py:48-59` | 코드 변경 없음(컨테이너가 순서를 정함). 머리말의 순서 설명(`TenantScope → ReviewGate → ...`)에 실행 확인을 추가 | 4.7, 4.10이 같은 파일을 바꿈 |
  | `test/integration/agents/test_apps.py:34-44` | 가드가 선택 필드이면 변경 없음. 가드가 있는 순서 시험을 새로 추가 | |

  `resolve_context`는 `RunContextResolver.resolve`입니다. 호출마다 `PostgresRunStateStore.load`(`SELECT * FROM graph_runs`, 연결 1개)와 정책 복원이 일어납니다. 모델 호출은 수 초 단위이므로 비용은 작다고 봅니다(추정, 측정하지 않음).
- 다른 항목과 겹치는 파일:

  | 파일 | 겹치는 항목 | 비고 |
  |---|---|---|
  | `src/infrastructure/composition/runtime.py`의 `driver` 클로저(1700-1970행) | 4.1, 4.6(게이트웨이를 `build_runtime_model_gateway`로 바꿈, 1833-1840행), 4.3, 4.8(`parts._agent_context(ctx)`와 매장 ID 검사, 1931행), 4.7(`build_graph` 호출, 1910행), 4.12(`subagents_for` 호출, 1913-1924행) | 가장 겹침이 큽니다. 한 사람이 순서대로 고쳐야 합니다 |
  | `src/infrastructure/agents/apps.py` | 4.2, 4.7(`create_deep_agent` 인자에 `HarnessProfile`), 4.10(`DEFAULT_MAX_MODEL_CALLS`, `ModelCallLimitMiddleware`), 4.12 | 4.9는 이 파일을 거의 안 바꿈 |
  | `src/infrastructure/agents/config/container.py` | 4.8(`TenantScopeMiddleware` 구성), 4.14(도구 정책 middleware 자리, 설계 §4.5의 3번) | 필드 추가 위치가 겹침 |
  | `src/infrastructure/agents/tick_driver.py`와 `apps.py` | 4.5, 4.10(`recursion_limit`과 모델 호출 상한) | 4.9가 모델 호출당 단계를 1개 늘리므로 값 계산이 4.9에 의존함(결정 5) |
  | `test/integration/agents/test_apps.py` | 4.7, 4.8, 4.10, 4.14 | 이름 목록을 정확히 단언하므로 middleware를 바꾸는 항목마다 고쳐야 함 |
  | `test/unit/agents/test_tick_driver_composition.py` | 4.1, 4.3, 4.6 | `_build` 도우미 공유. RED-B는 새 파일로 분리 권고 |
  | `src/infrastructure/agents/subagents/*.py`, `composition/runtime.py:2693-2725` | 4.12 | 4.9가 만든 클래스를 하위 에이전트 spec의 `middleware`에 넣음 |

- 결정이 필요한 것:

  결정 1. 중지를 어떻게 표현할지. 선택지: (a) 예외 `RunStopRequested`, (b) `{"jump_to": "end", "messages": [...]}`로 정상 종료. 권고 (a). 근거: 첫째, `wrap_tool_call`에는 종료 수단이 없어 도구 쪽은 어차피 예외나 오류 `ToolMessage`뿐입니다(근거 5). 둘째, 같은 방식의 선례가 이미 있습니다(`GuardrailError`, `LeaseHeartbeat`). 셋째, (b)는 그래프가 정상 종료로 보이므로 `AgentGraphDriver._finish`를 지나 `agent.completed`로 기록되고, 승인 재개 중이었다면 `approval_resume.acknowledge`까지 갈 수 있습니다(`tick_driver.py:201-229`, 코드 읽기로 본 추정). 예외는 `_finish`를 건너뜁니다. 넷째, 예외는 `run_tick`의 '중지 우선' 규칙에 들어가 run이 `cancelled`로 닫힙니다.

  결정 2. 확인 질의를 어떻게 구현할지. 선택지: (a) 주입된 `resolve_context`를 호출마다 재사용, (b) `PostgresRunQueue`에 가벼운 읽기 메서드(예: `assert_live`)와 도메인 포트를 새로 만듦, (c) `_LeaseHeartbeat`(`tick.py:93-149`)의 `lost` 신호를 가드와 공유. 권고 (a). 근거: 시작 시점 확인과 같은 함수를 부르므로 두 확인이 갈라지지 않고(중지 먼저, 버전 다음, `run_context.py:88-96`), `build_agent_tick_driver`에 새 필수 인자가 생기지 않으므로 그 호출 시험 18곳(10개 파일, `test_tick_driver_composition.py`, `test_manager_*_tick_e2e_pg.py` 등)과 이 함수를 AST로 읽는 센서 두 개(`test_kernel_tools_are_bound.py:300`, `test_approval_queue_producer.py:151`)를 고치지 않아도 됩니다. (b)는 비용이 줄지만 포트와 구현과 시험이 늘어나므로 (a)를 측정해 문제가 보일 때 바꿉니다. (c)는 반영이 하트비트 주기(기본 60초, `tick.py:184`)만큼 늦어 '다음 모델 호출 전' 요구를 못 채우고, 일시적인 갱신 실패도 중지로 오인합니다.

  결정 3. 회사 전체 정지(D-44 epoch, `effect_kill_switch`)를 그래프 안에서도 읽을지. 권고 '아니오'. 근거: 두 장치는 승인된 발송 직전에만 읽도록 설계되었고 Runbook도 모델 호출을 막지 않는다고 적었습니다(`EMERGENCY_STOP_RUNBOOK.md:19`). 그래프 안에서 읽으려면 금지 목록(도구 이름, capability, `*`)을 해석하는 새 질의가 필요한데, 어떤 도구가 외부 효과인지는 4.11, 4.14 등록부가 정한 뒤에 그 등록부로 판단하는 편이 한 곳에서 맞습니다. 가드의 `assert_runnable`이 함수 하나이므로 나중에 검사를 합칠 자리는 남습니다.

  결정 4. 적용 대상 그래프. 권고: (필수) patrol, concierge 주 그래프. (4.12가 처리) 이름 있는 하위 에이전트 `analyst`, `searcher`: 같은 클래스를 spec의 `middleware`에 넣습니다. 상속이 없으므로 필수입니다(근거 6). (제외) MON-03 dossier 그래프: tick 밖에서 부모 run이 이미 끝난 뒤 도는 job이고 lease 확인과 `PostgresDeepAgentJobStore.cancel`이 따로 있습니다. 중지 의미가 달라 별도 결정이 필요합니다. (제외) mgr01 `create_agent` 경로: SQL로 이미 확인합니다(근거 7). Phase 5에서 매니저를 Deep Agents로 올릴 때 이 가드로 통일하는 것을 권합니다. (범위 밖, 기록) 업무 엔진 갈래(`parts._drive_bound_run`, `work_engine_cutover.py:135`)도 `AgentGraphDriver`를 쓰지만 LLM middleware 경로가 아니라서 이 항목으로 막히지 않습니다(그래프 안 노드 단위 중지 확인이 있는지는 검색으로 `RunStopRequested` 사용처가 없음만 확인, 노드 동작은 읽지 않음).

  결정 5. 모델 쪽 훅. 선택지: (a) `before_model`, (b) `wrap_model_call`. 권고 (a). 근거: 모델 호출 전이라는 설계 문구와 `ModelCallBudget`, `LeaseHeartbeat`, `ModelCallLimitMiddleware`의 선례가 같고, deepagents 요약 middleware가 `wrap_model_call` 안에서 모델을 부르므로(`deepagents/middleware/summarization.py:1324`) (b)는 요약 호출 뒤에야 확인합니다. 대가: `before_model`은 그래프 노드를 하나 더하므로 모델 호출마다 단계가 1개 늘어납니다. 설치본 `create_agent`로 측정했습니다. 도구 호출 5번 뒤 종료하는 대본에서 `recursion_limit` 최소값이 `before_model` middleware 0개일 때 12, 1개일 때 18이었습니다(+6 = 모델 호출 횟수 6회와 같음). 따라서 patrol의 단계 수는 모델 호출당 대략 4(ModelCallBudget, model, IdentityOutputGuard, tools)에서 5로 늘고 concierge는 5(HITL 포함)에서 6으로 늘어, 기본 `recursion_limit` 60에서 처리 가능한 모델 호출이 약 15에서 12, 약 12에서 10으로 줄어듭니다(운영 그래프 전체 노드 수는 측정하지 않은 추정). 4.5, 4.10이 `recursion_limit`을 정할 때 이 항목을 포함해야 합니다.

  결정 6. 도구 호출 확인 범위. 선택지: (a) 모든 도구 호출 전, (b) 쓰기 또는 외부 효과 도구 전에만. 권고 (a). 근거: 설계 §4.5의 문구가 '도구 호출 전'이고 §4.4가 모든 쓰기 도구의 첫째 공통 규칙으로 중지 확인을 적었으며, 읽기 도구라도 중지 뒤 계속 호출하면 비용과 데이터 노출이 생깁니다. 비용은 도구 호출마다 읽기 1회입니다. 등록부(4.11)가 생긴 뒤 (b)로 좁힐 수 있습니다.

  참고: 이 항목은 접수자 권한 확인과 입력 보존 기한(Phase 5.4)을 넣지 않습니다. 다만 `assert_runnable`이 함수 하나이므로 Phase 5가 같은 자리에 검사를 합친 함수를 주입하면 훅이 그대로 쓰입니다. 모델 호출 사이에 권한이 철회되는 경우(5.4)도 `before_model`이 같은 자리입니다.
- 확인과 추정:
  - 확인(코드를 직접 읽음): 근거 1~7 전부. 설치본의 훅 목록과 `jump_to` 규칙, `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware`의 종료 방식, `create_deep_agent`의 middleware 병합(`graph.py:201-235,666-703,775-795,883`), `ToolNode`가 `wrap_tool_call`에서 던진 예외를 기본 설정에서 다시 던진다는 것(`tool_node.py:383-391,1054-1066`, 팩토리가 `handle_tool_errors`를 넘기지 않음 `factory.py:1085-1089`), 모델 호출당 `before_model` 단계 1개 증가(실행해 측정), 던진 도메인 예외의 체크포인트 직렬화(실행해 확인).
  - 추정(확인하지 못함): `before_agent`는 재개 때 다시 실행되지 않는다는 것. 병렬 도구 호출마다 가드가 각각 실행된다는 것(`ToolNode`의 병렬 실행 코드를 읽지 않음). 호출마다 `resolve_context`를 부르는 비용이 무시할 만하다는 것. `jump_to` 종료가 `_finish`의 승인 확인 응답 경로에 영향을 준다는 것(코드 읽기만). 운영 그래프의 모델 호출당 단계 수(4 또는 5, 6 등)는 `create_agent` 최소 그래프로 잰 값에서 추론한 값입니다. 이미 시작된 모델 호출이나 도구 호출은 중단되지 않으므로 반영 시점은 '다음 호출 전'입니다. 이는 제품 계약 `manager.stop_after_step`과 `0067_run_stop_requests.sql:117-118`('현재 pure step을 끝낼 수 있음')과 일치합니다.
  - 남는 틈(이 항목이 막지 못함): 도구 안에서 오래 걸리는 외부 호출 도중의 중지, lease 만료만 일어나고 재claim이 없는 경우(가드는 `lease_expires_at`을 보지 않음, `settle`과 outbox 쪽이 따로 막음), general-purpose 하위 에이전트가 켜진 경우(4.7 전).

## 근거 1. 중지 요청이 기록되는 곳 (확인)

- 표와 열: `graph_runs.stop_requested_at`, `stop_reason`, `stop_requested_by`, `stop_requested_run_version`, `stop_consumed_at`. 정의는 `src/infrastructure/persistence/migrations/0067_run_stop_requests.sql:3-30`. 모양 검사는 `0067:9-26`(요청 열 4개는 함께 채워지거나 함께 비고, 소비 시각은 `status='cancelled'`일 때만 채워집니다). 감사 열은 한번 쓰면 바꿀 수 없습니다(트리거 `app.guard_graph_run_stop_audit`, `0067:64-107`).
- 쓰는 곳은 운영 코드에서 1곳입니다. `src/infrastructure/runtime/manager_case_control.py:208-328`의 `PostgresManagerCaseControlCoordinator._stop_runs`(점주 업무의 '중지', '직접 처리' 명령). 진입 API는 `src/infrastructure/api/manager.py:2324`(`POST /v1/manager/cases/{id}/stop`), `:2332`(takeover)이고, 내부는 `src/infrastructure/api/manager.py:1608`의 `control_case`가 `_case_controls.control(...)`을 부릅니다(`:1643`). 호출처는 `git grep`으로 이 1곳뿐임을 확인했습니다. 시험은 SQL로 직접 `UPDATE graph_runs SET stop_requested_at=...`을 씁니다(예: `test/integration/test_outer_run_retry_pg.py:122`).
- 중지 요청의 두 갈래(`manager_case_control.py:236-317`):
  - 접수 전·대기 상태(`plan_run_cancellation`이 `CANCELLED`를 돌려주는 경우)는 곧바로 `status='cancelled'`로 바꿉니다(`:242-267`).
  - 그 밖에는 `stop_requested_at`을 쓰고 `stop_requested_run_version=run_version`(요청 직전 값)으로 기록한 뒤 `run_version`을 1 올립니다(`:269-288`). lease가 살아 있으면 `confirmed=False`로 두고 'stop_requested' 사건만 남깁니다(`:289-296`). lease가 없거나 만료면 그 자리에서 `cancelling`을 거쳐 `cancelled`로 소비합니다(`:297-317`).
- 설계 §4.7이 말하는 '반복 책임 중지가 진행 중인 회차 run에 중지를 요청'하는 경로는 HEAD에 없습니다(`graph_runs`를 쓰는 책임 중지 코드를 찾지 못했습니다). Phase 5 이후 항목입니다. `stop_requested_at *=` 쓰기 지점을 `src` 전체에서 검색해 확인했습니다.

## 근거 2. 지금 중지가 반영되는 시점 (확인)

흐름은 `/tick` 한 번당 `claim → driver(한 번) → consume_stop_request → settle`입니다.

1. claim: `PostgresRunQueue.claim_due`(`src/infrastructure/kernel/run_queue.py:132-229`)는 `stop_requested_at IS NULL`인 행만 고릅니다(`:156`). 그 전에 `_consume_abandoned_stop_requests`(`:200`, `:394-404`)가 lease가 없거나 만료된 중지 요청 행을 취소로 확정합니다.
2. driver 시작: `src/infrastructure/composition/runtime.py:1700-1714`의 `driver`가 `resolve_context(run_id, scope, lease_owner, run_version=claimed.run_version)`를 **한 번** 부릅니다. 이 함수는 `RunContextResolver.resolve`(`src/application/run_context.py:77-122`)이고, 여기서 (a) 소비되지 않은 중지 요청이면 `RunStopRequested`(`:88-89`), (b) `run_version` 불일치면 `VersionUnavailable`(`:90-96`), (c) 산출물 부재면 `VersionUnavailable`(`:97-102`)을 냅니다. 즉 중지와 버전 확인은 **그래프 시작 전 1회**뿐입니다.
3. 그래프 실행: `AgentGraphDriver.__call__`(`src/infrastructure/agents/tick_driver.py:100-170`)이 `self.graph.invoke(payload, config, context=context, durability="sync")`(`:151`)를 부릅니다. 이 호출은 interrupt나 END까지 달립니다. 한도는 `recursion_limit`(`:107`, 기본 60)과 `ModelCallBudget`(기본 400)뿐이고, 둘 다 durable 중지 요청을 읽지 않습니다. `context`(`parts._agent_context(ctx)`, `runtime.py:1931`)는 `StoreOsContext(store_id)` 하나이며 중지 확인 수단이 없습니다(`src/infrastructure/agents/context.py:18-22`).
4. 반영: `run_tick`(`src/infrastructure/runtime/tick.py:270-280`)이 driver가 돌아온 뒤에야 `queue.consume_stop_request(run_id, scope, worker_id, run_version=run.run_version)`를 부릅니다. 이 함수(`run_queue.py:406-433`)는 `stop_requested_run_version == 그 worker가 claim한 run_version`이고 `lease_owner == worker`일 때만 `cancelling → cancelled`로 확정합니다. 맞으면 `advanced`와 `completed`에 넣고 끝납니다(`tick.py:278-280`).
5. 그동안 lease 갱신은 `_LeaseHeartbeat`(`tick.py:93-149`)가 60초 주기로 `queue.renew`를 부릅니다. `renew`는 `stop_requested_at IS NULL`과 `run_version` 일치를 요구하므로(`run_queue.py:454-459`), 중지가 들어오면 다음 갱신에서 실패해 `heartbeat.lost`가 켜질 뿐입니다. 이 신호는 그래프를 멈추지 못하고 그래프 종료 뒤 settle 분기에서 쓰입니다(`tick.py:281`, `:306`).

결론: 계획서와 설계 §4.11 5번 주장은 HEAD에서 그대로 사실입니다. 중지는 '현재 그래프 1회 invoke가 interrupt나 END까지 끝난 뒤'에 반영됩니다. 모델 호출이 400회까지 이어지면 그동안 중지가 무시됩니다. 도구 호출도 마찬가지로 중지 뒤에 실행될 수 있습니다(예: 외부 효과 도구). 다만 외부 효과가 있는 쓰기(발송 등)는 outbox 쪽에서 `run.stop_requested_at IS NULL`을 따로 확인합니다(`src/infrastructure/outbox/aggregate_dispatch.py:254`, `aggregate_saga.py:126`, `kernel/approval_resume.py:98`, `kernel/approval_expiry.py:187,210`). 이것은 승인 뒤 실행 경로를 지킬 뿐이고 그래프 안 모델·도구 호출은 지키지 않습니다.

## 근거 3. run 버전·lease 소유 확인 위치 (확인)

| 위치 | 무엇을 확인하나 | 근거 |
|---|---|---|
| `RunContextResolver.resolve` | 중지 요청, `run_version` 일치(claim 시점 값), 산출물 가용성 | `src/application/run_context.py:77-122` |
| `PostgresRunQueue.renew` | `lease_owner`, `run_version`, `lease_expires_at>now()`, `stop_requested_at IS NULL` | `run_queue.py:435-470` |
| `PostgresRunQueue.settle/complete/release/park_waiting` | 같은 조건으로 CAS(`lease_owner`, `run_version`, lease 유효, `stop_requested_at IS NULL`) | `run_queue.py:501-503`(settle), `:532-533`(release), `:549-552`(park_waiting), `:600-603`(complete). `mark_resuming`(`:574`)은 중지 여부만 확인 |
| `PostgresRunQueue.record_failure` | 같은 조건 | `run_queue.py:266-279` |
| `PostgresRunQueue.consume_stop_request` | `lease_owner == worker`, `stop_requested_run_version == run_version` | `run_queue.py:406-433` |
| `LeaseHeartbeat`(MON-03, tick 밖) | 모델 호출 전(`before_model`)마다 job lease 소유 확인 | `src/infrastructure/agents/dossier_graph_seam.py:94-113` |

주의: run 버전 확인은 그래프 안에는 없습니다. 같은 `run_version`이 중지 요청으로도 올라갑니다(`manager_case_control.py:272-273`). 따라서 그래프 안에서 'claim 때 받은 `run_version`이 지금도 같은가'를 보면 중지, 승인 만료, 재claim 같은 상태 변화를 한꺼번에 잡습니다(승인 만료 등이 `run_version`을 올리는 곳: `approval_expiry.py:130,207`, `approval_reader.py:829,929`, `run_queue.py:186,206,324,364,373,548,573,599`, `run_factory.py:783`, `run_state_store.py:390`). 다만 이 값은 '상태 변화 계수기'이고 권위가 아니라는 설명이 `dossier_graph_seam.py:12-17`에 있습니다.

## 근거 4. D-44 긴급 정지와의 차이 (확인)

| 구분 | run 중지 요청(이 조사의 대상) | D-44 `delegation_policy_revocations` | `tenant_policies.effect_kill_switch` |
|---|---|---|---|
| 범위 | run 1개 | 회사 1곳 전체(epoch 증가) | 회사 1곳 전체(불리언) |
| 쓰는 곳 | `manager_case_control._stop_runs`(점주 업무 중지, 직접 처리) | 운영자 도구 `scripts/ops/emergency_stop.py`만(`docs/operations/EMERGENCY_STOP_RUNBOOK.md:7`, `test/harness/test_revocation_table_has_a_single_writer.py`) | 쓰는 도구 없음. 시험만 관리자 연결로 UPDATE(`EMERGENCY_STOP_RUNBOOK.md:110-115`) |
| 읽는 곳 | `claim_due`, `resolve`, `renew`, `settle` 등 큐 전이, outbox 발송 시작(`aggregate_dispatch.py:254` `run.stop_requested_at IS NULL`) | (a) 새 run의 정책 컴파일 때 얼림: `delegation_policy_repository.py:255-262`가 읽어 `policy_snapshot.revocation_epoch`에 들어감. (b) 승인된 발송 시작 직전: `aggregate_dispatch.py:336-372`(`aggregate_safety_revocation_drift`, `aggregate_action_revoked`) | 발송 시작 직전만: `aggregate_dispatch.py:307-308`(`aggregate_effect_kill_switch`) |
| 그래프 안 모델·도구 호출을 막나 | 아니오(현재). 이 항목이 막을 대상입니다 | 아니오. Runbook도 '모델 호출을 막지 않는다'고 적었습니다(`EMERGENCY_STOP_RUNBOOK.md:19`) | 아니오 |
| 이미 도는 run에 영향 | `stop_requested_run_version` 일치 시 tick 끝에서 `cancelled` | 이미 얼린 `revocation_epoch`와 달라지므로 승인된 발송만 막힘. run은 계속 돕니다 | 발송만 막힘 |

결론: D-44 두 장치는 모두 '승인된 발송 실행'을 마지막 문에서 막는 장치이고, 그래프 안 호출 경로를 읽지 않습니다. 4.9 middleware가 읽을 값은 per-run `graph_runs.stop_requested_*`와 `run_version`입니다. 회사 전체 정지(epoch, kill switch)를 그래프 안에서도 읽을지는 결정 항목으로 올립니다(4.9 절의 결정 3). `src`에서 `revocation_epoch`를 읽는 곳은 정책 컴파일과 발송 두 곳뿐입니다(전체 검색으로 확인).

## 근거 5. 설치본 LangChain 1.3.15로 '중지'를 표현하는 공식 방법 (확인: 설치본 소스를 직접 읽음. 버전은 `uv run` 출력 langchain 1.3.15, langgraph 1.2.11, deepagents 0.7.5)

- 훅 목록(`.venv/Lib/site-packages/langchain/agents/middleware/types.py:385-760`): `before_agent`, `before_model`, `after_model`, `wrap_model_call`, `after_agent`, `wrap_tool_call`와 각 `a*` 비동기 짝입니다.
- 종료 방법은 두 가지입니다.
  1. 노드 훅이 상태 갱신 `{"jump_to": "end", "messages": [...]}`를 돌려주고 `@hook_config(can_jump_to=["end"])`로 선언합니다(`types.py:68` `JumpTo = Literal["tools","model","end"]`, `:353` `jump_to` 상태 필드, `:879-930` `hook_config`). 예로 `ModelCallLimitMiddleware.before_model`(`model_call_limit.py:166-210`)은 한도에 닿으면 `exit_behavior="end"`일 때 한도 초과 AIMessage와 함께 `jump_to: "end"`를 돌려주고, `"error"`일 때 `ModelCallLimitExceededError`를 냅니다. 카운터는 `run_model_call_count`(UntrackedValue, 실행마다 초기화)와 `thread_model_call_count`입니다.
  2. 예외를 던집니다. 훅이나 wrap에서 던진 예외는 `graph.invoke` 밖으로 그대로 나갑니다.
- `jump_to`는 `before_model`, `after_model`, `before_agent`, `after_agent` 같은 노드 훅에서만 씁니다. `wrap_model_call`은 `Command goto`를 지원하지 않고 코드 안내문이 `jump_to` 상태 필드를 쓰라고 합니다(`factory.py:247-248`). `wrap_tool_call`에는 종료 수단이 없고 `ToolMessage`를 돌려 도구 실행만 건너뛰거나 예외를 던질 수 있습니다. `ToolCallLimitMiddleware`는 `after_model`에서 `jump_to: "end"`를 쓰며, 그때 대기 중인 도구 호출마다 `ToolMessage`를 채워 메시지 이력이 유효하게 남게 합니다(`tool_call_limit.py:422-466`).
- 노드 배치(`factory.py:1643-1700`): 진입 노드는 `before_agent`(있으면), 없으면 첫 `before_model`, 없으면 `model`입니다. 도구 실행 뒤에는 루프 진입 노드(첫 `before_model`)로 돌아가므로 `before_model`은 모델 호출마다 실행됩니다. `before_agent`는 새 invoke 때만 실행되고 `Command(resume)`이나 `None` 재개 때는 다시 실행되지 않는다고 봅니다(추정, 시험으로 확인하지 않음). 그러므로 재개된 run에도 확인을 걸려면 `before_agent`가 아니라 `before_model`을 써야 합니다.
- 결론: Store OS는 '모델 호출 전'에 `before_model`, '도구 호출 전'에 `wrap_tool_call`을 씁니다. 종료 표현은 두 안이 있고(4.9 절의 결정 1), 권고는 예외(`RunStopRequested`)입니다. 이유는 세 가지입니다. 첫째, 두 훅에서 같은 방식으로 쓸 수 있습니다. 둘째, `GuardrailError`(`guardrails.py:62`)와 `LeaseHeartbeat.before_model`(`dossier_graph_seam.py:108-113`)이 이미 같은 방식입니다. 셋째, 던진 예외는 `run_tick`에서 `consume_stop_request`가 먼저 처리하므로 run이 `cancelled`로 닫힙니다(`tick.py:270-280`).

## 근거 6. deepagents 0.7.5가 하위 에이전트에 middleware를 적용하는지 (확인: `deepagents/graph.py`를 직접 읽음)

- 주 에이전트: 사용자 `middleware`는 `_apply_custom_middleware(deepagent_middleware, middleware or [], core_names=_main_core_names)`(`graph.py:883`)로 들어갑니다. 이름이 기본 스택과 겹치면 그 자리를 대체하고, 새 이름이면 '핵심 항목(Skills, Filesystem, SubAgent, Summarization, PatchToolCalls, AsyncSubAgent) 마지막 뒤, 프로필·캐시·메모리·HITL 꼬리 앞'에 들어갑니다(`graph.py:201-235`, 문서 `:361-381`). 따라서 사용자 middleware는 deepagents 핵심 middleware보다 안쪽입니다. 핵심 중 `FilesystemMiddleware`는 `wrap_tool_call`(`filesystem.py:3445`)과 `wrap_model_call`을, `SubAgentMiddleware`와 요약 middleware는 `wrap_model_call`을 씁니다(`subagents.py:722`, `summarization.py:1324`). 요약이 모델을 부르는 자리는 `wrap_model_call` 안이라서, `before_model` 확인은 요약의 모델 호출보다 먼저 실행됩니다.
- 이름 있는 `SubAgent`: 기본 스택(Filesystem, Summarization, PatchToolCalls, 필요 시 Skills)에 그 spec의 `spec.get("middleware", [])`만 합칩니다(`graph.py:666-703`). 주 에이전트의 사용자 middleware는 상속하지 않습니다. 따라서 하위 에이전트마다 실행 확인 middleware를 명시해 넣어야 하며, 이것이 계획서 4.12(상속 시험)의 전제입니다. HEAD의 `build_searcher(... middleware=middleware)`(`composition/runtime.py:2724`)가 이미 spec별 middleware를 받는 방식입니다.
- general-purpose 하위 에이전트: 사용자 middleware 중 기본 GP 스택에 이미 있는 이름과 같은 것만 물려받습니다(`graph.py:775-778` `_gp_inheritable`). 새 이름의 실행 확인 middleware는 상속되지 않고, GP는 `_tools`(부모 도구 전체)를 받습니다(`graph.py:790-795`). 그러므로 4.7(`HarnessProfile`로 GP 끄기)이 4.9의 전제입니다. GP를 끄지 않은 채 4.9만 하면 `task` 도구로 만든 GP 하위 에이전트 안에서는 중지 확인이 없습니다.
- 하위 에이전트는 별도 컴파일 그래프라서 그 안의 모델·도구 호출은 주 그래프의 `before_model`, `wrap_tool_call`이 보지 못합니다. 주 그래프에서는 `task` 도구 호출 하나로 보입니다. 따라서 중지 확인은 '부모의 `task` 호출 전'(`wrap_tool_call`이 모든 도구 호출에 적용되므로 자동)과 '하위 에이전트 안'(spec의 middleware) 두 곳에 둬야 합니다. HEAD의 하위 에이전트는 `analyst`(`subagents/analyst.py`)와 `searcher`(`subagents/searcher.py`)이고 `build_agent_subagents`(`composition/runtime.py:2693-2725`)가 patrol에 붙입니다. `analyst`는 middleware를 받지 않고(`build_analyst(model=, tools=)`), `searcher`는 검색 예산 등 `build_search_axis`의 middleware만 받습니다. 둘 다 실행 확인 middleware가 없습니다.

## 근거 7. 기존 Store OS middleware의 위치와 조립 순서 (확인)

조립 사슬: `composition/runtime.py:1700 driver` → `kernel_tools_for(ctx, scope)`(run 스코프 `KernelToolMiddleware` 생성, `runtime.py:2300-2372`) → `build_deps(...)`=`parts._default_agent_container`(`parts.py:2954-3012`) → `build_container(...)`(`agents/config/container.py:118-244`)이 `Container(tenant_scope, review_gate, kernel_middleware)`를 만듦 → `build_graph(...)`=`parts._default_agent_graph`(`parts.py:3015-3048`) → `build_patrol_agent`/`build_concierge_agent`(`agents/apps.py:84-145`) → `online_middleware(container, max_model_calls)`(`apps.py:48-59`) → `create_deep_agent(middleware=...)`.

| 바깥에서 안 순서 | middleware | 훅 | 정의 위치 | 비고 |
|---|---|---|---|---|
| (deepagents 핵심) | Skills, Filesystem, SubAgent, Summarization, PatchToolCalls | 여러 | `deepagents/graph.py:817-846` | 사용자 middleware보다 바깥 |
| 1 | `TenantScopeMiddleware` | `wrap_tool_call`(+async) | `agents/middleware/tenant_scope.py:26` | 조회·집행 도구에 `store_id`를 덮어씀 |
| 2 | `ReviewGate` | `wrap_tool_call`(+async) | `agents/middleware/review_gate.py:33` | `emit_signal`만 가로챔 |
| 3 | `KernelToolMiddleware`(있을 때만) | `wrap_tool_call`(+async) | `agents/middleware/kernel_tools.py:59` | 커널 도구는 `handler`를 부르지 않고 직접 답함(`:93-94`) |
| 4 | `ModelCallBudget(400)` | `before_model` | `agents/middleware/guardrails.py:44` | `GuardrailError` |
| 5 | `IdentityOutputGuard` | `after_model` | `guardrails.py:26` | 식별번호 가리기 |
| 6 (concierge만) | `HumanInTheLoopMiddleware` | `after_model` | `apps.py:131-134` | 집행 도구 interrupt |
| (꼬리) | 프롬프트 캐시, 메모리, `interrupt_on` HITL | | `deepagents/graph.py:859-876` | |

- 설계 §4.5의 목표 순서(1 매장 범위, 2 실행 확인, 3 도구 정책, ...)와 현재 `Container.online_middleware`(`container.py:97-111`)는 같은 방향입니다. 새 실행 확인 middleware는 `TenantScope` 바로 뒤(2번 자리)에 들어가며 `ReviewGate`와 `KernelToolMiddleware`보다 바깥이어야 합니다. 가드를 `KernelToolMiddleware`보다 안쪽(뒤)에 두면, 커널 도구 호출은 `KernelToolMiddleware`가 `handler`를 부르지 않고 직접 답하므로(`kernel_tools.py:93-94`, `:115-123`) 가드에 도달하지 않습니다. 이 순서는 시험으로 고정해야 합니다(RED-A의 5번).
- `Container.online_middleware`는 `kernel_middleware`가 없으면 `(tenant_scope, review_gate)`만 돌려줍니다(`container.py:109-111`). 새 항목을 같은 방식으로 필드로 늘리면 `test/harness/test_agent_container_wiring.py`의 '모든 포트 명시 주입' 센서가 production 조립의 `build_container(...)` 호출에 같은 키워드를 요구합니다(`_production_injected_keywords`, `_container_port_parameters`). 현재 `build_container` 호출은 `parts._default_agent_container`(`parts.py:2996`) 한 곳이므로 거기서 주입하면 됩니다.
- MON-03 dossier 그래프(`dossier_graph_seam.py:243-260`, tick 밖 워커)는 `create_agent(middleware=[LeaseHeartbeat, ModelCallBudget])`입니다. job lease 소유를 `before_model`마다 확인하며 부모 run의 `stop_requested_at`은 보지 않습니다. 부모 run이 이미 `completed`인 상태에서 job이 도는 구조(`deep_agent_jobs`가 부모 동결 핀을 대조)라 run 중지와 의미가 달라, 적용 여부를 결정 4에 올렸습니다. 별도 취소 수단은 `PostgresDeepAgentJobStore.cancel`(`deep_agent_jobs.py:636-666`, 외부 LangGraph 권한만 취소할 수 있음)입니다.
- 매니저 질의 그래프(`manager_intelligence.py:224-238`)는 `create_agent(middleware=[_InputGuard(validate), ModelCallBudget(min(max_turns,4))])`입니다. `_InputGuard.before_model`(`manager_intelligence.py:120-127`)이 호출마다 `validate()`(claim generation, 입력 digest, 원천 최신성, `lease_owner`, `run_version` 형식 확인)를 부르는 '모델 호출 전 재검증' 선례입니다. `_validate_input` 자체(`:142-189`)는 `ctx`와 입력 값만 비교하지만, 호출마다 부르는 외부 `source_validator`가 DB를 읽습니다. 확인한 세 곳이 모두 같은 '살아 있는 run' 조건을 `FOR SHARE`로 읽습니다: `manager_interpretation_repository.py:122-135`, `manager_plan_source.py:68-76`, `manager_reassessment_store.py:585-598`(`_require_live_run`). 조건은 `capability='mgr01'`, `run_version=claim 값`, 상태가 진행 중, `lease_owner=이 worker`, `lease_expires_at>clock_timestamp()`, `stop_requested_at IS NULL`입니다. 따라서 mgr01의 `create_agent` 경로에는 이미 '모델 호출마다 중지와 run 버전 확인'이 SQL로 있고(모델 입력 검증의 일부로), Deep Agents 경로(patrol, concierge)에는 없습니다. 이 SQL 조건이 새 middleware가 쓸 확인 질의의 직접적인 선례입니다. mgr01 경로를 4.9 대상에 넣을지는 결정 4에 올렸습니다.
