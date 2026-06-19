```json
{
  "id": "HB-76-coding-agent-spend",
  "title": "Coding agent spend 예측: budget 차원·MDM 롤아웃·dogfooding 교훈",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-09",
  "chapter": "CH-76",
  "topic_tags": [
    "cost_budget"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-made-coding-agent-spend-predictable/article.md",
      "url": "https://www.langchain.com/blog/how-we-made-coding-agent-spend-predictable",
      "title": "how-we-made-coding-agent-spend-predictable",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-llm-gateway/article.md",
      "url": "https://www.langchain.com/blog/introducing-llm-gateway",
      "title": "introducing-llm-gateway",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Coding agent spend 예측: budget 차원·MDM 롤아웃·dogfooding 교훈

Coding agent는 "한 사람이 한 주 만에 수천 달러"를 태울 수 있는 새로운 비용 표면이다. 모델이 비싸졌고, agent 한 번 호출이 수십 번의 model call로 분기하며, AI 사용이 몇몇 팀에서 전사로 번지면서, 월말 청구서를 보고 나서야 지출을 이해하는 방식은 무너졌다 [src: how-we-made-coding-agent-spend-predictable]. 이 챕터는 spend를 "사후에 이해하는 것"에서 "실시간으로 강제하는 것"으로 옮기는 패턴 — 즉 LLM Gateway가 agent와 provider 사이에 앉아 budget을 여러 차원에서 enforce하고, 그 enforcement 이벤트를 observability와 같은 표면으로 흘려보내는 구조 — 를 다룬다. 핵심 주장은 두 가지다. 첫째, governance는 별도 콘솔이 아니라 agent를 빌드·관찰·평가하는 바로 그 자리에 있어야 한다. 둘째, hard limit은 그것을 둘러싼 워크플로(조기 경보, 감사 가능한 한도 상향)가 없으면 그냥 일을 막는 장벽일 뿐이다.

## 핵심 개념 (Mental Model)

비용 예측의 첫 번째 mental shift는 **모델 가격을 상수가 아니라 시스템으로 다루는 것**이다. 정적 lookup table은 빠르게 낡는다. 정확한 cost accounting은 caching, token-tier nuance, 잦은 provider 가격 변동을 흡수해야 하며, 이는 계산 로직을 감사하고 갱신 경로를 엄격하게 만드는 작업으로 이어진다 [src: how-we-made-coding-agent-spend-predictable].

두 번째는 **enforcement를 request layer에 둔다**는 것이다. Observability는 "무슨 일이 일어났는가"를 알려주지만, retry loop에 빠진 agent가 밤새 만 번을 호출해 네 자리 청구서를 만드는 것을 막으려면 정책을 요청 시점에 강제해야 한다 [src: introducing-llm-gateway]. Gateway는 agent와 LLM provider 사이에 앉아, cap에 도달하면 agent에게 명확한 에러를 돌려준다. 보고된 동작상 cap 초과 시 402 응답이 반환된다고 한다 — 다만 정확한 status code semantics와 에러 payload 스키마는 공식 docs 캐싱이 필요하다(discovery-only) [src: introducing-llm-gateway].

세 번째는 **budget을 계층(layer)으로 본다**는 것이다. 한도는 organization, workspace, user, API key 네 차원에 걸쳐 설정되고, monthly·weekly·daily·hourly 시간창마다 기본 budget이 있으며, 더 높은 사용량이 필요한 프로젝트에는 예외를 둔다 [src: how-we-made-coding-agent-spend-predictable]. 정책을 가장 필요한 곳에 집중시키는 layered enforcement가 핵심이다 [src: introducing-llm-gateway].

네 번째는 **governance가 build/observe/evaluate와 같은 표면에 있어야 한다**는 것이다. Gateway가 LangSmith의 일부이기 때문에 spend control이 이미 쓰는 시스템과 연결되고, gateway run은 trace되며 user·key에 귀속되고 production data와 나란히 분석된다 [src: how-we-made-coding-agent-spend-predictable]. 차단된 요청은 LangSmith 안의 추적 가능한 이벤트이고, redact된 PII match는 그것을 만든 trace로 클릭해 들어갈 수 있는 신호다 [src: introducing-llm-gateway]. 비용 관점의 이 정본(observability·trace 메커니즘 일반)은 CH-12를 참조하고, 본 챕터는 spend governance 측면만 다룬다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart LR
    subgraph Clients["Coding agents (via MDM)"]
        CC[Claude Code]
        CX[Codex]
        DA[Deep Agents]
    end

    Clients -->|base_url swap| GW{{LLM Gateway}}

    subgraph GW_internal["Gateway policy engine"]
        SPEND[Spend limits<br/>org/workspace/user/key]
        PII[PII & secrets redaction]
        PRICE[Pricing system<br/>caching/tiers/updates]
    end

    GW --> GW_internal
    GW -->|allowed| PROV[(LLM providers)]
    GW -->|cap hit: blocking error| CC

    GW_internal -->|policy events| LS[(LangSmith:<br/>traces · spend rollups ·<br/>audit log · Engine)]
    PROV -->|response| GW

    LS -.->|click-through:<br/>violation → trace → fix| FIX[Adjust prompt/tool/budget]
```

ASCII로 본 enforcement 경로:

```
agent ──request──▶ [Gateway] ──(under budget?)──▶ provider ──response──▶ agent
                       │  └─(over budget)──▶ blocking error ──▶ agent
                       └──emit policy event──▶ LangSmith (trace + spend rollup + audit)
```

위 토폴로지의 근거: gateway는 agent와 provider 사이에 위치하며 cost limit을 강제하고 model에 닿기 전에 민감 데이터를 redact하고, 정책이 발화하면 그 이벤트가 별도 대시보드 없이 LangSmith로 직행한다 [src: introducing-llm-gateway]. 그리고 회사 전역에서 중앙 집중이 가능한 곳마다(Claude Code·Codex·Deep Agents) gateway를 적용해 모든 적격 호출이 gateway를 통과하게 했다 [src: how-we-made-coding-agent-spend-predictable].

## 코드 워크스루 (annotated)

Gateway의 도입 표면은 의도적으로 단순하다 — "base_url을 바꾸고 코드는 그대로 둔다". agent를 LangSmith Gateway endpoint로 향하게 하고, provider API key를 workspace secret에 넣고, 정책을 UI에서 설정하면 끝이다 [src: introducing-llm-gateway]. 아래는 그 패턴을 개념적으로 보여주는 의사코드다. 정확한 SDK 시그니처·환경변수 이름·endpoint URL은 공식 docs 캐싱이 필요하다(discovery-only).

```python
# 개념 예시 — 정확한 파라미터/엔드포인트는 공식 docs 확인 필요(discovery-only)
client = OpenAICompatibleClient(
    base_url="https://<langsmith-gateway-endpoint>",  # base_url swap
    api_key=LANGSMITH_API_KEY,                         # provider key는 workspace secret에 보관
)
# 코드 변경은 base_url 한 줄. 정책(budget/PII)은 LangSmith UI에서 구성.
resp = client.chat.completions.create(model="...", messages=[...])
```

위 "base_url만 바꾸고 코드는 유지"라는 도입 모델, 그리고 provider key를 workspace secret에 두고 정책을 UI에서 설정한다는 절차의 근거는 setup 설명에 있다 [src: introducing-llm-gateway].

다음은 cap 초과 시 클라이언트가 받는 blocking 동작을 핸들링하는 패턴이다. 보고된 동작상 cap이 hit되면 명확한 에러(402로 보고됨)가 반환된다 — 정확한 코드/스키마는 discovery 대상이다.

```python
# cap 초과 처리 패턴 (개념). 정확한 status/에러 바디는 docs 캐싱 필요.
try:
    resp = client.chat.completions.create(...)
except GatewayBudgetExceeded as e:   # 실제 예외 타입명은 docs 확인
    # 일을 그냥 막지 말 것: 조기 경보 + 감사 가능한 한도상향 워크플로로 연결
    notify_with_runway(e)            # 임계 도달 '전' 단계적 알림
    open_budget_increase_request(e)  # paper-trail 남는 상향 요청
```

이 예외 핸들링이 단순 차단이 아니라 워크플로로 빠지는 이유: 엔지니어들은 한도 도달 한참 전의 조기 경보와, 빠르고 감사 가능한 상향 경로를 원했고, 그 피드백이 정적 guardrail을 tiered alerting + paper-trail budget-increase 요청 흐름으로 바꿨다 [src: how-we-made-coding-agent-spend-predictable].

롤아웃 측면에서 핵심 코드/설정 결정은 **MDM 중앙 오케스트레이션**이다. 각 사용자가 직접 설정을 처리하지 않도록 MDM을 통해 중앙에서 gateway 적용을 밀어넣었다 [src: how-we-made-coding-agent-spend-predictable]. 다만 모든 클라이언트가 깔끔하게 라우팅되지는 않으며, 보고된 사례로 Cursor는 base-url swap을 per-user 설정으로만, 그것도 Chat에 한해 노출해 MDM으로 플랫폼 전역에 푸시할 수 없었고, Claude Desktop은 managed config로만 통과 가능하되 켜면 표준 Chat 대신 local agent 모드로 전환되는 제약이 있었다 [src: how-we-made-coding-agent-spend-predictable].

## 결정 표 · Use-When / Avoid-When

이 표의 행들은 introducing-llm-gateway가 정리한 governance 시장의 형태별 trade-off에서 가져온 것이다 [src: introducing-llm-gateway].

| 접근(형태) | Use-When | Avoid-When |
|---|---|---|
| Framework-anchored gateway (LLM Gateway) | agent가 이미 LangSmith에 살고, policy 이벤트가 trace·eval과 같은 workspace로 흘러야 할 때; cap이 발화한 *이유*를 trace로 디버그하고 싶을 때 [src: introducing-llm-gateway] | agent 스택이 LangSmith 밖에 있고 옮길 의향이 없을 때 |
| Network-layer gateway | LLM 호출을 일반 API 트래픽처럼 rate limit·routing·traffic governance로 다루는 게 우선일 때 [src: introducing-llm-gateway] | 정책 발화 시 *왜* 발화했는지 trace context가 필요하고, AI-aware 정책 튜닝이 필요할 때 [src: introducing-llm-gateway] |
| Standalone guardrails platform | 정교한 evaluation/policy(소형 eval model 기반)를 원하고 그 생태계를 end-to-end로 채택·튜닝할 의향이 있을 때 [src: introducing-llm-gateway] | agent·trace·eval이 두 곳으로 쪼개지고 두 번째 observability 표면을 유지하기 싫을 때 [src: introducing-llm-gateway] |
| Data-platform governance layer | 팀이 이미 그 data catalog/lakehouse에 깊이 박혀 있을 때 [src: introducing-llm-gateway] | 그 플랫폼 밖이라 채택이 feature add가 아니라 migration이 될 때 [src: introducing-llm-gateway] |

추가로, **MDM push 가능 여부**를 클라이언트 채택 기준에 넣어야 한다: 중앙에서 강제 가능하면 적용하고, per-user 설정으로만 노출되거나(예: 보고된 Cursor 사례) managed config가 앱 동작을 바꾸는 경우(예: 보고된 Claude Desktop 사례)는 gateway 직접 라우팅 대신 "엔터프라이즈 provider 설정이 잡는 spend와의 delta 측정"으로 우회한다 [src: how-we-made-coding-agent-spend-predictable]. eval 메커니즘 자체의 정본은 Part 8을 참조한다.

## Failure Modes & Troubleshooting

**1) Stale pricing table → 비용 부정확.** 정적 table은 caching·token-tier·provider 가격 변동을 못 따라가 신뢰할 수 없는 cost가 된다. 대응: 가격을 시스템으로 취급해 계산 로직을 감사하고 엄격한 갱신 경로를 둔다 [src: how-we-made-coding-agent-spend-predictable].

**2) Client가 gateway로 못 흐름 → spend 누락.** 앱·관리 방식에 따라 라우팅 지원이 다르다. 보고된 사례에서 Cursor는 per-user·Chat-only base-url swap만, Claude Desktop은 동작을 바꾸는 managed config만 가능했다. 대응: provider 지원을 기다리지 말고, gateway가 잡는 것과 enterprise provider 설정(예: 월정액 Claude 플랜)이 잡는 것의 delta를 측정해 직접 라우팅이 안 돼도 spend를 회계 처리한다 [src: how-we-made-coding-agent-spend-predictable].

**3) Runway 없는 hard limit → 생산성 차단.** runway 없는 cap은 그냥 일을 막는다. 대응: 임계 도달 전 tiered alerting과 paper-trail이 남는 budget-increase 요청 흐름으로 limit을 워크플로화한다 [src: how-we-made-coding-agent-spend-predictable].

**4) Overnight retry loop → 4자리 청구서.** agent가 밤새 retry loop에 빠져 만 번을 호출하는 일은 edge case가 아니라 production의 일상이다. 대응: request layer에서 spend cap을 강제하고, 차단 이벤트를 trace로 연결해 근본 동작을 고친다 [src: introducing-llm-gateway]. durable execution/체크포인트로 무한 retry를 끊는 정본 메커니즘은 CH-11을 참조.

**5) PII leak → provider 로그·trace 오염.** refund 처리 중 들어온 SSN이 provider 로그·trace·downstream에 남는다. 대응: 요청/응답이 model에 닿거나 trace에 쓰이기 전에 민감 데이터를 redact한다 — agent는 계속 돌고 민감 데이터는 전파되지 않는다 [src: introducing-llm-gateway].

**6) Governance가 별도 표면에 흩어짐 → 신호 상관 실패.** 별도 gateway+guardrails+observability를 꿰매면 문제 시 세 곳의 신호를 맞추기 어렵다. 대응: detection·investigation·remediation을 agent가 빌드되는 같은 표면에 둔다 [src: introducing-llm-gateway].

## Worked Example

상황: 한 엔지니어가 coding agent를 무겁게 쓰다가, 아무도 알아채기 전에 주간 수천 달러를 태울 수 있다. 리더십은 실시간으로 spend를 보고, 팀·사용자별 한도를 걸며, 생산적인 작업을 막지 않으면서 우발적 폭주를 막을 방법이 필요했다 [src: how-we-made-coding-agent-spend-predictable].

1. **중앙 적용.** 회사 전역에서 중앙 집중이 가능한 모든 coding agent(Claude Code·Codex·Deep Agents)에 gateway를 적용하고, MDM으로 오케스트레이션해 사용자가 직접 설정하지 않게 한다. 모든 적격 호출이 gateway를 통과해 엔지니어링 리더십이 분 단위 전사 spend를 본다 [src: how-we-made-coding-agent-spend-predictable].

2. **layered budget.** org/workspace/user/API key 차원에 monthly·weekly·daily·hourly 기본 budget을 걸고, 고사용 프로젝트엔 예외를 둔다 [src: how-we-made-coding-agent-spend-predictable]. cap이 hit되면 agent는 명확한 blocking 에러를 받는다(402로 보고됨) [src: introducing-llm-gateway].

3. **uncatchable traffic 처리.** Cursor·Claude Desktop처럼 MDM push가 안 되는 클라이언트는 직접 라우팅 대신 enterprise provider 설정과의 delta를 측정해 회계에 포함한다 [src: how-we-made-coding-agent-spend-predictable].

4. **이상 spend 조사.** coding agent가 예상보다 많이 쓰면 trace를 들여다보고 무슨 일이 있었는지 이해하며, evaluation·observability 데이터로 근저 동작을 개선한다 [src: how-we-made-coding-agent-spend-predictable].

5. **limit을 워크플로로.** 임계 전 tiered alert를 보내고 paper-trail budget-increase 요청으로 상향한다 [src: how-we-made-coding-agent-spend-predictable].

결과(보고됨): 내부 롤아웃 이후 LLM 비용이 budget 안에 머물렀고, 더 큰 변화는 spend를 월말이 아니라 실시간으로 이해하게 된 것이다 [src: how-we-made-coding-agent-spend-predictable]. 본 핸드북 정책상 이런 제품 사례는 normative API가 아니라 "보고된 사례"로만 취급한다(상세 제품 사례 정본은 Part 12).

## 근거 (Sources)
- [src: how-we-made-coding-agent-spend-predictable]
- [src: introducing-llm-gateway]
