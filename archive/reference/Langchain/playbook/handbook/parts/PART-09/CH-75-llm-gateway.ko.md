```json
{
  "id": "HB-75-llm-gateway",
  "title": "LangSmith LLM Gateway: runtime governance",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-09",
  "chapter": "CH-75",
  "topic_tags": [
    "model_gateway"
  ],
  "local_contract_refs": [],
  "source_refs": [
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

# LangSmith LLM Gateway: runtime governance

에이전트를 운영(production)에 올리면 두 가지 사고가 반드시 한 번은 터진다. 하나는 코딩 에이전트가 밤새 retry 루프에 빠져 아침에 1만 건의 LLM 호출과 네 자릿수 청구서를 남기는 비용 사고이고, 다른 하나는 고객지원 에이전트가 주민등록번호가 섞인 환불 요청을 그대로 프로바이더에 흘려보내 그 번호가 프로바이더 로그·trace·다운스트림 시스템에 영구히 박히는 데이터 사고다 [src: introducing-llm-gateway]. 이 둘의 공통점은 "관측(observability)으로는 사후에 무슨 일이 있었는지 알 수 있지만, 사전에 막으려면 request 계층에서 정책을 강제해야 한다"는 것이다. 이 장은 LangSmith LLM Gateway가 제시하는 **런타임 거버넌스(runtime governance)** 패턴 — 즉 에이전트와 프로바이더 사이에 강제 지점(enforcement point)을 끼워 넣되 그 강제 이벤트를 관측 표면과 같은 곳에 흘려보내는 아키텍처 — 를 다룬다. 이 글은 패턴/아키텍처 증거이며 normative API가 아니다. 정확한 endpoint·정책 스키마·SDK 시그니처는 공식 docs 캐싱이 필요한 discovery-only 항목이다.

## 핵심 개념 (Mental Model)

LLM Gateway의 멘탈 모델은 단순하다. **에이전트와 LLM 프로바이더 사이에 위치한 프록시(proxy)** 이며, 요청이 모델에 도달하기 *전에* 두 가지를 한다: 비용 한도(cost limit)를 강제하고, 민감 데이터를 redaction한다 [src: introducing-llm-gateway]. 핵심은 "관측과 강제의 간극(gap between observability and enforcement)"을 메우는 데 있다 — 관측 스택은 무슨 일이 일어났는지 알려줄 뿐, 사고를 *사전에* 막지는 못한다 [src: introducing-llm-gateway].

이 패턴이 가진 세 가지 설계 결정이 멘탈 모델의 뼈대다.

첫째, **request 계층 강제(enforcement at the request layer)**. 정책은 trace를 본 사람이 사후에 누르는 버튼이 아니라, 요청이 통과하는 길목에 박힌 게이트다. spend 한도를 넘기면 에이전트는 즉시 `402` 응답과 명확한 에러 메시지를 받는다 [src: introducing-llm-gateway]. PII/secret은 모델에 도달하기 전, 그리고 trace에 기록되기 전에 redaction되며, 에이전트는 그대로 계속 돈다 [src: introducing-llm-gateway].

둘째, **계층화된 강제(layered enforcement)**. 정책은 organization → workspace → user → API key의 네 수준에서 걸 수 있어, 가장 필요한 곳에 집중적으로 정책을 배치할 수 있다 [src: introducing-llm-gateway].

셋째, **거버넌스가 build/observe/evaluate와 같은 표면에 산다**. 차단된 요청은 별도 대시보드가 아니라 LangSmith 안의 추적 가능한 이벤트가 되고, redaction된 PII match는 그것을 만든 정확한 trace로 클릭해 들어갈 수 있는 신호가 된다 [src: introducing-llm-gateway]. 이 "같은 표면(same surface)" 원칙이 네트워크 게이트웨이·standalone guardrails와 LLM Gateway를 가르는 결정적 차이다. trace 정본과 streaming은 각각 CH-11, CH-12를 참조하고, eval 메커니즘은 Part 8이 정본이다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart LR
    A[Agent / LangGraph runtime] -->|base_url 교체| GW{{LLM Gateway 프록시}}
    GW -->|정책 통과| P[LLM Provider]
    P -->|response| GW
    GW -->|redaction 후| A

    subgraph Policies[런타임 정책 강제]
      SL[Spend limits<br/>org/ws/user/key]
      PII[PII / secrets<br/>detection+redaction]
    end
    GW -.평가.-> SL
    GW -.평가.-> PII

    GW ==>|모든 proxied call| LS[(LangSmith<br/>workspace traces)]
    SL ==>|policy event| ENG[LangSmith Engine<br/>triage]
    PII ==>|redacted match| ENG
    GW ==>|admin action| AUD[Audit log]
    ENG -->|click-through| LS
```

위 그림의 두 갈래가 핵심이다. 가로축(`A → GW → P`)은 데이터 평면(data plane)으로, request가 통과하며 정책이 평가되는 경로다. 세로축(`GW ⇒ LS / ENG / AUD`)은 거버넌스 신호가 관측 표면으로 흐르는 경로다. spend 한도에 걸리면 데이터 평면은 `402`로 끊기고, 동시에 policy event가 LangSmith Engine으로 올라가 triage 대상이 된다 [src: introducing-llm-gateway]. 모든 proxied call이 나머지 trace와 *같은 workspace*에 남기 때문에 게이트웨이를 거친다고 관측이 파편화되지 않는다(trace continuity) [src: introducing-llm-gateway].

```text
사고 → 차단 → trace → 수정, 한 제품 안에서:
 [blocked request] ──▶ [그 요청을 만든 trace] ──▶ [system prompt/tool 수정] ──▶ [기존 test set으로 재평가]
```

이 한 줄 루프가 "blocked request에서 그것을 trigger한 trace, 그리고 fix까지 한 제품에서"라는 가치 제안을 그대로 그린 것이다 [src: introducing-llm-gateway].

## 코드 워크스루 (annotated)

이 글이 강조하는 도입 방식은 "의도적으로 지루한 설정(setup is intentionally boring)"이다 — base_url만 바꾸고 코드는 그대로 둔다 [src: introducing-llm-gateway]. 아래는 그 패턴을 보여주는 의사코드(illustrative)다. 정확한 endpoint URL·헤더·정책 필드 이름은 글에 명시되지 않았으므로 공식 docs 캐싱이 필요한 discovery-only 사항이다.

```python
# (illustrative pseudocode — 정확한 시그니처는 공식 docs 확인 필요)
from openai import OpenAI

client = OpenAI(
    base_url="https://<langsmith-gateway-endpoint>/v1",  # 기존 provider URL 대신 게이트웨이
    api_key=LANGSMITH_API_KEY,                            # 게이트웨이는 LangSmith 키로 인증
)

# 애플리케이션 코드는 그대로. 프로바이더 키는 workspace secret에 저장되어
# 게이트웨이가 대신 붙인다.
resp = client.chat.completions.create(
    model="<provider-model>",
    messages=[{"role": "user", "content": user_input}],
)
```

위 블록의 요점은 세 가지다. (1) 인증은 프로바이더 키가 아니라 LangSmith API key로 한다 — 프로바이더 키는 workspace secret에 따로 넣어 게이트웨이가 부착한다 [src: introducing-llm-gateway]. (2) 애플리케이션 코드는 건드리지 않는다; 바뀌는 건 `base_url` 한 줄이다 [src: introducing-llm-gateway]. (3) 정책은 코드가 아니라 LangSmith UI에서 설정한다 [src: introducing-llm-gateway].

다음은 spend 한도가 걸렸을 때 데이터 평면에서 일어나는 일을 다룬 의사코드다.

```python
# spend cap 초과 시 게이트웨이가 402를 돌려준다 (글에 명시된 동작).
try:
    resp = client.chat.completions.create(...)
except HTTPStatusError as e:
    if e.response.status_code == 402:
        # "clear error" — 명확한 에러 메시지가 함께 온다.
        # 여기서 재시도 루프를 무한히 돌리지 말 것: 한도는 곧 멈춤 신호다.
        handle_spend_cap(e)
```

게이트웨이는 한도 도달 시 `402`와 명확한 에러를 반환한다 [src: introducing-llm-gateway]. 애플리케이션은 이 `402`를 "잠깐 멈추고 사람이 본다"는 신호로 다뤄야지, 일반적인 재시도 가능 오류처럼 다시 때리면 안 된다. PII 경로는 코드가 인지하지 못하는 사이에 일어난다: 민감 데이터는 request/response 양방향에서 모델 도달 전·trace 기록 전에 redaction되고 에이전트는 멈추지 않고 계속 돈다 [src: introducing-llm-gateway]. 즉 redaction은 애플리케이션 코드 변경 없이 게이트웨이 계층에서 투명하게 일어난다.

## 결정 표 · Use-When / Avoid-When

이 글은 거버넌스 시장을 네 가지 형태로 분류하고 각각의 trade-off를 제시한다. 아래 표는 그 분류를 결정 가이드로 정리한 것이다 [src: introducing-llm-gateway].

| 형태 | Use-When (적합) | Avoid-When / Trade-off |
|---|---|---|
| **LLM Gateway** (framework-anchored) | 에이전트가 이미 LangSmith에 살고, 정책 이벤트가 trace 옆에 도착하길 원할 때 | LangSmith 생태계 밖이면 이점이 약함; 현재 private beta·LLM 호출만 커버 |
| **Network-layer gateway** | LLM 호출을 일반 API 트래픽처럼 다루고 rate limiting·routing·traffic governance가 우선일 때 | 정책이 fire될 때 *왜* fire됐는지 trace 컨텍스트가 없고, 정책 튜닝이 AI-aware하지 않음 |
| **Standalone guardrails platform** | 정교한 평가·정책(소형 eval 모델 기반)을 원하고 그 생태계를 end-to-end 채택할 의향이 있을 때 | 에이전트·trace·eval이 두 곳으로 갈라지고, 두 번째 관측 표면을 유지해야 함 |
| **Data-platform governance layer** | 팀이 이미 그 데이터 카탈로그/lakehouse에 깊이 들어가 있을 때 | 그렇지 않으면 도입이 feature add가 아니라 migration이 됨 |

추가 판단 기준:

- **Use-When**: spend 사고와 PII 유출을 *사전에* 막아야 하고, "차단 → trace → 수정" 루프를 한 표면에서 돌리고 싶을 때 [src: introducing-llm-gateway].
- **Avoid-When**: 지금 당장 tool call·agent-to-agent·MCP 호출까지 강제해야 한다면, 이들은 글이 "on the way"라 명시한 로드맵 항목이므로 현 beta로는 충분하지 않다 [src: introducing-llm-gateway].

## Failure Modes & Troubleshooting

런타임 거버넌스를 끼우면 새로운 실패 양상이 생긴다. 아래는 글의 동작 명세에서 직접 유도되는 것과, 그 명세가 시사하는 운영 주의점이다.

- **`402` 폭주 / 재시도 증폭**: spend cap 도달 시 `402`가 온다 [src: introducing-llm-gateway]. 에이전트의 retry 로직이 `402`를 transient로 오인하면, 막으려던 retry-loop 비용 사고를 게이트웨이 앞단에서 재현한다. → `402`는 비재시도 신호로 분기하고, layered cap(org/ws/user/key)에서 어느 수준이 걸렸는지부터 확인한다.
- **잘못된 redaction 신호 해석**: PII가 redaction되면 에이전트는 멈추지 않고 계속 돈다 [src: introducing-llm-gateway]. 즉 다운스트림 로직이 원본 민감값을 기대하면 조용히 빈/마스킹된 값으로 동작이 어긋날 수 있다. → redaction된 match를 trace로 click-through해 무엇이 가려졌는지 확인하고, 프롬프트/tool 설정을 그에 맞게 고친다.
- **trace 파편화 의심**: 게이트웨이를 거쳤더니 trace가 안 보인다고 느낄 때. 글에 따르면 proxied call은 같은 workspace에 남으므로(trace continuity), 보이지 않는다면 base_url·API key·workspace 매핑을 먼저 의심한다 [src: introducing-llm-gateway].
- **provider 키 누락**: 게이트웨이는 workspace secret의 provider 키를 부착한다 [src: introducing-llm-gateway]. 키 미등록이면 인증 실패가 게이트웨이 단에서 발생한다. → secret 등록과 base_url/LangSmith 키 교체가 둘 다 됐는지 확인한다.
- **감사 추적 공백 오해**: 모든 administrative action이 로깅된다 [src: introducing-llm-gateway]. 정책 변경 이력이 안 보인다면 별도 audit 파이프라인이 아니라 게이트웨이 audit log를 먼저 본다.

정확한 에러 본문·redaction 토큰 형식·정책 평가 순서는 글에 없으므로 공식 docs 캐싱이 필요한 discovery-only 사항이다.

## Worked Example

내 가게 매니저 같은 멀티테넌트 운영 OS에서 코딩/지원 에이전트를 LangSmith 위에 올린 팀을 가정하자. 글의 두 시나리오를 그대로 매핑한다 [src: introducing-llm-gateway].

1. **사고 예방 설정**: 에이전트의 `base_url`을 LangSmith Gateway endpoint로 바꾸고, provider 키를 workspace secret에 넣고, UI에서 정책을 건다 — 이게 설정의 전부다 [src: introducing-llm-gateway]. workspace 단위로 하드 spend cap을, 지원 워크플로에는 user/key 단위로 더 빡빡한 PII 정책을 건다(layered enforcement) [src: introducing-llm-gateway].

2. **비용 사고가 터지는 순간**: 코딩 에이전트가 밤사이 retry 루프에 빠진다. cap에 닿는 즉시 게이트웨이가 `402`를 돌려주어 1만 건·네 자릿수 청구서로 가기 전에 끊긴다 [src: introducing-llm-gateway]. 동시에 policy event가 LangSmith Engine에 떠 아침에 triage 대상으로 잡힌다 [src: introducing-llm-gateway].

3. **데이터 사고가 터지는 순간**: 환불 요청에 주민등록번호가 섞여 들어온다. 게이트웨이가 모델 도달 전·trace 기록 전에 redaction하므로 그 번호는 provider 로그·trace·다운스트림으로 전파되지 않고, 에이전트는 환불 처리를 계속한다 [src: introducing-llm-gateway].

4. **차단에서 수정까지 한 표면에서**: redaction된 match를 클릭해 그것을 만든 trace로 들어가, 에이전트가 무엇을 하고 있었는지 보고, system prompt나 tool 설정을 고친 뒤, 기존 test set으로 재평가한다 — 제품을 떠나지 않고 [src: introducing-llm-gateway]. 도구 수·컨텍스트 전환·상관관계 분석 비용이 모두 줄어드는 게 이 패턴의 실익이다 [src: introducing-llm-gateway].

로드맵은 더 깊은 보안 컨트롤, 유연한 강제(hard block 전 softer rollout, model fallback/substitution, rate limit), 그리고 tool·agent-to-agent·MCP 게이트웨이로 같은 강제 primitive를 확장하는 방향이다 [src: introducing-llm-gateway]. 다만 이들은 "보고된(reported) 로드맵"이며 현재 beta 동작이 아님에 유의한다.

## 근거 (Sources)
- [src: introducing-llm-gateway]
