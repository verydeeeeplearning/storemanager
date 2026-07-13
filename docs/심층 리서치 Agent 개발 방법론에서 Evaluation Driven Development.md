# 심층 리서치 Agent 개발 방법론에서 Evaluation Driven Development

## Executive Summary

Evaluation Driven Development는 LLM 애플리케이션과 에이전트를 “먼저 만들고 나중에 감으로 고치는” 방식이 아니라, **성공 기준을 먼저 정의하고, 그 기준을 지속적으로 측정하며, 그 측정 결과로 설계와 운영을 되돌려 개선하는 개발 방법론**이다. Google의 web.dev는 이를 AI의 불확실성에 맞게 재구성된 TDD로 설명하고, OpenAI·Anthropic·LangChain은 공통적으로 성공 기준 정의, 데이터셋 구성, 메트릭 설계, 오프라인·온라인 평가, CI/CD 게이팅, 프로덕션 피드백 루프를 핵심 실천으로 제시한다. 최근 CSIRO/Data61의 연구는 이 관행을 더 엄밀하게 정식화하여, EDD를 LLM 에이전트의 전 수명주기에 평가를 구조적으로 내장하는 **프로세스 모델과 참조 아키텍처**로 제안했다. citeturn10view0turn10view1turn9view3turn31view3turn35view4turn12view2

실무적으로 EDD의 핵심은 세 가지다. 첫째, **평가를 제품 요구사항의 일부로 취급**한다. 둘째, **최종 결과뿐 아니라 도구 선택·검색 품질·중간 추론 산출물·지연 시간·비용·안전성까지 다층적으로 측정**한다. 셋째, **프로덕션 실패를 다시 평가 데이터셋으로 환류**시켜 동일한 실패가 재발하지 않게 한다. 다만 EDD는 “평가가 있으면 곧 품질이 보장된다”는 뜻이 아니다. NIST는 평가 목적, 벤치마크 선택, 실행, 결과 해석과 보고의 재현성을 강조하며, OpenAI와 Anthropic은 LLM-as-a-judge를 인간 검증 없이 과신하지 말라고 권고한다. 따라서 EDD는 단순한 툴 체계가 아니라, **측정 가능한 품질 정의 + 실험 설계 + 관측 가능성 + 인간 감독**이 결합된 운영 체계로 이해하는 것이 정확하다. 본 보고서는 이를 바탕으로 정의, 역사, 메트릭, 프로토콜, 사례, 도구, 구현 가이드, 템플릿, 윤리·안전, 로드맵까지 실무자가 바로 적용할 수 있는 수준으로 정리한다. 필요 시 본 보고서를 바탕으로 **요약 슬라이드 5장**과 **실행 체크리스트 별도본**을 추가로 구성할 수 있다. citeturn13view0turn31view1turn9view5turn33view0turn35view2

## 정의와 개념적 프레임워크

EDD는 아직 하나의 국제 표준으로 고정된 용어라기보다, 2024~2026년 사이 실무와 연구에서 빠르게 수렴한 **평가 중심 AI 개발 패턴**이다. web.dev는 EDD를 “프롬프트의 간결성과 효과성의 균형을 체계적으로 모니터링하고 최적화하는 반복 가능하고 검증 가능한 과정”으로 설명한다. LangChain은 이를 LLM 신뢰성 향상을 위한 반복 루프로, Red Hat은 확률적 시스템을 위한 TDD의 진화형으로 묘사한다. CSIRO의 연구는 한 걸음 더 나아가, EDD를 오프라인·온라인 평가, 피드백 루프, 구조적 적응 메커니즘을 갖춘 LLM 에이전트 개발·운영 모델로 정식화했다. 이 점에서 EDD는 단순한 “평가 많이 하기”가 아니라, **평가가 설계 의사결정과 운영 의사결정의 선행 조건이 되는 개발 철학**이다. citeturn10view0turn20view2turn25view4turn11view3

개념적으로 EDD는 다섯 층으로 이해하는 것이 가장 실용적이다. 첫째는 **성공 기준 층**으로, 무엇을 “좋다”고 볼 것인지 명시한다. Anthropic은 성공 기준이 구체적이고, 측정 가능하며, 달성 가능하고, 목적 적합적이어야 한다고 권고한다. 둘째는 **평가 대상 층**으로, 단순한 최종 응답뿐 아니라 검색, 도구 선택, 인자 추출, 중간 계획, 안전 필터 통과 여부, 비용과 지연까지 분해한다. OpenAI는 단일 호출, 워크플로, 단일 에이전트, 멀티에이전트 구조별로 평가 포인트가 달라진다고 설명한다. 셋째는 **평가자 층**으로, 코드 기반 검사·LLM grader·인간 전문가 검토를 조합한다. 넷째는 **운영 층**으로, CI/CD·추적·로그·알림·실패 사례 축적을 포함한다. 다섯째는 **개선 층**으로, 평가 결과에 따라 프롬프트, 검색 전략, 모델 선택, 도구 구성, 파인튜닝 여부를 바꾼다. citeturn31view3turn9view1turn10view4turn10view5turn24view1

EDD가 기존 TDD와 결정적으로 다른 이유는 출력이 비결정적이라는 데 있다. web.dev와 OpenAI는 AI 출력이 동일 입력에 대해서도 달라질 수 있으므로 전통적 단위 테스트만으로는 충분하지 않다고 지적한다. CSIRO는 LLM 에이전트가 맥락에 따라 여러 “정답 가능 경로”를 가질 수 있고, 배포 후에도 사용자 피드백·환경 변화·외부 지식 갱신에 따라 성능과 실패 양상이 달라진다고 본다. 따라서 EDD의 단위는 “고정된 정답 1개”보다 **허용 가능한 품질 영역과 임계값**에 가깝다. citeturn10view1turn7view1turn10view9

아래 다이어그램은 실무형 EDD 아키텍처를 단순화한 것이다. 이는 web.dev의 버전관리·자동 배치 평가·CI/CD·프로덕션 로깅·피드백 수집 권고와 LangSmith의 오프라인·온라인 평가 루프, CSIRO의 참조 아키텍처를 통합한 것이다. citeturn10view5turn10view6turn35view4turn12view2

```mermaid
flowchart TD
    A[제품 요구사항과 도메인 목표] --> B[성공 기준과 위험 우선순위 정의]
    B --> C[평가 데이터셋 구성]
    C --> D[오프라인 평가]
    D --> E[CI/CD 품질 게이트]
    E -->|통과| F[배포]
    E -->|실패| G[프롬프트·모델·검색·도구 수정]
    G --> C

    F --> H[프로덕션 추적·로그·모니터링]
    H --> I[온라인 평가]
    I --> J[실패 사례·이상 패턴 추출]
    J --> K[인간 검토와 라벨링]
    K --> C

    D --> L[정량 메트릭]
    D --> M[정성 루브릭]
    I --> N[안전·편향·지연·비용]
```

## 역사적 배경과 관련 용어

EDD의 뿌리는 전통 소프트웨어 공학의 TDD와 BDD에 있다. 그러나 최근 LLM/에이전트 문맥에서 EDD라는 표현이 본격적으로 사용되기 시작한 것은 2024년 전후의 산업 실무와 2024~2025년 연구 문헌이다. LangChain의 Dosu 사례는 “새 동작 생성 → 출시 → 프로덕션 실패 모드 탐지 → 오프라인 eval 추가 → 재출시”의 반복 루프를 명시했고, web.dev는 이를 일반적인 AI 프롬프트·제품 개발 원칙으로 대중화했다. 2024년 말~2025년 초의 CSIRO 연구는 이 실무 패턴을 체계화하여, EDD를 전 수명주기 평가와 구조적 피드백 루프를 포함하는 LLM 에이전트 프로세스 모델로 정리했다. citeturn20view3turn10view1turn11view4

EDD와 함께 반드시 구분해야 할 관련 용어는 네 가지다. 첫째, **evaluation metrics**는 정확도·pass rate·faithfulness·latency처럼 성능을 수치화하는 기준이다. Anthropic은 성공 기준의 측정 가능성을, Ragas는 컴포넌트별 수치 평가의 필요성을 강조한다. 둘째, **benchmarks**는 여러 모델이나 시스템을 공통 조건에서 비교하기 위한 공개 또는 내부 평가 세트다. HELM은 광범위한 시나리오와 다중 메트릭을 통해 투명성과 표준화 비교를 강화했고, AgentBench·WebArena·SWE-bench·τ-bench는 각각 범용 에이전트, 웹 에이전트, 코딩 에이전트, 규칙·도구·사용자 상호작용 에이전트에 초점을 맞췄다. 셋째, **human-in-the-loop**는 평가 기준 설정, 애매한 사례 라벨링, LLM grader 교정, 고위험 의사결정 검토에 인간을 넣는 방식이다. 넷째, **continuous evaluation**은 오프라인 배치 테스트와 온라인 프로덕션 모니터링을 끊김 없이 연결하는 운영 방식이다. citeturn31view3turn37search5turn28search0turn7view13turn7view15turn7view14turn7view16turn11view2turn35view4

벤치마크의 역사도 EDD 이해에 중요하다. 전통적인 NLP에서는 BLEU, ROUGE 같은 참조 기반 메트릭이 오래 사용되었지만, G-Eval 논문은 이런 메트릭이 창의성과 다양성이 필요한 과제에서 인간 판단과 상관성이 낮을 수 있음을 지적했고, GPT-4 기반 G-Eval이 요약 과제에서 인간 계산과의 상관을 끌어올렸다고 보고했다. 동시에 HELM은 정확도만이 아니라 calibration, robustness, fairness, bias, toxicity, efficiency를 함께 측정해야 한다고 제안했다. 즉 EDD의 역사적 진화는 “정답 일치율” 중심에서 “다차원 품질 관리” 중심으로 이동해 왔다고 볼 수 있다. citeturn36search0turn28search0

그러나 공개 벤치마크는 EDD의 출발점일 뿐 종착점이 아니다. web.dev는 MMLU-Pro나 SEED-Bench 같은 공개 벤치마크를 모델 선택의 초기 신호로는 쓸 수 있지만, 실제 사용자군을 대표하지 못할 가능성이 높다고 경고한다. OpenAI의 한국어 글도 기업 맥락의 워크플로 성과는 일반 벤치마크만으로 포착하기 어렵기 때문에, **조직 고유의 컨텍스트 기반 평가 프레임워크**가 필요하다고 강조한다. citeturn10view4turn33view0

다음 표는 EDD의 지적 계보를 이해하는 데 중요한 논문·리포트의 짧은 인용과 요지를 정리한 것이다.

| 자료 | 핵심 인용문 | 요약 |
|---|---|---|
| web.dev, *Evaluation-driven development* | “**repeatable, testable process**” citeturn10view0 | EDD를 반복 가능하고 검증 가능한 AI 개선 루프로 정의한다. |
| OpenAI, *Evaluation best practices* | “**Continuously evaluate**” citeturn9view3 | 목표 정의, 데이터셋 수집, 메트릭 설계, 비교, 지속 평가를 5단계로 제안한다. |
| Anthropic, *Define success criteria and build evaluations* | “**Be task-specific**” citeturn31view0 | 평가가 실제 업무 분포와 에지 케이스를 반영해야 한다고 본다. |
| LangSmith, *Evaluation concepts* | “**from pre-deployment testing to production monitoring**” citeturn35view0 | 오프라인·온라인 평가를 생애주기 전체에 연결한다. |
| CSIRO/Data61, *Evaluation-Driven Development of LLM Agents* | “**active driver of LLM agent improvement**” citeturn11view4turn12view2 | 평가를 사후 점검이 아니라 설계·운영을 끄는 핵심 동력으로 본다. |
| NIST AI 800-2 | “**evaluation objectives**” citeturn14view0turn13view0 | 평가 목적 정의가 벤치마크 선택과 결과 해석의 출발점임을 강조한다. |
| HELM | “**living benchmark**” citeturn28search0 | 벤치마크는 고정된 시험지가 아니라 지속 갱신되는 투명한 프레임워크여야 함을 제안한다. |
| G-Eval | “**bias towards the LLM-generated texts**” citeturn36search0 | LLM 기반 평가자는 강력하지만 자기편향 가능성이 있으므로 교정이 필요하다. |

## 평가 메트릭과 프로토콜

EDD에서 메트릭은 하나의 숫자가 아니라 **품질 구조도**에 가깝다. 실무에서 가장 많이 쓰는 정량 메트릭은 과업 성공률, 정확도, pass/fail 비율, false positive·false negative, F1, latency, failure rate, token cost, step count, tool calls이다. OpenAI는 아키텍처에 따라 instruction following, functional correctness, tool selection, data precision을 अलग-अलग 측정해야 한다고 설명한다. Google Vertex AI의 에이전트 평가 서비스는 final response와 trajectory를 분리해 exact match, trajectory precision, latency, failure 같은 메트릭을 함께 제공한다. LangChain은 step count, tool calls, latency 같은 효율 지표를 품질 지표와 함께 추적하라고 권고한다. citeturn9view1turn27view0turn7view6

RAG와 지식형 에이전트에서는 메트릭 분해가 특히 중요하다. Ragas는 retrieval과 generation을 따로 평가하기 위해 context precision, context recall, response relevancy, faithfulness, tool call accuracy, agent goal accuracy 등을 제공한다. Faithfulness는 응답의 주장들이 검색된 컨텍스트로 뒷받침되는지 본다. Context recall은 필요한 정보를 빠뜨리지 않았는지, context precision은 상위 랭크에 관련 문서가 잘 올라오는지를 본다. 이런 분해가 필요한 이유는 “최종 답변 품질 저하”가 검색기 문제인지 생성기 문제인지, 아니면 도구 호출 문제인지를 분리하지 않으면 개선 방향을 잃기 쉽기 때문이다. citeturn37search1turn37search6turn37search11turn37search15

정성 메트릭은 여전히 중요하다. Anthropic은 task fidelity, consistency, relevance/coherence, tone/style, privacy preservation, context utilization, latency, price를 함께 보라고 제안한다. OpenAI는 LLM-as-a-judge 사용 시 pairwise comparison, single answer grading, reference-guided grading을 구분하고, 가능하면 pass/fail 또는 pairwise를 선호하라고 권고한다. LangChain 역시 binary pass/fail을 우선하고, LLM judge를 인간 선호와 교정하라고 안내한다. 따라서 정성 평가는 “막연한 느낌”이 아니라 **루브릭 기반의 코드형·모델형·인간형 평가 체계**로 바꾸는 것이 EDD의 핵심이다. citeturn31view3turn9view2turn7view6

실험 프로토콜 측면에서 EDD는 전통 실험설계 원칙을 그대로 가져와야 한다. 즉, 평가 대상 변경점만 바꾸고 나머지는 통제하는 **대조군-실험군 구조**가 필요하다. Elastic의 한국어 글은 좋은 실험이 문제 정의, 메트릭 정의, 가설, 데이터셋 준비, 실행, 분석, 문서화의 7단계를 따른다고 설명한다. OpenAI Cookbook도 소규모 데이터로 시작하되, 비즈니스 KPI와 연결된 측정값을 먼저 정한 뒤 그 지표를 따라 개선해야 한다고 권고한다. citeturn33view2turn22view4

재현성은 EDD의 품질을 좌우한다. NIST AI 800-2는 자동화된 벤치마크 평가의 목적, 벤치마크 선택, 실행, 결과 분석·보고를 재현 가능하게 설계해야 한다고 말한다. web.dev는 프롬프트, 평가 메트릭, 테스트 입력을 버전 관리하고 GitHub Actions 같은 워크플로로 평가를 자동화하라고 권한다. LangChain은 다중 시도 반복, 깨끗한 격리 실행 환경, 프롬프트/도구 정의 버전 관리, 실패 trace의 수동 검토를 명시적으로 권고한다. citeturn14view0turn10view5turn10view6turn7view6

오프라인과 온라인 평가는 역할이 다르다. LangSmith는 오프라인 평가를 벤치마킹·회귀 테스트·유닛 테스트·백테스팅에, 온라인 평가는 실시간 모니터링·이상 탐지·프로덕션 피드백 수집에 적합하다고 구분한다. CSIRO도 통제된 오프라인 평가에서 실제 온라인 평가로 이행하는 균형 설계를 제안하며, 이를 “continuous evaluation and improvement loop”라고 부른다. 프로덕션 환경에서는 reference output이 없는 경우가 많으므로, 이때는 이상 패턴·정책 위반·안전성·사용자 불만·도구 오용 등을 중심으로 봐야 한다. citeturn35view4turn12view0

아래 차트는 실무형 EDD에서 자주 보는 **예시 릴리스 게이트 대시보드 템플릿**이다. 이는 특정 회사의 실측치가 아니라, 본 보고서의 권고 지표를 운영 대시보드에 배치하는 예를 보여주기 위한 시각화다.

```mermaid
xychart-beta
    title "EDD 릴리스 게이트 예시 대시보드"
    x-axis ["Task Success","Tool Accuracy","Faithfulness","Safety Pass","Latency SLA"]
    y-axis "점수 또는 충족률" 0 --> 100
    bar [91, 88, 84, 99, 93]
```

요약하면, EDD의 메트릭 설계 원칙은 다음의 한 문장으로 압축된다. **최종 결과 메트릭만으로는 배포 결정을 하지 말고, 중간 경로·안전·비용·품질 슬라이스를 함께 측정하라.** HELM이 정확도 외의 calibration, robustness, fairness, bias, toxicity, efficiency를 드러내려 했던 이유도 여기에 있다. citeturn28search0turn25view5

## 사례 연구

### 산업 사례 비교

| 사례 | 목표 | 평가 방법 | 결과 | 교훈 |
|---|---|---|---|---|
| Dosu × LangSmith | 대규모 OSS 유지보수 에이전트의 신뢰성 향상 | 새 동작 출시 후 프로덕션 모니터링, 실패 모드 탐지, 실패 사례를 오프라인 eval 데이터셋에 추가하는 반복 루프 citeturn20view3 | 수천 개 저장소에서 발생하는 비정상 응답·느린 응답·오동작 패턴을 trace 기반으로 식별하고, 이를 다시 eval로 환류하는 체계를 확립 citeturn20view3 | EDD의 실질적 단위는 “배포 후 실패 예제를 얼마나 빨리 회귀 테스트로 승격시키는가”이다. |
| OpenAI Cookbook 영수증 검사 시스템 | 사람 중심 영수증 감사 업무를 eval 중심 자율 시스템으로 전환 | 소량 라벨 데이터로 시작, extraction·audit decision·reasoning을 분리 평가, 비용 모델과 연결, prompt/model 변경 후 재평가 citeturn22view4turn24view0 | 초기 20 샘플에서 2 FN·2 FP로 연간 손실이 크게 추정되었고, 이후 프롬프트 수정 및 더 저렴한 모델 실험으로 개선 여지를 확인. `gpt-4.1-mini` 전환 시 비용 절감 가능성도 제시 citeturn24view0turn24view1 | EDD는 “정확도 최대화”가 아니라 **비즈니스 손실 최소화**와 연결될 때 가장 강력하다. |
| Red Hat IT self-service agent | 멀티턴 IT 셀프서비스 에이전트의 신뢰성·회귀 방지 | DeepEval 기반 대화 루브릭, 생성 대화 + 사전 정의 대화 + known bad 케이스, GitHub CI, 야간 반복 실행, 비용 추적 citeturn26view0 | 자동 생성 대화 20건에서 실패 0건인 샘플 리포트를 얻었고, PR 리뷰·야간 실행·100~200회 장기 반복을 통해 간헐 실패까지 탐지. 예시 비용은 1.6M 입력 토큰, 총 약 $0.64 수준으로 산정 citeturn26view0 | 멀티턴 에이전트는 단발 테스트로 충분하지 않다. **장기 반복·known bad 케이스·비용 계측**이 필수다. |
| WandBot | 문서 질의응답/RAG 시스템의 품질 개선 | 전문가 수동 주석으로 baseline correctness 생성, 이후 자동 및 LLM 기반 평가로 개선 루프 확대 citeturn21search0turn19search0 | W&B는 WandBot 개선 과정 전체를 evaluation-driven development로 문서화했고, 초기 WandBot 보고서에서는 전문가 판정 정확도 74%가 제시되었다. 개선 리포트는 baseline correctness를 중심으로 RAG 파이프라인 튜닝을 수행했다 citeturn21search10turn21search0 | RAG 시스템의 초기 단계에서는 **전문가 수동 정답셋 구축**이 가장 큰 병목이자 자산이다. |

위 사례들에서 공통적으로 나타나는 패턴은 세 가지다. 첫째, **기능 추가보다 평가 기준 정교화가 먼저** 온다. 둘째, **실패 탐지 채널이 곧 데이터셋 생성 채널**이 된다. 셋째, **정확도 하나만으로 의사결정을 하지 않는다.** OpenAI 사례는 audit decision이 비즈니스 비용과 직접 연결된다는 점을 보여 주고, Red Hat 사례는 멀티턴 안정성과 비용을 함께 추적해야 함을 보여 준다. Dosu 사례는 프로덕션 trace 자체가 최고의 실패 샘플 생성기라는 점을 확인해 준다. citeturn24view0turn26view0turn20view3

### 벤치마크와 오픈소스 평가 사례

오픈소스와 연구 측면에서 EDD를 직접 지원하는 벤치마크는 에이전트 유형에 따라 다르게 쓰인다. AgentBench는 8개 환경에서 LLM-as-Agent의 추론·의사결정을 평가하는 초기 범용 벤치마크였고, WebArena는 현실적인 웹 사이트 상호작용 환경을 제공했다. SWE-bench는 실제 GitHub 이슈 2,294건으로 코딩 에이전트를 측정하도록 설계되었고, OpenAI와의 협업으로 나온 SWE-bench Verified는 그중 500개를 인간 검증 서브셋으로 만들었다. τ-bench는 사용자 시뮬레이터, 도구, 정책 규칙을 함께 넣어 실제 배포에 중요한 규칙 준수와 도구-사용자 상호작용을 평가한다. citeturn7view13turn4search6turn7view14turn4search17turn7view16

이 벤치마크들의 교훈은 분명하다. 범용 정답형 벤치마크만으로는 에이전트 품질을 충분히 설명할 수 없고, **도구 사용 경로, 규칙 준수, 동적 대화, 실제 코드베이스, 현실적 웹 환경** 같은 평가 자극을 포함해야 한다. 따라서 현업의 EDD는 공개 벤치마크를 참조하되, 내부 데이터와 업무 규칙으로 재구성한 **사내 벤치마크**를 운영하는 방향으로 수렴하는 것이 바람직하다. citeturn7view16turn33view0turn10view4

## 도구·라이브러리·플랫폼과 구현 가이드

실무 도구는 크게 여섯 부류로 나뉜다. **모델/애플리케이션 평가 API**, **에이전트 관측·실험 플랫폼**, **오픈소스 평가 프레임워크**, **RAG 특화 메트릭 프레임워크**, **공개 벤치마크/리더보드**, **CI/CD·보안 검증 도구**다. 아래 표는 현시점에서 EDD 구현에 자주 쓰이는 핵심 도구를 공식 문서 중심으로 정리한 것이다.

| 도구 | 성격 | 강점 | 한계 | 적합한 사용처 |
|---|---|---|---|---|
| OpenAI Evals / Evals guide | 공식 평가 API·가이드 citeturn7view2turn7view1 | 데이터셋, testing criteria, graders, 연속 평가 설계가 명확 | 플랫폼 전환 공지로 일부 레거시 문서 주의 필요 citeturn7view1 | OpenAI 기반 앱, grader 설계, CI/CD 품질 게이트 |
| Anthropic Test & Evaluate | 공식 실천 가이드 citeturn31view3 | 성공 기준 정의·grader 선택·루브릭 설계가 실무적 | 자체 실험 추적 기능보다는 설계 원칙 중심 | 기준 정의, rubric 작성, LLM judge 교정 |
| Google Vertex AI Agent Evaluation | 공식 에이전트 평가 서비스 citeturn27view0turn33view1 | final response + trajectory를 한 번에 평가, latency/failure 포함 | Google Cloud 종속성 | 툴 사용 경로 평가, agent trajectory 진단 |
| LangSmith | 관측·오프라인/온라인 평가 플랫폼 citeturn35view4turn35view1 | tracing, datasets, experiments, online evaluators, feedback loop가 강함 | 주로 LangChain 생태계 친화적 | 에이전트 관측, 프로덕션 trace→dataset 환류 |
| Langfuse | 오픈소스 AI 엔지니어링 플랫폼 citeturn17view4turn17view3 | self-hostable, observability+evaluation 통합, CI/CD 실험 지원 | 일부 고급 기능은 세팅 부담 | 온프레미스/오픈소스 선호 조직 |
| DeepEval | 오픈소스 평가 프레임워크 citeturn17view2turn15search12 | CI/CD용 테스트 스타일, multi-turn·agentic·safety metric 폭넓음 | LLM judge 비용/분산 관리 필요 | 멀티턴 대화, known bad 케이스, CI 중심 팀 |
| Ragas | RAG/agentic metric 프레임워크 citeturn37search3turn37search1 | faithfulness, context precision/recall, tool-call metric 제공 | RAG 아닌 범용 에이전트 전체를 커버하진 않음 | 검색형 에이전트, 지식 베이스 QA |
| Promptfoo | 오픈소스 CLI/라이브러리 citeturn30search0turn30search18 | YAML 기반 평가, red teaming, CI/CD 친화 | 복잡한 멀티턴·trace 분석은 별도 도구가 더 유리 | 프롬프트 실험, 보안·정책 점검, 경량 자동화 |
| EvalHub | Red Hat 중심 평가 인프라 citeturn25view5turn25view1 | Kubernetes-native, immutable records, CI/CD와 MCP 연계 | 비교적 신생 | 엔터프라이즈 쿠버네티스 환경 |
| HELM / lm-evaluation-harness | 공개 벤치마크·평가 프레임워크 citeturn28search1turn33view3 | 모델 선택·표준화 비교·투명성 | 실제 사용자 맥락 커버 한계 | 모델 후보군 필터링, 사전 벤치마킹 |

구현 측면에서 권장 아키텍처는 “한 개의 모델 호출”이 아니라 **데이터 파이프라인 + 오프라인 평가 + 배포 게이트 + 온라인 평가 + 인간 검토 + 재학습/재설계**가 이어지는 파이프라인이다. web.dev는 프롬프트·메트릭·테스트 입력을 코드처럼 버전 관리하고, 자동 배치 평가와 CI/CD 게이트를 넣으라고 권한다. LangSmith는 curated dataset 기반 offline eval과 live traces 기반 online eval을 함께 운영하고, failing trace를 dataset으로 다시 넣는 흐름을 기본 패턴으로 제시한다. OpenAI Cookbook은 여기에 business cost model까지 붙일 것을 권한다. citeturn10view5turn10view6turn35view1turn35view2turn24view0

실무 구현 순서는 다음과 같이 잡는 것이 효율적이다. 먼저 **업무 단위별 성공 기준**을 정의한다. 예를 들어 고객지원 에이전트라면 factual accuracy, escalation rate, policy adherence, latency SLA가 기준이 된다. 다음으로 **대표 시나리오와 고비용 예외 케이스**를 포함한 seed dataset을 만든다. 그 뒤 **컴포넌트 분해 평가**를 설계한다. 검색형 시스템이면 retrieval과 answer generation을 나누고, agent형이면 tool selection과 argument extraction, trajectory, final response를 분리한다. 이후 **오프라인 기준 성능을 확보한 뒤에만 배포**하고, 프로덕션에서는 sampling과 filters를 둔 online evaluator를 돌린다. 마지막으로 **실패 trace와 사용자 피드백을 라벨링해서 dataset에 편입**한다. 이 네 단계가 EDD의 최소 실행 단위다. citeturn31view3turn35view4turn27view0turn33view0

자동화된 평가는 반드시 CI/CD와 연결해야 한다. Red Hat은 PR이 prompt template, retrieval strategy, model config를 바꾸면 EvalHub 평가를 자동 실행해 baseline score와 updated score, slice별 개선·회귀를 리뷰에 붙이는 방식을 제시한다. LangChain은 regression tests를 CI/CD 품질 게이트에 통합하라고 권고한다. Promptfoo 역시 CLI/CI 중심으로 설계되어 있다. 결국 EDD의 핵심은 “평가가 개발자 로컬 환경에서만 도는 도구”가 아니라, **merge 조건과 release 조건을 바꾸는 제도**여야 한다는 점이다. citeturn25view5turn7view6turn30search0

## 도메인별 적용 차이와 윤리·안전·편향

EDD는 범용 방법론이지만, 도메인에 따라 평가 대상과 통제 방식이 크게 달라진다. 고객지원 에이전트에서는 factual accuracy, escalation rate, tone, policy adherence, user satisfaction이 중요하다. Google은 customer-support 공개 데이터셋 예시를 제공하고, Red Hat은 IT self-service agent에서 멀티턴 루브릭과 known bad 케이스를 함께 운영했다. 이런 도메인에서는 최종 답변 품질과 함께 **에스컬레이션 판단**과 **정책 위반 회피**가 핵심이다. citeturn27view0turn26view0

코딩 에이전트에서는 평가 단위가 더 엄격하다. SWE-bench는 실제 이슈 해결과 테스트 패스 여부를 중심으로 구성되고, SWE-bench Verified는 인간 검증 가능한 500개 인스턴스로 신뢰성을 높였다. 이 도메인에서는 자연어 품질보다 **실행 가능성, 테스트 회귀, 샌드박스 재현성, 패치 성공률**이 더 중요하다. 따라서 EDD도 자연어 grader보다 **실행 기반 평가와 회귀 테스트**에 더 무게를 둬야 한다. citeturn7view14turn4search17

웹/도구형 에이전트에서는 경로 평가가 중요해진다. WebArena와 Google Vertex AI의 trajectory evaluation이 보여 주듯, 이 도메인에서 “답이 맞다”는 것만으로는 충분하지 않다. 같은 답을 얻더라도 잘못된 도구를 호출했거나, 순서가 틀렸거나, 불필요한 액션을 많이 수행하면 실제 서비스에서는 비용·안전·성능 문제가 커진다. 따라서 tool selection, argument precision, trajectory exact/in-order match, single-tool-use, latency를 반드시 같이 봐야 한다. citeturn4search6turn27view0

고위험 도메인에서는 HITL이 선택이 아니라 필수다. NIST GAI Profile은 배포와 유사한 조건에서 성능과 assurance criteria를 측정하고, 인간 피드백·독립 평가자·출처 검증·정기적 안전 점검을 권고한다. OpenAI 한국어 글도 LLM grader를 쓰더라도 사람이 반드시 개입해 정확도를 정기 점검하고 로그를 직접 봐야 한다고 말한다. LangChain은 의료·법무·금융처럼 규제 산업에서는 인간 검토 기록 자체가 감사 추적의 일부가 된다고 설명한다. 즉, 고위험 영역의 EDD는 **자동화된 평가 + 인간 승인 워크플로 + 감사 가능성**이 결합된 형태여야 한다. citeturn13view2turn14view1turn14view2turn33view0turn34view0

편향과 안전의 문제도 EDD의 핵심 범주다. HELM은 fairness, bias, toxicity를 accuracy와 동등한 1급 메트릭으로 다뤘고, G-Eval은 LLM evaluator가 LLM 생성 텍스트를 더 선호하는 편향 가능성을 지적했다. CSIRO는 AI-only 평가가 reasoning coherence, ethical judgment, user-centric factors를 놓칠 수 있으며, 고위험 맥락에서는 human-in-the-loop가 필요하다고 정리했다. 따라서 EDD에서 안전 평가를 별도 부록이 아니라 **정상 품질 평가와 같은 파이프라인**에 넣어야 한다. citeturn28search0turn36search0turn11view2

## 실험 템플릿·체크리스트·로드맵과 한계

다음 표는 에이전트 EDD 실험 설계를 위해 바로 사용할 수 있는 템플릿이다. Elastic의 7단계 실험 수명주기, NIST의 목적-실행-해석-보고 구조, LangChain의 반복·격리·CI/CD 권고를 결합해 만들었다. citeturn33view2turn14view0turn7view6

| 항목 | 작성 지침 | 예시 |
|---|---|---|
| 실험 이름 | 변경점을 한 줄로 표현 | `retriever_v3_rerank_on` |
| 문제 정의 | 어떤 실패를 줄이려는가 | “보안 질의에서 잘못된 도구 선택이 잦다” |
| 가설 | 검증 가능한 문장으로 작성 | “재랭킹 추가 시 security slice 정확도 +5%p, latency 증분 10% 이내” |
| 실험군 | 바뀌는 단 하나의 요소를 명시 | reranker 추가 |
| 통제군 | 현재 프로덕션 기준선 | 기존 retriever |
| 통제 조건 | 모델, temperature, dataset, tool set, prompt version 고정 | 모두 동일, retriever만 변경 |
| 데이터셋 | 대표 시나리오 + edge + known bad + 최근 prod failures | 200건 |
| 주요 정량 메트릭 | 성공률, FP/FN, tool accuracy, faithfulness, latency, cost | task success, tool precision, p95 latency |
| 주요 정성 메트릭 | 루브릭 이름과 grader 정의 | “정책 준수 0/1”, “설명 명확성 1~5” |
| 안전/편향 가드레일 | 금지 출력, 민감 속성, citation checks | toxicity 0건, 출처 미검증 1% 미만 |
| 반복 횟수 | 비결정성 보정을 위한 반복 수 | 시나리오당 3회 |
| 배포 판정 | merge/release 조건 | core slice 모두 threshold 이상, 비용 악화 5% 이내 |
| 결과 문서화 | 표·리포트·실패 예시 저장 위치 | experiment dashboard + PR comment |
| 후속 조치 | 실패 시 데이터셋/루브릭/시스템 중 무엇을 수정할지 | 실패 trace를 regression set에 편입 |

다음은 배포 전 체크리스트다.

| 체크포인트 | 확인 기준 |
|---|---|
| 성공 기준이 업무 목표와 연결되어 있는가 | KPI 또는 리스크 비용과 연결됨 |
| 공개 벤치마크 외에 내부 테스트셋이 있는가 | 실제 사용자 사례·예외 케이스 포함 |
| 최종 결과 외 중간 단계 평가가 있는가 | retrieval / tool use / trajectory / formatting 분리 |
| 오프라인과 온라인 평가를 모두 운영하는가 | pre-deploy + post-deploy 체계 존재 |
| LLM grader가 인간 판정과 교정되었는가 | 샘플셋 교차검증 완료 |
| 평가 실행 환경이 재현 가능한가 | 버전 고정, 격리 실행, seed/설정 기록 |
| CI/CD 품질 게이트가 있는가 | PR 또는 release 시 자동 차단 가능 |
| 프로덕션 실패를 데이터셋으로 환류하는가 | trace → dataset 자동/반자동 경로 존재 |
| 비용 메트릭을 함께 추적하는가 | token, latency, infra cost 확인 |
| 안전·편향·프라이버시 항목이 품질 지표와 분리되지 않았는가 | 동일 dashboard/승인 절차에 포함 |

EDD의 장점은 분명하다. 측정 가능한 기준을 먼저 세우므로 **개선의 방향성이 명확**해지고, 프로덕션 실패를 회귀 테스트로 전환하므로 **동일 실패의 재발 방지력**이 높아진다. 또한 오프라인·온라인 평가를 연결하면 관측 가능성과 품질 개선이 결합되고, 조직 고유 데이터셋이 누적되면서 장기적 경쟁우위가 생긴다. OpenAI 한국어 글이 말하듯, 이 데이터 플라이휠은 조직 고유의 맥락 자산을 만든다. citeturn33view0turn35view2

반면 한계도 있다. 첫째, **좋은 평가를 설계하는 일 자체가 어렵다.** Anthropic이 지적하듯 task-specific하고 자동화 가능한 평가를 만들려면 도메인 지식이 필요하다. 둘째, **LLM judge 편향**이 존재한다. G-Eval은 LLM 생성 텍스트 선호 편향 가능성을 보고했다. 셋째, **평가 과적합**이 발생할 수 있다. web.dev는 지나치게 좁은 규칙으로 문제를 봉합하면 일반화 성능이 떨어질 수 있다고 경고한다. 넷째, **프로덕션 대표성**이 부족한 벤치마크는 잘못된 자신감을 준다. 공개 리더보드가 높아도 실제 업무에서 실패할 수 있다는 뜻이다. citeturn31view3turn36search0turn10view6turn10view4

향후 로드맵은 세 단계로 제안할 수 있다. 단기적으로는 **기준선·데이터셋·회귀 스위트**를 만드는 것이 우선이다. 중기적으로는 **online evaluator와 trace-to-dataset 피드백 루프**를 붙여 continuous evaluation 체계를 만든다. 장기적으로는 **비즈니스 KPI와 평가 메트릭을 직접 연결**하고, 도메인 전문가 검토·안전 테스트·감사 추적을 제도화해야 한다. CSIRO와 LangSmith, OpenAI Cookbook이 모두 보여 주듯, EDD의 성숙도는 “얼마나 정교한 grader를 썼는가”보다 “실패를 얼마나 빨리 포착하고, 그 실패가 다음 릴리스에서 테스트로 승격되는가”에 의해 결정된다. citeturn11view4turn35view4turn24view1

### Open questions / limitations

본 주제에는 아직 세 가지 미해결 문제가 남아 있다. 첫째, **EDD 자체의 표준 정의는 아직 고정되지 않았다.** 연구 문헌과 산업 블로그가 빠르게 수렴하고 있으나, ISO나 NIST 수준의 “EDD 표준”은 아직 없다. 둘째, **LLM grader의 신뢰도 측정과 교정 방법**은 도메인마다 크게 달라 실무 표준이 충분히 정립되지 않았다. 셋째, **benchmark-to-production gap** 문제는 여전히 크다. HELM, SWE-bench, WebArena 같은 벤치마크는 매우 유용하지만, web.dev와 OpenAI가 지적하듯 실제 사용자 분포를 대체하지는 못한다. 따라서 본 보고서의 권고는 “공개 벤치마크를 버리라”가 아니라, **공개 벤치마크를 시작점으로 쓰고 내부 컨텍스트 평가를 반드시 병행하라**는 것이다. citeturn28search0turn10view4turn33view0turn36search0

### 부록 메모

본 보고서는 한국어 A4 기준 약 6~12페이지 분량에 맞춰 본문 중심으로 구성했다. 필요 시 다음 부록을 확장해 붙일 수 있다. **도메인별 세부 메트릭 카탈로그**, **DeepEval·Ragas·LangSmith·Promptfoo 예제 코드**, **PR 게이트용 YAML 템플릿**, **요약 슬라이드 5장**, **실행 체크리스트 별도본**.