```json
{
  "id": "HB-15-token-to-agent-streams",
  "title": "토큰 스트림에서 에이전트 스트림으로(typed events·channels·namespaces·projections)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-02",
  "chapter": "CH-15",
  "topic_tags": [
    "hitl_resume"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/token-streams-to-agent-streams/article.md",
      "url": "https://www.langchain.com/blog/token-streams-to-agent-streams",
      "title": "token-streams-to-agent-streams",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/runtime-behind-production-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/runtime-behind-production-deep-agents",
      "title": "runtime-behind-production-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 토큰 스트림에서 에이전트 스트림으로(typed events·channels·namespaces·projections)

채팅 완성(chat completion) 한 번에 토큰 한 줄을 흘려보내는 스트리밍은 이미 풀린 문제다. 그러나 지금 우리가 만드는 에이전트는 한 번의 실행 안에서 계획을 세우고, 서브에이전트에게 위임하고, 도구를 호출하고, 사람 승인을 기다리고, 텍스트·구조화 데이터·미디어를 섞어서 만들어낸다 [src: token-streams-to-agent-streams]. 이 모든 단계는 사용자가 실시간으로 보고 싶어 하는 "사건"이다. 하나의 모델 호출과 하나의 토큰 스트림을 전제로 설계된 API는 이 그래프-형(graph-shaped) 실행을 담아내지 못한다. 이 장은 토큰 델타를 넘어 **typed event · channel · namespace · projection**이라는 네 개의 1차 개념으로 에이전트 실행을 "애플리케이션 이벤트"로 다루는 설계를 다룬다. durable execution/checkpoint의 정본은 CH-11, streaming/DeltaChannel의 저수준 정본은 CH-12이며, 이 장은 그 위에서 "어떤 view를 어떻게 구독하는가"의 응용 모델에 집중한다.

## 핵심 개념 (Mental Model)

에이전트가 그래프 위로 펼쳐지는(fan out) 순간, 프런트엔드는 토큰 델타 이상을 필요로 한다. 각 이벤트가 트리의 **어느 단계**에서 나왔는지, 화면에 보이는 **그 서브에이전트만** 어떻게 구독하는지, 브라우저 새로고침 뒤 전체를 재생하지 않고 **재접속**하는지를 알아야 한다 [src: token-streams-to-agent-streams]. 새 스트리밍 기초는 네 가지 아이디어 위에 선다 [src: token-streams-to-agent-streams].

- **Typed events instead of raw chunks**: 모든 이벤트는 어떤 종류의 작업(message·tool call·state change·subagent status)인지, 트리의 어디서 왔는지 라벨을 달고 도착한다.
- **Projections instead of parsing**: 애플리케이션은 렌더링하려는 view(messages·tool calls·subagent statuses·custom channels)를 그냥 순회한다. 조립(assembly)·재정렬(reordering)·재접속(reconnection)은 런타임이 처리한다.
- **Scoped subscriptions**: 클라이언트는 자기가 그리는 channel과 트리의 일부만 요청한다. 그래서 subagent inspector가 모든 서브에이전트의 토큰을 끌어오지 않는다.
- **The same model across runtimes**: 로컬 그래프 실행, 원격 thread, React/Vue/Svelte/Angular 컴포넌트가 동일한 프로토콜을 말한다. 바닥에는 projection, 꼭대기에는 hook이 있다.

설계의 핵심 분리는 **channel과 namespace의 직교성**이다 [src: token-streams-to-agent-streams]. channel은 "관심사(concern)"를 기술하고(messages, values/updates, tools, lifecycle, checkpoints, custom:*), namespace는 "이벤트가 트리의 어디서 일어났는가"를 식별한다. root graph, 중첩 subgraph, Deep Agents subagent는 같은 channel 타입을 정체성을 잃지 않고 발행할 수 있다. 즉 channel은 재사용 가능한 관심사이고 namespace는 생산자의 위치다. 이 두 축이 교차하기 때문에 "researcher 서브에이전트의 messages만 depth 2까지"처럼 정밀한 구독이 가능하다.

왜 이게 중요한가는 런타임 쪽 글이 보강한다. 프로덕션 에이전트는 30초~수 시간짜리 long run이고, HITL pause/resume·background run·동시 입력이 같은 thread 위에서 활동을 일으킨다 [src: runtime-behind-production-deep-agents]. 그래서 스트리밍은 단일 run에 묶인 transport가 아니라, thread 단위로 살아있는 이벤트 로그를 여러 view가 동시에 들여다보는 구조여야 한다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph RT["Agent Runtime (graph + deep agents)"]
    ROOT["root graph<br/>namespace: ()"]
    SUB1["subagent: researcher<br/>namespace: (researcher,)"]
    SUB2["subagent: writer<br/>namespace: (writer,)"]
    ROOT -->|task delegate| SUB1
    ROOT -->|task delegate| SUB2
  end
  RT ==>|typed events| LOG[("One Event Log<br/>ordering metadata")]
  LOG --> P1["projection: run.messages"]
  LOG --> P2["projection: run.tools"]
  LOG --> P3["projection: run.subagents"]
  LOG --> P4["extension: custom:a2ui"]
  P1 --> UIA["chat panel"]
  P3 --> UIB["subagent inspector<br/>opens streams on demand"]
  P4 --> UIC["generative UI surface"]
```

channel × namespace 매트릭스(개념도):

```
                namespace=()        namespace=(researcher,)   namespace=(writer,)
 messages   |  main answer        |  researcher transcript   |  draft text
 tools      |  root tool calls    |  search tool lifecycle   |  format tool calls
 values     |  root state         |  sub state               |  sub state
 lifecycle  |  run start/end      |  subagent status         |  subagent status
 custom:*   |  a2ui / progress    |  citations               |  ...
```

각 view는 같은 event log에서 독립적으로 소비된다. progress view를 추가해도 chat stream을 다시 쓰지 않고, subagent inspector를 붙여도 모든 서브에이전트 토큰을 모든 컴포넌트로 보내지 않는다 [src: token-streams-to-agent-streams].

## 코드 워크스루 (annotated)

아래 시그니처/식별자는 블로그가 보여준 **패턴 예시**다. 정확한 인자·버전 문자열·hook 이름은 공식 docs 캐싱이 필요하다(discovery-only).

Python에서 run은 event stream 위에 typed projection을 노출한다. `run.messages`를 순회하고, 각 message의 `text` 델타를 순회한 뒤, `run.output()`으로 최종 상태를 받는다. 각 message는 text·reasoning·tool-call arguments·usage 같은 typed content block으로 도착하므로, 문자열을 다시 꿰매지 않아도 된다 [src: token-streams-to-agent-streams].

```python
run = await graph.astream_events(
    {"messages": [{"role": "user", "content": "Research LangChain streaming"}]},
    version="v3",
)
async for message in run.messages:
    async for delta in message.text:
        sys.stdout.write(delta)
final_state = await run.output()
```

같은 projection 패턴이 서브에이전트에도 적용된다. `run.subagents`는 가벼운 handle로 도착해 name·status 같은 정체성·위치만 읽게 해주고, 상세 message/tool/state는 UI가 요청할 때만 흐른다 [src: token-streams-to-agent-streams]. 덕분에 대시보드는 실행 중 서브에이전트 목록을 "공짜로" 보여주고, 선택된 하나에 대해서만 message/tool 스트림을 연다.

```python
async for subagent in run.subagents:
    print(f"{subagent.name}: {subagent.status}")
    async for message in subagent.messages:
        async for delta in message.text:
            sys.stdout.write(delta)
```

custom channel은 streaming transformer로 만든다. transformer는 protocol event를 필터링해 named channel로 파생 항목을 밀어넣는 작은 클래스다. 아래는 `messages` channel에서 tool-call 시작을 감지해 `toolActivity` extension으로 노출한다 [src: token-streams-to-agent-streams]. 정확한 base class 시그니처는 docs 캐싱 필요(discovery-only).

```python
run = await graph.astream_events(
    input,
    version="v3",
    transformers=[ToolActivityTransformer],
)
async for activity in run.extensions["toolActivity"]:
    print(activity)
```

원격 스트리밍은 정확히 필요한 channel과 namespace만 구독한다. thread stream을 열고 `channels`/`namespaces`/`depth`로 범위를 좁힌다. 이벤트는 ordering metadata를 싣고 오므로 클라이언트가 마지막 본 지점부터 재접속·재생할 수 있다 [src: token-streams-to-agent-streams].

```javascript
const thread = client.threads.stream({ assistantId: "research-agent" });
await thread.subscribe({
  channels: ["messages", "tools", "values", "lifecycle"],
  namespaces: [["researcher"]],
  depth: 2,
});
```

프런트엔드는 root hook 하나(`useStream`, Angular은 `injectStream`)와 컴포넌트 selector(`useMessages`/`useToolCalls`/`useExtension`)로 같은 개념을 표현한다. 컴포넌트가 mount될 때만 scoped subscription이 열리고, 같은 thread로 remount하면 replay·중복 없이 in-flight run에 재부착된다 [src: token-streams-to-agent-streams].

```jsx
function SubagentCard({ stream, subagent }) {
  const messages = useMessages(stream, subagent);
  const toolCalls = useToolCalls(stream, subagent);
  return <AgentTrace messages={messages} toolCalls={toolCalls} />;
}
```

런타임 관점에서 재접속이 "그냥 되는" 이유는 durability에 있다. thread streaming은 `Last-Event-ID` 헤더로 resumption을 지원하며, 클라이언트가 마지막 받은 이벤트 ID로 재연결하면 서버가 그 지점부터 gap 없이 replay한다 [src: runtime-behind-production-deep-agents]. 이 메커니즘의 저수준 정본(checkpoint·super-step)은 CH-11이다.

## 결정 표 · Use-When / Avoid-When

| 선택지 | Use-When | Avoid-When | 근거 |
| --- | --- | --- | --- |
| Projection(`run.messages` 등) 순회 | 렌더링할 view가 정해져 있고 조립·재정렬을 런타임에 맡기고 싶을 때 | raw protocol event 자체를 디버거에 직접 띄워야 할 때 | [src: token-streams-to-agent-streams] |
| Scoped subscription(channels+namespaces+depth) | 트리 일부(특정 서브에이전트)만 화면에 있고 wire cost를 아껴야 할 때 | 단순 단일 모델 호출 챗(구독 범위 분리 이득 없음) | [src: token-streams-to-agent-streams] |
| Custom channel(transformer/extension) | citations·progress·declarative UI 등 도메인 projection이 필요할 때 | 내장 channel(messages/tools/values)로 충분할 때(과설계) | [src: token-streams-to-agent-streams] |
| Run streaming(`client.runs.stream`) | 단일 run 범위 이벤트만 보면 될 때 | 같은 thread의 background run·HITL resume도 봐야 할 때 | [src: runtime-behind-production-deep-agents] |
| Thread streaming(`joinStream`/`threads.stream`) | follow-up·background·HITL resume이 한 thread에서 활동을 일으킬 때 | 짧은 일회성 응답만 필요할 때(오버헤드) | [src: runtime-behind-production-deep-agents] |
| `Last-Event-ID` 재접속 | 브라우저 새로고침·연결 끊김이 잦은 long-running UI | run이 밀리초 단위로 끝나 재생이 무의미할 때 | [src: runtime-behind-production-deep-agents] |

double-texting(동시 입력) 전략(`enqueue`/`reject`/`interrupt`/`rollback`)은 실시간 상호작용의 인접 주제이며, 스트리밍 view와 함께 묶이지만 정책 선택의 정본 논의는 런타임 장에 둔다. `enqueue`가 가장 안전한 기본값, `interrupt`가 가장 빠른 채팅 느낌이되 부분 tool call 정리를 요구한다 [src: runtime-behind-production-deep-agents].

## Failure Modes & Troubleshooting

- **Flat transcript collapse**: subgraph/subagent를 하나의 평평한 transcript로 합쳐 버리면 "어느 서브에이전트가 무엇을 했는가"가 사라진다. namespace로 분리하고 subagent handle을 별도 projection으로 노출하라 [src: token-streams-to-agent-streams].
- **Over-fetch (모든 토큰을 모두에게)**: subagent inspector가 전체 트리를 구독하면 wire cost가 폭증한다. channels+namespaces+depth로 화면에 보이는 부분만 구독하라 [src: token-streams-to-agent-streams].
- **새로고침 시 재시작/중복**: ordering metadata 없이 재연결하면 출력 누락 또는 중복이 난다. `Last-Event-ID`로 마지막 지점부터 replay하게 하라 [src: runtime-behind-production-deep-agents].
- **문자열로 강제된 멀티모달/reasoning**: reasoning과 final answer를 같은 문자열 스트림으로 다루면 UI가 둘을 구분 못 한다. content block 단위로 받아 reasoning·tool args·media를 다르게 렌더하라 [src: token-streams-to-agent-streams].
- **Run-scope에 갇힘**: `runs.stream`만 쓰면 같은 thread의 background run·HITL resume 이벤트를 놓친다. thread streaming으로 전환하라 [src: runtime-behind-production-deep-agents].
- **HITL 후 끊김**: interrupt로 멈춘 run이 며칠 뒤 resume될 때 클라이언트가 떠나 있다. resume은 durable execution이 보장하므로, 재접속 시 `Last-Event-ID`로 따라잡으면 된다(메커니즘 정본 CH-11) [src: runtime-behind-production-deep-agents].

## Worked Example

리서치 에이전트가 세 서브에이전트(researcher·writer·critic)에게 위임하고, 각자 도구를 호출하며 중간 발견을 스트리밍한다고 하자 [src: token-streams-to-agent-streams]. 제품 UI 요구는 (1) 메인 답을 토큰 단위로, (2) 각 서브에이전트 status를, (3) 조립되는 tool call을, (4) 생성 미디어를 보여주는 것이다.

1. **상단 chat panel**은 root namespace의 `messages` projection만 구독해 메인 답을 렌더한다. content block 덕분에 reasoning은 접이식, 최종 텍스트는 본문으로 분리된다.
2. **좌측 트리 패널**은 `run.subagents`(또는 `lifecycle` channel)만 구독해 세 서브에이전트의 name·status를 "공짜로" 나열한다. 토큰은 아직 안 끌어온다 [src: token-streams-to-agent-streams].
3. 사용자가 researcher를 클릭하면 `SubagentCard`가 mount되고, 그제야 `useMessages(stream, researcher)`·`useToolCalls(stream, researcher)`가 namespace `(researcher,)`로 scoped subscription을 연다. 나머지 둘의 토큰은 wire로 오지 않는다.
4. researcher가 만든 인용 목록은 `ToolActivityTransformer` 류의 transformer로 `custom:citations` extension에 실어 별도 패널이 구독한다 [src: token-streams-to-agent-streams].
5. critic이 위험한 게시 동작 전 `interrupt()`로 멈추면, 그 승인 요청은 first-class 이벤트로 표면화된다. 사람이 며칠 뒤 응답해도 durable execution이 resume을 보장한다 [src: runtime-behind-production-deep-agents].
6. 검토 중 브라우저가 새로고침되면 UI는 같은 thread로 remount해 `Last-Event-ID`로 버퍼된 이벤트를 따라잡고 live로 이어간다 — run 재시작도, 중복 렌더도 없다 [src: runtime-behind-production-deep-agents].

결과적으로 화면에 있는 작업만 구독하고, 각 조각을 알맞은 추상화로 렌더하며, run이 길어지고 출력이 풍부해져도 연결을 유지한다. 스트리밍 에이전트는 로그를 파싱하는 일이 아니라 애플리케이션을 만드는 일처럼 느껴져야 한다 [src: token-streams-to-agent-streams]. 멀티테넌트·권한·자율성 게이트 같은 제품 제약은 프롬프트가 아니라 미들웨어·테스트로 강제한다(런타임 정본은 Part 3/Part 10, 본 레포 계약은 [contract: src/domain/interfaces/ports.py]).

## 근거 (Sources)
- [src: token-streams-to-agent-streams]
- [src: runtime-behind-production-deep-agents]
