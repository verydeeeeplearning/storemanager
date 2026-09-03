```json
{
  "id": "HB-38-skills-as-memory",
  "title": "Skills as Long-Term Memory: 온디맨드 컨텍스트",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-05",
  "chapter": "CH-38",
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
      "local_path": "reference/Langchain/articles/how-we-built-agent-builders-memory/article.md",
      "url": "https://www.langchain.com/blog/how-we-built-agent-builders-memory",
      "title": "how-we-built-agent-builders-memory",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Skills as Long-Term Memory: 온디맨드 컨텍스트

장기 기억(long-term memory)을 다루는 가장 흔한 실수는 "에이전트가 알아야 할 모든 것을 한 번에 컨텍스트에 밀어넣으면 똑똑해진다"는 가정이다. 실제로는 정반대다. 모든 것을 동시에 들고 있으려는 에이전트는 현재 과제에 중요한 것에 집중력을 잃고, 그 결과 환각(hallucination)이 늘어난다 [src: how-to-use-memory-in-agent-builder]. 이 챕터는 그 함정을 피하는 핵심 패턴 하나를 다룬다. **Skill을 "항상 로드되는 기억"이 아니라 "필요할 때만 끌어오는 참조 서가(reference library)"로 운영하는 것** — 즉 Skill을 온디맨드 장기 기억으로 쓰는 설계다. 근거는 LangSmith Agent Builder가 Deep Agents 하네스 위에서 기억을 어떻게 표현·운영했는지를 기록한 두 편의 LangChain 블로그다. Skill의 정본 정의·라이프사이클은 CH-82에 있으므로 이 챕터는 "기억으로서의 Skill"이라는 각도에만 집중한다.

## 핵심 개념 (Mental Model)

기억을 **파일시스템**으로 모델링하는 것이 출발점이다. Agent Builder는 기억을 별도의 특수 스토어가 아니라 에이전트가 읽고 쓸 수 있는 파일의 집합으로 표현한다. 모델이 파일시스템을 잘 다루기 때문에 전용 도구를 줄 필요 없이 그냥 파일 접근만 주면 된다는 판단이다 [src: how-we-built-agent-builders-memory]. 이 파일들은 두 부류로 나뉜다. **단기 기억(short-term memory)** 은 한 과제(스레드) 동안만 존재하는 계획·도구 결과·진행 상태 같은 파일이고, **장기 기억(long-term memory)** 은 영속 경로에 저장되어 모든 대화에 걸쳐 남는 파일이다. 에이전트의 핵심 지시문과 Skill이 바로 이 장기 기억에 산다 [src: how-to-use-memory-in-agent-builder].

여기서 Skill이 다른 장기 기억 파일과 구별되는 결정적 차이가 있다. **Skill은 장기 기억이긴 하지만, 과제가 그것을 필요로 할 때만 로드된다.** 비유하자면 모든 책을 외우게 하는 대신 서가를 주는 것이다. 에이전트는 책등(제목)만 보고 있다가 관련 있을 때만 그 책을 꺼낸다 [src: how-to-use-memory-in-agent-builder]. 이 "제목은 항상, 본문은 온디맨드" 구조가 컨텍스트 예산을 지키면서도 전문 지식을 무제한으로 쌓게 해주는 핵심이다.

기억의 종류를 분류하는 렌즈로 Agent Builder 팀은 COALA 논문의 3분류를 가져왔다. **절차 기억(procedural)** 은 행동을 결정하는 규칙, **의미 기억(semantic)** 은 세계에 대한 사실, **에피소드 기억(episodic)** 은 과거 행동의 시퀀스다 [src: how-we-built-agent-builders-memory]. 파일 구조는 이 분류에 깔끔하게 매핑된다. 핵심 지시문(AGENTS.md)과 도구 설정은 절차 기억, **Skill과 기타 지식 파일은 의미 기억**에 해당한다. 에피소드 기억은 이 유형의 에이전트에는 상대적으로 덜 중요하다고 보아 초기엔 제외했다 [src: how-we-built-agent-builders-memory]. 따라서 "Skill = 온디맨드로 끌어오는 의미 기억(전문 컨텍스트)"이 이 챕터의 한 줄 정의다.

왜 이게 일반 챗봇과 다른가? 범용 에이전트는 매 세션이 서로 무관한 작업이라 한 세션의 학습이 다음 세션에 거의 안 통한다. 반면 특정 워크플로를 반복 자동화하는 에이전트는 같은 과제를 반복하므로 한 세션의 교훈이 다음 세션으로 높은 확률로 전이된다 — 기억이 없으면 매번 같은 말을 반복해야 하는 나쁜 UX가 된다 [src: how-we-built-agent-builders-memory]. Skill은 이 "반복되는 특정 컨텍스트"를 깔끔하게 담는 그릇이다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph LTM["장기 기억 (영속, 모든 대화 공유)"]
        A["AGENTS.md<br/>(절차: 음성·문체·핵심 규칙)"]
        T["tools.json<br/>(절차: MCP 도구 서브셋)"]
        subgraph SHELF["Skill 서가 (의미 기억)"]
            S1["skill: 제품A 컨텍스트"]
            S2["skill: 제품B 컨텍스트"]
            S3["skill: 이벤트 컨텍스트"]
        end
        K["기타 지식 파일<br/>(JD, 용어집 등)"]
    end
    subgraph STM["단기 기억 (스레드 한정)"]
        P["plan / todo"]
        R["도구 결과 / 진행상태"]
    end
    Q["사용자 과제<br/>'제품A에 대해 써줘'"] --> ROUTE{관련 Skill 선택}
    A -. 항상 로드 .-> CTX["현재 컨텍스트 윈도우"]
    ROUTE -- 제목 매칭 --> S1
    S1 -- 본문 온디맨드 로드 --> CTX
    S2 -. 미로드 (무시) .-> X[" "]
    S3 -. 미로드 (무시) .-> X
    STM --> CTX
```

ASCII로 본 로드 결정의 흐름:

```
과제 도착
   │
   ├─ AGENTS.md (핵심 지시문) ── 항상 컨텍스트에 ──┐
   │                                              │
   ├─ Skill 제목 목록 스캔                         ├─▶ 컨텍스트 윈도우
   │     ├─ 매칭? ─ yes ─▶ 해당 Skill 본문 로드 ──┘
   │     └─ 매칭? ─ no  ─▶ 로드 안 함 (서가에 둠)
   │
   └─ 저장 백엔드: 가상 파일시스템 → 실제로는 Postgres
        (S3/MySQL 등으로 교체 가능, pluggable)
```

저장 계층의 핵심 트릭: 에이전트에게는 **파일시스템 모양**으로 노출하지만 실제 저장은 Postgres에서 한다. LLM은 파일시스템을 잘 다루고, 인프라 관점에선 DB가 더 쉽고 효율적이기 때문이다. 이 가상 파일시스템은 Deep Agents가 네이티브로 지원하며 저장 백엔드를 갈아끼울 수 있다 [src: how-we-built-agent-builders-memory]. 가상 파일시스템·백엔드의 정확한 설정 시그니처는 공식 docs 캐싱이 필요하다(discovery-only).

## 코드 워크스루 (annotated)

블로그가 보여준 실제 에이전트(내부용 LinkedIn 리크루터)의 기억 디렉터리 구조를 개념적으로 재구성하면 다음과 같다. 아래는 정확한 디렉터리 규약이 아니라 설명을 위한 형태이며, 파일 배치·이름 규약의 정본은 공식 docs 캐싱이 필요하다.

```
memory/
├── AGENTS.md            # 핵심 에이전트 지시문 (절차 기억)
├── tools.json           # MCP 서버 + 도구 서브셋 (절차 기억)
├── subagents/
│   └── linkedin_search_worker   # 보정 후 ~50명 소싱하는 서브에이전트
├── skills/
│   └── <skill-name>/    # 특정 과제용 전문 지시 (의미 기억, 온디맨드)
└── jd_candidate_A.md    # 임의 지식 파일 (작업 중 갱신됨)
```

이 구조에서 산업 표준을 최대한 따른 점이 중요하다. 핵심 지시문은 AGENTS.md, 특정 과제용 전문 지시는 agent skills 표준, 서브에이전트는 표준이 없어 Claude Code 유사 포맷을 차용했다 [src: how-we-built-agent-builders-memory]. 표준을 쓴 이유는 **이식성(portability)** 이다 — 같은 파일 규약을 쓰는 다른 하네스(Deep Agents CLI, Claude Code, OpenCode 등)로 에이전트를 그대로 옮길 수 있다 [src: how-we-built-agent-builders-memory].

다음은 "Skill을 새로 만드는" 자연어 트리거의 형태다. Agent Builder는 사용자가 말로 Skill 생성을 요청하면 에이전트가 Skill 파일을 작성한다.

```
"Create a skill for [topic] that includes [what context the agent needs]."
```

이 한 줄이 곧 서가에 책 한 권을 꽂는 행위다. 핵심 지시문이 음성·문체 같은 항상-필요한 것을 담고, Skill은 제품별 전문 컨텍스트를 담아 과제에 따라 선택적으로 끌려온다 [src: how-to-use-memory-in-agent-builder]. 위 명령의 정확한 슬래시/구문은 제품 UI에 종속적이며 normative 시그니처가 아니다(discovery-only).

`tools.json`을 표준 `mcp.json`이 아니라 커스텀 포맷으로 둔 이유도 컨텍스트 관점이다. MCP 서버의 **전체 도구가 아니라 서브셋만** 에이전트에 주어 컨텍스트 오버플로를 막기 위함이다 [src: how-we-built-agent-builders-memory]. 같은 철학이 Skill에도 적용된다: 도구도 기억도 "필요한 것만".

마지막으로 기억 편집은 기본적으로 **human-in-the-loop**다. 모든 기억 갱신은 명시적 사람 승인을 요구하며, 이는 prompt injection 공격면을 최소화하기 위한 결정이다. 사용자가 이를 끄는 "yolo mode"도 노출한다 [src: how-we-built-agent-builders-memory]. HITL resume의 커널 메커니즘 정본은 CH-11을 참조하라.

## 결정 표 · Use-When / Avoid-When

| 상황 | Skill(온디맨드 의미 기억)로 | 핵심 지시문(AGENTS.md)으로 | 단기 기억으로 |
|---|---|---|---|
| 특정 주제/제품/도메인 전용 컨텍스트 | ✅ Use — 관련 과제일 때만 로드 [src: how-to-use-memory-in-agent-builder] | ❌ Avoid — 컨텍스트 상시 점유 | ❌ |
| 항상 적용되는 음성·문체·규칙 | ❌ | ✅ Use [src: how-to-use-memory-in-agent-builder] | ❌ |
| 이번 대화에서만 쓰는 계획·도구결과 | ❌ | ❌ | ✅ Use [src: how-to-use-memory-in-agent-builder] |
| 컨텍스트가 커져 집중력/환각이 걱정될 때 | ✅ Use — 서가로 분리해 윈도우 축소 [src: how-to-use-memory-in-agent-builder] | ❌ Avoid — 다 넣으면 악화 | — |
| 자명하지 않은, 함께 도달한 접근법 저장 | ✅ Skill화 가능 | ⚠️ 사용자가 "기억해"로 명시 트리거 [src: how-to-use-memory-in-agent-builder] | ❌ |
| 다른 하네스로 이식할 계획 | ✅ Use — 표준 파일 규약이라 이식 쉬움 [src: how-we-built-agent-builders-memory] | ✅ (AGENTS.md도 표준) | ❌ |

**Avoid-When 요약:** (1) 모든 과제에 무조건 필요한 규칙을 Skill에 넣으면 매번 로드 판정을 거치므로 핵심 지시문이 맞다. (2) 한 세션 한정 정보를 장기 기억에 쓰면 영속 오염이 된다. (3) "더 많은 컨텍스트가 항상 더 좋다"는 가정으로 모든 것을 한 파일에 합치면, 집중력 저하와 환각으로 역효과가 난다 [src: how-to-use-memory-in-agent-builder].

## Failure Modes & Troubleshooting

블로그는 기억 시스템을 운영하며 겪은 실패와 대응을 솔직하게 기록했다. Skill을 기억으로 쓸 때 그대로 재현되는 패턴들이다.

- **잘못된 라우팅(기억해야 할 때 안 하고, 안 해야 할 때 함):** 가장 어려운 부분은 결국 프롬프팅이었다. 거의 모든 성능 문제의 해법이 프롬프트 개선이었고, 전담 인력 한 명을 풀타임으로 둘 정도였다 [src: how-we-built-agent-builders-memory]. → Skill 로드/저장 판단이 빗나가면 도구가 아니라 프롬프트를 먼저 의심하라.
- **AGENTS.md 비대화(Skill로 갈 내용이 핵심 지시문에 쌓임):** 에이전트가 Skill에 써야 할 것을 AGENTS.md에 쓰는 경향이 관찰됐다 [src: how-we-built-agent-builders-memory]. → 분리 기준(항상 vs 온디맨드)을 프롬프트에 명시하고, 비대해지면 Skill로 추출하라.
- **무효 파일 생성(스키마 위반):** `tools.json`은 유효한 MCP 서버를, Skill은 적절한 frontmatter를 요구하는데 에이전트가 이를 잊고 무효 파일을 만들었다. 대응으로 **명시적 검증 단계**를 추가해, 검증 실패 시 파일을 커밋하지 않고 에러를 LLM에 되던졌다 [src: how-we-built-agent-builders-memory]. → Skill 파일은 항상 스키마 검증 게이트를 통과시켜라.
- **압축(compaction) 실패:** 에이전트는 파일에 항목을 추가하는 데는 능했지만 **언제 일반화·압축해야 하는지**를 잘 몰랐다. 예: 콜드 아웃리치를 보내는 모든 벤더를 일일이 나열하는 대신 "모든 콜드 아웃리치를 무시"로 자신을 갱신했어야 했다 [src: how-we-built-agent-builders-memory]. → 주기적으로 "압축하라"고 명시 프롬프트하거나, 일반화 규칙을 점검하라.
- **누락된 회고:** 작업 도중("in the hot path") 갱신만으로는 놓치는 것이 생긴다. 끝에 대화를 회고하고 빠진 것을 갱신하라고 명시 프롬프트하는 것이 유용했다 [src: how-we-built-agent-builders-memory]. → 세션 종료 시 회고 단계를 루프에 넣어라(향후 `/remember`·백그라운드 cron으로 보강 계획) [src: how-we-built-agent-builders-memory].
- **프롬프트 인젝션을 통한 기억 오염:** 자동 기억 갱신은 공격면이다. 그래서 기본값을 HITL 승인으로 두었다 [src: how-we-built-agent-builders-memory]. → 신뢰 경계 밖 입력이 기억을 직접 수정하지 못하게 하라. autonomy 가드레일 정본은 Part 6/Part 8 계열을 참조.

## Worked Example

블로그의 회의록 요약 에이전트 사례로 "Skill 분리"의 가치를 본다. 시작 AGENTS.md는 단 한 줄, `Summarize meeting notes.`였다 [src: how-we-built-agent-builders-memory].

```
# 1주차
사용자: "문단 말고 bullet points로."
→ AGENTS.md에 "Formatting Preferences: bullet points, not paragraphs" 추가

# 2주차
다른 회의 요약 요청 → 기억을 읽고 자동으로 bullet 사용 (리마인드 불필요)
사용자: "끝에 action items 따로 추출해."
→ 기억 갱신: action items in separate section at end

# 3개월차
누적된 기억:
- 문서 유형별 포맷 선호
- 도메인 용어
- action items / decisions / discussion points 구분
- 자주 등장하는 참석자 이름·역할
- 회의 유형(엔지니어링/기획/고객)별 처리
- 사용 중 누적된 엣지케이스 교정
```

여기서 결정적 통찰: 3개월차의 기억은 "회의 유형별 처리" 같은 **분기형 전문 컨텍스트**로 부풀어 있다. 엔지니어링 회의는 기술 결정·근거 강조, 기획 회의는 우선순위·타임라인, 고객 회의는 민감정보 redaction… [src: how-we-built-agent-builders-memory]. 이 모든 것을 하나의 항상-로드 지시문에 두면 매 요약마다 무관한 규칙까지 컨텍스트에 들어간다. **"고객 회의" 과제일 때만 해당 규칙을 꺼내오도록 유형별 Skill로 분리**하면, 핵심 지시문은 음성·공통 포맷만 담고 나머지는 서가에서 온디맨드로 끌려온다 — 이것이 콘텐츠 작성 에이전트에서 제품별 Skill을 둔 실제 패턴과 정확히 같다 [src: how-to-use-memory-in-agent-builder].

운영 측면의 마무리: AGENTS.md는 사전 문서화가 아니라 **교정을 통해 스스로 자라났고**, 사용자가 수동으로 손대지 않고도 적절히 상세한 스펙에 반복적으로 도달했다 [src: how-we-built-agent-builders-memory]. 자명하지 않은 합의된 접근법은 "그 방식이 잘 됐어, 앞으로 항상 그렇게 하도록 instructions를 업데이트해" 같은 한마디로 명시 저장할 수 있고, 명확한 피드백이면 에이전트가 알아서 저장 제안 후 승인을 받는다 [src: how-to-use-memory-in-agent-builder]. 메모리 정책 전반의 정본은 Part 5의 다른 챕터를, deepagents 하네스 내부 압축 메커니즘은 CH-22를 참조하라.

## 근거 (Sources)
- [src: how-to-use-memory-in-agent-builder] — Skill을 온디맨드 장기 기억(참조 서가)으로 쓰는 패턴, 단기/장기 기억 구분, "더 많은 컨텍스트 ≠ 더 좋음"과 환각 위험, 제품별 Skill 분리 실사용 사례, 명시적 "기억해" 트리거.
- [src: how-we-built-agent-builders-memory] — 기억=파일시스템(가상 FS→Postgres) 설계, COALA 3분류(절차/의미/에피소드)와 파일 매핑, AGENTS.md·tools.json·skills 표준 채택과 이식성, 회의록 요약 자가성장 사례, 실패·교훈(프롬프팅·스키마 검증·압축·HITL·인젝션), 향후 방향(에피소드·백그라운드·`/remember`·시맨틱 검색·계층 기억).
