```json
{
  "id": "HB-87-agent-authorization",
  "title": "두 가지 agent 인가: Assistants vs Claws",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-10",
  "chapter": "CH-87",
  "topic_tags": [
    "rls_multitenancy"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/two-different-types-of-agent-authorization/article.md",
      "url": "https://www.langchain.com/blog/two-different-types-of-agent-authorization",
      "title": "two-different-types-of-agent-authorization",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-langsmith-fleet/article.md",
      "url": "https://www.langchain.com/blog/introducing-langsmith-fleet",
      "title": "introducing-langsmith-fleet",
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

# 두 가지 agent 인가: Assistants vs Claws

agent를 만드는 일이 엔지니어의 전유물에서 누구나 프롬프트 한 줄로 해내는 일로 바뀌면서, 어려움의 무게중심은 "어떻게 만드느냐"에서 "누구의 권한으로 도구를 호출하느냐"로 옮겨갔다. 이 챕터는 agent **인가(authorization)** — agent가 Slack·Notion·Salesforce 같은 외부 도구를 호출할 때 *누구로 인증하는가* — 라는 한 가지 질문을 다룬다. 핵심 주장은 단순하다: 정답은 하나가 아니라 두 가지이며, 그 둘(on-behalf-of vs 고정 자격증명)은 서로 다른 위협 모델과 운영 패턴을 갖는다는 것이다 [src: two-different-types-of-agent-authorization]. 본 챕터는 Part 10(플랫폼 운영) 관점에서 이 두 인가 모델의 멘탈 모델, credential flow, HITL 게이팅, 감사 추적을 다룬다. (인증 vs 인가의 일반론과 product API의 normative 시그니처는 본 챕터 범위 밖이며, 정확한 API는 공식 docs 캐싱이 필요하다 — discovery-only.)

## 핵심 개념 (Mental Model)

agent 인가의 출발점은 **"who does it authenticate as"** — agent가 데이터를 끌어오기 전에 누구로서 인증하는가 — 라는 질문이다 [src: two-different-types-of-agent-authorization]. 이 한 줄이 두 갈래로 나뉜다.

**1) On-behalf-of (Assistants).** 전통적으로 사람들이 agent를 생각하던 방식이다. onboarding agent가 Alice와 상호작용할 때는 Rippling에서 Alice의 정보를, Notion에서 Alice가 접근 권한을 가진 페이지만 볼 수 있어야 한다. Bob이 같은 agent를 쓰면 Bob의 권한 경계 안에서만 동작한다. 즉 agent는 호출자의 권한을 **상속**한다. 이를 구현하려면 (a) 지금 쓰는 사람이 Alice인지 Bob인지 식별하는 방법, (b) 그 user ID를 런타임에 도구로 전달되는 auth credential로 매핑하는 방법, 두 가지가 필요하다 [src: two-different-types-of-agent-authorization]. Fleet 구현에서 Assistant는 각 도구에 대해 사용자가 OAuth로 개별 인증하며, agent는 그 사용자의 권한 안에서만 행동한다 [src: introducing-langsmith-fleet].

**2) 고정 자격증명 (Claws).** OpenClaw 등장 이후 부상한 모델이다. Alice가 agent를 만들어 text·email·Twitter 같은 채널로 타인에게 노출하면, 타인이 상호작용할 때 agent는 end user의 credential이 아니라 **Alice가 부여한 authorization**을 쓴다 [src: two-different-types-of-agent-authorization]. Alice 본인 계정을 그대로 쓰면 Alice가 접근 가능한 모든 Notion 문서가 노출될 위험이 있어, 실무에서는 그 agent 전용 계정(dedicated account)을 만들어 접근 범위를 통제한다. 모든 사용자가 사실상 동일한 credential 집합을 공유하게 된다 [src: two-different-types-of-agent-authorization]. Fleet에서 Claw는 누가 실행하든 fixed credential을 쓰며, 사용자가 도구마다 로그인할 필요가 없다 — Linear Slack bot처럼 팀 전체가 같은 자격으로 issue를 검색·생성하는 경우에 유용하다 [src: introducing-langsmith-fleet].

**왜 둘 다 필요한가.** Fleet을 출시하며 LangChain은 사람들이 두 종류를 모두 원한다는 것을 관찰했다: 어떤 때는 타인이 자기 credential로 쓰게 하고 싶고, 어떤 때는 agent가 고정된 credential을 갖길 원한다 [src: two-different-types-of-agent-authorization]. 그래서 agent identity 모델은 *credential model*(누구를 대신해 행동하는가)과 *permission model*(누가 use/edit/share 할 수 있는가)을 분리한다 [src: introducing-langsmith-fleet].

**HITL의 필연성.** 고정 credential agent를 채널로 노출하면 다양한 방식으로 쓰일 수 있게 열어주는 것이다. 위험하거나 민감한 행동을 할 수 있다면 human-in-the-loop guardrail로 그 행동을 gating해야 한다 [src: two-different-types-of-agent-authorization]. 인가 타입은 곧 신뢰 경계를 정의하므로, HITL은 옵션이 아니라 인가 설계의 일부다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    U1[Alice] -->|invoke| A{agent type?}
    U2[Bob] -->|invoke| A
    A -->|Assistant<br/>on-behalf-of| OBO[per-user credential<br/>OAuth per tool]
    A -->|Claw<br/>fixed credential| FX[shared service account]
    OBO -->|Alice's creds| T1[(Notion: Alice scope)]
    OBO -->|Bob's creds| T2[(Notion: Bob scope)]
    FX -->|same creds always| T3[(Notion: agent account scope)]
    T1 --> GW[Gateway / runtime]
    T2 --> GW
    T3 --> GW
    GW -->|sensitive action?| HITL{HITL gate}
    HITL -->|approve| EXEC[execute]
    HITL -->|reject| STOP[blocked]
    EXEC --> TR[trace: who acted,<br/>on whose behalf,<br/>what creds, each step]
```

credential이 도구로 흘러드는 경로를 게이트웨이 관점에서 보면 다음과 같다. 게이트웨이는 모델 provider의 credential을 중앙화하는 LLM gateway와 동일한 논리를 도구에 적용한다 [src: arcade-dev-tools-now-in-langsmith-fleet].

```
            ┌─────────── Fleet (configure credential flow) ───────────┐
 Assistant ─┤ pass each user's own creds  ─┐                          │
 Claw ──────┤ pass fixed shared creds      ─┤                          │
            └──────────────────────────────┼──────────────────────────┘
                                           ▼
                              ┌─────────────────────────┐
                              │  MCP Gateway (single     │
                              │  secure endpoint)        │
                              │  per-user, session-      │
                              │  scoped authorization,   │
                              │  least privilege @runtime│
                              └────────────┬─────────────┘
                                           ▼
              Salesforce · Asana · Zendesk · Notion · ... (7,500+ tools)
```

## 코드 워크스루 (annotated)

아래는 인가 타입을 런타임 credential resolution으로 환원한 **개념 의사코드**다. Fleet/Arcade의 실제 클래스·시그니처가 아니라 본 챕터의 contract 디렉터리에도 매핑되지 않는 패턴 설명이므로, 정확한 API는 공식 docs 캐싱이 필요하다(discovery-only).

```python
# 개념 의사코드 — 실제 SDK 시그니처 아님
class AgentIdentity:
    def __init__(self, mode):           # mode: "assistant" | "claw"
        self.mode = mode

    def resolve_credentials(self, caller, tool):
        if self.mode == "assistant":
            # on-behalf-of: 호출자 본인 credential로 인증
            return caller.oauth_token(tool)      # 없으면 OAuth 유도
        else:
            # claw: 고정 service account, 호출자 무관
            return self.fixed_service_credential(tool)

def run_tool(agent, caller, tool, args):
    creds = agent.identity.resolve_credentials(caller, tool)
    if tool.is_sensitive:                 # 채널 노출 + 위험 행동
        if not hitl_inbox.approve(caller, tool, args):
            return Blocked("HITL rejected")
    result = gateway.call(tool, args, creds)  # least privilege @runtime
    trace.record(agent, caller, creds.principal, tool, args, result)
    return result
```

이 코드가 인코딩한 세 가지 불변식을 산문으로 근거 짓는다. 첫째, `resolve_credentials`의 분기는 Assistant가 "호출자 본인 권한 안에서" 행동하고 Claw가 "누가 실행하든 동일 credential"을 쓴다는 두 정의를 그대로 옮긴 것이다 [src: introducing-langsmith-fleet]. 둘째, `tool.is_sensitive` 게이트는 고정 credential agent를 채널로 노출할 때 민감/위험 행동을 HITL로 막아야 한다는 요구에서 온다 [src: two-different-types-of-agent-authorization]. 셋째, `trace.record`가 남기는 "어느 agent가, 누구를 대신해, 어떤 credential로, 각 단계에서 무엇을 했는가"는 audit trail의 완전성 요건이다 [src: introducing-langsmith-fleet]. 게이트웨이가 `least privilege @runtime`을 강제하고 호출자별 권한을 상속한다는 점은 Arcade가 per-user, session-scoped authorization을 처리한다는 패턴과 정렬한다 [src: arcade-dev-tools-now-in-langsmith-fleet].

(durable checkpoint·resume 메커니즘 정본은 CH-11, streaming은 CH-12, eval 메커니즘은 Part 8을 참조. 본 챕터는 인가 모델만 다룬다.)

## 결정 표 · Use-When / Avoid-When

| 상황 | Assistant (on-behalf-of) | Claw (고정 credential) |
|---|---|---|
| 사용자마다 문서 접근 권한이 다름 (예: Notion 지식베이스) | **Use** — 각자 자기 권한으로 [src: introducing-langsmith-fleet] | Avoid — 권한 경계 무너짐 |
| 팀 전체가 동일 자격으로 같은 작업 (예: Linear Slack bot) | Avoid — 개별 OAuth 불필요한 마찰 | **Use** — 공유 service account [src: introducing-langsmith-fleet] |
| 누가 보내든 내 캘린더 기준으로 응답하는 email agent | Avoid | **Use** + 발송은 HITL gate [src: two-different-types-of-agent-authorization] |
| agent를 text/email/Twitter로 외부 노출 | Avoid (채널-유저 매핑 필요) | **Use** + dedicated account로 범위 제한 [src: two-different-types-of-agent-authorization] |
| 민감한 개인 작업, 사용자별 inbox 격리 필요 | **Use** — 각 사용자 행동이 private 유지 [src: introducing-langsmith-fleet] | Avoid |
| 채널-유저 ID ↔ 플랫폼 ID 매핑이 없는 채널 | Avoid (Assistant 공유 불가) [src: two-different-types-of-agent-authorization] | **Use** |

운영 가드: Assistant를 공유하려면 채널 내 end user(예: Slack user ID)를 플랫폼 ID로 매핑해야 하므로, 그 매핑을 지원하는 채널의 부분집합에서만 Assistant가 가능하다 [src: two-different-types-of-agent-authorization]. Claw에 자체 Slack bot을 붙이면 팀 리소스로 동작한다 [src: introducing-langsmith-fleet].

## Failure Modes & Troubleshooting

- **Confused deputy(혼동된 대리자).** Claw가 Alice의 *개인* 계정 credential을 그대로 들고 있으면, Bob이 그 agent에게 "Alice의 private Notion 문서"를 물어 우회 열람할 수 있다. 완화: 개인 계정 대신 dedicated account를 만들어 접근 범위를 명시적으로 통제한다 [src: two-different-types-of-agent-authorization].
- **Cross-user 데이터 누수(memory).** Assistant가 Alice에 관한 민감 정보를 기억했다가 Bob과의 대화에서 흘리면 격리가 깨진다. 현재 완화는 access permission(공유 시 memory 편집 가능 여부 선택)이며, user-specific memory는 future work로 예고됨 [src: two-different-types-of-agent-authorization]. (메모리 정책 정본은 Part 5, deepagents 내부 압축은 CH-22.)
- **무게이트 위험 행동.** 고정 credential agent를 채널 노출했는데 발송·캘린더 초대 같은 행동에 HITL이 없으면, 임의 입력이 곧장 부작용으로 이어진다. 완화: 민감 행동을 HITL guardrail 뒤로 보낸다 [src: two-different-types-of-agent-authorization].
- **Inbox 권한 오설정.** Claw에서는 edit 권한자만 Inbox에서 행동을 검토할 수 있고, Assistant에서는 각 사용자 행동이 그 사용자 Inbox에 private로 남는다. 이를 혼동하면 검토 누락 또는 프라이버시 침해가 난다 [src: introducing-langsmith-fleet].
- **도구 연결 폭증으로 인한 인가 표류.** 도구마다 별도 auth flow·API 특이성·유지보수가 붙어 integration tax가 쌓인다. 완화: gateway로 credential과 접근을 중앙화하고, 사용자별로 자기 credential·관련 도구만 받게 한다 [src: arcade-dev-tools-now-in-langsmith-fleet].
- **나쁜 도구 선택/환각 파라미터.** REST API를 그대로 MCP로 감싸면 표면이 넓어 agent가 hallucinated parameter·잘못된 도구 선택·토큰 낭비를 일으킨다. 완화: agent가 실제로 필요한 것에 좁혀진, 일관된 구조의 도구를 쓴다(보고된 패턴) [src: arcade-dev-tools-now-in-langsmith-fleet].

## Worked Example

LangChain이 실제로 만든 세 agent로 인가 결정을 구체화한다 [src: two-different-types-of-agent-authorization].

1. **Onboarding Agent — Assistant.** Slack·Notion에 접근하고 Slack에 노출. end user의 Slack·Notion credential을 사용한다. Alice가 쓰면 Alice 권한, Bob이 쓰면 Bob 권한. 사용자별 문서 접근이 다르므로 on-behalf-of가 정답이다.

2. **Email Agent — Claw.** 들어오는 이메일에 응답한다. 누가 보내든 *내* 캘린더를 보고 회의 가능 시간을 판단해 내 명의로 응답을 시도한다. 발신자가 누구든 동일한 credential(내 것)을 써야 하므로 Claw다. 단, 이메일·캘린더 초대 *발송*은 HITL guardrail 뒤에 둔다 — 채널로 열려 있어 임의 입력이 부작용으로 직결되기 때문이다.

3. **Product Agent — Claw.** 경쟁사를 모니터링하고 제품 질문·로드맵을 돕는다. 자체 Notion 계정을 갖고 custom Slack bot으로 노출된다. 팀 리소스이므로 dedicated account 기반 고정 credential이 맞다.

이제 운영 관점을 한 겹 더한다. Arcade gateway를 끼우면 Onboarding Agent(Assistant)는 각 사용자의 credential을 도구 호출 시 전달해 downstream 권한을 그대로 반영하고, Product Agent(Claw)는 모든 사용자에게 공유되는 fixed credential을 쓴다 [src: arcade-dev-tools-now-in-langsmith-fleet]. 모든 행동은 LangSmith tracing에 구조화되어 "어느 agent가, 누구를 대신해, 어떤 credential로, 각 단계에서 무엇을 했는지" audit trail로 남는다 [src: introducing-langsmith-fleet]. Store OS 맥락(멀티테넌트 자영업 OS)으로 옮기면, 점주 본인 데이터를 다루는 작업은 Assistant(RLS 경계 상속), 매장 공용 자동화(예: 리뷰 모니터링)는 Claw + 발송류 HITL로 매핑하는 것이 자연스럽다 — 단 이 매핑의 권한 강제는 프롬프트가 아니라 코드/테스트로 강제해야 한다(본 레포 SPEC §5.1, 보고된 product 패턴과 정렬).

## 근거 (Sources)
- [src: two-different-types-of-agent-authorization]
- [src: introducing-langsmith-fleet]
- [src: arcade-dev-tools-now-in-langsmith-fleet]
