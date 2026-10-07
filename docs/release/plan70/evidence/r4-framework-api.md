# R4 · 설치된 LangChain·LangGraph·Deep Agents 가 장기 자율 에이전트에 제공하는 기능

작성일: 2026-10-07. 질문: 설치된 LangChain·LangGraph·Deep Agents 버전이 매장 단위 장기 자율 매니저 에이전트를 만드는 데 실제로 무엇을 제공하는가.

판정 표기: **[설치본]** 은 설치본에서 `inspect`·소스로 확인했다는 뜻이다. **[문서]** 는 공식 문서에서만 확인했다는 뜻이다. **[없음]** 은 설치본에서 찾지 못했다는 뜻이다. 설치본과 문서가 다르면 설치본을 따른다.

조사 스크립트 3개는 scratchpad 의 `r4_probe1.py`, `r4_probe2.py`, `r4_probe3.py` 에 있다. 모든 명령은 레포 루트에서 `uv run --frozen --no-sync python ...` 으로 실행했다. 레포 파일은 수정하지 않았다.

## 1. 설치 버전(명령과 출력 원문)

명령:

```
cd "/c/Users/aquap/Desktop/내 가게 매니저" && uv run --frozen --no-sync python -c "
import importlib.metadata as m
for p in ['langchain','langchain-core','langgraph','langgraph-checkpoint','langgraph-checkpoint-postgres','langgraph-prebuilt','langgraph-sdk','deepagents','langchain-anthropic','langchain-openai','langgraph-api','langgraph-cli','langgraph-runtime-inmem','langsmith','langfuse']:
    try: print(p, m.version(p))
    except Exception as e: print(p, 'NOT INSTALLED', type(e).__name__)
import sys; print(sys.version)"
```

출력 원문:

```
langchain 1.3.15
langchain-core 1.5.4
langgraph 1.2.11
langgraph-checkpoint 4.1.1
langgraph-checkpoint-postgres 3.1.0
langgraph-prebuilt 1.1.0
langgraph-sdk 0.4.2
deepagents 0.7.5
langchain-anthropic 1.5.6
langchain-openai 1.5.0
langgraph-api NOT INSTALLED PackageNotFoundError
langgraph-cli NOT INSTALLED PackageNotFoundError
langgraph-runtime-inmem NOT INSTALLED PackageNotFoundError
langsmith 0.10.18
langfuse 4.14.4
3.13.12 (main, Feb  3 2026, 22:53:26) [MSC v.1944 64 bit (AMD64)]
```

정리하면 다음과 같다.

- 에이전트 라이브러리 3종(`langchain` 1.3.15, `langgraph` 1.2.11, `deepagents` 0.7.5)과 Postgres 체크포인터(`langgraph-checkpoint-postgres` 3.1.0)가 설치되어 있다.
- 반면 LangGraph Server 를 구성하는 패키지(`langgraph-api`, `langgraph-runtime-inmem`, `langgraph-cli`)는 설치되어 있지 않다. 따라서 cron·백그라운드 run·thread API 를 제공하는 서버 런타임은 이 환경에 없다. `langgraph-sdk` 0.4.2 는 원격 서버에 접속하는 클라이언트일 뿐이다(7절).
- 추가 확인(`r4_probe3.py`): `importlib.util.find_spec` 결과 `langgraph_api`, `langgraph_runtime_inmem`, `langgraph_cli`, `apscheduler`, `celery`, `arq` 가 모두 `False` 였다. 즉 프로세스 안에서 예약 실행을 맡을 스케줄러 라이브러리도 설치되어 있지 않다.

## 2. 에이전트 생성 API 와 인자

### 2.1 `langchain.agents.create_agent` [설치본]

`inspect.signature` 출력 원문:

```
(model: 'str | BaseChatModel', tools: 'Sequence[BaseTool | Callable[..., Any] | dict[str, Any]] | None' = None, *, system_prompt: 'str | SystemMessage | None' = None, middleware: 'Sequence[AgentMiddleware[StateT_co, ContextT]]' = (), response_format: 'ResponseFormat[ResponseT] | type[ResponseT] | dict[str, Any] | None' = None, state_schema: 'type[AgentState[ResponseT]] | None' = None, context_schema: 'type[ContextT] | None' = None, checkpointer: 'Checkpointer | None' = None, store: 'BaseStore | None' = None, interrupt_before: 'list[str] | None' = None, interrupt_after: 'list[str] | None' = None, debug: 'bool' = False, name: 'str | None' = None, cache: 'BaseCache[Any] | None' = None, transformers: 'Sequence[TransformerFactory] | None' = None) -> 'CompiledStateGraph[AgentState[ResponseT], ContextT, InputAgentState, OutputAgentState[ResponseT]]'
```

- 반환값은 LangGraph `CompiledStateGraph` 이다. 따라서 `invoke`·`ainvoke`·`astream`·`get_state`·`update_state`·`get_state_history` 를 그대로 사용할 수 있다.
- `context_schema` 와 `invoke(..., context=...)` 로 실행 문맥(매장 ID 등)을 주입할 수 있다(4절).
- `checkpointer` 와 `store` 를 받으므로 thread 단위 지속 상태와 thread 를 넘는 장기 기억을 붙일 수 있다(6절).
- `response_format` 에 `ToolStrategy` 를 넘길 수 있다. 레포 규약(ProviderStrategy 금지)과 충돌하지 않는다.

### 2.2 `deepagents.create_deep_agent` [설치본]

출력 원문:

```
(model: str | langchain_core.language_models.chat_models.BaseChatModel | None = None, tools: collections.abc.Sequence[langchain_core.tools.base.BaseTool | collections.abc.Callable | dict[str, typing.Any]] | None = None, *, system_prompt: str | langchain_core.messages.system.SystemMessage | None = None, middleware: collections.abc.Sequence[langchain.agents.middleware.types.AgentMiddleware[+StateT_co, ~ContextT, typing.Any]] = (), subagents: collections.abc.Sequence[deepagents.middleware.subagents.SubAgent | deepagents.middleware.subagents.CompiledSubAgent | deepagents.middleware.async_subagents.AsyncSubAgent] | None = None, skills: list[str] | None = None, memory: list[str] | None = None, permissions: list[deepagents.middleware.filesystem.FilesystemPermission] | None = None, backend: deepagents.backends.protocol.BackendProtocol | None = None, interrupt_on: dict[str, bool | langchain.agents.middleware.human_in_the_loop.InterruptOnConfig] | None = None, response_format: Union[langchain.agents.structured_output.ToolStrategy[~ResponseT], langchain.agents.structured_output.ProviderStrategy[~ResponseT], langchain.agents.structured_output.AutoStrategy[~ResponseT], type[~ResponseT], dict[str, Any], NoneType] = None, state_schema: type[deepagents.graph.DeepAgentState] | None = None, context_schema: type[~ContextT] | None = None, checkpointer: None | bool | langgraph.checkpoint.base.BaseCheckpointSaver = None, store: langgraph.store.base.BaseStore | None = None, debug: bool = False, name: str | None = None, cache: langgraph.cache.base.BaseCache | None = None) -> langgraph.graph.state.CompiledStateGraph[...]
```

`deepagents.__all__` 출력 원문:

```
['AsyncSubAgent', 'AsyncSubAgentMiddleware', 'CompiledSubAgent', 'DeepAgentState', 'FilesystemMiddleware', 'FilesystemPermission', 'FsToolName', 'GeneralPurposeSubagentProfile', 'HarnessProfile', 'HarnessProfileConfig', 'MemoryMiddleware', 'ProviderProfile', 'RubricMiddleware', 'SubAgent', 'SubAgentMiddleware', '__version__', 'create_deep_agent', 'register_harness_profile', 'register_provider_profile']
```

설치본 소스(`.venv/Lib/site-packages/deepagents/graph.py` 816~944행)를 읽고 확인한 사항은 다음과 같다.

- `create_deep_agent` 는 내부에서 `create_agent(...)` 를 호출하는 조립 함수다(922행). 따라서 2.1의 기능이 모두 그대로 적용된다.
- 기본 middleware 순서는 `SkillsMiddleware`(skills 지정 시) → `FilesystemMiddleware` → `SubAgentMiddleware`(동기 subagent 가 있을 때) → `SummarizationMiddleware`(deepagents 판) → `PatchToolCallsMiddleware` → `AsyncSubAgentMiddleware`(async subagent 지정 시) → 사용자 middleware → profile `extra_middleware` → prompt caching → `MemoryMiddleware`(memory 지정 시) → `HumanInTheLoopMiddleware`(interrupt_on 지정 시) 이다(366~390행 docstring, 816~893행 코드).
- `general-purpose` 동기 subagent 가 기본으로 추가된다. 끄려면 `HarnessProfile` 의 `general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)` 를 써야 한다(403~406행, 433~438행).
- 최종 그래프에 `recursion_limit: 9_999` 가 설정된다(935~937행). 따라서 한 번의 실행 안에서 도구 호출 횟수를 실질적으로 막는 장치가 기본으로는 없다. 3절의 한도 middleware 를 따로 붙여야 한다.
- 기본 `state_schema` 는 `DeepAgentState` 이다. 이 상태는 `messages` 에 `DeltaChannel(_messages_delta_reducer, snapshot_frequency=50)` 를 사용하며, 소스 주석은 그 목적을 "checkpoint growth from O(N²) to O(N)" 으로 적고 있다(`graph.py` 70~73행).
- 레포는 이미 `create_deep_agent` 를 `src/infrastructure/agents/apps.py` 79·138·169행에서 사용한다(`grep -rn create_deep_agent src`).

### 2.3 subagent 형식 [설치본]

`r4_probe3.py` 출력 원문:

```
AsyncSubAgent annotations = {'name': <class 'str'>, 'description': <class 'str'>, 'graph_id': <class 'str'>, 'url': typing.NotRequired[str], 'headers': typing.NotRequired[dict[str, str]]}
SubAgent annotations = {'name': <class 'str'>, 'description': <class 'str'>, 'system_prompt': <class 'str'>, 'tools': ..., 'model': ..., 'middleware': ..., 'interrupt_on': ..., 'skills': ..., 'permissions': ..., 'response_format': ...}
CompiledSubAgent annotations = {'name': <class 'str'>, 'description': <class 'str'>, 'runnable': <class 'langchain_core.runnables.base.Runnable'>}
```

`AsyncSubAgent` 는 `graph_id` 와 `url` 로 원격 서버의 그래프를 가리키는 형식이다. 따라서 async subagent 는 원격 Agent Protocol 서버가 있어야 동작한다(7절에서 상세히 다룬다).

## 3. Middleware hook 과 기본 제공 middleware 목록(설치본 기준)

### 3.1 `AgentMiddleware` hook [설치본]

`r4_probe1.py` 출력 원문:

```
AgentMiddleware public attrs = ['aafter_agent', 'aafter_model', 'abefore_agent', 'abefore_model', 'after_agent', 'after_model', 'awrap_model_call', 'awrap_tool_call', 'before_agent', 'before_model', 'name', 'state_schema', 'trace_policy', 'transformers', 'wrap_model_call', 'wrap_tool_call']
  before_agent(self, state: 'StateT', runtime: 'Runtime[ContextT]') -> 'dict[str, Any] | None'
  before_model(self, state: 'StateT', runtime: 'Runtime[ContextT]') -> 'dict[str, Any] | None'
  after_model(self, state: 'StateT', runtime: 'Runtime[ContextT]') -> 'dict[str, Any] | None'
  wrap_model_call(self, request: 'ModelRequest[ContextT]', handler: 'Callable[[ModelRequest[ContextT]], ModelResponse[ResponseT]]') -> 'ModelResponse[ResponseT] | AIMessage | ExtendedModelResponse[ResponseT]'
  wrap_tool_call(self, request: 'ToolCallRequest', handler: 'Callable[[ToolCallRequest], ToolMessage | Command[Any]]') -> 'ToolMessage | Command[Any]'
  after_agent(self, state: 'StateT', runtime: 'Runtime[ContextT]') -> 'dict[str, Any] | None'
  (각 hook 의 async 판 abefore_agent, abefore_model, aafter_model, awrap_model_call, awrap_tool_call, aafter_agent 도 있다)
middleware decorator before_agent / before_model / after_model / after_agent / wrap_model_call / wrap_tool_call / dynamic_prompt / hook_config: present
```

hook 은 6종(각 동기·비동기)이다. 매니저 에이전트에 대응시키면 다음과 같다.

- `before_agent`: 한 번의 깨어남(run)이 시작될 때 1회 실행된다. 예를 들어 이번 깨어남의 원인(예약 시각, 새 자료 사건)과 매장 상태 요약을 상태에 넣는 자리로 쓸 수 있다.
- `before_model`·`after_model`: 모델 호출 직전과 직후에 실행된다. `HumanInTheLoopMiddleware` 와 `ToolCallLimitMiddleware` 는 `after_model` 에서 동작한다(5절, 3.2절).
- `wrap_model_call`: 모델 요청을 바꾸거나 모델 응답을 가로챌 수 있다. 예산·privacy 점검을 `ModelGatewayPort` 와 연결하는 자리로 쓸 수 있다.
- `wrap_tool_call`: 도구 실행을 감싼다. 예를 들어 매장 범위 인가 재검증, 감사 기록, outbox 기록을 도구 실행 전후에 넣을 수 있다.
- `after_agent`: run 이 끝날 때 1회 실행된다. 다음 확인 예약을 영속 저장소에 기록하는 자리로 쓸 수 있다.
- `hook_config(can_jump_to=[...])` 로 hook 이 `end` 등으로 흐름을 바꿀 수 있다. 예를 들어 `ToolCallLimitMiddleware.after_model` 은 `@hook_config(can_jump_to=["end"])` 로 선언되어 있다(`tool_call_limit.py` 325행).

### 3.2 기본 제공 middleware [설치본]

`langchain.agents.middleware.__all__` 출력 원문:

```
['AgentMiddleware', 'AgentState', 'ClearToolUsesEdit', 'CodexSandboxExecutionPolicy', 'ContextEditingMiddleware', 'DockerExecutionPolicy', 'ExtendedModelResponse', 'FilesystemFileSearchMiddleware', 'HostExecutionPolicy', 'HumanInTheLoopMiddleware', 'InputAgentState', 'InterruptOnConfig', 'LLMToolEmulator', 'LLMToolSelectorMiddleware', 'ModelCallLimitMiddleware', 'ModelCallResult', 'ModelFallbackMiddleware', 'ModelRequest', 'ModelResponse', 'ModelRetryMiddleware', 'OutputAgentState', 'PIIDetectionError', 'PIIMatch', 'PIIMiddleware', 'ProviderToolSearchMiddleware', 'RedactionRule', 'Runtime', 'ShellToolMiddleware', 'SummarizationMiddleware', 'TodoListMiddleware', 'ToolCallLimitMiddleware', 'ToolCallRequest', 'ToolErrorMiddleware', 'ToolRetryMiddleware', 'TracePolicy', 'TriggerClause', 'after_agent', 'after_model', 'before_agent', 'before_model', 'configure_trace_policy', 'dynamic_prompt', 'hook_config', 'omit_payload', 'wrap_model_call', 'wrap_tool_call']
```

질문에서 확인을 요청한 middleware 의 생성자 서명(출력 원문 발췌)은 다음과 같다.

```
HumanInTheLoopMiddleware.__init__ (self, interrupt_on: 'dict[str, bool | InterruptOnConfig]', *, description_prefix: 'str' = 'Tool execution requires approval') -> 'None'
ToolCallLimitMiddleware.__init__ (self, *, tool_name: 'str | None' = None, thread_limit: 'int | None' = None, run_limit: 'int | None' = None, exit_behavior: 'ExitBehavior' = 'continue') -> 'None'
ExitBehavior = typing.Literal['continue', 'error', 'end']
ModelCallLimitMiddleware.__init__ (self, *, thread_limit: 'int | None' = None, run_limit: 'int | None' = None, exit_behavior: "Literal['end', 'error']" = 'end') -> 'None'
TodoListMiddleware.__init__ (self, *, system_prompt: str = "## `write_todos` ...", tool_description: str = "...") -> None
SummarizationMiddleware.__init__ (self, model: str | BaseChatModel, *, trigger: tuple['fraction', float] | tuple['tokens', int] | tuple['messages', int] | TriggerClause | list[...] | None = None, keep: ... = ('messages', 20), token_counter: ... = count_tokens_approximately, summary_prompt: str = '...', trim_tokens_to_summarize: int | None = 4000, **deprecated_kwargs: Any) -> None
ContextEditingMiddleware.__init__ (self, *, edits: 'Iterable[ContextEdit] | None' = None, token_count_method: "Literal['approximate', 'model']" = 'approximate') -> 'None'
ModelRetryMiddleware.__init__ (self, *, max_retries: 'int' = 2, retry_on: 'RetryOn' = (<class 'Exception'>,), on_failure: 'OnFailure' = 'continue', backoff_factor: 'float' = 2.0, initial_delay: 'float' = 1.0, max_delay: 'float' = 60.0, jitter: 'bool' = True) -> 'None'
ToolRetryMiddleware.__init__ (self, *, max_retries: 'int' = 2, tools: 'list[BaseTool | str] | None' = None, retry_on: ..., on_failure: 'OnFailure' = 'continue', backoff_factor: 'float' = 2.0, initial_delay: 'float' = 1.0, max_delay: 'float' = 60.0, jitter: 'bool' = True) -> 'None'
ToolErrorMiddleware.__init__ (self, on_error: 'OnError | None' = None, *, aon_error: 'AOnError | None' = None, tools: 'list[BaseTool | str] | None' = None) -> 'None'
ModelFallbackMiddleware.__init__ (self, first_model: 'str | BaseChatModel', *additional_models: 'str | BaseChatModel') -> 'None'
LLMToolSelectorMiddleware.__init__ (self, *, model: ... = None, system_prompt: ..., max_tools: 'int | None' = None, always_include: 'list[str] | None' = None, max_retries: 'int' = 1, on_parsing_failure: 'OnParsingFailure' = 'error') -> 'None'
PIIMiddleware.__init__ (self, pii_type: "Literal['email', 'credit_card', 'ip', 'mac_address', 'url'] | str", *, strategy: "Literal['block', 'redact', 'mask', 'hash']" = 'redact', detector: ... = None, apply_to_input: 'bool' = True, apply_to_output: 'bool' = False, apply_to_tool_results: 'bool' = False) -> 'None'
```

참고로 `TodoListMiddleware` 서명은 첫 실행에서 Windows 콘솔 인코딩(cp949) 때문에 `UnicodeEncodeError` 가 났고, `PYTHONIOENCODING=utf-8` 로 다시 실행해 얻었다. 기능 부재가 아니라 출력 문제였다.

설치본 소스에서 확인한 한도 middleware 의 동작은 다음과 같다. 이 동작은 장기 thread 설계에 직접 영향을 준다.

- `ToolCallLimitMiddleware` 는 상태에 `thread_tool_call_count` 와 `run_tool_call_count` 를 둔다. `run_tool_call_count` 는 `UntrackedValue` 로 선언되어 run 마다 초기화된다. 반면 `thread_tool_call_count` 는 체크포인트에 저장되어 thread 수명 동안 계속 누적된다(`tool_call_limit.py` 49~50행).
- 따라서 매장당 하나의 thread 를 수개월 유지하는 설계에서 `thread_limit` 을 걸면, 일정 시점 이후 그 매장의 모든 도구 호출이 막힌다. 매니저 에이전트에는 `run_limit`(깨어남 1회당 한도)만 사용해야 한다. `ModelCallLimitMiddleware` 도 `thread_limit`·`run_limit` 의 구조가 같으므로 같은 판단이 적용된다.
- `ToolCallLimitMiddleware` 는 `tool_name` 으로 도구별 한도를 걸 수 있다. 예를 들어 직원 연락 도구만 run 당 1회로 제한할 수 있다. 다만 이 한도는 승인 절차를 대신하지 않는다.

### 3.3 Deep Agents 가 추가로 제공하는 middleware [설치본]

`deepagents.middleware` 출력 원문:

```
['AsyncSubAgent', 'AsyncSubAgentMiddleware', 'CompiledSubAgent', 'CriterionEval', 'CriterionFail', 'CriterionPass', 'DEEPAGENTS_DEFAULT_SUMMARY_PROMPT', 'FilesystemMiddleware', 'FilesystemPermission', 'GRADER_SYSTEM_PROMPT', 'GraderResponse', 'GraderVerdict', 'MemoryMiddleware', 'RUBRIC_GRADER_MESSAGE_SOURCE', 'RubricEvaluation', 'RubricMiddleware', 'RubricResult', 'RubricState', 'SkillsMiddleware', 'SubAgent', 'SubAgentMiddleware', 'SummarizationMiddleware', 'SummarizationToolMiddleware', 'async_subagents', 'create_summarization_tool_middleware', 'filesystem', 'memory', 'patch_tool_calls', 'rubric', 'skills', 'subagents', 'summarization']
```

```
AsyncSubAgentMiddleware.__init__ (self, *, async_subagents: list[AsyncSubAgent], system_prompt: str | None = None) -> None
MemoryMiddleware.__init__ (self, *, backend: 'BackendProtocol', sources: 'list[str]', add_cache_control: 'bool' = False, system_prompt: 'str | None' = '<agent_memory>...') -> 'None'
RubricMiddleware.__init__ (self, *, model: 'str | BaseChatModel', system_prompt: 'str | None' = None, tools: 'Sequence[BaseTool] | None' = None, max_iterations: 'int' = 3, on_evaluation: 'Callable[[RubricEvaluation], None] | None' = None) -> 'None'
```

- `MemoryMiddleware` 의 기본 프롬프트는 에이전트가 `edit_file` 로 기억 파일을 직접 고치도록 지시한다(출력 원문 중 "you can save new knowledge by calling the `edit_file` tool"). 이 동작은 레포의 'propose-only soft memory' 원칙과 맞지 않는다. 따라서 기본 프롬프트를 그대로 쓰면 안 되고, 기억 쓰기를 제안 도구로 바꾸거나 이 middleware 를 쓰지 않아야 한다.
- `SummarizationToolMiddleware` 는 에이전트가 직접 호출하는 `compact_conversation` 도구를 제공한다(`deepagents/middleware/summarization.py` 1~17행 docstring).
- `RubricMiddleware` 는 채점 모델로 결과를 평가하고 최대 `max_iterations` 회 다시 시도하게 하는 middleware 다.

## 4. 도구 실행 문맥 주입 방식

### 4.1 설치본에 있는 주입 수단 [설치본]

`r4_probe2.py` 출력 원문:

```
langchain.tools.__all__ = ['BaseTool', 'InjectedState', 'InjectedStore', 'InjectedToolArg', 'InjectedToolCallId', 'ToolException', 'ToolRuntime', 'tool']
ToolRuntime = <class 'langgraph.prebuilt.tool_node.ToolRuntime'> mro= ['ToolRuntime', '_DirectlyInjectedToolArg', 'Generic', 'object']
ToolRuntime fields = dict_keys(['state', 'context', 'config', 'stream_writer', 'tool_call_id', 'store', 'tools', 'execution_info', 'server_info'])
langgraph.runtime.Runtime fields = ['context', 'store', 'stream_writer', 'heartbeat', 'previous', 'execution_info', 'server_info', 'control']
ExecutionInfo = dict_keys(['checkpoint_id', 'checkpoint_ns', 'task_id', 'thread_id', 'run_id', 'node_attempt', 'node_first_attempt_time'])
ServerInfo = {'assistant_id': 'str', 'graph_id': 'str', 'user': 'BaseUser | None'}
ToolCallRequest fields = ['tool_call', 'tool', 'state', 'runtime']
ModelRequest fields = ['model', 'messages', 'system_message', 'tool_choice', 'tools', 'response_format', 'state', 'runtime', 'model_settings']
```

- `ToolRuntime` 이 설치본에 있다. 도구 함수에 `runtime: ToolRuntime[Context]` 인자를 두면 모델이 보는 도구 스키마에는 이 인자가 나타나지 않고, 실행 시점에 프레임워크가 값을 채운다. `runtime.context`(호출자가 넣은 실행 문맥), `runtime.state`(그래프 상태), `runtime.store`(장기 저장소), `runtime.tool_call_id`, `runtime.execution_info.thread_id`·`run_id` 를 읽을 수 있다.
- 구형 주입 표지 `InjectedState`, `InjectedStore`, `InjectedToolArg`, `InjectedToolCallId` 도 함께 남아 있다. 새 코드는 `ToolRuntime` 하나로 통일할 수 있다.
- middleware 쪽에서는 `ToolCallRequest.runtime` 과 `ModelRequest.runtime` 으로 같은 문맥을 읽는다. 따라서 매장 범위 인가 재검증을 도구 본문이 아니라 `wrap_tool_call` middleware 한 곳에 둘 수 있다.

### 4.2 공식 문서 [문서]

- 공식 문서는 `@dataclass class UserContext`, `create_agent(..., context_schema=UserContext)`, `agent.invoke(..., context=UserContext(user_id=...))`, 도구 안에서 `runtime.context.user_id` 를 읽는 예시를 제시한다(https://docs.langchain.com/oss/python/langchain/tools).
- 같은 방식으로 `runtime.store` 를 통해 장기 저장소를 읽고 쓰는 예시가 있다(https://docs.langchain.com/oss/python/langchain/long-term-memory, https://docs.langchain.com/oss/python/langchain/context-engineering).

### 4.3 장기 thread 에서 주의할 점 [설치본]

- `context` 는 체크포인트에 저장되지 않는다. 설치본 `langgraph/pregel/main.py` 2872~2882행은 `invoke`·`stream` 이 호출될 때마다 인자로 받은 `context` 로 `Runtime` 을 새로 만들어 `config` 에 넣는다. 따라서 HITL 승인 뒤 `Command(resume=...)` 로 재개할 때에도 호출자가 `context=StoreOsContext(...)` 를 다시 넘겨야 한다. 넘기지 않으면 재개된 도구 실행에서 매장 범위가 비게 된다.
- 레포에는 이미 `StoreOsContext(store_id, actor)` 가 있고, docstring 은 "이 값은 **호출자가 코드로** 넣는다. 모델이 채우는 값이 아니다" 라고 적고 있다(`src/infrastructure/agents/context.py` 1~27행). 즉 실행 문맥 주입의 기반은 이미 레포에 있으며, 새로 필요한 것은 '깨어남 원인'(예약 시각, 사건 ID) 같은 필드 추가와 재개 경로에서의 재주입이다.

## 5. HITL interrupt 와 resume

### 5.1 설치본의 형식 [설치본]

`r4_probe2.py` 출력 원문:

```
InterruptOnConfig: {'allowed_decisions': 'list[DecisionType]', 'description': 'NotRequired[str | _DescriptionFactory]', 'args_schema': 'NotRequired[dict[str, Any]]', 'when': 'NotRequired[Callable[[ToolCallRequest], bool]]'}
HITLRequest: {'action_requests': 'list[ActionRequest]', 'review_configs': 'list[ReviewConfig]'}
HITLResponse: {'decisions': 'list[Decision]'}
ActionRequest: {'name': 'str', 'args': 'dict[str, Any]', 'description': 'NotRequired[str]'}
ReviewConfig: {'action_name': 'str', 'allowed_decisions': 'list[DecisionType]', 'args_schema': 'NotRequired[dict[str, Any]]'}
ApproveDecision: {'type': "Literal['approve']"}
EditDecision: {'type': "Literal['edit']", 'edited_action': 'Action'}
RejectDecision: {'type': "Literal['reject']", 'message': 'NotRequired[str]'}
RespondDecision: {'type': "Literal['respond']", 'message': 'str'}
Action: {'name': 'str', 'args': 'dict[str, Any]'}
DecisionType: typing.Literal['approve', 'edit', 'reject', 'respond']
langgraph.types.interrupt (value: 'Any') -> 'Any'
langgraph.types.Command (*, graph: 'str | None' = None, update: 'Any | None' = None, resume: 'dict[str, Any] | Any | None' = None, goto: 'Send | Sequence[Send | N] | N' = ()) -> None
Interrupt fields = ['value', 'id']
```

설치본 소스(`langchain/agents/middleware/human_in_the_loop.py`)에서 확인한 동작은 다음과 같다.

- `HumanInTheLoopMiddleware` 는 `after_model` hook 에서 동작한다(399행). 즉 모델이 도구 호출을 만든 뒤, 도구가 실행되기 전에 멈춘다.
- 멈출 때 `interrupt(hitl_request)` 를 호출하고, 재개 값에서 `["decisions"]` 를 꺼낸다(450행). 따라서 재개 값의 형식은 `{"decisions": [...]}` 이다.
- 결정 수가 멈춘 도구 호출 수와 다르면 `ValueError` 를 낸다(452~458행). 허용되지 않은 결정 유형도 `ValueError` 를 낸다(321~364행).
- `interrupt_on` 값이 `True` 이면 4가지 결정(approve, edit, reject, respond)을 모두 허용한다(262행). `allowed_decisions` 가 비어 있으면 생성 시점에 `ValueError` 를 낸다(264~274행).
- `InterruptOnConfig.when` 은 `ToolCallRequest -> bool` 함수다. 따라서 '특정 조건에서만 승인 요구'를 코드로 표현할 수 있다. 예를 들어 직원 연락 도구는 항상 승인을 받고, 내부 기록 도구는 승인 없이 실행하도록 나눌 수 있다.

### 5.2 공식 문서 [문서]

- 재개는 같은 `thread_id` 로 `agent.invoke(Command(resume={"decisions": [{"type": "approve"}, {"type": "edit", "edited_action": {"name": ..., "args": {...}}}, {"type": "reject", "message": "..."}]}), config=config)` 형식으로 한다. 결정은 interrupt 요청의 action 순서와 같은 순서여야 한다(https://docs.langchain.com/oss/python/langchain/human-in-the-loop).
- 여러 interrupt 가 동시에 있으면 `Command(resume={interrupt_id: {"decisions": [...]}})` 처럼 interrupt ID 별로 재개 값을 넘긴다(https://docs.langchain.com/oss/python/langchain/multi-agent/subagents-personal-assistant).
- Deep Agents 문서는 `reject` 를 행동 거부에, `respond` 를 사람이 도구 역할을 대신할 때(예: `ask_user` 에 답할 때) 쓰라고 안내한다(https://docs.langchain.com/oss/python/deepagents/human-in-the-loop).
- 문서는 interrupt 를 쓰려면 checkpointer 와 thread ID 가 필요하다고 명시한다(https://docs.langchain.com/oss/javascript/langchain/guardrails).

### 5.3 장기 thread 에서 주의할 점 [설치본]

- `create_deep_agent` 의 기본 middleware 인 `PatchToolCallsMiddleware` 는 `before_agent` 에서, 응답(ToolMessage)이 없는 도구 호출을 찾아 "was cancelled - another message came in before it could be completed." 라는 ToolMessage 를 붙인다(`deepagents/middleware/patch_tool_calls.py` 14~45행).
- 따라서 매장 thread 가 직원 연락 승인을 기다리는 동안 새 자료 사건으로 같은 thread 를 `Command(resume)` 가 아닌 새 입력으로 깨우면, 승인 대기 중이던 도구 호출은 '취소됨'으로 기록된다. 사람이 나중에 승인해도 그 도구 호출은 재개되지 않는다.
- 즉 설치본은 '승인 대기 중인 thread 에 새 사건이 들어오는 경우'를 처리하는 정책을 제공하지 않는다. 깨우는 쪽(스케줄러·사건 처리기)이 thread 의 대기 상태(`get_state(config).interrupts` 또는 `tasks`. 설치본 출력 `StateSnapshot fields = ('values', 'next', 'config', 'metadata', 'created_at', 'parent_config', 'tasks', 'interrupts')`)를 먼저 확인하고, 사건을 보류하거나, 승인 대기를 graph interrupt 가 아닌 레포의 승인 outbox 레코드로 옮기는 설계 결정이 필요하다.

## 6. 지속 상태: checkpointer, store, 장기 thread 관리

### 6.1 Checkpointer [설치본]

`r4_probe2.py`·`r4_probe3.py` 출력 원문:

```
PostgresSaver.__init__ (self, conn: '_internal.Conn', pipe: 'Pipeline | None' = None, serde: 'SerializerProtocol | None' = None) -> 'None'
PostgresSaver.from_conn_string (conn_string: 'str', *, pipeline: 'bool' = False) -> 'Iterator[PostgresSaver]'
PostgresSaver public = ['INSERT_CHECKPOINT_WRITES_SQL', 'MIGRATIONS', 'SELECT_PENDING_SENDS_SQL', 'SELECT_SQL', 'UPSERT_CHECKPOINTS_SQL', 'UPSERT_CHECKPOINT_BLOBS_SQL', 'UPSERT_CHECKPOINT_WRITES_SQL', 'acopy_thread', 'adelete_for_runs', 'adelete_thread', 'aget', 'aget_delta_channel_history', 'aget_tuple', 'alist', 'aprune', 'aput', 'aput_writes', 'config_specs', 'copy_thread', 'delete_for_runs', 'delete_thread', 'from_conn_string', 'get', 'get_delta_channel_history', 'get_next_version', 'get_tuple', 'list', 'prune', 'put', 'put_writes', 'serde', 'setup', 'with_allowlist']
AsyncPostgresSaver present
PostgresSaver.prune (self, thread_ids: 'Sequence[str]', *, strategy: 'str' = 'keep_latest') -> 'None'
PostgresSaver.delete_for_runs (self, run_ids: 'Sequence[str]') -> 'None'
PostgresSaver.copy_thread (self, source_thread_id: 'str', target_thread_id: 'str') -> 'None'
PostgresSaver.delete_thread (self, thread_id: 'str') -> 'None'
```

- 동기·비동기 Postgres checkpointer 가 모두 설치되어 있다. 레포는 이미 `src/infrastructure/runtime/checkpointer.py` 에서 `PostgresSaver` 를 조립하고 RLS 를 설치한다(같은 파일 4·84·93행).
- 장기 thread 관리를 위한 `prune(thread_ids, strategy='keep_latest')`, `delete_thread`, `copy_thread`, `delete_for_runs` 가 설치본 `PostgresSaver` 에 있다. 따라서 '최신 체크포인트만 남기고 과거 체크포인트를 지우는 작업'은 라이브러리 함수로 할 수 있다. 다만 이 함수를 주기적으로 부르는 sweeper 는 없다. 문서의 TTL·sweep 기능(`checkpointer.ttl`, `sweep_interval_minutes`)은 `langgraph.json` 으로 설정하는 Agent Server 기능이다(https://docs.langchain.com/langsmith/configure-ttl). 자체 호스팅에서는 직접 주기 작업을 만들어야 한다.
- `CompiledStateGraph` 에 `get_state`, `update_state`, `get_state_history`, `bulk_update_state` 가 있다(`r4_probe2.py` 출력). 운영자가 thread 상태를 조회하거나 고칠 수 있다.
- `invoke`·`ainvoke` 는 `durability: Literal['sync', 'async', 'exit']` 와 `control: RunControl` 인자를 받는다. `RunControl` 은 `request_drain`, `drain_requested`, `drain_reason` 을 가진다(`r4_probe3.py` 출력). 서버 종료 시 실행 중인 run 을 협조적으로 멈추는 데 쓸 수 있다.
- 노드 시간 제한 `TimeoutPolicy(run_timeout, idle_timeout, refresh_on)` 이 설치본에 있다(`langgraph/types.py` 452~481행). 다만 `create_agent` 서명에는 노드별 timeout 인자가 없으므로, 에이전트 전체 run 의 시간 상한은 호출자 쪽(`asyncio.wait_for` 등)에서 거는 것이 현실적이다. 이 마지막 판단은 서명에서 추론한 것이며 실행으로 확인하지 않았다.

### 6.2 Store [설치본]

```
PostgresStore.__init__ (self, conn: '_pg_internal.Conn', *, pipe: 'Pipeline | None' = None, deserializer: ... = None, index: 'PostgresIndexConfig | None' = None, ttl: 'TTLConfig | None' = None) -> 'None'
PostgresStore.from_conn_string (conn_string: 'str', *, pipeline: 'bool' = False, pool_config: 'PoolConfig | None' = None, index: 'PostgresIndexConfig | None' = None, ttl: 'TTLConfig | None' = None) -> 'Iterator[PostgresStore]'
PostgresStore public = [..., 'search', 'setup', 'start_ttl_sweeper', 'stop_ttl_sweeper', 'supports_pipeline', 'supports_ttl', 'sweep_ttl', 'ttl_config']
AsyncPostgresStore present
BaseStore.put (self, namespace: 'tuple[str, ...]', key: 'str', value: 'dict[str, Any]', index: 'Literal[False] | list[str] | None' = None, *, ttl: 'float | None | NotProvided' = NOT_GIVEN) -> 'None'
BaseStore.search (self, namespace_prefix: 'tuple[str, ...]', /, *, query: 'str | None' = None, filter: 'dict[str, Any] | None' = None, limit: 'int' = 10, offset: 'int' = 0, refresh_ttl: 'bool | None' = None) -> 'list[SearchItem]'
```

- `PostgresStore` 는 namespace 튜플(예: `("store", store_id, "memory")`) 단위로 키·값을 저장하고, `index` 설정 시 벡터 검색을, `ttl` 설정 시 `start_ttl_sweeper` 로 자체 만료 처리를 제공한다. 즉 store 쪽 TTL sweeper 는 라이브러리 안에 있다. 반면 checkpointer 쪽에는 같은 sweeper 가 없다(6.1).

### 6.3 장기 thread 의 메시지 누적 관리 [설치본·문서]

두 가지 요약 middleware 가 설치되어 있고, 상태를 다루는 방식이 다르다.

- LangChain `SummarizationMiddleware` 는 `before_model` 에서 기준을 넘으면 `RemoveMessage(id=REMOVE_ALL_MESSAGES)` 로 상태의 메시지를 요약본과 최근 메시지로 교체한다(`langchain/agents/middleware/summarization.py` 398~432행). 문서도 "permanently replaces older messages with a summary in State" 라고 적는다(https://docs.langchain.com/oss/javascript/langchain/context-engineering). `trigger` 기본값은 `None` 이고, 이 경우 `_should_summarize` 가 바로 `False` 를 반환하므로 요약이 일어나지 않는다(같은 파일 617~620행). 또한 `("fraction", x)` 조건은 모델 profile 의 `max_input_tokens` 가 없으면 성립하지 않는다(같은 파일 640~644행). 따라서 이 middleware 를 쓸 때는 `trigger` 를 반드시 명시하고, 사용하는 모델에 profile 이 없으면 `tokens` 조건을 써야 한다.
- Deep Agents `SummarizationMiddleware` 는 `wrap_model_call` 에서 모델에 보내는 요청만 줄인다. 소스 docstring 은 "this does NOT modify the LangGraph state" 라고 적고, `_summarization_event`(cutoff 위치, 요약 메시지, 파일 경로)만 상태에 남긴다(`deepagents/middleware/summarization.py` 1324~1453행). 잘라낸 원문은 backend 의 `/conversation_history/{thread_id}.md` 에 추가 기록한다(같은 파일 44행).
- Deep Agents 기본값은 모델 profile 에 `max_input_tokens` 가 있으면 `trigger=("fraction", 0.85)`, `keep=("fraction", 0.10)` 이고, 없으면 `trigger=("tokens", 170000)`, `keep=("messages", 6)` 이다(같은 파일 249~286행).
- 따라서 Deep Agents 경로에서는 모델 입력은 제한되지만 체크포인트의 `messages` 는 계속 늘어난다. `DeepAgentState` 의 `DeltaChannel(snapshot_frequency=50)` 이 체크포인트 저장량 증가를 O(N²) 에서 O(N) 으로 줄이지만(`graph.py` 70~73행), 0으로 만들지는 않는다. 매장당 thread 1개를 수개월 유지하면 체크포인트와 `/conversation_history/*.md` 가 모두 선형으로 늘어나므로, 6.1의 `prune` 이나 thread 교체(기간별 thread 분리) 정책이 필요하다.
- 요약 결과는 원문 기록 파일 경로를 담는다. `StateBackend` 의 docstring 은 "Backend that stores files in agent state (ephemeral)", "State is automatically checkpointed after each agent step" 이라고 적는다. 따라서 backend 가 `StateBackend` 이면 이 기록 파일도 체크포인트 상태에 쌓인다. 영속 backend(`StoreBackend` 또는 `CompositeBackend`)로 보내는 경로 지정이 필요하다. 설치본 `deepagents.backends` 에 `StoreBackend`, `CompositeBackend`, `StateBackend`, `FilesystemBackend` 가 있다(`r4_probe3.py` 출력).

## 7. 예약·백그라운드 실행: 자체 호스팅에서 쓸 수 있는 것과 Platform 전용인 것

### 7.1 설치본에 있는 것과 없는 것 [설치본]

- 설치본에 예약 실행 엔진이 없다. 1절에서 확인한 대로 `langgraph-api`, `langgraph-runtime-inmem`, `langgraph-cli` 가 없고, `apscheduler`, `celery`, `arq` 도 없다(`find_spec` 결과 모두 `False`). `langgraph.types` 의 공개 이름 목록에도 타이머나 '지정 시각까지 대기' 같은 기본 요소가 없다(`r4_probe2.py` 출력의 `langgraph.types names`).
- 설치된 `langgraph-sdk` 0.4.2 에는 cron 클라이언트가 있다. 출력 원문:

```
CronClient methods = ['count', 'create', 'create_for_thread', 'delete', 'search', 'update']
CronClient.create_for_thread (self, thread_id: 'str', assistant_id: 'str', *, schedule: 'str', input: 'Input | None' = None, metadata: ... = None, config: ... = None, context: 'Context | None' = None, checkpoint_during: ... = None, interrupt_before: ... = None, interrupt_after: ... = None, webhook: 'str | None' = None, multitask_strategy: 'str | None' = None, end_time: 'datetime | None' = None, enabled: 'bool | None' = None, timezone: 'str | tzinfo | None' = None, stream_mode: ... = None, stream_subgraphs: ... = None, stream_resumable: ... = None, durability: 'Durability | None' = None, headers: ... = None, params: ... = None) -> 'Run'
```

  그러나 이 클래스는 원격 서버의 HTTP API 를 부르는 클라이언트일 뿐이다. `get_client(url=None)` 은 `langgraph_api.server` 를 in-process 로 import 하려 시도하고, 실패하면 연결 대상이 없는 ASGI transport 를 둔다(`langgraph_sdk/_async/client.py` 109~126행). 이 환경에는 `langgraph_api` 가 없으므로, cron 을 실제로 실행할 서버가 없다.
- Deep Agents async subagent 도 같은 조건을 가진다. `AsyncSubAgentMiddleware` 모듈 docstring 은 "Async subagents use the LangGraph SDK to launch background runs on remote Agent Protocol servers" 라고 적는다(`r4_probe3.py` 출력). 도구 `start_async_task` 는 내부에서 `client.threads.create()` 와 `client.runs.create(thread_id=..., assistant_id=spec["graph_id"])` 를 호출한다(`deepagents/middleware/async_subagents.py` 256~259행). `url` 을 생략한 동기 호출은 `ValueError("... ASGI transport (url=None) requires async invocation.")` 을 낸다(같은 파일 207~209행). 따라서 Agent Protocol 서버 없이는 async subagent 를 쓸 수 없다.
- 레포 `src/` 에는 `AsyncSubAgent` 와 `crons` 사용처가 0건이다(`grep -rl` 집계 결과).

### 7.2 공식 문서가 말하는 범위 [문서]

- cron 은 Agent Server API 기능이다. `POST /threads/{thread_id}/runs/crons` 는 thread 에 묶인 cron 을 만들고, `multitask_strategy`(`reject`, `interrupt`, `rollback`, `enqueue`, 기본 `enqueue`)와 IANA `timezone`(기본 UTC)을 받는다(https://docs.langchain.com/langsmith/agent-server-api/crons). 문서는 "LangSmith Deployment supports cron jobs" 라고 적고, 같은 input 을 매번 보낸다고 설명한다(https://docs.langchain.com/langsmith/cron-jobs).
- LangChain 의 ambient agent 설명도 "Many ambient agents run on a schedule to check for new events. LangGraph Platform comes with built in cron jobs." 라고 적는다(https://www.langchain.com/blog/introducing-ambient-agents). 같은 글은 사람 개입 유형을 notify(알림만), question(질문해 막힌 곳을 해소), review(실행 전 검토)의 3가지로 나눈다.
- Agent Server 를 직접 운영하는 standalone 방식은 PostgreSQL, Redis 와 함께 `LANGSMITH_API_KEY` 와 `LANGGRAPH_CLOUD_LICENSE_KEY`(LangSmith license key)를 전제 조건으로 둔다(https://docs.langchain.com/langsmith/deploy-standalone-server). 배포 개요는 "Bring your own PostgreSQL, Redis, and LangSmith license" 라고 적는다(https://docs.langchain.com/langsmith/deployment). 자체 호스팅 LangSmith Deployment(control plane 포함)는 Enterprise plan 이 필요하다고 명시한다(https://docs.langchain.com/langsmith/deploy-to-self-hosted-overview). standalone 의 정확한 요금제 조건은 확인하지 못했다.
- `langgraph dev` 는 개발용 서버이며 운영 용도가 아니다. 상태를 로컬 디렉터리에 저장하고, LangSmith API key 가 필요하다(https://docs.langchain.com/langsmith/local-server).
- thread·checkpoint TTL 과 sweep 도 `langgraph.json` 의 `checkpointer.ttl` 로 설정하는 Agent Server 기능이다(https://docs.langchain.com/langsmith/configure-ttl).

### 7.3 구분 정리

| 기능 | 판정 | 근거 |
|---|---|---|
| 그래프 실행, interrupt·resume, Postgres checkpointer, Postgres store | 설치본에 있음, 자체 호스팅 가능 | 2·5·6절 출력 |
| checkpointer `prune`·`delete_thread` 함수 | 설치본에 있음, 주기 실행은 직접 구현 | 6.1절 출력 |
| store TTL sweeper(`start_ttl_sweeper`) | 설치본에 있음 | 6.2절 출력 |
| cron(thread cron, stateless cron) | 문서에만 있음, Agent Server 필요 | 7.1·7.2절 |
| background run, 동시 입력 처리 정책(`multitask_strategy`) | 문서에만 있음, Agent Server 필요 | 7.2절 |
| async subagent | 설치본에 middleware 는 있으나 Agent Protocol 서버가 없어 실행 불가 | 7.1절 |
| checkpointer TTL·sweep 설정 | 문서에만 있음, Agent Server 필요 | 7.2절 |
| 프로세스 내 스케줄러 라이브러리(apscheduler 등) | 없음 | 1절 `find_spec` |

## 8. 설계 시사점: 매니저 에이전트에 쓸 수 있는 것, 직접 만들어야 하는 것

이 절은 1~7절의 확인 결과에서 끌어낸 판단이다. 실행으로 검증한 내용이 아니다.

### 8.1 설치본을 그대로 쓸 수 있는 것

- **에이전트 루프와 도구 호출**: `create_agent` 또는 `create_deep_agent` 를 쓴다. 레포는 이미 `create_deep_agent` 를 쓰고 있다(2.2절). 구조화 출력은 `response_format=ToolStrategy(...)` 로 레포 규약을 지킬 수 있다(2.1절 서명).
- **매장 단위 지속 thread**: `PostgresSaver`(레포에 이미 RLS 포함 조립이 있음)와 `thread_id` 로 매장별 thread 를 유지할 수 있다(6.1절).
- **매장 범위 문맥**: `context_schema=StoreOsContext` 와 `ToolRuntime.context`, middleware 의 `ToolCallRequest.runtime` 으로 매장 ID 와 행위자를 도구에 넣을 수 있다(4절). 다만 재개(`Command(resume)`) 때도 `context` 를 다시 넘겨야 한다(4.3절).
- **직원 연락 전 사람 승인**: `interrupt_on={"직원연락도구": {"allowed_decisions": ["approve", "edit", "reject"]}}` 와 `Command(resume={"decisions": [...]})` 로 구현할 수 있다. `when` 조건으로 승인 대상을 좁힐 수 있다(5절).
- **실행 1회당 비용 상한**: `ModelCallLimitMiddleware(run_limit=...)`, `ToolCallLimitMiddleware(run_limit=..., tool_name=...)` 를 쓴다(3.2절). `create_deep_agent` 는 `recursion_limit` 을 9,999 로 두므로 이 한도는 필수다(2.2절).
- **도구 실행 감싸기**: 인가 재검증, 감사 기록, outbox 기록은 `wrap_tool_call`·`awrap_tool_call` 로, 모델 예산·privacy 점검은 `wrap_model_call` 로 넣을 수 있다(3.1절).
- **재시도·대체 모델**: `ModelRetryMiddleware`, `ToolRetryMiddleware`, `ModelFallbackMiddleware`, `ToolErrorMiddleware` 가 설치본에 있다(3.2절).
- **장기 기억 저장소**: `PostgresStore` 의 namespace·검색·TTL 을 쓸 수 있다(6.2절). 다만 Deep Agents `MemoryMiddleware` 의 기본 프롬프트는 에이전트가 기억 파일을 직접 고치게 하므로, 레포의 propose-only 원칙에 맞게 바꾸어야 한다(3.3절).
- **thread 정리 함수**: `PostgresSaver.prune(..., strategy="keep_latest")`, `delete_thread`, `copy_thread` 를 쓸 수 있다(6.1절).

### 8.2 직접 만들어야 하는 것

- **예약 실행기(waker)**: 설치본에도 레포 의존성에도 cron·지연 실행 엔진이 없다(7.1절). Agent Server cron 은 LangSmith license 가 필요한 서버 기능이다(7.2절). 따라서 자체 호스팅을 유지하려면 '다음 확인 시각'을 Postgres 테이블에 기록하고, 주기 작업(예: 기존 `/tick` 경로나 별도 worker)이 기한이 된 매장 thread 를 깨우는 구조를 만들어야 한다. 에이전트가 쓰는 `schedule_next_check` 같은 도구는 이 테이블에 쓰기만 하는 도구로 만들 수 있다.
- **사건 기반 깨우기와 동시 실행 제어**: 같은 매장 thread 에 예약 깨우기와 새 자료 사건이 겹칠 때의 정책(`enqueue`·`reject` 등)은 Agent Server 의 `multitask_strategy` 에만 있다(7.2절). 자체 호스팅에서는 매장 thread 단위 잠금(예: Postgres advisory lock)과 사건 대기열을 직접 만들어야 한다.
- **승인 대기 중 새 사건 처리 정책**: 승인 대기 thread 에 새 입력을 넣으면 Deep Agents `PatchToolCallsMiddleware` 가 대기 중인 도구 호출을 '취소됨'으로 기록한다(5.3절). 따라서 (a) 깨우기 전에 `get_state().interrupts` 를 확인해 사건을 보류하거나, (b) 승인 대기를 graph interrupt 대신 레포의 승인 outbox 레코드로 두고 에이전트 run 은 '제안 기록 후 종료'로 끝내는 방식 중 하나를 골라야 한다. (b)는 thread 를 묶어 두지 않으므로 장기 자율 에이전트와 더 잘 맞는다는 것이 이 보고서의 판단이다.
- **장기 thread 수명 관리**: 메시지 요약은 middleware 로 해결되지만, 체크포인트와 요약 원문 기록은 계속 늘어난다(6.3절). 주기적 `prune` 실행, 또는 기간 단위로 thread 를 바꾸고(예: 매장·월 단위) 이전 기간의 요지를 store 에 옮기는 정책을 만들어야 한다. Agent Server 의 TTL·sweep 은 쓸 수 없다(7.2절).
- **thread 누적 한도 회피**: `thread_limit` 은 thread 수명 동안 누적되므로, 장기 thread 에서는 쓰지 않거나 별도 기간 예산(일·주 단위)을 레포 쪽 예산 포트로 구현해야 한다(3.2절).
- **async subagent 대체**: Agent Protocol 서버가 없으므로 `AsyncSubAgent` 는 쓸 수 없다(7.1절). 긴 조사 작업이 필요하면 레포에 이미 있는 MON-03 async dossier 경로처럼 레포 자체 작업 큐로 백그라운드 실행을 맡기고, 결과를 다음 깨어남의 입력으로 넣어야 한다.
- **관측**: 레포 규약상 Langfuse 하나로 관측한다. `deepagents` 는 `metadata.ls_integration` 등 LangSmith 용 메타데이터를 붙이지만(`graph.py` 935~943행), Langfuse 연결은 레포의 기존 callback 경로를 그대로 써야 한다. 이 항목은 이번 조사 범위 밖이므로 Langfuse 연결 방식은 확인하지 않았다.

### 8.3 요약

설치본은 '깨어난 뒤 한 번의 실행'에 필요한 부품(에이전트 루프, 도구 문맥 주입, HITL interrupt·resume, 실행당 한도, Postgres 체크포인트·저장소, 메시지 요약)을 모두 제공한다. 반면 '언제, 무엇 때문에 깨어나는가'와 '깨어남끼리 겹치거나 승인을 기다릴 때 어떻게 하는가'는 Agent Server(LangSmith license 필요) 기능이거나 아예 제공되지 않는다. 따라서 매니저 에이전트의 자율성 부분(예약 테이블, 깨우기 worker, 매장 thread 잠금과 사건 대기열, 승인 대기와 사건의 관계, thread 수명 정책)은 레포가 직접 만들어야 한다.
