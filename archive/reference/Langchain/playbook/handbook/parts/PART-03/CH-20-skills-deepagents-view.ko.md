```json
{
  "id": "HB-20-skills-deepagents-view",
  "title": "Skills 입문: SKILL.md progressive disclosure (deepagents 통합 관점)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-03",
  "chapter": "CH-20",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-multi-agent-applications-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/building-multi-agent-applications-with-deep-agents",
      "title": "building-multi-agent-applications-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/deep-agents-deploy-an-open-alternative-to-claude-managed-agents/article.md",
      "url": "https://www.langchain.com/blog/deep-agents-deploy-an-open-alternative-to-claude-managed-agents",
      "title": "deep-agents-deploy-an-open-alternative-to-claude-managed-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Skills 입문: SKILL.md progressive disclosure (deepagents 통합 관점)

이 챕터는 deepagents의 두 first-class primitive 중 **Skills**를, 형제 격인 **subagents**와 대비해서 본다. Skills의 본질은 "능력을 한꺼번에 다 주지 말고, 필요해질 때 점진적으로 펼친다(progressive disclosure)"는 한 문장으로 요약된다. 수십 개의 tool을 컨텍스트에 미리 박아 넣는 대신, 능력을 `SKILL.md` 파일로 외부화하고 에이전트에게는 이름·설명만 먼저 보여준 뒤, 실제 절차가 필요할 때 본문을 읽게 한다 [src: building-multi-agent-applications-with-deep-agents]. 이 챕터는 그 메커니즘과 subagent와의 역할 분담, 그리고 production 배포 관점에서 skills가 "이식 가능한 메모리 단위"로 어떻게 작동하는지를 다룬다. Skills 자체의 정본(상세 스펙)은 CH-82이며, 여기서는 deepagents 통합 관점에 한정한다.

## 핵심 개념 (Mental Model)

deepagents는 복잡한 작업을 쪼개는 두 가지 1급 도구를 제공한다: 격리된 에이전트로 위임하는 **subagents**, 그리고 능력을 점진적으로 펼치는 **skills** [src: building-multi-agent-applications-with-deep-agents]. 둘은 풀려는 문제가 다르다.

**Subagents는 컨텍스트 격리(context isolation) 문제를 푼다.** 한 에이전트가 작업하면서 컨텍스트 윈도우가 거의 가득 차는 현상을 context bloat라고 부르는데, 모델은 컨텍스트가 채워질수록 작업 완수 능력이 떨어진다(이른바 "dumb zone"). subagent는 자기만의 컨텍스트 윈도우에서 돌면서, main agent에게는 20번의 tool call이 아니라 최종 결과만 돌려준다 [src: building-multi-agent-applications-with-deep-agents].

**Skills는 token bloat 문제를 푼다.** 능력을 tool로 미리 다 주면 그 정의가 항상 컨텍스트를 차지한다. Skills는 다르게 접근한다: skill의 이름과 description만 컨텍스트에 사전 로드되고, 본문(body)은 에이전트가 "이 skill이 필요하다"고 판단했을 때만 로드된다 [src: building-multi-agent-applications-with-deep-agents]. 즉 description은 "라우팅 카탈로그"이고 body는 "필요시 펼치는 절차서"다.

핵심 멘탈 모델은 **계층적 노출**이다. 첫 계층(항상 보임)은 skill 이름+설명, 둘째 계층(필요시 펼침)은 `SKILL.md` 본문, 셋째 계층(본문이 가리키는)은 실행할 스크립트나 추가 파일. Skills는 agentskills.io 오픈 스펙을 따르며, "그냥 파일"이라는 점이 결정적이다 — 여러 에이전트가 공유할 수 있고 [src: building-multi-agent-applications-with-deep-agents], 배포 시 표준 포맷의 메모리로 이식된다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents].

그리고 둘은 **either-or가 아니다.** 많은 시스템이 둘 다 쓴다: skills가 절차를 정의하고, subagents가 복잡한 다단계 작업을 실행한다. subagent도 skills를 써서 자기 컨텍스트 윈도우를 관리할 수 있다 [src: building-multi-agent-applications-with-deep-agents].

## 아키텍처 다이어그램 (mermaid/ascii)

Skills의 progressive disclosure를 컨텍스트 윈도우 점유 관점으로 그리면 다음과 같다.

```mermaid
flowchart TD
    A["main agent 컨텍스트 윈도우"] --> B["사전 로드: skill 이름 + description<br/>(deploy / review-pr / web-research ...)"]
    B --> C{"에이전트 판단:<br/>이 작업에 어떤 skill이 필요한가?"}
    C -- "필요 없음" --> D["body 미로드<br/>(토큰 절약 유지)"]
    C -- "deploy 필요" --> E["SKILL.md body 로드<br/>(YAML frontmatter + 절차 본문)"]
    E --> F["본문이 가리키는 스크립트/명령 실행<br/>(예: npm test → build → deploy:prod)"]
```

subagent와의 역할 분담 및 배포 시 패키징은 다음과 같이 본다.

```text
              ┌────────────────────────── main agent ──────────────────────────┐
              │  AGENTS.md(시작 시 로드되는 코어 지시) + skill 카탈로그(이름/설명) │
              └───────────────┬───────────────────────────────┬────────────────┘
                              │ task(name=...)                │ "이 절차가 필요" → SKILL.md 읽기
                              ▼                                ▼
                  ┌────────────────────┐            ┌──────────────────────────┐
                  │  subagent           │            │  skills (.../skills/*.md) │
                  │  · 독립 컨텍스트     │── uses ───▶│  · 절차/지식 (markdown)    │
                  │  · 집중된 tool set   │            │  · 액션 (실행 스크립트)    │
                  │  · 다른 model 가능   │            │  · 여러 에이전트 공유      │
                  └────────────────────┘            └──────────────────────────┘
   배포(deploy): AGENTS.md + skills + mcp.json + (sandbox) 를 한 번에 묶어 표준 포맷 메모리로 패키징
```

배포 경로에서 skills는 `model`, `AGENTS.md`, `mcp.json`, `sandbox`와 나란히 배포 파라미터의 하나가 되며, "특화 지식(markdown)과 액션(실행 스크립트)"을 제공하는 단위로 묶인다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents].

## 코드 워크스루 (annotated)

먼저 `SKILL.md` 파일 구조다. YAML frontmatter(메타데이터)와 본문으로 구성된다.

```markdown
---
name: deploy
description: Deploy to production
version: 1.0.0        # Optional
tags: [deployment, production]   # Optional
---

# Deploy to Production

When the user asks to deploy, follow these steps:

1. Run tests: `npm test`
2. Build the application: `npm run build`
3. Deploy to production: `npm run deploy:prod`
4. Verify deployment: Check the health endpoint

Always confirm with the user before deploying to production.
```

위 구조에서 컨텍스트에 사전 로드되는 것은 `name`과 `description`뿐이고, "When the user asks to deploy..." 이하 본문은 에이전트가 deploy가 필요하다고 판단했을 때만 읽힌다 [src: building-multi-agent-applications-with-deep-agents]. 즉 description은 라우팅 신호, 본문은 절차서다. 파일은 `.deepagents/skills/deploy/SKILL.md`처럼 디렉터리 단위로 배치한다 [src: building-multi-agent-applications-with-deep-agents].

다음은 filesystem에서 skills를 로드하는 패턴이다.

```python
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend

agent = create_deep_agent(
    model="claude-sonnet-4-5-20250929",
    backend=FilesystemBackend(root_dir="/"),
    skills=[".deepagents/skills"],
)
```

여기서 `skills` 인자는 skill 디렉터리 경로를 받고, 에이전트는 그 카탈로그를 보게 된다. 상세한 지시가 필요하면 해당 `SKILL.md`를 읽는다 [src: building-multi-agent-applications-with-deep-agents]. backend는 파일을 어디서 읽을지를 결정하는 추상화로, filesystem 외에 state/store 계열 backend도 쓸 수 있고, 그 경우 `files` 스펙으로 가상 파일을 함께 넘긴다 [src: building-multi-agent-applications-with-deep-agents]. (위 식별자·인자명은 블로그 예시 기준의 패턴이다. 정확한 시그니처/파라미터는 공식 docs 캐싱이 필요하다 — discovery-only.)

대비를 위해 subagent 정의도 본다. subagent는 dict로 정의해 `create_deep_agent()`에 넘긴다.

```python
research_subagent = {
    "name": "research-agent",
    "description": "Conducts in-depth research using web search and synthesizes findings",
    "system_prompt": "...상세 절차와 출력 포맷...",
    "tools": [internet_search],       # 집중된 tool set만
    "model": "openai:gpt-4o",         # Optional: main agent와 다른 model 가능
}
```

subagent에서 `description`은 main agent가 "어느 subagent를 호출할지" 결정하는 데 쓰이므로 명확해야 한다("Does finance stuff" 같은 모호한 설명은 나쁜 예) [src: building-multi-agent-applications-with-deep-agents]. `tools`는 최소화하고, `system_prompt`는 tool 사용 가이드와 출력 포맷까지 상세히 적는 것이 best practice다 [src: building-multi-agent-applications-with-deep-agents]. 또한 deepagents에는 main agent의 system prompt·tools·model을 그대로 미러링하는 내장 `general-purpose` subagent가 있어, 특화 동작 없이 컨텍스트 격리만 원할 때 적합하다 [src: building-multi-agent-applications-with-deep-agents].

## 결정 표 · Use-When / Avoid-When

블로그는 "필요한 것 → 쓸 도구"를 다음과 같이 정리한다 [src: building-multi-agent-applications-with-deep-agents].

| 필요한 것 | 선택 | 비고 |
| --- | --- | --- |
| 복잡한 다단계 작업 위임 | Subagents (컨텍스트 격리) | exploratory 작업으로 main 컨텍스트가 오염될 때 |
| 절차/지시를 재사용 | Skills (progressive disclosure) | 반복되는 runbook을 표준화 |
| 특정 작업용 특화 tool 제공 | Subagents (집중된 tool set) | skills와 병행 가능 |
| 여러 에이전트가 능력 공유 | Skills (그냥 파일) | skills와 병행 가능 |
| 큰 tool set으로 작업 | Skills (token bloat 회피) | tool을 미리 다 박지 않음 |

**Use Skills when:** 절차가 반복되고(deploy, review-pr 같은 runbook), tool 수가 많아 미리 다 노출하면 token bloat가 생기며, 같은 능력을 여러 에이전트가 공유해야 할 때. Skills는 파일이므로 버전 관리·공유·배포가 쉽다 [src: building-multi-agent-applications-with-deep-agents].

**Use Subagents when:** 작업이 다단계라 main 컨텍스트가 오염되거나(codebase 탐색 등), 도메인 특화 instruction/tool이 필요하거나, 더 작은 model로 latency를 낮추고 싶거나, 병렬 실행으로 지연을 줄이고 싶을 때 [src: building-multi-agent-applications-with-deep-agents].

**Avoid / 주의:** skill을 "실행기"로 착각하지 말 것 — skill은 절차·지식을 펼치는 것이고, 다단계 실행과 컨텍스트 격리는 subagent의 일이다. 반대로 단순 절차 재사용에 subagent를 동원하면 과하다. 둘은 보완재이므로(skills가 절차 정의, subagents가 실행), 큰 시스템에서는 subagent가 skill을 사용하도록 조합한다 [src: building-multi-agent-applications-with-deep-agents].

## Failure Modes & Troubleshooting

**1) Skill이 호출되지 않음(under-trigger).** description이 빈약하면 에이전트가 그 skill이 필요한지 판단하지 못한다. body는 필요시에만 로드되지만 그 판단은 전적으로 description에 달려 있다 [src: building-multi-agent-applications-with-deep-agents]. 처방: description을 라우팅 신호로 설계 — 언제 쓰는지(trigger), 무엇을 하는지를 구체적으로. (subagent의 모호한 description 안티패턴과 동일한 원리다.)

**2) 엉뚱한 skill이 펼쳐짐(over-trigger).** 비슷한 description끼리 겹치면 에이전트가 잘못 고른다. 처방: skill description의 경계를 서로 배타적으로 쓰고, 적용 조건을 명시.

**3) Token bloat 재발.** Skills를 도입했는데도 컨텍스트가 부푼다면, 본문에 다 넣어야 할 내용을 description에 적었거나 skill이 과도하게 많을 수 있다. progressive disclosure의 핵심은 "사전 로드 표면을 얇게"이다 [src: building-multi-agent-applications-with-deep-agents].

**4) Context bloat는 skill로 안 풀린다.** 컨텍스트가 차서 dumb zone에 빠지는 문제(다단계 tool call 누적)는 progressive disclosure가 아니라 subagent의 컨텍스트 격리로 풀어야 한다 [src: building-multi-agent-applications-with-deep-agents]. 증상으로 도구를 잘못 고르지 말 것.

**5) HITL/가드레일 부재로 위험 액션이 무인 실행.** deploy 같은 skill은 위험 액션을 동반한다. 배포 환경에서는 human-in-the-loop endpoint로 "사람 개입 없이 무엇을 할 수 있/없는지" 가드레일을 두라 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. (정확한 endpoint 스키마는 공식 docs 캐싱 필요 — discovery-only.) 본 레포에서는 권한·승인 강제를 프롬프트가 아니라 코드/테스트로 강제한다(HITL/권한 정본은 PLAN_01·06 및 capability 플랜).

**6) 메모리 락인.** skill·지식·메모리를 닫힌 API에 묶으면, harness나 model을 옮길 때 메모리를 리셋해야 하는 락인이 생긴다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. 처방: skills와 `AGENTS.md`를 표준 포맷(파일)으로 유지해 직접 쿼리·이식 가능하게 두고, self-host 시 메모리를 자기 DB에만 둔다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents].

## Worked Example

가게 운영 OS 맥락에서 "정산 마감 절차"를 skill로 만들고, 복잡한 매출 이상 탐지는 subagent에 맡기는 조합을 본다.

1단계 — skill 카탈로그 노출. `close-settlement`라는 skill을 둔다. description은 "일일 매출 정산을 마감하고 불일치를 플래그한다 — 사장이 '정산 마감'을 요청할 때 사용"으로 구체화한다. main agent의 컨텍스트에는 이 이름+설명만 사전 로드된다 [src: building-multi-agent-applications-with-deep-agents].

```markdown
---
name: close-settlement
description: 일일 매출 정산을 마감하고 불일치를 플래그한다. 사장이 "정산 마감"을 요청할 때 사용.
tags: [settlement, daily-ops]
---

# 일일 정산 마감

요청을 받으면 다음을 따른다:
1. 당일 POS 합계와 입금 합계를 대조한다.
2. 임계치(예: 차이 1% 초과) 위반 시 항목을 플래그한다.
3. 플래그가 있으면 사람 확인(HITL) 전까지 확정하지 않는다.
4. 요약(총매출/입금/차이/플래그)을 보고한다.
```

2단계 — 펼침. 사장이 "정산 마감해줘"라고 하면 에이전트가 이 skill이 필요하다고 판단해 본문을 로드하고 절차를 따른다 [src: building-multi-agent-applications-with-deep-agents]. 절차가 필요 없을 땐 본문이 로드되지 않아 토큰을 아낀다.

3단계 — subagent로 위임. 만약 차이가 커서 "지난 30일 패턴 대비 이상 원인 분석"이 필요하면, 이건 다수의 조회를 동반하는 다단계 작업이다. main 컨텍스트를 오염시키지 않도록 독립 컨텍스트의 subagent(집중된 분석 tool set, 필요하면 더 작은 model)로 위임하고, main agent는 최종 분석 요약만 받는다 [src: building-multi-agent-applications-with-deep-agents]. 이때 그 subagent 역시 `close-settlement` 같은 skill을 참조해 자기 컨텍스트를 관리할 수 있다 [src: building-multi-agent-applications-with-deep-agents].

4단계 — 배포·이식. 운영에 올릴 때 `close-settlement` skill은 `AGENTS.md`·`mcp.json`·(필요시) sandbox와 함께 묶여 배포되고, 표준 파일 포맷으로 저장되어 직접 쿼리·이식이 가능하다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. 위험 액션(확정 처리)은 HITL 가드레일 뒤에 둔다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. 결과적으로 "절차는 skill, 복잡한 실행은 subagent, 위험 확정은 HITL"이라는 분담이 완성된다. (배포 CLI/플랫폼 운영의 정본은 Part 10이며, 여기서는 skills 관점으로만 언급한다.)

## 근거 (Sources)
- [src: building-multi-agent-applications-with-deep-agents]
- [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]
