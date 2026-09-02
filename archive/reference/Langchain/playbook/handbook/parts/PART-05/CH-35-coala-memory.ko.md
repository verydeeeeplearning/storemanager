```json
{
  "id": "HB-35-coala-memory",
  "title": "COALA 메모리 분류와 파일시스템-as-메모리",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-05",
  "chapter": "CH-35",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-built-agent-builders-memory/article.md",
      "url": "https://www.langchain.com/blog/how-we-built-agent-builders-memory",
      "title": "how-we-built-agent-builders-memory",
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

# COALA 메모리 분류와 파일시스템-as-메모리

에이전트에게 "메모리"를 붙이려 할 때 가장 먼저 부딪히는 문제는 *메모리가 정확히 무엇인가*라는 정의의 모호함이다. 임베딩 벡터 스토어인가, 대화 요약인가, 사용자 프로필인가? 이 챕터는 COALA 논문의 3분류(procedural / semantic / episodic)를 좌표계로 삼고, 그 위에 LangSmith Agent Builder가 채택한 "파일시스템을 메모리로 쓴다(filesystem-as-memory)"는 구현 패턴을 얹는다. 핵심 주장은 단순하다: 모델은 파일시스템을 잘 다루므로, 메모리를 마크다운/JSON 파일 집합으로 표현하면 특수한 메모리 도구 없이도 에이전트가 자기 메모리를 읽고 고칠 수 있다 [src: how-we-built-agent-builders-memory]. 우리 제품(내 가게 매니저)도 deepagents 커널 위에 서 있으므로 이 패턴은 직접 적용 대상이다.

## 핵심 개념 (Mental Model)

COALA는 에이전트 메모리를 세 가지로 나눈다 [src: how-we-built-agent-builders-memory-system]:

- **Procedural(절차 기억)**: working memory에 적용되어 에이전트의 *행동을 결정하는 규칙의 집합*. "어떻게 행동할 것인가."
- **Semantic(의미 기억)**: *세계에 대한 사실(facts about the world)*. "무엇을 알고 있는가."
- **Episodic(일화 기억)**: *에이전트의 과거 행동 시퀀스*. "전에 무슨 일이 있었는가."

Agent Builder는 이 셋 중 procedural과 semantic을 우선 구현하고 episodic은 의도적으로 뒤로 미뤘다. 이런 유형의 작업 반복형 에이전트에게는 앞의 둘이 더 중요하다고 판단했기 때문이다 [src: how-we-built-agent-builders-memory].

두 번째 통찰은 *왜 메모리를 우선순위로 뒀는가*에 있다. 범용 에이전트(ChatGPT, Claude, Cursor)는 매 세션이 서로 무관한 다양한 작업을 다루므로 한 세션의 학습이 다음 세션에 잘 전이되지 않는다. 반면 Agent Builder의 에이전트는 *같은 작업을 반복*한다 — 회의록 요약, 채용 소싱처럼. 따라서 한 세션의 교정이 다음 세션에 높은 비율로 전이되고, 메모리가 없으면 사용자가 매번 같은 말을 반복해야 하는 나쁜 UX가 된다 [src: how-we-built-agent-builders-memory-system]. 이 "작업 특화 + 반복"이라는 사용 패턴이 메모리 투자의 ROI를 만든다.

세 번째 통찰이 이 챕터의 제목이다: **메모리 = 파일시스템**. 메모리를 파일로 표현하면 (1) 특수 도구 없이 표준 파일 연산(read/edit/glob/grep)으로 메모리를 다룰 수 있고, (2) 마크다운/JSON은 비개발자에게도 친숙하며 DSL보다 복잡도 확장성이 좋고, (3) 파일은 이식 가능(portable)해서 같은 파일 컨벤션을 쓰는 다른 하네스(Deep Agents CLI, Claude Code, OpenCode)로 에이전트를 옮길 수 있다 [src: how-we-built-agent-builders-memory].

COALA 유형과 파일의 매핑은 다음과 같다 [src: how-we-built-agent-builders-memory-system]:

| COALA 유형 | 파일 표현 | 의미 |
|---|---|---|
| Procedural | `AGENTS.md` + `tools.json` | 코어 지시 + 사용할 도구 집합 |
| Semantic | agent skills + 기타 지식 파일 | 작업별 전문 지침과 사실 |
| Episodic | (미구현, 향후 대화 로그를 파일로 노출 예정) | 과거 행동 시퀀스 |

여기서 중요한 단일 출처 규칙: Skills의 정본 설명은 CH-82, deepagents 하네스 내부 메커니즘(summarization·tool offloading·planning)은 Part 3, 메모리의 hot-path/background 정책 일반론은 Part 5 다른 챕터에 있다. 이 챕터는 *COALA 분류 자체와 파일=메모리 매핑*에 집중한다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph Agent["에이전트 (deepagents harness)"]
    LLM["LLM 루프"]
    FSTOOLS["파일 도구: read / edit / glob / grep"]
  end

  subgraph VFS["가상 파일시스템 (memory)"]
    direction TB
    A["AGENTS.md  ─ Procedural (코어 지시)"]
    T["tools.json ─ Procedural (MCP 도구 부분집합)"]
    S["skills/*   ─ Semantic (작업별 전문 지침)"]
    K["knowledge files ─ Semantic (임의 사실/JD 등)"]
    SUB["subagents/* ─ 위임 워커 정의"]
  end

  subgraph Store["스토리지 백엔드 (pluggable)"]
    PG["Postgres (기본)"]
    OTHER["S3 / MySQL / ..."]
  end

  LLM <--> FSTOOLS
  FSTOOLS <-->|read/write 'in the hot path'| VFS
  VFS -. 실제 저장은 파일이 아님 .-> PG
  PG --- OTHER

  HITL["Human-in-the-loop 승인 게이트"]
  FSTOOLS -.메모리 쓰기 전 .-> HITL
  HITL -->|approve| VFS
```

ASCII로 본 메모리 폴더(내부 LinkedIn 리크루터 예시) [src: how-we-built-agent-builders-memory]:

```
memory/
├── AGENTS.md            # 코어 에이전트 지시 (procedural)
├── tools.json           # LinkedIn 검색 툴을 노출하는 MCP 서버 정의 (procedural)
├── subagents/
│   └── linkedin_search_worker   # 캘리브레이션 후 ~50명 후보 소싱 위임
└── (knowledge) JD_*.md  # 후보별 JD 3종, 작업하며 갱신/유지된 사실 (semantic)
```

핵심: 에이전트에게 보이는 것은 "파일"이지만, 실제 저장은 Postgres다. LLM은 파일시스템을 잘 다루고, 인프라 관점에서는 DB가 더 쉽고 효율적이라는 두 요구를 *가상 파일시스템(virtual filesystem)*이 동시에 만족시킨다. 이 VFS는 DeepAgents가 네이티브로 지원하며 백엔드는 완전히 교체 가능(pluggable)하다 [src: how-we-built-agent-builders-memory-system].

## 코드 워크스루 (annotated)

소스는 블로그(패턴 증거)이므로 *정확한 클래스/시그니처는 제시하지 않는다*. 아래는 개념을 드러내는 의사코드이며, 실제 deepagents 백엔드 API의 정확한 시그니처는 공식 docs 캐싱이 필요하다(discovery-only).

먼저 메모리 폴더의 구조와 procedural/semantic 매핑. 아래 레이아웃이 procedural(코어 지시·도구)과 semantic(스킬·지식)을 어떻게 파일로 가르는지가 핵심이다 [src: how-we-built-agent-builders-memory].

```text
# AGENTS.md  (procedural: 코어 directive)
Summarize meeting notes.

# tools.json (procedural: MCP 도구 "부분집합"만 노출 → context overflow 회피)
{ "servers": [ { "name": "linkedin", "tools": ["search"] } ] }

# skills/ (semantic: 작업별 전문 지침, frontmatter 스키마 준수 필요)
# knowledge/*.md (semantic: 임의 사실 — 후보 JD 등)
```

다음은 "in the hot path" 메모리 갱신 흐름의 의사코드다. 핵심은 별도 메모리 도구가 아니라 *일반 파일 edit*으로 자기 지시를 고친다는 점, 그리고 쓰기 전에 HITL 승인 게이트를 통과한다는 점이다 [src: how-we-built-agent-builders-memory-system].

```python
# 의사코드 — 정확한 API 아님(discovery-only)
def on_user_correction(agent, correction):
    # 1) 에이전트가 교정을 일반화하여 어떤 파일을 고칠지 결정
    target = agent.decide_memory_target(correction)   # AGENTS.md vs skills/...

    # 2) 파일 스키마 검증 (tools.json=valid MCP, skills=valid frontmatter)
    proposed = agent.edit(target, correction)
    if not validate_schema(target, proposed):
        return reject_back_to_llm(errors)             # 커밋하지 않고 에러를 LLM에 반환

    # 3) HITL: 프롬프트 인젝션 방어를 위해 쓰기 전 사람 승인
    if not human_approves(proposed) and not yolo_mode:
        return hold()

    # 4) 가상 파일시스템에 커밋(실제 저장은 Postgres)
    vfs.write(target, proposed)
```

세 가지 메커니즘이 위 코드에 압축돼 있다. (1) **파일 타입 검증**: `tools.json`은 유효한 MCP 서버여야 하고 skills는 올바른 frontmatter가 있어야 한다. 검증 실패 시 파일을 커밋하지 않고 에러를 LLM에 되던져 자가 수정하게 한다 [src: how-we-built-agent-builders-memory]. (2) **HITL 승인**: 모든 메모리 편집은 기본적으로 사람 승인을 요구하며, 이는 주로 프롬프트 인젝션 공격 벡터를 최소화하기 위함이다. 걱정이 없을 때 끌 수 있는 "yolo mode"도 노출한다 [src: how-we-built-agent-builders-memory-system]. (3) **부분집합 도구 노출**: 표준 `mcp.json` 대신 커스텀 `tools.json`을 쓰는 이유는 MCP 서버 도구 중 *일부만* 에이전트에 주어 컨텍스트 과부하를 피하기 위함이다 [src: how-we-built-agent-builders-memory].

## 결정 표 · Use-When / Avoid-When

| 상황 | Use filesystem-as-memory | Avoid / 다른 접근 |
|---|---|---|
| 에이전트가 *같은 작업을 반복* (소싱·요약·티켓 분류) | ✅ 세션 간 학습 전이율 높음, 메모리 ROI 큼 [src: how-we-built-agent-builders-memory] | 범용·1회성 작업이면 메모리 이득 작음 |
| 비개발자가 자연어 피드백으로 에이전트를 다듬어야 함 | ✅ 마크다운/JSON이 DSL보다 친숙·확장성↑ [src: how-we-built-agent-builders-memory-system] | 강한 타입·검증 우선이면 스키마 강제 DSL 고려 |
| 에이전트 이식성(다른 하네스로 포팅) 필요 | ✅ 파일은 portable, 표준 컨벤션 사용 [src: how-we-built-agent-builders-memory] | 컨벤션 비표준이면 이식 이득 소멸 |
| Procedural/Semantic 메모리가 본질 | ✅ AGENTS.md/tools.json + skills로 직접 매핑 [src: how-we-built-agent-builders-memory-system] | Episodic(과거 행동 시퀀스)이 핵심이면 현재 패턴만으론 부족(미구현) [src: how-we-built-agent-builders-memory] |
| MCP 도구 중 일부만 노출하고 싶음 | ✅ 커스텀 tools.json로 부분집합 [src: how-we-built-agent-builders-memory] | 전체 노출이 괜찮으면 표준 mcp.json도 무방 |
| 메모리에 의미 검색이 꼭 필요 | ⚠️ 현재는 glob/grep이 출발점; 의미 검색은 향후 과제 [src: how-we-built-agent-builders-memory-system] | 벡터 의미 검색이 필수면 별도 인덱스 보강 |

## Failure Modes & Troubleshooting

1. **에이전트가 기억해야 할 때 안 하거나, 안 해야 할 때 한다.** 이 부류 문제의 거의 전부는 *프롬프트로 해결*됐다. Agent Builder 팀은 메모리 프롬프팅에 한 명을 풀타임 투입했을 정도로 "가장 어려운 부분은 프롬프팅"이라고 보고한다 [src: how-we-built-agent-builders-memory]. 진단 순서: 메모리 백엔드가 아니라 지시 프롬프트부터 본다.

2. **AGENTS.md에 너무 많이 쓰고 skills에 안 쓴다 / skills 포맷을 모른다.** procedural과 semantic의 경계가 흐려지는 전형적 실패. 어떤 학습이 코어 directive(AGENTS.md)이고 어떤 것이 작업별 지식(skills)인지 프롬프트로 명확히 가이드해야 한다 [src: how-we-built-agent-builders-memory-system].

3. **추가는 잘 하는데 compaction을 못 한다.** 에이전트는 파일에 항목을 *추가*하는 데는 능하지만, 학습을 일반화·압축할 시점을 잘 인지하지 못한다. 보고된 사례: 이메일 어시스턴트가 "모든 콜드 아웃리치 무시"로 일반화하는 대신 무시할 벤더를 하나하나 나열하기 시작했다 [src: how-we-built-agent-builders-memory]. 대응: 작업 종료 시 "대화를 반추해 메모리를 갱신/압축하라"고 *명시적으로 프롬프트*하는 것이 유용했다(향후 `/remember` 명령으로 노출 예정) [src: how-we-built-agent-builders-memory-system].

4. **잘못된 스키마의 파일 생성.** `tools.json`/skills frontmatter가 깨진다. 검증 단계를 넣고 실패 시 커밋 대신 에러를 LLM에 반환해 자가 수정시킨다 [src: how-we-built-agent-builders-memory].

5. **프롬프트 인젝션으로 메모리 오염.** 메모리는 다음 세션 행동을 바꾸므로 공격 벡터다. 모든 메모리 쓰기를 HITL 승인으로 막는 것이 기본 방어다 [src: how-we-built-agent-builders-memory-system]. (우리 레포 정책상으로도 권한·격리는 프롬프트가 아니라 코드/테스트로 강제한다 — 메모리 쓰기 게이트도 같은 원칙으로 다룬다.)

6. **순간에 놓친 학습.** hot-path 갱신은 그 순간 인지하지 못한 학습을 놓친다. 향후 백그라운드 프로세스(예: 하루 1회 cron이 전체 대화를 반추)로 일반화를 보강할 계획이다 [src: how-we-built-agent-builders-memory]. hot-path vs background 정책의 정본 논의는 Part 5 다른 챕터를 본다.

## Worked Example

회의록 요약 에이전트가 *스스로 명세를 써 나가는* 과정 [src: how-we-built-agent-builders-memory-system].

- **시작**: `AGENTS.md`에 한 줄 — "Summarize meeting notes."
- **Week 1**: 에이전트가 문단형 요약을 낸다. 사용자가 "불릿으로 해줘"라고 교정 → 에이전트가 `AGENTS.md`에 `# Formatting Preferences / User prefers bullet points, not paragraphs.`를 추가(procedural 갱신).
- **Week 2**: 다른 회의를 요약 요청 → 에이전트가 메모리를 읽고 *알아서* 불릿 사용(리마인드 불필요). 같은 세션에서 "액션 아이템을 끝에 따로 빼줘" → 메모리에 한 줄 더 추가.
- **Week 4**: 두 패턴이 자동 적용. 새 엣지 케이스가 나올 때마다 정제 누적.
- **Month 3**: `AGENTS.md`가 포맷 선호(문서 유형별), 도메인 용어, "action items/decisions/discussion points" 구분, 자주 등장하는 참석자 이름·역할, 회의 유형별 처리(엔지니어링/플래닝/고객), 누적된 엣지 케이스 교정까지 담은 상세 명세로 *자기조직화*된다.

결정적 관찰: 이 `AGENTS.md`는 사전 문서화가 아니라 *교정을 통해 스스로 자랐다*. 사용자는 한 번도 손으로 `AGENTS.md`를 고치지 않았는데 적절히 상세한 에이전트 명세에 반복적으로 도달했다 [src: how-we-built-agent-builders-memory]. 이것이 "메모리 = 더 나은 에이전트 빌딩"의 의미다 — 매번 설정을 수동 갱신하는 대신 자연어 피드백을 주면 에이전트가 자신을 갱신한다.

내 가게 매니저 적용 메모(개념 차용, 우리 계약/테스트가 최종 권위): 매장별 운영 규칙(영업시간 예외, 정산 포맷, 단골 응대 톤)은 procedural로 `AGENTS.md`/규칙 파일에, 메뉴·공급처·세무 상수 같은 사실은 semantic 지식 파일로 분리한다. 단, 모든 메모리 쓰기는 HITL 승인을 거치고 멀티테넌트 격리(RLS) 안에서만 일어나야 하며, 이 강제는 프롬프트가 아니라 코드/테스트로 한다.

## 근거 (Sources)
- [src: how-we-built-agent-builders-memory]
- [src: how-we-built-agent-builders-memory-system]
