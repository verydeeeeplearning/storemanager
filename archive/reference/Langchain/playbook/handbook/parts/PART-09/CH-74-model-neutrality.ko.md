```json
{
  "id": "HB-74-model-neutrality",
  "title": "모델 경계의 경제학: Model Neutrality 멘탈 모델",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-09",
  "chapter": "CH-74",
  "topic_tags": [
    "model_gateway"
  ],
  "local_contract_refs": [],
  "source_refs": [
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

# 모델 경계의 경제학: Model Neutrality 멘탈 모델

에이전트를 production에 올리려는 팀이 가장 먼저 마주치는 전략적 결정은 "어떤 모델을 쓸까"가 아니라 "내 비즈니스 로직을 어디에 묶을까"이다. 모델 한 개를 고르는 것은 분기마다 되돌릴 수 있지만, 비즈니스 로직이 사는 harness(오케스트레이션 계층)를 특정 벤더의 SDK에 묶으면 그 결정은 몇 년을 따라온다. 이 챕터는 LangChain의 model-neutrality 논거를 멘탈 모델로 정리한다. 핵심 주장은 단순하다 — 클라우드 시대의 lock-in이 storage/compute 같은 commodity가 아니라 tooling 계층에서 일어났듯, 모델 시대의 lock-in도 token이 아니라 harness 계층에서 일어난다. 그러므로 방어선은 모델 선택이 아니라 **중립적 harness**다 [src: model-neutrality].

## 핵심 개념 (Mental Model)

이 논거의 뼈대는 클라우드 시대와의 구조적 유사성(structural analogy)이다. 하이퍼스케일러는 storage/network/compute라는 commodity를 팔았고, bytes-on-disk 수준에서 AWS storage와 GCP storage는 사실상 구별되지 않는 제품이다. commodity는 그 자체로 고객을 묶을 수 없기 때문에, 벤더는 한 계층 위인 **tooling**(CloudFormation, ARM templates, Vertex)에서 lock-in을 건다. 이 tooling은 경쟁사의 best-in-class 기능을 동등하게(at parity) 지원할 내재적 동기가 없다 — 지원하면 떠나기만 쉬워지기 때문이다 [src: model-neutrality]. Terraform이 존재한 이유가 바로 이 tooling-layer lock-in을 한 계층 위의 중립적 추상화로 풀자는 것이었다.

모델 시대에서 이 구조가 그대로 재연된다. labs는 token을 판다. token은 commodity이고 점점 더 그렇다 — frontier 모델 간 격차가 좁아지고, open-weight 모델이 빠르게 따라잡으며, price-per-million-tokens는 2년간 꾸준히 하락했다 [src: model-neutrality]. commodity만으로 묶을 수 없으니 labs의 다음 수는 **harness에서 포획**하는 것이고, Claude Agent SDK, OpenAI Agents API, Vertex AI Agent Builder가 동시에 같은 모양으로 그 수를 두고 있다. 오케스트레이션 계층을 그들이 소유하면, 더 좋고 싸고 적합한 모델이 다른 곳에 있어도 당신은 그들의 token을 계속 소비한다.

여기서 가장 중요한 비대칭이 나온다. **harness lock-in은 model lock-in보다 풀기가 더 어렵다. harness가 곧 비즈니스 로직이 사는 곳이기 때문이다** [src: model-neutrality]. 모델을 바꾸는 것은 endpoint 하나를 바꾸는 일에 가깝지만, harness를 바꾸는 것은 비즈니스 로직 전체를 재작성하는 일이다.

그리고 model-neutrality가 cloud-neutrality보다 더 중요한 세 가지 이유가 있다 [src: model-neutrality]. 첫째, **변화 속도(rate of change)가 근본적으로 다르다.** 애플리케이션을 AWS에서 GCP로 옮기는 일은 계약 갱신이나 장애 때, 길어야 몇 년에 한 번 일어난다. 그러나 labs는 매 분기, 종종 매월 서로를 leapfrog한다. 한 벤더에 묶인 팀은 장애·가격뿐 아니라 매번의 다음 도약에서 배제된다. 둘째, **모델은 선택적으로 commoditize된다.** 기본 추론·일반 Q&A·요약 같은 쉬운 차원에서는 차별성이 사라지지만 모든 곳에서 그렇진 않다 — 보고된 바로는 coding은 Anthropic, multimodal은 OpenAI가 앞서며 순위는 몇 달마다 바뀐다 [src: model-neutrality]. 따라서 실제 production 에이전트의 정답은 종종 **하나의 workflow 안에서 task별로 오늘 가장 잘하는 모델로 라우팅**하는 것이고, 이는 편을 들지 않는 harness에서만 가능하다. 셋째, **open-weight 모델이 실재하는 선택지다.** Mistral, DeepSeek, Qwen의 self-hosting은 "사설 클라우드 운영"이 결코 그러지 못했던 방식으로 신뢰 가능하다 [src: model-neutrality].

마지막으로 클라우드 시대에 없던 한 층이 더 있다. cloud-neutrality는 계약 갱신이나 장애 때 한 번 현금화하는 것이었지만, **model-neutrality는 단일 에이전트 실행(single agent run) 중에 행사된다** — coding step엔 Claude, image step엔 GPT, 한 provider가 rate-limit하면 실행 도중 failover, 비싼 모델이 정당화되지 않는 곳에선 싼 모델로 강등. 즉 "cloud neutrality는 계약에서 멈췄지만, agent neutrality는 요청을 따라가야 한다" [src: model-neutrality].

## 아키텍처 다이어그램 (mermaid/ascii)

중립적 harness가 비즈니스 로직과 provider 사이에 끼는 위치를 그리면 다음과 같다.

```mermaid
flowchart TD
    BL["비즈니스 로직 (Agent 정의)\n— 단일 정의, provider 무지(provider-agnostic)"]
    NH["Neutral Harness\n(open-source · multi-model · profile-aware)"]
    BL --> NH
    NH -->|coding step| C["Claude"]
    NH -->|multimodal step| G["GPT / Gemini"]
    NH -->|cost-sensitive step| O["open-weight\n(Mistral/DeepSeek/Qwen, self-hosted)"]
    NH -. "rate-limit 시 mid-run failover" .-> C
    NH -. "실행 도중 재라우팅" .-> G
```

벤더-소유 harness와 중립 harness의 lock-in 경로를 대비하면 비대칭이 드러난다.

```text
[벤더-소유 harness]                    [중립 harness]
 business logic                         business logic
      |                                      |
 ┌────▼─────────────┐               ┌────────▼────────────┐
 │ Lab SDK (closed) │  ← lock-in    │ neutral layer (OSS) │  ← 떠날 권리
 └────┬─────────────┘   여기서       └────────┬────────────┘
      |                  발생                  |  (편을 들지 않음)
 same lab's tokens                  any backend, task별 라우팅
```

핵심은 lock-in이 token(commodity)이 아니라 그 위 harness 계층에서 발생한다는 점이다 [src: model-neutrality].

## 코드 워크스루 (annotated)

아래는 "중립 harness" 멘탈 모델을 **개념적으로** 보여주는 의사코드다. 정확한 클래스/메서드 시그니처는 이 article의 범위가 아니므로(블로그는 패턴 증거이지 normative API가 아님), 실제 API는 공식 docs 캐싱이 필요하다(discovery-only). deep agents의 런타임 메커니즘 정본은 Part 3, durable execution/checkpoint 정본은 CH-11을 참조하라.

```python
# 개념 의사코드 — 정확한 시그니처 아님 (discovery-only)
# 하나의 agent 정의가 provider를 모른 채로 작성된다.
agent = build_agent(
    instructions="...",     # 비즈니스 로직: provider-agnostic
    tools=[...],
)

# task별로 '오늘 최선'의 모델을 바인딩 — harness가 추상화를 소유.
route = {
    "coding":     "claude",        # 보고된 강점: coding
    "multimodal": "gpt",           # 보고된 강점: multimodal
    "bulk":       "qwen-selfhost", # cost 최적화: open-weight, 방화벽 내부
}

# 단일 run 안에서 step마다 라우팅 + mid-run failover.
for step in agent.run(task):
    model = pick(route, step.kind)      # task→model
    try:
        step.execute(model)
    except RateLimited:
        step.execute(fallback(model))   # 실행 도중 failover
```

이 코드의 의도는 세 가지다. (1) `build_agent`로 만든 **하나의 정의**가 어떤 backend에도 묶이지 않는다 — 어떤 provider도 추상화를 소유하지 않기 때문이다. (2) `route` 테이블은 task를 오늘 가장 잘하는 모델에 매핑하되 순위가 바뀌면 테이블만 고친다. (3) `except RateLimited` 분기는 cloud-neutrality엔 없던 **단일 run 중 failover**를 표현한다. 이 세 속성(단일 정의·task별 라우팅·mid-run failover)이 model-neutrality가 한 run 안에서 행사된다는 주장을 코드로 옮긴 것이다 [src: model-neutrality].

여기서 "profile-aware"가 결정적이다. 중립성은 모든 모델이 교체 가능한 척할 의무가 아니다. frontier 모델마다 personality, prompt 패턴, tool-calling 스타일이 다르고 일반화되지 않는다 [src: model-neutrality]. 좋은 중립 harness는 model profile을 노출해 각 모델의 강점을 착취하게 하되 어느 하나에도 포획되지 않게 한다 — "떠날 권리이지 평탄화의 요구가 아니다." 따라서 `pick()`은 lowest-common-denominator로 깎는 함수가 아니라 profile을 활용하는 함수여야 한다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use neutral harness | Avoid / 주의 |
|---|---|---|
| production 에이전트에서 task별 강점이 갈릴 때(coding vs multimodal) | ✅ task별 라우팅으로 오늘 최선을 취함 [src: model-neutrality] | 단일 벤더 harness는 경쟁 모델을 first-class로 안 만듦 |
| labs가 분기/월 단위로 leapfrog하는 환경 | ✅ 다음 도약마다 갈아탈 수 있음 [src: model-neutrality] | 한 벤더 고정 시 매 도약에서 배제 |
| open-weight를 방화벽 내부에서 섞고 싶을 때 | ✅ closed+open 혼합, cost로 라우팅 [src: model-neutrality] | lab SDK는 self-host 모델을 동등 지원할 동기 없음 |
| 가격 협상력·장애 failover가 필요할 때 | ✅ "떠남"이 credible해야 협상·failover 성립 [src: model-neutrality] | 단일 벤더 스택엔 둘 다 없음 |
| 코드 감사·투명성이 요구될 때 | ✅ open source: 모든 라인을 읽을 수 있음 [src: model-neutrality] | lab이 낸 closed-source는 marketing과 무관하게 중립 아님 |
| 단순 PoC, 단일 모델로 충분, 수명 짧음 | △ 중립 추상화 오버헤드가 과할 수 있음 | 단, PoC가 production으로 굳으면 harness가 비즈니스 로직 되어 풀기 어려움 [src: model-neutrality] |
| "모든 모델을 동일하게" 평탄화하려는 요구 | ❌ 중립성은 평탄화가 아님 | profile별 강점을 버리면 각 모델의 가치를 잃음 [src: model-neutrality] |

"중립 harness"의 정의는 세 가지를 모두 충족해야 한다 — open source, multi-model out of the box, profile-aware [src: model-neutrality]. 이 중 하나라도 빠지면 위 Use-When의 이점이 무너진다.

## Failure Modes & Troubleshooting

- **Harness 캡처(가장 비싼 실패).** token 가격만 보고 harness를 lab SDK에 묶으면, 정작 비즈니스 로직이 그 SDK에 captive가 된다. 증상: "모델은 언제든 바꿀 수 있다"고 믿지만 막상 바꾸려니 오케스트레이션 전체를 재작성해야 함. harness lock-in이 model lock-in보다 풀기 어렵다는 본질 때문이다 [src: model-neutrality]. 처방: 비즈니스 로직을 provider-agnostic 정의로 유지하고 모델 바인딩을 한 계층 분리.

- **거짓 중립(closed-source를 중립으로 오인).** lab이 낸 프레임워크가 "multi-model 지원"을 marketing해도, 경쟁 모델을 동등하게 잘 돌릴 상업적 동기가 없다. CloudFormation이 GCP 리소스를 동등 provision할 이유가 없었던 것과 같다 [src: model-neutrality]. 처방: open source 여부(모든 라인 가독성)와 경쟁 backend의 first-class 여부를 실측.

- **평탄화 함정(lowest-common-denominator).** 중립성을 "모든 모델 교체 가능"으로 해석해 공통 분모로 깎으면, 각 모델의 prompt 패턴·tool-calling 강점을 잃는다 [src: model-neutrality]. 처방: profile-aware 경로로 모델별 강점을 노출·착취.

- **계약-수준 사고로 멈춤.** cloud-neutrality처럼 "갱신 때 한 번 정산"으로 사고하면 단일 run 중의 step별 라우팅·mid-run failover 기회를 놓친다 [src: model-neutrality]. 처방: neutrality를 요청 경로(per-request)로 끌어내림.

- **commodity 추적 누락.** price-per-million-tokens 하락과 순위 변동을 모니터링하지 않으면 "오늘 최선" 라우팅 테이블이 낡는다 [src: model-neutrality]. 처방: 라우팅 테이블을 데이터로 주기 갱신(이 챕터는 EVIDENCE 한정 — 특정 벤더 수치는 보고된 결과로만 취급).

## Worked Example

가상의 자영업 운영 에이전트가 매일 (a) 영수증 OCR(multimodal), (b) 재고 발주 코드 생성/수정(coding), (c) 대량 리뷰 요약(bulk·cost 민감) 세 종류 step을 돈다고 하자.

1. **순진한 선택.** 한 lab SDK 위에 전부 올린다. 처음엔 빠르다. 그러나 비즈니스 로직(발주 규칙, 승인 흐름)이 그 SDK에 박힌다. 다음 분기 경쟁사가 coding에서 leapfrog해도 갈아타려면 오케스트레이션을 재작성해야 한다 — harness가 비즈니스 로직이라 풀기 어렵다 [src: model-neutrality].

2. **중립 선택.** open-source·multi-model·profile-aware harness 위에 **하나의 agent 정의**를 둔다. step 종류별로 라우팅한다: OCR→multimodal 강자, 발주 코드→coding 강자, 리뷰 요약→self-host open-weight로 cost 절감. 순위가 바뀌면 라우팅 테이블만 고친다 [src: model-neutrality].

3. **단일 run 중 행사.** 발주 코드 step에서 coding 모델이 rate-limit을 던지면, 같은 run 안에서 fallback 모델로 failover한다. 이는 cloud-neutrality엔 없던, 요청을 따라가는 neutrality다 [src: model-neutrality].

4. **결과.** 가격 협상에서 "떠남"이 credible하므로 단가 압박이 가능하고, 장애 때 failover가 이론이 아니다. 동시에 profile-aware라 각 모델의 강점을 깎지 않고 착취한다 [src: model-neutrality]. (참고: managed/deploy/fleet 같은 플랫폼 운영 측면은 Part 10, eval 메커니즘은 Part 8을 정본으로 본다.)

이 예제의 교훈은 article의 결론과 같다: 하이퍼스케일러는 commodity를 팔고 tooling에서 묶었고, labs는 commodity를 팔고 harness에서 묶으려 한다. Terraform이 한 계층 위 중립 layer로 클라우드 시대를 이겼듯, **open·multi-model·profile-aware harness가 모델 시대의 등가 해답**이다 — 다만 이번 전환은 한 자릿수 빠르고, 틀렸을 때의 비용도 그만큼 빨리 복리로 불어난다 [src: model-neutrality].

## 근거 (Sources)
- [src: model-neutrality]
