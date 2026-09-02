```json
{
  "id": "HB-77-open-models-threshold",
  "title": "Open model이 임계점을 넘다: 비용·지연 경제학·one-line swap",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-09",
  "chapter": "CH-77",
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

# Open model이 임계점을 넘다: 비용·지연 경제학·one-line swap

Open weight model을 agent harness에 넣을지 말지는 더 이상 "성능이 부족하지 않을까"의 질문이 아니라 "어느 task에 어느 모델을 붙일 것인가"라는 라우팅 질문으로 바뀌었다. LangChain이 Deep Agents harness 평가를 통해 보고한 바에 따르면, GLM-5나 MiniMax M2.7 같은 open model이 file operation, tool use, instruction following 같은 core agent task에서 closed frontier model과 비슷한 수준에 도달했고, 그 비용과 지연은 한 자릿수 배수만큼 낮다 [src: open-models-have-crossed-a-threshold]. 이 챕터는 그 임계점(threshold)을 "model gateway"라는 운영 관점에서 다룬다. 즉, 한 줄로 모델을 바꾸는 메커니즘, 그것이 가능하게 하는 경제학, 그리고 그 swap을 production에서 안전하게 만드는 harness의 책임이 무엇인지를 설명한다.

## 핵심 개념 (Mental Model)

핵심 mental model은 세 축으로 압축된다: **cost, latency, task performance**. builder와 고객이 open model을 검토할 때 실제로 따지는 것이 이 세 가지다 [src: open-models-have-crossed-a-threshold]. 이상적으로는 모든 task에 가장 똑똑한 frontier model을 최고 reasoning level로 돌리고 싶지만, 두 제약(cost와 latency)이 그걸 비현실적으로 만든다. 보고된 바로는 closed frontier model이 high-throughput workload에서 8~10배 더 비쌀 수 있고, interactive 제품이 요구하는 응답속도에는 종종 너무 느리다 [src: open-models-have-crossed-a-threshold].

여기서 임계점의 의미는 "open model이 모든 면에서 frontier를 이겼다"가 아니다. 보고된 eval은 오히려 미묘하다: open model GLM-5는 correctness 0.64, frontier인 Claude Opus는 0.68로 작은 격차이지만, conversation 같은 일부 카테고리에서는 모델별 편차가 크다 [src: open-models-have-crossed-a-threshold]. 임계점의 진짜 의미는 **tool calling이 신뢰할 만하고 instruction following이 일관적이어서, agentic harness 안에서 "사용 가능(usable)"해졌다**는 것이다 [src: open-models-have-crossed-a-threshold]. 즉 모델을 게이트하는 기준은 절대 지능이 아니라 "harness 안에서 reliably tool을 호출하고 구조화된 지시를 따르며 file을 다룰 수 있는가"이다.

두 번째 mental model은 **모델을 교체 가능한 부품으로 본다**는 점이다. 같은 open model이 여러 provider를 통해 제공되며(예: GLM-5는 Baseten, Fireworks, 또는 self-host용 Ollama로 동일하게 쓸 수 있음), harness와 task는 그대로 둔 채 infrastructure만 바꿀 수 있다 [src: open-models-have-crossed-a-threshold]. 이것이 "model gateway"의 본질이다: 모델 식별자(`provider:model`)를 설정값으로 다루고, harness가 모델별 차이를 흡수한다.

세 번째 mental model은 **단일 task에 단일 모델을 고정할 필요가 없다**는 것이다. frontier model로 planning하고 open model로 execution하는 식의 혼합 패턴이 가능하며, 이를 위해 mid-session에 모델을 바꾸는 메커니즘이 도입되었다 [src: open-models-have-crossed-a-threshold]. autonomy·권한 게이트 자체는 본 핸드북 Part 3/Part 6 정본을 따르되, 여기서는 "어느 모델을 언제"라는 라우팅 결정만 다룬다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph App["애플리케이션 / Task"]
        T[Agent task: file ops, tool use, instruction following]
    end
    subgraph GW["Model Gateway (harness 책임)"]
        ID["model 식별자\nprovider:model"]
        ADJ1["model identity injection\n(name/provider/ctx/modalities)"]
        ADJ2["context management\n(compression/offload/summarize 임계 적응)"]
        ADJ3["unsupported modality 비활성화"]
    end
    subgraph PROV["Inference Providers"]
        B[Baseten]
        F[Fireworks]
        G[Groq]
        OR[OpenRouter]
        OL["Ollama (cloud/local)"]
        VL[vLLM 자가호스팅]
    end
    T --> ID
    ID --> ADJ1 --> ADJ2 --> ADJ3
    ADJ3 --> B & F & G & OR & OL & VL
    B -.GLM-5.-> M1[(open model)]
    OR -.MiniMax M2.7.-> M2[(open model)]
```

같은 task가 model gateway를 통과하면서, harness가 모델 식별자를 받아 system prompt에 모델 정체성을 주입하고, 그 모델의 실제 context window에 맞춰 압축/오프로드/요약 임계를 조정하며, 지원하지 않는 modality를 끄고, 마지막으로 provider 인프라로 라우팅한다 [src: open-models-have-crossed-a-threshold]. 같은 모델이라도 provider만 바꿔 latency/throughput 제약에 맞출 수 있다는 점이 이 다이어그램의 핵심이다 [src: open-models-have-crossed-a-threshold].

## 코드 워크스루 (annotated)

아래는 보고된 one-line swap 패턴이다. 정확한 import 경로/식별자 문법은 SDK 버전에 의존하므로, 시그니처 수준의 디테일은 공식 docs 캐싱이 필요한 discovery-only 항목으로 간주한다.

```python
# pip install langchain-baseten
from deepagents import create_deep_agent

# GLM-5을 Baseten provider로 라우팅 — 모델은 식별자 한 줄로 결정된다
agent = create_deep_agent(model="baseten:zai-org/GLM-5")
```

위 코드의 핵심은 `create_deep_agent(model=...)`에 `provider:model` 형태의 식별자 한 줄만 넘기면 된다는 점이다. 그 외 harness가 context window 감지, 미지원 modality 비활성화, system prompt에 모델 정체성 주입을 알아서 처리한다고 보고된다 [src: open-models-have-crossed-a-threshold].

```python
# pip install langchain-openrouter
from deepagents import create_deep_agent

# 동일 API, provider/model만 교체 — task 코드는 손대지 않는다
agent = create_deep_agent(model="openrouter:minimax/minimax-m2.7")
```

provider를 OpenRouter로, 모델을 MiniMax M2.7로 바꿔도 호출부 형태는 동일하다. 즉 모델 선택이 코드 구조가 아니라 **설정값**이라는 점이 보고된 패턴의 핵심이다 [src: open-models-have-crossed-a-threshold]. 같은 GLM-5을 `baseten:zai-org/GLM-5`, `fireworks:fireworks/glm-5`, 또는 self-host용 `ollama:glm-5`로 표현할 수 있어, 동일 모델·동일 harness·다른 인프라를 선택할 수 있다 [src: open-models-have-crossed-a-threshold].

```bash
# eval suite를 model group 단위로 돌려 open vs frontier를 동일 채점으로 비교
pytest tests/evals --model-group open
pytest tests/evals --model baseten:zai-org/GLM-5
```

위 명령은 보고된 DIY eval 흐름이다. CI가 52개 모델을 group으로 묶어 돌리며 그 안에 `open` group이 있다고 보고된다 [src: open-models-have-crossed-a-threshold]. 같은 task·같은 grading criteria로 모델을 비교할 수 있다는 점이 model gateway 결정을 데이터 기반으로 만든다 [src: open-models-have-crossed-a-threshold]. eval 메커니즘 자체의 정본은 Part 8을 참조한다(여기서는 모델 선택 근거로만 인용).

```text
# mid-session 모델 교체 (Deep Agents CLI)
/model    # 슬래시 커맨드로 현재 세션 모델 전환
```

CLI에서는 `ConfigurableModelMiddleware`라는 middleware로 세션을 재시작하지 않고 모델을 중간에 바꿀 수 있다고 보고된다. 이는 "frontier로 planning → open으로 execution" 같은 패턴을 가능하게 한다 [src: open-models-have-crossed-a-threshold]. 정확한 middleware 클래스 시그니처/파라미터는 SDK 버전에 묶이므로 공식 docs 캐싱이 필요한 discovery-only 항목이다.

## 결정 표 · Use-When / Avoid-When

| 상황 | 권장 선택 | 근거 |
| --- | --- | --- |
| high-throughput / 비용이 지배적 | open model (예: MiniMax M2.7, GLM-5) | 보고된 바로 closed가 8~10x 비쌀 수 있음 [src: open-models-have-crossed-a-threshold] |
| latency-sensitive interactive 제품 | 전문 inference provider 위 open model | 보고된 OpenRouter 데이터상 GLM-5/Baseten이 더 낮은 latency·높은 tok/s [src: open-models-have-crossed-a-threshold] |
| core agent task (file ops, tool use, instruction following) | open model이 viable | eval에서 frontier와 유사 점수 보고 [src: open-models-have-crossed-a-threshold] |
| private/on-prem 요구 | Ollama / vLLM 자가호스팅 | fully local·private 실행 가능 보고 [src: open-models-have-crossed-a-threshold] |
| planning + execution 혼합 | frontier로 plan, open으로 execute | runtime model swapping 패턴 보고 [src: open-models-have-crossed-a-threshold] |
| conversation 비중이 큰 품질 민감 task | frontier 또는 모델별 카테고리 검증 후 결정 | conversation 카테고리에서 모델별 편차가 큼 [src: open-models-have-crossed-a-threshold] |
| 모델 선택 근거가 필요할 때 | 동일 grading의 eval group 비교 | `--model-group`으로 동일 task 비교 가능 보고 [src: open-models-have-crossed-a-threshold] |

Avoid-When 요약: (1) 검증되지 않은 카테고리(특히 conversation처럼 편차 큰 영역)에서 비용만 보고 open으로 전면 전환하지 말 것 — 카테고리별 correctness를 먼저 확인 [src: open-models-have-crossed-a-threshold]. (2) eval 없이 "open=싸니까 항상 우월"로 일반화하지 말 것 — 보고된 결과는 early result이며 카테고리 의존적이다 [src: open-models-have-crossed-a-threshold]. (3) 권한·격리·autonomy 게이트를 모델 선택으로 대체하지 말 것 — 그건 Part 3/Part 6 정본의 책임이며 프롬프트/모델이 아니라 코드/테스트가 강제한다.

## Failure Modes & Troubleshooting

- **Context window mismatch.** open model은 frontier보다 작은 context를 가질 수 있다. 하드코딩된 기본 임계로 compaction을 돌리면 작은 context 모델이 넘치거나, 반대로 1M 모델을 과도하게 압축한다. 보고된 harness는 모델의 실제 context window에 맞춰 compression/offloading/summarization 임계를 적응시킨다 — 4K 모델은 Opus(1M)보다 더 공격적으로 compaction된다 [src: open-models-have-crossed-a-threshold]. 진단: 모델 교체 후 truncation/누락이 보이면 context 적응이 켜져 있는지 확인. durable execution/checkpoint 동작 자체는 CH-11 정본 참조.
- **Tool-calling format 차이.** open model은 tool-calling format과 failure mode가 frontier와 다르다. harness가 이 차이를 흡수한다고 보고되지만, harness 밖에서 직접 호출하면 tool call이 깨질 수 있다 [src: open-models-have-crossed-a-threshold]. 진단: tool call 실패 시 harness layer를 우회하지 않았는지 점검.
- **Modality 가정.** 모델이 지원하지 않는 modality를 task가 가정하면 실패한다. harness가 미지원 modality를 비활성화한다고 보고된다 [src: open-models-have-crossed-a-threshold]. 진단: 멀티모달 입력이 무시되면 해당 모델의 supported modalities를 확인.
- **모델 정체성 혼동.** 모델이 자기 정체성/한계를 모르면 잘못된 가정을 한다. harness는 system prompt에 name/provider/context limit/modalities를 runtime 주입한다고 보고된다 [src: open-models-have-crossed-a-threshold]. 진단: 모델이 잘못된 능력을 주장하면 identity injection 경로를 확인.
- **카테고리별 품질 함정.** 종합 correctness만 보고 배포하면, conversation처럼 편차 큰 카테고리에서 품질이 무너질 수 있다. 진단: 종합 점수가 아니라 per-category correctness로 의사결정 [src: open-models-have-crossed-a-threshold].
- **Provider 편차.** 같은 모델이라도 provider에 따라 latency/throughput이 다르다. 진단: 제약(비용 vs 지연)에 맞는 provider를 선택하고 OpenRouter류 성능 데이터로 검증 [src: open-models-have-crossed-a-threshold].

## Worked Example

매장 운영 OS의 한 agent task — "주간 매출 파일을 읽고 표준 포맷으로 요약해 저장"을 생각해 보자. 이 task는 file ops + tool use + 구조화된 instruction following 중심이고, 사용자에게 빠르게 응답해야 하는 interactive 대시보드 흐름이다.

1. **기준선 측정.** 먼저 동일 eval group으로 frontier와 open을 같은 채점 기준으로 비교한다. `pytest tests/evals --model-group open`으로 open group을, frontier group을 별도로 돌려 correctness·solve rate·step ratio를 본다 [src: open-models-have-crossed-a-threshold]. 보고된 수치 예시로 GLM-5는 file ops·unit test 카테고리에서 1.0에 가깝고 tool use도 높다 [src: open-models-have-crossed-a-threshold]. 이 task는 그 강점 카테고리와 정확히 겹친다.
2. **경제성 판단.** 이 흐름은 high-throughput·latency-sensitive다. 보고된 가격 맥락상 하루 10M 출력 토큰이면 Opus 기준 약 $250/day, MiniMax M2.7 기준 약 $12/day로 연 약 $87k 차이가 난다 [src: open-models-have-crossed-a-threshold]. latency도 보고된 OpenRouter 데이터상 GLM-5/Baseten이 평균 0.65s·70 tok/s로 frontier보다 빠르다 [src: open-models-have-crossed-a-threshold].
3. **one-line swap.** task 코드는 그대로 두고 모델 식별자만 `baseten:zai-org/GLM-5`로 지정한다. harness가 context window 감지·modality 비활성화·identity 주입을 처리한다 [src: open-models-have-crossed-a-threshold].
4. **혼합 라우팅(선택).** 만약 "이번 주 이상치 원인 분석"처럼 planning 비중이 큰 단계가 끼면, CLI의 `/model` 또는 `ConfigurableModelMiddleware`로 그 단계만 frontier로 올렸다가 execution에서 다시 open으로 내린다 [src: open-models-have-crossed-a-threshold].
5. **provider 선택.** on-prem/프라이버시가 필요하면 동일 모델을 `ollama:glm-5`로 self-host하고, latency가 더 급하면 다른 provider로 바꾼다 — task와 harness는 불변 [src: open-models-have-crossed-a-threshold].

결과적으로 이 task는 품질 임계를 통과하는 open model로 운영비를 크게 낮추면서, 카테고리별 eval로 안전성을 확보하고, 필요 시 planning 구간만 frontier로 끌어올리는 혼합 전략을 취한다. 이 모든 선택이 코드 재작성이 아니라 **model gateway 설정**으로 이뤄진다는 점이 임계점 이후의 운영 방식이다 [src: open-models-have-crossed-a-threshold].

## 근거 (Sources)
- [src: open-models-have-crossed-a-threshold]
