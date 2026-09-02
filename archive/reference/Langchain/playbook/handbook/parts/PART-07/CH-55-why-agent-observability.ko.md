```json
{
  "id": "HB-55-why-agent-observability",
  "title": "왜 agent observability는 다른가(비결정성·prompt sensitivity·무한 입력)",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-07",
  "chapter": "CH-55",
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
      "local_path": "reference/Langchain/articles/from-traces-to-insights-understanding-agent-behavior-at-scale/article.md",
      "url": "https://www.langchain.com/blog/from-traces-to-insights-understanding-agent-behavior-at-scale",
      "title": "from-traces-to-insights-understanding-agent-behavior-at-scale",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/production-monitoring/article.md",
      "url": "https://www.langchain.com/blog/production-monitoring",
      "title": "production-monitoring",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 왜 agent observability는 다른가(비결정성·prompt sensitivity·무한 입력)

전통적인 소프트웨어에서 무언가 잘못되면 할 일이 정해져 있다. 에러 로그를 보고, 스택 트레이스를 따라가, 실패한 코드 라인을 찾는다. 그러나 에이전트가 2분에 걸쳐 200스텝을 밟다가 어디선가 실수를 했다면, 그것은 다른 종류의 에러다. 스택 트레이스가 없다 — 실패한 "코드"가 없기 때문이다. 실패한 것은 에이전트의 **추론(reasoning)** 이다 [src: agent-observability-powers-agent-evaluation]. 이 챕터는 왜 agent observability가 software observability와 근본적으로 다른지를 세 축(비결정성·prompt sensitivity·무한 입력)으로 정리하고, 그 차이가 관측 primitive(run/trace/thread)와 운영 루프를 어떻게 바꾸는지를 설명한다. (durable execution/checkpoint 정본은 CH-11, streaming은 CH-12, eval 메커니즘은 Part 8을 참조하라. 본 챕터는 "왜 다른가"의 mental model에 집중한다.)

## 핵심 개념 (Mental Model)

전통 소프트웨어는 결정론적(deterministic)이었다. 같은 입력에 같은 출력이 나오고, 로직은 코드에 박제되어 있어 코드를 읽으면 시스템 동작을 정확히 알 수 있었다. 에이전트는 이 두 전제 — **결정성**과 **진실의 원천으로서의 코드** — 를 모두 깬다 [src: agent-observability-powers-agent-evaluation].

진실의 원천(source of truth)이 코드에서 trace로 이동한다는 점이 출발점이다. 여전히 어떤 tool이 존재하고 어떤 데이터가 있는지를 코드로 정의하고, prompt와 tool description으로 동작을 유도하지만, LLM이 그 지시를 어떻게 해석할지는 실제로 돌려보기 전까지 알 수 없다. 그래서 "에이전트가 실제로 무엇을 했는가"를 보여주는 trace가 새로운 진실의 원천이 된다 [src: agent-observability-powers-agent-evaluation].

에이전트가 예측 불가능한 이유는 세 가지로 정리된다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]:

- **비결정성(non-determinism)**: 같은 입력이라도 LLM 호출마다 다른 결과가 나올 수 있다. 수백 번의 호출을 연쇄하면, 같은 입력이 매우 다른 경로(path)를 낳을 가능성이 높다.
- **prompt sensitivity**: 소프트웨어는 입력의 작은 변화에 견고하지만, LLM은 prompt 공간의 작은 변화가 출력의 큰 변화를 만든다.
- **무한 입력 공간(unbounded input space)**: 소프트웨어는 UI로 입력을 구조화해 입력 공간이 자연히 경계 지어지지만, 에이전트는 자연어를 받아들이므로 사용자가 무엇이든 입력할 수 있다.

이 세 가지가 합쳐지면 결론은 하나다. **production에 들어가기 전까지는 에이전트가 무엇을 할지, 사용자가 어떻게 쓸지 예측할 수 없다** [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 그래서 production은 "놓친 버그를 잡는 곳"이 아니라 "무엇을 테스트해야 할지를 발견하는 곳"이 된다 [src: agent-observability-powers-agent-evaluation].

관측의 단위도 바뀐다. 전통 APM은 latency, 트래픽, error, saturation 같은 시스템 메트릭에 집중하고 HTTP 요청·DB 쿼리를 추적한다. agent observability는 그 주변 메트릭이 아니라 **입력과 출력 그 자체** — 자연어 대화 — 를 관측해야 한다. 전통 웹 요청은 "POST /api/checkout 200 OK 342ms"로 요약되지만, 에이전트 상호작용은 수십 스텝짜리 자연어 대화이며 "잘 됐는가"는 status code로 답할 수 없다 [src: production-monitoring].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    subgraph SW["전통 소프트웨어"]
        A1["고정 입력 (UI/form)"] --> A2["결정론적 코드 경로"]
        A2 --> A3["로그 + 스택 트레이스"]
        A3 --> A4["실패한 코드 라인 수정"]
    end

    subgraph AG["에이전트"]
        B1["무한 자연어 입력"] --> B2["LLM+tool 루프\n(비결정 · prompt-sensitive)"]
        B2 --> B3["Run / Trace / Thread\n= 추론 기록"]
        B3 --> B4["어디서 추론이\n어긋났는가?"]
    end
```

관측 primitive는 세 계층으로 쌓인다. 이것이 evaluation 단위와 1:1로 대응한다 [src: agent-observability-powers-agent-evaluation].

```
Thread  ── 멀티턴 대화 세션 (여러 trace를 시간순으로 묶음)
  └─ Trace ── 한 번의 완전한 에이전트 실행 (모든 run + 중첩 구조)
        └─ Run ── 단일 실행 스텝 (LLM 1회 호출의 input/output)

대응되는 evaluation:
  Run   → single-step  (이 스텝의 결정이 옳았나?)
  Trace → full-turn    (전체 task를 옳게 수행했나?)
  Thread→ multi-turn   (턴을 가로질러 context를 유지했나?)
```

## 코드 워크스루 (annotated)

아래는 production trace가 어떻게 offline 테스트 케이스로 전환되는지를 보여주는 의사코드다. 핵심은 "실패 지점의 정확한 state를 추출해 재현 가능한 단일-스텝 테스트로 굳힌다"는 흐름이다. 이 워크플로(사용자 보고 → trace 발견 → 실패 지점 state 추출 → 테스트 케이스 생성 → 수정·검증)는 소스에 기술된 패턴이다 [src: agent-observability-powers-agent-evaluation].

```python
# 의사코드 — 정확한 클래스/시그니처는 공식 docs 캐싱 필요(discovery-only)
def trace_to_test_case(trace_id):
    trace = observability.get_trace(trace_id)        # 전체 trajectory 로드
    bad_run = trace.find_run_where(lambda r: r.went_wrong())  # 어긋난 스텝 식별
    # 실패 직전의 '정확한 state'가 핵심: run 캡처만이 이를 제공한다
    state = {
        "conversation_history": bad_run.input.messages,
        "available_tools": bad_run.input.tools,
        "current_task": bad_run.input.task,
    }
    expected = {"tool": "find_meeting_times"}          # 단언할 올바른 결정
    return SingleStepTest(setup=state, assert_decision=expected)
```

위 코드에서 `bad_run`의 입력 state를 그대로 보존해야 하는 이유는, single-step 테스트가 흔히 production에서 실제로 에러난 케이스에서 나오며 그것을 재현하려면 그 스텝 직전의 정확한 에이전트 state가 필요하기 때문이다 — 상세한 run 캡처만이 이를 제공한다 [src: agent-observability-powers-agent-evaluation].

production 쪽에서는 같은 trace 위에 online evaluator를 얹는다. 아래는 reference-free 평가가 ingestion 시점에 돌아가는 형태다. 이 패턴(전 트래픽 또는 10~20% 샘플, reference-free, ingestion 시점 실행)은 소스에 기술되어 있다 [src: production-monitoring].

```python
# 의사코드 — online evaluation은 reference-free여야 한다
def on_trace_ingested(trace):
    if sample(rate=0.15):                 # 비용 절감 위해 10~20% 샘플 권장
        score = llm_as_judge(trace.output)        # 정답 없이 품질 점수
        flag = safety_check(trace.output)         # PII/정책 위반 탐지
        if score < THRESHOLD or flag:
            alert_and_route_to_annotation(trace)  # 사람 리뷰 큐로 라우팅
```

online evaluator는 정답(ground truth)이 없는 production 데이터 위에서 돌기 때문에 정의상 reference-free여야 하며, 보통 production 데이터의 ingestion 시점에 실행된다 [src: agent-observability-powers-agent-evaluation]. LLM-as-judge는 사람보다 훨씬 큰 규모로 자연어를 평가할 수 있지만 latency·cost·정확도·평가 drift라는 비용을 동반하므로, 샘플링과 주기적 사람 리뷰를 결합하는 것이 권장된다 [src: production-monitoring].

## 결정 표 · Use-When / Avoid-When

| 관측/평가 단위 | Use-When | Avoid-When | 근거 |
|---|---|---|---|
| **Run (single-step)** | 알려진 실패 모드를 단일 결정 지점에서 회귀 방지. 채점 자동화가 쉬움(어떤 tool을 불렀는지 체크) | tool 구성/순서를 자주 바꾸는 초기 단계 — 빨리 stale해짐. 아키텍처가 안정된 뒤 도입 | [src: agent-observability-powers-agent-evaluation] |
| **Trace (full-turn)** | 핵심 워크플로 end-to-end 검증. 입력 만들기가 가장 쉬움 | open-ended task라 기대 출력을 프로그램으로 검증하기 어려울 때(채점만 수동화 단계 둘 수 있음) | [src: agent-observability-powers-agent-evaluation] |
| **Thread (multi-turn)** | stateful 상호작용, context 누적/오염이 여러 턴에 걸쳐 드러날 때 | 자동 채점이 어렵고 입력 시퀀스가 중간 동작에 의존 — 가장 드물게 쓰임 | [src: agent-observability-powers-agent-evaluation] |
| **Offline eval** | 커밋/배포 전 회귀 차단. 데이터셋+(선택) ground truth 보유 시 | production에서만 드러나는 미지의 실패를 잡으려 할 때(필요조건이나 충분조건 아님) | [src: agent-observability-powers-agent-evaluation] |
| **Online eval** | 배포 동작이 production에서도 유지되는지 실시간 검증, 품질 degradation 알림 | 동기 사용자 응답 경로에 수초 latency가 허용되지 않을 때(비동기 배치로) | [src: production-monitoring] |
| **Insights/클러스터링** | "사용자가 실제로 어떻게 쓰나", "어떤 실패 패턴이 있나" 같은 탐색적 질문 | 무엇을 찾을지 이미 아는 경우 — 그때는 online eval로 충분 | [src: from-traces-to-insights-understanding-agent-behavior-at-scale] |
| **Annotation queue** | 새 실패 모드 이해, evaluator 학습 데이터 구축, SME 도메인 피드백 | 포괄적 전수 리뷰를 노릴 때 — 리뷰어 시간·개선 사이클 latency 비용 | [src: production-monitoring] |
| **전통 APM(Datadog 등)** | latency·error rate 같은 기본 시스템 메트릭 | 자연어 payload 저장·시맨틱 검색, 대화 thread 데이터모델, 개발 루프 연결이 필요할 때 | [src: production-monitoring] |

## Failure Modes & Troubleshooting

- **200스텝 trace를 사람이 읽으려 함** — trace는 거대하다. 복잡·장시간 에이전트의 trace는 수백 MB에 이를 수 있고, 전통 trace는 추론 context를 담지 않고 어떤 서비스가 호출됐고 얼마나 걸렸는지만 담는다. 처방: 단일 trace를 손으로 파싱하지 말고 AI 보조 분석/클러스터링으로 패턴을 먼저 좁혀라 [src: agent-observability-powers-agent-evaluation].
- **턴 11의 trace만 보고 원인을 찾으려 함** — 턴 11은 합리적인 tool 호출처럼 보일 수 있다. 실제 원인은 턴 6에서 메모리에 잘못된 가정을 저장했고 그 오염이 누적된 것이다. 처방: thread 전체를 펼쳐 context 진화를 추적하라 [src: agent-observability-powers-agent-evaluation].
- **multi-turn 테스트가 레일에서 이탈** — 턴 1에서 에이전트가 기대 경로를 벗어나면 하드코딩된 턴 2 입력이 무의미해진다. 처방: 각 턴 출력 뒤 conditional logic으로 검사하고, 벗어나면 early-fail [src: agent-observability-powers-agent-evaluation].
- **product analytics만으로 "왜"를 답하려 함** — 메트릭(latency, error, feedback)은 "무엇이 변했나"는 말해주지만 "왜"는 말해주지 못한다. 처방: 메트릭으로 이상을 탐지하되, 원인은 비정형 대화(trace) 분석으로 파고들어라 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].
- **online eval로 미지의 패턴을 잡으려 함** — online eval은 무엇을 찾을지 미리 알아야 한다. 아직 발견 못 한 패턴엔 evaluator를 쓸 수 없다. 처방: 탐색적 클러스터링으로 패턴을 먼저 발견한 뒤 evaluator로 굳혀라 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].
- **off-the-shelf LLM judge를 그대로 신뢰** — 기성 evaluator는 당신의 "good"을 반영하지 못할 수 있고, 사람 판단과의 합치를 보장하기 어렵다. 처방: 사람 라벨에 맞춰 custom evaluator를 보정한 뒤에야 대규모로 신뢰하라(reported: Align Evals 류 보정 도구). 사람 리뷰는 시간당 50~100 trace가 한계이므로, 하루 1,000 요청이면 전수 리뷰는 매일 10~20시간이 든다 — 샘플링이 불가피하다 [src: production-monitoring].
- **PII/민감정보 캡처 문제** — 완전한 prompt-response 쌍을 잡으면서 privacy·compliance를 지키는 것은 미해결 난제로 남아 있다. trace redaction은 본 핸드북 cross-cutting 정책(PII/trace redaction)으로 강제되어야 하며, 정확한 마스킹 시그니처는 공식 docs 캐싱 필요(discovery-only) [src: production-monitoring].

## Worked Example

매장 운영 에이전트(예: 환불 처리 보조)를 production에 올렸다고 하자. 전통 소프트웨어라면 사용자는 "Order History → 주문 클릭 → Request Refund → 폼 작성"의 고정 경로를 밟는다. 에이전트에서는 같은 의도가 "환불해줘", "지난주 산 신발 환불 가능?", "order #12345 refund please"처럼 무한히 변형된다 [src: production-monitoring].

1. **production 관측**: 모든 상호작용을 complete prompt-response pair + multi-turn context + trajectory(중간 스텝)로 캡처한다. status code로는 "잘 됐는가"를 답할 수 없으므로 대화 자체를 관측 대상으로 둔다 [src: production-monitoring].
2. **탐색적 발견**: 매일 수천 trace가 쌓이면 수동 리뷰가 불가능하다. 클러스터링으로 "사용자가 실제로 무엇에 쓰나 / 어디서 실패하나"를 자동 발견한다. 예컨대 "thumbs down 받은 run"만 필터링해 그 안의 패턴을 군집화하면, 정량 신호(부정 피드백)와 정성 분석(패턴)을 결합할 수 있다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].
3. **원인 진단**: 한 클러스터가 "비효율 경로"를 보였다고 하자. 150스텝 trace를 손으로 읽는 대신 AI 보조 분석으로 "같은 파일에 `read_file`을 반복 호출하며 context에 저장하지 않는다"를 짚어냈고, 처방은 단순한 prompt 조정이었다 — 수동이면 몇 시간 걸렸을 일이다 [src: agent-observability-powers-agent-evaluation].
4. **테스트로 굳히기**: 실패한 production trace에서 실패 지점 state를 추출해 single-step 테스트로 만든다("availability 먼저 확인 후 schedule" 같은 결정 단언). 이렇게 offline 테스트 스위트가 엔지니어링된 시나리오가 아니라 실제 데이터로부터 자라난다 [src: agent-observability-powers-agent-evaluation].
5. **루프 닫기**: production trace → annotation queue(사람 라벨) → dataset → experiment(수정 검증) → online eval(production에서 재검증) → 재배포. 이 연결 고리가 끊기지 않게 하는 것이 관측 플랫폼이 개발 루프에 깊게 결합돼야 하는 이유다 [src: production-monitoring].

이 루프에서 화면 뒤 핵심 명제는 변하지 않는다. **offline eval은 필요조건이지 충분조건이 아니다.** 사용자가 에이전트를 쓰는 모든 방식을 미리 예측할 수 없으므로 production에서의 평가가 본질적으로 중요하다 [src: agent-observability-powers-agent-evaluation]. 그리고 이 관측은 SRE/DevOps만의 것이 아니라 AI/ML 엔지니어·PM·SME·데이터 사이언티스트가 함께 보는 cross-functional 작업이 된다 [src: production-monitoring].

## 근거 (Sources)
- [src: agent-observability-powers-agent-evaluation]
- [src: from-traces-to-insights-understanding-agent-behavior-at-scale]
- [src: production-monitoring]
