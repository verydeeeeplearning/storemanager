```json
{
  "id": "HB-98-supervisor-fanout",
  "title": "(사례) Supervisor + Subagent Fan-Out 아키텍처",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-98",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/customers-kensho/article.md",
      "url": "https://www.langchain.com/blog/customers-kensho",
      "title": "customers-kensho",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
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
      "local_path": "reference/Langchain/articles/how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md",
      "url": "https://www.langchain.com/blog/how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith",
      "title": "how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith",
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
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith/article.md",
      "url": "https://www.langchain.com/blog/lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith",
      "title": "lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) Supervisor + Subagent Fan-Out 아키텍처

> **Part 12 = EVIDENCE 전용.** 이 챕터는 공개된 고객/파트너 사례에서 반복적으로 관찰되는 *아키텍처 패턴*을 정리한다. 인용된 수치·동작은 모두 "보고된(reported) 결과"이며, 정확한 클래스/시그니처/파라미터는 normative API가 아니라 패턴 증거다. 런타임 메커니즘 정본은 Part 3(deep agents 런타임), durable execution/checkpoint 정본은 CH-11, streaming 정본은 CH-12, Skills 정본은 CH-82, eval 메커니즘 정본은 Part 8을 따른다.

여러 도메인에 걸쳐 "검색-추론-종합"을 안정적으로 수행해야 하는 시스템은 결국 같은 모양으로 수렴한다. 들어오는 요청을 분류해 어떤 전문 작업으로 쪼갤지 결정하는 **상위 조정자(supervisor/orchestrator)** 하나, 그리고 각자 한 가지 일만 잘하는 **하위 에이전트(subagent)** 여럿. 이 상위가 일을 펼쳐(fan-out) 동시에 실행시키고, 결과를 다시 모아(reduce) 하나의 일관된 산출물로 합친다. 이 챕터는 Kensho, Madrigal, Rippling, Box, 그리고 Deep Agents 기반 due-diligence/macro-research 쿡북, Lyft까지 — 표면적으로는 다른 산업의 사례들이 어떻게 같은 supervisor + fan-out 골격으로 귀결되는지를 EVIDENCE로 추출한다.

## 핵심 개념 (Mental Model)

기본 멘탈 모델은 **분할-정복(divide-and-conquer)을 에이전트 그래프로 구현한 것**이다. Madrigal은 이를 "하나의 시스템에 지능을 욱여넣는 대신, 지능을 분산시킨 뒤 조정한다 — 인간 뇌가 일하는 방식과 비슷하게"라고 표현한다 [src: customers-madrigal]. 상위 orchestrator는 도메인 세부를 몰라도 된다. 그것은 "어떤 역량이 필요한지, 어떤 에이전트를 돌릴지, 무엇을 병렬로 하고 언제 다시 합칠지"만 결정한다 [src: customers-madrigal].

이 모델에는 세 가지 분리(separation)가 깔려 있다.

1. **라우팅과 실행의 분리.** Kensho의 Grounding은 자연어 파싱 로직을 개별 에이전트에 박아 넣는 대신, router가 쿼리를 전문 Data Retrieval Agent(DRA)로 보낸다. 라우팅 레이어와 검색 레이어를 분리하면 각 데이터 팀이 자기 DRA를 병렬로 소유·운영할 수 있다 [src: customers-kensho]. Lyft도 동일하게 meta agent가 stateful router로서 요청을 분류하고 전문 subagent로 넘긴다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

2. **컨텍스트의 격리.** fan-out의 본질은 각 하위가 *자기 슬라이스만* 보게 하는 것이다. Box는 모든 child가 "격리된 context window"에서 돌고 중간 산출물은 middleware 레이어를 통해 보고된다고 설명한다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. EU macro 쿡북은 각 subagent가 "필요한 컨텍스트만 엄격히 받도록" 설계해 반복 가능하고 신뢰할 수 있는 동작을 얻는다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

3. **map과 reduce의 분리.** 펼치는 단계(map)는 동시에 여러 결과를 만들고, 모으는 단계(reduce)는 그것들을 일관된 답으로 합친다. Kensho는 router 내부의 aggregation 레이어가 "분산된 DRA 응답을 정확성과 맥락을 유지한 채 합치는 map-reduce 문제를 푼다"고 명시한다 [src: customers-kensho].

여기서 fan-out에는 두 가지 변종이 있다. **정적(static) fan-out**은 사전에 정의된 N개의 전문 하위를 동시에 부른다(Box의 "검색·루브릭 조회·종합" 3분기, due-diligence Phase 1의 5개 트랙). **동적(dynamic) fan-out**은 *이전 단계 결과의 개수에 따라* 같은 하위를 여러 인스턴스로 펼친다. due-diligence는 competitive-landscape가 경쟁사 명단을 반환하면 "경쟁사 1개당 competitor-analysis 하위 1개"를 병렬로 띄우며, 이를 "정석적인 Deep Agents fan-out 모양(canonical fan-out shape)"이라 부른다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. macro 쿡북도 country-investigator를 "이상치로 잡힌 국가 1개당 1 인스턴스"로 펼친다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    U[User Query] --> S[Supervisor / Orchestrator]
    S -->|plan: write_todos| P[(Plan / TODO)]
    S -->|static fan-out| A1[Subagent: search]
    S -->|static fan-out| A2[Subagent: retrieve rubric]
    S -->|static fan-out| A3[Subagent: profile / landscape]
    A3 -->|returns N items| S
    S -->|dynamic fan-out: 1 per item| B1[competitor/country #1]
    S -->|dynamic fan-out: 1 per item| B2[competitor/country #2]
    S -->|dynamic fan-out: 1 per item| B3[competitor/country #3]
    A1 -.write workpaper.-> FS[(Shared Filesystem / Backend)]
    A2 -.write.-> FS
    B1 -.write.-> FS
    B2 -.write.-> FS
    B3 -.write.-> FS
    S -->|read all workpapers| X[Cross-reference / contradictions]
    X --> R[Synthesize final report]
    S -. every step .-> T[[LangSmith trace]]
```

ASCII로 본 두 단계 fan-out과 reduce의 시간 축:

```
t0  Supervisor: classify + plan (write_todos)
t1  ── fan-out (map) ─────────────────────────
        [search]   [rubric]   [landscape]      <-- 동시 실행, 격리된 context
t2  landscape → "competitor list: X, Y, Z"
t3  ── dynamic fan-out (1 per item) ──────────
        [analyze X] [analyze Y] [analyze Z]     <-- 동시 실행
t4  ── reduce ────────────────────────────────
        read all workpapers → cross-reference → synthesize
t5  final report (+ citations)
```

Box의 부모/자식 모델은 위 그림에서 supervisor 자신도 동일한 종류의 에이전트라는 점이 특징이다. 부모(Global Agent)가 요청을 받아 의도를 분류하고 *직접 처리할지 vs child를 띄울지*를 정하며, child는 부모에게 "tool"로 노출되어 키워드 검색이든 갓 생성된 하위 위임이든 호출 표면이 동일하다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. macro 쿡북에서는 supervisor가 한 메시지에 여러 task 호출을 실어 보내면 Deep Agents가 그것들을 동시에 돌린다 — 이것이 fan-out의 구체적 트리거다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

## 코드 워크스루 (annotated)

아래는 EU macro-research 쿡북의 골격을 패턴 학습용으로 압축한 것이다. 정확한 시그니처·인자는 공식 docs 캐싱 필요(discovery-only)이며, 여기서는 *구조*만 본다.

먼저 하위 에이전트는 "이름 + 설명 + 전용 system_prompt + 자기에게만 허용된 tools + (선택) 자기 모델"을 가진 선언적 dict로 정의된다. 한 번 정의하면 supervisor가 위임·동시성·실패 격리·결과 집계를 처리한다는 점, 그리고 하위는 orchestrator의 tool을 상속하지 않고 명시적으로만 받는다는 점이 핵심이다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

```python
landscape_scanner_subagent = {
    "name": "landscape-scanner",
    "description": "Retrieve macro data tables for all EU states (Shape A queries).",
    "system_prompt": "You are a macro data specialist... write to /workpapers/landscape_scan.md",
    "tools": [you_finance_research],   # 하위는 자기 tool만 받음 (상속 X)
    "model": "fireworks:...minimax-m2p5",  # 하위는 orchestrator와 다른 모델 가능
}

anomaly_analyst_subagent = {
    "name": "anomaly-analyst",
    "description": "Flag anomalous countries. No external API calls; pure analysis.",
    "system_prompt": "Read landscape_scan.md, compute mean, flag >=2.0pp deviations...",
    "tools": [],   # 파일시스템만 사용 (middleware 제공)
    "model": "fireworks:...minimax-m2p5",
}
```

위 두 하위는 fan-out의 두 얼굴을 보여준다. landscape-scanner는 외부 데이터 tool을 들고 한 번 돌고, anomaly-analyst는 *tool 없이* 앞 단계 workpaper를 읽어 순수 계산만 한다. 하위가 데이터 조회와 해석을 분리하도록 강제하면 각 단계의 비용·예측가능성·추적성이 좋아진다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

다음으로 orchestrator는 하위 목록과 backend를 받아 조립된다. backend가 CompositeBackend로 분기되어 에이전트 내부 상태는 메모리에, 파일 쓰기는 디스크로 가는 점에 주목한다.

```python
backend = CompositeBackend(
    default=StateBackend(),                                  # 메시지/상태는 메모리
    routes={"/": FilesystemBackend(root_dir=reports_dir)},   # 파일은 디스크
)

agent = create_deep_agent(
    model="fireworks:...minimax-m2p7",   # 모델 문자열만 바꾸면 교체 가능
    tools=[],                            # orchestrator 자신은 tool 없이 위임만
    system_prompt=system_prompt,         # 워크플로 조정 로직은 여기에
    subagents=[landscape_scanner_subagent, anomaly_analyst_subagent, ...],
    backend=backend,
    checkpointer=MemorySaver(),
)
```

워크페이퍼를 디스크로 빼는 이유는 메시지 히스토리를 비대하게 만들지 않기 위해서다. 하위들이 워크페이퍼와 최종 보고서를 거기에 쓰고, orchestrator는 종합 단계에서 그것들을 다시 읽는다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 이 "공유 파일시스템 = 협업 메모리" 패턴은 Madrigal에서도 동일하다: 에이전트끼리 정보를 직접 주고받는 대신 모든 것이 공유 레이어를 거치게 해 규모가 커져도 조정이 단순하게 유지된다 [src: customers-madrigal]. (deepagents harness 내부 압축/메모리 정책 상세는 CH-22, 메모리 정책 정본은 Part 5.)

마지막으로 supervisor의 system_prompt 안에 fan-out 절차가 명시적으로 박힌다. due-diligence의 orchestrator 프롬프트는 "Phase 1에서 5개 하위를 동시에, Phase 2에서 competitive-landscape.md를 읽어 경쟁사별로 competitor-analysis 하위를 병렬 dispatch"하라고 단계를 못 박는다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 즉 *몇 개를 펼칠지*는 코드가 아니라 직전 워크페이퍼의 내용이 결정한다.

스트리밍으로 진행을 보려면 subagent 내부 이벤트까지 받도록 옵션을 켜는데, 정확한 파라미터(`subgraphs=True`, `stream_mode` 등)는 보고된 사용 예이며 공식 docs 캐싱 필요(discovery-only)다. streaming 정본은 CH-12다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

## 결정 표 · Use-When / Avoid-When

| 상황 | supervisor + fan-out | 단일 에이전트(평탄한 tool 루프) |
|---|---|---|
| 도메인이 여럿이고 엔티티 이름이 충돌 | **Use** — 도메인별 격리가 모호성 해소(Rippling: 도메인 식별 후 skill 주입) [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] | Avoid — 전체 스키마가 컨텍스트에 안 들어감 |
| 작업이 독립적으로 병렬화 가능 | **Use** — 정확성·범위↑, 지연↓ (Madrigal: 3분기 병렬) [src: customers-madrigal] | Avoid — 순차로 느려짐 |
| 펼칠 개수가 런타임에 결정됨 | **Use (dynamic)** — 항목당 1 인스턴스 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel] | Avoid |
| 질문이 단순해 plan이 불필요 | **Avoid** — Box: 간단하면 부모가 직접 처리, plan 생략 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] | **Use** |
| 비기술 도메인 전문가가 에이전트를 추가 | **Use** — 하위/스킬/프롬프트로 확장(Lyft configurable agent, Madrigal skill) [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith] [src: customers-madrigal] | Avoid |
| 감사/규제 추적이 핵심 | **Use** — 단, 트레이스 의무화(아래) | 둘 다 트레이스 필요 |
| 하위를 미리 다 설계할 수 없는 개방형 작업 | **Use (dynamic spawn)** — Box: 런타임에 child·tool 결정 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] | Avoid |

**Avoid-When 추가 신호:** (1) 초기 Box 아키텍처처럼 하위를 하드코딩(search/QA/compose 전용)하면 간단 작업에도 불필요한 지연이 생긴다 — 재귀적 부모/자식으로 바꾼 뒤 보고된 4배 빠른 출시를 얻었다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. (2) tool을 요청마다 동적으로 골라주려 애쓰는 것보다, 사용처가 늘면 "모델이 어떤 tool을 쓸지 고르는 것"이 정적 라우팅보다 낫다고 Box는 보고한다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].

## Failure Modes & Troubleshooting

- **컨텍스트 폭주(context bloat).** fan-out의 적은 충돌 엔티티가 컨텍스트 윈도를 먹어버리는 것이다. Rippling은 도메인을 먼저 식별해 그 도메인 scoped skill만 주입하고 re-ranker로 공격적으로 가지치기해 컨텍스트 크기를 보고된 100~500배 줄였다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. Box는 대화 히스토리가 170,000 토큰을 넘으면 middleware가 자동 요약해 오버플로를 막는다(보고된 임계값) [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].

- **ID/문자열 환각.** LLM이 긴 영숫자 ID를 받아 적다 환각하는 문제를, Rippling은 REPL이 단계 간 런타임 변수 저장소를 유지하고 에이전트가 원시 문자열 대신 이름 붙은 변수를 참조하게 해 막았다(variable pinning) [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

- **쓰기 작업의 비결정성.** write 경로에서 LLM이 데이터를 직접 조작하면 위험하다. Rippling은 "무엇을 할지(LLM 추론)"와 "어떻게 포맷할지(결정적 코드)"를 분리해 샌드박스 코드 실행으로 정규화하여 감사 가능성을 확보했다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

- **reduce 단계의 모순.** 병렬 하위들이 서로 어긋나는 사실을 반환할 수 있다. due-diligence orchestrator는 모든 워크페이퍼를 읽어 모순과 저신뢰 항목을 찾고, 불일치가 나오면 ad-hoc 조회로 재검증한 뒤 보고서에 양쪽 출처를 명시한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. macro 쿡북도 cross-reference 단계에서 같은 GDP 수치가 여러 워크페이퍼에서 일치하는지 확인하고, 어긋나면 general-purpose 하위에 표적 검증 쿼리를 던진다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

- **예산 분산으로 인한 얇은 답.** 외부 research API에 한 번에 너무 많은 것을 물으면 예산이 쪼개져 질이 떨어진다. macro 쿡북은 "초점 쿼리"는 전체 예산을 받고 "과부하 쿼리"는 얇아진다는 budget model에 맞춰 쿼리를 의도적으로 좁게 던진다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

- **"트레이스 없는 답"이라는 사일런트 실패.** 가장 위험한 실패는 답은 남고 *과정이 사라지는* 것이다. 대부분의 에이전트 실패는 프로덕션에서야 드러나므로, 트레이스가 런 이후 살아남는 유일한 산출물이 된다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. Lyft는 혼란스러운 응답이 들어오면 정확한 트레이스를 꺼내 의도분류·tool실행·최종응답 중 어디가 문제인지 짚어 몇 시간 내 고친다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]. (트레이스/관측 메커니즘은 Part 8, durable replay는 CH-11.)

- **프롬프트 품질 = 진짜 병목.** Lyft의 가장 단단한 교훈: 플랫폼이 아니라 프롬프트 품질이 병목이었다. 범위 밖 정의 누락, 모호한 분기, 막연한 콘텐츠 가이드가 반복 실패를 낳았고, 해법은 5요소 구조화 템플릿 + 머지를 막는 정적/LLM 린트 파이프라인이었다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

## Worked Example

회사 실사(due diligence) 에이전트를 따라가 보자. 한 회사를 받아 여러 차원에서 조사해, 모든 주장에 출처가 달린 구조화 보고서를 내는 것이 목표다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

1. **계획.** orchestrator가 시작과 동시에 write_todos로 4단계 계획을 만든다 — 시스템 프롬프트에만 의존하지 않고 추적 가능한 명시적 산출물로 둔다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

2. **Phase 1 — 정적 fan-out.** corporate-profile, financial-health, litigation-regulatory, news-reputation, competitive-landscape 다섯 하위를 동시에 dispatch한다. 트레이스에는 다섯 task 노드가 병렬로 펼쳐진 모습이 그대로 보인다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

3. **Phase 2 — 동적 fan-out.** competitive-landscape.md를 읽어 경쟁사 3곳을 파싱하고, *경쟁사 1개당* competitor-analysis 하위 1개를 병렬로 띄운다. 각 인스턴스는 자기 격리 컨텍스트에서 돈다 — 이것이 정석적 fan-out 모양이다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

4. **reduce(검토·종합).** orchestrator가 모든 워크페이퍼를 읽어 모순·저신뢰·공백을 찾고, 필요 시 quick_search로 즉석 조회한 뒤, 출처 URL과 신뢰도 라벨, 리스크 플래그가 달린 최종 보고서를 쓴다. 보고된 검증 사례로 Rivian Automotive 전 과정 9콜·약 23분이 제시된다(reported) [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

5. **감사 가능성.** FSI에서 "에이전트가 답을 줬다"는 방어 가능한 통제가 아니다. 트레이스가 기계측 워크페이퍼가 되어, 어떤 소스가 어떤 결론을 뒷받침했고 어떤 신뢰도가 붙었으며 어디서 사람이 검토·오버라이드했는지를 보여준다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

같은 골격을 macro-research에 옮기면 country-investigator가 "이상 국가 1개당 1 인스턴스"로 펼쳐지고, Box에 옮기면 "검색·루브릭·종합" 3분기가 되며, Rippling에 옮기면 read/RAG/action 세 종류 하위가 supervisor 아래 5~7개로 배치된다(보고된 구성) [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. 보고된 공통 효과는 "패턴 재사용으로 새 use case가 수주에서 수시간으로" 줄었다는 것이다(Madrigal/Box/Lyft, reported) [src: customers-madrigal] [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

## 근거 (Sources)
- [src: customers-kensho]
- [src: customers-madrigal]
- [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]
- [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]
- [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]
- [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]
- [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]
