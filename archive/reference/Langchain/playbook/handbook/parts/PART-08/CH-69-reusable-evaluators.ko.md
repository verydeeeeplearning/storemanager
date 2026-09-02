```json
{
  "id": "HB-69-reusable-evaluators",
  "title": "재사용 evaluator와 template 라이브러리(openevals)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-08",
  "chapter": "CH-69",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/reusable-langsmith-evaluator-templates/article.md",
      "url": "https://www.langchain.com/blog/reusable-langsmith-evaluator-templates",
      "title": "reusable-langsmith-evaluator-templates",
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

# 재사용 evaluator와 template 라이브러리(openevals)

에이전트 평가에서 가장 비싼 낭비는 "같은 evaluator를 매번 처음부터 다시 만드는 것"이다. prompt injection 검사기를 작성하고, 실제 데이터로 점수를 맞춰보고, 튜닝하고, 다시 반복하는 데에는 몇 주가 걸린다 [src: reusable-langsmith-evaluator-templates]. 그렇게 어렵게 만든 evaluator를 프로젝트마다 복사본으로 흩뿌려 두면, 한 곳을 고칠 때 나머지 복사본은 조용히 낡아간다. 이 챕터는 그 두 통증을 줄이는 두 가지 메커니즘 — **evaluator template 라이브러리**(처음부터 만들지 않게 해주는 시작점)와 **reusable evaluator**(한 번 만들어 여러 프로젝트에 동일하게 적용하는 중앙 관리) — 를 다루고, 이를 *언제* 끌어다 쓸지 판단하는 readiness 기준을 함께 엮는다.

## 핵심 개념 (Mental Model)

세 가지 개념을 분리해서 머릿속에 두면 나머지가 따라온다.

**1) Template = 시작점, evaluator = 운영 인스턴스.** Template은 튜닝된 LLM-as-judge prompt 또는 rule-based code evaluator로 구성된 "잘 만들어진 출발점"이다. LangSmith는 safety/security(prompt injection, PII, bias·toxicity), response quality(correctness, helpfulness, tone), trajectory, user behavior analysis, multimodal 같은 자주 등장하는 카테고리를 30개 이상의 template로 제공한다 [src: reusable-langsmith-evaluator-templates]. 핵심은 template을 *그대로 쓰는 것이 목적이 아니라*, 내 에이전트의 실패 모드에 맞게 커스터마이즈하는 출발선으로 쓰는 것이다.

**2) Reusable = "한 번 정의, 여러 프로젝트 적용".** 잘 동작하는 evaluator를 만들었다면 이제 중앙에서 관리할 방법이 필요하다. Evaluators 탭은 어느 프로젝트에 붙어 있든 workspace의 모든 evaluator를 한눈에 보여주고, 기존 evaluator를 새 프로젝트에 몇 초 만에 붙일 수 있게 한다. prompt를 개선하면 그 업데이트가 붙어 있는 모든 곳에 적용된다 [src: reusable-langsmith-evaluator-templates]. 즉 "safety evaluator의 복사본을 프로젝트마다 유지보수"하는 패턴을 죽이는 것이 목적이다.

**3) Template은 강력하지만 generic하다 — 그래서 readiness가 먼저다.** Template은 빠른 baseline을 주지만, 정작 신뢰할 수 있는 evaluator는 *내 error analysis에서 도출된 custom evaluator*다. off-the-shelf "helpfulness"·"coherence" 같은 지표는 잘못된 확신을 만든다 [src: agent-evaluation-readiness-checklist]. 그래서 template을 끌어 쓰기 전에 (a) 실제 trace 20~50개를 손으로 읽고, (b) 단일 태스크의 명확한 성공 기준을 정의하고, (c) 왜 실패하는지 설명할 수 있어야 한다 [src: agent-evaluation-readiness-checklist]. Template은 그 위에 얹는 가속기이지, error analysis를 건너뛰는 우회로가 아니다.

여기에 평가 *레벨*이라는 축이 겹친다. final answer 하나만 보는 evaluator는 retrieval 에이전트가 옳은 문서를 가져왔는지, planning 에이전트가 옳은 subagent에 위임했는지 알려주지 못한다 [src: reusable-langsmith-evaluator-templates]. 그래서 single-step(run) / full-turn(trace) / multi-turn(thread)의 세 레벨이 필요하며, 대부분의 팀은 trace-level에서 시작해야 한다 [src: agent-evaluation-readiness-checklist]. Template 라이브러리는 이 레벨들 각각에 대한 starting point를 제공한다는 점에서 가치가 있다.

마지막으로 **guardrail ≠ evaluator**를 분명히 한다. guardrail은 실행 중 인라인으로 위험·malformed 출력을 막는 milliseconds급 검사(PII, format validation, safety filter)이고, evaluator는 생성 후 비동기로 품질을 재고 regression을 잡는다 [src: agent-evaluation-readiness-checklist]. 같은 "PII 검사" template이라도 인라인이면 guardrail, async면 evaluator로 동작한다는 차이를 혼동하면 안 된다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph LIB["Evaluator Template Library (30+)"]
      T1["safety/security<br/>(prompt injection, PII, bias)"]
      T2["response quality<br/>(correctness, helpfulness, tone)"]
      T3["trajectory"]
      T4["user behavior / multimodal"]
    end

    subgraph BUILD["Build & Tune (per workspace)"]
      C["customize prompt<br/>+ validate on sample data"]
      A["Align: calibrate judge<br/>to human labels"]
    end

    subgraph REUSE["Reusable Evaluator (central)"]
      E["single definition"]
    end

    subgraph PROJ["Tracing Projects"]
      P1["project: orders"]
      P2["project: payments"]
      P3["project: support"]
    end

    LIB -->|"start from template"| C
    C --> A --> E
    E -->|"attach in seconds"| P1
    E -->|"attach in seconds"| P2
    E -->|"attach in seconds"| P3
    E -. "improve prompt once<br/>→ applies everywhere" .-> P1
```

```text
[평가 레벨 매핑 — template은 각 레벨에 대한 시작점]

run (single-step)   ──> "옳은 tool을 골랐나? 유효한 API call인가?"
                         dataset: reference tool calls / decisions
trace (full-turn)   ──> final response + trajectory + state changes   ★ 여기서 시작
                         dataset: expected outputs and/or state
thread (multi-turn) ──> context retention over turns (N-1 testing)
                         dataset: multi-turn sequences
```

## 코드 워크스루 (annotated)

> 정직성 플래그: 아래 식별자(`create_llm_as_judge`, `prompt`, `feedback_key` 등)는 openevals/LangSmith의 *개념적* 형태를 보여주기 위한 예시다. template은 openevals v0.2.0과 LangSmith UI 양쪽에서 사용 가능하다고 보고되었으나 [src: reusable-langsmith-evaluator-templates], 정확한 함수 시그니처·파라미터·CLI는 공식 docs 캐싱이 필요하다(discovery-only, docs.langchain.com).

아래는 "template에서 출발 → 내 실패 모드에 맞게 커스터마이즈 → 여러 프로젝트에 reusable로 적용"의 개념 흐름이다.

```python
# 1) 라이브러리의 template에서 출발한다(generic baseline).
#    prompt injection은 safety/security 카테고리의 대표 template.
injection_judge = create_llm_as_judge(
    prompt=PROMPT_INJECTION_TEMPLATE,   # 튜닝된 시작 prompt
    feedback_key="prompt_injection",
    # binary pass/fail을 기본으로 둔다(아래 산문 근거 참조)
)

# 2) 내 error analysis에서 나온 실패 사례로 커스터마이즈한다.
#    generic "helpfulness"가 아니라, 우리 trace에서 실제로 본 우회 패턴을 추가.
injection_judge = injection_judge.customize(
    extra_examples=load_from_annotation_queue("injection_misses"),
    rubric="우리 결제 도구 노출을 유도하는 입력을 fail로 표시",
)

# 3) judge를 사람 라벨에 맞춰 calibrate한다(20+ → ~100 라벨).
calibrated = align(injection_judge, labeled_examples=human_labels_20plus)

# 4) 한 번 정의한 evaluator를 여러 tracing project에 attach한다(reusable).
for project in ["orders", "payments", "support"]:
    attach_evaluator(calibrated, project=project, mode="online")
```

위 단계들의 근거: template은 그대로 쓰거나 내 에이전트에 맞게 커스터마이즈하라는 것이 권장 사용법이고, online 평가에서는 template이 production 트래픽을 분류(injection 탐지, 비정상 user behavior 플래그, human review가 필요한 trace 표면화)하는 데 쓰이며, 사용자의 교정을 다시 prompt 튜닝에 넣어 다음 번 성능을 올린다 [src: reusable-langsmith-evaluator-templates]. judge를 사람 선호에 맞춰 보정하는 것(20개 이상 라벨에서 시작해 ~100개로 키우기, 추론 포함, 주기적 recalibration)과 binary pass/fail을 기본으로 두는 것은 grader design의 권고다 [src: agent-evaluation-readiness-checklist]. 4단계의 "한 번 개선하면 모든 곳에 적용"은 reusable evaluator의 핵심 성질이다 [src: reusable-langsmith-evaluator-templates].

```text
# CI/CD에서의 배치(개념적 게이트 순서)
1. code/prompt 변경 → 파이프라인 트리거
2. offline evals: 저렴·빠른 code-based grader로 dataset 평가
3. offline 통과 시 preview 배포
4. online evals: preview에 live 데이터 + LLM-as-judge
5. 모든 quality gate 통과 시에만 production 승격
   (실패 trace는 annotation queue로 라우팅 + 팀 알림)
```

이 게이트 흐름과 "CI에는 저렴한 code-based grader, preview/production에는 비싼 LLM-as-judge를 예약"하는 원칙은 production readiness 체크리스트에서 나온 것이다 [src: agent-evaluation-readiness-checklist]. reusable evaluator는 이 파이프라인에서 "safety/quality 기준의 단일 출처"로 작동해, 각 프로젝트가 게이트 정의를 따로 들고 다니지 않게 한다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use (template/reusable) | Avoid / 대안 |
| --- | --- | --- |
| 막 시작, baseline이 없음 | trace-level template로 빠른 baseline 확보 [src: reusable-langsmith-evaluator-templates] | error analysis 없이 template 점수를 "진실"로 신뢰하지 말 것 [src: agent-evaluation-readiness-checklist] |
| 조직 전체 safety/quality 표준 소유 | reusable evaluator 1개 정의 → 모든 production 프로젝트에 attach [src: reusable-langsmith-evaluator-templates] | 프로젝트마다 동일 safety evaluator 복사본 유지 [src: reusable-langsmith-evaluator-templates] |
| 객관적 정답이 있는 검사 | code-based template(format, tool call 검증) [src: agent-evaluation-readiness-checklist] | 객관 태스크에 LLM-as-judge — 불일치가 regression을 가린다 [src: agent-evaluation-readiness-checklist] |
| 주관적/rubric 기반 품질 | LLM-as-judge template + 사람 calibration [src: agent-evaluation-readiness-checklist] | calibration 없이 judge 신뢰 — judge는 시간이 지나며 drift한다 [src: agent-evaluation-readiness-checklist] |
| production 트래픽 분류·플래그 | online 모드 template(injection 탐지, 비정상 behavior 표면화) [src: reusable-langsmith-evaluator-templates] | 인라인 안전 차단까지 evaluator로 처리 — 그건 guardrail의 일 [src: agent-evaluation-readiness-checklist] |
| 단일 monolithic "correctness" judge | 차원별 specialized grader로 분해 [src: agent-evaluation-readiness-checklist] | 하나의 거대 grader — 무엇이 실패했는지 신호가 흐려진다 [src: agent-evaluation-readiness-checklist] |

durable execution/checkpoint 메커니즘은 CH-11, streaming은 CH-12, eval *메커니즘* 정본은 Part 8 내부를 따른다. 이 챕터는 "재사용·template" 축에 집중한다.

## Failure Modes & Troubleshooting

- **Template을 그대로 신뢰 → false confidence.** generic "helpfulness"/"coherence"는 *내* 실패 모드를 잡지 못한다. 처방: error analysis로 도출한 custom evaluator로 대체하고, template은 출발점으로만 [src: agent-evaluation-readiness-checklist].
- **복사본 drift.** 같은 evaluator를 프로젝트마다 복제하면 한 곳을 고칠 때 나머지가 낡는다. 처방: reusable evaluator로 단일 정의를 유지하고 attach만 한다 [src: reusable-langsmith-evaluator-templates].
- **guardrail/evaluator 혼동.** safety·format 검사를 async evaluator로 돌리면 사용자에게 나쁜 출력이 이미 나간 뒤다. 처방: 인라인 차단은 guardrail(ms), 품질·regression은 evaluator(async)로 분리 [src: agent-evaluation-readiness-checklist].
- **judge drift / 불일치.** LLM-as-judge가 시간이 지나며 흔들리고, 객관 태스크에서 불일치가 regression을 가린다. 처방: 20+→~100 라벨로 calibrate, 추론 포함, 주기적 recalibration, 객관 태스크는 deterministic code-based로 전환 [src: agent-evaluation-readiness-checklist].
- **잘못된 레벨 선택.** final-answer evaluator만 두면 retrieval/planning 단계의 실패를 못 본다. 처방: trace-level에서 시작해 필요 시 run/thread로 확장 [src: reusable-langsmith-evaluator-templates] [src: agent-evaluation-readiness-checklist].
- **task failure vs evaluation failure 혼동.** grader가 timeout을 "잘못된 추론"으로 표시하면 신호가 오염된다. 처방: run status(complete/error/timeout)를 명시적으로 추적해 분리 [src: agent-evaluation-readiness-checklist].
- **eval 비대화.** template이 쉬워 무작정 수백 개를 추가하면 production과 무관한 suite를 최적화하게 된다. 처방: production 행동을 직접 재는 eval만 유지하고 주기적으로 prune [src: agent-evaluation-readiness-checklist].

## Worked Example

상황: 결제·주문·고객지원 세 production 프로젝트를 운영하는 팀이 prompt injection 방어를 표준화하려 한다.

1. **readiness 먼저.** annotation queue로 실제 trace 30개를 도메인 전문가가 open coding한다. injection이 "결제 도구 파라미터를 유도"하는 패턴으로 군집화된다. 왜 실패하는지 명확히 설명 가능해질 때까지 반복한다 [src: agent-evaluation-readiness-checklist].
2. **template에서 출발.** safety/security 카테고리의 prompt injection template을 가져온다. 이는 30개 이상 template 중 하나로, 튜닝된 LLM-as-judge prompt를 포함한다 [src: reusable-langsmith-evaluator-templates].
3. **커스터마이즈 + calibrate.** 1단계에서 모은 miss 사례를 rubric/few-shot으로 넣고, 사람이 라벨한 20+ 예시로 judge를 align한다. binary pass/fail로 둔다 [src: agent-evaluation-readiness-checklist].
4. **reusable로 attach.** 튜닝된 단일 evaluator를 세 production 프로젝트 모두에 online 모드로 붙인다. 복사본을 만들지 않는다. 이후 prompt를 개선하면 세 곳에 동시에 적용된다 [src: reusable-langsmith-evaluator-templates].
5. **CI 게이트로 승격.** capability eval로 출발한 이 검사가 높은 pass rate를 안정적으로 유지하면 regression suite로 승격하고, code/prompt 변경 시 offline→preview→online 게이트로 통과시킨다 [src: agent-evaluation-readiness-checklist].
6. **flywheel.** online에서 잡힌 새 injection 변형은 dataset과 error analysis로 되돌려 evaluator를 다시 개선한다. 사용자의 교정은 다음 튜닝의 입력이 된다 [src: reusable-langsmith-evaluator-templates] [src: agent-evaluation-readiness-checklist].

결과 형태: "injection 방어"라는 단일 품질 기준이 한 곳에서 정의되고, 세 프로젝트가 동일한 최신 버전을 공유하며, error analysis가 그 정의를 계속 날카롭게 만든다. (벤더가 보고한 효과·수치는 reported로만 취급한다.)

## 근거 (Sources)
- [src: reusable-langsmith-evaluator-templates]
- [src: agent-evaluation-readiness-checklist]
