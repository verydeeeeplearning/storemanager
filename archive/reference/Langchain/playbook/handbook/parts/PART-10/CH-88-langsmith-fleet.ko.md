```json
{
  "id": "HB-88-langsmith-fleet",
  "title": "LangSmith Fleet: enterprise agent 워크스페이스 운영",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-10",
  "chapter": "CH-88",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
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
      "local_path": "reference/Langchain/articles/two-different-types-of-agent-authorization/article.md",
      "url": "https://www.langchain.com/blog/two-different-types-of-agent-authorization",
      "title": "two-different-types-of-agent-authorization",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# LangSmith Fleet: enterprise agent 워크스페이스 운영

에이전트를 한두 개 만드는 것은 더 이상 어려운 일이 아니다. 진짜 어려운 문제는 그다음, 즉 조직 전체에 흩어진 수십 개의 에이전트를 **누가 소유하고, 무엇으로 인증하며, 누가 감사할 수 있는가**를 통제하는 일이다. LangSmith Fleet은 이 "에이전트 운영(fleet operations)" 표면을 다루는 enterprise 워크스페이스로, 개별 에이전트가 자기만의 메모리·도구·skill을 갖고 팀의 일상 채널(Slack/Gmail 등)로 노출되는 환경을 가정한다 [src: introducing-langsmith-fleet]. 이 챕터는 Fleet이 제시하는 **identity·permissions·inbox·observability** 네 축과, 그 중심에 놓인 두 종류의 agent authorization 모델을 운영 관점에서 해부한다. 이 장은 Part 10(플랫폼 운영)에 속하므로 deep agents의 *런타임 메커니즘*은 다루지 않는다(런타임은 Part 3 참조). HITL resume의 커널 메커니즘 정본은 CH-11 계열이며 여기서는 운영 정책으로만 본다.

## 핵심 개념 (Mental Model)

Fleet의 멘탈 모델은 "에이전트 = 운영 자산(operated asset)"이다. 코드 한 줄을 짜는 것보다, 만들어진 에이전트를 **공유·인증·승인·감사**하는 라이프사이클이 본질이라는 전환이다 [src: introducing-langsmith-fleet]. 이 전환을 떠받치는 핵심 개념은 두 개의 직교(orthogonal) 축이다.

**축 1 — Authorization type (인증 주체가 누구인가).** 에이전트가 외부 도구(Slack, Notion, Rippling 등)를 호출할 때 *누구로서 authenticate 하는가*를 결정한다 [src: two-different-types-of-agent-authorization]. 두 갈래로 갈린다.

- **Assistant**: "on-behalf-of" 모델. 에이전트를 호출한 *그 사용자*의 자격으로 동작한다. Alice가 호출하면 Alice의 Notion 권한 안에서만 문서를 보고, Bob이 호출하면 Bob의 권한 안에서만 본다. 사용자별로 OAuth로 개별 인증한다 [src: two-different-types-of-agent-authorization].
- **Claw**: 고정 자격(fixed credentials) 모델. 누가 호출하든 동일한 service account로 동작한다. Linear-Slack 봇처럼 팀 전체가 같은 자격으로 이슈를 검색/생성하는 공용 리소스에 적합하다 [src: introducing-langsmith-fleet].

이 구분이 왜 생겼는가는 역사적으로 분명하다. 원래 사람들은 에이전트를 당연히 on-behalf-of로 생각했지만, OpenClaw처럼 한 사람이 만든 에이전트를 여러 채널로 *타인에게 노출*하는 패턴이 등장하면서, 만든 사람의 개인 자격을 그대로 쓰면 사적 문서가 새어나가는 문제가 드러났다. 그 해법으로 사람들이 "에이전트 전용 계정"을 따로 파던 관행을 Fleet이 1급 개념(Claw)으로 흡수한 것이다 [src: two-different-types-of-agent-authorization].

**축 2 — Sharing/permission (누가 무엇을 할 수 있는가).** authorization과 별개로, 워크스페이스 안에서 *이 에이전트 자체*를 누가 만질 수 있는지를 통제한다. **Who**(개별 사용자 vs 워크스페이스 전체) × **What**(Can clone / Can run / Can edit) 두 차원으로 구성된다 [src: introducing-langsmith-fleet].

두 축은 독립적이다. "Claw이면서 run-only로 공유된 에이전트", "Assistant이면서 edit 가능한 에이전트"가 모두 성립한다. 운영자는 이 두 축을 머릿속에서 분리해야 정책 사고가 꼬이지 않는다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph Channels["Channels (Slack / Gmail / Outlook / Teams)"]
    U1["Alice @mention"]
    U2["Bob DM"]
    INC["Incoming email"]
  end

  subgraph Fleet["LangSmith Fleet workspace"]
    direction TB
    PERM["Sharing & Permissions<br/>(Who × clone/run/edit)"]
    subgraph AGENTS["Agents"]
      AST["Assistant<br/>(on-behalf-of)"]
      CLW["Claw<br/>(fixed creds)"]
    end
    INBOX["Agent Inbox<br/>(HITL approve/reject)"]
    OBS["Observability / Tracing<br/>(audit trail)"]
  end

  subgraph Tools["External tools"]
    NOTION["Notion"]
    RIPPLING["Rippling"]
    LINEAR["Linear"]
  end

  U1 --> AST
  U2 --> AST
  INC --> CLW
  PERM -. gates .-> AGENTS

  AST -- "user OAuth creds" --> NOTION
  AST -- "user OAuth creds" --> RIPPLING
  CLW -- "shared service account" --> LINEAR
  CLW -- "shared service account" --> NOTION

  AGENTS --> INBOX
  AGENTS --> OBS
```

ASCII로 본 두 authorization 경로의 자격 흐름 차이:

```
Assistant 경로:
  caller(Alice) --[Alice의 OAuth token]--> tool --> Alice 권한 범위 데이터만

Claw 경로:
  caller(anyone) --[고정 service account]--> tool --> 그 계정 권한 범위 데이터
                                          \--> sensitive action? --> Inbox(HITL gate)
```

위 그림에서 핵심은 화살표에 실린 *자격(credential)* 라벨이다. Assistant는 호출자별 토큰이 도구로 흐르고, Claw는 동일 service account가 흐른다 [src: two-different-types-of-agent-authorization]. 그리고 Claw처럼 공용 자격을 채널로 노출할 때 위험·민감 액션은 Inbox의 HITL gate를 통과해야 한다 [src: introducing-langsmith-fleet].

## 코드 워크스루 (annotated)

정확한 SDK 시그니처/필드명은 소스 블로그에 명시되지 않았다. 아래는 두 글이 묘사한 *개념 모델*을 구성(config) 형태로 의사 표현한 것이며, 정확한 API/스키마는 공식 docs 캐싱이 필요하다(discovery-only).

다음 의사 설정은 "Assistant" 한 대를 정의한다. 호출자별 OAuth로 도구에 인증하고, Slack 채널로 노출된다는 패턴을 표현한다 [src: two-different-types-of-agent-authorization].

```yaml
# 의사 표현 (illustrative only — 정확한 키는 공식 docs 확인 필요)
agent:
  name: onboarding-agent
  authorization: assistant        # on-behalf-of: 호출자 자격으로 동작
  tools: [slack, notion]          # 각 도구는 사용자별 OAuth로 인증
  channels: [slack]               # 호출자의 Slack user ID -> LangSmith ID 매핑 필요
  sharing:
    audience: workspace
    permission: run               # 클론/편집 불가, 실행만 허용
```

Assistant가 공유되려면 채널상의 end user(예: Slack user ID)를 LangSmith ID로 매핑할 수 있어야 하고, 그래서 현재 Assistant는 그 매핑이 지원되는 채널의 부분집합에서만 동작한다 [src: two-different-types-of-agent-authorization].

다음은 "Claw" 한 대 — 누가 이메일을 보내든 *내* 캘린더를 보고 *내* 대신 응답하지만, 실제 발송은 HITL로 게이트한다 [src: two-different-types-of-agent-authorization].

```yaml
agent:
  name: email-agent
  authorization: claw             # 고정 service account
  tools: [gmail, calendar]
  channels: [gmail]
  hitl:
    gate_actions: [send_email, send_calendar_invite]   # 민감 액션은 승인 필요
  inbox:
    reviewer: edit_access_only     # Claw는 edit 권한자만 Inbox에서 리뷰
  sharing:
    audience: workspace
    permission: run
```

여기서 주목할 두 줄. 첫째, Claw는 공용 자격을 채널로 노출하므로 위험한 액션은 HITL로 막는 것이 정석이다 [src: two-different-types-of-agent-authorization]. 둘째, Claw의 Inbox 리뷰는 edit 권한자에게만 보인다 — IT 관리자나 팀 리드가 액션을 승인/감사하는 모델이다 [src: introducing-langsmith-fleet]. 반대로 Assistant는 각 사용자의 액션이 그 사용자의 Inbox에만 사적으로 남는다 [src: introducing-langsmith-fleet]. 모든 액션·도구 호출·결정은 LangSmith trace로 구조화되어 audit trail이 된다 [src: introducing-langsmith-fleet].

## 결정 표 · Use-When / Avoid-When

| 상황 | 선택 | 이유 (근거) |
|------|------|------------|
| 팀 전체가 동일 자격으로 이슈 검색/생성(Linear-Slack 봇) | **Claw** | 사용자별 로그인 없이 공용 리소스로 동작 [src: introducing-langsmith-fleet] |
| Notion 지식베이스처럼 사용자마다 문서 접근권이 다름 | **Assistant** | 호출자 권한 범위 내에서만 데이터 노출 [src: two-different-types-of-agent-authorization] |
| 외부에서 들어오는 이메일에 *내* 일정으로 응답 | **Claw + HITL gate** | 발송 등 민감 액션은 승인 게이트 [src: two-different-types-of-agent-authorization] |
| 경쟁사 모니터링·로드맵 질의(전용 Notion 계정) | **Claw + custom Slack bot** | 에이전트 전용 자격을 채널로 노출 [src: two-different-types-of-agent-authorization] |
| 좋은 에이전트를 조직에 배포하되 변경은 막고 싶음 | sharing = **Can run** (workspace) | run-only 공유로 설정 유지 [src: introducing-langsmith-fleet] |
| 각자 커스터마이즈하도록 복제 허용 | sharing = **Can clone** | 자기 버전으로 분기 [src: introducing-langsmith-fleet] |
| 코어 팀만 명령/도구/설정 수정 | sharing = **Can edit** (개별 사용자) | 풀 액세스를 좁게 부여 [src: introducing-langsmith-fleet] |

**Avoid-When.** Assistant를, 채널-사용자 매핑이 지원되지 않는 채널에 노출하려는 경우 — 현재 Assistant는 매핑 가능한 채널 부분집합에서만 동작하므로 피한다 [src: two-different-types-of-agent-authorization]. 또한 Claw에 만든 사람의 개인 자격을 그대로 부여하고 외부에 노출하는 것은 피한다. 사적 문서가 타인에게 새어나갈 수 있어, 전용 계정을 두는 패턴이 권장된다 [src: two-different-types-of-agent-authorization].

## Failure Modes & Troubleshooting

- **개인 자격 누출 (Claw에 만든 사람 계정 부여).** Claw가 Alice의 Notion 토큰을 쓰면, Alice가 접근 가능한 모든 사적 문서가 그 에이전트에 묻는 누구에게나 노출될 수 있다. 대응: 전용 service account를 발급해 그 계정이 볼 수 있는 범위를 의도적으로 좁힌다 [src: two-different-types-of-agent-authorization].
- **권한 경계 혼동 (Assistant를 Claw처럼 신뢰).** Assistant는 호출자 권한 내에서만 동작하므로, Alice가 Bob의 사적 정보를 이 에이전트로 캐낼 수 없다 — 이 격리가 보장되지 않는다고 느낀다면 user→credential 매핑이 잘못 연결된 것이다. 대응: 호출자 식별과 자격 매핑이 런타임에 정확히 주입되는지 점검한다 [src: two-different-types-of-agent-authorization].
- **공유 채널 + 위험 액션의 무방비 노출.** 고정 자격 에이전트를 채널로 열면 다양한 방식으로 호출되며, 위험·민감 액션이 무게이트로 실행될 수 있다. 대응: 해당 액션을 HITL guardrail로 게이트한다 [src: two-different-types-of-agent-authorization].
- **Claw Inbox 가시성 오해.** Claw 활동을 일반 run 사용자가 Inbox에서 못 본다고 버그로 오인하기 쉽다. 사양상 Claw는 edit 권한자만 Inbox 리뷰가 가능하다. 대응: 리뷰가 필요한 사람에게 edit 권한을 부여한다 [src: introducing-langsmith-fleet].
- **Assistant 메모리 교차 오염 우려.** Alice에 대한 민감 메모리가 Bob과의 대화에 쓰이면 안 된다. 현재는 공유 시 메모리 편집 권한을 access permission으로 관리하며, user-specific memory는 향후 과제로 예고되어 있다. 대응: 메모리 정책 정본은 Part 5를 따르고, 현 단계에선 공유 권한으로 통제한다 [src: two-different-types-of-agent-authorization].
- **감사 추적 공백.** "누가, 누구를 대신해, 어떤 자격으로, 각 단계에서 무엇을 했는가"가 안 보이면 identity·permissions·tracing이 결합되지 않은 상태다. 대응: LangSmith tracing이 코드 기반 에이전트와 Fleet 생성 에이전트 모두에 켜져 있는지 확인한다 [src: introducing-langsmith-fleet].

## Worked Example

시나리오: 한 영업 조직이 "주간 매출 리포트 에이전트"와 "벤더 인테이크 에이전트"를 운영한다 [src: introducing-langsmith-fleet].

1. **벤더 인테이크 = Claw.** 운영팀 전체가 동일 자격으로 벤더 요청을 처리해야 하므로 고정 자격 모델을 택한다. `@vendor-intake`라는 전용 Slack 봇 핸들을 부여해, 팀원이 채널에서 멘션하거나 DM으로 작업을 넘긴다 [src: introducing-langsmith-fleet]. 이슈 생성 같은 외부 액션 중 위험한 것은 HITL gate를 건다 [src: two-different-types-of-agent-authorization].
2. **주간 리포트 = Claw, run-only 공유.** 모든 account manager가 월요일 아침 30분을 아끼되 설정은 못 바꾸게 한다. sharing은 workspace 대상 `Can run`. 코어 팀에는 `Can edit`을 별도로 준다 [src: introducing-langsmith-fleet].
3. **온보딩 = Assistant.** 신입마다 Rippling/Notion 접근권이 달라 호출자 자격이 필수다. Alice가 호출하면 Alice 정보만, Bob이 호출하면 Bob 정보만 보인다. Slack 채널로 노출하되 각 사용자는 OAuth로 개별 인증한다 [src: two-different-types-of-agent-authorization].
4. **Inbox 운영.** Claw(벤더 인테이크) 활동은 edit 권한을 가진 팀 리드가 Inbox에서 한곳에 모아 승인/반려한다. Assistant(온보딩)의 액션은 각 사용자 Inbox에만 사적으로 남는다 [src: introducing-langsmith-fleet].
5. **감사.** 분기 보안 리뷰 때, "어느 에이전트가 누구를 대신해 어떤 자격으로 무엇을 했는가"를 LangSmith trace로 export 한다 — identity + permissions + tracing이 결합된 완전한 그림이다 [src: introducing-langsmith-fleet].

이 흐름의 진화 경로는 전형적이다: 한 사람이 좋은 에이전트를 만들고 → 동료가 시도하고 → 팀이 일상 업무 전반으로 확장한다. Fleet은 바로 이 progression에 공유 통제와 가시성을 부여하도록 설계됐다 [src: introducing-langsmith-fleet]. 채널·메모리 권한의 세분화는 진행 중인 후속 과제다 [src: two-different-types-of-agent-authorization].

## 근거 (Sources)
- [src: introducing-langsmith-fleet]
- [src: two-different-types-of-agent-authorization]
