```json
{
  "id": "HB-105-migration-roi",
  "title": "(사례) 하드코딩 파이프라인→Deep Agents 마이그레이션과 ROI",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-105",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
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
      "local_path": "reference/Langchain/articles/how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md",
      "url": "https://www.langchain.com/blog/how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith",
      "title": "how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith",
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
      "local_path": "reference/Langchain/articles/how-moda-builds-production-grade-ai-design-agents-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/how-moda-builds-production-grade-ai-design-agents-with-deep-agents",
      "title": "how-moda-builds-production-grade-ai-design-agents-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) 하드코딩 파이프라인→Deep Agents 마이그레이션과 ROI

> 이 장은 Part 12(EVIDENCE 전용)의 사례 챕터다. 여기 등장하는 제품 동작·수치·아키텍처는 **보고된 사례(reported)**일 뿐 normative API가 아니다. 정확한 시그니처·CLI·파라미터는 별도 공식 docs 캐싱이 필요하며, 본문에서 인용하는 모든 load-bearing 주장은 배정된 다섯 개 사례 블로그에서만 끌어온다. deep agents의 런타임 메커니즘 정본은 Part 3, durable execution/checkpoint 정본은 CH-11, Skills 정본은 CH-82, eval 메커니즘 정본은 Part 8을 따른다. 이 장은 "왜·언제 마이그레이션이 ROI를 내는가"의 패턴 증거만 다룬다.

## 핵심 개념 (Mental Model)

하드코딩 파이프라인에서 Deep Agents harness로의 마이그레이션은 "더 똑똑한 모델로 바꾸는 일"이 아니라 **의사결정의 위치를 옮기는 일**이다. 기존 파이프라인은 라우팅·분기·도구 선택 같은 결정을 코드(서브그래프, 정적 라우팅, 전용 서브에이전트)에 박아둔다. 마이그레이션은 그 결정을 런타임의 모델에게 위임하고, 코드는 모델이 안전하게 결정할 수 있는 **도구·관측·격리 표면**만 제공하도록 축소한다.

이 전환을 가장 선명하게 보여주는 진술이 Harmonic의 Scout V2다. V1은 composable subgraph 위에 모든 노드마다 eval을 깔아둔, 유능하지만 구조적으로 경직된 LangGraph 에이전트였고, 워크플로 밖의 의도는 실패했으며 새 기능마다 새 서브그래프가 필요했다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. V2의 설계 철학은 정반대다. 최고 모델에 데이터를 다루는 사려 깊은 도구를 주고 Deep Agents가 어떻게 하는지 본다는 것이며, 단일 frontier 모델 + 두 범주의 도구만으로 V1 멀티그래프의 일부 복잡도만 남았다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

같은 패턴이 Box에서도 반복된다. 초기 아키텍처는 search/QA/compose라는 하드코딩된 전용 서브에이전트를 가졌고 이는 불필요한 latency를 만들었다. 이후 parent/child가 모두 Deep Agent인 재귀 구조로 진화했고, child를 미리 정의하지 않고 런타임에 동적으로 생성하게 되면서 제품팀이 명시적으로 설계하지 않은 작업까지 처리하게 됐다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. 핵심 멘탈 모델은 이것이다: **정적 라우팅 로직보다 모델이 "어떤 도구를 쓸지"를 더 잘 결정한다**는 경험적 발견. Box는 요청마다 도구 부분집합을 동적으로 고르는 대신 parent·child 모두에게 동일한 전체 도구 레지스트리를 노출했고, 유스케이스가 늘수록 모델의 도구 선택이 정적 라우팅보다 나았다고 보고한다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].

ROI는 단발 유스케이스가 아니라 **패턴 재사용**에서 나온다. Madrigal의 표현이 정본이다: 에이전트의 ROI는 단일 유스케이스를 출시할 때가 아니라 패턴을 재사용할 수 있을 때 진짜로 드러난다 [src: customers-madrigal]. 새 유스케이스가 새 인프라를 요구하지 않고, 수 주 걸리던 개발이 수 시간으로 줄며, 후속 배포가 점점 빨라지는 **복리(compounding) 효과**가 ROI의 본체다 [src: customers-madrigal].

## 아키텍처 다이어그램 (mermaid/ascii)

마이그레이션 전후의 의사결정 위치 이동을 한 장으로 본다.

```mermaid
flowchart TB
  subgraph BEFORE["BEFORE: 하드코딩 파이프라인"]
    U1[user query] --> R1{정적 라우팅\n코드에 박힌 분기}
    R1 -->|intent A| SG1[subgraph A + node evals]
    R1 -->|intent B| SG2[subgraph B + node evals]
    R1 -->|미지원 intent| FAIL[실패]
    SG1 --> OUT1[response]
    SG2 --> OUT1
  end

  subgraph AFTER["AFTER: Deep Agents harness"]
    U2[user query] --> P[Parent / Supervisor\nDeep Agent: 의도분류·계획]
    P -->|직접 처리 가능| DIRECT[parent가 바로 도구 호출]
    P -->|복잡| FAN[plan → fan-out]
    FAN --> C1[child: search]
    FAN --> C2[child: retrieve rubric]
    FAN --> C3[child: synthesize]
    C1 --> FS[(shared filesystem /\nmiddleware 채널)]
    C2 --> FS
    C3 --> FS
    FS --> P
    P --> OUT2[response + citations]
  end

  BEFORE -. 마이그레이션 .-> AFTER
```

위 AFTER 구조에서 child는 parent에게 **도구로 표현**되어 호출 표면이 균일하고, child들은 isolated context window로 돌며 결과를 middleware 계층을 통해 보고한다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. shared filesystem이 에이전트 간 협업 메모리이자 조정 채널이라는 점은 Madrigal에서도 동일하다: 정보를 에이전트 간에 직접 전달하지 않고 모두 이 공유 계층을 통해 흐르게 해 조정을 단순하게 유지한다 [src: customers-madrigal].

## 코드 워크스루 (annotated)

아래는 사례들이 묘사한 패턴을 의사코드로 옮긴 것이다. 정확한 클래스/시그니처는 discovery-only이며 공식 docs 캐싱이 필요하다 — 여기서는 **구조적 형태**만 보여준다.

```python
# 의사코드: parent가 child를 "도구"로 보고 런타임에 fan-out 결정
# (정확한 deepagents API 시그니처는 공식 docs 캐싱 필요)

def global_agent(request, tool_registry):
    plan = classify_and_plan(request)        # 의도 분류 → 직접/위임 결정
    if plan.is_simple:
        return run_tools_directly(request, tool_registry)
    # 복잡 작업: child를 동적으로 생성, 각자 isolated context
    children = spawn_children(plan.subtasks)  # child = parent에게 '도구'
    results = run_parallel(children)          # search // rubric 병렬, 이후 synthesize
    return reduce_via_shared_layer(results)   # middleware/filesystem로 취합
```

이 형태의 핵심은 두 가지다. 첫째, parent는 단순 질문이면 계획조차 세우지 않고 바로 처리한다 — Box는 "질문이 매우 단순하면 parent 노드가 그냥 처리하고, 계획을 세울 필요조차 없다"고 말한다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. 둘째, 복잡 작업에서는 한 child가 문서를 검색하고 다른 child가 rubric을 병렬로 가져온 뒤 세 번째가 종합하는 fan-out/reduce가 런타임에 구성된다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].

다음은 context engineering 계층이다. Rippling은 도구를 매번 다 넣지 않고 **도메인 식별 후 skill을 동적 주입**한다.

```python
# 의사코드: 도메인 스코핑된 skill 주입으로 context bloat 억제
def handle(query):
    domain = semantic_layer.identify(query)   # payroll? devices? spend?
    skill = load_skill(domain)                 # 해당 도메인 skill만 주입
    context = rerank_and_prune(skill, query)   # 공격적 re-rank로 context 축소
    return supervisor.run(query, context)
```

Rippling은 middleware로 의미 계층이 관련 도메인을 먼저 식별한 뒤 해당 도메인(payroll, devices, ATS, spend 등)에 스코핑된 skill을 주입하고, re-ranker가 공격적으로 가지치기해 context 크기를 100~500배 줄였다고 보고한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. write 연산은 LLM이 데이터를 직접 조작하지 않고 sandboxed code execution으로 정규화해 "무엇을 할지(LLM 추론)"와 "어떻게 포맷할지(결정적 코드)"를 분리하며, 긴 alphanumeric ID를 외워 읽다 환각하는 문제는 REPL의 런타임 변수 저장소로 named variable을 참조하게 해 해결한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

마지막은 Moda의 triage → skills → main loop 비용 패턴이다.

```python
# 의사코드: 값싼 triage가 포맷 분류 + 고신뢰 skill 선로딩
def design_pipeline(request):
    fmt = triage_haiku(request)        # 빠르고 싼 모델로 출력 포맷 분류
    skills = preload_skills(fmt)       # 고신뢰 skill만 human message로 주입
    # 캐시 분기점: system prompt 뒤 / skills 블록 뒤
    return main_agent.run(request, skills, extra_tools="on_demand")
```

Moda는 모든 요청을 빠르고 저렴한 Haiku triage 노드로 통과시켜 출력 포맷(slide deck/PDF/carousel/logo 등)을 분류하고 관련 skill을 선로딩하며, skill을 human message로 주입하되 system prompt 뒤와 skills 블록 뒤에 prompt caching breakpoint를 두어 system prompt는 고정·캐시 상태로 유지한다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]. 도구는 평상시 12~15개만 context에 두고 추가 ~30개는 `RequestToolActivation`으로 온디맨드 활성화하는데, 추가 도구마다 prefix에 50~300 토큰이 들고 새 도구 로딩이 캐시를 깨므로 대부분 요청이 추가 도구를 안 쓴다는 데이터에 근거해 lean하게 유지하는 쪽이 전체적으로 이긴다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].

## 결정 표 · Use-When / Avoid-When

| 상황 | Use Deep Agents 마이그레이션 | Avoid / 보류 | 근거 |
|------|------------------------------|--------------|------|
| 워크플로 밖 의도가 실패하고 기능마다 새 서브그래프가 필요 | ✅ open-ended 작업을 harness에 위임 | — | Scout V1의 경직성 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] |
| 하드코딩 전용 서브에이전트가 latency를 유발 | ✅ 동적 parent/child로 재구성 | 단순 단일 Q&A만 영구적이면 과설계 | Box 전용 서브에이전트 latency [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] |
| 도메인 다수·엔티티 이름 충돌하는 거대 온톨로지 | ✅ 도메인 스코핑 skill 주입 + 공격적 re-rank | 스키마 청크를 통째로 prompt에 넣기 | Rippling 컨텍스트 엔지니어링 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] |
| 같은 해결 패턴을 여러 유스케이스에 재사용해야 함 | ✅ skill 모듈로 추가, orchestrator는 불변 | 유스케이스마다 새 인프라 구축 | Madrigal 패턴 재사용 ROI [src: customers-madrigal] |
| 좌표·수치 기반 표현을 LLM이 다뤄야 함 | ✅ 추론 가능한 추상 표현/DSL 도입 | raw scene graph/XY 좌표 그대로 노출 | Moda DSL [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] |
| 멀티 LLM 공급자 선택권을 보존해야 함 | ✅ 모델 추상화 계층으로 provider-agnostic | 단일 모델에 강결합 | Box 모델 불가지론 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] |
| write 연산의 감사·신뢰성이 중요 | ✅ sandboxed code execution으로 정규화 분리 | LLM이 데이터 직접 조작 | Rippling code execution [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] |

orchestrator는 모든 도메인의 세부를 알 필요 없이 해결책을 라우팅만 하면 되며, 새 유스케이스는 orchestrator 복잡도를 키우지 않고 skill 형태의 새 워크플로를 추가해 성장시킨다는 분리 원칙이 Use-When의 공통분모다 [src: customers-madrigal].

## Failure Modes & Troubleshooting

마이그레이션이 흔히 부딪히는 실패 양상과 사례가 제시한 완화책이다.

- **Context overflow / bloat.** 대화 누적이나 거대 스키마로 context window가 터진다. Box는 대화 이력이 170,000 토큰을 넘으면 middleware가 자동 요약해 에이전트 로직 변경 없이 overflow를 막는다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. Rippling은 충돌 엔티티가 많아 일부만 넣어도 고객이 기대하는 시간 내 context window에 안 맞는다며 도메인 스코핑으로 100~500배 축소한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. (정본 메모리 정책은 Part 5, harness 내부 압축은 CH-22.)
- **에이전트가 사용자가 본 것을 못 본다.** Scout는 검색 결과를 side panel에만 렌더하면 "왜 저 셋이 상위냐"는 후속 질문에 모델이 답하지 못했다 — 모델이 결과 집합을 본 적이 없기 때문이다. 해결책은 결과를 shared filesystem에 써서 모델이 온디맨드로 읽고 같은 데이터를 페이지네이션하게 한 것이며, 설계 규칙은 "사용자가 보는 것은 모델도 발견할 수 있어야 한다"였다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].
- **긴 ID 환각.** LLM이 긴 alphanumeric ID를 받아 적다 환각한다. Rippling은 REPL 변수 저장소로 named variable을 참조하게 해 원시 엔티티 문자열을 도구 호출 간에 넘기지 않는다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].
- **캐시 깨짐으로 비용/지연 폭증.** 동적 skill·도구 로딩은 prompt caching을 깬다. Moda는 cache hit 분석을 LangSmith로 상시 관찰하고, 캐시 분기점을 system prompt·skills 블록 뒤에 고정해 캐시가 어디서 깨지는지 빠르게 드러낸다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]. Box는 multi-turn에 caching을 주입해 이력 누적에 따른 비용·지연을 줄인다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].
- **긴 trace에서 회귀 원인 못 찾음.** Deep Agents trace는 수십~수백 turn이 되어 패턴 리뷰가 지난하다. Harmonic은 LangSmith Engine이 failure mode를 식별·클러스터링하고 eval·코드 변경을 제안해 디깅 시간을 줄였다고 보고한다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. Rippling은 실패 production trace를 끌어와 에이전트가 원인 분석·수정 제안·eval 재실행을 반복하고 사람이 PR을 검토·머지하는 self-healing 루프를 돌린다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. (eval 메커니즘 정본은 Part 8.)

troubleshooting의 메타 원칙은 Rippling의 조언이다: LLM이 이미 익숙한 시스템을 만들고, code execution·SQL 작성을 허용하며, 세부를 LLM에게 숨기지 말고, 촘촘한 self-debugging 루프를 가질 것 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

## Worked Example

가상의 시나리오로 마이그레이션 ROI 계산을 따라간다. 한 팀이 "계약서 분석" 단일 유스케이스를 하드코딩 파이프라인(전용 search/QA/compose 서브에이전트)으로 운영 중이다. Box의 보고에 따르면 하드코딩 전용 서브에이전트를 가진 첫 아키텍처는 개발·출시에 약 3개월이 걸렸고, 뒤이은 재귀 parent/child 아키텍처는 4배 빠르게 출시됐다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].

1. **재구성(once).** 전용 서브에이전트를 parent/child Deep Agent로 바꾸고, child를 도구로 표현해 호출 표면을 균일화한다. "10년치 계약 중 임계값 초과분을 risk rubric으로 평가"는 parent가 계획을 세워 한 child가 문서를 검색, 다른 child가 rubric을 병렬 취득, 세 번째가 종합하는 fan-out으로 런타임에 구성된다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].
2. **두 번째 유스케이스(reuse).** "바이오 연구 종합" 요청이 들어와도 새 서브그래프를 짜지 않는다. Scout가 보고한 대로 shared filesystem 설계 덕에 유스케이스마다 고유 워크플로를 만들 필요가 없다는 것이 큰 unlock이다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. Madrigal식으로는 새 "사고 방식"을 skill로 정의하면 끝이며, 주마다 걸리던 개발이 시간 단위로 줄어든다 [src: customers-madrigal].
3. **ROI 신호 측정.** Harmonic은 Scout를 V2로 전환한 뒤 1주→4주 retention이 V1 대비 4배로, 평균 세션 길이가 10배로 뛰었다고 보고한다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. Rippling은 동일 접근으로 전 제품에 AI를 약 6개월 만에 출시했고 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith], Madrigal·Box·Madrigal은 프로토타입→엔터프라이즈 사용을 "수개월이 아니라 수 주"로 압축했다고 일관되게 보고한다 [src: customers-madrigal].

이 예시의 교훈: 마이그레이션의 1회성 재구성 비용은 두 번째·세 번째 유스케이스부터 회수되고, 패턴이 재사용될수록 후속 배포가 점점 빨라지는 복리 효과로 ROI가 누적된다 [src: customers-madrigal]. 단, 위 4x/10x/3개월/100~500x 같은 수치는 모두 벤더가 보고한 결과(reported)이며 환경·워크로드에 좌우된다.

## 근거 (Sources)
- [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]
- [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]
- [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]
- [src: customers-madrigal]
- [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]
