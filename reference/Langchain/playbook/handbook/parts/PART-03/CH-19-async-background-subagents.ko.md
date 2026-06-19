```json
{
  "id": "HB-19-async-background-subagents",
  "title": "Async/Background Subagents: fire-and-steer·Agent Protocol·5-tool",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-03",
  "chapter": "CH-19",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/running-subagents-in-the-background/article.md",
      "url": "https://www.langchain.com/blog/running-subagents-in-the-background",
      "title": "running-subagents-in-the-background",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/deep-agents-v0-5/article.md",
      "url": "https://www.langchain.com/blog/deep-agents-v0-5",
      "title": "deep-agents-v0-5",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Async/Background Subagents: fire-and-steer·Agent Protocol·5-tool

전통적인 inline subagent는 supervisor가 호출하면 응답이 돌아올 때까지 supervisor의 reasoning loop 전체를 막아 세운다. 작업이 수 초로 끝나던 시절에는 문제가 아니었지만, deep research·대규모 코드 분석·multi-step 데이터 파이프라인처럼 분 단위로 길어진 작업에서는 이 blocking이 심각한 병목이 된다 [src: deep-agents-v0-5]. 이 챕터는 그 한계를 "background에서 도는, 개별 주소를 가진 stateful 원격 에이전트"로 재설계하는 async subagent 패턴을 다룬다. 핵심은 세 가지다 — 봉쇄(deadlock)를 푸는 non-blocking 위임, 작업 중간에 끼어들어 조종하는 fire-and-steer 상호작용 모델, 그리고 그 분리를 떠받치는 Agent Protocol 위의 5-tool 관리 인터페이스다.

## 핵심 개념 (Mental Model)

inline subagent의 정신모델은 "함수 호출"이다. subagent는 부모 에이전트의 함수에 불과해서 같은 process·같은 state를 공유하고, 오직 supervisor의 execution loop 안에서만 존재한다 [src: running-subagents-in-the-background]. tool calling의 의미상 supervisor는 그 tool call이 subagent 응답으로 채워지기 전까지 다른 어떤 것도 추론할 수 없다. 즉 subagent가 한 시간 걸리면 한 시간 동안 에이전트와 대화조차 못 한다 [src: running-subagents-in-the-background].

async subagent는 이 그림을 "task queue를 든 원격 작업자"로 바꾼다. supervisor는 작업을 launch하고 즉시 task ID를 돌려받은 뒤 계속 일한다 — 사용자와 대화하거나, 다른 subagent를 더 띄우거나, 문제의 다른 부분을 진척시킨다 [src: running-subagents-in-the-background]. 결정적 차이는 subagent가 stateful이라는 점이다. 각 subagent는 자기 conversation thread를 유지하므로, supervisor는 follow-up 지시를 보내고, 진행 중에 방향을 틀고, 필요 없어진 작업을 취소할 수 있다. 이것이 "fire-and-forget"이 아니라 "fire-and-steer"라고 부르는 이유다 [src: running-subagents-in-the-background].

세 가지 정보 채널이 inline 모델에서는 모두 닫혀 있다가 async에서 열린다 — (1) user input(작업 중 방향 조정·맥락 추가), (2) 다른 작업의 결과(한 subagent 산출이 다른 subagent의 다음 행동을 결정), (3) partial progress(끝나기 전 중간 수정) [src: running-subagents-in-the-background]. inline에서는 supervisor가 막혀 있어 사용자가 말을 걸 수 없고, subagent가 동시 실행되지 못해 결과 교차수정이 없으며, turn이 all-or-nothing이라 중간 업데이트나 우아한 부분 실패 처리가 불가능하다 [src: running-subagents-in-the-background].

또 하나의 정신모델 전환은 "이질적 배포(heterogeneous deployment)"다. async subagent는 별도 process에서 자기 state로 돌고, 다른 하드웨어·다른 모델·자기만의 tool set을 유지하는 특화 원격 에이전트가 될 수 있다. 가벼운 orchestrator가 무거운 전문가들에게 위임하는 구조가 가능해지고, 보고된 바로는 수백~수천 개 subagent를 부르는 run까지 확장된다 [src: deep-agents-v0-5][src: running-subagents-in-the-background]. (durable execution·checkpoint의 정본 메커니즘은 CH-11, streaming은 CH-12, deep agents의 런타임 메커니즘 전반은 Part 3 다른 챕터를 참조.)

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  U[User] <-->|steer / 대화| S[Supervisor Agent]
  subgraph mgmt[5-tool 관리 인터페이스]
    T1[start_async_task]
    T2[check_async_task]
    T3[update_async_task]
    T4[cancel_async_task]
    T5[list_async_tasks]
  end
  S --> mgmt
  mgmt -->|Agent Protocol: threads + runs| AP{{Agent Protocol API}}
  AP -->|graph_id 또는 url| R1[Remote Subagent A\n자체 process·state·thread]
  AP --> R2[Remote Subagent B\n다른 model/hardware]
  AP --> R3[Remote Subagent N ...]
  R1 -.->|task ID로 결과 회수| S
  R2 -.-> S
```

inline 대 async의 시간축 대비를 ASCII로 보면 봉쇄가 풀리는 지점이 명확하다.

```
[inline / blocking]
supervisor: --call-->[==== subagent (1h) ====]--resume--> (그 동안 user·다른작업 모두 정지)

[async / fire-and-steer]
supervisor: --start--> taskID ──┐
            계속 일함 ↔ user 대화 │  (background)
            update ──────────────┤  [==== subagent A ====]
            start B ──> taskID ───┤  [== subagent B ==]
            check ───────────────┴─> 결과 회수 시점에 합류
```

## 코드 워크스루 (annotated)

아래는 Python `deepagents`에서 원격 async subagent를 등록하는 형태다. `subagents` 파라미터가 `AsyncSubAgent` spec을 받도록 넓어졌고, spec은 원격 에이전트를 가리킨다.

```python
from deepagents import AsyncSubAgent, create_deep_agent

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    subagents=[
        AsyncSubAgent(
            name="researcher",
            description="Performs deep research on a topic.",
            url="https://my-agent-server.dev",
            graph_id="research_agent",
        ),
    ],
)
```

위 spec은 `deep-agents-v0-5` 문서에 제시된 형태로, `AsyncSubAgent`는 기존 `SubAgent`·`CompiledSubAgent`와 자유롭게 섞을 수 있고 `create_deep_agent`가 타입을 보고 적절한 middleware로 라우팅한다 [src: deep-agents-v0-5]. 일단 구성되면 main agent는 background 작업 관리용 5개 tool을 자동으로 얻는다 [src: deep-agents-v0-5].

JS/TS 쪽에서는 LangSmith deployment를 쓸 때 에이전트를 정의하고 `langgraph.json`에 등록하기만 하면, researcher가 별도 에이전트이므로 supervisor가 async 관리 tool을 자동으로 받는다 [src: running-subagents-in-the-background].

```ts
// agents.ts
import { createAgent } from "langchain";
import { createDeepAgent } from "deepagents";

export const researcher = createAgent({
  model: "anthropic:claude-sonnet-4-6",
  instructions: "Perform deep research on the given topic.",
  tools: [searchWeb, readUrl],
});

export const agent = createDeepAgent({
  model: "anthropic:claude-opus-4-6",
  subagents: [{
    name: "researcher",
    description: "Performs deep research on a topic.",
    graphId: "researcher",
  }],
});
```

```json
// langgraph.json
{
  "dependencies": ["."],
  "graphs": {
    "researcher": "./agents.ts:researcher",
    "agent": "./agents.ts:agent"
  }
}
```

self-hosted로 전환하려면 동일 spec에 `url`만 추가해 graph ID 대신 URL로 연결한다. 서버는 Agent Protocol endpoint(thread 생성·run 실행·status polling·취소)를 구현하기만 하면 Docker container·VM·Kubernetes 어디서든 돌 수 있다 [src: running-subagents-in-the-background].

```ts
export const agent = createDeepAgent({
  model: "anthropic:claude-opus-4-6",
  subagents: [{
    name: "researcher",
    description: "Performs deep research on a topic.",
    graphId: "researcher",
    url: "http://localhost:2024", // 자체 호스팅 서버를 가리킴
  }],
});
```

`url` 필드를 생략하면 Deep Agents는 ASGI transport로 subagent와 통신하며, 이 경우 supervisor와 subagent가 같은 process에서 co-deploy되어 통신한다 [src: deep-agents-v0-5]. 위 식별자·필드명은 블로그가 보여준 사용 패턴이며, 인자 시그니처·미들웨어 라우팅의 정확한 계약은 공식 docs 캐싱이 필요하다(discovery-only).

5-tool은 supervisor의 reasoning loop 안에서 task queue처럼 자연스럽게 쓰인다 — 몇 개를 start하고, user 대화로 돌아가고, 진행을 check하고, 필요하면 course-correct한다 [src: running-subagents-in-the-background].

| Tool | 목적 |
| --- | --- |
| `start_async_task` | 원격 에이전트에 작업 launch, 즉시 task ID 반환 |
| `check_async_task` | task status polling, 완료 시 결과 회수 |
| `update_async_task` | 실행 중 task에 follow-up 지시 전송 |
| `cancel_async_task` | 실행 중 task 취소 |
| `list_async_tasks` | 추적 중 모든 task와 현재 status 나열 |

## 결정 표 · Use-When / Avoid-When

| 상황 | async subagent | inline subagent |
| --- | --- | --- |
| 작업이 분~시간 단위로 길다(deep research, 대규모 코드 분석) | Use — 봉쇄 해소가 본질 가치 [src: deep-agents-v0-5] | Avoid — supervisor가 그 시간만큼 정지 [src: running-subagents-in-the-background] |
| 작업 도중 user steering·중간 수정이 필요 | Use — stateful thread + update/cancel [src: running-subagents-in-the-background] | Avoid — turn이 all-or-nothing [src: running-subagents-in-the-background] |
| 여러 작업을 동시에 돌리고 결과를 교차수정 | Use — concurrent 실행 [src: running-subagents-in-the-background] | Avoid — 순차 실행만 가능 [src: running-subagents-in-the-background] |
| 특화 원격 에이전트(다른 model/hardware/tool)에 위임 | Use — heterogeneous deployment [src: deep-agents-v0-5] | Avoid — 같은 process·state 공유 [src: running-subagents-in-the-background] |
| 짧고 저위험한 scoped 작업, 즉시 결과 필요 | Avoid — 원격/polling 오버헤드가 과함 | Use — 단순함이 이점 [src: running-subagents-in-the-background] |
| 배포 위치를 바꿔도 supervisor 코드 불변 원함 | Use — Agent Protocol이 위치 추상화 [src: running-subagents-in-the-background] | — |

프로토콜 선택의 결정도 함께 기록한다. ACP는 editor-to-agent용 synchronous session 모델이고 현재 stdio transport만 지원해 원격 배포에 부적합하다(HTTP는 roadmap) [src: deep-agents-v0-5]. A2A는 full HTTP·native async task 모델로 기술적으로 호환되지만, async subagent가 아직 진화 중이라 빠른 iteration을 위해 보류했다 [src: deep-agents-v0-5]. Agent Protocol은 LangChain 자체 open spec이자 LangGraph Platform의 기반이고, thread+run 모델이 async 작업 모델에 직접 대응되며 managed·self-hosted 양쪽에서 동작해 채택됐다 [src: deep-agents-v0-5].

## Failure Modes & Troubleshooting

- **fire-and-forget로 오해해 결과를 영영 회수 안 함**: supervisor가 start만 하고 `check_async_task`를 호출하지 않으면 background 결과가 reasoning에 합류하지 못한다. 정신모델은 "fire-and-steer"이며 결과 회수는 명시적 check 시점에 일어난다 [src: running-subagents-in-the-background]. `list_async_tasks`로 미회수 task를 주기적으로 점검하라 [src: deep-agents-v0-5].
- **방치된 task 누적**: 더 이상 필요 없는 작업을 `cancel_async_task`로 정리하지 않으면 원격 자원이 계속 소모된다. 방향이 틀어진 작업은 끝나기 전에 cancel하거나 update로 교정하는 것이 inline의 all-or-nothing 대비 핵심 이점이다 [src: running-subagents-in-the-background].
- **stateful thread 가정 누락**: async subagent는 thread history를 보존하므로 update 시 맥락에서 이어 작업한다. 이를 stateless로 오해해 매번 전체 맥락을 다시 보내면 비효율이 생긴다 [src: deep-agents-v0-5].
- **원격 서버가 Agent Protocol endpoint 미구현**: self-hosted target이 thread 생성·run 실행·status polling·cancel endpoint를 구현하지 않으면 supervisor가 lifecycle을 관리하지 못한다 [src: running-subagents-in-the-background].
- **co-deploy/원격 혼동**: `url` 생략 시 ASGI in-process 통신, `url` 지정 시 원격이다 [src: deep-agents-v0-5]. 네트워크 격리·인증·재시도 같은 운영 세부의 정확한 동작은 discovery-only로 공식 docs 캐싱이 필요하다. 트레이싱·배포 구성·트러블슈팅 walkthrough도 마찬가지다 [src: running-subagents-in-the-background].

## Worked Example

내 가게 매니저(Store OS) 맥락에서 "주간 경쟁점 가격·리뷰 리서치 + 메뉴 원가 재계산"을 한 번에 돌리는 시나리오를 보자. supervisor가 inline으로 처리하면 리서치 30분 동안 점주가 대시보드에서 다른 질문조차 못 한다. async로 바꾸면 다음 흐름이 된다.

1. supervisor가 `start_async_task`로 `researcher`(원격, 무거운 search tool 보유)에게 경쟁점 가격 수집을 위임하고 task ID `t1`을 즉시 받는다 [src: running-subagents-in-the-background].
2. 곧바로 `start_async_task`로 두 번째 subagent에게 리뷰 감성 분석을 위임해 `t2`를 받는다 — 둘은 concurrent로 background에서 돈다 [src: deep-agents-v0-5].
3. 그 사이 점주가 "이번 주는 배달앱 가격 위주로 보자"라고 끼어든다. supervisor는 `update_async_task(t1, "배달앱 채널 가격 우선")`로 진행 중 작업을 steer한다 [src: running-subagents-in-the-background].
4. `t2` 리뷰 분석이 "주력 메뉴 품질 불만 급증"을 반환하자, 이 결과가 `t1` 가격 전략의 입력이 된다(결과 교차수정). 더 이상 무의미한 일부 범위는 `cancel_async_task`로 정리한다 [src: running-subagents-in-the-background].
5. 주기적으로 `list_async_tasks`로 상태를 보고, 완료된 task는 `check_async_task`로 결과를 회수해 최종 가격·원가 리포트로 합성한다 [src: deep-agents-v0-5].

여기서 봉쇄가 사라졌다는 점, 점주 steering이 작업 중간에 반영됐다는 점, 두 특화 에이전트가 동시에 다른 작업을 진행했다는 점이 inline 대비 직접적 이득이다. 권한·격리 같은 강제는 프롬프트가 아니라 코드/테스트로 보장해야 하며(SPEC §5.1), 이 패턴을 Store OS에 실제 도입할 때 capability 루프 테스트로 검증한다(상세 매핑은 핸드북의 eval 메커니즘 정본 Part 8 및 평가→promotion 챕터 참조).

## 근거 (Sources)
- [src: running-subagents-in-the-background]
- [src: deep-agents-v0-5]
