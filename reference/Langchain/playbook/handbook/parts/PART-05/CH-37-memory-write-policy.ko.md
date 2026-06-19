```json
{
  "id": "HB-37-memory-write-policy",
  "title": "메모리 쓰기 정책: Hot-Path·Background Consolidation·컴팩션",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-05",
  "chapter": "CH-37",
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
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/continual-learning-for-ai-agents/article.md",
      "url": "https://www.langchain.com/blog/continual-learning-for-ai-agents",
      "title": "continual-learning-for-ai-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 메모리 쓰기 정책: Hot-Path·Background Consolidation·컴팩션

에이전트가 "기억한다"는 것은 사실 **언제·무엇을·어디에 쓰는가**의 정책 문제다. 메모리를 어떤 자료구조로 저장할지보다, 학습된 내용을 *쓰는 시점*과 *압축하는 규칙*이 제품 품질을 좌우한다. 이 챕터는 LangSmith Agent Builder가 메모리를 파일시스템으로 표현하면서 실제로 부딪힌 쓰기 정책 문제 — hot-path 갱신, background consolidation, compaction(컴팩션), 그리고 HITL(human-in-the-loop) 승인 — 을 한 묶음으로 다룬다. 메모리를 어디에 저장하느냐(VFS 백엔드)는 CH-36의 정본을, durable execution/checkpoint는 CH-11을, deepagents 하네스 내부 압축 메커니즘은 CH-22를 참조한다. 여기서는 **쓰기 시점 정책**에 집중한다.

## 핵심 개념 (Mental Model)

먼저 메모리가 *무엇*인지 정의가 필요하다. Agent Builder는 COALA 논문의 3분류를 차용한다: 행동을 결정하는 규칙(procedural), 세계에 대한 사실(semantic), 과거 행동의 시퀀스(episodic) [src: how-we-built-agent-builders-memory]. Agent Builder는 procedural을 `AGENTS.md`와 `tools.json`에, semantic을 skills와 기타 지식 파일에 매핑했고, episodic은 "이런 유형의 에이전트에는 덜 중요하다"고 판단해 초기엔 생략했다 [src: how-we-built-agent-builders-memory-system]. 이 매핑 자체가 첫 번째 정책 결정이다 — 모든 학습을 한 파일에 쏟지 않고 *유형별로 다른 파일*에 쓴다.

두 번째 멘탈 모델은 **학습이 일어나는 3개 레이어**다. 에이전트 시스템은 model(가중치), harness(에이전트를 구동하는 코드·항상 포함되는 도구), context(하네스 밖에서 하네스를 설정하는 instructions·skills)로 나뉜다 [src: continual-learning-for-ai-agents]. 흔히 "continual learning"이라 하면 모델 가중치 업데이트를 떠올리지만, 실무에서 가장 빠르고 안전하게 개선되는 레이어는 **context** — 즉 메모리다 [src: continual-learning-for-ai-agents]. 이 챕터의 "쓰기 정책"은 전적으로 context 레이어의 갱신을 말한다.

세 번째이자 핵심 축은 **쓰기 시점(when)**이다. context 업데이트는 두 가지 방식으로 일어난다: (1) **hot path** — 에이전트가 핵심 작업을 수행하는 도중 스스로(또는 사용자 지시로) 메모리를 갱신, (2) **offline job** — 최근 trace들을 모아 사후에 인사이트를 추출해 갱신. OpenClaw는 후자를 "dreaming"이라 부른다 [src: continual-learning-for-ai-agents]. 여기에 직교하는 두 번째 축이 **얼마나 명시적인가(how explicit)** — 사용자가 "기억해"라고 지시하는가, 아니면 하네스의 핵심 지시에 의해 에이전트가 자율적으로 기억하는가 [src: continual-learning-for-ai-agents].

네 번째 축은 **스코프(scope)** — 학습된 context를 누구에게 귀속시키는가다. agent 레벨(OpenClaw의 `SOUL.md`처럼 에이전트 자신의 영속 메모리), 또는 더 흔하게는 tenant 레벨(user/org/team)이 있고, 이 둘을 섞어 쓸 수도 있다 [src: continual-learning-for-ai-agents]. Agent Builder 출시 시점엔 모든 메모리가 agent-specific이었고 user/org 레벨은 미래 과제로 남겨, 특정 디렉터리를 노출해 그 디렉터리를 user/org 메모리로 다루도록 프롬프트하는 방향을 계획했다 [src: how-we-built-agent-builders-memory].

이 네 축(유형 × 시점 × 명시성 × 스코프)이 메모리 쓰기 정책의 좌표계다. 그리고 모든 흐름의 공통 연료는 **trace** — 에이전트가 실제로 무엇을 했는지의 전체 실행 경로다 [src: continual-learning-for-ai-agents].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph HOT["Hot Path (에이전트 실행 중)"]
        U[사용자 피드백/지시] --> A[에이전트 루프]
        A -->|edit 제안| G{HITL 승인 게이트}
        G -->|approve| W[(메모리 파일\nAGENTS.md / skills / *.md)]
        G -->|reject| A
        G -.->|yolo mode = bypass| W
    end

    subgraph BG["Background Consolidation (offline cron)"]
        T[(Trace 저장소)] --> R[reflect over 모든 대화]
        R --> C[generalize + compact]
        C -->|edit 제안| G2{검증 + HITL}
        G2 --> W
    end

    A -->|모든 step 기록| T
    W --> A
    V[파일 타입 스키마 검증] --- G
    V --- G2
```

ASCII 보강 — 쓰기 경로의 의사결정 흐름:

```
학습할 무언가 발생
   │
   ├─ 지금 잡아야 하나? ──── yes ── HOT PATH ── 어느 파일?
   │                                              ├─ 핵심 규칙 → AGENTS.md (procedural)
   │                                              ├─ 특정 작업 → skills/ (semantic)
   │                                              └─ 임의 지식 → *.md
   │
   └─ 나중에 일반화? ─────── yes ── BACKGROUND ── reflect → compact → 제안
                                                              │
   모든 쓰기 → [스키마 검증] → [HITL 승인] → 커밋 ───────────┘
```

## 코드 워크스루 (annotated)

소스는 블로그(패턴 증거)이므로 정확한 클래스/함수 시그니처는 제공하지 않는다. 아래는 **정책을 의사코드로 형상화**한 것이며, 실제 deepagents API 시그니처(예: 백엔드 구성, 메모리 도구 등록)는 공식 docs 캐싱이 필요하다(discovery-only).

메모리는 특수 도구 없이 *파일시스템 그 자체*로 노출된다. 모델이 파일시스템을 잘 다룬다는 점을 활용해, 읽기/수정을 위한 전용 툴을 만들지 않고 파일 접근만 준다 [src: how-we-built-agent-builders-memory-system]. 단, 물리 파일시스템이 아니라 Postgres에 저장하고 파일시스템 *모양*으로 노출하는 virtual filesystem이며, 백엔드는 pluggable(S3·MySQL 등 교체 가능)하다 [src: how-we-built-agent-builders-memory-system]. (VFS 백엔드 정본은 CH-36.)

```python
# 의사코드 — hot-path 쓰기 정책의 형상화 (정확한 API는 docs 캐싱 필요)
def hot_path_memory_edit(proposed_edit, file_type):
    # 1) 파일 타입별 스키마 검증: 실패 시 커밋하지 않고 에러를 LLM에 되던진다
    ok, errors = validate_schema(proposed_edit, file_type)  # tools.json=유효 MCP, skills=프론트매터
    if not ok:
        return reject_back_to_llm(errors)   # 잘못된 파일을 절대 커밋하지 않음

    # 2) HITL 승인 게이트: 프롬프트 인젝션 공격면 최소화를 위해 기본 ON
    if not yolo_mode:
        if not human_approves(proposed_edit):
            return discard()

    # 3) 승인된 경우에만 가상 파일시스템(Postgres backend)에 커밋
    commit_to_vfs(proposed_edit)
```

위 의사코드의 세 단계는 모두 소스에 근거한다. 스키마 검증과 "실패 시 LLM에 에러 반환" 정책 [src: how-we-built-agent-builders-memory], 모든 메모리 편집을 HITL 승인으로 두고 프롬프트 인젝션 완화를 위해 yolo mode로만 끌 수 있게 한 정책 [src: how-we-built-agent-builders-memory-system], 그리고 어느 파일(procedural vs semantic)에 쓸지의 라우팅이 핵심이다.

background consolidation은 별도 흐름이다. 출시 시점엔 모든 메모리가 hot path였고, 하루 한 번 정도 도는 cron job으로 모든 대화를 reflect해 메모리를 갱신하는 background process가 *미래 과제*로 명시됐다 — 순간에 인지하지 못한 항목을 잡고 특정 학습을 일반화하는 데 특히 유용할 것으로 봤다 [src: how-we-built-agent-builders-memory-system].

```python
# 의사코드 — background consolidation (cron, ~1회/일)
def background_consolidate(traces_since_yesterday):
    insights = reflect_over(traces_since_yesterday)   # 놓친 항목 포착
    generalized = compact(insights)                   # 구체 사례 → 일반 규칙
    for edit in generalized:
        hot_path_memory_edit(edit, infer_type(edit))  # 동일한 검증+HITL 게이트 재사용
```

이 일반화 단계는 단순한 cron 그 이상이다. continual learning 관점에서 offline job은 "최근 trace들을 모아 인사이트를 추출하고 context를 갱신"하는 것이며, hot-path 갱신과 명시적으로 대비되는 두 번째 쓰기 모드다 [src: continual-learning-for-ai-agents].

## 결정 표 · Use-When / Avoid-When

| 정책 선택지 | Use-When | Avoid-When | 근거 |
|---|---|---|---|
| **Hot-path 쓰기** | 동일 작업을 반복하는 특화 에이전트, 사용자 교정을 즉시 반영해야 할 때 | 순간 판단으로는 일반화가 어려운 학습, 노이즈가 많은 1회성 사례 | [src: how-we-built-agent-builders-memory] |
| **Background consolidation** | 여러 대화에 걸친 패턴 일반화, 순간에 놓친 항목 사후 포착 | 즉시 반영이 UX상 필수일 때(다음 세션까지 못 기다림) | [src: how-we-built-agent-builders-memory-system] |
| **명시적 `/remember`·컴팩션 지시** | 에이전트가 구체 사례만 쌓고 일반화를 못 할 때, 세션 종료 시 회고 | 사용자에게 메모리 관리를 떠넘기면 안 되는 완전 자동화 제품 | [src: how-we-built-agent-builders-memory] |
| **HITL 승인 (기본 ON)** | 신뢰 경계 밖 입력을 처리, 프롬프트 인젝션 위협이 있는 환경 | 사용자가 위협을 신경 쓰지 않는 통제된 환경(yolo mode) | [src: how-we-built-agent-builders-memory-system] |
| **Procedural=AGENTS.md / Semantic=skills 분리** | 핵심 지시와 작업별 전문 지식을 구분 저장 | episodic이 핵심인 제품(과거 행동 시퀀스 재생이 본질일 때) | [src: how-we-built-agent-builders-memory] |
| **Agent-level vs Tenant-level 스코프** | tenant별 격리된 학습이 필요(user/org/team) | 단일 에이전트 전용, 스코프 분리 비용이 이득보다 클 때 | [src: continual-learning-for-ai-agents] |
| **메모리 = 파일(markdown/json)** | 포터블·기술적으로 가벼운 사용자·DSL 회피 | 정밀 쿼리/대규모 구조화 데이터가 본질일 때(파일은 glob/grep 한계) | [src: how-we-built-agent-builders-memory-system] |

## Failure Modes & Troubleshooting

**1) 에이전트가 컴팩션을 못 한다 (가장 흔함).** 에이전트는 파일에 항목을 *추가*하는 데는 능하지만 *언제 압축할지*는 잘 모른다. 실제 사례로, 이메일 어시스턴트가 "모든 콜드 아웃리치 무시"로 자기 규칙을 일반화하는 대신, 무시할 벤더를 하나씩 나열하기 시작했다 [src: how-we-built-agent-builders-memory]. 대응: 명시적으로 컴팩션을 지시하는 흐름을 두고(end-user가 "메모리 압축해"라고 프롬프트), background job에서 일반화를 강제한다 [src: how-we-built-agent-builders-memory-system].

**2) 잘못된 파일에 쓴다.** 에이전트가 skills로 가야 할 내용을 `AGENTS.md`에 과하게 쓰거나, 기억해야 할 때 안 하거나, 안 해야 할 때 한다. 이 모든 문제의 해법은 거의 항상 *프롬프트 개선*이었다 — Agent Builder는 메모리 프롬프트만 전담하는 인력을 풀타임으로 뒀다 [src: how-we-built-agent-builders-memory]. 추측으로 코드를 고치기 전에 trace를 보고 라우팅 프롬프트를 손봐라.

**3) 스키마 위반 파일 생성.** `tools.json`은 유효한 MCP 서버여야 하고 skills는 올바른 frontmatter가 필요한데, 에이전트가 이를 잊고 invalid 파일을 만든다. 대응: 커밋 전 스키마 검증 단계를 두고, 실패 시 파일을 커밋하지 않고 에러를 LLM에 되던진다 [src: how-we-built-agent-builders-memory]. (검증 정본 흐름은 CH-22의 하네스 내부 처리와 교차 참조.)

**4) 프롬프트 인젝션으로 메모리 오염.** 메모리는 다음 실행의 행동을 바꾸므로 공격면이다. 기본적으로 모든 메모리 편집을 HITL 승인으로 막고, 사용자가 위협을 신경 쓰지 않을 때만 yolo mode로 끈다 [src: how-we-built-agent-builders-memory-system]. autonomy/guardrail 정본은 Part 6 cross-ref.

**5) 일반 목적 에이전트에 무차별 메모리 적용.** 서로 무관한 작업을 오가는 general-purpose 에이전트는 한 세션의 학습이 다음 세션에 무관할 수 있어 메모리 효용이 낮다. 특화 에이전트(같은 작업 반복)일수록 학습 전이율이 높다 [src: how-we-built-agent-builders-memory]. 메모리 도입 전에 "이 에이전트가 같은 작업을 반복하는가"를 먼저 물어라.

**6) episodic 누락으로 과거 재현 불가.** 출시 시 episodic은 의도적으로 생략됐다. 필요해지면 이전 대화를 파일시스템에 노출해 에이전트가 상호작용하게 하는 방향이다 [src: how-we-built-agent-builders-memory-system].

## Worked Example

회의록 요약 에이전트의 메모리가 *교정을 통해 스스로 빌드되는* 과정을 보자. 시작은 단 한 줄의 `AGENTS.md` — "Summarize meeting notes." 다. Week 1에 에이전트가 문단형 요약을 내자 사용자가 "불릿으로 써"라고 교정하고, 에이전트는 hot path에서 `AGENTS.md`에 "User prefers bullet points for summaries, not paragraphs."를 추가한다 [src: how-we-built-agent-builders-memory].

Week 2엔 다른 회의 요약을 시켜도 메모리를 읽고 알아서 불릿을 쓴다 — 상기 불필요. 같은 세션에서 "액션 아이템을 끝에 따로 빼라"고 하면 메모리가 또 갱신된다 [src: how-we-built-agent-builders-memory-system]. Month 3쯤이면 메모리엔 문서 유형별 포맷 선호, 도메인 용어, "action items / decisions / discussion points" 구분, 자주 등장하는 참석자의 이름·역할, 회의 유형(엔지니어링 vs 기획 vs 고객) 처리 규칙, 누적된 엣지 케이스 교정이 쌓인다 [src: how-we-built-agent-builders-memory]. 핵심은 — 사용자가 `AGENTS.md`를 직접 손대지 않았는데도 적절히 상세한 명세에 *반복적으로 도달*했다는 점이다 [src: how-we-built-agent-builders-memory-system].

이 흐름을 쓰기 정책으로 해부하면: (a) 모든 갱신이 hot path였고, (b) 명시성 축에선 사용자 교정 → 에이전트 자율 기록이 섞였으며, (c) 스코프는 agent-level이었다. 그리고 이 예제에서 *드러나지 않은* 실패 모드가 바로 컴팩션이다 — 만약 background job이 "회의 유형별 규칙"을 일반 원칙으로 압축하지 않으면, 참석자가 늘 때마다 사람 목록이 무한히 길어진다(앞의 콜드 아웃리치 사례와 동형) [src: how-we-built-agent-builders-memory]. 따라서 이 에이전트의 운영 정책은 "hot path로 즉시 반영 + 주기적 background consolidation으로 일반화 + 종료 시 `/remember` 회고"의 3중 구조가 이상적이다 [src: continual-learning-for-ai-agents].

레이어 관점의 마지막 통찰: 이 에이전트는 model을 재학습하지 않고도(가중치 동결) context 레이어만 갱신해 지속 개선됐다. continual learning은 model·harness·context 세 레이어 모두에서 가능하지만, 제품이 가장 빠르게 좋아지는 지점은 trace를 연료로 한 context 갱신이며, 이를 production-ready하게 받쳐주는 것이 deepagents 같은 하네스다 [src: continual-learning-for-ai-agents]. (harness 레이어 최적화·trace 기반 개선 메커니즘 정본은 Part 8/Part 10 교차 참조.)

## 근거 (Sources)
- [src: how-we-built-agent-builders-memory]
- [src: how-we-built-agent-builders-memory-system]
- [src: continual-learning-for-ai-agents]
