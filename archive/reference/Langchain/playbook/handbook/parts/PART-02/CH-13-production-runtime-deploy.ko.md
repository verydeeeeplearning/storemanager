```json
{
  "id": "HB-13-production-runtime-deploy",
  "title": "프로덕션 런타임 능력 지도와 deepagents deploy(메커니즘)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-02",
  "chapter": "CH-13",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/runtime-behind-production-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/runtime-behind-production-deep-agents",
      "title": "runtime-behind-production-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 프로덕션 런타임 능력 지도와 deepagents deploy(메커니즘)

좋은 에이전트를 만들려면 좋은 하네스(harness)가 필요하고, 그 에이전트를 배포하려면 좋은 런타임(runtime)이 필요하다. 하네스가 모델 주변에 쌓는 프롬프트·도구·스킬 같은 "에이전트를 정의하는 층"이라면, 런타임은 그 아래에서 durable execution·memory·multi-tenancy·observability 같은 운영 기계를 떠받치는 층이다 [src: runtime-behind-production-deep-agents]. 이 챕터는 에이전트를 프로덕션에 올리는 순간 표면화되는 "운영 요구사항(production requirement)"들을, 그것을 충족하는 런타임 프리미티브(primitive)에 매핑하는 **능력 지도(capability map)**로 읽는다. 그리고 그 능력들을 한 번에 패키징해 배포하는 `deepagents deploy`의 메커니즘을 다룬다. 메커니즘 자체의 정본은 다른 챕터에 위임한다: durable execution/checkpoint는 CH-11, streaming/DeltaChannel은 CH-12, Skills는 CH-82, deep agents의 플랫폼 운영(managed/deploy/fleet)은 Part 10이 정본이며, 본 챕터는 그 지형을 잇는 "운영 요구→런타임 능력→deploy 패키징"의 지도 역할을 한다.

## 핵심 개념 (Mental Model)

핵심 멘탈 모델은 두 단어로 갈린다: **harness vs runtime**. 하네스는 도메인 성공을 위해 모델을 둘러싸는 시스템(프롬프트, 도구, 스킬)이고, 런타임은 그 아래 모든 것—durable execution, memory, multi-tenancy, observability—을 가리킨다 [src: runtime-behind-production-deep-agents]. 단일 사용자 데모에서는 런타임이 거의 보이지 않지만, 프로덕션에 들어가는 순간 열 가지 요구사항이 동시에 솟아오른다.

이 글이 제시하는 지도는 "운영 요구사항 → 런타임 능력"의 1:1 매핑이다 [src: runtime-behind-production-deep-agents]:

| 운영 요구사항 | 런타임 능력 |
| --- | --- |
| Reliability | Durable execution |
| Memory | Checkpoints(단기), Store(장기) |
| Guardrails | Middleware |
| Multi-tenancy | Authentication, Authorization, Agent Auth, RBAC |
| Human oversight | HITL(interrupt/resume) |
| Real-time interaction | Streaming, concurrency control(double-texting) |
| Observability | Tracing, time travel |
| Code execution | Sandboxes |
| Integrations | MCP, A2A, webhooks |
| Scheduled jobs | Cron |

가장 중요한 인사이트는 **durable execution이 나머지 전부의 토대**라는 점이다. 실행이 프로세스 경계를 넘어 멈췄다 재개될 수 있기 때문에, 에이전트는 사람 입력을 무한정 기다리고, 백그라운드에서 돌고, 배포 도중에도 살아남고, 동시 입력을 상태 손상 없이 처리할 수 있다 [src: runtime-behind-production-deep-agents]. 즉 HITL·cron·double-texting·background run은 모두 "멈췄다 다시 시작할 수 있다"는 한 가지 성질에서 파생된다. 본문에서 durable execution을 "LSD(LangSmith Deployment)와 Agent Server"라는 관리형 런타임이 제공한다고 부르지만, checkpoint 메커니즘의 정본 설명은 CH-11, streaming은 CH-12에 둔다.

두 번째 축은 **메모리의 이원성**이다. 단기 메모리는 한 대화(thread) "안"에 쌓이는 것이고 checkpoint에 산다. 장기 메모리는 대화 "사이"를 넘나드는 것으로, namespace tuple로 조직되는 store에 산다 [src: runtime-behind-production-deep-agents]. 이 둘을 섞으면 "thread가 끝나면 사라져야 할 것"과 "user/org 수준에서 영속해야 할 것"이 뒤엉킨다. 메모리 정책 자체의 정본은 Part 5, deepagents 하네스 내부 압축은 CH-22이며, 여기서는 "왜 checkpoint만으로는 cross-thread 메모리가 안 되는가"라는 지도상의 구분만 짚는다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph Harness["하네스 (당신이 만드는 층)"]
    P[Prompts] --- T[Tools] --- S[Skills CH-82] --- M[Middleware/Guardrails]
  end
  subgraph Runtime["런타임 (LSD + Agent Server)"]
    DE[Durable Execution\nCH-11 checkpoint] --> MEM[Memory\nCheckpoint / Store]
    DE --> HITL[HITL interrupt/resume]
    DE --> CRON[Cron jobs]
    DE --> RT[Real-time: Streaming CH-12 / Double-texting]
    AUTH[Auth / Authz / Agent Auth / RBAC] --> MEM
    OBS[Observability: Tracing / Time travel] --> DE
    SBX[Sandboxes + Auth proxy] 
    INTG[Integrations: MCP / A2A / Webhooks]
  end
  Harness --> Runtime
  DEPLOY["deepagents deploy\n(deepagents.toml)"] -->|패키징| Runtime
```

다음은 durable execution이 어떻게 "토대"로 작동하는지를 보여주는 ASCII 흐름이다. 한 super-step마다 checkpoint가 영속층(기본 PostgreSQL)에 쓰이고, `thread_id`가 그 run으로 들어가는 영속 커서로 동작한다 [src: runtime-behind-production-deep-agents].

```
 user msg ─▶ [super-step 1] ─▶ ✓checkpoint(thread_id) ─▶ [super-step 2] ─▶ ✓checkpoint
                                       │                                         │
                  worker crash ◀───────┘                       interrupt() ◀─────┘
                       │                                              │
                  lease 해제                                    프로세스 슬롯 반납
                       ▼                                              ▼
              다른 worker가 최신                              run이 무한정 sleep
              checkpoint에서 재개                       Command(resume=...) 도착 시 재개
```

## 코드 워크스루 (annotated)

아래 스니펫은 본문이 서술하는 패턴을 개념적으로 옮긴 것이다. **정확한 시그니처/클래스/파라미터는 공식 docs 캐싱이 필요한 discovery-only 항목**임을 명시한다(`docs.langchain.com` 링크는 discovery 전용). 코드 자체는 패턴 예시이지 normative API 계약이 아니다.

HITL의 두 프리미티브—`interrupt()`로 멈추고 `Command(resume=...)`로 잇는—패턴:

```python
# 개념 예시 (정확한 시그니처는 공식 docs 캐싱 필요)
def approve_tool(state):
    decision = interrupt({"action": "send_email", "draft": state["draft"]})
    # resume 값이 interrupt() 반환값이 된다
    if decision["status"] == "approved":
        return send(state["draft"])
    return revise(state["draft"], decision.get("edits"))
```

위 패턴에서 핵심은, `interrupt()`가 호출되면 런타임의 checkpointer가 전체 graph state를 durable storage에 쓰고 프로세스가 자원을 반납한 채 무한정 대기한다는 점이다. `Command(resume=...)`가 몇 분·몇 시간·며칠 뒤 도착하면 그 값이 `interrupt()`의 반환값이 되어 정확히 멈춘 지점에서 실행이 이어진다 [src: runtime-behind-production-deep-agents]. `resume`은 JSON 직렬화 가능한 어떤 값이든 받으므로 approve/reject에 갇히지 않고 편집된 초안·누락 컨텍스트·계산 결과를 주입할 수 있다 [src: runtime-behind-production-deep-agents]. interrupt/resume의 durable한 기반(checkpoint write)은 CH-11이 정본이다.

guardrail은 프롬프트가 아니라 코드로 표현되어 "매번, 결정론적으로" 실행되어야 한다. middleware가 에이전트 루프를 정의된 hook들—`before_model`, `wrap_model_call`, `wrap_tool_call`, `after_model`—로 감싼다:

```python
# 개념 예시: PII 마스킹을 before_model에서 결정론적으로
class RedactMiddleware:
    def before_model(self, state):       # 모든 모델 호출 전에 실행
        state["messages"] = redact_pii(state["messages"])
        return state
```

이 패턴의 요점은, middleware가 오픈소스이지만 **에이전트 런타임 "안"에서 돌 때 비로소 값이 난다**는 것이다. 그때 같은 정책이 streaming·HITL pause/resume·retry·background run·long-lived thread 등 런타임이 지원하는 모든 상호작용 모드에 일관되게 적용된다 [src: runtime-behind-production-deep-agents]. 본문은 `PIIRedactionMiddleware`, `ToolCallLimitMiddleware`, `SummarizationMiddleware` 등 built-in middleware 목록을 언급하지만, 각 클래스의 정확한 인자/동작은 공식 docs 캐싱이 필요한 discovery-only 항목이다 [src: runtime-behind-production-deep-agents].

## 결정 표 · Use-When / Avoid-When

double-texting(사용자가 이전 run이 끝나기 전에 새 메시지를 보내는 경우)의 네 전략 선택은 실무에서 가장 자주 부딪히는 결정이다 [src: runtime-behind-production-deep-agents].

| 전략 | Use-When | Avoid-When |
| --- | --- | --- |
| `enqueue` (기본) | 상태 손상 0이 최우선, 순차 처리 허용 | 사용자가 즉각 반응을 기대하는 채팅 |
| `reject` | 동시 입력 자체를 막아야 하는 단순 워크플로 | 사용자가 정정 메시지를 자주 보냄 |
| `interrupt` | 두 번째 메시지가 첫 번째 위에 쌓이는 경우, 스내피한 채팅감 | graph가 partial tool call 정리를 못 할 때 |
| `rollback` | 두 번째 메시지가 첫 번째를 "대체"할 때 | 원본 진행분을 보존해야 할 때 |

`interrupt`는 가장 빠른 채팅감을 주지만 graph가 partial tool call을 깔끔히 처리해야 하고, `enqueue`는 가장 안전한 기본값이되 사용자를 기다리게 한다 [src: runtime-behind-production-deep-agents].

cron의 두 변형 선택:

| 변형 | Use-When | Avoid-When |
| --- | --- | --- |
| Stateful cron (`create_for_thread`) | 어제 결과 위에 쌓는 일일 리서치, 이미 flag한 것을 기억하는 모니터링 | 실행 간 연속성이 불필요한 배치 |
| Stateless cron (`create`) | 연속성 없는 배치형 작업 | 이력 기반 누적이 필요한 경우 |

sandbox 사용 결정: 임의 코드 실행이 필요(의존성 설치·repo 클론·테스트 실행·데이터 분석)할 때만 sandbox backend를 켠다. backend가 없으면 `execute` 도구는 에이전트에 아예 보이지 않는다 [src: runtime-behind-production-deep-agents]. 정확한 `SandboxBackendProtocol` 시그니처와 provider별 설정은 공식 docs 캐싱 필요(discovery-only).

## Failure Modes & Troubleshooting

**Long run이 인프라 장애에서 사라진다.** 20분짜리 리서치 run이 worker crash로 처음부터 재시작되면 이미 지불한 토큰과 실행한 tool call이 증발한다. 원인은 durable execution 부재. 처방: managed task queue + super-step별 checkpoint로 "마지막 완료 step부터 재개"를 보장한다. worker가 죽으면 run의 lease가 해제되고 다른 worker가 최신 checkpoint에서 이어받는다 [src: runtime-behind-production-deep-agents]. 메커니즘 디테일은 CH-11.

**HITL 대기가 worker를 점유한다.** 사람이 30초 만에 답할지 3일 뒤 답할지 모르는데 worker나 클라이언트 연결을 그 동안 붙들면 자원이 고갈된다. 처방: `interrupt()`가 state를 durable storage에 쓰고 프로세스가 슬롯을 반납하게 한다—진짜로 멈춰야 한다 [src: runtime-behind-production-deep-agents].

**cross-thread 메모리가 안 잡힌다.** user preference가 새 대화에서 사라진다면 checkpoint(thread 한정)에만 의존했기 때문이다. checkpoint state는 단일 thread에 스코프되므로 cross-conversation 데이터를 담을 수 없다. 처방: namespace tuple 기반 store에 쓴다 [src: runtime-behind-production-deep-agents]. 정책 정본은 Part 5.

**한 사용자의 데이터가 다른 사용자에게 샌다.** multi-tenant에서 User A의 run이 User B의 thread/memory를 건드린다면 auth/authz handler가 빠졌거나 잘못 매칭됐다. 처방: `@auth.authenticate`가 자격증명을 검증해 신원·권한을 run context에 붙이고, `@auth.on.threads` 등 authorization handler가 소유권 메타데이터로 태깅·필터링한다. handler는 가장 구체적인 것부터 매칭된다 [src: runtime-behind-production-deep-agents].

**sandbox 안의 자격증명이 탈취된다.** prompt injection(스크랩된 웹페이지·악성 이메일·오염된 tool 결과)으로 공격자가 sandbox 안에서 명령을 실행시킬 수 있다. 핵심 가이드: **sandbox는 호스트를 보호하지 자기 자신을 보호하지 않는다.** sandbox 안에 직접 둔 credential은 침해된다. 처방: auth proxy를 sidecar로 두어 outbound 요청에 workspace secret을 주입하고, secret이 sandbox에 들어가지 않게 한다—sandbox 코드는 헤더 없이 호출하고 proxy가 `Authorization`을 붙인다 [src: runtime-behind-production-deep-agents].

**스트리밍 연결이 끊겨 출력이 유실된다.** thread streaming은 `Last-Event-ID` 헤더로 재개를 지원해, 마지막 수신 이벤트 ID로 재연결하면 서버가 거기서부터 빈틈 없이 재생한다 [src: runtime-behind-production-deep-agents]. streaming 메커니즘 정본은 CH-12.

**cron이 조용히 실패하거나 영원히 과금된다.** 3am 모델 장애를 맞은 cron run은 다른 run처럼 retry되어 silent fail하지 않는다. 다만 운영 노트: 다 쓴 cron은 삭제하라—삭제 전까지 계속 돌고 과금된다 [src: runtime-behind-production-deep-agents].

## Worked Example

승인 게이트가 있는 이메일 에이전트를 프로덕션에 올린다고 하자.

1. **에이전트 정의.** `deepagents.toml`에 `name`만 필수로 두고 나머지는 기본값. skills는 `skills/` 디렉터리와 AGENTS.md에서, MCP 서버는 `mcp.json`에서 자동 감지된다 [src: runtime-behind-production-deep-agents]. skills의 정본은 CH-82.
2. **배포.** `deepagents deploy`가 설정을 번들해 durable execution·memory·HITL·observability를 모두 갖춘 LangSmith Deployment로 올린다 [src: runtime-behind-production-deep-agents]. 플랫폼 운영(managed/deploy/fleet)의 정본은 Part 10.
3. **HITL 게이트.** 이메일 발송 직전 tool 안에 `interrupt()`를 심어 초안을 사람에게 surface한다. 사람은 승인·편집·거절(이유 포함) 중 하나로 응답하고, `Command(resume=...)`가 그 값을 반환값으로 주입해 멈춘 지점에서 재개시킨다 [src: runtime-behind-production-deep-agents].
4. **guardrail.** `PIIRedactionMiddleware`로 모델/trace가 PII를 보기 전에 마스킹하고, `ToolCallLimitMiddleware`로 유료 API 남용을 막는다. middleware는 런타임 안에서 돌아 모든 모드에 일관 적용된다 [src: runtime-behind-production-deep-agents].
5. **관측·개선 루프.** 모든 run이 tracing project에 자동 연결되어 user/cost/error로 필터할 수 있고, time travel로 step 5의 잘못된 결정을 fork해 대안을 시험한다. 모든 super-step이 checkpoint이므로 모든 지점이 되돌아갈 수 있는 스냅샷이다 [src: runtime-behind-production-deep-agents]. eval 메커니즘(online evals/LLM-as-judge)의 정본은 Part 8.
6. **proactive 작업.** 야간 cron(stateful)으로 어제 받은 메일을 triage해 아침에 우선순위 큐가 준비되게 한다. cron run도 동일한 durability·tracing·auth를 받는다 [src: runtime-behind-production-deep-agents].

벤더가 보고한 결과로, 이 trace→eval→harness 개선 루프만으로 Deep Agents를 Terminal Bench 2.0에서 13.7점 끌어올렸다고 한다(보고된 결과, reported) [src: runtime-behind-production-deep-agents]. 이는 코드 수정이 아니라 harness만 바꿔 얻은 수치라는 점이 핵심 논거다 [src: runtime-behind-production-deep-agents].

마지막으로 lock-in 회피: `deepagents deploy`의 하네스는 MIT 라이선스 오픈소스이고, 에이전트 지시는 AGENTS.md(오픈 표준)를 쓰며, MCP·A2A·Agent Protocol 같은 오픈 프로토콜로 노출되어 모델·sandbox 종속이 없다 [src: runtime-behind-production-deep-agents]. cloud/hybrid/self-hosted 어디서 돌리든 능력은 동일하다 [src: runtime-behind-production-deep-agents].

## 근거 (Sources)
- [src: runtime-behind-production-deep-agents]
