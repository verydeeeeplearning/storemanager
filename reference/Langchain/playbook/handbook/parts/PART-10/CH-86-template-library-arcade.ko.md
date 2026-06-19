```json
{
  "id": "HB-86-template-library-arcade",
  "title": "Template Library와 Arcade MCP Gateway",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-10",
  "chapter": "CH-86",
  "topic_tags": [
    "mcp_a2a"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-agent-builder-template-library/article.md",
      "url": "https://www.langchain.com/blog/introducing-agent-builder-template-library",
      "title": "introducing-agent-builder-template-library",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/arcade-dev-tools-now-in-langsmith-fleet/article.md",
      "url": "https://www.langchain.com/blog/arcade-dev-tools-now-in-langsmith-fleet",
      "title": "arcade-dev-tools-now-in-langsmith-fleet",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Template Library와 Arcade MCP Gateway

에이전트를 "프롬프트 한 줄로 빌드"하는 단계까지 왔다면, 다음 병목은 두 가지로 좁혀진다. 하나는 빈 캔버스 문제(blank canvas) — 무엇부터 시작할지 모르는 상태이고, 다른 하나는 통합 세금(integration tax) — 에이전트가 실제로 일하려면 수십 개의 외부 도구에 안전하게 연결되어야 한다는 문제다. 이 챕터는 이 두 병목을 각각 공략하는 두 패턴을 다룬다. **Template Library**는 도구가 연결되고 지시문이 포함된 사전 제작 에이전트를 배포 시작점으로 제공하는 "콜드 스타트 해소" 패턴이고 [src: introducing-agent-builder-template-library], **Arcade MCP Gateway**는 수천 개의 에이전트 최적화 도구를 단일 보안 엔드포인트로 묶어 per-user·session-scoped 인가까지 처리하는 "도구 게이트웨이" 패턴이다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 두 패턴은 플랫폼 운영(Part 10) 관점의 제품 기능이므로, 여기서는 normative API가 아니라 아키텍처 패턴과 의사결정 기준으로만 다룬다.

## 핵심 개념 (Mental Model)

**Template = 실행 가능한 시작점, 워크플로우 자동화의 대체재.** 템플릿은 단순한 빈 스캐폴드가 아니라 "도구가 연결되고 에이전트 지시문이 포함된, 배포 준비가 된" 에이전트다 [src: introducing-agent-builder-template-library]. 핵심 정신 모델은 전통적 워크플로우 자동화와의 대비에 있다. 워크플로우 자동화는 모든 단계를 명시적으로 매핑하고 변경마다 디버깅에 시간을 쓰는 반면, 템플릿 기반 에이전트는 "팀원에게 피드백을 주듯" 자연어 피드백을 주면 학습한다 [src: introducing-agent-builder-template-library]. 즉 템플릿은 코드가 아니라 _초기 정책(initial policy)_ 을 배포하는 단위이고, 이후 진화는 결정론적 재배포가 아니라 대화형 교정으로 이뤄진다.

**Template은 도메인 파트너가 공동 제작한다.** 템플릿은 해당 도메인을 가장 잘 아는 회사들 — Tavily, PagerDuty, Exa, Box, Arcade 등 — 과 함께 제작되었다 [src: introducing-agent-builder-template-library]. 이 점이 중요한 이유는, 좋은 도구 통합과 좋은 도구 _설명(description)_ 이 별개의 자산이기 때문이다. 이는 두 번째 패턴으로 자연스럽게 연결된다.

**Gateway = LLM 게이트웨이 논리를 도구에 적용한 것.** 게이트웨이는 에이전트가 외부 서비스에 연결하는 방식을 단순화하는 패턴이다. LLM 게이트웨이가 모델 제공자에 대한 접근과 자격증명을 중앙화하듯, 같은 논리를 도구에 적용한 것이 도구 게이트웨이다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 도구마다 자체 auth 흐름, 자체 API 특이점, 자체 유지보수가 필요하고 이것이 팀이 쓰는 모든 도구에 곱해지면 통합 세금이 빠르게 누적된다 [src: arcade-dev-tools-now-in-langsmith-fleet]. Arcade MCP Gateway는 이를 단일 접근점으로 압축한다.

**"API 래퍼가 아니다"가 핵심 차별점.** 많은 MCP 서버가 기존 REST API를 MCP 프로토콜로 감싸기만 한다. 이는 표준화된 도구 발견(tool discovery)은 주지만 도구가 _실제로 작동하는 방식_ 은 바꾸지 않는다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 문제는 호출 주체가 에이전트라는 점이다. API는 "인간 프로그래머가 어떤 엔드포인트를 호출할지 결정한다"는 가정 위에 설계되어, 큰 표면적·많은 파라미터 조합을 노출하고 스키마는 의도가 아니라 데이터 형태를 기술한다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 에이전트가 자연어 맥락에서 이를 잘못 다루면 hallucinated parameter, 부실한 도구 선택, 무관한 엔드포인트를 순회하며 토큰을 낭비하는 결과가 나온다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 따라서 Arcade 도구는 전체 API 표면이 아니라 "에이전트가 실제로 해야 하는 것"으로 좁혀지고, 일관된 구조 패턴을 따르며, 설명은 언어 모델이 도구를 선택·호출하는 방식에 맞춰 작성된다 — 더 나은 설명이 더 나은 도구 선택을 만든다 [src: arcade-dev-tools-now-in-langsmith-fleet].

**인가는 per-user·session-scoped·런타임 최소권한.** 게이트웨이가 단일 엔드포인트를 제공한다고 해서 권한이 평탄화되는 것은 아니다. Arcade는 per-user, session-scoped 인가를 처리하고 각 액션은 런타임에 최소권한(least privilege)을 강제하며, 에이전트가 대신 행동하는 _특정 사용자_ 의 권한을 상속한다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 이것이 "서로 다른 사람이 서로 다른 시스템에 서로 다른 접근 권한을 갖는" 환경에서 에이전트 도구가 작동하게 만드는 메커니즘이다 [src: arcade-dev-tools-now-in-langsmith-fleet].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph Start["콜드 스타트 해소"]
    P[자연어 프롬프트] -->|빈 캔버스| AB[Agent Builder / Fleet]
    TL[Template Library<br/>도구연결+지시문 포함] -->|배포 준비 완료| AB
    PT[파트너 제작 템플릿<br/>Tavily·PagerDuty·Exa·Box·Arcade] --> TL
  end

  AB -->|대화형 교정| AB

  subgraph Tools["도구 접근 = Gateway 패턴"]
    AB -->|단일 보안 엔드포인트| GW[Arcade MCP Gateway]
    GW --> S1[(Salesforce)]
    GW --> S2[(Asana / Zendesk)]
    GW --> S3[(Notion / Slack ...)]
  end

  subgraph Auth["인가: per-user, session-scoped"]
    GW --> AZ{credential 흐름}
    AZ -->|Assistant: 사용자 본인 자격증명| U[(다운스트림에서<br/>그 사용자 권한 반영)]
    AZ -->|Claw: 고정 공유 자격증명| T[(팀/서비스 명의 행동)]
  end
```

위 다이어그램의 두 진입 경로(빈 프롬프트 vs 템플릿)와 게이트웨이를 통한 단일 엔드포인트 분기는 모두 소스 패턴이다 [src: introducing-agent-builder-template-library] [src: arcade-dev-tools-now-in-langsmith-fleet]. 자격증명 흐름이 Assistant/Claw 두 모드로 갈라지는 구조도 소스에 근거한다 [src: arcade-dev-tools-now-in-langsmith-fleet].

## 코드 워크스루 (annotated)

아래는 **개념을 보여주기 위한 의사코드(pseudo-code)** 다. 소스는 블로그(패턴 증거)이므로 정확한 클래스명·시그니처·파라미터는 제시하지 않는다. 실제 구성 절차와 식별자는 공식 docs 캐싱이 필요하다(discovery-only).

```python
# 의사코드 — 정확한 API 아님. 패턴 예시.
# 1) 게이트웨이를 하나의 보안 엔드포인트로 등록한다.
gateway = connect_arcade_gateway(
    account="org-or-team-account",   # 조직 단위 또는 팀/유스케이스별 게이트웨이
    scope="team:sales",              # 팀별로 좁힌 게이트웨이도 가능
)

# 2) 에이전트의 자격증명 흐름 모드를 고른다.
#    - assistant 모드: 각 사용자의 본인 자격증명을 전달
#    - claw 모드: 모든 사용자에게 공유되는 고정 자격증명
agent = build_agent(
    template="incident-responder",   # Template Library 시작점
    tools=gateway,                   # 수천 개 도구를 단일 엔드포인트로
    credential_mode="assistant",     # 최소권한·per-user 인가
    approvals=["send_external_email"],  # 승인 요구 액션 지정
)

# 3) 런타임: 도구 호출 시 그 사용자의 권한이 상속된다(least privilege).
result = agent.run(
    user="alice@store.example",      # 이 사용자의 권한 범위 내에서만 실행
    input="어제 PagerDuty 알림을 분석하고 runbook과 대조해줘",
)
```

이 워크스루가 보여주는 세 가지 핵심: (1) 템플릿은 도구·지시문이 미리 묶인 시작점이고 지시문·도구·승인 요구를 사후 커스터마이즈할 수 있다 [src: introducing-agent-builder-template-library]. (2) 게이트웨이 연결은 "계정 연결 → 게이트웨이 선택 → 수 분 내 도구 접근"의 흐름이다 [src: arcade-dev-tools-now-in-langsmith-fleet]. (3) `credential_mode`의 두 값은 소스의 Assistant/Claw 구분을 반영하며, Assistant는 사용자 본인 자격증명을 전달해 다운스트림에서 그 사용자 권한을 반영하고 Claw는 팀/서비스 명의로 행동할 때 쓰는 고정 공유 자격증명이다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 모델 선택 또한 잠금이 없어 OpenAI·Anthropic·Google Gemini 및 OpenAI/Anthropic 스펙을 따르는 커스텀·오픈소스 모델을 쓸 수 있다 [src: introducing-agent-builder-template-library] — 정확한 provider 연결 절차는 discovery-only.

## 결정 표 · Use-When / Avoid-When

| 패턴 | Use-When | Avoid-When |
|------|----------|------------|
| **Template Library에서 시작** | 흔한 직무(이메일 분류, 캘린더 브리핑, 인시던트 대응, 문서 인테이크, 경쟁사 리서치 등)를 빠르게 배포하고 싶을 때 [src: introducing-agent-builder-template-library] | 도메인이 매우 특수해 어떤 템플릿도 맞지 않고, 프롬프트로 새로 만드는 편이 교정 비용이 낮을 때 |
| **프롬프트로 새로 빌드** | 요구가 독특해 템플릿이 오히려 잘못된 가정을 주입할 때; Agent Builder가 후속 질문으로 요구를 좁혀주는 흐름이 유리할 때 [src: introducing-agent-builder-template-library] | 잘 정의된 흔한 직무라 이미 검증된 템플릿이 존재할 때(중복 노동) |
| **Arcade MCP Gateway 도입** | 다수 외부 도구(Salesforce·Asana·Zendesk·Notion·Slack 등)에 걸친 통합 세금이 크고, 단일 엔드포인트·중앙 자격증명·거버넌스가 필요할 때 [src: arcade-dev-tools-now-in-langsmith-fleet] | 도구가 한두 개뿐이고 게이트웨이 도입 오버헤드가 통합 세금보다 클 때 |
| **Assistant 자격증명 모드** | 액션이 _개별 사용자_ 권한을 반영해야 하고, 사람마다 다운스트림 접근 수준이 다를 때 [src: arcade-dev-tools-now-in-langsmith-fleet] | 에이전트가 팀/서비스 명의로 일관되게 행동해야 할 때(→ Claw) |
| **Claw 자격증명 모드** | 에이전트가 개인이 아니라 팀/서비스를 대표하며 고정 자격증명 집합으로 충분할 때 [src: arcade-dev-tools-now-in-langsmith-fleet] | per-user 최소권한·감사 추적이 필수일 때(→ Assistant) |
| **조직 단일 게이트웨이 vs 팀별 게이트웨이** | 전사 표준 도구셋이면 단일, 유스케이스가 갈리면 팀별로 좁힌 게이트웨이 [src: arcade-dev-tools-now-in-langsmith-fleet] | 좁힐 필요 없는데 게이트웨이를 과도하게 쪼개 운영 복잡도만 키울 때 |
| **얇은 API-래퍼 MCP 서버 사용** | 단순히 표준 tool discovery만 필요하고 호출 빈도가 낮을 때 | 에이전트가 직접 호출하며 큰 API 표면·모호한 스키마로 hallucinated parameter·토큰 낭비 위험이 클 때(→ 에이전트 최적화 도구) [src: arcade-dev-tools-now-in-langsmith-fleet] |

## Failure Modes & Troubleshooting

- **부실한 도구 선택 / hallucinated parameters.** 원인은 보통 도구가 큰 API 표면을 그대로 노출하고 설명이 데이터 형태만 기술할 때다. 에이전트는 의도를 추론하지 못해 무관한 엔드포인트를 순회하며 토큰을 낭비한다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 대응: 에이전트가 실제로 해야 할 일로 좁혀지고 LLM 선택·호출 방식에 맞춰 설명이 작성된 에이전트 최적화 도구로 교체한다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 더 나은 설명 = 더 나은 도구 선택.
- **통합 세금 폭증.** 도구마다 별도 auth 흐름·API 특이점·유지보수가 쌓이고 팀 도구 수에 곱해진다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 대응: 개별 연결을 단일 게이트웨이 엔드포인트로 중앙화하고 자격증명·거버넌스를 한 곳에서 관리한다.
- **권한 과다(over-permission) / 잘못된 사용자 명의 행동.** 모든 호출이 동일 자격증명으로 나가면 다운스트림에서 사용자별 권한 경계가 무너진다. 대응: Assistant 모드로 per-user·session-scoped 최소권한을 강제해 에이전트가 대신 행동하는 사용자의 권한을 상속하게 한다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 서비스 명의가 의도된 경우에만 Claw를 쓴다.
- **템플릿이 잘못된 기본값을 주입.** 도메인이 안 맞는 템플릿을 쓰면 숨은 가정(승인 정책·도구 선택)이 그대로 따라온다. 대응: 템플릿은 시작점일 뿐 지시문·도구·승인 요구를 수정 가능하다는 점을 활용해 즉시 커스터마이즈하거나, 프롬프트 기반 신규 빌드로 전환한다 [src: introducing-agent-builder-template-library].
- **잘못된 모델-잡 매칭.** 야간 이메일 요약과 실시간 응답은 비용·지연·추론 요구가 다르다 [src: introducing-agent-builder-template-library]. 대응: 단일 모델 잠금에 갇히지 말고 잡 특성에 맞는 provider/모델을 고른다(예: 보고된 사례로 Baseten은 실시간 상호작용을 위해 빠르게 응답하는 모델로 에이전트를 구축 — reported) [src: introducing-agent-builder-template-library]. 정확한 연결 절차는 discovery-only.
- **승인 게이트 미설정으로 인한 위험 액션 자동 실행.** 템플릿은 승인 요구를 설정할 수 있으므로 외부로 나가는 액션(메일 발송 등)은 명시적 approval로 묶는다 [src: introducing-agent-builder-template-library]. (HITL resume의 커널 메커니즘 정본은 Part 3/CH-11 계열을 cross-ref.)

## Worked Example

시나리오: 소규모 매장 운영팀이 인시던트 대응 에이전트를 빠르게 띄우고 싶다.

1. **시작점 선택.** 빈 캔버스 대신 Template Library의 Incident Responder 템플릿을 고른다. 이 템플릿은 알림을 분석하고 runbook과 대조해 액션을 추천하도록 도구·지시문이 미리 묶여 있다 [src: introducing-agent-builder-template-library].
2. **도구 확장.** 기본 통합만으로 부족해, 매장이 쓰는 다른 SaaS(예: 티켓팅·메신저)에 닿아야 한다. 개별 통합 대신 Arcade MCP Gateway를 연결한다 — 계정 연결, 게이트웨이 선택만으로 수 분 내에 Salesforce·Asana·Zendesk 등 수많은 앱에 접근한다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 게이트웨이는 조직 단위로 하나만 둘 수도, 운영팀 유스케이스에 맞춰 좁힐 수도 있다 [src: arcade-dev-tools-now-in-langsmith-fleet].
3. **인가 모드 결정.** 야간 당직자마다 다운스트림 시스템 접근 수준이 다르므로 Assistant 모드를 택해 각 사용자의 본인 자격증명을 전달하고, 액션이 그 사용자의 권한을 반영하게 한다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 만약 에이전트가 "운영팀 서비스" 명의로 일관되게 행동해야 한다면 Claw 모드로 고정 자격증명을 쓴다 [src: arcade-dev-tools-now-in-langsmith-fleet].
4. **승인·모델 튜닝.** 외부 통지 발송에는 approval을 건다 [src: introducing-agent-builder-template-library]. 실시간 알림 처리라 지연이 중요하므로 빠르게 응답하는 모델 provider를 고른다(잡 특성별 모델 매칭) [src: introducing-agent-builder-template-library].
5. **대화형 교정.** 첫 며칠간 잘못된 추천이 나오면 코드 재작성이 아니라 팀원에게 피드백 주듯 자연어로 교정하면 에이전트가 학습한다 [src: introducing-agent-builder-template-library].

결과적으로 빈 캔버스(콜드 스타트)와 통합 세금이라는 두 병목을 각각 템플릿과 게이트웨이로 해소하면서, 권한 경계는 per-user 최소권한으로 유지한다. 본 챕터는 제품 사례(EVIDENCE) 성격이므로 위 절차의 정확한 UI 라벨·API·CLI는 공식 docs 캐싱이 필요하다(discovery-only).

## 근거 (Sources)
- [src: introducing-agent-builder-template-library]
- [src: arcade-dev-tools-now-in-langsmith-fleet]
