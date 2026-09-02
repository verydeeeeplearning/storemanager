```json
{
  "id": "HB-10-saga-compensation",
  "title": "SAGA·보상 트랜잭션(Compensation)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-02",
  "chapter": "CH-10",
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

# SAGA·보상 트랜잭션(Compensation)

분산 시스템에서 "여러 외부 시스템을 건드리는 다단계 작업"은 단일 DB 트랜잭션으로 묶을 수 없다. 좌석을 잡고(reserve), 결제하고(payment), 발권하는(ticket) 항공 예약처럼 각 단계가 별도 외부 시스템을 호출하면, 중간 단계가 실패했을 때 `ROLLBACK` 한 방으로 되돌릴 방법이 없다. 이때 표준 해법이 **SAGA 패턴**이다: 각 단계를 개별적으로 재시도하고, 어느 단계가 재시도까지 소진하면 **이미 실행된 단계만 역순으로 되돌리는 보상(compensation) 트랜잭션**을 실행한다 [src: fault-tolerance-in-langgraph]. 이 챕터는 LangGraph의 세 가지 fault-tolerance 프리미티브(`RetryPolicy`, `TimeoutPolicy`, `error_handler`)가 어떻게 합성되어 워크플로 엔진 내부에서 SAGA를 자연스럽게 구현하는지를 다룬다. 내구 실행·체크포인트의 정본 메커니즘은 CH-11, HITL resume의 정본은 Part 4를 참조하라 — 여기서는 "실패 → 보상" 경로의 설계에 집중한다.

## 핵심 개념 (Mental Model)

LangGraph는 에이전트를 노드(node)들의 그래프로 모델링한다. 모델 호출 노드, 도구 실행 노드, 그 사이를 감싸는 결정적 로직 노드가 전형적인 구성이다. **실행을 LangGraph가 제어하기 때문에, 각 단계가 실패했을 때 무엇을 할지도 LangGraph 안에서 처리하는 것이 자연스럽다** [src: fault-tolerance-in-langgraph]. 행복 경로(happy path)는 쉽지만, 프로덕션에서 살아남게 만드는 에러 처리 보일러플레이트(재시도·타임아웃·폴백)가 비즈니스 로직보다 길어지는 경우가 흔하다 [src: fault-tolerance-in-langgraph].

세 프리미티브는 추상화 계층이 다른 세 종류의 실패에 대응한다:

1. **`RetryPolicy`** — "잠시 후 다시 하면 될" 일시적(transient) 실패. LLM 5xx, vector store 연결 리셋, 다운스트림 HTTP 일시 장애. 노드 시도(per node attempt)마다 지수 백오프·jitter·재시도 조건 predicate를 적용한다 [src: fault-tolerance-in-langgraph].
2. **`TimeoutPolicy`** — "너무 오래 매달려 있어서 일시적 실패로 취급되는" 경우. 타임아웃은 본질적으로 transient failure의 특수 케이스다 [src: fault-tolerance-in-langgraph].
3. **`error_handler`** — "재시도를 다 써버렸을 때" 도는 노드. 실패 컨텍스트가 주입되며, **보상·정리·알림·폴백 라우팅**이 여기서 일어난다 [src: fault-tolerance-in-langgraph].

SAGA의 핵심 통찰은: 전체를 한꺼번에 재시도하면 망가진다는 것이다. 좌석은 잡혔는데 결제가 실패하면, 통째로 재시도해도 좌석은 이미 나쁜 상태에 갇혀 있다. **각 단계를 개별적으로 재시도하고, 소진 시 이미 실행된 단계만(실패한 단계 포함 — 부분 효과가 남았을지 알 수 없으므로) 역순으로 되돌려야 한다** [src: fault-tolerance-in-langgraph]. 이 "되돌리기 = 보상 트랜잭션"이 `error_handler`로 라우팅되는 별도 노드다.

워크플로 엔진 내부에서 이를 처리할 때의 결정적 이점은 **전이의 원자성(atomic transition)**이다. 원래 노드가 실패하면 그 `ERROR` write가 체크포인트에 커밋되고, 보상 핸들러 태스크가 같은 step의 새 태스크로 스케줄된다. 호스트 프로세스가 핸들러 중간에 크래시해도, 다음 재개 시 원래 실패 노드가 아니라 핸들러가 다시 스케줄된다 [src: fault-tolerance-in-langgraph]. (이 영속성·재개 메커니즘의 정본은 CH-11.)

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    START([START]) --> A[reserve_seat]
    A -->|성공| B[process_payment]
    B -->|성공| C[issue_ticket]
    C -->|성공| END([END])

    A -. retry 소진 .-> H{{error_handler<br/>to_compensate}}
    B -. retry 소진 .-> H
    C -. retry 소진 .-> H
    H -->|goto=compensate| K[compensate]
    K -->|completed 역순 undo| END

    subgraph 노드별_정책[모든 노드 set_node_defaults]
      P1[RetryPolicy: 백오프+jitter]
      P2[error_handler 공통 타겟]
    end
```

ASCII로 본 "단계 진행 vs 보상 경로"의 상태 흐름:

```
 정상 경로 (forward):
   reserve_seat --> process_payment --> issue_ticket --> END
   completed=[rs]    completed=[rs,pp]   completed=[rs,pp,it]

 실패 경로 (예: process_payment가 retry 소진):
   reserve_seat(OK) --> process_payment(FAIL after retries)
                              |
                              v  error_handler 원자적 전이
                        compensate
                              |
       completed=[rs, FAILED:process_payment] 를 역순 검사
       it 없음        -> void_ticket  건너뜀
       pp 없음(미완료) -> refund_payment 건너뜀
       rs 있음        -> release_seat 실행
                              |
                              v
                             END  (좌석 해제 완료, all-or-nothing 유지)
```

## 코드 워크스루 (annotated)

먼저 단일 노드에 세 프리미티브를 붙이는 기본 형태. 정책이 보호 대상 로직 바로 옆에 선언된다.

```python
from langgraph.graph import StateGraph
from langgraph.types import RetryPolicy, TimeoutPolicy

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

위 형태에서 세 정책이 모두 `add_node`에 직접 붙는다는 점이 핵심이며, fault tolerance 설정이 로직과 같은 자리에 놓인다 [src: fault-tolerance-in-langgraph]. `RetryPolicy`는 지수 백오프와 재시도 조건을 받는다. 기본 `retry_on`은 보수적이어서 `ConnectionError`·httpx/requests의 5xx 같은 transient만 재시도하고, `ValueError`·`TypeError`·`RuntimeError`처럼 거의 항상 프로그래밍 버그인 예외는 재시도하지 않는다 [src: fault-tolerance-in-langgraph].

`TimeoutPolicy`는 두 종류의 타임아웃을 지원한다. `run_timeout`은 단일 시도에 대한 하드 벽시계(wall-clock) 상한이고, `idle_timeout`은 "관측 가능한 진행(progress)"이 없을 때 발동하는 상한이다. 진행 신호(채널 write, 스트림 청크, child task 이벤트, 콜백)가 들어올 때마다 idle 타이머가 리셋되므로, 오래 걸리지만 활발히 스트리밍하는 작업은 걸리지 않고 *진짜로* 멈춘 호출만 잡힌다 [src: fault-tolerance-in-langgraph]. (스트리밍/DeltaChannel 메커니즘의 정본은 CH-12.) 타임아웃이 발동하면 시도가 취소되고 `NodeTimeoutError`가 raise된다.

이제 SAGA 본체. 보상 라우터(`error_handler`)와 보상 노드(`compensate`)가 분리되어 있다.

```python
from typing import TypedDict, Annotated, Literal
import operator
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, RetryPolicy
from langgraph.errors import NodeError

class BookingState(TypedDict, total=False):
    booking_id: str
    seat: str          # 좌석 예약 후 설정
    payment_ref: str   # 결제 캡처 후 설정
    ticket_no: str     # 발권 후 설정
    completed: Annotated[list[str], operator.add]  # 단계별 누적

def to_compensate(state: BookingState, error: NodeError) -> Command:
    # 재시도 소진된 단계를 compensate로 라우팅.
    # 실패 노드도 completed에 FAILED:로 기록(부분 효과 가능성).
    return Command(
        update={"completed": [f"FAILED:{error.node}"]},
        goto="compensate",
    )

def compensate(state) -> Command[Literal["__end__"]]:
    # completed를 역순으로 검사해, 실제로 실행된 단계만 되돌린다.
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

설계의 요점들. `to_compensate`는 `NodeError`에서 실패 노드 이름(`error.node`)과 예외(`error.error`)를 꺼낼 수 있고, `Command(goto="compensate")`로 보상 노드를 향한다 [src: fault-tolerance-in-langgraph]. 각 forward 노드는 성공 시 `completed`에 자기 이름을 추가(`operator.add`로 누적)하므로, `compensate`는 `state["completed"]`만 보면 "무엇이 실제로 실행됐는지"를 알 수 있다. `compensate`는 역순(ticket → payment → seat)으로 검사하여 실행된 것만 되돌려 all-or-nothing을 유지한다 [src: fault-tolerance-in-langgraph]. `set_node_defaults`로 모든 일반 노드에 공통 retry 정책과 공통 보상 타겟을 한 번에 걸되, 노드별 `error_handler=`가 항상 우선한다 [src: fault-tolerance-in-langgraph].

주의할 정직성 플래그: 위 식별자(`RetryPolicy`·`TimeoutPolicy`·`Command`·`set_node_defaults`·`NodeError` 등)는 블로그가 제시한 패턴 예시다. **정확한 시그니처·파라미터 기본값·import 경로는 공식 docs 캐싱이 필요(discovery-only)**하며 docs.langchain.com 링크는 discovery 전용으로만 사용한다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use (이 패턴) | Avoid (다른 접근) |
|---|---|---|
| 여러 외부 시스템을 순차로 건드리고 단일 DB 트랜잭션으로 못 묶음 | SAGA + `error_handler`→`compensate` 노드 | 단순 `try/except` 통짜 재시도 |
| LLM 5xx·연결 리셋 등 일시 장애 | `RetryPolicy`(백오프+jitter, 보수적 `retry_on`) | 노드마다 수동 재시도 래퍼 ~25줄 반복 |
| 멈춘 HTTP/서브프로세스가 그래프를 무한 정지 | `TimeoutPolicy.run_timeout`(하드 캡) | 타임아웃 없이 방치 |
| 오래 걸리지만 스트리밍으로 살아있는 작업 | `idle_timeout`(진행 신호로 리셋) | `run_timeout`만 짧게 걸어 정상 작업 죽이기 |
| 재시도 소진 후 정리·알림·dead-letter·폴백 라우팅 | `error_handler`(소진 후에만 발동) | 노드 내부 `try/except`(매 예외마다 발동) |
| 보상 핸들러 도중 크래시 안전성 필요 | 체크포인트 원자 전이(핸들러 재스케줄) | 핸들러를 일반 분기 엣지로만 구성 |
| 거의 항상 버그인 `ValueError`/`TypeError` | 재시도하지 않음(기본 동작) | 무차별 재시도로 버그 은폐 |
| 보상의 보상이 필요한 무한 중첩 | 불필요 — 핸들러에 또 핸들러 못 검 | 재귀적 에러 핸들러 시도 |

## Failure Modes & Troubleshooting

- **부분 효과 누락**: 결제 노드가 "캡처는 됐는데 응답 전 타임아웃"으로 실패하면, `completed`에 `process_payment`가 없을 수 있다. 그래서 `to_compensate`는 실패 노드를 `FAILED:<node>`로 기록한다 — 부분 효과 가능성을 보상 로직이 인지하도록 [src: fault-tolerance-in-langgraph]. `compensate`에서 `FAILED:` 마커도 함께 검사해 멱등 환불/해제를 시도해야 한다.
- **보상이 비멱등(non-idempotent)**: 호스트가 핸들러 중간 크래시 후 재개하면 보상이 다시 돈다. `release_seat`/`refund_payment`는 반드시 멱등(예: payment_ref 기준 중복 환불 방지)으로 구현해야 한다. 원자 전이가 "핸들러 재스케줄"을 보장하기 때문이다 [src: fault-tolerance-in-langgraph].
- **버그를 재시도로 은폐**: `retry_on`에 광범위한 예외를 넣으면 `ValueError` 같은 결정적 버그가 백오프 끝에야 드러난다. 기본의 보수적 `retry_on`을 유지하라 [src: fault-tolerance-in-langgraph].
- **스트리밍 작업이 idle_timeout에 걸림**: 진행 신호가 자동 방출되지 않는 커스텀 노드는 `refresh_on="heartbeat"`로 바꾸고 노드 내부에서 명시적으로 heartbeat를 호출해야 한다 [src: fault-tolerance-in-langgraph]. (정확한 호출 API는 docs 캐싱 필요.)
- **에러 핸들러에 또 에러**: 핸들러용 에러 핸들러는 설정할 수 없어 무한 재귀가 차단된다 [src: fault-tolerance-in-langgraph]. 핸들러 내부 실패는 핸들러 코드에서 직접 방어해야 한다.
- **핸들러가 다른 노드를 기다린다고 오해**: 에러 핸들러는 실패 시점의 superstep에서 즉시 함께 스케줄되며, 같은 step의 다른 노드를 기다리지 않고 그들도 핸들러를 기다리지 않는다 [src: fault-tolerance-in-langgraph]. 보상이 다른 노드 완료에 의존하지 않게 설계하라.

## Worked Example

**시나리오**: 항공 예약 SAGA에서 `issue_ticket`만 발권 API 장애로 4회 재시도 후 소진. 좌석·결제는 이미 완료.

1. `reserve_seat` 성공 → `completed=["reserve_seat"]`, `seat="12A"`.
2. `process_payment` 성공 → `completed=["reserve_seat","process_payment"]`, `payment_ref="pay_abc123"`.
3. `issue_ticket` 발권 API가 계속 5xx → `RetryPolicy(max_attempts)`까지 백오프 재시도 후 소진. `ERROR` write가 체크포인트에 커밋된다 [src: fault-tolerance-in-langgraph].
4. 공통 `error_handler=to_compensate`가 같은 superstep에서 원자적으로 스케줄. `Command(update={"completed":["FAILED:issue_ticket"]}, goto="compensate")` 반환 → `completed=["reserve_seat","process_payment","FAILED:issue_ticket"]`.
5. `compensate`가 역순 검사:
   - `"issue_ticket" in completed`? → 정상 완료 마커는 없음(있는 건 `FAILED:issue_ticket`). 발권이 부분 성공했을 수 있으니, 보강된 보상 로직은 `FAILED:issue_ticket`도 보고 `void_ticket`을 멱등 호출하도록 설계한다.
   - `"process_payment" in completed`? → 예 → `refund_payment(state)` (payment_ref 기준 멱등 환불).
   - `"reserve_seat" in completed`? → 예 → `release_seat(state)` (좌석 해제).
6. `Command(goto=END)`로 종료. 외부 상태는 좌석 해제·결제 환불 완료 → 예약이 부분 상태로 갇히지 않고 all-or-nothing이 유지된다 [src: fault-tolerance-in-langgraph].

**크래시 주입 변형**: 5단계의 `refund_payment` 직후 호스트가 죽으면, 재개 시 LangGraph는 `issue_ticket`이 아니라 `compensate` 핸들러를 다시 스케줄한다 [src: fault-tolerance-in-langgraph]. `refund_payment`가 멱등이면 이중 환불 없이 `release_seat`까지 완주한다. 이 "핸들러 단위 재개"가 워크플로 엔진 안에서 SAGA를 돌릴 때 얻는 결정적 신뢰성 이득이다. 자율성이 높아지고 행위 결과가 고비용·비가역일수록(결제·발권·내부 서비스 호출) 1%의 transient 실패율도 수십 단계에 걸쳐 빠르게 누적되므로, 이런 보상 경로의 내구성이 곧 프로덕션 신뢰성의 기준선이 된다 [src: fault-tolerance-in-langgraph].

## 근거 (Sources)
- [src: fault-tolerance-in-langgraph]
