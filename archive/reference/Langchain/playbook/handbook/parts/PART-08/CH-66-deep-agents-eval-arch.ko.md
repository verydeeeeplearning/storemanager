```json
{
  "id": "HB-66-deep-agents-eval-arch",
  "title": "Deep Agents eval 아키텍처: 카테고리·ideal trajectory·효율 지표",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-08",
  "chapter": "CH-66",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-build-evals-for-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/how-we-build-evals-for-deep-agents",
      "title": "how-we-build-evals-for-deep-agents",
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

# Deep Agents eval 아키텍처: 카테고리·ideal trajectory·효율 지표

Deep Agents 같은 멀티스텝 에이전트는 "정답을 맞췄는가"만으로는 평가가 끝나지 않는다. 같은 과제를 똑같이 풀어도 한 모델은 4스텝·8초, 다른 모델은 6스텝·14초가 걸린다 — 둘 다 correct지만 후자는 production에서 더 높은 latency·cost·실패 노출로 나타난다. 이 챕터는 Deep Agents 팀이 실제로 쓰는 eval 아키텍처를 다룬다. behavior 기반 카테고리 분류, ideal trajectory라는 기준점, 그리고 correctness 위에 얹는 효율 지표(step/tool-call/latency ratio, solve rate)의 설계가 핵심이다. eval 메커니즘의 정본은 Part 8이며, 이 챕터는 그 안에서 deep agents 특유의 "효율을 측정하는 법"에 초점을 둔다.

## 핵심 개념 (Mental Model)

가장 먼저 깔아야 할 직관: **모든 eval은 시스템 동작을 한 방향으로 미는 벡터다.** efficient file reading eval이 실패하면 system prompt나 `read_file` tool description을 손봐서 통과시키게 되고, 그 압력은 시스템 전체에 누적된다 [src: how-we-build-evals-for-deep-agents]. 그래서 eval은 많이 쌓는 게 아니라 production에서 중요한 behavior를 정조준해서 골라야 한다. "More evals ≠ better agents" — 수백 개를 맹목적으로 추가하면 production과 무관한 suite에서 점수만 잘 나오는 착시가 생긴다 [src: how-we-build-evals-for-deep-agents].

두 번째 축은 **capability eval과 regression eval의 분리**다. capability eval은 "무엇을 할 수 있나"를 묻고 낮은 통과율에서 시작해 올라갈 언덕을 준다. regression eval은 "여전히 되나"를 묻고 ~100% 통과율로 backsliding을 잡는다 [src: agent-evaluation-readiness-checklist]. 분리하지 않으면 기존 동작만 지키다 개선이 멈추거나, 새 능력만 좇다 회귀를 출시한다. 언덕을 다 오른 capability eval은 regression suite로 **승격(promote)**되어 보호 대상이 된다 [src: agent-evaluation-readiness-checklist].

세 번째 축이 이 챕터의 중심인 **ideal trajectory**다. correctness만으로는 "어떻게 성공/실패했는가"를 못 본다. ideal trajectory는 불필요한 액션 없이 올바른 결과를 내는 스텝 시퀀스, 즉 "good execution"의 구체적 기준점이다 [src: how-we-build-evals-for-deep-agents]. 단순·잘 정의된 과제는 최적 경로가 거의 자명하고, open-ended 과제는 지금까지 본 best-performing 모델로 trajectory를 근사한 뒤 모델/harness가 좋아질 때마다 baseline을 갱신한다 [src: how-we-build-evals-for-deep-agents].

마지막 직관: **outcome를 채점하되 효율은 별도로 측정한다.** "정확한 경로를 강요하지 마라(grade the outcome, not the exact path)" — A→B→C 순서를 요구하면 더 똑똑한 경로를 찾은 에이전트를 떨어뜨린다 [src: agent-evaluation-readiness-checklist]. 그러나 ideal trajectory는 correctness가 아니라 efficiency를 재므로 이 원칙과 충돌하지 않는다. 창의적 경로를 찾은 에이전트는 여전히 통과시키되, 그게 더 오래 걸렸는지는 ratio로 본다 [src: agent-evaluation-readiness-checklist].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph Source[데이터 소싱]
      D[Dogfooding 에러] --> T[traces]
      B[외부 benchmark 발췌·각색] --> DS
      H[hand-written behavior test] --> DS
      T --> DS[dataset + reference solution]
    end

    DS --> CAT{카테고리 태깅}
    CAT -->|file_operations| E1[eval + docstring]
    CAT -->|retrieval| E2[eval + docstring]
    CAT -->|tool_use| E3[eval + docstring]
    CAT -->|memory / conversation / summarization| E4[eval + docstring]

    E1 & E2 & E3 & E4 --> RUN[pytest + CI 실행<br/>clean isolated env]
    RUN --> M1[correctness 채점]
    M1 -->|pass 기준 충족| M2[효율 지표<br/>step/tool/latency ratio · solve rate]
    M2 --> CMP[모델/실험 비교]
    CMP --> PROMO[capability→regression 승격]
    CMP --> ANALYZE[trace 분석 → failure mode]
    ANALYZE --> DS
```

```
correctness gate          efficiency gate
  (먼저)                    (그 다음)
─────────────            ──────────────────────────────
모델이 과제를      ──▶    충분히 정확한 모델들 중
신뢰성 있게               step/tool-call/latency가
완료하는가?               ideal에 가장 가까운 건?
(아니면 끝)               (=cost·latency 최적 trade-off)
```

ideal vs 실제 trajectory 대비(블로그의 weather/time 예시 형상):

```
ideal:       resolve_user → resolve_location → [time ∥ weather] → answer
             (4 steps, 4 tool calls, ~8s, 독립 호출 병렬화)

inefficient: resolve_user → resolve_location → time → weather
                → (불필요 호출) → answer
             (6 steps, 5 tool calls, ~14s, 병렬화 없음)
```

## 코드 워크스루 (annotated)

> 정직성 플래그: 아래 명령/식별자 형태는 블로그에 등장한 예시를 보존한 것이고, 정확한 CLI 플래그·함수 시그니처·태그 enum은 공식 docs 캐싱이 필요하다(discovery-only). 개념 이해용으로만 읽는다.

eval은 태그로 부분집합만 돌려 비용을 아끼고 targeted 실험을 한다. 예컨대 local file 처리·synthesis가 핵심인 에이전트라면 `file_operations`·`tool_use` 태그만 본다 [src: how-we-build-evals-for-deep-agents]. 아래는 블로그가 보여준 실행 형상이다.

```bash
export LANGSMITH_API_KEY="lsv2_..."

uv run pytest tests/evals \
  --eval-category file_operations \
  --eval-category tool_use \
  --model baseten:nvidia/zai-org/GLM-5
```

위 명령의 골격은 "pytest + GitHub Actions로 CI에서 clean·reproducible하게 돌린다"는 패턴을 그대로 반영한다. 각 eval은 주어진 모델로 Deep Agent 인스턴스를 만들고, task를 먹이고, correctness와 efficiency 지표를 계산한다 [src: how-we-build-evals-for-deep-agents].

각 eval은 **self-documenting**이어야 한다. docstring으로 "이 eval이 *어떻게* 능력을 측정하는지"를 적고, `tool_use` 같은 카테고리로 태깅해 grouped run을 가능케 한다 [src: how-we-build-evals-for-deep-agents]. 아래는 그 의도를 드러내는 개념 스케치(정확한 데코레이터/시그니처는 docs 확인 필요).

```python
# 개념 스케치 — 실제 API 시그니처 아님 (discovery-only)
@eval(category="tool_use")
def test_parallelizes_independent_calls():
    """독립적인 tool call을 병렬화하는지 측정한다.
    ideal: time과 weather를 한 턴에 병렬 호출. 직렬화하면 step ratio가 오른다.
    """
    run = run_agent(task="What is the current time and weather where I live?")
    assert run.correct                      # correctness gate
    return efficiency_metrics(run, ideal=Trajectory(steps=4, tool_calls=4, latency_s=8))
```

correctness 채점 방식은 무엇을 테스트하느냐에 달렸다. 대부분의 내부 eval은 "에이전트가 tool call을 병렬화했는가?" 같은 custom assertion을 쓰고, BFCL 같은 외부 benchmark는 ground truth와 exact matching, "메모리에 올바른 걸 저장했는가"처럼 semantic한 건 LLM-as-a-judge를 쓴다 [src: how-we-build-evals-for-deep-agents]. checklist는 여기에 한 가지를 더 못 박는다: 객관적 정답이 있으면 code-based가 기본, LLM-as-judge는 진짜 주관적 평가에만 — 객관 과제에 judge를 쓰면 inconsistent judgment가 진짜 회귀를 가린다 [src: agent-evaluation-readiness-checklist].

효율 지표는 ideal trajectory를 분모로 둔 ratio다. 블로그의 inefficient 예시는 이렇게 채점된다(개념 재현):

```python
# 보고된 예시 수치 재현 — illustrative (reported)
correctness   = 1                    # 성공
step_ratio    = 6 / 4   == 1.5       # ideal 대비 50% 더 많은 step (낮을수록 좋음)
tool_ratio    = 5 / 4   == 1.25      # 25% 더 많은 tool call
latency_ratio = 14 / 8  == 1.75      # 75% 더 느림
solve_rate    = 4 / 14  == 0.29      # expected steps / observed latency (높을수록 좋음)
```

solve rate는 "expected step 수로 정규화한, 과제를 얼마나 빨리 푸는가"다. latency ratio처럼 모델 round trip·provider latency·wrong turn·tool 실행시간을 모두 포함하지만, ideal trajectory가 정의된 단순 과제에선 ideal latency를 따로 안 재도 되니 다루기 더 쉽다 [src: how-we-build-evals-for-deep-agents]. 과제를 틀리면 solve rate는 0이다 [src: how-we-build-evals-for-deep-agents].

## 결정 표 · Use-When / Avoid-When

| 결정 포인트 | Use-When | Avoid-When |
| --- | --- | --- |
| 새 eval 추가 | production에서 중요한 behavior를 정조준할 때 [src: how-we-build-evals-for-deep-agents] | suite 크기를 키우려고 / signal 없는 테스트를 쌓을 때 [src: agent-evaluation-readiness-checklist] |
| ideal trajectory 정의 | 변수가 타이트한 단순·well-scoped 과제 | open-ended 과제 — best 모델로 근사하고 baseline을 주기적 갱신 [src: how-we-build-evals-for-deep-agents] |
| 효율 지표(ratio) 측정 | correctness gate를 이미 통과한 모델들 비교 | correctness가 아직 불안정할 때(먼저 correctness) [src: how-we-build-evals-for-deep-agents] |
| code-based grader | 객관적 정답·tool call 검증·output 포맷·실행 결과 | 유효하지만 예상 못 한 포맷에 false-fail 위험 [src: agent-evaluation-readiness-checklist] |
| LLM-as-judge | nuanced quality·rubric·open-ended (human 보정 필수) | 객관 과제 — inconsistent judgment가 회귀를 가림 [src: agent-evaluation-readiness-checklist] |
| single-step(run) eval | tool 선택·valid API call, 아키텍처가 안정적일 때 | tool 정의가 아직 변할 때(eval이 깨짐) [src: agent-evaluation-readiness-checklist] |
| full-turn(trace) eval | 대부분의 팀 시작점 — response·trajectory·state change 3축 [src: agent-evaluation-readiness-checklist] | — (기본 권장) |
| multi-turn(thread) eval | trace-level이 견고해진 뒤, N-1 testing으로 | 처음부터 fully synthetic 시뮬레이션(compounding error) [src: agent-evaluation-readiness-checklist] |
| capability→regression 승격 | 통과율이 꾸준히 높아진 capability eval [src: agent-evaluation-readiness-checklist] | 통과율이 아직 불안정할 때 |
| SDK unit/integration test | system prompt passthrough·interrupt config·subagent routing 검증 | model capability 점수에 섞는 것 — 아무 모델이나 통과해 signal 0 [src: how-we-build-evals-for-deep-agents] |

binary pass/fail은 1-5 scale보다 기본 선택이다. scale은 인접 점수 간 주관차와 더 큰 표본을 요구하고, binary는 "성공/실패"로 사고를 명료하게 만든다 — 복잡 과제는 여러 binary check로 분해하면 된다 [src: agent-evaluation-readiness-checklist].

## Failure Modes & Troubleshooting

**1) eval 인플레이션.** 수백 개를 맹목 추가 → production과 무관한 suite에서 점수만 오르는 착시. 처방: production behavior를 직접 재는 eval만 남기고 signal 없는 건 주기적으로 prune; pass rate가 plateau에 닿고 같은 유형을 더 추가해도 새 failure mode가 안 나오면 더 어려운 과제·새 차원으로 진화시킨다 [src: agent-evaluation-readiness-checklist].

**2) task failure를 evaluation failure로 오인.** grader가 timeout을 "incorrect reasoning"으로 찍으면 signal이 오염된다. 처방: run status(complete/error/timeout)를 명시적으로 추적하고 task 실패와 grader 실패를 분리한다 [src: agent-evaluation-readiness-checklist].

**3) infra 문제를 agent 추론 실패로 착각.** timeout·malformed API 응답·stale cache가 reasoning 실패로 위장한다. checklist는 단일 extraction 버그 하나가 benchmark를 50%→73%로 움직인 reported 사례를 든다 — agent를 탓하기 전에 data pipeline부터 확인 [src: agent-evaluation-readiness-checklist].

**4) 경로 강요로 인한 거짓 실패.** `check_availability`를 `create_event`보다 먼저 호출했는지를 채점하면 더 똑똑한 경로를 찾은 에이전트가 떨어진다. 처방: "미팅이 올바르게 잡혔는가"를 채점(outcome)하고, 부분 진척에 partial credit을 둔다 [src: agent-evaluation-readiness-checklist].

**5) state change를 안 봄.** "Meeting scheduled!"라고 *말한* 것과 캘린더 이벤트가 *실제로* 생긴 건 다르다. 코드를 쓰면 실행하고, DB를 갱신하면 row를 query해 확인한다 [src: agent-evaluation-readiness-checklist].

**6) trial 간 상태 누수.** trial 2가 trial 1의 artifact를 보면 결과가 독립이 아니다. coding은 fresh container, API 호출은 staging/mock, DB는 snapshot/restore [src: agent-evaluation-readiness-checklist]. 비결정성은 multiple trial + confidence interval, 필요 시 pass@k/pass^k로 다룬다 [src: agent-evaluation-readiness-checklist].

**7) grader 불공정.** 실패로 찍힌 과제가 사실은 grader가 예상 못 한 창의적 valid 해법일 수 있다. 실패한 eval의 trace를 직접 읽어 grader 공정성을 검증한다 [src: agent-evaluation-readiness-checklist].

## Worked Example

내 가게 매니저(Store OS)의 가상 capability를 가정하자: 사장이 "이번 주 매출이랑 어제 인기 메뉴 알려줘"라고 묻고, 에이전트가 다중 tool로 답한다.

1. **success criteria를 모호하지 않게.** "매출 요약 잘 해줘"는 두 전문가가 pass/fail에 동의 못 한다. 대신 "이번 주(월~오늘) 총매출 + 어제 판매수량 top 3 메뉴를 각각 수치와 함께"로 못 박고 reference solution을 붙여 solvable함을 증명한다 [src: agent-evaluation-readiness-checklist].

2. **ideal trajectory 정의.** `resolve_store → fetch_week_sales ∥ fetch_yesterday_items → answer`. 두 fetch는 독립이라 병렬화 가능. ideal = 3 steps, 2 tool calls, ~5s (예시 수치) [src: how-we-build-evals-for-deep-agents].

3. **카테고리·docstring.** 이 eval은 `tool_use`(병렬·다단계 체이닝)와 `retrieval`(여러 소스 종합)에 태깅하고, docstring에 "독립 fetch 병렬화 + 단일 답변 종합을 측정"이라 적는다 [src: how-we-build-evals-for-deep-agents].

4. **correctness 먼저.** 두 fetch를 직렬화한 모델이 답은 맞췄다 가정. correctness=1로 gate 통과 [src: how-we-build-evals-for-deep-agents].

5. **효율 지표.** 직렬화로 4 steps·2 tool calls·~9s가 나왔다면: step_ratio 4/3≈1.33, tool_ratio 2/2=1.0, latency_ratio 9/5=1.8, solve rate 3/9≈0.33. 정확하지만 1.8배 느리다 — production이라면 더 빠른 모델을 고를 근거다 [src: how-we-build-evals-for-deep-agents].

6. **승격.** 이 capability eval이 여러 모델·여러 trial에서 꾸준히 높은 통과율을 보이면 regression suite로 승격해 backsliding을 막는다. CI는 commit마다 cheap code-based grader를 돌리고, LLM-as-judge 같은 비싼 평가는 preview/production에 아껴 둔다 [src: agent-evaluation-readiness-checklist].

7. **flywheel.** production에서 발견된 새 실패(예: 휴무일 매출 0을 "데이터 없음"으로 오답)는 trace→dataset로 흡수되어 다음 eval이 된다 [src: agent-evaluation-readiness-checklist]. 이 레포에선 권한·격리·룰엔진 결정성을 프롬프트가 아니라 `test/`가 강제하듯, eval도 promotion 게이트가 코드로 강제하는 게 정합적이다(승격 게이트 운영은 Part 8 정본, durable 실행 맥락은 CH-11 cross-ref).

## 근거 (Sources)
- [src: how-we-build-evals-for-deep-agents] — behavior 기반 eval 큐레이션, 카테고리 taxonomy(`file_operations`/`retrieval`/`tool_use`/`memory`/`conversation`/`summarization`/`unit_tests`), correctness→efficiency 순서, ideal trajectory, step/tool-call/latency ratio·solve rate, pytest+CI 태그 실행. 블로그=패턴/아키텍처 증거이며 정확한 시그니처·CLI는 공식 docs 캐싱 필요(discovery-only); 예시 수치는 reported.
- [src: agent-evaluation-readiness-checklist] — capability vs regression 분리·승격, 평가 레벨(run/trace/thread), dataset 구성·reference solution, grader 설계(code-based vs LLM-as-judge vs human, binary 선호, outcome 채점·partial credit), 실행/반복(다중 trial·격리·태깅·plateau), production readiness(CI/CD quality gate·online eval·flywheel). docs.langchain.com 링크는 discovery 전용.
