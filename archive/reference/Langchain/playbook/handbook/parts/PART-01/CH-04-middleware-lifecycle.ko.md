```json
{
  "id": "HB-04-middleware-lifecycle",
  "title": "Middleware 훅 라이프사이클",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-01",
  "chapter": "CH-04",
  "topic_tags": [
    "loop_engineering"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-middleware-lets-you-customize-your-agent-harness/article.md",
      "url": "https://www.langchain.com/blog/how-middleware-lets-you-customize-your-agent-harness",
      "title": "how-middleware-lets-you-customize-your-agent-harness",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-to-build-a-custom-agent-harness/article.md",
      "url": "https://www.langchain.com/blog/how-to-build-a-custom-agent-harness",
      "title": "how-to-build-a-custom-agent-harness",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-18T23:51:51.516351+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Middleware 훅 라이프사이클

CH-03에서 하네스를 조립했다면, 이 챕터는 그 하네스의 **실행 흐름 안쪽**으로 들어간다. 에이전트는 본질적으로 "모델이 루프 안에서 도구를 호출하는" 단순한 코어다 [src: how-to-build-a-custom-agent-harness]. 문제는 이 코어 루프 자체를 바꾸고 싶을 때다. "모델이 실행되기 전에 항상 특정 단계를 돌리고 싶다", "도구 출력을 항상 검사하고 싶다" 같은 요구는 system prompt나 tools 주입만으로는 풀 수 없다 [src: how-middleware-lets-you-customize-your-agent-harness]. `AgentMiddleware`는 바로 이 루프 변경을 안전하게 노출하는 추상화다. 이 챕터는 middleware가 루프의 어느 지점에 끼는지(훅 포인트), 여러 middleware가 어떻게 합성되는지, 그리고 그것으로 어떤 harness 커스터마이징 패턴을 만들 수 있는지를 다룬다.

## 핵심 개념 (Mental Model)

멘탈 모델은 한 문장으로 압축된다: **middleware는 에이전트 루프의 각 단계 앞뒤에 결정론적 로직을 끼워넣는 후크(hook) 집합이다** [src: how-middleware-lets-you-customize-your-agent-harness].

세 가지 핵심을 잡아야 한다.

1. **루프는 그대로, 후크만 추가된다.** `create_agent`는 "코어 루프만 구현하고 middleware를 커스터마이징 primitive로 노출"하는, 의도적으로 미니멀한 설계다 [src: how-to-build-a-custom-agent-harness]. middleware를 쓴다고 루프를 새로 짜는 게 아니라, 기존 루프의 정해진 지점(model 호출 전/후, tool 호출 전/후, agent 시작/종료)에 로직이 붙는다 [src: how-to-build-a-custom-agent-harness].

2. **결정론(deterministic)이 핵심 가치다.** 프롬프트는 모델이 따를 수도, 안 따를 수도 있다. 하지만 PII 마스킹, 컴플라이언스, 승인 게이트(approval gate)는 매 호출마다 반드시 실행돼야 한다 — "프롬프트로는 HIPAA 준수를 만들 수 없다" [src: how-middleware-lets-you-customize-your-agent-harness]. 이런 "프롬프트에 넣을 수 없는(혹은 넣어서는 안 되는) 것"이 middleware의 자리다 [src: how-to-build-a-custom-agent-harness]. 이 결정론 원칙은 본 레포의 "권한·격리·룰엔진은 프롬프트가 아니라 코드/테스트로 강제한다"(SPEC §5.1, AGENTS.md)와 정확히 같은 철학이다.

3. **하나의 관심사(concern) = 하나의 합성 가능한 단위.** 각 middleware는 단일 관심사를 처리하고 다른 어떤 middleware와도 자유롭게 합성된다 [src: how-to-build-a-custom-agent-harness]. 그래서 조직 전체에서 동일 middleware를 재사용할 수 있고, 새 에이전트가 검증된 동작을 재구현 없이 상속한다 [src: how-to-build-a-custom-agent-harness].

### 훅 포인트 카탈로그

소스에 명시된 6개 훅과 각 역할 [src: how-middleware-lets-you-customize-your-agent-harness]:

| 훅 (hook) | 발화 시점 | 대표 용도 |
| --- | --- | --- |
| `before_agent` | invocation당 1회 | 메모리 로딩, 리소스 연결, 초기 입력 검증 |
| `before_model` | 매 모델 호출 직전 | history trim, LLM 도달 전 PII 차단 |
| `wrap_model_call` | 모델 호출을 end-to-end로 감쌈 | 캐싱, 재시도, 동적 모델 요청(가용 tool 변경 등) |
| `wrap_tool_call` | tool 실행을 감쌈 | context 주입, 결과 가로채기, 실행 tool 게이팅 |
| `after_model` | 모델 응답 후 · tool 실행 전 | human-in-the-loop의 가장 자연스러운 위치 |
| `after_agent` | 완료 시 1회 | 결과 저장, 알림 전송, 정리(cleanup) |

> 주의: `wrap_*` 훅은 단순 "전/후 콜백"이 아니라 호출 자체를 **감싸는(wrap)** 형태다. 그래서 재시도·캐싱처럼 "호출을 0번 또는 N번 실행"하는 제어가 이 자리에 산다 [src: how-middleware-lets-you-customize-your-agent-harness].

### middleware가 당기는 4개의 레버

소스는 middleware가 함께 작동하는 네 가지 레버를 제시한다 [src: how-to-build-a-custom-agent-harness]:

- **Deterministic Logic** — 비즈니스 로직, 정책 강제, 런타임 에이전트 제어(작업 복잡도에 따른 모델 스왑, 프롬프트 조정, compaction 시 message history 갱신).
- **Tools** — tool을 에이전트에 직접 등록하지 않고 middleware가 setup·teardown·registration의 전체 라이프사이클을 관리한 뒤 깔끔한 tool 집합만 넘긴다.
- **Custom state** — 훅 사이로 상태를 추적해야 할 때 에이전트 state를 커스텀 프로퍼티로 확장(카운터·플래그 유지, 훅 간 데이터 공유).
- **Stream handlers** — 에이전트 출력 스트림을 가로채 변환(이벤트 필터링, 메타데이터 주입, 이벤트 타입별 라우팅).

## 아키텍처 다이어그램 (mermaid/ascii)

훅이 코어 루프의 어디에 끼는지:

```mermaid
flowchart TD
    INV([invoke]) --> BA[before_agent<br/>1회: 메모리/리소스/입력검증]
    BA --> LOOP{{agent loop}}
    LOOP --> BM[before_model<br/>매회: trim / PII 차단]
    BM --> WMC[[wrap_model_call<br/>캐싱·재시도·동적모델]]
    WMC --> MODEL[(LLM call)]
    MODEL --> WMC
    WMC --> AM[after_model<br/>응답후·tool전: HITL]
    AM --> DECIDE{tool 호출?}
    DECIDE -- yes --> WTC[[wrap_tool_call<br/>context주입·결과가로채기·게이팅]]
    WTC --> TOOL[(tool exec)]
    TOOL --> WTC
    WTC --> LOOP
    DECIDE -- no --> AA[after_agent<br/>1회: 저장/알림/정리]
    AA --> DONE([result])
```

여러 middleware의 **합성(중첩)** — `wrap_*` 훅은 양파 껍질처럼 중첩된다. 바깥쪽 middleware가 안쪽을 감싼다(개념도, ascii):

```
스택 등록 순서: [A, B, C]  (A가 가장 바깥)

  wrap_model_call:
  ┌─ A.before ───────────────────────────┐
  │  ┌─ B.before ─────────────────────┐   │
  │  │  ┌─ C.before ──────────────┐   │   │
  │  │  │   >>> 실제 LLM 호출 <<<   │   │   │
  │  │  └─ C.after ───────────────┘   │   │
  │  └─ B.after ─────────────────────┘   │
  └─ A.after ────────────────────────────┘

  비-wrap 훅(before_model 등)은 등록 순서대로 직렬 실행:
  before_model:  A → B → C  (정방향)
  after_model:   A → B → C
```

> 소스는 "middleware는 composable하며 마음껏 섞고 매칭할 수 있다"고만 명시한다 [src: how-middleware-lets-you-customize-your-agent-harness]. 위 중첩 다이어그램에서 **before/after의 정확한 실행 방향(정방향 vs 역방향) 및 wrap 중첩의 inner/outer 결정 규칙**은 배정 소스에 코드/표로 명시돼 있지 않다 → **정확한 합성 순서 시맨틱은 공식 docs 캐싱 필요(discovery-only)**. 본 다이어그램은 일반적 wrap-스택 패턴을 드러내는 개념도이며, 구현 전 반드시 공식 reference로 순서를 확정하라.

## 코드 워크스루 (annotated)

### 1) 베이스 하네스 — `create_agent`

소스에 등장하는 실제 시그니처는 이것뿐이다 [src: how-to-build-a-custom-agent-harness]:

```python
from langchain.agents import create_agent

agent = create_agent(
    model="anthropic:claude-sonnet-4-6",   # model 식별자 (소스 예시 그대로)
    tools=tools,                            # tool 목록
    system_prompt="you are a helpful assistant..."
)
# create_agent = "코어 루프만 구현 + middleware를 커스터마이징 primitive로 노출"
# → 여기에 middleware 스택을 얹어 harness를 확장한다.
```

> `create_agent`가 middleware 스택을 받는 **정확한 파라미터명/형식**(예: `middleware=[...]` 류)은 배정 소스에 코드로 나타나지 않는다 → **정확한 시그니처는 공식 docs 캐싱 필요(discovery-only)**. 소스가 보장하는 것은 "create_agent가 middleware를 primitive로 노출한다"는 개념까지다 [src: how-to-build-a-custom-agent-harness].

### 2) 커스텀 middleware — 훅 오버라이드 (의사코드)

소스는 "`AgentMiddleware` 클래스를 subclass 해서 비즈니스 고유 로직을 작성한다"고 명시한다 [src: how-middleware-lets-you-customize-your-agent-harness]. 아래는 그 패턴을 드러내는 **의사코드(pseudocode)** — 메서드 시그니처 세부는 소스에 없으므로 개념 수준이다.

```python
# pseudocode — 정확한 메서드 시그니처는 공식 docs 캐싱 필요(discovery-only)
class StoreOpsGuardMiddleware(AgentMiddleware):

    def before_agent(self, ...):
        # invocation당 1회: 테넌트 컨텍스트/메모리 로딩, 초기 입력 검증
        # (소스: before_agent = 메모리 로딩/리소스 연결/초기 입력 검증) 
        ...

    def before_model(self, ...):
        # 매 모델 호출 직전: LLM에 도달하기 전 PII 차단, history trim
        # (소스: before_model = trim history / catch PII)
        ...

    def after_model(self, ...):
        # 모델 응답 후·tool 실행 전: 결제/환불 같은 consequential action을
        # human-in-the-loop으로 일시정지 (소스: after_model = HITL의 자연스러운 위치)
        ...

    def after_agent(self, ...):
        # 완료 시 1회: 결과 저장, 알림 전송, 정리
        ...
```

### 3) `wrap_model_call`로 재시도 감싸기 (의사코드)

소스의 `ModelRetryMiddleware`는 `wrap_model_call`을 구현해 모델 API 호출을 retry handler로 감싸며, retry count·backoff factor·initial delay 같은 설정을 지원한다(rate limiting 트러블슈팅용) [src: how-middleware-lets-you-customize-your-agent-harness].

```python
# pseudocode — wrap_* 훅의 "감싸기" 의미를 드러냄
class RetryAroundModel(AgentMiddleware):
    def wrap_model_call(self, call_next, ...):
        # call_next = 실제 모델 호출(또는 안쪽 middleware). 0~N회 실행 가능.
        for attempt in range(retry_count):
            try:
                return call_next(...)            # >>> 안쪽으로 진입 <<<
            except TransientError:
                sleep(backoff(attempt, initial_delay, factor))
        raise
# 캐싱·동적 모델 요청(가용 tool 변경)도 같은 자리에 산다 [src: middleware article]
```

`wrap_tool_call`도 대칭이다: "context 주입, 결과 가로채기, 어떤 tool이 실제로 실행될지 게이팅"이 여기서 일어난다 [src: how-middleware-lets-you-customize-your-agent-harness]. 권한에 따라 특정 tool 실행을 막는 게이트는 본 레포의 RBAC/권한상승 차단 요구와 직접 매핑된다 — CH-03(조립)과 짝으로 묶어 설계하라.

## 결정 표 · Use-When / Avoid-When

### 어느 훅에 무엇을 넣는가 (소스의 prebuilt 매핑 기반)

| 목표 | 훅 | prebuilt 예시(reported) |
| --- | --- | --- |
| context overflow 방지 | `before_model` (요약), `wrap_tool_call` (offload) | `SummarizationMiddleware`, `ContextEditingMiddleware` |
| 메모리 접근/갱신 | `before_agent`/`after_agent` | `FilesystemMiddleware`, `MemoryMiddleware`, `SkillsMiddleware` |
| 환경에서 액션 수행 | `before_agent`/`after_agent` (setup/teardown) | `ShellToolMiddleware`, `CodeInterpreterMiddleware` |
| 작업 위임 | tool 라이프사이클 | `SubAgentMiddleware`, `TodoListMiddleware` |
| 일시적 실패 처리 | `wrap_model_call`/`wrap_tool_call` | `ToolRetryMiddleware`, `ModelRetryMiddleware`, `ModelFallbackMiddleware` |
| 정책 강제 | `before_model`/`after_model` | `PIIMiddleware`, `HumanInTheLoopMiddleware` |
| 에이전트 steer(승인) | `after_model` | `HumanInTheLoopMiddleware` |
| 비용 통제 | `wrap_model_call` | `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware`, `PromptCachingMiddleware` |

(표 출처: [src: how-to-build-a-custom-agent-harness]; 훅 매핑 근거: PIIMiddleware=`before_model`+`after_model`, SummarizationMiddleware=`before_model`, ModelRetryMiddleware=`wrap_model_call`, ShellToolMiddleware=`before_agent`+`after_agent`, LLMToolSelectorMiddleware=`wrap_model_call` [src: how-middleware-lets-you-customize-your-agent-harness])

### Use-When (middleware를 써라)

- **모든 호출에 반드시 실행돼야 하는 결정론적 정책**(PII, 컴플라이언스, 승인 게이트) — 프롬프트에 넣으면 안 되는 것 [src: how-middleware-lets-you-customize-your-agent-harness] [src: how-to-build-a-custom-agent-harness].
- **런타임 에이전트 제어** — 작업 복잡도에 따른 모델 스왑, 프롬프트 동적 조정, message history compaction [src: how-to-build-a-custom-agent-harness].
- **프로덕션 준비성** — 데모엔 안 보이지만 필수인 재시도·fallback·HITL [src: how-middleware-lets-you-customize-your-agent-harness].
- **setup/teardown이 필요한 toolset** — 외부 tool 서버 연결, 셸 초기화, sandbox 기동 [src: how-middleware-lets-you-customize-your-agent-harness].

### Avoid-When (middleware가 과한 경우)

- system prompt·tools 주입으로 충분한 단순 커스터마이징 — `create_agent`가 이미 prompt/tools 인자로 받는다 [src: how-to-build-a-custom-agent-harness].
- 모델 자체가 곧 흡수할 동작에 과투자 — 소스는 summarization·tool selection·output trimming이 결국 모델로 흡수될 수 있다고 본다. 단, 결정론적 정책·가드레일·use-case 비즈니스 로직은 모델로 옮겨가지 않으므로 harness에 남는다 [src: how-middleware-lets-you-customize-your-agent-harness].

## Failure Modes & Troubleshooting

소스가 직접 다루는 실패 양상과 처방을 중심으로 정리한다(없는 것은 명시하지 않는다).

| 증상 | 원인(소스 근거) | 처방 |
| --- | --- | --- |
| context window 오버플로 | 장시간 세션이 message history를 빠르게 누적 [src: how-to-build-a-custom-agent-harness] | `before_model`에서 토큰 임계 초과 시 요약(`SummarizationMiddleware`), tool 입출력을 파일시스템으로 offload하는 `wrap_tool_call` 확장 [src: how-middleware-lets-you-customize-your-agent-harness] |
| rate limiting / 일시적 모델·tool 실패 | 모델·tool은 예측 불가하게 실패 [src: how-to-build-a-custom-agent-harness] | `wrap_model_call`에 retry handler(retry count·backoff factor·initial delay), 모델 불가용 시 fallback [src: how-middleware-lets-you-customize-your-agent-harness] |
| PII가 LLM/로그에 노출 | 결정론적 정책을 프롬프트에 의존 [src: how-middleware-lets-you-customize-your-agent-harness] | `before_model`/`after_model`로 mask/redact/hash, 치명적 상황은 `PIIDetectionError` 발생 [src: how-middleware-lets-you-customize-your-agent-harness] |
| 불필요한 tool로 인한 context bloat | registry의 모든 tool을 메인 호출에 바인딩 | `wrap_model_call`에서 fast LLM로 관련 tool만 선별 바인딩(`LLMToolSelectorMiddleware`) [src: how-middleware-lets-you-customize-your-agent-harness] |
| consequential action을 무인 실행 | 전면 자율이 항상 적절하진 않음 [src: how-to-build-a-custom-agent-harness] | `after_model`에서 HITL interrupt로 일시정지 → 승인/거절/리다이렉트 [src: how-to-build-a-custom-agent-harness] |
| 비용 누적 통제 불가 | 호출 수가 무제한 | `ModelCallLimitMiddleware`/`ToolCallLimitMiddleware`로 상한, `PromptCachingMiddleware`로 토큰 절감 [src: how-to-build-a-custom-agent-harness] |

**합성 순서 디버깅(주의 플래그):** 여러 middleware가 같은 훅을 구현할 때 실행 순서가 결과를 바꾼다(예: PII 마스킹이 요약보다 먼저여야 PII가 요약문에 새지 않는다). 배정 소스에는 정확한 합성 순서 규칙이 명시돼 있지 않다 → **before/after 정방향·역방향, wrap inner/outer 규칙은 공식 docs 캐싱 필요(discovery-only)**. 순서 의존 버그는 추측하지 말고 trace/로그로 진단하라(AGENTS.md 작업 원칙).

## Worked Example

**시나리오: "내 가게 매니저"의 환불 처리 에이전트.** 사장이 자연어로 "어제 결제 환불해줘"라고 요청한다. 이 에이전트가 필요로 하는 harness를 task-harness fit 관점에서 middleware 스택으로 조립한다 [src: how-to-build-a-custom-agent-harness].

요구사항 → 훅 매핑:

1. **테넌트/권한 로딩 + 입력 검증** → `before_agent` (1회). 어느 매장·어느 사장인지 컨텍스트를 로드한다(소스: before_agent = 리소스 연결/입력 검증).
2. **PII 차단** → `before_model`/`after_model`. 고객 카드번호·전화번호가 LLM 프롬프트나 로그에 들어가지 않게 마스킹한다. 이건 프롬프트로 보장 불가능한 결정론적 정책이다 [src: how-middleware-lets-you-customize-your-agent-harness].
3. **환불 = consequential action → 승인 게이트** → `after_model`. 모델이 "refund tool 호출"을 결정한 뒤·실제 실행 전에 HITL interrupt로 일시정지하고 사장 승인을 받는다 [src: how-middleware-lets-you-customize-your-agent-harness] [src: how-to-build-a-custom-agent-harness].
4. **결제 게이트웨이 호출 재시도** → `wrap_model_call`/`wrap_tool_call`. 일시적 실패·rate limit에 대비한 backoff 재시도 [src: how-middleware-lets-you-customize-your-agent-harness].
5. **완료 후 기록/알림** → `after_agent`. 환불 결과 저장, 사장에게 알림 [src: how-middleware-lets-you-customize-your-agent-harness].

조립(개념 — 정확한 스택 주입 시그니처는 discovery-only):

```python
# pseudocode: create_agent + middleware 스택 (시그니처는 공식 docs 캐싱 필요)
agent = create_agent(
    model="anthropic:claude-sonnet-4-6",   # 소스 예시 식별자
    tools=[refund_tool, lookup_payment_tool],
    system_prompt="너는 매장 환불 처리 보조다 ...",
    # ↓ 개념적 스택. 등록 순서가 합성 순서에 영향(순서는 docs로 확정).
    # middleware=[
    #   TenantLoadMiddleware(),      # before_agent
    #   PIIMiddleware(),             # before_model / after_model
    #   HumanInTheLoopMiddleware(),  # after_model: 환불 승인 게이트
    #   ToolRetryMiddleware(),       # wrap_tool_call: 게이트웨이 재시도
    #   AuditMiddleware(),           # after_agent: 기록/알림
    # ],
)
```

핵심 교훈: **권한·격리·승인은 프롬프트가 아니라 middleware(코드)로 강제한다.** 이는 소스의 "결정론적 정책은 프롬프트에 넣을 수 없다" [src: how-middleware-lets-you-customize-your-agent-harness]와 본 레포 SPEC §5.1이 같은 결론에 도달하는 지점이다. 그리고 이 스택은 그대로 다른 에이전트(예: 발주, 정산)가 상속해 검증된 동작을 재구현 없이 재사용할 수 있다 [src: how-to-build-a-custom-agent-harness]. 더 풍부한 기본 스택이 필요하면 `create_deep_agent`처럼 FilesystemMiddleware·SubagentMiddleware·SummarizationMiddleware·SkillsMiddleware가 미리 얹힌 harness 위에 추가 middleware를 올리는 선택지도 있다 [src: how-middleware-lets-you-customize-your-agent-harness]. 하네스 조립의 베이스 선택은 CH-03 참조.

## 근거 (Sources)
- [src: how-middleware-lets-you-customize-your-agent-harness] — 6개 훅(before/after_agent, before_model, after_model, wrap_model_call, wrap_tool_call)의 정의와 용도; prebuilt middleware(PIIMiddleware·SummarizationMiddleware·ModelRetryMiddleware·ShellToolMiddleware·LLMToolSelectorMiddleware)의 훅 매핑; Deep Agents 스택; "프롬프트로 HIPAA 준수 불가"·결정론 원칙; composable 합성 진술.
- [src: how-to-build-a-custom-agent-harness] — `create_agent` 코드 예시(시그니처); 코어 루프 = model+harness; 4개 레버(Deterministic Logic·Tools·Custom state·Stream handlers); capability→middleware 매핑 표; task-harness fit.

> discovery-only 플래그(구현 전 공식 docs로 확정 필요): `create_agent`의 middleware 주입 파라미터명/형식, `AgentMiddleware` subclass의 메서드 시그니처, 여러 middleware 합성 시 before/after 실행 방향 및 `wrap_*` inner/outer 중첩 규칙. (docs.langchain.com 링크는 discovery 전용이며 API/보안 근거로 인용 금지.)
