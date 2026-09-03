```json
{
  "id": "HB-03-custom-harness-middleware",
  "title": "커스텀 harness 만들기: create_agent + Middleware",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-01",
  "chapter": "CH-03",
  "topic_tags": [
    "loop_engineering",
    "tool_gateway"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-to-build-a-custom-agent-harness/article.md",
      "url": "https://www.langchain.com/blog/how-to-build-a-custom-agent-harness",
      "title": "how-to-build-a-custom-agent-harness",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-middleware-lets-you-customize-your-agent-harness/article.md",
      "url": "https://www.langchain.com/blog/how-middleware-lets-you-customize-your-agent-harness",
      "title": "how-middleware-lets-you-customize-your-agent-harness",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-18T23:51:51.516351+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 커스텀 harness 만들기: create_agent + Middleware

이 챕터는 "프레임워크가 주는 완제품 harness"를 쓰는 대신, **자기 task에 꼭 맞는 harness를 직접 조립**하고 싶을 때의 실전 골격을 다룬다. 핵심 도구는 두 가지다. 베이스 루프를 만드는 `create_agent`, 그리고 그 루프 안에 결정론적 동작을 끼워 넣는 **middleware**. 이 둘을 어떻게 점진적으로 쌓아 올리는지를 멘탈 모델부터 worked example까지 따라간다. middleware 훅의 호출 순서·라이프사이클 세부는 CH-04에서 깊게 다루므로, 여기서는 "무엇을 어디에 끼우는가"라는 조립 전략에 집중한다.

## 핵심 개념 (Mental Model)

가장 먼저 잡아야 할 등식은 이것이다.

> agent = model + harness [src: how-to-build-a-custom-agent-harness]

agent의 본질은 "모델이 도구를 루프 안에서 호출하며 task가 끝날 때까지 돌다가 결과를 반환하는 것"이고, harness는 그 모델을 실제 세계에 연결해 주는 **비계(scaffolding)**다 [src: how-to-build-a-custom-agent-harness]. 여기서 멘탈 모델의 두 전제가 따라온다. (1) agent는 모델에게 제공된 context만큼만 좋다, (2) harness의 임무는 **매 스텝마다 모델에게 올바른 context를 떠먹여 주는 것**이다 [src: how-to-build-a-custom-agent-harness]. 그래서 "좋은 harness를 만든다 = 주어진 task에 맞는 context를 적시에 모델에 전달하는 데 능한 harness를 만든다"가 된다.

두 번째 멘탈 모델은 **harness의 두 갈래 선택지**다. Deep Agents나 Claude Agent SDK 같은 harness는 memory·context management·sandboxing 등을 담은 **의견 있는(opinionated) middleware 스택을 미리 조립**해 둔 완제품이다. 대부분의 경우 잘 작동하고 production까지 빠르게 데려간다. 하지만 custom prompting, business logic, guardrails처럼 더 세밀한 제어가 필요한 agent는 이 완제품이 지원하지 않는 영역을 만난다 [src: how-to-build-a-custom-agent-harness]. (완제품 harness의 카탈로그·anatomy는 CH-02 참조.)

여기서 `create_agent`가 등장한다. 이것은 **의도적으로 미니멀(purposefully minimalistic)**하게 설계되었다 — 코어 agent 루프만 구현하고, customization 수단으로 **middleware를 primitive로 노출**한다 [src: how-to-build-a-custom-agent-harness]. 즉 `create_agent`는 "빈 골격"이고, 모든 맞춤은 middleware로 붙인다는 게 핵심 멘탈 모델이다.

세 번째이자 조립 전략의 뼈대인 멘탈 모델은 **task-harness fit**이다. 이는 harness가 task의 실제 요구(필요한 context, 마주칠 실패, 강제할 정책, 작동할 환경)에 얼마나 잘 맞는지를 가리킨다. customer service agent의 harness와 long-running coding agent의 harness는 완전히 다르게 생긴다 [src: how-to-build-a-custom-agent-harness]. 그래서 조립은 "있는 middleware를 다 넣기"가 아니라 "이 task가 long-running인가? task가 얼마나 복잡한가? agent의 행동이 얼마나 민감한가?"를 묻고 필요한 것만 고르는 작업이다 [src: how-to-build-a-custom-agent-harness].

middleware가 왜 "프롬프트가 아니라 middleware"인지도 멘탈 모델에 박아 두자. PII redaction, content moderation 같은 것은 모델이 무엇을 하든 **매번 결정론적으로 발화해야 하는 정책**이다. "프롬프트로 HIPAA 준수를 만들 수는 없다(You can't prompt your way to HIPAA compliance)" [src: how-middleware-lets-you-customize-your-agent-harness]. 이게 middleware의 존재 이유다.

## 아키텍처 다이어그램 (mermaid/ascii)

middleware는 agent 루프의 각 스텝 — 모델 호출 전/후, 도구 호출 전/후, agent 시작/종료 — 에 hook을 건다 [src: how-to-build-a-custom-agent-harness]. 소스에 명시된 6개 hook을 루프 위에 배치하면 다음과 같다.

```mermaid
flowchart TD
    START([invoke]) --> BA["before_agent<br/>(1회: memory 로드·리소스 연결·입력 검증)"]
    BA --> LOOP{agent loop}
    LOOP --> BM["before_model<br/>(매 모델콜 전: history trim·PII catch)"]
    BM --> WMC["wrap_model_call<br/>(모델콜 감쌈: caching·retry·dynamic model/tool 요청)"]
    WMC --> AM["after_model<br/>(응답 후·도구 실행 전: HITL의 자연스러운 자리)"]
    AM --> TOOLS{tool call?}
    TOOLS -- yes --> WTC["wrap_tool_call<br/>(도구 실행 감쌈: context 주입·결과 가로채기·게이팅)"]
    WTC --> LOOP
    TOOLS -- no --> AA["after_agent<br/>(1회: 결과 저장·알림·정리)"]
    AA --> END([result])
```

hook 정의는 소스 그대로다: `before_agent`(invocation 시 1회, memory 로드/리소스 연결/초기 입력 검증), `before_model`(매 모델 호출 전, history trim/PII catch), `wrap_model_call`(모델 호출을 end-to-end로 감쌈 — caching·retries·available tools 변경 같은 dynamic model request), `wrap_tool_call`(도구 실행을 감쌈 — context 주입·결과 가로채기·실행 게이팅), `after_model`(모델 응답 후·도구 실행 전, HITL의 가장 자연스러운 자리), `after_agent`(completion 시 1회, 결과 저장·알림·정리) [src: how-middleware-lets-you-customize-your-agent-harness].

각 middleware는 **하나의 관심사(concern)만 다루고 다른 어떤 것과도 자유롭게 합성된다** [src: how-to-build-a-custom-agent-harness]. 그래서 스택은 ascii로 이렇게 본다.

```
            create_agent  (코어 루프 — 의도적으로 미니멀)
                 │
                 ├── [ PIIMiddleware ]            ← 정책 (deterministic)
                 ├── [ SummarizationMiddleware ]  ← context overflow 방지
                 ├── [ ModelRetryMiddleware ]     ← production readiness
                 ├── [ ShellToolMiddleware ]      ← toolset (setup/teardown)
                 └── [ HumanInTheLoopMiddleware ] ← steering / approval gate
   각 조각: 단일 관심사 · 합성 가능 · 조직 내 재사용 가능
```

middleware가 customization을 붙이는 levers는 네 가지가 함께 자주 작동한다: **Deterministic Logic**(루프 특정 지점에서 발화해야 하는 business logic·policy·dynamic control), **Tools**(도구의 setup/teardown/registration 전체 라이프사이클 관리), **Custom state**(hook 간 상태 추적 — counter·flag를 agent state에 확장), **Stream handlers**(출력 스트림을 가로채 변환 — 이벤트 필터링·메타데이터 주입·라우팅) [src: how-to-build-a-custom-agent-harness].

## 코드 워크스루 (annotated)

### 1단계: 베이스 harness

소스에 등장한 유일한 구체 코드는 `create_agent` 호출이다. 이것이 빈 골격을 만든다.

```python
from langchain.agents import create_agent  # create_agent: harness를 만드는 primitive

agent = create_agent(
    model="anthropic:claude-sonnet-4-6",     # model: 코어 루프가 호출할 LLM
    tools=tools,                              # tools: 루프 안에서 호출할 도구 집합
    system_prompt="you are a helpful assistant..."  # system_prompt: 기본 지시
)
```

이 세 인자만 넘기면 "작동하는 agent"가 나온다 [src: how-to-build-a-custom-agent-harness]. instructions와 tools는 customize하기 쉬운 부분이라, `create_agent`는 system prompt와 tools를 인자로 받는다 [src: how-middleware-lets-you-customize-your-agent-harness]. 정확히 어디부터가 "쉬운 customization"이고, 여기 보이지 않는 나머지 인자(특히 middleware를 어떤 파라미터 이름으로 어떻게 넘기는지)의 **정확한 시그니처는 배정된 소스에 없다 → 공식 docs 캐싱 필요(discovery-only)**. 소스가 알려 주는 사실은 "middleware가 `create_agent`에서 customization primitive로 노출된다"는 개념까지다 [src: how-to-build-a-custom-agent-harness].

### 2단계: 결정론적 동작을 middleware로 끼우기 (의사코드)

소스는 prebuilt middleware가 어떤 hook을 구현하는지를 구체적으로 밝힌다. 이를 의사코드(pseudocode)로 드러내면 "어떤 결정론적 동작이 어느 hook에 사는가"가 보인다.

```python
# === 의사코드: 소스가 명시한 hook 구현을 개념적으로 재구성 ===
# (아래 메서드 시그니처/베이스클래스의 정확한 형태는 소스에 없음 → 공식 docs 캐싱 필요)

class AgentMiddleware:  # 커스텀 middleware는 AgentMiddleware를 subclass한다 [src: how-middleware]
    ...

# (a) compaction — context overflow 방지: before_model에서 요약
class SummarizationMiddleware(AgentMiddleware):
    def before_model(self, state):
        # message history가 특정 token threshold를 넘으면 내용을 요약한 뒤 모델에 전달
        if exceeds_token_threshold(state.messages):
            state.messages = summarize(state.messages)
        return state
    # 확장형은 wrap_tool_call을 구현해 장황한 tool 입출력을 filesystem으로 offload [src: how-middleware]

# (b) 검증/정책 — PII: before_model + after_model에서 mask/redact/hash
class PIIMiddleware(AgentMiddleware):
    def before_model(self, state):   # 모델 입력의 PII 처리
        return mask_or_redact(state)
    def after_model(self, state):    # 모델 출력·tool 출력의 PII 처리
        # 가장 critical한 상황에서는 PIIDetectionError를 raise 할 수 있다 [src: how-middleware]
        return mask_or_redact(state)

# (c) retry(continuation 성격) — 일시 실패 흡수: wrap_model_call에서 모델 API를 감쌈
class ModelRetryMiddleware(AgentMiddleware):
    def wrap_model_call(self, call):
        # retry count / backoff factor / initial delay 설정으로 rate limiting 등 대응 [src: how-middleware]
        return with_retry(call, retries=..., backoff=..., initial_delay=...)

# (d) toolset — shell: before_agent/after_agent에서 자원 init/teardown + 도구 등록
class ShellToolMiddleware(AgentMiddleware):
    def before_agent(self, ctx):  # shell 자원 초기화
        ctx.shell = open_shell()
        ctx.tools.add(shell_tool)  # 모델의 tool 목록에 shell tool 추가 [src: how-middleware]
    def after_agent(self, ctx):   # 자원 정리
        ctx.shell.close()
```

소스가 직접 보증하는 매핑은 다음과 같다: `SummarizationMiddleware`는 `before_model`을 구현하고 token threshold 초과 시 요약하며, 확장형은 `wrap_tool_call`로 verbose tool 입출력을 filesystem에 offload한다 [src: how-middleware-lets-you-customize-your-agent-harness]. `PIIMiddleware`는 `before_model`/`after_model`을 구현해 모델 입력·출력·tool 출력의 PII를 mask/redact/hash하고 가장 critical한 경우 `PIIDetectionError`를 raise한다 [src: how-middleware-lets-you-customize-your-agent-harness]. `ModelRetryMiddleware`는 `wrap_model_call`을 구현해 retry count·backoff factor·initial delay를 지원한다 [src: how-middleware-lets-you-customize-your-agent-harness]. `ShellToolMiddleware`는 `before_agent`/`after_agent`로 shell 자원을 init/teardown하고 shell tool을 추가한다 [src: how-middleware-lets-you-customize-your-agent-harness]. 또 `LLMToolSelectorMiddleware`는 `wrap_model_call`에서 빠른 LLM을 돌려 registry 중 관련 tool만 골라 바인딩, 불필요한 tool로 인한 context bloat를 줄인다 [src: how-middleware-lets-you-customize-your-agent-harness]. (위 코드의 메서드 시그니처·인자 이름의 정확한 형태는 소스에 없으므로 의사코드로 명시한다 — 공식 docs 캐싱 필요.)

### 3단계: 점진적 조립 전략

조립은 "task-harness fit"을 향해 한 조각씩 더하는 작업이다. 권장 순서는 멘탈 모델에서 도출된다.

1. **베이스 루프부터** — `create_agent(model, tools, system_prompt)`로 도는 agent를 먼저 세운다.
2. **민감도/정책 먼저** — agent 행동이 민감하면(PII·compliance) 정책 middleware를 가장 먼저 박는다. 프롬프트로 해결 불가한 영역이기 때문이다 [src: how-middleware-lets-you-customize-your-agent-harness].
3. **long-running이면 context 관리** — 세션이 길면 history가 빠르게 쌓여 context window를 넘친다. summarization/context editing을 더한다 [src: how-to-build-a-custom-agent-harness].
4. **production readiness** — 모델·tool은 예측 불가하게 실패하므로 retry·fallback·HITL을 더한다 [src: how-to-build-a-custom-agent-harness].
5. **toolset/환경** — filesystem·shell·sandbox가 필요하면 setup/teardown을 가진 toolset middleware로 붙인다 [src: how-middleware-lets-you-customize-your-agent-harness].

각 조각은 isolated라 같은 middleware를 조직의 모든 agent에 재사용할 수 있고, 새 agent는 battle-tested 동작을 재구축 없이 물려받는다 [src: how-to-build-a-custom-agent-harness].

## 결정 표 · Use-When / Avoid-When

아래 표는 소스의 capability→middleware 매핑이다 [src: how-to-build-a-custom-agent-harness].

| Capability (필요) | 왜 중요 | Middleware |
| --- | --- | --- |
| Context overflow 방지 | long-running 세션은 history가 빠르게 쌓여 context window를 넘침 | SummarizationMiddleware, ContextEditingMiddleware |
| Memory 접근·갱신 | 시작 시 지식 로드, 종료 시 기록 — 사용 경험으로 개선 | FilesystemMiddleware, MemoryMiddleware, SkillsMiddleware |
| 환경에서 행동 | 고정 toolset은 한계 — filesystem·실행환경이 창의적 해법을 엶 | ShellToolMiddleware, FilesystemMiddleware, CodeInterpreterMiddleware |
| 작업 위임 | subagent가 clean context로 하위 task 처리, todo로 진행 추적 | SubAgentMiddleware, AsyncSubAgentMiddleware, TodoListMiddleware |
| 일시적 실패 처리 | 모델·tool은 예측 불가하게 실패 — retry/backoff/fallback 필요 | ToolRetryMiddleware, ModelRetryMiddleware, ModelFallbackMiddleware |
| 정책 강제 | PII·compliance·approval gate는 매 호출 발화 — 프롬프트에 안 둔다 | PIIMiddleware, HumanInTheLoopMiddleware |
| Agent steering | 완전 자율이 늘 적절하진 않음 — 중대한 행동 전 사람 승인 대기 | HumanInTheLoopMiddleware |
| 비용 통제 | prompt caching으로 토큰 절감, call limit으로 비용 폭주 차단 | ModelCallLimitMiddleware, ToolCallLimitMiddleware, PromptCachingMiddleware |

### Use-When (커스텀 harness + middleware 조립을 택할 때)
- 완제품 harness가 지원하지 않는 **custom prompting·business logic·guardrails**가 필요할 때 [src: how-to-build-a-custom-agent-harness].
- 모델 실행 전 **항상 특정 스텝을 돌리거나**, tool 출력을 **항상 검사**해야 할 때(코어 루프 변경이 필요한 customization) [src: how-middleware-lets-you-customize-your-agent-harness].
- 프롬프트로는 보장 못 하는 **결정론적 정책**(PII·moderation·compliance)을 매번 강제해야 할 때 [src: how-middleware-lets-you-customize-your-agent-harness].
- 여러 팀이 **서로 다른 관심사를 각자 소유**하고 business logic을 코어와 분리해 조직에서 재사용하려 할 때 [src: how-middleware-lets-you-customize-your-agent-harness].

### Avoid-When (완제품 harness가 더 나은 때)
- 대부분의 일반 케이스 — Deep Agents/Claude Agent SDK 같은 사전 조립 스택이 memory·context management·sandboxing을 이미 제공하고 production까지 빠르게 데려간다 [src: how-to-build-a-custom-agent-harness]. (이때도 Deep Agents 위에 middleware를 더 얹어 customize할 수 있다 [src: how-middleware-lets-you-customize-your-agent-harness].)
- 더 robust한 토대 위에서 시작하고 싶을 때는 `create_deep_agent`에서 middleware를 쓰는 편이 낫다 [src: how-middleware-lets-you-customize-your-agent-harness].

## Failure Modes & Troubleshooting

| 증상 | 원인 (소스 근거) | 처치 |
| --- | --- | --- |
| 긴 세션에서 응답 품질 저하·중단 | message history가 쌓여 context window overflow [src: how-to-build-a-custom-agent-harness] | `before_model`에서 요약하는 SummarizationMiddleware 추가, token threshold 조정 [src: how-middleware-lets-you-customize-your-agent-harness] |
| 메인 모델콜이 무관한 tool로 비대 | 불필요한 tool로 인한 context bloat [src: how-middleware-lets-you-customize-your-agent-harness] | `wrap_model_call`에서 관련 tool만 바인딩하는 LLMToolSelectorMiddleware 적용 [src: how-middleware-lets-you-customize-your-agent-harness] |
| rate limiting / 간헐적 모델 실패로 run 중단 | 모델·tool은 예측 불가하게 실패 [src: how-to-build-a-custom-agent-harness] | `wrap_model_call`의 ModelRetryMiddleware로 retry count·backoff·initial delay 설정 [src: how-middleware-lets-you-customize-your-agent-harness]; ModelFallbackMiddleware로 대체 모델 [src: how-to-build-a-custom-agent-harness] |
| 민감 데이터가 모델/로그로 샘 | 정책을 프롬프트에 둠 — 매번 발화 보장 안 됨 [src: how-middleware-lets-you-customize-your-agent-harness] | PIIMiddleware로 `before_model`/`after_model`에서 mask/redact/hash, critical 시 PIIDetectionError [src: how-middleware-lets-you-customize-your-agent-harness] |
| 중대한 행동이 사람 검토 없이 실행 | 완전 자율이 부적절한 상황 [src: how-to-build-a-custom-agent-harness] | `after_model`(도구 실행 전)에 HumanInTheLoopMiddleware로 approval gate [src: how-middleware-lets-you-customize-your-agent-harness] |
| shell/sandbox 자원이 새거나 미초기화 | 자원에 setup/teardown 필요 [src: how-middleware-lets-you-customize-your-agent-harness] | `before_agent`/`after_agent`에서 init/teardown하는 toolset middleware(ShellToolMiddleware 등) [src: how-middleware-lets-you-customize-your-agent-harness] |
| 비용이 통제 없이 누적 | call 무제한 / 캐싱 없음 [src: how-to-build-a-custom-agent-harness] | ModelCallLimitMiddleware·ToolCallLimitMiddleware·PromptCachingMiddleware [src: how-to-build-a-custom-agent-harness] |

진단 원칙: 실패가 보이면 먼저 "이건 어느 hook의 관심사인가"를 묻고, 그 hook에 맞는 단일 관심사 middleware를 격리해 추가한다. 각 조각이 isolated하므로 한 번에 하나씩 넣고 검증하면 원인 추적이 쉽다 [src: how-to-build-a-custom-agent-harness]. hook 호출 순서나 wrap 계열 hook의 정확한 합성 의미가 의심되면 CH-04(middleware 라이프사이클)를 참조한다.

## Worked Example

**시나리오**: long-running 고객 응대 agent. 고객 PII를 다루고(민감), 세션이 길며(overflow 위험), 환불 같은 중대한 행동은 사람 승인이 필요하다. 완제품 harness가 이 셋을 정확히 강제하지 않으므로 커스텀 harness를 조립한다.

**조립 과정** (점진적, 단일 관심사씩):

```python
from langchain.agents import create_agent

# 0) 베이스 루프 — 도는 agent 먼저 [src: how-to-build]
agent = create_agent(
    model="anthropic:claude-sonnet-4-6",
    tools=tools,
    system_prompt="너는 매장 고객 응대 어시스턴트다 ...",
)

# 1) 정책 먼저: PII는 프롬프트로 못 막는다 → before_model/after_model에서 강제
#    (PIIMiddleware: mask/redact/hash, critical 시 PIIDetectionError) [src: how-middleware]
# 2) overflow 방지: 긴 세션의 history 요약 → before_model
#    (SummarizationMiddleware: token threshold 초과 시 요약) [src: how-middleware]
# 3) steering: 환불 등 중대한 행동 전 사람 승인 → after_model(도구 실행 전)
#    (HumanInTheLoopMiddleware: approval gate) [src: how-to-build, how-middleware]
# 4) production readiness: 모델 일시 실패 흡수 → wrap_model_call
#    (ModelRetryMiddleware: retry/backoff/initial delay) [src: how-middleware]
#
# 위 1~4를 middleware 스택으로 create_agent에 합성한다.
# (middleware를 넘기는 정확한 파라미터 형태는 소스에 없음 → 공식 docs 캐싱 필요)
```

**왜 이 구성인가** — task-harness fit 관점에서 각 조각이 task의 실제 요구에 1:1로 대응한다: PII(민감도)→정책 middleware, 긴 세션(context)→summarization, 환불(중대 행동)→HITL, 불안정한 모델(production)→retry [src: how-to-build-a-custom-agent-harness]. 각 middleware는 하나의 관심사만 다루고 합성 가능하므로, 같은 PII·HITL 조각을 조직의 다른 agent에도 그대로 재사용할 수 있다 [src: how-to-build-a-custom-agent-harness].

이 패턴은 실제로 LangChain이 자사 agent(GTM agent, asynchronous coding agent open-swe, no-code agent builder)를 모두 `create_agent` 위에 mission별 middleware 스택을 얹어 만든 방식과 같다 — 이 사실들은 소스가 **보고한(reported)** 내용이다 [src: how-to-build-a-custom-agent-harness]. Deep Agents 역시 `create_agent` 위에 FilesystemMiddleware·SubagentMiddleware·SummarizationMiddleware·SkillsMiddleware 등을 얹어 만든, "전적으로 create_agent 위에 세운" harness다 [src: how-middleware-lets-you-customize-your-agent-harness].

마지막 멘탈 모델 한 줄: 모델이 더 똑똑해지면 summarization·tool selection·output trimming 같은 일부는 모델 안으로 흡수되겠지만, **deterministic policy 강제·production readiness·use-case별 business logic**은 모델로 들어가지 않는다. 그건 harness에 남고, middleware가 그것을 노출하는 가장 깔끔한 방법이다 [src: how-middleware-lets-you-customize-your-agent-harness]. 그래서 "커스텀 harness = create_agent(베이스 루프) + 필요한 만큼의 middleware(결정론적 동작)"이 이 챕터의 결론이다.

## 근거 (Sources)
- [src: how-to-build-a-custom-agent-harness] — agent=model+harness, create_agent의 미니멀 철학, capability→middleware 표, task-harness fit, 4 levers, 실제 agent 사례(reported).
- [src: how-middleware-lets-you-customize-your-agent-harness] — 6개 hook 정의(before_agent/before_model/wrap_model_call/wrap_tool_call/after_model/after_agent), prebuilt middleware의 hook 구현(PII·Summarization·ModelRetry·ShellTool·LLMToolSelector), AgentMiddleware subclassing, Deep Agents 구성.
- 참고: `create_agent`의 정확한 시그니처/파라미터, middleware 주입 방식, AgentMiddleware 메서드 시그니처는 배정 소스에 없음 → **공식 docs 캐싱 필요(discovery-only)**. docs.langchain.com 링크는 discovery 전용이며 API/구현 근거로 인용하지 않는다.
- 관련 챕터: 완제품 harness 카탈로그/anatomy는 CH-02, middleware 훅 라이프사이클·호출 순서 세부는 CH-04 참조.
