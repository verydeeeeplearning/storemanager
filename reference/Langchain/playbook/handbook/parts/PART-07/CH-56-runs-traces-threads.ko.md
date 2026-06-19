```json
{
  "id": "HB-56-runs-traces-threads",
  "title": "3대 primitive: Runs·Traces·Threads",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-07",
  "chapter": "CH-56",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agent-observability-powers-agent-evaluation/article.md",
      "url": "https://www.langchain.com/blog/agent-observability-powers-agent-evaluation",
      "title": "agent-observability-powers-agent-evaluation",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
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

# 3대 primitive: Runs·Traces·Threads

전통 소프트웨어에서 무언가 잘못되면 우리는 무엇을 해야 할지 안다. 에러 로그를 보고, stack trace를 따라가, 실패한 코드 한 줄을 찾는다. 그런데 agent가 2분 동안 200 step을 밟다가 어딘가에서 틀렸다면, 그것은 다른 종류의 에러다. stack trace가 없다 — 실패한 코드가 없기 때문이다. 실패한 것은 agent의 *추론(reasoning)* 이다 [src: agent-observability-powers-agent-evaluation]. 이 챕터는 그 추론을 관측 가능하게 만드는 세 가지 primitive — **Runs, Traces, Threads** — 를 다룬다. 이 셋은 단순한 로깅 단위가 아니라, agent 동작을 디버깅·평가·학습하는 전 과정의 데이터 기반이다.

## 핵심 개념 (Mental Model)

LLM 이전 소프트웨어는 대체로 결정론적이었다. 같은 입력이면 같은 출력이 나오고, 코드가 곧 진실의 원천(source of truth)이었다 [src: agent-observability-powers-agent-evaluation]. agent는 이 두 전제를 모두 깬다. 당신은 여전히 코드와 prompt로 application logic을 "권고"하지만, LLM이 그 지시를 어떻게 해석할지는 실제로 돌려보기 전까지 알 수 없다. 따라서 진실의 원천이 코드에서 **trace** 로 이동한다 — agent가 실제로 *무엇을 했는지* 보여주는 기록 [src: agent-observability-powers-agent-evaluation].

세 primitive는 동일한 비결정적 추론을 서로 다른 granularity로 포착한다 [src: agent-observability-powers-agent-evaluation]:

- **Run**: 단일 실행 step. 하나의 LLM call과 그 input/output. 그 시점의 complete prompt — 모든 instruction, 사용 가능한 tool, context — 를 담는다.
- **Trace**: 하나의 완전한 agent 실행. 그 안에서 일어난 모든 run을 연결하고, 모든 tool call(인자·결과)과 step 간의 중첩 구조(nested structure)를 담는다.
- **Thread**: 여러 trace를 하나의 대화 세션으로 묶은 multi-turn 단위. 시간에 따른 state 진화를 보존한다.

여기서 결정적 통찰은 **이 세 primitive가 평가 granularity와 1:1로 대응한다**는 점이다 [src: agent-observability-powers-agent-evaluation]. single-step 평가는 run을, full-turn 평가는 trace를, multi-turn 평가는 thread를 검증한다. 즉 관측 데이터와 평가 단위가 같은 객체다. 그래서 observability와 evaluation은 분리된 두 활동이 아니라 하나로 수렴한다 — 추론을 평가하려면 추론을 기록한 observability 데이터를 평가해야 하기 때문이다 [src: agent-observability-powers-agent-evaluation].

두 번째 통찰: trace는 "무슨 일이 있었는지"는 말하지만 "그게 좋았는지"는 말하지 않는다 [src: agent-observability-needs-feedback-to-power-learning]. agent가 40 step에 task를 끝냈더라도 6 step이면 됐을 수 있고, 자신있는 final answer를 냈어도 사용자가 거부했을 수 있다. 그래서 trace에는 **feedback** 이 붙어야 한다. feedback이 붙어야 observability가 수동적 기록에서 학습 신호(training/debugging/product/evaluation signal)로 바뀐다 [src: agent-observability-needs-feedback-to-power-learning]. 핵심 요구사항은 한 문장이다: feedback을 observability 데이터와 함께 저장하라.

(durable execution/checkpoint의 정본은 CH-11, streaming은 CH-12, eval 메커니즘 상세는 Part 8을 참조한다. 이 챕터는 *세 primitive 자체의 구조와 의미* 에 집중한다.)

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph Thread["Thread (multi-turn session)"]
        direction TB
        subgraph T1["Trace = Turn 1 (full agent execution)"]
            R1["Run: LLM call #1\n(prompt+tools+context)"]
            R2["Run: tool call find_meeting_times"]
            R3["Run: LLM call #2"]
            R1 --> R2 --> R3
        end
        subgraph T2["Trace = Turn 2"]
            R4["Run ..."]
        end
        T1 -->|"state evolves\n(memory/files)"| T2
    end

    R1 -. "single-step eval" .-> EvalRun["run-level assertion\n(tool 선택 맞나?)"]
    T1 -. "full-turn eval" .-> EvalTrace["trace-level assertion\n(trajectory+final+state)"]
    Thread -. "multi-turn eval" .-> EvalThread["thread-level assertion\n(context 유지되나?)"]

    EvalRun & EvalTrace & EvalThread --> FB["Feedback\n(user / LLM-judge / rule)"]
    FB --> Loop["Learning loop:\nmodel · harness · context"]
```

평가 granularity와 observability primitive의 대응을 ASCII로 다시 보면:

```
관측 primitive        평가 granularity        "무엇을 묻나"
────────────         ─────────────────       ──────────────────────────
Run    (1 LLM call)  single-step eval        이 step에서 옳은 결정?
Trace  (1 execution) full-turn eval          전체 task를 옳게 수행?
Thread (N traces)    multi-turn eval         대화 내내 context 유지?
```

이 대응 관계 자체가 출처의 핵심 주장이다 [src: agent-observability-powers-agent-evaluation].

## 코드 워크스루 (annotated)

아래는 **single-step(run-level) 평가** 의 개념적 골격이다. calendar agent가 미팅을 잡기 전에 가용 시간을 먼저 확인하는지를 검증한다. 핵심은 "agent 전체를 돌리지 않고 한 step만 재현"하는 것이며, 이를 위해 그 step 직전의 *정확한 state* 가 필요하다.

```python
# 개념 예시 (정확한 SDK 시그니처는 공식 docs 캐싱 필요 — discovery-only)
def test_calendar_agent_checks_availability_first():
    # 1) state 셋업: 대화 이력 + 사용 가능한 tool 목록
    state = build_state(
        history=["Schedule a meeting with Harrison tomorrow morning"],
        tools=["find_meeting_times", "schedule_meeting", "send_email"],
    )
    # 2) 단 한 step만 실행 → 다음 action 생성
    action = run_one_step(agent, state)
    # 3) 단언: schedule_meeting이 아니라 find_meeting_times를 골랐는가
    assert action.tool == "find_meeting_times"
```

위 테스트가 성립하려면 step 직전 state를 재현할 수 있어야 한다. 그 state는 production에서 에러난 실제 사례에서 오는 경우가 많고, 상세한 run 캡처만이 그 state를 복원하는 유일한 길이다 [src: agent-observability-powers-agent-evaluation]. single-step 테스트는 채점 자동화가 가장 쉽지만(단일 model call, tool 호출만 확인하면 됨), agent 내부(tool 구성·호출 순서)가 자주 바뀌면 빠르게 낡는다 — 그래서 보통 architecture가 어느 정도 안정된 뒤에 도입한다 [src: agent-observability-powers-agent-evaluation].

다음은 **full-turn(trace-level) 평가** 다. 하나의 trace는 세 차원을 동시에 검증할 수 있는 데이터를 담는다.

```python
# 개념 예시 — trajectory / final response / state 세 차원
def test_agent_remembers_preference(trace):
    # (a) trajectory: 필요한 tool을 호출했는가
    assert "edit_file" in trace.tool_calls           # memory 파일 수정
    # (b) final response: 사용자에게 갱신을 확인했는가
    assert trace.final_response.confirms_update()
    # (c) state change: memory 파일에 실제로 반영됐는가
    assert "prefers Python" in read_artifact(trace, "memory.md")
```

각 단언은 trace의 서로 다른 부분(중첩된 run들, tool 인자/결과, 생성된 artifact)을 필요로 한다. full trajectory와 state change를 캡처하지 않으면 이 차원들을 평가할 수 없다 [src: agent-observability-powers-agent-evaluation]. trace는 거대하다 — 전형적 distributed trace가 수백 byte인 반면 복잡한 long-running agent의 trace는 수백 MB에 이를 수 있다 [src: agent-observability-powers-agent-evaluation]. 이 크기가 바로 trace redaction과 비용 관리(Part 6/8 정본)가 필요한 이유다.

마지막으로 **feedback 부착** 이다. feedback은 사람만의 일이 아니다. deterministic rule도 underrated된 강력한 신호원이다 [src: agent-observability-needs-feedback-to-power-learning].

```python
# 개념 예시 — 값싼 규칙 기반 feedback (model call 불필요)
def rule_requires_approval_for_destructive(run) -> Feedback | None:
    if run.tool in DESTRUCTIVE and not run.had_approval:
        return Feedback(key="policy_violation", value=False, target=run.id)
    return None
```

출처는 Claude Code leak을 구체 사례로 든다: 보고에 따르면 userPromptKeywords.ts의 regex가 "wtf", "horrible" 같은 frustration 단어를 탐지했다고 한다(보고된 결과) [src: agent-observability-needs-feedback-to-power-learning]. 교훈은 명확하다 — 모든 feedback 신호가 model call을 필요로 하지 않는다. 값싼 규칙이 유용한 신호를 잡는다면 규칙을 쓰되, 그 신호가 어떻게 저장·사용되는지를 분명히 하라 [src: agent-observability-needs-feedback-to-power-learning].

## 결정 표 · Use-When / Avoid-When

| primitive / granularity | Use-When | Avoid-When |
|---|---|---|
| **Run / single-step** | 특정 decision point만 격리해 검증(올바른 tool·인자). production 에러를 재현한 회귀 테스트. 채점 자동화를 원할 때 [src: agent-observability-powers-agent-evaluation] | agent architecture가 아직 자주 바뀔 때(테스트가 빠르게 낡음) [src: agent-observability-powers-agent-evaluation] |
| **Trace / full-turn** | end-to-end task 정확성, trajectory·final response·state를 함께 봐야 할 때. 입력 만들기가 가장 쉬움 [src: agent-observability-powers-agent-evaluation] | 기대 출력을 프로그램으로 검증하기 어려운 open-ended task — 한동안 실행만 자동화하고 채점은 수동일 수 있음 [src: agent-observability-powers-agent-evaluation] |
| **Thread / multi-turn** | context 누적·state 유지가 핵심인 stateful 대화. turn 6에서야 드러나는 degradation 추적 [src: agent-observability-powers-agent-evaluation] | 효과적 구현이 가장 어려움. 입력 시퀀스가 agent 중간 동작에 의존하면 hardcode가 무너짐 — 가장 드물게 쓰임 [src: agent-observability-powers-agent-evaluation] |
| **Offline eval** | 배포 전 unit test 등가물. dataset + (선택) ground truth 보유 시. 빈번하면 caching 필수 [src: agent-observability-powers-agent-evaluation] | 사용자 입력의 다양성을 미리 예측할 수 없을 때 — offline만으로는 불충분 [src: agent-observability-powers-agent-evaluation] |
| **Online eval** | production 데이터 위에서 실행. reference-free evaluator로 ingestion 시 검증 [src: agent-observability-powers-agent-evaluation] | ground truth 비교가 본질적으로 필요한 검증(online은 reference-free여야 함) [src: agent-observability-powers-agent-evaluation] |
| **Rule/regex feedback** | 알려진 실패 패턴, 승인 없는 destructive 호출 차단, citation 존재 검증 등 값싼 신호 [src: agent-observability-needs-feedback-to-power-learning] | 의미·품질 판단처럼 규칙으로 인코딩 불가능한 신호(이 경우 LLM-as-judge) [src: agent-observability-needs-feedback-to-power-learning] |

## Failure Modes & Troubleshooting

**1) "trace는 있는데 왜 그랬는지 모르겠다."** 전통 trace는 어떤 service가 호출됐고 얼마나 걸렸는지만 담는다. agent를 디버깅하려면 각 decision 뒤의 reasoning context — 그 step의 prompt, 사용 가능했던 tool, 들어간 context — 가 필요하다. run이 complete prompt를 캡처하지 않으면 "왜 step 23에서 edit_file을 골랐나"에 답할 수 없다 [src: agent-observability-powers-agent-evaluation]. 처방: run 단위로 reasoning context를 보존하라.

**2) 200-step trace를 사람이 못 읽는다.** trace가 100,000+ 줄이거나 thread가 수십 turn에 걸치면 manual inspection이 불가능하다 [src: agent-observability-powers-agent-evaluation]. 처방: AI-assisted 분석으로 trace를 질의한다(usage pattern, 공통 failure mode, 특정 decision 설명, 성공 vs 실패 비교). 출처 사례에서는 150-step trace를 수동으로 읽는 대신 AI assistant가 "같은 파일에 read_file을 반복 호출"임을 짚었고, 수정은 단순 prompt 조정이었다 [src: agent-observability-powers-agent-evaluation].

**3) turn 11에서 갑자기 망가지는데 turn 11 trace는 멀쩡하다.** 단일 turn trace만 보면 합리적 tool 호출처럼 보인다. 그러나 thread 전체를 보면 turn 6에서 memory에 잘못된 가정을 저장했고 그게 turn 11까지 누적돼 버그가 된 것을 발견한다 [src: agent-observability-powers-agent-evaluation]. 처방: state 진화를 보존하는 thread 단위로 디버깅하라.

**4) multi-turn 테스트가 레일을 벗어난다.** turn 1에서 agent가 기대 경로를 벗어나면 hardcode된 turn 2 입력이 말이 안 되게 된다 [src: agent-observability-powers-agent-evaluation]. 처방: 매 turn 후 출력을 conditional logic으로 확인하고, 어긋나면 일찍 실패시킨다(fail early).

**5) trace는 쌓이는데 학습이 안 된다.** feedback 없는 observability는 미완성이다 — 동작을 *볼* 수는 있어도 체계적으로 *배울* 수는 없다 [src: agent-observability-needs-feedback-to-power-learning]. 또한 feedback이 별도 spreadsheet/analytics에 떨어져 trace와 분리되면 비교·필터·dataset화가 끊긴다. 처방: feedback을 그것이 평가하는 run/trace/thread에 직접 attach한다 [src: agent-observability-needs-feedback-to-power-learning].

**6) 실패 원인을 model 탓으로만 돌린다.** trace는 model이 *나쁜 context 때문에* 합리적 결정을 했음을 보여줄 수 있다 [src: agent-observability-needs-feedback-to-power-learning]. 처방: 실패를 model / harness / context 세 층으로 분류한다. tool description이 모호했나(harness)? read-before-write 제약이 빠졌나(harness)? 검색·메모리가 잘못됐나(context)? 이 분류가 학습 loop의 방향을 정한다 [src: agent-observability-needs-feedback-to-power-learning].

## Worked Example

스케줄링 agent를 운영한다고 하자. 흐름은 production trace → 평가 dataset → 학습 loop로 닫힌다 [src: agent-observability-powers-agent-evaluation].

1. **사용자가 잘못된 동작을 보고한다.** "내일 오전 미팅 잡아줘" 했는데 agent가 가용 시간을 확인하지 않고 곧장 schedule_meeting을 호출해 충돌이 났다.
2. **production trace를 찾는다.** trace에는 정확한 대화 이력, 각 step의 결정, 어디서 틀렸는지가 담겨 있다 [src: agent-observability-powers-agent-evaluation].
3. **실패 지점의 state를 추출한다.** 문제의 step 직전 run에서 history와 tool 목록을 그대로 꺼낸다. run 캡처가 이 복원의 유일한 수단이다 [src: agent-observability-powers-agent-evaluation].
4. **그 state로 single-step 테스트를 만든다.** "이 state에서는 find_meeting_times를 골라야 한다"는 회귀 테스트가 된다. production case가 곧 offline test case가 된다 [src: agent-observability-powers-agent-evaluation].
5. **feedback을 부착한다.** 동시에 online evaluator를 둔다 — "승인 없이 destructive schedule 호출이 일어나면 policy_violation"이라는 값싼 규칙(feedback). 이건 model call 없이 production 전 trace에 돌릴 수 있다 [src: agent-observability-needs-feedback-to-power-learning].
6. **수정하고 검증한다.** prompt에 read-before-write 제약을 추가(harness-level 학습)하고, single-step 테스트가 green인지, online rule이 더는 발화하지 않는지 확인한다 [src: agent-observability-needs-feedback-to-power-learning].

이 사이클에서 같은 trace가 두 번 쓰인다 — 디버깅의 근거이자 평가 dataset의 원천. observability를 위해 만든 trace가 곧 evaluation을 떠받치는 통합 기반이다 [src: agent-observability-powers-agent-evaluation]. 여기에 feedback이 붙으면 trace는 단순 로그에서 학습 시스템으로 바뀐다 [src: agent-observability-needs-feedback-to-power-learning].

스토어OS 맥락으로 옮기면: 점주 대화는 thread, 한 번의 요청 처리(주문 조회→재고 확인→응답)는 trace, 그 안의 개별 LLM/tool 호출은 run이다. 권한 강제·cross-tenant 격리는 trace로 관측하되 강제는 코드/테스트가 한다(SPEC §5.1). trace 크기가 수백 MB에 이를 수 있으므로 [src: agent-observability-powers-agent-evaluation] PII redaction과 샘플링 정책(Part 6/8 정본)을 ingestion 경로에 넣는다.

## 근거 (Sources)
- [src: agent-observability-powers-agent-evaluation]
- [src: agent-observability-needs-feedback-to-power-learning]
