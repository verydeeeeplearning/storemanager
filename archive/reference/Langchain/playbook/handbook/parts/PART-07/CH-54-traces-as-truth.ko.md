```json
{
  "id": "HB-54-traces-as-truth",
  "title": "트레이스가 곧 문서다(Traces as Source of Truth)",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-07",
  "chapter": "CH-54",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/in-software-the-code-documents-the-app-in-ai-the-traces-do/article.md",
      "url": "https://www.langchain.com/blog/in-software-the-code-documents-the-app-in-ai-the-traces-do",
      "title": "in-software-the-code-documents-the-app-in-ai-the-traces-do",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 트레이스가 곧 문서다(Traces as Source of Truth)

전통적 소프트웨어에서는 동작이 코드에 박혀 있다. 무엇이 왜 일어나는지 알고 싶으면 함수를 열어 읽으면 되고, 같은 입력은 같은 코드 경로를 거쳐 같은 출력을 낸다. 그런데 에이전트에서는 이 전제가 무너진다. 의사결정 로직 — 언제 어떤 도구를 부를지, 문제를 어떻게 추론할지, 언제 멈출지 — 이 코드가 아니라 모델 런타임 안에서 일어나기 때문이다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]. 코드는 모델·도구·시스템 프롬프트를 묶는 "발판(scaffolding)"일 뿐이고, 앱이 실제로 무엇을 했는지는 **트레이스**에만 남는다. 이 챕터는 "트레이스가 곧 문서이자 진실의 원천(source of truth)"이라는 멘탈 모델과, 디버깅·테스트·프로파일링·모니터링·협업이 코드에서 트레이스로 옮겨갈 때 무엇이 달라지는지를 다룬다. '내 가게 매니저' 커널처럼 권한·격리·룰엔진을 **코드/테스트로 강제**하는 시스템에서도, "에이전트가 왜 그 결정을 했는가"는 결국 트레이스에서만 읽힌다.

## 핵심 개념 (Mental Model)

핵심 명제는 한 문장이다. **소프트웨어에서는 코드가 앱을 문서화하지만, AI에서는 트레이스가 문서화한다** [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]. 이 전환을 떠받치는 세 가지 관찰이 있다.

첫째, **비결정성**이다. 전통 소프트웨어에서 두 실행이 다른 출력을 내면 입력이 달랐거나 코드가 달랐다고 가정한다. 에이전트에서는 같은 입력 + 같은 코드가 다른 도구 호출, 다른 추론 체인, 다른 결과를 낳을 수 있다. 무슨 일이 일어났는지 이해하는 유일한 길은 트레이스를 보는 것이다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

둘째, **트레이스는 "스텝의 시퀀스"다.** 트레이스는 에이전트가 밟은 단계의 연속으로, 각 스텝의 추론, 어떤 도구가 왜 호출됐는지, 결과와 타이밍을 기록한다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]. 즉 트레이스는 사후 로그가 아니라 "앱의 로직 그 자체"를 담은 1차 문서다.

셋째, **연산의 대상이 이동한다.** 코드 세계에서 코드에 하던 연산(디버깅·테스트·프로파일링·모니터링)을 이제 트레이스 위에서 한다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]. "버그"의 정의도 달라진다. 코드의 로직 오류가 아니라 "에이전트가 실제로 한 일 안의 추론 오류"가 버그다. 코드의 리트라이 로직은 멀쩡한데 에이전트가 에러 메시지에서 학습하지 못해 같은 호출을 다섯 번 반복하는 식의 실패는, 트레이스에서만 — 같은 도구 호출, 같은 파라미터, 같은 실패의 반복으로 — 보인다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

따라서 멘탈 모델의 결론은 이렇다. 코드는 여전히 오케스트레이션(도구 호출 배선, 파싱)을 디버깅할 수 있게 해주지만 **"지능(intelligence)"은 디버깅할 수 없다.** 좋은 결정을 내렸는지, 효과적으로 추론했는지는 모델 안에 살고 코드베이스에는 없다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]. 그러므로 트레이스가 없으면 "장님으로 일하는" 셈이다. (트레이스의 PII/시크릿 redaction 정책은 본 챕터의 topic이며, 산출 메커니즘은 Part 6 cross-cutting 가드레일과 함께 본다.)

## 아키텍처 다이어그램 (mermaid/ascii)

코드를 진실의 원천으로 두던 모델과, 트레이스를 진실의 원천으로 두는 모델의 대비:

```mermaid
flowchart LR
  subgraph SW["전통 소프트웨어"]
    C[code: handleSubmit] -->|deterministic| O1[same input -> same output]
    C -.documents.-> DOC1[(코드가 곧 문서)]
  end
  subgraph AI["AI 에이전트"]
    SC[code: Agent(model,tools,prompt)] -->|orchestrates| LLM{{LLM runtime\n결정이 여기서 일어남}}
    LLM -->|non-deterministic| T[(trace:\n스텝 시퀀스/추론/도구/타이밍)]
    T -.documents.-> DOC2[(트레이스가 곧 문서)]
  end
```

트레이스를 중심으로 모든 운영 연산이 재배치되는 구조:

```ascii
                 ┌──────────────────────────────────────────┐
   user_query ─▶ │  Agent (scaffolding: model+tools+prompt) │
                 └───────────────┬──────────────────────────┘
                                 │ emits
                                 ▼
                        ┌─────────────────┐
                        │     TRACE       │  ← source of truth
                        │ step→step→step  │
                        └───┬───┬───┬───┬─┘
        debug ◀────────────┘   │   │   └────────────▶ monitor (quality)
   (trace analysis)            │   └─────▶ profile (decision patterns)
        test ◀─────────────────┘                 collab ▶ (shared trace + comments)
   (eval on traces)                              analytics ▶ (built on traces)
                                 │
                                 ▼
                   playground (load trace state = "breakpoint in logic")
```

다이어그램의 요지: 에이전트는 발판일 뿐이고, 실제 로직은 LLM 런타임에서 발생해 트레이스로 흘러나오며, 디버깅·테스트·프로파일·모니터링·협업·분석이 모두 그 트레이스를 입력으로 삼는다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

## 코드 워크스루 (annotated)

아래는 기사가 보여주는 "에이전트 코드는 발판일 뿐"이라는 패턴의 단순화된 형태다. (정확한 클래스/생성자 시그니처는 공식 docs 캐싱 필요 — discovery-only; 여기서는 개념을 설명한다.)

```python
# (개념 예시) 코드는 "조각"만 정의한다: 어떤 모델, 어떤 도구, 어떤 지시
agent = Agent(
    model="gpt-4",
    tools=[search_tool, analysis_tool, visualization_tool],
    system_prompt="You are a helpful data analyst...",
)

result = agent.run(user_query)
# 의사결정 로직(어떤 도구를 언제, 어떻게 추론, 언제 멈춤)은 이 코드에 없다.
```

위 코드에서 우리가 정의한 것은 모델·도구·지시뿐이고, "어떤 도구를 언제 부를지"라는 결정은 코드가 아니라 런타임 모델에서 일어난다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]. 그래서 같은 `user_query`로도 실행마다 다른 경로가 나올 수 있다.

이제 "트레이스 위에서 연산한다"가 코드로 어떻게 보이는지를 개념적으로 옮긴 형태다. (구체 SDK 호출·필드명은 discovery-only — 공식 docs 캐싱 필요.)

```python
# (개념 예시) 1) 디버깅 = 트레이스 분석: 실패 시 코드가 아니라 트레이스를 연다
trace = get_trace(run_id)                     # 스텝 시퀀스 = 앱의 로직 문서
for step in trace.steps:
    print(step.reasoning, step.tool, step.input, step.output, step.latency_ms)
# "같은 tool, 같은 params, 같은 failure 반복" 패턴이 보이면
# → 코드 버그가 아니라 '에러에서 학습 못 하는' 추론 버그
```

위 루프가 드러내는 것이 기사의 핵심 사례다: 코드의 리트라이는 정상인데 에이전트가 에러 메시지를 반영하지 못해 동일 호출을 반복하는 실패는 오직 트레이스에서만 보인다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

```python
# (개념 예시) 2) "로직의 breakpoint" = trace + playground
state = trace.state_at(step_index=k)          # 나쁜 결정 직전의 정확한 상태
playground.load(state)                         # context/memory/tools/prompt 그대로 복원
# prompt·context를 바꿔보며 "더 나은 결정"이 나오는지 반복(iterate)
```

코드에는 추론에 브레이크포인트를 걸 수 없지만, 나쁜 결정 직전 시점의 트레이스 상태를 playground에 로드하면 그것이 "추론을 위한 디버거"가 된다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]. 어떤 context·memory·tools·prompt가 있었는지를 보고 조정하며 반복하는 흐름이다.

```python
# (개념 예시) 3) 테스트 = eval-driven: 트레이스를 데이터셋으로, 프로덕션에서 상시 eval
dataset.append(trace)                          # 실행 중 트레이스를 테스트셋에 적재
schedule_eval(on="production", sample=traces)  # 비결정성 → 배포 전 1회가 아니라 상시
```

테스트는 두 가지를 요구한다. 트레이스를 테스트 데이터셋에 추가하는 파이프라인, 그리고 비결정성 때문에 배포 후에도 품질 저하·드리프트를 잡기 위해 **프로덕션에서 트레이스를 계속 eval**하는 것이다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]. (eval 메커니즘의 정본은 Part 8을 따른다 — 여기서는 "왜 트레이스가 eval의 입력인가"만 설명한다.)

주의: 위 트레이스에는 사용자 입력·도구 출력 등 원문이 그대로 담길 수 있으므로, 데이터셋 적재·공유 전에 PII/시크릿 redaction을 적용하는 것이 본 챕터 topic의 핵심 운영 규칙이다. (redaction 산출 메커니즘은 Part 6 가드레일을 참조.)

## 결정 표 · Use-When / Avoid-When

| 상황 | Use traces-as-truth | Avoid / 주의 |
|---|---|---|
| LLM이 도구 선택·추론·중단을 결정하는 에이전트 | ✅ 동작이 코드에 없고 트레이스에만 있으므로 트레이스가 1차 문서 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do] | — |
| 결정론적 오케스트레이션 배선/파싱 버그 | ✅ 트레이스로 어느 스텝에서 깨졌는지 국소화 | 코드 디버깅이 더 직접적이면 코드부터 (기사도 "오케스트레이션은 코드로 디버깅 가능"이라 함) [src: in-software-the-code-documents-the-app-in-ai-the-traces-do] |
| 같은 입력·코드가 다른 출력 | ✅ 트레이스 비교가 유일한 진단 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do] | 입력/코드 diff만으로 원인 추정 금지 |
| "왜 A는 성공, B는 실패?" | ✅ 두 트레이스를 비교 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do] | 로그 레벨 메시지만으로 결론 |
| 프롬프트 변경 효과 검증 | ✅ 변경 전후 트레이스 비교 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do] | 단발 수동 실행 1회로 "고쳐졌다" 선언 |
| 품질/비용 모니터링 | ✅ task 성공률·추론 품질·도구 효율을 트레이스 샘플링으로 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do] | uptime·에러율 0만 보고 "정상" 판단 |
| 협업/리뷰 | ✅ 트레이스를 공유하고 결정 지점에 코멘트 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do] | 오케스트레이션 코드 PR 리뷰만으로 충분하다고 가정 |
| 외부 공유/데이터셋 적재 | ✅ 단, redaction 후 | 원문 PII/시크릿 포함 트레이스를 그대로 공유 |

판단 규칙: **결정이 모델에 있으면 트레이스, 배선이 코드에 있으면 코드.** 기사는 둘을 분리한다 — "오케스트레이션은 코드로 디버깅 가능, 지능은 불가" [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

## Failure Modes & Troubleshooting

- **코드부터 들여다보는 습관.** "에이전트가 실패했다"는 보고에 함수를 열어 버그를 찾는다. 기사가 명시하듯 버그는 코드의 로직 오류가 아니라 트레이스에 기록된 추론 오류다 — 트레이스부터 연다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].
- **리트라이 함정.** 코드의 리트라이 로직이 정상이라 "버그 없음"이라 결론. 실제로는 에이전트가 에러에서 학습하지 못해 같은 호출을 반복하는 추론 실패이며, 트레이스의 반복 패턴으로만 식별된다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].
- **추론에 브레이크포인트 시도.** 모델 내부 결정에 디버거 브레이크포인트는 걸 수 없다. 대신 나쁜 결정 직전 트레이스 상태를 playground에 로드해 "로직의 breakpoint"를 만든다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].
- **"Up = 정상" 착각.** 에러 0, uptime 100%인데도 잘못된 task를 성공시키거나, 10배 비용으로 비효율적으로 성공하거나, 정확하지만 쓸모없는 답을 줄 수 있다. quality of decisions를 보지 않으면 놓친다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].
- **배포 전 1회 테스트로 끝.** 비결정성 때문에 배포 후 품질 저하·드리프트가 발생한다. 프로덕션에서 상시 eval하지 않으면 회귀를 놓친다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].
- **성능을 코드 프로파일로만 본다.** 병목은 핫 루프가 아니라 에이전트의 결정(불필요한 도구 호출, 중복 추론, 비효율 경로)에 있고 이는 트레이스에만 존재한다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].
- **분석과 디버깅 분리.** "30% 사용자가 불만"이라는 analytics를 보고도 트레이스를 열지 않으면 에이전트가 무엇을 잘못했는지 알 수 없다. 사용자 경험 = 에이전트의 결정이며 그 결정은 트레이스에 문서화된다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].
- **redaction 누락(본 챕터 topic).** 트레이스를 데이터셋·협업 플랫폼·외부 공유로 옮길 때 PII/시크릿이 원문 그대로 새어나갈 수 있다. 트레이스가 1차 문서라는 말은 곧 trace_redaction이 1차 보안 통제라는 뜻이다. (redaction 산출 메커니즘은 Part 6 가드레일, prompt injection·trace redaction 테스트는 백엔드 `test/security/`가 강제.)

troubleshooting 공통 절차: ① 트레이스를 연다 → ② 추론이 어디서 어긋났는지(잘못 이해/잘못된 도구/루프) 짚는다 → ③ 그 직전 상태를 playground에 로드해 가설을 바꿔본다 → ④ 변경 전후 트레이스를 비교한다 → ⑤ 통과한 트레이스를 (redaction 후) 데이터셋에 추가해 회귀 eval로 고정한다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

## Worked Example

상황: '내 가게 매니저' 톤의 운영 에이전트가 "이번 주 매출 이상 원인 분석" 요청에서, 한 점포에 대해 같은 분석 도구를 반복 호출하며 끝내 빈 결론을 낸다. 모니터링상 에러율 0, uptime 정상이다 — 전형적인 "up이지만 형편없음"이다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

1. **디버깅 = 트레이스 분석.** 코드를 열지 않고 트레이스를 연다. 스텝 시퀀스를 보면 `analysis_tool`이 동일 파라미터로 3회 호출되고 매번 "no rows" 출력을 받는다. 코드의 리트라이는 정상이다. 진짜 버그는 에이전트가 "no rows" 메시지에서 쿼리 조건을 바꿔야 한다는 것을 학습하지 못한 추론 실패다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

2. **로직 breakpoint.** 3번째 호출 직전 트레이스 상태를 playground에 로드한다. context를 보니 점포 ID는 있으나 기간 필터가 비어 있었다. system prompt에 "도구가 빈 결과를 주면 입력 가정을 재검토하라"는 지침을 추가하고, 같은 상태에서 재실행해 에이전트가 기간을 보정한 새 호출을 내는지 확인한다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

3. **테스트 = eval-driven.** 실패했던 원래 트레이스를 (먼저 점포명·매출 수치 등 PII/민감 필드를 redaction한 뒤) 테스트 데이터셋에 추가한다. "빈 결과 후 입력 재검토" 케이스를 eval로 만들고, 프로덕션에서 상시 eval에 포함시켜 같은 추론 실패가 재발하면 즉시 잡히게 한다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

4. **프로파일·모니터링.** 같은 트레이스 패턴(중복 도구 호출)을 비용·효율 지표로 모니터링에 추가한다. 이제 모니터링은 uptime이 아니라 "도구 사용 효율·task 성공률" 같은 결정 품질을 본다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

5. **협업·분석 통합.** 픽스 검토는 GitHub PR(오케스트레이션 코드)뿐 아니라, 관측 플랫폼에서 해당 트레이스를 공유하고 "여기서 빈 결과를 무시함" 결정 지점에 코멘트를 달아 진행한다. analytics에서 "분석 요청 불만"이 보이면 곧장 트레이스로 내려가 원인을 확인한다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

결과적으로, 한 줄의 코드 수정 없이도 "프롬프트/컨텍스트 변경 → 트레이스 비교 → 회귀 eval 고정"이라는 트레이스 중심 루프로 품질을 끌어올렸다. 만약 트레이스가 없었다면 이 실패는 "에러 0"에 가려 영영 보이지 않았을 것이다 [src: in-software-the-code-documents-the-app-in-ai-the-traces-do].

## 근거 (Sources)
- [src: in-software-the-code-documents-the-app-in-ai-the-traces-do]
