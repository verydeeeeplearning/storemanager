```json
{
  "id": "HB-67-efficient-verifiers",
  "title": "효율적 verifier: batch vs per-criterion·저렴한 모델(Harvey LAB)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-08",
  "chapter": "CH-67",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/designing-efficient-verifiers-for-legal-agents/article.md",
      "url": "https://www.langchain.com/blog/designing-efficient-verifiers-for-legal-agents",
      "title": "designing-efficient-verifiers-for-legal-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 효율적 verifier: batch vs per-criterion·저렴한 모델(Harvey LAB)

LLM-as-judge 기반 verifier는 eval 메커니즘(Part 8)의 핵심 부품이다. 그런데 "rubric criterion 하나당 LLM 호출 한 번"이라는 순진한 설계는 frontier 모델을 쓰는 순간 비용이 폭발한다. 한 task가 50개가 넘는 criterion을 갖는 법률 도메인에서는 task 한 건을 채점하는 데 수십 번의 API 호출이 들고, RL post-training처럼 rollout마다 verifier를 돌리면 그 비용이 다시 몇 배로 증폭된다 [src: designing-efficient-verifiers-for-legal-agents]. 이 챕터는 LangChain Labs와 Harvey가 LAB(Legal Agent Benchmark) 위에서 진행한 실험을 패턴 증거로 삼아, verifier 비용을 frontier 성능에 가깝게 유지하면서 줄이는 두 가지 레버 — **fewer tokens(batch scoring)** 와 **cheaper tokens(저렴한 모델)** — 를 다룬다. 수치는 모두 보고된 결과(reported)이며, 우리 Store OS의 eval gate를 설계할 때 차용할 아키텍처 패턴으로 읽는다.

## 핵심 개념 (Mental Model)

verifier를 한 줄로 정의하면 "agent output + criterion → pass/fail verdict를 내는 판정기"다. LAB은 사람 reviewer가 일하는 방식을 그대로 본떠서, 각 task에 통과해야 할 **criteria** 집합을 두고, criterion마다 개별 LLM judge가 `match_criteria`를 받아 `verdict`를 출력한다 [src: designing-efficient-verifiers-for-legal-agents]. 이 구조의 정확성은 좋지만 호출 수가 criterion 수에 비례해 선형으로 늘어난다는 비용 구조를 갖는다.

비용을 줄이는 레버는 두 축으로 분해된다 [src: designing-efficient-verifiers-for-legal-agents].

- **Fewer tokens = batch scoring.** criterion마다 호출하는 대신, task 하나에 대해 judge에게 전체 rubric을 주고 모든 requirement를 한 번에 라벨링하게 한다. 핵심 절감 원리는 agent output(긴 입력 컨텍스트)을 criterion 수만큼 반복 전송하지 않는다는 데 있다 — 동일 모델 기준 batch가 per-criterion보다 한 자릿수(order of magnitude) 더 싸다고 보고된다 [src: designing-efficient-verifiers-for-legal-agents].
- **Cheaper tokens = 저렴한 모델.** frontier verifier(reference로 Opus 4.7 per-criterion 사용) 대신 GPT-5.5, Sonnet 4.6, DeepSeek v4 Flash, Claude Haiku 4.5 같은 모델을 per-criterion·batch 두 모드로 비교한다 [src: designing-efficient-verifiers-for-legal-agents].

평가 지표는 단순 정확도가 아니라 **실패 방향(failure mode)** 을 구분한다는 점이 중요하다. agreement(Opus per-criterion 라벨과 얼마나 일치), false pass(Opus가 fail시킨 걸 통과시킴), false fail(Opus가 pass시킨 걸 실패시킴), cost로 측정한다 [src: designing-efficient-verifiers-for-legal-agents]. 법률처럼 fail 시 추가 review로 escalation할 수 있는 도메인에서는 **false pass가 false fail보다 훨씬 위험**하다 — 통과시켜선 안 될 걸 통과시키면 그 오류는 묻혀 버린다 [src: designing-efficient-verifiers-for-legal-agents]. 즉 verifier 선택은 단일 점수가 아니라 "어느 방향으로 틀리는가"를 기준으로 하는 비대칭 의사결정이다.

또 하나의 멘탈 모델: **100% match는 목표가 아니다.** GPT-5.5와 Opus 같은 frontier 모델끼리도 라벨이 95.7%만 일치한다고 보고된다. 이는 일부 datapoint가 전문가조차 일관 적용하기 어려울 만큼 불충분하게 명세돼 있다는 뜻이며, 95.7%가 현실적 상한(upper bound)일 수 있다 [src: designing-efficient-verifiers-for-legal-agents]. verifier 평가는 "절대 진리 대비 정확도"가 아니라 "reference 라벨 대비 drift"의 문제로 프레이밍해야 한다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    A[Agent output<br/>긴 컨텍스트] --> B{Verifier 설계 선택}
    B -->|Per-criterion| C[criterion_1 → judge call]
    B -->|Per-criterion| D[criterion_2 → judge call]
    B -->|Per-criterion| E[criterion_N → judge call]
    C --> F[verdict_1]
    D --> G[verdict_2]
    E --> H[verdict_N]
    B -->|Batch| I[전체 rubric → judge call 1회]
    I --> J[verdict_1..N 동시 출력]
    F & G & H & J --> K[집계: false_pass / false_fail / agreement / cost]
    K --> L{Eval gate / RL reward}
```

per-criterion은 호출 N개, 각 호출이 긴 input을 반복 전송한다. batch는 호출 1개로 input을 한 번만 전송한다. 비용·드리프트 trade-off를 좌표로 그리면 다음과 같다 (x축=1,000 criterion당 비용, y축=Opus 대비 disagreement=`100% - agreement`, 왼쪽-아래가 우수) [src: designing-efficient-verifiers-for-legal-agents].

```
disagreement (낮을수록↑좋음)
 ^
 |   Haiku(batch)            Haiku(per-crit)   ← 싸지만 permissive (false pass 위험)
 |        x                        x
 |
 |   Sonnet(batch)
 |        x       Sonnet(per-crit) o
 |   DeepSeek(batch)
 |        x       DeepSeek(per-crit) o   GPT-5.5 o  Opus(ref) ●
 +----------------------------------------------------------------> cost/1k criteria
   (왼쪽=저비용)                                          (오른쪽=고비용)
```

DeepSeek는 per-criterion·batch 모두에서 Opus를 잘 근사하면서 비용을 수 자릿수(orders of magnitude) 낮출 수 있는 좌하단 후보로 보고된다 [src: designing-efficient-verifiers-for-legal-agents].

## 코드 워크스루 (annotated)

아래는 두 verifier 설계를 개념적으로 대비한 의사코드다. 실제 함수명·필드명은 도메인 모델링에 따라 다르며, 정확한 judge API 시그니처는 공식 docs 캐싱이 필요(discovery-only)하다. 여기서는 호출 구조와 집계 로직만 보여준다.

```python
# per-criterion: criterion 수만큼 judge 호출. 입력(agent output)이 매 호출 반복 전송됨.
def verify_per_criterion(agent_output, rubric, judge):
    verdicts = {}
    for c in rubric.criteria:                 # task당 50+ 가능
        v = judge(output=agent_output,
                  match_criteria=c.match_criteria)   # 1 criterion = 1 LLM call
        verdicts[c.id] = v.verdict            # "pass" / "fail"
    return verdicts
```

위 per-criterion 루프는 정확도 면에서 유리하지만(judge에게 좁은 결정 창을 줌), agent_output을 criterion 수만큼 반복 전송해 input token 비용이 곱으로 늘어난다 — 이 반복 전송이 batch가 제거하는 비용의 본질이다 [src: designing-efficient-verifiers-for-legal-agents].

```python
# batch: 전체 rubric을 한 번에 채점. 입력 1회 전송 → input token 절감.
def verify_batch(agent_output, rubric, judge):
    resp = judge(output=agent_output,
                 rubric=rubric.as_checklist())   # 모든 requirement를 한 호출에
    return {item.id: item.verdict for item in resp.items}
```

batch는 동일 모델 기준 per-criterion 대비 한 자릿수 저렴하지만, judge가 전체 rubric을 한 번에 추적해야 하므로 match rate가 전반적으로 낮아진다(성능↔비용·속도 trade-off) [src: designing-efficient-verifiers-for-legal-agents].

```python
# 집계: 단일 정확도가 아니라 비대칭 실패 방향을 분리해서 본다.
def score_verifier(pred, ref):   # ref = Opus per-criterion baseline 라벨
    agreement = mean(pred[i] == ref[i] for i in ids)
    false_pass = mean(pred[i]=="pass" and ref[i]=="fail" for i in ids)  # 법률에서 가장 위험
    false_fail = mean(pred[i]=="fail" and ref[i]=="pass" for i in ids)
    return agreement, false_pass, false_fail
```

이 집계에서 false_pass에 특별히 주목한다. fail은 추가 review로 escalation할 수 있어 비교적 안전하지만, 통과시켜선 안 될 criterion을 통과시키는 false pass는 법률 같은 도메인에서 잘못된 실패 방향이다 [src: designing-efficient-verifiers-for-legal-agents]. 예컨대 Haiku는 Opus·Sonnet보다 쌌지만 훨씬 관대해서 false-pass가 per-criterion 48.4%, batch 34.7%로 보고됐다 — 비용이 싸도 채택 부적합한 전형적 사례다 [src: designing-efficient-verifiers-for-legal-agents].

마지막 레버는 **trace 기반 prompt tuning**이다. DeepSeek가 Opus와 갈라지는 지점을 auto-research loop로 분석한 결과, "answer가 requirement와 관련은 있지만 모든 material part를 만족하지 못해도 통과시키는" 경향이 false pass의 원인이었다. 최종 프롬프트는 각 criterion을 명시적 checklist로 분해하고 정보가 완전히 분명하지 않으면 보수적으로 판단하도록 지시해, false-pass를 per-criterion 10.7%→9.5%, batch 15.6%→14.2%로 낮췄다고 보고된다 [src: designing-efficient-verifiers-for-legal-agents].

## 결정 표 · Use-When / Avoid-When

| 설계 선택 | Use-When | Avoid-When |
|---|---|---|
| **Per-criterion + frontier(Opus 등)** | baseline/reference 라벨 생성, 최고 정확도가 필요한 ground-truth 구축 | 대규모 eval·RL rollout처럼 호출량이 많아 비용이 곱으로 터지는 경우 [src: designing-efficient-verifiers-for-legal-agents] |
| **Batch scoring** | 비용·속도를 한 자릿수 낮추고 약간의 match rate 손실을 감내할 수 있을 때 | criterion 간 간섭 없이 좁은 결정 창의 최대 정확도가 요구될 때 [src: designing-efficient-verifiers-for-legal-agents] |
| **저렴한 모델(DeepSeek 류)** | 대규모 데이터·training 도메인에서 Opus를 수 자릿수 싸게 근사 [src: designing-efficient-verifiers-for-legal-agents] | 정확한 라벨 정본이 필요해 frontier 대비 4~5% drift도 허용 못 할 때 |
| **매우 싼 permissive 모델(Haiku 류)** | false pass가 무해한 저위험·탐색적 채점 | 법률처럼 false pass가 치명적인 비대칭 위험 도메인 [src: designing-efficient-verifiers-for-legal-agents] |
| **Trace 기반 prompt tuning** | 저렴 모델의 특정 실패 방향(false pass)을 타깃 교정할 때 | 절감 효과가 작아 운영 복잡도를 정당화 못 할 때 [src: designing-efficient-verifiers-for-legal-agents] |

핵심 원칙: 모델·모드 선택은 cost-only가 아니라 **(cost, false-pass 방향성, drift 허용치)** 의 3원 trade-off로 본다. eval 메커니즘의 정본 정의·promotion gate 연결은 Part 8의 다른 챕터를, RL reward로서의 verifier 활용 맥락은 동일 Part의 post-training 논의를 cross-ref한다.

## Failure Modes & Troubleshooting

- **False pass 폭증(가장 위험).** 저렴/관대 모델에서 흔하다. Haiku의 보고된 false-pass 48.4%(per-criterion)·34.7%(batch)가 전형이다 [src: designing-efficient-verifiers-for-legal-agents]. 대응: agreement 단일 지표만 보지 말고 false-pass를 별도 게이트로 둔다. checklist 분해 + "불명확하면 보수적으로" 프롬프트로 교정한다.
- **Batch에서 match rate 저하.** 전 모델에서 batch는 per-criterion보다 match rate가 낮다고 보고된다 [src: designing-efficient-verifiers-for-legal-agents]. judge가 긴 rubric을 한 번에 추적하다 일부 requirement를 놓치기 때문. 대응: rubric을 명시적 checklist로 구조화하고, 비용 절감분이 정확도 손실을 정당화하는지 도메인별로 측정한다.
- **100% match를 목표로 잡는 함정.** frontier끼리도 95.7%만 일치하므로 100%는 비현실적이며, 미달을 모델 결함으로 오진할 수 있다 [src: designing-efficient-verifiers-for-legal-agents]. 대응: 일관 적용이 안 되는 criterion은 verifier가 아니라 **rubric 명세 결함**으로 의심하고 datapoint를 다듬는다.
- **Reference 자체를 진리로 착각.** 이 연구의 모든 지표는 Opus per-criterion baseline 대비 상대값이다 [src: designing-efficient-verifiers-for-legal-agents]. 대응: baseline을 "절대 정답"이 아니라 비교 기준으로 다루고, 가능하면 도메인 전문가 라벨로 baseline 자체를 주기적으로 감사한다.
- **Prompt tuning 효과 과대평가.** DeepSeek 교정 효과는 false-pass를 약 1%p 낮추는 수준으로 보고됐다 [src: designing-efficient-verifiers-for-legal-agents] — 의미는 있으나 마법은 아니다. 대응: 모델·모드 선택이라는 큰 레버를 먼저 정하고, prompt tuning은 마지막 마감 레버로 쓴다.

## Worked Example

상황: Store OS가 매장 운영 점검 리포트를 생성하는 agent를 운영하고, 각 리포트는 30개 안팎의 점검 criterion(예: "위생 항목 X가 근거와 함께 명시됨")을 통과해야 한다. 주간 회귀 eval에서 수백 개 리포트를 채점해야 하고, 향후 RL로 agent를 개선할 계획이다.

1. **Baseline 고정.** 소규모 대표 task 집합에 frontier verifier를 per-criterion으로 돌려 reference 라벨을 만든다 — LAB이 Opus 4.7 per-criterion을 reference로 둔 것과 같은 역할 [src: designing-efficient-verifiers-for-legal-agents].
2. **후보 verifier sweep.** 저렴 모델을 per-criterion·batch 두 모드로 돌려 같은 criterion 집합에 대해 pass/fail을 산출하고, agreement·false_pass·false_fail·cost를 한 표로 모은다 [src: designing-efficient-verifiers-for-legal-agents].
3. **비대칭 게이트 적용.** false_pass에 상한선(예: 운영 허용치)을 두고, 이를 넘는 모델은 비용이 아무리 싸도 탈락시킨다 — Haiku류의 관대함을 거르는 단계 [src: designing-efficient-verifiers-for-legal-agents].
4. **저비용 근사 채택.** 게이트를 통과한 후보 중 좌하단(저비용·저드리프트)을 택한다. DeepSeek류가 Opus를 수 자릿수 싸게 근사한 보고가 이 결정의 근거다 [src: designing-efficient-verifiers-for-legal-agents].
5. **Batch로 추가 절감.** 채택 모델을 batch로 전환해 한 자릿수 추가 절감을 얻되, match rate 손실이 게이트를 깨지 않는지 재측정한다 [src: designing-efficient-verifiers-for-legal-agents].
6. **Trace tuning 마감.** 남은 false pass의 trace를 분석해 checklist 분해·보수적 판단 프롬프트로 마지막 1%p를 정리한다 [src: designing-efficient-verifiers-for-legal-agents].
7. **RL 확장.** eval에서 검증된 저렴 verifier를 reward signal로 재사용하면 rollout마다 증폭되는 verifier 비용을 감당 가능 수준으로 낮춰, 더 많은 실험·rollout 감사가 현실화된다 [src: designing-efficient-verifiers-for-legal-agents].

결과적으로 "정확하지만 비싼 frontier per-criterion"을 reference로만 쓰고, 일상 eval·RL은 "비대칭 게이트를 통과한 저렴 batch verifier"로 운영하는 2계층 구조가 된다.

## 근거 (Sources)
- [src: designing-efficient-verifiers-for-legal-agents]
