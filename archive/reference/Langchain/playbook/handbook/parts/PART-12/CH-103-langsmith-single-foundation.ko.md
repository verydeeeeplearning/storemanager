```json
{
  "id": "HB-103-langsmith-single-foundation",
  "title": "(사례) LangSmith를 관측·평가 단일 기반으로",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-103",
  "topic_tags": [
    "trace_redaction"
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
      "local_path": "reference/Langchain/articles/customers-kensho/article.md",
      "url": "https://www.langchain.com/blog/customers-kensho",
      "title": "customers-kensho",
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
      "local_path": "reference/Langchain/articles/how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith/article.md",
      "url": "https://www.langchain.com/blog/how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith",
      "title": "how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith",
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
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/benchling-max-agency-podcast/article.md",
      "url": "https://www.langchain.com/blog/benchling-max-agency-podcast",
      "title": "benchling-max-agency-podcast",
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

# (사례) LangSmith를 관측·평가 단일 기반으로

프로덕션 에이전트를 운영하는 팀이 가장 먼저 부딪히는 벽은 모델 성능이 아니라 *가시성*이다. 에이전트가 왜 그렇게 행동했는지, 어떤 도구를 어떤 순서로 불렀는지, 비용이 어디서 새는지를 모르면 개선 루프 자체가 돌지 않는다. 이 챕터는 LangSmith를 "트레이싱 + 평가(eval) + 배포 관측"의 **단일 기반(single foundation)**으로 채택한 7개의 보고된 사례를 EVIDENCE로 묶어, 하나의 관측·평가 표면 위에 운영 루프를 세우는 패턴을 정리한다. 이 챕터는 Part 12의 사례 챕터이므로 제품 API를 normative로 다루지 않는다 — 모든 메커니즘/수치는 "보고된 결과(reported)"로만 읽고, 정확한 시그니처는 공식 docs 캐싱이 필요하다(discovery-only).

## 핵심 개념 (Mental Model)

핵심 아이디어는 단순하다. **에이전트의 모든 실행을 단일 트레이스 저장소에 흘려보내면, 그 저장소가 디버깅·평가·운영의 공통 좌표계가 된다.** Madrigal은 트레이싱을 처음 본 순간을 "자극-반응만 보던 상태에서 신경영상(neuroimaging)으로 넘어간 것"에 비유한다 — 그 전에는 인지(cognition) 자체를 관찰할 수 없었다는 것이다 [src: customers-madrigal]. 즉 트레이스는 단순 로그가 아니라 에이전트 내부 사고의 재구성 가능한 기록이다.

이 좌표계 위에서 세 가지 흐름이 합류한다.

1. **관측(Observability) = 디버깅 기반.** 모든 tool call, 검색된 chunk, 에이전트 결정이 세션 ID로 태깅되어 보인다 [src: customers-madrigal]. Moda는 프롬프트/도구를 한 번 바꾸고 쿼리를 돌린 뒤 즉시 트레이스를 열어 "무엇을 왜 했는지" 확인하는 루프로 개발 속도를 올린다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].
2. **평가(Evals) = 회귀 게이트.** 프로덕션 실패 트레이스가 자동으로 데이터셋에 피드백되어, 모든 의미 있는 오류가 새 테스트 케이스가 된다 [src: customers-madrigal]. eval suite가 합성 시나리오가 아니라 실제 실패에서 자라난다는 점이 핵심이다.
3. **배포·운영(Deployment/Monitoring).** 관리형 배포 위에서 실시간 사용 모니터링이 같은 표면에 얹힌다 [src: customers-madrigal].

> 단일 출처 규칙: durable execution/checkpoint의 정본은 CH-11, streaming/DeltaChannel은 CH-12, deep agents 런타임 메커니즘은 Part 3, eval 메커니즘의 정본은 Part 8이다. 이 챕터는 그 메커니즘을 *제품 사례로* 인용할 뿐 normative 정의를 대체하지 않는다.

"단일 기반"이 주는 레버리지는 **자가개선 루프의 폐쇄**다. Rippling은 실패한 프로덕션 트레이스를 끌어와 → 에이전트가 원인을 분석 → 수정안 제안 → eval 재실행 → 회귀가 닫힐 때까지 반복 → 마지막에 사람이 PR을 리뷰/머지하는 반자동 루프를 보고한다. 이게 가능한 이유로 "시스템의 모든 지점에 API가 있기 때문"을 든다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. 같은 패턴이 Harmonic에서도 나타난다 — 변경 → 그래프 실행 → 트레이스 확인 → 트레이스를 다시 코드로 당겨오는 "느슨한 자가개선 루프(loose self-improving loop)"다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph Runtime["에이전트 런타임 (Deep Agents / LangGraph)"]
        ORCH[Orchestrator / Supervisor]
        SA1[Subagent A]
        SA2[Subagent B]
        SAN[Subagent N]
        ORCH --> SA1 & SA2 & SAN
    end

    Runtime -- "모든 step: tool call / retrieval / decision (session_id 태깅)" --> LS

    subgraph LS["LangSmith — 단일 관측·평가 기반"]
        TRACE[Trace Store<br/>nested trace tree]
        DASH[Dashboards<br/>latency p50/p90/p99, cost, error rate]
        EVAL[Eval / Dataset<br/>offline + online]
        ALERT[Alerts → Slack / PagerDuty]
    end

    TRACE --> DASH
    TRACE -- "failing traces" --> EVAL
    EVAL -- "회귀 분석 → 수정 제안" --> AGENT_FIX[Fix agent]
    AGENT_FIX -- "PR" --> HUMAN[Human review / merge]
    HUMAN --> Runtime
    DASH --> ALERT
    EVAL -- "prod 실패 → 새 테스트 케이스" --> EVAL
```

ASCII로 본 자가개선 루프(보고된 패턴 종합):

```
  코드 변경 ──▶ 그래프 실행 ──▶ 트레이스 캡처(LangSmith)
     ▲                                   │
     │                                   ▼
  PR 머지(사람) ◀── 수정안/eval 재실행 ◀── 실패 트레이스 클러스터링
```

## 코드 워크스루 (annotated)

아래는 You.com×LangChain 사례에서 보고된, 트레이스가 "감사 추적(audit trail)"이 되도록 구성한 오케스트레이터 골격이다. 핵심은 **별도 계측 코드 없이** 트레이스 트리가 자동으로 만들어진다는 점이다. 정확한 시그니처는 공식 docs 캐싱이 필요(discovery-only)하며, 여기서는 패턴만 읽는다.

```python
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend
from deepagents.backends.filesystem import FilesystemBackend
from langgraph.checkpoint.memory import MemorySaver

backend = CompositeBackend(
    default=StateBackend(),                                   # 내부 state는 in-memory
    routes={"/": FilesystemBackend(root_dir=reports_dir,      # 파일 쓰기는 디스크로
                                   virtual_mode=True)},
)

agent = create_deep_agent(
    model="fireworks:accounts/fireworks/models/minimax-m2p7",
    tools=[],                                                 # 오케스트레이터는 직접 도구 없음
    system_prompt=system_prompt,                             # 워크플로 조정 로직만
    subagents=[
        landscape_scanner_subagent,                          # 데이터 수집
        anomaly_analyst_subagent,                            # 순수 분석(도구 없음)
        # ... expenditure/sector/country 서브에이전트
    ],
    backend=backend,
    checkpointer=MemorySaver(),
)
```

이 구성에서 워크페이퍼/최종 리포트는 파일시스템 백엔드로 빠지고, 메시지 히스토리에는 남지 않아 context가 비대해지지 않는다. 동시에 모든 서브에이전트의 도구 호출과 오케스트레이터 결정이 nested trace tree로 캡처되어, 최종 리포트의 어떤 주장이든 그것을 만든 정확한 API 호출과 1차 소스 URL까지 역추적된다고 보고된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 각 노드에서 입출력 내용, 토큰 카운트(input/output/cache read/cache creation), 지연, 비용이 기록된다는 것도 같은 출처의 보고다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

서브에이전트는 오케스트레이터의 도구를 상속하지 않고, 각자 LLM·태스크·도구를 명시 구성한다. 아래는 도구를 전혀 갖지 않는 "순수 분석" 서브에이전트의 형태다.

```python
anomaly_analyst_subagent = {
    "name": "anomaly-analyst",
    "description": "landscape 데이터로 평균 계산, 이상치 플래깅, 조사 대상 추천. API 호출 없음.",
    "system_prompt": "/workpapers/landscape_scan.md 를 읽고 평균을 구하라. "
                     "2.0pp 이상 벗어난 국가를 플래그하고, 끝에 JSON 블록으로 "
                     "investigation_targets 를 기록하라.",
    "tools": [],     # 파일시스템만 사용(middleware 제공)
    "model": "fireworks:accounts/fireworks/models/minimax-m2p5",
}
```

이렇게 작업을 작은 단위로 쪼개 context bloat를 줄이고 예측 가능성을 높이는 구성이, 트레이스 상에서 "어느 서브에이전트가 예산을 과하게 썼는가"를 도구 이름 단위로 집계할 수 있게 한다고 보고된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 즉 분할 구조 자체가 관측 가능성을 설계 단계에서 끌어올린다.

## 결정 표 · Use-When / Avoid-When

| 상황 | LangSmith 단일 기반을 Use-When | Avoid-When / 주의 |
|------|------------------------------|------------------|
| 다중 에이전트가 한 시스템을 공유 | 모든 엔지니어가 단일 트레이스 저장소를 공유해 협업/대량 분석 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] | 단일 프롬프트 호출만 있는 toy면 과한 인프라 |
| 규제 산업(FSI/Pharma) 감사 추적 필요 | 트레이스=audit trail, 결론의 도출 근거를 1차 소스까지 역추적 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] | PII/민감정보가 트레이스에 그대로 흐르면 redaction 정책 선행 필요(아래 Failure Modes) |
| 깨끗한 벤치마크가 불가능한 도메인 | eval의 한계를 인정하고 구조화된 트레이스 리뷰로 보완 [src: benchling-max-agency-podcast] | "eval 통과 = 안전"으로 오해하면 위험 |
| 비용/캐시 최적화가 핵심 | 노드별 토큰·비용·cache hit 분석으로 병목 식별 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] | 트레이스만 보고 정식 eval을 영구 미루면 회귀 누수 |
| 소규모 팀의 엔터프라이즈 배포 | 관리형 배포로 인프라 운영 부담 제거, 주 단위 출시 [src: customers-madrigal] | 락인/데이터 거버넌스 검토 없이 채택 |
| 라우팅/검색 품질 측정 | 라우팅 결정·데이터 품질·완결성 다단계 평가 [src: customers-kensho] | 단일 정확도 지표로 federated 시스템을 평가 |

운영 원칙(보고된 사례 공통): 트레이스는 *디버깅의 1차 데이터*이고, eval은 *회귀 게이트*다. Moda는 아직 정식 eval은 로드맵 단계이고 현재는 트레이스를 1차 피드백 루프로 쓴다고 명시한다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] — 즉 트레이스 우선, eval은 점진 도입이라는 현실적 순서를 보여준다.

## Failure Modes & Troubleshooting

- **"보이지만 측정하지 않는다" 함정.** 트레이스는 풍부한데 eval이 없으면 회귀가 조용히 새어 들어온다. Rippling은 이를 막기 위해 *계층화된* eval을 보고한다: 모든 커밋에서 도는 오프라인 mock/fixture eval, 머지 후 풀 샌드박스 통합 eval(보고 기준 300~400 쿼리), 모든 배포를 게이트하는 deploy-blocking eval(약 10개 핵심 시나리오), 그리고 프로덕션 데이터에 대해 하루 여러 번 도는 continuous eval [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. 이 수치는 보고된 결과이며 환경마다 다르다.
- **긴 트레이스 리뷰 피로.** Deep Agents 트레이스는 수십~수백 턴이 되어 패턴 식별이 고통스럽다. Harmonic은 실패 모드를 클러스터링하고 eval/코드 개선을 제안하는 도구(LangSmith Engine 초기 도입)로 시간을 절약했다고 보고한다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].
- **검색 실패의 원인 모호성.** 응답이 틀렸을 때 "인덱스에 없는가 / 쿼리가 못 끌어왔는가 / 신뢰 못 할 소스를 믿었는가"가 구분되지 않는다. Madrigal은 tool call·retrieval·결정을 세션 ID로 태깅해 이 세 가지를 분리해 본다 [src: customers-madrigal].
- **검증 불가 태스크.** 과학 연구처럼 정답이 없는 작업에서는 eval만으로 부족하다. Benchling은 매주 순환하는 "fire chief"가 프로덕션 트레이스 이슈를 플래그하고 주간 운영회의에서 다루는 구조화된 트레이스 리뷰, 그리고 thumbs up/down 외부 신호를 병행한다고 보고한다 [src: benchling-max-agency-podcast].
- **단일 모델 신뢰 과대평가.** Benchling은 같은 태스크를 *서로 다른 provider*의 모델로 교차 실행해, 모델들이 합의하면 데이터 품질 양호, 불일치하면 대개 오류로 본다 — 모델군마다 다른 실수를 한다는 점을 품질 지표로 쓴다 [src: benchling-max-agency-podcast]. 트레이스 단일 기반은 이런 교차검증 신호를 한 곳에서 비교 가능하게 한다.
- **trace redaction(이 챕터 topic_tag) 주의.** 규제 사례에서 트레이스가 감사 추적의 정본이 된다는 것은, 거꾸로 민감정보가 트레이스에 흐를 위험을 뜻한다. 사례 출처들은 redaction의 정확한 메커니즘을 명시하지 않으므로, PII/trace redaction의 normative 처리는 Part 6 정책과 공식 docs 캐싱(discovery-only)으로 확정해야 한다.

## Worked Example

EU 27개국 GDP 거시분석 에이전트는 "단일 기반"이 어떻게 운영 루프 전체를 떠받치는지 가장 선명하게 보여주는 보고 사례다. 오케스트레이터가 write_todos로 6단계 계획(데이터 수집 → 이상치 탐지 → 병렬 분해 → 국가별 fan-out → 교차검증 → 합성)을 세우고, 각 레이어 결과가 다음 레이어로 흐른다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 보고된 한 번의 풀런은 약 45분, 약 20회 API 호출이며, country-investigator는 이상 국가마다 한 인스턴스씩 병렬로 fan-out된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

운영 관점에서 중요한 것은 *결과가 아니라 추적 가능성*이다. 보고에 따르면 최종 리포트의 모든 [[n]] 인용은 그것을 생성한 정확한 you_finance_research 호출과 1차 소스 URL로 역추적되며, 이 audit trail이 MiFID II 기록 의무, DORA의 제3자 ICT 모니터링, EU AI Act(Article 12)의 자동 이벤트 로그 요구를 충족하는 근거로 제시된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 같은 표면에서 평가가 다섯 갈래로 붙는다고 보고된다: 오프라인 실험(LLM/임계값을 바꿔 데이터셋 재실행, 회귀는 빨강·개선은 초록), 커스텀 평가자(모든 인용이 유효 URL로 매핑되는지), 온라인 평가(라이브 트래픽 샘플 스코어링), 어노테이션 큐(리스크 위원회행 리포트의 사람 리뷰가 데이터셋으로 환류), 도구 수준 분석(도구 이름별 성능 집계) [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 그리고 error rate가 15분 창에서 5%를 넘거나 비용/지연이 임계값을 넘으면 Slack/PagerDuty/웹훅으로 알림을 보낸다고 보고된다 — 이 수치들은 모두 reported 값이다.

이 한 사례 안에 챕터의 명제가 응축되어 있다: **트레이스 = 디버깅 데이터 = 감사 추적 = eval 데이터셋의 원천**이 모두 같은 LangSmith 표면 위에 있을 때, "GDP 수치 클릭 → 그 수치를 만든 호출 → 1차 소스"로 내려가는 한 줄짜리 드릴다운이 디버깅·컴플라이언스·평가를 동시에 만족시킨다. Kensho가 federated 시스템에서 "포괄적 트레이싱과 의도적 메타데이터 요구"를 첫 번째 베스트프랙티스로 꼽고, 라우팅·데이터 품질·완결성을 다단계로 평가한 것도 동일한 단일 기반 위에서 작동한다 [src: customers-kensho]. 제품 단계의 ROI는 "패턴을 재사용하고 단일 use case에 그치지 않을 때" 나타나며, 관리형 배포·트레이싱·eval이 한 곳에 있어 모든 새 에이전트가 같은 단단한 기반에서 출발한다는 것이 Madrigal의 결론이다 [src: customers-madrigal].

## 근거 (Sources)
- [src: customers-madrigal]
- [src: customers-kensho]
- [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]
- [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]
- [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]
- [src: benchling-max-agency-podcast]
- [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]
