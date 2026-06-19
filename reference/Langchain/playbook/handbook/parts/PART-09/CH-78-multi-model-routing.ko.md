```json
{
  "id": "HB-78-multi-model-routing",
  "title": "Multi-model 라우팅과 runtime model swapping",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-09",
  "chapter": "CH-78",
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
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/model-neutrality/article.md",
      "url": "https://www.langchain.com/blog/model-neutrality",
      "title": "model-neutrality",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Multi-model 라우팅과 runtime model swapping

production agent에서 "어떤 모델을 쓸 것인가"는 더 이상 한 번 고르고 끝나는 빌드타임 결정이 아니다. closed frontier 모델과 open-weight 모델의 성능 격차가 핵심 agent 작업(file operations, tool use, instruction following)에서 빠르게 좁혀지면서, 같은 워크플로 안에서도 task마다 cost·latency·정확도가 가장 좋은 모델로 갈아끼우는 것이 합리적 기본값이 되었다 [src: open-models-have-crossed-a-threshold]. 이 챕터는 그 갈아끼움을 가능케 하는 두 축 — (1) 모델을 일급(first-class)으로 교체 가능하게 만드는 **neutral harness 아키텍처**와 (2) 세션을 재시작하지 않고 실행 중에 모델을 바꾸는 **runtime model swapping** — 을 다룬다. 정확한 함수 시그니처·CLI 플래그는 블로그 근거에서 확인 가능한 범위까지만 사실로 적고, 나머지는 discovery-only 플래그로 명시한다.

## 핵심 개념 (Mental Model)

multi-model 라우팅의 출발점은 "모델은 commodity, harness는 lock-in 지점"이라는 인식이다. foundation lab들은 토큰(commodity)을 팔되, 비즈니스 로직이 사는 orchestration 레이어(harness)에서 고객을 붙잡으려 한다 — Claude Agent SDK, OpenAI Agents API, Vertex AI Agent Builder가 모두 같은 모양인 이유다 [src: model-neutrality]. 따라서 라우팅 능력의 전제 조건은 **neutral harness**다. 블로그는 이를 세 가지로 정의한다: open source(모든 코드를 읽을 수 있음), multi-model out of the box(같은 agent 정의로 모든 backend가 first-class), 그리고 profile-aware(모든 모델을 동일하게 취급하지 않고 각 모델의 강점·prompt 패턴·tool-calling 스타일을 노출) [src: model-neutrality].

여기서 결정적인 통찰은 neutrality의 **시간 단위**가 바뀌었다는 점이다. cloud neutrality는 계약 갱신이나 outage 때 한 번 행사하는 권리였지만, model neutrality는 **단일 agent run 안에서** 행사된다 — coding 스텝은 Claude, image 스텝은 GPT, provider가 rate-limit하면 실행 중간에 failover, 비싼 모델이 정당화되지 않는 구간에서는 더 싼 모델로 강등 [src: model-neutrality]. 즉 라우팅은 "request를 따라다니는" 행위다.

라우팅 결정을 떠받치는 신호는 세 가지다: **cost**, **latency**, **task performance**. 이상적으로는 모든 task에 가장 똑똑한 frontier 모델을 최고 reasoning 레벨로 쓰고 싶지만, cost와 latency라는 두 제약이 그것을 비현실적으로 만든다 — closed frontier 모델은 고-throughput 워크로드에서 8~10배 비쌀 수 있고, interactive 제품이 요구하는 응답 속도엔 종종 너무 느리다 [src: open-models-have-crossed-a-threshold]. 한편 task performance는 "전부 아니면 전무"가 아니다. 모델은 **선택적으로 commoditize**되고 있어서, basic reasoning·일반 Q&A·summarization 같은 쉬운 차원에서는 차별화가 사라지지만 coding이나 multimodal 같은 영역에서는 lab마다 우열이 갈리고 그 순위가 몇 달마다 바뀐다 [src: model-neutrality]. 그래서 "오늘 이 task에 가장 좋은 모델로 라우팅"이 정답이 된다.

마지막 mental model은 **harness가 모델 간 차이를 흡수한다**는 것이다. open 모델은 context window, tool-calling 포맷, failure mode가 closed frontier와 다른데, 좋은 harness는 이 차이를 런타임에 메운다 — 모델 정체성을 system prompt에 주입하고, context 관리(compression·offloading·summarization) 임계값을 하드코딩 대신 모델의 실제 context window에 맞춰 조정한다 [src: open-models-have-crossed-a-threshold]. 라우팅이 "한 줄 교체"로 끝나는 이유가 바로 이 흡수 레이어 덕분이다. (durable execution·checkpoint 정본은 CH-11, streaming/DeltaChannel은 CH-12, deep agents 런타임 메커니즘은 Part 3을 참조.)

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    Req[Agent run / 단일 request] --> Router{Routing policy<br/>cost · latency · task}
    Router -->|planning step| Frontier[Frontier 모델<br/>예: closed]
    Router -->|execution step| Open[Open 모델<br/>예: GLM-5 / MiniMax]
    Router -->|image/multimodal step| Alt[다른 강점 모델]

    Frontier --> Harness
    Open --> Harness
    Alt --> Harness

    subgraph Harness[Neutral Harness 흡수 레이어]
      ID[Model identity injection<br/>name·provider·ctx·modalities]
      CTX[Context mgmt 적응<br/>compress/offload/summarize 임계값]
      SWAP[Runtime model swapping<br/>ConfigurableModelMiddleware]
    end

    Harness --> Provider[Provider 추상화<br/>Baseten·Fireworks·Groq·OpenRouter·Ollama]
    Provider --> Infra[(동일 모델, 다른 인프라)]
```

```
[빌드타임]  create_deep_agent(model="provider:org/model")  ← 한 줄 교체
                 │
                 ▼
[런타임]    세션 진행 중 /model <new> ──▶ ConfigurableModelMiddleware
                 │                              │
            (frontier로 planning)          (open으로 execution)
                 └──────────── 같은 세션·같은 상태 ───────────┘
```

위 다이어그램의 핵심은 두 층이다: provider 추상화 층(같은 모델을 여러 provider로 노출)과 harness 흡수 층(모델별 차이를 런타임에 보정). 같은 open 모델이 여러 provider를 통해 제공되므로 제약에 맞는 인프라를 골라 같은 harness로 돌릴 수 있다 [src: open-models-have-crossed-a-threshold].

## 코드 워크스루 (annotated)

먼저 **빌드타임 모델 교체**. 블로그는 open 모델로 바꾸는 것이 한 줄 변경이라고 명시한다 [src: open-models-have-crossed-a-threshold].

```python
# pip install langchain-baseten
from deepagents import create_deep_agent

# 같은 agent 정의, model 문자열만 교체
agent = create_deep_agent(model="baseten:zai-org/GLM-5")
```

위 `model` 인자는 `provider:org/model` 형태의 문자열이다. 같은 GLM-5라도 `baseten:zai-org/GLM-5`, `fireworks:fireworks/glm-5`, 자가호스팅용 `ollama:glm-5`처럼 provider만 바꿔 같은 harness로 돌릴 수 있다 — 같은 모델, 같은 harness, 다른 인프라다 [src: open-models-have-crossed-a-threshold]. 다른 provider 예시로 MiniMax는 `openrouter:minimax/minimax-m2.7` 형태가 블로그에 등장한다 [src: open-models-have-crossed-a-threshold].

이 한 줄이 동작하는 이유는 harness가 나머지를 처리하기 때문이다: 모델의 context window 크기를 감지하고, 지원하지 않는 modality를 비활성화하며, system prompt에 올바른 정체성을 주입한다 [src: open-models-have-crossed-a-threshold]. 정확한 감지 API·내부 필드명은 블로그에 없으므로 공식 docs 캐싱 필요(discovery-only)다.

다음은 **runtime model swapping**. 블로그는 세션 재시작 없이 mid-session 모델 전환을 위해 `ConfigurableModelMiddleware`라는 middleware를 도입했다고 명시한다 [src: open-models-have-crossed-a-threshold].

```text
# Deep Agents CLI 세션 중 (대화형)
> /model <provider:org/model>     # 슬래시 커맨드로 mid-session 전환
```

`/model` 슬래시 커맨드는 실행 중인 agent를 멈추지 않고 모델을 바꾼다. 이를 통해 "frontier 모델로 planning을 시작한 뒤 더 싼 open 모델로 execution"하는 패턴이 가능하다 [src: open-models-have-crossed-a-threshold]. 이 swapping 능력은 Deep Agents CLI에서 제공된다고 명시되며, `ConfigurableModelMiddleware`의 정확한 생성자 인자·상태 보존 메커니즘은 블로그가 클래스 존재만 언급하므로 공식 docs 캐싱 필요(discovery-only)다.

마지막으로 라우팅 결정을 데이터로 뒷받침하는 **eval 실행** 패턴이다. CI가 52개 모델을 그룹으로 묶어 같은 평가 스위트를 돌리고, `open` 그룹을 모든 eval 워크플로에서 실행한다고 한다 [src: open-models-have-crossed-a-threshold].

```text
# open 모델 그룹 전체에 eval 실행
pytest tests/evals --model-group open

# 특정 모델 하나만 실행
pytest tests/evals --model baseten:zai-org/GLM-5
```

같은 task·같은 grading 기준으로 open 모델끼리, 그리고 closed frontier와 비교할 수 있게 해준다 [src: open-models-have-crossed-a-threshold]. 단, eval **메커니즘의 정본**은 Part 8이며 여기서는 라우팅 의사결정의 입력으로만 다룬다. 위 명령은 블로그에 그대로 등장하지만, 다른 플래그·전체 CLI 표면은 discovery-only다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use (이렇게) | Avoid (이건 피하라) | 근거 |
| --- | --- | --- | --- |
| 고-throughput·latency 민감 워크로드 | open 모델로 라우팅(cost·latency 우위) | 모든 task에 frontier 최고 reasoning 고정 | cost 8~10x, latency gap [src: open-models-have-crossed-a-threshold] |
| coding/multimodal 등 강점이 갈리는 task | task별로 강한 모델 선택(profile-aware) | "모든 모델 동일" 가정으로 평탄화 | 선택적 commoditization [src: model-neutrality] |
| 단일 run 중 단계별 비용 최적화 | planning=frontier → execution=open swapping | 세션 재시작/별도 파이프라인 | runtime swapping 패턴 [src: open-models-have-crossed-a-threshold] |
| provider rate-limit/outage | mid-execution failover | 단일 vendor 고정 | request 따라가는 neutrality [src: model-neutrality] |
| 라우팅 정책 수립 | eval로 cost/정확도 측정 후 결정 | vibes로 모델 선택 | 같은 grading 비교 [src: open-models-have-crossed-a-threshold] |
| harness 선택 | open·multi-model·profile-aware harness | lab이 만든 closed harness | harness lock-in 회피 [src: model-neutrality] |
| 프라이버시·규제 요건 | 자가호스팅 open 모델(방화벽 뒤) | API-only 단일 provider 종속 | open-weight 실현 가능 [src: model-neutrality] |

핵심 휴리스틱: "정당화되지 않는 곳에서 비싼 모델을 쓰지 마라(drop to cheaper)" + "더 좋은 모델이 나오면 즉시 갈아탈 수 있게 두어라(right to switch)" [src: model-neutrality].

## Failure Modes & Troubleshooting

**1) 모델 정체성 누락으로 인한 헛발질.** 모델이 자기 context limit·지원 modality를 모르면 잘못된 가정으로 동작한다. harness는 system prompt에 name·provider·context limit·modality를 패치해 "agent가 자신이 무엇이고 무엇을 할 수 있는지" 알게 한다 [src: open-models-have-crossed-a-threshold]. 증상: 지원하지 않는 modality 호출, context 초과. 대응: identity injection이 활성인지 확인.

**2) 작은 context window에서의 폭주.** open 모델은 context window가 작을 수 있는데, compaction 임계값이 하드코딩이면 잘림/누락이 난다. harness는 임계값을 모델 실제 window에 맞춰 적응시킨다 — 4K 모델은 1M 모델보다 훨씬 공격적으로 compaction한다 [src: open-models-have-crossed-a-threshold]. 대응: 모델 교체 시 context 관리가 자동 적응하는지 검증. (harness 내부 압축 정본은 CH-22.)

**3) tool-calling 포맷·failure mode 차이.** open 모델은 tool-calling 포맷과 failure mode가 frontier와 다르다 [src: open-models-have-crossed-a-threshold]. 증상: tool 호출 파싱 실패, 비효율적 step 증가. 진단 신호: step ratio·tool call ratio가 1.0을 크게 상회하면 over-budget(덜 효율적)이라는 뜻이다 — 보고된 결과(reported)로 GLM-5는 correctness 0.64, step ratio 1.02 수준이었다 [src: open-models-have-crossed-a-threshold]. 대응: 같은 eval로 회귀 측정.

**4) provider별 성능 편차를 모델 탓으로 오인.** 같은 모델도 provider마다 latency·throughput이 다르다. 보고된 결과(reported)로 GLM-5 on Baseten은 평균 0.65s·70 tok/s로, Claude Opus 4.6의 2.56s·34 tok/s와 대비됐다 [src: open-models-have-crossed-a-threshold]. 대응: 모델이 아니라 provider를 바꿔 인프라 제약에 맞춰라 [src: open-models-have-crossed-a-threshold].

**5) harness lock-in에 라우팅 능력이 잠식됨.** closed harness는 경쟁 모델을 first-class로 돌릴 상업적 동기가 없다 — CloudFormation이 GCP를 parity로 프로비저닝하지 않았듯, lab harness도 경쟁 모델을 잘 돌게 만들 이유가 없다 [src: model-neutrality]. 증상: "multi-model 지원"이라지만 비주력 모델은 2등 시민. 대응: open·multi-model·profile-aware harness를 택하라 [src: model-neutrality].

## Worked Example

시나리오: 내부 코딩 agent 워크플로의 단위 토큰 비용을 줄이되 품질 저하는 막는다.

1. **현황 측정.** 같은 eval 스위트를 frontier와 open 그룹에 돌린다. `pytest tests/evals --model-group open` 결과를 frontier 실행과 같은 grading으로 비교한다 [src: open-models-have-crossed-a-threshold]. 보고된 결과(reported)에서 closed frontier는 correctness 약 0.61~0.68, open(GLM-5)은 0.64로 core agent task에서 근접했다 [src: open-models-have-crossed-a-threshold].

2. **라우팅 정책 설계.** "추론·계획이 어려운 단계는 frontier, 결정론적 실행 단계는 open"으로 단계별 분리한다. cost 맥락: 하루 10M 출력 토큰 앱이 Opus 4.6에서 약 $250/day인데 MiniMax M2.7에서는 약 $12/day, 연 약 $87k 차이라는 보고된 수치(reported)가 의사결정 근거가 된다 [src: open-models-have-crossed-a-threshold].

3. **빌드타임 교체.** execution 경로의 기본 모델을 `create_deep_agent(model="baseten:zai-org/GLM-5")`로 설정한다. harness가 context window·modality·identity를 자동 처리하므로 추가 배선은 없다 [src: open-models-have-crossed-a-threshold].

4. **runtime swapping 적용.** 세션을 frontier로 시작해 planning을 끝낸 뒤 `/model`로 open 모델로 전환해 execution을 진행한다 — `ConfigurableModelMiddleware`가 세션 재시작 없이 전환을 처리한다 [src: open-models-have-crossed-a-threshold].

5. **failover·neutrality 보강.** open provider가 rate-limit하면 같은 모델의 다른 provider(`fireworks:fireworks/glm-5`)로 바꾸거나 frontier로 mid-execution failover한다 — 이것이 request를 따라가는 model neutrality의 실제 행사다 [src: model-neutrality].

6. **회귀 가드.** 모델·라우팅 변경마다 eval을 재실행해 correctness·step ratio·tool call ratio를 추적, over-budget 회귀를 조기에 잡는다 [src: open-models-have-crossed-a-threshold]. (eval 메커니즘 정본은 Part 8, 평가→promotion 게이트는 Part 8 참조.)

결과적으로 같은 agent 정의 위에서 task별 최적 모델로 라우팅하면서, harness가 vendor lock-in을 흡수해 "더 좋은 모델이 나오는 매 분기마다 갈아탈 권리"를 보존한다 [src: model-neutrality].

## 근거 (Sources)
- [src: open-models-have-crossed-a-threshold]
- [src: model-neutrality]
