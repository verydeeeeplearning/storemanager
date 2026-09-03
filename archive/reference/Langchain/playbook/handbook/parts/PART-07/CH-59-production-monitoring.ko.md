```json
{
  "id": "HB-59-production-monitoring",
  "title": "production monitoring: 의사결정 품질·human judgment 스케일",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-07",
  "chapter": "CH-59",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/production-monitoring/article.md",
      "url": "https://www.langchain.com/blog/production-monitoring",
      "title": "production-monitoring",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# production monitoring: 의사결정 품질·human judgment 스케일

전통적인 소프트웨어는 production에 배포하기 전에 무엇이 일어날지 대체로 안다. 사용자는 버튼을 누르고 폼을 채우고 정해진 경로를 밟으며, 테스트 스위트는 코드 경로의 대부분을 덮고, 모니터링은 error rate·latency·DB 쿼리 같은 익숙한 지표를 추적한다. 에이전트는 이 전제를 통째로 무너뜨린다. 입력은 자연어이고 그 공간은 무한하며, LLM은 작은 변화에도 비결정적으로 반응하고, 의사결정은 다단계 reasoning·tool call·retrieval 체인을 거친다 [src: production-monitoring]. 그래서 production 모니터링의 초점이 "시스템이 도는가"에서 "에이전트가 옳은 판단을 했는가"로 이동한다. 이 챕터는 무엇을 관측해야 하는지, human judgment를 어떻게 스케일하는지, 그리고 production trace가 어떻게 지속 개선의 토대가 되는지를 다룬다.

## 핵심 개념 (Mental Model)

에이전트 관측가능성(agent observability)의 출발점은 두 가지 구조적 차이를 인정하는 것이다 [src: production-monitoring].

첫째, **무한 입력 공간(infinite input space)**. 전통 소프트웨어의 환불 흐름은 "주문 내역 → 주문 선택 → 환불 요청 → 폼 작성"으로 경로가 고정돼 enumerate 가능하다. 에이전트에게는 같은 의도가 "신발 환불해줘", "지난주에 산 거 환불 가능?", "받은 게 파손됐는데 어떻게 하죠?", "order #12345 환불"처럼 무수히 다른 표면으로 들어온다. 따라서 실제 사용자가 들어오기 전에는 에이전트가 어떻게 쓰일지 완전히 예측할 수 없다 [src: production-monitoring].

둘째, **LLM의 비강건성(non-robustness)**. probabilistic sampling으로 인한 분산, 그리고 phrasing·context·instruction 순서의 미묘한 변화에 대한 민감성 때문에, 동일 입력이 다른 출력을 내고 dev에서 통과한 프롬프트가 production edge case에서 깨진다 [src: production-monitoring].

이 두 차이에서 **모니터링 대상의 전환**이 따라온다. 전통 APM은 latency·traffic·error·saturation 같은 입출력 "주변"의 시스템 지표를 본다. 에이전트는 입출력 "그 자체"를 봐야 한다 — 완전한 prompt-response 쌍, multi-turn 컨텍스트 그룹핑, 그리고 최종 응답이 아니라 trajectory의 중간 단계까지 [src: production-monitoring]. "POST /api/checkout 200 OK 342ms"로 요약되던 요청이, 이제는 수십 단계로 이뤄진 대화이며 status code로는 "잘 됐는지"를 답할 수 없다.

핵심 긴장은 **human judgment의 스케일 문제**다. 응답이 도움이 됐는지, 의도를 이해했는지, 톤이 적절했는지는 인간 판단이 필요하다. dev에서는 trace를 수동으로 보며 반복하면 되지만, production에서는 하루 수천~수백만 건이다. 리뷰어 1명은 시간당 50~100 trace를 의미있게 평가할 수 있는데, 하루 1,000건이면 매일 10~20시간의 전담 인력이 필요하다 [src: production-monitoring]. 이 챕터의 멘탈 모델은 이 갭을 두 축으로 메우는 것이다: (1) **annotation queue**로 인간 리뷰를 고가치 trace에 집중시켜 효율화하고, (2) **LLM-as-judge online evaluation**으로 인간 판단을 대규모로 근사한다. 어느 하나도 단독으로는 충분치 않으며, 자동 평가 + 주기적 인간 리뷰의 결합이 권장된다 [src: production-monitoring].

eval 메커니즘 자체(데이터셋 설계, judge 보정 방법론)의 정본은 Part 8이며, 이 챕터는 production 표면에서의 "운영적 적용"에 집중한다. PII/trace redaction 정책은 Store OS의 cross-cutting 규약(PLAN_06)을 따른다.

## 아키텍처 다이어그램 (mermaid/ascii)

production trace를 받아 개선으로 되돌리는 폐루프는 다음과 같다 [src: production-monitoring].

```mermaid
flowchart TD
    A[Production traffic<br/>자연어 입력·multi-step trajectory] --> B[Trace capture<br/>prompt-response 쌍 + 중간 단계 + multi-turn]
    B --> C{Routing}
    C -->|sampled 10-20% / filtered| D[Online evaluators<br/>LLM-as-judge: quality·safety·format·topic]
    C -->|negative feedback / high-cost| E[Annotation queue<br/>rubric 기반 인간 리뷰]
    C -->|clustering| F[Insights: 자동 패턴 발견<br/>usage·error mode·edge case]
    D --> G[Dashboards & Alerts<br/>tool-call failure rate·success rate·cost]
    E --> H[Datasets<br/>라벨·정정 누적]
    F --> H
    G -->|threshold 초과| I[Alert: webhook/PagerDuty]
    H --> J[Experiments<br/>fix 비교 검증]
    J --> K[Redeploy]
    K --> D
    K --> A
```

위 사이클의 핵심은 "production traces → annotation queues → datasets → experiments → online evaluations"가 끊김 없이 데이터를 이동시키는 connectivity다 [src: production-monitoring]. 다음 ASCII는 "관측 대상"의 계층 차이를 보여준다.

```
[ 전통 APM 관점 ]            [ 에이전트 관측 관점 ]
시스템 주변 지표            입출력 그 자체 + trajectory
 ├ latency                   ├ prompt-response 쌍 (full context)
 ├ error rate               ├ multi-turn 그룹 (conversation thread)
 ├ throughput               ├ 중간 step (tool call 순서·retrieval)
 └ saturation               ├ tool-call failure rate / run count by tool
                            └ business 지표 (task completion·만족도)
```

## 코드 워크스루 (annotated)

아래는 online evaluator를 production 트래픽에 붙이는 **개념적 골격**이다. 정확한 클래스·함수 시그니처와 CLI 플래그는 공식 docs 캐싱이 필요하다(discovery-only) — 블로그는 패턴 증거이지 normative API가 아니다.

먼저 sampling + filter 라우팅. 모든 trace를 평가하면 비용이 폭증하므로 10~20% 샘플링 또는 필터된 부분집합만 평가로 보낸다는 패턴이 근거다 [src: production-monitoring].

```python
# 개념 의사코드 — 실제 SDK 표면 아님(공식 docs 캐싱 필요)
def route_trace(trace):
    if trace.user_feedback == "negative" or trace.cost > HIGH_COST:
        annotation_queue.enqueue(trace)        # 인간 리뷰: 고가치 trace에 집중
    if sampled(trace, rate=0.15):              # 10-20% 권장 샘플링
        online_eval.submit(trace, evaluators=[
            "coherence", "tone",               # reference-free 품질
            "pii_safety", "policy_compliance", # safety·compliance
            "format_valid", "topic_class",     # 포맷 검증·토픽 분류
        ])
```

샘플링·필터 라우팅, reference-free 품질, safety, format, topic 분류라는 평가 축은 모두 article의 online evaluator 항목에서 직접 가져온 것이다 [src: production-monitoring]. negative feedback·high-cost·특정 시간창을 큐로 보내는 라우팅 기준도 annotation queue 설명과 일치한다 [src: production-monitoring].

다음은 LLM-as-judge evaluator의 형태. 핵심은 off-the-shelf judge가 "우리 앱에서의 good"을 반영하지 못할 수 있어, 인간 라벨에 대해 보정(calibration)된 custom judge가 종종 필요하다는 점이다 [src: production-monitoring].

```python
# judge가 human label과 일치하는지 사전 검증한 뒤에만 대규모로 신뢰
def llm_judge(trace) -> Score:
    rubric = load_rubric(domain="store_ops")   # 우리 use-case의 '좋음' 정의
    verdict = judge_model.evaluate(
        inputs=trace.input, outputs=trace.output,
        steps=trace.trajectory, rubric=rubric,
    )
    return verdict   # aggregate 지표로 집계 → dashboard
```

article은 custom judge가 인간 판단과 일치하는지 보장하기 어렵다는 점, 그리고 라벨에 대해 보정을 검증하는 도구(Align Evals로 보고됨)를 신뢰 전에 둔다는 패턴을 제시한다 [src: production-monitoring]. judge 보정 방법론의 정본 메커니즘은 Part 8(eval)에서 다룬다 — 여기서는 production 라우팅에 끼워 넣는 운영 포인트만 본다.

마지막으로, alert는 threshold 기반으로 webhook/PagerDuty를 트리거하고, aggregate에서 개별 trace로 drill-down 한다는 패턴이다 [src: production-monitoring].

```python
def on_metric_window(metrics):
    if metrics["tool_call_failure_rate"] > THRESHOLD:
        alert(channel="pagerduty", drill_down=metrics.failing_traces)
```

tool-call failure rate·run count by tool 같은 "에이전트가 실제로 의도대로 동작하는지"를 말해주는 지표를 표준 latency/error 너머에서 추적하라는 권고가 근거다 [src: production-monitoring].

## 결정 표 · Use-When / Avoid-When

| 기법 | Use-When | Avoid-When | 근거 |
|------|----------|-----------|------|
| Annotation queue (인간 리뷰) | 새로운 failure mode 이해, evaluator 학습 데이터 구축, 전문가(SME) 도메인 피드백이 필요한 고가치 trace | 포괄적 전수 리뷰 시도, 저지연 동기 피드백이 필요한 경로(리뷰어 시간·개선 사이클 지연 유발) | [src: production-monitoring] |
| Online evaluation (LLM-as-judge) | 수천 trace 규모의 품질·safety·format·topic 자동 평가, 비동기 배치, drift 모니터링 | 동기 사용자 피드백(수 초 지연 추가), 보정 안 된 off-the-shelf judge를 그대로 신뢰 | [src: production-monitoring] |
| Sampling 10–20% | 비용 통제하며 aggregate 품질 추세 확보 | 규제상 전수 검증이 필요한 safety-critical 출력(샘플 외 누락 위험) | [src: production-monitoring] |
| Insights/자동 클러스터링 | "무엇을 찾을지" 미리 모르는 상태에서 usage·error mode·edge case 발견 | 이미 가설이 명확하고 특정 trace만 보면 되는 경우 | [src: production-monitoring] |
| Custom dashboard + alert | task completion·만족도·tool-call failure 등 business-critical 지표 추적 | 순수 인프라 지표(latency/error)만으로 충분한 결정적 시스템 | [src: production-monitoring] |
| 범용 APM(Datadog/New Relic)에 직접 구축 | 기본 latency·error rate만 필요할 때 | full conversation thread 저장·semantic search·dev loop 연결이 필요할 때(상당한 커스텀 개발 필요) | [src: production-monitoring] |

## Failure Modes & Troubleshooting

- **judge가 우리 도메인의 '좋음'을 모름**: off-the-shelf evaluator는 use-case별 good을 반영하지 못한다. 증상은 judge 점수와 인간 리뷰가 어긋나는 것. 대응은 human label에 대해 보정된 custom judge를 만들고, 신뢰 전에 일치도를 검증하는 것이다 [src: production-monitoring]. 보정 방법론 정본은 Part 8.
- **evaluation drift**: production 트래픽이 이동하면 evaluator가 stale 해진다. 증상은 점수가 더는 실제 품질과 상관되지 않음. 대응은 주기적 retuning/replacement와 인간 리뷰 병행 [src: production-monitoring].
- **비용 폭증**: 전수 평가는 inference 비용을 키운다. 대응은 10~20% 샘플링 + 필터 라우팅으로 고가치 trace에 집중 [src: production-monitoring]. 고볼륨 시스템의 모니터링 비용 균형은 미해결 과제로 남는다.
- **latency 오용**: evaluator는 trace당 수 초를 더한다 — 비동기 배치엔 괜찮지만 동기 사용자 피드백 경로에 넣으면 사용자 체감이 깨진다 [src: production-monitoring].
- **annotation queue가 병목**: 전수 리뷰를 시도하면 개선 사이클에 지연이 들어간다. 대응은 negative feedback·high-cost·특정 시간창 등 고가치 subset에만 라우팅 [src: production-monitoring].
- **status code로 성공 판정**: trajectory 중간 단계를 캡처하지 않으면 "200 OK"인데 잘못된 tool을 골랐을 수 있다. 대응은 중간 step·tool 순서·retrieval 가시성 확보, tool-call failure rate 추적 [src: production-monitoring].
- **privacy/compliance**: full prompt-response 쌍 캡처는 민감정보를 품는다. 이는 article이 명시한 미해결 과제이며 [src: production-monitoring], Store OS에서는 PII/trace redaction을 cross-cutting 규약(PLAN_06)으로 강제한다 — judge·dashboard로 흘리기 전에 redaction이 선행돼야 한다.

## Worked Example

"내 가게 매니저"의 사장 지원 에이전트를 가정하자. 사장은 "재고 떨어진 거 발주 넣어줘", "어제 매출 왜 낮았어?", "알바 시급 정산 알려줘"처럼 무한히 다른 표면으로 들어오고, 같은 의도가 매번 다르게 표현된다 — 전형적 infinite input space다 [src: production-monitoring].

1. **Trace capture**: 각 요청을 prompt-response 쌍 + trajectory(어떤 tool을 어떤 순서로 호출했는지, retrieval 결과)로 기록하고, 한 대화의 multi-turn을 그룹핑한다 [src: production-monitoring].
2. **Routing**: 사장이 "👎"를 누른 trace와 발주처럼 비용/위험이 큰 interaction은 annotation queue로, 전체의 15%는 online evaluator로 보낸다 [src: production-monitoring].
3. **Online eval**: judge가 "응답이 사장 의도(발주 vs 조회)를 맞게 분류했는가", "톤이 적절한가", "민감정보(정산 금액·개인정보)를 노출하지 않았는가", "발주 tool을 올바른 순서로 호출했는가"를 채점한다 — quality·safety·format·trajectory 축 [src: production-monitoring].
4. **Insights/clustering**: "사장들이 copilot을 무엇에 가장 많이 쓰나?"를 묻지 않고도 클러스터링이 top usage(발주·정산·매출조회)와 공통 error mode(예: 잘못된 tool 선택)를 표면화한다 [src: production-monitoring].
5. **Dashboard/alert**: 발주 tool의 failure rate가 임계값을 넘으면 PagerDuty alert가 뜨고, aggregate에서 실패 trace로 drill-down 한다 [src: production-monitoring].
6. **폐루프**: 실패 trace를 annotation queue에서 라벨링 → dataset에 추가 → 프롬프트 수정안을 experiment로 비교 → online eval로 production 검증 → redeploy [src: production-monitoring].

결과적으로 PM(사용 패턴), AI 엔지니어(프롬프트·tool 디버깅), SME(정산 정확성), 데이터 사이언티스트(평가 구축)가 같은 trace 데이터를 놓고 협업하게 된다 — 이것이 SRE 중심의 전통 APM과 결정적으로 다른 cross-functional 사용자 구조다 [src: production-monitoring].

## 근거 (Sources)
- [src: production-monitoring]
