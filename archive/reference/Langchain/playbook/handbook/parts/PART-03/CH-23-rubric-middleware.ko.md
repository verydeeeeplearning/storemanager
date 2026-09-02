```json
{
  "id": "HB-23-rubric-middleware",
  "title": "RubricMiddleware: 스스로 평가·교정하는 에이전트",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-03",
  "chapter": "CH-23",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-rubrics-for-deepagents/article.md",
      "url": "https://www.langchain.com/blog/introducing-rubrics-for-deepagents",
      "title": "introducing-rubrics-for-deepagents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# RubricMiddleware: 스스로 평가·교정하는 에이전트

에이전트가 점점 더 복잡한 과제를 떠맡으면서, "결승선 직전에서 멈추는" 실패가 흔해졌다. 코드 리팩터는 테스트가 통과해야 끝나고, 보고서는 모든 필수 섹션이 채워져야 완성이다. 그러나 컨텍스트가 커질수록 모호한 지시·도구 오용·비결정적 오류가 누적되어 출력 품질이 떨어지고, 개발자가 결과를 일일이 점검하고 재실행하는 부담을 지게 된다 [src: introducing-rubrics-for-deepagents]. `RubricMiddleware`는 이 부담을 개발자에서 시스템으로 옮긴다. "완료"의 정의(rubric)를 한 번 선언하면, 에이전트가 스스로 채점하고 모든 기준을 만족할 때까지(또는 설정된 상한에 도달할 때까지) 반복 교정한다 [src: introducing-rubrics-for-deepagents]. 이 챕터는 그 메커니즘·배선·실패 양태를 다룬다.

## 핵심 개념 (Mental Model)

`RubricMiddleware`의 핵심은 **생성(generation)과 채점(grading)의 역할 분리**다. 메인 에이전트는 "일을 어떻게 하는가"를 안다. 별도의 grader sub-agent는 "그 일을 어떻게 판단하는가"를 안다. 본 작업이 끝나기 직전, grader가 전체 transcript를 rubric에 비추어 검토한다. 모두 통과하면 run이 종료되고, 무언가 미달이면 grader의 **기준별(per-criterion) 피드백**이 대화에 다시 주입되어 에이전트가 재실행된다. 이 루프는 rubric이 만족되거나 설정된 반복 한도에 도달하면 멈춘다 [src: introducing-rubrics-for-deepagents].

여기서 두 가지 설계 결정이 본질적이다. 첫째, grader는 단순 LLM 판정기가 아니라 **도구를 호출할 수 있는 전용 sub-agent**다. 추상적으로 "맞는 것 같다"고 추론하는 대신, `run_test_suite`나 linter 같은 도구로 행동을 직접 검증하고 단단한 증거(hard evidence)를 모은 뒤 verdict를 낸다. 도구가 없으면 transcript로부터 추론하는 방식으로 폴백한다 [src: introducing-rubrics-for-deepagents]. 둘째, 피드백이 "그냥 다시 해봐"가 아니라 **기준별로 분리된 판정**이라는 점이다. 각 기준이 독립적 verdict를 받으므로, 에이전트는 무엇을 고쳐야 하는지 정확히 안다 [src: introducing-rubrics-for-deepagents].

개념적으로 이것은 Claude Code나 Codex의 `/goal` 패턴과 유사하되, 평가가 도구를 쓰고 전체 transcript를 추론하며 기준별 피드백을 돌려주는 전용 grader로 처리된다는 점에서 더 유연하다 [src: introducing-rubrics-for-deepagents]. 또 하나의 멘탈 모델 포인트: rubric은 **호출 시점(invoke time)** 에 주입되는 동적 입력이다. middleware는 한 번 정의해 에이전트에 붙여두고, 매 호출마다 다른 rubric 문자열을 넘긴다. `rubric`이 없으면 middleware는 아무 일도 하지 않는다 [src: introducing-rubrics-for-deepagents] — 즉 평가 루프는 opt-in이다.

이 챕터는 RubricMiddleware의 평가 루프 "메커니즘"을 다룬다. 오프라인 데이터셋 기반 eval/스코어링의 정본은 Part 8이며, 여기서는 런타임 자기교정(self-correction)에 집중한다.

## 아키텍처 다이어그램 (mermaid/ascii)

아래는 grader 루프의 제어 흐름이다. 본 에이전트가 답을 만들면 grader가 rubric으로 채점하고, 미달 시 피드백이 다시 주입되어 루프가 돈다 [src: introducing-rubrics-for-deepagents].

```mermaid
flowchart TD
    A[invoke: messages + rubric] --> B[Main Agent: 작업 수행]
    B --> C{rubric 존재?}
    C -->|no| Z[그대로 종료 - middleware no-op]
    C -->|yes| D[Grader sub-agent: transcript + rubric 검토]
    D --> E[grader tools 호출\nrun_test_suite / lint / validate]
    E --> F{기준별 verdict 집계}
    F -->|모두 satisfied| G[종료: satisfied]
    F -->|일부 미달| H{iteration < max?}
    H -->|yes| I[per-criterion 피드백 주입]
    I --> B
    H -->|no| J[종료: max_iterations_reached]
    F -.오류.-> K[종료: grader_error / failed]
```

루프의 종료 상태는 네 가지다: `satisfied`, `max_iterations_reached`, `failed`, `grader_error` [src: introducing-rubrics-for-deepagents]. ASCII로 다시 보면 역할 분리가 분명해진다.

```
   ┌──────────────┐   생성    ┌──────────────┐
   │  Main Agent  │ ───────▶ │  Transcript   │
   │ (sonnet 급)  │          └──────┬───────┘
   └──────▲───────┘                 │
          │ per-criterion           ▼
          │ feedback         ┌──────────────┐  tools  ┌─────────────┐
          └───────────────── │  Grader      │ ──────▶ │ run_test_   │
                             │ (haiku 급)   │ ◀────── │ suite / lint│
                             └──────────────┘ evidence└─────────────┘
                                    │ verdict
                            satisfied / loop / stop
```

## 코드 워크스루 (annotated)

배선은 세 단계다. middleware를 한 번 정의하고, deep agent에 붙이고, 호출 시점에 rubric을 넘긴다 [src: introducing-rubrics-for-deepagents]. 아래는 article에 제시된 minimal setup을 그대로 옮긴 것이며, 정확한 시그니처/파라미터 목록은 공식 docs 캐싱이 필요한 discovery-only 항목이다(docs.langchain.com 링크는 discovery 전용).

먼저 grader 루프를 정의한다. `model`은 채점용 LLM(메인 모델보다 작고 싼 것을 자주 쓴다), `system_prompt`는 grader의 역할과 "좋음"의 정의, `tools`는 증거 수집용 도구, `max_iterations`는 fix→re-grade 반복 상한이다 [src: introducing-rubrics-for-deepagents].

```python
from deepagents import RubricMiddleware

rubric_middleware = RubricMiddleware(
    model="anthropic:claude-haiku-4-5",
    system_prompt="You are a code reviewer grading generated code against a rubric.",
    tools=[run_test_suite],
    max_iterations=5,
)
```

채점 모델로 더 작은 모델을 둔 것이 의도적 설계다. 생성은 비싼 모델로, 채점은 싼 모델로 분담해 반복 비용을 통제한다 [src: introducing-rubrics-for-deepagents]. 다음으로 메인 deep agent에 middleware를 붙인다. 메인 에이전트의 `system_prompt`는 "일을 어떻게 하는가"(코딩 컨벤션·제약)를 말하고, rubric은 grader에게 "그 일을 어떻게 판단하는가"를 말한다 [src: introducing-rubrics-for-deepagents].

```python
from deepagents import create_deep_agent

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    system_prompt=(
        "You are a careful Python engineer. Write correct, readable code. "
        "Follow the user's instructions exactly."
    ),
    middleware=[rubric_middleware],
)
```

마지막으로 호출 시점에 사람 메시지와 rubric을 함께 넘긴다. `rubric`은 grader가 satisfied로 표시해야 하는 newline-delimited 체크리스트다 [src: introducing-rubrics-for-deepagents].

```python
from langchain.messages import HumanMessage

result = agent.invoke(
    {
        "messages": [
            HumanMessage(
                content=(
                    "Write a Python function `find_duplicates(lst)` that returns a list of "
                    "all elements that appear more than once in the input list, in the order "
                    "they first appear."
                )
            )
        ],
        "rubric": (
            "- All tests pass in run_test_suite\n"
            "- The function is named `find_duplicates` and accepts a single list argument\n"
        ),
    },
    config={"configurable": {"thread_id": "code-generation-session"}},
)

print(result["messages"][-1].text)
```

여기서 결정적인 점은 grader에게 추상적 "정확성"을 추론하라고 시키지 않고 `run_test_suite` 도구를 줘서 행동을 직접 검증하게 했다는 것이다 [src: introducing-rubrics-for-deepagents]. rubric의 첫 줄("All tests pass in run_test_suite")이 도구 호출로 객관적 검증되는 기준이고, 둘째 줄(함수 이름·시그니처)은 구조적 기준이다. 위 `thread_id`는 checkpoint/durable execution과 연결되는 식별자이며, 그 정본 메커니즘은 CH-11에서 다룬다. 위 snippet에 등장하는 모델 ID 문자열·클래스명은 article 그대로이되, 정확한 생성자 인자 전체와 반환 스키마는 docs 캐싱 필요(discovery-only)다.

## 결정 표 · Use-When / Avoid-When

| 상황 | 판단 | 근거 |
|------|------|------|
| "완료"가 객관적으로 정의됨(테스트 통과, 필수 섹션 충족) | **Use** | 명확한 done 정의가 있는 과제에 적합 [src: introducing-rubrics-for-deepagents] |
| 출력이 확률적이라 같은 프롬프트가 들쭉날쭉 | **Use** | 변동 포착 부담을 시스템으로 이전 [src: introducing-rubrics-for-deepagents] |
| 도구로 hard evidence 검증 가능(test/lint/validate) | **Use** | grader 도구가 추론보다 단단한 판정 제공 [src: introducing-rubrics-for-deepagents] |
| 재시도마다 "무엇이 틀렸는지" 알아야 함 | **Use** | 기준별 타깃 피드백 제공 [src: introducing-rubrics-for-deepagents] |
| "완료"가 순수 주관·취향 영역이라 검증 불가 | **Avoid/주의** | grader가 transcript 추론에만 의존, 신뢰도 낮음 |
| 지연·비용에 극도로 민감한 단발 호출 | **Avoid/주의** | 반복 루프가 추가 호출·토큰 발생 |
| 프로덕션 안정성이 핵심인 임계 경로 | **주의** | 베타 API, 변경 가능 [src: introducing-rubrics-for-deepagents] |

Use-When의 본질은 article이 강조한 두 사례 — 테스트 통과로 끝나는 코드 리팩터, 모든 섹션이 채워져야 끝나는 보고서 — 처럼 **검증 가능한 종료 조건**이 존재할 때다 [src: introducing-rubrics-for-deepagents]. Avoid-When은 rubric의 각 줄을 객관적으로 채점할 수단이 없을 때다. 도구 없는 grader는 transcript 추론으로 폴백하므로, 그 추론이 곧 신뢰 한계가 된다 [src: introducing-rubrics-for-deepagents].

## Failure Modes & Troubleshooting

**1) `max_iterations_reached` 로 종료.** rubric을 만족하지 못한 채 반복 상한에 도달한 경우다 [src: introducing-rubrics-for-deepagents]. 원인은 보통 (a) rubric 기준이 현재 도구로 검증 불가능, (b) 피드백이 충분히 구체적이지 않아 에이전트가 같은 실수를 반복, (c) 과제 난도 대비 `max_iterations`가 너무 낮음. 진단 순서: 마지막 grader 피드백을 읽어 어느 기준이 계속 미달인지 확인하고, 그 기준을 도구로 검증 가능한 형태로 다시 쓴다.

**2) `grader_error`.** grader sub-agent 자체가 실패했다 [src: introducing-rubrics-for-deepagents]. grader에 붙인 도구(예: `run_test_suite`)가 예외를 던지거나, grader 모델 호출이 깨졌을 가능성이 크다. grader 도구를 격리 실행해 단독으로 동작하는지 먼저 확인한다.

**3) `failed` 종료.** 루프가 성공/상한과 별개로 실패 상태로 끝난 경우다 [src: introducing-rubrics-for-deepagents]. 본 작업 또는 채점 파이프라인의 비복구 오류를 시사한다.

**4) middleware가 아무 동작도 안 함.** `rubric` 문자열이 invoke payload에 없으면 middleware는 no-op이다 [src: introducing-rubrics-for-deepagents]. 자기교정이 전혀 안 보이면 가장 먼저 rubric 누락을 의심한다.

**5) grader가 잘못 통과시킴(false satisfied).** rubric이 도구 검증 없이 추상적 문장이면 grader가 transcript만 보고 만족이라 판정할 수 있다. 핵심 기준은 article의 `run_test_suite` 패턴처럼 도구로 묶어 hard evidence를 강제한다 [src: introducing-rubrics-for-deepagents]. observability(트레이스로 grader 판정 추적)는 docs 캐싱 필요(discovery-only)이며, 관측 메커니즘 정본은 별도 파트를 참조한다.

## Worked Example

article의 코드 생성 사례를 따라가자. 과제는 `find_duplicates(lst)` 구현이고, rubric은 두 줄이다: ① `run_test_suite`의 모든 테스트 통과, ② 함수명이 `find_duplicates`이고 단일 리스트 인자를 받음 [src: introducing-rubrics-for-deepagents].

1) **1차 시도.** 에이전트가 구현을 내놓는다. 겉보기엔 맞아 보였지만 테스트 하나가 실패한다 [src: introducing-rubrics-for-deepagents].

2) **채점.** grader가 `run_test_suite`를 호출해 행동을 직접 검증하고, 추상 추론이 아니라 실제 실패를 잡아낸다. 반환된 피드백:

> "One test fails: test_unhashable. The function crashes with TypeError when encountering unhashable types like lists within the input list."

이 피드백은 기준별로 분리되어, 어느 기준이 왜 미달인지 정확히 짚는다 [src: introducing-rubrics-for-deepagents].

3) **재주입·재실행.** 이 피드백이 대화에 다시 주입되어 에이전트가 두 번째로 실행된다. 일반적 "다시 해봐"가 아니라 "unhashable 타입에서 TypeError" 라는 타깃 정보를 받았으므로 에이전트는 무엇을 고칠지 안다 [src: introducing-rubrics-for-deepagents].

4) **수렴.** 에이전트가 구현을 수정해 2차 반복에서 모든 테스트를 통과시키고, 루프는 `satisfied`로 종료한다 [src: introducing-rubrics-for-deepagents].

이 한 사이클이 RubricMiddleware의 가치를 압축한다. 개발자가 출력을 수동 점검하고 실패 과제를 재실행하는 대신, "완료"를 한 번 정의해두면 정보가 담긴(informed) 재시도를 시스템이 알아서 돌린다 [src: introducing-rubrics-for-deepagents]. 우리 Store OS 맥락으로 옮기면, 예컨대 "주간 매출 리포트" 같은 capability의 산출물에 대해 "필수 섹션이 모두 채워졌는가 / 합계가 원장과 일치하는가(validate 도구)"를 rubric으로 못박아 자기교정 루프를 거는 식으로 응용할 수 있다. 다만 rubric의 각 줄은 가능하면 도구로 검증 가능한 형태로 작성해 false satisfied를 막아야 한다.

## 근거 (Sources)
- [src: introducing-rubrics-for-deepagents]
