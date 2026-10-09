"""유지보수 스윕 조율 계약 — 진단 #22 추출분.

핵심 규율: 스윕은 관측 대상이지 실행 권위가 아니다. 하나가 실패해도 tick을 중단시키지
않고 나머지 스윕은 계속 돌되, 실패 사실은 반드시 집계에 남는다(조용히 삼키면 백로그가
쌓이는 걸 아무도 모른다). composition root 클로저에 있을 땐 이 규율을 테스트할 수 없었다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.infrastructure.runtime.tick_maintenance import (
    MaintenanceSweepTotals,
    run_maintenance_sweeps,
)

TENANT = "tenant-1"


@dataclass
class _ExpiryReport:
    timed_out_runs: int = 0
    invalid_policy_runs: int = 0
    backlog_may_remain: bool = False
    orphan_requeued_runs: int = 0


@dataclass
class _CheckpointReport:
    deleted_threads: int = 0
    backlog_may_remain: bool = False


class _Sweeper:
    def __init__(self, report: Any = None, *, boom: bool = False) -> None:
        self._report = report
        self._boom = boom
        self.calls: list[str] = []

    def sweep(self, tenant_id: str) -> Any:
        self.calls.append(tenant_id)
        if self._boom:
            raise RuntimeError("sweep failed")
        return self._report


class _RetentionSweeper:
    def __init__(self, expired: int = 0, *, boom: bool = False, record: bool = True) -> None:
        self._expired = expired
        self._boom = boom
        self._record = record
        self.recorded: list[tuple[str, str]] = []

    def sweep_expired(self, tenant_id: str) -> int:
        if self._boom:
            raise RuntimeError("retention failed")
        return self._expired

    def record_retention_failure(self, tenant_id: str, code: str) -> None:
        if not self._record:
            raise RuntimeError("evidence store down")
        self.recorded.append((tenant_id, code))


def _run(**kwargs: Any) -> tuple[MaintenanceSweepTotals, list[str]]:
    totals = MaintenanceSweepTotals()
    errors: list[str] = []
    run_maintenance_sweeps(
        TENANT,
        hitl_expiry=kwargs.get("hitl_expiry"),
        checkpoint_retention=kwargs.get("checkpoint_retention"),
        retention_sweeper=kwargs.get("retention_sweeper"),
        manager_memory_retention=kwargs.get("manager_memory_retention"),
        totals=totals,
        error_sink=errors,
    )
    return totals, errors


def test_manager_memory_retention_runs_without_an_owner_and_counts_erased_bodies():
    calls = []
    totals, errors = _run(manager_memory_retention=lambda tenant: calls.append(tenant) or 3)
    assert calls == [TENANT]
    assert totals.manager_memory_expired == 3
    assert totals.manager_memory_errors == errors == []


def test_manager_memory_retention_failure_is_visible_and_keeps_other_sweeps_running():
    def failed(tenant):
        raise RuntimeError("private source text must not reach an error report")

    totals, errors = _run(
        manager_memory_retention=failed,
        checkpoint_retention=_Sweeper(_CheckpointReport(deleted_threads=2)),
    )
    assert totals.manager_memory_errors == [TENANT]
    assert errors == [f"manager-memory-retention:{TENANT}"]
    assert totals.checkpoint_threads_pruned == 2


class TestUnconfiguredSweepsAreSkipped:
    def test_all_none_is_a_no_op(self) -> None:
        totals, errors = _run()
        assert errors == []
        assert totals == MaintenanceSweepTotals()


class TestAccumulation:
    def test_hitl_and_checkpoint_counters_accumulate(self) -> None:
        totals, errors = _run(
            hitl_expiry=_Sweeper(
                _ExpiryReport(timed_out_runs=3, invalid_policy_runs=2, orphan_requeued_runs=4)
            ),
            checkpoint_retention=_Sweeper(_CheckpointReport(deleted_threads=5)),
            retention_sweeper=_RetentionSweeper(expired=7),
        )
        assert totals.hitl_approvals_timed_out == 3
        assert totals.hitl_expiry_invalid_policy_runs == 2
        assert totals.hitl_orphan_runs_requeued == 4
        assert totals.checkpoint_threads_pruned == 5
        assert totals.soft_memory_expired == 7
        assert errors == []

    def test_backlog_flag_records_the_tenant_for_the_next_tick(self) -> None:
        totals, _ = _run(
            hitl_expiry=_Sweeper(_ExpiryReport(backlog_may_remain=True)),
            checkpoint_retention=_Sweeper(_CheckpointReport(backlog_may_remain=True)),
        )
        assert totals.hitl_expiry_backlog_tenants == [TENANT]
        assert totals.checkpoint_retention_backlog_tenants == [TENANT]

    def test_repeated_tenants_accumulate_into_the_same_totals(self) -> None:
        totals = MaintenanceSweepTotals()
        errors: list[str] = []
        sweeper = _Sweeper(_ExpiryReport(timed_out_runs=2))
        for tid in ("t1", "t2"):
            run_maintenance_sweeps(
                tid,
                hitl_expiry=sweeper,
                checkpoint_retention=None,
                retention_sweeper=None,
                totals=totals,
                error_sink=errors,
            )
        assert totals.hitl_approvals_timed_out == 4
        assert sweeper.calls == ["t1", "t2"]


class TestFailureIsolation:
    def test_one_failing_sweep_does_not_stop_the_others(self) -> None:
        """핵심: HITL 스윕이 죽어도 checkpoint·soft-memory는 계속 돈다."""
        totals, errors = _run(
            hitl_expiry=_Sweeper(boom=True),
            checkpoint_retention=_Sweeper(_CheckpointReport(deleted_threads=4)),
            retention_sweeper=_RetentionSweeper(expired=6),
        )
        assert totals.checkpoint_threads_pruned == 4
        assert totals.soft_memory_expired == 6
        assert totals.hitl_expiry_errors == [TENANT]
        assert errors == [f"hitl-expiry:{TENANT}"]

    def test_every_failure_is_recorded_in_both_sinks(self) -> None:
        totals, errors = _run(
            hitl_expiry=_Sweeper(boom=True),
            checkpoint_retention=_Sweeper(boom=True),
            retention_sweeper=_RetentionSweeper(boom=True),
        )
        assert totals.hitl_expiry_errors == [TENANT]
        assert totals.checkpoint_retention_errors == [TENANT]
        assert totals.soft_memory_errors == [TENANT]
        assert errors == [
            f"hitl-expiry:{TENANT}",
            f"checkpoint-retention:{TENANT}",
            f"soft-memory-retention:{TENANT}",
        ]

    def test_sweep_failure_never_propagates(self) -> None:
        """tick 전체가 스윕 실패로 중단되면 안 된다."""
        _run(
            hitl_expiry=_Sweeper(boom=True),
            checkpoint_retention=_Sweeper(boom=True),
            retention_sweeper=_RetentionSweeper(boom=True),
        )  # 예외가 새어나오면 이 테스트가 실패한다


class TestSoftMemoryFailureEvidence:
    def test_failure_is_persisted_with_the_exception_type(self) -> None:
        sweeper = _RetentionSweeper(boom=True)
        _run(retention_sweeper=sweeper)
        assert sweeper.recorded == [(TENANT, "RuntimeError")]

    def test_evidence_store_outage_is_also_fail_safe(self) -> None:
        """DB 장애면 증거 기록도 막힌다 — 그 실패까지 삼켜야 tick이 산다."""
        sweeper = _RetentionSweeper(boom=True, record=False)
        totals, errors = _run(retention_sweeper=sweeper)
        assert totals.soft_memory_errors == [TENANT]
        assert errors == [f"soft-memory-retention:{TENANT}"]

    def test_sweeper_without_record_hook_is_tolerated(self) -> None:
        class _Bare:
            def sweep_expired(self, tenant_id: str) -> int:
                raise RuntimeError("nope")

        totals, _ = _run(retention_sweeper=_Bare())
        assert totals.soft_memory_errors == [TENANT]
