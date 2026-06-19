```json
{
  "id": "HB-57-feedback-powers-learning",
  "title": "feedback가 학습을 만든다: 4 출처·3계층 학습",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-07",
  "chapter": "CH-57",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agent-observability-needs-feedback-to-power-learning/article.md",
      "url": "https://www.langchain.com/blog/agent-observability-needs-feedback-to-power-learning",
      "title": "agent-observability-needs-feedback-to-power-learning",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# feedback가 학습을 만든다: 4 출처·3계층 학습

대부분의 팀은 agent observability를 "디버깅 도구"로 시작한다. 무언가 잘못되면 trace를 열어 단계를 들여다보고 에이전트가 어디서 나쁜 결정을 내렸는지 찾는다. 유용하지만 너무 좁은 시각이다. observability의 더 깊은 역할은 **학습(learning)을 추진하는 것**이며, trace만으로는 그 루프가 만들어지지 않는다. trace에 **feedback**(behavior가 유용했는지·수용됐는지·거부됐는지·비효율적이었는지·위험했는지·틀렸는지를 알려주는 신호)을 붙여야 비로소 trajectory 더미가 학습 시스템이 된다 [src: agent-observability-needs-feedback-to-power-learning]. 이 챕터는 그 신호가 흐르는 **4개의 feedback 출처**와 그것이 개선하는 **3개의 학습 계층(model·harness·context)**을 다룬다.

## 핵심 개념 (Mental Model)

핵심 명제는 단순하다. **trace는 무슨 일이 일어났는지(what happened)를 말하고, feedback은 그것이 무엇을 의미했는지(what it meant)를 말한다.** trace 단독으로는 "일어난 일이 좋았는지"를 알 수 없다. 에이전트는 6단계면 끝날 작업을 40단계로 완료할 수 있고, 자신만만한 최종 답을 내놓았지만 사용자가 거부했을 수 있으며, 올바른 tool을 호출했지만 인자가 미묘하게 틀렸을 수 있다 [src: agent-observability-needs-feedback-to-power-learning]. 이 간극을 메우는 것이 feedback이고, 그것이 observability를 수동적 기록에서 training/debugging/product/evaluation signal로 바꾼다.

학습은 **3계층**에서 일어난다 [src: agent-observability-needs-feedback-to-power-learning].

- **Model 계층**: 모델이 일관되게 요청을 오분류하거나 잘못된 tool을 고르거나 정책을 못 따르는 경우. 해당 trace를 모아 SFT나 RL로 가중치 자체를 업데이트한다.
- **Harness 계층**: 모델을 둘러싼 모든 것 — 프롬프트, tool schema, permission check, control flow, memory update logic, routing, retry, guardrail. trace가 "모델 능력은 충분했는데 scaffolding이 틀렸다"를 드러낼 때(모호한 tool description, 빠진 read-before-write 제약 등) 여기를 고친다.
- **Context 계층**: 에이전트는 주어진 정보(retrieved docs, memory, user preference, tool result, prior turn, environment state)에 극도로 민감하다. "나쁘거나 빠진 context 하에서 모델이 합리적 결정을 내렸다"면, 무엇을 retrieve·store·compress·discard할지를 개선한다. 이게 흔히 말하는 memory다.

feedback 출처는 **4가지**다 [src: agent-observability-needs-feedback-to-power-learning]: (1) **direct user feedback**(thumbs, star, 서면 정정 — 이해하기 쉽지만 sparse), (2) **indirect user feedback**(코드 수락 라인, revert된 diff, 편집 후 통과한 테스트, 티켓 재오픈 여부 — noisy하지만 풍부), (3) **LLM-as-judge**(helpful 여부·policy 준수·trajectory 의심도 채점, online evaluator로 스케일 가능하나 calibration 필요), (4) **deterministic rule/regex**(알려진 실패 패턴을 인코딩 — 모든 신호에 모델 호출이 필요한 건 아니다). 그리고 이 루프는 **hand-driven**(개발자/PM/annotator가 trace를 보고 고침)일 수도 **automated**(production trace를 sample·score·route, review queue trigger)일 수도 있다. 자동화는 "에이전트가 스스로 개선"하는 것이 아니라 "어떤 trace가 주목받을 가치가 있는지를 식별해 structured feedback으로 바꾸는 것"으로도 충분하다 [src: agent-observability-needs-feedback-to-power-learning].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph PROD[Production runtime]
    A[Agent run] -->|emit| T[(Trace store)]
  end

  subgraph SRC[Feedback 4 sources]
    U1[1. Direct user<br/>thumbs / star / 정정]
    U2[2. Indirect user<br/>accept / revert / test pass]
    J[3. LLM-as-judge<br/>online evaluator]
    R[4. Deterministic<br/>rule / regex]
  end

  U1 --> F[(Feedback store<br/>attached to run/trace/thread)]
  U2 --> F
  J --> F
  R --> F
  T -. trajectory .-> J
  T -. trajectory .-> R

  F -->|filter / compare| L{학습 라우팅}
  L -->|model error| M[Model 계층<br/>SFT / RL]
  L -->|scaffolding error| H[Harness 계층<br/>prompt / schema / guardrail]
  L -->|context error| C[Context 계층<br/>retrieve / memory]

  M --> A
  H --> A
  C --> A
```

ASCII 보조 뷰 — observability 플랫폼이 갖춰야 할 3요소:

```
[store traces] --> [store feedback] --> [generate feedback]
   full              attached to           rules / evaluators
   trajectory        the run               sampling / queues / backfill
```

이 세 요소(store traces · store feedback · generate feedback)가 "agent 팀이 필요로 하는 product shape"라고 출처는 명시한다 [src: agent-observability-needs-feedback-to-power-learning].

## 코드 워크스루 (annotated)

아래는 **deterministic rule** 출처를 개념적으로 보여주는 의사코드다. 출처가 인용한 Claude Code 사례에서, 프롬프트 안의 frustration 단어를 모델 추론이 아니라 regex로 탐지했다는 보고가 핵심 패턴이다(아래 정확한 키워드 목록은 보고된 결과(reported)이며, 우리 코드 형태는 예시다).

```python
# 패턴: 값싼 규칙이 유용한 신호를 잡으면 모델 호출 대신 규칙을 쓴다.
import re

# reported: leak 분석들이 'wtf', 'horrible', 'awful', 'this sucks' 류를 거론
FRUSTRATION = re.compile(r"\b(wtf|horrible|awful|this sucks)\b", re.IGNORECASE)

def detect_frustration(user_prompt: str) -> bool:
    return bool(FRUSTRATION.search(user_prompt))

def emit_feedback(run_id: str, key: str, score: float, source: str) -> None:
    # 핵심: feedback은 별도 스프레드시트가 아니라 run/trace/thread에 '직접' 붙는다.
    feedback_store.create(run_id=run_id, key=key, score=score, source=source)

def on_user_turn(run_id: str, user_prompt: str) -> None:
    if detect_frustration(user_prompt):
        emit_feedback(run_id, key="user_frustration", score=1.0, source="rule")
```

위 코드의 grounding: 모든 feedback 신호에 모델 호출이 필요하지는 않으며, 값싼 규칙이 유용한 신호를 포착하면 그 규칙을 쓰되 신호가 어떻게 저장·사용되는지를 명확히 하라는 것이 출처의 엔지니어링 교훈이다 [src: agent-observability-needs-feedback-to-power-learning]. 그리고 feedback은 trace와 분리된 시스템이 아니라 평가 대상 run/trace/thread에 직접 attach되어야, feedback으로 filter하고 좋은/나쁜 trajectory를 비교하며 실패에서 dataset을 만들 수 있다 [src: agent-observability-needs-feedback-to-power-learning].

다음은 **LLM-as-judge를 online evaluator로** sampling과 결합하는 개념 골격이다.

```python
def online_evaluate(trace) -> None:
    # 고볼륨에서는 전수가 아니라 sampling으로 비용을 통제한다.
    if not should_sample(trace):
        return
    verdict = judge.score(trace)          # helpful? policy 준수? trajectory 의심?
    emit_feedback(trace.run_id, key="judge_helpfulness",
                  score=verdict.score, source="llm_judge")
    if verdict.suspicious:
        route_to_review_queue(trace)      # 사람이 볼 가치가 있는 것만 큐로
```

이 골격의 grounding: judge는 스케일로 돌릴 수 있고 특히 production trace 위 online evaluator로 유용하지만 완벽하지 않으므로 calibration이 필요하며, 고볼륨에서는 capture·filter·score·route·preserve가 infrastructure 문제가 된다는 점이다 [src: agent-observability-needs-feedback-to-power-learning]. 구체 함수 시그니처(예: 실제 SDK의 `create_feedback`/evaluator API의 인자)는 본 출처(블로그)에 normative하게 명시돼 있지 않으므로, **정확한 시그니처는 공식 docs 캐싱 필요(discovery-only)**다.

## 결정 표 · Use-When / Avoid-When

| feedback 출처 | Use-When | Avoid-When |
|---|---|---|
| Direct user (thumbs/star/정정) | 신호의 의미가 명확해야 하고, UI에 자연스러운 평가 지점이 있을 때 | 신호량에 의존해 판단해야 할 때(대부분 sparse — 명시 feedback을 남기는 사용자가 드묾) [src: agent-observability-needs-feedback-to-power-learning] |
| Indirect user (accept/revert/test pass/재오픈) | 풍부한 행동 신호가 필요하고 noise를 감수할 수 있을 때(coding/support/research 에이전트) | 단일 trace의 정답/오답을 결정적으로 판정해야 할 때(noisy) [src: agent-observability-needs-feedback-to-power-learning] |
| LLM-as-judge (online evaluator) | 사람 검토가 너무 느린 규모에서 structured feedback을 만들 때 | calibration 없이 신뢰하려 할 때(완벽하지 않음) [src: agent-observability-needs-feedback-to-power-learning] |
| Deterministic rule/regex | 실패 패턴을 이미 알고, 값싸게 인코딩 가능할 때(destructive 명령 승인 누락, citation 누락, frustration 단어) | 패턴이 미지이거나 의미 이해가 필요할 때(규칙으론 못 잡음) [src: agent-observability-needs-feedback-to-power-learning] |

| 학습 계층 선택 | Use-When |
|---|---|
| Model (SFT/RL) | 모델이 일관되게 오분류/오선택/정책 위반 — 능력 결함일 때 |
| Harness | 능력은 충분한데 scaffolding(프롬프트·schema·guardrail·routing)이 틀렸을 때 |
| Context/memory | 모델 결정은 합리적이나 context가 나쁘거나 빠졌을 때 |

> 본 핸드북 단일 출처 규칙상, **eval 메커니즘 정본은 Part 8**, **메모리 정책 정본은 Part 5**다. 본 챕터는 그 메커니즘을 normative하게 정의하지 않고 feedback이 어느 계층으로 라우팅되는지의 멘탈 모델만 다룬다(상세는 각 Part cross-ref).

## Failure Modes & Troubleshooting

- **feedback 부재 → trajectory 더미**: trace만 쌓이면 무엇이 success/failure인지, 실패 원인이 model/harness/context 중 무엇인지, 어떤 실패가 eval로 만들 가치가 있는지 물을 수 없다. 처방: feedback을 trace와 함께 저장하라(핵심 요구사항) [src: agent-observability-needs-feedback-to-power-learning].
- **feedback이 trace에서 분리됨**: 별도 스프레드시트/분석 시스템에 살면 filter·비교·dataset화·회귀 추적이 끊긴다. 처방: feedback을 run/trace/thread에 직접 attach [src: agent-observability-needs-feedback-to-power-learning].
- **모든 신호를 judge로 처리**: 비용/지연이 폭증한다. 처방: 값싼 규칙으로 충분한 신호는 규칙으로, judge는 sampling과 online evaluator로 [src: agent-observability-needs-feedback-to-power-learning].
- **judge 미보정**: judge 점수를 그대로 진실로 취급하면 잘못된 학습 신호가 model/harness로 전파된다. 처방: calibration 후 사용 [src: agent-observability-needs-feedback-to-power-learning].
- **고볼륨에서 수동 검토 고수**: 단일·저볼륨 에이전트면 manual review로 충분하지만, 다수 에이전트·고볼륨에서는 infrastructure 문제(capture·filter·score·route·preserve)가 된다 [src: agent-observability-needs-feedback-to-power-learning].
- **잘못된 계층 수선**: 모호한 tool description(harness)을 모델 재학습(model)으로 고치려 하면 낭비된다. 처방: trace로 원인 계층을 먼저 귀속시킨 뒤 해당 계층을 수선 [src: agent-observability-needs-feedback-to-power-learning].
- **trace_redaction 주의(본 챕터 topic_tag)**: feedback과 trace를 함께 저장할수록 입력/출력에 PII가 함께 묻는다. 본 핸드북에서 **trace/PII redaction의 정본은 Part 6**이며, 본 챕터는 "feedback 저장 시 redaction 경계를 준수하라"는 정합성 플래그만 둔다(정확한 redaction API/파라미터는 공식 docs 캐싱 필요, discovery-only).

## Worked Example

상황: "내 가게 매니저"식 운영 에이전트가 사장에게 발주 제안을 낸다. 한 trace에서 에이전트는 **40단계**를 거쳐 발주안을 만들었고(6단계면 충분), 사장은 제안을 거부했다. trace만 보면 "거부됨"이라는 의미를 알 수 없다 — 이게 trace 단독의 한계다 [src: agent-observability-needs-feedback-to-power-learning].

1. **Direct**: 사장이 thumbs-down + "수량이 너무 많다"는 서면 정정을 남긴다 → `key=user_rejection` 저장.
2. **Indirect**: 같은 사장이 5분 뒤 동일 질의를 다시 던진다 → "재질문" 행동 신호로 불만족 추정.
3. **Deterministic**: 규칙이 "승인 없이 destructive(대량 발주 확정) 호출 직전" 패턴을 잡아 `key=missing_approval` 플래그 [src: agent-observability-needs-feedback-to-power-learning].
4. **LLM-as-judge**: online evaluator가 trajectory를 "비효율(40 vs 6 steps)·정책 위반 의심"으로 채점하고 review queue로 라우팅.

이제 feedback이 붙은 이 trace를 계층으로 귀속시킨다.

- 모델이 발주 정책을 *알면서도* 무시 → **Model**(SFT/RL 후보 trace로 적립).
- read-before-write(현 재고 확인 후 발주) 제약이 harness에 없었음 → **Harness**(guardrail/control flow 보강).
- 모델이 받은 재고 context가 오래됐음 → **Context**(무엇을 retrieve/refresh할지 개선) [src: agent-observability-needs-feedback-to-power-learning].

결과: 4개 출처의 feedback이 하나의 trace에 attach되어, production behavior가 dataset·rule·alert·regression test로 바뀐다. 이것이 trace를 "로그"에서 "학습 시스템"으로 전환하는 지점이다 [src: agent-observability-needs-feedback-to-power-learning].

## 근거 (Sources)
- [src: agent-observability-needs-feedback-to-power-learning]
