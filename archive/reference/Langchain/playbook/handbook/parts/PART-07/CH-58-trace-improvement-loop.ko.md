```json
{
  "id": "HB-58-trace-improvement-loop",
  "title": "trace-centered improvement loop(7단계)",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-07",
  "chapter": "CH-58",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/traces-start-agent-improvement-loop/article.md",
      "url": "https://www.langchain.com/blog/traces-start-agent-improvement-loop",
      "title": "traces-start-agent-improvement-loop",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agent-observability-powers-agent-evaluation/article.md",
      "url": "https://www.langchain.com/blog/agent-observability-powers-agent-evaluation",
      "title": "agent-observability-powers-agent-evaluation",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# trace-centered improvement loop(7단계)

에이전트를 "고치는" 방식은 전통 소프트웨어와 근본적으로 다르다. 전통 소프트웨어에서는 코드가 시스템의 진실 원천이라 읽고 추론하고 테스트할 수 있지만, 에이전트에서는 코드가 "허용된 행동"만 규정할 뿐 실제로 무엇을 했는지는 trace만이 말해준다 [src: traces-start-agent-improvement-loop]. 이 챕터는 trace를 원료로 삼아 에이전트를 체계적으로 개선하는 7단계 루프를 다룬다. 핵심 주장은 단순하다 — 신뢰할 수 있는 에이전트는 개별 trace를 디버깅해서가 아니라, trace를 중심에 둔 닫힌 개선 루프에서 만들어진다 [src: traces-start-agent-improvement-loop].

## 핵심 개념 (Mental Model)

루프의 출발점이자 종착점은 trace다. 한 줄 요약: **trace를 모으고(collect) → 풍부하게 만들고(enrich) → 개선하고(improve) → 반복한다(repeat)** [src: traces-start-agent-improvement-loop]. raw trace는 "무슨 일이 일어났는가"를 말하고, evaluator로 채점되고 reviewer로 주석된 enriched trace는 "그래서 무엇을 해야 하는가"를 말한다 [src: traces-start-agent-improvement-loop]. 루프의 본질은 이 enrichment 레이어를 쌓아 targeted·validated 변경으로 연결하는 것이다.

왜 trace가 원료인가. 전통 소프트웨어는 결정론적이라 같은 입력에 같은 출력을 내고 코드가 진실이지만, 에이전트는 LLM과 tool을 루프로 호출하며 수십~수백 step을 추론한다. 그래서 진실의 원천이 코드에서 trace로 이동한다 [src: agent-observability-powers-agent-evaluation]. 또 하나의 전환은 "프로덕션이 주된 교사가 된다"는 점이다. 모든 자연어 입력이 고유하므로 사용자가 어떻게 요청할지 사전에 예측할 수 없고, 프로덕션 trace가 예상 못한 failure mode를 드러내며 "올바른 행동"이 실제로 무엇인지 알려준다 [src: agent-observability-powers-agent-evaluation]. 즉 프로덕션은 단지 놓친 버그를 잡는 곳이 아니라, 오프라인에서 무엇을 테스트할지 발견하는 곳이다 [src: agent-observability-powers-agent-evaluation].

관찰(observability)의 3가지 primitive가 평가 granularity와 1:1로 매핑된다는 점이 멘탈 모델의 뼈대다. **Run**(단일 실행 step, 한 번의 LLM 호출과 입출력), **Trace**(모든 run과 그 관계를 잇는 한 번의 완전한 실행), **Thread**(여러 trace를 묶는 멀티턴 세션)가 그것이다 [src: agent-observability-powers-agent-evaluation]. 평가는 single-step(run 검증), full-turn(trace 검증), multi-turn(thread 검증)으로 나뉜다 [src: agent-observability-powers-agent-evaluation]. 루프가 복리(compound)로 좋아지는 이유는 매 사이클이 더 나은 데이터를 생성하기 때문이다 — trace가 많아질수록 failure mode 예시가 늘고, 예시가 늘수록 평가가 정밀해지며, 평가가 정밀할수록 반복이 더 신뢰할 만해진다 [src: traces-start-agent-improvement-loop].

## 아키텍처 다이어그램 (mermaid/ascii)

7단계 루프의 정본 도식. 1~3은 pre-production(개발/스테이징), 4는 배포, 5~7은 프로덕션 관찰·enrichment 단계다 [src: traces-start-agent-improvement-loop].

```mermaid
flowchart LR
    S1["1. Build & improve\n(failure 패턴 역추적)"] --> S2["2. Observe & debug\n(staging)"]
    S2 --> S3["3. Offline evals\n(before/after 비교)"]
    S3 --> S4["4. Deploy"]
    S4 --> S5["5. Observe\n(production trace)"]
    S5 --> S6["6. Online evals & Insights\n(자동 채점·클러스터링)"]
    S6 --> S7["7. Annotations\n(human 라벨·교정)"]
    S7 -->|enriched traces| S1

    subgraph PRE["pre-production"]
      S1
      S2
      S3
    end
    subgraph PROD["production"]
      S5
      S6
      S7
    end
```

observability primitive와 평가 granularity의 1:1 매핑 [src: agent-observability-powers-agent-evaluation]:

```
Run    ──(single-step eval)──▶ "이 step에서 옳은 결정을 했나?"  (의사결정 단위 unit test)
Trace  ──(full-turn eval)───▶ "전체 task를 올바로 수행했나?"   (trajectory·final·state)
Thread ──(multi-turn eval)──▶ "대화 전반의 context를 유지했나?" (멀티턴 상태 누적)
```

## 코드 워크스루 (annotated)

아래 의사코드는 7단계 루프 중 "프로덕션 failure → offline 테스트 케이스화 → 검증"의 핵심 흐름을 개념적으로 표현한 것이다. 정확한 SDK 시그니처/클래스/CLI는 공식 docs 캐싱이 필요한 discovery-only 항목임을 명시한다(아래 코드의 함수명은 예시이며 normative API가 아니다).

소스가 제시하는 workflow는 다음 5단계다: 사용자가 잘못된 행동을 보고 → 프로덕션 trace를 찾고 → 실패 지점의 state를 추출하고 → 그 정확한 state로 테스트 케이스를 만들고 → 수정·검증한다 [src: agent-observability-powers-agent-evaluation].

```python
# 1) 프로덕션 trace 수집: 부정 피드백(thumbs-down)·낮은 점수로 필터
bad = list_traces(window="30d", filter="feedback == 'down' or eval_score < threshold")

# 2) failure 패턴 군집화(Insights형): 개별 예시보다 '패턴'이 actionable
clusters = cluster_by_intent(bad)        # 의도/실패유형별 그룹

# 3) single-step 재현: 실패 step 직전의 정확한 state 복원 (run 캡처 필요)
for tr in clusters["wrong_tool_selection"]:
    state = extract_state_before(tr, step=tr.failure_step)
    action = run_one_step(agent_v_next, state)
    assert action.tool == "find_meeting_times"   # 의사결정 단위 assertion

# 4) full-turn 데이터셋화: 실제 입력 + (라벨된) ground truth
dataset = build_offline_dataset(bad, ground_truth=from_annotation_queue(bad))

# 5) before/after 비교 후 통과분만 영구 suite로 승격
report = run_offline_eval(agent_v_next, dataset)   # 회귀 시 여기서 차단
if report.improved and not report.regressed:
    promote_to_permanent_suite(dataset)            # 영구 게이트로 고정
```

위 흐름에서 두 가지가 load-bearing이다. 첫째, single-step 테스트를 재현하려면 실패 step 직전의 "정확한 state"가 필요하며, 이를 얻는 유일한 방법이 상세한 run 캡처다 [src: agent-observability-powers-agent-evaluation]. 둘째, 채점 방법은 평가 대상에 따라 갈린다 — helpfulness·tone·relevance·policy 준수처럼 결정론적 ground truth가 없는 질적 차원은 LLM-as-a-judge로, schema 검증·exact-match·format·business rule·tool 정확성처럼 정답이 명확한 행동은 code-based check로 채점한다(후자가 더 빠르고 싸다) [src: traces-start-agent-improvement-loop]. encode한 모든 failure mode는 test suite에 영구히 남겨, 이미 해결한 문제가 재발하지 않게 하는 게이트로 삼는다 [src: traces-start-agent-improvement-loop].

스토어 OS 정합성 메모: 우리 백엔드의 eval→promotion 메커니즘 정본은 Part 8이며, 본 챕터는 그 입력이 되는 trace 루프의 패턴을 다룬다. 멤버 압축/메모리 정책은 Part 5(정책)와 CH-22(deepagents harness 내부 압축)를 따른다. coding agent의 런타임 메커니즘은 Part 3, 플랫폼 운영은 Part 10을 정본으로 참조한다.

## 결정 표 · Use-When / Avoid-When

평가 granularity 선택 휴리스틱(소스 기반) [src: agent-observability-powers-agent-evaluation]:

| 평가 종류 | primitive | Use-When | Avoid-When |
|---|---|---|---|
| single-step (run) | Run | 프로덕션에서 발견된 알려진 failure mode를 고정 회귀로 박을 때; 채점 자동화가 쉬움 | 에이전트 내부(tool 구성·호출 순서)가 자주 바뀌어 테스트가 금방 outdated 될 때 — 아키텍처가 안정된 뒤 도입 |
| full-turn (trace) | Trace | core workflow 검증; 입력 만들기 쉬움(가장 흔함) | 기대 출력의 프로그램적 검증이 어려울 때 — 실행만 자동화하고 채점은 수동/지연 가능 |
| multi-turn (thread) | Thread | stateful·대화형 상호작용에서 context 누적/유지를 검증할 때 | 입력 시퀀스가 에이전트의 중간 행동에 의존해 깨지기 쉬울 때 — 가장 구현 난이도 높고 드묾 |

평가 시점·채점 방식 결정 [src: traces-start-agent-improvement-loop] [src: agent-observability-powers-agent-evaluation]:

| 상황 | 선택 | 근거 |
|---|---|---|
| 변경을 ship 전에 검증 | offline eval | 큐레이트된 데이터셋 위 controlled experiment; before/after 비교 [src: traces-start-agent-improvement-loop] |
| 라이브 품질 drift·신규 failure 탐지 | online eval(reference-free) | 프로덕션 ingestion 시점에 자동 채점 [src: agent-observability-powers-agent-evaluation] |
| 무엇을 테스트할지 모를 때 탐색 | ad-hoc / Insights | 이미 적재된 대량 trace를 사후 클러스터링 [src: agent-observability-powers-agent-evaluation] |
| 정답이 명확(schema·format·tool correctness) | code-based check | LLM judge보다 빠르고 쌈 [src: traces-start-agent-improvement-loop] |
| 정답이 모호(tone·relevance·policy) | LLM-as-a-judge | trajectory까지 평가; 도메인 nuance는 human으로 보강 [src: traces-start-agent-improvement-loop] |

online vs offline은 대체가 아니라 보완이다 — online은 "무엇이 잘못되는가"를 말하고, offline은 "내 수정이 그걸 실제로 고치는가"를 확인한다 [src: traces-start-agent-improvement-loop].

## Failure Modes & Troubleshooting

- **trace 없이 고치기**: trace 데이터 없는 coding agent는 code-review 관점에선 그럴듯하지만 실제 failure mode를 놓치는 fix를 제안한다 — 실행 trajectory를 못 보기 때문이다 [src: traces-start-agent-improvement-loop]. 대응: 30일 프로덕션 trace를 끌어와 thumbs-down을 격리하고 패턴을 식별한 뒤 변경을 제안하게 한다.
- **스폿체크의 한계**: 개별 run 점검으로는 pattern-level 이해를 얻기 어렵다. 일관된 라벨이 붙은 대규모 실제 데이터가 있어야 "특정 유형 질의를 항상 오해" 같은 패턴이 보인다 [src: traces-start-agent-improvement-loop].
- **거대 trace로 인한 인지 한계**: 200-step·2분짜리 trajectory나 10만 줄 trace는 사람이 파싱하기엔 너무 크다. 전통 trace는 reasoning context를 안 담고 서비스 호출/지연만 담아 "왜 step 23에서 edit_file을 골랐나"에 답하지 못한다 [src: agent-observability-powers-agent-evaluation]. 대응: AI-assisted 분석으로 successful vs failed를 비교해 패턴을 뽑는다(예: 같은 파일에 read_file 반복 호출을 발견해 prompt 한 줄 수정으로 해결) [src: agent-observability-powers-agent-evaluation].
- **멀티턴 context 오염**: 11턴에서 갑자기 실패할 때, 11턴 trace만 보면 합리적으로 보인다. thread 전체를 봐야 6턴에서 메모리에 잘못된 가정을 기록해 누적된 것을 발견한다 [src: agent-observability-powers-agent-evaluation]. 대응: thread 단위로 검사하고, 멀티턴 테스트는 매 턴 출력을 조건부로 확인해 이탈 시 조기 실패시켜 "on rails"로 유지한다 [src: agent-observability-powers-agent-evaluation].
- **single-step 테스트의 노후화**: tool 구성·호출 순서가 자주 바뀌면 run-level 테스트가 빠르게 outdated 된다 — 아키텍처가 안정된 뒤 작성한다 [src: agent-observability-powers-agent-evaluation].
- **자동화가 못 잡는 도메인 오류**: 그럴듯하지만 부정확한 판례를 인용하는 법률 에이전트, 기술적으로 맞지만 임상적으로 부적절한 의료 안내는 LLM judge를 통과해버린다. 도메인 전문가 reviewer가 필요하다 [src: traces-start-agent-improvement-loop].

## Worked Example

상황: 캘린더 스케줄링 에이전트가 가용 시간을 확인하기 전에 곧장 회의를 잡는 사례가 프로덕션에서 보고된다.

1. **Observe(5)**: 프로덕션 trace에서 thumbs-down·낮은 점수를 필터해 해당 사례군을 모은다 [src: traces-start-agent-improvement-loop].
2. **Online evals & Insights(6)**: Insights형 클러스터링으로 "wrong tool selection" 패턴을 의도별로 묶어 빈도를 본다 [src: traces-start-agent-improvement-loop].
3. **Annotations(7)**: reviewer가 올바른 trajectory(먼저 `find_meeting_times`)와 ground truth 최종 출력을 라벨링한다. 이 라벨은 online judge 보정과 offline 데이터셋 양쪽에 쓰인다 [src: traces-start-agent-improvement-loop].
4. **Build & improve(1)**: trace가 "이 클래스 질의에서 잘못된 tool 선택"임을 보여주므로, tool description을 갱신하거나 routing 로직을 추가한다 — 가설이 아니라 관찰된 행동에 근거한 변경이다 [src: traces-start-agent-improvement-loop].
5. **Observe & debug(2)** + **Offline evals(3)**: staging에서 의도대로 동작하는지 trace로 확인한 뒤, single-step 테스트를 만든다 — 대화 이력="내일 오전에 Harrison과 회의 잡아줘", tools=[`find_meeting_times`, `schedule_meeting`, `send_email`]로 한 step 실행해 `find_meeting_times`를 골랐는지 assert한다 [src: agent-observability-powers-agent-evaluation]. 이어 프로덕션 입력 기반 데이터셋으로 before/after를 비교한다.
6. **Promote & Deploy(4)**: 점수가 개선되고 회귀가 없으면 이 데이터셋을 영구 suite에 추가하고 배포한다. 다음 사이클은 더 높은 baseline에서 시작한다 [src: traces-start-agent-improvement-loop].

보고된 결과(reported)로만 인용: LangSmith Skills를 장착했을 때 어떤 eval set에서 Claude Code 성능이 17%→92%로 올랐다고 보고되었다 [src: traces-start-agent-improvement-loop]. 또한 실무에서 에이전트 테스트 suite의 약 절반이 single-step 테스트를 쓴다고 보고된다 [src: agent-observability-powers-agent-evaluation]. 이는 벤더 보고 수치이며 우리 환경의 보장치가 아니다.

## 근거 (Sources)
- [src: traces-start-agent-improvement-loop]
- [src: agent-observability-powers-agent-evaluation]
