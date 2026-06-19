```json
{
  "id": "HB-21-virtual-filesystem-backends",
  "title": "Virtual Filesystem과 Backends",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-03",
  "chapter": "CH-21",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/context-management-for-deepagents/article.md",
      "url": "https://www.langchain.com/blog/context-management-for-deepagents",
      "title": "context-management-for-deepagents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/deep-agents-0-6/article.md",
      "url": "https://www.langchain.com/blog/deep-agents-0-6",
      "title": "deep-agents-0-6",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/deep-agents-v0-5/article.md",
      "url": "https://www.langchain.com/blog/deep-agents-v0-5",
      "title": "deep-agents-v0-5",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-multi-agent-applications-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/building-multi-agent-applications-with-deep-agents",
      "title": "building-multi-agent-applications-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Virtual Filesystem과 Backends

deep agents가 "긴 작업(long-running task)"을 수행할 수 있는 핵심 메커니즘은, 모델의 working memory와 **물리적 저장소를 분리**하는 가상 파일시스템(virtual filesystem) 추상화다. 에이전트는 `list`/`read`/`write`/`search` 같은 친숙한 파일 연산으로 일하지만, 그 연산이 실제로 어디에 어떻게 저장되는지는 **backend**가 결정한다. 이 챕터는 그 backend 계층 — ephemeral state, 실제 디스크, LangGraph store, 버전 관리되는 Context Hub, 그리고 이들을 경로별로 합성하는 composite — 의 멘탈 모델과 선택 기준을 다룬다. 컨텍스트 압축 정책(언제 오프로드/요약할지)은 CH-22의 영역이고, durable execution/checkpoint 정본은 CH-11이며, streaming은 CH-12다. 여기서는 "파일이 사는 곳"에 집중한다.

## 핵심 개념 (Mental Model)

가상 파일시스템은 두 개의 독립적 관심사를 한 인터페이스 뒤에 숨긴다. 첫째는 **에이전트가 보는 API 표면** — 도구로서의 파일 연산이다. deep agents는 listing, reading, writing뿐 아니라 search, pattern matching, file execution까지 노출하는 filesystem abstraction을 구현한다 [src: context-management-for-deepagents]. 둘째는 **그 연산을 실제 바이트로 변환하는 backend**다. 같은 `read_file` 호출이 backend에 따라 in-memory dict에서 읽을 수도, 로컬 디스크에서 읽을 수도, 원격 LangSmith repo에서 읽을 수도 있다.

이 분리가 중요한 이유는 컨텍스트 관리 때문이다. 에이전트의 working memory(모델 컨텍스트 윈도)는 유한하고, 거기에 모든 중간 산출물을 쌓으면 context rot에 빠진다. 그래서 deep agents는 큰 tool 결과를 파일시스템으로 오프로드하고 컨텍스트에는 파일 경로 참조와 미리보기만 남긴 뒤, 필요할 때 에이전트가 다시 read/search로 회수하게 한다 [src: context-management-for-deepagents]. 즉 파일시스템은 단순 저장소가 아니라 **컨텍스트 윈도의 backing store**다. 이 패턴이 성립하려면 "쓴 것을 나중에 반드시 다시 읽을 수 있다"는 보장이 필요하고, 그 보장의 강도(휘발성/영속성/공유성/버전성)가 곧 backend 선택의 축이다.

backend는 수명(lifetime)과 가시성(visibility)으로 분류하면 깔끔하다. **StateBackend**는 에이전트 state 안에 파일을 두므로 thread-scoped이고 ephemeral하다 — 한 실행/대화 안에서만 살아 있다 [src: building-multi-agent-applications-with-deep-agents]. **FilesystemBackend**는 실제 디스크(`root_dir`)에 매핑되어 프로세스 밖에서도 영속한다 [src: building-multi-agent-applications-with-deep-agents]. **StoreBackend**는 LangGraph store에 얹어 thread 간 공유가 가능하다 [src: building-multi-agent-applications-with-deep-agents]. **ContextHubBackend**는 LangSmith Context Hub를 backing으로 삼아 **버전 관리되는** 파일시스템을 제공한다 — 쓰기가 history·review·environment tagging을 가진 commit으로 떨어진다 [src: deep-agents-0-6]. 그리고 **CompositeBackend**는 경로 prefix별로 서로 다른 backend로 라우팅해, 예컨대 대부분은 thread-scoped로 두되 `/memories/`만 Hub로 보낼 수 있다 [src: deep-agents-0-6].

핵심 통찰은 "한 에이전트에 하나의 backend"가 아니라는 점이다. CompositeBackend 덕분에 **하나의 논리적 파일트리를 여러 물리 저장소로 쪼갤 수 있다**. 작업용 스크래치 파일은 휘발성으로, 학습된 memory/skill/policy는 영속적·버전 관리되는 저장소로 — 같은 에이전트 안에서 경로만 바꿔 분리하는 것이다 [src: deep-agents-0-6].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    subgraph Agent["Deep Agent loop"]
        M[Model context window<br/>working memory]
        T[Filesystem tools<br/>list / read / write / search / exec]
    end
    M -- "tool call" --> T
    T -- "path ref + preview" --> M

    T --> ROUTER{Backend router<br/>CompositeBackend}

    ROUTER -- "default '/'" --> SB[StateBackend<br/>thread-scoped · ephemeral]
    ROUTER -- "'/memories/'" --> CH[ContextHubBackend<br/>versioned · cross-run]
    ROUTER -- "'/repo/'" --> FB[FilesystemBackend<br/>real disk · root_dir]
    ROUTER -- "'/shared/'" --> ST[StoreBackend<br/>LangGraph store · cross-thread]

    SB -. "checkpointed by" .-> CP[(LangGraph checkpointer<br/>DeltaChannel diffs — CH-11)]
    CH -. "commits" .-> HUB[(LangSmith Context Hub repo<br/>history · review · env tags)]
    FB -. "bytes" .-> DISK[(Local filesystem)]
    ST -. "kv" .-> STORE[(LangGraph store)]
```

위 그림에서 모델 컨텍스트(M)는 큰 산출물을 직접 들고 있지 않고, tools(T)를 통해 backend에 맡긴 뒤 **경로 참조 + 미리보기**만 받는다 [src: context-management-for-deepagents]. 라우터(CompositeBackend)는 경로 prefix를 보고 어느 물리 저장소로 보낼지 결정한다 [src: deep-agents-0-6]. StateBackend에 사는 파일과 message history는 LangGraph 런타임이 매 스텝 체크포인트하며, 길어지는 실행에서는 전체 스냅샷 대신 diff만 저장하는 DeltaChannel로 비용을 낮춘다 — 체크포인트 메커니즘 자체는 CH-11이 정본이다 [src: deep-agents-0-6].

## 코드 워크스루 (annotated)

먼저 기본형. backend를 명시하지 않으면 StateBackend가 기본이며, 파일은 thread-scoped state에 산다. skills 같은 파일 자산은 `files` 사양으로 주입할 수 있다.

아래 코드는 StateBackend(기본)에 가상 파일을 주입하는 형태를 보여준다 [src: building-multi-agent-applications-with-deep-agents].

```python
from deepagents import create_deep_agent
from deepagents.middleware.filesystem import FileData

# backend 미지정 -> 기본 StateBackend (thread-scoped, ephemeral)
agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-20250514",
    skills=["/skills/"],
)

result = agent.invoke({
    "messages": [HumanMessage(content="Research the latest Python releases")],
    "files": {  # 가상 파일을 state 파일시스템으로 주입
        "/skills/web-research/SKILL.md": FileData(
            content=skill_content.split("\n"),
            created_at="2024-01-01T00:00:00Z",
            modified_at="2024-01-01T00:00:00Z",
        ),
    },
})
```

실제 디스크에 매핑하려면 FilesystemBackend에 `root_dir`을 준다. skills를 디스크 경로에서 로드하는 예다 [src: building-multi-agent-applications-with-deep-agents].

```python
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend

agent = create_deep_agent(
    model="claude-sonnet-4-5-20250929",
    backend=FilesystemBackend(root_dir="/"),  # 실제 파일시스템에 영속
    skills=[".deepagents/skills"],             # 디스크의 SKILL.md를 progressive disclosure
)
```

전체 파일시스템을 버전 관리되는 원격 저장소로 바꾸려면 ContextHubBackend를 backend로 지정한다. 읽기는 cache에서, 쓰기는 Hub repo로 commit된다 [src: deep-agents-0-6].

```python
from deepagents import create_deep_agent
from deepagents.backends import ContextHubBackend

agent = create_deep_agent(
    model="google_genai:gemini-3.1-pro-preview",
    backend=ContextHubBackend("my-agent"),  # LANGSMITH_API_KEY 필요
)
```

실전에서 더 흔한 형태는 합성이다. 대부분은 ephemeral state로 두되 `/memories/`만 Hub로 라우팅해, 한 실행에서 학습한 것이 다음 실행으로 이어지게 한다 [src: deep-agents-0-6].

```python
from deepagents.backends import CompositeBackend, StateBackend, ContextHubBackend

agent = create_deep_agent(
    model="google_genai:gemini-3.1-pro-preview",
    backend=CompositeBackend(
        default=StateBackend(),                  # 작업 스크래치는 휘발성
        routes={
            "/memories/": ContextHubBackend("my-agent"),  # 학습/메모리만 영속·버전화
        },
    ),
)
```

위 네 형태는 모두 **에이전트가 보는 도구 API는 동일**하다는 점이 핵심이다. multi-modal 확장도 같은 원리로, 에이전트는 그대로 `read_file`을 쓰고 PDF·audio·video 등은 확장자로 타입이 감지되어 적절한 MIME 타입의 native content block으로 모델에 전달된다 — API 변경이 없다 [src: deep-agents-v0-5]. 단, 어떤 modality가 실제로 지원되는지는 모델에 달려 있고 model profile로 프로그램적으로 확인한다 [src: deep-agents-v0-5].

> 정확성 노트: 위 클래스명·인자(`CompositeBackend`, `routes`, `root_dir`, `ContextHubBackend("my-agent")`)는 소스 블로그가 보여준 형태를 그대로 옮긴 것이다. 그 외 메서드 시그니처·conflict 처리·limits의 **정확한 사양은 discovery-only**이며 공식 docs 캐싱이 필요하다(블로그는 패턴 증거이지 normative API가 아니다) [src: deep-agents-0-6].

## 결정 표 · Use-When / Avoid-When

| Backend | Use-When | Avoid-When | 근거 |
| --- | --- | --- | --- |
| `StateBackend` (default) | 한 실행/대화 안에서만 필요한 작업 스크래치·중간 산출물. 오프로드 backing store로 충분 | 실행이 끝나도 남아야 하거나 thread 간 공유가 필요할 때 | thread-scoped·ephemeral [src: building-multi-agent-applications-with-deep-agents] |
| `FilesystemBackend(root_dir=...)` | 실제 코드베이스/디스크 파일을 직접 다뤄야 할 때, 디스크의 SKILL.md 로드 | 멀티테넌트 격리가 중요하거나 디스크 부수효과가 위험할 때 | 실제 파일시스템 매핑 [src: building-multi-agent-applications-with-deep-agents] |
| `StoreBackend` | 여러 thread/세션이 같은 파일을 공유해야 할 때 | 버전 history·review가 필요할 때(commit 모델 아님) | LangGraph store 기반 [src: building-multi-agent-applications-with-deep-agents] |
| `ContextHubBackend` | prompt·skill·memory·policy를 versioned·collaborative하게 두고 run 간 개선 누적 | 빠른 휘발성 스크래치(commit 오버헤드 불필요) | 버전·history·env tagging [src: deep-agents-0-6] |
| `CompositeBackend` | 한 파일트리를 경로별로 휘발성/영속으로 갈라야 할 때(전형: `/memories/`만 Hub) | 단일 저장소로 충분해 라우팅이 복잡도만 더할 때 | 경로 prefix 라우팅 [src: deep-agents-0-6] |

추가 결정축: 파일시스템을 **컨텍스트 압축 backing store로 쓸 것인가**(오프로드 대상) vs **장기 memory home으로 쓸 것인가**(학습 누적). 전자는 StateBackend로 충분하고, 후자는 ContextHub 같은 versioned backend가 적합하다 [src: deep-agents-0-6]. 이 둘을 한 에이전트에서 동시에 원하면 Composite가 정답이다.

## Failure Modes & Troubleshooting

**1) Recoverability 실패 — 오프로드했는데 못 찾는다.** 파일시스템 오프로드는 "나중에 read/search로 회수 가능"을 전제한다. 그 전제가 깨지면 컨텍스트만 줄고 정보는 사라진다. deep agents는 이를 needle-in-the-haystack eval로 강제한다: 초반에 사실을 심고, 요약 이벤트로 active context에서 밀어낸 뒤, 후반에 filesystem search로만 회수 가능하게 만들어 검증한다 [src: context-management-for-deepagents]. 진단: backend가 실제로 쓰기를 영속화했는지, search가 그 경로를 커버하는지부터 본다.

**2) Goal drift — 요약 후 의도 상실.** 가장 음험한 실패는 압축/요약 뒤 에이전트가 사용자 의도를 잃는 것이다(요약 직후 "작업 끝났다" 오판이나 불필요한 재질의로 드러난다). 처방은 요약 프롬프트에 session intent·next steps 필드를 명시적으로 넣고, sample dataset에서 요약을 강제로 자주 트리거해 표면화하는 것이다 [src: context-management-for-deepagents]. (압축 정책 튜닝 정본은 CH-22.)

**3) Composite 라우팅 오인.** `/memories/`만 Hub로 보냈는데 작업 파일을 `/memories/` 밑에 쓰면 의도치 않게 commit이 쌓인다. 반대로 영속 의도 파일을 default(state)에 쓰면 실행 종료와 함께 증발한다. 경로 컨벤션을 명확히 하고, 어떤 prefix가 어디로 가는지 라우팅 표를 단일 출처로 둔다 [src: deep-agents-0-6].

**4) 체크포인트 storage 폭발.** message history와 파일이 모두 state에 살면서 매 스텝 full snapshot을 뜨면 storage가 O(N²)로 자란다. 긴 실행에서 이는 checkpointer(DB) 쓰기 병목과 비용 폭발로 나타난다. 처방은 diff만 저장하는 DeltaChannel로 전환하는 것이다 — 메커니즘 상세·내구성 보장은 CH-11. (보고된 결과: 200턴 코딩 세션에서 5.27 GB → 129 MB로 감소했다고 보고됨, reported) [src: deep-agents-0-6].

**5) Multi-modal 미지원 모델.** 같은 `read_file`로 PDF/audio/video를 읽어도 모델이 그 modality를 받지 못하면 실패한다. 파일 타입 감지는 자동이지만 지원 여부는 모델 profile에 달려 있으니, 주입 전에 profile로 확인한다 [src: deep-agents-v0-5].

**6) Hub 인증/충돌.** ContextHubBackend는 `LANGSMITH_API_KEY`가 없으면 동작하지 않는다. 동시 쓰기 충돌·limits 같은 운영 세부는 블로그가 "conflict handling and limits는 docs 참조"로 미뤘으므로, 정확한 동작은 공식 docs 캐싱이 필요하다(discovery-only) [src: deep-agents-0-6].

## Worked Example

내 가게 매니저처럼 멀티테넌트 운영 OS에서 "월간 매출 리뷰" 에이전트를 만든다고 하자. 한 실행에서 에이전트는 (a) 큰 POS export를 읽어 분석하고, (b) 사장님 선호·과거 결정 같은 **점포별 학습**을 누적해야 한다. (a)는 휘발성으로 충분하지만 (b)는 다음 달 실행에서 살아 있어야 한다.

설계:

```python
from deepagents.backends import CompositeBackend, StateBackend, ContextHubBackend

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    backend=CompositeBackend(
        default=StateBackend(),                       # /work/* 분석 스크래치 = 휘발성
        routes={
            "/memories/": ContextHubBackend("store-os"),  # 점포별 학습 = 버전·영속
        },
    ),
)
```

실행 흐름:

1. 에이전트가 POS export를 도구로 가져온다. 결과가 임계(20,000 tokens)를 넘으면 deep agents가 자동으로 파일시스템(여기선 StateBackend)으로 오프로드하고, 컨텍스트에는 경로 참조와 앞 10줄 미리보기만 남긴다 [src: context-management-for-deepagents]. 모델 컨텍스트는 가벼워진다.
2. 분석 중 필요한 구간은 그 경로를 다시 read/search로 회수한다. raw 데이터는 컨텍스트 밖에 있지만 접근 가능하다 [src: context-management-for-deepagents].
3. 컨텍스트가 더 차오르면 오래된 write/edit tool 인자를 디스크 포인터로 치환하고, 그래도 부족하면 session intent·artifacts·next steps를 담은 구조화 요약으로 history를 압축한다(원본은 파일시스템에 canonical record로 보존) — 정책 정본은 CH-22 [src: context-management-for-deepagents].
4. 작업 말미에 "이 점포는 우천 시 배달 비중이 높다" 같은 학습을 `/memories/store-123/insights.md`에 쓴다. 이 경로는 Hub로 라우팅되므로 history·review·env tag를 가진 commit으로 떨어진다 [src: deep-agents-0-6].
5. 다음 달 실행에서 같은 에이전트가 `/memories/`를 읽어 그 학습을 이어받는다. 한 run의 학습이 다음 run을 개선한다 [src: deep-agents-0-6].

검증은 needle 스타일로 한다: `/memories/`에 특정 사실을 심고, 작업 중 그 사실을 회수해야만 완료되도록 강제해, 오프로드/회수 경로가 실제로 닫혀 있는지 통합 테스트한다 [src: context-management-for-deepagents]. 멀티테넌트 격리(점포 간 `/memories/` 교차 접근 금지)는 프롬프트가 아니라 backend 라우팅·경로 권한으로 강제해야 하며, 이는 본 레포의 권한/격리 계약 영역과 맞물린다(권한은 코드/테스트로 강제). 또한 `/work/`(state)와 `/memories/`(Hub) 라우팅을 혼동하면 위 Failure Mode 3이 그대로 재현되므로 경로 컨벤션을 단일 출처로 둔다 [src: deep-agents-0-6].

## 근거 (Sources)
- [src: context-management-for-deepagents]
- [src: deep-agents-0-6]
- [src: deep-agents-v0-5]
- [src: building-multi-agent-applications-with-deep-agents]
