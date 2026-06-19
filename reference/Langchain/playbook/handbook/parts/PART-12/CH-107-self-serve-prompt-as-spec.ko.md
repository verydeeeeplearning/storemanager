```json
{
  "id": "HB-107-self-serve-prompt-as-spec",
  "title": "(사례) 비기술자가 에이전트를 만든다: Self-Serve·Prompt-as-Spec(Lyft)",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-107",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith/article.md",
      "url": "https://www.langchain.com/blog/lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith",
      "title": "lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/customers-monday/article.md",
      "url": "https://www.langchain.com/blog/customers-monday",
      "title": "customers-monday",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) 비기술자가 에이전트를 만든다: Self-Serve·Prompt-as-Spec(Lyft)

> 이 장은 **EVIDENCE 전용 사례 챕터**다. 여기 나오는 클래스명·설정 키·수치는 벤더가 **보고한 결과(reported)**이지 normative API가 아니다. 정확한 시그니처는 공식 docs 캐싱이 필요하다(discovery-only). 핸드북의 정본 정의는 다른 파트가 갖는다 — durable execution/checkpoint는 CH-11, streaming은 CH-12, eval 메커니즘은 Part 8, 메모리 정책은 Part 5를 보라. 이 장은 "비기술자가 직접 에이전트를 만든다"는 조직·제품 패턴이 실제로 어떻게 작동했는지를 두 회사 사례로 추출한다.

자영업 운영 OS를 만들 때 가장 비싼 병목은 모델도, 인프라도 아니다. **도메인 지식을 가진 사람과 그 지식을 코드로 옮기는 사람 사이의 왕복(round-trip)**이다. Lyft는 고객지원 에이전트 한 개를 만드는 데 ML 엔지니어가 수개월을 쓰던 구조를 깨고, ops/VoC/PM 같은 비기술 도메인 전문가가 자연어로 직접 에이전트를 정의·개선하게 만들었다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]. 이 장의 핵심 명제는 한 문장이다: **프롬프트를 코드 주석이 아니라 제품 스펙(product spec)처럼 다뤄라.** 그리고 그 스펙의 품질을 사람이 아니라 파이프라인이 강제하게 하라. monday Service 사례는 이 그림의 나머지 절반 — eval을 Day 0 요구사항으로 코드화하는 방법 — 을 채운다.

## 핵심 개념 (Mental Model)

비기술자 self-serve 플랫폼은 세 겹의 분리(separation) 위에 선다.

1. **메커니즘 vs 정책 분리.** 그래프 구성, 도구 바인딩, 체크포인팅, 안전 게이트, 트레이싱은 **플랫폼이 고정**한다. 도메인 전문가가 손대는 것은 오직 **정책(prompt + JSON config)**이다. Lyft에서 `ConfigurableAgent` 클래스가 "나머지 전부"를 처리하고, 빌더는 역할·범위·워크플로 단계만 작성한다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

2. **Prompt-as-Spec.** 프롬프트는 자유 서술이 아니라 **필수 필드를 가진 구조화 문서**다. Lyft의 5요소 템플릿 — identity, primary objective, scope(in/out + 라우팅 액션), phased workflow(각 단계의 entry/branch/terminal), content guidelines(구체적 do/don't) — 은 LLM이 신뢰성 있게 따를 수 있는 "사양서"의 최소 형태다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

3. **품질 게이트의 좌측 이동(shift-left).** "고객이 보기 전에 잡는다"가 원칙이다. Lyft는 프롬프트를 Git PR로 만들어 정적 린트 + LLM 린트를 CI에서 돌리고, monday는 eval 자체를 버전관리되는 코드(EaC)로 두어 머지마다 동기화한다 [src: customers-monday]. 즉 self-serve의 안전은 권한 위임이 아니라 **검증 자동화**에서 나온다.

이 멘탈 모델의 결정적 통찰: Lyft는 처음에 "플랫폼(그래프·도구·상태)이 어려울 것"이라 가정했지만, 실제 병목은 **프롬프트 품질**이었다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]. 도메인 전문가는 이슈는 깊이 알지만, 그것을 LLM이 따를 명시적 지시로 번역할 줄은 몰랐다. 그래서 self-serve의 진짜 산출물은 "쉬운 UI"가 아니라 **명시성을 강제하는 템플릿 + 린트**다.

## 아키텍처 다이어그램 (mermaid/ascii)

Lyft가 보고한 router multi-agent 구조는 meta agent가 stateful router로 분류 후 전문 subagent로 dispatch하는 형태다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

```mermaid
flowchart TD
    U[User: rider/driver] --> META[Meta Agent<br/>stateful router]
    META -->|Command goto| RI[rider_intent subagent]
    META -->|Command goto| DI[driver_intent subagent]
    DI -->|goto graph=PARENT| META
    META -->|re-route mid-conversation| DC[damage_claim<br/>SPECIALIZED]
    META --> CFG1[configurable: tax_questions]
    META --> CFG2[configurable: charge_review]
    subgraph subagent_node_pattern [모든 subagent 공통 노드 패턴]
        SAFE[malicious + safety detection<br/>fan-out 병렬] --> REASON[LLM reasoning] --> FIN[finalize]
    end
    CFG1 -.따른다.-> subagent_node_pattern
    DC -.따른다.-> subagent_node_pattern
```

핵심은 두 가지 속성이다: 안전 검사가 **매 턴 병렬로** (LLM 추론 전에 fan-out) 돌고, subagent가 **독립 배포 가능한 모듈**이라 새 에이전트 추가가 "새 subgraph 정의 + meta에 등록"으로 끝난다는 점 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

self-serve의 라이프사이클은 별도 다이어그램으로 본다. monday의 reconciliation loop와 Lyft의 PR-린트가 같은 GitOps 골격을 공유한다 [src: customers-monday].

```ascii
[도메인 전문가] --writes--> [Prompt(5요소) + JSON config]
        |                              |
        v  builder UI opens PR         v
[Config Repo / PR] --CI--> [정적 린트: 템플릿변수·중복 intent·오탈자]
        |                  [LLM 린트: prompt injection·모순·dead-end]
        |  모든 위반 = merge block, 인라인 피드백(작성자 셀프수정)
        v
[merge] --reconcile--> Sync Prompts -> Reconcile Rules -> Prune zombies
        |
        v
[5~10% rollout] -> [prod trace 샘플링] -> [LLM-as-judge eval] -> [100% or rollback]
```

## 코드 워크스루 (annotated)

아래는 Lyft가 보고한 동적 등록 패턴의 형태다. 정확한 메서드 시그니처는 공식 docs 캐싱이 필요하며(discovery-only), 여기서는 구조만 본다.

```python
# 시작 시점에 configurable agent를 동적 로드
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

이 루프가 self-serve의 심장이다. `intent`를 키로 한 dict에 config가 들어오면, 그래프 빌더가 동일한 노드 패턴으로 subgraph를 만들어 `finalize`로 잇는다. PM이 "driver tax questions" 에이전트를 추가할 때 **MLE 코드 변경이 0**인 이유가 여기 있다 — 새 prompt와 JSON config만 올리면 위 루프가 다음 부팅에서 자동으로 노드를 만든다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]. (멀티턴 상태 영속은 Lyft가 `BaseCheckpointSaver`를 구현한 커스텀 `DynamoDBSaver`로 처리한다고 보고했다 — checkpoint 메커니즘의 정본 설명은 CH-11.)

트레이스 enrich는 운영 가시성의 토대다. 메타데이터를 붙여야 나중에 필터링·디버깅이 된다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

```python
# 메타데이터가 LangSmith로 흘러가 필터링/디버깅의 축이 된다
tags = build_langsmith_metadata(
    agent_name=self.name,
    user_type=context.user_type,
    interaction_id=context.interaction_id,
)
```

이렇게 user_type·agent_name·intent·conversation_id를 트레이스에 박아두면, "한 운전자가 혼란스러운 응답을 받았다"는 신고에서 정확한 트레이스를 끌어와 intent 분류·도구 실행·최종 응답 중 어디가 깨졌는지 몇 시간 안에 짚을 수 있다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

monday는 eval "판정자(judge)"를 코드로 둔다. 아래는 보고된 TypeScript 형태이며, 클래스·필드 이름은 discovery-only다.

```typescript
// conversation-analysis.ts — judge를 구조화된 객체로 정의
export const conversationAnalysis = new MultiSignalEvaluationPrompt({
  name: "conversation-analysis",
  variables: ["all_messages"],
  modelConfig: { model: "gpt-5.2-pro", reasoning: { effort: "high" } },
  extractionFields: [
    new ExtractionField({ key: "human_handoff", type: "boolean", includeComment: true }),
    new ExtractionField({ key: "is_automated_resolution", type: "boolean", includeComment: true }),
    // ... 추가 atomic signal
  ],
  systemPrompt: "You are an expert conversation analyst...",
  humanPrompt: "Analyze the following conversation:\n<conversation>\n{{{all_messages}}}\n</conversation>",
});
```

judge를 코드로 옮기자 두 가지가 열렸다: Cursor·Claude Code 같은 AI IDE로 프롬프트를 그 자리에서 다듬을 수 있게 됐고, judge 자체에 대한 offline eval을 작성해 프로덕션 트래픽에 닿기 전 정확도를 검증하게 됐다 [src: customers-monday]. 출력은 점수 대신 **boolean atomic signal**을 쓴다는 점에 주목하라 — Lyft도 "점수는 부정확·비실행적이니 binary(Pass/Fail)를 쓰라"고 같은 교훈을 보고했다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

## 결정 표 · Use-When / Avoid-When

| 패턴 요소 | Use-When (도입) | Avoid-When (지양) | 근거 |
|---|---|---|---|
| Configurable(self-serve) 에이전트 | 이슈 유형이 많고, 도메인 전문가가 워크플로를 가장 잘 알며, 반복 속도가 병목일 때 | 이미지 처리·사기탐지·다단계 분류처럼 high-stakes·복잡 로직일 때(→ Specialized로 hand-build) | [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith] |
| Prompt-as-Spec 템플릿 | 비기술자가 프롬프트를 쓰고, 일관성이 핵심일 때 | 일회성 실험·POC라 구조 강제 비용이 가치보다 클 때 | [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith] |
| Git-backed 프롬프트 린트 CI | 프롬프트가 프로덕션 트래픽에 닿고, 셀프수정 루프가 필요할 때 | 검토자 1명이 모든 변경을 즉시 보는 소규모 팀 | [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith] |
| Offline eval "Safety Net" | 프롬프트 한 줄 수정이 다른 태스크를 깨뜨릴 위험(회귀)이 있을 때 | golden dataset을 만들 실제 데이터가 전혀 없을 때(먼저 ~30건 sanitized부터) | [src: customers-monday] |
| Online Multi-Turn eval "Monitor" | 성공이 단일 응답이 아니라 전체 대화 궤적으로 정의될 때 | 단일턴 분류처럼 궤적이 무의미한 경우(offline로 충분) | [src: customers-monday] |
| Evals as Code(EaC) + reconcile/prune | judge를 PR 리뷰·CI/CD로 관리하고 repo를 단일 진실원천으로 둘 때 | judge가 1~2개뿐이라 동기화 엔진 유지비가 과할 때 | [src: customers-monday] |
| binary judge 출력 | 결과가 실행가능(actionable)해야 하고 alert로 쓸 때 | 미세한 순위 비교가 필요해 pairwise가 더 맞을 때 | [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith] |

## Failure Modes & Troubleshooting

Lyft가 보고한 self-serve 실패 모드는 놀랍도록 일관적이다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

- **out-of-scope 정의 누락** → 에이전트가 도구도 없는 질문에 답하려 든다. *처방*: scope를 in-scope만이 아니라 out-of-scope + 명시적 라우팅 액션까지 적게 강제한다.
- **모호한 분기 로직** → entry/exit 조건 없는 phase. *처방*: 린트 체크리스트에 "모든 phase에 exit이 있는가?"를 둔다.
- **막연한 content guideline** → "be empathetic"만 적혀 LLM이 매번 다르게 해석. *처방*: 추상 원칙 대신 구체적 do/don't + 예시 문구를 요구한다.
- **mid-conversation 주제 변경 미정의** → happy path는 완벽하나 엣지에서 무너진다. *처방*: `if/else`마다 분기를, 모든 phase에 terminal action을 명세한다.
- **도구 불가용 시 행동 미정의** → 체크리스트에 "도구가 없을 때 지시가 있는가?"를 추가한다.

운영 측 진단·게이트:
- **혼란스러운 응답 신고** → 메타데이터로 정확한 트레이스를 끌어 intent/tool/LLM 중 어디서 깨졌는지 격리한다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].
- **롤아웃 안전** → 100% 트래픽 전 5~10% 소규모 rollout → prod trace 샘플 → LLM-as-judge 통과를 게이트로 둔다. 에러율 5% 초과 또는 p95 10초 초과(15분 윈도)면 자동 페이징을 보고했다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].
- **ReAct 연쇄 cascade** → monday가 경고하듯, 추론 한 스텝의 작은 편차가 전혀 다른 결과로 증폭된다. *처방*: offline golden dataset이 "안전망"으로 회귀를 잡고, online multi-turn이 "감시자"로 실제 궤적을 본다 [src: customers-monday].
- **느린 eval = DevEx 붕괴** → 직렬 eval은 testing depth나 개발 속도 중 하나를 반드시 희생시킨다. *처방*: 파일 단위 병렬(CPU) + judge 호출 동시성(I/O)으로 피드백 루프를 짧게 유지한다 [src: customers-monday].
- **zombie judge** → 코드에서 지운 eval이 플랫폼에 남는다. *처방*: reconcile loop의 prune 단계로 코드에 없는 prompt/rule을 자동 삭제한다 [src: customers-monday].

## Worked Example

내 가게 매니저(Store OS)에 이 패턴을 옮긴다고 하자. 목표: 비개발자(매장 운영 담당)가 "정산 이의 응대" 같은 새 응대 흐름을 코드 없이 추가.

1. **분류.** "정산 이의 응대"는 정책 안내 + 단순 조회 수준 → **Configurable**. 반면 "환불·사기 의심 분쟁"은 다단계 판정이 필요 → **Specialized**로 엔지니어가 hand-build (Lyft의 damage claim에 대응) [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

2. **Prompt-as-Spec 작성.** 담당자가 5요소 템플릿을 채운다 — identity("정산 문의 전담, 점주 대상"), objective(구체 동사: "조회한다/안내한다/에스컬레이션한다"), scope(in: 정산 항목 조회 / out: 세무 상담 → 세무 에이전트로 라우팅), phased workflow(각 단계 entry·branch·terminal), content guidelines(do: 금액은 원문 그대로 / don't: 추정 금액 생성 금지) [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

3. **PR + 린트.** 빌더 UI가 config repo에 PR을 연다. 정적 린트가 템플릿 변수 오류·중복 intent slug·오탈자를 잡고, LLM 린트가 prompt injection·모순 지시·dead-end(빠져나갈 수 없는 흐름)를 잡는다. 위반은 merge를 막고 작성자가 인라인 피드백으로 셀프수정한다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

4. **Offline Safety Net.** 머지 전, sanitized된 ~30건 실제 정산 티켓으로 deterministic smoke(크래시 없음·스키마 일치·세션 영속·도구 정상 호출) + LLM-as-judge(correctness·groundedness)를 돌린다. 파일 병렬 + judge 동시성으로 수백 예제를 분 단위에 끝낸다 [src: customers-monday].

5. **단계적 rollout + Online Monitor.** 5~10%로 시작, prod trace를 샘플링해 multi-turn judge(goal resolution·tone)를 돌리고, 대시보드(run volume·error rate·p50/p95·token·tool 성공률·judge 점수 추이)와 임계 alert를 건다. 안정되면 100%로 확장 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith].

6. **EaC 동기화.** judge 자체를 repo에 코드로 두고, 머지 시 reconcile loop(Sync → Reconcile → Prune)로 플랫폼과 맞춘다 [src: customers-monday].

**보고된 효과(reported, normative 아님):** Lyft는 에이전트 개발을 ~6개월에서 ~2주로 단축, 환각·모순율 20% 감소, AI 해결률 16% 상승을 보고했다 [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]. monday는 직렬 162초 → 병렬+동시 18.6초로 8.7배 빠른 eval 피드백을 보고했다 [src: customers-monday]. 이 수치들은 각 사의 환경·데이터에 종속된 사례치다.

권한·격리·룰엔진을 프롬프트가 아니라 코드/테스트로 강제한다는 Store OS 원칙은 이 패턴과 정확히 맞물린다: self-serve로 푸는 것은 **정책 표현**이고, 안전 불변식은 여전히 플랫폼과 CI가 강제한다.

## 근거 (Sources)
- [src: lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith]
- [src: customers-monday]
