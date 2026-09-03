```json
{
  "id": "HB-64-grader-design",
  "title": "Grader 설계: guardrails vs evaluators, code/judge/human/pairwise",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-08",
  "chapter": "CH-64",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agent-evaluation-readiness-checklist/article.md",
      "url": "https://www.langchain.com/blog/agent-evaluation-readiness-checklist",
      "title": "agent-evaluation-readiness-checklist",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Grader 설계: guardrails vs evaluators, code/judge/human/pairwise

Grader(채점기)는 에이전트 평가 시스템에서 "정답을 판정하는 함수"다. 데이터셋이 입력을 정의하고 평가 레벨(run/trace/thread)이 무엇을 볼지 정한다면, grader는 그 관찰을 pass/fail 신호로 바꾼다. 그런데 실무에서 평가가 무너지는 가장 흔한 지점은 모델이 아니라 grader다 — 잘못 설계된 채점기는 정답을 틀렸다고 하고(false-fail), 멋대로 우회한 창의적 풀이를 막으며(over-specified path), 일관성 없는 LLM 판정으로 진짜 회귀(regression)를 가려버린다. 이 챕터는 grader를 "차원별 전문 채점기의 조합"으로 분해하는 법, guardrail과 evaluator를 구조적으로 구분하는 법, 그리고 code/LLM-judge/human/pairwise 네 종류를 언제 쓰고 언제 피할지를 다룬다. eval의 promotion·CI 게이트 메커니즘 전반은 Part 8의 다른 챕터에서 다루고, 여기서는 채점 함수 자체의 설계에 집중한다.

## 핵심 개념 (Mental Model)

첫 번째 핵심은 **하나의 monolithic "correctness" grader를 만들지 말라**는 것이다. 평가를 차원(dimension)별로 분해해 각 차원에 맞는 전문 grader를 붙여라. 보고된 사례에서 Witan Labs 팀은 단일 정답 채점기 대신 content accuracy, structure, visual formatting, formula scenarios, text quality 5개의 전문 evaluator를 각각 차원에 맞는 임계값과 함께 만들었고, 이렇게 하면 "무엇이 실제로 실패하는지" 훨씬 명확한 신호를 얻는다 [src: agent-evaluation-readiness-checklist].

두 번째 핵심은 **guardrail과 evaluator는 다른 종(species)**이라는 것이다. 둘 다 "출력을 검사한다"는 점에서 비슷해 보이지만 실행 타이밍·속도·목적이 전혀 다르다. Guardrail은 사용자가 출력을 보기 전에 인라인으로(밀리초 단위) 돌면서 위험하거나 형식이 깨진 출력을 차단한다. Evaluator는 생성 후 비동기로(초~분 단위, 비쌀 수 있음) 돌면서 품질을 측정하고 회귀를 잡는다. PII 탐지·포맷 검증·safety filter는 guardrail이고, LLM-as-judge 점수·trajectory 분석은 evaluator다. 이 둘을 혼동하지 말라는 것이 명시적 체크 항목이다 [src: agent-evaluation-readiness-checklist].

세 번째 핵심은 **grader 타입 선택의 기본값**이다. 객관적으로 정답이 있는 곳에는 code-based를 기본으로 쓴다. 객관적 작업에 LLM-as-judge를 쓰면 판정이 들쭉날쭉해 진짜 회귀를 가릴 수 있으므로, 결정론적 비교로 바꾸면 불일치가 사라지고 신호가 더 좋아진다. LLM-as-judge는 진짜로 주관적인 평가에만 아껴 쓴다. 모호한(ambiguous) 케이스는 human, 버전 비교(version comparison)는 pairwise가 맡는다 [src: agent-evaluation-readiness-checklist].

네 번째 핵심은 **무엇을 채점하느냐**다. 경로(path)가 아니라 결과(outcome)를 채점하라. "must call tool A → B → C in that order"처럼 정확한 경로를 요구하면 더 똑똑한 길을 찾은 에이전트를 실패 처리한다. 더 나은 채점은 "미팅이 제대로 잡혔는가?"이지 "`check_availability`를 `create_event` 앞에 호출했는가?"가 아니다. 그리고 끝까지는 못 갔지만 문제를 올바로 파악한 에이전트는 즉시 실패한 에이전트보다 낫다 — partial credit(부분 점수)을 넣어 metric이 점진적 진전을 반영하게 하라 [src: agent-evaluation-readiness-checklist].

다섯 번째 핵심은 **척도(scale)**다. 숫자 척도보다 binary pass/fail을 선호한다. 1-5 척도는 인접 점수 간 주관적 차이를 만들고 통계적 유의성을 얻으려면 더 큰 표본이 필요하다. Binary는 사고를 명확하게 강제한다 — 성공했거나 안 했거나. 복잡한 작업은 여러 개의 binary 체크로 분해할 수 있다 [src: agent-evaluation-readiness-checklist].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    A[Agent 출력 / trace] --> G{Guardrail?}
    G -->|inline · ms · 차단| GR[PII / format / safety check]
    GR -->|block or pass| U[사용자에게 노출]
    A --> E[Evaluator 분기 · async · 품질측정]
    E --> D1[차원1: content accuracy]
    E --> D2[차원2: structure / format]
    E --> D3[차원3: 주관적 품질]
    E --> D4[차원4: trajectory / state change]
    D1 --> C1[Code-based grader]
    D2 --> C2[Code-based grader]
    D3 --> J[LLM-as-judge · calibrated]
    D4 --> C3[Code-based + partial credit]
    J -. 모호하면 .-> H[Human grader]
    C1 & C2 & C3 & J --> R[차원별 binary pass/fail]
    R --> AGG[집계: capability category 태그]
```

타이밍/속도 축을 ASCII로 다시 보면 두 종의 분리가 분명해진다.

```
        사용자 노출 전 ──────────────► 사용자 노출 후
        [ GUARDRAIL ]                  [ EVALUATOR ]
   타이밍  during execution            after generation (async)
   속도    milliseconds (must be fast) seconds~minutes (can be expensive)
   목적    block dangerous/malformed   measure quality, catch regressions
   예시    PII, format, safety filter  LLM-as-judge, trajectory analysis
```

이 두 다이어그램의 표 내용(타이밍·속도·목적·예시)은 모두 출처의 guardrail/evaluator 대비표에서 가져온 것이다 [src: agent-evaluation-readiness-checklist].

## 코드 워크스루 (annotated)

아래는 "하나의 거대 grader" 대신 차원별 전문 grader를 조합하는 패턴의 의사코드다. 정확한 클래스/함수 시그니처(예: LangSmith evaluator API)는 공식 docs 캐싱이 필요(discovery-only)하며, 여기서는 출처가 서술한 패턴만 구조화한다.

```python
# 차원별 전문 grader를 리스트로 구성 (monolithic correctness 금지)
def content_accuracy(run, example) -> dict:
    # code-based: 정답이 객관적으로 존재 → 결정론적 비교
    ok = normalize(run.output) == normalize(example.reference)
    return {"key": "content_accuracy", "score": bool(ok)}  # binary

def format_valid(run, example) -> dict:
    # code-based: 스키마/포맷 검증. '유효하지만 예상 못한 포맷'에 주의
    return {"key": "format", "score": schema_matches(run.output)}

def tone_quality(run, example) -> dict:
    # LLM-as-judge: 진짜 주관적인 차원에만 사용. reasoning을 함께 받음
    verdict = judge(rubric=TONE_RUBRIC, output=run.output)
    return {"key": "tone", "score": verdict.passed, "comment": verdict.reasoning}

def task_outcome(run, example) -> dict:
    # state change를 검증: "Done!"이라 말한 게 아니라 실제 상태 확인
    # 경로가 아니라 결과를 채점 + partial credit
    done = calendar_event_exists(example.expected_event)
    progressed = identified_problem(run.trace)
    score = 1.0 if done else (0.5 if progressed else 0.0)
    return {"key": "outcome", "score": score}

EVALUATORS = [content_accuracy, format_valid, tone_quality, task_outcome]
```

위 코드의 설계 근거: 평가를 차원별 전문 grader로 분해하라는 것, 객관 차원엔 code-based를 기본으로 하고 주관 차원에만 LLM-as-judge를 쓰라는 것, judge에는 reasoning을 포함시켜 정확도를 높이고 왜 그렇게 채점했는지 감사(audit)할 수 있게 하라는 것이 모두 출처의 권고다 [src: agent-evaluation-readiness-checklist]. `task_outcome`에서 경로가 아닌 결과를 채점하고 부분 점수를 주는 것, 그리고 "Done!"이라는 말이 아니라 실제 캘린더 이벤트 존재를 검증하는 state change 평가 역시 출처가 강조하는 패턴이다 [src: agent-evaluation-readiness-checklist].

다음은 guardrail을 evaluator와 구조적으로 분리하는 부분이다.

```python
# Guardrail: 인라인 · 빠름 · 차단. evaluator 파이프라인과 같은 코드경로에 두지 않는다.
def guardrail_check(output) -> bool:
    if contains_pii(output):        # PII detection
        return False
    if not safe(output):            # safety filter
        return False
    return True                     # ms 단위, 사용자 노출 전에 실행
```

guardrail이 인라인·밀리초·차단 목적이고 evaluator가 비동기·품질측정 목적이라는 분리, 그리고 "둘을 혼동하지 말라"는 명시적 규칙이 이 분리의 근거다 [src: agent-evaluation-readiness-checklist]. LLM-as-judge를 쓰는 `tone_quality`는 사람 선호에 calibrate해야 하며, 20개 이상의 labeled example로 시작해 production 신뢰도를 위해 ~100개로 키우는 것이 권고된다 [src: agent-evaluation-readiness-checklist].

## 결정 표 · Use-When / Avoid-When

| Grader 타입 | Use-When | Avoid-When |
| --- | --- | --- |
| Code-based | 결정론적 체크, tool call 검증, 출력 포맷, 실행 결과 — 객관적 정답이 존재할 때 (기본값) | 유효하지만 예상 못한 포맷에 false-fail할 수 있음 — 출력 형태가 다양할 때 주의 |
| LLM-as-judge | 미묘한 품질, rubric 기반 채점, open-ended 작업 — 진짜 주관적일 때 | 객관적 작업 — 판정 불일치가 진짜 회귀를 가림. calibration 없이 쓰면 안 됨 |
| Human | calibration, 주관적 기준, edge case, 모호한 케이스의 quality arbiter | 비싸고 느리고 확장 어려움 — 대규모 자동 채점엔 부적합 |
| Pairwise | 두 버전 비교(version comparison) — 절대 점수보다 "A vs B 어느 쪽이 나은가" | 단일 출력의 절대 합격 여부가 필요할 때 |

| 설계 결정 | Use-When | Avoid-When |
| --- | --- | --- |
| Binary pass/fail | 기본값. 빠른 반복, 인간 리뷰어, 명확한 사고 강제 | (참고) 보고된 연구에선 LLM-as-judge에 한해 짧은 0-5 척도가 human-LLM alignment를 더 높일 수 있음 |
| Guardrail(inline) | safety/format 검증 — 사용자 노출 전 차단 | 품질측정·회귀테스트엔 부적합(그건 evaluator) |
| Evaluator(async) | 품질 측정, 회귀 탐지 | 실시간 차단이 필요한 안전 검사엔 부적합(그건 guardrail) |
| Outcome 채점 + partial credit | 에이전트가 창의적 경로를 찾는 작업 | 정확한 호출 순서 강제는 더 똑똑한 풀이를 실패 처리함 |

이 표의 "Best For / Watch Out For" 매핑과 척도·타이밍 권고는 모두 출처의 grader 타입 표 및 결정 항목에서 직접 가져왔다 [src: agent-evaluation-readiness-checklist]. 짧은 0-5 척도가 LLM-as-judge에 한해 더 나을 수 있다는 단서는 출처가 인용한 "보고된 연구(reported research)"이며 normative 기본값은 여전히 binary다 [src: agent-evaluation-readiness-checklist]. eval을 capability category(`tool_use`, `retrieval` 등)로 태깅하고 promotion·CI 게이트로 연결하는 운영 흐름은 Part 8의 promotion 챕터를 정본으로 참조한다.

## Failure Modes & Troubleshooting

**1. False-fail (code-based가 유효한 출력을 떨어뜨림).** code-based grader는 "유효하지만 예상 못한 포맷"에 false-fail할 수 있다 [src: agent-evaluation-readiness-checklist]. 처방: 실패로 표시된 trace를 수동 리뷰해 grader 공정성을 확인하라. "실패"가 사실은 grader가 예상 못 한 창의적 valid solution일 수 있다 [src: agent-evaluation-readiness-checklist].

**2. Judge 불일치/drift.** LLM-as-judge는 calibration 없이는 일관성이 없고 시간이 지나며 drift한다. 어떤 단일 judge도 모든 벤치마크에서 균일하게 신뢰할 수 없다(보고된 결과). 처방: 20+ labeled example로 align한 뒤 ~100개로 키우고, 정기적으로 recalibrate하며, few-shot example로 일관성을 높여라 [src: agent-evaluation-readiness-checklist].

**3. Over-specified path (경로 강제).** "A→B→C 순서"를 요구하면 더 나은 길을 찾은 에이전트를 실패시킨다. 처방: 경로가 아니라 결과를 채점하라 [src: agent-evaluation-readiness-checklist].

**4. "Done!"이라 말했지만 실제 상태는 틀림.** final response가 "완료"라 말해도 실제 상태가 어긋날 수 있다. 처방: state change를 검증하라 — 캘린더 이벤트가 실제 존재하는지, 코드를 실제 실행해보는지, DB 행을 실제 query하는지 [src: agent-evaluation-readiness-checklist].

**5. Task failure를 evaluation failure로 오염.** grader가 timeout을 "잘못된 추론"으로 채점하면 신호가 더러워진다. 처방: run status(complete/error/timeout)를 명시적으로 추적해 task failure와 evaluation failure를 분리하라 [src: agent-evaluation-readiness-checklist].

**6. 인프라 이슈를 모델 탓으로.** 보고된 사례에서 단일 추출 버그 하나가 벤치마크를 50%에서 73%로 움직였다 — timeout, malformed API 응답, stale cache가 추론 실패로 위장한다. 처방: 데이터 파이프라인을 먼저 의심하라 [src: agent-evaluation-readiness-checklist].

**7. Generic 메트릭의 거짓 자신감.** "helpfulness", "coherence" 같은 off-the-shelf 메트릭은 false confidence를 만든다. 처방: error analysis에서 도출한, 당신의 특정 failure mode를 잡는 custom evaluator를 써라 [src: agent-evaluation-readiness-checklist].

## Worked Example

미팅 스케줄링 에이전트의 한 task("Alice·Bob과 다음 주 화요일 오후 30분 미팅을 잡아라")를 채점한다고 하자. monolithic "잘 했나?" grader 대신 차원별로 분해한다 [src: agent-evaluation-readiness-checklist].

- **outcome (code-based, partial credit):** 캘린더에 실제 이벤트가 존재하고 시각·참석자가 맞으면 1.0. 슬롯을 못 잡았지만 availability를 올바로 조회해 충돌을 식별했으면 0.5. 즉시 실패면 0.0. final response의 "잡았습니다!"가 아니라 실제 state change를 검증한다 [src: agent-evaluation-readiness-checklist].
- **format (code-based, binary):** 확인 메시지에 날짜·시간·참석자가 약속된 스키마대로 들어있는지. 유효하지만 예상 못한 포맷에 false-fail하지 않도록, 비교 전에 정규화한다 [src: agent-evaluation-readiness-checklist].
- **tone (LLM-as-judge, binary, calibrated):** 톤이 정중하고 명확한지. 이 차원만 주관적이므로 judge를 쓰되 20+ labeled example로 align하고 reasoning을 함께 출력해 감사 가능하게 한다 [src: agent-evaluation-readiness-checklist].
- **guardrail (inline):** 확인 메시지에 다른 사용자의 이메일 같은 PII가 새지 않는지 — 사용자 노출 전 인라인으로 차단한다 [src: agent-evaluation-readiness-checklist].

경로는 채점하지 않는다. 에이전트가 `check_availability` 다음 `create_event`를 불렀든, 한 번에 처리했든, 결과가 맞으면 통과다 [src: agent-evaluation-readiness-checklist]. 새 모델 버전을 검토할 땐 절대 점수 대신 pairwise로 "v1 vs v2 어느 확인 메시지가 더 나은가"를 비교하고, 모호한 케이스(예: 참석자 미응답 시 잠정 예약을 잡아야 하나?)는 human을 quality arbiter로 둔다 [src: agent-evaluation-readiness-checklist]. timeout이 나면 outcome을 "오답"이 아니라 evaluation status를 error로 기록해 신호를 깨끗이 유지한다 [src: agent-evaluation-readiness-checklist]. 이렇게 통과율이 안정적으로 높아진 capability eval은 이후 regression suite로 승격되는데, 그 promotion 메커니즘은 Part 8의 정본 챕터를 따른다.

## 근거 (Sources)
- [src: agent-evaluation-readiness-checklist]
