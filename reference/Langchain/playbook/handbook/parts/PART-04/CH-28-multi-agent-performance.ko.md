```json
{
  "id": "HB-28-multi-agent-performance",
  "title": "멀티 에이전트 성능 분석: model-call·token 비용",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-04",
  "chapter": "CH-28",
  "topic_tags": [
    "cost_budget"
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

# 멀티 에이전트 성능 분석: model-call·token 비용

멀티 에이전트로 갈아타는 순간, 우리는 "더 똑똑한 시스템"을 얻는 대신 **model-call 수와 token 소비라는 두 개의 비용 축**을 새로 떠안는다. 이 챕터는 네 가지 표준 멀티 에이전트 아키텍처(subagents, skills, handoffs, router)가 동일한 작업을 처리할 때 각각 몇 번의 model-call과 얼마만큼의 token을 쓰는지를 비교하고, 그 차이가 어디서 발생하는지를 구조적으로 해부한다. 패턴 자체의 의미론(언제 어떤 패턴을 쓰는가)은 CH-25~CH-27에서 다루므로, 여기서는 오직 **성능·비용 프로파일**에만 집중한다. 단일 에이전트로 충분한 경우가 많고, 멀티 에이전트는 명확한 한계에 부딪힌 뒤에야 도입하라는 것이 출발 전제다 [src: choosing-the-right-multi-agent-architecture].

## 핵심 개념 (Mental Model)

멀티 에이전트의 비용을 이해하는 가장 단순한 모델은 **"매 상호작용마다 model-call이 몇 번 발생하고, 각 call이 짊어지고 가는 context(token)가 얼마인가"** 두 변수로 환원하는 것이다. 이 두 변수는 패턴별로 서로 다른 트레이드오프를 만든다.

첫째 축은 **model-call 수**다. Subagents 패턴은 supervisor가 subagent를 도구처럼 호출하고 그 결과가 다시 main agent를 통과해 돌아오기 때문에, 상호작용당 model-call이 한 번 더 추가된다. 이 추가 call이 중앙 집중 제어(centralized control)와 context 격리(context isolation)를 사주는 대가이며, 그 대가는 latency와 token으로 지불된다 [src: choosing-the-right-multi-agent-architecture]. 반대로 skills·handoffs·router는 결과가 main agent를 되돌아 거치지 않고 직접 실행되므로 단일 요청에서 call이 더 적다.

둘째 축은 **token 누적 vs 격리**다. Skills 패턴은 conversation history에 skill을 점진적으로(progressive disclosure) 로드하기 때문에, 한 번 로드된 context가 이후 call에도 계속 따라붙어 token bloat을 일으킨다 [src: choosing-the-right-multi-agent-architecture]. 반면 subagents는 각 subagent가 분리된 context window에서 자기에게 관련된 정보만 들고 일하므로, 멀티 도메인 작업에서 전체 token이 크게 절약된다.

셋째 축은 **stateful vs stateless**다. Handoffs와 skills는 state/context를 턴 사이에 유지하므로 반복 요청(repeat request)에서 절약이 크다. Subagents는 stateless 설계라 요청마다 일관된 비용을 내지만, 반복 요청에서도 동일한 call 수를 반복한다. Router 역시 보통 stateless라 요청마다 routing 오버헤드를 다시 낸다 [src: choosing-the-right-multi-agent-architecture].

핵심 통찰은 **"단일 최적 패턴은 없다"**는 것이다. 최적 패턴은 workload 특성(단발/반복/병렬/대용량 context)에 따라 달라진다. 따라서 성능 분석은 "내 트래픽이 어떤 모양인가"를 먼저 묻는 데서 시작한다.

## 아키텍처 다이어그램 (mermaid/ascii)

아래는 동일한 단발 요청("buy coffee")이 각 패턴에서 어떻게 흐르는지를 model-call 관점으로 단순화한 그림이다. Subagents에서만 결과가 main agent를 한 번 더 통과한다.

```mermaid
flowchart TD
    subgraph SUB["Subagents (4 calls)"]
        U1[User] --> M1[Main agent]
        M1 -->|call| S1[buy_coffee subagent]
        S1 -->|result| M1
        M1 -->|synthesize| U1
    end
    subgraph DIR["Skills / Handoffs / Router (3 calls)"]
        U2[User] --> A2[Agent]
        A2 -->|tool call| T2[buy_coffee tool]
        T2 -->|result| A2
        A2 --> U2
    end
```

멀티 도메인 질의("Python·JavaScript·Rust 비교")에서의 token 흐름 차이는 다음 ascii로 요약된다. 핵심은 subagents/router가 분리된 context에서 병렬로 도는 반면, skills는 하나의 conversation에 모든 도메인 문서를 누적한다는 점이다.

```text
Subagents/Router (parallel, isolated ~9K tokens)
   router/main ──┬──> [py agent | ~2K ctx] ─┐
                 ├──> [js agent | ~2K ctx] ─┼──> synthesize
                 └──> [rs agent | ~2K ctx] ─┘

Skills (accumulating ~15K tokens)
   agent ──> load py skill ──> load js skill ──> load rs skill
            (py ctx) ────────  (py+js ctx) ────  (py+js+rs ctx)  ← bloat

Handoffs (sequential 7+ calls, ~14K+ tokens)
   agent ──handoff──> py ──handoff──> js ──handoff──> rs ──> answer
```

병렬 실행이 가능한 패턴이 멀티 도메인에서 유리하고, handoffs는 순차 실행만 가능해 병렬 도구 호출의 이점을 못 받는다는 사실이 다이어그램에 그대로 드러난다 [src: choosing-the-right-multi-agent-architecture].

## 코드 워크스루 (annotated)

아래 의사 코드는 동일한 단발 요청이 subagents와 직접 실행 패턴에서 각각 어떻게 call을 발생시키는지를 비용 카운터(`calls`)로 추적한다. 실제 LangChain/deepagents API 시그니처가 아니라, 비용 모델을 드러내기 위한 개념 스케치다.

```python
# 개념 스케치 — 비용 카운터로 model-call 발생 지점을 표시
calls = 0

def subagents_buy_coffee(user_msg):
    global calls
    calls += 1                       # (1) main agent: 요청 해석 + 라우팅 결정
    sub_result = run_subagent(       # subagent 호출
        "buy_coffee_agent", user_msg
    )                                # (2) subagent: 도구 선택, (3) 도구 실행 후 정리
    calls += 1                       # (4) main agent: subagent 결과를 받아 최종 합성
    return sub_result                # 결과가 main agent를 한 번 더 '되돌아 거침'

def direct_buy_coffee(user_msg):     # skills / handoffs / router 계열
    global calls
    calls += 1                       # (1) agent: 요청 해석
    calls += 1                       # (2) agent: 도구 호출 결정 + (3) 도구 실행
    return call_tool("buy_coffee")   # 결과를 main agent로 되돌리지 않고 직접 응답
```

위 코드에서 subagents가 4 call, 직접 실행 계열이 3 call이 되는 이유는 코드의 흐름 자체에 박혀 있다. Subagents는 결과가 main agent로 한 번 더 돌아오며 `calls`가 한 번 더 증가한다. 이 추가 call이 곧 centralized control과 context isolation의 비용이다 [src: choosing-the-right-multi-agent-architecture].

반복 요청에서의 절약은 stateful 패턴이 두 번째 턴에서 routing/로드 단계를 건너뛰는 데서 나온다. 아래는 두 번째 턴("buy coffee again")의 비용 차이를 개념적으로 보인 것이다.

```python
def turn_two_stateful(state):        # skills / handoffs: context가 유지됨
    # skill/도구가 이미 로드됨 → 재해석·재로드 생략
    return 2                          # turn 2 model calls

def turn_two_subagents(state):       # stateless: 매번 동일 비용
    # subagent는 과거 상호작용을 기억하지 않음 → 풀 경로 반복
    return 4                          # turn 2 model calls
```

Stateful 패턴(handoffs, skills)이 반복 요청에서 call 수를 줄이는 이유는 context를 턴 사이에 유지하기 때문이고, subagents는 subagent가 과거를 기억하지 않는 stateless 설계라 매 요청 동일 비용을 낸다 [src: choosing-the-right-multi-agent-architecture]. 정확한 API 시그니처(예: subagent 등록 함수, handoff 도구 정의)는 공식 docs 캐싱이 필요한 discovery-only 항목이다.

## 결정 표 · Use-When / Avoid-When

아래 표는 블로그가 보고한 시나리오별 수치를 근거로 한 선택 가이드다. 수치는 모두 **보고된 결과(reported)**이며 환경에 따라 달라질 수 있다 [src: choosing-the-right-multi-agent-architecture].

| 패턴 | Use-When | Avoid-When | 보고된 비용 시그널 |
| --- | --- | --- | --- |
| Subagents | 멀티 도메인 + 병렬 실행 + 중앙 제어 + 강한 context 격리가 필요할 때 | 단발/반복 요청에서 call 수를 최소화하는 게 목표일 때 | 단발 4 calls, 멀티 도메인 ~9K tokens (skills 대비 67% 적은 token) |
| Skills | 단발·반복 요청, 직접 사용자 상호작용, 가벼운 합성이 필요할 때 | 대용량 도메인 다수를 한 대화에 로드해야 할 때(token bloat) | 단발 3 calls, 반복 시 40% 절약, 멀티 도메인 ~15K tokens |
| Handoffs | 순차 워크플로 + 단계별 state 전이 + 대화 지속이 필요할 때 | 여러 도메인을 동시에 병렬 조회해야 할 때 | 단발 3 calls, 반복 40% 절약, 멀티 도메인 7+ calls ·~14K+ tokens |
| Router | 구분된 verticals를 병렬 조회·합성할 때 | 대화 history를 유지해야 하는데 매 요청 routing 오버헤드가 부담일 때 | 단발 3 calls, 반복 25% 절약, 멀티 도메인 ~9K tokens |

요약하면, 단발/반복 요청 최적화는 skills·handoffs, 병렬·대용량 context 최적화는 subagents·router 쪽으로 기운다 [src: choosing-the-right-multi-agent-architecture]. Router의 반복 요청 오버헤드는 router를 stateful 대화 에이전트의 도구로 감싸서 완화할 수 있다.

## Failure Modes & Troubleshooting

**1. Subagents 비용 폭주 (단발/반복 요청).** 매 상호작용마다 결과가 main agent를 되돌아 거치며 +1 call이 누적된다. 반복 요청에서도 stateless라 절약이 없다(8 calls vs skills 5 calls 수준) [src: choosing-the-right-multi-agent-architecture]. 증상은 "단순 반복 작업인데 latency·token이 선형으로 늘어남". 대응: 단발/반복 위주 트래픽이면 skills나 handoffs로 전환하거나, 애초에 단일 에이전트+좋은 도구로 시작한다.

**2. Skills token bloat (멀티 도메인).** Skill이 로드될 때마다 conversation history에 context가 쌓여 후속 call의 token이 커진다. 멀티 도메인 비교에서 skills가 ~15K token으로 subagents(~9K)보다 67% 더 쓰는 패턴이 보고됐다 [src: choosing-the-right-multi-agent-architecture]. 증상은 "대화가 길어질수록 호출당 비용이 계단식으로 증가". 대응: context 격리가 중요한 대용량 도메인이면 subagents/router로 옮긴다.

**3. Handoffs 병렬성 상실 (멀티 도메인).** Handoffs는 순차 실행만 가능해 여러 도메인을 동시에 상의하는 병렬 도구 호출을 못 쓴다. 멀티 도메인에서 7+ calls가 보고됐다 [src: choosing-the-right-multi-agent-architecture]. 증상은 "여러 소스 조회인데 latency가 도메인 수에 비례". 대응: 병렬 조회·합성이 목적이면 router나 subagents로 전환.

**4. Router 반복 오버헤드.** Stateless 설계라 요청마다 routing을 다시 돌려, 대화 맥락이 필요한 시나리오에서 반복 비용이 든다(반복 절약 25%로 stateful 패턴보다 낮음) [src: choosing-the-right-multi-agent-architecture]. 대응: router를 stateful 대화 에이전트 내부의 도구로 wrapping해 history를 보존한다.

**5. 조기 멀티 에이전트화.** 단일 에이전트로 충분한 작업을 멀티 에이전트로 만들면 불필요한 call·token만 늘어난다. 원칙은 "단일 에이전트→도구 추가→그래도 한계에 부딪힐 때만 멀티 에이전트"다 [src: choosing-the-right-multi-agent-architecture].

## Worked Example

상황: 한 운영 어시스턴트가 두 종류의 트래픽을 받는다고 하자. (A) "오늘 매출 마감해줘" 같은 단발·반복 명령, (B) "지난주 매출·재고·인건비를 한꺼번에 비교 분석해줘" 같은 멀티 도메인 질의.

먼저 트래픽 (A)를 보자. 사용자가 "마감"을 두 번 반복하는 패턴이다. 보고된 수치에 따르면, subagents는 turn당 4 call로 총 8 call을 쓰고, skills·handoffs는 두 번째 턴에서 context를 유지해 turn 2를 2 call로 줄여 총 5 call(약 40% 절약)을 달성한다 [src: choosing-the-right-multi-agent-architecture]. 단발·반복이 주력인 (A)에는 stateful 경량 패턴(skills 또는 handoffs)이 유리하다는 결론이 나온다.

이제 트래픽 (B)를 보자. 세 도메인(매출·재고·인건비) 문서가 각각 약 2000 token이라고 하면, subagents는 각 subagent가 격리된 context에서 병렬로 돌아 model call 5, 총 ~9K token으로 처리한다. Skills는 call은 3으로 적지만 세 도메인 문서를 한 대화에 누적해 ~15K token을 쓴다 — subagents가 token을 67% 적게 쓴다 [src: choosing-the-right-multi-agent-architecture]. Handoffs는 순차 실행이라 7+ call·~14K+ token으로 가장 불리하다. 따라서 (B)에는 병렬·context 격리가 되는 subagents(또는 router)가 맞다.

결론적으로 이 어시스턴트는 단일 정답 패턴을 고르는 대신, **트래픽 모양에 따라 비용 프로파일이 뒤집힌다**는 점을 받아들여야 한다. 만약 (A)가 압도적이면 skills/handoffs 기반으로, (B)가 핵심 가치면 subagents/router 기반으로 설계한다. deepagents는 subagents+skills를 조합한 out-of-the-box 구현을 제공하므로 두 트래픽을 함께 다뤄야 할 때 출발점이 될 수 있다 [src: choosing-the-right-multi-agent-architecture]. deepagents의 런타임 메커니즘 상세는 Part 3, 메모리/context 압축 정책은 CH-22를 참조하라. 정확한 구성 API와 파라미터는 공식 docs 캐싱이 필요한 discovery-only 사항이다.

## 근거 (Sources)
- [src: choosing-the-right-multi-agent-architecture]
