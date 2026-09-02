```json
{
  "id": "HB-01-agent-anatomy",
  "title": "에이전트란 무엇인가: Agent = Model + Harness",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-01",
  "chapter": "CH-01",
  "topic_tags": [
    "loop_engineering"
  ],
  "local_contract_refs": [],
  "source_refs": [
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

# 에이전트란 무엇인가: Agent = Model + Harness

이 챕터는 핸드북 전체가 딛고 서는 토대 멘탈모델을 세운다. 한 문장으로 시작하자: **Agent = Model + Harness**. 모델은 지능을 담고, harness는 그 지능을 일하는 엔진으로 바꾼다 [src: the-anatomy-of-an-agent-harness]. 이 등식을 진지하게 받아들이면, 에이전트를 짠다는 것은 "더 똑똑한 모델을 고르는 일"이 아니라 "모델 지능 주위에 시스템을 설계하는 일(harness engineering)"이 된다. 이후 모든 챕터(도구 설계, 컨텍스트 관리, 오케스트레이션, 검증 루프)는 이 등식의 우변을 펼친 것이다.

## 핵심 개념 (Mental Model)

**harness의 정의**: harness는 모델 자신이 아닌 모든 코드·설정·실행 로직이다 [src: the-anatomy-of-an-agent-harness]. 저자의 표현을 그대로 옮기면 "If you're not the model, you're the harness" — 모델이 아니면 전부 harness다 [src: the-anatomy-of-an-agent-harness]. raw 모델은 에이전트가 아니다. harness가 모델에게 상태(state), 도구 실행(tool execution), 피드백 루프(feedback loop), 강제 가능한 제약(enforceable constraints)을 줄 때 비로소 에이전트가 된다 [src: the-anatomy-of-an-agent-harness].

**왜 raw 모델은 에이전트가 아닌가 — 모델 primitive에서 거꾸로 유도**: 모델은 (대부분) 텍스트·이미지·오디오·비디오를 입력받아 텍스트를 출력한다. 그게 전부다. out of the box 상태에서 모델은 다음을 할 수 없다 [src: the-anatomy-of-an-agent-harness]:

- 상호작용을 가로질러 durable state를 유지
- 코드 실행
- 실시간 지식 접근
- 환경을 셋업하고 패키지를 설치해 작업 완료

이 네 가지는 전부 **harness 레벨 기능**이다 [src: the-anatomy-of-an-agent-harness]. LLM의 구조 자체가, 유용한 일을 시키려면 모델을 감싸는 어떤 기계장치(machinery)를 요구한다. 가장 익숙한 예: "채팅" UX를 얻으려고 우리는 모델을 while loop로 감싸 이전 메시지를 추적하고 새 user 메시지를 append한다 — 이 글을 읽는 누구나 이미 이 harness를 써 봤다 [src: the-anatomy-of-an-agent-harness]. 핵심 아이디어는 **원하는 에이전트 행동을 harness의 실제 기능으로 변환**하는 것이다 [src: the-anatomy-of-an-agent-harness].

**유도 패턴(이 핸드북의 골격)**: harness의 각 컴포넌트는 임의로 존재하지 않는다. 저자는 명시적 패턴을 제시한다 [src: the-anatomy-of-an-agent-harness]:

> 우리가 원하는(또는 고치고 싶은) 행동 → 모델이 그것을 달성하도록 돕는 harness 설계.

이 "behavior → harness design" 매핑이 멘탈모델의 엔진이다. harness engineering은 사람이 유용한 prior를 주입해 에이전트 행동을 유도하는 일이며, 모델이 강해질수록 harness는 이전엔 불가능했던 작업을 완성하도록 모델을 외과적으로(surgically) 확장·교정하는 데 쓰인다 [src: the-anatomy-of-an-agent-harness].

**harness가 포함하는 것(경계 정의)** [src: the-anatomy-of-an-agent-harness]:

| harness 컴포넌트 | 무엇 | 어떤 모델 결핍을 메우나 |
|---|---|---|
| System Prompts | 행동 prior 주입 | 기본값/제약 부재 |
| Tools / Skills / MCP + descriptions | 외부 행동 능력 + 진입점 | 코드 실행/외부 접근 불가 |
| Bundled Infrastructure | filesystem, sandbox, browser | 실행할 장소·관찰 수단 부재 |
| Orchestration Logic | subagent spawning, handoffs, model routing | 단일 컨텍스트·단일 호출 한계 |
| Hooks / Middleware | compaction, continuation, lint check 등 결정론적 실행 | 비결정적 출력·context rot |

## 아키텍처 다이어그램 (mermaid/ascii)

모델 primitive에서 각 harness 컴포넌트가 어떤 결핍에서 유도되는지를 한 그림으로:

```mermaid
flowchart TB
    M["MODEL (primitive)\n텍스트 in → 텍스트 out\nweights + 현재 context만 안다"]

    subgraph H["HARNESS (model이 아닌 모든 것)"]
        SP["System Prompts\n→ 행동 prior"]
        T["Tools / Skills / MCP + descriptions\n→ 행동 능력 · 진입점"]
        INFRA["Bundled Infra:\nfilesystem · sandbox · browser\n→ 실행 장소 · 관찰"]
        ORCH["Orchestration:\nsubagent · handoff · model routing\n→ 단일 컨텍스트 돌파"]
        HOOK["Hooks / Middleware:\ncompaction · continuation · lint\n→ 결정론 · context 보호"]
    end

    DEF1["결핍: durable state 없음"] -->|filesystem + git| INFRA
    DEF2["결핍: 코드 실행 불가"] -->|bash + sandbox| T
    DEF3["결핍: 실시간 지식 불가"] -->|web search + MCP/Context7 + memory| T
    DEF4["결핍: long-horizon 비일관"] -->|Ralph loop + planning + self-verify| HOOK
    DEF5["결핍: context rot"] -->|compaction · tool offload · skills| HOOK

    M --> H
    H -->|모델 지능을 일로 변환| AGENT["AGENT = Model + Harness"]
```

ReAct 실행 루프(에이전트의 심장)를 ascii로:

```
  ┌───────────────────────────────────────────────┐
  │  while (not done):                             │
  │    reason   ── 모델: 다음 행동 추론           │
  │      │                                         │
  │    act      ── tool call (bash, fs, browser…) │  ← harness가 실행
  │      │                                         │
  │    observe  ── 결과/로그/test/screenshot 관찰 │  ← harness가 제공
  │      │                                         │
  │    (hook)   ── compaction? continuation? test?│  ← harness가 가로챔
  └──────┴────────────────────────────────────────┘
   상태는 filesystem에 durable하게 적재 (세션·context window 가로질러)
```

ReAct loop는 모델이 추론 → 도구 호출로 행동 → 결과 관찰 → 반복하는 while loop이며, harness는 자기가 로직을 가진 도구만 실행할 수 있다 [src: the-anatomy-of-an-agent-harness]. 이 제약이 바로 다음 절의 "범용 도구 bash"를 유도한다.

## 코드 워크스루 (annotated)

소스 article은 구체 코드(시그니처/클래스)를 제공하지 않는다. 따라서 아래는 article에 서술된 패턴을 드러내는 **의사코드(pseudocode)** 다. LangChain/deepagents의 정확한 API 시그니처는 이 소스에 없으므로 **공식 docs 캐싱 필요(discovery-only)** 로 플래그한다.

```python
# === 의사코드 (article 패턴 기반) ===
# Agent = Model + Harness 를 코드로 드러낸다.

def run_agent(goal, harness):
    # [1] 모델은 primitive: 텍스트 in → 텍스트 out 만 한다.
    #     상태/도구/관찰은 전부 harness가 둘러싼다. [src: ...article.md]
    context = harness.system_prompts()          # 행동 prior 주입
    context += harness.load_memory()            # AGENTS.md 등 agent start 시 주입 [src]

    while not harness.is_done(goal):
        # [2] reason: 모델이 다음 행동을 추론 (ReAct) [src: ...article.md]
        action = model.decide(context)

        # [3] act: harness가 도구를 '실제로' 실행한다.
        #     harness는 자기가 로직을 가진 도구만 실행 가능 →
        #     그래서 bash를 범용 도구로 제공해 모델이 스스로 도구를 만들게 한다. [src]
        if action.is_bash():
            result = harness.sandbox.exec(action.cmd)   # 로컬 아닌 sandbox에서 격리 실행 [src]
        else:
            result = harness.tools[action.name](action.args)

        # [4] observe: harness가 관찰 수단을 제공 (logs/screenshots/test runner)
        #     → self-verification loop 형성 [src: ...article.md]
        context += harness.observe(result)

        # [5] hook/middleware: 결정론적 개입 지점
        if harness.context_near_full(context):
            context = harness.compact(context)          # compaction: 요약·offload [src]
        if action.tool_output_too_large(result):
            context = harness.offload_to_fs(result)     # head/tail만 유지, 전체는 fs로 [src]

        # [6] continuation hook: 모델의 조기 종료(early stopping)를 가로챈다.
        if model.tries_to_exit() and not harness.goal_met(goal):
            context = harness.ralph_reinject(goal)      # 깨끗한 context에 원래 prompt 재주입 [src]

    return harness.collect_results()  # 결과는 filesystem에 durable하게 남아 있음 [src]
```

주석 포인트:

- **[3]** 핵심 통찰: harness가 미리 만든 도구만 실행 가능하다는 제약 → 모든 행동마다 도구를 빌드하게 만드는 대신 **bash 같은 범용 도구를 줘서 모델이 코드를 작성·실행해 스스로 도구를 만들게 한다** [src: the-anatomy-of-an-agent-harness]. 이게 "모델에게 컴퓨터를 준다(giving models a computer)"는 의미다 [src: the-anatomy-of-an-agent-harness].
- **[3] sandbox**: 모델 생성 코드를 로컬에서 돌리는 건 위험하고 스케일이 안 된다. sandbox는 안전·격리 실행을 주고, allow-list/network isolation으로 보안을 더하며, 온디맨드 생성·fan-out·teardown으로 스케일을 푼다 [src: the-anatomy-of-an-agent-harness].
- **[5]** tool call offloading은 큰 도구 출력의 head/tail 토큰만 임계값 위로 유지하고 전체 출력은 filesystem으로 offload해, 필요 시 모델이 다시 접근하게 한다 [src: the-anatomy-of-an-agent-harness].
- **[6] Ralph loop**는 모델의 exit 시도를 hook으로 가로채 깨끗한 context window에 원래 prompt를 재주입함으로써 완료 목표를 향해 계속 일하도록 강제한다 — 각 iteration이 fresh context로 시작하되 이전 iteration의 상태를 filesystem에서 읽기 때문에 가능하다 [src: the-anatomy-of-an-agent-harness].

도구/Skills 설계의 깊은 논의는 CH-03, 컨텍스트 관리(compaction/offload/skills)는 CH-04, 오케스트레이션/subagent는 CH-05 참조(존재 챕터 기준).

## 결정 표 · Use-When / Avoid-When

article이 유도한 각 harness 컴포넌트를 "언제 추가/제거할지" 표로 정리한다. 모든 항목 근거: [src: the-anatomy-of-an-agent-harness].

| harness 컴포넌트 | 어떤 결핍을 메우나 | Use-When | Avoid-When |
|---|---|---|---|
| Filesystem (+ git) | durable state·collaboration 부재 | 세션 가로질러 작업 persist, 멀티 에이전트 협업(공유 ledger), context에 안 들어가는 데이터 offload | 단발성 1-shot 응답, 상태가 전혀 필요 없는 변환 작업 |
| Bash + code exec | 고정 도구셋 한계 | 사전에 모든 도구를 설계할 수 없는 자율 문제해결 | 좁고 안전 임계가 높은 도메인에서 임의 코드 실행이 위험할 때(allow-list 필요) |
| Sandbox + default tooling | 실행 장소·안전·관찰 부재 | 모델 생성 코드 격리 실행, 스케일 fan-out, browser/test runner로 self-verify | 신뢰된 read-only 조회만 하는 경량 에이전트 |
| Memory (AGENTS.md) + Web Search/MCP | 지식 cutoff·세션 망각 | 최신 라이브러리 버전·실시간 데이터, 세션 간 continual learning | context window가 이미 빡빡하고 외부 지식이 무관할 때 |
| Compaction / Tool offload / Skills | context rot | 긴 대화·대형 도구 출력·많은 도구/MCP 로드로 성능 저하 시 | 짧은 작업이라 context가 절대 안 차는 경우(오버헤드만 늘어남) |
| Ralph loop / Planning / Self-verify | early stopping·long-horizon 비일관 | 여러 context window를 가로지르는 복잡·장기 작업 | 단순·단일 패스 작업(불필요한 재주입은 비용·혼란) |

**경계를 나누는 기준(model vs harness)**: 저자는 경계를 가르는 messy한 방법이 많다고 인정하면서도, "모델이 아니면 harness"가 가장 깨끗한 정의라고 본다 — 그것이 우리를 **모델 지능 주위에 시스템을 설계**하도록 강제하기 때문이다 [src: the-anatomy-of-an-agent-harness]. 실무 휴리스틱: 어떤 능력이 모델 weights/context 안에서 나오면 model, 그 능력을 가능케 하는 바깥의 코드·설정·실행 로직이면 harness다.

## Failure Modes & Troubleshooting

article에서 직접 유도되는 실패 양상과 대응:

- **Context Rot(컨텍스트 부패)**: context window가 찰수록 모델의 추론·작업 완성 능력이 저하된다 [src: the-anatomy-of-an-agent-harness]. → 증상: 긴 세션 후반에 품질 급락. 대응: compaction(요약·offload), tool call offloading(head/tail만 유지), Skills의 progressive disclosure로 시작 시 컨텍스트 보호 [src: the-anatomy-of-an-agent-harness].
- **Context window 초과 시 API error**: compaction 없이 대화가 window를 넘으면 API가 에러를 낼 수 있다 — 좋지 않다 [src: the-anatomy-of-an-agent-harness]. → 대응: harness가 compaction 전략을 반드시 가져야 한다.
- **Tool 출력 노이즈**: 큰 도구 출력이 유용한 정보 없이 컨텍스트를 어지럽힌다 [src: the-anatomy-of-an-agent-harness]. → 대응: 전체 출력은 filesystem으로 offload, 컨텍스트엔 head/tail만.
- **시작 시 도구/MCP 과적재**: 너무 많은 도구·MCP 서버가 agent start에 로드되면 작업을 시작하기도 전에 성능이 저하된다 [src: the-anatomy-of-an-agent-harness]. → 대응: Skills(progressive disclosure)로 front-matter만 먼저 노출.
- **Early stopping / 분해 실패 / long-horizon 비일관**: 오늘의 모델은 조기 종료, 복잡 문제 분해 곤란, 여러 context window를 가로지르며 일관성 상실의 문제를 겪는다 [src: the-anatomy-of-an-agent-harness]. → 대응: filesystem+git으로 진행 추적, Ralph loop로 계속 진행 강제, planning(plan 파일)과 self-verification(테스트 hook)으로 궤도 유지.
- **로컬 실행 위험·스케일 부재**: 에이전트 생성 코드를 로컬에서 돌리면 위험하고, 단일 로컬 환경은 대규모 워크로드로 확장되지 않는다 [src: the-anatomy-of-an-agent-harness]. → 대응: sandbox(allow-list·network isolation·온디맨드).
- **Harness 과적합(co-evolution side effect)**: 모델이 특정 harness와 함께 post-train되면 도구 로직 변경 시 성능이 나빠질 수 있다(예: apply_patch 도구 로직) [src: the-anatomy-of-an-agent-harness]. 단, **모델이 post-train된 harness가 당신 작업에 최적이라는 보장은 없다** — Terminal Bench 2.0에서 Claude Code의 Opus 4.6이 다른 harness의 Opus 4.6보다 한참 낮게 나온 것이 보고되었고(reported), 저자 팀은 harness만 바꿔 코딩 에이전트를 Top 30→Top 5로 끌어올렸다고 보고했다(reported) [src: the-anatomy-of-an-agent-harness]. → 시사점: 당신 작업에 맞춰 harness를 최적화할 여지가 크다.

## Worked Example

**목표**: "이 레포의 실패하는 테스트를 고쳐 모든 테스트를 green으로 만들어라"라는 장기 작업을 자율 에이전트에게 시킨다. behavior → harness design 패턴으로 거꾸로 설계해 보자 [src: the-anatomy-of-an-agent-harness].

1. **원하는 행동**: 코드를 읽고·수정하고·검증하며 여러 차례에 걸쳐 진행. → **filesystem(+git)** 을 둔다. 워크스페이스에서 코드/문서를 읽고, 중간 산출물을 적재하며, 세션을 넘어 상태를 유지하고, git으로 롤백·브랜치한다 [src: the-anatomy-of-an-agent-harness].
2. **원하는 행동**: 미리 정의하지 않은 임의 수정·명령 실행. → **bash 범용 도구**를 준다. 모델이 코드를 작성·실행해 스스로 필요한 도구를 만든다 [src: the-anatomy-of-an-agent-harness].
3. **안전·관찰**: 임의 코드를 로컬이 아닌 곳에서 안전하게. → **sandbox**(allow-list, network isolation, 온디맨드)와 **default tooling**(언어 런타임, git/test CLI, browser)을 제공한다 [src: the-anatomy-of-an-agent-harness].
4. **자기검증**: 고친 뒤 맞는지 확인. → test runner·logs·screenshots로 **self-verification loop**를 만든다. hook이 사전 정의된 테스트 스위트를 돌리고 실패 시 에러 메시지와 함께 모델로 loop back 한다 [src: the-anatomy-of-an-agent-harness].
5. **장기 일관성**: 작업이 여러 context window를 넘긴다. → **planning**(plan 파일)으로 목표를 단계로 분해하고, **Ralph loop** hook으로 조기 종료를 가로채 깨끗한 context에 목표를 재주입한다. 각 iteration은 filesystem에서 이전 상태를 읽어 이어간다 [src: the-anatomy-of-an-agent-harness].
6. **context 위생**: 로그·도구 출력이 컨텍스트를 채운다. → **compaction**과 **tool call offloading**, 그리고 도구가 많으면 **Skills**로 progressive disclosure [src: the-anatomy-of-an-agent-harness].

결과적으로 동일한 모델이라도, 이 harness들을 조립하면 raw 모델이 못 하던 "장기·자율·검증된 작업"을 해내는 에이전트가 된다. **모델은 지능을 담고, harness가 그 지능을 유용하게 만든다** [src: the-anatomy-of-an-agent-harness]. 그리고 모델이 더 강해져 planning·self-verification·long-horizon 일관성을 native로 잘하게 되면 일부 harness 기능은 모델로 흡수되겠지만, prompt engineering이 여전히 가치 있듯 harness engineering도 계속 유용할 것이다 — 잘 구성된 환경·올바른 도구·durable state·검증 루프는 base 지능과 무관하게 모든 모델을 더 효율적으로 만든다 [src: the-anatomy-of-an-agent-harness].

## 근거 (Sources)
- [src: the-anatomy-of-an-agent-harness] — Vivek Trivedy, "The Anatomy of an Agent Harness" (LangChain, 2026). Agent = Model + Harness 정의, harness 컴포넌트 목록, behavior→harness 유도 패턴, filesystem/bash/sandbox/memory/compaction/Ralph loop/planning/self-verification, model-harness co-evolution 및 Terminal Bench 2.0 reported 수치.

> 플래그(discovery-only): deepagents/LangChain의 정확한 API 시그니처·클래스·CLI 파라미터는 본 소스에 없다. 구현 시 **공식 docs 캐싱 필요**. docs.langchain.com 링크는 discovery 전용으로 API/보안/구현 근거 인용 금지.
