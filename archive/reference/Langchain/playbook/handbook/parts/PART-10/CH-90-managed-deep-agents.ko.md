```json
{
  "id": "HB-90-managed-deep-agents",
  "title": "Managed Deep Agents: API-first 호스팅 런타임(운영)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-10",
  "chapter": "CH-90",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-managed-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/introducing-managed-deep-agents",
      "title": "introducing-managed-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Managed Deep Agents: API-first 호스팅 런타임(운영)

deep agent를 만드는 일은 점점 쉬워지지만, 이를 **프로덕션에서 운영하는 일**은 여전히 어렵다. 모델 호출 한 번으로는 끝나지 않고, durable execution·streaming·memory·files·tool access·human approval·sandbox·tracing·개선 루프까지 전부 떠안아야 하기 때문이다 [src: introducing-managed-deep-agents]. 이 챕터는 LangChain이 private beta로 공개한 **Managed Deep Agents** — open-source deep agents harness 위에 호스팅 운영 계층을 얹은 API-first 런타임 — 을 "플랫폼 운영" 관점에서 다룬다. deep agents의 **런타임 메커니즘 자체**(planning/subagent/파일도구의 동작 원리)는 Part 3가 정본이며, 여기서는 그 harness를 "남이 운영해 주는 형태로 빌릴 때" 무엇이 위임되고 무엇이 여전히 내 책임인지에 집중한다.

## 핵심 개념 (Mental Model)

Managed Deep Agents의 멘탈 모델은 한 문장으로 압축된다: **"agent 정의는 내 repo에, 운영 인프라는 LangSmith에."** open-source deep agents harness로 agent의 행동(plan, tool 사용, subagent 위임, 파일 작성, long-horizon 작업)을 설계하되, 그 agent가 살아 움직일 "durable home"은 LangSmith가 제공한다 [src: introducing-managed-deep-agents].

핵심은 **관심사 분리**다. 직접 운영하면 agent 행동을 짜는 동시에 runtime infrastructure, file storage, tool/sandbox 설정, thread state, tracing, feedback loop을 전부 소유해야 한다 — agent가 사용자에게 닿기도 전에 짊어지는 부담이다 [src: introducing-managed-deep-agents]. Managed Deep Agents는 이 operational layer를 패키징해서, 개발자가 **runtime을 재구축하는 대신 agent behavior에 집중**하게 한다 [src: introducing-managed-deep-agents].

운영자가 알아야 할 네 가지 managed primitive:

1. **Managed runtime** — custom agent server를 세우지 않고도 deep agent를 생성·실행. durable threads, streaming runs, checkpointing, human-in-the-loop을 지원하며 API 표면은 `/v1/deepagents` 아래에 있다 [src: introducing-managed-deep-agents].
2. **Agent context and files** — 익숙한 deep agents 프로젝트 형태(`AGENTS.md`, `skills/`, `subagents/`, `tools.json`)를 그대로 유지하고, 이 파일들을 LangSmith가 저장·버전관리한다. 또 **Context Hub**가 run 사이에 user preference·project detail·research note 같은 working context를 보존한다 [src: introducing-managed-deep-agents].
3. **Tools and sandboxes** — tool은 `tools.json`으로 설정하고 임의의 tool에 human-in-the-loop을 켤 수 있다. code/shell/file I/O가 필요한 워크로드를 위한 sandbox-backed execution도 지원한다 [src: introducing-managed-deep-agents].
4. **LangSmith visibility** — 모든 run이 자동으로 LangSmith에 traced되어 tool call 검사·디버깅·중간 단계 리뷰가 가능하다 [src: introducing-managed-deep-agents].

여기서 중요한 경계를 그어 두자. 이 챕터는 **플랫폼 운영(managed/deploy/operate)** 관점이고, deep agents의 런타임 메커니즘 원리는 Part 3가 정본이다. durable execution과 checkpoint의 의미론적 정본은 CH-11, streaming/DeltaChannel은 CH-12, Skills는 CH-82, eval 메커니즘은 Part 8, 메모리 정책은 Part 5다 — 본 챕터는 이들을 "managed로 빌릴 때의 운영 함의"로만 다루고 메커니즘 자체는 cross-ref한다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart LR
  subgraph YourRepo["내 repo (agent 정의 source of truth)"]
    AM["AGENTS.md\n(instructions)"]
    SK["skills/"]
    SA["subagents/"]
    TJ["tools.json"]
  end

  subgraph App["내 앱 / 내부 플랫폼 워크플로우"]
    API["Managed Deep Agents API\n/v1/deepagents"]
  end

  subgraph LS["LangSmith (managed operational layer)"]
    RT["Managed Runtime\ndurable threads · streaming\ncheckpointing · HITL"]
    CH["Context Hub\n(run 간 working context)"]
    SB["Sandboxes\n(code/shell/file I/O)"]
    TR["Tracing / Observability"]
    EN["LangSmith Engine\n(trace 리뷰 → 개선, optional)"]
  end

  YourRepo -- "create/update + upload·reference files" --> API
  API --> RT
  RT --> CH
  RT --> SB
  RT --> TR
  TR -. "review traces" .-> EN
  EN -. "update notes" .-> CH
```

흐름은 "API-first"다: API로 agent를 create/update한 뒤 정의 파일(instructions, skills, subagents, tool config)을 upload하거나 reference한다. 그다음 thread를 만들고 run을 stream하며, 진행 중 trace와 agent context를 LangSmith에서 들여다본다 [src: introducing-managed-deep-agents].

## 코드 워크스루 (annotated)

아래는 article이 서술한 **운영 흐름**(create agent → 정의 파일 연결 → thread 생성 → run stream → trace 검사)을 개념적으로 옮긴 의사코드다. article은 표면이 `/v1/deepagents` 아래에 있고 프로젝트 형태가 `AGENTS.md`/`skills/`/`subagents/`/`tools.json`이라고만 밝혔으므로, 정확한 endpoint 경로·메서드명·요청 스키마·파라미터는 추정하지 말고 공식 docs로 확인해야 한다.

```text
# 1) agent 정의는 내 repo에 그대로 둔다 (deep agents 프로젝트 형태)
#    AGENTS.md  skills/  subagents/  tools.json
# 2) API-first: agent 생성/업데이트 후 정의 파일을 upload 또는 reference
agent = deepagents_api.create_or_update(
    name="support-triage",
    files=ref("AGENTS.md", "skills/", "subagents/", "tools.json"),
)

# 3) thread 생성 — durable thread (checkpointing 지원)
thread = deepagents_api.create_thread(agent=agent.id)

# 4) run을 내 앱에서 직접 stream (custom agent server 불필요)
for event in deepagents_api.stream_run(thread=thread.id, input=user_msg):
    handle(event)        # streaming run; HITL 지점에서 승인 대기 가능

# 5) 실행 중/후 trace·context는 LangSmith에서 검사
#    tool call, 중간 단계, 개선 추이를 관찰
```

위 코드의 각 단계가 곧 managed primitive와 1:1로 대응한다. (1)~(2)는 정의가 repo에 있고 LangSmith가 그 파일을 저장·버전관리한다는 "agent context and files" 원칙, (3)~(4)는 durable thread·streaming·checkpointing·HITL을 제공하는 "managed runtime", (5)는 자동 tracing이라는 "LangSmith visibility"에 해당한다 [src: introducing-managed-deep-agents].

`tools.json`에 정의된 임의의 tool에 human-in-the-loop을 켤 수 있고, code/shell/file I/O가 필요하면 sandbox-backed execution이 붙는다 [src: introducing-managed-deep-agents]. HITL의 resume 의미론(중단점에서 어떻게 재개되는지)은 CH-11이 정본이므로, run이 HITL에서 멈췄다 재개될 때의 상태 보존은 그 챕터를 따른다.

> 정직성 플래그: 위 식별자(`create_or_update`, `create_thread`, `stream_run`)는 **설명용 가명**이다. 정확한 클래스/메서드/요청 본문/인증 헤더는 article에 없으므로 discovery-only이며, 공식 docs 캐싱이 필요하다(docs.langchain.com 링크는 discovery 전용).

## 결정 표 · Use-When / Avoid-When

| 상황 | Use Managed Deep Agents | Avoid / 대안 |
|---|---|---|
| durable execution·tools·sandbox·tracing이 동시에 필요한 long-horizon agent를 빠르게 프로덕션화 | ✅ operational layer를 통째로 위임 [src: introducing-managed-deep-agents] | 직접 운영(self-host harness)으로 인프라 전부 소유 |
| run 사이에 user preference·operating note 등 working context 유지 | ✅ Context Hub로 위임 [src: introducing-managed-deep-agents] | 외부 store 직접 구현(메모리 정책 정본은 Part 5) |
| 자동 trace 기반 관찰성·디버깅을 기존 LangSmith 워크플로우로 통일 | ✅ runs가 자동 traced [src: introducing-managed-deep-agents] | 별도 관찰성 스택 직접 운영 |
| code/shell/file I/O를 다루는 data 분석·coding agent | ✅ sandbox-backed execution [src: introducing-managed-deep-agents] | 자체 격리 실행환경 구축·유지 |
| 지금 당장 self-serve로 GA가 필요 | ⚠️ 현재 **private beta**, design partner 우선 [src: introducing-managed-deep-agents] | GA 대안 또는 self-host까지 대기 |
| harness 내부 메커니즘을 깊게 커스터마이즈(스케줄링·압축·checkpoint 의미론을 직접 변형) | ⚠️ managed가 추상화하는 영역 — 통제권 제한 | open-source harness self-host (런타임 메커니즘은 Part 3) |
| 정의를 repo에 두고 코드 리뷰/PR로 관리하고 싶다 | ✅ "agent 정의는 repo에" 모델과 부합 [src: introducing-managed-deep-agents] | — |

핵심 판단선: **운영 부담을 줄이고 싶고 LangSmith 생태계를 쓰면 Managed**, **런타임 메커니즘 자체를 통제·변형해야 하면 self-host**. 단, beta 단계라는 가용성 제약은 항상 함께 고려한다 [src: introducing-managed-deep-agents].

## Failure Modes & Troubleshooting

article은 운영 메커니즘을 패턴 수준으로만 서술하므로, 아래 실패 모드는 그 패턴에서 직접 유도한 운영적 함의다.

- **private beta 접근 제약** — design partner에게 먼저 열렸고 broader self-serve는 이후다 [src: introducing-managed-deep-agents]. 증상: API 접근 불가/waitlist. 대응: 일정 가정을 보수적으로 잡고 self-host 폴백 경로를 병행 설계.
- **정의 파일 드리프트** — agent 정의는 repo에 있고 LangSmith가 저장·버전관리한다 [src: introducing-managed-deep-agents]. 증상: repo의 `AGENTS.md`/`tools.json`과 managed에 올라간 버전이 어긋나 행동이 예상과 다름. 대응: create/update 시 어떤 파일을 upload했는지 vs reference했는지 명확히 추적하고, 버전을 trace와 대조.
- **HITL 무한 대기** — 임의 tool에 HITL을 켤 수 있다 [src: introducing-managed-deep-agents]. 증상: 승인 대기 지점에서 run이 멈춤. 대응: 승인 인입 경로와 타임아웃 정책을 명확히. resume 의미론 정본은 CH-11.
- **sandbox 부작용** — sandbox는 code/shell/file I/O로 artifact를 만든다 [src: introducing-managed-deep-agents]. 증상: 산출물 누수/비용/오작동. 대응: tool 권한과 sandbox 범위를 최소화. (본 레포 운영 원칙상 권한·격리는 프롬프트가 아니라 코드/테스트로 강제한다.)
- **자가개선 루프의 예기치 않은 context 변경** — LangSmith Engine을 켜면 run 사이에 대화를 리뷰해 Context Hub 파일을 업데이트할 수 있다 [src: introducing-managed-deep-agents]. 증상: 운영자가 의도하지 않은 operating note 변화. 대응: Engine은 optional이므로 도입 시 변경 이력을 검토 대상으로 둔다. eval/개선 메커니즘의 정본은 Part 8.
- **관찰성 사각지대 오해** — runs는 자동 traced지만 [src: introducing-managed-deep-agents], 그것이 곧 alerting/SLA를 뜻하지는 않는다. 대응: trace는 디버깅 자산으로 보고 운영 알림은 별도 설계.

진단 원칙: 실패는 **추측이 아니라 trace로** 짚는다. Managed 런타임은 tool call·중간 단계·개선 추이를 LangSmith에서 노출하므로, 이상 동작 시 가장 먼저 해당 run의 trace를 연다 [src: introducing-managed-deep-agents].

## Worked Example

**시나리오: support triage agent의 managed 운영.** article이 예시로 든 패턴을 그대로 따라가 본다 [src: introducing-managed-deep-agents].

1. **정의 작성(repo).** `AGENTS.md`에 triage 지침, `skills/`에 분류/에스컬레이션 스킬, `subagents/`에 위임 대상, `tools.json`에 티켓 시스템 tool을 둔다. 민감 작업(예: 환불 처리 tool)에는 HITL을 켠다 [src: introducing-managed-deep-agents]. (Skills 정본은 CH-82.)
2. **create/update(API-first).** Managed Deep Agents API로 agent를 생성하고 위 파일을 upload/reference한다. 이 정의는 LangSmith가 버전관리한다 [src: introducing-managed-deep-agents].
3. **thread + stream.** custom agent server 없이 내 앱에서 thread를 만들고 사용자 문의에 대해 run을 stream한다. long-running thread라 prior context를 유지하며, 필요 시 escalate한다 [src: introducing-managed-deep-agents].
4. **context 누적.** Context Hub가 자주 묻는 내부 프로세스 같은 working context를 run 사이에 보존한다 [src: introducing-managed-deep-agents].
5. **자가개선(optional).** LangSmith Engine을 켜면, 사용자가 같은 내부 프로세스를 반복해서 묻는 패턴을 발견하고 operating note를 업데이트해 — agent가 실제 수행한 일로부터 개선되게 한다 [src: introducing-managed-deep-agents].
6. **관찰.** 모든 run이 traced되므로 tool call과 중간 단계를 검사하고 개선 추이를 본다 [src: introducing-managed-deep-agents].

이 흐름의 운영 가치: support/triage 외에도 research agent(소스 수집·노트·세션 간 산출물), coding agent(filesystem·shell·resumable 실행), data 분석 agent(코드 실행·artifact·context 유지), internal ops agent(반복 사용에서 자기 context 개선)가 같은 골격으로 운영된다 [src: introducing-managed-deep-agents]. 공통점은 "프롬프트와 tool call 하나 이상", 즉 durable work를 지탱하는 런타임이 필요하다는 점이다 [src: introducing-managed-deep-agents].

## 근거 (Sources)
- [src: introducing-managed-deep-agents]
