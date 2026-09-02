```json
{
  "id": "HB-09-node-fault-tolerance",
  "title": "노드 단위 내결함성: RetryPolicy·TimeoutPolicy·error_handler",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-02",
  "chapter": "CH-09",
  "topic_tags": [
    "hitl_resume"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/fault-tolerance-in-langgraph/article.md",
      "url": "https://www.langchain.com/blog/fault-tolerance-in-langgraph",
      "title": "fault-tolerance-in-langgraph",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 노드 단위 내결함성: RetryPolicy·TimeoutPolicy·error_handler

프로토타입에서는 보이지 않던 오류가 프로덕션 에이전트에서는 일상이다. 네트워크 단절, 툴 호출 실패, LLM rate limit, 다운스트림 5xx — happy path를 짜는 일보다 이 실패를 견디게 만드는 보일러플레이트(retry·timeout·fallback)가 종종 더 길다 [src: fault-tolerance-in-langgraph]. 이 챕터는 LangGraph가 **노드(node)** 경계에서 제공하는 세 가지 내결함성 primitive — `RetryPolicy`, `TimeoutPolicy`, `error_handler` — 가 어떻게 동작하고 어떻게 조합되는지를 다룬다. 핵심 전제는 하나다: LangGraph가 실행(execution)을 제어하기 때문에, 각 step이 실패했을 때 무엇을 할지도 워크플로 엔진 안에서 결정할 수 있다 [src: fault-tolerance-in-langgraph].

## 핵심 개념 (Mental Model)

LangGraph는 에이전트를 그래프 위의 이산적 step(노드)들의 집합으로 모델링한다. 전형적인 에이전트는 모델을 호출하는 노드, 모델이 반환한 tool call을 실행하는 노드, 그리고 그 루프를 감싸는 결정론적 로직으로 구성된다 [src: fault-tolerance-in-langgraph]. 내결함성 설정은 이 **노드 단위**로 붙는다. 즉 보호 정책이 자신이 보호하는 로직 바로 옆에 산다는 점이 멘탈 모델의 출발점이다.

세 primitive는 실패의 *시간축*을 따라 역할이 갈린다 [src: fault-tolerance-in-langgraph]:

- **RetryPolicy** — "잠시 뒤 다시 하면 될" transient error를 노드 attempt 단위로 자동 재시도한다. backoff·jitter·재시도 대상 예외 predicate를 갖는다.
- **TimeoutPolicy** — "너무 오래 매달려 있는 attempt"를 transient failure로 취급해 잘라낸다. 즉 timeout은 retry의 특수한 케이스로 위치한다.
- **error_handler** — retry가 *소진된 뒤에* 실패 컨텍스트를 들고 실행되는 노드. cleanup, alert, dead-letter write, 더 싼 모델로의 fallback, 보상(compensation) 라우팅 등이 여기 들어간다.

세 가지를 한 문장으로 묶으면: retry는 "5초 뒤면 될 것"을 처리하고, timeout은 "영원히 안 끝날 것"을 retry로 환원하며, error_handler는 "여러 번 해봤는데도 안 되는 것"의 사후 처리를 맡는다 [src: fault-tolerance-in-langgraph]. 이 세 가지가 워크플로 엔진 *안에* 있다는 사실이 결정적인 이유는, side effect를 다루는 보상 로직(SAGA)을 짤 때 드러난다 — 어느 step이 실제로 완료됐는지를 checkpoint가 기억하므로, 실패 시 *실제로 실행된 것만* 되돌릴 수 있다 [src: fault-tolerance-in-langgraph].

> 단일 출처 주의: durable execution/checkpoint의 정본 설명은 CH-11, HITL resume은 Part 4를 본다. 본 챕터는 노드 경계의 retry/timeout/error-handler 메커니즘에 한정한다. 정확한 클래스/시그니처/파라미터 기본값은 공식 docs 캐싱이 필요하다(discovery-only; docs.langchain.com 링크는 발견 전용).

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    A[node attempt 시작] --> B{예외 발생?}
    B -- 아니오 --> Z[성공: state write 커밋]
    B -- 예 --> C{retry_on 매칭?}
    C -- 아니오 비재시도성 --> H
    C -- 예 --> D{max_attempts 남음?}
    D -- 예 --> E[backoff*jitter 대기] --> A
    D -- 아니오 소진 --> H[ERROR write 커밋]
    H --> G[error_handler 동일 superstep에 스케줄]
    G --> Y[handler 반환: state update / Command goto]

    subgraph TIMEOUT [TimeoutPolicy: attempt 위에 덮임]
      T1[run_timeout 벽시계 캡]
      T2[idle_timeout 진행 신호 없으면 캡]
    end
    A -. 감시 .-> TIMEOUT
    TIMEOUT -. 초과 시 .-> NTE[NodeTimeoutError → transient로 retry 경로 진입]
    NTE --> C
```

위 그림의 핵심은 두 가지다. 첫째, TimeoutPolicy는 attempt를 *감싸서* timeout 발생 시 `NodeTimeoutError`를 던지고, 그 예외가 retry 경로로 흘러든다 [src: fault-tolerance-in-langgraph]. 둘째, error_handler는 retry 소진 후 **같은 execution cycle(LangGraph 용어로 superstep)** 안에 새 task로 스케줄된다 [src: fault-tolerance-in-langgraph].

## 코드 워크스루 (annotated)

세 primitive는 `StateGraph`의 `add_node`에 직접 붙는다. 아래는 모델 호출 노드에 셋을 함께 거는 형태다.

```python
from langgraph.graph import StateGraph
from langgraph.types import RetryPolicy, TimeoutPolicy
from langgraph.errors import NodeError

(
    StateGraph(State)
    .add_node(
        "call_llm",
        call_llm,
        retry_policy=RetryPolicy(max_attempts=4, backoff_factor=2.0),
        timeout=TimeoutPolicy(run_timeout=30, idle_timeout=5),
        error_handler=handle_model_failure,
    )
    ...
)
```

위 코드에서 fault tolerance 설정이 보호 대상 로직(`call_llm`) 바로 옆에 위치한다는 점, 그리고 셋이 한 노드에 자연스럽게 공존한다는 점이 출처가 강조하는 설계다 [src: fault-tolerance-in-langgraph]. 기본값을 한 번에 깔고 싶으면 `set_node_defaults`로 그래프 전역 기본을 두고, 노드별 설정으로 덮어쓸 수 있다 [src: fault-tolerance-in-langgraph].

RetryPolicy는 노드 *attempt마다* 적용되며 지수 backoff·optional jitter·재시도 예외 predicate를 갖는다.

```python
from langgraph.types import RetryPolicy

policy = RetryPolicy(
    initial_interval=0.5,
    backoff_factor=2.0,
    max_interval=128.0,
    max_attempts=3,
    jitter=True,
    retry_on=(ConnectionError, TimeoutError),  # 또는 callable
)
```

기본 `retry_on`은 의도적으로 보수적이다: `ConnectionError`, httpx/requests의 5xx 응답, 그리고 몇몇 일반적 transient 범주를 재시도한다. 반대로 `ValueError`·`TypeError`·`RuntimeError` 같은 거의-항상-버그인 예외는 기본적으로 **재시도하지 않는다** [src: fault-tolerance-in-langgraph]. `retry_on`은 예외 타입 collection이거나, 런타임에 예외가 재시도 기준에 맞는지 검사하는 callable일 수 있다 [src: fault-tolerance-in-langgraph].

TimeoutPolicy는 두 종류의 timeout을 지원한다.

```python
from langgraph.types import TimeoutPolicy

TimeoutPolicy(
    run_timeout=30.0,    # 단일 attempt의 hard 벽시계 캡
    idle_timeout=5.0,    # 관측 가능한 진행이 없는 최대 시간
    refresh_on="auto",   # 또는 "heartbeat"
)
```

`run_timeout`은 단일 attempt의 hard 벽시계 한도로, "N초 넘게는 절대 안 기다린다"가 필요할 때 쓴다. `idle_timeout`은 **진행 신호마다 리셋**된다 — channel write, 스트리밍 chunk(LangChain LLM 모델이 자동 emit), child task event, LangChain callback event가 그 신호다. 그래서 오래 걸리지만 *능동적으로 스트리밍 중*인 작업은 걸리지 않고, *진짜로* hang된 호출만 잘린다 [src: fault-tolerance-in-langgraph]. 직접 작업을 제어하며 자체 진행 beat를 emit한다면 `refresh_on="heartbeat"`로 바꾸고 노드 안에서 `runtime.heartbeat()`를 명시 호출한다 [src: fault-tolerance-in-langgraph]. timeout이 발동하면 attempt가 취소되고 `NodeTimeoutError`가 던져진다 [src: fault-tolerance-in-langgraph].

error_handler는 retry 소진 후 실패 컨텍스트를 주입받아 실행된다.

```python
from langgraph.errors import NodeError

def on_call_llm_failed(state: State, error: NodeError) -> State:
    log.error("call_llm failed after retries: %s", error.error)
    return {"status": "llm_unavailable"}

(
    StateGraph(State)
    .add_node(
        "call_llm",
        call_llm,
        retry_policy=RetryPolicy(max_attempts=4),
        error_handler=on_call_llm_failed,
    )
)
```

이 wiring에서 출처가 짚는 성질들은 다음과 같다 [src: fault-tolerance-in-langgraph]. (1) handler는 **retry가 소진된 뒤에만** 발동한다 — 매 예외마다 돌리고 싶다면 노드 안에 `try/except`를 쓰면 그만이다. (2) 실패 컨텍스트가 `NodeError`로 주입되어 실패 노드명과 예외를 얻을 수 있다(`error.node`, `error.error`). (3) **전이가 atomic하다**: 원본 노드가 실패하면 그 `ERROR` write가 checkpoint에 커밋되고, handler task가 같은 step의 새 task로 스케줄된다. 호스트 프로세스가 handler 도중 crash해도, 다음 resume은 원본 실패 노드가 아니라 handler를 재스케줄한다. (4) handler는 같은 execution cycle(superstep) 안에서 즉시 스케줄되어, 그 step에서 이미 돌던 다른 노드들을 기다리지 않는다. (5) `set_node_defaults`로 전역 기본 handler를 둘 수 있고 per-node `error_handler=`가 항상 이긴다. (6) error_handler에 다시 error_handler를 걸 수는 없어 무한 재귀가 방지된다.

위 동작들 중 atomic 전이·crash 후 handler 재스케줄은 checkpoint 위에서 성립하는 보장이므로, durable execution의 정확한 의미는 CH-11을 참조한다.

## 결정 표 · Use-When / Avoid-When

| Primitive | Use-When | Avoid-When | 비고 |
|---|---|---|---|
| `RetryPolicy` | 5xx, connection reset, rate limit 등 transient; "잠시 뒤면 될" 오류 | `ValueError`/`TypeError` 같은 결정론적 버그(재시도해도 동일 실패), 비멱등 side effect를 노드가 직접 커밋 | `retry_on`을 좁게 잡아 버그를 가리지 말 것 [src: fault-tolerance-in-langgraph] |
| `TimeoutPolicy.run_timeout` | "절대 N초 넘게 안 기다린다"가 명확한 호출 | 정상적으로 길지만 진행 중인 스트리밍/배치 작업(벽시계 캡이 정상 작업을 죽임) | hard cap [src: fault-tolerance-in-langgraph] |
| `TimeoutPolicy.idle_timeout` | 오래 걸리되 스트리밍/콜백으로 진행이 관측되는 작업 | 진행 신호를 전혀 내지 않는 불투명 블로킹 호출(→ run_timeout이 적합) | 신호마다 리셋, `heartbeat` 옵션 [src: fault-tolerance-in-langgraph] |
| `error_handler` | retry 소진 후 cleanup·alert·dead-letter·fallback·보상 라우팅이 필요 | 매 예외마다 처리하고 싶을 때(→ 노드 내 try/except) | 소진 후에만 발동, atomic 전이 [src: fault-tolerance-in-langgraph] |
| `set_node_defaults` | 그래프 전역에 동일 정책을 한 번에 깔 때 | 노드마다 정책이 크게 다른 경우(per-node가 더 명시적) | per-node가 default를 덮음 [src: fault-tolerance-in-langgraph] |
| SAGA(보상) 조합 | 다단계 side effect를 단일 DB 트랜잭션으로 못 묶는 분산 흐름 | side effect가 없는 순수 계산 그래프 | `completed` 추적으로 실행분만 undo [src: fault-tolerance-in-langgraph] |

## Failure Modes & Troubleshooting

- **버그를 retry가 가린다.** `retry_on`을 너무 넓게 잡으면 `ValueError` 같은 결정론적 실패가 max_attempts만큼 반복되며 지연·비용만 늘린다. 기본 `retry_on`이 보수적인 이유가 이것이다 — 프로그래밍 버그는 재시도 대상이 아니다 [src: fault-tolerance-in-langgraph].
- **비멱등 노드의 중복 side effect.** retry는 attempt를 다시 실행하므로, 노드가 결제·외부 write 같은 비멱등 작업을 직접 커밋하면 중복이 발생한다. side effect는 멱등 키를 쓰거나 SAGA 보상으로 되돌릴 수 있게 설계한다 [src: fault-tolerance-in-langgraph].
- **그래프가 무한정 hang.** 명시적 timeout이 없으면 stuck HTTP나 frozen subprocess가 run 전체를 무한히 잡는다. `run_timeout`(또는 진행 관측이 되면 `idle_timeout`)을 둔다 [src: fault-tolerance-in-langgraph].
- **idle_timeout 오발동.** 진행 신호를 안 내는 작업에 `idle_timeout`만 걸면 정상 작업이 잘린다. 자체 진행을 내려면 `refresh_on="heartbeat"` + `runtime.heartbeat()`, 신호가 없으면 `run_timeout`을 쓴다 [src: fault-tolerance-in-langgraph].
- **handler 도중 crash 시 중복 실행 우려.** 전이가 atomic하고 ERROR write가 checkpoint에 커밋되므로, resume은 원본 실패 노드가 아니라 handler를 재스케줄한다. "에러 단계에 들어간 뒤 정규 단계로 못 돌아가는" critical 흐름에서 이 성질이 중요하다 [src: fault-tolerance-in-langgraph].
- **handler가 또 실패하면?** error_handler에는 다시 error_handler를 걸 수 없어 무한 재귀가 없다 — 대신 handler 내부 로직이 스스로 견고해야 한다 [src: fault-tolerance-in-langgraph].
- **부분 완료된 다단계 흐름이 bad state로 고착.** 좌석 예약은 됐는데 결제가 실패하면 reservation이 갈 곳을 잃는다. 전체 재시도로 풀지 말고 step별 retry + 실행분만 undo하는 보상으로 푼다 [src: fault-tolerance-in-langgraph].

## Worked Example

출처의 항공권 예약 SAGA를 그대로 따라간다. 예약은 단일 동작이 아니라 "좌석 예약 → 결제 → 발권"의 시퀀스이고, 각 step이 외부 시스템과 통신하며 어느 것이든 실패할 수 있다 [src: fault-tolerance-in-langgraph]. naive하게 전체를 retry하면, 좌석은 잡혔는데 결제/발권이 깨질 때 reservation이 bad state로 남는다. 필요한 것은 step별 개별 retry, 그리고 한 step의 retry가 소진되면 *실제로 실행된 step만* 역순으로 undo하는 것이다(실패한 step도 상태 불명이므로 포함) [src: fault-tolerance-in-langgraph].

```python
from typing import TypedDict, Annotated, Literal
import operator
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, RetryPolicy
from langgraph.errors import NodeError

class BookingState(TypedDict, total=False):
    booking_id: str
    seat: str
    payment_ref: str
    ticket_no: str
    completed: Annotated[list[str], operator.add]  # step별 누적

def to_compensate(state: BookingState, error: NodeError) -> Command:
    # retry 소진된 step을 보상 노드로 라우팅(실패 노드 포함)
    return Command(
        update={"completed": [f"FAILED:{error.node}"]},
        goto="compensate",
    )

def compensate(state) -> Command[Literal["__end__"]]:
    # completed를 보고 실제 실행분만 역순으로 undo → all-or-nothing 유지
    if "issue_ticket" in state["completed"]:
        void_ticket(state)
    if "process_payment" in state["completed"]:
        refund_payment(state)
    if "reserve_seat" in state["completed"]:
        release_seat(state)
    return Command(goto=END)

graph = (
    StateGraph(BookingState)
    .set_node_defaults(retry_policy=RETRYABLE, error_handler=to_compensate)
    .add_node("reserve_seat", reserve_seat)
    .add_node("process_payment", process_payment)
    .add_node("issue_ticket", issue_ticket)
    .add_node("compensate", compensate)
    .add_edge(START, "reserve_seat")
    .add_edge("reserve_seat", "process_payment")
    .add_edge("process_payment", "issue_ticket")
    .add_edge("issue_ticket", END)
    .compile(checkpointer=checkpointer)
)
```

이 구성이 주는 것은 세 가지다 [src: fault-tolerance-in-langgraph]: (1) step별 backoff retry, (2) 어느 step이든 retry 소진 시 `compensate`로의 atomic 전이, (3) 어떤 step이 실제로 완료됐는지를 추적하는 persistent state(`completed`) — 덕분에 `compensate`는 되돌려야 할 것만 되돌린다. `set_node_defaults`로 모든 step이 같은 retry 정책과 같은 fallback 타깃을 공유하되, per-step override는 여전히 가능하다 [src: fault-tolerance-in-langgraph].

내 가게 매니저 관점으로 옮기면, 결제·재고 차감·알림처럼 되돌리기 어려운 high-consequence write-path에 이 패턴이 직접 매핑된다. 단 권한·격리·룰엔진의 강제는 프롬프트가 아니라 코드/테스트로 한다는 본 레포 원칙은 그대로 유지되며, 위 SAGA는 그 위에 얹는 내결함성 골격일 뿐이다.

## 근거 (Sources)

- [src: fault-tolerance-in-langgraph] — RetryPolicy·TimeoutPolicy·error_handler의 역할 구분, retry_on 기본 동작, idle/run timeout과 heartbeat, error_handler의 atomic 전이·superstep 스케줄·재귀 금지, SAGA 보상 예제. 본 글은 패턴/아키텍처 증거이며 normative API가 아니다. 정확한 클래스/파라미터 기본값/시그니처는 공식 Fault tolerance docs 캐싱이 필요하다(discovery-only). 벤더가 언급한 "1% transient failure rate"류 수치는 보고된(reported) 서술로만 취급한다.
