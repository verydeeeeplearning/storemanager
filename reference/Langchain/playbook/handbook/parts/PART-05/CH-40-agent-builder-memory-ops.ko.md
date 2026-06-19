```json
{
  "id": "HB-40-agent-builder-memory-ops",
  "title": "Agent Builder 메모리 실전(End-User Operations)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-05",
  "chapter": "CH-40",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-to-use-memory-in-agent-builder/article.md",
      "url": "https://www.langchain.com/blog/how-to-use-memory-in-agent-builder",
      "title": "how-to-use-memory-in-agent-builder",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-built-agent-builders-memory-system/article.md",
      "url": "https://www.langchain.com/blog/how-we-built-agent-builders-memory-system",
      "title": "how-we-built-agent-builders-memory-system",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Agent Builder 메모리 실전(End-User Operations)

LangSmith Agent Builder는 코드 없이(no-code) 에이전트를 만드는 호스팅 도구이고, 그 핵심 차별점은 "쓸수록 좋아지는" 메모리다. 이 챕터는 빌더 메커니즘(durable execution, checkpoint)이나 deep agents 런타임 내부 구현이 아니라, **end-user가 메모리를 어떻게 운영(operate)하는가**에 초점을 둔다. 즉 "에이전트에게 기억시키기 / Skills로 전문 맥락 분리하기 / 메모리 파일 직접 편집하기"라는 세 가지 실전 동작과, 그것을 떠받치는 파일시스템-as-메모리 설계 원리다. deep agents 런타임 메커니즘 자체는 Part 3, Skills 정본은 CH-82, 메모리 정책 일반론은 Part 5의 다른 챕터를 참조한다.

## 핵심 개념 (Mental Model)

가장 중요한 한 문장: **메모리는 곧 파일이다.** Agent Builder는 메모리를 특별한 벡터 스토어나 전용 API가 아니라, 에이전트가 읽고 쓸 수 있는 파일 집합으로 표현한다. 이는 LLM이 파일시스템을 잘 다룬다는 관찰에 기반한 의도적 선택이며, 그래서 전용 메모리 툴을 줄 필요 없이 그냥 파일 접근만 주면 된다 [src: how-we-built-agent-builders-memory-system].

메모리는 수명에 따라 둘로 나뉜다 [src: how-to-use-memory-in-agent-builder]:

- **단기 메모리(short-term):** 한 작업/스레드(thread) 동안만 존재하는 파일 — 계획서, 도구 호출 결과(웹 검색 결과 등), 진행 상황. 대화가 끝나면 사라진다.
- **장기 메모리(long-term):** 지속 경로(`/memories/`)에 저장되어 모든 대화에 걸쳐 유지되는 파일. 에이전트의 핵심 지침과 Skills가 여기 산다. 표준 Markdown으로 저장된다.

개념적 분류는 COALA 논문의 3분법으로 매핑된다 [src: how-we-built-agent-builders-memory-system]. **Procedural(절차적)** = 행동을 결정하는 규칙으로, `AGENTS.md`와 `tools.json`이 담당한다. **Semantic(의미적)** = 세상에 대한 사실로, agent skills와 기타 지식 파일이 담당한다. **Episodic(일화적)** = 과거 행동의 시퀀스인데, 이 유형은 (런칭 시점에) 다른 둘만큼 중요하지 않다고 보고 의도적으로 빠졌다.

왜 굳이 메모리를 우선했나? 범용 에이전트(ChatGPT, Claude, Cursor)와 달리 Agent Builder의 에이전트는 **같은 작업을 반복**한다. 한 세션의 교훈이 다음 세션에 거의 그대로 전이되므로, 메모리가 없으면 매번 같은 말을 반복해야 하는 나쁜 UX가 된다 [src: how-we-built-agent-builders-memory-system]. 운영 멘탈모델의 정수가 여기 있다: **메모리는 "교정(correction)을 통한 사양(spec)의 자기 구축"**이다. 사용자가 선행 문서를 쓰는 게 아니라, 교정이 쌓여 `AGENTS.md`가 스스로 적정 수준의 사양으로 자라난다 [src: how-we-built-agent-builders-memory-system].

마지막으로 운영상 가장 중요한 안전장치: 메모리 편집은 기본적으로 **human-in-the-loop(HITL)**다. 에이전트는 변경을 제안하고 승인을 요청한다. 이는 prompt injection 공격면을 최소화하기 위함이고, 위험을 덜 신경 쓰는 경우 끌 수 있는 "yolo mode"가 노출된다 [src: how-we-built-agent-builders-memory-system].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    User([End User]) -->|자연어 피드백/교정| Agent
    subgraph Runtime["Deep Agents Harness (런타임 메커니즘 → Part 3)"]
        Agent[Main Agent + LLM]
        Sub[Subagents]
        Agent -->|spawn| Sub
    end
    subgraph Mem["Memory = Virtual Filesystem"]
        direction TB
        Short["단기: plans, tool results, progress<br/>(thread 수명)"]
        Long["장기: /memories/ (대화 간 유지)"]
        AG["AGENTS.md (Procedural)"]
        Tools["tools.json (Procedural, MCP 서브셋)"]
        Skills["skills/ (Semantic, 선택적 로드 → CH-82)"]
        Know["knowledge files (Semantic)"]
        SubF["subagents/ (Claude Code 유사 포맷)"]
        Long --> AG
        Long --> Tools
        Long --> Skills
        Long --> Know
        Long --> SubF
    end
    Agent <-->|read/write 'in the hot path'| Mem
    Mem -. 실제 저장 .-> PG[(Postgres<br/>filesystem으로 노출)]
    Agent -->|edit 제안| HITL{HITL 승인}
    HITL -->|approve| Long
    HITL -.->|yolo mode = bypass| Long
```

핵심은 두 가지다. 첫째, 에이전트에게는 파일시스템으로 보이지만 **실제 저장은 Postgres**이고, 이 "가상 파일시스템(virtual filesystem)"은 DeepAgents가 네이티브로 지원하며 S3·MySQL 등으로 교체 가능한 pluggable 백엔드다 [src: how-we-built-agent-builders-memory-system]. 둘째, 모든 쓰기는 HITL 게이트를 통과한다.

## 코드 워크스루 (annotated)

소스는 블로그(패턴 증거)이지 normative API 명세가 아니다. 아래 파일 레이아웃은 내부 LinkedIn recruiter 에이전트 예시를 재구성한 것으로, **정확한 스키마/경로는 공식 docs 캐싱이 필요한 discovery-only**다.

```text
# 에이전트 메모리 폴더의 실제 모양 (예시 재구성, discovery-only)
AGENTS.md            # 핵심 에이전트 지침 (Procedural)
tools.json           # MCP 서버 정의 — 서버 내 도구의 "서브셋"만 노출
subagents/
  linkedin_search_worker   # 메인 에이전트 캘리브레이션 후 ~50명 소싱
JD_role_A.md         # 작업 중 에이전트가 갱신/유지한 지식 파일
JD_role_B.md
JD_role_C.md
```

위 레이아웃에서 의도가 드러난다. `tools.json`이 표준 `mcp.json`이 아닌 **커스텀 포맷**인 이유는, MCP 서버의 전체 도구가 아니라 **일부만** 에이전트에 줘서 context overflow를 피하기 위함이다 [src: how-we-built-agent-builders-memory-system]. 서브에이전트는 공식 표준이 없어 Claude Code와 유사한 포맷을 쓴다 [src: how-we-built-agent-builders-memory-system].

다음은 "교정을 통한 spec 자기 구축"의 시간 전개다. `AGENTS.md`가 한 줄에서 시작해 스스로 자라는 과정이 운영 패턴의 핵심이다 [src: how-we-built-agent-builders-memory-system].

```markdown
# Start (Week 0)
Summarize meeting notes.

# Week 1 — "Use bullet points instead." 교정 후
# Formatting Preferences
User prefers bullet points for summaries, not paragraphs.

# Week 2 — "Extract action items separately at the end." 추가 후
# Formatting Preferences
User prefers bullet points for summaries, not paragraphs.
Extract action items in separate section at end.

# Month 3 — 누적된 구조화된 사양
# Meeting Summary Preferences
## Format
- Use bullet points, not paragraphs
- Extract action items in separate section at end
## Meeting Types
- Engineering: highlight technical decisions
- Customer: redact sensitive information
## People
- Sarah Chen (Engineering Lead) - technical details
```

사용자가 `AGENTS.md`를 직접 손대지 않았는데도 적정 수준의 사양에 **반복적으로(iteratively)** 도달했다는 점이 핵심이다 [src: how-we-built-agent-builders-memory-system].

세 가지 end-user 운영 동작은 다음과 같이 자연어로 트리거된다 [src: how-to-use-memory-in-agent-builder].

```text
# 1) 기억시키기 (Tell it to remember)
"That approach worked really well. Update your instructions to always use that going forward."
"Remember that I prefer bullet points over long paragraphs."

# 2) Skill 생성 (전문 맥락 분리)
"Create a skill for [topic] that includes [what context the agent needs]."

# 3) 직접 편집은 UI에서 memory 파일로 이동해 수동 수정
```

"기억시키기"는 명시적 피드백("Change your writing style to direct, concise prose")이면 에이전트가 알아서 기억할 가치가 있다고 인식하고 변경을 제안·승인 요청하므로 항상 필요하진 않다. 명시적 트리거가 가장 유용한 때는 **함께 반복하다 도달했지만 한 번도 말로 표현하지 않은** 암묵적 takeaway다 [src: how-to-use-memory-in-agent-builder].

## 결정 표 · Use-When / Avoid-When

| 동작 | Use-When | Avoid-When |
|---|---|---|
| **Tell it to remember** (명시적 기억) | 반복 협업 끝에 도달한 암묵적 접근법, 명시적으로 말한 적 없는 takeaway [src: how-to-use-memory-in-agent-builder] | 이미 분명한 피드백을 줄 때(에이전트가 알아서 제안함) — 중복 |
| **Skill로 분리** | 작업별로 다른 전문 맥락(제품 A vs 제품 B), "전부 한꺼번에" 들고 있으면 초점 흐려지는 경우 [src: how-to-use-memory-in-agent-builder] | 모든 작업에 항상 필요한 핵심 voice/style — 그건 `AGENTS.md`에 (Skill 상세는 CH-82) |
| **메모리 직접 편집** | 한 줄 수정·스케줄 변경 등 작고 정밀한 변경, 또는 에이전트 사고방식 점검(잘못된 가정 교정) [src: how-to-use-memory-in-agent-builder] | 대규모 사양 구축 — 자연어 교정으로 자라게 두는 편이 나음 |
| **`AGENTS.md`에 사실 누적** | 행동을 좌우하는 절차적 규칙(Procedural) | 작업별로만 필요한 맥락 — Skill로 가야 함(과적재 시 hallucination 위험) [src: how-to-use-memory-in-agent-builder] |
| **HITL 승인 유지(기본)** | 외부 입력/도구를 다루는 거의 모든 운영 — prompt injection 방어 [src: how-we-built-agent-builders-memory-system] | — 끄지 말 것이 기본. "yolo mode"는 위험 감수 가능한 통제된 경우만 |
| **명시적 compaction 프롬프트** | 에이전트가 특정 사례를 나열만 하고 일반화 못 할 때(예: 벤더별 무시 목록 → "모든 cold outreach 무시"로 압축) [src: how-we-built-agent-builders-memory-system] | 아직 패턴이 충분히 안 쌓였을 때 — 조기 일반화는 오답 위험 |

## Failure Modes & Troubleshooting

운영 중 실제로 보고된 실패 양태와 대처 [src: how-we-built-agent-builders-memory-system]:

- **기억 타이밍 오류 (기억해야 할 때 안 하거나, 안 할 때 함):** 거의 모든 경우 해결책은 **프롬프트 개선**이었다. 빌더 측 가장 어려운 부분이 프롬프팅이었고, 메모리 프롬프팅에 한 명이 풀타임으로 붙었다. end-user 관점에서는, 누락된다면 명시적으로 "이번 대화를 반영해 메모리를 갱신하라"고 지시하는 것이 보고된 우회책이다.
- **잘못된 파일로 씀 (Skill에 가야 할 걸 `AGENTS.md`에 씀):** 절차적 규칙과 작업별 맥락의 경계가 흐려질 때 발생. Skill 포맷을 모르거나 `AGENTS.md`를 비대화시키는 패턴. 운영자는 직접 편집으로 옮기거나 "이건 Skill로 만들라"고 지시.
- **유효하지 않은 파일 생성:** `tools.json`은 유효한 MCP 서버를, skills는 올바른 frontmatter를 요구하는데 에이전트가 스키마를 잊는다. 빌더는 **명시적 검증 단계**를 추가해, 실패 시 파일을 커밋하지 않고 에러를 LLM에 되던진다. 운영자가 직접 편집할 때도 동일 스키마를 깨면 거부될 수 있음을 전제로 작업.
- **압축 실패 (추가는 잘하지만 compact는 못함):** 이메일 어시스턴트가 무시할 벤더를 하나씩 나열하다 "모든 cold outreach 무시"로 일반화하지 못한 사례. 대처: 작업 종료 시 **명시적으로 compaction을 프롬프트**한다(향후 `/remember` 류 명령으로 권장될 예정).
- **반영 누락 (in-the-moment 인식 실패):** 모든 메모리가 "in the hot path"로 갱신되므로 그 순간 못 잡은 항목이 빠진다. 대처: 작업 끝에 "대화를 돌아보고 놓친 것을 메모리에 갱신하라"는 명시적 reflect 프롬프트. (배경 cron 반영은 future direction.)

운영 한계로 명시할 것: **episodic memory 없음**, **user/org-level 메모리 개념 없음**(전부 에이전트 단위), **semantic search 미지원**(glob/grep만)은 보고된 현 상태이자 future work다 [src: how-we-built-agent-builders-memory-system]. 이를 기능으로 가정해 운영 설계를 짜면 안 된다.

## Worked Example

상황: 내 가게 매니저류의 반복 운영 작업 — "주간 매출 회의 노트를 요약하는 에이전트". (아래는 위 두 소스의 패턴을 운영 시나리오로 재구성한 것이며, 제품 API는 normative가 아니다.)

1. **시드.** `AGENTS.md`를 한 줄로 시작: "회의 노트를 요약하라." 첫 결과는 문단형이다.
2. **교정 → 자기 구축.** "문단 말고 불릿으로." 에이전트가 변경을 제안하고 HITL 승인을 받아 Formatting Preferences를 추가한다 [src: how-we-built-agent-builders-memory-system]. 다음 주, 다른 회의를 요약해도 리마인드 없이 불릿을 쓴다.
3. **암묵적 takeaway를 명시적으로 굳히기.** 몇 번 반복 끝에 "고객 회의는 민감정보를 가린다"는 패턴에 도달했지만 말로 한 적은 없다. 이때 "방금 접근이 잘 됐다, 앞으로 항상 그렇게 하도록 지침을 갱신하라"고 **명시적으로 기억**시킨다 [src: how-to-use-memory-in-agent-builder].
4. **전문 맥락은 Skill로.** "엔지니어링 회의 vs 기획 회의 vs 고객 회의"처럼 작업마다 다른 맥락은 `AGENTS.md`에 다 욱여넣지 않고 회의 유형별 Skill로 분리한다 — 핵심 voice는 `AGENTS.md`, 유형별 처리는 Skill이 맡고 필요할 때만 로드된다 [src: how-to-use-memory-in-agent-builder]. (Skill 작성 정본은 CH-82.)
5. **압축.** 3개월 뒤 메모리가 특정 참석자·특정 엣지케이스를 장황히 나열하기 시작하면, 작업 종료 시 "메모리를 compact하라"고 명시 프롬프트해 일반 규칙으로 접는다 [src: how-we-built-agent-builders-memory-system].
6. **직접 편집.** 스케줄 한 줄이나 잘못된 가정 한 줄은 UI에서 memory 파일을 열어 직접 고친다 — 초 단위로 끝나고 에이전트 사고방식 점검도 된다 [src: how-to-use-memory-in-agent-builder].
7. **이식.** 모든 게 Markdown/JSON 파일이라, 같은 파일 컨벤션을 쓰는 Deep Agents CLI·Claude Code·OpenCode 등으로 에이전트를 이식할 수 있다 [src: how-we-built-agent-builders-memory-system].

결과적으로 이 에이전트의 사양은 사용자가 선행 문서를 작성해서가 아니라 **교정의 누적으로** 적정 디테일에 도달한다 — 이것이 운영의 본질이다.

## 근거 (Sources)
- [src: how-to-use-memory-in-agent-builder]
- [src: how-we-built-agent-builders-memory-system]
