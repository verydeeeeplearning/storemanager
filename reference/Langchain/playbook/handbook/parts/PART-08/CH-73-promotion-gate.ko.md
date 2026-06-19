```json
{
  "id": "HB-73-promotion-gate",
  "title": "production readiness와 promotion gate: regression suite·CI/CD·flywheel",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-08",
  "chapter": "CH-73",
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
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/human-judgment-in-the-agent-improvement-loop/article.md",
      "url": "https://www.langchain.com/blog/human-judgment-in-the-agent-improvement-loop",
      "title": "human-judgment-in-the-agent-improvement-loop",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# production readiness와 promotion gate: regression suite·CI/CD·flywheel

agent를 production으로 보내는 일은 "다 됐다"는 선언이 아니라 게이트(gate)를 통과시키는 일이다. 이 챕터는 capability eval에서 시작해 regression suite로 승격(promotion)하고, 그 regression suite를 CI/CD의 자동 quality gate로 묶고, 마지막으로 production trace를 다시 dataset으로 흘려보내 다음 버전을 더 좋게 만드는 flywheel을 닫는 전 과정을 다룬다. eval의 메커니즘 자체(grader 설계, dataset 구성, judge calibration)는 Part 8의 다른 챕터가 정본이고, 여기서는 그 eval들을 **출시 결정에 묶는 통제 구조**에 초점을 둔다. durable execution/checkpoint는 CH-11, streaming은 CH-12, Skills 정본은 CH-82를 참조한다.

## 핵심 개념 (Mental Model)

promotion gate의 출발점은 두 종류의 eval을 **분리**하는 것이다. capability eval은 "이걸 할 수 있나?"를 묻고 낮은 pass rate에서 시작해 올라야 할 언덕(hill)을 준다. regression eval은 "여전히 되나?"를 묻고 ~100% pass rate를 유지하며 backsliding을 잡는다. 둘을 섞으면 둘 다 망가진다 — 기존 동작만 지키면 개선이 멈추고, 새 능력만 좇으면 regression을 출시하게 된다 [src: agent-evaluation-readiness-checklist].

promotion gate의 핵심 메커니즘은 **승격(promotion)**이다. capability eval이 일관되게 높은 pass rate를 보이면, 즉 언덕을 다 올랐으면, 그것을 regression suite로 옮긴다. "이걸 할 수 있나?"였던 task가 "여전히 이걸 할 수 있나?"로 신분이 바뀐다 [src: agent-evaluation-readiness-checklist]. 한 번 정복한 고지는 다시 잃지 않도록 지킨다는 발상이다.

게이트를 자동으로 강제하려면 평가의 **timing**과 **cost**를 나눠야 한다. 모든 commit마다 도는 CI에서는 싸고 빠른 code-based grader를 쓰고, 비싼 LLM-as-judge는 preview/production 단계로 미룬다 [src: agent-evaluation-readiness-checklist]. 또 guardrail(inline·runtime·milliseconds, 위험·malformed 출력 차단)과 evaluator(async·초~분 단위, 품질 측정·regression 포착)를 혼동하지 않는다 [src: agent-evaluation-readiness-checklist].

마지막 축은 **사람의 판단을 평가에 녹이는 것**이다. 가장 성공적인 팀은 사람이 대량의 출력을 수동 리뷰하는 대신, 사람이 automated evaluator를 설계·calibration하도록 한다. 전문가 판단을 automated eval로 번역해야 넓고 지속적으로 테스트할 수 있다 [src: human-judgment-in-the-agent-improvement-loop]. 그리고 production 성공·실패가 다시 dataset·error analysis·eval 개선으로 돌아오는 flywheel이 agent를 시간이 갈수록 좋게 만든다 [src: agent-evaluation-readiness-checklist].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph DEV["Development (offline)"]
    CAP["capability evals<br/>낮은 pass rate, 오를 언덕"]
    PROMO{{"일관되게 높은<br/>pass rate?"}}
    REG["regression suite<br/>~100% pass 유지"]
    CAP -->|promote| PROMO
    PROMO -->|yes| REG
    PROMO -->|no| CAP
  end

  subgraph CI["CI/CD quality gate"]
    G1["1. code/prompt change<br/>(git push / PromptHub)"]
    G2["2. offline evals<br/>cheap code-based grader"]
    G3["3. preview deploy"]
    G4["4. online evals<br/>LLM-as-judge, live data"]
    G5["5. promote to prod<br/>OR route to annotation queue"]
    G1 --> G2 --> G3 --> G4 --> G5
  end

  subgraph PROD["Production (online + ad-hoc)"]
    OE["online evaluators<br/>+ alerts"]
    AQ["annotation queue<br/>(SME review)"]
    UF["user feedback"]
    GOLD["golden dataset"]
  end

  REG --> G2
  G5 -->|fail| AQ
  G5 -->|pass| OE
  OE --> AQ
  UF --> AQ
  AQ --> GOLD
  GOLD -.flywheel.-> CAP
  OE -.flywheel.-> CAP
```

위 flywheel 폐곡선(production → annotation queue → golden dataset → 다시 dataset/eval)은 두 소스가 공통으로 강조하는 구조다 [src: agent-evaluation-readiness-checklist] [src: human-judgment-in-the-agent-improvement-loop].

## 코드 워크스루 (annotated)

아래는 promotion gate의 **개념 골격**을 의사코드로 보인 것이다. 정확한 SDK 시그니처(LangSmith의 evaluate/dataset/online-eval API, GitHub Actions step 이름 등)는 공식 docs 캐싱이 필요하다(discovery-only) — 블로그는 패턴 증거이지 normative API가 아니다.

```python
# 1) capability vs regression을 별도 suite로 운영
capability_suite = EvalSuite(tag="capability")   # 낮은 pass rate에서 시작
regression_suite = EvalSuite(tag="regression")   # ~100% 유지 목표

def maybe_promote(task, history):
    # 최근 N회 실험에서 일관되게 통과했는가
    recent = history.last_runs(task, n=10)
    if all(r.passed for r in recent) and len(recent) >= 10:
        capability_suite.remove(task)
        regression_suite.add(task)   # "할 수 있나?" -> "여전히 되나?"
```

승격 기준을 "한 번 통과"가 아니라 "일관되게 높은 pass rate"로 두는 것이 핵심이다. 모델 출력은 run마다 흔들리므로 단일 run 벤치마크는 noisy하다 — 여러 trial을 돌리고 confidence interval을 계산한 뒤 개선을 선언한다 [src: agent-evaluation-readiness-checklist].

```python
# 2) CI quality gate: 싼 grader는 매 commit, 비싼 judge는 preview에서만
def ci_pipeline(change):
    # 단계 2: 모든 commit — code-based(결정론) grader
    if not run_offline(regression_suite, grader="code_based").all_pass():
        return BLOCK("regression 실패: 머지 차단")

    preview = deploy_preview(change)          # 단계 3

    # 단계 4: preview에서만 비싼 LLM-as-judge
    online = run_online(preview, grader="llm_judge", data="live")
    if not online.gates_pass():
        route_to_annotation_queue(online.failures)   # 단계 5(fail)
        alert_team(online)
        return BLOCK("online gate 실패")
    return PROMOTE_TO_PROD(preview)            # 단계 5(pass)
```

이 5단계 흐름(change → offline → preview → online → promote-or-route)은 readiness 체크리스트가 제시한 전형적 flow를 그대로 따른다 [src: agent-evaluation-readiness-checklist]. fail은 단순 차단이 아니라 실패 trace를 annotation queue로 보내고 팀에 alert하는 것까지가 게이트의 책임이다 [src: agent-evaluation-readiness-checklist].

```python
# 3) flywheel: production trace -> golden dataset -> 다음 capability eval
def harvest_to_golden(production_traces):
    # online evaluator 점수로 후보 선별
    candidates = [t for t in production_traces if t.judge_score.high()]
    # 사람(SME)이 annotation queue에서 최종 선별
    approved = annotation_queue.review(candidates)   # 사람 판단
    golden_dataset.extend(approved)                  # baseline 보장용
```

golden dataset은 "지금까지의 최고 작업" 모음으로, 미래 버전이 최소한 그만큼은 해내도록 보장하는 baseline이다. online evaluator 점수로 후보를 찾고 annotation queue에서 SME가 진짜 golden에 속하는지 결정하는 2단계 curation이 권장된다 [src: human-judgment-in-the-agent-improvement-loop]. 자동 시스템이 후보 dataset을 만들 수 있지만, 균형 잡히고 대표성 있는 평가 셋을 고르는 데는 사람의 판단이 필요하다 [src: human-judgment-in-the-agent-improvement-loop].

## 결정 표 · Use-When / Avoid-When

| 결정 대상 | Use-When | Avoid-When |
| --- | --- | --- |
| capability eval로 둘 때 | 아직 못 하는 능력을 측정, 낮은 pass rate에서 hill climbing | 이미 100%로 안정화 — regression으로 승격할 때 [src: agent-evaluation-readiness-checklist] |
| regression suite로 승격 | 최근 여러 실험에서 일관되게 높은 pass rate | 통과가 단발성이거나 confidence interval이 넓을 때 [src: agent-evaluation-readiness-checklist] |
| code-based grader (CI) | 객관적 정답·tool call·format·실행 결과, 매 commit | 주관적·뉘앙스 품질 평가 [src: agent-evaluation-readiness-checklist] |
| LLM-as-judge (preview/prod) | 주관적 rubric, online 품질 모니터링 | 비용 민감한 매 commit CI 게이트 [src: agent-evaluation-readiness-checklist] |
| guardrail (inline) | PII·safety·format을 사용자 노출 전 차단, ms 단위 | 품질·regression 측정(이건 evaluator 영역) [src: agent-evaluation-readiness-checklist] |
| 사람을 evaluator 설계에 투입 | 전문가 판단을 automated eval로 번역·calibration | 대량 출력을 사람이 수동 전수 리뷰(비경제적) [src: human-judgment-in-the-agent-improvement-loop] |
| golden dataset 구축 | v2+ baseline 보장, production 누적 후 | cold start·production 데이터 없을 때(seed부터) [src: human-judgment-in-the-agent-improvement-loop] |
| binary pass/fail | 명확한 게이트 판정, 빠른 iteration | (참고) judge 정밀 비교엔 short scale이 정렬 더 좋다는 reported 연구 있음 [src: agent-evaluation-readiness-checklist] |

## Failure Modes & Troubleshooting

- **infra 문제를 agent 문제로 오진.** timeout·malformed API 응답·stale cache가 reasoning 실패로 위장한다. data pipeline을 먼저 점검한다. (reported) 단일 추출 버그 하나가 벤치마크를 50%→73%로 움직인 사례가 있다 [src: agent-evaluation-readiness-checklist].
- **task failure와 evaluation failure를 안 나눔.** grader가 timeout을 "잘못된 추론"으로 표시하면 신호가 오염된다. run status(complete/error/timeout)를 명시적으로 추적한다 [src: agent-evaluation-readiness-checklist].
- **경로를 채점.** "tool A→B→C 순서로 호출"을 요구하면 더 영리한 경로를 찾은 agent를 떨어뜨린다. 결과를 채점하라 — "회의가 제대로 잡혔나"이지 "check_availability를 create_event 앞에 불렀나"가 아니다 [src: agent-evaluation-readiness-checklist].
- **state change를 검증 안 함.** "Done!"이라고 말해도 실제 state는 틀릴 수 있다. 일정이면 캘린더 이벤트가 실제로 존재하는지, 코드면 실행, DB면 row를 query해 확인한다 [src: agent-evaluation-readiness-checklist].
- **plateau에서 같은 eval 갈기.** pass rate가 정체되고 같은 유형 task를 더해도 새 failure mode가 안 나오면 진화시킨다 — 더 어려운 task, 새 능력, 다른 차원으로. 포화된 eval을 가는 것은 노력 낭비다 [src: agent-evaluation-readiness-checklist].
- **judge drift.** judge는 시간이 지나며 표류하고, 단일 judge가 모든 벤치마크에서 균일하게 신뢰되지는 않는다(reported). 주기적으로 recalibrate하고 reasoning을 출력에 포함해 감사 가능하게 한다 [src: agent-evaluation-readiness-checklist].
- **annotation queue 점수의 의미 혼동.** 매우 부정적 점수는 agent에 문제가 있다는 신호지만, borderline 점수는 evaluator 자체를 조정해야 한다는 신호다 — 둘을 같게 처리하면 잘못된 곳을 고친다 [src: human-judgment-in-the-agent-improvement-loop].
- **trial 간 state 누수.** trial 2가 trial 1의 artifact를 보면 결과가 독립적이지 않다. 깨끗·격리된 환경(coding=fresh container, DB=snapshot/restore)을 보장한다 [src: agent-evaluation-readiness-checklist].

## Worked Example

내 가게 매니저의 가상 capability를 예로 promotion gate를 끝까지 돌려보자(제품 API가 아닌 패턴 예시).

1. **capability eval 시작.** "마감 정산 보고서에서 누락 매출 3건을 찾아 사유와 함께 알린다"라는 task를 만든다. 성공 기준은 모호하지 않게: 각 항목 < 20자, 사유 포함. reference solution을 붙여 풀 수 있음을 증명한다 [src: agent-evaluation-readiness-checklist]. 초기 pass rate는 낮게 시작한다.

2. **error analysis로 grader 만들기.** 실패 trace 20-50건을 open coding으로 읽고 failure taxonomy(prompt 문제 / tool 설계 / model 한계 / data gap)로 분류한다. 여기서 발견한 **나의 구체적 failure mode**에 맞춘 custom grader를 만든다 — 일반 "helpfulness" 메트릭은 쓰지 않는다 [src: agent-evaluation-readiness-checklist].

3. **사람을 evaluator에 녹이기.** "정산 사유 설명이 점주에게 납득되는가"는 주관적이므로 LLM-as-judge로 두되, SME(예: 회계 담당) 라벨 20+개로 calibration하고 점차 ~100개로 키운다. judge 출력에 reasoning을 포함시킨다 [src: agent-evaluation-readiness-checklist]. 이 calibration UI를 사람이 운전하게 해 사람 시간의 ROI를 높인다 [src: human-judgment-in-the-agent-improvement-loop].

4. **승격.** 10회 연속 실험에서 이 task가 일관되게 통과하면 capability → regression suite로 옮긴다. 이제 "할 수 있나?"가 "여전히 되나?"가 됐다 [src: agent-evaluation-readiness-checklist].

5. **CI gate에 묶기.** 매 commit CI는 regression suite를 code-based grader로 돌려 통과 못 하면 머지 차단. 통과 시 preview 배포 후 live 유사 데이터에 LLM-as-judge online eval. 모든 gate 통과 시에만 production 승격, 실패 trace는 annotation queue로 보내고 alert [src: agent-evaluation-readiness-checklist].

6. **flywheel 닫기.** production에서 online evaluator가 느리거나 위험한 정산 로직, 점주 불만 표현을 감지해 alert·annotation queue로 흘린다 [src: human-judgment-in-the-agent-improvement-loop]. judge가 고품질로 표시한 trace를 SME가 annotation queue에서 검수해 golden dataset에 넣고, 이 golden을 다음 버전의 baseline·새 capability eval 씨앗으로 쓴다 [src: agent-evaluation-readiness-checklist] [src: human-judgment-in-the-agent-improvement-loop]. v2는 이 production 유래 dataset 덕에 크게 개선된다.

핵심 교훈: 신뢰할 수 있는 agent를 출시하는 팀은 가장 정교한 eval infra를 가진 팀이 아니라, 일찍 평가를 시작해 멈추지 않고 iterate한 팀이다 [src: agent-evaluation-readiness-checklist].

## 근거 (Sources)
- [src: agent-evaluation-readiness-checklist]
- [src: human-judgment-in-the-agent-improvement-loop]
