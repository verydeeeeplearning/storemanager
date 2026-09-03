```json
{
  "id": "HB-79-model-rightsizing-evals",
  "title": "모델 선택을 evals로 right-sizing",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-09",
  "chapter": "CH-79",
  "topic_tags": [
    "model_gateway"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/open-models-have-crossed-a-threshold/article.md",
      "url": "https://www.langchain.com/blog/open-models-have-crossed-a-threshold",
      "title": "open-models-have-crossed-a-threshold",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 모델 선택을 evals로 right-sizing

에이전트를 production에 올릴 때 "어떤 모델을 쓸 것인가"는 취향 문제가 아니라 비용·지연(latency)·정확도가 얽힌 엔지니어링 결정이다. 가장 똑똑한 frontier 모델을 최고 reasoning level로 모든 task에 쓰는 것이 이상적이지만, 실무에서는 비용과 지연이라는 두 제약이 그것을 불가능하게 만든다 [src: open-models-have-crossed-a-threshold]. 이 챕터는 "모델을 task에 맞춰 적정 크기로 고르는(right-sizing)" 방법을 **추측이 아니라 eval 데이터**로 결정하는 워크플로를 다룬다. 정본 eval 메커니즘 자체는 Part 8에 있고, 여기서는 그 eval 결과를 **모델 선택과 model gateway 라우팅 결정**으로 변환하는 패턴에 집중한다.

## 핵심 개념 (Mental Model)

right-sizing의 출발점은 "모델 등급(frontier/open)은 task 묶음별로 다르게 선택될 수 있다"는 관찰이다. open 가중치 모델인 GLM-5, MiniMax M2.7 같은 모델이 file operations, tool use, instruction following 같은 **핵심 에이전트 task**에서 closed frontier 모델과 비슷한 점수를 내면서, 비용과 지연은 일부에 불과하다는 것이 보고된 결과다 [src: open-models-have-crossed-a-threshold].

right-sizing은 세 축의 trade-off를 명시적으로 다룬다. builder와 고객이 모델을 고를 때 집중하는 요소가 정확히 이 셋이다: **cost, latency, task performance** [src: open-models-have-crossed-a-threshold].

1. **Cost** — high-throughput workload에서 closed frontier 모델이 8~10배 더 비쌀 수 있다 (reported). 하루 10M output token을 내보내는 애플리케이션이 한 frontier 모델 기준 약 $250/day인데, 저렴한 open 모델로는 약 $12/day라는 예시가 제시된다 — 연간 약 $87k 차이 (reported) [src: open-models-have-crossed-a-threshold].
2. **Latency** — open 모델은 보통 더 작고, 전문 inference 인프라(예: Groq, Fireworks, Baseten)에서 가속될 수 있다. 보고된 OpenRouter 데이터에서 한 open 모델(Baseten 위 GLM-5)이 평균 0.65s 지연, 70 tokens/s인 반면 한 frontier 모델은 2.56s, 34 tokens/s였다 (reported) [src: open-models-have-crossed-a-threshold].
3. **Task performance** — 그러나 "비슷하다"는 것은 **카테고리별로 갈린다**. 같은 correctness 총점이어도 conversation, memory, retrieval 등 세부 카테고리 점수는 모델마다 다르다 [src: open-models-have-crossed-a-threshold].

핵심 mental model: **단일 종합 점수로 모델을 고르지 마라.** eval은 카테고리별 correctness와 효율(efficiency) 지표를 동시에 본다. correctness는 품질 신호이고, step ratio·tool call ratio는 "얼마나 경제적으로 답에 도달했는가"를 드러내는 효율 신호다 [src: open-models-have-crossed-a-threshold]. right-sizing은 이 다차원 표를 읽고 **task별로** 모델을 배정하는 일이다.

또 하나의 핵심: 모델 교체는 코드 수준에서 **한 줄 변경**이어야 하고, 그 아래에서 harness가 context window 크기 감지, 미지원 modality 비활성화, system prompt에 모델 identity 주입 같은 차이를 흡수한다 [src: open-models-have-crossed-a-threshold]. right-sizing이 실용적인 이유가 이것이다 — 모델을 바꾸는 비용이 낮으면 task별 최적화가 현실적이 된다. (durable execution/checkpoint 정본은 CH-11, streaming은 CH-12, deep agents 런타임 메커니즘은 Part 3을 참조.)

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph EVAL["Eval Suite (정본: Part 8)"]
        C1[file operations]
        C2[tool use]
        C3[retrieval]
        C4[conversation]
        C5[memory]
        C6[summarization]
        C7[unit tests]
    end

    EVAL -->|correctness / solve rate| M[(per-category 점수표)]
    EVAL -->|step ratio / tool call ratio| M

    M --> D{right-sizing 결정}
    D -->|핵심 task에서 동등| OPEN[open 모델 배정]
    D -->|취약 카테고리 잔존| FRONTIER[frontier 모델 유지]

    OPEN --> GW[Model Gateway / harness]
    FRONTIER --> GW

    GW -->|context 감지·modality·identity 주입| AGENT[Deep Agent 실행]
```

런타임에서의 model swap 흐름(특히 planning↔execution 분리)은 다음과 같다.

```text
[세션 시작]
   │  frontier 모델로 PLAN 단계 (정확한 계획 수립)
   ▼
[/model 슬래시 커맨드 또는 ConfigurableModelMiddleware]
   │  세션 재시작 없이 mid-session 모델 교체
   ▼
[저렴한 open 모델로 EXECUTION 단계]
   │  대량 step 반복 — 비용/지연에 민감한 구간
   ▼
[필요 시 다시 frontier로 승격]
```

이 mid-session swap은 CLI에서 `ConfigurableModelMiddleware`라는 middleware로 가능하다고 보고된다 [src: open-models-have-crossed-a-threshold]. (정확한 클래스 시그니처·파라미터는 공식 docs 캐싱 필요 — discovery-only.)

## 코드 워크스루 (annotated)

먼저 모델 교체가 실제로 한 줄임을 보자. 아래는 GLM-5를 쓰는 deep agent 생성 패턴이다.

```python
# pip install langchain-baseten
from deepagents import create_deep_agent

agent = create_deep_agent(model="baseten:zai-org/GLM-5")
```

위 한 줄 변경만으로 모델을 바꿀 수 있고, harness가 나머지(context window 감지, 미지원 modality 비활성화, system prompt에 모델 identity 주입)를 처리한다는 것이 보고된 동작이다 [src: open-models-have-crossed-a-threshold]. 같은 모델이라도 provider만 바꿔 인프라 제약에 맞출 수 있다 — 예: GLM-5는 `baseten:...`, `fireworks:...`, 또는 self-host용 `ollama:...`로 접근 가능하다 [src: open-models-have-crossed-a-threshold].

provider만 다른 동일 모델 예시:

```python
# 같은 GLM-5, 다른 인프라
agent_hosted    = create_deep_agent(model="baseten:zai-org/GLM-5")
agent_selfhost  = create_deep_agent(model="ollama:glm-5")
```

이 release에서 테스트되었다고 보고된 provider는 Baseten, Fireworks, Groq, OpenRouter, Ollama(cloud)다 [src: open-models-have-crossed-a-threshold]. (provider 토큰 문자열의 정확한 형식·전체 목록은 공식 docs 캐싱 필요 — discovery-only.)

다음은 right-sizing 결정을 자동화하기 전, **동일 grading 기준으로 모델 간 비교**를 돌리는 패턴이다. CI가 같은 eval suite를 여러 model group에 걸쳐 돌린다고 보고된다 [src: open-models-have-crossed-a-threshold].

```bash
# open 모델 그룹 전체에 eval 실행
pytest tests/evals --model-group open

# 특정 모델 하나만 실행
pytest tests/evals --model baseten:zai-org/GLM-5
```

핵심은 "같은 task, 같은 grading 기준"으로 open과 closed를 비교한다는 점이다 [src: open-models-have-crossed-a-threshold]. right-sizing의 신뢰성은 여기서 나온다 — 모델별로 다른 잣대를 쓰면 비교 자체가 무의미해진다. (정확한 CLI 플래그·suite 경로는 공식 docs 캐싱 필요 — discovery-only이며, eval 메커니즘 정본은 Part 8.)

마지막으로 mid-session swap 개념. CLI에서 `/model` 슬래시 커맨드로 세션을 재시작하지 않고 모델을 바꿀 수 있고, 이것이 "frontier로 계획하고 open으로 실행"하는 패턴을 가능케 한다고 보고된다 [src: open-models-have-crossed-a-threshold].

```text
> /model frontier-planner     # PLAN 단계: 정확도 우선
> (계획 수립 완료)
> /model open-executor        # EXECUTION 단계: 비용·지연 우선
```

## 결정 표 · Use-When / Avoid-When

| 상황 | open 모델로 right-size | frontier 유지 |
|------|----------------------|---------------|
| high-throughput, 대량 output token | ✅ 비용 8~10x 절감 (reported) | ❌ 비용 폭발 |
| 대화형 제품, 응답 지연이 UX를 좌우 | ✅ 낮은 latency·높은 tok/s (reported) | ⚠️ 종종 너무 느림 |
| file ops / tool use / unit test 위주 task | ✅ 핵심 task에서 동등 점수 (reported) | 동등하다면 비용만 손해 |
| conversation 품질이 결정적 | ⚠️ 카테고리별 점수 편차 확인 필수 | ✅ 카테고리 약점 회피 |
| planning(소수 호출) + execution(대량 호출) | ✅ execution을 open으로 | ✅ planning만 frontier |
| 완전 로컬·프라이버시 요구 | ✅ Ollama/vLLM 등 self-host | ❌ 외부 호출 |

**Use-When (right-sizing을 적극 적용):**
- 단일 종합 점수가 아니라 **카테고리별 eval 표**가 있을 때. 종합 correctness가 비슷해도 conversation·memory 같은 카테고리에서 갈릴 수 있으므로 task에 해당하는 카테고리를 보고 결정한다 [src: open-models-have-crossed-a-threshold].
- 모델 교체가 한 줄/한 슬래시 커맨드로 끝나 실험 비용이 낮을 때 [src: open-models-have-crossed-a-threshold].

**Avoid-When (open으로의 right-down을 미뤄라):**
- 해당 task 카테고리의 eval을 아직 안 돌렸을 때. 보고된 결과는 "early results"이며 카테고리 편차가 크다 [src: open-models-have-crossed-a-threshold]. 측정 없는 교체는 금지.
- correctness만 보고 efficiency(step ratio·tool call ratio)를 무시할 때. 정답을 내더라도 step을 과하게 쓰면 비용 이점이 사라진다 [src: open-models-have-crossed-a-threshold].

## Failure Modes & Troubleshooting

1. **종합 점수만 보고 교체했다가 특정 카테고리에서 무너짐.**
   보고된 데이터에서 conversation 같은 카테고리 점수는 모델별로 크게 갈렸다 [src: open-models-have-crossed-a-threshold]. → 대책: task가 의존하는 카테고리의 per-category correctness를 직접 본다. 종합 correctness는 1차 필터일 뿐이다.

2. **correctness는 통과하는데 비용이 안 줄어듦 (효율 함정).**
   step ratio / tool call ratio가 1.0을 크게 넘으면 같은 답에 더 많은 step·tool call을 쓴 것이다 [src: open-models-have-crossed-a-threshold]. → 대책: efficiency 지표를 비용 모델에 반영. 1.0 = on-budget, 위는 over-budget, 아래는 under-budget으로 읽는다.

3. **context window가 작은 모델에서 truncation·context 손실.**
   harness는 모델의 실제 context window에 맞춰 compression·offloading·summarization threshold를 조정한다 — 4K 모델은 1M 모델보다 더 공격적으로 compaction된다고 보고된다 [src: open-models-have-crossed-a-threshold]. → 대책: hardcoded default에 의존하지 말고 harness가 모델 context limit을 감지하도록 둔다. (compaction 내부 동작 정본은 deepagents harness 압축=CH-22, 메모리 정책=Part 5.)

4. **모델 identity 불일치로 인한 엉뚱한 능력 가정.**
   harness가 system prompt에 모델 name·provider·context limit·지원 modality를 런타임 주입한다 [src: open-models-have-crossed-a-threshold]. → 이 주입이 빠지면 에이전트가 자기 능력을 오인할 수 있다. identity injection이 동작하는지 확인.

5. **mid-session swap이 안 됨 / 세션이 끊김.**
   런타임 모델 교체는 CLI의 `ConfigurableModelMiddleware`로 지원된다고 보고된다 [src: open-models-have-crossed-a-threshold]. SDK 단독 경로에서는 동작이 다를 수 있으니 (정확한 적용 범위는 공식 docs 캐싱 필요 — discovery-only) 확인 후 사용한다.

6. **provider 차이로 인한 tool-calling 포맷·failure mode 차이.**
   open 모델은 context window, tool-calling 포맷, failure mode가 frontier와 다르며 harness가 이를 흡수한다고 보고된다 [src: open-models-have-crossed-a-threshold]. → 같은 모델이라도 provider를 바꾸면 latency/throughput 특성이 달라지므로 제약(cost vs latency)에 맞는 provider를 고른다.

## Worked Example

상황: "내 가게 매니저"류 운영 에이전트가 (a) 사장의 자연어 지시를 받아 **하루 작업 계획을 세우고**, (b) 그 계획대로 **다수의 파일/툴 호출을 반복 실행**한다고 하자. 하루 output이 수백만 token에 달해 비용이 부담이다.

1. **eval 먼저.** 같은 grading 기준으로 후보 모델들을 동일 suite에 돌린다 [src: open-models-have-crossed-a-threshold].
   ```bash
   pytest tests/evals --model-group open
   pytest tests/evals --model anthropic:claude-opus-4-6
   ```

2. **카테고리 표를 읽는다.** 보고된 per-category 데이터에서 GLM-5는 File Ops, Retrieval, Unit Test에서 만점(1)에 가깝고 Tool Use도 높았던 반면 Conversation은 낮았다 [src: open-models-have-crossed-a-threshold]. 우리 task의 execution 단계는 File Ops·Tool Use 위주 → open 모델 적합. 반면 planning 단계는 사장과의 대화·지시 해석이 중요 → conversation 약점을 피해 frontier 유지.

3. **right-sizing 결정.**
   - PLAN: frontier 모델 (소수 호출, 정확도 결정적)
   - EXECUTION: open 모델 (대량 호출, 비용·지연 결정적)

4. **mid-session swap으로 연결.** `/model`(또는 `ConfigurableModelMiddleware`)로 세션 재시작 없이 단계 전환 [src: open-models-have-crossed-a-threshold].
   ```text
   > /model frontier-planner   # 계획 수립
   > /model open-executor      # 계획 실행
   ```

5. **비용 추산.** 보고된 예시 비율로 보면, execution 구간을 open으로 내리면 high-throughput에서 8~10배 비용 절감이 가능하고, 대화형 응답 구간의 지연도 줄어든다 (reported) [src: open-models-have-crossed-a-threshold]. 단, step ratio가 1.0 근처인지 확인해 효율 손실로 절감분이 상쇄되지 않게 한다.

결과: 정확도가 결정적인 소수 구간만 frontier에 지불하고, 대량 반복 구간은 open으로 내려 비용·지연을 잡는다. 이 결정이 "감"이 아니라 카테고리별 eval 표에 근거한다는 점이 right-sizing의 핵심이다. (multi-model subagent 구성 — frontier orchestrator + open subagents — 은 향후 패턴으로 예고되었다 [src: open-models-have-crossed-a-threshold]; 자세한 fleet/플랫폼 운영은 Part 10 참조.)

## 근거 (Sources)
- [src: open-models-have-crossed-a-threshold]
