```json
{
  "id": "HB-06-adlc",
  "title": "Agent Development Lifecycle (ADLC)",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-01",
  "chapter": "CH-06",
  "topic_tags": [
    "loop_engineering"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/the-agent-development-lifecycle/article.md",
      "url": "https://www.langchain.com/blog/the-agent-development-lifecycle",
      "title": "the-agent-development-lifecycle",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/on-agent-frameworks-and-agent-observability/article.md",
      "url": "https://www.langchain.com/blog/on-agent-frameworks-and-agent-observability",
      "title": "on-agent-frameworks-and-agent-observability",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-18T23:51:51.516351+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Agent Development Lifecycle (ADLC)

에이전트는 "한 번 동작하는 데모"와 "반복적으로 출시 가능한 시스템" 사이에 큰 간극이 있다. 그 간극을 메우는 것이 **에이전트 개발 수명주기(Agent Development Lifecycle, ADLC)** — 실험을 출시·학습·개선의 반복 시스템으로 바꾸는 운영 관행이다 [src: the-agent-development-lifecycle]. 이 챕터는 ADLC의 전체 사이클과 각 단계 산출물, 전통 SDLC와의 핵심 차이, 그리고 이 핸드북의 나머지 Part가 ADLC의 어디에 매핑되는지의 지도를 제공한다. 관측·평가의 깊은 구현 디테일은 후속 Part로 위임한다.

## 핵심 개념 (Mental Model)

ADLC의 핵심 골격은 네 단계의 순환이다: **Build → Test → Deploy → Monitor** [src: the-agent-development-lifecycle]. 순서는 의도적이다. 테스트는 에이전트가 프로덕션에 도달하기 *전에* 시작해야 하며, 그 다음 통제된 방식으로 배포하고, 프로덕션에서 어떻게 행동하는지 관측하며, 그 학습을 다음 Build/평가 사이클로 되먹인다 [src: the-agent-development-lifecycle]. 단일 에이전트에서는 이 과정이 가볍게 유지될 수 있지만, 다수 에이전트로 확장되면 인프라·거버넌스 과제가 된다 [src: the-agent-development-lifecycle].

**왜 전통 SDLC와 다른가 — 비결정성(non-determinism)과 trace 중심.** 에이전트는 비결정적 시스템이라, 출시하기 전까지 어떤 입력/출력이 나올지 알 수 없다. 그래서 디버깅·테스트·모니터링이 빌드 과정 자체의 필수 부분이 된다 [src: on-agent-frameworks-and-agent-observability]. 더 근본적으로, **에이전트에서는 앱 로직이 코드가 아니라 trace에 문서화된다("with agents, your app logic is documented in traces, not code")** [src: on-agent-frameworks-and-agent-observability]. 전통 소프트웨어에서 코드가 앱을 문서화한다면, AI에서는 trace가 그 역할을 한다. 따라서 trajectory를 볼 수 없으면 행동을 신뢰성 있게 디버깅하거나 실패를 미래의 eval로 전환할 수 없다 [src: the-agent-development-lifecycle].

**모니터링은 단순 가용성 체크가 아니다.** 에이전트는 기술적으로 성공한 응답을 반환하면서도 과제 자체에는 실패할 수 있다 — 잘못된 도구 호출, 잘못된 context 의존, 필수 승인 단계 건너뛰기, 그럴듯하지만 틀린 답 [src: the-agent-development-lifecycle]. latency·cost·error rate·uptime은 그림의 일부일 뿐이며, 진짜로 무엇을 했는지 이해하려면 **trace**가 필요하다 [src: the-agent-development-lifecycle].

**거버넌스는 사이클을 감싼다.** 단일 에이전트는 가벼운 통제로 충분하지만, 조직이 더 많은 에이전트를 배포할수록 비용(cost)·도구 접근(tool access)·발견가능성(discoverability)이라는 세 가지 거버넌스 과제가 필수가 된다 [src: the-agent-development-lifecycle].

## 아키텍처 다이어그램 (mermaid/ascii)

핵심 4단계 루프와 이를 감싸는 Iterate/Govern:

```mermaid
flowchart LR
    B[Build<br/>framework/runtime/harness] --> T[Test<br/>datasets·metrics·experiments·simulations]
    T --> D[Deploy<br/>durable exec·HITL·sandbox·context hub]
    D --> M[Monitor<br/>traces·signals·feedback·dashboards]
    M -.production traces become<br/>dataset examples.-> T
    M -.learnings feed.-> B
    subgraph GOV[Govern — 사이클 전체를 감쌈]
      direction LR
      C[Cost] --- TA[Tool Access / audit·HITL] --- DR[Discoverability·reuse]
    end
    GOV -. wraps .- B
    GOV -. wraps .- M
```

되먹임 루프(되먹임이 ADLC를 "반복 시스템"으로 만든다):

```
            ┌──────────────────────────────────────────┐
            │   improvement loop starts with a TRACE     │
            ▼                                            │
  ┌───────┐   ┌──────┐   ┌────────┐   ┌─────────┐        │
  │ Build │──▶│ Test │──▶│ Deploy │──▶│ Monitor │────────┘
  └───────┘   └──────┘   └────────┘   └─────────┘
      ▲           ▲                        │
      │           │  important traces      │ recurring failures
      │           └── become dataset ◀─────┤ become metrics
      └────────────── examples ◀───────────┘ production behavior
                                            = next round foundation
```

이 다이어그램의 핵심 관계는 단방향 파이프라인이 아니라 **모니터링이 다시 평가로 직접 되먹여지는 닫힌 루프**라는 점이다 — 중요한 trace는 dataset 예제가 되고, 반복 실패는 metric이 되며, 프로덕션 행동이 다음 개선 라운드의 기반이 된다 [src: the-agent-development-lifecycle].

## 코드 워크스루 (annotated)

원본 소스는 산문 형태이고 구체적 코드/시그니처를 제공하지 않는다. 따라서 아래는 ADLC 단계들이 코드 구조에서 어디에 위치하는지를 드러내는 **의사코드(pseudocode)** 다. (정확한 LangSmith/LangGraph API 시그니처는 이 소스에 없으므로 사실로 단정하지 않으며, 실제 호출부 시그니처는 공식 docs 캐싱 필요 — discovery-only.)

```python
# ─── BUILD ──────────────────────────────────────────────
# 빌드 단계는 "어떤 종류의 에이전트 시스템인가 + 어떤 추상화 수준인가"를 결정한다.
# 소스의 3계층 구분(framework / runtime / harness)에 따라 선택한다.
#   - framework: model call·tool·prompt·retrieval·agent loop 합성 (예: LangChain, CrewAI)
#   - runtime:   상태·제어흐름·durability·human intervention 실행 (예: LangGraph)
#   - harness:   long-running task용 prompt·skill·MCP·hook·middleware·filesystem (예: Deep Agents)
agent = build_agent(
    framework="...",   # 추상화 레벨 선택 (CH-04 frameworks/runtime/harness 비교 참조)
    prompts=...,       # prompt·skill·context는 "전통 앱 코드가 아닌" 부분 → 자주 바뀐다
    tools=...,         # MCP 서버 연결
    middleware=...,    # hook/middleware로 tool call·승인·auth·business rule를 코드로 통제
)

# ─── TEST (deploy 전에 시작) ────────────────────────────
# 완벽한 eval 스위트를 먼저 만들 필요는 없다. "명백한 실패를 잡고 버전을 비교"할
# 정도면 된다. 데이터셋은 학습을 보존하는 수단이다.
dataset = small_dataset_of_representative_tasks(
    sources=["expected use cases", "manual testing", "dogfooding",
             "support tickets", "prior traces", "known edge cases"],
)
# metric은 과제에 따라 다르다:
#   - ground truth 있음 → 정확도 직접 측정(올바른 값 추출/라벨/필드 업데이트)
#   - ground truth 없음 → criteria-based(grounded? policy 준수? 명료화 요청? 효율적?)
experiment = run_experiment(agent, dataset, metrics=[...])  # prompt/model/retrieval/schema 비교
# 멀티턴 에이전트는 single-turn eval로 부족 → 시뮬레이션 필요
simulation = simulate_multi_turn(agent, persona="frustrated customer")

# ─── DEPLOY ─────────────────────────────────────────────
# 많은 에이전트는 stateless 서버 이상을 요구한다.
runtime = production_runtime(
    durable_execution=True,   # checkpoint·resume → 실패해도 작업을 잃지 않음
    human_in_the_loop=True,   # 승인·명료화·검토가 필요할 때 일시정지
)
sandbox = isolated_exec_env()   # 코드 실행/파일 조작 시 blast radius 축소
context_hub = versioned_store(  # prompt·context·skill을 full deploy 없이 수정/버전/리뷰
    editable_by="domain experts",
)

# ─── MONITOR ────────────────────────────────────────────
# trace는 전체 trajectory를 캡처한다: 입력·model call·tool 호출·출력·최종 응답/행동
trace = capture_trace(agent_run)            # "improvement loop starts with a trace"
signals = harvest_signals(trace, evaluators=[
    llm_as_judge(criteria="answered? policy? tone? completed?"),
    regex_check("required phrase / forbidden tool / known failure pattern"),
])
store_feedback(trace, feedback_from=["llm judge", "regex", "human", "user API"])
dashboard.track(["usage","feedback","latency","cost","tool_calls","scores","failures"])
alert.when(["rising latency","increasing cost","failing tools",
            "declining feedback","policy violation spikes"])

# ─── ITERATE (루프를 닫는다) ─────────────────────────────
important_traces  = select_hard_examples(traces)
dataset += important_traces        # trace → dataset 예제
metrics  += recurring_failures     # 반복 실패 → metric
# 가장 효과적인 팀: 어려운 예제를 찾고, 왜 실패했는지 이해하고,
# prompt/tool config/retrieval/model/middleware/workflow를 조정 → 재평가 → 더 나은 버전 배포
```

위 흐름에서 주석으로 단 모든 단계 책임은 소스에 명시된 것이다: dataset의 출처 목록, metric의 두 유형, durable execution/HITL의 정의, signal의 두 종류(LLM-judge·regex), dashboard/alert 항목이 모두 원문에 직접 근거한다 [src: the-agent-development-lifecycle].

## 결정 표 · Use-When / Avoid-When

ADLC의 **Build** 단계에서 추상화 수준을 고르는 핵심 결정 표 (소스의 framework/runtime/harness 3계층 기준):

| 선택지 | 초점 | Use-When | Avoid-When |
|---|---|---|---|
| Agent framework (LangChain, CrewAI) | 추상화: model call·tool·prompt·retrieval·agent loop 합성 [src: the-agent-development-lifecycle] | 구성요소를 빠르게 합성하고 boilerplate를 줄이고 싶을 때 | 단순 LLM 단발 요청 — 프레임워크가 과하다 [src: on-agent-frameworks-and-agent-observability] |
| Agent runtime (LangGraph) | 실행: state·control flow·durability·human intervention [src: the-agent-development-lifecycle] | branch/loop/pause/resume/persist가 필요한 장기 실행 시스템 | 상태 없이 끝나는 단순 tool-calling loop |
| Agent harness (Deep Agents, Claude Agent SDK) | doing: prompt·skill·MCP·hook·middleware·filesystem [src: the-agent-development-lifecycle] | long-horizon task·planning·subagent·context offloading이 필요할 때 [src: on-agent-frameworks-and-agent-observability] | 단순 애플리케이션 — tool-calling loop 정의만으로 충분할 때 |
| No-code / low-code (LangSmith Fleet, n8n 등) | 비개발자 참여 | 워크플로를 아는 사람이 코드 작성자가 아닐 때 [src: the-agent-development-lifecycle] | 신뢰성·테스트·거버넌스가 필요한 부분 — hook/middleware로 코드 통제 필요 |

**관측 도구(Observability) 결정** — 소스의 두 번째 베팅: 관측은 빌드 방식과 무관하게 동작해야 한다.

| 상황 | 권장 | 근거 |
|---|---|---|
| OSS 프레임워크(LangChain/LangGraph) 사용 | 통합 관측 | LangSmith는 OSS 사용 여부와 무관하게 동작 [src: on-agent-frameworks-and-agent-observability] |
| 다른 프레임워크/프레임워크 없음 | OTEL 기반 ingest | OTEL spec을 emit하는 무엇이든 ingest 가능 [src: on-agent-frameworks-and-agent-observability] |

> 깊은 비교(framework vs runtime vs harness 선택 기준)는 CH-04 참조. 관측·평가의 구현 디테일은 후속 Part(평가·관측 Part)로 위임한다.

## Failure Modes & Troubleshooting

| Failure Mode | 증상 | 처방 (소스 근거) |
|---|---|---|
| 테스트를 배포 후에 함 | 실패가 프로덕션에서야 드러남 | 테스트는 deploy 전에 시작 — 명백한 실패를 잡고 버전 비교할 정도면 충분 [src: the-agent-development-lifecycle] |
| dataset 없이 prompt/model만 바꿈 | prompt 변경·model 업그레이드·tool 업데이트 후 같은 실패 재발 | dataset이 학습을 보존하는 수단 — 어려운 예제로 dataset을 계속 강화 [src: the-agent-development-lifecycle] |
| single-turn eval로 멀티턴 에이전트 검증 | 대화·정보수집·복구 능력이 검증 안 됨 | multi-turn eval + 시뮬레이션(예: frustrated customer) 도입 [src: the-agent-development-lifecycle] |
| "기술적 성공 = 과제 성공"으로 착각 | 200 OK인데 잘못된 도구/context/승인 누락 | latency·cost 외에 trace로 trajectory를 본다 [src: the-agent-development-lifecycle] |
| trace 없이 디버깅 | 왜 실패했는지 추측에 의존 | trajectory를 못 보면 디버깅·eval 전환 불가 — improvement loop는 trace에서 시작 [src: the-agent-development-lifecycle] |
| trace만 저장, feedback 미저장 | "사용자가 불만"을 "3단계 전 잘못된 도구"에 연결 못 함 | feedback을 trace/run에 함께 저장(LLM judge·regex·human·user API) [src: the-agent-development-lifecycle] |
| 거버넌스 부재로 다수 에이전트 운영 | 발견 어렵고·모니터 어렵고·비싸고·권한 불명확 | cost 추적(budget·alert), tool access 통제+audit trail, HITL, skill/prompt 재사용 발견성 [src: the-agent-development-lifecycle] |
| 단순 LLM 요청에 프레임워크 강제 | 불필요한 무게 | 단순 요청이면 프레임워크가 과할 수 있음 [src: on-agent-frameworks-and-agent-observability] |

## Worked Example

**시나리오: 고객지원 에이전트를 ADLC 한 바퀴 돌리기** (소스에 등장하는 support-agent 예시 기반 [src: the-agent-development-lifecycle]).

1. **Build.** 멀티턴 대화·상태·tool 호출이 필요하므로 runtime 계층(branch/loop/pause/resume/persist)을 선택한다. prompt·skill·정책 instruction은 자주 바뀌므로 application code와 분리해 둔다.
2. **Test (배포 전).** 대표 과제로 작은 dataset을 만든다 — 예상 use case + 수동 테스트 + dogfooding + 과거 trace. 일부는 ground truth가 있어(주문 상태 필드를 올바르게 업데이트했는가?) 정확도로 직접 측정하고, escalate 여부처럼 단일 정답이 없는 것은 criteria-based(정책 준수? 명료화 요청?)로 평가한다. 멀티턴이므로 "화난 고객이 follow-up 질문을 하고, 주문 상태를 확인하고, escalation 필요 여부를 판단"하는 시뮬레이션을 돌린다.
3. **Deploy.** durable execution(중간 실패 시 resume) + HITL(환불 같은 민감 작업은 일시정지해 사람 승인)을 갖춘 런타임에 올린다. 정책 instruction은 context hub에 두어 full deploy 없이 도메인 전문가가 수정한다.
4. **Monitor.** 각 실행의 trace를 캡처한다(입력·model call·tool·출력·최종 행동). LLM-judge로 "사용자 질문에 답했는가/정책 준수/톤/과제 완료"를 채점하고, regex로 "금지 도구 호출/필수 문구 누락"을 잡는다. 사용자 feedback을 run에 직접 붙여 "불만"을 "3단계 전 잘못된 도구 호출"에 연결한다. dashboard로 usage·cost·tool calls·evaluator score·반복 실패를 추적하고, 정책 위반 spike에 alert를 건다.
5. **Iterate.** 모니터링에서 드러난 가장 어려운 trace를 골라 dataset 예제로 승격한다. 반복 실패는 새 metric이 된다. prompt/tool config/retrieval/model/middleware를 조정해 eval을 재실행하고, 더 나은 버전을 배포한다. 그러면 모니터링이 다음 edge case를 다시 공급한다 — 루프가 닫힌다 [src: the-agent-development-lifecycle].
6. **Govern (전체를 감쌈).** 환불 tool 접근은 어떤 user/policy가 승인했는지 audit trail로 검토 가능해야 하고, 비용은 budget·alert로 추적하며, 잘 만든 escalation skill은 다른 팀이 재사용할 수 있게 발견 가능해야 한다 [src: the-agent-development-lifecycle].

핵심 교훈: 완벽한 에이전트를 기다려 출시하지 않는다. 유용한 것을 만들고, 행동을 이해할 만큼 테스트하고, 통제된 방식으로 배포하고, 프로덕션에서 모니터링하며, 그 학습을 다음 버전으로 되먹인다 — 이것이 hill-climb 방식이다 [src: the-agent-development-lifecycle].

## 근거 (Sources)
- [src: the-agent-development-lifecycle] — Build→Test→Deploy→Monitor 사이클, Iterate, Govern(cost·tool access·discoverability), trace·signal·feedback·dashboard, dataset/metric/experiment/simulation, durable execution·HITL·sandbox·context hub, support-agent 예시.
- [src: on-agent-frameworks-and-agent-observability] — 비결정성과 trace 중심("app logic documented in traces, not code"), framework/runtime/harness 진화, 관측은 빌드 방식과 무관(OTEL ingest), 단순 요청에 프레임워크는 과함.

> 참고: docs.langchain.com 링크 및 LangSmith/LangGraph 제품 API의 정확한 시그니처는 본 소스에 없으므로 discovery-only로 표기했다(공식 docs 캐싱 필요). 본 챕터는 ADLC의 단계·산출물·되먹임 구조라는 패턴 수준 주장만 근거로 사용한다.
