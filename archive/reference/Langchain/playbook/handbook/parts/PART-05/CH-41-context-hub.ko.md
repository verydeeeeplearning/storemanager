```json
{
  "id": "HB-41-context-hub",
  "title": "Context Hub: 버전·태그·협업 홈과 langsmith hub CLI",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-05",
  "chapter": "CH-41",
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
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Context Hub: 버전·태그·협업 홈과 langsmith hub CLI

에이전트는 결국 세 가지 부품의 합이다 — 모델(model), 하네스(harness), 그리고 컨텍스트(context). 모델은 추론과 생성을 담당하고, 하네스는 모델을 감싸는 코드(에이전트 루프·툴·상태·권한)이며, 컨텍스트는 에이전트가 읽고 따르는 정보다. system instruction, `AGENTS.md`, skills, 정책, 예시, 도메인 지식이 모두 컨텍스트에 속한다 [src: introducing-context-hub]. 이 챕터는 그 컨텍스트를 1급 시민으로 다루기 위한 저장·버전·태그·협업 홈인 **LangSmith Context Hub**와, 이를 로컬 디스크/Deep Agents 가상 파일시스템에 잇는 `langsmith hub` CLI 패턴을 다룬다. 본 챕터는 메모리 "정책"의 정본은 아니다 — 메모리 정책 전반은 Part 5의 다른 챕터, durable execution/checkpoint는 CH-11, deepagents harness 내부 압축은 CH-22를 정본으로 본다. 여기서는 "컨텍스트 파일을 버전·태그·협업으로 관리하는 저장소 패턴"에 집중한다.

## 핵심 개념 (Mental Model)

핵심 통찰은 **컨텍스트는 코드와 다른 생명주기를 가진다**는 점이다. 하네스 코드는 GitHub 같은 엔지니어링 워크플로에 속하지만, 컨텍스트는 (1) 엔지니어가 아닌 사람 — 디자이너·마케터·지원 리드·PM 같은 도메인 전문가 — 이 만들고 리뷰하는 경우가 많고, (2) 빠르게 변하며, (3) 에이전트 스스로가 생성·갱신하기도 한다 [src: introducing-context-hub]. 그래서 컨텍스트는 코드 리포와 분리된 자기만의 홈이 필요하다는 것이 Context Hub의 전제다.

Context Hub를 떠받치는 멘탈 모델은 "**Git을 닮은 컨텍스트 저장소**"다. 단위는 **repo**이고, repo에는 타입이 있다 — `skill`(SKILL.md 중심) 또는 `agent`(AGENTS.md 스타일). 각 repo는 **handle**(예: `support-style-guide`)로 식별된다. 파일 변경은 **commit**으로 기록되어 버전 히스토리를 형성하고, 특정 버전에는 `dev`/`staging`/`prod` 같은 **tag**를 붙여 환경별로 핀(pin)할 수 있다. 팀원은 변경 위에 **comment**로 협업한다 [src: introducing-context-hub]. 즉 세 가지 1급 기능 — **Versioning**(추적·이전 버전 검사·롤백), **Tags**(환경별 버전 고정), **Comments**(협업) — 이 컨텍스트를 코드처럼 거버넌스 가능한 자산으로 끌어올린다 [src: introducing-context-hub].

두 번째 멘탈 모델은 **소비 경로의 다양성**이다. 같은 repo를 (a) UI에서 직접 편집하거나, (b) CLI로 로컬 디스크에 sync(pull)해 코딩 에이전트가 읽게 하거나, (c) Deep Agents의 **가상 파일시스템(virtual filesystem)**으로 마운트해 런타임에 읽고 쓰게 할 수 있다 [src: introducing-context-hub]. 특히 (c)에서 `CompositeBackend`로 경로 prefix별 백엔드를 라우팅하면 — 예컨대 `/memories/*`만 Context Hub에 영속하고 나머지는 thread-scoped로 유지 — "가상 파일시스템 전체를 영속화하지 않고도 durable한 장기 기억"을 얻는다 [src: introducing-context-hub]. Deep Agents 백엔드의 런타임 메커니즘 자체는 Part 3가 정본이며, 여기서는 Context Hub를 그 백엔드의 한 라우트로 보는 통합 관점만 다룬다.

세 번째 멘탈 모델은 **continual learning 루프**다. 프로덕션 에이전트는 엣지케이스를 만나고 실수한다. 대부분의 품질 문제는 모델/하네스가 아니라 instruction·memory·policy 문제이고, 컨텍스트 파일은 모델·하네스보다 빠르게 반복(iterate)할 수 있다 [src: introducing-context-hub]. 버전 관리되는 컨텍스트 + 이슈 트래킹을 결합하면 반복 가능한 개선 루프가 만들어진다는 것이 Context Hub가 노리는 가치다 [src: introducing-context-hub].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph AUTHORS["컨텍스트 작성 주체"]
    SME["도메인 전문가\n(디자이너/지원/PM)"]
    DEV["엔지니어"]
    AGT["에이전트 자가생성\n(LLM wiki)"]
  end

  subgraph HUB["LangSmith Context Hub (repo = skill | agent)"]
    direction TB
    V["Versioning\n(commit history / rollback)"]
    T["Tags\n(dev / staging / prod)"]
    C["Comments\n(협업 리뷰)"]
  end

  subgraph CONSUME["소비 경로"]
    UI["UI 직접 편집"]
    CLI["langsmith hub pull\n→ 로컬 디스크"]
    VFS["Deep Agents\nContextHubBackend (VFS route)"]
  end

  SME --> HUB
  DEV --> HUB
  AGT --> HUB
  HUB --> UI
  HUB --> CLI
  HUB --> VFS
  CLI --> CODER["코딩/하네스 에이전트가 파일 read"]
  VFS --> RUNTIME["런타임 read/write\n/memories/* 영속"]
```

CompositeBackend의 경로 라우팅을 단순 ascii로 그리면 다음과 같다. prefix가 매칭되면 그 백엔드로, 아니면 default로 흐른다.

```
write/read path "/memories/notes.md"
        │
        ▼  prefix match "/memories/" ?
   ┌────┴─────────────────────────┐
  yes                            no
   │                              │
   ▼                              ▼
ContextHubBackend            StateBackend (default)
(LangSmith Context Hub,      (thread-scoped, 휘발)
 durable, versioned)
```

## 코드 워크스루 (annotated)

먼저 CLI로 로컬 skill을 스캐폴드해 Hub에 올리는 흐름이다. 아래 명령들은 인증 → 스캐폴드 → 편집 → push(최초 commit, 없으면 repo 생성) → 이후 편집을 새 commit으로 push하는 5단계 패턴을 보여준다 [src: introducing-context-hub].

```bash
# 0) Hub 서브커맨드 존재 확인 (선택)
langsmith --help | grep hub

# 1) 인증
langsmith auth login

# 2) 로컬 skill 폴더 스캐폴드
langsmith hub init --type skill --dir ./skills/support-style --name support-style

# 3) 로컬 편집 (예: SKILL.md)
$EDITOR ./skills/support-style/SKILL.md

# 4) 업로드 — repo 없으면 생성 후 새 commit
langsmith hub push support-style --type skill --dir ./skills/support-style \
  --description "Support response style guide"

# 5) 이후 편집은 새 commit으로 push
langsmith hub push support-style --type skill --dir ./skills/support-style
```

`AGENTS.md` 스타일 repo를 올릴 때는 `--type skill` 대신 `--type agent`를 쓴다 [src: introducing-context-hub]. 위 명령군의 정확한 플래그·인자 시그니처는 블로그가 보여준 사용 예시이며, 옵션의 완전한 목록·기본값은 공식 docs 캐싱이 필요하다(discovery-only).

다음은 소비 쪽 — Hub의 컨텍스트를 로컬 디스크로 당겨 코딩 에이전트가 읽게 하는 흐름이다. 재현 가능한(reproducible) 실행을 위해 commit hash나 팀의 ref/tag로 **핀(pin)** 할 수 있다는 점이 핵심이다 [src: introducing-context-hub].

```bash
# 1) 최신 버전을 로컬로 pull
langsmith hub pull support-style --dir ./context/support-style

# 2) 핀된 버전 pull (commit hash 또는 tag) — 재현 가능 실행용
langsmith hub pull support-style:<COMMIT_OR_TAG> --dir ./context/support-style-pinned

# 3) repo 메타데이터 조회로 최신 commit hash 확인 (선택)
langsmith hub get support-style
```

여기서 운영상 가장 중요한 주의점은 `hub pull`이 **대상 디렉터리를 통째로 지우고 다시 쓴다**는 것이다. 따라서 반드시 전용 폴더(예: `./context/...`)를 써야 하고, 사람이 손으로 편집하는 파일과 섞으면 안 된다 [src: introducing-context-hub].

마지막으로 Deep Agents에서 Context Hub를 가상 파일시스템으로 마운트하는 패턴이다. `CompositeBackend`가 경로 prefix로 백엔드를 라우팅하여 `/memories/*`만 Hub에 영속한다 [src: introducing-context-hub].

```python
backend = CompositeBackend(
    default=StateBackend(),                 # thread-scoped (휘발)
    routes={
        "/memories/": ContextHubBackend("my-agent"),  # Context Hub에 durable 영속
    },
)

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    backend=backend,
)
```

이 구성에서 `/memories/` 아래 쓰기만 LangSmith Context Hub로 영속되고(versioned), 나머지 경로는 `StateBackend`에 thread-scoped로 남는다. 덕분에 전체 VFS를 영속화하지 않고도 장기 기억만 선별적으로 durable하게 만든다 [src: introducing-context-hub]. 위 클래스명·생성자 인자(`CompositeBackend`, `ContextHubBackend`, `create_deep_agent`)는 블로그 예시에서 가져온 패턴이며, 정확한 import 경로·전체 시그니처는 공식 docs 캐싱 필요(discovery-only) — Deep Agents 백엔드 메커니즘의 정본은 Part 3다.

## 결정 표 · Use-When / Avoid-When

| 상황 | 권장 | 이유 / 근거 |
|------|------|------|
| 비엔지니어가 instruction·정책·스타일가이드를 수정·리뷰해야 함 | **Use** Context Hub (UI 편집 + comments) | GitHub가 모든 이해관계자에게 맞는 인터페이스는 아님 [src: introducing-context-hub] |
| `dev/staging/prod`별로 다른 컨텍스트 버전을 핀해야 함 | **Use** tags | 환경별 버전 고정이 1급 기능 [src: introducing-context-hub] |
| 재현 가능한 에이전트 실행(고정 컨텍스트)이 필요 | **Use** `hub pull <repo>:<COMMIT_OR_TAG>` | commit/tag pin으로 재현성 확보 [src: introducing-context-hub] |
| 에이전트가 실행 중 durable 장기 기억을 읽고 써야 함 | **Use** `ContextHubBackend`를 VFS route로 | CompositeBackend가 prefix별로 영속/휘발 분리 [src: introducing-context-hub] |
| 에이전트가 리서치 결과를 미래 에이전트용으로 축적 | **Use** LLM wiki 패턴 (init/ingest/query/lint) | durable·개선되는 지식 베이스 [src: introducing-context-hub] |
| 하네스/에이전트 루프 코드 자체의 버전 관리 | **Avoid** — GitHub/엔지니어링 워크플로 사용 | 하네스 코드는 코드 워크플로에 속함 [src: introducing-context-hub] |
| 사람이 손으로 편집하는 폴더에 pull | **Avoid** — `hub pull`은 폴더를 wipe & rewrite | 전용 `./context/...` 폴더 사용 [src: introducing-context-hub] |
| durable execution·checkpoint 정본 동작 | **Avoid** 이 챕터 — CH-11 참조 | 단일 출처 규칙 |
| streaming/DeltaChannel 메커니즘 | **Avoid** 이 챕터 — CH-12 참조 | 단일 출처 규칙 |
| Skills 작성·구조 정본 | **Avoid** 이 챕터 — CH-82 참조 | Hub는 저장/버전, Skills 정의는 CH-82 |

## Failure Modes & Troubleshooting

**1) `hub pull`로 로컬 수정이 사라짐.** `hub pull`은 대상 디렉터리를 지우고 다시 쓰므로, 코드/수동 편집 파일과 같은 폴더에 pull하면 손실이 발생한다. 해결: 항상 격리된 전용 폴더(`./context/...`)로 pull하고, 사람이 만지는 파일과 물리적으로 분리한다 [src: introducing-context-hub].

**2) 환경마다 에이전트 동작이 들쭉날쭉.** `prod`에 staging 컨텍스트가 섞였거나, tag가 아닌 latest를 당겨 비결정적 버전이 들어온 경우다. 해결: 실행을 tag/commit로 핀(`<repo>:<COMMIT_OR_TAG>`)하고, 배포 파이프라인은 환경 tag만 참조하도록 고정한다 [src: introducing-context-hub].

**3) stale/누락 컨텍스트로 인한 품질 저하.** 많은 에이전트 실패는 모델/툴이 아니라 missing·stale·poorly managed 컨텍스트에서 온다 [src: introducing-context-hub]. 해결: continual learning 루프 — 이슈 보드를 같은 컨텍스트 repo에 연결해 이슈와 컨텍스트 갱신을 한 곳에서 추적한다 [src: introducing-context-hub].

**4) `hub` 서브커맨드가 안 보임.** CLI 버전이 Hub 명령을 포함하지 않을 수 있다. 진단: `langsmith --help | grep hub`로 존재를 먼저 확인하고, 없으면 CLI를 업데이트한다 [src: introducing-context-hub]. 정확한 최소 버전은 공식 docs 캐싱 필요(discovery-only).

**5) `/memories/*` 쓰기가 영속되지 않음.** route prefix 매칭 실패(예: `/memory/`로 썼는데 route는 `/memories/`)이거나 default `StateBackend`로 흘러간 경우다. 해결: write 경로 prefix가 `CompositeBackend` route 키와 정확히 일치하는지 확인한다 [src: introducing-context-hub]. 백엔드 라우팅의 정밀 동작은 Part 3 정본을 따른다.

## Worked Example

블로그의 **LLM wiki** 예제는 "에이전트가 리서치를 축적해 미래 에이전트가 참조"하는 패턴을 보여준다 — Karpathy의 LLM wiki 아이디어에서 출발한 흐름이다 [src: introducing-context-hub]. 에이전트에게 리서치 과제를 주면, 정보를 모으고 정리해 summaries·source notes·terminology·examples·사용 instruction을 담은 폴더를 만들고, 그 폴더를 Context Hub에 저장한다. 그러면 팀원은 리뷰·comment·tag·다른 에이전트 배포를 할 수 있다 [src: introducing-context-hub].

`runner.py`의 모드 흐름은 다음과 같다. (정확한 인자·동작은 예제 코드 기준이며 일반 시그니처는 discovery-only.)

```bash
# init: 위키 초기화 + 첫 Context Hub revision 발행
uv run --project examples/llm-wiki python examples/llm-wiki/runner.py \
  --mode init --repo "ada-lovelace-wiki"

# ingest: source notes를 canonical 위키 페이지로 흡수
uv run --project examples/llm-wiki python examples/llm-wiki/runner.py \
  --mode ingest --repo "ada-lovelace-wiki" \
  --source ./notes/ada.md --source ./notes/speeches/

# query: 유지되는 위키에 grounded 질의
uv run --project examples/llm-wiki python examples/llm-wiki/runner.py \
  --mode query --repo "ada-lovelace-wiki" \
  --question "What did Ada contribute to computing?"

# lint: 유지보수 패스 + 갱신된 revision 발행
uv run --project examples/llm-wiki python examples/llm-wiki/runner.py \
  --mode lint --repo "ada-lovelace-wiki"
```

이 워크플로가 시간이 지나며 만들어내는 산출물 구조는 명확하다 — `/raw/*`는 ingest된 증거를 보관하고, `/wiki/*`는 canonical 지식 베이스가 되며, `/wiki/index.md`는 네비게이션을 위해 최신 상태를 유지하고, `log.md`는 ingest/query/lint 갱신을 시간순으로 추적한다. 그리고 매 실행이 Context Hub에 sync되어 팀원이 리뷰·comment·버전 승격(promote)을 할 수 있다 [src: introducing-context-hub]. 이 패턴은 에이전트가 매 실행마다 백지에서 시작하지 않고, 시간에 따라 개선되는 durable 지식을 가져야 할 때 유용하다 [src: introducing-context-hub].

continual learning로 확장하면, Deep Agents 배포에서 Context Hub 기반 memories를 쓰면서 이슈 보드를 같은 컨텍스트 repo에 직접 연결할 수 있다 — 이슈와 컨텍스트 갱신을 한 곳에 묶는 구조다 [src: introducing-context-hub]. 우리 가게 OS 맥락으로 옮기면: 매장 운영 정책·응대 가이드·예외 처리 규칙을 `agent` repo로 Hub에 두고 `prod` tag로 핀하되, 비개발 운영자가 UI에서 정책을 고치고 comment로 리뷰하며, 런타임 에이전트는 `/memories/`로 누적 학습을 영속하는 그림이 가능하다. 다만 권한·격리 같은 강제는 프롬프트/컨텍스트가 아니라 코드·테스트로 해야 한다는 본 레포 원칙은 변하지 않는다 — Context Hub는 "정책 문서의 버전·협업 홈"이지 권한 강제 메커니즘이 아니다.

마지막으로 생태계 방향: LangChain은 Elastic·MongoDB·Pinecone·Redis와 함께 episodic/semantic/procedural 메모리를 가로질러 저장·읽기·갱신·버전·이동하는 **open memory standard**를 정의 중이며, `AGENTS.md`/Skills를 버전·환경 태깅·이식 가능하게 만드는 공통 spec을 목표로 한다 [src: introducing-context-hub]. 이는 "보고된(reported)" 로드맵·파트너십이며 확정 API가 아니다.

## 근거 (Sources)
- [src: introducing-context-hub]
