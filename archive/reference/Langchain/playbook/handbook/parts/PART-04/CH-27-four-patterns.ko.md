```json
{
  "id": "HB-27-four-patterns",
  "title": "네 가지 패턴: Subagents·Skills·Handoffs·Router",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-04",
  "chapter": "CH-27",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/choosing-the-right-multi-agent-architecture/article.md",
      "url": "https://www.langchain.com/blog/choosing-the-right-multi-agent-architecture",
      "title": "choosing-the-right-multi-agent-architecture",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 네 가지 패턴: Subagents·Skills·Handoffs·Router

멀티 에이전트로 넘어가기 전, 먼저 마음에 새길 한 가지: 대부분의 에이전트 과제는 잘 설계된 도구를 가진 단일 에이전트로 가장 잘 풀린다. 단일 에이전트는 만들기·추론하기·디버깅하기가 더 단순하므로 여기서 출발해야 한다 [src: choosing-the-right-multi-agent-architecture]. 그럼에도 기능이 늘어나면서 두 가지 제약 — 컨텍스트 관리(context management)와 분산 개발(distributed development) — 이 임계점을 넘으면 멀티 에이전트가 비로소 옳은 선택지가 된다. 이 챕터는 그 임계점 이후에 등장하는 네 가지 기반 패턴 — **Subagents·Skills·Handoffs·Router** — 을 한 화면에 놓고, 각 패턴이 작업 조정·상태 관리·순차적 잠금 해제를 어떻게 다르게 다루는지, 그리고 무엇을 기준으로 고를지를 정리한다. 이 패턴들의 런타임 메커니즘 세부(durable execution은 CH-11, streaming은 CH-12, Skills 정본은 CH-82)는 각 정본 챕터를 cross-ref한다.

## 핵심 개념 (Mental Model)

멀티 에이전트가 정당화되는 출발점은 성능이 아니라 **두 제약**이다 [src: choosing-the-right-multi-agent-architecture]. (1) **컨텍스트 관리**: 능력마다 필요한 전문 지식이 단일 프롬프트에 편하게 들어가지 않는다. 컨텍스트 창이 무한하고 지연이 0이라면 모든 정보를 앞에 다 넣으면 되지만, 현실에서는 에이전트가 일하는 동안 필요한 정보만 선택적으로 드러내는 전략이 필요하다. (2) **분산 개발**: 능력마다 다른 팀이 독립적으로 개발·유지하며 경계와 소유권이 분명해야 하는데, 단일 거대 프롬프트는 팀 경계를 넘어가면 관리가 어려워진다.

이 두 제약을 축으로 네 패턴을 구분하면 다음과 같다 [src: choosing-the-right-multi-agent-architecture].

- **Subagents (중앙집중 조정)**: 슈퍼바이저(supervisor) 에이전트가 전문 subagent들을 **도구처럼 호출**한다. 메인 에이전트가 대화 컨텍스트를 보유하고 subagent는 무상태(stateless)라서 강한 컨텍스트 격리(context isolation)를 준다. 모든 라우팅이 메인을 통과하는 중앙집중 제어다.
- **Skills (점진적 공개, progressive disclosure)**: 단일 에이전트가 전문 프롬프트·지식을 **온디맨드로 로드**한다. 시작 시점에는 skill 이름과 설명만 알고, 관련해질 때 전체 컨텍스트를 끌어온다. 기술적으로는 단일 에이전트이지만 동적으로 페르소나를 채택한다는 점에서 준(quasi)-멀티 에이전트로 분류된다.
- **Handoffs (상태 기반 전환)**: 활성 에이전트가 대화 맥락에 따라 동적으로 바뀐다. 각 에이전트가 handoff 도구를 호출해 상태를 갱신하고, 그 상태가 다음 활성 에이전트(또는 같은 에이전트의 system prompt/도구 변경)를 결정한다. 상태가 턴을 넘어 살아남아 순차 워크플로를 가능케 한다.
- **Router (병렬 분배·합성)**: 라우팅 단계가 입력을 분류·분해하고 0개 이상의 전문 에이전트를 **병렬 호출**한 뒤 결과를 하나의 응답으로 합성한다. 보통 무상태로, 요청마다 독립 처리한다.

핵심 직관: **Subagents/Router는 병렬·격리에 강하고, Skills/Handoffs는 직접 대화·상태 유지에 강하다.** Skills와 Subagents는 둘 다 분산 개발 친화적이지만, 비용 곡선이 정반대다 — Skills는 컨텍스트가 대화 이력에 누적되어 후속 호출에서 토큰이 불어나고(token bloat), Subagents는 매 호출이 격리되어 비용이 일정한 대신 메인을 거치는 추가 모델 호출이 든다 [src: choosing-the-right-multi-agent-architecture].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    subgraph S1[Subagents - centralized orchestration]
      U1[User] --> M[Main / Supervisor]
      M -->|tool call| A1[Subagent A]
      M -->|tool call| A2[Subagent B]
      A1 -->|result| M
      A2 -->|result| M
      M --> U1
    end

    subgraph S2[Skills - progressive disclosure]
      U2[User] --> G[Single Agent]
      G -.->|load on demand| K1[(skill: names+desc)]
      K1 -.->|full context| K2[(skill files: deep detail)]
      G --> U2
    end
```

```text
Handoffs (state-driven transitions)        Router (parallel dispatch + synthesis)
  User <─> Agent_Intake                       User ──> Router (classify/decompose)
            │ handoff() updates STATE                    ├──> Vertical Agent 1 ─┐
            ▼                                            ├──> Vertical Agent 2 ─┤ (parallel)
          Agent_Verify   (state survives turns)          └──> Vertical Agent 3 ─┘
            │ handoff()                                          │
            ▼                                                    ▼
          Agent_Checkout <─> User                       Router synthesizes ──> User
```

Subagents에서 화살표가 항상 메인으로 되돌아오는 점(추가 호출의 원천), Skills에서 점선이 "필요할 때만" 깊은 디테일로 내려가는 3단 공개, Handoffs에서 STATE가 세로축으로 살아남는 점, Router에서 가로 팬아웃(fan-out) 뒤 합성으로 수렴하는 점이 각 패턴의 정체성이다 [src: choosing-the-right-multi-agent-architecture].

## 코드 워크스루 (annotated)

아래는 패턴의 **형태(shape)** 를 보이기 위한 개념 스케치다. 정확한 클래스·함수 시그니처·데코레이터·생성자 인자는 이 블로그 근거 범위 밖이며, 공식 docs 캐싱이 필요한 discovery-only 영역이다. 여기서는 구조만 읽는다.

```python
# (1) Subagents: 메인이 subagent를 "도구"로 호출, 결과는 메인으로 회수
def main_agent(user_msg, state):
    plan = llm_decide(user_msg)          # 어떤 subagent를, 어떤 입력으로
    results = []
    for task in plan.parallel_tasks:     # 병렬 호출 가능
        results.append(call_subagent(task.name, task.input))  # subagent는 stateless
    return llm_synthesize(results)       # 결과가 메인을 통과 -> 추가 1콜
```

위 구조는 모든 라우팅이 메인을 통과하는 중앙집중 제어와, subagent가 과거 상호작용을 기억하지 않는 무상태성을 그대로 드러낸다 — 그래서 강한 컨텍스트 격리를 얻는 대신 상호작용마다 모델 호출이 하나 더 든다 [src: choosing-the-right-multi-agent-architecture].

```python
# (2) Skills: 시작엔 이름/설명만, 관련해지면 전체 로드 (progressive disclosure)
SKILL_INDEX = {"sql": "DB 질의 작성", "design": "UI 톤 가이드"}  # 이름+설명만

def skill_agent(user_msg, history):
    name = pick_skill(user_msg, SKILL_INDEX)   # 1단: 이름/설명으로 선택
    ctx  = load_skill_full(name)               # 2단: 전체 instructions 로드
    # 3단: skill 내부 추가 파일은 필요해질 때만 추가로 발견/로드
    return llm(user_msg, history + ctx)        # ctx가 history에 누적됨(토큰 증가 원인)
```

이 구조의 트레이드오프는 명확하다: skill을 로드할수록 컨텍스트가 대화 이력에 쌓여 후속 호출의 토큰이 불어나지만, 단일 에이전트라 사용자와의 직접 상호작용은 내내 단순하게 유지된다 [src: choosing-the-right-multi-agent-architecture]. Skills의 정본 메커니즘은 CH-82를, deepagents 내부 압축은 CH-22를 본다.

```python
# (3) Handoffs: handoff 도구가 STATE를 갱신 -> 다음 활성 에이전트 결정
def agent_step(active, user_msg, state):
    out = run(active, user_msg, state)
    if out.handoff:                      # 도구 호출로 전이 신호
        state["active"] = out.handoff.target   # 또는 같은 에이전트의 prompt/tools 교체
    return out, state                    # state는 턴을 넘어 보존 -> 순차 제약 가능
```

handoff 도구가 다음 활성 에이전트를 정하는 상태를 갱신하고 그 상태가 대화 턴을 가로질러 살아남기 때문에, 선행 조건이 충족된 뒤에야 능력이 잠금 해제되는 순차 워크플로가 자연스럽게 구현된다 [src: choosing-the-right-multi-agent-architecture]. 단, 가장 상태 의존적인 패턴이라 상태 관리에 주의가 필요하다.

```python
# (4) Router: 분류/분해 -> 병렬 호출 -> 합성, 보통 stateless
def router(query):
    parts = classify_and_decompose(query)       # 입력을 버티컬별로 분해
    answers = run_parallel([dispatch(p) for p in parts])  # 0..N개 병렬
    return synthesize(answers)                   # 일관된 응답으로 합성
```

Router는 보통 무상태라 요청당 성능이 일정한 대신 대화 이력이 필요하면 라우팅 오버헤드가 반복되는데, 이는 라우터를 상태 보유 대화 에이전트 안의 도구로 감싸 완화할 수 있다 [src: choosing-the-right-multi-agent-architecture].

## 결정 표 · Use-When / Avoid-When

요구사항을 패턴에 매칭하는 1차 기준은 다음과 같다 [src: choosing-the-right-multi-agent-architecture].

| 패턴 | Use-When (적합) | Avoid-When (회피) |
| --- | --- | --- |
| **Subagents** | 다수의 구별되는 도메인(calendar/email/CRM), 중앙집중 워크플로 제어 + 병렬 실행 필요, subagent가 사용자와 직접 대화할 필요 없음 | 한 번의 단발 요청에서 비용 최소화가 최우선일 때(메인 경유로 +1 콜), subagent가 사용자와 직접 대화해야 할 때 |
| **Skills** | 단일 에이전트가 가능한 전문화가 많을 때, 능력 간 제약을 강제할 필요가 없을 때, 팀별로 다른 skill을 유지(coding/creative assistant) | 능력 간 제약 강제가 필요할 때, 대용량 도메인 다수를 한 대화에 올려 토큰이 폭증할 때 |
| **Handoffs** | 단계적으로 정보를 수집하는 고객 지원, 다단계 대화 경험, 선행 조건 충족 후에만 능력이 열리는 순차 제약 | 여러 도메인을 동시 병렬 조회해야 할 때(순차 실행 강제), 병렬 도구 호출의 이점을 살려야 할 때 |
| **Router** | 구별되는 버티컬(별도 지식 도메인), 여러 소스를 병렬 질의 후 합성(엔터프라이즈 지식베이스, 멀티버티컬 지원) | 대화 이력이 중요한데 라우팅 오버헤드 반복이 부담일 때(도구로 감싸 완화 가능) |

능력 매트릭스(별점은 보고된 상대 강도, reported) [src: choosing-the-right-multi-agent-architecture]:

| 패턴 | 분산 개발 | 병렬화 | 멀티홉 | 직접 사용자 상호작용 |
| --- | --- | --- | --- | --- |
| Subagents | ★★★★★ | ★★★★★ | ★★★★★ | ★ |
| Skills | ★★★★★ | ★★★ | ★★★★★ | ★★★★★ |
| Handoffs | — | — | ★★★★★ | ★★★★★ |
| Router | ★★★ | ★★★★★ | — | ★★★ |

성능 요약(보고된 워크로드 특성별 적합, reported) [src: choosing-the-right-multi-agent-architecture]:

| 패턴 | 단발 요청 | 반복 요청 | 병렬 실행 | 대용량 컨텍스트 도메인 |
| --- | --- | --- | --- | --- |
| Subagents | — | — | ✅ | ✅ |
| Skills | ✅ | ✅ | — | — |
| Handoffs | ✅ | ✅ | — | — |
| Router | ✅ | — | ✅ | ✅ |

deepagents는 subagents+skills를 조합한 즉시 사용 가능한 구현을 제공한다고 보고된다 — 런타임 메커니즘은 Part 3, 플랫폼 운영(managed/deploy/fleet)은 Part 10을 본다 [src: choosing-the-right-multi-agent-architecture].

## Failure Modes & Troubleshooting

- **무엇이든 멀티로 시작하는 과조기 도입.** 가장 흔한 실패다. 단일 에이전트 + 좋은 프롬프트 엔지니어링에서 출발하고, 에이전트를 추가하기 전에 도구를 먼저 추가하라. 명확한 한계에 부딪힐 때만 멀티 패턴으로 졸업하라 [src: choosing-the-right-multi-agent-architecture]. 증상: 도메인이 사실상 하나인데 슈퍼바이저+subagent로 +1 콜만 더 쓰는 구조.
- **Subagents의 지연·토큰 세금을 잊음.** 결과가 메인으로 돌아오기 때문에 상호작용마다 모델 호출이 하나 더 든다. 단발 시나리오에서 Subagents=4콜 vs 나머지=3콜로 보고된다 [src: choosing-the-right-multi-agent-architecture]. 단발·저지연이 목표라면 다른 패턴을 고려하라.
- **Skills의 토큰 누적(token bloat).** skill을 로드할수록 컨텍스트가 대화 이력에 쌓인다. 멀티도메인 시나리오에서 Skills가 호출 수는 적어도 토큰이 가장 높게(~15K) 보고되었고, Subagents 대비 약 67% 더 많은 토큰을 처리한 것으로 보고된다 [src: choosing-the-right-multi-agent-architecture]. 대용량 도메인 다수를 한 대화에 올리지 말라.
- **Handoffs로 병렬 멀티도메인을 시도.** Handoffs는 순차 실행이라 여러 도메인 동시 상담에 병렬 도구 호출을 못 쓴다 — 멀티도메인 시나리오에서 7+ 콜로 보고된다 [src: choosing-the-right-multi-agent-architecture]. 동시 조회가 필요하면 Router/Subagents로 가라.
- **Handoffs 상태 관리 누락.** 가장 상태 의존적인 패턴이라 state 보존·전이 규칙을 부주의하게 다루면 순차 제약이 깨진다 [src: choosing-the-right-multi-agent-architecture]. 상태 영속성/checkpoint 정본은 CH-11을 본다.
- **Router의 반복 라우팅 오버헤드.** 무상태라 대화 이력이 필요하면 매 요청 라우팅 비용이 반복된다. 라우터를 상태 보유 대화 에이전트 안의 도구로 감싸 완화하라 [src: choosing-the-right-multi-agent-architecture].

## Worked Example

내 가게 매니저(Store OS) 맥락에서 "사장님이 '지난주 매출, 재고 부족 품목, 단골 이탈 위험을 한 번에 알려줘'라고 묻는다"는 멀티도메인 질의를 생각하자. 세 도메인(매출 분석 / 재고 / 고객) 각각이 별도 지식과 별도 팀 소유라면, 이는 구별되는 버티컬을 병렬 질의 후 합성하는 전형적 **Router** 적합 사례다 [src: choosing-the-right-multi-agent-architecture].

- **왜 Router인가**: 세 버티컬이 독립적이고, 병렬 조회 후 한 응답으로 합성해야 한다. 멀티도메인 시나리오에서 Router는 병렬 실행으로 ~9K 토큰·5콜로 보고되어, 같은 작업을 순차로 도는 Handoffs(7+콜)보다 효율적이다 [src: choosing-the-right-multi-agent-architecture].
- **왜 Subagents가 아니라 Router?** 둘 다 병렬·격리에 강하지만, Subagents는 모든 흐름이 메인을 통과해 단발에서 +1 콜의 중앙집중 세금을 낸다. 이 질의는 "한 번 묻고 합성된 답을 받는" 형태라 무상태 Router가 군더더기 없다. 단, 사장님과 여러 턴 대화를 이어가야 한다면 Router를 도구로 감싸 상태 보유 대화 에이전트 안에 넣는다 [src: choosing-the-right-multi-agent-architecture].
- **왜 Handoffs가 아닌가?** Handoffs는 "발주 위저드"처럼 단계적으로 정보를 모으고 선행 조건 충족 후 다음 단계를 잠금 해제하는 순차 흐름에 맞는다. 위 질의는 동시 조회라 순차 실행이 오히려 손해다 [src: choosing-the-right-multi-agent-architecture].
- **Skills는 어디에?** 한 명의 운영 비서 에이전트가 "엑셀 리포트 포맷", "세무 용어 설명" 같은 전문 페르소나를 온디맨드로 끌어 쓰는 경량 합성에는 Skills가 맞다. 다만 세 대용량 도메인을 한 대화에 모두 올리면 토큰이 불어나므로(보고됨), 대용량·병렬 분석에는 부적합하다 [src: choosing-the-right-multi-agent-architecture].

결론적으로 Store OS의 권한 강제·테넌트 격리는 프롬프트가 아니라 코드/테스트로 강제한다는 본 레포 원칙과 맞물려, 패턴 선택은 "도메인 수·병렬성·상태성·직접 대화 필요" 네 축으로 결정하되, 늘 단일 에이전트에서 출발해 한계에 도달했을 때만 위로 졸업하는 순서를 지킨다 [src: choosing-the-right-multi-agent-architecture].

## 근거 (Sources)
- [src: choosing-the-right-multi-agent-architecture]
