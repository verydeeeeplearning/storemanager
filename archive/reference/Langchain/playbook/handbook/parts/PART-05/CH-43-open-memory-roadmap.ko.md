```json
{
  "id": "HB-43-open-memory-roadmap",
  "title": "(부록) 열린 메모리 표준·시맨틱 검색·Episodic Roadmap",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-05",
  "chapter": "CH-43",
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

# (부록) 열린 메모리 표준·시맨틱 검색·Episodic Roadmap

이 부록은 Part 5(메모리·컨텍스트)의 정책 정본을 마무리하면서, 2026년 현재 "어디로 가고 있는가"를 정리한다. 핵심 주장은 단순하다. 에이전트 메모리는 세 갈래(procedural / semantic / episodic)로 수렴하고 있고, 이것들을 파일로 표현하면 모델이 잘 다룰 수 있으며, 아직 빠진 조각은 이 파일들을 **버전·태깅·이식·검색**할 수 있게 만드는 *열린 표준(open standard)*이라는 것이다 [src: introducing-context-hub]. 이 챕터는 그 표준의 윤곽, semantic search로 가는 길, 그리고 episodic memory 로드맵을 다룬다. 단, durable execution/checkpoint 메커니즘은 CH-11, streaming은 CH-12, deepagents harness 내부 압축(summarization/eviction)은 CH-22, 메모리 정책 일반은 Part 5 본문이 정본이므로 여기서는 cross-ref로만 다룬다.

## 핵심 개념 (Mental Model)

세 가지 멘탈 모델을 겹쳐 잡는다.

**(1) 학습은 세 층에서 일어난다.** 에이전트 시스템은 model · harness · context로 나뉘고, "continual learning"은 이 셋 모두에서 가능하다 [src: continual-learning-for-ai-agents]. 모델 가중치 갱신(SFT/RL)은 catastrophic forgetting이라는 미해결 문제를 안고 가장 비싸고, harness 코드 최적화는 그 중간이며, **context 층(instructions·skills·policies·memory 파일) 갱신이 가장 빠르고 싸다** [src: continual-learning-for-ai-agents]. 대부분의 에이전트 품질 문제는 사실 instruction/memory/policy 문제이므로, 개선 루프는 보통 context 층에서 돈다 [src: introducing-context-hub].

**(2) 메모리 = 파일시스템.** COALA 논문은 메모리를 procedural(행동 규칙)·semantic(세계에 대한 사실)·episodic(과거 행동 시퀀스)으로 나눈다 [src: how-we-built-agent-builders-memory]. LangSmith Agent Builder는 이를 *파일 집합*으로 표현한다. 모델이 파일시스템을 잘 다룬다는 성질을 활용해, 전용 도구 없이 그냥 파일 접근권만 주면 에이전트가 자기 메모리를 읽고 고친다 [src: how-we-built-agent-builders-memory]. 매핑은: procedural = `AGENTS.md` + `tools.json`, semantic = skills와 지식 파일, episodic = (당시) 미구현 [src: how-we-built-agent-builders-memory]. 실제 저장은 Postgres이고 에이전트에게는 "virtual filesystem" 형태로 노출하는데, 이 VFS는 deepagents가 네이티브로 지원하며 백엔드는 pluggable하다(정본은 CH-22) [src: how-we-built-agent-builders-memory].

**(3) Context는 자기 집(home)이 필요하다.** Harness 코드는 GitHub에 살지만, context는 종종 엔지니어가 아닌 사람(디자이너·마케터·지원 리드·PM)이 관리하고 빠르게 바뀐다 [src: introducing-context-hub]. 그래서 LangSmith Context Hub는 `AGENTS.md`·skills·policies·examples 같은 파일 번들을 versioning / tags(`dev`/`staging`/`prod`) / comments와 함께 한곳에서 관리한다 [src: introducing-context-hub]. 그리고 그 위에서 Elastic·MongoDB·Pinecone·Redis와 함께 **에이전트 메모리 open standard**(인터페이스·메타데이터·버전 패턴·retrieval semantics)를 정의하는 중이다 [src: introducing-context-hub].

이 세 모델을 합치면: *파일로 표현된 메모리를, 버전 가능한 중앙 저장소에 두고, traces 기반으로 context 층에서 지속 개선한다* — 가 부록의 결론적 그림이다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph LAYERS["학습이 일어나는 3층 (continual learning)"]
    M["Model<br/>(weights / SFT·RL)"]
    H["Harness<br/>(agent loop, tools, base prompt)"]
    C["Context<br/>(AGENTS.md, skills, policies, memory files)"]
  end
  T["Traces<br/>(full execution path)"] -->|모델 학습| M
  T -->|harness 최적화| H
  T -->|context 학습| C

  subgraph MEM["COALA 메모리 = 파일 (VFS)"]
    P["procedural<br/>AGENTS.md / tools.json"]
    S["semantic<br/>skills / knowledge files"]
    E["episodic<br/>(roadmap: 과거 대화를 파일로)"]
  end
  C --- MEM

  subgraph HUB["Context Hub (open standard 후보)"]
    V["versioning + tags(dev/staging/prod)"]
    R["retrieval semantics<br/>(glob/grep → semantic search)"]
  end
  MEM -->|push/pull, pinned commit| HUB
  HUB -->|sync to disk / VFS backend| C
```

VFS 라우팅(Context Hub를 durable 메모리 백엔드로 쓰는 형태)의 경로 분기를 ASCII로 보면:

```
create_deep_agent(backend=CompositeBackend)
        │
        ├── default → StateBackend()           # thread-scoped (휘발)
        └── routes:
              "/memories/" → ContextHubBackend  # durable, 버전·태깅됨
```

이 구성에서 `/memories/*`만 Context Hub로 영속되고 나머지 경로는 thread-scoped로 남는다. 즉 *전체* VFS를 영속화하지 않고도 long-term 메모리를 얻는다 [src: introducing-context-hub].

## 코드 워크스루 (annotated)

아래는 Context Hub를 deepagents VFS의 durable 백엔드로 라우팅하는 예시다. 정확한 클래스/시그니처는 공식 docs 캐싱이 필요(discovery-only)하며, 여기서는 패턴만 본다.

```python
backend = CompositeBackend(
    default=StateBackend(),                       # 기본: thread-scoped 휘발 저장
    routes={
        "/memories/": ContextHubBackend("my-agent"),  # 이 prefix만 durable
    },
)

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    backend=backend,
)
```

위 코드의 요지는 산문으로 댄다. `CompositeBackend`는 파일 경로를 prefix로 라우팅해 `/memories/*`를 Context Hub에 영속하고 나머지는 thread-scoped로 둔다는 패턴이다 [src: introducing-context-hub]. 모델 식별자 문자열·`CompositeBackend`/`ContextHubBackend`의 정확한 생성자 인자는 normative가 아니므로 공식 docs로 확인이 필요하다(discovery-only).

다음은 "에이전트가 자기 메모리를 hot path에서 고친다"는 핵심 패턴의 의사코드다.

```python
# 사용자가 "문단 말고 불릿으로" 라고 교정하면,
# 에이전트가 AGENTS.md를 직접 편집해 다음 세션부터 자동 적용한다.
def on_user_correction(correction, memory_fs):
    proposed = edit_memory_file(memory_fs["AGENTS.md"], correction)
    if not validate_schema(proposed):          # 스키마 검증 실패 시
        return reject_and_return_errors_to_llm(proposed)
    if require_human_approval:                  # HITL: prompt injection 방어
        proposed = await_human_approval(proposed)
    commit(memory_fs, proposed)                 # 승인된 변경만 커밋
```

이 흐름의 근거: Agent Builder는 메모리 편집을 모두 human-in-the-loop로 두어 prompt injection 공격면을 줄였고("yolo mode"로 끌 수는 있음), 커스텀 스키마(`tools.json`은 유효 MCP 서버, skills는 올바른 frontmatter)를 명시적으로 검증해 실패 시 파일을 커밋하지 않고 에러를 LLM에 되돌린다 [src: how-we-built-agent-builders-memory]. 또한 메모리가 corrections를 통해 *스스로* 적절한 상세도의 `AGENTS.md`로 자라났다는 점이 이 패턴의 핵심 가치다 [src: how-we-built-agent-builders-memory].

CLI 측면에서 Context Hub는 `langsmith hub init/push/pull/get` 같은 명령으로 로컬 폴더를 스캐폴드·업로드·동기화하고, 재현 가능한 실행을 위해 commit hash나 tag로 *pinned* pull을 한다 [src: introducing-context-hub]. 단, `hub pull`은 대상 디렉터리를 지우고 다시 쓰므로 전용 폴더(`./context/...`)를 써야 한다 [src: introducing-context-hub]. 정확한 플래그 표면은 docs 캐싱 필요(discovery-only).

## 결정 표 · Use-When / Avoid-When

| 메커니즘 | Use-When | Avoid-When | 근거 |
|---|---|---|---|
| Context 층 학습(파일 갱신) | 품질 문제 대부분이 instruction/memory/policy일 때, 빠른 반복이 필요할 때 | 근본적으로 모델 능력(추론) 부족이 원인일 때 | [src: continual-learning-for-ai-agents] |
| Harness 층 최적화 | agent loop/도구 배선 자체를 traces로 개선할 때 | 테넌트별 미세 차이만 필요할 때(과한 일반화) | [src: continual-learning-for-ai-agents] |
| Model 층 학습(SFT/RL) | 시스템 전체를 위한 능력 향상이 정당화될 때 | catastrophic forgetting 위험·비용을 감당 못 할 때 | [src: continual-learning-for-ai-agents] |
| 메모리=파일(VFS) | 모델에게 전용 도구 없이 읽기/편집 권한만 주고 싶을 때, 이식성이 중요할 때 | 강한 트랜잭션·관계 무결성이 1순위일 때 | [src: how-we-built-agent-builders-memory] |
| Context Hub(중앙 저장소) | 비엔지니어가 context를 관리/리뷰, 환경별 태깅·롤백이 필요할 때 | 단일 개인 실험으로 버전·협업이 무의미할 때 | [src: introducing-context-hub] |
| hot path 갱신 | 진행 중 즉시 학습이 UX에 중요할 때 | 일반화/압축이 필요한데 순간 인식이 약할 때 | [src: how-we-built-agent-builders-memory] |
| background 갱신(오프라인 reflect) | 여러 대화를 모아 일반화·compaction이 필요할 때 | 즉시성이 핵심이고 지연을 못 받을 때 | [src: how-we-built-agent-builders-memory] |
| episodic memory | 과거 행동 시퀀스 자체가 다음 작업에 유효할 때 | 반복 동일 작업이라 procedural/semantic로 충분할 때 | [src: how-we-built-agent-builders-memory] |
| semantic search over memory | glob/grep로 못 짚는 의미 기반 회수가 이득일 때 | 파일 수가 적어 glob/grep로 충분할 때 | [src: how-we-built-agent-builders-memory] |

episodic을 "덜 중요"하다고 판단한 맥락은 *동일 작업 반복형* 에이전트였다는 점에 주의한다 — 범용 에이전트에는 결론이 다를 수 있다 [src: how-we-built-agent-builders-memory].

## Failure Modes & Troubleshooting

- **에이전트가 기억해야 할 때 안 하거나, 안 해야 할 때 한다.** 가장 흔하며, 거의 항상 prompting 문제다. Agent Builder 팀은 메모리 prompting에만 한 명을 풀타임으로 붙였을 정도다 [src: how-we-built-agent-builders-memory]. 해결: 모델/harness 교체 전에 프롬프트부터 손본다.
- **잘못된 파일을 쓴다(예: `AGENTS.md`에 써야 할 걸 skill에 쓰거나 반대).** 역시 prompting 이슈로 분류된다 [src: how-we-built-agent-builders-memory].
- **스키마 위반 파일 생성(`tools.json` 무효, skills frontmatter 누락).** 명시적 validation 단계를 두고, 실패 시 커밋하지 말고 에러를 LLM에 되돌린다 [src: how-we-built-agent-builders-memory].
- **추가는 잘 하는데 compaction을 못 한다.** 예: 콜드 아웃리치를 "전부 무시"로 일반화하지 못하고 벤더를 끝없이 나열한다. 명시적 `/remember`나 compaction prompt, 또는 background reflect 잡으로 보완한다 [src: how-we-built-agent-builders-memory].
- **prompt injection으로 메모리 오염.** 메모리 편집을 HITL로 강제하고, 위험을 감수할 때만 yolo mode로 끈다 [src: how-we-built-agent-builders-memory].
- **`hub pull`이 디렉터리를 통째로 덮어쓴다.** 작업 폴더에 직접 pull하면 파일을 잃는다 — 전용 `./context/...` 폴더만 대상으로 한다 [src: introducing-context-hub].
- **재현 불가능한 실행.** latest를 pull하면 실행마다 context가 바뀐다. commit hash/tag로 pinned pull을 써 재현성을 확보한다 [src: introducing-context-hub].
- **모델 층에서 고치려다 catastrophic forgetting.** 새 데이터로 갱신하면 기존 능력이 퇴화하는 미해결 문제다 — 가능하면 context 층에서 먼저 푼다 [src: continual-learning-for-ai-agents].

## Worked Example

"회의록 요약 에이전트"가 corrections만으로 스스로 자라는 과정을 따라가 본다 [src: how-we-built-agent-builders-memory].

- **시작.** `AGENTS.md`는 단 한 줄: `Summarize meeting notes.`
- **1주차.** 문단 요약이 나오자 사용자가 "불릿으로"라고 교정. 에이전트가 `AGENTS.md`에 *User prefers bullet points for summaries, not paragraphs.* 를 추가.
- **2주차.** 다른 회의를 요약하라 하니, 메모리를 읽고 *알아서* 불릿을 쓴다(리마인드 불필요). 이어 "action items를 끝에 별도 추출"을 요청하자 그 규칙도 추가.
- **3개월차.** `AGENTS.md`가 포맷 규칙·도메인 용어·"action items vs decisions vs discussion points" 구분·자주 등장하는 참석자 역할·회의 유형별(엔지니어링/기획/고객) 처리·축적된 edge case 교정까지 담은 상세 스펙으로 자란다. 사용자가 수동으로 문서를 작성한 적은 없다.

이제 이 자라난 메모리를 *조직에서 운영*하려면 Context Hub로 옮긴다. 에이전트가 리서치를 모아 `/raw/*`에 증거를, `/wiki/*`에 정본 지식 베이스를, `/wiki/index.md`에 네비게이션을, `log.md`에 ingest/query/lint 이력을 남기는 "LLM wiki" 패턴이 그 예다 — 매 실행이 Context Hub로 sync되어 팀원이 리뷰·코멘트·버전 승격을 할 수 있다 [src: introducing-context-hub]. 운영 루프로는 동일 context repo에 issues board를 연결해, production에서 만난 edge case를 이슈로 추적하고 그 수정이 곧 versioned context 갱신이 되는 *repeatable improvement loop*를 만든다 [src: introducing-context-hub].

다음 단계 로드맵(부록의 "어디로 가는가")은 명확하다. **Episodic**: 과거 대화를 파일시스템에 파일로 노출해 에이전트가 상호작용하게 한다 [src: how-we-built-agent-builders-memory]. **Background 갱신**: cron성 잡으로 하루 한 번쯤 전체 대화를 reflect해 hot path가 놓친 일반화를 잡는다 — OpenClaw가 "dreaming"이라 부르는 패턴과 같은 결이다 [src: how-we-built-agent-builders-memory] [src: continual-learning-for-ai-agents]. **`/remember`**: 명시적으로 대화를 회고·갱신하게 하는 커맨드 [src: how-we-built-agent-builders-memory]. **Semantic search**: glob/grep을 넘어 의미 기반 메모리 회수 [src: how-we-built-agent-builders-memory]. **메모리 레벨 분화**: agent/user/org 디렉터리를 분리 노출해 테넌트 레벨 학습을 지원한다 [src: how-we-built-agent-builders-memory] [src: continual-learning-for-ai-agents]. 그리고 이 모든 흐름을 떠받치는 1차 자료는 **traces** — 에이전트가 한 일의 전체 실행 경로 — 이며, 이를 통해 모델/harness/context 어느 층이든 개선이 가능해진다 [src: continual-learning-for-ai-agents].

우리 제품(Store OS) 관점의 시사점: 권한·격리·룰엔진은 메모리 파일(프롬프트)이 아니라 코드/테스트로 강제해야 하므로, 자가 갱신 메모리는 반드시 HITL + 스키마 검증 게이트 뒤에 둔다. 이는 위 패턴과 정확히 일치한다 [src: how-we-built-agent-builders-memory].

## 근거 (Sources)
- [src: introducing-context-hub]
- [src: how-we-built-agent-builders-memory]
- [src: continual-learning-for-ai-agents]
