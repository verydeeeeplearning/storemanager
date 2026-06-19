```json
{
  "id": "HB-60-traces-to-insights",
  "title": "trace를 insight로: clustering(Insights Agent)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-07",
  "chapter": "CH-60",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/from-traces-to-insights-understanding-agent-behavior-at-scale/article.md",
      "url": "https://www.langchain.com/blog/from-traces-to-insights-understanding-agent-behavior-at-scale",
      "title": "from-traces-to-insights-understanding-agent-behavior-at-scale",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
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

# trace를 insight로: clustering(Insights Agent)

프로덕션에 올린 에이전트는 매일 수천 개의 trace를 쏟아낸다. 문제는 그 trace를 사람이 일일이 읽을 수 없다는 데 있다. 전통적인 소프트웨어라면 제품 분석(product analytics) 도구로 클릭·페이지뷰·세션 같은 정형 이벤트를 집계하면 끝나지만, 에이전트는 비정형 자연어 대화 그 자체가 신호다. 이 챕터는 "trace의 산"을 어떻게 자동 군집화(clustering)로 탐색 가능한 패턴으로 바꾸는가를 다룬다 — 즉 미리 무엇을 찾을지 정의하지 않고도 사용 패턴과 실패 모드를 발견하는 패턴 분석 워크플로다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 정확한 제품 API 시그니처는 normative가 아니므로 공식 docs 캐싱이 필요하다(discovery-only). 여기서는 아키텍처 패턴과 의사결정 논리에 집중한다.

## 핵심 개념 (Mental Model)

에이전트가 전통 소프트웨어와 근본적으로 다른 세 가지 성질이 이 챕터의 전제다. 첫째, **비결정성(non-determinism)**: 같은 입력이 매번 다른 경로를 만들 수 있다. 둘째, **prompt sensitivity**: 입력 공간의 작은 변화가 출력의 큰 변화를 부른다. 셋째, **무한 입력 공간(unbounded input space)**: UI가 입력을 구조화하던 시절과 달리 자연어는 경계가 없다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 이 세 성질이 결합하면 결론은 하나다 — 에이전트가 무엇을 할지, 사용자가 어떻게 쓸지는 프로덕션에 가기 전엔 알 수 없다.

따라서 멘탈 모델의 핵심은 **"미리 정의된 질문"과 "탐색적 질문"을 구분**하는 것이다. 온라인 평가(online eval)는 *알고 있는* 질문에 답한다 — "사용자가 좌절했는가", "이 주제 태그가 맞는가" 같은, 평가자를 미리 작성할 수 있는 차원이다. 반면 "사용자가 실제로 내 에이전트를 어떻게 쓰고 있나?", "어떤 실패 패턴이 존재하나?" 같은 *탐색적* 질문은 아직 발견하지 못한 패턴에 대해서는 평가자를 쓸 수 없다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. clustering은 바로 이 빈 칸을 메운다: 무엇을 찾을지 선언하지 않고, 수천 개 대화를 분석해 "의미 있는 군집"을 표면화한다.

전통 제품 분석(Mixpanel, Amplitude 류)은 이산 이벤트를 메트릭으로 집계하고 funnel·cohort·A/B 테스트를 제공한다. 에이전트에서도 이것은 필요하다 — 대부분의 프로덕션 팀이 end-user feedback·latency·tool call을 추적한다. 그러나 이 메트릭들은 *무엇이* 움직였는지만 알려줄 뿐 *왜* 움직였는지는 답하지 못한다. "왜"를 알려면 trace 자체를 분석해야 한다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 즉 메트릭은 필요조건이지 충분조건이 아니다.

clustering 결과물은 평면 리스트가 아니라 **계층(hierarchy)**이다. 최상위 군집 → 더 세분화된 2차 군집 → 개별 run으로 내려가는 트리이며, 사용자는 원하는 깊이에서 줌인/줌아웃하며 탐색한다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 두 번째 소스는 이 패턴 발견을 "수천 개 trace를 관리 가능하고 행동 가능한(actionable) 형태로 만드는" 능력으로 정의하며, 군집을 사용 패턴·오류 모드·엣지 케이스로 묶는다고 본다 [src: production-monitoring].

## 아키텍처 다이어그램 (mermaid/ascii)

clustering은 고립된 기능이 아니라 "프로덕션 → 개선" 루프의 한 단계다. 두 소스가 공통으로 묘사하는 발견-개선 사이클은 아래와 같다.

```mermaid
flowchart TD
    P[프로덕션 trace<br/>비정형 자연어 대화] --> M[전통 메트릭<br/>latency / error / feedback]
    P --> OE[online eval<br/>알고 있는 질문]
    P --> IA[Insights Agent<br/>clustering 탐색적 질문]

    M -->|무엇이 변했나| Q{왜 변했나?}
    OE -->|known dims 점수화| Q
    IA -->|미지의 패턴 발견| Q

    IA --> C1[top-level cluster]
    C1 --> C2[2차 세부 cluster]
    C2 --> R[개별 run]

    Q --> AQ[annotation queue<br/>구조화된 사람 리뷰]
    AQ --> DS[dataset 편입]
    DS --> EXP[experiment: 수정 검증]
    EXP --> OEV[online eval로 프로덕션 검증]
    OEV --> P
```

clustering 내부의 데이터 흐름은 "필터 → 군집 → 속성 집계"의 3단계로 볼 수 있다.

```
[run 풀]
   |  (선택) 필터: thumbs-down, 시간창, cohort, feature 영역
   v
[필터된 run 부분집합]  <-- 온라인 eval / 제품 분석 신호와 결합 가능
   |  clustering 프롬프트: "사용?" | "실패?" | 임의 프롬프트
   v
[계층적 cluster]
   |  on-the-fly 속성 계산 ('user is frustrated' 등)
   v
[cluster별 속성 집계]  --> outlier cluster 즉시 식별
```

위 두 다이어그램의 결합 지점이 중요하다. clustering은 정량 신호(thumbs-down 같은)와 정성 분석(그 thumbs-down 안에 어떤 패턴이 있나)을 한데 묶을 때 가장 강하다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].

## 코드 워크스루 (annotated)

아래는 clustering 워크플로의 **개념적 의사코드**다. 실제 제품의 클래스/메서드 시그니처는 아니며 — 정확한 호출 방식은 공식 docs 캐싱이 필요하다(discovery-only). 패턴의 골격만 보인다.

```python
# 1단계: 분석 대상 run 부분집합을 정의한다.
#    전체가 아니라 정량 신호로 좁히면 정성 분석의 신호대잡음비가 올라간다.
subset = select_runs(
    feedback="thumbs_down",        # 정량 신호로 게이팅
    time_window=("2026-06-12", "2026-06-19"),
)

# 2단계: clustering 목표를 "프롬프트"로 선언한다.
#    prebuilt = usage("어떻게 쓰나") / failure("어떻게 실패하나")
#    또는 도메인 특화 임의 프롬프트(compliance, tone, accuracy ...).
config = insights_config(
    goal_prompt="이 thumbs-down run들의 공통 실패 패턴을 군집화",
    on_the_fly_attributes=["user_is_frustrated", "intent_category"],
)

# 3단계: 군집화를 실행한다. 결과는 평면 리스트가 아니라 계층 트리.
report = run_insights(subset, config)

# 4단계: 계층을 탐색한다 — top → detailed → individual run.
for top in report.top_level_clusters:
    for detail in top.children:
        # cluster별로 속성이 집계되어 outlier를 즉시 식별 가능.
        if detail.aggregates["user_is_frustrated"] > THRESHOLD:
            inspect(detail.representative_runs)
```

흐름을 산문으로 풀면: 먼저 분석 범위를 좁히는 것이 핵심이다. 전체 run에 clustering을 돌릴 수도 있지만, 부정 피드백 같은 정량 신호로 부분집합을 먼저 거르면 탐색적 분석이 훨씬 날카로워진다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 둘째, "무엇을 찾을지"를 프롬프트로 선언한다 — usage/failure prebuilt 또는 도메인 특화 임의 프롬프트다. 셋째, 아직 존재하지 않는 속성(예: 'user is frustrated')도 on-the-fly로 계산해 그 기준으로 필터·군집할 수 있다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 넷째, 군집이 만들어지면 그 안의 trace에 연관된 속성을 집계해 outlier cluster를 빠르게 짚어낸다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].

이 루프가 어떻게 닫히는지는 두 번째 소스가 명시한다: 프로덕션 trace가 실패/엣지 케이스를 드러내고 → annotation queue가 리뷰·라벨링하고 → dataset이 그 예시를 편입하고 → experiment가 수정이 행동을 개선하는지 테스트하고 → online eval이 프로덕션에서 수정을 검증한다 [src: production-monitoring]. clustering은 이 루프의 "발견" 입구에 해당한다. (durable execution/checkpoint 메커니즘은 CH-11, streaming 정본은 CH-12, eval 메커니즘 정본은 Part 8을 참조.)

## 결정 표 · Use-When / Avoid-When

| 상황 | 도구 | Use-When | Avoid-When |
| --- | --- | --- | --- |
| 무엇이 변했는지 빠르게 | 전통 메트릭 (latency/error/feedback) | 대시보드·알림으로 추세·임계 모니터링 | "왜"를 답해야 할 때 — 메트릭만으로는 불충분 [src: from-traces-to-insights-understanding-agent-behavior-at-scale] |
| 알고 있는 질문 점수화 | online eval | frustration·topic tag·success 등 *미리 정의한* 차원 | 아직 발견 못 한 패턴 — 평가자를 쓸 수 없음 [src: from-traces-to-insights-understanding-agent-behavior-at-scale] |
| 탐색적 패턴 발견 | clustering (Insights Agent) | "어떻게 쓰나/어떻게 실패하나"를 *선언 없이* 발견, 수천 trace 규모 | 단일 trace 디버깅 — 군집은 집계용, 개별 근본원인은 trace 분석 |
| 사람 판단이 필요한 품질 | annotation queue | 새 실패 모드 이해, 평가자 학습 데이터 구축, 전문가 도메인 피드백 [src: production-monitoring] | 포괄적 전수 리뷰 — 리뷰어 시간·지연 비용. 고가치 trace에 집중 [src: production-monitoring] |
| 사람 판단을 규모화 | LLM-as-judge online eval | coherence/tone/safety/format/topic을 사람 불가능한 규모로 [src: production-monitoring] | 동기적 사용자 응답 경로 — 지연 추가. 보통 10–20% 샘플링 권장 [src: production-monitoring] |
| 정량+정성 결합 | 필터된 clustering | thumbs-down·cohort·시간창으로 좁힌 뒤 군집 | 신호 없이 전체에 무차별 군집 — 노이즈↑ |

핵심 분기 규칙: **"이미 질문을 알고 있나?"** 안다면 online eval, 모른다면 clustering. 그리고 **"개별 run인가 패턴인가?"** 개별이면 trace 분석/annotation queue, 패턴이면 clustering.

## Failure Modes & Troubleshooting

**1) 메트릭만 보고 "왜"를 추정한다.** latency나 error rate가 움직였다는 신호만으로 원인을 추측하면 헛다리를 짚는다. 메트릭은 *무엇이* 변했는지만 알려준다 — 원인은 trace 군집을 들여다봐야 한다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 처방: outlier cluster의 representative run을 실제로 연다.

**2) 평가자를 미리 짤 수 없는 패턴을 평가자로 잡으려 한다.** 아직 발견하지 못한 실패 모드에 online eval을 들이대면 영원히 못 잡는다. 처방: 먼저 clustering으로 패턴을 *발견*한 뒤, 그 패턴을 online eval로 *정량화*하는 순서를 지킨다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].

**3) LLM 평가자를 검증 없이 신뢰한다.** off-the-shelf 평가자는 *내* 앱의 "좋음"을 반영하지 못할 수 있고, 사람 판단과 일치하는지 보장하기 어렵다. 처방: 커스텀 LLM-as-judge를 사람 라벨에 대해 calibrate한 뒤 규모에서 신뢰한다(Align Evals 패턴) [src: production-monitoring]. 또한 트래픽이 이동하면 평가자 drift가 생기므로 주기적 재튜닝이 필요하다 [src: production-monitoring].

**4) 전수 평가로 비용이 폭발한다.** 모든 trace를 LLM으로 평가하면 추론 비용이 누적된다. 처방: 보통 10–20% 샘플링, 동기 경로엔 async batch [src: production-monitoring].

**5) 전통 APM(Datadog/New Relic 류)으로 다 하려 한다.** 정형 로그·수치 메트릭에 최적화된 도구는 자연어 payload의 저장 규모·semantic search·다중턴 대화 thread 데이터 모델을 감당하기 어렵다 — 상당한 커스텀 개발이 필요하다 [src: production-monitoring]. 처방: 기본 메트릭은 APM, 대화 기반 분석은 전용 표면.

**6) 프라이버시/컴플라이언스 무시.** full prompt-response를 캡처하면서 민감정보를 다루는 것은 미해결 과제로 명시된다 [src: production-monitoring]. 이 핸드북의 trace redaction 토픽(이 챕터 topic_tags)과 직결된다 — 군집 입력에 들어가기 전 redaction이 선행돼야 한다.

## Worked Example

"내 가게 매니저" 류 자영업 운영 에이전트가 하루 1,000건의 사장님 요청을 처리한다고 하자. 둘째 소스의 수치 감각을 빌리면, 사람은 시간당 50–100 trace를 의미 있게 리뷰할 수 있어 1,000건 전수 리뷰엔 매일 10–20시간이 든다 — 비현실적이다 [src: production-monitoring]. 다음 순서로 clustering을 적용한다.

1. **정량 게이팅.** 지난 7일간 thumbs-down이 달린 run만 필터한다. 전수가 아니라 부정 신호로 좁혀 신호대잡음비를 높인다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].
2. **탐색 프롬프트 선언.** "이 부정 피드백 run들의 공통 실패 패턴은?"이라는 failure 모드 프롬프트로 clustering을 돌린다. 동시에 on-the-fly로 'user_is_frustrated'와 'intent_category'를 계산하도록 지정한다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].
3. **계층 탐색.** 최상위 군집에서 "잘못된 tool 선택"이 도드라진다. 둘째 소스가 드는 전형적 실패 — 잘못된 tool selection, retrieval 실패, 사용자 의도 오해 — 와 일치한다 [src: production-monitoring]. 한 단계 내려가면 "재고 조회를 요청했는데 매출 집계 tool을 호출"하는 2차 군집이 보이고, 그 아래 representative run들을 연다.
4. **루프 닫기.** 이 군집의 대표 run들을 annotation queue로 보내 사람이 라벨링하고 [src: production-monitoring], dataset에 편입한 뒤, tool 라우팅 프롬프트 수정안을 experiment로 비교하고, online eval('wrong_tool_selected')을 프로덕션에 켜서 수정이 실제로 비율을 낮추는지 검증한다 [src: production-monitoring].

결과적으로 "에러율이 올랐다"는 모호한 메트릭이 "재고 의도가 매출 tool로 오라우팅되는 패턴"이라는 행동 가능한 가설로 바뀐다. clustering은 가설을 *생성*하고, online eval은 가설을 *정량화*하며, annotation queue는 가설을 *검증*한다 — 이 분업이 핵심이다. (이 사례의 제품 동작 묘사는 normative API가 아니라 보고된 패턴이며, 정확한 설정 방식은 공식 docs 캐싱이 필요하다.)

## 근거 (Sources)
- [src: from-traces-to-insights-understanding-agent-behavior-at-scale]
- [src: production-monitoring]
