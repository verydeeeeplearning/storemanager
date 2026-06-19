```json
{
  "id": "HB-63-eval-levels-datasets",
  "title": "평가 레벨과 dataset 구성",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-08",
  "chapter": "CH-63",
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
      "local_path": "reference/Langchain/articles/how-we-build-evals-for-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/how-we-build-evals-for-deep-agents",
      "title": "how-we-build-evals-for-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 평가 레벨과 dataset 구성

에이전트 평가는 전통적 소프트웨어 테스트와 다르다. 결정론적 입출력이 아니라, 같은 입력에도 경로가 갈라지는 비결정적 시스템을 다루기 때문이다. 이 챕터는 평가를 "무엇을 채점할 것인가(레벨)"와 "어떤 데이터로 채점할 것인가(dataset)"의 두 축으로 분해한다. 평가 레벨은 에이전트 행동을 single-step / full-turn / multi-turn의 세 단위로 본다. dataset 구성은 그 레벨에 구조를 맞추고, ambiguity를 제거하고, positive/negative를 모두 포함시키며, trace에서 자라나는 flywheel을 만드는 일이다. 채점기(grader) 설계와 promotion 메커니즘 자체는 Part 8의 다른 챕터(CH-NN)가 정본이며, 여기서는 레벨과 데이터를 중심으로 다룬다.

## 핵심 개념 (Mental Model)

가장 중요한 출발점은 "가장 단순하면서 신호를 주는 eval에서 시작하라"는 원칙이다. 핵심 작업을 끝까지 수행하는지 보는 소수의 end-to-end eval만으로도 아키텍처가 흔들리는 단계에서 즉시 baseline을 얻을 수 있고, 더 단순한 접근이 실제 실패를 놓치고 있다는 증거가 있을 때만 복잡도를 더해야 한다 [src: agent-evaluation-readiness-checklist].

**세 가지 평가 레벨.** 에이전트 행동은 관측 단위에 따라 세 레벨로 나뉜다 [src: agent-evaluation-readiness-checklist].

- **Single-step (run)**: "에이전트가 올바른 도구를 골랐는가? 유효한 API 호출을 생성했는가?" 가장 자동화하기 쉽지만, tool 정의가 계속 바뀌는 단계에서는 run-level eval이 쉽게 깨진다. 안정된 아키텍처를 전제한다.
- **Full-turn (trace)**: 대부분의 팀이 여기서 시작해야 한다. 하나의 trace를 세 차원으로 채점한다 — final response(출력이 옳고 유용한가), trajectory(정확히 예상한 경로가 아니어도 합리적 경로였는가), state changes(파일·DB·일정 같은 올바른 아티팩트를 실제로 만들었는가).
- **Multi-turn (thread)**: 구현이 가장 어렵다. trace-level이 단단해진 뒤 얹는다.

**state change 평가의 중요성.** "말하는" 에이전트가 아니라 "행하는" 에이전트라면 state change 검증이 결정적이다. 일정을 잡았다면 "Meeting scheduled!"라는 문장이 아니라 캘린더 이벤트가 올바른 시각·참석자·설명으로 실제 존재하는지 확인해야 한다. 코드를 썼다면 실행하고, DB를 갱신했다면 행을 조회하라. final response가 "Done!"이라 말해도 실제 상태는 틀려 있을 수 있다 [src: agent-evaluation-readiness-checklist].

**dataset 구조는 레벨을 따른다.** 데이터의 형태는 선택한 평가 레벨이 결정한다. run-level은 reference tool call/decision을, trace-level은 expected final output 및/또는 state change를, thread-level은 context 유지가 기대되는 multi-turn 대화 시퀀스를 필요로 한다 [src: agent-evaluation-readiness-checklist].

**capability eval과 regression eval의 분리.** 둘은 목적이 다르므로 분리해야 한다. capability eval은 "무엇을 할 수 있는가"를 묻고 낮은 pass rate에서 시작해 올라갈 언덕을 준다. regression eval은 "여전히 작동하는가"를 묻고 ~100% pass rate를 유지하며 backsliding을 잡는다. 분리하지 않으면 기존 행동만 지키느라 개선이 멈추거나, 새 능력만 좇다가 regression을 출시하게 된다 [src: agent-evaluation-readiness-checklist].

**More evals ≠ better agents.** 모든 eval은 시스템에 압력을 가하는 벡터다. read_file eval이 실패하면 system prompt나 tool description을 손보게 되듯, 유지하는 모든 eval이 시간이 지나며 시스템 행동을 밀어낸다. 수백 개를 무작정 추가하면 production을 반영하지 못하는 suite에 과적합되는 "개선의 착각"이 생긴다. production에서 신경 쓰는 행동을 직접 측정하는 targeted eval만 짓고, 신호를 잃은 것은 주기적으로 가지치기하라 [src: how-we-build-evals-for-deep-agents].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    P[Production / Dogfooding traces] -->|annotation queue| AQ[Error analysis<br/>open coding -> taxonomy]
    AQ --> DS[Dataset 구성]
    EB[External benchmarks<br/>cherry-pick & adapt] --> DS
    HW[Hand-written behavior tests] --> DS

    DS --> L1[Run-level<br/>reference tool calls]
    DS --> L2[Trace-level<br/>expected output + state change]
    DS --> L3[Thread-level<br/>multi-turn sequences]

    L1 & L2 & L3 --> RUN[Experiment 실행<br/>multiple trials, isolated env]
    RUN --> CAP[Capability suite<br/>낮은 pass rate]
    CAP -->|consistently high| REG[Regression suite<br/>~100% pass]
    REG --> CI[CI/CD quality gate]
    CI --> P
```

레벨 단위를 단순화한 ASCII 뷰:

```
Single-step (run)   :  [LLM] -> tool? valid call?            // 1 decision
Full-turn (trace)   :  [input] -> step,step,step -> output   // response+trajectory+state
                                          \-> artifacts(file/db/calendar)
Multi-turn (thread) :  turn1 .. turn(N-1) | agent: turn N    // N-1 testing
```

## 코드 워크스루 (annotated)

아래는 Deep Agents 팀이 보고한 실행 형태를 개념적으로 재구성한 것이다. 정확한 CLI 플래그·라이브러리 시그니처는 discovery-only이며 공식 docs 캐싱이 필요하다 — 여기서는 패턴만 보인다.

Deep Agents 팀은 pytest + GitHub Actions로 CI에서 eval을 돌려 변경이 깨끗하고 재현 가능한 환경에서 실행되게 하며, tag로 부분 집합만 실행해 비용을 아끼고 targeted experiment를 수행한다고 보고한다 [src: how-we-build-evals-for-deep-agents].

```bash
# 보고된 형태(reported): 카테고리 태그로 부분 집합만 실행
export LANGSMITH_API_KEY="lsv2_..."
uv run pytest tests/evals \
  --eval-category file_operations \
  --eval-category tool_use \
  --model <provider:model-id>
```

각 eval은 주어진 모델로 Deep Agent 인스턴스를 만들고, task를 먹이고, correctness와 efficiency 지표를 계산한다고 보고한다. eval마다 "이것이 어떤 능력을 어떻게 측정하는지" 설명하는 docstring을 달아 self-documenting하게 만들고, tool_use 같은 category로 태깅해 grouped run을 가능하게 한다 [src: how-we-build-evals-for-deep-agents].

```python
# 의사코드: trace-level eval 한 개의 골격(개념적)
def eval_parallel_file_reads():
    """[capability] 에이전트가 독립적인 read_file 호출을 병렬화하는지 측정.
    category=tool_use. ideal: 단일 step에서 N개 호출 fan-out."""
    agent = make_deep_agent(model=MODEL)
    result = agent.run(task="아래 3개 파일에서 라이선스 헤더를 추출하라")

    # 1) correctness: 결과물(outcome) 채점 — 경로가 아니라 산출물
    assert headers_extracted(result.state) == EXPECTED_HEADERS
    # 2) state change: 실제 아티팩트 검증(말이 아니라 상태)
    # 3) efficiency: 관측 step/tool/latency를 ideal과 비율로 비교
    step_ratio = result.steps / IDEAL_STEPS      # 낮을수록 좋음
    return {"correct": True, "step_ratio": step_ratio}
```

채점은 경로가 아니라 산출물을 본다. "tool A→B→C 순서로 호출해야 함"을 요구하면 더 똑똑한 경로를 찾은 에이전트를 탈락시킨다. 대신 "회의가 올바르게 잡혔는가"를 묻고, 끝에서만 실패한 에이전트가 즉시 실패한 에이전트보다 낫도록 partial credit을 설계하라 [src: agent-evaluation-readiness-checklist]. 한편 efficiency 비율(step/tool/latency)은 correctness와 충돌하지 않는다 — ideal trajectory는 정확성이 아니라 효율을 재며, 창의적 경로를 택한 에이전트도 통과시키되 더 오래 걸렸는지를 볼 수 있게 한다 [src: agent-evaluation-readiness-checklist].

correctness 측정은 무엇을 테스트하느냐에 달려 있다. 대부분의 내부 eval은 "도구 호출을 병렬화했는가" 같은 custom assertion을 쓰고, BFCL 같은 외부 벤치마크는 ground truth와 exact matching을 쓰며, 메모리에 올바른 것을 영속화했는지처럼 의미적(semantic) 정답일 때는 LLM-as-a-judge를 쓴다 [src: how-we-build-evals-for-deep-agents]. LLM-as-judge의 정확한 API/캘리브레이션 파라미터는 discovery-only다.

## 결정 표 · Use-When / Avoid-When

| 평가 레벨 | Use-When | Avoid-When | dataset가 필요로 하는 것 |
| --- | --- | --- | --- |
| Single-step (run) | tool 선택·API 호출 유효성을 디버깅, 아키텍처 안정 | tool 정의가 아직 바뀜(쉽게 깨짐) | reference tool call/decision |
| Full-turn (trace) | 대부분의 팀의 시작점, eval당 신호 최대 | 단일 step 디버깅만 필요할 때 과함 | expected output + state change |
| Multi-turn (thread) | 다회차 대화·context 유지가 제품 핵심 | trace-level이 아직 불안정 | multi-turn 시퀀스 + 기대 context |

| 데이터 소싱 전략 | Use-When | Avoid-When |
| --- | --- | --- |
| Dogfooding 에러 → eval | 일상 사용 중 매 에러를 eval로 전환 | production 모니터링과 혼동(별개 활동) |
| External benchmark 적응 | 신경 쓰는 능력에 맞는 task만 cherry-pick | 벤치마크 전체를 집계로 그대로 실행 |
| Hand-written behavior test | "vague 요청에 clarifying question?" 같은 특정 행동 | 막연한 일반 품질("helpfulness") |
| Seed example 생성 | production 데이터 부재(cold start) | 검증 없는 수백 개 합성 예제 양치기 |

판단 휴리스틱: 검증한 손-리뷰 예제 20-50개가 미검증 합성 수백 개를 이긴다 — 여기선 양보다 질이다 [src: agent-evaluation-readiness-checklist]. 그리고 binary pass/fail을 1-5 스케일보다 선호하라. 스케일은 인접 점수 간 주관적 차이를 들이고 통계적 유의성에 더 큰 표본을 요구한다 [src: agent-evaluation-readiness-checklist].

## Failure Modes & Troubleshooting

- **인프라 실패를 추론 실패로 오인.** timeout, malformed API 응답, stale cache가 reasoning failure로 위장한다. Witan Labs 팀은 단일 추출 버그 하나로 벤치마크가 50%→73%로 움직였다고 보고했다 — 에이전트를 탓하기 전에 데이터 파이프라인부터 의심하라 [src: agent-evaluation-readiness-checklist].
- **task failure와 evaluation failure 혼동.** run 상태(complete/error/timeout)를 명시적으로 추적하라. grader가 timeout을 "잘못된 추론"으로 표시하면 신호가 오염된다 [src: agent-evaluation-readiness-checklist].
- **ambiguous task.** 두 전문가가 pass/fail에 합의하지 못하면 task를 다듬어야 한다. 정보 누락·불가능한 제약으로 에이전트가 성공할 수 없는 task는 에이전트가 아니라 task가 깨진 것이다. 모든 task에 reference solution을 넣어 풀 수 있음을 증명하라 [src: agent-evaluation-readiness-checklist].
- **positive만 테스트.** "검색해야 할 때 검색했는가"만 보면 모든 것을 검색하는 에이전트로 최적화된다. 가정을 반증하도록 설계된 negative case를 포함하라 [src: agent-evaluation-readiness-checklist].
- **비결정성 무시.** 모델 출력은 run마다 다르다. 여러 trial을 돌리고, 개선을 선언하기 전 confidence interval을 계산하라. 단일 run 벤치마크는 noisy하다. 제품 요건에 따라 pass@k 또는 pass^k를 고려한다 [src: agent-evaluation-readiness-checklist]. 정확한 repetition/통계 API는 discovery-only다.
- **공유 상태로 trial 오염.** trial 2가 trial 1의 아티팩트를 본다면 결과는 독립이 아니다. coding 에이전트는 fresh container, API 에이전트는 staging/mock, DB 에이전트는 snapshot/restore로 격리하라 [src: agent-evaluation-readiness-checklist].
- **포화된 eval 갈기.** pass rate가 plateau에 닿고 같은 유형의 task를 더해도 새 failure mode가 안 나오면, 더 어려운 task·새 능력·다른 차원으로 진화시켜라 [src: agent-evaluation-readiness-checklist].
- **SDK 테스트를 점수에 섞기.** system prompt passthrough·interrupt config·subagent routing 같은 SDK unit/integration test는 어떤 모델이든 통과하므로 모델 capability 점수에 넣으면 신호가 0이다. 반드시 작성하되 capability eval과 분리하라 [src: how-we-build-evals-for-deep-agents].

## Worked Example

"내가 사는 곳의 현재 시각과 날씨는?"이라는 요청을 trace-level + efficiency로 채점한다고 하자. Deep Agents 팀이 보고한 ideal trajectory는 최소한의 tool call(resolve user → resolve location → fetch time/weather), 독립 호출의 병렬화, 불필요한 중간 turn 없는 최종 답 — 4 steps, 4 tool calls, 약 8초다 [src: how-we-build-evals-for-deep-agents].

같은 task를 풀지만 덜 효율적인 run(6 steps, 5 tool calls, 약 14초, 불필요한 호출 1회, 병렬화 없음)을 채점하면, 보고된 지표는 다음과 같다 [src: how-we-build-evals-for-deep-agents].

| Metric | 계산 | 해석 |
| --- | --- | --- |
| Correctness | 1 | run 성공 |
| Step ratio | 6 / 4 = 1.5 | ideal보다 50% 많은 step; 낮을수록 좋음 |
| Tool call ratio | 5 / 4 = 1.25 | 25% 많은 tool call |
| Latency ratio | 14 / 8 = 1.75 | 75% 느림 |
| Solve rate | 4 / 14 ≈ 0.29 | 초당 기대 step 진행; 높을수록 좋음 |

이 프레이밍의 핵심은 모델 선택 순서다 — 먼저 correctness로 거른다("신경 쓰는 task에서 충분히 정확한 모델은?"), 그 다음 통과한 모델들 사이에서 correctness·latency·cost의 trade-off로 efficiency를 비교한다 [src: how-we-build-evals-for-deep-agents]. 두 run 모두 correct지만 두 번째는 latency·cost를 늘리고 실패 기회를 더 만든다.

이제 dataset 측면. 이 task는 trace-level이므로 expected output(시각·날씨 텍스트)과 state(외부 호출이라 state change는 약함)를 데이터에 담는다. cold start라 production 데이터가 없다면, query 복잡도·지역·edge case 유형 같은 변이 차원을 정의하고 ~20개 입력을 손으로 만들어 기존 에이전트에 돌린 뒤 리뷰·수정해 ground truth로 저장한다 [src: agent-evaluation-readiness-checklist]. 이후엔 dogfooding 에러를 매번 eval로 전환하고, BFCL/Terminal Bench 같은 외부 벤치마크에서 관련 task만 골라 적응시키며, "tool call을 병렬화하는가" 같은 손-작성 테스트를 더해 suite를 키운다 [src: how-we-build-evals-for-deep-agents]. capability suite에서 꾸준히 높은 pass rate에 도달한 task는 regression suite로 승격해 "여전히 되는가"를 지키고, CI/CD quality gate에 묶는다 [src: agent-evaluation-readiness-checklist]. promotion 게이트의 상세 메커니즘은 Part 8의 정본 챕터(CH-NN)를 참조하라.

## 근거 (Sources)
- [src: agent-evaluation-readiness-checklist]
- [src: how-we-build-evals-for-deep-agents]
