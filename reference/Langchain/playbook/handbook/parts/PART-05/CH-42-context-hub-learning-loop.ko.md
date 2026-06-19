```json
{
  "id": "HB-42-context-hub-learning-loop",
  "title": "Context Hub로 지속 학습 루프 닫기: LLM Wiki",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-05",
  "chapter": "CH-42",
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

# Context Hub로 지속 학습 루프 닫기: LLM Wiki

에이전트는 production에서 반드시 edge case를 만나고, 실수하며, 초기 context가 예상하지 못한 상황과 마주친다. 이 간극을 실제 사용 데이터로 메우는 작업이 지속 학습(continual learning)이며, 실무에서 그 대부분은 모델 가중치가 아니라 `AGENTS.md`·skills·policies·examples·memory 같은 **context 계층**에서 일어난다 [src: introducing-context-hub]. 이 챕터는 그 context를 버전 관리·리뷰·재사용 가능한 형태로 보관하는 Context Hub와, 에이전트가 스스로 지식을 축적해 다음 run에 넘기는 LLM Wiki 패턴을 다룬다. durable execution/checkpoint의 정본은 CH-11, deep agents 런타임 메커니즘은 Part 3, 메모리 정책 전반은 Part 5의 다른 챕터를 참조하라.

## 핵심 개념 (Mental Model)

에이전트 시스템은 세 층으로 형성된다: **model**(추론·생성), **harness**(에이전트 루프·tools·state·permissions를 정의하는 model 주위 코드), 그리고 **context**(에이전트가 읽고 따르는 정보 — system instructions, `AGENTS.md`, skills, examples, 회사 policy, 도메인 지식) [src: introducing-context-hub]. 핵심 통찰은 "지속 학습"이 이 세 층 모두에서 가능하다는 점이다. 사람들은 곧장 model 가중치 업데이트를 떠올리지만, 실제 시스템은 harness 층과 context 층에서도 학습한다 [src: continual-learning-for-ai-agents].

각 층의 학습 비용과 효과는 다르다. model 층 업데이트(SFT, RL/GRPO)는 catastrophic forgetting이라는 미해결 난제를 안고 있고 비용이 크다 [src: continual-learning-for-ai-agents]. harness 층은 trace를 모아 coding agent가 harness 코드 변경을 제안하게 하는 방식으로 개선할 수 있다(Meta-Harness 류 패턴) [src: continual-learning-for-ai-agents]. **context 층은 가장 빠르게 반복 가능한 지점**이다 — 대부분의 에이전트 품질 문제는 instruction·memory·policy 문제이고, context 파일은 model이나 harness보다 iterate가 빠르다 [src: introducing-context-hub].

Context Hub의 멘탈 모델은 "context를 코드처럼, 그러나 코드와는 다른 워크플로로 다룬다"이다. harness 코드는 GitHub에 속하지만, context는 종종 엔지니어가 아닌 사람(디자이너·마케터·support lead·PM)이 관리하고 빠르게 바뀌며, 에이전트 스스로 생성·갱신하기도 한다 [src: introducing-context-hub]. 그래서 context에는 versioning(이전 버전 검사·rollback), tags(`dev`/`staging`/`prod` 환경 핀 고정), comments(협업)라는 git 유사 기능이 붙는다 [src: introducing-context-hub].

학습이 일어나는 **범위(scope)**와 **시점(timing)**도 구분해야 한다. scope는 agent 레벨(에이전트가 자기 memory를 갱신), tenant 레벨(user·org·team별 context), 또는 이들의 혼합이 가능하다 [src: continual-learning-for-ai-agents]. timing은 두 가지다: offline job으로 최근 trace를 사후 분석해 insight를 추출하는 방식(OpenClaw가 "dreaming"이라 부르는 것)과, 에이전트가 작업 중 hot path에서 즉시 memory를 갱신하는 방식 [src: continual-learning-for-ai-agents]. 이 모든 흐름의 연료는 **trace** — 에이전트가 한 일의 전체 실행 경로 — 이며, trace 수집은 LangSmith가 담당한다 [src: continual-learning-for-ai-agents].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    subgraph Layers["에이전트 3계층 (학습 가능 지점)"]
        M["Model<br/>(weights · SFT/RL)"]
        H["Harness<br/>(loop·tools·state)"]
        C["Context<br/>(AGENTS.md·skills·policy·memory)"]
    end
    M -. "느림·forgetting 위험" .-> Cost1[비용 高]
    H -. "trace 기반 코드 제안" .-> Cost2[비용 中]
    C == "가장 빠른 iterate" ==> Cost3[비용 低]

    subgraph Loop["지속 학습 루프"]
        RUN["Agent run"] --> TR["Traces (LangSmith)"]
        TR --> OFF["Offline: dreaming<br/>(사후 trace 분석)"]
        TR --> HOT["Hot path: in-run<br/>memory write"]
        OFF --> CH["Context Hub repo<br/>(version·tag·comment)"]
        HOT --> CH
        CH --> RUN
    end
    C --- CH
```

```text
[Deep Agents Virtual Filesystem — prefix 라우팅]

   create_deep_agent(backend = CompositeBackend(...))
        │
        ▼
   CompositeBackend  ── path prefix로 라우팅
        ├── default:  StateBackend()        → thread-scoped (run 종료 시 휘발)
        └── route "/memories/": ContextHubBackend("my-agent")
                                            → durable, Context Hub에 영속
   ┌──────────────────────────────────────────────────────────┐
   │  /scratch/notes.md   → StateBackend   (이번 run만)         │
   │  /memories/lessons.md→ ContextHubBackend (다음 run·팀 공유)│
   └──────────────────────────────────────────────────────────┘
```

위 두 그림은 (1) 어느 층에서 학습할지의 트레이드오프와 (2) virtual filesystem이 path prefix로 휘발성/영속성을 가르는 구조를 보여준다 [src: continual-learning-for-ai-agents] [src: introducing-context-hub].

## 코드 워크스루 (annotated)

Context Hub를 Deep Agents의 virtual filesystem으로 쓰는 예시 워크플로다. 아래 스니펫은 블로그가 제시한 패턴 코드이며, 정확한 클래스/파라미터 시그니처는 패턴 증거일 뿐 normative API가 아니다 — 실제 시그니처는 공식 docs 캐싱 필요(discovery-only).

```python
backend = CompositeBackend(
    default=StateBackend(),               # thread-scoped: 이번 run 동안만 존재
    routes={
        "/memories/": ContextHubBackend("my-agent"),  # durable: Context Hub에 영속
    },
)

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    backend=backend,
)
```

이 구성의 핵심은 `CompositeBackend`가 filesystem 경로를 prefix로 라우팅한다는 점이다. `/memories/*`에 쓰인 파일은 `ContextHubBackend`를 통해 LangSmith Context Hub에 영속되고, 나머지 경로는 `StateBackend`에서 thread-scoped로 남는다. 덕분에 virtual filesystem 전체를 영속화하지 않고도 durable long-term memory를 얻는다 [src: introducing-context-hub]. 이는 "어떤 메모리만 다음 run에 넘길지"를 경로 설계로 명시한다는 뜻이다.

다음은 CLI로 context를 올리고 다시 disk로 내려받는 흐름이다. `langsmith hub push`는 repo가 없으면 생성하고 새 commit을 쓰며, 이후 편집은 추가 commit으로 올라간다. 아래 명령들의 정확한 플래그·서브커맨드 철자는 블로그 예시를 옮긴 것으로, 실제 CLI 표면은 공식 docs 캐싱 필요(discovery-only)다.

```bash
# 1) 인증
langsmith auth login

# 2) 로컬 skill 폴더 스캐폴드
langsmith hub init --type skill --dir ./skills/support-style --name support-style

# 3) 편집 후 업로드 (repo 없으면 생성 + 새 commit)
langsmith hub push support-style --type skill --dir ./skills/support-style \
  --description "Support response style guide"

# 4) 재현 가능한 run 위해 pin된 버전 pull (commit hash 또는 tag)
langsmith hub pull support-style:<COMMIT_OR_TAG> --dir ./context/support-style-pinned
```

여기서 중요한 운영 규칙: `hub pull`은 대상 디렉터리를 **wipe 후 재작성**하므로 `./context/...` 같은 전용 폴더를 써야 한다 [src: introducing-context-hub]. 그리고 `--type agent`를 쓰면 skill 대신 `AGENTS.md` 스타일 repo를 올린다 [src: introducing-context-hub]. pin(`:<COMMIT_OR_TAG>`)은 재현성을 위한 핵심 — `dev`/`staging`/`prod` tag로 환경별 context를 고정해 에이전트가 올바른 버전을 집도록 한다 [src: introducing-context-hub].

## 결정 표 · Use-When / Avoid-When

| 상황 | 권장 학습 층 / 도구 | 이유 | 근거 |
|------|---------------------|------|------|
| instruction·policy·예시가 부족/낡음 | Context 층 (Context Hub) | 가장 빠른 iterate, 대부분 품질 문제가 여기 | [src: introducing-context-hub] |
| 비엔지니어가 context를 소유·리뷰 | Context Hub UI + comments | GitHub이 모두에게 맞는 인터페이스는 아님 | [src: introducing-context-hub] |
| 에이전트가 연구 결과를 축적해 재사용 | LLM Wiki 패턴 (`/raw`·`/wiki`) | run마다 처음부터 시작하지 않게 함 | [src: introducing-context-hub] |
| 환경별 다른 context 필요 | tags(`dev`/`staging`/`prod`) + pin | 재현성·환경 격리 | [src: introducing-context-hub] |
| harness 자체 버그/루프 비효율 | Harness 층 (trace→coding agent) | context로 못 고치는 구조 문제 | [src: continual-learning-for-ai-agents] |
| 도메인 전반의 근본 능력 향상 | Model 층 (SFT/RL) | 가중치 수준 변화 필요 | [src: continual-learning-for-ai-agents] |
| 사용자/조직별 누적 선호 | tenant-level context update | scope를 분리 관리 | [src: continual-learning-for-ai-agents] |

Avoid-When: (1) 즉시·자주 바뀌어야 하는 운영 지식을 model 가중치에 박으려 할 때 — catastrophic forgetting과 느린 사이클로 부적합 [src: continual-learning-for-ai-agents]. (2) 휘발성 scratch 데이터를 `/memories/`에 쓸 때 — 영속 저장소를 잡음으로 오염시킨다(StateBackend로 보내라) [src: introducing-context-hub]. (3) production 재현성이 필요한 run에서 tag/commit pin 없이 latest만 당겨 쓸 때 [src: introducing-context-hub].

## Failure Modes & Troubleshooting

- **`hub pull`이 로컬 변경을 날림**: pull은 대상 디렉터리를 wipe·재작성한다. 작업 중인 소스 폴더를 대상으로 지정하면 손실된다. → 항상 전용 `./context/...` 폴더로 pull하고, 편집은 push 흐름으로 분리하라 [src: introducing-context-hub].
- **에이전트가 잘못/낡은 context를 따름**: latest를 무핀(unpinned)으로 당기면 누군가의 미완성 commit을 집을 수 있다. → `prod` tag나 commit hash로 pin해 재현 가능한 run을 만든다 [src: introducing-context-hub].
- **memory가 다음 run에 안 남음**: 파일을 `/memories/` prefix 밖(StateBackend 라우트)에 썼을 가능성. → CompositeBackend 라우팅 prefix를 점검하고, durable이 필요한 파일만 ContextHubBackend 경로에 쓴다 [src: introducing-context-hub].
- **context가 무한 비대화·잡음 누적**: hot path에서 무분별하게 memory를 쓰면 지식 베이스가 오염된다. → offline 정리("dreaming") 패스로 trace를 사후 분석해 정제하고, lint 류 유지보수 run으로 canonical 페이지를 정돈한다 [src: continual-learning-for-ai-agents] [src: introducing-context-hub].
- **model 재학습 후 기존 능력 퇴화**: catastrophic forgetting. → 가능한 변경은 context/harness 층으로 밀어내고, model 학습은 정말 필요한 근본 변화에만 쓴다 [src: continual-learning-for-ai-agents].
- **개선 루프가 1회성으로 끝남**: trace를 수집·연결하지 않으면 반복 가능한 개선이 안 된다. trace는 모든 흐름의 연료다. → LangSmith로 trace를 모으고, issue 보드를 같은 context repo에 연결해 issue↔context 갱신을 한곳에 묶는다 [src: continual-learning-for-ai-agents] [src: introducing-context-hub].

## Worked Example

목표: 한 에이전트가 주제를 연구해 그 결과를 Context Hub 엔트리로 쓰고, 이후 에이전트들이 이를 참조하는 LLM Wiki를 운영한다(Karpathy의 LLM wiki 아이디어에서 출발) [src: introducing-context-hub].

흐름은 네 mode로 돈다: `init`(wiki 생성 + 첫 Context Hub revision 발행), `ingest`(source 노트를 canonical wiki 페이지로 흡수), `query`(유지되는 wiki에 grounded 질의), `lint`(유지보수 패스 후 갱신 revision 발행). 아래 명령은 블로그가 제시한 예시이며 정확한 runner 인자는 discovery-only다.

```bash
# init: wiki 생성 + 첫 revision 발행
uv run --project examples/llm-wiki python examples/llm-wiki/runner.py \
  --mode init --repo "ada-lovelace-wiki"

# ingest: source 노트를 canonical 페이지로
uv run --project examples/llm-wiki python examples/llm-wiki/runner.py \
  --mode ingest --repo "ada-lovelace-wiki" \
  --source ./notes/ada.md --source ./notes/speeches/

# query: 유지되는 wiki에 grounded 질의
uv run --project examples/llm-wiki python examples/llm-wiki/runner.py \
  --mode query --repo "ada-lovelace-wiki" \
  --question "What did Ada contribute to computing?"

# lint: 유지보수 후 갱신 revision 발행
uv run --project examples/llm-wiki python examples/llm-wiki/runner.py \
  --mode lint --repo "ada-lovelace-wiki"
```

시간이 지나며 만들어지는 산출물 구조는 다음과 같다: `/raw/*`는 ingest된 evidence를 보관하고, `/wiki/*`는 canonical 지식 베이스가 되며, `/wiki/index.md`는 네비게이션용으로 최신 상태를 유지하고, `log.md`는 ingest/query/lint 갱신을 시간순으로 기록한다. 모든 run이 Context Hub로 sync되므로 팀원이 리뷰·코멘트하고 버전을 승격(promote)할 수 있다 [src: introducing-context-hub].

이를 우리 제품 맥락(내 가게 매니저)에 매핑하면: support·운영 정책이나 자주 묻는 매장 운영 지식을 LLM Wiki로 축적하고, `prod` tag로 핀해 capability 루프가 재현 가능하게 참조하게 만든다. 단, 권한·격리·룰엔진 같은 강제 규칙은 wiki/context가 아니라 코드/테스트로 강제해야 한다(SPEC §5.1) — context 층은 "지식과 지침"의 학습 루프이지 보안 경계가 아니다. Deep Agents 배포에서는 issue 보드를 같은 context repo에 직접 연결해 issue와 context 갱신을 한 곳에 묶으면, 버전화된 context + issue 추적이 반복 가능한 개선 루프를 만든다 [src: introducing-context-hub]. 한편 LangChain은 episodic/semantic/procedural memory를 가로지르는 **open memory standard**를 Elastic·MongoDB·Pinecone·Redis와 함께 정의 중이며, `AGENTS.md`·Skills를 버전화·환경 태깅·이식 가능하게 만드는 공유 스펙을 목표로 한다(보고된 협업) [src: introducing-context-hub].

## 근거 (Sources)
- [src: introducing-context-hub]
- [src: continual-learning-for-ai-agents]
