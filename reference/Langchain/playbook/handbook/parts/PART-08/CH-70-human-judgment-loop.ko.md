```json
{
  "id": "HB-70-human-judgment-loop",
  "title": "improvement loop 속 human judgment: Align Evals·annotation·golden dataset",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-08",
  "chapter": "CH-70",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/human-judgment-in-the-agent-improvement-loop/article.md",
      "url": "https://www.langchain.com/blog/human-judgment-in-the-agent-improvement-loop",
      "title": "human-judgment-in-the-agent-improvement-loop",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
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

# improvement loop 속 human judgment: Align Evals·annotation·golden dataset

에이전트를 만든다는 것은 결국 "무엇이 좋은 출력인가"를 정의하는 일이다. 그런데 그 정의의 상당 부분은 문서화되지 않은 채 도메인 전문가의 머릿속에만 있는 암묵지(tacit knowledge)다 [src: human-judgment-in-the-agent-improvement-loop]. 이 챕터는 그 암묵지를 **자동화된 evaluator**로 옮겨, 사람의 판단을 한 번 캡처하면 무한히 재사용하는 improvement loop를 어떻게 설계하는지 다룬다. 핵심 도구는 세 가지다: 사람 판단에 LLM judge를 맞추는 Align Evaluator, 전문가가 trace를 검토하는 annotation queue, 그리고 "최소한 이만큼은 한다"는 기준선인 golden dataset. eval 메커니즘 자체의 레벨/grader 분류 정본은 Part 8 전반에 있으며, 이 챕터는 그중 **사람의 판단을 루프에 주입하는 지점**에 집중한다.

## 핵심 개념 (Mental Model)

가장 중요한 한 문장: **사람을 대량 수동 리뷰어로 쓰지 말고, 자동 evaluator의 설계자·보정자로 써라** [src: human-judgment-in-the-agent-improvement-loop]. 팀이 아무리 크고 자원이 많아도 모든 출력을 사람이 일일이 보는 것은 거의 항상 비경제적이다. 확장 가능한 접근은 전문가 판단을 자동 평가로 번역해, 넓고 지속적으로 테스트하는 것이다. 사람 시간 1단위에서 최대 레버리지를 뽑는 방식이 이 챕터의 전제다 [src: human-judgment-in-the-agent-improvement-loop].

두 번째 통찰: **에이전트가 무엇을 할지는 실행 전엔 알 수 없다(It's impossible to know what an AI agent will do until it runs)** [src: human-judgment-in-the-agent-improvement-loop]. 에이전트의 행동은 코드가 아니라 LLM의 실시간 추론이 결정하고, 입력은 자유 텍스트라 예측이 어렵다. 따라서 사용자 앞에 빠르게 내놓고 데이터를 모으는 tight iteration loop가 성공의 조건이다.

improvement loop는 세 phase로 돈다 [src: human-judgment-in-the-agent-improvement-loop]:
1. **v1 구현** — 개발 전부터 최소한의 시나리오·기대 동작을 요구사항에 넣고, datasets/evaluations로 ground truth를 만든다.
2. **배포 후 모니터링** — production trace에 online evaluator를 돌려 "사람 주의가 필요한 곳"만 골라낸다.
3. **다음 버전** — production 데이터를 큐레이션해 다음 테스트 스위트로 만든다.

사람 판단이 들어가는 세 컴포넌트는 workflow design(결정론적 코드로 강제할 critical step — risk/compliance 전문가 입력 필요), tool design(flexibility vs control 트레이드오프), agent context(무엇을 progressive disclosure할지)다 [src: human-judgment-in-the-agent-improvement-loop]. 그리고 readiness 관점에서 가장 먼저 해야 할 일은 인프라가 아니라 **실제 trace 20-50개를 손으로 읽는 것**이다 — 어떤 자동 시스템보다 failure pattern을 많이 배운다 [src: agent-evaluation-readiness-checklist].

핵심 원칙 묶음:
- **capability eval과 regression eval을 분리한다.** capability는 "무엇을 할 수 있나?"(낮은 pass rate에서 시작해 올라갈 언덕), regression은 "여전히 되나?"(~100% pass, 후퇴 감지) [src: agent-evaluation-readiness-checklist].
- **outcome를 채점하라, 경로가 아니라.** "A→B→C 순서로 호출"을 요구하면 더 똑똑한 경로를 찾은 에이전트를 떨어뜨린다 [src: agent-evaluation-readiness-checklist].
- **binary pass/fail를 선호**하고, 주관적 차원만 LLM-as-judge로 보내며 그것은 반드시 사람에 보정한다 [src: agent-evaluation-readiness-checklist].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph DEV[Phase 1 · Development]
        SME1[도메인 전문가] -->|성공 기준 정의| DS[datasets · ground truth]
        DS --> EVAL[offline evaluations]
        EVAL -->|annotate| ALIGN[Align Evaluator: judge↔human 보정]
    end
    subgraph PROD[Phase 2 · Production 모니터링]
        TRACE[traces] --> ONLINE[online evaluators]
        ONLINE -->|매우 부정 점수| AQ[annotation queue]
        ONLINE -->|borderline 점수| ADJ[evaluator 자체 조정]
        ONLINE -->|스파이크| ALERT[alerts]
        TRACE --> INS[Insights / ad-hoc 탐색]
    end
    subgraph NEXT[Phase 3 · 다음 버전]
        AQ -->|전문가 선별| GOLD[golden dataset]
        GOLD --> REG[regression suite]
        REG --> CICD[CI/CD quality gate]
    end
    ALIGN --> ONLINE
    INS --> AQ
    CICD -->|promote| PROD
    PROD -.production 실패 환류.-> DS
```

위 그림에서 사람(SME)이 직접 손대는 노드는 세 곳뿐이다: 성공 기준 정의, Align 보정, annotation queue 선별. 나머지는 자동 evaluator가 사람 판단을 대리한다 [src: human-judgment-in-the-agent-improvement-loop]. borderline 점수는 "에이전트가 틀렸다"가 아니라 "evaluator를 조정하라"는 신호라는 점이 미묘하지만 중요하다 [src: human-judgment-in-the-agent-improvement-loop].

## 코드 워크스루 (annotated)

아래는 trace → annotation queue → golden dataset → regression gate 흐름을 **개념적 의사코드**로 그린 것이다. LangSmith SDK의 정확한 함수 시그니처·클래스명·CLI 인자는 공식 docs 캐싱이 필요하며 여기서는 discovery-only다(docs.langchain.com 링크는 발견용일 뿐 normative 근거가 아니다).

```python
# 1) online evaluator: production trace에 비동기로 점수를 붙인다.
def online_eval(trace) -> Feedback:
    frustration = llm_judge(trace, rubric="user expressed frustration?")  # subjective → judge
    bad_sql     = code_check(trace, rule="slow_or_dangerous_sql")         # objective → code
    return Feedback(score=combine(frustration, bad_sql))

# 2) 라우팅: 점수에 따라 사람 주의를 '필요한 곳에만' 보낸다.
def route(trace, fb):
    if fb.score <= VERY_NEGATIVE:   send_to_annotation_queue(trace)  # 무언가 잘못됨 → 전문가 검토
    elif fb.is_borderline():        flag_evaluator_for_review(fb)    # 평가자 자체를 조정
    if fb.spiked():                 trigger_alert(fb)

# 3) golden dataset 큐레이션: judge가 '고품질'로 표시한 후보를 전문가가 최종 승인.
def curate_golden(candidates):
    for trace in candidates:                 # online score로 후보 필터
        if expert_confirms_in_queue(trace):  # 사람이 진짜 best-work인지 결정
            golden_dataset.add(to_example(trace))

# 4) CI/CD quality gate: regression은 ~100% 통과해야 promote.
def quality_gate(version):
    offline = run(version, regression_suite, graders="cheap_code_based")  # 매 커밋
    if not offline.all_pass(): block_and_route_failures_to_queue()
    online = run(version, preview_traffic, graders="llm_as_judge")        # preview에서만 비싼 judge
    return offline.all_pass() and online.all_pass()
```

설계 의도를 산문으로 짚으면: (2)에서 online evaluator는 사람을 부르는 게 아니라 **사람이 봐야 할 trace를 선별**한다 — 매우 부정적 점수만 큐로, borderline은 evaluator 조정으로 분기한다 [src: human-judgment-in-the-agent-improvement-loop]. (3)의 golden dataset은 "지금까지의 최고작" 모음으로, 미래 버전이 최소한 이만큼은 하도록 보장하는 baseline이다 [src: human-judgment-in-the-agent-improvement-loop]. (4)에서 매 커밋엔 싸고 빠른 code-based grader를, preview/production 평가에만 비싼 LLM-as-judge를 쓰는 비용 배분이 핵심이며, 게이트 실패 trace는 버리지 않고 annotation queue로 보내 다시 환류시킨다 [src: agent-evaluation-readiness-checklist]. durable execution이나 streaming 같은 런타임 메커니즘은 여기서 다루지 않는다(정본 CH-11/CH-12).

## 결정 표 · Use-When / Avoid-When

| 결정 | Use-When | Avoid-When | 근거 |
|------|----------|------------|------|
| code-based grader | 객관적 정답이 있음(format, tool call, SQL 안전성) | 뉘앙스·품질 판단 | [src: agent-evaluation-readiness-checklist] |
| LLM-as-judge | 주관적·rubric 기반·open-ended | 객관 정답 존재(judge가 inconsistent해 regression을 가림) | [src: agent-evaluation-readiness-checklist] |
| Align Evaluator로 보정 | judge가 비개발 stakeholder 판단을 흉내 내야 할 때 | 결정론적 비교로 충분할 때 | [src: human-judgment-in-the-agent-improvement-loop] |
| annotation queue | 매우 부정 점수 trace, golden 후보 선별 | 모든 trace를 무차별로 보낼 때(비경제적) | [src: human-judgment-in-the-agent-improvement-loop] |
| capability eval | 어려운 새 능력의 진척 측정(낮은 pass에서 출발) | 이미 되는 것 보호가 목적 | [src: agent-evaluation-readiness-checklist] |
| regression eval | 후퇴 방지(~100% pass, CI 게이트) | 아키텍처가 아직 바뀌는 중(run-level은 깨짐) | [src: agent-evaluation-readiness-checklist] |
| guardrail(inline) | 실행 중·사용자 노출 전 차단(PII, format, safety) | 비동기 품질 측정 | [src: agent-evaluation-readiness-checklist] |
| binary pass/fail | 사람 리뷰·빠른 반복 | 미세한 차이를 꼭 구분해야 할 때(단, 복잡 과제는 binary로 분해 권장) | [src: agent-evaluation-readiness-checklist] |
| 결정론적 코드로 step 강제 | 규제·고위험에서 critical step 보장 필요 | LLM 자율 시퀀싱으로 충분하고 유연성이 더 중요 | [src: human-judgment-in-the-agent-improvement-loop] |

## Failure Modes & Troubleshooting

- **인프라 버그를 추론 실패로 오진.** Witan Labs 사례에서 단일 추출 버그를 고치자 벤치마크가 50%→73%로 올랐다(보고된 결과) [src: agent-evaluation-readiness-checklist]. timeout, malformed API 응답, stale cache가 reasoning failure로 위장한다 → 에이전트를 탓하기 전에 데이터 파이프라인부터 점검하라.
- **task failure와 evaluation failure를 혼동.** grader가 timeout을 "잘못된 추론"으로 표시하면 신호가 오염된다. run status(complete/error/timeout)를 명시적으로 추적해 둘을 분리하라 [src: agent-evaluation-readiness-checklist].
- **judge가 사람보다 엄격/관대.** Align Evaluator 화면에서 judge가 사람보다 strict하면 system prompt를 완화하는 식으로 보정한다(예시 캡션의 professionalism judge) [src: human-judgment-in-the-agent-improvement-loop]. 보정 없이 LLM-as-judge를 객관 과제에 쓰면 inconsistent 판정이 real regression을 가린다 [src: agent-evaluation-readiness-checklist].
- **경로를 채점해 창의적 정답을 오탈락.** "must call A→B→C"는 더 나은 경로를 찾은 에이전트를 실패시킨다. outcome를 채점하고 점진적 진척에 partial credit을 부여하라 [src: agent-evaluation-readiness-checklist].
- **State change를 검증 안 함.** "Meeting scheduled!"라고 말만 하고 캘린더엔 없을 수 있다. 말하는 게 아니라 하는(do) 에이전트는 실제 artifact(파일·DB row·캘린더 이벤트)를 확인해야 한다 [src: agent-evaluation-readiness-checklist].
- **eval 스위트 비대화.** eval을 무작정 늘리면 진척의 착시만 생기고 production과 무관한 스위트를 최적화하게 된다. 신호 없는 eval은 주기적으로 prune하라 [src: agent-evaluation-readiness-checklist].
- **pass rate plateau.** 같은 유형 과제를 더 추가해도 새 failure mode가 안 나오면 saturated 신호다 — 더 어려운 과제·새 차원으로 진화시켜라 [src: agent-evaluation-readiness-checklist].
- **non-determinism으로 노이즈.** 단일 실행 벤치마크는 시끄럽다. 여러 trial을 돌려 confidence interval을 계산하고 개선을 선언하기 전 pass@k/pass^k를 product 요구에 맞게 골라라 [src: agent-evaluation-readiness-checklist].
- **trial 간 상태 누수.** trial 2가 trial 1의 artifact를 보면 독립성이 깨진다 — coding은 fresh container, DB는 snapshot/restore로 격리하라 [src: agent-evaluation-readiness-checklist].

## Worked Example

trader copilot(자연어 질문 → SQL → 답변)을 따라가 보자 [src: human-judgment-in-the-agent-improvement-loop].

1. **개발 전:** 데이터 사이언스 팀과 함께 "today's exposure", "recent volatility" 같은 거래 관행을 풀어, 정답이 명확한 과제로 만든다. 두 전문가가 pass/fail에 합의 못 하면 과제를 다듬는다 — "문서를 잘 요약" 대신 "이 회의록에서 액션 아이템 3개를 owner 포함 20단어 미만으로 추출"처럼 [src: agent-evaluation-readiness-checklist]. ground truth datasets(질문↔정답, good SQL 예시)를 손으로 만들고 reference solution으로 풀 수 있음을 증명한다.

2. **workflow에 결정론적 게이트:** LLM이 SQL을 자율 생성·실행하되, 답을 trader에게 돌려주기 전 firm의 risk/compliance 기준을 만족하는지 코드로 강제 검증한다. 이 체크는 risk/compliance 전문가 입력으로 만든다 [src: human-judgment-in-the-agent-improvement-loop]. SQL 안전성은 code-based, "trader가 만족했나"는 LLM-as-judge로 차원을 나눈다.

3. **배포 후:** tracing으로 모든 상호작용을 캡처하고, online evaluator로 (a) 느리거나 위험한 SQL을 코드 체크하고 (b) 사용자 불만을 judge로 감지한다. 매우 부정적 trace는 annotation queue로 보내 SME가 검토하고, borderline 점수는 judge를 조정한다 [src: human-judgment-in-the-agent-improvement-loop]. Insights/ad-hoc 탐색으로 질문을 use case 클러스터로 묶어 다음 제품 기회를 발견한다.

4. **golden dataset:** 운영 데이터가 쌓이면 online score로 "고품질" 후보를 추리고, annotation queue에서 SME가 진짜 best-work만 golden에 넣는다. 이 golden은 v2 이후가 최소한 이만큼은 하도록 보장하는 baseline이 된다 [src: human-judgment-in-the-agent-improvement-loop]. 잘 고른 수백 개면 충분하며, 검증 안 된 합성 수백 개보다 손검토 20-50개가 낫다 [src: agent-evaluation-readiness-checklist].

5. **promotion:** 일관되게 높은 pass rate의 capability eval을 regression suite로 승격하고, 매 커밋엔 싼 code grader로 CI 게이트를 통과시킨다. preview에서만 비싼 judge를 돌리고, 모든 게이트를 통과해야 production으로 promote한다. 실패 trace는 큐로 환류해 다음 dataset이 된다 [src: agent-evaluation-readiness-checklist]. 이렇게 사람 피드백 → 더 나은 evaluator·테스트·에이전트 → 더 많은 데이터의 flywheel이 돈다 [src: human-judgment-in-the-agent-improvement-loop].

## 근거 (Sources)
- [src: human-judgment-in-the-agent-improvement-loop]
- [src: agent-evaluation-readiness-checklist]
