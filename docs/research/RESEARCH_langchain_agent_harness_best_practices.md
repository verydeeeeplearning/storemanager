# Store OS LangChain Ecosystem 구현 베스트 프랙티스

> 작성일: 2026-07-13  
> 학습 소스: `braincrew-lab/langgraph-v1-tutorial` @ `47fec38aea58e0ca4e6e05018a9ced819f47379e`  
> 범위: LangGraph, LangChain middleware/guardrails/context, HITL, memory, MCP, multi-agent, Deep Agents, skills  
> 성격: 구현 가이드. 제품 동작의 정본은 Store OS 로컬 계약·테스트·계획이다.

## 1. 결론

Store OS는 다음 3계층으로 사용한다.

1. **LangGraph = active runtime**: 현재 `/tick`의 durable state, interrupt/resume, retry, recursion limit, capability graph를 유지한다.
2. **LangChain agent/middleware = 선택적 agent loop와 방어층**: 표준 tool loop가 필요한 노드에서만 쓰며, Store OS의 모델·도구·권한 경계를 대체하지 않는다.
3. **Deep Agents = planned harness**: planning, VFS, skills, subagent lifecycle가 실제 composition root에 배선되기 전에는 active runtime으로 표기하지 않는다.

가장 중요한 원칙은 프레임워크 기능을 추가하는 것이 아니라 **기존 Store OS enforcement seam을 통과시키는 것**이다. 모든 모델 호출은 `ModelGatewayPort`, 모든 도구 호출은 `ToolPolicyGateway`, 외부 부수효과는 approval-linked outbox, 신원·정책·예산은 typed `RunContext`가 소유한다. [contract: src/domain/interfaces/ports.py] [contract: docs/plans/PLAN_27_agent_runtime_orchestration_contract.md]

### 1.1 현재 배선 스냅샷과 우선순위

2026-07-13 코드 기준:

- active `/tick`은 `CapabilityTickService` + `RunContextResolver` + `StaticToolPolicyGateway` + LangGraph capability graph + durable checkpointer로 배선돼 있다.
- `src/`에는 LangChain `create_agent`/`AgentMiddleware`/`ToolNode`나 `create_deep_agent` 호출이 없다.
- Deep Agents 계약(`SubagentRuntimeManifest`, budget, memory egress)은 GREEN이지만 lifecycle은 미배선이다.
- conversational memory, LangGraph Store, trim/summarization, dynamic prompt, long-term agent-memory namespace는 아직 없다.
- OKF 안전 검색 builder는 있으나 active capability graph의 model context에는 아직 연결되지 않았다.
- 기본 sensor는 대표 intent를 반환하고, model 결과가 tool 선택을 구동하지 않으며, active executor는 실제 tool registry 실행이 아니라 generic sync/outbox seam이다.
- active tool 경로는 `authorize()`를 호출하지만 `record_result()`까지 닫지 않았고, model/tool audit와 LangSmith/OTel capability span도 durable sink에 완전히 연결되지 않았다.

따라서 새 supervisor나 memory layer보다 아래를 먼저 닫는다.

1. 실제 observation/OKF projection → model context → 구조화 decision 연결
2. policy-bound tool registry/execution → `record_result()` audit 연결
3. durable model/tool audit와 trace sink 연결
4. 그 후 필요한 capability 한 곳에만 LangChain middleware를 얇게 적용
5. 마지막으로 R0/R1 read-only subagent pilot에서 Deep Agents lifecycle 검증

## 2. 출처 권위와 재현성

권위 순서는 아래와 같다. 충돌하면 위쪽이 이긴다.

1. `docs/specs/`, `TESTING.md`
2. `src/domain/interfaces/ports.py`
3. `PLAN_27/28/29`, 해당 workstream PLAN
4. `reference/Langchain/playbook/` card/checklist
5. playbook handbook
6. 이 문서와 외부 튜토리얼

튜토리얼은 패턴 학습용이다. API 시그니처·보안·운영 계약은 라이브 공식 문서와 현재 `uv.lock`으로 다시 검증한다. [contract: AGENTS.md] [contract: docs/HARNESS_PROTOCOL.md]

- 원본: <https://github.com/braincrew-lab/langgraph-v1-tutorial>
- 로컬 학습 클론: `reference/Langchain/tutorials/langgraph-v1-tutorial/`
- 핀: `reference/Langchain/tutorials/langgraph-v1-tutorial.source.yml`
- 라이선스 주의: 핀된 커밋에 `LICENSE`/`COPYING` 파일이 없어 전체 노트북 트리는 Git에 벤더링하지 않는다.

버전 차이도 존재한다.

| 항목 | 튜토리얼 lock | Store OS lock |
|---|---:|---:|
| Python | `>=3.11` (`README`의 3.9+는 불일치) | `>=3.11` |
| LangChain | 1.2.13 | 1.3.11(직접 dependency는 아님) |
| LangGraph | 1.1.3 | 1.2.6 |
| Deep Agents | 0.4.12(예제 import 없음) | 0.6.11(optional, 현재 미사용) |

## 3. 이미지 목차와 학습 코드 매핑

| 목차 | 학습 코드 | Store OS에서 볼 관점 |
|---|---|---|
| Ch01 그래프 | `PART01-LangGraph-기초/Ch01-그래프-생성하기/` | state reducer, node/edge, `Command`, `Send`, recursion exit |
| Ch02 에이전트 | `PART02-에이전트/Ch02-에이전트/` | 단순 tool loop에만 `create_agent` 사용 |
| Ch03 Runtime | `PART02-에이전트/Ch03-Runtime/04-LangGraph-Runtime.ipynb` | `context_schema`, `ToolRuntime`, immutable run dependencies |
| Ch04 구조화 출력 | `PART02-에이전트/Ch04-구조화된-출력/` | Pydantic 출력보다 Store OS DTO/schema ref 우선 |
| Ch05 HITL | `PART02-에이전트/Ch05-Human-in-the-Loop/` | checkpointer, `thread_id`, `Command(resume=...)`; outbox/CAS 추가 필요 |
| Ch06 Middleware | `PART03-에이전트-확장/Ch06-미들웨어/` | lifecycle hook, PII, retry, call limit; gateway 대체 금지 |
| Ch07 Context | `PART03-에이전트-확장/Ch07-컨텍스트-엔지니어링/` | model/tool/lifecycle context 분리, 최소 투영 |
| Ch08 Guardrail | `PART03-에이전트-확장/Ch08-가드레일/` | deterministic-first, model judge는 보조, 보안은 코드 강제 |
| Ch09 Memory | `PART03-에이전트-확장/Ch09-메모리-추가하기/` | checkpoint와 장기 메모리 구분, tenant namespace, retention |
| Ch10 MCP | `PART03-에이전트-확장/Ch10-LangGraph-MCP-실습/` | MCP tool도 gateway·schema·egress·credential 정책 적용 |
| Ch11~13 Multi-agent | `PART04-멀티에이전트/` | single vs subagent/router/handoff, context isolation, budget rollup |
| Ch14~17 Agent/State/ToolNode | `PART05-핵심-기능-구현하기/Ch14-*` ~ `Ch17-*` | 결정론적 state update와 tool error 경계 |
| Ch18 병렬 분기 | `PART05-핵심-기능-구현하기/Ch18-*` | `Send` fan-out + reducer + parent budget/CAS |
| Ch19~20 Subgraph | `PART05-핵심-기능-구현하기/Ch19-*`, `Ch20-*` | 명시적 input/output schema와 state projection |
| Ch21 Streaming | `PART05-핵심-기능-구현하기/Ch21-*` | safe event projection, PII/tenant redaction |
| Ch22 Agent Chat UI | `PART05-핵심-기능-구현하기/Ch22-*` | UI는 runtime state를 표시하되 권한을 결정하지 않음 |

## 4. 레이어 선택

| 요구 | 최소 선택 | 피해야 할 선택 |
|---|---|---|
| 단일 모델 호출·분류·임베딩 | `ModelGatewayPort` 직접 | agent loop 생성 |
| 고정 tool set의 짧은 loop | LangChain `create_agent`를 infra adapter 안에서 | 수동 `StateGraph` 재구현 |
| 결정론 분기·durable HITL·재개 | LangGraph `StateGraph` | 프롬프트 기반 라우팅만 사용 |
| 장기 계획·파일 offload·subagent·skills | Deep Agents | lifecycle 계약 없이 이름만 deepagents로 표기 |
| 명확한 분류 후 1회 dispatch | router/조건부 edge | supervisor agent |
| 대화 중 전문 역할 전환 | handoff | 결과만 필요한 stateless subagent |
| 독립 전문 작업·컨텍스트 격리 | subagent-as-tool | 도구 몇 개뿐인 단일 agent 분해 |

멀티에이전트는 기능 목록이 아니라 비용이다. **도구 과부하, 컨텍스트 격리, 서로 다른 전문 프롬프트/권한** 중 하나가 측정될 때만 도입한다. 단순 순차 단계는 deterministic graph가 더 작고 검증하기 쉽다.

## 5. 공통 불변식

### 5.1 신원·테넌트·정책

- `RuntimeIdentity`는 인증 경계에서 만들고 prompt, tool result, OKF 본문으로 변경하지 않는다.
- subagent는 부모 identity를 그대로 전파하되 권한을 확대하지 않는다.
- `PolicySnapshot`과 budget은 run 생성 시 버전을 고정한다.
- checkpoint state에는 `RunContext`/`PolicySnapshot` 객체 전체가 아니라 JSON-safe ref와 최소 signal만 넣는다.
- `thread_id`는 tenant와 run을 함께 포함해 충돌을 막는다.

현재 구현 기준점: `src/application/context.py`, `src/application/run_context.py`, `src/infrastructure/runtime/graph_driver.py`. [contract: src/domain/interfaces/ports.py]

### 5.2 모델 경계

- `create_agent`나 middleware가 provider를 직접 호출하게 두지 않는다.
- LangChain 모델 adapter가 필요하면 내부에서 `ModelGatewayPort`를 호출하도록 만들고, privacy decision·provider allowlist·budget·sampling envelope·audit를 유지한다.
- PII middleware는 defense-in-depth다. Store OS의 privacy decision과 trace redaction을 대체하지 않는다.
- 입력/출력/도구 결과/stream projection 각각에 redaction 정책을 명시한다.

현재 구현 기준점: `src/infrastructure/model/gateway.py`, `test/security/test_model_gateway_privacy.py`.

### 5.3 도구와 부수효과 경계

- 모든 R0~R4 호출을 `ToolCallEnvelope`로 만들고 `ToolPolicyGateway.authorize()`를 통과시킨다.
- tool name, category, risk tier, schema ref, tenant policy, idempotency key 불일치는 fail-closed한다.
- R0/R1 read/context는 동기 실행할 수 있다.
- R3/R4 외부 발송·commit은 `STAGE_AND_INTERRUPT` 또는 승인 후 outbox만 허용한다.
- middleware의 `wrap_tool_call`은 gateway adapter를 호출하는 위치이지 별도 권한 시스템이 아니다.
- MCP, subagent tool, built-in filesystem tool도 예외가 아니다.

현재 구현 기준점: `src/infrastructure/kernel/policy_hook.py`, `test/security/test_tool_gateway_policy.py`.

## 6. 기능별 베스트 프랙티스

### 6.1 Middleware

현재 공식 hook은 node-style `before_agent`, `before_model`, `after_model`, `after_agent`와 wrap-style `wrap_model_call`, `wrap_tool_call`이다. node-style은 state update dict를 반환하고, wrap-style은 handler 호출을 0/1/N회 제어한다.

여러 middleware를 쌓으면 `before_*`는 등록 순서, `after_*`는 역순으로 실행되고, 첫 wrap middleware가 바깥쪽 wrapper가 된다. 순서 자체가 보안 의미를 가지므로 테스트로 고정한다.

`ModelRequest`는 직접 mutate하지 말고 현재 API의 `request.override(...)`를 사용한다. 동적 system prompt를 바꿀 때도 deprecated `system_prompt` override 대신 `system_message`를 사용한다.

권장 배치:

| 관심사 | 위치 | Store OS 규칙 |
|---|---|---|
| 인증된 run dependency 주입 | `before_agent`/runtime context | auth session에서만 생성 |
| context trim·tool selection | `before_model`/`wrap_model_call` | 원본은 ref로 보존, 예산 반영 |
| provider retry/fallback | `wrap_model_call` | transient만, gateway 내부 정책 우선 |
| tool schema·risk·audit | `wrap_tool_call` | `ToolPolicyGateway` 호출 |
| model output validation | `after_model` | tool 실행 전, 구조화 결과 검증 |
| 최종 projection/redaction | `after_agent`/stream transformer | 민감 payload 원문 로그 금지 |

각 middleware는 한 관심사만 가진다. Store OS에 이미 gateway·budget·retry가 있으면 같은 기능의 두 번째 정책 엔진을 만들지 않는다.

### 6.2 Guardrails

빠르고 결정론적인 검사를 먼저 실행한다.

1. 인증/RBAC/RLS, schema, allowlist, risk tier
2. payload 크기·형식·prompt injection·PII 정화
3. budget/rate/recursion/no-progress 제한
4. 비가역 action에만 HITL
5. semantic classifier/LLM judge
6. 출력·trace·stream redaction

LLM guardrail은 비결정적 평가다. 권한·테넌트·법적 승인·돈·외부 발송을 맡기지 않는다. “모델이 안전하다고 말했다”는 실행 허가가 아니다.

### 6.3 Context engineering

컨텍스트를 네 종류로 나눈다.

- **Runtime context**: identity, policy, budget, capability, connection refs. immutable·trusted.
- **State**: 현재 run의 최소 진행 상태. checkpoint 가능한 JSON-safe 값.
- **Model context**: 이번 호출에 필요한 최소 메시지·검색 결과·tool schema.
- **Long-term context**: OKF, store, skills, 승인된 memory.

원칙:

- raw data를 state에 복제하지 말고 ref를 저장한다.
- tool 목록은 capability/policy에 따라 최소화한다.
- OKF 결과의 trust, review, sensitivity, injection policy를 모델 입력 전에 평가한다.
- 요약은 원본을 삭제하는 권한이 아니다. 감사·retention 정책에 맞는 canonical record를 별도로 둔다.
- API key나 DB connection을 prompt에 직렬화하지 않는다. runtime/tool injection으로 숨긴다.
- user/tenant dependency는 `context_schema` + `invoke(..., context=...)`로 전달한다. `configurable`에는 checkpoint cursor인 `thread_id`를 두고 사용자 권한 DI를 섞지 않는다.

### 6.4 HITL와 durable execution

LangGraph node는 resume 시 `interrupt()` 이전부터 다시 실행된다. 따라서 interrupt 전 코드는 순수하거나 멱등이어야 한다.

Store OS 추가 계약:

1. production durable checkpointer와 안정적인 tenant-scoped `thread_id` 사용
2. approval request와 preview를 먼저 저장
3. gate node는 state 읽기+interrupt만 수행
4. resume nonce를 CAS로 한 번만 소비
5. 승인 시점 policy hash와 실행 시점 policy를 비교
6. 실제 side effect는 approval-linked outbox의 unique key로 한 번만 실행
7. 거부도 terminal 상태로 닫아 영구 park를 막음

HITL은 “모델 확신이 낮아서”가 아니라 “행동이 비가역·고위험이라서” 건다. [contract: docs/plans/PLAN_27_agent_runtime_orchestration_contract.md]

공식 LangChain HITL은 `approve`, `edit`, `reject`, `respond` 결정을 지원한다. side-effect 거부에는 `reject`와 `message`를 사용한다. `respond`는 사람이 tool 역할로 답을 제공할 때만 쓰며, 부수효과 거부에 쓰면 성공한 tool 결과처럼 처리될 수 있다.

따라서 side-effect tool은 `interrupt_on={tool: {"allowed_decisions": ["approve", "edit", "reject"]}}`처럼 허용 결정을 명시하고 `True`의 넓은 기본값에 기대지 않는다.

### 6.5 Memory

세 저장소를 혼동하지 않는다.

| 종류 | 범위 | 용도 |
|---|---|---|
| Checkpointer | thread/run | 재개, 대화 상태, fault tolerance |
| VFS scratch | run/subagent | 대용량 intermediate offload |
| Store/OKF/State | cross-thread | 승인된 장기 지식·선호·제품 상태 |

- production HITL에 `InMemorySaver`를 쓰지 않는다.
- tenant/user/agent namespace를 명시한다.
- subagent VFS root를 `tenant/{tenant_id}/run/{run_id}/subagent/{subagent_id}`로 격리한다.
- VFS→OKF/State 영속은 직접 쓰기가 아니라 propose→approval이다.
- 공유 조직 memory는 기본 read-only로 두고 prompt injection과 poisoning을 검증한다.
- retention, redaction, delete/export 경로를 저장 전에 정의한다.

### 6.6 Multi-agent와 Deep Agents

도입 전 아래 순서로 판단한다.

1. 한 agent + 적은 tool로 해결되는가?
2. deterministic node/conditional edge로 해결되는가?
3. skill의 progressive disclosure만으로 충분한가?
4. 그래도 독립 컨텍스트·전문 도구·병렬성이 필요하면 subagent를 쓴다.

Store OS subagent 생성 조건:

- `SubagentRuntimeManifest`를 먼저 생성한다.
- input/output을 schema ref로 고정하고 자유 텍스트 handoff를 피한다.
- leaf 기본 최대 risk tier는 R1이다.
- write/propose/commit tool은 parent 승인과 allowlist 없이는 노출하지 않는다.
- child 사용량을 parent `BudgetLedger`에서 원자적으로 차감한다.
- custom Deep Agents subagent에는 필요한 skills를 명시한다. 자동 상속을 가정하지 않는다.
- SDK는 CLI skill 디렉터리를 자동 탐색하지 않으므로 `create_deep_agent(skills=[...])`에 source를 명시한다.
- subagent 결과는 요약+artifact ref로 반환하고 raw tool history를 parent에 합치지 않는다.
- async는 별도 job identity, policy version, cancellation, retry, result join 계약이 있을 때만 사용한다.

현재 `src/application/context.py::spawn_subagent`는 **contract-only clone**이다. 실제 Deep Agents lifecycle로 간주하지 않는다.

### 6.7 Structured output, branching, subgraph, streaming

- 모델 출력은 Pydantic 검증 뒤 Store OS frozen DTO로 변환한다.
- parallel `Send` 결과에는 reducer를 명시한다. parent budget과 실패 rollup을 함께 설계한다.
- subgraph는 입력/출력 projection을 명시하고 부모 state 전체를 넘기지 않는다.
- `Command(goto=...)`와 static edge를 같은 node에 중복 배치하지 않는다.
- loop마다 END 조건, recursion limit, no-progress/repeated-tool limit를 둔다.
- stream에는 UI가 필요한 safe projection만 내보내고 raw policy·PII·secret·tool payload를 내보내지 않는다.

### 6.8 MCP

MCP는 신뢰 경계를 없애지 않는다. 외부 MCP tool을 다음과 같이 다룬다.

- server/transport/도구 이름을 allowlist로 고정한다.
- tool schema를 hash/ref로 고정하고 변경을 검출한다.
- credential은 env/auth proxy에 두고 모델 context에 넣지 않는다.
- egress와 timeout을 제한한다.
- 모든 호출을 `ToolPolicyGateway`와 audit에 연결한다.
- untrusted content + secret + network/code execution이 동시에 결합되면 sandbox 또는 기능 축소를 선택한다.

## 7. 튜토리얼에서 그대로 복사하지 않을 패턴

| 튜토리얼 패턴 | 문제 | Store OS 대안 |
|---|---|---|
| `eval(expression)` 계산기 | 임의 코드 실행 | parser/stdlib 또는 제한된 deterministic tool |
| web search + local file write + Python REPL | prompt injection·secret exfiltration·host 손상 | sandbox, egress allowlist, gateway, rule-of-two |
| provider model을 node에서 직접 호출 | privacy/budget/audit 우회 | `ModelGatewayPort` |
| tool 함수가 직접 write/notify | approval/outbox 우회 | `ToolPolicyGateway`→approval→outbox |
| production `InMemorySaver` | restart 시 parked run 유실 | Postgres durable checkpointer |
| middleware instance의 process-local request counter | multi-worker·tenant 격리 실패 | tenant-scoped durable/distributed quota |
| supervisor에 `full_history` 계속 누적 | context 폭증·PII 전파 | schema output + artifact ref + 최소 요약 |
| prompt로 worker 순서/권한만 강제 | loop·권한 우회 | graph edge, manifest, policy code |
| 예제용 fake side effect를 실동작처럼 취급 | 거짓 production readiness | adapter/readiness gate에서 fail-loud |
| 튜토리얼의 임의 HITL constructor 인자 | 버전/API 불일치 가능 | 공식 docs와 현재 lock 재검증 |

## 8. 구현 순서

1. `lookup.yml`에서 task route를 찾는다.
2. card/checklist와 모든 `local_contract_refs`를 연다.
3. `PLAN_00`/`PLAN_25`에서 현재 차단 게이트와 workstream을 확인한다.
4. 레이어를 하나만 선택한다: direct model, `create_agent`, `StateGraph`, Deep Agents.
5. port/DTO/test를 먼저 추가한다.
6. infrastructure adapter와 composition root만 프레임워크에 의존하게 한다.
7. security·durability·idempotency·tenant isolation negative test를 먼저 GREEN으로 만든다.
8. official docs에서 현재 API를 재검증한다.
9. trace/eval dataset을 추가하고 promotion gate를 통과시킨다.
10. 실제 lifecycle이 없으면 기능을 “planned/contract-only”로 표기한다.

## 9. 최소 검증 매트릭스

| 변경 | 필수 센서 |
|---|---|
| graph/state/context | `pytest test/unit/domain/test_runtime_contracts.py test/integration/test_checkpoint_state_json_safe.py` |
| HITL/resume | `pytest test/integration/test_runtime_state_machine.py test/integration/test_resume_exactly_once.py test/integration/test_approval_outbox_atomicity.py` |
| tool/guardrail | `pytest test/security/test_tool_gateway_policy.py test/security/test_trust_boundary.py test/security/test_gate_placement_runtime.py` |
| model/privacy | `pytest test/security/test_model_gateway_privacy.py test/security/test_trace_redaction.py` |
| subagent/memory | `pytest test/unit/kernel/test_subagent_runtime_manifest.py test/unit/domain/test_budget_ledger_atomic.py` |
| capability loop | `pytest -m e2e_loop` |
| harness 자산 | `pytest test/harness/test_harness_selfcheck.py` |

항상 마지막에 `pytest -m awaiting_impl --collect-only`로 숨은 RED를 확인한다. 전체 green만으로 완료를 선언하지 않는다. [contract: docs/HARNESS_PROTOCOL.md]

## 10. 라이브 공식 문서

2026-07-13에 다음 공식 문서를 확인했다. 구현 시 다시 확인한다.

- Middleware overview: <https://docs.langchain.com/oss/python/langchain/middleware/overview>
- Custom middleware: <https://docs.langchain.com/oss/python/langchain/middleware/custom>
- `create_agent` API: <https://reference.langchain.com/python/langchain/agents/factory/create_agent>
- LangChain v1 migration: <https://docs.langchain.com/oss/python/migrate/langchain-v1>
- LangGraph v1 migration: <https://docs.langchain.com/oss/python/migrate/langgraph-v1>
- Guardrails: <https://docs.langchain.com/oss/python/langchain/guardrails>
- Human-in-the-loop: <https://docs.langchain.com/oss/python/langchain/human-in-the-loop>
- Runtime: <https://docs.langchain.com/oss/python/langchain/runtime>
- Context engineering: <https://docs.langchain.com/oss/python/langchain/context-engineering>
- Multi-agent overview: <https://docs.langchain.com/oss/python/langchain/multi-agent>
- Subagents: <https://docs.langchain.com/oss/python/langchain/multi-agent/subagents>
- Router: <https://docs.langchain.com/oss/python/langchain/multi-agent/router>
- Handoffs: <https://docs.langchain.com/oss/python/langchain/multi-agent/handoffs>
- LangGraph persistence: <https://docs.langchain.com/oss/python/langgraph/persistence>
- LangGraph interrupts: <https://docs.langchain.com/oss/python/langgraph/interrupts>
- Deep Agents overview: <https://docs.langchain.com/oss/python/deepagents/overview>
- `create_deep_agent` API: <https://reference.langchain.com/python/deepagents/graph/create_deep_agent>
- Deep Agents context engineering: <https://docs.langchain.com/oss/python/deepagents/context-engineering>
- Deep Agents subagents: <https://docs.langchain.com/oss/python/deepagents/subagents>
- Deep Agents memory: <https://docs.langchain.com/oss/python/deepagents/memory>
- Deep Agents skills: <https://docs.langchain.com/oss/python/deepagents/skills>
- Deep Agents backends: <https://docs.langchain.com/oss/python/deepagents/backends>
