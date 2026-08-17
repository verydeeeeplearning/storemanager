"""`append_many` — N 이벤트를 한 트랜잭션·락 1회로 기록한다 (PLAN_51 §10.9, 사용자 지시).

## 🔒 경로를 둘로 만들지 않는다

이 항목을 처음에 반대한 이유가 *"트라제토리 이벤트를 쓰는 경로가 2개가 된다"* 였다
(`[[upsert-tests-half-the-code]]` — 한 값을 만드는 경로가 둘인데 한쪽만 탄다). 그래서
`append_next` 를 **`append_many([envelope])` 의 특수 케이스**로 만든다. 실 경로는 하나이고,
기존 `append_next` 테스트 전부가 그대로 배치 경로의 회귀 센서가 된다.

이 파일은 그 위에 **배치에서만 새로 생기는 위험**을 본다:

| 위험 | 왜 배치에서만 생기나 |
|---|---|
| seq 불연속 | 클라이언트가 seq 를 N개 배정한다. 트리거는 행마다 `max+1` 을 요구한다 |
| 멱등 혼재 | 배치 일부만 이미 있을 수 있다(재시도가 중간에 죽은 경우) |
| 순서 뒤바뀜 | 한 트랜잭션 안이라 INSERT 순서가 곧 seq 순서다 |
| 배치 내 중복 span_id | 호출자 버그. 조용히 하나만 넣으면 이벤트가 사라진다 |
| 부분 실패 | 하나가 거부되면 **전부** 롤백돼야 한다 — 반쪽 트레이스가 남으면 안 된다 |
"""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore

from test.builders import make_identity, make_policy
from test.conftest import DB_TENANT_A
from test.integration.test_runtime_trajectory_eval_canary_pg import _envelope

pytestmark = pytest.mark.integration

BASELINE_REF = "trace-baseline:many-test"
BATCH = ("privacy.policy_decision", "redaction.apply", "output.sanitize")


def _prepared(run_store, scope_a, app_conn_factory):  # type: ignore[no-untyped-def]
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
    store = PostgresTrajectoryStore(app_conn_factory)
    store.register_baseline(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        baseline_ref=BASELINE_REF,
        revision=1,
        required_events_by_path={"no_action": ("agent.run", "trace.persist")},
    )
    return store, identity, policy


def _batch(identity, policy, names=BATCH, start=1):  # type: ignore[no-untyped-def]
    return [_envelope(identity, policy, seq, name) for seq, name in enumerate(names, start=start)]


def test_a_batch_lands_in_order_with_contiguous_sequences(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """🔑 트리거가 행마다 `max(event_seq)+1` 을 요구한다 — 배치가 그것을 만족해야 한다."""
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory)

    results = store.append_many(
        _batch(identity, policy), identity, policy, baseline_ref=BASELINE_REF
    )

    assert [result.created for result, _ in results] == [True, True, True]
    assert [stored.event_seq for _, stored in results] == [1, 2, 3]
    rows = store.list_run(tenant_id=DB_TENANT_A, run_id=identity.run_id)
    assert [row.event_name for row in rows] == list(BATCH), "저장 순서가 발화 순서와 다르다"
    assert [row.event_seq for row in rows] == [1, 2, 3]


def test_a_batch_continues_after_events_already_written_individually(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """단건 경로와 배치 경로가 같은 run 에 섞여도 seq 가 이어져야 한다."""
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory)
    store.append_next(
        _envelope(identity, policy, 1, "agent.run"), identity, policy, baseline_ref=BASELINE_REF
    )

    results = store.append_many(
        _batch(identity, policy, start=2), identity, policy, baseline_ref=BASELINE_REF
    )

    assert [stored.event_seq for _, stored in results] == [2, 3, 4]


def test_a_partially_replayed_batch_reports_which_rows_were_new(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """🚨 재시도가 배치 중간에서 죽었던 경우다 — 일부만 이미 있다.

    이미 있는 것은 `created=False` 로, 나머지는 새 seq 로 이어져야 한다. 여기서 seq 를
    envelope 개수만큼 밀면 트리거가 불연속으로 raise 한다.
    """
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory)
    envelopes = _batch(identity, policy)
    store.append_next(envelopes[0], identity, policy, baseline_ref=BASELINE_REF)

    results = store.append_many(envelopes, identity, policy, baseline_ref=BASELINE_REF)

    assert [result.created for result, _ in results] == [False, True, True]
    assert [stored.event_seq for _, stored in results] == [1, 2, 3]
    rows = store.list_run(tenant_id=DB_TENANT_A, run_id=identity.run_id)
    assert len(rows) == 3, "재발화가 이벤트를 복제했다"


def test_a_fully_replayed_batch_writes_nothing_new(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory)
    envelopes = _batch(identity, policy)
    store.append_many(envelopes, identity, policy, baseline_ref=BASELINE_REF)

    again = store.append_many(envelopes, identity, policy, baseline_ref=BASELINE_REF)

    assert [result.created for result, _ in again] == [False, False, False]
    assert len(store.list_run(tenant_id=DB_TENANT_A, run_id=identity.run_id)) == 3


def test_a_duplicate_span_id_inside_one_batch_is_rejected(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """호출자 버그를 조용히 삼키면 이벤트가 **사라진다** — 시끄럽게 막는다."""
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory)
    first = _envelope(identity, policy, 1, "privacy.policy_decision")
    clash = replace(_envelope(identity, policy, 2, "redaction.apply"), span_id=first.span_id)

    with pytest.raises(ValueError, match="duplicate"):
        store.append_many([first, clash], identity, policy, baseline_ref=BASELINE_REF)

    assert store.list_run(tenant_id=DB_TENANT_A, run_id=identity.run_id) == ()


def test_one_rejected_event_rolls_the_whole_batch_back(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """🔒 반쪽 트레이스가 남으면 커버리지 판정이 거짓말을 한다 — 전부 또는 전무다."""
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory)
    # 거부는 **첫 INSERT 뒤에** 일어나야 한다 — 그래야 롤백을 실제로 시험한다.
    # 사전검증에서 걸리는 값을 쓰면 아무것도 삽입되기 전에 죽어 이 테스트가 공허해진다.
    stored_first = _envelope(identity, policy, 1, "output.sanitize")
    store.append_next(stored_first, identity, policy, baseline_ref=BASELINE_REF)
    fresh = _envelope(identity, policy, 2, "privacy.policy_decision")
    # 같은 span_id 인데 불변 필드가 다르다 → `_replayed` 가 거부한다(재발화 위조 방지).
    tampered = replace(stored_first, payload_ref="payload:tampered", payload_ref_acl="tenant:read")

    # 🔒 `Exception` 으로 넓게 잡으면 **메서드가 없어서** 나는 `AttributeError` 로도 통과한다
    #    — RED 단계에서 실제로 그렇게 통과했다. 거부 사유를 좁혀 둔다.
    with pytest.raises((ValueError, CheckViolation)):
        store.append_many([fresh, tampered], identity, policy, baseline_ref=BASELINE_REF)

    rows = store.list_run(tenant_id=DB_TENANT_A, run_id=identity.run_id)
    assert [row.event_name for row in rows] == ["output.sanitize"], (
        f"거부된 배치가 앞 이벤트를 남겼다 — 반쪽 트레이스다: {[r.event_name for r in rows]}"
    )


def test_an_empty_batch_touches_nothing(seed_tenants, run_store, scope_a, app_conn_factory) -> None:
    store, identity, policy = _prepared(run_store, scope_a, app_conn_factory)

    assert store.append_many([], identity, policy, baseline_ref=BASELINE_REF) == []
    assert store.list_run(tenant_id=DB_TENANT_A, run_id=identity.run_id) == ()


def test_append_next_is_the_single_event_case_of_append_many(
    seed_tenants, run_store, scope_a, app_conn_factory
) -> None:
    """🔒 경로가 둘이 되지 않는다는 것을 **코드로** 고정한다.

    이 항목을 반대했던 이유가 정확히 두 번째 쓰기 경로였다. `append_next` 가 배치를 호출하는
    얇은 껍데기인 한 기존 단건 테스트 전부가 배치 경로의 센서로 계속 일한다.
    """
    import inspect

    source = inspect.getsource(PostgresTrajectoryStore.append_next)

    assert "append_many" in source, (
        "`append_next` 가 배치를 경유하지 않는다 — 쓰기 경로가 둘로 갈렸다"
    )
    assert "INSERT INTO agent_trajectory_events" not in source, (
        "`append_next` 가 자기 INSERT 를 다시 갖고 있다 — 두 경로가 갈라질 수 있다"
    )
