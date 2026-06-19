```json
{
  "id": "HB-68-cheap-trace-judge",
  "title": "저렴한 trace judge 만들기: open-model fine-tuning(Fireworks)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-08",
  "chapter": "CH-68",
  "topic_tags": [
    "cost_budget"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-a-100x-cheaper-trace-judge-with-fireworks/article.md",
      "url": "https://www.langchain.com/blog/building-a-100x-cheaper-trace-judge-with-fireworks",
      "title": "building-a-100x-cheaper-trace-judge-with-fireworks",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 저렴한 trace judge 만들기: open-model fine-tuning(Fireworks)

프로덕션 에이전트는 이제 세상 데이터의 다수를 생성하며, 그 trace는 실사용자 상호작용을 이해할 수 있는 가장 풍부한 신호원이 된다. 문제는 비용이다. frontier 모델로 모든 trace를 채점하면 품질은 높지만 trace 볼륨이 늘수록 청구서가 폭발한다. 이 챕터는 "모든 단일 trace에서 중요한 신호를 frontier 품질로, 그러나 저렴하게 채굴한다"는 연구 질문을 open-model fine-tuning으로 푸는 패턴을 다룬다 [src: building-a-100x-cheaper-trace-judge-with-fireworks]. 정본 위치 분담상, eval 메커니즘 일반론은 Part 8 전반에서, 비용·예산 운영 정책은 본 챕터(cost_budget 태그)에서 다룬다. trace/관측 개념의 정확한 LangSmith API 시그니처는 공식 docs 캐싱이 필요하다(discovery-only).

## 핵심 개념 (Mental Model)

이 패턴의 멘탈 모델은 "judge를 LLM 호출이 아니라 학습 자산으로 본다"는 한 문장으로 압축된다. 일반적으로 trace judge는 매 호출마다 frontier API를 두드리는 prompt-as-judge로 구현된다. 여기서는 그 대신, frontier 판정을 정답(ground truth)으로 삼아 작고 저렴한 open model을 SFT로 학습시켜, 추론 시점에는 학습된 모델만 돌린다. 비용 곡선이 호출당 frontier 가격에서 self-host급 open model 가격으로 내려가고, trace 볼륨이 커질수록 절감폭이 누적된다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

세 가지 축이 멘탈 모델을 떠받친다. 첫째는 **target metric의 일반성**이다. 사례에서 채점 대상은 "Perceived Error" — 사용자가 어시스턴트가 실수했거나 교정이 필요한 무언가를 만들었다고 인지하는 상태다. 객관적 정답 여부나 사용자 만족이 아니라, 정정·거부·반복 요청·어시스턴트의 오류 인정 같은 trace 신호에서 추론된다는 점이 핵심이다. 이 신호들이 애플리케이션을 가로질러 보편적이라는 가설이, judge를 범용 자산으로 재사용 가능하게 만든다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

둘째는 **transfer(전이)**다. 한 데이터셋(chat-langchain)에서만 학습한 judge가 전혀 다른 도메인(Fleet)에서도 성능을 유지하는지가 일반성의 실증이다. 셋째는 **cost-quality frontier** — 학습된 judge가 frontier 정확도를 따라잡으면서도 추론 비용은 10~100배 저렴한지다. 이 세 질문이 곧 실험 설계의 골격이다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

주의할 한계: 블로그는 패턴·아키텍처 증거이지 normative API가 아니다. 보고된 수치(정확도, 10~100배 절감)는 모두 "보고된 결과(reported)"로 읽어야 하며, 재현은 자기 데이터·모델 선택에 따라 달라진다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph Label["라벨링 파이프라인 (offline)"]
        T[프로덕션 traces<br/>multi-turn 필터] --> P1[모델 패널 1차 판정]
        P1 -->|전원 합의| GT[ground truth label]
        P1 -->|불일치| P2[모델 패널 2차:<br/>누가 옳은가 판정]
        P2 -->|합의| GT
        P2 -->|여전히 불일치| HA[사람 수작업 주석]
        HA --> GT
    end

    subgraph Train["학습 (Fireworks managed SFT + LoRA)"]
        GT --> DS[train/holdout split<br/>Human+AI 메시지만, tool call 제외]
        DS --> BASE[(Qwen-3.5-35B base)]
        BASE --> SFT[(LoRA 어댑터)]
    end

    subgraph Serve["추론 (production)"]
        NEW[신규 trace] --> SFT
        SFT --> OUT["{perceived_error, reason}"]
        OUT --> ENRICH[trace 강화/저장]
    end
```

ASCII 비용 직관(개념도, 축은 상대값):

```
정확도 ▲
 frontier┤      GPT-5.5 ●         ● chat-langchain SFT
         │   Opus ●   ● Fleet SFT
         │        ● base Qwen
         │   ● Haiku
         └──────────────────────────────▶ 호출당 비용
           저렴 ←──────────────→ 비쌈
   목표: 좌상단(저비용·고정확도) 점유
```

위 비용-품질 frontier에서 "좌상단 점유"가 패턴의 목표다. 보고된 바로는 fine-tuned Qwen이 Haiku·Sonnet·Opus·GPT-5.5를 비용 대비 성능에서 앞섰다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

## 코드 워크스루 (annotated)

아래는 패턴을 의사코드로 옮긴 것이다. 실제 Fireworks SFT/LoRA의 정확한 CLI·SDK 시그니처와 LangSmith trace 조회 API는 공식 docs 캐싱이 필요하다(discovery-only). 여기서는 데이터 흐름과 결정 지점만 드러낸다.

```python
# 1) trace 추출: multi-turn만 선별 (perceived error는 사람 응답이 있어야 추론 가능)
def select_traces(pool):
    return [t for t in pool if is_multi_turn(t)]

# 2) 입력 정규화: Human/AI 메시지만, tool call 제외, 트리밍 없음
def to_judge_input(trace):
    msgs = [m for m in trace.messages if m.role in ("human", "ai")]
    return render_prompt(msgs)  # 관측된 실패모드 보고 prompt를 가볍게 최적화
```

위 전처리에서 두 가지 "레버"가 명시적 선택이다. tool call을 제외한 이유는 Human/AI 메시지가 perceived error 신호의 주 출처라는 가설 때문이고, 긴 내용을 자르지 않은 것도 의도된 기본값이며, 둘 다 향후 실험 대상으로 남겨두었다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

```python
# 3) 라벨 생성: 모델 패널 합의 → 불일치 시 2차 패널 → 그래도 불일치면 사람
def make_label(trace):
    panel1 = [m.judge(trace) for m in panel_models]
    if all_agree(panel1):
        return consensus(panel1)
    panel2 = arbitrate(panel1)            # 각 라벨+근거를 넘겨 누가 옳은지 판정
    if all_agree(panel2):
        return consensus(panel2)
    return human_annotate(trace)          # 최종 폴백
```

이 라벨링은 model-assisted labeling에 human review를 섞은 구조로, 짧은 JSON 라벨과 근거(rationale)를 trace마다 생성한다. 보고된 perceived error 비율은 chat-langchain 24%, Fleet 18%로, 양성 클래스가 소수인 불균형 데이터임을 시사한다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

```python
# 4) 학습: 한 데이터셋(chat-langchain)에서만 SFT → transfer 검증 목적
#    Fireworks managed SFT + LoRA 어댑터
judge = fireworks_sft(
    base="Qwen-3.5-35B",
    train=chat_langchain_train,   # Fleet은 일부러 학습에서 제외
    method="lora",
)

# 5) 추론: 학습 judge가 신규 trace를 enrich
def enrich(trace):
    return judge.predict(to_judge_input(trace))
    # 출력 예: {"perceived_error": true, "reason": "사용자가 회의 날짜를 정정함"}
```

base 모델로 `Qwen-3.5-35B`를 고른 근거는, 더 작은 모델은 multi-turn trace를 추론하기에 오류율이 높았던 반면 이 크기는 "저렴하지만 fine-tuning으로 frontier에 도달할 여지가 있는" 균형점이었기 때문이다 [src: building-a-100x-cheaper-trace-judge-with-fireworks]. 단일 데이터셋만으로 학습한 것은 transfer를 시험하려는 의도적 설계다.

출력 enrich 포맷은 boolean 판정과 자연어 근거를 함께 담는 구조라, 단순 라벨보다 디버깅·감사에 유리하다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

## 결정 표 · Use-When / Avoid-When

| 상황 | 권장 | 이유(근거) |
| --- | --- | --- |
| 고volume·반복 채점(모든 trace) | **fine-tuned open judge** | 볼륨 증가 시 frontier 대비 절감 누적, 보고 10~100x [src: building-a-100x-cheaper-trace-judge-with-fireworks] |
| 신호가 애플리케이션 횡단으로 보편적(perceived error류) | **범용 judge 학습** | 신호가 보편적이라 한 도메인 학습이 타 도메인 전이 [src: building-a-100x-cheaper-trace-judge-with-fireworks] |
| 도메인 특화 로직이 강하게 필요 | 앱별 evaluator(필요시 자기 trace로 추가 SFT) | 앱 컨텍스트가 판정에 필수일 때 [src: building-a-100x-cheaper-trace-judge-with-fireworks] |
| 저비용 채점에 작은 closed 모델(Haiku 등) 고려 | **강한 open model 우선 검토** | 보고상 강한 open model이 Haiku를 out-of-box로 능가하며 더 저렴 [src: building-a-100x-cheaper-trace-judge-with-fireworks] |
| trace가 single-turn(사람 응답 없음) | 회피 / 다른 metric | perceived error는 사람 응답 신호에 의존, multi-turn 필요 [src: building-a-100x-cheaper-trace-judge-with-fireworks] |
| 라벨 예산이 거의 없음 | 회피 또는 model-assisted 라벨로 시작 | ground truth 품질이 judge 상한을 결정 [src: building-a-100x-cheaper-trace-judge-with-fireworks] |
| 저volume·일회성 평가 | frontier prompt-judge 그대로 | 학습 고정비가 회수 안 됨(패턴 외삽) |

eval 파이프라인을 promotion 게이트에 연결하는 메커니즘은 Part 8의 eval 정본을, autonomy/cost guardrail 강제는 PLAN_06 계열을 참조한다(본 챕터는 비용 관점만 정본).

## Failure Modes & Troubleshooting

**라벨 노이즈가 judge 상한을 깎는다.** 패널 합의→2차 패널→사람 폴백 구조는 비싸지만, 모델들이 합의해도 체계적으로 틀린 경우(공통 편향)는 거짓 ground truth를 만든다. 불일치율이 높은 슬라이스는 사람 주석 비중을 늘려야 한다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

**클래스 불균형(양성 18~24%)으로 정확도가 착시를 일으킨다.** 보고된 90%대 accuracy는 음성이 다수인 데이터에서 부풀 수 있다. perceived error는 소수 클래스이므로 precision/recall, 특히 양성 recall을 별도로 봐야 한다(정확한 지표 구현은 docs 캐싱 필요, discovery-only).

**transfer가 항상 성립한다고 가정하지 말 것.** 보고상 Fleet은 모든 모델에 더 어려운 데이터였고, chat-langchain judge가 Fleet에서 frontier를 약간 상회했지만, 신규 도메인에서는 holdout으로 전이를 재검증해야 한다. 전이가 약하면 그 도메인 trace로 추가 SFT가 옵션이다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

**전처리 레버가 신호를 버릴 수 있다.** tool call 제외와 무트리밍은 perceived error엔 합리적 가설이었지만, tool 사용 자체가 신호인 metric에선 손해다. 이들은 의도적으로 향후 실험 레버로 남겨진 결정이므로, 다른 metric으로 옮길 때 재검토 대상이다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

**비용 절감은 볼륨 의존적이다.** 보고된 10~100x는 trace 볼륨과 모델 선택에 따른 범위다. 저volume에서는 학습·서빙 고정비가 frontier 호출 절감을 상쇄해 ROI가 음수가 될 수 있다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

**base 모델이 너무 작으면 multi-turn 추론이 무너진다.** 보고상 훨씬 작은 모델은 오류율이 높아 multi-turn trace 추론에 부적합했다. 크기 축소로 비용을 더 깎으려다 품질 절벽을 만날 수 있다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].

## Worked Example

내 가게 매니저(Store OS) 맥락으로 옮겨 보자. 매장 운영 에이전트가 점주와 multi-turn으로 주문/재고/일정 작업을 수행한다. 우리는 "점주가 에이전트의 결과를 정정하거나 거부한" 상호작용(=perceived error 유사 신호)을 모든 trace에서 싸게 채굴해, 어떤 capability 루프가 자주 헛도는지 알고 싶다.

1. **추출/필터**: 프로덕션 trace 풀에서 multi-turn만 고른다(점주 응답이 있어야 perceived error 추론 가능) [src: building-a-100x-cheaper-trace-judge-with-fireworks].
2. **전처리**: Human/AI 메시지만 남기고 tool call은 제외, 긴 내용은 자르지 않는다(초기 가설 기본값) [src: building-a-100x-cheaper-trace-judge-with-fireworks].
3. **라벨링**: 모델 패널로 1차 합의 라벨을 뽑고, 불일치 trace만 2차 패널·사람 주석으로 올린다. 출력은 `{"perceived_error": true, "reason": "..."}` 형태의 짧은 JSON + 근거 [src: building-a-100x-cheaper-trace-judge-with-fireworks].
4. **학습**: 한 capability(예: 주문 루프) trace로만 `Qwen-3.5-35B`를 Fireworks managed SFT + LoRA로 학습한다. 의도는 다른 capability(예: 재고 루프)로의 전이를 시험하는 것 [src: building-a-100x-cheaper-trace-judge-with-fireworks].
5. **전이 검증**: 재고 루프 holdout에서 학습 judge를 평가한다. frontier 수준을 유지하면 단일 범용 judge로 전체를 채점하고, 약하면 그 루프 trace로 소량 추가 SFT한다 [src: building-a-100x-cheaper-trace-judge-with-fireworks].
6. **서빙/enrich**: 신규 trace마다 judge가 boolean+근거를 붙여 저장한다. 이 enrich가 쌓이면 "어느 흐름에서 점주 정정이 잦은가"를 저비용으로 모니터링할 수 있다.

기대 효과는 보고된 패턴 그대로다 — frontier급 판정 품질을 유지하되, 매 trace를 frontier API로 때리지 않으므로 볼륨이 커질수록 비용이 10~100x 범위로 절감된다(보고된 결과) [src: building-a-100x-cheaper-trace-judge-with-fireworks]. 단, Store OS는 저volume 초기 단계이므로, 학습 고정비 회수 시점(손익분기 trace 수)을 먼저 추정하고, 그 전까지는 frontier prompt-judge를 유지하는 것이 비용 관점의 합리적 게이트다. 권한·격리·룰엔진 강제는 프롬프트가 아니라 코드/테스트가 담당한다는 본 레포 원칙과 충돌하지 않는다 — judge는 관측·평가 신호이지 의사결정 강제 경로가 아니다.

## 근거 (Sources)
- [src: building-a-100x-cheaper-trace-judge-with-fireworks]
