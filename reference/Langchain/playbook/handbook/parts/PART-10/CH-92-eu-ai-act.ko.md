```json
{
  "id": "HB-92-eu-ai-act",
  "title": "EU AI Act 준수 운영 인프라: tracing·evaluators·HITL·data residency",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-10",
  "chapter": "CH-92",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/langsmith-langchain-oss-eu-ai-act/article.md",
      "url": "https://www.langchain.com/blog/langsmith-langchain-oss-eu-ai-act",
      "title": "langsmith-langchain-oss-eu-ai-act",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# EU AI Act 준수 운영 인프라: tracing·evaluators·HITL·data residency

EU AI Act는 AI 시스템을 겨냥한 최초의 포괄 규제이며, high-risk 시스템에 대한 핵심 의무의 발효 기준일은 2026년 8월 2일로 보고된다 [src: langsmith-langchain-oss-eu-ai-act]. 신용평가·의료기기·채용·생체인식·핵심 인프라·법 집행 등 high-risk 범주에서 agent를 운영한다면, 규제는 정책 문서가 아니라 **운영 인프라**를 요구한다. 즉 risk management system을 세우고, agent의 행동을 로깅하고, 출력을 deployer에게 투명하게 만들고, 사람이 개입 가능한 상태를 유지하고, 배포 후 행동을 지속적으로 모니터링해야 한다 [src: langsmith-langchain-oss-eu-ai-act]. 이 챕터는 그 다섯 가지 의무를 **tracing → evaluators → HITL → data residency**라는 네 개의 운영 레이어로 매핑하고, 어떤 메커니즘이 어떤 조문(Article)을 충족시키는지, 그리고 이 핸드북의 다른 챕터들이 정본을 보유한 메커니즘(durable execution=CH-11, streaming=CH-12, eval=Part 8)을 어떻게 규제 증거로 묶어내는지를 설명한다. 이것은 "법무가 아니라 엔지니어링" 관점의 챕터다.

## 핵심 개념 (Mental Model)

EU AI Act를 엔지니어링 문제로 환원하면, 규제는 결국 **"AI 시스템이 무엇을 했는지 사후에 입증 가능한 증거(evidence trail)를 남기고, 사람이 그 흐름에 개입할 수 있어야 한다"**로 압축된다. 규제 텍스트는 추상적이지만, agent 런타임 관점에서는 네 개의 구체적 능력으로 떨어진다 [src: langsmith-langchain-oss-eu-ai-act].

첫째, **execution capture(전체 실행 포착)**. 규제자는 AI 시스템이 취한 행동의 기록을 원하며, multi-step 결정을 내리는 agent에서는 입력·추론·tool call·출력을 포함한 thread 전체를 trace하는 것이 모범 사례다 [src: langsmith-langchain-oss-eu-ai-act]. 이것이 Article 9(생애주기 risk management), Article 12(자동 이벤트 로깅), Article 13(추적가능·해석가능한 결정)의 기술적 토대다 [src: langsmith-langchain-oss-eu-ai-act].

둘째, **continuous measurement(지속 측정)**. 규제는 일회성 테스트가 아니라 production 트래픽에 대한 상시 평가를 요구한다. 편향, 환각, 독성, 정확도, 적대적 입력에 대한 점수가 trace context와 함께 로깅되어 증거 흐름을 구성해야 한다 [src: langsmith-langchain-oss-eu-ai-act].

셋째, **human oversight(인간 감독)**. high-risk 시스템의 중대 결정은 사람이 이의제기·교정할 수 있어야 한다. agent는 사람이 잡아채기 전에 오류를 복리로 증폭시킬 수 있으므로, 감독 메커니즘은 execution graph 자체에 내장되어야 한다 [src: langsmith-langchain-oss-eu-ai-act].

넷째, **data residency(데이터 거주지)**. EU 데이터 거주 요건은 trace 데이터가 관할권을 벗어나지 않도록 배포 토폴로지(EU SaaS / BYOC / self-hosted)를 선택하는 문제로 귀결된다 [src: langsmith-langchain-oss-eu-ai-act].

핵심 멘탈 모델은 이것이다: **이 네 가지는 모두 "잘 운영하는 팀이 이미 하고 있는 실천"이며, 규제는 그 실천에 보존(retention)·증거(evidence)·거주지(residency)라는 제약을 덧씌운 것이다** [src: langsmith-langchain-oss-eu-ai-act]. 따라서 컴플라이언스는 별도 시스템이 아니라 기존 observability/eval/HITL 스택의 설정 문제로 다뤄야 한다.

## 아키텍처 다이어그램 (mermaid/ascii)

조문 의무가 운영 레이어로 흐르는 구조를 표현한다.

```mermaid
flowchart TB
    subgraph Agent["Agent 실행 런타임 (LangGraph)"]
        IN[입력] --> REASON[추론 step]
        REASON --> TOOL[tool call]
        TOOL --> OUT[출력]
        REASON -. interrupt .-> HITL[(HITL 일시정지)]
    end

    subgraph Capture["1) Execution Capture · Art.9/12/13"]
        TRACE[end-to-end trace<br/>inputs·outputs·timestamps·context]
    end

    subgraph Measure["2) Continuous Measurement · Art.10/15/72"]
        EVAL[online evaluators<br/>bias·toxicity·hallucination·injection]
    end

    subgraph Oversight["3) Human Oversight · Art.14"]
        ANNO[annotation queue]
        WH[webhook → PagerDuty]
    end

    subgraph Residency["4) Data Residency · 배포 토폴로지"]
        EUS[EU SaaS]
        BYOC[BYOC / self-hosted<br/>K8s·내부 region]
    end

    OUT --> TRACE
    TOOL --> TRACE
    TRACE --> EVAL
    EVAL -- threshold 초과 --> WH
    HITL --> ANNO
    HITL --> WH
    TRACE --> Residency
    EVAL --> Residency
```

ASCII 보조도(조문 → 능력 crosswalk):

```
Art.9  risk mgmt ──────► online monitoring + custom evaluators + alert thresholds
Art.10 data gov/bias ──► bias·fairness evaluators
Art.12 event logging ──► trace storage (timestamps)
Art.13 transparency ───► full reasoning traces
Art.14 human oversight ► LangGraph HITL + annotation queues + webhooks
Art.15 accuracy/adv ───► correctness + adversarial evaluators
Art.72 post-market ────► online eval + drift detection + dashboards
```

이 crosswalk는 소스의 article crosswalk 표를 직접 옮긴 것이다 [src: langsmith-langchain-oss-eu-ai-act].

## 코드 워크스루 (annotated)

아래는 네 레이어를 하나의 운영 파이프라인으로 묶는 개념적 골격이다. **정확한 클래스/메서드 시그니처·파라미터 이름은 공식 docs 캐싱이 필요(discovery-only)** 하며, 여기서는 소스가 서술한 *메커니즘*만 코드 형태로 구조화한다. durable execution/checkpoint의 정본은 CH-11, online eval 메커니즘 정본은 Part 8을 참조하라.

다음 골격은 agent graph에 interrupt를 1급 노드로 박고, 실행 trace를 포착하며, 임계 초과 시 webhook을 발화시키는 흐름을 보여준다. 소스는 LangGraph의 interrupt primitive가 HITL을 graph의 1급 구성요소로 만들고, 일시정지·상태 검사·상태 수정·재개를 가능하게 한다고 서술한다 [src: langsmith-langchain-oss-eu-ai-act].

```python
# 개념 골격 (시그니처는 discovery-only; 공식 docs 캐싱 필요)
def build_compliant_agent(graph, tracer, evaluators, alert_sink):
    # (a) 모든 LLM/tool/추론 step을 구조화 메타데이터와 함께 포착
    graph.attach(tracer)            # inputs·outputs·timestamps·agent context

    # (b) 중대 결정 노드 앞에서 실행을 멈추는 oversight 게이트
    def approval_node(state):
        # 사람이 state를 검사·수정·재개할 수 있는 지점
        return interrupt(state)     # graph의 1급 일시정지 지점

    graph.add_node("human_review", approval_node)

    # (c) production 트래픽의 표본을 상시 평가
    for ev in evaluators:           # bias·toxicity·hallucination·injection ...
        ev.run_online(sample_filter=ev.filter)
        ev.on_threshold_exceeded(alert_sink.fire)  # PagerDuty / webhook

    return graph
```

위 골격에서 (a)는 Article 12/13의 자동 로깅·해석가능성을, (b)는 Article 14의 개입·재정의·중단을, (c)는 Article 10/15/72의 상시 측정과 임계 알림을 각각 담당한다 [src: langsmith-langchain-oss-eu-ai-act]. 소스는 또한 paused run의 신뢰성을 위해 deployment 런타임이 automatic checkpointing, exactly-once execution, resume-from-exact-point 복구를 제공한다고 명시한다 [src: langsmith-langchain-oss-eu-ai-act]. 이 durable execution 보장은 HITL interrupt가 production에서 데이터를 잃지 않고 정확히 멈춘 지점에서 재개되도록 하는 전제이며, 그 메커니즘의 정본 설명은 CH-11에 있다.

online evaluator의 점수는 단순 모니터링이 아니라 **증거**다. 소스는 각 점수가 full trace context와 함께 로깅되어 evidence trail을 만든다고 강조하므로 [src: langsmith-langchain-oss-eu-ai-act], evaluator 출력은 trace ID에 결박되어 보존 정책을 따라야 한다.

```python
# 평가 결과를 trace에 결박 → evidence trail (필드명은 discovery-only)
score = evaluator.score(trace)
record_evidence(trace_id=trace.id, metric=score.name, value=score.value,
                context=trace.snapshot)   # 감사 시 재구성 가능해야 함
```

trace context 없이 떠도는 점수는 규제 증거로 약하다는 점이 핵심이다 [src: langsmith-langchain-oss-eu-ai-act].

## 결정 표 · Use-When / Avoid-When

| 운영 레이어 | Use-When | Avoid-When (또는 주의) |
|---|---|---|
| Full execution tracing | high-risk 범주에서 multi-step agent를 운영하고 Art.12/13 감사 증거가 필요할 때 [src: langsmith-langchain-oss-eu-ai-act] | non-high-risk·단일 프롬프트 분류기처럼 thread 추론이 없는 경우 풀 trace는 과잉; 다만 PII redaction은 여전히 필요(정본 trace_redaction은 Part 6 cross-ref) |
| Online evaluators (production 표본) | bias·hallucination·toxicity·adversarial을 배포 후 상시 측정해 Art.10/15/72를 충족할 때 [src: langsmith-langchain-oss-eu-ai-act] | offline 골든셋만으로 충분한 저위험 배치 작업; eval 메커니즘 자체의 정본은 Part 8 |
| LangGraph HITL interrupt | 중대·되돌리기 어려운 결정이 있고 사람이 개입·재정의·중단해야 할 때(Art.14) [src: langsmith-langchain-oss-eu-ai-act] | 읽기 전용·저위험 조회처럼 개입이 latency만 늘리는 경우 |
| Annotation queue | production trace를 구조화 리뷰로 라우팅해 "개입이 일어났다"는 감사 증거가 필요할 때 [src: langsmith-langchain-oss-eu-ai-act] | 리뷰어 캐파가 없어 큐가 쌓이기만 하는 경우(아래 Failure Modes) |
| EU SaaS residency | EU 거주 요건을 최소 운영 부담으로 만족하고자 할 때(in-jurisdiction 보관) [src: langsmith-langchain-oss-eu-ai-act] | 전체 스택을 자사 perimeter 안에 둬야 하는 강한 통제 요구 시 → BYOC/self-hosted |
| BYOC / self-hosted | 데이터가 perimeter를 절대 벗어나면 안 되고 K8s/자사 region 통제가 필요할 때 [src: langsmith-langchain-oss-eu-ai-act] | 운영 인력·K8s 역량이 부족할 때(운영 부담 ↑) |

배포 토폴로지 선택은 "필요한 운영 통제 수준"의 함수이며, tradeoff는 전문가와 함께 검토하라고 소스가 권한다 [src: langsmith-langchain-oss-eu-ai-act].

## Failure Modes & Troubleshooting

- **불완전한 trace로 인한 증거 공백.** tool call이나 retrieval step이 trace에서 누락되면 Art.12/13 증거가 끊긴다. 모든 LLM call·tool invocation·추론 step이 timestamp·input·output·context와 함께 포착되는지 검증하라 [src: langsmith-langchain-oss-eu-ai-act]. agent 그래프 일부가 trace 밖에서 실행되면(예: 직접 호출한 외부 API) crosswalk가 깨진다.

- **보존 기간 불일치.** managed cloud에서 base trace는 14일, extended trace는 400일 보존으로 보고된다 [src: langsmith-langchain-oss-eu-ai-act]. 규제가 더 긴 보존을 요구하면 base를 extended로 승격하거나 bulk export로 장기 아카이브해야 한다 [src: langsmith-langchain-oss-eu-ai-act]. "14일이면 충분"이라고 가정했다가 감사 시점에 증거가 만료된 사례가 전형적 실패다.

- **점수가 trace에서 분리됨.** evaluator 점수를 trace context 없이 집계만 하면 evidence trail로서 약하다. 각 점수를 trace ID에 결박해 감사 시 재구성 가능하게 하라 [src: langsmith-langchain-oss-eu-ai-act].

- **HITL이 production에서 상태를 잃음.** durable runtime(checkpointing·exactly-once·resume-from-exact-point) 없이 interrupt를 쓰면, 재시작 시 일시정지된 run이 유실되거나 중복 실행된다 [src: langsmith-langchain-oss-eu-ai-act]. 신뢰성 보장 메커니즘의 정본은 CH-11; 거기서 checkpoint 토폴로지를 확인하라.

- **annotation queue 정체.** 리뷰 큐로 라우팅은 했으나 리뷰어 캐파가 없으면 "사람이 개입 가능"이라는 Art.14 주장이 형식상으로만 성립한다. webhook을 통해 임계 초과·interrupt 이벤트가 적시에 담당자를 호출(PagerDuty 등)하도록 연결하라 [src: langsmith-langchain-oss-eu-ai-act].

- **잘못된 residency 토폴로지 선택.** EU 데이터를 비-EU region에 흘리면 거주 요건 위반이다. EU SaaS는 데이터를 in-jurisdiction에 보관하고, BYOC/self-hosted는 스택 전체가 자사 클러스터/region에서 돌아 데이터가 perimeter를 벗어나지 않는다 [src: langsmith-langchain-oss-eu-ai-act]. 토폴로지 결정은 코드가 아니라 배포 단계에서 강제해야 한다.

> 정직성 플래그: 위 보존 일수(14/400일)와 penalty 상한(€15M 또는 전세계 연매출 3% 중 큰 값)은 **소스가 보고한 수치(reported)** 이며, 정확한 API 시그니처·CLI·구성 파라미터는 공식 docs 캐싱이 필요(discovery-only)하다. artificialintelligenceact.eu / docs.langchain.com 링크는 discovery 전용으로만 다룬다.

## Worked Example

**시나리오**: EU에서 운영하는 채용 스크리닝 agent(recruitment은 high-risk 범주) [src: langsmith-langchain-oss-eu-ai-act]. 이 agent는 지원자 이력을 retrieve하고, 점수를 추론하고, "면접 추천/보류" 결정을 tool로 기록한다. 컴플라이언스 목표는 Art.9·10·12·13·14·15·72를 운영 인프라로 커버하는 것이다.

1. **Tracing 레이어 (Art.9/12/13).** agent의 모든 thread를 end-to-end로 trace한다 — 지원자 입력, retrieval, 점수 추론, "추천" tool call, 출력이 timestamp·context와 함께 포착된다 [src: langsmith-langchain-oss-eu-ai-act]. 이 trace가 "왜 이 지원자가 보류되었나"를 사후 재구성하는 audit trail이 된다.

2. **Evaluator 레이어 (Art.10/15).** online evaluator가 production 표본에 대해 race·gender·age 등 특성 기반 bias·fairness를 상시 채점하고, hallucination·answer relevance로 오도성 출력을 잡고, correctness/plan adherence로 정확도를 측정한다 [src: langsmith-langchain-oss-eu-ai-act]. 각 점수는 해당 trace에 결박되어 증거가 된다.

3. **HITL 레이어 (Art.14).** "보류" 결정 직전 노드에서 interrupt가 발화해 채용 담당자가 state를 검사·수정·재개한다 [src: langsmith-langchain-oss-eu-ai-act]. 일시정지된 run은 durable runtime의 checkpointing 덕에 담당자가 다음 날 처리해도 정확히 멈춘 지점에서 재개된다(정본 CH-11). 결정은 annotation queue로 흘러 구조화 피드백과 "개입이 일어났다"는 증거를 남긴다 [src: langsmith-langchain-oss-eu-ai-act].

4. **알림 (Art.72).** bias evaluator 점수가 임계를 넘으면 webhook이 PagerDuty로 담당자를 호출한다 [src: langsmith-langchain-oss-eu-ai-act]. custom dashboard가 risk score 추세를 추적해 post-market monitoring 증거를 만든다.

5. **Residency.** 지원자 PII가 EU를 벗어나면 안 되므로 EU SaaS 또는 BYOC/self-hosted로 배포해 trace 데이터를 in-jurisdiction에 둔다 [src: langsmith-langchain-oss-eu-ai-act].

결과적으로 7개 조문이 4개 운영 레이어로 매핑되며, 각 레이어는 "잘 운영하는 팀이 이미 하는 실천"의 설정 버전이다 [src: langsmith-langchain-oss-eu-ai-act]. PII redaction 정책의 정본은 Part 6, eval 메커니즘 정본은 Part 8, durable execution 정본은 CH-11에서 보강하라.

## 근거 (Sources)
- [src: langsmith-langchain-oss-eu-ai-act]
