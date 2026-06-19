```json
{
  "id": "HB-26-single-vs-multi-agent",
  "title": "단일 vs 멀티 에이전트 결정 프레임워크",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-04",
  "chapter": "CH-26",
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

# 단일 vs 멀티 에이전트 결정 프레임워크

멀티 에이전트는 "더 똑똑한 아키텍처"가 아니라 "특정 제약을 풀기 위한 비용 지불"이다. 대부분의 agentic task는 잘 설계된 도구를 가진 단일 에이전트가 가장 잘 처리하며, 단일 에이전트는 만들고·추론하고·디버깅하기가 더 쉽다 — 그래서 거의 항상 여기서 시작해야 한다 [src: choosing-the-right-multi-agent-architecture]. 이 챕터는 "언제 단일을 넘어서야 하는가", 그리고 넘어선다면 "subagents / skills / handoffs / router 중 무엇을 골라야 하는가"를 제약(constraint) 중심으로 결정하는 프레임워크를 다룬다. 각 패턴의 런타임 메커니즘 정본은 별도 챕터에 있고(이 챕터는 선택 프레임워크), durable execution/checkpoint=CH-11, streaming=CH-12, Skills 정본=CH-82, deep agents 런타임=Part 3, deep agents 플랫폼 운영=Part 10을 cross-ref한다.

## 핵심 개념 (Mental Model)

핵심 통찰은 단일에서 멀티로 넘어가게 만드는 동력이 "복잡한 task" 자체가 아니라 **두 가지 확장 제약**이라는 점이다 [src: choosing-the-right-multi-agent-architecture].

- **Context management(컨텍스트 관리)**: 각 capability의 전문 지식이 단일 프롬프트에 편안하게 들어가지 않는다. 컨텍스트 윈도가 무한하고 지연이 0이라면 모든 정보를 미리 넣으면 되지만, 현실에서는 에이전트가 작동하는 동안 필요한 정보를 선택적으로 노출하는 전략이 필요하다 [src: choosing-the-right-multi-agent-architecture].
- **Distributed development(분산 개발)**: 서로 다른 팀이 각 capability를 독립적으로 개발·유지하며 경계와 소유권이 명확하다. 단일 거대 프롬프트는 팀 경계를 가로질러 관리하기 어려워진다 [src: choosing-the-right-multi-agent-architecture].

이 제약들은 방대한 도메인 지식을 다루거나, 여러 팀을 가로질러 조율하거나, 진짜로 복잡한 task를 풀 때 임계점에 도달하며 — 그때 멀티 에이전트가 옳은 선택이 *될 수 있다* [src: choosing-the-right-multi-agent-architecture]. 보고된 결과(reported)로, Anthropic의 multi-agent research system에서 Claude Opus 4 리드 + Claude Sonnet 4 subagent 구조가 단일 Claude Opus 4 대비 내부 research 평가에서 90.2% 더 나은 성능을 냈는데, 이는 별도 컨텍스트 윈도를 가진 에이전트들에 작업을 분산해 단일 에이전트가 못 하는 병렬 추론을 가능케 했기 때문이다 [src: choosing-the-right-multi-agent-architecture].

네 가지 패턴은 task 조율·상태 관리·순차적 잠금 해제(sequential unlocking)에 각기 다르게 접근한다 [src: choosing-the-right-multi-agent-architecture].

- **Subagents — 중앙집중 오케스트레이션**: supervisor 에이전트가 전문 subagent들을 도구처럼 호출한다. main 에이전트가 대화 컨텍스트를 유지하고 subagent는 stateless로 남아 강한 컨텍스트 격리를 제공한다 [src: choosing-the-right-multi-agent-architecture].
- **Skills — 점진적 노출(progressive disclosure)**: 단일 에이전트가 전문 프롬프트·지식을 on-demand로 로드한다. 시작 시엔 skill 이름·설명만 알고, 관련해지면 전체 컨텍스트를 로드한다. 기술적으로 단일 에이전트지만 멀티 에이전트 특성을 공유하는 quasi-multi-agent로 본다 [src: choosing-the-right-multi-agent-architecture].
- **Handoffs — 상태 기반 전이**: 활성 에이전트가 대화 맥락에 따라 동적으로 바뀐다. 각 에이전트가 handoff 도구 호출로 다른 에이전트로 이양하며, 상태가 대화 턴을 가로질러 살아남아 순차 워크플로를 가능케 한다 [src: choosing-the-right-multi-agent-architecture].
- **Router — 병렬 디스패치·종합**: 라우팅 단계가 입력을 분류·분해해 전문 에이전트들을 병렬 호출하고 결과를 종합한다. 보통 stateless이며 각 요청을 독립 처리한다 [src: choosing-the-right-multi-agent-architecture].

기본 멘탈 모델: 단일 에이전트 + 좋은 프롬프트 엔지니어링으로 시작하고, 에이전트를 추가하기 전에 도구를 먼저 추가하며, 명확한 한계에 부딪혔을 때에만 멀티 에이전트로 졸업하라 [src: choosing-the-right-multi-agent-architecture].

## 아키텍처 다이어그램 (mermaid/ascii)

아래는 네 패턴의 제어·상태 흐름을 한눈에 비교한다. 각 패턴의 정확한 그래프 구성 시그니처는 공식 docs 캐싱 필요(discovery-only)이며, 여기서는 패턴 레벨 토폴로지만 그린다.

```mermaid
flowchart TB
  subgraph SUB["Subagents (중앙집중)"]
    U1[User] --> M1[Main/Supervisor]
    M1 -->|tool call| A1[Subagent A]
    M1 -->|tool call| A2[Subagent B]
    A1 -->|result| M1
    A2 -->|result| M1
    M1 --> U1
  end

  subgraph SKL["Skills (점진적 노출)"]
    U2[User] --> G[Single Agent]
    G -.startup: names+desc.-> S0[(Skill catalog)]
    G -->|load on-demand| S1[Skill full context]
    G --> U2
  end

  subgraph HND["Handoffs (상태 전이)"]
    U3[User] --> H1[Agent S1]
    H1 -->|handoff tool → state| H2[Agent S2]
    H2 -->|handoff tool → state| H3[Agent S3]
    H3 --> U3
  end

  subgraph RTR["Router (병렬 디스패치)"]
    U4[User] --> R[Router/Classifier]
    R --> V1[Vertical A]
    R --> V2[Vertical B]
    R --> V3[Vertical C]
    V1 --> SYN[Synthesize]
    V2 --> SYN
    V3 --> SYN
    SYN --> U4
  end
```

세 가지 차이를 읽는 법: (1) Subagents·Router는 결과가 다시 중앙으로 모여 종합된다, (2) Skills는 하나의 에이전트 안에서 컨텍스트가 누적된다, (3) Handoffs는 활성 에이전트가 바뀌며 상태가 다음 에이전트를 결정한다 [src: choosing-the-right-multi-agent-architecture].

## 코드 워크스루 (annotated)

아래는 패턴 선택 로직을 의사코드로 정리한 것이다. 실제 LangChain/deepagents의 정확한 클래스·함수 시그니처는 공식 docs 캐싱 필요(discovery-only)이므로, 여기서는 결정 규칙의 구조만 보인다 — 도메인 수, 직접 사용자 상호작용 필요 여부, 순차 제약, 병렬성, 컨텍스트 격리 필요를 입력으로 받는다.

```python
def choose_architecture(req) -> str:
    # 0) 항상 단일 에이전트부터: 도구로 충분한지 먼저 본다
    if req.single_agent_with_tools_suffices:
        return "single_agent"  # 가장 단순, 디버깅 쉬움

    # 1) 순차적으로 capability가 unlock되고, 에이전트가 끝까지 사용자와 대화
    if req.sequential_stages and req.agent_talks_to_user_throughout:
        return "handoffs"      # 상태가 다음 에이전트를 결정

    # 2) 여러 distinct vertical을 병렬 질의 후 결과 종합
    if req.distinct_verticals and req.parallel_query_and_synthesize:
        return "router"        # stateless 병렬 디스패치

    # 3) 다수의 distinct domain + 중앙 제어 + subagent가 사용자와 직접 대화 불필요
    if req.multiple_domains and req.central_control and not req.subagent_talks_to_user:
        return "subagents"     # 컨텍스트 격리 + 병렬, 단 1콜 오버헤드

    # 4) 단일 에이전트에 많은 specialization, 제약 강제 불필요, 경량 합성
    if req.many_specializations and not req.enforce_constraints_between_caps:
        return "skills"        # progressive disclosure, 직접 사용자 상호작용 유지

    return "single_agent"
```

이 분기의 근거: subagents는 main 에이전트가 어떤 subagent를 어떤 입력으로 호출하고 결과를 어떻게 합칠지 결정하며 모든 라우팅이 main을 통과한다 [src: choosing-the-right-multi-agent-architecture]. skills는 시작 시 이름·설명만 알고 관련해지면 전체 컨텍스트를, 그 다음엔 내부 추가 파일을 필요할 때 발견하는 3단계 노출이다 [src: choosing-the-right-multi-agent-architecture]. handoffs는 handoff 도구가 상태를 갱신해 다음 활성 에이전트(또는 같은 에이전트의 새 시스템 프롬프트·도구 집합)를 정한다 [src: choosing-the-right-multi-agent-architecture]. router는 쿼리를 분해해 0개 이상의 전문 에이전트를 병렬 호출하고 결과를 일관된 응답으로 종합한다 [src: choosing-the-right-multi-agent-architecture].

최소 셋업으로 subagents 패턴을 원하면 Deep Agents가 즉시 사용 가능한 구현을 제공하며, 복잡한 task 계획을 위해 subagents와 skills를 결합한 형태도 제공한다 [src: choosing-the-right-multi-agent-architecture]. Deep Agents의 런타임 메커니즘 정본은 Part 3, 플랫폼 운영은 Part 10을 보라.

## 결정 표 · Use-When / Avoid-When

요구사항을 패턴에 매칭하는 1차 규칙 [src: choosing-the-right-multi-agent-architecture]:

| 요구사항 | 패턴 | Avoid-When |
| --- | --- | --- |
| 다수의 distinct domain(calendar/email/CRM), 병렬 실행 필요, 중앙 제어 | Subagents | subagent가 사용자와 직접 대화해야 할 때 (직접 상호작용 ⭐ 하나) |
| 단일 에이전트에 많은 specialization, 경량 합성, capability 간 제약 강제 불필요 | Skills | capability 간 제약을 강제해야 하거나 대용량 멀티도메인 병렬이 핵심일 때 |
| 상태 전이가 있는 순차 워크플로, 에이전트가 끝까지 사용자와 대화 | Handoffs | 병렬 실행이나 distributed development가 핵심 요구일 때 |
| distinct vertical, 다중 소스 병렬 질의 후 종합 | Router | 대화 이력을 보존해야 하는 multi-hop 대화가 핵심일 때 |

패턴별 역량 비교(별점은 출처의 상대 평가) [src: choosing-the-right-multi-agent-architecture]:

| Pattern | Distributed dev | Parallelization | Multi-hop | Direct user interaction |
| --- | --- | --- | --- | --- |
| Subagents | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐ |
| Skills | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ |
| Handoffs | — | — | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ |
| Router | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | — | ⭐⭐⭐ |

워크로드 특성별 최적 패턴(✅=강점) [src: choosing-the-right-multi-agent-architecture]:

| Pattern | Single requests | Repeat requests | Parallel execution | Large-context domains |
| --- | --- | --- | --- | --- |
| Subagents | — | — | ✅ | ✅ |
| Skills | ✅ | ✅ | — | — |
| Handoffs | ✅ | ✅ | — | — |
| Router | ✅ | — | ✅ | ✅ |

전체를 관통하는 Avoid-When: 단일 에이전트 + 도구로 충분한데 멀티 에이전트를 도입하는 것. 단순 아키텍처가 흔히 충분하므로, 명확한 한계에 부딪힐 때까지 졸업을 미뤄야 한다 [src: choosing-the-right-multi-agent-architecture].

## Failure Modes & Troubleshooting

- **Subagents의 지연·토큰 오버헤드**: 결과가 main 에이전트를 통해 다시 흘러야 하므로 상호작용당 모델 콜이 1회 추가된다. 이 오버헤드는 중앙 제어·컨텍스트 격리를 주지만 지연과 토큰을 비용으로 치른다 [src: choosing-the-right-multi-agent-architecture]. 증상: one-shot에서 다른 패턴 3콜 대비 4콜. 대응: 격리가 핵심 가치가 아니라면 패턴 재검토.
- **Skills의 토큰 블로트**: skill이 로드될수록 대화 이력에 컨텍스트가 누적되어 후속 콜의 토큰이 부풀 수 있다 [src: choosing-the-right-multi-agent-architecture]. 멀티도메인 시나리오에서 Skills가 콜 수는 적어도 토큰은 높게 나오는 이유다 — 보고된 결과로 동일 멀티도메인 task에서 Subagents가 Skills 대비 약 67% 적은 토큰을 처리했다(컨텍스트 격리 덕분) [src: choosing-the-right-multi-agent-architecture]. 대응: 도메인이 크고 병렬이면 Subagents/Router로.
- **Handoffs의 상태 관리 부담**: 다른 패턴보다 stateful해서 신중한 상태 관리가 필요하다. 대신 단계 간 컨텍스트가 자연스럽게 이어지는 유려한 멀티턴 대화가 가능하다 [src: choosing-the-right-multi-agent-architecture]. 또한 여러 도메인을 동시에 자문할 때 병렬 도구 호출을 못 살리고 순차 실행해야 한다 — 멀티도메인에서 7콜 이상으로 늘 수 있다 [src: choosing-the-right-multi-agent-architecture].
- **Router의 라우팅 반복 오버헤드**: stateless 설계는 요청당 일관된 성능을 주지만 대화 이력이 필요하면 라우팅이 반복된다. 완화책: router를 stateful 대화 에이전트 안의 도구로 감싼다 [src: choosing-the-right-multi-agent-architecture]. 그래서 repeat request 효율 표에서 Router는 ✅가 없다.
- **잘못된 매칭 일반론**: 순차 제약이 핵심인데 Subagents/Router를 쓰면 단계 잠금이 무너지고, 병렬 멀티도메인이 핵심인데 Handoffs를 쓰면 지연·콜 수가 폭증한다. 요구사항 → 패턴 매칭 표를 먼저 점검하라 [src: choosing-the-right-multi-agent-architecture].

## Worked Example

출처의 세 시나리오로 같은 워크로드가 패턴별로 어떻게 갈리는지 본다 [src: choosing-the-right-multi-agent-architecture].

**Scenario 1 — One-shot "buy coffee"**: 전문 에이전트가 `buy_coffee` 도구를 호출. 모델 콜은 Subagents 4, Skills 3, Handoffs 3, Router 3. Handoffs·Skills·Router가 단일 task에 가장 효율적이고, Subagents는 결과가 main을 통과하느라 1콜이 더 든다 [src: choosing-the-right-multi-agent-architecture].

**Scenario 2 — Repeat "buy coffee" x2**: 턴1+턴2 총 콜이 Subagents 8, Skills 5(40% 절감), Handoffs 5(40%), Router 6(25%). stateful 패턴(Handoffs, Skills)은 컨텍스트 유지로 반복 요청에서 40~50% 콜을 아끼고, Subagents는 stateless 설계로 요청당 비용이 일정한 대신 강한 격리를 얻는다 [src: choosing-the-right-multi-agent-architecture].

**Scenario 3 — Multi-domain "Python·JS·Rust 비교"**: 언어별 에이전트가 약 2000 토큰 문서 보유. 모델 콜/총 토큰은 Subagents 5 / ~9K, Skills 3 / ~15K, Handoffs 7+ / ~14K+, Router 5 / ~9K. 병렬 실행 패턴(Subagents, Router)이 가장 효율적이고, Skills는 콜은 적지만 컨텍스트 누적으로 토큰이 높으며, Handoffs는 순차 실행이라 동시 다도메인 자문에 병렬 도구 호출을 못 쓴다 [src: choosing-the-right-multi-agent-architecture].

해석: "한 번 호출/대화 유지"가 핵심이면 Skills·Handoffs, "병렬·대용량 도메인 격리"가 핵심이면 Subagents·Router로 수렴한다. 즉 패턴 선택은 토큰·지연·UX를 직접 좌우하는 워크로드 의존적 결정이다 [src: choosing-the-right-multi-agent-architecture]. (구체 콜 수·토큰은 출처가 보고한 대표 시나리오 수치이며 환경에 따라 달라질 수 있다.)

## 근거 (Sources)
- [src: choosing-the-right-multi-agent-architecture]
