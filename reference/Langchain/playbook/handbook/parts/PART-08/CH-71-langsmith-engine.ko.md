```json
{
  "id": "HB-71-langsmith-engine",
  "title": "LangSmith Engine: agent를 개선하는 agent",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-08",
  "chapter": "CH-71",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-langsmith-engine/article.md",
      "url": "https://www.langchain.com/blog/introducing-langsmith-engine",
      "title": "introducing-langsmith-engine",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-built-langsmith-engine-our-agent-for-improving-agents/article.md",
      "url": "https://www.langchain.com/blog/how-we-built-langsmith-engine-our-agent-for-improving-agents",
      "title": "how-we-built-langsmith-engine-our-agent-for-improving-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# LangSmith Engine: agent를 개선하는 agent

agent 개선 루프(build → test → deploy → monitor)는 오랫동안 사람이 손으로 돌리는 일이었다. trace를 읽고, 패턴을 찾고, eval을 쓰고, 고치고, 회귀를 막는다. 배포한 agent가 늘수록 trace가 폭증하고, 사람이 분류(triage)에 쓰는 시간도 함께 폭증한다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents]. LangSmith Engine은 그 루프 자체를 자동화하려는 시도다 — production trace를 감시하고, 실패를 이름 붙은 issue로 묶고, 코드에 대조해 근본 원인을 진단하고, fix와 eval 커버리지를 제안한다. 사람은 review하고 merge만 한다 [src: introducing-langsmith-engine]. 이 챕터는 Engine을 **메타-agent 패턴**(agent를 개선하는 agent)의 레퍼런스 아키텍처로 읽고, 우리 Store OS 커널의 eval→promotion 파이프라인(Part 8 정본)에 무엇을 차용할지 분리해 본다.

## 핵심 개념 (Mental Model)

Engine의 멘탈 모델은 한 문장이다: **production signal을 act 가능한 artifact로 변환하는 deep agent.** 입력은 trace이고, 출력은 issue·evaluator·dataset example·fix다. 핵심은 "나쁜 trace를 가리키는 것"이 아니라 "재발 패턴을 팀이 테스트 가능한 무언가로 바꾸는 것"이다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].

세 가지 책무로 분해된다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents]:
1. trace에서 **재발하는 실패(recurring failure)**를 찾는다.
2. 그 실패를 **action 가능한 issue**로 바꾼다.
3. issue를 **durable improvement**(evaluator, dataset example, fix)로 변환한다.

여기서 가장 중요한 설계 결정 두 가지가 멘탈 모델을 규정한다.

**(1) 압축 먼저, 상세는 선택적으로.** production project는 lookback window 안에 수천~수만 trace를 가질 수 있고, 긴 agent의 trace 10개만 해도 수백 개의 tool call과 message를 담는다. full content를 main agent context에 다 넣는 것은 불가능하다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents]. 그래서 trace를 **trajectory**라는 압축 스켈레톤(turn당 role·tool name·latency·content size만, 본문 없음)으로 먼저 표현하고, 깊이 봐야 할 때만 full content를 selective load한다. trajectory는 "navigation 도구"다 — 의심스러운 shape를 빠르게 짚고, grep으로 들어가 필요한 것만 올린다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].

**(2) screening과 investigation의 분리.** 문제를 두 phase로 쪼갠다. 넓게 빠르게 의심 trace를 거르는 **screening**과, matter할 법한 trace에만 full context를 올리는 깊은 **investigation**. 전자는 scale에 최적화, 후자는 깊이에 최적화한다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents]. 이것이 대량 trace를 비용 폭주 없이 다루는 핵심 분리다.

그리고 또 하나, **issue 식별과 fix 생성의 분리**. 한 agent가 trace scan·실패 grouping·issue 생성·evaluator 작성·dataset 제안·fix 추론까지 한 pass에 다 하게 했더니 신뢰성 있게 fix를 못 만들었다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents]. 그래서 main agent는 issue와 그 주변 eval artifact만 만들고, fix가 필요하면 `needs_fix` 태그를 남겨 별도 fix agent에 위임한다.

## 아키텍처 다이어그램 (mermaid/ascii)

Engine은 Deep Agents 위에 얹혀 sandbox에 연결되고, 거기서 파일을 쓰고 trace를 검사하고 코드를 실행하며 checked-out repo와 작업한다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents]. deep agents의 런타임 메커니즘 정본은 Part 3을 참조하고, 여기서는 Engine의 데이터 흐름만 그린다.

```mermaid
flowchart TD
    subgraph inputs[입력]
      AO[Agent Overview\nAGENTS.md 유사 instruction+memory]
      TR[Traces\nLangSmith CLI로 pull]
      EI[Existing Issues\nIssue Board]
      CB[Codebase\noptional repo]
    end
    inputs --> MAIN[Main Engine Agent\norchestrator on Deep Agents + Sandbox]

    MAIN -->|~20 trace씩 dispatch| SCR[Screener Subagent\nHaiku, 좁은 역할]
    SCR -->|flagged trace_id|category|reason| MAIN
    MAIN -->|flagged만 deep dive| INV[Investigator Subagent\n범용, main이 동적 prompt]
    INV -->|full trace + code 읽고 분석| MAIN

    MAIN --> ISS[(Issue Board\n생성/갱신/evidence 부착)]
    MAIN -->|test_evaluator로 검증| EV[Proposed Evaluator\ncode or LLM-judge]
    MAIN -->|propose_regression_example| DS[Regression Examples\nassertion 기반]
    MAIN -->|needs_fix 태그| FIX[별도 Fix Agent\ncode/prompt 변경 제안 → PR]
    MAIN -->|user action 일반화| AO
```

ASCII로 본 핵심 파이프라인(좌→우):

```
Traces ──compress──> Trajectories ──screen(Haiku x parallel)──> flagged
flagged ──investigate(full trace + code)──> real issue?
real issue ──> [Issue + evidence] + [test_evaluator'd Evaluator]
                                   + [Regression Examples(assertions)]
                                   + (needs_fix → Fix Agent → PR)
user actions ──generalize──> Agent Overview(memory) ──> next run
```

## 코드 워크스루 (annotated)

소스 블로그는 패턴 증거이지 normative API가 아니다. 아래 시그니처/포맷은 블로그에 제시된 illustrative 형태이며, **정확한 함수 시그니처·CLI 플래그·SDK 클래스는 공식 docs 캐싱이 필요하다(discovery-only)**. 개념을 보이기 위한 예시로만 읽어라.

trajectory는 turn당 한 entry, 본문 없이 role·tool_name·latency·char 크기만 담는다. 같은 tool을 반복 호출하거나 token이 폭발하는 "의심스러운 shape"를 본문 로드 없이 짚게 한다. 다음 형태가 그 압축 스켈레톤이다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].

```jsonc
// trajectory: trace 1개의 compact skeleton (full content 없음)
{ "role": "human", "chars": 142 }
{ "role": "ai",   "latency_ms": 1820, "chars": 89 }
{ "role": "tool", "tool_name": "search_db", "latency_ms": 340, "chars": 2100 }
{ "role": "tool", "tool_name": "search_db", "latency_ms": 312, "chars": 1980 }
{ "role": "tool", "tool_name": "search_db", "latency_ms": 298, "chars": 2040 }  // 같은 tool 3연속 = looping 의심
{ "role": "ai",   "latency_ms": 2100, "chars": 210 }
```

screener는 Haiku 기반 subagent로, main agent가 약 20 trace 단위로 병렬 dispatch한다. issue를 만들지도, 근본 원인을 진단하지도 않고 오직 "clean이냐, issue 가능성이 있냐"만 표면적으로 판단한다. 반환은 flagged trace당 한 줄(trace_id, category, 짧은 이유)과 clean 개수다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].

```
<trace_id> | <category> | <one-line reason>
CLEAN: 47
```

evaluator를 surface하기 전에 Engine은 `test_evaluator`를 호출해 evidence trace에서 실제로 issue를 잡는지 검증한다. evaluator는 그럴듯해 보여도 정작 못 잡을 수 있기 때문이다. tool은 trace ID → 결과(PASS/FAIL/SKIPPED) 매핑을 돌려준다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].

```python
# 개념 예시 — 정확한 시그니처는 공식 docs 확인 필요(discovery-only)
def test_evaluator(evaluator, traces) -> dict:  # {run_id: "PASS" | "FAIL" | "SKIPPED"}
    ...
# PASS    = issue를 잡음
# FAIL    = 놓침, 또는 evaluator가 에러
# SKIPPED = 이 trace엔 적용 안 됨
```

regression example은 full ground-truth 출력이 아니라 **assertion**으로 표현한다. 올바른 답은 여러 방식으로 표현될 수 있으니, 정확한 문구를 over-constrain하지 않고 "무엇이 참이어야 하는가"만 잡는다. 각 assertion은 key(짧은 slug)와 comment(한 문장 claim)를 갖는다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].

```jsonc
{ "key": "must_cite_max_connections_4096",
  "comment": "Response cites the max_connections value of 4096 returned by the get_config tool call." }
{ "key": "must_not_reference_strict_mode_flag",
  "comment": "Response must not suggest enabling strict_mode, which was deprecated in this version." }
```

issue가 fix를 필요로 하면 main agent는 직접 고치지 않고 `needs_fix` 태그만 남긴다. 그러면 별도 fix agent가 issue·evidence trace·연결된 repo context에서 시작해 실제 code/prompt 변경을 제안한다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents]. main agent와 LangSmith 사이의 주 인터페이스는 대부분 LangSmith CLI다 — operation마다 custom tool을 만드는 대신 범용 CLI를 써서 reproduce·debug 가능성을 확보했다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].

## 결정 표 · Use-When / Avoid-When

| 패턴 | Use-When | Avoid-When |
|------|----------|------------|
| trajectory 압축 후 screening | trace 볼륨이 크고(수천~수만), turn당 메타(role/tool/latency/size)만으로 의심 shape를 짚을 수 있을 때 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents] | trace 수가 적어(수십 개) main이 full로 직접 reasoning해도 context가 안 터질 때 — 분리가 오버헤드 |
| dedicated screener (고정 prompt) | 좁고 반복적인 판단(clean/의심)이라 구조화가 이득일 때 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents] | 판단마다 전략이 달라야 할 때(그건 investigator의 영역) |
| 범용 investigator (동적 prompt) | issue 유형마다 다른 조사 전략(코드 읽기·evaluator 실패 비교 등)이 필요할 때 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents] | 모든 조사가 동일 절차라 고정 prompt가 더 안정적일 때 |
| 사전 정의 issue category | 출력 품질을 측정·신뢰·점진 확장하고 싶을 때(`pii_leak`, `agent_looping` 등) [src: how-we-built-langsmith-engine-our-agent-for-improving-agents] | 도메인이 너무 새로워 taxonomy가 아직 없을 때(단, Agent Overview로 우선순위 커스텀 가능) |
| assertion 기반 regression | 정답 표현이 다양해 full reference가 over-constrain일 때 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents] | 출력이 정확히 한 형태여야 하는 결정적 계약(이땐 exact match) |
| issue/fix agent 분리 | 한 agent에 너무 많은 책무가 몰려 fix 신뢰성이 떨어질 때 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents] | 변경이 사소·국소적이라 분리가 latency만 늘릴 때 |
| CLI를 주 인터페이스로 | reproduce/debug 가능성과 범용성이 중요할 때 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents] | 고빈도·고성능 경로라 CLI 왕복 비용이 병목일 때 |

durable execution/checkpoint 메커니즘은 CH-11, streaming은 CH-12, Skills는 CH-82, deepagents harness 내부 메모리 압축은 CH-22가 정본이다. eval 메커니즘 자체는 Part 8 내 다른 챕터를 cross-ref하라.

## Failure Modes & Troubleshooting

- **context overflow.** 긴 agent는 trace 10개로도 수백 tool call을 담아 main context를 터뜨린다. 대응: full content를 main에 직접 올리지 말고 trajectory→screener→investigator subagent 경로로 격리한다. investigator를 subagent로 두는 이유 자체가 main context 보호다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].
- **그럴듯하지만 헛도는 evaluator.** evaluator가 reasonable해 보여도 실제 issue를 못 잡을 수 있다. 대응: surface 전에 반드시 `test_evaluator`로 evidence trace에 돌려 PASS/FAIL을 확인하고, FAIL이면 code/prompt를 iterate한다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].
- **feedback를 곧 issue로 오인.** human annotation·LLM-judge·thumbs up/down feedback는 issue가 **아니라** screening 우선순위 신호일 뿐이다. agent가 feedback 있는 trace를 자동으로 issue화하면 false positive가 는다. 대응: feedback은 triage 우선순위만 올리고, 실제 issue 여부는 investigation으로 판정한다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].
- **임의 category 난립.** agent가 category를 멋대로 만들면 출력을 평가·신뢰하기 어렵다. 대응: 사전 정의 taxonomy로 제약하고, 팀별 우선순위는 Agent Overview에서 표현한다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].
- **over-broad main agent → fix 불안정.** 한 agent가 scan·grouping·issue·eval·fix를 한 pass에 다 하면 fix가 부실해진다. 대응: main은 issue/eval artifact까지만, fix는 `needs_fix`로 별도 agent에 위임 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].
- **매번 zero에서 시작.** memory가 없으면 같은 issue를 중복 surface하고 팀 선호를 잊는다. 대응: Agent Overview를 instruction+memory layer로 유지하고, user action(resolve/close/evaluator 생성)을 일반화해 User Preferences 섹션을 갱신한다. existing Issue Board를 fetch해 중복을 피하고 기존 issue에 evidence를 더한다 [src: how-we-built-langsmith-engine-our-agent-for-improving-agents].

벤더가 인용한 효과(예: "수천 trace에 영향을 준 issue 해결", 특정 팀 사례)는 **보고된 결과(reported)**로만 취급하라. 우리 커널의 readiness gate를 정당화하는 normative 근거로 쓰지 않는다.

## Worked Example

블로그가 든 시나리오를 패턴 관점으로 따라간다(이는 **보고된 사례**다) [src: introducing-langsmith-engine]. customer support bot이 있고, 사용자들이 구독 취소를 묻는 trace 클러스터가 있다. agent는 응답하지만 online eval이 실패로 채점하고 user feedback이 부정적이다. latency는 정상이라 시스템 알림은 안 울렸다 — 즉 전통적 모니터링의 사각지대다.

1. **signal 감지.** Engine은 explicit error(tool 실패·timeout), online evaluator 실패, trace anomaly(latency spike·token blowout·예상 밖 step 수), 부정적 user feedback, "agent가 답하도록 설계되지 않은 질문" 같은 비정상 행동을 감시한다 [src: introducing-langsmith-engine]. 여기서는 eval 실패 + 부정 feedback이 신호다.
2. **clustering → named issue.** 여러 trace에 걸친 패턴을 발견하면 개별로 surface하지 않고 하나의 이름 붙은 issue로 묶는다: "Agent fails to handle subscription cancellation requests accurately." severity(high, 이번 주 support 세션의 12%), timeline(4일 전 시작, 최근 배포와 상관), evidence trace 링크를 함께 보인다 [src: introducing-langsmith-engine].
3. **root cause(코드 연결 시).** repo가 연결되면 관련 코드를 읽어 원인을 짚는다 — cancellation tool description이 모호해, 사용자가 옵션만 물어도 agent가 취소를 시도한다. Engine은 tool description을 고치는 targeted PR을 draft한다 [src: introducing-langsmith-engine].
4. **세 가지 resolution action.** issue마다 (a) PR 열기, (b) 이 issue에 정확히 scoped된 custom online evaluator 제안 — 재발하면 issue가 자동 resurface, (c) 실패 trace를 per-example criteria와 함께 offline eval dataset으로 끌어오기 [src: introducing-langsmith-engine].
5. **루프 닫기.** production에 도달했던 실패가 그것을 막는 test case가 된다. fix를 confirm할 때 동시에 미래를 감시하는 evaluator를 생성하므로, 이미 해결한 issue들이 eval suite를 더 완전하게 만들고 다음 개선을 더 견고하게 한다 [src: introducing-langsmith-engine].

우리 Store OS로의 매핑: 권한·격리·룰엔진 결정성은 프롬프트가 아니라 `test/`가 강제한다는 원칙과 정합한다. Engine 패턴 중 차용 가치가 높은 것은 **assertion 기반 regression promotion**과 **`test_evaluator` 식 사전 검증**이다 — production 실패를 offline 테스트로 승격하기 전에 evaluator가 실제로 그 실패를 잡는지 확인하는 게이트. 단, fix 자동 merge는 review/merge를 사람이 쥐는 원칙(사람은 review·merge만)을 유지한다 [src: introducing-langsmith-engine]. eval→promotion의 정본 메커니즘과 게이트 정의는 Part 8의 해당 챕터를 따른다.

## 근거 (Sources)
- [src: introducing-langsmith-engine]
- [src: how-we-built-langsmith-engine-our-agent-for-improving-agents]
