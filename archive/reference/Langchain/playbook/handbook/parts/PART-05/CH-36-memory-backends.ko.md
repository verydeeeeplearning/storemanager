```json
{
  "id": "HB-36-memory-backends",
  "title": "메모리 저장과 백엔드: Postgres 위 VFS·Pluggable Backends",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-05",
  "chapter": "CH-36",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-context-hub/article.md",
      "url": "https://www.langchain.com/blog/introducing-context-hub",
      "title": "introducing-context-hub",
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
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-to-use-memory-in-agent-builder/article.md",
      "url": "https://www.langchain.com/blog/how-to-use-memory-in-agent-builder",
      "title": "how-to-use-memory-in-agent-builder",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 메모리 저장과 백엔드: Postgres 위 VFS·Pluggable Backends

에이전트의 "기억"을 어디에, 어떤 모양으로 저장할 것인가는 단순한 인프라 선택이 아니라 에이전트 행동을 결정하는 설계 결정이다. 이 챕터는 메모리를 **파일시스템(filesystem) 형태로 모델에게 노출하되 실제 저장은 데이터베이스로 처리**하는 패턴, 그리고 그 저장 계층을 경로 prefix로 갈아끼우는 **pluggable backend** 패턴을 다룬다. 우리가 다루는 것은 "무엇을 기억할지"의 정책(Part 5의 다른 챕터)이 아니라 "기억을 어느 백엔드에 어떤 라우팅으로 둘 것인가"라는 저장·바인딩 메커니즘이다. durable execution/checkpoint의 정본은 CH-11, streaming은 CH-12, deepagents harness 내부 압축(summarization)은 CH-22를 참조하고, 여기서는 backend 선택과 경로 라우팅에 집중한다.

## 핵심 개념 (Mental Model)

세 가지 통찰이 이 챕터를 떠받친다.

첫째, **메모리 = 파일시스템**이라는 표상 선택이다. LLM은 파일시스템을 다루는 데 능숙하므로, 메모리를 파일 집합으로 표현하면 특수 도구 없이 read/edit만으로 에이전트가 자기 기억을 갱신할 수 있다 [src: how-we-built-agent-builders-memory]. Agent Builder는 메모리를 파일로 두고 `AGENTS.md`(핵심 지시), skills(특정 작업용 지식), `tools.json`(MCP 도구 부분집합), subagents 폴더로 구성한다 [src: how-we-built-agent-builders-memory].

둘째, **표상과 저장의 분리**다. 파일처럼 보이지만 실제로는 Postgres에 저장하고 에이전트에게는 파일시스템 모양으로 노출한다. 모델은 파일시스템을 잘 다루지만, 인프라 관점에서는 DB가 더 쉽고 효율적이기 때문이다 [src: how-we-built-agent-builders-memory]. 이 "virtual filesystem(VFS)"은 deepagents가 네이티브로 지원하며 완전히 pluggable해서 S3·MySQL 등 어떤 저장 계층이든 끼울 수 있다 [src: how-we-built-agent-builders-memory].

셋째, **수명(scope)에 따른 경로 라우팅**이다. 메모리는 두 종류로 갈린다. short-term memory는 작업 중 생성되는 plan·tool 결과·진행 상황으로 대화(thread) 동안만 존재하고, long-term memory는 `/memories/` 같은 영속 경로에 저장되어 모든 대화에 걸쳐 남는다 [src: how-to-use-memory-in-agent-builder]. 핵심 메커니즘은 경로 prefix로 어느 backend에 쓸지 라우팅하는 것이다. 전체 VFS를 영속화하지 않고도 `/memories/*`만 durable하게 만드는 식이다 [src: introducing-context-hub].

메모리 타입 분류는 COALA 논문의 procedural(행동 규칙)·semantic(세계 사실)·episodic(과거 행동 시퀀스) 3분류를 따른다 [src: how-we-built-agent-builders-memory]. Agent Builder에서 procedural은 `AGENTS.md`+`tools.json`, semantic은 skills와 지식 파일로 매핑되고, episodic은 초기에 생략되었다 [src: how-we-built-agent-builders-memory]. Context Hub 관점에서도 메모리는 episodic·semantic·procedural로 수렴하고 있으며, 이를 버전·태깅·이식 가능하게 공유할 표준이 빠져 있다는 문제의식이 제시된다 [src: introducing-context-hub].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    A[Agent / LLM] -->|read/edit files| V[Virtual Filesystem]
    V -->|path prefix routing| R{CompositeBackend}
    R -->|default| S[StateBackend<br/>thread-scoped<br/>short-term]
    R -->|/memories/*| C[ContextHubBackend<br/>durable<br/>long-term]
    S -.->|persists for thread| T[(Thread State)]
    C -.->|versioned, tagged| H[(Context Hub<br/>on Postgres)]
    H -.->|pluggable swap| X[(S3 / MySQL / ...)]
```

경로 prefix가 라우팅 키다. 기본 경로는 thread-scoped StateBackend로 가고, `/memories/` 아래는 ContextHubBackend로 영속화된다. 표상은 항상 파일이지만 저장 계층은 prefix별로 다르다.

```
파일 모양(VFS)                실제 저장
/plan.md            ───────▶  thread state (휘발)
/search_results/*   ───────▶  thread state (휘발)
/memories/AGENTS.md ───────▶  Postgres/Context Hub (영속+버전)
/memories/skills/*  ───────▶  Postgres/Context Hub (영속+버전)
```

## 코드 워크스루 (annotated)

아래는 deepagents에서 backend를 경로별로 합성하는 패턴이다. 정확한 클래스명·시그니처는 공식 docs 캐싱이 필요하다(discovery-only). 블로그가 보여주는 형태는 다음과 같다.

```python
backend = CompositeBackend(
    default=StateBackend(),  # thread-scoped (short-term)
    routes={
        "/memories/": ContextHubBackend("my-agent"),  # durable long-term
    },
)

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    backend=backend,
)
```

이 구성에서 `CompositeBackend`는 파일시스템 경로를 prefix로 라우팅한다. `/memories/*`는 `ContextHubBackend`를 통해 Context Hub로 영속화되고, 나머지 경로는 `StateBackend`에서 thread-scoped로 남는다. 그래서 전체 VFS를 영속화하지 않고도 durable long-term memory를 얻는다 [src: introducing-context-hub]. `StateBackend`가 default라는 사실은 안전한 기본값(휘발)을 두고 영속화는 명시적 경로로만 opt-in한다는 설계 의도를 드러낸다 [src: introducing-context-hub].

저장 계층이 pluggable이라는 점이 두 번째 핵심이다. VFS는 deepagents가 네이티브 지원하며, 같은 파일 표상 뒤에 S3·MySQL 등을 끼울 수 있다 [src: how-we-built-agent-builders-memory]. 즉 위 코드에서 `ContextHubBackend` 자리에 다른 backend를 넣으면 에이전트 코드는 바뀌지 않고 저장 계층만 교체된다.

메모리가 "파일"이라는 사실 덕분에, 에이전트는 작업 중(in the hot path) 자기 메모리 파일을 직접 편집해 학습을 누적한다 [src: how-we-built-agent-builders-memory]. 예컨대 `AGENTS.md`가 교정(correction)을 거쳐 스스로 자라난다.

```
# Meeting Summary Preferences
## Format
- Use bullet points, not paragraphs
- Extract action items in separate section at end
## People
- Sarah Chen (Engineering Lead) - focus on technical details
```

위 같은 메모리 파일은 사용자가 수동으로 `AGENTS.md`를 고친 적 없이, 반복된 교정만으로 적정 수준의 상세 명세에 도달한 결과다 [src: how-we-built-agent-builders-memory]. 사용자 관점에서는 "그 방식이 좋았어, 앞으로 그렇게 instructions를 업데이트해"처럼 자연어로 지시하면 에이전트가 long-term instructions를 갱신한다 [src: how-to-use-memory-in-agent-builder].

CLI를 통해 Context Hub의 long-term 자산을 로컬 디스크와 동기화할 수도 있다. 정확한 플래그는 공식 docs 캐싱이 필요하다(discovery-only). 블로그가 보여주는 형태는 `hub pull`로 핀 버전을 받는 흐름이며, `hub pull`은 대상 디렉터리를 비우고 다시 쓰므로 전용 폴더를 쓰라는 주의가 따른다 [src: introducing-context-hub]. 핀 버전(commit hash/tag) pull은 재현 가능한 에이전트 실행을 가능케 한다 [src: introducing-context-hub].

## 결정 표 · Use-When / Avoid-When

| backend / 경로 | Use-When | Avoid-When |
|---|---|---|
| StateBackend (default, thread-scoped) | 한 대화 안에서만 쓰는 plan·tool 결과·진행 상황 [src: how-to-use-memory-in-agent-builder] | 대화 간 누적되어야 할 선호·정책·skills |
| ContextHubBackend (`/memories/*`) | 핵심 instructions·skills를 버전·태깅·협업과 함께 영속화 [src: introducing-context-hub] | 휘발성 임시 산출물 전부를 무차별 영속화하려 할 때(비용·노이즈) |
| pluggable backend(S3/MySQL 등) | 기존 인프라/저장 정책에 맞춰 저장 계층을 갈아끼울 때 [src: how-we-built-agent-builders-memory] | 표준 경로만으로 충분하고 운영 단순성이 우선일 때 |
| skills(필요 시 로드되는 long-term) | 작업별 전문 컨텍스트를 reference library처럼 분리할 때 [src: how-to-use-memory-in-agent-builder] | 모든 컨텍스트를 한꺼번에 들고 있어야 한다고 착각할 때(focus 상실·hallucination) [src: how-to-use-memory-in-agent-builder] |
| 직접 파일 편집(direct edit) | 한 줄 수정·스케줄 변경처럼 작고 정밀한 업데이트 [src: how-to-use-memory-in-agent-builder] | 일상적 학습 갱신(에이전트 자가 갱신으로 충분) [src: how-to-use-memory-in-agent-builder] |

핵심 원칙: 영속화는 경로로 opt-in한다. 전체 VFS를 영속화하면 durable storage가 휘발성 노이즈로 오염된다. `/memories/`만 durable하게 두는 것이 권장 형태다 [src: introducing-context-hub].

## Failure Modes & Troubleshooting

**1) 컴팩션 실패(과도한 특수 사례 누적).** 에이전트는 파일에 항목을 추가하는 데는 능하지만 학습을 일반화/압축하는 데는 약하다. 예: 콜드 아웃리치 전체를 무시하도록 일반화하는 대신 무시할 벤더 목록을 끝없이 나열한다 [src: how-we-built-agent-builders-memory]. 대응: 명시적으로 메모리 compaction을 프롬프트하거나, 작업 종료 시 대화를 회고해 메모리를 갱신하게 한다 [src: how-we-built-agent-builders-memory]. (harness 내부 압축 메커니즘 자체는 CH-22.)

**2) 잘못된 파일 스키마.** `tools.json`은 유효한 MCP 서버를, skills는 올바른 frontmatter를 요구하는데 에이전트가 이를 어겨 invalid 파일을 생성할 수 있다. 대응: 커스텀 형식 검증 단계를 두고, 검증 실패 시 파일을 커밋하지 말고 오류를 LLM에 되던진다 [src: how-we-built-agent-builders-memory].

**3) "기억해야 할 때/말아야 할 때" 오작동.** 메모리 동작 실패의 거의 전부는 프롬프트 문제였다 — 기억해야 할 때 안 하거나, 하지 말아야 할 때 하거나, skills에 둘 것을 `AGENTS.md`에 쓰는 식 [src: how-we-built-agent-builders-memory]. 대응: 메모리 프롬프트 전담이 필요할 만큼 프롬프트 튜닝이 핵심이다 [src: how-we-built-agent-builders-memory].

**4) prompt injection을 통한 메모리 오염.** 메모리 갱신을 모두 human-in-the-loop(명시적 승인)로 두어 prompt injection 공격면을 줄인다. 위험을 감수하는 경우만 "yolo mode"로 끌 수 있다 [src: how-we-built-agent-builders-memory]. (autonomy guardrails 정본은 Part 6 계열.)

**5) `hub pull`이 디렉터리를 덮어씀.** `hub pull`은 대상 폴더를 비우고 다시 쓴다. 일반 작업 폴더를 가리키면 데이터가 날아간다. 대응: `./context/...` 같은 전용 폴더만 사용한다 [src: introducing-context-hub].

**6) 컨텍스트 과적재로 인한 focus 상실.** 더 많은 컨텍스트가 항상 좋은 것은 아니며, 다 들고 있으면 현재 작업에 대한 집중을 잃고 hallucination으로 이어진다 [src: how-to-use-memory-in-agent-builder]. 대응: 필요 시에만 로드되는 skills로 분리한다 [src: how-to-use-memory-in-agent-builder].

## Worked Example

내 가게 매니저 맥락에서 "주간 매출 요약" 에이전트를 생각하자. 같은 작업을 매주 반복하므로 한 세션의 학습이 다음 세션에 그대로 이어진다 — 메모리가 없으면 매번 같은 지시를 반복해야 하는 나쁜 경험이 된다 [src: how-we-built-agent-builders-memory].

1. **초기**: `/memories/AGENTS.md`에 "주간 매출을 요약하라"만 둔다. 백엔드는 `CompositeBackend(default=StateBackend, routes={"/memories/": ContextHubBackend(...)})`로 구성해, 작업 중 만드는 임시 집계 파일(`/draft_*`)은 thread-scoped로, 지시는 `/memories/`로 영속화한다 [src: introducing-context-hub].

2. **1주차 교정**: 점주가 "문단 말고 불릿으로 줘"라고 하면, 에이전트가 `AGENTS.md`를 hot path에서 편집해 "User prefers bullet points" 한 줄을 추가한다. 이 변경은 승인(human-in-the-loop)을 거쳐 저장된다 [src: how-we-built-agent-builders-memory].

3. **2주차**: 에이전트가 메모리를 읽어 자동으로 불릿을 쓴다. 추가로 "월별 비교는 별도 skill로 빼"라고 하면 product/작업별 전문 컨텍스트를 skill로 분리한다 — 매번 다 들고 있지 않고 필요할 때만 로드 [src: how-to-use-memory-in-agent-builder].

4. **누적 후**: `/memories/`는 점포별 카테고리·용어·예외 처리가 쌓인 canonical 지식이 된다. 팀(점주+직원)이 버전을 리뷰·코멘트·태깅(`dev`/`staging`/`prod`)할 수 있고, 핀 버전 pull로 재현 가능한 실행이 보장된다 [src: introducing-context-hub].

5. **이식**: 메모리가 표준 파일 규약(`AGENTS.md`/skills)이라 다른 harness로도 이식 가능하다. Agent Builder에서 만든 것을 Deep Agents CLI나 다른 harness로 옮길 수 있다 [src: how-we-built-agent-builders-memory].

이 흐름의 핵심은, 저장 계층(Postgres/Context Hub)이 파일 표상 뒤에 숨어 있고 경로 prefix만으로 휘발/영속을 가르므로, 점주는 DSL을 배울 필요 없이 자연어 피드백만으로 에이전트를 키운다는 점이다 [src: how-we-built-agent-builders-memory].

## 근거 (Sources)
- [src: introducing-context-hub]
- [src: how-we-built-agent-builders-memory]
- [src: how-to-use-memory-in-agent-builder]
