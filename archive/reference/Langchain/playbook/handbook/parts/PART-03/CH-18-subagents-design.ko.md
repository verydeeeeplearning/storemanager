```json
{
  "id": "HB-18-subagents-design",
  "title": "Subagents 설계: context 격리·general-purpose·베스트프랙티스",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-03",
  "chapter": "CH-18",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-multi-agent-applications-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/building-multi-agent-applications-with-deep-agents",
      "title": "building-multi-agent-applications-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/running-subagents-in-the-background/article.md",
      "url": "https://www.langchain.com/blog/running-subagents-in-the-background",
      "title": "running-subagents-in-the-background",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Subagents 설계: context 격리·general-purpose·베스트프랙티스

Subagent는 "더 똑똑한 모델"을 추가하는 장치가 아니라, **context를 분리하는 엔지니어링 패턴**이다. supervisor agent가 범위가 좁은(scoped) 작업을 별도 agent에게 위임하고, 그 agent는 자기만의 context window에서 일을 끝낸 뒤 요약만 돌려준다 [src: running-subagents-in-the-background]. 이 챕터는 왜 격리가 성능 문제인지, general-purpose subagent가 왜 기본 무기인지, 좋은 description/system_prompt/tool-set이 왜 라우팅 품질을 좌우하는지, 그리고 inline 방식이 긴 작업에서 무너지는 지점과 async(background) 위임이 그것을 어떻게 보완하는지를 다룬다. 런타임 durable execution·checkpoint 정본은 CH-11, streaming 정본은 CH-12, Skills 정본은 CH-82를 참조한다 — 여기서는 subagent 설계 자체에 집중한다.

## 핵심 개념 (Mental Model)

subagent가 푸는 근본 문제는 **context bloat**다. agent가 작업을 진행하면서 context window가 가득 차는 현상이다 [src: building-multi-agent-applications-with-deep-agents]. 모델은 context가 채워질수록 작업 완수 능력이 떨어진다 — 이 고-context 영역을 일부 연구자는 "context rot", 실무자는 "dumb zone"이라 부르며, subagent는 main agent의 context를 격리해 이 영역으로 빠르게 진입하는 것을 막는다 [src: building-multi-agent-applications-with-deep-agents]. agent가 웹 검색이나 파일 읽기를 수십 번 하면 중간 결과로 context가 차오른다. subagent는 자기 context window에서 그 탐색을 모두 수행하고, main agent에는 20번의 tool call이 아니라 **최종 결과만** 돌려준다 [src: building-multi-agent-applications-with-deep-agents].

이 패턴이 작동하는 두 가지 이유는 다음과 같다. 첫째, **agent는 작업이 작게 쪼개질 때 더 잘한다** — supervisor가 문제를 이해하고 작업을 조직한 뒤 worker를 조율한다. 둘째, **작은 작업의 모든 정보가 큰 목표에 중요하지는 않다** — 독립적인 agent run으로 분리하면 불필요한 context를 supervisor에서 숨길 수 있다 [src: running-subagents-in-the-background].

subagent를 쓸 네 가지 트리거는: **context 보존**(다단계 탐색이 main context를 어지럽힐 때, 예: 코드베이스 탐색), **specialization**(도메인 특화 지시·tool, 팀별로 다른 vertical을 전담), **multi-model**(main과 다른 모델 사용, 예: 저지연을 위한 작은 모델), **parallelization**(동시 실행으로 latency 감소)이다 [src: building-multi-agent-applications-with-deep-agents].

여기서 중요한 멘탈 모델 전환이 있다. **전통적(inline) subagent는 부모 agent의 함수에 가깝다** — 같은 프로세스·같은 state를 공유하고 supervisor의 실행 루프 안에서만 존재한다. 반면 **async subagent는 개별 주소를 가진 별도 agent로 취급**되어 자기 프로세스·자기 state로 돌고, 수백~수천 개 run으로 확장될 수 있다 [src: running-subagents-in-the-background]. 이 차이가 다음 절의 아키텍처를 가른다.

## 아키텍처 다이어그램 (mermaid/ascii)

inline subagent: supervisor는 tool call 한 번으로 위임하고, 응답이 올 때까지 **블로킹**된다.

```mermaid
flowchart TD
  U[User] --> S[Supervisor agent<br/>main context]
  S -- "task(name=..., task=...)" --> SA[Subagent<br/>own context window]
  SA -- "20 tool calls internally" --> SA
  SA -- "summary only" --> S
  S --> U
  classDef iso fill:#eef,stroke:#88a;
  class SA iso;
```

async(background) subagent: supervisor는 task를 던지고 **task ID를 즉시 받아** 다른 일을 계속한다. subagent는 별도 프로세스에서 stateful하게 돈다 [src: running-subagents-in-the-background].

```
   ┌──────────────┐   start_async_task   ┌───────────────────┐
   │  Supervisor  │ ───────────────────▶ │  Async subagent   │
   │  (not blocked)│ ◀─── task_id ─────── │  (own process/    │
   │              │                       │   own state/thread)│
   │  talk to user│   check_async_task    │                   │
   │  start more  │ ◀────── status ─────▶ │  running...       │
   │  course-correct│  update_async_task  │                   │
   │              │ ───────────────────▶ │  (fire-and-steer) │
   │              │   cancel_async_task   │                   │
   │              │ ───────────────────▶ │                   │
   └──────────────┘   list_async_tasks    └───────────────────┘
                  via Agent Protocol (framework-agnostic API)
```

async 경로는 in-process 함수 호출이 아니라 **Agent Protocol** — thread 생성, run 시작, status polling, update 전송, 장기 메모리 관리를 위한 표준 endpoint를 정의하는 framework-agnostic API 명세 — 위에 세워진다 [src: running-subagents-in-the-background].

## 코드 워크스루 (annotated)

가장 단순한 inline subagent는 dictionary로 정의해 `create_deep_agent()`에 넘긴다. 아래 코드의 정확한 시그니처/키 이름은 공식 docs 캐싱이 필요(discovery-only)하지만, **패턴 형태**는 소스에서 확인된다 [src: building-multi-agent-applications-with-deep-agents].

```python
from deepagents import create_deep_agent

research_subagent = {
    "name": "research-agent",
    "description": "Used to research more in depth questions",
    "system_prompt": "You are a great researcher",
    "tools": [internet_search],
    "model": "openai:gpt-4o",  # 선택: main agent 모델 override
}

agent = create_deep_agent(
    model="claude-sonnet-4-5-20250929",
    subagents=[research_subagent],
)
```

여기서 `description`은 단순 문서가 아니라 **라우팅 신호**다 — main agent가 어떤 subagent를 부를지 description으로 결정하기 때문에, 좋은 description("재무 데이터를 분석하고 신뢰도 점수와 함께 투자 인사이트를 생성")과 나쁜 description("finance 관련 일 함")이 라우팅 품질을 가른다 [src: building-multi-agent-applications-with-deep-agents]. `system_prompt`는 tool 사용 가이드와 출력 형식 요구사항을 포함해 상세하게 쓰되, "깨끗한 context를 위해 500단어 이하"처럼 **출력 길이를 제약**해 격리의 이득을 지킨다 [src: building-multi-agent-applications-with-deep-agents]. `tools`는 최소화한다 — email subagent에는 `send_email`·`validate_email`만 주고 `web_search`·`database_query` 같은 무관한 tool은 빼야 한다 [src: building-multi-agent-applications-with-deep-agents].

별도 specialization이 필요 없는 순수 context 격리에는 built-in **general-purpose subagent**가 정답이다. main agent의 system prompt·tool·model을 그대로 미러링하므로, main이 직접 10번 검색해 context를 채우는 대신 위임만 하면 된다 [src: building-multi-agent-applications-with-deep-agents]. 호출 형태는 다음과 같다.

```python
# main이 직접 검색하지 않고 격리된 worker에게 위임 → 요약만 회수
task(name="general-purpose", task="Research quantum computing trends")
```

async subagent로 넘어가면, 단일 블로킹 tool 대신 **task queue처럼 동작하는 관리 tool 세트**가 supervisor에게 주어진다 [src: running-subagents-in-the-background]. 이름과 목적은 다음과 같다.

```
start_async_task   # 원격 agent에 task 시작, task ID 즉시 반환
check_async_task   # status polling, 완료 시 결과 회수
update_async_task  # 실행 중 task에 후속 지시 전송 (course-correct)
cancel_async_task  # 실행 중 task 취소
list_async_tasks   # 추적 중인 모든 task와 status 나열
```

JS 쪽에서 async subagent는 spec을 `subagents` 리스트에 끼워 넣기만 하면 되고 inline과 자유롭게 섞을 수 있다. researcher를 별도 agent로 등록하면(`graphId` 지정) supervisor는 위 관리 tool을 자동으로 얻는다 [src: running-subagents-in-the-background].

```javascript
export const agent = createDeepAgent({
  model: "anthropic:claude-opus-4-6",
  subagents: [{
    name: "researcher",
    description: "Performs deep research on a topic.",
    graphId: "researcher",          // managed: langgraph.json에 등록
    // url: "http://localhost:2024", // self-hosted: graphId 대신 URL로 연결
  }],
});
```

managed 경로는 `langgraph.json`의 `graphs`에 `researcher`/`agent`를 등록하고, self-hosted 경로는 동일 subagent가 Agent Protocol endpoint(thread 생성·run 시작·status polling·취소)를 구현한 서버를 `url`로 가리키게 한다 — Docker·VM·Kubernetes 어디서든 돌 수 있다 [src: running-subagents-in-the-background]. 정확한 필드명·프레임워크 클래스 시그니처는 공식 docs 캐싱이 필요(discovery-only)하다. managed/deploy/fleet 같은 플랫폼 운영 측면은 Part 10이 정본이며, 여기서는 위임 메커니즘만 다룬다.

## 결정 표 · Use-When / Avoid-When

| 상황 / 필요 | 선택 | 근거 |
| --- | --- | --- |
| 복잡한 다단계 작업 위임, main context 보호 | **subagent (inline)** | context isolation [src: building-multi-agent-applications-with-deep-agents] |
| specialization 없는 순수 context 격리 | **general-purpose subagent** | main 능력 미러링, 설정 최소 [src: building-multi-agent-applications-with-deep-agents] |
| 도메인 특화 지시·tool, 팀별 vertical | **subagent + focused tool set** | specialization [src: building-multi-agent-applications-with-deep-agents] |
| main과 다른 모델(저지연·저비용) | **subagent + model override** | multi-model [src: building-multi-agent-applications-with-deep-agents] |
| 작업이 1시간씩 걸려 상호작용이 막힘 | **async subagent** | deadlock 해소, fire-and-steer [src: running-subagents-in-the-background] |
| 작업 중 user steering·중간 교정 필요 | **async subagent + update_async_task** | inline은 all-or-nothing [src: running-subagents-in-the-background] |
| 수백~수천 run으로 확장 | **async subagent (별도 프로세스)** | 개별 주소·자기 state [src: running-subagents-in-the-background] |
| 절차/지시 재사용, 큰 tool 세트의 token bloat 회피 | **Skills (CH-82 정본)** | subagent와 직교, 병용 가능 [src: building-multi-agent-applications-with-deep-agents] |

**Avoid-When:** 작고 빠른 단발 작업에 async를 쓰면 task ID polling·프로세스 분리 오버헤드만 늘어난다 — 그런 경우 inline이 적합하다 [src: running-subagents-in-the-background]. tool을 과다 부여하면(unfocused tool set) subagent의 판단이 흐려지고 격리 이득이 깎인다 [src: building-multi-agent-applications-with-deep-agents]. 또한 subagent를 "더 똑똑하게 만드는 장치"로 오해하면 안 된다 — 본질은 context 격리/위임이다.

## Failure Modes & Troubleshooting

- **Supervisor deadlock.** inline subagent는 supervisor에게 주어진 tool로 호출되는데, tool call이 응답될 때까지 supervisor는 다른 것을 추론할 수 없다. subagent가 1시간 걸리면 그동안 agent와 상호작용이 불가능하다 [src: running-subagents-in-the-background]. → 긴 작업은 async로 전환해 task ID를 받고 supervisor를 풀어준다.
- **새 정보를 조율할 수 없음.** inline에서는 (1) user steering, (2) 다른 worker 결과의 cross-pollination, (3) 중간 진척 기반 course-correct 세 채널이 모두 막힌다 — supervisor는 subagent를 쏘고 "잘 되길 바랄" 수밖에 없다 [src: running-subagents-in-the-background]. → async의 `update_async_task`로 mid-task 지시, 동시 실행으로 결과 상호 참조.
- **All-or-nothing turn.** inline subagent의 turn은 전부 아니면 전무라 부분 실패를 우아하게 처리하거나 중간 업데이트를 보낼 방법이 없다 [src: running-subagents-in-the-background]. → async는 stateful thread를 유지해 부분 진척·취소·재지시가 가능하다.
- **잘못된 라우팅.** main agent가 엉뚱한 subagent를 부르면 description이 모호한 경우가 많다. "Does finance stuff" 같은 description을 피하고 입력·출력·신뢰도까지 명시한다 [src: building-multi-agent-applications-with-deep-agents].
- **요약이 비대해 context 이득 소멸.** subagent가 장문을 돌려주면 격리 효과가 줄어든다. system_prompt에 출력 형식·단어 수 상한을 박아 "깨끗한 context"를 강제한다 [src: building-multi-agent-applications-with-deep-agents].
- **self-hosted 연결 실패.** `url` 기반 subagent는 Agent Protocol endpoint(thread 생성·run 시작·status polling·취소)를 모두 구현해야 supervisor가 lifecycle을 관리할 수 있다 — 누락 시 polling/취소가 깨진다 [src: running-subagents-in-the-background]. 정확한 endpoint 스펙·에러 코드는 공식 docs/Agent Protocol 명세 캐싱이 필요(discovery-only)하다.

## Worked Example

리서치-집약 supervisor를 단계적으로 설계해 본다.

1. **inline general-purpose로 시작.** main agent가 양자컴퓨팅 트렌드를 조사해야 한다. 직접 10번 검색하면 context가 차오르므로 `task(name="general-purpose", task="Research quantum computing trends")`로 위임한다. subagent가 내부에서 모든 검색을 수행하고 요약만 돌려주어 main context는 깨끗하게 유지된다 [src: building-multi-agent-applications-with-deep-agents].
2. **specialization 추가.** 재무 분석이 반복되면 전용 subagent를 만든다. description은 "재무 데이터를 분석하고 신뢰도 점수와 함께 투자 인사이트를 생성", tools는 재무 관련만, system_prompt는 출력 형식(요약 2~3문단·핵심 bullet·출처)과 500단어 상한을 명시한다 [src: building-multi-agent-applications-with-deep-agents].
3. **multi-model로 비용 최적화.** 단순 분류용 subagent에는 작은 모델을 `model`로 override해 latency·비용을 낮춘다 [src: building-multi-agent-applications-with-deep-agents].
4. **긴 작업을 async로 승격.** 심층 리서치가 한 시간씩 걸려 supervisor가 막히기 시작하면 researcher를 별도 agent로 등록(`graphId`)하고 async spec으로 바꾼다. 이제 supervisor는 `start_async_task`로 리서치를 던지고 task ID를 받은 뒤, user와 대화하거나 다른 subagent를 추가로 띄운다. 도중에 우선순위가 바뀌면 `update_async_task`로 방향을 틀고("fire-and-steer"), 불필요해진 작업은 `cancel_async_task`로 정리하며, `list_async_tasks`/`check_async_task`로 진척을 확인한다 [src: running-subagents-in-the-background].
5. **배포 유연성 확보.** managed가 필요하면 `langgraph.json`에 등록해 LangSmith deployment로, 완전한 제어가 필요하면 Agent Protocol을 구현한 self-hosted 서버를 `url`로 가리킨다 — supervisor는 subagent가 어디 사는지 신경 쓰지 않고 동일 인터페이스로 lifecycle을 관리한다 [src: running-subagents-in-the-background].
6. **Skills와 병용.** 절차(예: 배포 단계)는 Skills로 정의하고 subagent가 그 Skill을 읽어 자기 context를 관리하게 한다 — subagent가 복잡한 다단계 실행을, Skills가 절차 재사용을 맡는다 [src: building-multi-agent-applications-with-deep-agents]. Skills 메커니즘 정본은 CH-82다.

이 진화 경로의 교훈은 명확하다: **context 관리를 위해 subagent로 시작하고, 긴 작업에는 async로 승격하라.** 멀티-agent 패턴은 복잡할 필요가 없으며, 올바른 추상화(plumbing을 위한 middleware, invocation을 위한 tool calling) 위에서 단순한 building block이 된다 [src: building-multi-agent-applications-with-deep-agents].

## 근거 (Sources)
- [src: building-multi-agent-applications-with-deep-agents] — subagent의 context bloat/격리 동기, general-purpose subagent, description/system_prompt/tool-set 베스트프랙티스, subagent×Skills 병용.
- [src: running-subagents-in-the-background] — inline subagent의 deadlock/조율 한계, async(background) 위임, 관리 tool 세트(start/check/update/cancel/list), Agent Protocol 기반 managed/self-hosted 배포.
