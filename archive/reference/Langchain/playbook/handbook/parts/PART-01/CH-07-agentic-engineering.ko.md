```json
{
  "id": "HB-07-agentic-engineering",
  "title": "Agentic Engineering 마인드셋: trace가 앱을 문서화한다",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-01",
  "chapter": "CH-07",
  "topic_tags": [
    "loop_engineering",
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md",
      "url": "https://www.langchain.com/blog/on-agent-frameworks-and-agent-observability",
      "title": "on-agent-frameworks-and-agent-observability",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md",
      "url": "https://www.langchain.com/blog/agentic-engineering-redefining-software-engineering",
      "title": "agentic-engineering-redefining-software-engineering",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-18T23:51:51.516351+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Agentic Engineering 마인드셋: trace가 앱을 문서화한다

전통적인 소프트웨어에서는 코드가 곧 동작의 명세다. 코드를 읽으면 입력에 대한 출력을 예측할 수 있다. 그러나 에이전트(agent)는 모델을 *둘러싼* 시스템이고, 모델은 비결정적이다. 그래서 무엇을 빌드했는지가 무엇이 일어나는지를 더 이상 설명하지 못한다. 이 챕터는 그 간극을 메우는 사고 전환을 다룬다: 동작의 1차 진실(source of truth)이 코드에서 **trace**로 이동한다. "AI에서는 trace가 앱을 문서화한다(In AI, the traces document the app)"는 명제[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md]를 멘탈 모델 → 다이어그램 → 코드 → 결정 표 → failure mode → worked example 순으로 구현 감각이 잡히도록 풀어낸다. 구체적 관측 도구(LangSmith UI, OTEL 계측 세부)는 후속 Part에서 다룬다.

## 핵심 개념 (Mental Model)

세 가지 사실에서 출발한다.

1. **에이전트는 모델이 아니라 모델을 둘러싼 시스템이다.** 모델이 좋아질 때마다 "여전히 프레임워크가 필요한가"라는 질문이 돌아오지만, 에이전트는 모델 *주위*의 시스템이므로 사라지지 않고 함께 진화한다[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md]. 따라서 "동작"은 모델 한 번의 호출이 아니라 시스템 전체의 실행 경로로 정의된다.

2. **비결정성 때문에 코드가 명세 역할을 못 한다.** 에이전트는 비결정적 시스템이라 출시(ship)하기 전에는 어떤 입력·출력이 나올지 알 수 없다. 그래서 디버깅·테스팅·모니터링이 빌드 과정 *그 자체*의 일부가 된다[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md].

3. **그래서 trace가 1차 문서가 된다.** 프레임워크가 무엇이든 trace는 에이전트 동작을 이해하는 데 결정적이며, 디버깅·모니터링·eval의 토대다. 앱 로직은 코드가 아니라 trace에 기록된다[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md].

여기서 "빌드와 테스트가 수렴한다(building and testing converge)"는 결론이 나온다[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md]. 전통 소프트웨어에서 빌드(코드 작성)와 검증(테스트)은 분리된 단계였다. agentic engineering에서는 빌드의 첫 걸음을 떼는 순간(에이전트를 띄우는 순간)부터 trace를 읽어 동작을 이해해야 하므로, 두 활동이 하나의 루프로 합쳐진다.

이 마인드셋은 조직 규모로 확장되면 **agentic engineering**이라는 분과로 재정의된다. Cisco 팀의 사례 연구는 에이전트를 고립된 도구가 아니라 실제 팀을 닮은 협력 주체로 본다. 핵심 통찰은 "가장 큰 단계적 변화는 더 나은 도구만으로 오지 않는다. 실제 팀을 모방하는 시스템에서 온다(The biggest step change doesn't come from better tools alone. It comes from systems that mirror real-world teams)"이다[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md]. 이때 질문 자체가 *"어떻게 코드를 더 빨리 쓰나"*에서 *"어떻게 소프트웨어를 시스템 안에서 더 빠르고 안전하게 흘려보내나"*로 바뀐다[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md].

이 두 축 — 개인 개발자의 trace-우선 디버깅 루프와, 조직의 multi-agent 협력 — 을 잇는 끈이 바로 **observability**다. 관측은 부가 기능이 아니라 일급 관심사(first-class concern)다[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md].

## 아키텍처 다이어그램 (mermaid/ascii)

### 1) 전통 SWE vs agentic engineering: 진실의 위치 이동

```
전통 소프트웨어                          Agentic Engineering
────────────────                        ─────────────────────
코드 = 명세(진실)                        코드 = 골격 / 프롬프트 / 도구 배선
   │                                        │  (무엇을 시도할지 정의)
   ▼ (결정적)                                ▼  비결정적 실행
출력 예측 가능                            모델 호출 + 도구 호출 루프
   │                                        │
테스트로 사후 검증                         TRACE = 실제로 무슨 일이 일어났는가
                                            │  (동작의 1차 문서)
                                            ▼
                                   디버깅 · 모니터링 · eval  ← 빌드와 수렴
```

[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md]

### 2) 프레임워크 세대와 observability의 직교 관계

프레임워크는 진화하지만(chaining → orchestration → harness), observability는 어떤 선택과도 직교한다. LangSmith가 langchain/langgraph를 쓰든, 다른 프레임워크를 쓰든, 아무 프레임워크도 안 쓰든 동작하는 이유다[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md].

```mermaid
graph LR
  subgraph build["빌드 방식 (선택 가능, 진화함)"]
    A[chaining<br/>langchain]
    B[orchestration+runtime<br/>langgraph]
    C[harness<br/>deepagents]
    D[no framework /<br/>타 프레임워크]
  end
  subgraph obs["Observability (방식 무관)"]
    T[(Traces)]
  end
  A --> T
  B --> T
  C --> T
  D --> T
  T --> X[디버깅]
  T --> Y[모니터링]
  T --> Z[eval]
```

[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md]

### 3) 조직 규모: worker/leader와 글로벌 trace

```
        engineer intent (IDE / CLI / GitHub·Jira trigger)
                         │
                         ▼
               ┌──────────────────┐
               │   Leader Agent   │  조정·거버넌스·공유역량
               │  - 공유 prompt/wf │
               │  - tool gateway   │
               │  - long-term mem  │
               │  - GLOBAL OBSERV. │◄── 글로벌 trace = 누가/무엇을/언제/왜
               └─────────┬────────┘
            ┌────────────┼────────────┐
            ▼            ▼            ▼
       Worker Agent  Worker Agent  Worker Agent   (swarm, 느슨 결합)
            │  4단계: Intent→Plan→Execute&Track→Validate
            ▼
       각 단계가 trace/checkpoint로 기록 → 감사·재사용
```

[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md]

## 코드 워크스루 (annotated)

원문 두 소스는 구체적 코드 스니펫을 제공하지 않는다. 따라서 아래는 소스에 서술된 **패턴을 드러내는 의사코드(pseudocode)**다. 정확한 클래스·함수 시그니처(예: LangGraph 그래프 빌더 API, LangSmith 클라이언트 시그니처)는 이 소스에 없으므로 **정확한 시그니처는 공식 docs 캐싱 필요(discovery-only)**로 명시 플래그한다.

### A) trace-우선 디버깅 루프 (개인 개발자)

```python
# 의사코드 — "build와 test가 수렴"하는 루프.
# 핵심: 출력이 비결정적이므로, 코드를 읽는 대신 trace를 읽어 동작을 이해한다.
# [src: on-agent-frameworks-and-agent-observability/article.md]

def agentic_dev_loop(agent, task):
    while True:
        # 1) BUILD: 무엇을 시도할지(프롬프트/도구/배선)만 정의한다.
        #    이 코드는 "명세"가 아니다 — 의도일 뿐이다.
        run = agent.invoke(task)            # 비결정적 실행

        # 2) OBSERVE: 동작의 1차 문서 = trace.
        #    프레임워크 사용 여부와 무관하게 trace가 진실이다.
        trace = read_trace(run)             # 정확한 API는 docs 캐싱 필요(discovery-only)

        # 3) DEBUG: "왜/어떻게 실패했나"를 코드가 아니라 trace에서 찾는다.
        if not trace.succeeded:
            cause = inspect(trace)          # 어떤 도구 호출/모델 출력이 어긋났는가
            agent = revise(agent, cause)    # 프롬프트·도구·가드 수정
            continue

        # 4) 통과해도 trace는 모니터링/eval의 입력으로 남는다.
        record_for_eval(trace)
        return run
```

주석 포인트: 루프의 무게중심이 1번(build)이 아니라 2~3번(observe/debug)에 있다. 비결정성 때문에 "출시 전에는 입력·출력을 알 수 없다"는 제약이, 디버깅·테스팅·모니터링을 빌드의 일부로 끌어들인다[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md].

### B) worker agent의 4단계 진행 (조직 규모)

```python
# 의사코드 — worker agent의 "logical four-stage progression".
# 대부분의 agentic workflow에 적용되는 골격.
# [src: agentic-engineering-redefining-software-engineering/article.md]

def worker_agent(intent):
    # 1) Intent Analysis: 자연어 의도 → 컨텍스트 수집(MCP tools 경유)
    context = analyze_intent(intent)              # orchestration: LangGraph

    # 2) Planning & Notification: 구조화된 다단계 plan 생성 후 사람에게 알림
    plan = make_plan(context)                     # Step 1..N
    notify(plan, channel="Slack/Teams/Webex")

    # 3) Execution & Tracking: 한 단계씩 실행, 상태를 checkpoint
    state = init_checkpoint()
    for step in plan.steps:
        result = execute(step)                    # coding agent 협업 가능
        state = checkpoint(state, step, result)   # 정확한 checkpoint API는 docs 캐싱 필요

    # 4) Validation & Closure: 실행 결과가 checkpoint된 상태와 일치하는지 검증
    if validate(plan, state):                     # "loop를 닫는다"
        notify("done", channel)
        save_long_term(state)                     # long-term memory
```

주석 포인트: 4단계 전체가 trace/checkpoint로 남아 "누가 무엇을 언제 왜 결정했는가(who decided what, when, and why)"라는 감사 추적(audit trail)을 제공한다[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md]. 즉 trace는 디버깅 데이터일 뿐 아니라 **거버넌스 산출물**이기도 하다.

## 결정 표 · Use-When / Avoid-When

### 빌드 방식 선택 (프레임워크 세대)

| 패턴 | 정체성 | Use-When | Avoid-When |
|---|---|---|---|
| chaining (langchain) | best practice를 인코딩, boilerplate 축소, 표준화 | LLM을 데이터/API에 빠르게 연결, 팀 전반 가독성·표준 필요[src] | 단순 단발 LLM 요청 — 프레임워크가 과하다[src] |
| orchestration+runtime (langgraph) | 더 저수준·유연, durability·statefulness 런타임 | human-agent / agent-agent 협업, 장기 실행·제어 필요[src] | 상태·내구성이 불필요한 짧은 작업 |
| harness (deepagents) | batteries-included, 더 많은 결정을 LLM에 위임 | 장기 horizon planning, tool-loop, filesystem offload, subagent[src] | reasoning 위임이 위험한, 강한 결정성이 요구되는 경로 |

[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md] — 위 표의 모든 행.

### Observability / trace-우선 마인드셋

| 항목 | Use-When | Avoid-When |
|---|---|---|
| trace를 1차 문서로 취급 | 비결정 시스템 전반 — 항상[src] | (없음) 단, 단순 결정적 LLM 호출이면 무게가 가볍다 |
| 프레임워크-독립 observability | 빌드 방식을 바꿀 수 있거나, 혼합 스택일 때[src] | 단일·고정 스택이라도 손해는 없다(직교) |
| OTEL 기반 수집 | OTEL spec을 emit하는 무엇이든 통합 필요[src] | — |

[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md]

### 조직 구조 (worker vs leader)

| 역할 | 책임 | Use-When |
|---|---|---|
| Worker Agent | 자율 실행: intent 해석→plan→실행→검증, 결과 보고 | IC(개인 기여자)에 해당하는 경계 안 작업[src] |
| Leader Agent | 조정·거버넌스: 공유 prompt/wf, tool gateway, long-term memory, **global observability**, orchestration | 다수 worker의 협력·표준화·가시성 필요[src] |

[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md] — "execution과 coordination을 분리하면 edge의 자율성은 유지하면서 scale에서 일관성을 지킨다."

## Failure Modes & Troubleshooting

| Failure Mode | 증상 | 근본 원인 | 대응 |
|---|---|---|---|
| 코드를 명세처럼 읽음 | "코드는 맞는데 동작이 다르다" | 비결정 시스템에서 코드≠동작[src] | trace를 진실로 삼아 실제 실행 경로를 확인 |
| trace 없는 디버깅 | 추측·재현 불가, 원인 미상 | 동작이 trace에만 기록됨[src] | trace 우선 — 빌드 초기부터 관측을 켠다 |
| 프레임워크 잠금 우려로 관측 미도입 | 스택 교체 시 관측 단절 | observability를 프레임워크에 종속시킴 | 프레임워크-독립·OTEL 기반 관측 채택[src] |
| 단순 호출에 과한 프레임워크 | 불필요한 복잡성 | "모든 것에 프레임워크"가정 | 단순 LLM 요청이면 프레임워크 생략[src] |
| autonomy 위임 후 결정성 기대 | 산발적 권한 외 행동 | harness는 결정을 LLM에 위임[src] | 권한 경계·validation 단계로 게이트(4단계의 Validation) |
| 사람 PR 리뷰가 병목 | 자동화했는데 처리량 정체 | HITL 리뷰 단계 | reported: PR 리뷰가 병목이 됨 — 리뷰 단계 자체를 설계 대상으로[src] |
| 멀티에이전트 협력 부재 | 도구는 빨라졌는데 변화가 미미 | "도구만으로는 부족, 팀 모방이 핵심"[src] | worker/leader로 협력 구조화, 글로벌 trace로 가시성 |

[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md], [src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md]

진단 원칙(본 레포 작업 원칙과 정합): 실패는 추측이 아니라 trace/로그로 진단한다. 이는 "앱 버그를 테스트로 가리지 않는다"는 규율과 같은 뿌리다. 권한·격리·결정성은 프롬프트가 아니라 코드/검증 단계로 강제한다 — 위 표의 "autonomy 위임" 행과 직결된다.

## Worked Example

상황: 자영업 운영 OS의 worker agent가 "특정 매장 매출 이상치 원인 분석"이라는 cross-team 디버깅 의도를 받는다. trace-우선 마인드셋으로 끝까지 따라가 보자.

1. **Intent Analysis.** 엔지니어가 IDE에 자연어 의도를 입력하면 worker agent로 전달되고, agent는 MCP tools로 소스 레포·이슈 트래커·로그 등 systems of record에서 컨텍스트를 모은다[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md].

2. **Planning & Notification.** agent가 Step 1..N의 구조화된 plan을 생성하고, 그 plan을 Slack/Teams/Webex로 엔지니어에게 알린다[src]. 이 알림 자체가 "무엇을 할 것인지"의 가시성을 준다.

3. **Execution & Tracking.** plan을 한 단계씩, 필요하면 IDE의 AI coding agent와 협업하며 실행한다. 각 단계의 실행 상태는 checkpoint된다[src]. 여기서 우리가 사후에 읽는 것은 코드가 아니라 **이 trace/checkpoint 시퀀스**다 — 어떤 도구가 무엇을 반환했고, 모델이 어떤 결정을 내렸는지가 1차 문서다[src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md].

4. **Validation & Closure.** 실행이 끝나면 worker agent가 "실행된 plan"이 메모리에 checkpoint된 "실행 상태"와 일치하는지 검증해 루프를 닫고, 결과를 알림으로 전하며 long-term state로 저장한다[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md].

**무엇이 일어났는가 vs 무엇을 빌드했는가.** 만약 분석이 틀렸다면, 우리는 worker agent의 파이썬 코드를 노려보지 않는다. 대신 trace로 가서 — 2단계 plan의 어느 step이, 어떤 도구 호출 결과를 잘못 해석했는지 — 실제 실행 경로를 짚는다. 그게 trace가 앱을 문서화한다는 말의 실전 의미다.

**reported 결과(일반화 금지).** 이 파일럿에서 보고된 수치: 20+ 디버깅 워크플로에서 time-to-root-cause가 과거 대비 약 93% 감소했고, 한 달간 70명·512 디버그 세션에서 200+ man-hours가 절감됐다고 *보고*되었다. 개발 워크플로 15+개에서는 실행 시간 65%+ 감소가 *보고*되었고, 이때 주된 이득은 코드 생성 가속이 아니라 PR merge 이후 다운스트림 워크플로의 압축에서 왔으며 PR 리뷰(HITL)가 새 병목이 되었다고 *보고*되었다[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md]. 이 수치들은 해당 환경의 보고된 결과이며 일반 보장이 아니다.

핵심 교훈: 가치는 "더 빠른 코드 생성"이 아니라 조정 오버헤드와 cross-team 지연의 구조적 압축에서 나온다 — 그리고 그 압축을 실용화하는 것이 collaboration·memory·observability를 일급으로 다루는 프레임워크다[src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md]. trace 마인드셋의 운영 세부(어떻게 계측하고, redaction하고, eval로 잇는가)는 후속 Part에서 다룬다.

## 근거 (Sources)
- [src: reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md] — 프레임워크 세대(chaining/orchestration/harness), observability의 프레임워크-독립성·OTEL, "trace가 앱을 문서화한다", 빌드·테스트 수렴, 비결정성.
- [src: reference/Langchain/articles/agentic-engineering-redefining-software-engineering/article.md] — worker/leader 구조, 4단계 progression, global observability·audit trail, 팀 모방 통찰, reported 파일럿 수치.
