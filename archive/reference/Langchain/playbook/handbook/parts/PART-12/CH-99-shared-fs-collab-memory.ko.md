```json
{
  "id": "HB-99-shared-fs-collab-memory",
  "title": "(사례) 공유 파일시스템을 협업 메모리로(Workpapers)",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-99",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/customers-madrigal/article.md",
      "url": "https://www.langchain.com/blog/customers-madrigal",
      "title": "customers-madrigal",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith/article.md",
      "url": "https://www.langchain.com/blog/how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith",
      "title": "how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents",
      "title": "building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel/article.md",
      "url": "https://www.langchain.com/blog/building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel",
      "title": "building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain/article.md",
      "url": "https://www.langchain.com/blog/financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain",
      "title": "financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) 공유 파일시스템을 협업 메모리로(Workpapers)

멀티-에이전트 시스템에서 가장 어려운 부분은 검색도 추론도 아니다. **조각난 작업 결과를 깨끗하게 다시 합치는 것**이다. 이 챕터는 deep agents의 가상 파일시스템(virtual filesystem)을 "협업 메모리"로 쓰는 패턴을 사례 증거(EVIDENCE) 중심으로 정리한다. 여러 서브에이전트가 같은 파일 공간에 자기가 찾은 것을 쓰고(write) 남이 쓴 것을 읽으면서(read), 메시지를 직접 주고받지 않고도 협업하는 구조다. 회계·감사 실무에서 분석가가 결론을 남기는 **workpaper(작업조서)** 비유가 이 패턴의 정신 모델을 가장 잘 설명한다. 본 챕터는 Part 12 사례 규약에 따라 제품 API를 normative 스펙으로 다루지 않고 "보고된 사례"로만 인용한다.

## 핵심 개념 (Mental Model)

핵심 발상은 단순하다. 에이전트 간 통신을 **메시지 패싱**이 아니라 **공유 스토리지를 경유하는 간접 통신**으로 바꾸는 것이다. Madrigal 사례는 이를 명시적으로 표현한다: 정보를 에이전트 사이에서 직접 전달하는 대신 모든 것이 공유 레이어를 통해 흐르게 하여, 시스템이 커져도 coordination이 단순하게 유지된다 [src: customers-madrigal]. 병렬 시스템은 조각들이 깨끗하게 다시 합쳐질 때만 동작하므로, deep agents에 내장된 파일시스템을 "모든 에이전트가 발견한 것을 쓰고 남이 한 것을 읽는 장소"로 적극 활용했다고 보고한다 [src: customers-madrigal].

이 공유 공간은 세 가지 역할을 동시에 한다. 첫째, **시스템의 메모리**다. 모든 결과가 저장되고 모든 출처가 추적되며 모든 중간 단계가 재사용 가능해진다 [src: customers-madrigal]. 둘째, **에이전트와 UX의 단일 진실 원천(single source of truth)**이다. Harmonic의 설계 규칙은 "사용자가 보는 것은 모델도 발견할 수 있어야 한다"였고, 그렇지 않으면 사용자가 후속 질문을 던지는 순간 에이전트가 맥락의 실타래를 놓친다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 셋째, **감사 가능한 작업조서**다. due diligence 사례에서 workpaper는 메시지 히스토리에 담기엔 비대한 내용을 디스크로 빼내, 에이전트 state가 사라져도 증발하지 않게 persist한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

왜 메시지 패싱이 아니라 파일시스템인가? 두 가지 압력 때문이다. (1) **컨텍스트 윈도 보호**: 서브에이전트는 격리된 컨텍스트에서 돌고, 결과 본문은 파일로 빠져 메시지 히스토리를 부풀리지 않는다. EU 거시경제 사례는 CompositeBackend로 에이전트 내부 state는 in-memory로, 파일 쓰기는 디스크로 라우팅해 비대해질 메시지 히스토리에서 콘텐츠를 떼어낸다고 설명한다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. (2) **재합류(re-join) 단순화**: 오케스트레이터는 N개의 서브에이전트 출력을 일일이 메시지로 받아 파싱하는 대신, 약속된 경로의 workpaper들을 순서대로 읽어 cross-reference한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    U[User Task] --> ORCH[Orchestrator / Parent Agent\nwrite_todos: plan]
    ORCH -- task() fan-out --> A[subagent: corporate-profile]
    ORCH -- task() fan-out --> B[subagent: financial-health]
    ORCH -- task() fan-out --> C[subagent: competitive-landscape]
    A -- write_file --> FS[(Shared Filesystem\n/workpapers/*.md)]
    B -- write_file --> FS
    C -- write_file --> FS
    ORCH -- read competitive-landscape.md --> FS
    ORCH -- task() per competitor --> D[subagent: competitor-analysis x N]
    D -- write_file --> FS
    ORCH -- read every workpaper\ncross-reference --> FS
    ORCH -- write_file --> REP[(final_report.md)]
```

위 흐름의 핵심은 화살표가 에이전트끼리 직접 연결되지 않는다는 점이다. 모든 데이터 의존성은 `(Shared Filesystem)` 노드를 경유한다. due diligence 사례에서 오케스트레이터는 `competitive-landscape.md`를 읽어 경쟁사 명단을 파싱한 뒤, 경쟁사마다 별도 인스턴스를 병렬로 fan-out하는 "정준(canonical) deep agents fan-out" 형태를 취한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

```text
[ Layer 1 ]  landscape-scanner  --> /workpapers/landscape_scan.md
[ Layer 2 ]  anomaly-analyst    --> reads landscape_scan.md
                                 --> /workpapers/anomaly_analysis.md (+JSON block)
[ Layer 3a]  expenditure / sector decomposer (parallel) --> *_decomposition.md
[ Layer 3b]  country-investigator x N (fan-out) --> country_<name>.md
[ X-ref   ]  orchestrator reads ALL --> contradiction check
[ Synth   ]  orchestrator --> /final_report.md ([[n]] unified citations)
```

이 계층형 워크플로는 EU 거시경제 사례의 구조를 ASCII로 옮긴 것이다. 각 레이어의 결과가 다음 레이어의 입력이 되고, 데이터는 항상 약속된 파일 경로를 통해 전달된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

## 코드 워크스루 (annotated)

deep agents에서 공유 파일시스템은 **Backend** 추상으로 주입된다. due diligence 사례는 workpaper와 최종 메모를 디스크에 영속화하기 위해 `FilesystemBackend`를 오케스트레이터에 백엔드로 연결한다. 아래는 사례에서 보고된 형태를 그대로 옮긴 것이다.

```python
from pathlib import Path
from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend

REPORTS_DIR = Path("./reports")
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    tools=[quick_search],
    subagents=[
        corporate_profile_subagent,
        # ... financial_health, litigation, news_reputation,
        competitive_landscape_subagent,
        competitor_analysis_subagent,
    ],
    system_prompt=diligence_instructions,
    backend=FilesystemBackend(root_dir=REPORTS_DIR, virtual_mode=True),
)
```

위 구성에서 서브에이전트들이 `write_file`로 남긴 workpaper가 휘발하지 않고 `./reports/` 아래에 persist한다는 점이 핵심이며, 이는 메모리 비대화 없이 재합류를 가능케 한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 서브에이전트의 시스템 프롬프트에는 "찾은 내용을 어느 파일에 쓰라"는 약속이 박혀 있다 — 예컨대 corporate-profile 서브에이전트는 citations를 포함해 `corporate-profile.md`에 결과를 쓰도록 지시받는다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

EU 거시경제 사례는 한 걸음 더 나아가 **CompositeBackend**로 라우팅을 분리한다. 에이전트 내부 state는 in-memory `StateBackend`로, 루트(`/`) 경로의 파일 쓰기는 디스크의 `FilesystemBackend`로 보낸다.

```python
from deepagents.backends import CompositeBackend, StateBackend
from deepagents.backends.filesystem import FilesystemBackend

backend = CompositeBackend(
    default=StateBackend(),
    routes={"/": FilesystemBackend(root_dir=reports_dir, virtual_mode=True)},
)
```

이 분리 덕분에 서브에이전트가 쓴 workpaper와 최종 보고서는 디스크에 남고, 메시지 히스토리는 가벼워진다. 오케스트레이터는 synthesis 단계에서 이 workpaper들을 다시 읽어들이며 최종 산출물은 `/final_report.md`에 떨어진다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. Backend는 `read_file`, `write_file`, `edit_file`, `ls`, `glob`, `grep`을 각 에이전트에 제공하는 pluggable 인터페이스로 보고되며, 로컬 개발에서는 `FilesystemBackend`, 프로덕션에서는 Redis/Postgres로 라우팅하는 `StoreBackend`로 갈아끼울 수 있다고 한다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 단, 정확한 클래스/파라미터 시그니처(예: `virtual_mode`의 정확한 의미, `routes` 매핑 규칙)는 사례 본문 수준이므로 **공식 docs 캐싱이 필요하다(discovery-only)**.

durable execution/checkpoint의 정본 메커니즘은 CH-11, deep agents 런타임 메커니즘은 Part 3, 파일시스템 backend의 정확한 API 계약은 해당 정본 챕터를 참조한다. 이 챕터는 그 위에서 "파일을 협업 메모리로 쓰는 사용 패턴"만 다룬다.

## 결정 표 · Use-When / Avoid-When

| 상황 | 공유 파일시스템 메모리 | 근거 |
|------|------------------------|------|
| 여러 서브에이전트가 병렬로 일하고 결과를 깨끗이 재합류해야 함 | **Use** — 모든 결과가 공유 레이어로 흘러 coordination이 단순 | [src: customers-madrigal] |
| 사용자가 보는 큰 결과셋(수천 행 검색결과 등)을 모델도 on-demand로 재방문해야 함 | **Use** — 결과를 공유 FS에 쓰고 페이징 도구로 모델이 같은 데이터를 다시 읽음 | [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] |
| 산출물이 출처별 인용·신뢰도를 가진 감사 대상(워크페이퍼) | **Use** — 디스크 persist로 run이 끝나도 증발하지 않음 | [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel] |
| 메시지 히스토리가 비대해져 컨텍스트 오버플로 위험 | **Use** — 콘텐츠를 FS로 빼고 state만 메시지에 유지 | [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] |
| 부모/자식이 중간 산출물을 서로 읽고 행동해야 함 | **Use** — child가 미들웨어 통해 결과를 쓰면 parent/sibling이 읽음 | [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] |
| 단일 노드가 즉답 가능한 단순 질의(검색 한 번) | **Avoid** — parent가 직접 처리, 파일 왕복 불필요 | [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] |
| 권한·격리가 핵심이라 누구나 모든 파일을 읽으면 안 됨 | **주의** — 접근통제는 FS 패턴이 아니라 별도 권한 모델로 강제 | [src: customers-madrigal] |

Box 사례는 단순 질문이면 parent 노드가 plan조차 만들 필요 없이 직접 처리하고, 복잡할 때만 fan-out한다는 점을 분명히 한다 — 즉 모든 작업을 파일 왕복으로 만들 필요는 없다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. Madrigal 사례는 공유 워크스페이스를 쓰면서도 role-based 권한과 데이터 거버넌스 가드레일로 인가된 정보만 접근하게 설계했다고 보고하므로, "공유"가 "무제한 접근"을 뜻하지 않음을 기억해야 한다 [src: customers-madrigal].

## Failure Modes & Troubleshooting

**1) 모델이 사용자가 본 것을 못 봐서 실타래를 놓침.** Harmonic은 검색 결과를 side panel에만 렌더링하고 모델에는 안 보였더니, 사용자가 "왜 저 셋이 상단이죠?"라고 물을 때 모델이 결과셋을 본 적이 없어 답하지 못하는 모드를 보고했다. 해법은 결과를 공유 파일시스템에 쓰고, 모델이 사용자와 같은 데이터를 페이징할 수 있는 도구를 함께 주는 것이다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

**2) 메시지 히스토리 오버플로.** 워크페이퍼 본문을 메시지에 그대로 남기면 컨텍스트가 폭발한다. Box는 대화 히스토리가 170,000 토큰을 넘으면 미들웨어가 자동 요약해 오버플로를 막는다고 보고한다(이는 harness 내부 압축의 한 형태이며 정본은 CH-22 참조) [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. EU 사례는 콘텐츠를 FS로 빼는 라우팅으로 같은 문제를 구조적으로 회피한다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

**3) 트랙 간 모순/저신뢰 결과를 놓침.** 병렬 워크페이퍼가 서로 다른 숫자를 보고할 수 있다. due diligence 오케스트레이터는 모든 워크페이퍼를 읽어 contradiction과 low-confidence를 점검하고, 불일치가 나오면 ad-hoc 검증 질의를 발사한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. EU 사례도 Ireland GDP 수치가 landscape scan·expenditure decomposition·country investigation 간에 일치하는지 cross-reference하고, 어긋나면 general-purpose 서브에이전트로 타깃 검증을 돌린다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

**4) 프로세스가 로그·컨텍스트·벤더 호출 속으로 사라짐.** 최종 메모는 남아도 "그것을 만든 과정"이 재구성 불가능해질 수 있다. 이때 trace가 machine-side workpaper로서 attach point를 복원한다 — 어느 출처가 각 결론에 기여했고, 어떤 신뢰도가 붙었으며, 어디서 human review가 있었는지 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. (관측가능성/eval 메커니즘 정본은 Part 8.)

**5) 정확한 backend 시그니처 추측.** `virtual_mode`, `CompositeBackend.routes`, `StoreBackend`의 정확한 동작을 사례 산문에서 단정하지 말 것. 개념은 위와 같으나 정확한 계약은 공식 docs 캐싱이 필요하다(discovery-only).

## Worked Example

내 가게 매니저(Store OS)에 "월간 운영 리뷰" 에이전트를 붙인다고 하자. 오케스트레이터가 `write_todos`로 계획을 세우고, 매출/재고/리뷰/인건비 4개 서브에이전트를 병렬 fan-out해 각자 `/workpapers/sales.md`, `/workpapers/inventory.md`, `/workpapers/reviews.md`, `/workpapers/labor.md`에 결과와 출처를 쓴다. 이 fan-out과 워크페이퍼 쓰기 형태는 due diligence 사례의 Phase 1 병렬 디스패치 패턴을 그대로 따른 것이다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

다음으로 EU 거시경제 사례의 계층형 의존 구조를 빌려, anomaly 단계를 둔다. `labor.md`와 `sales.md`를 읽는 `anomaly-analyst`가 "매출 대비 인건비가 평균에서 2pp 이상 벗어난 주(week)"를 플래그하고, 그 결과를 JSON 블록과 함께 `/workpapers/anomaly.md`에 쓴다. 오케스트레이터는 그 JSON을 파싱해 deep-dive 대상을 고르고, 주별 `country-investigator`에 대응하는 `week-investigator`를 이상 주마다 fan-out한다 — 이 "한 인스턴스 per 이상치" 패턴이 EU 사례의 country-investigator 팬아웃과 동형이다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

대시보드 측면에서는 Harmonic의 규칙을 적용한다: 점주가 화면에서 보는 "이상 주 목록"을 에이전트도 같은 공유 FS에서 읽을 수 있어야, 점주가 "왜 3주차가 최악이죠?"라고 물을 때 모델이 그 데이터를 재방문해 답할 수 있다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 마지막으로 오케스트레이터가 모든 워크페이퍼를 읽어 모순(예: 매출 워크페이퍼와 인건비 워크페이퍼의 주 정의 불일치)을 점검한 뒤 `/final_report.md`를 통합 인용 번호로 합성한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

단, Store OS는 멀티테넌트이므로 이 공유 FS는 테넌트 경계 안에서만 공유되어야 한다. Madrigal이 공유 워크스페이스에 role-based 권한과 거버넌스 가드레일을 함께 둔 것처럼, "공유"의 범위는 권한 모델로 좁혀야 한다 [src: customers-madrigal]. 본 레포 규약대로 이 격리는 프롬프트가 아니라 코드/테스트(RLS, 권한 매트릭스)로 강제한다.

## 근거 (Sources)
- [src: customers-madrigal] — 공유 워크스페이스를 협업 메모리로 쓰는 정신 모델, 간접 통신, 거버넌스/권한 동반.
- [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] — "사용자가 보는 것은 모델도 발견 가능해야 한다", 큰 결과셋을 공유 FS에 쓰고 페이징으로 재방문.
- [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] — parent/child가 미들웨어 경유로 중간 산출물 공유, 단순 작업은 파일 왕복 생략, 170k 토큰 자동 요약.
- [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel] — FilesystemBackend로 workpaper persist, 정준 fan-out, cross-reference, trace=machine-side workpaper.
- [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] — CompositeBackend 라우팅, 계층형 워크페이퍼 의존, 이상치 per-인스턴스 팬아웃.
