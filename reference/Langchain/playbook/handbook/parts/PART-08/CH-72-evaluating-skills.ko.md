```json
{
  "id": "HB-72-evaluating-skills",
  "title": "skill 평가하기: coding agent로 control-vs-skill 비교",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-08",
  "chapter": "CH-72",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/evaluating-skills/article.md",
      "url": "https://www.langchain.com/blog/evaluating-skills",
      "title": "evaluating-skills",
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

# skill 평가하기: coding agent로 control-vs-skill 비교

skill은 "coding agent가 특정 도메인에서 더 잘 일하게 하는, 동적으로 로드되는 지시·스크립트·리소스 묶음"이다. 문제는 skill이 결국 **prompt처럼 동작한다**는 점이다 — 잘 쓰면 성능을 끌어올리지만, 의도치 않게 agent 행동을 비틀 수도 있다 [src: evaluating-skills]. 그래서 skill은 LLM prompt를 테스트하듯 반드시 평가해야 한다. 이 챕터는 skill을 만들 때 "이 skill이 진짜로 효과가 있는가"를 측정하는 핵심 패턴 — **control(skill 없음) vs treatment(skill 있음) 비교 실험** — 을 다룬다. skill 자체의 정의·로딩 메커니즘(progressive disclosure)은 CH-82가 정본이고, 여기서는 그것을 **평가하는 방법**에만 집중한다. eval의 일반 메커니즘(grader 설계, dataset, capability vs regression 분리)은 Part 8의 다른 챕터들과 공유되며 본 챕터는 그 프레임을 skill 평가에 특화해 적용한다.

## 핵심 개념 (Mental Model)

skill 평가의 가장 중요한 통찰: **skill을 테스트할 때 당신은 사실 coding agent 자체를 테스트하고 있다.** Claude Code·Codex·Deep Agents 같은 harness는 거대한 action space를 가지며 시작 조건에 민감하다 — Claude Code는 작업 전에 디렉토리를 탐색하고, 거기서 발견한 것이 접근 방식을 좌우한다 [src: evaluating-skills]. 따라서 skill의 효과를 분리해 보려면 "agent + skill" 시스템 전체를 동일 조건에서 두 번 돌려 **델타(delta)** 를 봐야 한다.

핵심 인과 구조는 이렇다:

- **독립변수**: skill의 유무·구성(하나의 큰 skill vs 여러 작은 skill, AGENTS.md 사전로드 vs skill 동적로드).
- **종속변수**: task 완료율, 호출 여부(invocation), 소요 turn 수, 실시간 소요 시간 [src: evaluating-skills].
- **통제 대상**: 환경(디렉토리 상태·시작 조건). 이게 흔들리면 델타가 skill 효과인지 환경 노이즈인지 구분 불가다.

여기에 일반 eval 원칙이 겹친다. 평가는 세 레벨로 나뉜다 — single-step(run: "올바른 tool을 골랐나"), full-turn(trace: 최종 응답·trajectory·state change), multi-turn(thread) [src: agent-evaluation-readiness-checklist]. skill 평가는 대부분 **full-turn 레벨에서 시작**하는 것이 신호 대비 효율이 좋다. 특히 coding agent처럼 "말이 아니라 행동을 하는" 시스템에서는 **state change 평가**가 결정적이다: agent가 "완료했습니다"라고 말해도 실제 파일·DB·산출물이 틀릴 수 있으므로, 코드를 작성했으면 그 코드를 직접 실행해 검증해야 한다 [src: agent-evaluation-readiness-checklist].

또 하나의 정신모델: **capability eval과 regression eval을 분리하라.** capability eval은 "무엇을 할 수 있나"를 묻고 낮은 통과율에서 출발해 올라갈 언덕을 준다. regression eval은 "여전히 작동하나"를 묻고 ~100% 통과율로 후퇴를 잡는다 [src: agent-evaluation-readiness-checklist]. skill을 새로 만들 땐 capability eval로 효과를 증명하고, 통과율이 꾸준히 높아지면 그 eval을 regression suite로 **승격(promote)** 해 지켜낸다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph ENV["clean isolated env (Docker/sandbox, per-trial)"]
        T["task set\n(constrained, real-failure-based)"]
    end
    T --> CTRL["run agent\nWITHOUT skills (control)"]
    T --> TREAT["run agent\nWITH skills (treatment)"]
    CTRL --> TRACE1["trace: actions, files,\nskill-invoked?"]
    TREAT --> TRACE2["trace: actions, files,\nskill-invoked?"]
    TRACE1 --> G["graders\n(code-based + state-change)"]
    TRACE2 --> G
    G --> CMP["compare delta:\ncompletion %, turns,\nwall-clock, invocation"]
    CMP --> DIAG{"why did it fail?\n(error analysis)"}
    DIAG -->|prompt/content gap| EDIT["edit skill section\n(XML-tagged, A/B)"]
    DIAG -->|invocation gap| AGENTS["move trigger into\nAGENTS.md / CLAUDE.md"]
    EDIT --> CTRL
    AGENTS --> TREAT
    CMP -->|consistently high| PROMO["promote capability eval\n-> regression suite / CI gate"]
```

ASCII 보강 — 실험 매트릭스(테스트 케이스 조합):

```
              | no skills | all skills | few-large | many-small
--------------+-----------+------------+-----------+-----------
task A        |   fail    |   pass     |   pass    |   fail
task B        |   fail    |   pass     |   fail    |   pass
task C        |   pass    |   pass     |   pass    |   pass
--------------+-----------+------------+-----------+-----------
completion %  |   low     |   high     |  varies   |  varies
```

이 매트릭스가 핵심이다: skill 포함이 거의 항상 이로웠지만, **content를 어떻게 쪼개느냐(few-large vs many-small)는 task마다 승자가 달랐다** [src: evaluating-skills]. 즉 단일 정답 구성은 없고, 테스트로 균형점을 찾아야 한다.

## 코드 워크스루 (annotated)

아래는 두 가지를 보여준다: (1) clean env에서 agent를 돌리는 러너, (2) 산출물을 ground truth와 대조하는 code-based grader. 아래 블록의 시그니처·인자는 블로그에 실린 **예시 코드**이며 개념 전달용이다 — 정확한 함수 시그니처·CLI 플래그는 공식 docs 캐싱이 필요한 discovery-only 사항이다.

clean한 격리 환경에서 agent를 실행하는 것이 재현성의 전제라는 점은 control-vs-skill 비교의 토대다 [src: evaluating-skills]. 매 trial은 이전 trial 산출물을 볼 수 없는 fresh container여야 결과가 독립적이다 [src: agent-evaluation-readiness-checklist].

```python
def run_claude_in_docker(
    test_dir: Path, prompt: str, timeout: int = 300, model: str = None
) -> subprocess.CompletedProcess:
    """Run Claude CLI in Docker. Returns CompletedProcess."""
    if not check_docker_available():
        raise RuntimeError("Docker not available")
    cmd = ["run-claude", str(test_dir), prompt, "--timeout", str(timeout)]
    if model:
        cmd.extend(["--model", model])
    try:
        return run_shell("docker.sh", *cmd, timeout=timeout + 30, check=False)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", f"Timeout after {timeout}s")
```

주목할 점: timeout을 별도 exit code(124)로 잡아낸다. 이는 "task 실패(agent가 틀림)"와 "evaluation 실패(타임아웃·인프라)"를 구분하기 위한 장치다 — grader가 타임아웃을 "추론 오류"로 잘못 채점하면 신호가 오염된다 [src: agent-evaluation-readiness-checklist].

다음은 산출물 채점기다. 객관적 정답이 있는 경우 code-based grader를 기본으로 쓰고, LLM-as-judge는 주관적 평가에만 예약한다 [src: agent-evaluation-readiness-checklist].

```python
def check_accuracy(runner: TestRunner):
    """Trajectories match ground truth."""
    dataset_file = runner.artifacts[0]          # agent 산출물: trajectory_dataset.json
    test_dir = Path(".")
    p, f = check_trajectory_accuracy(
        test_dir=test_dir,
        outputs=runner.context,
        filename=dataset_file,
        expected_filename="expected_dataset.json",   # ground truth
        data_dir=test_dir / "data",
    )
    for msg in p:
        runner.passed(msg)
    for msg in f:
        runner.failed(msg)
```

이 grader는 "agent가 한 말"이 아니라 "agent가 만든 파일"을 ground truth와 대조한다 — 이것이 state-change 평가의 구체화다 [src: agent-evaluation-readiness-checklist]. 그리고 `passed`/`failed`를 메시지 단위로 누적하는 구조는 "전부 실패"와 "거의 됨"을 분리하는 부분 점수(partial credit)를 가능케 한다. agent가 문제는 올바로 짚었으나 마지막 단계에서 실패한 경우가, 즉시 실패한 경우보다 낫다는 원칙을 코드로 반영한 것이다 [src: agent-evaluation-readiness-checklist].

마지막으로 skill 콘텐츠 자체는 XML 태그로 섹션을 구분해 두면 섹션 단위 치환·제거로 A/B 테스트가 쉬워진다 [src: evaluating-skills].

```
<when_to_use>이 skill은 LangSmith에 evaluator를 업로드할 때 호출한다.</when_to_use>
<steps>1) dataset 생성  2) evaluator 정의  3) 업로드</steps>
<pitfalls>업로드 시 run_id 네이밍 규칙을 지킬 것.</pitfalls>
```

300~500줄짜리 큰 skill에서는 작은 표현 차이(긍정형 "do this" vs 부정형 "don't", markdown vs XML)가 성능에 큰 영향을 주지 않았다 — 그래서 최적화는 글자 단위가 아니라 **섹션 단위**로 하는 편이 합리적이다 [src: evaluating-skills].

## 결정 표 · Use-When / Avoid-When

| 상황 | 선택 | 근거 |
|------|------|------|
| skill 효과를 정량 증명해야 함 | control(skill 없음) vs treatment 비교 + 완료율 델타 | skill은 prompt처럼 동작하므로 테스트 필요 [src: evaluating-skills] |
| skill 호출이 들쭉날쭉함(예: 70%) | 트리거를 AGENTS.md/CLAUDE.md로 이동 | 이들은 항상 context에 로드되어 호출 일관성↑ [src: evaluating-skills] |
| open-ended 산출물(연구 agent 등) 채점 | 채점 가능한 형태로 제약(예: 버그 수정형 task) | 자유 산출물은 채점이 어렵고 brittle [src: evaluating-skills] |
| 객관적 정답 존재 | code-based grader | LLM-judge는 객관 task에서 불안정 [src: agent-evaluation-readiness-checklist] |
| 주관적 품질(공감·명료성 등) | LLM-as-judge + human 보정(20→100 라벨) | judge는 보정·재보정 필요 [src: agent-evaluation-readiness-checklist] |
| "행동하는" agent(파일·DB·일정) | state-change 평가(실제 산출물 검증) | "Done!"이 거짓일 수 있음 [src: agent-evaluation-readiness-checklist] |
| 점수 척도 고민 | binary pass/fail 우선, 복합 task는 다수 binary로 분해 | 1-5 척도는 표본·주관 비용↑ [src: agent-evaluation-readiness-checklist] |
| 통과율이 꾸준히 높아진 capability eval | regression suite로 승격 + CI 게이트 | 올라간 언덕을 지킨다 [src: agent-evaluation-readiness-checklist] |

Avoid-When:

- **task를 과도하게 어렵거나 꼬이게 만들지 마라.** coding agent는 이미 뛰어난 문제 해결자라, 지나친 난이도는 skill이 아니라 agent의 문제해결력을 테스트하게 된다 [src: evaluating-skills].
- **순수 vibes로 판단하지 마라.** 성능은 task마다 달라지므로 명확한 task·지표 없이는 regression을 놓친다 [src: evaluating-skills].
- **exact path를 채점하지 마라.** "A→B→C 순서로 호출" 같은 요구는 더 똑똑한 경로를 찾은 agent를 부당하게 실패시킨다 — 결과를 채점하라 [src: agent-evaluation-readiness-checklist].
- **off-the-shelf "helpfulness·coherence" 지표에 의존하지 마라.** 거짓 확신만 준다; error analysis에서 도출한 커스텀 evaluator를 써라 [src: agent-evaluation-readiness-checklist].
- **eval을 무한정 늘리지 마라.** production에서 신경 쓰는 행동을 직접 측정하는 eval만 유지하고 나머지는 주기적으로 정리한다 [src: agent-evaluation-readiness-checklist].

## Failure Modes & Troubleshooting

**1. skill이 호출되지 않는다.** skill은 신뢰성 있게 호출되지 않을 수 있다 — 한 task에서 Claude Code는 "langchain agents" skill을 끝내 호출하지 않았고, 호출을 유도하는 prompt를 넣어도 호출률은 70%에 그쳤다 [src: evaluating-skills]. 진단: trace에서 "skill-invoked?"를 메트릭으로 추적하라. 해법: "언제·어떻게 skill을 쓰는지"를 항상 로드되는 AGENTS.md/CLAUDE.md에 명시해 호출 일관성을 확보한다 [src: evaluating-skills].

**2. 비슷한 skill이 너무 많아 엉뚱한 걸 호출한다.** ~20개의 유사 LangGraph skill로 돌렸을 때 Claude Code는 종종 잘못된 skill을 호출했고, 12개로 줄이자 일관되게 올바른 skill을 호출했다 [src: evaluating-skills]. skill의 이름·설명이 선택을 좌우하므로, 개수를 줄이거나 이름·설명을 명확히 차별화하라. 단, 콘텐츠를 소수 skill로 뭉치면 불필요한 내용까지 context에 들어오므로 균형이 필요하다 [src: evaluating-skills].

**3. 환경이 trial마다 달라 델타가 노이즈에 묻힌다.** agent는 시작 조건에 민감하다 [src: evaluating-skills]. trial 2가 trial 1의 산출물을 보면 결과가 독립적이지 않다 — coding agent는 trial마다 fresh container를 써라 [src: agent-evaluation-readiness-checklist].

**4. "실패"가 사실 grader 오류다.** 실패로 찍힌 task가 grader가 예상 못 한 창의적 정답일 수 있다 — 실패 trace를 직접 읽어 grader 공정성을 확인하라 [src: agent-evaluation-readiness-checklist]. 또한 run status(complete/error/timeout)를 명시적으로 추적해 task 실패와 evaluation 실패를 분리하라 [src: agent-evaluation-readiness-checklist].

**5. 인프라 버그를 agent 탓으로 돌린다.** 단일 추출 버그 하나가 벤치마크를 50%→73%로 옮긴 사례가 보고되었다(reported) [src: agent-evaluation-readiness-checklist]. 타임아웃·malformed 응답·stale cache는 추론 실패로 위장하니 데이터 파이프라인을 먼저 의심하라.

**6. 단일 실행으로 개선을 선언한다.** 모델 출력은 run마다 변한다 — 다회 trial을 돌리고 신뢰구간을 계산한 뒤 개선을 주장하라. 비결정적 agent엔 pass@k/pass^k를 제품 요구에 맞춰 쓴다 [src: agent-evaluation-readiness-checklist].

**7. observability가 없어 *왜* 실패했는지 모른다.** Docker 안 Claude Code의 행동은 들여다보기 어렵다 — 모든 action을 추적해 어떤 파일을 읽고 어떤 skill을 호출(혹은 미호출)했는지 봐야 한다 [src: evaluating-skills]. 한 발 더 나아가, Claude Code가 자기 tracing skill로 trace를 요약하게 하면 반복 속도가 크게 빨라진다 [src: evaluating-skills]. (trace/스트리밍 메커니즘의 정본은 CH-11·CH-12.)

## Worked Example

목표: **"LangSmith에 evaluator 업로드"** skill의 효과를 control-vs-skill로 검증한다. 이 task는 실제 관찰된 실패에서 출발했다 — Claude Code가 LangSmith에 evaluator를 효과적으로 업로드하지 못한 사례 [src: evaluating-skills].

1. **task 정의(제약형).** "주어진 dataset으로 trajectory evaluator를 만들어 `bench-{run_id}` 이름으로 LangSmith에 업로드하라. 산출물: `trajectory_dataset.json`, `trajectory_evaluator.py`." 실패를 유발하는 가장 단순한 케이스를 노린다 [src: evaluating-skills]. task엔 reference solution을 포함해 풀 수 있음을 증명한다 [src: agent-evaluation-readiness-checklist].

2. **clean env 준비.** lightweight Docker 스캐폴드로 매 trial fresh container를 띄운다 [src: evaluating-skills].

3. **지표 정의.** (a) skill 호출 여부, (b) task 달성 여부+완료 단계 수, (c) turn 수, (d) wall-clock 시간 [src: evaluating-skills]. 효율 지표(steps·tool calls·latency)는 품질과 함께 추적하되 "결과 채점" 원칙과 충돌하지 않게 ideal trajectory는 정확성이 아닌 효율 측정용으로만 쓴다 [src: agent-evaluation-readiness-checklist].

4. **control 실행.** skill 없이 N회. 산출물을 `expected_dataset.json`과 code-based로 대조 — 실제 파일을 검증하는 state-change 평가다 [src: agent-evaluation-readiness-checklist].

5. **treatment 실행.** ① all skills ② few-large ③ many-small 세 구성으로 N회씩.

6. **델타 비교.** 보고된 결과(reported)로는 skill 포함 시 82%, 미포함 시 9% 완료율 [src: evaluating-skills]. 구성별 승자는 task마다 갈렸다.

7. **error analysis.** 실패 trace를 모아 open coding→실패 taxonomy(prompt/tool design/model/data 등)로 분류하고 새 범주가 안 나올 때까지 반복 — eval 노력의 60~80%를 여기 쓴다 [src: agent-evaluation-readiness-checklist].

8. **반복.** 호출률이 낮으면 트리거를 AGENTS.md로 이동하고, 콘텐츠 문제면 XML 섹션을 수정해 재실험 [src: evaluating-skills].

9. **승격.** 통과율이 꾸준히 높아지면 이 capability eval을 regression suite로 올리고 CI 게이트(저렴한 code-based grader)로 묶어 후퇴를 차단한다 [src: agent-evaluation-readiness-checklist].

## 근거 (Sources)
- [src: evaluating-skills] — skill = 동적 로드 prompt이며 control-vs-skill 비교, clean env, 제약형 task, 지표(호출·완료·turn·시간), AGENTS.md 트리거, skill 개수 균형, observability, 82%/9% 완료율(reported)의 출처.
- [src: agent-evaluation-readiness-checklist] — 평가 3레벨(run/trace/thread), state-change 평가, capability vs regression 분리·승격, code-based vs LLM-judge grader 선택, binary 채점, 결과 채점·부분 점수, 다회 trial·신뢰구간, 격리 환경, 인프라 우선 진단, CI 게이트의 출처.
- 단일 출처 cross-ref: skill 정의·progressive disclosure 정본=CH-82; durable execution/checkpoint=CH-11; streaming/trace 메커니즘=CH-12. 본 챕터는 이를 normative로 재정의하지 않고 평가 관점에서만 인용한다.
