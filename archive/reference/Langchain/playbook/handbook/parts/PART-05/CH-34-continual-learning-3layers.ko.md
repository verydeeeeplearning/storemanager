```json
{
  "id": "HB-34-continual-learning-3layers",
  "title": "지속 학습의 3계층: Model·Harness·Context",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-05",
  "chapter": "CH-34",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/continual-learning-for-ai-agents/article.md",
      "url": "https://www.langchain.com/blog/continual-learning-for-ai-agents",
      "title": "continual-learning-for-ai-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 지속 학습의 3계층: Model·Harness·Context

"에이전트가 시간이 지나며 똑똑해진다"는 말은 자칫 모델 weight를 다시 학습시키는 것으로만 들린다. 그러나 에이전트 시스템에서 학습은 서로 다른 세 계층에서 일어날 수 있고, 어느 계층을 건드리느냐에 따라 비용·속도·롤백 가능성·격리 경계가 전부 달라진다. 이 장은 그 세 계층 — **Model**, **Harness**, **Context** — 을 분리해서 보는 멘탈 모델을 세우고, 각 계층에서 "학습"이 실제로 어떤 절차로 일어나는지, 우리 Store OS 같은 멀티테넌트 운영 OS에서 어떤 계층을 선택해야 하는지를 정리한다. 핵심 통찰은 단순하다: 대부분의 실무 학습은 weight가 아니라 위 두 계층(Harness/Context)에서, 그리고 그 모든 흐름은 **trace**를 연료로 일어난다 [src: continual-learning-for-ai-agents].

## 핵심 개념 (Mental Model)

에이전트 시스템을 세 동심원으로 보자 [src: continual-learning-for-ai-agents].

- **Model (모델 weight 그 자체)**: 에이전트가 호출하는 LLM의 파라미터. 예를 들어 Claude Code의 경우 claude-sonnet 같은 모델이 여기에 해당한다 [src: continual-learning-for-ai-agents].
- **Harness (모델을 구동하는 골격)**: 에이전트를 돌리는 코드, 그리고 항상 하네스의 일부로 들어가는 instructions·tools. 같은 에이전트의 모든 인스턴스에 공통으로 적용된다. Claude Code라는 하네스, OpenClaw의 "Pi + scaffolding"이 그 예다 [src: continual-learning-for-ai-agents].
- **Context (하네스 밖에서 하네스를 구성하는 추가 맥락)**: instructions, skills, 심지어 tools까지. 하네스 바깥에 살면서 하네스를 configure한다. 흔히 "memory"라고도 부른다. Claude Code의 CLAUDE.md·/skills·mcp.json, OpenClaw의 SOUL.md·clawhub skills가 그 예다 [src: continual-learning-for-ai-agents].

여기서 가장 자주 오해되는 구분이 Harness 안의 instructions/skills와 Context의 instructions/skills다. 둘은 형태가 같다(시스템 프롬프트, 스킬). 차이는 "하네스의 일부인가, 설정의 일부인가"라는 소속뿐이다 [src: continual-learning-for-ai-agents]. 하네스 안의 base system prompt를 바꾸면 모든 인스턴스가 영향을 받고, Context를 바꾸면 그 Context가 붙은 특정 인스턴스(또는 테넌트)만 바뀐다. 이 경계가 곧 **blast radius(영향 반경)**와 **격리 단위**를 결정한다.

세 계층 모두에서 학습이 가능하다는 점, 그리고 학습의 입자도(granularity)를 선택할 수 있다는 점이 두 번째 축이다. Model과 Harness 학습은 보통 "에이전트 전체" 수준에서 이뤄진다. 이론적으로는 사용자별 LORA, 사용자별 하네스 코드처럼 더 잘게 쪼갤 수 있지만 실무에서는 거의 에이전트 레벨로 한다 [src: continual-learning-for-ai-agents]. 반면 Context 학습은 agent 레벨, tenant(user/org/team) 레벨로 자연스럽게 잘게 나뉘고, 셋을 섞어 쓸 수도 있다 [src: continual-learning-for-ai-agents]. (Store OS의 RLS 테넌시 경계와 그대로 맞물리는 지점이다 — 자세한 격리 계약은 PLAN_01/PLAN_06가 정본.)

## 아키텍처 다이어그램 (mermaid/ascii)

세 계층의 포함 관계와, 각 계층을 업데이트하는 학습 루프를 함께 그린다.

```mermaid
flowchart TB
  subgraph CTX["Context (하네스 밖 · 설정)"]
    direction TB
    subgraph HRN["Harness (구동 코드 + 고정 instructions/tools)"]
      direction TB
      subgraph MDL["Model (weights)"]
        M["claude-sonnet / etc"]
      end
    end
  end

  RUN["에이전트 실행 루프"] -->|로그| TR[("Traces\n전체 실행 경로")]

  TR -->|"SFT / RL(GRPO)\nPrime Intellect 등"| MDL
  TR -->|"trace를 코딩 에이전트에 제공\nharness 코드 수정 제안"| HRN
  TR -->|"offline dreaming /\nhot-path 갱신"| CTX

  MDL -.위험: catastrophic forgetting.-> MDL
```

ASCII로 본 "입자도 × 갱신 타이밍" 격자(Context 계층에 특히 해당):

```
                 agent-level        tenant-level (user/org/team)
   offline   ┌───────────────────┬──────────────────────────────┐
   (dreaming)│ SOUL.md 야간 갱신  │ Context Studio / Duet / Explorer │
             ├───────────────────┼──────────────────────────────┤
   hot-path  │ 작업 중 self-update│ 작업 중 user 지시로 memory 갱신   │
             └───────────────────┴──────────────────────────────┘
```

위 제품명(SOUL.md, Context Studio, Duet, Explorer)은 보고된 사례(reported)일 뿐 normative API가 아니다 [src: continual-learning-for-ai-agents].

## 코드 워크스루 (annotated)

소스는 블로그(패턴 증거)이므로 정확한 함수 시그니처를 규정하지 않는다. 아래는 **개념을 의사코드로 옮긴 것**이며, 실제 클래스·파라미터는 공식 docs 캐싱이 필요하다(discovery-only).

먼저 모든 계층의 연료인 trace를 수집하는 골격이다. trace는 "에이전트가 한 일의 전체 실행 경로"다.

```python
# (개념 예시 — 실제 API 시그니처는 공식 docs 캐싱 필요)
def run_agent(task, harness, context):
    trace = Trace.start(task=task)
    result = harness.run(task, config=context)   # Model을 Harness가 구동, Context가 configure
    trace.finish(result)
    trace_store.append(trace)                     # 모든 학습의 공통 입력
    return result
```

이 trace가 곧 세 갈래 학습 파이프라인의 단일 입력이라는 점이 이 글의 중심 주장이다 [src: continual-learning-for-ai-agents]. 모델을 갱신하려면 trace를 모아 외부 학습 파트너와 협업하고, 하네스를 개선하려면 같은 trace를 코딩 에이전트에 넘기며, Context를 학습하려면 하네스가 그 갱신을 지원해야 한다 [src: continual-learning-for-ai-agents].

다음은 **Harness 계층 학습**(Meta-Harness 류 패턴)의 루프다. 글에 서술된 절차 그대로 옮긴다.

```python
# Harness 최적화 루프 (개념)
def optimize_harness(tasks, harness_code):
    logs = []
    for t in tasks:
        out = run_agent(t, harness_code, context=None)   # 1) 여러 task에 대해 실행
        logs.append(evaluate(out))                        # 2) 평가
    save_to_filesystem(logs)                              # 3) 로그를 파일시스템에 적재
    proposal = coding_agent.review(logs)                  # 4) 코딩 에이전트가 trace를 보고 수정 제안
    return apply(harness_code, proposal)                  # 하네스 코드에 반영
```

이 네 단계(여러 task 실행 → 평가 → 파일시스템 적재 → 코딩 에이전트가 trace를 읽고 하네스 코드 변경 제안)는 글에 명시된 Meta-Harness 핵심 아이디어를 그대로 따른 것이다 [src: continual-learning-for-ai-agents]. LangChain 자신이 Deep Agents를 terminal bench에서 개선할 때 쓴 방식도 이 계열로 보고된다 [src: continual-learning-for-ai-agents].

마지막으로 **Context 계층 학습**은 두 가지 타이밍으로 갈린다.

```python
# (A) offline "dreaming" — 사후 배치 잡
def dream(recent_traces, scope):                # scope ∈ {agent, user, org}
    insights = extract_insights(recent_traces)  # 최근 trace에서 인사이트 추출
    update_context(scope, insights)             # 해당 scope의 Context 갱신

# (B) hot-path — 작업 도중 갱신
def maybe_remember(agent_state, signal):
    # 사용자가 "기억해"라고 지시하거나(explicit),
    # 하네스의 핵심 instruction이 스스로 기억하게 함(implicit)
    if signal.should_persist:
        update_context(signal.scope, signal.note)
```

offline 경로는 하네스 갱신과 마찬가지로 "최근 trace를 훑어 인사이트를 뽑아 Context를 고치는" 구조이며 OpenClaw가 "dreaming"이라 부르는 것이고, hot-path는 에이전트가 본 작업을 하는 도중에 메모리를 갱신하는 방식이다 [src: continual-learning-for-ai-agents]. 또 하나의 축은 "메모리 갱신이 얼마나 명시적인가" — 사용자가 기억하라고 시키는가, 아니면 하네스의 핵심 지시에 따라 에이전트가 알아서 기억하는가다 [src: continual-learning-for-ai-agents]. (메모리 정책의 정본은 Part 5, deepagents 하네스 내부 압축은 CH-22를 참조.)

## 결정 표 · Use-When / Avoid-When

| 계층 | 학습 기법(보고됨) | Use-When | Avoid-When | 입자도·blast radius |
|------|------------------|----------|-----------|--------------------|
| **Model** | SFT, RL(GRPO), 외부 학습 파트너로 trace 학습 | 에이전트 시스템 전체의 근본 역량을 끌어올려야 하고, 대량 trace·예산·재현 파이프라인이 있을 때 | 빠른 반복·롤백이 필요할 때, 테넌트별 격리가 필요할 때, catastrophic forgetting을 감당 못할 때 | 보통 agent 레벨(이론상 user별 LORA 가능, 실무엔 드묾) [src: continual-learning-for-ai-agents] |
| **Harness** | 여러 task 실행→평가→파일시스템 로그→코딩 에이전트가 trace 보고 코드 수정 (Meta-Harness 류) | 모든 인스턴스 공통의 도구·루프·고정 instruction을 개선할 때, 벤치마크로 측정 가능한 회귀를 잡을 때 | 테넌트마다 다른 동작이 필요할 때(공통 골격이 다 바뀜), 코드 변경 리뷰·롤백 절차가 없을 때 | 보통 agent 레벨(이론상 user별 하네스 가능) [src: continual-learning-for-ai-agents] |
| **Context** | offline dreaming / hot-path 갱신, explicit·implicit | 테넌트·사용자·조직마다 다른 선호·규칙을 시간에 따라 축적해야 할 때, 빠르고 격리된 학습이 필요할 때 | 모든 인스턴스 공통 행동을 바꿔야 할 때(이건 Harness 일), 하네스가 Context 갱신을 지원하지 않을 때 | agent/user/org 레벨, 섞어 쓰기 가능 [src: continual-learning-for-ai-agents] |

실무 기본값: **먼저 Context, 그다음 Harness, 마지막에 Model**. Context는 격리가 자연스럽고(테넌트 단위) 롤백이 쉬우며, Harness는 공통 회귀를 측정 가능하게 고치고, Model은 가장 비싸고 catastrophic forgetting 위험을 안는다 [src: continual-learning-for-ai-agents].

## Failure Modes & Troubleshooting

- **계층 혼동 (잘못된 계층에 쓰기)**: 테넌트별로 달라야 할 규칙을 Harness의 base system prompt에 박으면 모든 인스턴스가 오염된다. 반대로 모두에게 공통이어야 할 행동을 개별 Context에 흩뿌리면 드리프트가 생긴다. 처방: "이 변경이 모든 인스턴스에 적용돼야 하는가?"가 Yes면 Harness, No면 Context. 둘의 차이는 소속(하네스의 일부 vs 설정의 일부)뿐임을 기억한다 [src: continual-learning-for-ai-agents].
- **Catastrophic forgetting (Model 계층)**: 새 데이터/task로 갱신하면 이전에 알던 것이 퇴화한다. 이는 미해결 연구 문제로 보고된다 [src: continual-learning-for-ai-agents]. 처방: Model 갱신을 함부로 첫 수단으로 쓰지 말고, 가능하면 상위 두 계층으로 대체. 갱신 시 회귀 eval 세트를 고정(eval 메커니즘 정본은 Part 8).
- **Trace 부재/빈약**: 세 학습 흐름이 전부 trace를 연료로 한다 — trace가 없으면 어느 계층도 못 배운다 [src: continual-learning-for-ai-agents]. 처방: 실행 경로 전체를 남기는 관측을 학습보다 먼저 깐다.
- **Hot-path 메모리 오염**: 작업 도중 implicit 갱신이 잘못된 사실을 영속화하면 이후 모든 실행을 오염시킨다. 처방: explicit/implicit 갱신을 구분하고, 민감 스코프(org)는 offline dreaming + 사람 리뷰로 한정 [src: continual-learning-for-ai-agents]. Store OS에서는 PII/권한이 얽히므로 hot-path 자동 영속화에 가드레일(PLAN_06)을 둔다.
- **입자도 과욕**: 모든 사용자에게 LORA, 모든 사용자에게 별도 하네스 코드는 이론상 가능하나 실무에선 운영 비용이 폭발한다 — 글도 "거의 agent 레벨"이라고 보고한다 [src: continual-learning-for-ai-agents]. 처방: 잘게 쪼개는 학습은 Context 계층으로 몰아라.

## Worked Example

상황: Store OS의 한 매장 사장이 "월요일에는 폐기 임박 재고 알림을 오전 9시에 한 번만 보내라"고 반복해서 교정한다. 세 계층 중 무엇을 학습시킬까?

1. **계층 선택**: 이 규칙은 그 매장(테넌트)에만 해당한다. 모든 매장에 공통이 아니므로 Harness가 아니라 **Context(tenant 레벨)** 학습이다 [src: continual-learning-for-ai-agents].
2. **타이밍 선택**: 사장이 "이렇게 기억해"라고 명시적으로 지시 → **hot-path · explicit** 갱신으로 즉시 테넌트 Context에 기록. 동시에 야간 **offline dreaming**으로 최근 trace를 훑어 "월요일 9시 단일 알림 선호"를 일관된 규칙으로 정제한다 [src: continual-learning-for-ai-agents].
3. **연료 확인**: 갱신은 그 사장의 실행 trace에서 인사이트를 추출해 만들어진다 — trace 수집이 선결 조건이다 [src: continual-learning-for-ai-agents].
4. **격리 확인**: tenant 레벨 Context이므로 옆 매장에는 영향이 없다(섞어 쓰기 가능). 같은 흐름으로 org 레벨(프랜차이즈 본사 정책) Context를 별도로 둘 수도 있다 [src: continual-learning-for-ai-agents].
5. **무엇을 하지 않을까**: 이걸 Model 재학습으로 처리하면 비용·forgetting 위험이 과하고, Harness 코드에 박으면 모든 매장에 새는 변경이 된다. 두 경로 모두 부적절 [src: continual-learning-for-ai-agents].

만약 교정이 "특정 매장 선호"가 아니라 "모든 매장에서 알림 도구가 중복 발송하는 버그"였다면, 그때는 Context가 아니라 **Harness 계층**으로 — 여러 task를 돌려 trace를 파일시스템에 모으고 코딩 에이전트에 그 trace를 줘 하네스 코드 수정을 제안받는 Meta-Harness 루프로 — 고친다 [src: continual-learning-for-ai-agents].

## 근거 (Sources)
- [src: continual-learning-for-ai-agents] — 세 계층(Model·Harness·Context) 정의와 매핑 예시(Claude Code, OpenClaw), 각 계층 학습 기법, catastrophic forgetting, Meta-Harness 류 하네스 최적화 루프, Context의 입자도(agent/tenant)와 offline "dreaming"/hot-path·explicit/implicit 갱신, 그리고 모든 흐름이 trace를 핵심 연료로 한다는 주장. (블로그 = 패턴/아키텍처 증거이며 normative API 아님. 인용된 제품·플랫폼명은 보고된 사례.)
