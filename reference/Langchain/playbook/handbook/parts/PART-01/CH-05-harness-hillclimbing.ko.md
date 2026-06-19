```json
{
  "id": "HB-05-harness-hillclimbing",
  "title": "Harness Engineering 실전: eval로 harness hill-climbing",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-01",
  "chapter": "CH-05",
  "topic_tags": [
    "loop_engineering",
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md",
      "url": "https://www.langchain.com/blog/improving-deep-agents-with-harness-engineering",
      "title": "improving-deep-agents-with-harness-engineering",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md",
      "url": "https://www.langchain.com/blog/the-anatomy-of-an-agent-harness",
      "title": "the-anatomy-of-an-agent-harness",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-18T23:51:51.516351+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Harness Engineering 실전: eval로 harness hill-climbing

모델을 고정한 채 **하네스(harness)만 바꿔서** 에이전트 성능을 끌어올리는 실전 레시피를 다룬다. 핵심 질문은 단 하나다: "하네스를 어떻게 바꿔야 에이전트가 더 잘하는가?" 이 챕터는 그 답을 추측이 아니라 **eval(평가) 측정값**으로 찾는 방법 — 무엇을 측정하고, 어떤 변경을 어떻게 게이트로 거는지 — 을 단계별로 정리한다. CH-02의 Learn 단계(트레이스로 실패를 읽는 단계)를 실제 개선 루프로 잇는 장이다.

## 핵심 개념 (Mental Model)

먼저 용어. **에이전트 = 모델 + 하네스(Agent = Model + Harness)** [src: reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md]. 하네스는 "모델 자체가 아닌 모든 코드·설정·실행 로직"이다. 모델이 지능을 담고, 하네스가 그 지능을 쓸모 있게 만든다 [src: reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md]. 그래서 모델을 고정해도 하네스를 바꾸면 같은 모델로 더 나은 성능을 낼 여지가 있다.

**Harness Engineering의 목표**는 "모델의 본질적으로 들쭉날쭉한(spiky) 지능을 우리가 신경 쓰는 작업에 맞게 빚어내는 것"이다. 이는 시스템을 만드는 일이며, task performance·token efficiency·latency 같은 목표를 최적화하려고 모델 주변 도구를 짓는다. 설계 결정에는 system prompt, tool choice, execution flow가 포함된다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md].

여기서 **hill-climbing(언덕 오르기)**의 멘탈 모델이 나온다. 하네스 변경은 손이 많이 가고 변경 공간이 넓다. 그래서 한 번에 큰 점프를 노리지 말고, **eval 점수를 측정 → 실패를 분석 → 작은 변경 → 다시 측정**을 반복해 점수가 오르는 방향으로 한 걸음씩 올라간다. 이때 **트레이스(trace)가 피드백 신호**다. 모델은 대체로 블랙박스지만, 입력과 출력은 텍스트 공간에서 볼 수 있고, 그 텍스트를 개선 루프에 쓴다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md].

LangChain은 이 레시피로 자사 코딩 에이전트 `deepagents-cli`를 모델(`gpt-5.2-codex`) 고정·하네스만 변경하여 Terminal Bench 2.0에서 `52.8%`에서 `66.5%`로 `13.7점` 끌어올렸다고 보고한다(reported) — 리더보드 Top 30 밖에서 Top 5로 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]. 이 수치는 특정 벤치마크·모델·하네스 조합에서 **보고된 결과**일 뿐 일반 법칙이 아니다. 당신의 작업에서 같은 폭의 개선을 약속하지 않는다.

핵심 직관 세 가지:

- **측정 가능한 것만 오를 수 있다.** eval 하니스(벤치마크 + 실행 오케스트레이션 + 채점)가 없으면 hill-climbing 자체가 불가능하다.
- **변경 공간을 의도적으로 압축한다.** 하네스의 knob은 system prompt, tool, hook/middleware, skill, sub-agent, memory 등 매우 많지만, LangChain은 **System Prompt, Tools, Middleware** 세 개로 좁혀 최적화했다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md].
- **개선은 이전 실패에 집중한다.** 트레이스 분석은 머신러닝의 **boosting**과 유사하게 직전 실행의 실수에 초점을 맞춘다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md].

## 아키텍처 다이어그램 (mermaid/ascii)

hill-climbing 루프의 전체 구조다. 바깥 루프(하네스 개선)와 안쪽 루프(에이전트 한 번의 실행)를 구분해서 본다.

```mermaid
flowchart TD
    subgraph OUTER["바깥 루프: Harness Hill-Climbing"]
        H[하네스 버전 N\nSystem Prompt · Tools · Middleware] --> RUN
        RUN[eval 실행: 벤치마크 N개 task\nHarbor가 sandbox 오케스트레이션] --> SCORE[채점 + 트레이스 저장\nLangSmith: latency·tokens·cost]
        SCORE --> SKILL[Trace Analyzer Skill\n1.트레이스 fetch 2.병렬 에러분석 3.제안 종합]
        SKILL --> CHANGE[타깃 변경\n사람이 검토·게이트 가능]
        CHANGE -->|점수 상승 시 promote| H2[하네스 버전 N+1]
        CHANGE -->|회귀 시 rollback| H
        H2 -.다음 라운드.-> RUN
    end

    subgraph INNER["안쪽 루프: 한 번의 에이전트 실행 (per task)"]
        P[Plan & Discovery] --> B[Build + 테스트 작성]
        B --> V[Verify: 테스트 실행·전체 출력 읽기]
        V -->|spec과 비교| F[Fix]
        F --> V
        V -->|통과| EXIT{exit 시도}
        EXIT -->|PreCompletionChecklist\nMiddleware가 검증 강제| V
        EXIT -->|검증 완료| DONE[제출]
    end
```

ascii로 본 "knob → 측정 → 게이트" 흐름:

```
   knob 후보군                  eval-gate (boosting)             promote 결정
 ┌──────────────┐   변경   ┌──────────────────────┐  점수↑   ┌────────────┐
 │ System Prompt│ ───────> │ run 89 tasks         │ ───────> │ promote N+1│
 │ Tools        │          │ score + trace        │          └────────────┘
 │ Middleware   │ <─────── │ 실패 task에 집중 분석 │  점수↓→  ┌────────────┐
 └──────────────┘  rollback└──────────────────────┘  overfit │  rollback  │
                                                              └────────────┘
```

## 코드 워크스루 (annotated)

> 주의: 아래 코드는 소스 article에 **클래스 시그니처나 실제 구현 코드가 제공되지 않은** 부분이 많다. 미들웨어 클래스 이름(`PreCompletionChecklistMiddleware`, `LocalContextMiddleware`, `LoopDetectionMiddleware`)은 소스에 등장하지만 **정확한 생성자·메서드 시그니처는 소스에 없다 → 공식 docs 캐싱 필요(discovery-only)**. 따라서 아래는 소스가 서술한 동작을 드러내는 **의사코드(pseudocode)**다.

### 1) Build-Verify 루프를 강제하는 미들웨어

가장 흔한 실패 패턴은 "에이전트가 해법을 짜고, 자기 코드를 다시 읽고, 괜찮아 보인다며 멈추는" 것이다. 에이전트는 build-verify 루프에 자연스럽게 들어가지 않는다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]. 그래서 exit 직전을 가로채 검증 패스를 강제한다.

```python
# 의사코드: PreCompletionChecklistMiddleware (정확한 시그니처는 공식 docs 캐싱 필요)
# 소스 서술: "에이전트가 빠져나가기 전에 가로채, Task spec에 대한
#            검증 패스를 돌리라고 상기시킨다. Ralph Wiggum Loop와 유사하게
#            hook이 exit 시 에이전트를 계속 실행하게 만든다."
#            [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]

class PreCompletionChecklistMiddleware:
    def on_agent_exit(self, state):
        if not state.ran_verification_against_spec:
            # 결정론적(deterministic) 컨텍스트 주입: 프롬프트가 아니라 hook이 강제
            return continue_loop(
                inject="원래 Task spec과 비교해 테스트를 돌렸는가? "
                       "네 코드가 아니라 '요구된 것'과 비교하라."
            )
        return allow_exit()
```

핵심: 이건 프롬프트만으로 부탁하는 게 아니라 **hook이 exit를 막아 결정론적으로** 검증을 끼워 넣는다. Ralph Loop는 모델의 exit 시도를 가로채 원래 프롬프트를 깨끗한 컨텍스트 창에 재주입해 작업을 계속하게 만드는 하네스 패턴이다 [src: reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md].

### 2) 환경 컨텍스트 주입 미들웨어

```python
# 의사코드: LocalContextMiddleware (정확한 시그니처는 공식 docs 캐싱 필요)
# 소스 서술: "agent start 시 cwd와 부모·자식 디렉터리를 매핑하고,
#            bash로 Python 설치 등 도구를 찾는다. 컨텍스트 탐색·검색은
#            에러가 잦으므로, 주입이 에러 표면을 줄이고 에이전트를
#            환경에 온보딩한다."
#            [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]

class LocalContextMiddleware:
    def on_agent_start(self, state):
        tree = map_directory(state.cwd, include_parents=True, include_children=True)
        tools = run_bash("which python; ...")  # 사용 가능한 런타임 탐지
        state.inject_context(tree, tools)      # 탐색을 대신 해주어 에러 표면 축소
```

### 3) Doom loop 탈출용 루프 감지 미들웨어

```python
# 의사코드: LoopDetectionMiddleware (정확한 시그니처는 공식 docs 캐싱 필요)
# 소스 서술: "tool call hook으로 파일별 edit 횟수를 추적한다. 같은 파일을
#            N번 수정하면 '접근을 재고하라'는 컨텍스트를 덧붙인다.
#            이는 오늘날 모델 약점을 우회하는 설계 휴리스틱이다."
#            [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]

class LoopDetectionMiddleware:
    def on_tool_call(self, call, state):
        if call.is_file_edit():
            state.edit_count[call.path] += 1
            if state.edit_count[call.path] >= N:
                state.inject_context("...접근 방식을 재고해 보라.")
```

소스는 명시적으로 경고한다: 이런 가드레일은 "오늘날 인지된 모델 문제를 우회하는 설계 휴리스틱"이며, 모델이 좋아지면 불필요해질 가능성이 크다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]. 즉 **단기 패치임을 알고 적용**한다.

### 4) Trace Analyzer Skill — 개선 루프의 엔진

이 스킬이 hill-climbing을 반복 가능하게 만든다. 흐름은 3단계다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]:

```text
1. LangSmith에서 실험 트레이스 fetch
2. 병렬 error analysis 에이전트 spawn → main 에이전트가 findings + 제안 종합
3. 피드백 집계 → 하네스에 타깃 변경

(Step 3에서 사람이 검토·논의하면 도움. 필수는 아니나, 한 task에
 overfit하는 변경은 일반화에 나쁘고 다른 task에서 회귀를 부른다.)
```

## 결정 표 · Use-When / Avoid-When

LangChain이 의도적으로 좁힌 세 knob과, 그 위에 얹은 대표 개선책을 정리한다. 모두 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md] 근거다.

| knob / 개선책 | 무엇을 고치나 | Use-When | Avoid-When |
|---|---|---|---|
| **System Prompt: 문제풀이 4단계**(Plan→Build→Verify→Fix) | 에이전트가 검증 없이 조기 종료 | 자율 코딩 등 사람이 루프에 없는 작업 | 검증 신호(테스트)가 아예 없는 작업 |
| **Middleware: PreCompletionChecklist** | exit 직전 검증 누락 | 채점이 spec 준수에 달린 작업 | 검증 패스 비용이 task 가치보다 큰 경우 |
| **Middleware: LocalContext 주입** | 미지의 환경에서 탐색·검색 에러 | cwd·도구·디렉터리 구조가 중요한 환경 | 환경이 이미 컨텍스트에 충분히 있는 경우 |
| **System Prompt: testable 코드 강제** | 자동 채점에서 깨지는 출력(파일 경로 등) | 프로그램적 테스트로 채점 | happy path만으로 충분한 단순 작업 |
| **Time budget 경고 주입** | 에이전트의 형편없는 시간 추정 | 엄격한 timeout이 있는 벤치마크 | 실세계처럼 시간 제한이 없는 작업 |
| **Middleware: LoopDetection** | doom loop(같은 접근 10+회 반복) | 모델이 한 계획에 갇히는 경향 관찰 시 | 가드레일 없이도 안정적인 신형 모델 |
| **Reasoning sandwich**(xhigh-high-xhigh) | 추론 compute 배분 | 계획·검증이 어려운 난도 높은 task | 추론 폭증이 timeout을 유발하는 환경 |

**Use-when 종합:** eval 하니스가 있고, 사람이 루프에 없는 자율 작업이며, 트레이스로 실패를 읽을 수 있을 때. **Avoid-when 종합:** 측정 수단이 없거나, 변경이 단일 task에 overfit해 일반화를 해칠 때. 소스의 일반 원칙도 같은 방향이다 — 컨텍스트를 에이전트 대신 준비하고, 자기검증을 적극 유도하고, 트레이스를 피드백 신호로 쓰고, 단기 나쁜 패턴은 잡되 미래 모델을 염두에 두고, **하네스를 모델에 맞춰 재단하라** [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md].

## Failure Modes & Troubleshooting

| 증상 (failure mode) | 원인 | 처방 |
|---|---|---|
| 해법 작성 후 자기 코드만 재확인하고 종료 | build-verify 루프에 자연 진입 안 함 | Plan→Build→Verify→Fix 프롬프트 + PreCompletionChecklistMiddleware로 exit 가로채기 [src] |
| 자동 채점에서 정답인데 0점 | 파일 경로 등 spec을 안 지킨 출력 | "작업이 프로그램적 테스트로 측정된다" 명시, spec의 경로를 정확히 따르게 프롬프트 [src] |
| happy path만 통과, edge case 실패 | 에이전트가 edge case를 안 만듦 | edge case를 강조하는 프롬프트로 "slop buildup" 방지 [src] |
| timeout으로 미완 종료 | 에이전트의 형편없는 시간 추정 | time budget 경고 주입해 검증으로 전환 유도 [src] |
| 같은 파일 10+회 수정하는 doom loop | 한 계획에 myopic하게 갇힘 | LoopDetectionMiddleware로 N회 후 "재고" 컨텍스트 주입(단, 모델이 옳다 믿으면 계속 갈 수 있음) [src] |
| 최고 추론 모드 고정인데 점수 하락 | 추론 폭증 → timeout | reasoning sandwich로 계획·검증에만 집중 투입 [src] |
| 한 라운드 점수는 올랐는데 다른 task 회귀 | 변경이 task에 overfit | Step 3에서 사람 검토, boosting이 일반화를 깨지 않게 게이트 [src] |
| 다른 모델로 바꾸니 같은 하네스가 더 나쁨 | 하네스가 특정 모델에 재단됨 | 모델별로 몇 라운드 개선 루프를 다시 돌려라 [src] |

마지막 항목은 특히 중요하다. 소스는 Claude Opus 4.6이 이전 하네스 버전에서 `59.6%`를 기록해 경쟁력은 있었지만 Codex보다 낮았는데, 그 이유가 **Claude에 대해 같은 개선 루프를 돌리지 않았기 때문**이라고 보고한다(reported). 좋은 컨텍스트 준비·검증 집중 같은 원칙은 일반화하지만, task별로 하네스를 몇 라운드 돌려야 성능이 극대화된다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]. 또한 **co-evolution overfitting** — 모델을 하네스와 함께 post-train하면 tool 로직 하나만 바꿔도 성능이 나빠질 수 있다(예: Codex의 apply_patch) [src: reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md].

## Worked Example

가상의 작업 한 라운드를 끝까지 따라가 본다(절차는 소스 레시피, 수치는 예시용 — 벤치마크 수치는 보고된 결과만 인용).

**상황.** Store OS 백엔드에서 "정산 리포트 생성" 자율 task를 LangGraph 커널 위에서 돌린다. 모델은 고정. 초기 eval 결과 N개 task 중 절반이 실패.

1. **측정(run + trace).** eval을 실행하고 모든 액션을 트레이스에 저장한다. 벤치마크 오케스트레이션은 sandbox를 띄우고 에이전트 루프와 상호작용한 뒤 검증·채점한다(소스에선 Harbor가 Daytona sandbox를 띄워 verification+scoring 수행) [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]. latency·token·cost도 함께 기록한다.

2. **분석(boosting).** Trace Analyzer Skill을 돌린다 → 병렬 에러 분석 에이전트가 실패 task를 읽고, main 에이전트가 종합한다. 결과: 실패의 다수가 "코드를 짜고 테스트 없이 종료" + "출력 파일 경로가 spec과 불일치"였다.

3. **변경(좁힌 knob).** 두 가지만 바꾼다.
   - System Prompt에 Plan→Build→Verify→Fix 4단계와 "작업이 프로그램적 테스트로 채점된다, spec의 파일 경로를 정확히 따르라"를 추가.
   - PreCompletionChecklistMiddleware를 켜서 exit 직전 spec 대비 검증을 강제.

4. **재측정 + 게이트.** eval을 다시 돌려 점수가 올랐는지 본다. 올랐고 다른 task에서 회귀가 없으면 **promote**(하네스 N+1). 한 task에 overfit한 흔적이 보이면 사람이 검토하고 **rollback**. 소스는 변경이 한 task에 overfit하면 일반화에 나쁘고 다른 task에서 회귀를 부른다고 명시한다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md].

5. **다음 라운드.** 여전히 timeout 실패가 남으면, 다음 라운드에서 time budget 경고 주입 또는 reasoning sandwich를 후보로 올려 같은 절차를 반복한다.

이 루프의 자동 트레이스 분석은 수 시간을 절약하고 실험을 빠르게 시도하게 해준다고 보고된다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md]. **하네스 엔지니어의 본분**은 "에이전트가 자율적으로 일을 끝내도록 컨텍스트를 준비·전달하는 것"이다 [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md].

> eval 메커니즘(데이터셋 설계·채점기·통계적 유의성 등)의 정본은 **후속 Part**(eval 정본 Part, 아직 미작성)에서 다룬다. 여기서는 hill-climbing 루프에 필요한 만큼만 다뤘다. 트레이스로 실패를 읽는 Learn 단계의 기초는 CH-02 참조.

## 근거 (Sources)
- [src: reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md] — hill-climbing 레시피, 3개 knob(System Prompt·Tools·Middleware), Trace Analyzer Skill·boosting, build-verify·self-verification, PreCompletionChecklist·LocalContext·LoopDetection 미들웨어(동작 서술), reasoning sandwich, time budgeting, 실전 takeaway, Terminal Bench 수치(보고된 결과).
- [src: reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md] — Agent = Model + Harness 정의, 하네스 구성요소, Ralph Loop·self-verification, co-evolution overfitting, 같은 모델이 하네스에 따라 다른 점수(보고된 결과).
