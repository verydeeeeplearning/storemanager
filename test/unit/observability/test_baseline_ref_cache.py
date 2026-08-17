"""이벤트마다 baseline 을 다시 묻지 않는다 (PLAN_51 Phase 2 · X-8).

## 왜

검토 실측: trace 이벤트 1건이 **3 커넥션 / 9 statement**(첫 이벤트 4/12)를 쓴다. 그중 하나가
`baseline_ref_for_run` 조회이고 **캐시가 없다** — 같은 run 의 이벤트 N개면 N번 묻는다.
Phase 5가 span 을 3종 → 12종으로 늘리므로 그 전에 줄인다.

## 무엇을 캐시하지 않는가 (중요)

`None`(= 아직 이 run 의 행이 없다)은 **캐시하지 않는다.** 첫 이벤트는 항상 `None` 을 받고
`ACTIVE_TRACE_BASELINE_REF` 로 떨어지는데, 그것을 캐시하면 그 run 이 다른 baseline 으로
등록돼 있어도 영원히 fallback 을 쓴다 — 의미가 바뀐다. 캐시는 **성능만** 바꿔야 한다.

그리고 키는 `(tenant_id, run_id)` 다. `run_id` 만으로 키를 잡으면 캐시가 테넌트 경계를
넘는 통로가 된다 — 프로세스 하나가 여러 테넌트의 tick 을 돈다.
"""

from __future__ import annotations

from dataclasses import replace

from src.infrastructure.observability.runtime_trace import (
    ACTIVE_TRACE_BASELINE_REF,
    ActiveRuntimeTracer,
    TrajectoryAppendResult,
)

from test.builders import make_run_context

OTHER_TENANT = "99999999-9999-4999-8999-999999999999"


class _Trajectory:
    def __init__(self, ref: str | None) -> None:
        self.ref = ref
        self.lookups: list[tuple[str, str]] = []

    def register_baseline(self, **_values: object) -> None:
        return None

    def baseline_ref_for_run(self, *, tenant_id: str, run_id: str) -> str | None:
        self.lookups.append((tenant_id, run_id))
        return self.ref


class _Publisher:
    def __init__(self) -> None:
        self.baselines: list[str] = []

    def publish_next(self, _envelope, *_args, **kwargs):  # type: ignore[no-untyped-def]
        self.baselines.append(str(kwargs["baseline_ref"]))
        return TrajectoryAppendResult("event:1", True)


def _tracer(trajectory: _Trajectory, publisher: _Publisher) -> ActiveRuntimeTracer:
    return ActiveRuntimeTracer(
        publisher=publisher,
        trajectory_store=trajectory,
        run_store=object(),
        conn_factory=lambda: None,
    )


def test_baseline_is_looked_up_once_per_run() -> None:
    trajectory = _Trajectory("trace-baseline:run-specific")
    publisher = _Publisher()
    tracer = _tracer(trajectory, publisher)
    ctx = make_run_context(run_id="run-cache")

    for seq in range(5):
        tracer.record(ctx, "agent.step", f"step:{seq}")

    assert len(trajectory.lookups) == 1, f"이벤트마다 조회했다: {len(trajectory.lookups)}회"
    assert publisher.baselines == ["trace-baseline:run-specific"] * 5


def test_absent_baseline_is_not_cached() -> None:
    """`None` 을 캐시하면 나중에 등록된 baseline 을 영원히 못 본다 — 의미가 바뀐다."""
    trajectory = _Trajectory(None)
    publisher = _Publisher()
    tracer = _tracer(trajectory, publisher)
    ctx = make_run_context(run_id="run-none")

    tracer.record(ctx, "agent.run", "k:1")
    trajectory.ref = "trace-baseline:appeared-later"
    tracer.record(ctx, "agent.step", "k:2")

    assert len(trajectory.lookups) == 2
    assert publisher.baselines == [ACTIVE_TRACE_BASELINE_REF, "trace-baseline:appeared-later"]


def test_cache_key_includes_the_tenant() -> None:
    """🔒 `run_id` 만으로 키를 잡으면 캐시가 테넌트 경계를 넘는 통로가 된다."""
    trajectory = _Trajectory("trace-baseline:tenant-a")
    publisher = _Publisher()
    tracer = _tracer(trajectory, publisher)
    ctx = make_run_context(run_id="same-run-id")

    tracer.record(ctx, "agent.run", "k:1")
    trajectory.ref = "trace-baseline:tenant-b"
    other = replace(
        ctx,
        identity=replace(ctx.identity, tenant_id=OTHER_TENANT),
        policy=replace(ctx.policy, tenant_id=OTHER_TENANT),
    )
    tracer.record(other, "agent.run", "k:1")

    assert len(trajectory.lookups) == 2, "다른 테넌트가 캐시를 재사용했다"
    assert publisher.baselines == ["trace-baseline:tenant-a", "trace-baseline:tenant-b"]


def test_cache_is_bounded() -> None:
    """프로세스가 오래 살고 run 은 계속 새로 생긴다 — 무한 dict 는 누수다."""
    trajectory = _Trajectory("trace-baseline:x")
    tracer = _tracer(trajectory, _Publisher())

    for seq in range(ActiveRuntimeTracer.BASELINE_CACHE_MAX + 40):
        tracer.record(make_run_context(run_id=f"run-{seq}"), "agent.run", "k")

    assert tracer.baseline_cache_size <= ActiveRuntimeTracer.BASELINE_CACHE_MAX
