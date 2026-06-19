```json
{
  "id": "HB-02-loop-engineering",
  "title": "Loop Engineering(loopcraft): Observe·Decide·Act·Learn 루프 스택",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-01",
  "chapter": "CH-02",
  "topic_tags": [
    "loop_engineering"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/the-art-of-loop-engineering/article.md",
      "url": "https://www.langchain.com/blog/the-art-of-loop-engineering",
      "title": "the-art-of-loop-engineering",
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

# Loop Engineering(loopcraft): Observe·Decide·Act·Learn 루프 스택

CH-01에서 우리는 harness를 "모델이 아닌 모든 것"으로 정의했다 — 모델은 지능을 담고, harness는 그 지능을 쓸모 있게 만드는 시스템이다 [src: the-anatomy-of-an-agent-harness]. 이 챕터는 그 harness의 **심장**이 무엇인지 보인다. 정답은 "루프(loop)"다. 에이전트의 핵심 알고리즘은 단순하다: 모델에 context를 주고, 끝날 때까지 루프 안에서 tool을 호출하게 둔다 [src: the-art-of-loop-engineering]. 그러나 그 단순한 루프 하나로는 신뢰할 수 있는 일을 하지 못한다. loop engineering(loopcraft)은 루프를 **쌓아(stack)** 더 효과적인 에이전트를 만드는 기술이다 [src: the-art-of-loop-engineering].

## 핵심 개념 (Mental Model)

핵심 멘탈 모델은 하나다: **에이전트의 가치는 모델 자체가 아니라, 모델 둘레에 쌓은 루프들에 있다.** Steipete, Boris, Andrej 같은 리더들이 모두 같은 결론에 도달했다 — 에이전트의 잠재력은 그 둘레에 만든 루프에 있다 [src: the-art-of-loop-engineering].

이 핸드북은 소스의 4-레벨 스택을 **Observe·Decide·Act·Learn**(관측·결정·행동·학습)이라는 단계 어휘로 다시 읽는다. 소스가 부르는 이름과 매핑하면:

- **Act(행동)** = Loop 1, the agent loop. 모델이 task가 끝날 때까지 반복해서 tool을 호출한다. 일을 **자동화**한다 [src: the-art-of-loop-engineering].
- **Decide/Verify(결정·검증)** = Loop 2, the verification loop. grader가 출력을 rubric에 대해 채점하고, 미달이면 feedback과 함께 모델로 되돌린다. **품질·정확성**을 보장한다 [src: the-art-of-loop-engineering].
- **Observe/Trigger(관측·기동)** = Loop 3, the event-driven loop. 이벤트(새 문서 도착, 스케줄, webhook)가 발화하면 에이전트가 돈다. 에이전트는 수동 호출 대상이 아니라 더 큰 시스템 안에서 **계속 도는 컴포넌트**가 된다 [src: the-art-of-loop-engineering].
- **Learn(학습)** = Loop 4, the hill climbing loop. 매 실행이 남기는 trace를 분석 에이전트가 읽어 harness 구성 자체를 개선한다. 일이 아니라 **개선을 자동화**한다 [src: the-art-of-loop-engineering].

### 암묵적 루프는 왜 degrade하는가

"모델을 while loop로 감싸 메시지를 추적하는" 것 — 즉 채팅 UX — 은 누구나 이미 써본 가장 단순한 harness다 [src: the-anatomy-of-an-agent-harness]. 이 암묵적 루프가 production에서 무너지는 이유는 소스가 명시한 model의 구조적 한계에서 나온다:

1. **검증 없음 → 일관성 붕괴.** agent loop는 일을 끝내지만 첫 패스에서 항상 정확·일관하지는 않다 [src: the-art-of-loop-engineering]. 검증 단계가 암묵적이면(=사람 머릿속에만 있으면) 깨진 링크, 실패한 CI, 요청 범위를 벗어난 diff 같은 오류군이 그대로 통과한다 [src: the-art-of-loop-engineering].
2. **Context Rot.** context window가 차오를수록 모델은 추론·작업 완수가 나빠진다 [src: the-anatomy-of-an-agent-harness]. 단계가 분리되지 않은 한 덩어리 루프는 context를 무한히 쌓아 성능을 깎는다. 그래서 harness는 compaction, tool call offloading, skills(progressive disclosure) 같은 전략으로 context를 관리해야 한다 [src: the-anatomy-of-an-agent-harness].
3. **Early stopping·장기 비일관성.** 오늘날 모델은 조기 종료, 복잡 문제 분해 실패, 여러 context window를 가로지르는 작업에서의 비일관성을 겪는다 [src: the-anatomy-of-an-agent-harness]. 명시적 루프(planning + self-verification + 지속 state)가 없으면 장기 작업이 무너진다.

요컨대 단계를 **명시화**하는 이유는 미학이 아니라 각 degrade 모드에 대응하는 hook을 끼울 자리를 만들기 위함이다.

## 아키텍처 다이어그램 (mermaid/ascii)

소스의 핵심 통찰은, 바깥 루프의 되돌림 화살표가 단지 맨 위로 가는 게 아니라 **안쪽으로 손을 뻗어 agent loop를 직접 갱신**한다는 점이다. 바깥 루프 한 사이클이 안쪽 루프들을 더 효과적으로 만든다 [src: the-art-of-loop-engineering].

```mermaid
flowchart TB
    subgraph L4["Learn · Loop 4: Hill Climbing"]
      direction TB
      T[(traces)] --> AN[analysis agent]
      AN -->|harness 구성 rewrite| CFG[prompt / tool / grader 개선]
    end

    subgraph L3["Observe · Loop 3: Event-Driven"]
      EV[event: 문서도착 / cron / webhook] --> RUN[agent run]
    end

    subgraph L2["Decide · Loop 2: Verification"]
      OUT[agent output] --> G{grader: rubric 통과?}
      G -->|fail + feedback| BACK[모델로 재투입]
      G -->|pass| DONE[승인]
    end

    subgraph L1["Act · Loop 1: Agent"]
      M[model] -->|tool call| TOOLS[(tools)]
      TOOLS -->|observe| M
    end

    RUN --> M
    BACK --> M
    DONE --> T
    CFG -.->|직접 갱신| M
    CFG -.->|직접 갱신| G
```

ASCII로 같은 관계(중첩과 되먹임):

```
[ Observe ]  event ──► run
      │
      ▼
  ┌────────────────────────────── Act (agent loop) ──────────────────┐
  │  model ──tool call──► tools ──observe──► model ──► ...           │
  └───────────────────────────┬──────────────────────────────────────┘
                              ▼ output
                       [ Decide ] grader vs rubric
                         fail──► feedback ──► (다시 Act)
                         pass──► 승인 ──► trace 기록
                                                  │
                                                  ▼
                                        [ Learn ] trace 분석
                                          └─► prompt/tool/grader를
                                              *안쪽 루프에 직접* 패치
```

## 코드 워크스루 (annotated)

> 주의: 아래 식별자 중 `create_agent`, `RubricMiddleware`, `after_agent` hook은 소스에 이름으로 등장한다 [src: the-art-of-loop-engineering]. 그러나 소스는 이들의 **정확한 시그니처/파라미터를 제공하지 않는다**. 아래 코드는 소스가 묘사한 패턴을 드러내는 **의사코드(pseudocode)**다. 정확한 인자·반환 타입은 공식 docs 캐싱이 필요하다(discovery-only).

```python
# === Act · Loop 1: agent loop ===
# 소스: "모델에 context를 주고 끝날 때까지 tool을 루프로 호출".
# create_agent에 모델과 tool을 꽂으면 동작하는 agent loop가 나온다.
agent = create_agent(model=any_supported_model, tools=[clone_repo, read_file,
                                                       write_doc, open_pr])
# docs writer 예시: 문서 개선 요청을 받아 계획·초안을 짜고,
# repo clone → 파일 read → 문서 write → PR open 까지 tool로 수행한다.
#   [src: the-art-of-loop-engineering] (시그니처는 docs 캐싱 필요)

# === Decide · Loop 2: verification loop ===
# grader를 추가한다. 출력을 rubric에 대해 채점하고, 미달이면 feedback과 함께
# 모델로 되돌린다. grader는 deterministic 이거나 agentic(LLM-as-judge) 일 수 있다.
verified = RubricMiddleware(rubric=docs_rubric)        # 이 패턴을 다루는 primitive
# 또는 동등하게 create_agent의 after_agent hook으로 직접 배선할 수도 있다:
#   agent = create_agent(..., after_agent=run_grader)
# docs writer grader가 채점하는 항목(소스 명시):
#   - 모든 link 가 resolve 되는가
#   - 모든 CI check 가 통과하는가
#   - diff 가 실제 요청 범위로 한정되는가
#   → 이 오류군은 수동 리뷰 없이 잡힌다.
#   [src: the-art-of-loop-engineering] (시그니처는 docs 캐싱 필요)

# === Observe · Loop 3: event-driven loop ===
# 에이전트를 수동 호출하지 않는다. 이벤트가 발화하면 run 한다.
# 소스 예: #docs-plz Slack 채널에 메시지가 오면 docs agent 가 발화.
# 트리거 인프라는 cron schedule / webhook / Fleet channel 로 구현.
on_event("slack:#docs-plz", trigger=agent)             # 채널/스케줄 = event source
#   [src: the-art-of-loop-engineering] (구체 API는 docs 캐싱 필요)

# === Learn · Loop 4: hill climbing loop ===
# 매 run 은 trace 를 남긴다(모델 행위, tool 호출, grader feedback 등).
# 분석 에이전트를 trace 위에 돌려, 여러 trace 가 같은 문제를 시그널하면
# 문제의 prompt/tool 변경을 요청하는 issue 를 연다.
issues = analysis_agent.over(traces)                   # trace 분석 → 발견
for finding in issues:
    propose_harness_patch(finding)   # prompt/tool/grader 를 *안쪽 루프에 직접* 갱신
#   핵심: 되돌림 화살표가 맨 위로 가지 않고 agent loop 안으로 들어가 직접 고친다.
#   [src: the-art-of-loop-engineering]
```

Long-horizon 작업을 버티게 하는 보조 패턴들도 harness 레벨에서 같은 루프 사고로 배선된다. **Ralph Loop**는 모델의 종료 시도를 hook으로 가로채, 깨끗한 context window에 원래 prompt를 재주입해 완료 목표에 도달할 때까지 작업을 강제 지속시킨다 — filesystem이 이전 iteration의 state를 읽어오기 때문에 가능하다 [src: the-anatomy-of-an-agent-harness]. **self-verification**은 hook이 사전 정의된 test suite를 돌려 실패 시 에러 메시지와 함께 모델로 되돌리는, Decide 루프의 코딩 변종이다 [src: the-anatomy-of-an-agent-harness].

## 결정 표 · Use-When / Avoid-When

| 루프(단계) | 무엇을 하나 | 임팩트 | 소스가 든 primitive | Use-When | Avoid-When |
| --- | --- | --- | --- | --- | --- |
| Act · agent loop | 모델이 task 완료까지 tool 반복 호출 | 일을 자동화 | create_agent + 임의 지원 모델 [src: the-art-of-loop-engineering] | 실세계 행동(파일/PR/DB)이 필요한 모든 에이전트 | 단발 텍스트 응답이면 과설계 |
| Decide · verification loop | rubric 채점, 미달 시 feedback 재투입 | 품질·정확성 보장 | RubricMiddleware 또는 after_agent hook [src: the-art-of-loop-engineering] | 일관성이 속도보다 중요할 때(대부분 production) | 지연·비용이 치명적이고 오류가 무해할 때 |
| Observe · event-driven loop | 이벤트가 run을 발화, 실시스템 갱신 | 대규모 자동화 | cron/webhook 트리거, Fleet channel [src: the-art-of-loop-engineering] | 백그라운드 상시·proactive 동작이 필요할 때 | 사용자 동기 호출만으로 충분할 때 |
| Learn · hill climbing loop | trace 분석으로 harness 구성 개선 | harness 개선 | 분석 에이전트(trace 위 실행) [src: the-art-of-loop-engineering] | 충분한 production trace가 쌓이고 가치를 복리로 키울 때 | trace가 없거나(콜드스타트) 한 번 쓰고 버릴 에이전트 |

소스의 핵심 트레이드오프 한 줄: **verification을 추가하면 run당 지연·비용이 늘지만, 품질이 속도보다 중요한 대부분의 production에서는 그만한 값을 한다** [src: the-art-of-loop-engineering].

### Human-in-the-loop는 모든 단계에 끼운다

자동화가 사람을 루프에서 빼는 것을 뜻하지 않는다. 자동 grader는 링크가 resolve되는지는 검사하지만, framing이 청중에 안 맞는다는 건 사람만 알아챈다 [src: the-art-of-loop-engineering]. 소스가 든 네 지점:

1. Act 루프 — 민감 행동/tool 호출 전에 사람 입력을 요구.
2. Decide 루프 — 민감 워크플로에서는 사람이 grader 역할.
3. application(Observe) 루프 — 출력을 사용자에 반환하기 전 사람이 승인.
4. Learn 루프 — harness 개선을 배포 전 사람 리뷰로 통과 [src: the-art-of-loop-engineering].

금융 거래·DB 작업 같은 민감 행동에는 live human review가 필수다 [src: the-art-of-loop-engineering].

## Failure Modes & Troubleshooting

| 증상 | 근본 원인(소스 근거) | 처방 |
| --- | --- | --- |
| 출력이 매 run마다 들쭉날쭉, 깨진 링크/범위 벗어난 diff가 새어나감 | Decide 루프 부재 — agent loop는 첫 패스에서 정확·일관을 보장하지 않음 [src: the-art-of-loop-engineering] | rubric grader(deterministic 또는 LLM-as-judge)를 추가하고 fail 시 feedback 재투입 [src: the-art-of-loop-engineering] |
| 작업이 길어질수록 추론이 나빠지고 헛돈다 | Context Rot — context window가 차면 모델 성능 저하 [src: the-anatomy-of-an-agent-harness] | compaction(요약·offload), tool call offloading(head/tail만 유지, 전체는 filesystem), skills의 progressive disclosure [src: the-anatomy-of-an-agent-harness] |
| 큰 tool 출력이 context를 노이즈로 채움 | tool 출력이 임계 토큰을 넘겨 무용 정보로 clutter [src: the-anatomy-of-an-agent-harness] | tool call offloading: head/tail 토큰만 남기고 전체는 filesystem에 두어 필요 시 접근 [src: the-anatomy-of-an-agent-harness] |
| 에이전트가 복잡 작업을 끝내기 전에 조기 종료 | early stopping, 분해 실패, context window 간 비일관성 [src: the-anatomy-of-an-agent-harness] | filesystem+git으로 state 지속, Ralph Loop로 종료 가로채 prompt 재주입, plan 파일 + self-verification [src: the-anatomy-of-an-agent-harness] |
| 같은 종류 버그가 계속 재발 | Learn 루프 부재 — trace의 신호를 harness로 되먹이지 않음 [src: the-art-of-loop-engineering] | 분석 에이전트를 trace 위에 돌리고, 여러 trace가 같은 문제를 가리키면 prompt/tool 패치 issue를 연다 [src: the-art-of-loop-engineering] |
| 벤치마크에서 같은 모델이 harness에 따라 점수 차가 큼 | model+harness co-evolution overfitting; post-train된 harness가 곧 최적은 아님 [src: the-anatomy-of-an-agent-harness] | task에 harness를 맞춰 튜닝 — 소스는 harness만 바꿔 Terminal Bench 2.0 Top 30→Top 5를 reported [src: the-anatomy-of-an-agent-harness] |

> 진단 원칙(레포 규약과 정렬): 실패는 추측이 아니라 **trace/로그로** 짚는다. 모든 run이 trace를 남긴다는 사실이 Decide·Learn 루프의 1차 데이터 소스다 [src: the-art-of-loop-engineering].

## Worked Example

소스의 motivating example인 **internal docs agent**를 4단계 루프로 끝까지 따라가 보자 [src: the-art-of-loop-engineering].

1. **Observe.** `#docs-plz` Slack 채널에 "X 문서 개선해줘" 메시지가 도착한다. 이 channel이 event source가 되어 docs agent를 발화시킨다(수동 호출 아님) [src: the-art-of-loop-engineering].
2. **Act.** agent loop가 요청을 받아 계획·초안을 짜고 tool을 호출한다: repo clone → 파일 read → 문서 write → PR open [src: the-art-of-loop-engineering].
3. **Decide.** grader가 매 시도 후 테스트를 돌린다: 모든 link resolve, 모든 CI check 통과, diff가 요청 범위로 한정. 미달이면 feedback과 함께 모델로 되돌아가 다시 Act. 통과하면 승인 — 이 오류군은 수동 리뷰 없이 걸러진다 [src: the-art-of-loop-engineering]. 단, framing이 청중에 맞는지는 사람 reviewer가 본다 [src: the-art-of-loop-engineering].
4. **Learn.** 승인 여부와 무관하게 run은 trace를 남긴다. 분석 에이전트를 docs agent trace들 위에 돌려 이슈를 탐지하고, 여러 trace가 같은 문제를 시그널하면 문제의 prompt/tool 변경을 요청하는 issue를 연다 [src: the-art-of-loop-engineering]. 그 패치는 맨 위로 되돌아가는 게 아니라 **Act/Decide 루프 안으로 직접 들어가** 다음 run부터 더 잘 돌게 만든다 [src: the-art-of-loop-engineering].

**복리 효과.** 처음 세 루프는 일을 자동화하고, 네 번째는 개선을 자동화한다 [src: the-art-of-loop-engineering]. 바깥 루프 한 사이클마다 안쪽 루프가 더 효과적이 되므로, 시간이 갈수록 같은 모델로도 docs agent의 품질이 올라간다.

**다음 다리.** Learn 루프에서 가장 쉽게 개선되는 건 prompt·tool 구성이지만 그게 전부는 아니다 — open-weight 모델을 쓰면 trace/eval 결과를 신호로 RL fine-tuning에 먹일 수 있고, memory나 retrieved skill 같은 보조 context도 같은 방식으로 개선된다. **루프는 패턴이고, 무엇을 최적화할지는 당신이 정한다** [src: the-art-of-loop-engineering]. hill-climbing을 production trace로 본격적으로 굴리는 loopcraft의 심화는 CH-05를 참조하라. harness 컴포넌트(filesystem, sandbox, compaction 등)의 전체 해부는 CH-01과 이어진다.

## 근거 (Sources)
- [src: the-art-of-loop-engineering] — 4-레벨 루프 스택(agent/verification/event-driven/hill climbing), loopcraft, 되먹임이 안쪽 루프를 직접 갱신, docs agent worked example, human-in-the-loop 4지점, create_agent·RubricMiddleware·after_agent 패턴(이름만).
- [src: the-anatomy-of-an-agent-harness] — Agent=Model+Harness 정의, model의 구조적 한계, Context Rot·compaction·tool call offloading·skills, Ralph Loop·planning·self-verification, model+harness co-evolution과 harness 튜닝으로 보고된(reported) 벤치 개선.

> 캐싱 플래그(discovery-only): `create_agent`, `RubricMiddleware`, `after_agent` hook, cron/webhook/Fleet channel 트리거, 분석 에이전트(Engine)의 **정확한 시그니처·파라미터**는 배정 소스에 없다. 구현 전 공식 docs 캐싱 필요. docs.langchain.com 링크는 discovery 전용으로 API/보안/구현 근거로 인용 금지.
