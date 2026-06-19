```json
{
  "id": "HB-104-evals-as-code-gitops",
  "title": "(사례) Evaluation-Driven Development·Evals-as-Code/GitOps(monday)",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-104",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/customers-monday/article.md",
      "url": "https://www.langchain.com/blog/customers-monday",
      "title": "customers-monday",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith/article.md",
      "url": "https://www.langchain.com/blog/lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith",
      "title": "lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) Evaluation-Driven Development·Evals-as-Code/GitOps(monday)

> 이 챕터는 Part 12(사례) 소속이며 **EVIDENCE 전용**이다. 여기서 인용하는 제품·라이브러리 동작은 normative API가 아니라 "보고된 사례(reported)"로만 읽어야 한다. 평가(eval) 메커니즘의 정본 설명은 Part 8을 따르고, 이 챕터는 그 메커니즘을 실제 조직이 어떻게 **운영 규율(operational discipline)**로 묶었는지를 사례로 보여준다.

대부분의 팀은 평가를 출시 직전 마지막 점검(last-mile check)으로 다룬다. 이 챕터의 두 사례 — monday Service와 Lyft — 는 정반대로, 평가를 **Day 0 요구사항**으로 끌어올렸을 때 무엇이 달라지는지를 보여준다. 핵심 주장은 단순하다. 평가 로직을 "코드"로 취급해 버전 관리·PR 리뷰·CI/CD에 태우면(Evals-as-Code), 평가는 더 이상 일회성 점검이 아니라 **재현 가능하고 회귀(regression)를 막는 인프라**가 된다 [src: customers-monday]. Lyft 사례는 여기에 한 겹을 더해, 비기술 도메인 전문가가 직접 에이전트를 만들고 고치게 하면서도 품질 기준을 자동 게이트로 강제하는 방법을 보여준다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

## 핵심 개념 (Mental Model)

세 개의 정신 모델로 압축할 수 있다.

**(1) 평가의 이중 구조: Offline = Safety Net, Online = Monitor.** ReAct 류 에이전트는 추론 체인의 각 단계가 직전 단계에 의존하므로, 프롬프트나 도구 호출 결과의 사소한 편차가 전혀 다른 결과로 **cascade**될 수 있다 [src: customers-monday]. monday는 이를 두 기둥으로 막았다. Offline은 큐레이션된 "golden dataset"에 대해 도는 단위 테스트 계층(groundedness·retrieval·tool-calling·edge case)이고, Online은 실제 production trace 위에서 비즈니스 신호(Automated Resolution, Containment rate)를 실시간 추적하는 모니터 계층이다 [src: customers-monday]. 한 쪽은 "회귀를 막는 통제된 샌드박스", 다른 쪽은 "야생의 예측불가능성"을 잡는다.

**(2) Evals-as-Code(EaC): 저장소가 단일 진실 소스(Source of Truth).** "judge"(평가자)를 LangSmith UI에 흩어진 설정으로 두지 않고, 저장소 안에 구조화된 객체로 정의한다. 그러면 judge에도 version control·peer review·CI/CD를 그대로 적용할 수 있고, judge 자체에 offline 평가를 붙여 production 트래픽에 닿기 전에 정확도를 검증할 수 있다 [src: customers-monday]. 이것은 "프롬프트를 코드 주석이 아니라 제품 스펙(product spec)으로 다뤄라"는 Lyft의 통찰과 정확히 같은 철학이다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

**(3) GitOps Reconciliation: 머지 = 배포.** PR을 머지하면 동기화 엔진이 코드 정의와 플랫폼의 활성 상태를 비교해 자동으로 수렴시킨다. monday는 이를 3단계 reconciliation loop(Sync → Reconcile → Prune)로 구현했고, 코드에서 사라진 "zombie" 평가/프롬프트는 플랫폼에서도 삭제한다 [src: customers-monday]. Lyft는 같은 발상을 프롬프트에 적용해, 빌더 UI에서 프롬프트를 작성하면 config 저장소에 PR이 열리고 CI 린트를 통과해야만 머지된다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

이 셋을 합치면 "평가 = 인프라"라는 그림이 완성된다. monday는 이 진화 방향을 Terraform 모듈과 유사한 표준화된 'Evaluations as Infrastructure' 도구로 명시적으로 비유했다 [src: customers-monday].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    subgraph Repo["저장소 (Source of Truth)"]
        J["judge 정의 (구조화 객체)"]
        P["프롬프트/config (구조화 스펙)"]
        OE["judge용 offline eval"]
    end

    subgraph CI["CI/CD 파이프라인 (머지 트리거)"]
        L1["정적 린트: 스키마/변수/중복 slug"]
        L2["LLM 린트: injection/모순/dead-end"]
        R["Reconciliation Loop"]
    end

    subgraph Platform["평가 플랫폼 (LangSmith, reported)"]
        Reg["Prompt Registry"]
        Rules["활성 Online 평가 규칙"]
    end

    subgraph Runtime["에이전트 런타임 + production traces"]
        Off["Offline: golden dataset 회귀"]
        On["Online: Multi-Turn Evaluator (real traces)"]
        Dash["모니터 대시보드 + 알림"]
    end

    Repo -->|PR 머지| CI
    L1 --> L2 --> R
    R -->|1 Sync| Reg
    R -->|2 Reconcile| Rules
    R -->|3 Prune zombie| Platform
    Reg --> Runtime
    Rules --> On
    Off -->|회귀 차단| Repo
    On --> Dash
    Dash -->|degradation 알림| Repo
```

```
[Day 0 루프 — ASCII]
 code change ──> offline eval (Safety Net) ──FAIL──> fix ──┐
                       │PASS                               │
                       ▼                                   │
                  PR merge ──> CI 린트 ──> Reconcile ──> Platform
                                                            │
 production traffic ──> traces ──> Online Monitor ──> 비즈니스 신호
                                                            │
                                       degradation ─────────┘ (다시 code로)
```

monday의 reconciliation 3단계와 Lyft의 router multi-agent + 평가 게이트가 위 그림에 함께 담겨 있다 [src: customers-monday] [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

## 코드 워크스루 (annotated)

먼저 monday의 EaC 핵심: judge를 UI 설정이 아니라 저장소 안 구조화 객체로 선언한다. 아래 형태는 사례 글에 실린 예시를 그대로 옮긴 것으로, 정확한 클래스/필드 시그니처는 normative가 아니다.

```ts
// conversation-analysis.ts  (보고된 예시 — 정확한 시그니처는 공식 docs 캐싱 필요, discovery-only)
export const conversationAnalysis = new MultiSignalEvaluationPrompt({
  name: 'conversation-analysis',
  variables: ['all_messages'],
  modelConfig: { model: 'gpt-5.2-pro', reasoning: { effort: 'high' } },
  extractionFields: [
    new ExtractionField({ key: 'human_handoff', type: 'boolean', includeComment: true }),
    new ExtractionField({ key: 'meaningful_interaction', type: 'boolean', includeComment: true }),
    new ExtractionField({ key: 'is_automated_resolution', type: 'boolean', includeComment: true }),
  ],
  systemPrompt: `You are an expert conversation analyst...`,
  humanPrompt: `Analyze the following conversation:\n<conversation>\n{{{all_messages}}}\n</conversation>`,
});
```

이 객체화의 효과는 두 가지다. judge가 코드로 들어오면 Cursor·Claude Code 같은 AI IDE로 복잡한 프롬프트를 작업 공간 안에서 다듬을 수 있고, judge 자체에 offline 평가를 붙여 production에 닿기 전 정확도를 검증할 수 있다 [src: customers-monday]. 추출 신호를 점수가 아니라 boolean(human_handoff, is_automated_resolution 등)으로 잡은 것도 의도적이다 — Lyft도 점수 대신 binary(True/False, Pass/Fail) 출력을 권했는데, 점수는 부정확하고 actionable하지 않기 때문이다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

다음은 reconciliation을 트리거하는 배포 커맨드의 개념 흐름이다. monday는 `yarn eval deploy` 커맨드를 CI/CD에 넣어 저장소를 절대적 진실 소스로 유지했다 [src: customers-monday]. 정확한 CLI 인자는 normative가 아니므로 의사코드로만 둔다.

```text
# CI에서 PR 머지 시 실행되는 reconciliation loop (의사코드)
on merge to main:
  1. SYNC     -> push TypeScript judge/prompt 정의 to Prompt Registry
  2. RECONCILE-> diff(local rules, active production rules)
                 create-or-update 차이를 자동 반영
  3. PRUNE    -> 코드에 없는 zombie 규칙/프롬프트를 플랫폼에서 삭제
```

머지 한 번이 "정의대로 플랫폼을 수렴"시키는 선언적(declarative) 동작이라는 점이 핵심이다 [src: customers-monday].

마지막으로 Lyft의 configurable agent 로드 패턴. 도메인 전문가가 프롬프트 + JSON config만 쓰면, 플랫폼이 graph 구성·tool binding·safety gate·state 관리를 처리한다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

```python
# configurable agent를 startup에 동적 로드 (보고된 예시, 정확한 API는 discovery-only)
for configurable_agent in load_configurable_agents():
    self.configurable_subagents[configurable_agent.config.intent] = configurable_agent

# 각각을 meta agent의 subgraph 노드로 등록
for configurable_subagent in self.configurable_subagents.values():
    graph_builder.add_node(
        configurable_subagent.config.intent,
        configurable_subagent.get_state_graph(),
    )
    graph_builder.add_edge(configurable_subagent.config.intent, "finalize")
```

이 패턴 덕에 PM이 새 에이전트(예: driver 세금 문의)를 MLE 코드 변경 없이 프롬프트 + config로 정의할 수 있다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]. (LangGraph router/subgraph·checkpointer 메커니즘의 정본 설명과 durable execution은 CH-11/Part 3을 보라 — 여기서는 사례 증거로만 다룬다.)

## 결정 표 · Use-When / Avoid-When

| 패턴 | Use-When | Avoid-When |
|---|---|---|
| Offline eval(Safety Net)을 Day 0에 도입 | golden dataset을 만들 수 있는 도메인(해결된 티켓 등), 프롬프트 tweak이 다른 task를 깨는 cascade 위험이 큰 ReAct 에이전트 [src: customers-monday] | 평가할 결정적 baseline조차 없거나, 출력 스키마가 매주 바뀌는 초극초기 프로토타입 |
| Online Multi-Turn eval(Monitor) | 성공이 단일 응답이 아니라 전체 대화 trajectory로 정의되는 multi-turn 지원 에이전트 [src: customers-monday] | 단발성 single-turn 응답이라 thread 수준 grading이 불필요한 경우 |
| Evals-as-Code(judge를 저장소로) | judge에 PR 리뷰·CI·offline 검증을 적용하고 싶을 때, AI IDE로 프롬프트를 반복 개선할 때 [src: customers-monday] | judge가 한두 개뿐이고 변경이 드물어 GitOps 오버헤드가 이득보다 큰 경우 |
| GitOps reconciliation(Sync/Reconcile/Prune) | 저장소를 단일 진실 소스로 강제하고 zombie 규칙 누적을 막고 싶을 때 [src: customers-monday] | 플랫폼 상태를 수작업으로 자주 hotfix해야 하는 운영(reconcile가 사람 변경을 덮어쓸 위험) |
| Self-serve + 프롬프트 린트 게이트 | 비기술 도메인 전문가가 직접 에이전트를 만들고, MLE 병목을 없애려 할 때 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith] | 프롬프트 구조 템플릿/리뷰 체크리스트가 아직 없어 린트 규칙을 정의할 기준이 없는 경우 |
| Parallel + Concurrent 실행(DevEx) | 데이터셋이 커져 serial eval이 개발 속도를 죽일 때, CPU·I/O 양쪽이 병목일 때 [src: customers-monday] | 예제가 수 개뿐이라 병렬화 셋업 비용이 회수되지 않는 경우 |
| Binary judge 출력 | actionable한 alert/게이트가 필요할 때(Pass/Fail) [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith] | 미세한 순위·랭킹이 본질적으로 필요한 평가(이때도 점수 신뢰도 주의) |

## Failure Modes & Troubleshooting

**1) 느린 평가 루프가 품질을 갉아먹는다.** monday는 offline 평가를 처음에 serial로 돌렸고, eval(fail)→fix→re-eval(pass) 루프가 주요 병목이 됐다. 느린 피드백 루프는 결국 테스트 깊이나 개발 속도 중 하나를 희생시킨다 [src: customers-monday]. 처방: 파일 단위 병렬(Vitest pool 'forks', 각 dataset shard를 별도 테스트 파일에 할당)로 CPU를 채우고, 파일 내부는 동시성(`ls.describe.concurrent`)으로 LLM 평가의 I/O 지연을 겹쳐 처리한다. 보고된 벤치마크(MacBook Pro M3 Pro, 20개 sanitized IT 티켓): Sequential 162.35s → Concurrent Only 39.30s(4.1x) → Parallel+Concurrent 18.60s(8.7x) [src: customers-monday]. 이 수치는 특정 하드웨어의 reported 결과다.

**2) judge가 production 트래픽에서 처음 검증된다.** judge를 코드 밖에 두면 정확도를 사전에 못 잡는다. 처방: judge를 저장소 객체로 만들고 judge 자체에 offline 평가를 붙여 트래픽에 닿기 전 검증한다 [src: customers-monday].

**3) zombie 평가/프롬프트 누적.** 코드에서 지웠는데 플랫폼에 남은 규칙은 드리프트의 원천이다. 처방: reconciliation의 prune 단계가 코드에 없는 규칙을 자동 삭제하게 한다 [src: customers-monday].

**4) "인프라가 병목"이라는 착각.** Lyft는 self-serve를 열 때 가장 어려운 게 플랫폼일 거라 가정했지만, 실제 병목은 **프롬프트 품질**이었다. 증상은 일관적이었다 — out-of-scope 정의 누락(도구 없는 질문을 답하려 함), 모호한 분기(진입/종료 조건 없는 phase), "공감하라" 같은 vague 가이드라인 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]. 처방 1: 5개 필수 컴포넌트(identity, primary objective[구체 동사], scope[in+out+routing], phased workflow[모든 if/else 분기와 phase별 terminal action], content guidelines[구체 do/don't])를 가진 구조화 프롬프트 템플릿 + 활성화 전 리뷰 체크리스트("모든 phase에 exit이 있는가?", "도구 unavailable 시 지침이 있는가?"). 처방 2: Git-backed 프롬프트 린트 — 빠른 정적 규칙(malformed 변수, 중복 intent slug, 오타) 후 LLM 규칙(injection 취약점, 모순 지시, dead-end 흐름)으로 위반 시 머지를 차단하고 작성자에게 인라인 피드백을 준다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

**5) 점수가 actionable하지 않다.** 점수형 출력은 부정확하고 행동으로 옮기기 어렵다. 처방: binary(True/False, Pass/Fail) 출력을 쓰라 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

**6) production 회귀를 늦게 발견.** 처방: Lyft는 100% 트래픽 전 5–10% 소규모 롤아웃 → production trace 샘플링 → 공유 judge 템플릿 + 에이전트별 metric으로 LLM-as-Judge를 돌렸고, 대시보드와 PagerDuty 알림(에러율 5% 초과 또는 p95 10s 초과, 15분 윈도우)으로 회귀를 빠르게 잡았다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

## Worked Example

작은 ESM 스타일 에이전트(자영업 운영 어시스턴트라 가정)에 두 사례를 적용해 보자.

1. **Coverage 시작점 고르기.** 완벽한 coverage 전략을 설계하려 멈추지 말고 실용적 출발점을 잡는다. monday는 ~30개 실제(sanitized) 해결 티켓을 골라 흔한 카테고리(Access&Identity, VPN/연결, Device/OS)를 덮었다 [src: customers-monday]. 우리 예시에선 ~20개 해결된 매장 운영 문의로 시작한다.

2. **결정적 smoke + 단일 correctness로 시작.** 첫 suite는 의도적으로 단순하게: runtime health(크래시/타임아웃 없음), output shape(스키마 일치), state&persistence(thread 생성·DB 영속), basic tool sanity(필요 도구가 올바른 입력으로 호출). 그 위에 OpenEvals의 off-the-shelf Correctness 하나로 reference 출력과 비교한다 [src: customers-monday].

3. **use-case별 데이터셋으로 확장.** baseline이 생기면 작은 use-case 데이터셋으로 session memory·KB grounding/citations·conflict 처리·guardrail을 찌른다. correctness 단일 점수에서 hallucination/answer-relevance, trajectory 기반 KB usage timing·guardrail ordering 체크로 넓힌다 [src: customers-monday].

4. **DevEx를 타협하지 않게 병렬화.** dataset을 shard로 쪼개 파일별 병렬 + 파일 내부 concurrent로 돌려, 수백 예제를 분 단위로 끝낸다 [src: customers-monday].

5. **judge를 코드로, 머지로 배포.** conversation-analysis judge를 저장소 객체로 정의하고 PR 리뷰를 받는다. 머지 시 reconciliation이 Sync→Reconcile→Prune을 수행해 플랫폼을 코드에 맞춘다 [src: customers-monday].

6. **Online Monitor + self-serve 게이트.** production trace에 Multi-Turn Evaluator로 user satisfaction·tone·goal resolution을 grading하고, inactivity window로 세션 완료 시점을, sampling rate로 LLM 비용을 조절한다 [src: customers-monday]. 비기술 운영자가 새 매장 시나리오 에이전트를 추가하면, 구조화 템플릿 + 린트 게이트가 머지를 막아 품질을 강제한다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

보고된 성과(reported): monday는 8.7x 빠른 피드백 루프(162s→18s)와 evals-as-code 운영을 [src: customers-monday], Lyft는 에이전트 개발 ~6개월→~2주, production 에이전트 100% 자동 LLM-judge 커버리지, hallucination/contradiction 20% 감소, AI Resolution Rate 16% 상승을 보고했다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]. 이 수치들은 normative 보장이 아니라 각 조직의 보고 결과다.

## 근거 (Sources)
- [src: customers-monday]
- [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]
