# Phase 4 사전 조사: 4.2, 4.7, 4.12와 하위 에이전트

조사일 2026-10-08, 브랜치 `codex/plan70-agent-manager`, HEAD `3c74f1bd`. 읽기 전용으로 조사했고, 설치본 확인용으로 `uv run --frozen --no-sync python`으로 짧은 프로브 스크립트만 실행했습니다(프로브는 스크래치패드 `plan70/probe_*.py`에 있고 레포 파일은 바꾸지 않았습니다). 설치본은 `deepagents==0.7.5`, `langchain` 1.3.15입니다. 표기: '확인'은 소스를 직접 읽었거나 실행해서 본 것, '추정'은 읽지 못했거나 추론한 것입니다.

## 요약

| 항목 | 현재 상태(한 줄) | 수정 위치(파일) | PG 필요 | 결정 필요 |
|---|---|---|---|---|
| 4.2 GP 부재 시험 | patrol과 concierge 조립에 general-purpose(GP)가 지금 실제로 들어 있습니다(실측). 그런데 GP를 재는 시험은 레포에 없습니다. dossier와 매니저 intake는 `create_agent`라 GP가 생기지 않습니다 | 신규 `test/unit/agents/test_no_general_purpose_subagent.py`, 신규 공용 `test/support/agent_graph_probe.py` | 아니오 | 아니오(4.7의 방식에 종속) |
| 4.7 GP 끄기 | `HarnessProfile`, `GeneralPurposeSubagentProfile`, `register_harness_profile`이 설치본에 모두 있습니다. 다만 프로필은 모델 키로 조회되므로 등록 키가 실제 모델과 맞아야 합니다 | `src/infrastructure/agents/apps.py`(`create_deep_agent` 호출 2곳을 단일 조립 함수로 모음) | 아니오(품질 게이트에서 기존 PG 시험 3개 파일 재실행) | 예(등록 키 방식, 조립 시점 fail-closed 검증) |
| 4.12 하위 에이전트 상속 | 운영의 `analyst`는 `middleware`가 없어 TenantScope와 ModelCallBudget을 상속하지 못합니다(실측). `searcher`는 검색 3종 미들웨어만 받습니다. 상속을 재는 시험이 없습니다 | `subagent_authority.py`, `subagents/analyst.py`, `subagents/searcher.py`, `composition/runtime.py::build_agent_subagents`, `apps.py`, 신규 시험 | 아니오 | 예(analyst, searcher를 Phase 4에서 고칠지, 한도 값, 등록부 연동 순서) |

## 먼저 읽을 핵심 발견

1. GP는 HEAD에서 실제로 켜져 있습니다. 설치본에서 `create_deep_agent`로 만든 그래프의 `task` 도구 설명에 `general-purpose`가 나오고, 하위 에이전트를 하나 넘겨도 GP는 그대로 남습니다(프로브 `probe_profile2.py`).
2. GP는 부모 도구를 모두 받고 부모 middleware는 받지 않습니다. 부모 `middleware=`에 넣은 TenantScope, ReviewGate, `HumanInTheLoopMiddleware`는 GP 스택에 들어가지 않습니다(`graph.py:777`, 실측 S1, S4). 따라서 patrol에서는 `emit_signal`(R2)과 `retrieve_*`가, concierge에서는 `agent_execute`까지 매장 범위와 검토 없이 GP에 열려 있습니다. `emit_signal`은 모델이 `case_id`와 `store_id`를 직접 채우면 `ReviewGate`를 거치지 않고 `notifier.send`까지 갑니다(소스 확인: `signal.py:77-88`, `emit_signal.py:41-53`, 실행은 하지 않음). `agent_execute`는 `ApprovalBoundExecutor`가 `store_id`를 버리고 승인 행만 만드는 접합부라(`executor_seam.py:84-123`) 직접 외부 효과는 없고, 영향은 인터럽트 없이 승인 행이 생기는 데까지입니다.
3. 이름 있는 하위 에이전트도 같은 문제를 가집니다. 부모 middleware는 이름 있는 하위 에이전트에도 상속되지 않습니다(실측 S2). 운영 `analyst`가 바로 이 상태입니다. `middleware=[TenantScopeMiddleware(...)]`를 하위 에이전트 spec에 직접 넣으면 부모의 `context`가 전달되어 매장 ID가 덮어써집니다(실측 S3).
4. concierge의 HITL은 `middleware=`로 넣은 인스턴스(`apps.py:131-134`)라 하위 에이전트에 상속되지 않습니다. 반면 `create_deep_agent(interrupt_on=...)` 인자는 `SubAgent`와 GP에 상속됩니다(실측 S5). 이 차이는 GP를 끄고 하위 에이전트 도구를 명시하면 현재는 도달 경로가 없지만, 방어 심층화 후보입니다.
5. 하위 에이전트 루프는 부모 `invoke`의 `recursion_limit`을 따르지 않습니다. 하위 에이전트 그래프는 `create_agent`가 거는 `recursion_limit` 9_999(`langchain/agents/factory.py:1831`)를 씁니다. 부모 한도 6에서 하위 에이전트 도구 호출 30회, 한도 60에서 400회가 모두 정상 완료됐습니다. 하위 에이전트에 `ModelCallBudget`이 없으면 호출 수를 끊는 장치가 없습니다.
6. 이 레포에서 `create_deep_agent`를 부르는 `src` 파일은 `src/infrastructure/agents/apps.py` 하나입니다(호출 2곳). MON-03 dossier(`dossier_graph_seam.py:225,243`)와 매니저 intake(`manager_intelligence.py:17,230`)는 langchain `create_agent`를 쓰므로 `task` 도구와 GP가 없습니다.

## A. 설치본 `deepagents==0.7.5` 소스 확인

### A.1 GP가 언제 추가되는가

- `create_deep_agent`가 먼저 호출자 하위 에이전트를 처리하고(`graph.py:645-743`), 그다음 GP를 넣을지 정합니다(`graph.py:750-751`). 조건은 `gp_profile.enabled is not False` 이고 `name == "general-purpose"`인 spec이 호출자 목록에 없는 경우입니다. 둘 중 하나라도 어긋나면 GP를 넣지 않습니다.
- 넣을 때는 목록 맨 앞에 삽입합니다(`graph.py:814`). 동기 하위 에이전트가 하나도 없으면 `SubAgentMiddleware`와 `task` 도구 자체가 만들어지지 않습니다(`graph.py:828`, 실측: GP 비활성 + 하위 에이전트 없음이면 `task` 도구가 없음).
- 호출자가 이름이 `general-purpose`인 spec을 넘기면 기본 GP를 덮어씁니다(`graph.py:751`, 실측으로 확인). 이것은 GP를 끄는 방법이 아니라 GP를 대체하는 방법입니다.

### A.2 GP와 이름 있는 `SubAgent`가 부모에게서 받는 것

| 항목 | GP(`graph.py:750-814`) | 이름 있는 선언형 `SubAgent`(`graph.py:645-743`) |
|---|---|---|
| tools | 부모 `tools`를 전부 받음(`graph.py:793`). 도구 설명 덮어쓰기만 적용 | spec에 `tools` 키가 있으면 그것만, 키가 없으면 부모 `tools` 전부(`graph.py:728`, 실측 S6) |
| middleware | 기본 스택(Filesystem, Summarization, PatchToolCalls, Skills, 프로필 extra, 프롬프트 캐싱)에 더해, 부모 `middleware=` 중 `.name`이 기본 스택 슬롯과 같은 것만 상속(`graph.py:775-778`). TenantScope, ReviewGate, HITL, ModelCallBudget은 상속되지 않음 | 같은 기본 스택 + `spec["middleware"]`만(`graph.py:667-709`). 부모 `middleware=`는 상속되지 않음(실측 S2, spy 프로브) |
| interrupt_on | 부모 `interrupt_on` 인자와 permissions 파생분(`graph.py:807-812`). 부모가 `middleware=`로 넣은 HITL은 해당 없음 | `spec.get("interrupt_on", 부모 interrupt_on)`(`graph.py:720-724`) |
| permissions | 부모 `permissions`(`graph.py:756`) | spec에 `permissions`가 있으면 부모 규칙을 통째로 대체, 없으면 부모 것(`graph.py:664`) |
| model | 부모 model | spec의 `model` 또는 부모 model(`graph.py:657`) |
| 기타 | `create_agent_kwargs`에 checkpointer와 store가 없음(`subagents.py:375-381`). 기존 시험 `test_subagent_authority.py`가 이 사실을 고정함 | 같음. `SubAgent`에 `subagents` 키가 없음 |
| 실행 | `task` 도구가 `subagent.invoke(state, {"configurable": {...}})`로 동기 호출(`subagents.py:567`). 부모 `context`는 전달됨(실측 S3) | 같음 |

`SubAgent` TypedDict 키는 `name`, `description`, `system_prompt`(필수)와 `tools`, `model`, `middleware`, `interrupt_on`, `skills`, `permissions`, `response_format`(선택)입니다(`subagents.py:36-164`). 지시문이 말한 9개 키와 일치하고 `response_format`이 하나 더 있습니다.

### A.3 GP를 끄는 공식 방법

- 계획서가 쓴 이름은 정확합니다. `from deepagents import HarnessProfile, GeneralPurposeSubagentProfile, register_harness_profile`이 모두 import됩니다(`deepagents/__init__.py`). `create_deep_agent` docstring이 방법을 직접 적고 있습니다(`graph.py:403-406`): 활성 프로필에 `general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)`를 두고, 동기 하위 에이전트를 넘기지 않으면 `task` 도구가 사라집니다. 하위 에이전트를 넘기면 GP만 빠지고 `task` 도구에는 이름 있는 것만 남습니다(실측).
- 함정 1, 프로필은 모델 키로 조회됩니다(`harness_profiles.py:1252-1322`). 문자열 모델이면 그 문자열(정확한 키, 없으면 provider 접두사), 이미 만든 모델 객체면 `get_model_provider(model)`(내부는 `model._get_ls_params()["ls_provider"]`)과 `get_model_identifier(model)`로 키를 만듭니다. 운영 모델 `GatewayBoundModel`은 `model_name`과 `model` 속성이 없고 `ls_provider`가 클래스 이름에서 파생되어 `gatewayboundmodel`이 됩니다. 시험용 `ScriptedChatModel`은 `scriptedchatmodel`입니다(실측). 따라서 `gatewayboundmodel`로만 등록하면 운영 경로에서는 GP가 꺼지고, 다른 모델 클래스를 쓰는 시험 조립에서는 GP가 남습니다(실측 `probe_profile2.py`).
- 함정 2, 레지스트리가 프로세스 전역입니다(`harness_profiles.py:937`, `_HARNESS_PROFILES` dict). 등록은 같은 키에 병합되고 INFO 로그를 남깁니다(`harness_profiles.py:967-974`). pytest 한 프로세스 안에서 한 시험이 `scriptedchatmodel` 키로 등록하면, 같은 프로세스의 다른 시험이 `ScriptedChatModel`로 만든 `create_deep_agent`에서도 GP가 꺼집니다. 4.2의 양성 대조군(GP가 실제로 보이는 조립)은 이 영향을 받으므로 대조군용 별도 모델 클래스를 써야 합니다.
- 함정 3, 프로필이 하나라도 등록된 상태에서 일치하는 프로필이 없는 모델 객체를 쓰면 deepagents가 WARNING을 남깁니다(`harness_profiles.py:1313-1321`, 프로브에서 실제로 출력됨). 모델 클래스마다 등록하면 이 경고가 사라집니다.
- 이 API는 설치본 docstring이 beta라고 표시합니다(`harness_profiles.py:486-490`). `test/harness/test_langchain_ecosystem.py:129`의 `_REQUIRED_SYMBOLS`에 `deepagents` 심볼 3개를 추가하면 버전 이동을 먼저 잡습니다.
- 대안은 모두 부적합합니다. `excluded_middleware`는 `SubAgentMiddleware`와 `FilesystemMiddleware`를 막습니다(`graph.py:238-241`). 호출자가 `general-purpose` 이름의 spec을 넘기면 GP가 사라지지 않고 다른 GP가 생깁니다. 설치본에는 이 밖에 GP를 끄는 인자가 없습니다(`create_deep_agent` 시그니처, `graph.py:268-288`).

### A.4 조립된 그래프에서 하위 에이전트 목록을 읽는 법(설치본 기준)

- 컴파일된 그래프는 `SubAgentMiddleware` 인스턴스를 들고 있지 않습니다. 접근 경로는 `agent.nodes["tools"].bound.tools_by_name`입니다(실측). `task` 키가 없으면 하위 에이전트가 없는 것입니다.
- 방법 1, `task` 도구 설명에서 읽기: `tools_by_name["task"].description`의 `Available agent types and the tools they have access to:` 줄과 `Specify subagent_type` 줄 사이에서 `- 이름: 설명` 줄을 정규식 `^- ([^:\n]+):`로 뽑습니다(`subagents.py:285-296`의 템플릿). 설명 뒤쪽 사용 안내에도 `- ` 줄이 있으므로 구간을 자르지 않으면 가짜 항목이 섞입니다(실측으로 확인했습니다).
- 방법 2, 존재하지 않는 이름으로 호출하기: `tools_by_name["task"].func("probe", "__none__", None)`은 모델 호출 없이 `We cannot invoke subagent __none__ because it does not exist, the only allowed types are `general-purpose`, `analyst``를 돌려줍니다(`subagents.py:547-549`). 백틱 안 이름을 정규식으로 뽑으면 정확히 허용 목록이 나옵니다. `runtime` 인자는 이 분기에서 쓰이지 않아 `None`이 가능합니다. 실측 결과 방법 1과 2는 같은 집합을 줍니다.
- 방법 3, 처리가 끝난 spec 자체를 보기(4.12용): `deepagents.graph.SubAgentMiddleware`를 생성자 인자를 기록하는 하위 클래스로 monkeypatch하면 `subagents=` 목록(GP 포함, 상속이 반영된 `tools`, `middleware`, `interrupt_on`)을 그대로 얻습니다. 실측에서 GP는 `tools=[retrieve_x, agent_execute]`, middleware에 TenantScope 없음, `interrupt_on=None`이었고, 이름 있는 `analyst`는 spec에 넣은 `TenantScopeMiddleware`, `ModelCallBudget`이 기본 스택 뒤, 프롬프트 캐싱 앞에 끼어 있었습니다. `graph.py`가 `SubAgentMiddleware`를 이름으로 import하기 때문에(`graph.py:54-59`, `graph.py:829`) 이 방식이 성립합니다(추정: 업그레이드로 import 방식이 바뀌면 깨지며, 대조군 시험이 이를 잡습니다).
- 공개 속성 `SubAgentMiddleware.subagent_names`(`subagents.py:686`)는 인스턴스가 있을 때만 쓸 수 있어 컴파일된 그래프에서는 접근하지 못합니다.

### A.5 실측 프로브 기록(`ScriptedChatModel`, `InMemorySaver`, `context=StoreOsContext("store-001")`)

| 번호 | 조립 | 관찰 |
|---|---|---|
| S1 | 부모에 TenantScope, GP가 `retrieve_*`를 공격자 매장 `store-999`로 호출 | 도구가 `store-999`를 받음. GP는 TenantScope를 상속하지 않음 |
| S2 | 이름 있는 `analyst`(`tools` 명시, `middleware` 없음), 부모에 TenantScope | 도구가 `store-999`를 받음. HEAD의 운영 analyst와 같은 모양 |
| S3 | S2와 같고 spec에 `middleware=[TenantScopeMiddleware]` 추가 | 도구가 `store-001`을 받음. 부모 `context`가 하위 에이전트까지 전달되고 덮어쓰기가 작동함 |
| S4 | HITL을 `middleware=`에 넣고 GP가 `agent_execute` 호출 | 인터럽트 없이 실행됨(`store-999` 수신). concierge와 같은 모양 |
| S5 | HITL을 `interrupt_on={"agent_execute": True}` 인자로 설정, GP가 호출 | 인터럽트 발생. 인자 방식은 GP에 상속됨 |
| S6 | `tools` 키 없는 이름 있는 spec | 부모의 `agent_execute`를 그대로 받아 실행함 |
| B1 | 하위 에이전트에 `ModelCallBudget(3)` 없음/있음 | 없음: 모델 호출 50회가 제한 없이 완료됨. 있음: 3회에서 `GuardrailError`가 `task` 도구를 지나 부모 `invoke`까지 올라옴 |
| R1 | 부모 `recursion_limit` 6, 60 | 하위 에이전트 도구 호출 30회와 400회가 모두 완료됨. 부모 한도를 따르지 않음 |

## B. HEAD의 조립 지점

| 위치 | 하는 일 | 넘기는 것 |
|---|---|---|
| `src/infrastructure/agents/apps.py:104` `build_patrol_agent` | `create_deep_agent` 호출 | `tools=patrol_tools(container)`(`online_tools`와 `draft`, 즉 `retrieve_*`, `emit_signal`, 커널 스텁 도구, `draft`), `subagents=list(subagents or [])`, `middleware=online_middleware(...)`(TenantScope, ReviewGate, 커널 미들웨어 선택, ModelCallBudget, IdentityOutputGuard), `backend`, `permissions=container.permissions`, `context_schema=StoreOsContext`, `store`, `checkpointer`. `interrupt_on` 없음 |
| `apps.py:135` `build_concierge_agent` | 같음 | `tools=concierge_tools(...)`(위 + `agent_execute`), `middleware`에 `concierge_hitl()`(HITL 인스턴스, `apps.py:131-134`)를 추가. `interrupt_on` 인자는 없음 |
| `composition/parts.py:3015-3048` `_default_agent_graph` | executor 유무로 위 둘 중 하나를 고름. 운영 유일 진입점 | `subagents`를 그대로 전달 |
| `composition/runtime.py:1910-1927` | `/tick` driver가 run마다 `build_graph(...)` 호출 | `subagents_for(ctx, scope, container, model, tracer)`의 결과를 `subagents`로 전달. `model`은 `GatewayBoundModelFactory(...)`가 만든 `GatewayBoundModel`(`runtime.py:1838`) |
| `composition/runtime.py:2693` `build_agent_subagents` | `subagents_for`의 운영 구현(`runtime.py:2596`에서 연결) | `build_analyst(model=model, tools=list(container.retrieval_tools))`. `Settings().use_tavily`가 참이면 `build_searcher(model, tools=[web_search], middleware=[QueryMasking, SearchBudget, SourceTier])` 추가 |
| `subagents/analyst.py:80-101` `build_analyst` | `seal_subagent`로 봉인한 spec 반환 | `name`, `description`, `system_prompt`, `tools`, `response_format`, `model`. `middleware`와 `permissions` 키가 없음 |
| `subagents/searcher.py:155-180` `build_searcher` | 같음 | 위 키에 `middleware`(호출자 제공)와 `permissions=searcher_permissions()` 추가 |
| `agents/dossier_graph_seam.py:224-260` | MON-03 dossier 그래프 | langchain `create_agent`, `tools=[]`, 미들웨어 `LeaseHeartbeat`, `ModelCallBudget`. `task` 도구와 GP 없음 |
| `agents/manager_intelligence.py:201-238` | 매니저 intake/plan/recheck | langchain `create_agent`, 구조화 출력, `_InputGuard`와 `ModelCallBudget`. GP 없음 |

`seal_subagent`(`subagent_authority.py:71-91`)는 spec에 `checkpointer`, `store`, `subagents` 키가 없는지, `tools` 키가 있는지, 각 도구가 `EFFECT_BEARING_TOOLS`(`:48`, 즉 `agent_execute`, `emit_signal`, `notify_send`, `commit_grant`)에 없고 `TOOL_SPECS` 등재 도구의 위험 등급이 R1 이하인지를 봅니다. 레지스트리에 없는 도구는 이름 기반 차단만 통과하면 조용히 통과합니다(`:101-106`). 이 함수는 호출자가 spec을 `create_deep_agent`에 넘기기 전에 거칠 것을 가정하지만, `build_patrol_agent`와 `build_concierge_agent`는 `subagents`를 받아 그대로 넘기므로 봉인을 거치지 않은 spec도 들어갑니다(`apps.py:107`, `apps.py:138`).

## 4.2 조립된 에이전트에 general-purpose subagent가 없는지 확인하는 시험

- 현재 상태: 있습니다. `build_patrol_agent(container, model=ScriptedChatModel)`와 `build_concierge_agent(...)`는 `subagents`를 넘기지 않아도 GP가 생깁니다. analyst를 넘기면 `{general-purpose, analyst}`입니다(실측). 설계 §4.11 2번의 서술이 HEAD에서도 그대로 맞습니다. 그리고 `src`와 `test` 어디에도 `task` 도구, `subagent_type`, GP를 참조하는 코드가 없습니다(`git grep` 확인). 따라서 GP를 끄거나 기대하는 기존 시험이 없어서, GP가 사라져도 깨질 기존 시험이 없습니다. `test_agent_tool_roundtrip.py:102`는 `expected <= names` 부분집합 비교라 `task` 도구가 사라져도 통과합니다.
- 수정 위치: 시험은 신규입니다. 고치는 쪽은 4.7과 같은 지점(`apps.py`)입니다.
- 다른 항목과 겹치는 파일: 공용 도우미 `test/support/agent_graph_probe.py`를 4.12와 5.14가 같이 씁니다. `apps.py`는 4.7, 4.9, 4.10, 4.12와 겹칩니다.
- RED 시험 안: 위치 `test/unit/agents/test_no_general_purpose_subagent.py`, 모두 `InMemoryStore`와 `ScriptedChatModel`로 돌려 PG가 필요 없습니다.
  1. 도우미 `subagent_names(graph) -> frozenset[str]`: `graph.nodes["tools"].bound.tools_by_name`에서 `task`를 찾아 A.4의 방법 2로 허용 이름 집합을 돌려주고, `task`가 없으면 빈 집합입니다. 정규식 구간 표지(`the only allowed types are`)가 없으면 `AssertionError`로 실패시켜 설치본 형식 변경을 소리 나게 합니다.
  2. 양성 대조군 `test_probe_sees_general_purpose_on_a_bare_deep_agent`: 시험 전용 하위 클래스 `class _ControlModel(ScriptedChatModel)`로 맨 `create_deep_agent`를 만들면 `{"general-purpose"}`가 나와야 합니다. 도우미가 눈이 먼 상태로 초록이 되는 일을 막습니다. 전역 레지스트리 오염을 피하려고 운영 코드가 등록하는 키와 다른 클래스를 씁니다.
  3. `test_patrol_has_no_general_purpose`: `build_patrol_agent(build_container(store=InMemoryStore()), model=ScriptedChatModel(...))` 결과가 `subagent_names == frozenset()`이고 `"task"`가 도구 목록에 없어야 합니다. HEAD에서는 `{general-purpose}`로 실패합니다.
  4. `test_patrol_with_analyst_has_only_analyst`: `subagents=[build_analyst(model=..., tools=container.retrieval_tools)]`일 때 `== {"analyst"}`.
  5. `test_concierge_has_no_general_purpose`: `build_concierge_agent(container, model, executor=RecordingExecutor(), checkpointer=InMemorySaver(), subagents=[analyst])`가 `== {"analyst"}`.
  6. `test_production_entry_point_has_no_general_purpose`: 운영 진입점 `parts._default_agent_graph(container=..., model=..., checkpointer=..., subagents=build_agent_subagents(ctx=make_run_context(), scope=..., container=..., model=..., tracer=...), executor=None/RecordingExecutor)`를 직접 불러 확인합니다. `monkeypatch.setenv`로 Tavily 키를 켠 경우 `{"analyst", "searcher"}`, 끈 경우 `{"analyst"}`. `build_agent_subagents`가 `Settings()`를 읽으므로 환경 변수를 명시해야 합니다(`Settings.use_tavily`는 환경 변수 `TAVILY_API_KEY` 유무로 정해집니다. `settings.py:54-62` 확인).
  7. `test_real_gateway_model_has_no_general_purpose`: 운영 모델 클래스 `GatewayBoundModel`(`test_agent_tool_roundtrip._real_chain` 재사용)로도 같은 결과여야 합니다. 4.7을 `gatewayboundmodel` 키만 등록하는 식으로 고쳐서 시험용 모델에서만 초록이 되는 일을 막습니다.
  8. `test_dossier_and_manager_graphs_have_no_task_tool`: `FrozenPinDossierGraphs`가 만드는 그래프에 `task` 도구가 없음을 고정합니다. 장래에 dossier를 deepagents로 옮기면 이 시험이 GP 검사를 요구하게 만드는 용도입니다(선택).
  9. 단일 조립 지점 센서 `test/harness/test_deep_agent_single_assembly.py`: AST로 `src`에서 `create_deep_agent` 호출이 `apps.py`의 지정 함수 한 곳뿐임을 확인합니다(`git grep` 기준 현재 2곳을 1곳으로 모으는 것이 4.7 수정의 일부). Phase 5 매니저 에이전트가 이 함수를 거치지 않고 직접 `create_deep_agent`를 부르는 길을 막습니다.
- 초기 기대 결과: 3, 4, 5, 6, 7번이 HEAD에서 실패합니다(GP가 존재). 2번(대조군)과 8번(dossier)은 통과합니다. 9번은 호출 2곳을 1곳으로 모으기 전에는 실패합니다.
- 결정이 필요한 것: 아래 결정 1.
- 확인과 추정: `task` 도구 경로, 두 읽기 방법, HEAD에서 GP가 존재함은 확인(실행). 6번의 환경 변수 이름은 `TAVILY_API_KEY`로 확인.

## 4.7 `HarnessProfile`로 general-purpose subagent를 끕니다

- 현재 상태: 등록 코드가 없습니다(`git grep HarnessProfile -- src` 결과 없음). 계획서 0.4와 설계가 말한 대로 API는 설치본에 있습니다.
- 수정 위치:
  - `apps.py`에서 `create_deep_agent`를 부르는 2곳(`:104`, `:135`)을 하나의 조립 함수로 모읍니다. 이 함수가 (a) 모델 키로 `HarnessProfile(general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False))`를 멱등 등록하고, (b) `create_deep_agent`를 부르고, (c) 반환된 그래프에 `general-purpose`가 있으면 조립 실패로 처리합니다(fail-closed). (a)만 두면 키가 어긋난 모델에서 조용히 GP가 남고, (c)만 두면 시험 모델 조립이 전부 실패합니다. 둘을 같이 두는 것이 권고입니다.
  - 키 계산: 문자열 모델이면 그 문자열, 모델 객체면 deepagents가 조회에 쓰는 것과 같은 함수 `deepagents._models.get_model_provider(model)`입니다(내부 모듈이지만 조회 키와 같은 값을 보장하는 유일한 방법입니다). 멱등 처리는 모듈 전역 집합으로 이미 등록한 키를 기억해, 같은 키를 run마다(`/tick`마다) 다시 등록하며 INFO 병합 로그가 쌓이는 일을 막습니다.
  - 선택: `GatewayBoundModel`에 `_get_ls_params`를 명시해 provider 이름을 클래스 이름 파생값(`gatewayboundmodel`) 대신 고정값으로 두면 클래스 이름 변경에 흔들리지 않습니다(`model_seam.py:89-93`, 4.6과 4.13이 같은 파일을 만질 수 있음).
  - 호출처: 운영은 `parts._default_agent_graph`(`parts.py:3015`)뿐입니다. 시험 호출처는 `test/e2e/agents/test_hitl_apps.py`, `test/integration/agents/test_apps.py`, `test/integration/test_approval_staging_recovery_pg.py:122`, `test/integration/test_mon03_agent_lifecycle_pg.py:139`, `test/integration/test_orphan_approval_recovery_pg.py:115,162`, `test/unit/agents/test_agent_tool_roundtrip.py:91,126`, `test_model_seam.py:156,161`, `test_tick_driver.py:286,476`, `test_approval_staging_recovery.py:85`입니다(`git grep` 확인). 이 가운데 `_pg` 3개 파일은 PG가 필요하므로 4.7의 품질 게이트에서 재실행 대상입니다.
  - 시험 보조: `test/harness/test_langchain_ecosystem.py:129`의 `_REQUIRED_SYMBOLS`에 `"deepagents": ("create_deep_agent", "SubAgent", "HarnessProfile", "GeneralPurposeSubagentProfile", "register_harness_profile")`를 추가합니다.
- 다른 항목과 겹치는 파일: `apps.py`(4.9, 4.10, 4.12), `model_seam.py`(4.6, 4.13 선택 수정).
- RED 시험 안: 4.2의 3~7번이 4.7의 RED입니다. 추가로 `test_disabling_is_idempotent`(같은 모델로 조립을 2번 해도 목록이 같고 예외가 없음), `test_assembly_fails_closed_when_general_purpose_survives`(등록을 막은 상태, 예를 들어 등록 함수를 monkeypatch로 무력화하면 조립이 `GP 존재` 사유로 실패함. 이 시험이 (c)의 발화를 증명합니다).
- 결정이 필요한 것: 아래 결정 1.
- 확인과 추정: 프로필 API 존재, 키 계산, 전역 레지스트리, 병합 동작, `enabled=False`가 GP를 지우고 이름 있는 하위 에이전트는 유지함은 확인(소스와 실행). `deepagents._models.get_model_provider`를 쓰는 안은 내부 모듈 의존이라 업그레이드 위험이 있다는 판단은 추정입니다. `_ensure_harness_profiles_loaded`가 최초 등록 시 내장 프로필을 로드하는 비용은 측정하지 않았습니다.

## 4.12 하위 에이전트 상속(A5)

- 현재 상태:
  - 상속 없음(실측): `analyst`의 spec에는 `middleware` 키가 없습니다(`analyst.py:92-101`). 따라서 S2와 같은 조건이어서 `retrieve_*` 호출의 `store_id`를 모델이 정하고(`retrieval.py:68`은 `store_id`를 필수 인자로 받음, 덮어쓰는 곳은 부모의 `TenantScopeMiddleware`뿐 `tenant_scope.py:56-63`), 호출 수 상한도 없습니다(`guardrails.py:56`, `ModelCallBudget`은 자기 그래프의 `AIMessage` 수만 셉니다). 하위 에이전트의 토큰 총량은 게이트웨이 예산이 막지만 그 예산은 4.1에서 다루는 메모리 원장입니다(추정: 4.1 조사 결과에 따라 다름).
  - `searcher`는 `build_search_axis`의 3종(QueryMasking, SearchBudget, SourceTier)만 받습니다(`runtime.py:2686-2690`). TenantScope는 필요 없어 보입니다. `web_search`가 `store_id` 인자를 받지 않고 run 스코프 클로저(`ctx`)로 매장을 고정하기 때문입니다(`runtime.py:2661-2669`, `PolicyBoundSearch`가 `ctx`를 들고 있음). 그러나 `ModelCallBudget`이 없고, `permissions`는 부모 규칙을 통째로 대체하므로 `/ledger/` 쓰기 거부를 자기 목록에 다시 적어야 합니다(`backend.py:59-63`에 적혀 있음).
  - 외부 효과 도구 차단은 있습니다: `seal_subagent`의 이름 기반 차단이 `agent_execute`, `emit_signal`을 거부하고, 등급 상한 R1을 적용합니다. 시험도 있습니다(`test_subagent_authority.py`, 빌더 봉인 `:150-172`).
  - 없는 것: (1) 하위 에이전트 도구가 부모 권한 안에 있는지 재는 센서(지금은 등급 상한 R1 상수 `_MAX_SUBAGENT_TIER`뿐이고, 부모 도구와의 관계는 보지 않음), (2) 필수 middleware 존재 확인, (3) `tools` 키 없는 spec이 조립 함수로 들어오는 경로 차단(`apps.py:107`, `:138`는 `Sequence[SubAgent]`를 검사 없이 전달. S6 실측: 부모의 `agent_execute`를 받음), (4) 레지스트리 밖 도구의 fail-closed 처리(`subagent_authority.py:101-106`).
  - 설계 A5 문장 "부모 middleware 상속"은 deepagents가 자동으로 해주지 않으므로 spec마다 `middleware`를 명시해야 한다는 뜻으로 구현됩니다. 이 점을 계획서 문구가 암시하지만 명시하지 않았습니다.
- 수정 위치(Phase 4에서 센서를 GREEN으로 만들려면 필요):
  - `subagent_authority.py`: `seal_subagent`에 (a) 필수 middleware 클래스 확인(`TenantScopeMiddleware`, `ModelCallBudget`, 검색 도구를 가진 spec은 검색 3종), (b) 도구마다 `TOOL_SPECS` 등재 여부와 등급을 확인하는 부분(이미 있음)을 부모 최고 등급 이하라는 기준으로 확장하거나, 별도 `assert_inherits_parent_guards(spec, container)`를 추가합니다. 4.11의 등록부가 생기면 레지스트리 밖 도구를 거부하도록 `:101-106`을 바꿉니다.
  - `subagents/analyst.py:80`: `build_analyst(..., middleware=...)` 인자를 `build_searcher`처럼 추가합니다. `searcher.py`는 `ModelCallBudget`을 받게 합니다.
  - `composition/runtime.py:2693` `build_agent_subagents`: 두 빌더에 상속 middleware를 넘깁니다. 상속 목록은 한 곳에서 만듭니다. 권고안은 `apps.py`에 `inherited_subagent_middleware(container, *, max_model_calls)`를 두고 `online_middleware(...)`에서 부모 전용 항목(ReviewGate, HITL)을 뺀 것에서 파생하는 것입니다. 목록을 두 군데 손으로 적으면 4.9에서 새 middleware가 추가될 때 한쪽만 갱신됩니다.
  - `apps.py:48-59` `online_middleware`와 `:74-114`, `:117-145`: `tools` 키 없는 spec을 거부하도록 두 빌더 입구에서 `seal_subagent`를 다시 호출합니다(재호출은 멱등입니다). 선택: HITL을 `middleware=`가 아니라 `interrupt_on=EXECUTE_INTERRUPT_CONFIG` 인자로도 선언해 S5의 상속을 얻습니다. GP가 꺼지고 도구를 명시하면 현재 도달 경로가 없으므로 필수는 아닙니다.
  - 읽기 전용 하위 에이전트의 파일시스템 쓰기: 부모 `permissions`는 `/ledger/`와 `/shared/` 쓰기만 거부합니다(`backend.py:45-56`). 하위 에이전트도 `FilesystemMiddleware`를 받으므로 `/store/`(내구 저장소)와 scratch에 쓸 수 있습니다. 'A5: 읽기 도구만'을 지키려면 읽기 전용 하위 에이전트가 쓰기 거부 `permissions`를 직접 가져야 합니다. 이것은 5.14(도입) 몫이며 Phase 4 센서는 '부모의 거부 규칙을 잃지 않는다'까지만 재면 됩니다.
- 다른 항목과 겹치는 파일: `apps.py`(4.7, 4.9, 4.10), `subagent_authority.py`와 `kernel/policy_hook.py::TOOL_SPECS`(4.11, 4.14 등록부), `composition/runtime.py`(4.5 recursion_limit, 4.6 게이트웨이, 4.3 컨텍스트), `agents/config/container.py`(4.8 매장 범위, 4.9 실행 확인 middleware).
- RED 시험 안: 위치 `test/unit/agents/test_subagent_inheritance.py`(신규), 기존 `test_subagent_authority.py`에 일부 추가. PG 불필요.
  1. 처리가 끝난 spec 검사(A.4 방법 3의 spy): 운영 `build_agent_subagents`가 만든 각 spec(Tavily 켬/끔)이 조립을 통과한 뒤 middleware 타입 이름에 `TenantScopeMiddleware`와 `ModelCallBudget`을 포함합니다. 검색 도구가 있는 spec은 `QueryMaskingMiddleware`, `SearchBudgetMiddleware`, `SourceTierMiddleware`도 포함합니다. HEAD에서 analyst가 실패합니다.
  2. 매장 ID 덮어쓰기(S2/S3 행동 시험): 부모 모델이 `task(subagent_type="analyst")`를 호출하고, 하위 모델이 `retrieve_*`를 `store-999`로 호출하게 한 뒤 기록용 도구가 받은 `store_id`가 컨텍스트 매장(`store-001`)과 같음을 단언합니다. 운영 `build_analyst`와 `build_agent_subagents`를 거치고 도구만 기록용으로 바꿉니다. HEAD에서 `store-999`를 받아 실패합니다.
  3. 일반화된 범위 센서: spec의 도구 중 `args_schema`에 `store_id`가 있는 것은 모두 그 spec의 `TenantScopeMiddleware.tool_names`에 들어 있어야 합니다. 손으로 쓴 이름 목록이 아니라 도구 스키마에서 파생하므로 새 도구가 추가돼도 누락이 잡힙니다.
  4. 부모 권한 이내: 처리된 spec의 모든 도구가 `EFFECT_BEARING_TOOLS`와 교집합이 없고, 등급이 R1 이하이며 부모 도구의 최고 등급을 넘지 않습니다. 4.11 이후에는 모든 도구가 등록부에 있고 외부 효과 종류가 '없음'이어야 합니다. 주의: '하위 도구 이름이 부모 도구 이름의 부분집합'이라는 기준은 쓰면 안 됩니다. 운영 `searcher`의 `web_search`는 부모(`patrol_tools`, `apps.py:74-76`)에 없는 도구이고 검색을 searcher만 하게 하려는 설계 의도입니다(부모에 `web_search`가 없는 것은 `container.online_tools` 구성으로 확인했고, 커널 도구 목록에 `web_search`가 없다는 점은 추정). 반대 방향 센서, 즉 부모 도구 목록에 searcher 전용 도구(`web_search`)가 섞이지 않는다는 단언을 같이 두면 검색 미들웨어 3종을 우회하는 경로가 닫힙니다.
  5. `tools` 키 없는 spec 거부: `build_patrol_agent(subagents=[{"name": "x", "description": "d", "system_prompt": "p"}])`가 `SubagentPolicyError`로 실패해야 합니다. HEAD에서는 조립되고 자식이 부모 도구를 전부 받습니다(S6).
  6. 호출 상한: 하위 모델이 상한보다 많은 도구 호출을 시도하면 `GuardrailError`가 부모 `invoke`까지 올라옵니다(B1이 전파를 확인했으므로 `pytest.raises(GuardrailError)`로 단언 가능). HEAD에서는 제한 없이 끝납니다.
  7. 권한 대체 규칙: spec에 자체 `permissions`가 있으면 부모의 `/ledger/` 쓰기 거부 규칙이 여전히 거부로 평가됩니다. searcher는 현재 통과하고, 이 센서는 장래의 읽기 전용 하위 에이전트 spec이 실수로 부모 규칙을 잃는 일을 막습니다.
  8. 상속 목록의 파생 센서: `online_middleware(container)`의 타입 집합에서 {ReviewGate, HITL}을 뺀 집합이 `inherited_subagent_middleware(container)`의 타입 집합과 같아야 합니다. 4.9가 새 middleware를 부모 목록에 넣으면 상속할지 부모 전용으로 둘지를 명시적으로 분류하도록 강제합니다.
  9. 양성 대조군: HEAD 모양의 가드 없는 spec(`analyst`처럼 `middleware` 키 없음)을 검사 함수에 넣으면 위반으로 판정되는지 확인합니다. 센서가 발화하는지를 증명하는 장치입니다.
- 초기 기대 결과: 1, 2, 3, 5, 6이 HEAD에서 실패합니다(analyst가 가드 없음, 조립 함수가 `tools` 키 없는 spec 허용). 4, 7은 지금 통과합니다(두 spec의 도구는 모두 R1 이하이고 외부 효과 도구가 없으며, searcher의 `permissions`는 `/ledger/` 쓰기를 거부함). 이 둘은 회귀 방지용입니다.
- 결정이 필요한 것: 아래 결정 2~7.
- 확인과 추정: 상속 규칙(S1~S6, spy), 부모 `context` 전달(S3), `GuardrailError` 전파(B1), 하위 에이전트가 부모 `recursion_limit`을 따르지 않음(R1, `factory.py:1831`)은 확인(실행). 상위 매장 범위 위반이 같은 tenant 안의 다른 매장 읽기인지 다른 tenant 읽기인지는 `store_for(scope)`가 걸어 주는 RLS에 달려 있어 확인하지 못했습니다(추정: 다른 tenant 읽기는 RLS가 막고 같은 tenant의 다른 `store_id`는 막지 못함).

## 기존 시험이 재는 것과 못 재는 것

| 시험 | 재는 것 | 못 재는 것 |
|---|---|---|
| `test/unit/agents/test_subagent_authority.py` | `seal_subagent`의 금지 키, `tools` 필수, 외부 효과 도구 이름 거부(`EFFECT_BEARING_TOOLS` 파라미터화), 등급 R1 초과 거부, `build_analyst`/`build_searcher`가 봉인을 부르는지, deepagents가 하위 에이전트에 checkpointer와 store를 주지 않음(소스 문자열 검사), `SubAgent`에 `subagents` 키가 없음 | GP 존재, middleware 상속, 부모 도구 부분집합, 조립 함수가 봉인을 거치는지. 이 파일 자체가 "통과하지 못하면 봉인이 너무 좁다"는 대조군을 갖고 있음 |
| `test/integration/agents/test_analyst_subagent.py` | analyst spec의 키, 이름, 프롬프트, 도구 노출, 모델 슬롯, 조립이 되는지 | 하위 에이전트 안에서 실제로 무엇이 적용되는지(어떤 middleware도 재지 않음) |
| `test/unit/agents/infrastructure/test_searcher_subagent.py` | searcher spec의 이름, 스키마, `permissions == searcher_permissions()`, 도구 목록 | 미들웨어 내용(`middleware=[]`로 호출) |
| `test/unit/agents/test_donor_tool_registry.py`, `test_search_envelope.py` | 도구가 `TOOL_SPECS`에 등재되고 등급이 R1인지 | 하위 에이전트 조립과의 연결 |
| `test/integration/agents/test_tenant_scope.py` | 부모 에이전트에서 TenantScope가 모델이 준 `store_id`를 덮어씀 | 하위 에이전트와 GP에서의 동작 |
| `test/integration/agents/test_apps.py` | 미들웨어 순서, `ModelCallBudget` 종료 | 하위 에이전트 |
| `test/harness/test_langchain_ecosystem.py` | `create_deep_agent`, `SubAgent` 심볼 존재, 시그니처 | `HarnessProfile` 계열 심볼 |
| `test/unit/domain/test_runtime_contracts.py`, `test/unit/kernel/test_subagent_runtime_manifest.py` | `SubagentRuntimeManifest` 계약, 메모리 유출 경로 순수 함수 | 운영 조립과 무관(`plan_memory_egress`는 `src` 어디서도 호출되지 않음, `git grep` 확인) |
| `test/security/test_run_context_authority.py:422-446` | `max_subagents` 값이 정책에서 복원됨 | 코드가 `max_subagents`를 집행하지 않음(시험 docstring이 직접 인정: `src/`에 집행 코드 없음). 하위 에이전트 개수 한도 센서가 필요하면 별도 결정 |

## 결정이 필요한 것

1. GP를 끄는 방식(4.2, 4.7). 선택지: (가) 운영 모델 클래스 키(`gatewayboundmodel`)에만 프로필 등록, (나) 조립 함수가 모델마다 키를 계산해 멱등 등록, (다) (나) + 조립 직후 `task` 도구에서 `general-purpose`가 보이면 조립 실패. 권고는 (다)입니다. 근거: (가)는 시험 조립에서 GP가 남고 4.2 시험이 운영 모델 클래스에 묶이며, 프로필이 모델 클래스별 전역 상태여서 키가 어긋나면 조용히 GP가 살아남습니다. (다)는 키 계산이 틀려도 조립이 실패하므로 조용한 실패가 없습니다. 비용: 내부 모듈 `deepagents._models.get_model_provider` 의존, 전역 레지스트리 오염에 대비한 시험 설계(4.2의 대조군 전용 모델 클래스).
2. analyst와 searcher를 Phase 4에서 고칠지(4.12). 선택지: (가) Phase 4에서 고친다(`build_analyst`에 `middleware` 인자 추가, 상속 목록 파생 함수 도입, `ModelCallBudget` 부여), (나) 센서에 알려진 공백으로 등재(strict xfail)하고 5.14에서 고친다. 권고는 (가)입니다. 근거: 5.14가 같은 구조를 새 하위 에이전트에 쓰므로 Phase 4에서 상속 함수를 만들어 두는 편이 낫고, 운영 analyst는 지금 `/tick`마다 도는 경로라 수정이 작지만 실제 결함입니다. 계획서 Phase 4 GREEN 목록에는 이 작업 항목이 없으므로 4.12의 GREEN 항목을 계획서에 추가해야 합니다(예: 4.12a).
3. 하위 에이전트의 호출 상한(4.10과 함께). 선택지: (가) 하위 에이전트마다 `ModelCallBudget`(부모와 같은 값 또는 더 작은 값), (나) 부모와 자식의 합산 상한. 지금 구조에서는 자식이 별도 그래프와 별도 상태를 가져 (나)를 `ModelCallBudget`으로 구현할 수 없고 게이트웨이 토큰 예산(4.1, 4.6)이 합산을 맡습니다. 권고는 (가)이며, 값은 `DEFAULT_MAX_MODEL_CALLS`(400) 옆에 `SUBAGENT_MAX_MODEL_CALLS`로 두고 4.10에서 한 번에 정합니다. 근거: 부모 한도 400 × 자식 호출마다 400이면 합산 상한이 사실상 없어집니다. 자식이 토큰을 얼마나 쓰는지는 게이트웨이 durable 원장 연결(4.6) 뒤에야 합산으로 막힙니다.
4. 레지스트리 밖 도구의 처리(4.11 등록부와 4.12의 순서). 지금 `seal_subagent`는 레지스트리에 없는 도구를 이름 차단만 통과하면 허용합니다(`:101-106`). 4.11이 모든 도구에 외부 효과 종류를 적은 뒤에는 '미등록 도구는 하위 에이전트에 주지 않는다'로 바꾸는 편이 안전합니다. 권고: 4.11 → 4.12 순서로 진행하고, 4.12 시험의 '등록부 연동' 단언은 4.11 이후에 활성화합니다. 그 전에는 위험 등급 R1 이하와 이름 차단으로 둡니다.
5. 읽기 전용 하위 에이전트의 파일시스템 쓰기(5.14 선행 정리). 부모 `permissions`는 `/ledger/`, `/shared/` 쓰기만 거부하므로 하위 에이전트가 `/store/`와 scratch에 쓸 수 있습니다. 5.14의 하위 에이전트는 spec에 쓰기 거부 `permissions`를 직접 갖게 할지 정해야 합니다. Phase 4 범위는 아닙니다. 다만 4.12 시험 7이 '부모 거부를 잃지 않는다'를 재도록 해 두면 이 결정과 충돌하지 않습니다.
6. '부모 권한을 넘지 못한다'의 정의(4.12). 선택지: (가) 하위 도구 이름이 부모 도구 이름의 부분집합, (나) 하위 도구의 위험 등급과 외부 효과 종류가 부모 상한 이하. 권고는 (나)입니다. 근거: (가)는 운영 `searcher`의 `web_search`가 부모에 없는 도구라 HEAD의 정상 설계를 위반으로 판정합니다. (나)는 4.11 등록부(외부 효과 종류)와 같은 어휘로 재므로 센서가 하나의 기준을 씁니다.
7. concierge의 HITL 선언 방식(선택). `HumanInTheLoopMiddleware`를 `middleware=`로 넣을지 `interrupt_on=` 인자로 선언할지. 인자 방식은 이름 있는 하위 에이전트와 GP에 상속됩니다(S5). 권고: 4.12 이후에는 하위 에이전트가 외부 효과 도구를 받지 못하므로 필수는 아니며, Phase 5에서 매니저가 쓸 외부 효과 승인 경로(4.14)가 정해지면 같이 정리합니다.

## 다른 Phase 4 항목과 겹치는 파일, 실행 묶음 제안

| 파일 | 겹치는 항목 |
|---|---|
| `src/infrastructure/agents/apps.py` | 4.2, 4.7, 4.9(실행 확인 middleware를 `online_middleware`에 추가), 4.10(상한 값), 4.12 |
| `src/infrastructure/composition/runtime.py` | 4.12(`build_agent_subagents`), 4.5(driver `recursion_limit`), 4.6(`build_runtime_model_gateway` 연결), 4.3(컨텍스트) |
| `src/infrastructure/agents/subagent_authority.py`, `src/infrastructure/kernel/policy_hook.py` | 4.11, 4.14(등록부), 4.12 |
| `src/infrastructure/agents/config/container.py` | 4.8(매장 범위), 4.9(`online_middleware`) |
| `src/infrastructure/agents/model_seam.py` | 4.6, 4.13(선택적으로 4.7의 `_get_ls_params`) |
| `test/harness/test_langchain_ecosystem.py` | 4.7(심볼 추가), 4.13 |
| `test/unit/agents/test_subagent_authority.py` | 4.11, 4.12 |

실행 묶음 제안: 묶음 1 = 4.2 + 4.7 + 4.12(+ analyst, searcher 수정). 근거: 세 항목이 `apps.py`의 단일 조립 함수와 같은 시험 도우미를 공유하고, 4.7이 초록이 되어야 4.12의 일부(GP 부재 전제)가 의미를 갖습니다. 순서는 (1) 도우미와 양성 대조군, (2) 4.2와 4.12의 RED, (3) 4.7 단일 조립 함수와 프로필 등록, (4) analyst와 searcher의 상속 수정, (5) 센서 파생 시험(8번)입니다. 4.11(등록부)은 4.12의 '등록부 연동' 단언 전에 끝나야 하므로 묶음 1의 마지막 단언만 4.11 뒤로 미룹니다. 4.9와 4.10은 `apps.py`를 같이 고치므로 같은 사람이 이어서 하거나 이 묶음 뒤에 합니다.

## 확인과 추정 요약

- 확인(소스 읽기와 실행): GP 추가 조건과 위치, GP와 이름 있는 `SubAgent`의 상속 표, 프로필 API 이름과 조회 방식, 운영 모델과 시험 모델의 프로필 키, 프로필 등록의 전역성과 효과, `task` 도구에서 목록을 읽는 두 방법, spy로 처리된 spec을 얻는 방법, S1~S6과 B1과 R1의 동작, 운영 `create_deep_agent` 호출 2곳, dossier와 매니저 intake가 `create_agent`임, `analyst`에 `middleware`가 없음, `ModelCallBudget`이 자기 그래프 상태만 셈.
- 추정: `store_for(scope)` RLS가 막는 범위, 4.1 결과에 따른 게이트웨이 예산의 합산 효과, `deepagents._models.get_model_provider` 내부 의존의 업그레이드 위험, 최초 프로필 등록 비용, spy 방식이 업그레이드 뒤에도 유효할지.
- 미실행: `emit_signal`이 모델이 준 `case_id`로 `ReviewGate` 없이 `notifier.send`까지 도달한다는 점은 소스(`signal.py:77-88`, `emit_signal.py:41-53`)로만 확인했고 실제로 실행하지 않았습니다. 시험 실행은 지시에 따라 하지 않았습니다.
