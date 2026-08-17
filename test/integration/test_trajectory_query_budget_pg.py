"""이벤트 1건이 쓰는 쿼리 수에 **상한**을 둔다 (PLAN_51 §10.9 · 검토 테스트 §3).

## 왜 "측정·기록" 이 아니라 pass/fail 인가

검토가 이렇게 지적했다:

> R-2("record_run이 이벤트당 ~4 쿼리")는 "통합테스트에서 지연을 측정·기록"으로만 되어 있어
> **자동 회귀 게이트가 아니다.** 나중에 쿼리가 5, 6회로 늘어나도 어떤 테스트도 실패하지 않는다.

지연 기반 게이트는 CI 에서 흔들린다(머신·부하). **호출 횟수**는 결정론적이라 게이트로 쓸 수
있다. 그래서 여기서는 시간이 아니라 `execute` 호출 수를 센다.

## 🔒 대역을 손으로 만들지 않는다 — 실 커넥션을 감싼다

psycopg 커넥션 fake 를 새로 쓰면 그 fake 가 실물보다 관대해질 수 있다
(`[[narrow-test-runs-hide-broken-doubles]]` — *대역은 실물과 같은 봉쇄 의미를 가져야 한다*).
그래서 **실 커넥션에 위임하는 계수 프록시**만 둔다 — `CountingSpanExporter` 가 실
`SpanExporter` 를 감싼 것과 같은 모양이다(Phase 1). 쿼리는 실제로 실행되고 트리거·RLS·
`FOR UPDATE` 가 전부 실물대로 돈다.

## 예산에 무엇이 포함되나 — 실측 **5**다(검토의 "~4" 가 하나 적었다)

게이트로 만들자마자 문서의 숫자가 틀렸다는 것이 드러났다. `append_next` 1회의 실제 열거:

| # | 쿼리 | 용도 |
|---|---|---|
| 1 | `SELECT set_config('app.tenant_id', …, true)` | 트랜잭션 로컬 GUC — RLS |
| 2 | `SELECT … FROM graph_runs … FOR UPDATE` | 부모 행 락 + frozen identity/policy |
| 3 | `SELECT * FROM agent_trajectory_events … AND span_id=%s` | 멱등 판정 |
| 4 | `SELECT COALESCE(max(event_seq),0)+1` | seq 배정 |
| 5 | `INSERT INTO agent_trajectory_events(…)` | 기록 |

🔑 4번은 `enforce_trajectory_sequence` 트리거가 **다시** 계산하는 값이다. 낭비가 아니라
설계다 — 클라이언트가 배정하고 DB 가 연속성을 검증한다(둘이 어긋나면 트리거가 raise).

트리거가 잡는 락·집계는 **DB 안**이라 여기서 세지 않는다 — 클라이언트 왕복이 아니기
때문이다(그 사실은 `test_trajectory_append_cost_budget.py` 가 별도로 고정한다).
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any
from uuid import uuid4

import pytest
from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore

from test.builders import make_identity, make_policy
from test.conftest import DB_TENANT_A
from test.integration.test_runtime_trajectory_eval_canary_pg import _envelope

pytestmark = pytest.mark.integration

#: 이벤트 1건당 허용 `execute` 호출 수 — **실측값**이다(docstring 표 참조).
#: 늘리려면 어느 쿼리가 왜 늘었는지 근거가 있어야 한다. 실패 메시지가 전량을 열거한다.
QUERY_BUDGET_PER_EVENT = 5

BASELINE_REF = "trace-baseline:budget-test"


class _CountingCursor:
    """실 커서에 전량 위임하고 `execute` 만 센다."""

    def __init__(self, inner: Any, calls: list[str]) -> None:
        self._inner = inner
        self._calls = calls

    def execute(self, query: Any, *args: Any, **kwargs: Any) -> Any:
        self._calls.append(str(query)[:70])
        return self._inner.execute(query, *args, **kwargs)

    def __enter__(self) -> _CountingCursor:
        self._inner.__enter__()
        return self

    def __exit__(self, *exc: Any) -> Any:
        return self._inner.__exit__(*exc)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _CountingConn:
    """실 커넥션에 전량 위임한다. `conn.execute`(GUC 경로)도 센다."""

    def __init__(self, inner: Any, calls: list[str]) -> None:
        self._inner = inner
        self._calls = calls

    def execute(self, query: Any, *args: Any, **kwargs: Any) -> Any:
        self._calls.append(str(query)[:70])
        return self._inner.execute(query, *args, **kwargs)

    def cursor(self, *args: Any, **kwargs: Any) -> _CountingCursor:
        return _CountingCursor(self._inner.cursor(*args, **kwargs), self._calls)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def _counting_factory(base: Any, calls: list[str]) -> Any:
    @contextmanager
    def factory():  # type: ignore[no-untyped-def]
        with base() as conn:
            yield _CountingConn(conn, calls)

    return factory


def _prepared(run_store, scope_a, app_conn_factory, calls):  # type: ignore[no-untyped-def]
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        trace_id=f"trace:{run_id}",
        event_id=f"event:{run_id}",
        idempotency_key=f"run:{run_id}",
    )
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        redaction_policy_ref="redact-contact-v1",
        trace_policy_ref="trace-redacted-v1",
    )
    run_store.create(identity, policy, scope_a, capability="mon03")
    # baseline 등록은 예산 밖이다 — run 당 1회고 캐시된다. 계수는 그 뒤에 시작한다.
    PostgresTrajectoryStore(app_conn_factory).register_baseline(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        baseline_ref=BASELINE_REF,
        revision=1,
        required_events_by_path={"no_action": ("agent.run", "trace.persist")},
    )
    store = PostgresTrajectoryStore(_counting_factory(app_conn_factory, calls))
    return store, identity, policy


def test_one_event_stays_within_the_query_budget(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """🔑 지연이 아니라 **호출 횟수**를 센다 — CI 에서 흔들리지 않는 게이트다."""
    calls: list[str] = []
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory, calls)

    store.append_next(
        _envelope(identity, policy, 1, "agent.run"), identity, policy, baseline_ref=BASELINE_REF
    )

    assert calls, "양성 대조 실패: 계수 프록시가 아무 쿼리도 보지 못했다"
    assert len(calls) <= QUERY_BUDGET_PER_EVENT, (
        f"이벤트 1건이 {len(calls)} 쿼리를 쓴다(예산 {QUERY_BUDGET_PER_EVENT}):\n"
        + "\n".join(f"  {index + 1}. {sql}" for index, sql in enumerate(calls))
    )


def test_the_budget_is_per_event_not_amortised(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """N 이벤트가 N×예산 안에 있어야 한다 — 첫 건만 싸고 뒤가 비싼 형태를 막는다."""
    calls: list[str] = []
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory, calls)

    events = 3
    for seq, name in enumerate(("agent.run", "agent.step", "trace.persist"), start=1):
        store.append_next(
            _envelope(identity, policy, seq, name), identity, policy, baseline_ref=BASELINE_REF
        )

    assert len(calls) <= QUERY_BUDGET_PER_EVENT * events, (
        f"{events} 이벤트가 {len(calls)} 쿼리를 쓴다(예산 {QUERY_BUDGET_PER_EVENT * events})"
    )


def test_a_replayed_event_costs_no_more_than_a_new_one(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """멱등 재발화가 더 비싸면 재시도 폭풍이 DB 를 때린다."""
    calls: list[str] = []
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory, calls)
    template = _envelope(identity, policy, 1, "agent.run")

    store.append_next(template, identity, policy, baseline_ref=BASELINE_REF)
    first = len(calls)
    calls.clear()
    result, _ = store.append_next(template, identity, policy, baseline_ref=BASELINE_REF)

    assert result.created is False, "같은 span_id 가 새 이벤트로 들어갔다 — 멱등이 깨졌다"
    assert len(calls) <= first, f"재발화가 {len(calls)} 쿼리(최초 {first})"


#: 배치 서두(run 당 1회로 접히는 부분): GUC · `graph_runs FOR UPDATE` · 멱등 판정 · seq 배정.
BATCH_PREAMBLE_QUERIES = 4


def test_a_batch_folds_the_per_event_preamble(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """🔑 배치의 값이 실제로 여기 있다 — 서두 4개가 run 당 1회로 접히고 INSERT 만 N회 남는다.

    이 수치가 `append_many` 를 만든 근거다. 단건 경로는 같은 3건에 3×5=15 쿼리를 쓴다.
    """
    calls: list[str] = []
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory, calls)
    events = ("privacy.policy_decision", "redaction.apply", "output.sanitize")

    store.append_many(
        [_envelope(identity, policy, seq, name) for seq, name in enumerate(events, start=1)],
        identity,
        policy,
        baseline_ref=BASELINE_REF,
    )

    expected = BATCH_PREAMBLE_QUERIES + len(events)
    assert len(calls) <= expected, f"{len(calls)} 쿼리(예산 {expected}):\n" + "\n".join(
        f"  {index + 1}. {sql}" for index, sql in enumerate(calls)
    )
    assert len(calls) < QUERY_BUDGET_PER_EVENT * len(events), (
        "배치가 단건 경로보다 싸지 않다 — 그렇다면 이 기능의 근거가 없다"
    )
